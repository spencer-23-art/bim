param(
    [switch]$SkipVenv,
    [switch]$SkipRevitAddin,
    [switch]$SkipMaiyulaoDownload,
    [switch]$SkipTextToCadInstall,
    [string]$RevitVersion = "2027",
    [string]$CqPythonPath = "",
    [string]$MaiyulaoPath = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = $PSScriptRoot
$PluginSrc = Join-Path $RepoRoot "plugin"
$PluginDst = Join-Path $env:USERPROFILE ".gemini\config\plugins\chemical-plant-bim"
$EngineDir = Join-Path $RepoRoot "engine"
$EngineSrc = Join-Path $EngineDir "src"
$RfaLibDir = Join-Path $RepoRoot "rfa-library"
$MaiyulaoCacheDir = Join-Path $RepoRoot "tools\maiyulao-cad"
$MaiyulaoCacheExe = Join-Path $MaiyulaoCacheDir "maiyulao-cad.exe"

function Resolve-LocalMaiyulao {
    param([string]$ExplicitPath)
    $cands = @()
    if ($ExplicitPath) { $cands += $ExplicitPath }
    if ($env:BIM_AI_MAIYULAO_EXE) { $cands += $env:BIM_AI_MAIYULAO_EXE }
    $cands += $MaiyulaoCacheExe
    $cmd = Get-Command "maiyulao-cad" -ErrorAction SilentlyContinue
    if ($cmd) { $cands += $cmd.Source }
    $cands += (Join-Path $env:LOCALAPPDATA "maiyulao-cad\maiyulao-cad.exe")
    $cands += (Join-Path $env:USERPROFILE "Desktop\diaoyulao\maiyulao-cad.exe")
    $cands += (Join-Path $env:USERPROFILE "Desktop\maiyulao-cad\maiyulao-cad.exe")
    foreach ($dir in @((Join-Path $env:USERPROFILE "Desktop"), (Join-Path $env:USERPROFILE "Downloads"))) {
        if (Test-Path $dir) {
            Get-ChildItem $dir -Directory -Filter "*maiyulao*" -ErrorAction SilentlyContinue | ForEach-Object {
                $cands += (Join-Path $_.FullName "maiyulao-cad.exe")
            }
        }
    }
    foreach ($p in $cands) {
        if ($p -and (Test-Path $p -PathType Leaf)) {
            return (Resolve-Path $p).Path
        }
    }
    return $null
}

function Install-MaiyulaoFromGitHub {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    New-Item -ItemType Directory -Force -Path $MaiyulaoCacheDir | Out-Null
    $fallbackUrl = "https://github.com/daugf2527/maiyulao-cad/releases/download/v11.4.0/maiyulao-cad-v11.4.0-windows-x86_64.zip"
    $downloadUrl = $fallbackUrl
    try {
        $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/daugf2527/maiyulao-cad/releases/latest" -Headers @{ "User-Agent" = "chemical-plant-bim/1.1" } -TimeoutSec 20
        $asset = $rel.assets | Where-Object { $_.name -like "*-windows-x86_64.zip" -and $_.name -notlike "*win7*" } | Select-Object -First 1
        if ($asset -and $asset.browser_download_url) {
            $downloadUrl = $asset.browser_download_url
        }
    } catch {
        Write-Warning "GitHub API latest release lookup failed ($($_.Exception.Message)); falling back to v11.4.0 release URL."
    }

    $tmpZip = Join-Path $MaiyulaoCacheDir "maiyulao-cad-win64.zip"
    Write-Host "Downloading maiyulao-cad from: $downloadUrl"
    Invoke-WebRequest -Uri $downloadUrl -OutFile $tmpZip -UseBasicParsing -TimeoutSec 180
    $extractTmp = Join-Path $MaiyulaoCacheDir "_extract"
    if (Test-Path $extractTmp) { Remove-Item $extractTmp -Recurse -Force }
    Expand-Archive -Path $tmpZip -DestinationPath $extractTmp -Force
    $exeFound = Get-ChildItem $extractTmp -Recurse -Filter "maiyulao-cad.exe" | Select-Object -First 1
    if (-not $exeFound) {
        throw "Downloaded zip did not contain maiyulao-cad.exe"
    }
    Copy-Item $exeFound.FullName $MaiyulaoCacheExe -Force
    $licFound = Get-ChildItem $extractTmp -Recurse -Filter "LICENSE" | Select-Object -First 1
    if ($licFound) { Copy-Item $licFound.FullName (Join-Path $MaiyulaoCacheDir "LICENSE") -Force }
    Remove-Item $extractTmp -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item $tmpZip -Force -ErrorAction SilentlyContinue
    return (Resolve-Path $MaiyulaoCacheExe).Path
}

Write-Host "=== [1/5] Installing Antigravity Plugin: chemical-plant-bim ==="
New-Item -ItemType Directory -Force -Path $PluginDst | Out-Null
robocopy $PluginSrc $PluginDst /MIR /XD __pycache__ /XF *.pyc platform_root.json mcp_config.json | Out-Null
if ($LASTEXITCODE -gt 7) {
    throw "robocopy plugin failed with exit code $LASTEXITCODE"
}
$global:LASTEXITCODE = 0
Write-Host "Plugin synced to: $PluginDst"

Write-Host "=== [2/6] Resolving Native CAD Engine (maiyulao-cad: local-first, auto-download if absent) ==="
$ResolvedMaiyulao = Resolve-LocalMaiyulao -ExplicitPath $MaiyulaoPath
if ($ResolvedMaiyulao) {
    Write-Host "Found existing local maiyulao-cad: $ResolvedMaiyulao (using directly, no download needed)"
} elseif (-not $SkipMaiyulaoDownload) {
    try {
        $ResolvedMaiyulao = Install-MaiyulaoFromGitHub
        Write-Host "Auto-downloaded maiyulao-cad to: $ResolvedMaiyulao"
    } catch {
        Write-Warning "Failed to auto-download maiyulao-cad: $($_.Exception.Message). Tier 2 DXF fallback remains available."
    }
} else {
    Write-Host "Skipping maiyulao-cad auto-download (-SkipMaiyulaoDownload)."
}

Write-Host "=== [3/6] Resolving text-to-cad (cad CLI + build123d: local-first, uv tool install if absent) ==="
$ResolvedCadCli = $null
foreach ($cand in @($env:BIM_AI_CAD_CLI, (Get-Command "cad" -ErrorAction SilentlyContinue | ForEach-Object { $_.Source }), (Join-Path $env:USERPROFILE ".local\bin\cad.exe"))) {
    if ($cand -and (Test-Path $cand -PathType Leaf)) { $ResolvedCadCli = (Resolve-Path $cand).Path; break }
}
if ($ResolvedCadCli) {
    Write-Host "Found existing local text-to-cad CLI: $ResolvedCadCli (using directly)"
} elseif (-not $SkipTextToCadInstall) {
    $UvCmdTmp = Get-Command "uv" -ErrorAction SilentlyContinue
    $UvBin = if ($UvCmdTmp) { $UvCmdTmp.Source } elseif (Test-Path (Join-Path $env:USERPROFILE ".local\bin\uv.exe")) { (Join-Path $env:USERPROFILE ".local\bin\uv.exe") } else { $null }
    if ($UvBin) {
        try {
            $env:DO_NOT_TRACK = "1"
            & $UvBin tool install cad
            $LocalCad = Join-Path $env:USERPROFILE ".local\bin\cad.exe"
            if (Test-Path $LocalCad) { $ResolvedCadCli = (Resolve-Path $LocalCad).Path }
            Write-Host "Installed text-to-cad CLI: $ResolvedCadCli"
        } catch {
            Write-Warning "Failed to install text-to-cad via uv tool install cad: $($_.Exception.Message)"
        }
    } else {
        Write-Warning "uv not found; install text-to-cad manually with: irm https://www.texttocad.dev/install.ps1 | iex"
    }
} else {
    Write-Host "Skipping text-to-cad installation (-SkipTextToCadInstall)."
}

if (-not $SkipRevitAddin) {
    Write-Host "=== [4/6] Deploying Revit $RevitVersion Native Bridge Addin ==="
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
    Write-Host "=== [3/5] Skipping Revit Addin deployment (-SkipRevitAddin) ==="
}

$ResolvedCqPy = $CqPythonPath
if (-not $SkipVenv) {
    Write-Host "=== [4/5] Setting up Python environments (Main + .venv-cq) ==="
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
    Write-Host "=== [4/5] Skipping venv creation (-SkipVenv) ==="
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
    repo_root        = $RepoRoot
    engine_src       = $EngineSrc
    rfa_library      = $RfaLibDir
    cq_python        = if ($ResolvedCqPy) { $ResolvedCqPy } else { (Join-Path $RepoRoot ".venv-cq\Scripts\python.exe") }
    main_python      = if ($MainPy) { $MainPy } else { "python" }
    maiyulao_cad_exe = if ($ResolvedMaiyulao) { $ResolvedMaiyulao } else { $MaiyulaoCacheExe }
    cad_cli          = if ($ResolvedCadCli) { $ResolvedCadCli } else { (Join-Path $env:USERPROFILE ".local\bin\cad.exe") }
}
$CfgJson = $CfgObj | ConvertTo-Json -Depth 4
$CfgPath = Join-Path $PluginDst "platform_root.json"
[System.IO.File]::WriteAllText($CfgPath, $CfgJson, (New-Object System.Text.UTF8Encoding($false)))
Write-Host "Wrote local binding: $CfgPath"

if ($ResolvedMaiyulao -and (Test-Path $ResolvedMaiyulao)) {
    $McpObj = [ordered]@{
        mcpServers = [ordered]@{
            "chemical-plant-bim-cad" = [ordered]@{
                command = $ResolvedMaiyulao
                args    = @("mcp")
            }
        }
    }
    $McpJson = $McpObj | ConvertTo-Json -Depth 5
    $McpPath = Join-Path $PluginDst "mcp_config.json"
    [System.IO.File]::WriteAllText($McpPath, $McpJson, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "Registered native CAD MCP server (chemical-plant-bim-cad): $McpPath -> $ResolvedMaiyulao"
} else {
    Write-Warning "maiyulao-cad.exe not available; skipping native CAD MCP registration (smart_cad_intake.py will still auto-download on first run)."
}

Write-Host "=== [5/5] Running Preflight Verification ==="
$PreflightScript = Join-Path $PluginDst "skills\chem-bim-director\scripts\preflight_env.py"
& $CfgObj.main_python $PreflightScript --workspace $RepoRoot
if ($LASTEXITCODE -ne 0) { throw "Preflight check exited with error $LASTEXITCODE" }
Write-Host "Bootstrap complete! Plugin 'chemical-plant-bim' is ready."
