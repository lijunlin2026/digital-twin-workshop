# 08 WBS 与项目计划



> 项目：**数字孪生车间 —— 路径规划**（ezdxf + MQTT + A* + 仪表板）

> 课程：职业本科《智能制造工程技术》期末综合项目

> 周期：10 天 ｜ 工时预算：18–20 h ｜ 小组规模：4 个角色（每人 4 h）



![WBS 工作分解结构图](wbs.png)



> 上图为 WBS 工作分解结构图（可直接作为"项目计划——WBS 截图"提交，原图见 `Documentation/wbs.png`）。



---



## 1. 角色分工表（4 个角色 · 各 4 h）



| 角色 | 成员 | 工时 | 核心职责 | 主要交付物 |

|---|---|---|---|---|

| **组长 / 架构师** | 李俊霖 | 4 h | 仓库管理、模块接口设计、集成测试；进度跟踪与答辩组织 | GitHub 仓库与 Project 看板、`Documentation/01_interface_spec.md`、`config.py`、`run_demo.py`、`Python_Scripts/tests/test_offline.py`、集成测试记录 |

| **CAD 建模负责人** | 张礼鸿 | 4 h | AutoCAD 建模、pyautocad 脚本调试；图层规范与 DXF 导出；栅格地图验证 | `CAD_Models/workshop.dxf`、`Python_Scripts/pyautocad_draw_workshop.py`、CAD 图层规范说明、`Output_Data/build/map_preview.png` 验证记录 |

| **Python 开发负责人** | 吕正辉 杨景鸿 | 4 h | 使用 opencode 生成并调试 Python 脚本（栅格地图、A*、MQTT 通信、仿真小车、仪表板、一键演示） | `grid_map.py`、`astar.py`、`mqtt_client.py`、`agv_sim.py`、`app.py`、`run_demo.py`、调试记录与性能数据 |

| **文档 / 展示负责人** | 陈浩东 | 4 h | README 编写、测试日志与测试报告整理、答辩 PPT 制作、演示视频录制 | `README.md`、`Documentation/03_test_report_template.md`、`Documentation/05_user_manual.md`、`Documentation/06_environment_setup.md`、答辩 PPT、演示视频 |



> 说明：4 个角色各 4 h，合计 **16 h**；另安排 **2–4 h 联调机动**（全组共同参与，用于联调返工、交叉验收和答辩彩排），总计 **18–20 h**，与题目给定工时预算一致。

> 角色是"分工"，不是"分家"：每个角色在自己模块完成后，都要帮下一环节联调；组长负责保证五个模块能拼起来。



---



## 2. WBS 任务分解表（15 个任务）



| WBS 编号 | 任务名称 | 负责人 | 工时 (h) | 交付物 / 完成标准 | 里程碑 |

|---|---|---|---|---:|---|

| **1.1** | 需求分析与技术选型（ezdxf / MQTT / A* / tkinter） | 组长 / 架构师 | 0.5 | 需求清单 5 条、技术栈确定 | M1 |

| **1.2** | 创建 GitHub 仓库、README、Project 看板，完成角色分工表并邀请组员 | 组长 / 架构师 | 0.5 | 仓库链接可访问、看板有任务卡片、组员已加入 | M1 |

| **1.3** | 模块接口设计并冻结接口文档（主题、字段、函数签名、坐标约定） | 组长 / 架构师 | 1.0 | `Documentation/01_interface_spec.md` v1.0，全员确认不再变更 | M1 |

| **1.4** | 车间布局设计与 AutoCAD 建模（按 WALL / EQUIPMENT / PILLAR / CHARGER / ANNO 图层规范） | CAD 建模负责人 | 1.5 | 24 m × 14 m 车间平面图（`workshop.dwg` / `CAD_Models/workshop.dxf`） | M1 |

| **2.1** | pyautocad 自动化建模 / 标注脚本编写与调试 | CAD 建模负责人 | 1.0 | `Python_Scripts/pyautocad_draw_workshop.py` 可在 AutoCAD 中一键生成车间平面图 | M2 |

| **2.2** | DXF 导出校验与栅格地图验证（`grid_map.py`，调 `--res` / `--inflate`） | CAD 建模负责人 | 1.5 | `Output_Data/build/map_preview.png` 与图纸一致，自由区 / 障碍区合理 | M2 |

| **2.3** | 使用 opencode 生成 Python 核心脚本（栅格地图、A*、MQTT、仿真小车、仪表板、一键演示） | Python 开发负责人 | 1.5 | 全部 `.py` 初版可运行，单个模块能独立跑通 | M2 |

| **2.4** | 调试 Python 脚本并编写离线测试（`Python_Scripts/tests/test_offline.py`） | Python 开发负责人 | 1.5 | 16 项离线测试全部通过（16 通过 / 0 失败） | M2 |

| **2.5** | 编写 README、用户手册与安装部署文档 | 文档 / 展示负责人 | 1.0 | `README.md`、`Documentation/05_user_manual.md`、`Documentation/06_environment_setup.md`、`Documentation/07_software_install_guide.md` | M2 |

