# 分工与进度计划



总工时预算 **18–20 h**（题目给定）。下面按"并行 + 两次联调"排，10 天完成，留 1 天缓冲。



> 角色分工表（4 个角色各 4 h）与 WBS（15 个任务 + 4 个里程碑 + 工时估算）的完整版见 [`08_wbs_and_project_plan.md`](08_wbs_and_project_plan.md) 和 [`wbs.png`](wbs.png)。



---



## 1. 角色分工（4 个角色 · 各 4 h）



| 角色 | 成员 | 承担文件 | 交付物 | 工时 |

|---|---|---|---|---|

| **组长 / 架构师** | 李俊霖 | `config.py`、`run_demo.py`、`Python_Scripts/tests/test_offline.py`、`Documentation/01`、`Documentation/08` | GitHub 仓库与 Project 看板、接口文档、集成版代码、项目计划 | 4 h |

| **CAD 建模负责人** | 张礼鸿 | `Python_Scripts/make_sample_dxf.py`、`Python_Scripts/grid_map.py`、`Python_Scripts/pyautocad_draw_workshop.py`、`Python_Scripts/gearbox_asm.py`、`Python_Scripts/gearbox_3d.py`、`Python_Scripts/parts/` | `CAD_Models/workshop.dxf`、`CAD_Models/gearbox_asm.dxf/.pdf`（ZP-15）、`CAD_Models/gearbox_3d.dwg`、`Output_Data/gearbox_bom.csv`、`Output_Data/build/map_preview.png` 验证记录 | 4 h |

| **Python 开发负责人** | 吕正辉 杨景鸿 | `grid_map.py`、`astar.py`、`mqtt_client.py`、`agv_sim.py`、`app.py`、`run_demo.py` | 用 opencode 生成并调试的全部 Python 脚本、离线测试 16 项全绿、性能实测数据 | 4 h |

| **文档 / 展示负责人** | 陈浩东 | `README.md`、`Documentation/02`–`07` | README、测试日志与测试报告、用户手册、答辩 PPT、演示视频 | 4 h |



> 4 个角色各 4 h，合计 **16 h**；另安排 **2–4 h 联调机动**（全组共同参与：联调返工、交叉验收、答辩彩排），总计 **18–20 h**。

> 组长的产出不是"写最多代码"，而是"保证四个角色的东西能拼起来"——接口冻结、每天 10 分钟站会、主持两次联调、答辩串讲，这也是评分点。



---



## 2. 10 天进度表



| 天 | 阶段 | 谁 | 做什么 | 完成标志（可检查） |

|---|---|---|---|---|

| D1 | 立项 | 全员 | 读题、拆需求、确认技术栈（ezdxf / MQTT / A* / tkinter）、建群建仓库 | 需求清单 5 条，角色分工表确认 |

| D2 | 环境 | 全员 | 按 `Documentation/06_environment_setup.md`、`Documentation/07_software_install_guide.md` 装 Python 库 + Mosquitto + MQTTX；跑通 `--selftest` | 每人 `python Python_Scripts\mqtt_client.py --selftest` 通过截图 |

| D3 | **接口冻结** | 全员 | 组长出 `Documentation/01_interface_spec.md`；全员评审 topic / 字段 / 坐标约定；CAD 完成 AutoCAD 车间建模 | 文档 v1.0 冻结，群里确认"不改了" |

| D4–D5 | 地图 + 建模 | CAD 建模负责人 | 画 DXF（图层规范）→ pyautocad 脚本调试 → `grid_map.py` 栅格化 → 调 `--res / --inflate` | `Output_Data/build/map_preview.png` 与图纸一致；自由区占比合理 |

| D4–D5 | 脚本生成 + 调试 | Python 开发负责人 | 用 opencode 生成各模块初版并逐个调试；A*（八方向、禁贴角、octile 启发、视线剪枝）；造 5 个陷阱用例 | `python Python_Scripts\astar.py --start .. --goal ..` 能出路径；`python Python_Scripts\tests\test_offline.py` 16 项全绿 |

| D6–D7 | 通信 + 界面 | Python 开发负责人 | `mqtt_client.py` 封装 + `agv_sim.py` 小车（订阅 / 规划 / 行驶 / 5 Hz 上报）；`app.py` 仪表板（地图、点击下发、轨迹、状态表、日志） | MQTTX 能看到 state 流；小车能走直线；仪表板能看到地图 |

| D6–D7 | 文档 | 文档 / 展示负责人 | 写 README、用户手册、安装部署文档；整理测试日志与测试报告 | 文档初稿完成，步骤可照抄执行 |

| D8 | **第一次联调** | 全员 | 按 `run_demo.py` 跑全链路；组长记录问题清单（谁的问题写谁名字） | 点地图 → 车动 → 轨迹出现 |

