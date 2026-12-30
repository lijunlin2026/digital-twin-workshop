# PromptLog — opencode 提问与迭代记录

> 课程要求：把使用 AI 编程助手（opencode）生成、调试代码的**提示词和修改过程**留存下来。
> 本文件按阶段整理本项目实际使用的提示词要点、AI 产出、人工校验与最终结果。
> 提示词为便于阅读做了归纳，核心约束与当时下达的一致。

---

## 记录 1：项目脚手架与四大模块

| 项 | 内容 |
|---|---|
| 阶段 | 立项 / 接口冻结（M1） |
| 目标 | 搭出「数字孪生车间—路径规划」最小可运行框架 |
| 提示词要点 | 用 Python + ezdxf + paho-mqtt + tkinter 做一个数字孪生车间演示：① 生成 24m×14m 车间 DXF；② DXF 转 0.2m/格栅格地图；③ A* 八方向寻路 + 视线剪枝；④ MQTT 通信 + 仿真小车 + 仪表板；⑤ 一键启动与离线测试。要求中文注释、零基础可运行、每条命令可复制。 |
| AI 产出 | `make_sample_dxf.py`、`grid_map.py`、`astar.py`、`mqtt_client.py`、`agv_sim.py`、`app.py`、`run_demo.py`、`config.py`、`tests/test_offline.py`、初始 README 与 docs 目录 |
| 人工校验 | 统一坐标系与 MQTT 主题；核对 A* 禁贴角、视线剪枝；在实际 Mosquitto 上跑通全链路；发现并修正栅格化封边、仪表板断线重连等问题 |
| 结果 | 16 项离线测试全部通过；点地图 → 小车绕障 → 轨迹实时显示闭环跑通 |

---

## 记录 2：齿轮箱 2D 装配图与参数化零件库

| 项 | 内容 |
|---|---|
| 阶段 | CAD 扩展交付（2D 装配图 ZP-15） |
| 目标 | 按给定参数生成齿轮箱 2D 装配图并沉淀为可复用零件库 |
| 提示词要点 | 用 ezdxf 参数化生成齿轮箱装配图：m=3、z1=20、z2=60、a=120、b=30、i=3；输入轴心 (0,0)、输出轴心 (0,120)；主视图全剖、A2 图框、标题栏、参数表、技术要求、件号球、明细栏；BOM 7 项（XT-15 箱体、GG-15 箱盖、CL-15A 大齿轮、CL-15B 小齿轮、ZC-15A 输入轴 Φ20、ZC-15B 输出轴 Φ30、GB/T 276 轴承 6204/6206 共 4 件）。另建 `parts/` 零件库：齿轮、轴段、轴承座、箱体/箱盖可拼装配图，法兰/轴/支架可读 CSV 批量出 DWG。配 Pillow 预览图与离线测试。 |
| AI 产出 | `parts/_sketch.py`、`parts/gear.py`、`parts/shaft_section.py`、`parts/bearing_seat.py`、`parts/housing.py`、`parts/flange.py`、`parts/shaft.py`、`parts/bracket.py`、`parts/batch.py`、`dxf_preview.py`、`gearbox_asm.py`、`orders.csv`、`tests/test_parts_offline.py` 等 |
| 人工校验 | 检查剖面线、件号球与尺寸标注不压线；核对轴承 6204/6206 布置；预览图人工比对后微调坐标 |
| 结果 | `gearbox_asm.dxf`、`gearbox_asm.pdf`、`gearbox_asm_preview.png`、`gearbox_bom.csv/.md` 生成；零件库测试 7 项通过（后增至 8 项） |

---

## 记录 3：C2 — MES 齿轮箱 JSON 订单 → AutoCAD 3D 装配体

