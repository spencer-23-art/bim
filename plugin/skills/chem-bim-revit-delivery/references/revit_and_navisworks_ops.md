# Revit 2027 桥接运维、增量同步与 Navisworks 排障手册

## 一、Revit 2027 HTTP Bridge 端点速查（`http://127.0.0.1:48890`）

> 所有请求必须绕过系统代理：`httpx.Client(trust_env=False, timeout=300.0)`。

| 端点 | 方法 | 作用与关键校验 |
| :--- | :--- | :--- |
| `/health` | GET | 查 Revit 版本、`build_tag`、当前活动 `.rvt` 路径、各类构件数（**重点核 `connections == 0`**） |
| `/inspect_model` | GET | 返回已建构件的 `business_id`, `code`, `center_mm`, `width_mm`, `depth_mm`, `length_mm`, `family_name` |
| `/apply_batch` | POST | 按 `business_id` 幂等创建/更新；**注意**：仅改 `.step` 文件未改 JSON 元数据时会返回 `skipped`，须用 `revit_sync_safe.py` 强制删建 |
| `/delete_elements` | POST | `{"business_ids": [...]}` 删除指定构件（强刷重建前置步骤） |
| `/link_coordination_model` | POST | 挂载或重加载修改后的 `.nwd` 协调模型，保持 `preserve_colors: true` |
| `/create_discipline_views` | POST | 一键刷新 5 大专业三维视图（管线/设备/钢结构/混凝土/建筑）与对应视图样板及过滤器 |
| `/activate_3d_view` | POST | 切回 `BIM_AI_3D` 协调视图并设置 Fine + ShadingWithEdges |
| `/export_families` | POST | 将 CadQuery `.step` 批量转存为原生 `.rfa` 机械设备族（随后必清 `.000*.rfa` 备份） |
| `/save_document` | POST | `{"file_path": "...", "overwrite": true}` 原位保存 `.rvt` |

---

## 二、常见交付排障速查

### 1. 为什么 5 个专业视图都正常，但 `BIM_AI_3D` 缺东西或结构不对？
- **原因**：视图过滤器、临时隐藏或不同步的协调视图配置导致；部分斜坡瓦片若错误建成 Floor 也会在建筑视图中隐身。
- **处理**：确保斜屋面瓦归属 Roof 类别，同步完毕统一调 `/create_discipline_views` + `/activate_3d_view` 重刷全部视图配置。

### 2. 为什么修改了 CadQuery 模型并 `/apply_batch`，Revit 里看还是旧样子？
- **原因**：`payload_hash` 仅对 JSON 字段做摘要，未把 `.step` 文件二进制内容纳入哈希，因此插件判定未变化直接 `skipped`。
- **处理**：始终通过 `scripts/revit_sync_safe.py` 同步；脚本自动追踪每台设备所有 `.step` 的 SHA256，检测到变更自动先 `/delete_elements` 再 `/apply_batch`，并在结束后通过 `/inspect_model` 核对实测三维包络尺寸。

### 3. 本机访问 `127.0.0.1:48890` 或 `127.0.0.1:8088` 返回 `503 Service Unavailable`
- **原因**：Windows 开启了系统代理，`httpx` / `requests` / `urllib` 默认把 `127.0.0.1` 流量发去了代理端口。
- **处理**：一律设置 `httpx.Client(trust_env=False)` 或 `urllib.request.ProxyHandler({})`。

### 4. Navisworks Manage 2027 打开 `.rvt` 弹窗“无法打开或不可用”
- **排障顺序**（不要盲目怀疑 `.rvt` 损坏）：
  1. 先查 `%LOCALAPPDATA%\Autodesk\Interoperability Engine Manager\Logs\adsk_hive_mt\adsk_hive_host_*.log` 最新日志；
  2. 若看到 `Fail to initialize ODIS SDK` / `ErrorMsg: 41 The ODIS is not available (ODISUnAvailable)`，说明注册表键 `HKLM\SOFTWARE\Autodesk\ODIS`（值 `ODISSDKLocation = C:\Program Files\Autodesk\AdODIS\V1`）被系统清理工具或 Autodesk Access 异常更新删掉；
  3. 同步检查 `.rvt` 同目录下是否残留旧日期的 `.nwc` 缓存，以及后台是否挂着旧 `Roamer.exe` 进程；
  4. 运行 `scripts/check_navisworks_odis.py --rvt "<path>" --fix` 一键修复注册表、删除过期 `.nwc`、清理残留 `Roamer.exe`，重新打开 Navisworks 即可。
- **效率建议**：频繁向 Navisworks 交付时，安装官方免费 **Navisworks 2027 NWC Export Utility**，直接从 Revit 导出 `.nwc`，跳过 Hive/ODIS 后台转换。
