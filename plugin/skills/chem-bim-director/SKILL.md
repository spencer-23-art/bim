---
name: chem-bim-director
description: 化工与造粒塔全专业 BIM 建模总控入口与路由调度。在启动新的化工厂/高塔复合肥 BIM 项目、选定分阶段 Skill、执行开工环境与图纸体检、规划人工确认闸门，或从 GitHub 仓库跨电脑迁移部署时触发（Triggers: "化工BIM", "造粒塔建模", "化工厂三维", "化学工业厂房", "开始BIM项目", "chemical plant bim", "prilling tower bim"）。
---

# Chemical Plant BIM Director（全流程总控）

收到化工/造粒塔 BIM 项目请求后，严格按 **Step 0 → Step 6** 依次调度对应子 Skill。不得跳过环境体检、不得跳过图纸清单盘点、不得绕开 3 个强制人工确认闸门。

## 一、平台底座定位（跨电脑通用）

执行任何脚本前，按以下顺序定位仓库底座根目录 `$PLATFORM_ROOT`：
1. 读取本插件同级目录下 `platform_root.json` 中的 `repo_root` / `rfa_library` / `maiyulao_cad_exe` / `cad_cli`；
2. 若不存在，读取环境变量 `BIM_AI_PLATFORM_ROOT`；
3. 均未设置时，先引导用户运行仓库根目录 `.\bootstrap.ps1` 或在工作区指定路径。

## 二、开机第一件事：环境与图纸体检

1. 运行体检脚本确认主 Python（含 150mm 碰撞依赖）、`maiyulao-cad` 2D 引擎、`text-to-cad` (`cad` + `build123d`) 3D 引擎、Revit 2027 桥接、可选 AutoCAD/ODA 兜底、91 族库与 Navisworks ODIS 注册表状态：
   ```powershell
   python "<plugin>/skills/chem-bim-director/scripts/preflight_env.py" --workspace "<项目目录>"
   ```
2. 向用户一次性确认 **开工 5 问**（完整清单见 [project_intake_checklist.md](references/project_intake_checklist.md)）：
   - 是否确认为**单文件总装 `.rvt`**；
   - 可见范围确认（埋地基础不要，地坑/地下室可见空间保留）；
   - 存在多份 `.nwd` 时，确认哪一份是本项目真实管线（保留原色）及是否已隐藏多余构件；
   - 外立面特征确认（造粒塔雪白+红带+Logo、外走道全包铝镁锰瓦或护栏、是否保留行车/吊车梁）；
   - 图纸目录分专业核对表（缺哪些厂家详图或最新变更版）。

## 三、全流程 Skill 路由表

| 阶段 | 触发条件 / 任务 | 调用子 Skill | 核心产物与验证指标 |
| :--- | :--- | :--- | :--- |
| **Step 1** | 双引擎直读 DWG（`maiyulao-cad` 拆图框/AEC审图/Diff + 大 DXF 流式兜底）、NWD 提取对齐 | `chem-bim-cad-intake` | 分图框 JPG、AEC 轴网门窗清单、绿色铁皮斗表、NWD 世界坐标差 `< 2mm` |
| **Step 2** | 造粒塔（圆+方+收料盘+外走道+涂装）、投料地坑、混凝土框架 | `chem-bim-civil-tower` | 壁厚下厚上薄、层数+半层准确、楼梯无悬空/反向、洞口留空 |
| **Step 3** | 钢结构厂房、门窗、围护瓦、室内天沟落水管、真实配色 | `chem-bim-steel-plant` | 柱间撑/系杆/隅撑/檩条齐全、`connections=0`、斜面瓦为 Roof、全真实材质 |
| **Step 4** | 已有 91 族库按中文名复用 + 全部新建/改尺寸/非标设备用 `text-to-cad` (`build123d`) 建模与导出 RFA | `chem-bim-equipment-cq` | `all_valid=True`、3类基础不混用、无旧 `pipe_sweep` 浮件、RFA 无备份残留 |
| **Step 5** | 工艺绿色自制铁皮斗/溜槽、法兰对接、150mm 稠密碰撞清零 | `chem-bim-chutes-tieins` | 全部 `col=3` 溜槽覆盖、`max_gap_mm < 10`、非对接碰撞 `= 0`、6 视角 QA 图 |
| **Step 6** | Revit 防跳过同步、5 专业视图、8088 工作台、Navisworks 交付 | `chem-bim-revit-delivery` | `.step` SHA256 强制同步、`failed=0`、`connections=0`、ODIS 正常 |

## 四、三大强制人工确认闸门（Gate）

每次到达闸门节点，**必须暂停推进下一阶段**，输出实测截图与清单让用户拍板：

1. **Gate 1（土建 + 钢结构 + NWD 对齐定稿）**：确认造粒塔层数/收料盘/外走道、地坑负标高与入口、框架楼梯栏杆、厂房门窗与天沟、NWD 管线合模无误，且无行车/梁冲突悬案。
2. **Gate 2（设备三清单 + 首台试点确认）**：列出「直接复用 91 族库」「有厂家详图需新画」「缺图需网搜确认外观」三张表；缺图部分由用户拍板后再建。
3. **Gate 3（溜槽 + 150mm 稠密碰撞清零验收）**：展示全厂 `dense_clash_audit.py` 归零报告与 `render_chute_qa.py` 多视角图，确认后再执行最终 Revit 同步保存与 Navisworks 检查。

## 五、参考规范与红线黑名单

- 每次进入新专业建模前，务必对照 [pitfall_blacklist.md](references/pitfall_blacklist.md) 逐项避坑（汇集 42 条实战血泪错点：包括 17 项易漏认图纸特征、设备反装/基础穿模、顶点碰撞盲区、C# `payload_hash` 假同步与 Navisworks `Error 41`）。
