---
name: chem-bim-cad-intake
description: 化工施工图 DWG/DXF 流式解析、多专业图纸防漏认核验、高清切片渲染与 Navisworks NWD 管线坐标提取对齐。在接收新项目的 DWG/DXF/NWD 图纸、转换 DXF、提取设备表与绿色自制铁皮斗、裁剪剖面大样图，或排查“图纸没识别出来/看错方向标高”时触发（Triggers: "解析图纸", "转换DXF", "读取工艺图", "NWD提取", "坐标对齐", "剖面核对", "stream dxf", "cad intake"）。
---

# Chemical Plant CAD Intake（图纸防漏认与坐标对齐 SOP）

核心目标：**一次性把全部图纸里的结构、设备、预留洞口、爬梯护栏、天沟落水管和绿色工艺连接件全部揪出来**，杜绝“做到第 10 轮才发现图上有某个半层/某圈钢构/某个设备或绿色铁皮斗”。

## 一、标准执行流

### 1. DWG 批量转 DXF
- 严禁直接读二进制 DWG，统一用 `bim_ai_studio.cad.converter.convert_dwg_to_dxf(...)`（优先 `accoreconsole.exe`，无 AutoCAD 时自动回退 `ODAFileConverter.exe`）。
- 缓存目录统一放工作区 `.cache/dxf/`（绝不提交 Git）。

### 2. 流式扫描百兆级 DXF（严禁 `ezdxf.readfile()` 爆内存）
- 凡 `> 50 MB` 的总图/工艺 DXF，运行本 Skill 自带流式索引器：
  ```powershell
  python "<plugin>/skills/chem-bim-cad-intake/scripts/stream_dxf_inspect.py" "<path/to/drawing.dxf>" --tags-regex "(L|M|V|W|R|T|D|E|C|P|A)\d{5}" --out "<cache/dxf_index.json>"
  ```
- 脚本一次遍历统计：全部图层与实体计数、**绿色实体（`col=3`）分布**、设备位号与剖面文字（`A-A`~`N-N`）世界坐标、图框中心聚类。

### 3. 剖面与平面高精度渲染核对（以图核图）
- 用流式渲染脚本生成暗底高清 PNG 切片，直接调用 `read_file` 肉眼复核关键区：
  ```powershell
  python "<plugin>/skills/chem-bim-cad-intake/scripts/render_dxf_crops.py" "<path/to/drawing.dxf>" --tag "L10126" --pad 15000 --out "<cache/crop_L10126.png>"
  ```
- 支持 `--highlight-green` 加粗绿色工艺连接线（`col=3`），以及指定 `--bbox x0,y0,x1,y1` 精切剖面大样图。

### 4. NWD 管道提取与世界坐标对齐
- 先请用户在多个 `.nwd` 中确认唯一的目标项目文件，调用 `bim_ai_studio.cad.nwd_extractor` 提取管段中心线、外径、材质色值与接管端面；
- 用主厂房轴线交点/造粒塔中心作为基准，验证图纸坐标系与 NWD 坐标系偏差 `< 2mm`，建立统一**工程世界坐标系（mm）**。

## 二、防漏认硬性规定（每次开新图必逐项对照）

详细图纸判读矩阵与 17 条常见漏认/误认纠偏表见 [drawing_reading_rules.md](references/drawing_reading_rules.md)，开始建模前必须完成：
1. **平面 + 剖面 + 附注 + 大样四方互证**：严禁仅凭平面图猜设备朝向（`yaw`）、标高或楼层高度；
2. **设备台账销号制度**：从工艺总图设备表列出所有设备位号，建立 100% 追踪清单（建完一个销一个，禁止遗漏如 `L10105` 等副机或附属设备）；
3. **绿色图层（`col=3`）专项排查**：把所有工艺剖面里的绿色连线（自制铁皮斗/溜槽/三通/缓冲仓/插板阀）全部登记入表。
