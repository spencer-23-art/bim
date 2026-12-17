param(
    [switch]$SkipVenv,
    [switch]$SkipRevitAddin,
    [string]$RevitVersion = "2027",
    [string]$CqPythonPath = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = $PSScriptRoot
$PluginSrc = Join-Path $RepoRoot "plugin"
$PluginDst = Join-Path $env:USERPROFILE ".gemini\config\plugins\chemical-plant-bim"
$EngineDir = Join-Path $RepoRoot "engine"
$EngineSrc = Join-Path $EngineDir "src"
$RfaLibDir = Join-Path $RepoRoot "rfa-library"

Write-Host "=== [1/4] Installing Antigravity Plugin: chemical-plant-bim ==="
New-Item -ItemType Directory -Force -Path $PluginDst | Out-Null
robocopy $PluginSrc $PluginDst /MIR /XD __pycache__ /XF *.pyc platform_root.json | Out-Null
if ($LASTEXITCODE -gt 7) {
    throw "robocopy plugin failed with exit code $LASTEXITCODE"
}
$global:LASTEXITCODE = 0
Write-Host "Plugin synced to: $PluginDst"

if (-not $SkipRevitAddin) {
    Write-Host "=== [2/4] Deploying Revit $RevitVersion Native Bridge Addin ==="
    $PrebuiltDir = Join-Path $RepoRoot "revit-engine\prebuilt\$RevitVersion"
    if (-not (Test-Path $PrebuiltDir)) {
        Write-Warning "No prebuilt addin for Revit $RevitVersion at $PrebuiltDir. Build from revit-engine/src with dotnet build."
    } else {
        $RevitAddinsRoot = Join-Path $env:APPDATA "Autodesk\Revit\Addins\$RevitVersion"
        $AddinBinDst = Join-Path $RevitAddinsRoot "BimAiStudio.RevitEngine"
        New-Item -ItemType Directory -Force -Path $AddinBinDst | Out-Null
        Get-ChildItem $PrebuiltDir -File | Where-Object { $_.Extension -ne ".template" } | ForEach-Object {
            Copy-Item $_.FullName (Join-Path $AddinBinDst $_.Name) -Force
        }
        $AssemblyPath = Join-Path $AddinBinDst "BimAiStudio.RevitEngine.Addin.dll"
        $TplPath = Join-Path $PrebuiltDir "BimAiStudio.RevitEngine.addin.template"
        $AddinXml = (Get-Content $TplPath -Raw -Encoding UTF8).Replace("{{ASSEMBLY_PATH}}", $AssemblyPath)
        $OutAddin = Join-Path $RevitAddinsRoot "BimAiStudio.RevitEngine.addin"
        [System.IO.File]::WriteAllText($OutAddin, $AddinXml, (New-Object System.Text.UTF8Encoding($false)))
        Write-Host "Revit $RevitVersion Addin installed to: $OutAddin"
    }
} else {
    Write-Host "=== [2/4] Skipping Revit Addin deployment (-SkipRevitAddin) ==="
}

$ResolvedCqPy = $CqPythonPath
if (-not $SkipVenv) {
    Write-Host "=== [3/4] Setting up Python environments (Main + .venv-cq) ==="
    $MainPyCmd = Get-Command python -ErrorAction Stop
    & $MainPyCmd.Source -m pip install -e $EngineDir
    if ($LASTEXITCODE -ne 0) { throw "pip install -e engine failed." }

    $CqVenvDir = Join-Path $RepoRoot ".venv-cq"
    $ReqCq = Join-Path $RepoRoot "requirements-cq.txt"
    $UvCmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($UvCmd) {
        if (-not (Test-Path $CqVenvDir)) {
            & $UvCmd.Source venv $CqVenvDir --python 3.12
        }
        & $UvCmd.Source pip install --python (Join-Path $CqVenvDir "Scripts\python.exe") -r $ReqCq
    } else {
        if (-not (Test-Path $CqVenvDir)) {
            & $MainPyCmd.Source -m venv $CqVenvDir
        }
        & (Join-Path $CqVenvDir "Scripts\python.exe") -m pip install -r $ReqCq
    }
    $ResolvedCqPy = Join-Path $CqVenvDir "Scripts\python.exe"
} else {
    Write-Host "=== [3/4] Skipping venv creation (-SkipVenv) ==="
    if (-not $ResolvedCqPy) {
        $Cands = @(
            (Join-Path $RepoRoot ".venv-cq\Scripts\python.exe"),
            (Join-Path (Split-Path $RepoRoot -Parent) "bim-ai-studio\.venv-cq\Scripts\python.exe")
        )
        foreach ($c in $Cands) {
            if (Test-Path $c) { $ResolvedCqPy = $c; break }
        }
    }
}

$MainPy = (Get-Command python -ErrorAction SilentlyContinue).Source
$CfgObj = [ordered]@{
    repo_root   = $RepoRoot
    engine_src  = $EngineSrc
    rfa_library = $RfaLibDir
    cq_python   = if ($ResolvedCqPy) { $ResolvedCqPy } else { (Join-Path $RepoRoot ".venv-cq\Scripts\python.exe") }
    main_python = if ($MainPy) { $MainPy } else { "python" }
}
$CfgJson = $CfgObj | ConvertTo-Json -Depth 4
$CfgPath = Join-Path $PluginDst "platform_root.json"
[System.IO.File]::WriteAllText($CfgPath, $CfgJson, (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Wrote local binding: $CfgPath"

Write-Host "=== [4/4] Running Preflight Verification ==="
$PreflightScript = Join-Path $PluginDst "skills\chem-bim-director\scripts\preflight_env.py"
& $CfgObj.main_python $PreflightScript --workspace $RepoRoot
if ($LASTEXITCODE -ne 0) { throw "Preflight check exited with error $LASTEXITCODE" }
Write-Host "Bootstrap complete! Plugin 'chemical-plant-bim' is ready."