| D9 | 打磨 | 全员 | 修 bug；补异常处理（无解、离线、急停）；完善测试报告；开始做答辩 PPT | 16 条测试用例全过；问题清单闭环 |

| D10 | **第二次联调 + 答辩** | 全员 | 上午完整彩排 2 遍（含录像备份）；下午答辩；提交仓库链接 + WBS 截图 + 角色分工表 | 演示不靠运气，有录屏兜底；材料按时提交 |



> 关键：**D8 之前每个角色都要能单独跑起来**（CAD 能出图、Python 能出路径、MQTT 能收发消息、仪表板能显示界面）。

> 不要等到联调那天才第一次运行自己的代码。



---



## 3. 角色交接点（最容易掉链子的地方）



```

CAD ──CAD_Models/workshop.dxf──────────────► Python（grid_map.py 栅格化）

Python ──Output_Data/build/grid.npz + map_meta.json──► Python（A* 规划）、仪表板（显示）

Python ──plan_world() 返回 path_xy──────► agv_sim.py（小车沿它走）

Python ──state / event 的 JSON 字段─────► app.py（界面按字段显示）

组长 ──config.py / topic 命名──────────► 所有人

```



| 交接 | 交付形式 | 验收方式 |

|---|---|---|

| CAD → Python | `python Python_Scripts\grid_map.py` 一条命令产出 3 个文件 | 别人在你机器上跑同一条命令，结果一样 |

| 接口 → 全员 | `Documentation/01_interface_spec.md` v1.0 | MQTTX 订阅 `dtw/agv/+/state` 能看到 JSON，字段与文档逐字对应 |

| Python → 文档 | 测试输出、实测数据 | `Documentation/03_test_report_template.md` 填满实测值，不写"大概、差不多" |



---



## 4. 协作规约（组长要盯的 4 件事）



1. **单一参数源**：所有地址、端口、分辨率、车速只写在 `config.py`，谁都不许在自己文件里写 `1883`。

2. **每天一提交**：用 Git（GitHub 仓库）提交，禁止"我本地是最新的"；提交信息格式 `feat: 新增 A* 路径规划`、`docs: 更新测试报告`。

3. **站会 3 问**（每天 10 分钟）：昨天做了什么 / 今天做什么 / 卡在哪。卡住超过 1 小时必须喊人。

4. **问题清单**：组长维护一个 `问题.md`，格式 `[谁] 现象 → 原因 → 解决 → 状态`，答辩时能讲"我们踩过什么坑"。



---



## 5. 风险与预案（答辩加分项：主动说风险）



| 风险 | 概率 | 影响 | 预案 |

|---|---|---|---|

| 拿不到真实车间图纸 | 高 | 地图模块停摆 | 已有 `make_sample_dxf.py` 生成 24 m × 14 m 示例车间，先跑通再替换 |

| AutoCAD 被移动过导致 pyautocad COM 连接失败 | 中 | CAD 脚本无法自动出图 | 仓库已附带 `CAD_Models/workshop.dxf`；修复 AutoCAD 注册或用 ezdxf 版本继续 |

| Mosquitto 装不上 / 实验室没网 | 中 | 通信模块无法演示 | 备选公共 broker（`broker.emqx.io`）；或提前录屏 |

| 图纸图层不规范（墙和家具混在一层） | 高 | 地图把通道堵死 | 在 AutoCAD 里按图层归类另存；实在不行用 `--res` 放粗 + 手工补 `--inflate 0.2` |

| A* 在小分辨率下太慢 | 低 | 点击后卡顿 | 实测 0.2 m 分辨率平均 2 ms；必要时降到 0.25 m 或用视线剪枝 |

| 联调时"互相等" | 高 | 进度整体滑坡 | D3 冻结接口 + 各自造 Mock 数据（如界面先用假 JSON 调） |

| 只有一个人会跑全流程 | 高 | 答辩换人就崩 | D9 交叉验收：每人亲手跑一次 `run_demo.py` |



---



## 6. 组长自检清单（答辩前 30 分钟）



- [ ] `python Python_Scripts\tests\test_offline.py` 全绿（16 通过 / 0 失败）

- [ ] `net start mosquitto` 已启动，`python Python_Scripts\mqtt_client.py --selftest` 通过

- [ ] `python Python_Scripts\run_demo.py` 一次成功，不用重启

- [ ] 录屏备份已存 U 盘 + 网盘（现场网络不可靠）

- [ ] PPT 里有架构图、数据表（耗时 / 路径长度）、角色分工表

- [ ] 每个角色都能回答"你负责的那部分为什么这么设计"

- [ ] 提交材料齐了：仓库链接 + WBS 截图（`Documentation/wbs.png`）+ 角色分工表

