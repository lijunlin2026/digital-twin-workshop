# 数字孪生车间 —— 路径规划（ezdxf + MQTT + A* + 仪表板）



[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)

[![ezdxf](https://img.shields.io/badge/ezdxf-1.4.5-2F6F9F)](https://ezdxf.readthedocs.io/)

[![MQTT](https://img.shields.io/badge/MQTT-Mosquitto%202.x-660066?logo=eclipsemosquitto&logoColor=white)](https://mosquitto.org/)

[![Tests](https://img.shields.io/badge/离线测试-16%20通过%20%2F%200%20失败-2EA44F)](Python_Scripts/tests/test_offline.py)

[![Course](https://img.shields.io/badge/课程-智能制造工程技术%20期末项目-F59E0B)](Documentation/08_wbs_and_project_plan.md)



**GitHub 仓库地址**：<https://github.com/lijunlin2026/Capstone_GroupX>

> 仓库按课程「标准文件夹模板」整理为四个顶层目录：`CAD_Models/`、`Python_Scripts/`、`Output_Data/`、`Documentation/`。找不到文件时先看下方「4. 目录结构」或 [`Documentation/README.md`](Documentation/README.md)。



> 职业本科《智能制造工程技术》期末综合项目 · 小组作业

>

> 一句话说明：**在电脑里造一个"虚拟车间"，小车在里面自己找路走，走的过程实时显示在仪表板上。**

> 这就是题目里"数字空间可反向控制物理设备"的意思——仪表板下发目标，车执行，车把状态回传，形成一个闭环。



---



## 1. 项目演示



![程序正常运行截图](Documentation/screenshot_running.png)



- 仪表板（数字空间）：显示栅格地图、设备、小车位置与朝向、行驶轨迹、电量、状态表和日志。

- 用鼠标**点地图** → 下发目标 → 小车自动绕开设备走过去，轨迹实时画出来。

- 实测数据：离线测试 **16 通过 / 0 失败**；A* 单次规划路径约 **19.09 m**；MQTT 端到端延迟 **0.5–1.0 ms**；状态上报约 **4.6 Hz**。



---



## 2. 系统架构与数据流



```mermaid

flowchart LR

    DX[① 车间图纸 CAD_Models/workshop.dxf<br/>AutoCAD / ezdxf] --> GM[② grid_map.py<br/>栅格地图 0.2 m/格]

    GM --> AS[③ astar.py<br/>A* 八方向 + 视线剪枝]

    DB[⑤ 仪表板 app.py<br/>数字空间] -- "dtw/agv/{id}/cmd/goal" --> MQ[(④ MQTT 消息总线<br/>Mosquitto :1883)]

    MQ -- "cmd / mode" --> AGV[仿真小车 agv_sim.py<br/>物理设备]

    AGV --> AS

    AS -- 航点序列 --> AGV

    AGV -- "dtw/agv/{id}/state 5 Hz" --> MQ

    MQ -- state / event --> DB

```



| 步骤 | 方向 | 内容 | 负责角色 |

|---|---|---|---|

| 1 | 图纸 → 地图 | 读 DXF 的墙 / 设备，栅格化成 0.2 m/格的通行地图 | CAD 建模负责人 |

| 2 | 仪表板 → 小车 | `dtw/agv/agv01/cmd/goal {"x":..,"y":..}` | Python 开发负责人 |

| 3 | 小车内部 | 世界坐标 → 栅格 → A* → 视线剪枝 → 航点序列 | Python 开发负责人 |

| 4 | 小车 → 仪表板 | `dtw/agv/agv01/state {...}` 5 Hz 上报位姿 | Python 开发负责人 |

| 5 | 仪表板 | 画地图、轨迹、小车箭头、电量、日志 | Python 开发负责人 |



**核心模块**



| 模块 | 作用 | 关键技术 |

|---|---|---|

| `Python_Scripts/make_sample_dxf.py` | 生成 24 m × 14 m 示例车间图纸 `CAD_Models/workshop.dxf` | ezdxf；图层规范 WALL / EQUIPMENT / PILLAR / CHARGER / ANNO |
| `Python_Scripts/pyautocad_draw_workshop.py` | 在真实 AutoCAD 中一键画出同一张车间图（可选） | pyautocad（COM 自动化） |
| `Python_Scripts/grid_map.py` | DXF → 栅格地图 `Output_Data/build/grid.npz` + 预览图 | 0.2 m/格、障碍膨胀、封外部区域 |
| `Python_Scripts/astar.py` | 栅格 A* 寻路 + 视线剪枝 | 八方向、禁止贴角、octile 启发 |
| `Python_Scripts/mqtt_client.py` | MQTT 封装与自检 `--selftest` | paho-mqtt 2.x |
| `Python_Scripts/agv_sim.py` | 仿真小车：订阅指令、规划、行驶、5 Hz 上报 | 多进程、状态回传 |
| `Python_Scripts/app.py` | tkinter 仪表板（数字空间） | 实时地图、点击下发、轨迹、日志 |
| `Python_Scripts/run_demo.py` | 一键启动 2 台小车 + 仪表板 | 进程管理 |

| `Python_Scripts/tests/test_offline.py` | 离线自测（16 项断言） | 不联网、不装 MQTT 也能跑 |
| `Python_Scripts/tests/test_parts_offline.py` | 齿轮箱 2D/3D 与零件库离线测试（8 项） | 不打开 AutoCAD 也能跑 |

| `Python_Scripts/layout_generator.py` | 成员 A：7000×6000 mm 工厂布局 → DXF/预览/审计/数据/导航栅格 | ezdxf + matplotlib |

| `Python_Scripts/dxf_extractor.py` | 成员 A：DXF XDATA → `Output_Data/factory_data.json` + 提取审计 | 空间关联、确定性输出 |

| `Python_Scripts/cad_gateway.py` | 成员 A：DXF 读写、XDATA、空间查询、可选 DWG 导出 | ezdxf XDATA |

| `Python_Scripts/factory_map_adapter.py` | 成员 A 数据 → B/C/D 导航栅格（`Output_Data/build/factory/`） | `grid_map.build_map` |

| `Python_Scripts/factory_rules.py` / `domain_model.py` | 成员 A：规则阈值 / 工厂数据模型 | dataclass、规则校验 |

| `Python_Scripts/tests/verify_role_a.py` / `test_member_a_layout.py` | 成员 A 验收：20 项独立验收 + 6 项 pytest | 不打开 AutoCAD 也能跑 |



---



## 3. 快速开始



### 3.1 环境要求（只装一次）



| 软件 | 作用 | 下载地址 |

|---|---|---|

| **Python 3.10+**（本机 3.12） | 跑所有代码 | python.org |

| **VS Code** + 简体中文语言包 + Python 插件 | 写代码、断点调试 | code.visualstudio.com |

| **Mosquitto 2.x** | MQTT 消息服务器（消息总线） | mosquitto.org/download |

| **MQTTX**（可选，建议装） | 可视化查看 MQTT 消息 | mqttx.app |

| **Git**（可选，建议装） | 克隆仓库、提交代码 | git-scm.com |



> 详细安装步骤、安装到 D 盘的方法、每一步截图说明见 [`Documentation/07_software_install_guide.md`](Documentation/07_software_install_guide.md)。

> Mosquitto 安装时勾选 "Install as a service"；项目自带的 `mosquitto_local.conf` 已配置 `allow_anonymous true`，也可以不装服务直接前台运行。



### 3.2 获取代码并安装依赖



```powershell

# 方式 A：已安装 Git —— 克隆仓库

git clone https://github.com/lijunlin2026/Capstone_GroupX.git
cd Capstone_GroupX



# 方式 B：没有 Git —— 在 GitHub 页面点 "Code → Download ZIP"，解压后进入文件夹



# 创建虚拟环境（库只装在这个文件夹里，不污染系统 Python）

python -m venv .venv

.\.venv\Scripts\activate

pip install -r requirements.txt

```



### 3.3 生成地图 → 跑离线自测（不联网、不装 MQTT 也能跑）



```powershell

python Python_Scripts\make_sample_dxf.py      # 生成示例车间图纸 CAD_Models/workshop.dxf（24m×14m）

python Python_Scripts\grid_map.py             # 图纸 -> Output_Data/build/grid.npz + 预览图

python Python_Scripts\tests\test_offline.py   # 16 项断言全绿，说明算法链没问题

```



打开 `Output_Data/build/map_preview.png` 看一眼：白色是能走的地方，黑色是墙和设备（已按小车半径 0.35 m 膨胀）。



### 3.4 启动 MQTT + 全链路联调



```powershell

# 1）启动 Mosquitto（三选一）

#    a. 已注册为开机自启服务：一般已在运行，可跳过

#    b. 管理员 PowerShell：net start mosquitto

#    c. 不装服务，直接前台运行：

#       D:\Mosquitto\mosquitto.exe -c .\mosquitto_local.conf -v

#    d. 或者直接双击项目里的「start_mqtt.cmd」（GBK 编码，会自动检测 1883 端口）



# 2）自检 broker 是否可达（普通 PowerShell，已激活 .venv）

python Python_Scripts\mqtt_client.py --selftest



# 3）一键演示：2 台仿真小车 + 仪表板

python Python_Scripts\run_demo.py

```



也可以直接双击 `start_mqtt.cmd` → `start_demo.cmd`（脚本内部自动使用 `.venv` 的 Python）。



在仪表板里**用鼠标点地图**，小车就会自己绕开设备走过去，轨迹实时画出来。

想看原始消息：打开 MQTTX，新建连接 `127.0.0.1:1883`，订阅 `dtw/agv/+/state`。



### 3.5 用 VS Code 调试（可选）



用 VS Code 打开项目文件夹后，按 `F5` 会出现 6 个调试配置（见 `.vscode/launch.json`）：

① 单次路径规划 ② 换起点终点 ③ 打开仪表板 ④ 启动一台仿真小车 ⑤ 离线测试 ⑥ 一键演示。



### 3.6 成员 A：工厂布局与数据提取（可选）



成员 A 的脚本把 7000×6000 mm 工厂布局生成到 `CAD_Models/factory_layout.dxf`，

并输出 `Output_Data/factory_data.json`、预览图和 `Output_Data/audit/` 审计：



```powershell

.\.venv\Scripts\python.exe Python_Scripts\layout_generator.py

.\.venv\Scripts\python.exe Python_Scripts\tests\verify_role_a.py --no-log

.\.venv\Scripts\python.exe -m pytest Python_Scripts\tests\test_member_a_layout.py -q

```



详细说明见 [`Documentation/09_member_a_layout_and_data_extraction.md`](Documentation/09_member_a_layout_and_data_extraction.md)。



---



## 4. 目录结构

```
Capstone_GroupX/                         ← 仓库根目录（本地：D:\Capstone_GroupX）
├─ README.md                             本文件：项目介绍 + 角色分工 + 项目计划
├─ requirements.txt                      Python 依赖（ezdxf / numpy / paho-mqtt / pillow / matplotlib）
├─ requirements-cad.txt                  CAD 角色可选依赖（pyautocad）
├─ mosquitto_local.conf                  不装服务时用的 broker 配置（含 allow_anonymous）
├─ start_mqtt.cmd / start_demo.cmd       Windows 双击启动脚本（GBK + CRLF）
├─ .gitignore / .gitattributes           忽略规则 / 行尾规则
├─ .vscode/                              settings.json（自动选 .venv）+ launch.json（6 个 F5 配置）
│
├─ CAD_Models/                           【图纸】DWG 与 DXF 源文件
│  ├─ workshop.dxf                       24 m × 14 m 车间平面图（示例）
│  ├─ gearbox_asm.dxf                    齿轮箱 2D 装配图（主视图全剖，1:2）
│  ├─ gearbox_asm.pdf                    齿轮箱 A2 工程图 PDF
│  ├─ gearbox_3d.dwg                     齿轮箱 3D 装配体（AutoCAD 2020）
│  ├─ factory_layout.dxf                 7000×6000 mm 工厂布局图（成员 A，A4 1:50）
│  └─ batch_output/                      parts/batch.py 批量生成的零件 DWG（运行时自动创建）
│
├─ Python_Scripts/                       【代码】全部 .py 脚本
│  ├─ config.py                          全局参数（MQTT IP、分辨率、车速…唯一修改入口）
│  ├─ make_sample_dxf.py                 生成示例车间图纸 → CAD_Models/workshop.dxf
│  ├─ grid_map.py                        DXF → 栅格地图（Output_Data/build/…）
│  ├─ astar.py                           A* + 视线剪枝
│  ├─ mqtt_client.py                     MQTT 封装 + 自检
│  ├─ agv_sim.py                         仿真小车
│  ├─ app.py                             tkinter 仪表板
│  ├─ run_demo.py                        一键启动全部进程
│  ├─ pyautocad_draw_workshop.py         用 pyautocad 在 AutoCAD 中自动画车间图
│  ├─ gearbox_asm.py                     齿轮箱 2D 装配图（DXF/PDF + BOM/PNG）
│  ├─ gearbox_3d.py                      C2：读 JSON 订单 → AutoCAD 3D 装配体
│  ├─ dxf_preview.py                     DXF → PNG 预览 / PDF 工程图
│  ├─ make_wbs_png.py                    重新生成 Documentation/wbs.png
│  ├─ layout_generator.py                 成员 A：工厂布局 → DXF/PNG/审计/数据/导航
│  ├─ dxf_extractor.py                    成员 A：DXF XDATA → Output_Data/factory_data.json
│  ├─ cad_gateway.py                      成员 A：DXF 读写 / XDATA / 空间查询 / 可选 DWG
│  ├─ drawing_frame.py                    成员 A：A4 图框 / 标题栏 / 右侧明细栏
│  ├─ factory_rules.py                    成员 A：规则 / 传感器阈值 / 合法性校验
│  ├─ domain_model.py                     成员 A：工厂数据模型（dataclass）
│  ├─ factory_map_adapter.py              成员 A：工厂数据 → B/C/D 导航栅格
│  ├─ parts/                             零件库（flange/shaft/bracket/gear/housing… + batch.py）
│  └─ tests/
│     ├─ test_offline.py                 主程序 16 项离线测试
│     ├─ test_parts_offline.py           齿轮箱 2D/3D 8 项离线测试
│     ├─ test_member_a_layout.py          成员 A 验收（20 项独立验收 + 6 项 pytest）
│     └─ verify_role_a.py                 成员 A 独立验收脚本（T-01..T-20）
│
├─ Output_Data/                          【数据】JSON / CSV / PNG 产物
│  ├─ gearbox_order.json                 MES 订单（参数/轴承/箱体/显示方式/BOM）
│  ├─ orders.csv                         零件批量订单表（示例 7 条）
│  ├─ gearbox_bom.csv / .md              2D 明细栏 BOM
│  ├─ gearbox_asm_preview.png            2D 装配图预览
│  ├─ gearbox_3d_bom.csv                 3D BOM
│  ├─ gearbox_3d_result.json             MES 订单回执
│  ├─ gearbox_3d_report.md               3D 生成报告
│  ├─ gearbox_3d_preview.png             3D 预览截图（1938×1038）
│  ├─ factory_data.json                  成员 A：工厂布局提取数据（mm，确定性）
│  ├─ factory_layout_preview.png         成员 A：工厂布局 A4 预览图（2338×1653）
│  ├─ audit/                             成员 A：布局/提取/CAD 审计 JSON + 布局日志
│  ├─ build/                             运行时生成（不入库）：grid.npz / map_meta.json / map_preview.png
│  │  └─ factory/                        成员 A 导航栅格（由 factory_data.json 转换）
│
└─ Documentation/                        【文档】README 与 PromptLog
   ├─ README.md                          文档导航 + 文件夹说明
   ├─ prompt_log.md                      PromptLog：opencode 提问与迭代记录
   ├─ wbs.png                            WBS 工作分解结构图
   ├─ screenshot_running.png             项目运行截图
   ├─ gearbox_manual.md                  齿轮箱 2D/3D 与零件库使用说明
   ├─ 01_interface_spec.md               主题 / 字段 / 函数契约
   ├─ 02_roles_and_schedule.md           4 个角色分工、10 天排期、风险预案
   ├─ 03_test_report_template.md         16 条用例 + 实测数据 + 缺陷记录
   ├─ 04_defense_ppt_outline.md          12 页提纲 + 答辩问答要点
   ├─ 05_user_manual.md                  启动顺序、界面说明、操作与故障处理
   ├─ 06_environment_setup.md            装什么、装到 D 盘哪里、怎么验证
   ├─ 07_software_install_guide.md       零基础图文安装教程
   ├─ 08_wbs_and_project_plan.md         WBS（15 个任务）+ 4 个里程碑 + 工时估算 + 分工
   └─ 09_member_a_layout_and_data_extraction.md 成员 A：布局设计与数据提取交付说明
```



---



## 5. 角色分工表（4 个角色 · 各 4 h）



| 角色 | 成员 | 工时 | 核心职责 | 主要交付物 |

|---|---|---|---|---|

| **组长 / 架构师** | 李俊霖 | 4 h | 仓库管理、模块接口设计、集成测试；进度跟踪与答辩组织 | GitHub 仓库与 Project 看板、`Documentation/01_interface_spec.md`、`Python_Scripts/config.py`、`Python_Scripts/run_demo.py`、`Python_Scripts/tests/test_offline.py` |

| **CAD 建模负责人** | 张礼鸿 | 4 h | AutoCAD 建模、pyautocad 脚本调试；DXF 导出校验与栅格地图验证 | `CAD_Models/workshop.dxf`、`Python_Scripts/pyautocad_draw_workshop.py`、`Output_Data/build/map_preview.png` 验证记录 |

| **Python 开发负责人** | 吕正辉 杨景鸿 | 4 h | 使用 opencode 生成并调试 Python 脚本（栅格地图、A*、MQTT、仿真小车、仪表板、一键演示） | `Python_Scripts/` 下的 `grid_map.py`、`astar.py`、`mqtt_client.py`、`agv_sim.py`、`app.py`、`run_demo.py`、调试与性能数据 |

| **文档 / 展示负责人** | 陈浩东 | 4 h | README 编写、测试日志与测试报告整理、答辩 PPT 制作、演示视频录制 | `README.md`、`Documentation/03`–`07`、答辩 PPT、演示视频 |



> 4 个角色各 4 h，合计 16 h；另加 **2–4 h 联调机动**（全组共同参与），总计 **18–20 h**，与题目工时预算一致。

> 详细任务分解、工时估算和交付物验收标准见 [`Documentation/08_wbs_and_project_plan.md`](Documentation/08_wbs_and_project_plan.md)。



---



## 6. 项目计划：WBS 与里程碑



![WBS 工作分解结构图](Documentation/wbs.png)



| 里程碑 | 名称 | 时间 | 验收标准（完成标志） |

|---|---|---|---|

| **M1** | 立项与方案冻结 | D1–D3 | 仓库、Project 看板、角色分工表就绪；接口文档 v1.0 冻结；AutoCAD 车间平面图完成 |

| **M2** | 各模块独立跑通 | D4–D7 | CAD 出图、栅格地图正确、A* 出路径、MQTT 能收发、仪表板能显示；16 项离线测试全绿 |

| **M3** | 全链路联调通过 | D8–D9 | `run_demo.py` 一键启动成功；点地图 → 小车绕障到达 → 5 Hz 状态回传 → 轨迹正确；测试报告数据完整 |

| **M4** | 验收与答辩交付 | D10 | 交叉验收通过；PPT 与演示视频备份；提交仓库链接 + WBS 截图 + 角色分工表 |



- **WBS 任务表（15 个任务，含工时估算与依赖）**：[`Documentation/08_wbs_and_project_plan.md`](Documentation/08_wbs_and_project_plan.md)

- **WBS 图（PNG）**：[`Documentation/wbs.png`](Documentation/wbs.png)　｜　重新生成：`python Python_Scripts\make_wbs_png.py`

- **GitHub Project 看板**：<https://github.com/users/lijunlin2026/projects/1>（公开看板；待办 Todo → 进行中 In Progress → 已完成 Done；15 张任务卡片对应 15 个 WBS 任务，含 4 个里程碑和"工时(h)"字段）



---



## 7. 文档导航



| 文档 | 内容 | 主要读者 |

|---|---|---|

| [`Documentation/01_interface_spec.md`](Documentation/01_interface_spec.md) | MQTT 主题、JSON 字段、函数签名、坐标约定 | 全组（冻结后不再改） |

| [`Documentation/02_roles_and_schedule.md`](Documentation/02_roles_and_schedule.md) | 4 个角色分工、10 天进度表、交接点、风险预案 | 全组 |

| [`Documentation/03_test_report_template.md`](Documentation/03_test_report_template.md) | 16 条测试用例、实测数据、缺陷记录 | 文档 / 展示负责人 |

| [`Documentation/04_defense_ppt_outline.md`](Documentation/04_defense_ppt_outline.md) | 答辩 PPT 12 页提纲 + 10 个常见提问回答要点 | 全组 |

| [`Documentation/05_user_manual.md`](Documentation/05_user_manual.md) | 启动顺序、界面说明、操作与故障处理 | 使用者 / 答辩演示 |

| [`Documentation/06_environment_setup.md`](Documentation/06_environment_setup.md) | 装什么、装到 D 盘哪里、怎么验证 | 全组 / 新组员 |

| [`Documentation/07_software_install_guide.md`](Documentation/07_software_install_guide.md) | 零基础图文安装教程（VS Code、Mosquitto、MQTTX） | 零基础组员 |

| [`Documentation/08_wbs_and_project_plan.md`](Documentation/08_wbs_and_project_plan.md) | **WBS 任务表、4 个里程碑、工时估算、角色分工表** | 提交项目计划 / 老师 |
| [`Documentation/gearbox_manual.md`](Documentation/gearbox_manual.md) | 齿轮箱 2D/3D 生成说明 + CAD 零件库使用 | CAD 组员 |
| [`Documentation/prompt_log.md`](Documentation/prompt_log.md) | PromptLog：向 opencode 提问与迭代的过程记录 | 全组 / 老师 |
| [`Documentation/09_member_a_layout_and_data_extraction.md`](Documentation/09_member_a_layout_and_data_extraction.md) | 成员 A 工厂布局设计、DXF/审计/数据提取与 B/C/D 导航兼容说明 | 全组 / 老师 |

| [`Documentation/README.md`](Documentation/README.md) | 文档导航 + 四个标准文件夹怎么找文件 | 全组 |



---



## 8. 齿轮箱交付（ZP-15 · 2D 装配图 + 3D 装配体 · CAD 扩展交付）



除车间图纸外，仓库还用 `ezdxf` 参数化生成了齿轮箱 2D 装配图（主视图全剖，1:2，A2 图框），并用 AutoCAD COM 生成了 3D 装配体。



![齿轮箱装配图预览](Output_Data/gearbox_asm_preview.png)



- **装配图 DXF**：[`CAD_Models/gearbox_asm.dxf`](CAD_Models/gearbox_asm.dxf)

- **工程图 PDF（A2，1:2）**：[`CAD_Models/gearbox_asm.pdf`](CAD_Models/gearbox_asm.pdf)

- **BOM 明细栏**：[`gearbox_bom.csv`](Output_Data/gearbox_bom.csv) ｜ [`gearbox_bom.md`](Output_Data/gearbox_bom.md)

- **生成脚本**：[`Python_Scripts/gearbox_asm.py`](Python_Scripts/gearbox_asm.py)

- **零件库**：[`Python_Scripts/parts/`](Python_Scripts/parts/)（齿轮 `gear`、轴段 `shaft_section`、轴承座 `bearing_seat`、箱体 `housing`；原有法兰/轴/支架仍可批量出 DWG）

- **使用说明**：[`Documentation/gearbox_manual.md`](Documentation/gearbox_manual.md)



**设计参数**：模数 m=3，齿数 z1=20 / z2=60，中心距 a=m×(z1+z2)/2=120 mm，齿宽 b=30 mm，传动比 i=3；输入轴心 (0,0)，输出轴心 (0,120)，齿轮与轴同轴。



**明细栏（GB/T 10609.2，共 7 项）**：



| 序号 | 代号 | 名称 | 数量 | 材料 | 备注 |

|---|---|---|---|---|---|

| 1 | XT-15 | 箱体 | 1 | HT200 | 分箱式 |

| 2 | GG-15 | 箱盖 | 1 | HT200 | |

| 3 | CL-15A | 大齿轮 m3 z60 | 1 | 45钢 | |

| 4 | CL-15B | 小齿轮 m3 z20 | 1 | 45钢 | |

| 5 | ZC-15A | 输入轴 Φ20 | 1 | 45钢 | |

| 6 | ZC-15B | 输出轴 Φ30 | 1 | 45钢 | |

| 7 | GB/T 276 | 滚动轴承 | 4 | GCr15 | 6204/6206 |



**重新生成**（不需要打开 AutoCAD，只需 `ezdxf` 和 `Pillow`）：



```powershell

.\.venv\Scripts\python.exe Python_Scripts\gearbox_asm.py               # DXF/PDF → CAD_Models，BOM/PNG → Output_Data
.\.venv\Scripts\python.exe Python_Scripts\tests\test_parts_offline.py  # 8 项离线测试

```



### 8.1 3D 装配体（C2：MES 齿轮箱 · JSON 订单 → 3D 装配体）



把 MES 订单写进 `gearbox_order.json`，脚本连接正在运行的 AutoCAD 2020，参数化生成 3D 实体：箱体、箱盖、大/小齿轮、输入/输出轴、4 件轴承、4 颗螺栓。各零件按图层分色，等轴测 + 概念样式，上箱盖抬升 250 mm 分解显示。



![齿轮箱 3D 装配体预览](Output_Data/gearbox_3d_preview.png)



- **3D 图纸 DWG**：[`CAD_Models/gearbox_3d.dwg`](CAD_Models/gearbox_3d.dwg)

- **MES 订单 JSON**：[`Output_Data/gearbox_order.json`](Output_Data/gearbox_order.json)

- **生成脚本**：[`Python_Scripts/gearbox_3d.py`](Python_Scripts/gearbox_3d.py)

- **生成报告**：[`Output_Data/gearbox_3d_report.md`](Output_Data/gearbox_3d_report.md)

- **订单回执 JSON**：[`Output_Data/gearbox_3d_result.json`](Output_Data/gearbox_3d_result.json)（`status=DONE`，含计算几何、103 个实体统计、关键体积）

- **3D BOM**：[`Output_Data/gearbox_3d_bom.csv`](Output_Data/gearbox_3d_bom.csv)



**流程**：读订单并校验 → 计算分度圆/齿顶圆/齿根圆、中心距 a=120、传动比 i=3 → 连接 AutoCAD 2020（COM）新建图纸 → `AddBox`/`AddCylinder` + `Rotate3D` + 布尔运算建模 → 设等轴测、概念样式并保存 → 截取 AutoCAD 窗口预览，同时导出 BOM、报告与 JSON 回执。



**模型要点**：3D 实体 98 个（含 80 个轮齿），箱体体积 1,597,792 mm³、箱盖 2,192,632 mm³（大于 0 说明布尔运算成功）；4 件轴承 = 6204×2 + 6206×2，装在左右箱壁座孔内；箱体/箱盖用结合面法兰与 4 颗螺栓连接；中心线用红色 `CENTER` 图层，中文标题用黑体 `CN3D` 样式。



**重新生成 3D**（先手动打开 AutoCAD 2020）：



```powershell

.\.venv\Scripts\python.exe Python_Scripts\gearbox_3d.py Output_Data\gearbox_order.json

```



> 小知识：本机 AutoCAD COM 的 `AddBox`/`AddCylinder` 第一个参数是中心点（不是角点/底面圆心），`Boolean` 常量为 0=并、1=交、2=差；改 `gearbox_order.json` 里的参数（如 z1、z2、齿宽、轴承型号）后重跑即可，脚本会先关掉旧图再新建图纸。



> 齿轮箱专项离线测试 8 项全部通过；连同主程序 16 项，仓库离线测试共 24 项。



---



## 9. 换成"真实车间图纸"怎么做



1. 在 AutoCAD 里画好车间平面图（或运行 `Python_Scripts/pyautocad_draw_workshop.py` 生成示例图后再改）。

2. **图层必须按这个规则命名**（大小写不敏感，包含关键字即可）：



   | 图层名 | 含义 | 建模方式 |

   |---|---|---|

   | `WALL` | 墙 | 按**中心线**画 + 24 cm 厚度描边（所以墙画单线就行） |

   | `EQUIPMENT` / `MACHINE` / `SHELF` / `RACK` | 设备、货架 | 闭合多段线，**内部实心**障碍 |

   | `PILLAR` | 立柱 | 圆 / 闭合线，实心 |

   | `CHARGER` | 充电桩 | 只记坐标，**不是**障碍 |

   | `ANNO` | 文字标注 | 忽略 |



3. 另存为 **DXF 2013 或 2018**，单位设成**毫米**。

4. `python Python_Scripts\grid_map.py --dxf 我的车间.dxf`，然后看 `Output_Data/build/map_preview.png` 对不对。

5. 分辨率按图纸大小调：车间很大就 `--res 0.25`，要精细就 `--res 0.1`。

6. 如果厂房有**敞开的大门**，加 `--no-seal`（否则外部区域会漏进来）。



**用 pyautocad 自动建模（可选，需要本机有 AutoCAD）**：



```powershell

.\.venv\Scripts\python.exe -m pip install -r requirements-cad.txt

.\.venv\Scripts\python.exe Python_Scripts\pyautocad_draw_workshop.py   # 在 AutoCAD 中自动画图并另存为 CAD_Models\workshop_pyautocad.dwg

```



> 没有 AutoCAD 也能完成作业：直接用仓库自带的 `CAD_Models/workshop.dxf` 即可。



---



## 10. 常见问题（联调必踩）



| 现象 | 原因 / 解决 |

|---|---|

| `ModuleNotFoundError: ezdxf` | 没激活虚拟环境：`.\.venv\Scripts\activate` |

| PowerShell 提示"无法加载 activate.ps1" | 执行一次：`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`，再激活 |

| `连不上 127.0.0.1:1883` | Mosquitto 没启动：`net start mosquitto`；或防火墙拦了 |

| 仪表板右上角一直是"未连接" | 同上；也可以点"重连" |

| 小车收到目标但不动 | 目标落在设备里（会吸附）、电量 0、或处于"急停"状态（先点复位） |

| `1883` 端口被占用 | `netstat -ano \| findstr 1883` 找到 PID，杀掉或改 `config.MQTT_PORT` |

| 控制台中文乱码 | 终端代码页被改成 UTF-8 了：先执行 `chcp 936` 切回来（本项目 .cmd 都按 936 存） |

| 双击 `.cmd`，黑窗口一闪就没了 | 行尾或编码不对：本项目 `.cmd` 已按 **GBK + CRLF** 存好；自己新建时用记事本另存"ANSI"，且别写 `chcp 65001` |

| 读 DXF 报错 | 图纸版本太老 / 损坏：`ezdxf repair 图纸.dxf` 另存后再读 |

| `Tcl/Tk` 报错（tkinter 缺失） | 重装 Python，安装时勾选 "tcl/tk and IDLE" |

| 车速改了没效果 | 改的是 `Python_Scripts/config.py` 里的 `AGV_SPEED_MPS` 吗？别改错成桌面副本或其他文件 |

| `pyautocad` 报"没有注册类 / 无法连接 AutoCAD" | AutoCAD 被移动过安装目录（如从 C 盘移到 D 盘）导致 COM 注册路径失效：用 AutoCAD 安装程序"修复"，或在注册表把 `AutoCAD.Application` 的 `LocalServer32` 改成实际的 `acad.exe` 路径（如 `D:\CAD2020\AutoCAD 2020\acad.exe /Automation`）；不修也不影响作业，直接用自带的 `CAD_Models/workshop.dxf` |

| 答辩现场没有 Mosquitto | 改 `config.MQTT_HOST = "broker.emqx.io"` 用公共 broker（内网演示不推荐） |



---



## 11. 验收口径（老师会看什么）



- **能演示**：点地图 → 小车绕开设备 → 到达 → 日志有记录（闭环）

- **能解释**：栅格化怎么做的、A* 的 f = g + h、为什么禁止贴角、MQTT 的 topic 设计

- **有数据**：分辨率、规划耗时、路径长度、上报频率、端到端延迟（见 `Documentation/03_test_report_template.md`）

- **有分工**：4 个角色各自的文件、交付物与工时（见 `Documentation/08_wbs_and_project_plan.md`）

- **有过程**：GitHub 仓库、Project 看板任务卡片、提交记录、测试日志、演示视频



---



## 12. 许可与致谢



本项目为南昌职业大学数智学院《智能制造工程技术》期末综合项目小组作业，仓库名 `Capstone_GroupX`，仅供课程学习与交流使用。

开发过程中使用了 **opencode** 辅助生成与调试 Python 脚本，指导教师与同学的意见已在文档中致谢。