| **3.1** | MQTT 真机联调与性能优化（真实 Mosquitto、`--selftest`、上报频率与异常处理） | Python 开发负责人 | 1.0 | 端到端延迟、上报频率、路径长度等实测数据（写入测试报告） | M3 |

| **3.2** | 集成联调与问题跟踪（`run_demo.py` 一键演示、主持两次联调） | 组长 / 架构师 | 1.5 | 点地图 → 小车绕障 → 到达 → 轨迹与日志出现，问题清单闭环 | M3 |

| **3.3** | 整理测试日志与测试报告（用例、实测数据、缺陷与修复记录） | 文档 / 展示负责人 | 1.0 | `Documentation/03_test_report_template.md` 填写完整、测试日志可追溯 | M3 |

| **4.1** | 验收检查与答辩组织（交叉验收：每人亲手跑一次 `run_demo.py`） | 组长 / 架构师 | 0.5 | 验收自检清单全部打勾、彩排 2 遍 | M4 |

| **4.2** | 答辩 PPT 制作（架构图、数据表、分工表、踩坑记录） | 文档 / 展示负责人 | 1.0 | `Documentation/04_defense_ppt_outline.md` 扩展为正式答辩 PPT | M4 |

| **4.3** | 演示视频录制与项目计划材料提交（仓库链接 + WBS 截图 + 角色分工表） | 文档 / 展示负责人 | 1.0 | 演示视频（U 盘 + 网盘备份）、项目计划提交材料 | M4 |



---



## 3. 里程碑计划（4 个里程碑）



| 里程碑 | 名称 | 时间 | 包含任务 | 验收标准（完成标志） |

|---|---|---|---|---|

| **M1** | 立项与方案冻结 | D1–D3 | 1.1 – 1.4 | GitHub 仓库、Project 看板、角色分工表就绪；`Documentation/01_interface_spec.md` v1.0 全员评审通过；AutoCAD 车间平面图完成 |

| **M2** | 各模块独立跑通 | D4–D7 | 2.1 – 2.5 | 每个角色都能独立运行自己的模块：CAD 出图、栅格地图正确、A* 出路径、MQTT 能收发、仪表板能显示；16 项离线测试全绿 |

| **M3** | 全链路联调通过 | D8–D9 | 3.1 – 3.3 | `python Python_Scripts\run_demo.py` 一键启动成功；点地图 → 小车绕开设备到达目标 → 状态 5 Hz 回传 → 仪表板轨迹正确；测试报告实测数据完整 |

| **M4** | 验收与答辩交付 | D10 | 4.1 – 4.3 | 交叉验收通过；答辩 PPT 与演示视频完成并备份；提交仓库链接 + WBS 截图 + 角色分工表 |



```mermaid

gantt

    title 数字孪生车间路径规划 —— 项目进度（D1–D10）

    dateFormat  X

    axisFormat  D%d

    需求分析与仓库搭建 (1.1-1.2)      :done, t1, 1, 2

    接口设计冻结 (1.3)                :done, t2, 2, 3

    AutoCAD 建模 (1.4)                :done, t3, 2, 4

    pyautocad 脚本调试 (2.1)          :active, t4, 4, 5

    栅格地图验证 (2.2)                :t5, 5, 6

    opencode 生成 Python 脚本 (2.3)   :t6, 4, 6

    脚本调试与离线测试 (2.4)          :t7, 6, 7

    README 与文档 (2.5)               :t8, 5, 7

    MQTT 联调与优化 (3.1)             :t9, 8, 9

    集成联调与问题跟踪 (3.2)          :crit, t10, 8, 9

    测试报告与日志 (3.3)              :t11, 8, 9

    验收与答辩组织 (4.1)              :t12, 10, 11

    答辩 PPT 与视频 (4.2-4.3)         :t13, 10, 11

    section 里程碑

    M1 立项与方案冻结                 :milestone, m1, 3, 0

    M2 各模块独立跑通                 :milestone, m2, 7, 0

    M3 全链路联调通过                 :milestone, m3, 9, 0

    M4 验收与答辩交付                 :milestone, m4, 10, 0

```



---



## 4. 关键路径与依赖关系



```

1.1 ─► 1.2 ─► 1.3 ─► 2.3 ─► 2.4 ─► 3.1 ─► 3.2 ─► 4.1 ─► 4.3

          │        │

          ▼        ▼

         1.4 ─► 2.1 ─► 2.2 ─────────────► 3.2

                           2.5 ─► 3.3 ───► 4.2

```



| 依赖 | 说明 | 交接物 |

|---|---|---|

| 1.3 → 2.1 / 2.3 | 接口冻结后各模块才能并行开发 | `Documentation/01_interface_spec.md`（topic、字段、函数签名） |

| 1.4 → 2.2 → 2.3 | CAD 图纸 → 栅格地图 → A* 规划 | `CAD_Models/workshop.dxf`、`Output_Data/build/grid.npz`、`Output_Data/build/map_meta.json` |

| 2.3 → 2.4 | 脚本生成后再做离线测试 | `Python_Scripts/tests/test_offline.py` 16 项断言 |

