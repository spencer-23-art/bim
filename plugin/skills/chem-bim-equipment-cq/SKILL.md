---
name: chem-bim-equipment-cq
description: 化工厂设备双轨 OpenCASCADE BRep 建模：已有 91 套工业设备族库按中文设备名复用（原 CadQuery 方案不变）+ 新项目非标/缺族设备优先采用 text-to-cad（build123d + OCCT + cad CLI 实时 3D 预览）新建并导出标准 `.step`/`.glb`/`.rfa` 族库。当用户需要建立或替换化工设备模型、排查缺族设备、校验 BRep 或批量入库 `.rfa` 时触发（Triggers: "化工设备建模", "text-to-cad", "build123d", "CadQuery设备", "导出RFA", "设备族库", "斗提机", "刮板机", "冷却机", "冷却风机", "包膜机", "除尘器", "振网筛", "失重秤", "equipment brep"）。
---

# Chemical Equipment BRep Modeling（已有 91 族库复用 + 新非标设备 `text-to-cad` 方案）

**核心铁律：跳过“白块简模”和“Blender 三角网格”，全部设备统一走 OpenCASCADE BRep（`.step` + `.glb`）**：
- **已有 91 族库 & 原 CadQuery 参数化模块保持不变**（成熟稳定、直接复用或微调参数）；
- **凡新项目出现非标设备或 91 族库缺失的新设备，一律优先使用 `text-to-cad`（`build123d` + OCCT + `cad` CLI 实时 3D 预览 / DFM / 展开 / FEA）建模**，通过 `export_b123d_to_master.py` 无缝对接既有 Revit 2027 同步与 `.rfa` 入库流水线。

## 一、三步走标准流程

1. **按中文设备名 + 工艺类型查 91 族库（彻底脱离旧位号，出 Gate 2 三清单）**：
   - 新项目设备位号必然变化（如 `DR-101`、`P-201A`、`M30205`），**严禁按位号硬匹配**！直接把新项目设备表的「位号 + 中文设备名称 + 规格尺寸」喂给名称匹配脚本：
     ```powershell
     python "<plugin>/skills/chem-bim-equipment-cq/scripts/match_equipment_library.py" --schedule "<project/equipment_schedule.csv>" --out "<cache/gate2_match.json>"
     ```
   - 结合 [equipment_catalog_index.md](references/equipment_catalog_index.md) 自动分流：
     - **Track A — 已有 91 族库命中（原方案不变）**：尺寸一致直接加载 `rfa-library/`；尺寸略异调既有 `engine/src/bim_ai_studio/cadquery_models/` 传新参数生成 BRep；
     - **Track B — 新非标 / 缺族 / 全新厂家详图设备（切换 `text-to-cad` / `build123d`）**：先向用户确认详图或外观，再用 `text-to-cad`（`cad` CLI + `build123d`）写参数化 BRep 脚本、在实时 3D 视图中核验结构与接口，并调 `scripts/export_b123d_to_master.py` 输出标准 `_masters/<master_key>/`（多材质 `.step` + `.glb` + `_manifest.json`）。
2. **三类基础精准区分（严禁盲目全加混凝土基础）**：
   - ① **无基础悬挂/耳座设备**：如圆塔各层反应槽/除铁器、地坑顶部挂斗、高空单轨电动葫芦；
   - ② **地面混凝土墩/条基**：仅土建图纸明确画出的地坪机墩（离心风机、大型卧式滚筒、地面离心泵、地坑斗提机底靴墩）；
   - ③ **钢结构支架/操作平台**：如乳化机钢支架、失重秤共用钢平台、高位水箱/缓冲罐钢支腿。
3. **BRep 校验 + 多视角预览 + 导出 `.rfa`**：
   - 先用 `.venv-cq` 运行校验与预览脚本确认 `all_valid=True`、底标高正确、零旧 `pipe_sweep` 浮件：
     ```powershell
     "<repo>/.venv-cq/Scripts/python.exe" "<plugin>/skills/chem-bim-equipment-cq/scripts/cq_validate_and_preview.py" --masters-dir "<output/cadquery_parts/_masters>" --only "<mkey1,mkey2>" --out-png "<qa_equip.png>"
     ```
   - 经视觉复检后，批量导出 `.rfa` 到 `rfa-library/` 并自动清理 `.000*.rfa` 备份文件：
     ```powershell
     python "<plugin>/skills/chem-bim-equipment-cq/scripts/export_rfa_batch.py" --out-dir "<rfa-library>" --masters-dir "<output/cadquery_parts/_masters>" --structural-json "<structural.json>"
     ```

## 二、常见高频设备防翻车清单

建完任意设备之前，务必逐条对照 [equipment_modeling_pitfalls.md](references/equipment_modeling_pitfalls.md) 排查（涵盖高频筛方向、斗提机 `yaw` 与穿楼板、滚筒轮带与大齿轮避让刮板/加药罐、除尘器爬梯及残留 `pipe_sweep`、失重秤间距与 C 形护栏、双层刮料机卡口及 `C10101` 合并保护）。
