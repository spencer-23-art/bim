# Chemical Plant BIM AI Platform (`chemical-plant-bim`)

面向**化工厂与高塔复合肥造粒塔**全专业施工图（CAD DWG/DXF + Navisworks NWD）到 **Revit 2027 原生 BIM 总装**的跨电脑可复用技能与平台底座。

把 157 轮真实工业项目踩坑经验全部固化为 **7 个渐进加载 Antigravity Skill + 全局工程红线 + 双引擎 CAD 读图（本地优先/自动下载 `maiyulao-cad` + 200MB 流式 DXF 自动回退）+ 双轨设备建模（已有 91 套 `.rfa`/CadQuery 复用不变 + 新非标/缺族设备改用 `text-to-cad`/`build123d`）+ Revit 2027 C# 原生桥接插件**。

---

## 一、仓库目录结构

```text
bim/
├── bootstrap.ps1                 # 新电脑一键部署（装插件 + 装 Revit Addin + 建双 Python 环境 + 体检）
├── requirements-cq.txt           # CadQuery 独立环境依赖（cadquery / trimesh / numpy / pillow）
├── plugin/                       # Antigravity 全局插件（7个子Skill + 全局红线 + 自动注册 CAD MCP）
│   ├── plugin.json               # v1.3.0
│   ├── rules/AGENTS.md           # 10条常驻工程红线（含按中文名匹配族库 + 新非标用text-to-cad + 铁皮斗现算现建）
│   └── skills/
│       ├── chem-bim-director/        # Step 0：总控入口、开工5问、3大闸门、42条踩坑黑名单
│       ├── chem-bim-cad-intake/      # Step 1：双引擎识图（maiyulao-cad直读DWG/拆图框/AEC审图/Diff + 通用位号流式DXF兜底）
│       ├── chem-bim-civil-tower/     # Step 2：造粒塔(圆+方+收料盘+外走道+涂装)+地坑+框架
│       ├── chem-bim-steel-plant/     # Step 3：门刚全撑檩条、白框透明窗、Roof屋面瓦、室内天沟落水管
│       ├── chem-bim-equipment-cq/    # Step 4：按中文设备名复用 91 族库 + 新非标/缺族改用 text-to-cad (build123d) 建模与入库
│       ├── chem-bim-chutes-tieins/   # Step 5：JSON数据驱动非标铁皮斗通用编译器、单法兰校准、150mm稠密碰撞清零
│       └── chem-bim-revit-delivery/  # Step 6：STEP SHA256防跳过同步、5专业视图、Web 8088、Navisworks ODIS自检
├── engine/                       # 解耦后的通用 Python 建模/校验/Web 工作台引擎（零硬编码路径）
├── revit-engine/                 # Revit 2027 C# 桥接插件源码 + prebuilt/2027 预编译包
└── rfa-library/                  # 12大类共 91 套已验证机械设备 .rfa 标准族库
# 注：maiyulao-cad.exe 不入库保持仓库轻量化；运行 bootstrap.ps1 或 smart_cad_intake.py 时
# 优先复用本机已有程序，缺失则自动从 GitHub Releases 下载到 tools/maiyulao-cad/（已 .gitignore）并注册 MCP。
```

---

## 二、换新电脑 3 步复现

### 前置外部软件（新电脑自行安装）
1. **Autodesk Revit 2027**（需其他版本可在 `revit-engine/` 修改目标 API 重编译 DLL）
2. **AutoCAD**（含 `accoreconsole.exe`）或免费 **ODA File Converter**（**可选兜底**：建筑/结构/设备 DWG 已由 `maiyulao-cad` 本机直读/缺失自动下载；仅当巨型工艺总图含嵌套块触发 `RESOURCE_LIMIT` 或需按 `col=3` 扫描绿色铁皮斗时自动调用转 DXF）
3. **Python 3.12+**（推荐顺手装 `uv` 加速建 `.venv-cq`）与 **Git**
4. **Navisworks Manage 2027**（仅当项目含 `.nwd` 管道合模或需 NWD 交付时安装）

### 一键部署命令（PowerShell）

```powershell
git clone https://github.com/spencer-23-art/bim.git C:\BIM_AI_Platform
cd C:\BIM_AI_Platform
.\bootstrap.ps1
```

部署完成后：
1. 重启或打开 **Revit 2027**，确认 `BimAiStudio.RevitEngine` 在 `http://127.0.0.1:48890/health` 正常响应；
2. 在 Antigravity 中打开任意新项目图纸目录，直接说：
   > “按照 `chemical-plant-bim` 工作流，先做环境体检并盘点当前目录全部施工图纸和 NWD 模型”

---

## 三、数据安全提醒

`.gitignore` 已严格禁止提交 `*.dwg`, `*.dxf`, `*.nwd`, `*.nwc`, `*.rvt`, `*.ifc`, `output/`, `.venv*/`, `*.000*.rfa`。请务必保持本仓库为 **Private（私有）**，切勿将甲方原图或项目总装文件放入本仓库目录。