| 2.4 + 2.2 → 3.1 / 3.2 | 单模块通过后才能做全链路联调 | 真实 Mosquitto + `run_demo.py` |

| 3.x → 4.x | 联调通过后再做验收、答辩和交付 | 测试报告、PPT、演示视频、提交材料 |



> 关键路径：**1.1 → 1.2 → 1.3 → 2.3 → 2.4 → 3.1 → 3.2 → 4.1 → 4.3**。

> 关键路径上的任何一个任务延期，都会直接推迟最终交付，组长需要每天关注。



---



## 5. 工时汇总与核对



| 角色 | 任务 | 工时合计 |

|---|---|---:|

| 组长 / 架构师 | 1.1 (0.5) + 1.2 (0.5) + 1.3 (1.0) + 3.2 (1.5) + 4.1 (0.5) | **4.0 h** |

| CAD 建模负责人 | 1.4 (1.5) + 2.1 (1.0) + 2.2 (1.5) | **4.0 h** |

| Python 开发负责人 | 2.3 (1.5) + 2.4 (1.5) + 3.1 (1.0) | **4.0 h** |

| 文档 / 展示负责人 | 2.5 (1.0) + 3.3 (1.0) + 4.2 (1.0) + 4.3 (1.0) | **4.0 h** |

| 联调机动（全组） | 返工修复、交叉验收、答辩彩排 | **2–4 h** |

| **合计** | 15 个任务 + 机动缓冲 | **18–20 h** |



---



## 6. GitHub 仓库与 Project 看板约定



- **仓库结构**：仓库名 `Capstone_GroupX`；根目录 `README.md`（项目说明 + 角色分工 + 快速开始）与启动脚本；四个标准目录：`CAD_Models/`（图纸）、`Python_Scripts/`（全部脚本，含 `parts/`、`tests/`）、`Output_Data/`（JSON/CSV/PNG 产物）、`Documentation/`（README、PromptLog、接口、计划、测试、手册）。

- **Project 看板**：<https://github.com/users/lijunlin2026/projects/1>（公开），列为 `待办 Todo` → `进行中 In Progress` → `已完成 Done`，自定义字段 `工时(h)`。

- **任务卡片**：每个 WBS 任务对应一张 Issue（标题带 WBS 编号，如 `[1.3] 模块接口设计并冻结接口文档…`），标签为角色（`role:组长`、`role:CAD`、`role:Python`、`role:文档`）和里程碑（`M1`–`M4`），看板 15 张卡片已全部建立。

- **里程碑**：GitHub 仓库 `Issues → Milestones` 中已建立 4 个里程碑（M1–M4）。

- **提交规约**：`git commit -m "类型: 说明"`（如 `feat: 新增 A* 路径规划`、`docs: 更新测试报告`）；每天至少提交一次，禁止只放在自己电脑上。

- **组员加入**：组长在仓库 `Settings → Collaborators` 输入组员 GitHub 用户名邀请，组员在邮箱或 GitHub 通知里点接受。



---



## 7. 风险与预案



| 风险 | 概率 | 影响 | 预案 |

|---|---|---|---|

| 拿不到真实车间图纸 | 高 | 地图模块停摆 | 用 `Python_Scripts/make_sample_dxf.py` / pyautocad 脚本生成 24 m × 14 m 示例车间，先跑通再替换 |

| 组员电脑无法用 AutoCAD / pyautocad | 中 | CAD 脚本无法调试 | 图纸已附 `CAD_Models/workshop.dxf`；pyautocad 脚本可在有 AutoCAD 的机器上运行，其他机器用 ezdxf 版本 |

| Mosquitto 装不上 / 实验室没网 | 中 | 通信模块无法演示 | 备选公共 broker（`broker.emqx.io`）或提前录屏 |

| 联调时互相等待 | 高 | 进度整体滑坡 | D3 冻结接口，各角色先用自己的 Mock 数据开发 |

| 只有一个人会跑全流程 | 高 | 答辩换人就崩 | D9 交叉验收：每人亲手跑一次 `run_demo.py` |

| 联调问题返工 | 中 | 超出 16 h | 预留 2–4 h 联调机动，问题清单当天闭环 |



---



## 8. 项目计划提交清单



- [x] GitHub 仓库链接：<https://github.com/lijunlin2026/Capstone_GroupX>

- [x] GitHub Project 看板：<https://github.com/users/lijunlin2026/projects/1>（公开，15 张任务卡片 + 4 个里程碑）

- [x] WBS 截图：`Documentation/wbs.png`（本文件顶部已嵌入）

- [x] 角色分工表：本文件第 1 节 / README 第 5 节

- [x] WBS 任务表（15 个任务）、里程碑（4 个）、工时估算：本文件第 2–5 节

- [x] 项目计划文档：`Documentation/08_wbs_and_project_plan.md`（本文件）

- [ ] 邀请组员加入仓库（待组员 GitHub 用户名确定后由组长在 `Settings → Collaborators` 完成）



> 生成/更新 WBS 图的脚本：`Python_Scripts/make_wbs_png.py`（运行 `python Python_Scripts/make_wbs_png.py` 即可重新生成 `Documentation/wbs.png`）。

