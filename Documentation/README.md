# Documentation — 文档导航

本目录是 `Capstone_GroupX` 的文档中心：项目 README、PromptLog、WBS 图和全部说明文档都在这里。
命名规范：**全小写 + 下划线，不用中文、不用空格**。

## 一、四个标准文件夹怎么找文件

| 文件夹 | 放什么 | 举例 |
|---|---|---|
| `CAD_Models/` | DWG 与 DXF 源文件、工程图 PDF | `workshop.dxf`、`gearbox_asm.dxf`、`gearbox_asm.pdf`、`gearbox_3d.dwg`、`factory_layout.dxf` |
| `Python_Scripts/` | 全部 `.py` 脚本（含 `parts/` 零件库、`tests/` 测试） | `app.py`、`gearbox_asm.py`、`gearbox_3d.py`、`layout_generator.py`、`tests/test_offline.py` |
| `Output_Data/` | JSON / CSV / PNG 等数据产物 | `gearbox_order.json`、`factory_data.json`、`gearbox_3d_preview.png`、`factory_layout_preview.png` |
| `Documentation/` | README 与 PromptLog、WBS 图、说明文档 | 本文件、`prompt_log.md`、`wbs.png`、`01`～`09` 文档 |

> 根目录只保留 `README.md`、依赖清单、`mosquitto_local.conf`、`start_mqtt.cmd`、`start_demo.cmd`、`.gitignore`、`.gitattributes`、`.vscode/` 和 `.venv/`。
> 运行时生成的 `Output_Data/build/`、`CAD_Models/batch_output/` 不纳入 Git，可随时重跑生成。

## 二、按需求找文档

| 我想… | 打开这个文档 |
|---|---|
| 看项目总览、快速开始、角色分工 | 根目录 [`README.md`](../README.md) |
| 看 opencode 提问与迭代过程 | [`prompt_log.md`](prompt_log.md) |
| 查 MQTT 主题 / JSON 字段 / 函数签名 / 坐标约定 | [`01_interface_spec.md`](01_interface_spec.md) |
| 看 4 个角色分工、10 天排期、交接点、风险预案 | [`02_roles_and_schedule.md`](02_roles_and_schedule.md) |
| 写测试报告（16 条用例 + 实测数据） | [`03_test_report_template.md`](03_test_report_template.md) |
| 准备答辩 PPT（12 页提纲 + 问答要点） | [`04_defense_ppt_outline.md`](04_defense_ppt_outline.md) |
| 学怎么启动、点界面、排查故障 | [`05_user_manual.md`](05_user_manual.md) |
| 配环境、装到 D 盘、逐条验证 | [`06_environment_setup.md`](06_environment_setup.md) |
| 零基础安装 Mosquitto / VS Code / MQTTX | [`07_software_install_guide.md`](07_software_install_guide.md) |
| 交项目计划：WBS、里程碑、工时估算 | [`08_wbs_and_project_plan.md`](08_wbs_and_project_plan.md) |
| 生成 / 修改齿轮箱 2D、3D 与 CAD 零件库 | [`gearbox_manual.md`](gearbox_manual.md) |
| 看成员 A 工厂布局、DXF 提取与导航兼容 | [`09_member_a_layout_and_data_extraction.md`](09_member_a_layout_and_data_extraction.md) |
| 看 WBS 图 / 程序运行截图 | [`wbs.png`](wbs.png) ｜ [`screenshot_running.png`](screenshot_running.png) |

## 三、常用命令（在仓库根目录执行）

```powershell
# 主程序离线测试：16 通过 / 0 失败
.\.venv\Scripts\python.exe Python_Scripts\tests\test_offline.py

# 齿轮箱离线测试：8 通过 / 0 失败
.\.venv\Scripts\python.exe Python_Scripts\tests\test_parts_offline.py

# 重新生成 WBS 图 → Documentation/wbs.png
.\.venv\Scripts\python.exe Python_Scripts\make_wbs_png.py

# 成员 A：重新生成工厂布局 + 数据 + 审计
.\.venv\Scripts\python.exe Python_Scripts\layout_generator.py

# 成员 A 验收：20 项独立验收 + 6 项 pytest
.\.venv\Scripts\python.exe Python_Scripts\tests\verify_role_a.py --no-log
.\.venv\Scripts\python.exe -m pytest Python_Scripts\tests\test_member_a_layout.py -q
```
