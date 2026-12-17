---
name: chem-bim-cad-intake
description: 化工施工图双引擎 CAD 识图（优先本地调用/缺省自动下载 maiyulao-cad 免 AutoCAD 原生直读 DWG / 自动拆图框 / AEC 轴网门窗审图 / 版本 Diff；遇到嵌套块炸弹报 RESOURCE_LIMIT 或提取绿色铁皮斗时自动回退 200MB 流式 DXF 解析）、多专业防漏认核验与 Navisworks NWD 坐标对齐。在接收新项目 DWG/DXF/NWD 图纸、转换 DXF、提取设备表与绿色自制铁皮斗、裁剪剖面大样图，或排查“图纸没识别出来/看错方向标高”时触发（Triggers: "解析图纸", "转换DXF", "读取工艺图", "拆图框", "图纸对比", "NWD提取", "坐标对齐", "剖面核对", "maiyulao", "cad intake"）。
---

# Chemical Plant CAD Intake（双引擎识图与防漏认 SOP）

核心目标：**免 AutoCAD 秒级直读全部施工图 `.dwg` + 200MB 工艺总图零爆内存兜底**，一次性把结构、设备、预留洞口、爬梯护栏、天沟落水管和绿色自制铁皮斗全部揪出来。

## 一、双引擎读图策略（Tier 1 优先 + Tier 2 自动回退）

### Tier 1（主引擎，覆盖 ~90% 施工图）：`maiyulao-cad`（本地已有直接调用，缺失自动下载 + MCP `chemical-plant-bim-cad`）
- **免装 AutoCAD / ODA**，直接解析建筑（含天正 `_t3`）、造粒塔结构、厂房钢结构、地坑、框架、厂家设备详图等 `.dwg`。
- `bootstrap.ps1` 与 `smart_cad_intake.py` 均遵循**本地优先探测**（`BIM_AI_MAIYULAO_EXE` → `platform_root.json` → `tools/maiyulao-cad/` → `PATH` → 常见桌面/下载目录）；本机未找到时自动从 `daugf2527/maiyulao-cad` GitHub Releases 拉取官方 Windows 压缩包解压至本地 `tools/maiyulao-cad/`（不入 Git）并直接调用。
- 可通过本插件自动注册的 MCP 服务 `chemical-plant-bim-cad` 直接调用，或运行统一封装脚本 `smart_cad_intake.py`：
  ```powershell
  # 1. 图纸体检 + 通用位号正则检索（兼容各设计院 P-101A/DR-201/M10116 等编号，遇 RESOURCE_LIMIT 自动切 Tier 2）
  python "<plugin>/skills/chem-bim-cad-intake/scripts/smart_cad_intake.py" inspect "<drawing.dwg>" --tags-regex "\b[A-Z]{1,3}[-_]?\d{3,5}[A-Z]?\b" --out "<cache/inspect.json>"
  # 2. AEC 专项审图（轴网、全部标注异常、门窗表、手绘引线归属）
  python "<plugin>/skills/chem-bim-cad-intake/scripts/smart_cad_intake.py" audit-aec "<arch_or_struct.dwg>" --out "<cache/aec_audit.json>"
  # 3. 按真实图框自动拆分整张施工图为逐张高清暗底 JPG（以图核图）
  python "<plugin>/skills/chem-bim-cad-intake/scripts/smart_cad_intake.py" split-frames "<drawing.dwg>" --out-dir "<cache/frames>" --max-px 1600
  # 4. 新旧版次图纸差异对比（甲方发修订版 DWG 时秒找改了哪几处）
  python "<plugin>/skills/chem-bim-cad-intake/scripts/smart_cad_intake.py" diff "<old.dwg>" "<new.dwg>" --out-pdf "<cache/diff.pdf>"
  ```

### Tier 2（自动回退 + 绿色铁皮斗专项）：流式 DXF 解析 + 暗底精切
- **触发条件**：① `maiyulao-cad` 遇到含异常嵌套块/`MINSERT` 的巨型工艺总图（如 32MB DWG / 216MB DXF）报 `RESOURCE_LIMIT` / `ExpansionBudgetExceeded`；② 需要按 DXF 颜色代码 **`62=3`（绿色）** 全量扫描自制铁皮斗/溜槽。
- `smart_cad_intake.py` 检测到 `RESOURCE_LIMIT` 会自动调用 `bim_ai_studio.cad.converter.convert_dwg_to_dxf`（优先 `accoreconsole.exe`，无 AutoCAD 自动回退 `ODAFileConverter.exe`）并无缝切至 `stream_dxf_inspect.py`（也可传 `--force-tier2` 或 `--dxf-fallback <已转好的.dxf>`）：
  ```powershell
  # 流式提取 200MB+ 工艺 DXF 全部设备位号（默认通用正则，支持 --tags-regex 自定义）、剖面坐标与 col=3 绿色铁皮斗图层
  python "<plugin>/skills/chem-bim-cad-intake/scripts/stream_dxf_inspect.py" "<process.dxf>" --out "<cache/dxf_index.json>"
  # 按位号或 bbox 精切暗底高亮绿色剖面 PNG，再用 read_file 肉眼复核
  python "<plugin>/skills/chem-bim-cad-intake/scripts/render_dxf_crops.py" "<process.dxf>" --tag "L10126" --pad 15000 --highlight-green --out "<cache/crop_L10126.png>"
  ```
- 缓存 DXF/切片统一放工作区 `.cache/`（严禁提交 Git）。

### NWD 管道提取与世界坐标对齐
- 先请用户在多个 `.nwd` 中确认唯一项目文件，调用 `bim_ai_studio.cad.nwd_extractor` 提取管段中心线、外径、原色与接管端面；
- 用主厂房轴线交点/造粒塔中心作为基准，验证图纸坐标系与 NWD 偏差 `< 2mm`，确立统一**工程世界坐标系（mm）**。

## 二、防漏认硬性规定（每次开新图必逐项对照）

完整 6 大专业防漏认核对表见 [drawing_reading_rules.md](references/drawing_reading_rules.md)，开始建模前必须完成：
1. **平面 + 剖面 + 附注 + 大样四方互证**：先用 `split-frames` / `render_dxf_crops.py` 出图再用 `read_file` 肉眼核对，严禁凭平面猜朝向/标高；
2. **设备台账销号制度**：从工艺总图设备表列出 100% 位号（含小辅机如 `L10105`），建完一台销一台；
3. **绿色图层（`col=3`）专项排查**：无论 Tier 1 是否读通，工艺总图一律跑一次 `stream_dxf_inspect.py` 锁定全部 `col=3` 绿色自制铁皮斗与所有 `A-A`~`N-N` 剖面。
