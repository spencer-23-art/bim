---
name: chem-bim-equipment-cq
description: 化工厂标准与非标设备 CadQuery OpenCASCADE BRep 精细建模、91 套已有工业设备族库复用、设备三类基础判别与批量导出 Revit `.rfa` 族库。当用户需要建立或替换化工设备模型（风机、除尘器、洗涤塔、反应釜、滚筒、筛分机、斗提机、刮板机、计量秤/失重秤、料仓、破碎机、包装机等）、校验 CadQuery BRep 实体或更新 `.rfa` 族库时触发（Triggers: "化工设备建模", "CadQuery设备", "导出RFA", "设备族库", "斗提机", "刮板机", "冷却机", "包膜机", "除尘器", "振网筛", "失重秤", "equipment brep"）。
---

# Chemical Equipment CadQuery BRep & 91-RFA Library

**核心铁律：跳过“白块简模”和“Blender 三角网格”，全部设备统一走 CadQuery OpenCASCADE BRep（`.step` + `.glb`）**，同类设备共用一个 Master 通过坐标变换实例化，绝不重复造轮子。

## 一、三步走标准流程

1. **按中文设备名 + 工艺类型查 91 族库（彻底脱离旧位号，出 Gate 2 三清单）**：
   - 新项目设备位号必然变化（如 `DR-101`、`P-201A`、`M30205`），**严禁按位号硬匹配**！直接把新项目设备表的「位号 + 中文设备名称 + 规格尺寸」喂给名称匹配脚本：
     ```powershell
     python "<plugin>/skills/chem-bim-equipment-cq/scripts/match_equipment_library.py" --schedule "<project/equipment_schedule.csv>" --out "<cache/gate2_match.json>"
     ```
   - 结合 [equipment_catalog_index.md](references/equipment_catalog_index.md) 自动输出 Gate 2 三类清单：
     - **直接复用 / 调参缩放**：按中文名命中 91 族库同类原型；尺寸一致直接加载 `.rfa`，长/径/高不同则调对应 `engine/src/bim_ai_studio/cadquery_models/` 参数化 builder 传新尺寸重出 BRep；
     - **有厂家详图需新画/重画**：从新项目详图 DWG 提取总长、筒径、轮带/齿轮位置、法兰高程、平台爬梯，按既有模块化风格新增 builder；
     - **库里无同类且无详图**：列出清单向用户确认外观与尺寸后再画，禁止闭眼乱凑。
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
