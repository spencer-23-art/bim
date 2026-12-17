---
name: chem-bim-revit-delivery
description: Revit 2027 原生增量同步（含 `.step` SHA256 防跳过强刷）、5 专业三维视图与样板刷新、`BIM_AI_3D` 一致性核验、Web 8088 预览工作台与 Navisworks 2027 验收（含 ODIS Error 41 注册表与过期 `.nwc` 修复）。当用户需要同步模型到 Revit、解决更新被跳过、新建专业视图、启动 8088 工作台、保存交付 `.rvt` 或解决 Navisworks 打开 `.rvt` 报错时触发（Triggers: "同步Revit", "专业视图", "视图样板", "8088端口", "保存rvt", "Navisworks报错", "ODIS", "revit delivery"）。
---

# Revit 2027 Safe Sync, Discipline Views & Navisworks Delivery

**绝对红线**：绝不杀正在运行的 `Revit.exe`；绝不在 Revit 打开时重编译替换 addin DLL；全部本地 HTTP 请求强制 `trust_env=False`（绕过系统代理防止 503）。

## 一、防跳过增量同步 SOP（解决 C# `payload_hash` 假更新大坑）

- **问题根源**：只修改了磁盘上 `.step` 几何文件内容但未改动 JSON 元数据时，Revit 插件的 `payload_hash` 与库内缓存相同，会静默返回 `skipped`，导致 Revit 里仍是旧模型。
- **标准做法**：统一调用本 Skill 的安全同步脚本（自动计算每台目标设备所有 `.step` 文件内容 SHA256；若与本地 `.sync_state.json` 不一致或传入 `--force-recreate`，先 `/delete_elements` 再 `/apply_batch` 重建，然后自动刷 5 专业视图、激活 `BIM_AI_3D`、保存 `.rvt` 并核验 `/health` 与 `/inspect_model`）：
  ```powershell
  python "<plugin>/skills/chem-bim-revit-delivery/scripts/revit_sync_safe.py" `
    --structural-json "<output/master_v1.structural.json>" `
    --rvt-path "<output/总装.rvt>" `
    --codes "M10120,L10125,L10126,L10127,CHUTE_*"
  ```
- 支持 `--dry-run` 预检将要更新/强刷的清单与当前 Revit 活动文档。

## 二、5 大专业三维视图与 `BIM_AI_3D` 核验

同步后自动调用 `/create_discipline_views` 与 `/activate_3d_view`，确保生成并配置好：
- `3D-管线` (`VT-管线`)、`3D-设备` (`VT-设备`)、`3D-钢结构` (`VT-钢结构`)、`3D-混凝土` (`VT-混凝土`)、`3D-建筑` (`VT-建筑`)；
- 协调总览视图 `BIM_AI_3D`（`DetailLevel=Fine`, `DisplayStyle=ShadingWithEdges`, `Discipline=Coordination`），确保 `BIM_AI_3D` 与各专业视图内容完全一致、不缺构件；
- 最终核查 `/health`：**`connections == 0`**、`equipments` 数量吻合、`failed == 0`。

## 三、Web 8088 工作台与 Navisworks 2027 验收

1. **Web 工作台（8088）**：启动 uvicorn 工厂服务并在绕过代理前提下确认 `/` 与 `/api/projects` 均返回 HTTP `200`。
2. **Navisworks 2027 打开 `.rvt` 预检与排错**：
   - 运行 ODIS 检查脚本排查注册表 `HKLM\SOFTWARE\Autodesk\ODIS\ODISSDKLocation` 与过期 `.nwc`：
     ```powershell
     python "<plugin>/skills/chem-bim-revit-delivery/scripts/check_navisworks_odis.py" --rvt "<output/总装.rvt>"
     ```
   - 遇到 Navisworks 报“无法打开或不可用”（实质多为 Hive 日志 `Error 41: ODISUnAvailable`）时，加 `--fix` 一键补回注册表项并清理过期 `.nwc` 缓存（详见 [revit_and_navisworks_ops.md](references/revit_and_navisworks_ops.md)）。
