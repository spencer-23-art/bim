---
name: chem-bim-equipment-cq
description: 化工厂设备 OpenCASCADE BRep 建模（零 CadQuery 依赖）：已有 91 套工业设备 `.rfa` 族库按中文设备名复用 + 全部需改尺寸/非标/缺族设备全面采用 text-to-cad（build123d + OCCT + cad CLI 实时工作室 3D 预览）新建并导出标准 `.step`/`.glb`/`.rfa` 族库。当用户需要建立或替换化工设备模型、匹配族库、校验 BRep 或批量入库 `.rfa` 时触发（Triggers: "化工设备建模", "text-to-cad", "build123d", "导出RFA", "设备族库", "斗提机", "刮板机", "冷却机", "冷却风机", "包膜机", "除尘器", "振网筛", "失重秤", "equipment brep"）。
---

# Chemical Equipment BRep Modeling（91 族库复用 + 全量 `text-to-cad` / `build123d`）

**核心铁律（已彻底剔除 CadQuery / `.venv-cq`）**：严禁简模白块与 Blender 三角网格，全部设备统一走 OpenCASCADE 真 BRep（`.step` + 标准 Y-up PBR 彩色 `.glb`）：
- **尺寸一致**：按中文设备名匹配 `rfa-library/` 已有 91 套 `.rfa` 族直接复用；
- **凡需改尺寸、非标定制或 91 族库缺族设备**：**100% 采用 `text-to-cad`（`build123d` + OCCT + `cad` CLI 工作室渲染/DFM/FEA）**新建模型，通过 `scripts/run_b123d.py` 运行、`scripts/export_b123d_to_master.py` 输出标准 `_masters/<master_key>/`，无缝衔接 Revit 2027 同步与 `.rfa` 入库。

## 一、三步走标准流程

1. **按中文设备名 + 工艺类型查 91 族库（脱离旧位号，出 Gate 2 三清单）**：
   - 新项目位号必然变化（如 `DR-101`、`P-201A`、`M30205`），**严禁按位号硬匹配**！运行名称匹配脚本：
     ```powershell
     python "<plugin>/skills/chem-bim-equipment-cq/scripts/match_equipment_library.py" --schedule "<project/equipment_schedule.csv>" --out "<cache/gate2_match.json>"
     ```
   - 结合 [equipment_catalog_index.md](references/equipment_catalog_index.md) 自动分流：
     - **直接复用 91 `.rfa`**：名称与关键尺寸一致，直接加载 `rfa-library/`；
     - **改尺寸 / 新非标 / 缺族设备（100% `text-to-cad`）**：先向用户确认厂家详图或外观（可参考 `engine/src/bim_ai_studio/cadquery_models/` 历史尺寸与防撞参数蓝本，但不运行 CadQuery），用 `build123d` 编写脚本并通过 `python "<plugin>/skills/chem-bim-equipment-cq/scripts/run_b123d.py" "<build_equip.py>"` 导出 `.step` + `.glb` + `_manifest.json`。
2. **三类基础精准区分（严禁盲目全加混凝土基础）**：
   - ① **无基础悬挂/耳座设备**：圆塔各层反应槽/除铁器、地坑顶部挂斗、高空单轨电动葫芦；
   - ② **地面混凝土墩/条基**：仅土建图纸明确画出的地坪机墩（离心风机、大型卧式滚筒、地面离心泵、地坑斗提机底靴墩）；
   - ③ **钢结构支架/操作平台**：乳化机钢支架、失重秤共用钢平台、高位水箱/缓冲罐钢支腿。
3. **BRep 校验 + 工作室级 3D 预览 + 导出 `.rfa`**：
   - 用 `cad glb snapshot <model.glb> <qa.png> --preview --camera=320:25`（0.4s 工作室级阴影渲染）或主 Python 跑批量体检：
     ```powershell
     python "<plugin>/skills/chem-bim-equipment-cq/scripts/cq_validate_and_preview.py" --masters-dir "<output/cadquery_parts/_masters>" --only "<mkey1,mkey2>" --out-png "<qa_equip.png>"
     ```
   - 经 `read_file` 视觉复检无误后，批量导出 `.rfa` 入库并自动清理 `.000*.rfa` 备份：
     ```powershell
     python "<plugin>/skills/chem-bim-equipment-cq/scripts/export_rfa_batch.py" --out-dir "<rfa-library>" --masters-dir "<output/cadquery_parts/_masters>" --structural-json "<structural.json>"
     ```

## 二、常见高频设备防翻车清单

建完任意设备之前，务必逐条对照 [equipment_modeling_pitfalls.md](references/equipment_modeling_pitfalls.md) 排查（涵盖高频筛方向、斗提机 `yaw` 与穿楼板、滚筒轮带与大齿轮避让刮板/加药罐、除尘器爬梯、失重秤间距与 C 形护栏、双层刮料机卡口及 `C10101` 合并保护）。
