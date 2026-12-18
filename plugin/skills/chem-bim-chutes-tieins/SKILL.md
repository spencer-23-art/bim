---
name: chem-bim-chutes-tieins
description: 化工工艺图绿色自制铁皮斗/溜槽/三通分料/缓冲仓 BRep 建模、NWD 管道单法兰法向重校准（消除扇叶乱法兰）、150mm 稠密三角面采样射线碰撞清零与灰设备绿溜槽 6 视角 QA 渲染。当用户要求审查工艺图绿色连接件、画自制铁皮斗/溜槽、修管口法兰、排查设备与溜槽穿模或执行全厂碰撞审计时触发（Triggers: "铁皮斗", "绿色线", "溜槽", "三通分料", "缓冲斗", "管道接口法兰", "法兰很乱", "碰撞检测", "穿模排查", "process chutes", "dense clash audit"）。
---

# Chemical Plant Chutes, Pipe Tie-Ins & Dense Clash Audit

将所有设备连成闭环工艺流的关键步骤。**严禁仅做顶点级碰撞检查**，必须通过 150mm 稠密三角面采样清零非对接碰撞 + 多视角肉眼图复检后才可推送至 Revit。

## 一、标准作业流程

### 1. 工艺图绿色连接件（`col=3`）100% 按新图现算现建（`text-to-cad / build123d` 数据驱动通用编译器）
- **铁律**：非标铁皮斗/溜槽每个项目都完全不同，**绝不复用旧项目写死坐标**，且已全面切换为 `text-to-cad` (`build123d` / OCCT)，零 CadQuery 依赖！
- 先用 `chem-bim-cad-intake/scripts/stream_dxf_inspect.py` 与 `render_dxf_crops.py` 遍历新项目工艺总图全部剖面，登记**所有绿色自制非标件**：
  - 上下料斜溜槽、穿楼板矩形溜槽（配穿板防漏套环 `slab_zs`）；
  - 斗提机顶头罩/受料罩（`head_hoods`）、顶部带钢格栅的下料漏斗（`top_gratings`）；
  - 筛下大漏斗（配中间加强筋 `stiffener_segs`）、三通分料箱 + 电动执行器（`diverter_valves`）、缓冲仓 + 手动/气动插板阀（`slide_gates`）。
- 严格遵循 [chutes_and_tieins_sop.md](references/chutes_and_tieins_sop.md) 的剖面坐标换算方法，把新项目实测折点坐标写成声明式 `<project>/chutes_spec.json`（用 `--print-schema` 查看字段格式），直接用主 `python` 运行（内部自动调用 `text-to-cad` `build123d` 缓存内核）：
  ```powershell
  python "<plugin>/skills/chem-bim-chutes-tieins/scripts/build_custom_chutes.py" --spec "<project/chutes_spec.json>" --out-dir "<output/cadquery_parts/_masters>"
  ```
- 一键导出全套非标溜槽多材质 OpenCASCADE `.step` + 标准 Y-up PBR `.glb` + manifest，并自动校验 `all_valid=True`。

### 2. NWD 管道接口单法兰法向校准
- 运行 `recalibrate_brep_tieins_and_chutes(raw, cq_dir)` 与 `validate_structural_model(model)`：
  - 每个 NWD 管口只生成一个与管道实际轴线严格垂直的**单片标准螺栓法兰**，彻底杜绝多片扇叶状乱法兰；
  - 验收指标：`is_valid=True, errors=0, warnings=0`，管口最大间隙 `max_gap_mm < 10.0mm`。

### 3. 150mm 稠密三角面碰撞清零审计（核心防漏检）
- 直接用主 `python` 运行纯 numpy Möller–Trumbore 射线法脚本（不依赖缺失的 `rtree`，也无需 `.venv-cq`）：
  ```powershell
  python "<plugin>/skills/chem-bim-chutes-tieins/scripts/dense_clash_audit.py" `
    --structural-json "<output/master_v1.structural.json>" `
    --targets "CHUTE_*,<关键输送机位号>" `
    --spacing 150
  ```
- 对穿隔墙、穿楼板洞口的输送机/溜槽，附加 `--opening-check` JSON 文件核验截面边界严格落入洞口区间内并留正余量。
- **验收标准**：所有非对接设备对碰撞点 `== 0`；溜槽与上下游主机仅允许在进/出料法兰或头罩口处局部贴合，筒体中段碰撞必须为 `0`。

### 4. 灰设备 + 绿溜槽多视角 QA 视觉复检
- 运行渲染脚本生成多视角拼图（也可直接用 `cad glb snapshot --preview` 渲单件工作室高清图），并调用 `read_file` 肉眼逐格核对：
  ```powershell
  python "<plugin>/skills/chem-bim-chutes-tieins/scripts/render_chute_qa.py" `
    --structural-json "<output/master_v1.structural.json>" `
    --groups-json "<qa_groups.json>" `
    --out "<qa_process_chutes.png>"
  ```
- 发现哪怕局部法兰边唇或支腿微擦，立即调站位坐标/`head_cantilever_mm`/`tire_fracs` → 重导出 → 重跑稠密审计与渲染，直到全部清零。
