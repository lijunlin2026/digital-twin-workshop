# 齿轮箱（ZP-15）与 CAD 零件库使用说明

本说明对应仓库里的齿轮箱交付物（2D 装配图 + 3D 装配体）和可扩展零件库。
改参数不用改代码，读 `Output_Data/orders.csv` 就能批量生成 DWG。

> **文件位置**：本说明在 `Documentation/gearbox_manual.md`。
> 脚本全部在 `Python_Scripts/`，图纸在 `CAD_Models/`，数据产物在 `Output_Data/`。
> 下面命令都在**仓库根目录**执行（本地为 `D:\Capstone_GroupX`，已建好 `.venv`）。

## 1. 四个标准文件夹里有什么

```
Capstone_GroupX/
├─ CAD_Models/                       # 图纸：DWG / DXF / PDF
│  ├─ workshop.dxf                   # 24 m × 14 m 车间平面图
│  ├─ gearbox_asm.dxf                # 齿轮箱 2D 装配图 ZP-15
│  ├─ gearbox_asm.pdf                # 齿轮箱 A2 工程图 PDF
│  ├─ gearbox_3d.dwg                 # 齿轮箱 3D 装配体（AutoCAD 2020）
│  └─ batch_output/                  # 批量零件 DWG（运行时自动创建）
├─ Python_Scripts/                   # 代码：全部 .py
│  ├─ config.py                      # 全局参数
│  ├─ gearbox_asm.py                 # 2D 装配图：生成 DXF/PDF + BOM/PNG
│  ├─ gearbox_3d.py                  # C2 3D 装配体：读 JSON 订单 → AutoCAD COM
│  ├─ dxf_preview.py                 # DXF → PNG / PDF 渲染
│  ├─ make_wbs_png.py                # 生成 Documentation/wbs.png
│  ├─ parts/                         # 零件库包
│  │  ├─ __init__.py                 # 自动发现零件并注册到 PARTS
│  │  ├─ _cad.py                     # AutoCAD 连接、画圆/线/字、保存 DWG
│  │  ├─ flange.py                   # 法兰：flange(d, t, holes, hole_d)
│  │  ├─ shaft.py                    # 阶梯轴：shaft(d, length, steps)
│  │  ├─ bracket.py                  # L 型支架：bracket(w, h, t, hole_d)
│  │  ├─ _sketch.py                  # DXF 画布：线、圆、字、剖面线（ezdxf）
│  │  ├─ gear.py                     # 齿轮剖视：gear(m, z, b, shaft_d, ...)
│  │  ├─ shaft_section.py            # 轴段剖视：shaft_section(segments, y)
│  │  ├─ bearing_seat.py             # 轴承座：bearing_seat(cx, cy, d, D, B, ...)
│  │  ├─ housing.py                  # 分箱式箱体+箱盖：housing(...)
│  │  └─ batch.py                    # 批量生成入口：读 orders.csv
│  └─ tests/
│     └─ test_parts_offline.py       # 离线测试（8 项，不需要打开 AutoCAD）
├─ Output_Data/                      # 数据：JSON / CSV / PNG
│  ├─ gearbox_order.json             # MES 订单（参数/轴承/箱体/显示方式/BOM）
│  ├─ orders.csv                     # 批量零件订单表（示例 7 条）
│  ├─ gearbox_bom.csv / .md          # 2D 装配明细栏（BOM）
│  ├─ gearbox_asm_preview.png        # 2D 预览图
│  ├─ gearbox_3d_bom.csv             # 3D 交付 BOM（7 项）
│  ├─ gearbox_3d_result.json         # MES 订单回执（几何/实体统计/体积）
│  ├─ gearbox_3d_report.md           # 3D 生成报告
│  └─ gearbox_3d_preview.png         # 3D 预览截图
└─ Documentation/                    # 文档
   └─ gearbox_manual.md              # 本说明
```

## 2. 零件与参数

### 2.1 批量出 DWG 的零件（AutoCAD / pyautocad）

| 零件 | `name` | 函数与参数 | 说明 |
|---|---|---|---|
| 法兰 | `flange` | `flange(d, t, holes, hole_d)` | 外径 d、厚度 t、均布孔 holes 个、孔径 hole_d；前视图画外圆 + 均布孔 |
| 阶梯轴 | `shaft` | `shaft(d, length, steps)` | 最大直径 d、总长 length、台阶段数 steps；直径从左到右逐段减到 d/2 |
| L 型支架 | `bracket` | `bracket(w, h, t, hole_d)` | 宽 w、高 h、板厚 t、孔径 hole_d；画 L 形轮廓 + 立板两个孔 |