| 项 | 内容 |
|---|---|
| 阶段 | 3D 交付（C2） |
| 目标 | 读 MES 订单，用 pyautocad 驱动真实 AutoCAD 2020 自动建模 |
| 提示词要点 | 读取 `gearbox_order.json` 并校验；按订单参数计算分度圆/齿顶圆/齿根圆/中心距/传动比；连接运行中的 AutoCAD 2020，用 AddBox/AddCylinder + Rotate3D + Boolean 生成箱体、箱盖、大小齿轮、输入/输出轴、4 件轴承、4 颗螺栓；分图层上色，设等轴测 + 概念样式，箱盖抬升 250mm 分解显示；保存 DWG，输出窗口截图、3D BOM、JSON 回执与生成报告；补充离线测试。 |
| AI 产出 | `gearbox_3d.py`、`gearbox_order.json`、`test_gearbox_3d_order_and_geometry` 测试、3D 报告/回执/BOM 模板 |
| 人工校验 | 排查 AutoCAD COM 语义：AddBox/AddCylinder 第一参数为中心点，Boolean 0=并/1=交/2=差；视图需赋回 ActiveViewport 再 ZoomExtents；截图需 DPI 感知并先最大化窗口；重跑修正预览为 1938×1038 完整等轴测。核对箱体体积 1,597,792 mm³、箱盖 2,192,632 mm³，实体 103 个（98 个 3D） |
| 结果 | `gearbox_3d.dwg`、`gearbox_3d_preview.png`、`gearbox_3d_bom.csv`、`gearbox_3d_result.json`、`gearbox_3d_report.md` 全部生成；零件库测试 8 通过 / 0 失败，主测试 16 通过 / 0 失败 |

---

## 记录 4：按课程模板重组文件夹并统一命名

| 项 | 内容 |
|---|---|
| 阶段 | 交付整理 |
| 目标 | 按课件「标准文件夹模板」重组仓库，杜绝找不到文件 |
| 提示词要点 | 按图片模板把仓库整理成 `CAD_Models/`、`Python_Scripts/`、`Output_Data/`、`Documentation/` 四个顶层目录；文件名改为全小写+下划线（模板目录名保持原样）；仓库名改为 `Capstone_GroupX`；同步修正脚本内路径（config、gearbox_asm/gearbox_3d、parts/batch、pyautocad、make_wbs_png、测试）、`.vscode/launch.json`、`.gitignore`、两个 `.cmd`（保持 GBK+CRLF，不写 `chcp 65001`）和全部文档链接；新增 `Documentation/README.md` 与 `Documentation/prompt_log.md`；跑测试并重新生成产物验证；推送到 GitHub。 |
| AI 产出 | 目录重组与 `git mv` 记录；路径修正；重写 `gearbox_manual.md`、根 `README.md` 目录树与本 PromptLog；`start_mqtt.cmd` / `start_demo.cmd` |
| 人工校验 | 运行两套离线测试（16 通过、8 通过）；重跑 `gearbox_asm.py` 验证 DXF/PDF 进 `CAD_Models/`、BOM/PNG 进 `Output_Data/`；在 AutoCAD 2020 上重跑 `gearbox_3d.py` 验证 DWG 进 `CAD_Models/`、其余产物进 `Output_Data/`；重生成 `Documentation/wbs.png`；检查旧路径引用清零 |
| 结果 | 仓库结构、脚本、文档与 GitHub 仓库名统一为 `Capstone_GroupX` |

---

## 经验总结（给下次提问的自己）

1. **先给约束再要代码**：路径、编码（`.cmd` 用 GBK+CRLF）、禁止中文文件名、每句≤40 字等要求一开始就写清楚。
2. **让 AI 先勘查再动手**：先列出目录、导入关系与旧路径引用，再批量迁移，最后用测试兜底。
3. **产物位置要分清**：图纸源文件进 `CAD_Models/`，脚本进 `Python_Scripts/`，数据产物进 `Output_Data/`，说明文档进 `Documentation/`。
4. **每次改动都跑验证**：离线测试 + 重新生成产物 + `git status` 检查未跟踪文件。
