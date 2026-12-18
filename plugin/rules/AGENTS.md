# Chemical Plant BIM 全局工程红线（启用插件期间常驻生效）

1. **单文件总装原则**：一个项目只建**一个总装 `.rvt`**（涵盖造粒塔、投料地坑、厂房钢结构、混凝土框架、建筑围护、设备、工艺溜槽及 NWD 管线），禁止拆成多份零散 `.rvt`。
2. **图纸冲突与缺失先问不猜**：遇到图纸前后矛盾（如行车梁高度冲突、现浇梁割除）、缺少厂家详图、外立面涂装/Logo/围护材质未明，**禁止擅自脑补**，必须先截图或标出 CAD 实测坐标向用户确认后再动手。
3. **强制三大确认闸门**：
   - Gate 1：土建（造粒塔+地坑+框架）+ 钢结构 + NWD 坐标对齐并经用户确认，再开始设备；
   - Gate 2：输出“91族库可复用 / 有厂家详图需新画 / 无详图需确认”三清单，经用户确认后再建模；
   - Gate 3：全厂 150mm 稠密三角面非对接碰撞清零 + 6 视角 QA 图确认，再交付最终 `.rvt`。
4. **跳过低效弯路 + 已有91族库按中文名复用 + 新非标/缺族设备优先用 `text-to-cad`**：
   - 严禁使用简模白块或 Blender 三角网格替代化工设备；所有设备统一输出 OpenCASCADE 真 BRep（`.step` + `.glb`）。
   - 跨项目复用已有 91 族库时，**必须按中文设备名称 + 工艺类型 + 关键尺寸匹配**（调用 `match_equipment_library.py`），绝不按旧项目位号硬匹配；已有族库及参数化 CadQuery 模型保持不变。
   - 一旦遇到**非标设备或 91 族库缺失的新设备**，**改用 `text-to-cad`（`build123d` + OCCT、`cad` CLI 实时 3D 预览 + DFM/FEA）**建模，经 `export_b123d_to_master.py` 导出 `.step` + `.glb` 与多材质 manifest，无缝接入 Revit 2027 同步与 RFA 族库。
5. **严禁自动批量放钢结构节点**：自动猜测连接节点极易飘满天；默认保持 `connections == 0`，仅按实测交点且经用户确认时才逐一放置。
6. **双引擎读图铁律（严禁大 DXF 全量入内存）**：优先调用 `maiyulao-cad`（MCP `chemical-plant-bim-cad` 或 `smart_cad_intake.py`，本机已有直接复用、本机缺失自动从 GitHub Release 下载）免 AutoCAD 直读 `.dwg`、自动拆图框渲染、AEC 轴网/门窗/标注审图与版本 Diff；一旦遇到含 `MINSERT`/深层嵌套块炸弹触发 `RESOURCE_LIMIT`（如 200MB 工艺总图）或需专项提取 `col=3` 绿色铁皮斗时，无缝切换 Tier 2 流式 DXF 解析（`stream_dxf_inspect.py` + `render_dxf_crops.py`），绝不使用 `ezdxf.readfile()` 读超过 50 MB 的 DXF。
7. **工艺图绿色自制铁皮斗 100% 按新图现算现建**：不同项目的非标铁皮斗/溜槽几何与坐标全部不同，**严禁复用或照搬旧项目溜槽坐标**；必须逐一扫描新项目工艺图所有 `col=3`（绿色）实体与剖面（如 `A-A`~`N-N`），输出新项目专属 `chutes_spec.json`，再调用通用编译器 `build_custom_chutes.py` 现算生成全部铁皮斗/三通分料/缓冲仓/插板阀 BRep。
8. **禁止仅做顶点级碰撞检查**：矩形渐变溜槽顶点只在两端面，中段斜切设备会被漏报；必须执行 `spacing <= 150mm` 稠密三角面采样 + 射线法检验。
9. **三环境与路径解耦**：
   - `text-to-cad` / `build123d`（新非标/缺族设备）：优先用本机 `cad` CLI（`uv tool install cad` 独立隔离环境，不污染 `.venv-cq`）或独立 `.venv-b123d`。
   - CadQuery / trimesh（已有 91 族库模型、通用溜槽编译器与 150mm 碰撞审计）：运行 `.venv-cq/Scripts/python.exe`（严禁调用依赖 `rtree` 的 `mesh.contains()`，必须用纯 numpy Möller-Trumbore 射线法）。
   - Pydantic / Revit HTTP 桥接：运行系统 `python` + `PYTHONPATH=<repo>/engine/src`，且调用 `master_assembler` 前先 `import bim_ai_studio.cad`。
10. **本地桥接防错与文档保护**：
    - 访问 `http://127.0.0.1:48890` 与 `http://127.0.0.1:8088` **必须**设 `httpx.Client(trust_env=False)` / `urllib.request.ProxyHandler({})` 绕过系统代理；
    - 设备更新后若 `.step` 文件内容变了而 JSON 元数据哈希未变，同步前必须先 `/delete_elements` 再 `/apply_batch`；
    - **绝不**杀 `Revit.exe`、**绝不**在 Revit 运行时重编译替换 addin DLL。