### 2.2 装配图用零件（DXF 画布 `sketch=`，不依赖 AutoCAD）

| 零件 | 所在模块 | 函数与参数 | 说明 |
|---|---|---|---|
| 齿轮剖视 | `parts/gear.py` | `gear(m, z, b, shaft_d, x=0, y=0, sketch=None)` | 模数 m、齿数 z、齿宽 b、轴径 shaft_d；画齿顶线、齿根线、分度线，轮体画剖面线，返回 d/da/df 等 |
| 轴段剖视 | `parts/shaft_section.py` | `shaft_section(segments, y=0, sketch=None)` | segments 为 `[(x0, x1, d), ...]`，逐段画阶梯轴轮廓与台肩线 |
| 轴承座 | `parts/bearing_seat.py` | `bearing_seat(cx, cy, d, D, B, wall_x0=None, wall_x1=None, sketch=None)` | 内径 d、外径 D、宽度 B；画贯穿箱壁的座孔边线和简化滚动轴承（矩形+交叉线） |
| 箱体+箱盖 | `parts/housing.py` | `housing(inner_half, y_inner_bottom, y_inner_top, wall, split_y, openings, sketch=None, ear_ext=22, ear_half=8, bolt_half=3)` | 分箱式：左右壁按座孔 openings 挖孔，split_y 为结合面，画剖面线、法兰耳与连接螺栓 |

## 3. 快速开始

在仓库根目录（`D:\Capstone_GroupX`）打开 PowerShell：

```powershell
# 批量生成全部零件（先手动打开 AutoCAD；输出到 CAD_Models\batch_output\）
.\.venv\Scripts\python.exe Python_Scripts\parts\batch.py

# 指定订单表和输出目录
.\.venv\Scripts\python.exe Python_Scripts\parts\batch.py Output_Data\orders.csv CAD_Models\batch_output

# 离线测试（不依赖 AutoCAD；8 通过 / 0 失败）
.\.venv\Scripts\python.exe Python_Scripts\tests\test_parts_offline.py
```

## 3.1 生成齿轮箱 2D 装配图（ZP-15）

```powershell
.\.venv\Scripts\python.exe Python_Scripts\gearbox_asm.py
```

运行后生成 5 个文件（DXF/PDF 在 `CAD_Models/`，BOM/PNG 在 `Output_Data/`）：

| 文件 | 位置 | 内容 |
|---|---|---|
| `gearbox_asm.dxf` | `CAD_Models/` | 装配图（主视图全剖，1:2，A2 图框） |
| `gearbox_asm.pdf` | `CAD_Models/` | 工程图 PDF（可直接打印/提交） |
| `gearbox_asm_preview.png` | `Output_Data/` | 预览图（4752×3360 像素） |
| `gearbox_bom.csv` | `Output_Data/` | 明细栏 BOM（Excel 可直接打开） |
| `gearbox_bom.md` | `Output_Data/` | 明细栏 BOM（Markdown 版，含参数摘要） |

设计参数（在 `Python_Scripts/gearbox_asm.py` 顶部修改）：模数 m=3，齿数 z1=20 / z2=60，
中心距 a=m×(z1+z2)/2=120，齿宽 b=30，传动比 i=3。
输入轴心 (0,0)，输出轴心 (0,120)，齿轮与轴同轴。
BOM 共 7 项：箱体、箱盖、大齿轮、小齿轮、输入轴、输出轴、滚动轴承 6204/6206。

## 3.2 生成齿轮箱 3D 装配体（C2：MES 订单 JSON → AutoCAD 3D）

> 先手动打开 AutoCAD 2020，脚本通过 COM 连接正在运行的实例。

```powershell
# 在仓库根目录运行
.\.venv\Scripts\python.exe Python_Scripts\gearbox_3d.py Output_Data\gearbox_order.json
```

流程：读 `Output_Data/gearbox_order.json` 并校验参数 → 由 m、z1、z2 算分度圆/齿顶圆/齿根圆、中心距 a 和传动比 i → 连接 AutoCAD 新建图纸 → 分图层建 3D 实体 → 切等轴测 + 概念样式 → 保存 DWG，同时输出预览截图、BOM、报告和 JSON 回执。

输出位置：

| 文件 | 位置 | 内容 |
|---|---|---|
| `gearbox_3d.dwg` | `CAD_Models/` | AutoCAD 3D 装配体（箱体、箱盖、齿轮、轴、轴承、螺栓） |
| `gearbox_3d_preview.png` | `Output_Data/` | AutoCAD 窗口截图（等轴测 + 概念样式，上箱盖抬升分解） |
| `gearbox_3d_bom.csv` | `Output_Data/` | 7 项明细（Excel 可直接打开） |
| `gearbox_3d_result.json` | `Output_Data/` | 订单回执：状态 DONE、计算几何、实体统计、关键体积 |
| `gearbox_3d_report.md` | `Output_Data/` | 生成报告（参数、模型统计、复现命令） |

建模说明（零基础看这里）：

- **坐标**：X 为轴向（轴沿 X），Z 为高度；输入轴心 (0,0,0)、输出轴心 (0,0,120)。
- **齿轮**：齿根圆柱轮体 + 轮毂 + z 个长方体轮齿；大齿轮相位错开半个齿距，啮合不打架。
- **箱体/箱盖**：外箱 − 内腔 − 座孔，再做结合面法兰；箱盖整体抬升 250 mm 露出齿轮。
- **轴承**：按 6204（20×47×14）和 6206（30×62×16）画简化套圈，每根轴两端各 1 件，共 4 件。
- **螺栓**：4 颗，装在箱盖法兰四角；中心线是红色 `CENTER` 图层，中文标题用黑体 `CN3D` 样式。
- **COM 小知识**：本机 AutoCAD 的 `AddBox`/`AddCylinder` 第一个参数是**中心点**；`Boolean` 常量是 0=并、1=交、2=差。
- **重跑**：脚本会先关闭旧的 `gearbox_3d.dwg`（以及遗留的临时 `DrawingN.dwg`）再新建图纸，不会覆盖或关闭其他图纸。
- **耗时**：约 98 个 3D 实体，建模约 1 秒，全程约 5~10 秒。

## 4. `orders.csv` 格式

文件位于 `Output_Data/orders.csv`。列名必须与零件函数的参数名一致；不相关的列留空即可。`id` 可选，留空时自动命名为 `<name>_<序号>`。

```csv
name,id,d,t,hole_d,holes,length,steps,w,h
flange,flange_120,120,16,11,4,,,,
shaft,shaft_40x120,40,,,,120,4,,
bracket,bracket_80x80,,8,6,,,,80,80
```

- `name`：零件类型（`flange` / `shaft` / `bracket`）
- `id`：输出文件名（不含 `.dwg`）
- 其余列：对应零件函数的参数

## 5. 加一种新零件（主程序零改动）

1. 在 `Python_Scripts/parts/` 下新建 `nut.py`（文件名就是零件名）。
2. 在里面写同名函数 `def nut(size: float, hole_d: float) -> ...`。
3. 给参数加 `float` 或 `int` 类型注解（批量脚本靠它转换数字）。
4. 在 `Output_Data/orders.csv` 里加一行，`name` 填 `nut`，相关列填参数值。
5. 在仓库根目录运行 `Python_Scripts\parts\batch.py`，新零件会自动被发现并生成。

## 6. 常见问题

**Q1：报错 `[WinError -2147221164] 没有注册类`？**
本机 AutoCAD 的 COM 注册指向了错误的老路径。需要把注册表里 `AutoCAD.Application` 的 `LocalServer32` 改到实际路径（本机是 `D:\CAD2020\AutoCAD 2020\acad.exe`）。改注册表前要先备份；也可以先手动打开 AutoCAD 再运行脚本试试。

**Q2：`SaveAs` 弹覆盖确认框导致卡住？**
脚本会在保存前自动删掉同名旧文件，正常不会弹窗。若仍弹出，手动关掉弹窗即可。

**Q3：中文注释乱码？**
文件都带 `# -*- coding: utf-8 -*-`，用 VS Code 以 UTF-8 打开即可。

**Q4：画出来的孔位置不对？**
法兰的孔心放在分布圆半径 `d/2 - hole_d` 上；如果要和参考图一样放在外圆上，把 `pitch_r` 改成 `d / 2`。
