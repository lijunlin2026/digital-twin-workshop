# 标准零件库（pyautocad 参数化绘图）

本目录是一个可扩展的 CAD 标准零件库。改参数不用改代码，读 `orders.csv` 就能批量生成 DWG。

> **仓库位置**：本文件位于仓库的 `cad/gearbox/` 目录。在仓库根目录重新生成装配图：
> ```powershell
> .\.venv\Scripts\python.exe cad\gearbox\gearbox_asm.py
> .\.venv\Scripts\python.exe cad\gearbox\tests\test_parts_offline.py
> ```
> 下文命令里的 `opencode文件夹` 指作者电脑上的本地同步目录，内容与本目录相同。

## 1. 目录结构

```
opencode文件夹/
├─ parts/                 # 零件库包
│  ├─ __init__.py         # 自动发现零件并注册到 PARTS
│  ├─ _cad.py             # AutoCAD 连接、画圆/线/字、保存 DWG
│  ├─ flange.py           # 法兰：flange(d, t, holes, hole_d)
│  ├─ shaft.py            # 阶梯轴：shaft(d, length, steps)
│  ├─ bracket.py          # L 型支架：bracket(w, h, t, hole_d)
│  ├─ _sketch.py          # DXF 画布：线、圆、字、剖面线（ezdxf）
│  ├─ gear.py             # 齿轮剖视：gear(m, z, b, shaft_d, ...)
│  ├─ shaft_section.py    # 轴段剖视：shaft_section(segments, y)
│  ├─ bearing_seat.py     # 轴承座/轴承：bearing_seat(cx, cy, d, D, B, ...)
│  ├─ housing.py          # 分箱式箱体+箱盖：housing(inner_half, ..., openings)
│  └─ batch.py            # 批量生成入口：读 orders.csv
├─ batch.py               # 兼容入口，转发到 parts.batch
├─ gearbox_asm.py         # 齿轮箱装配图 ZP-15：生成 DXF/BOM/PDF/PNG
├─ dxf_preview.py         # 把 DXF 用 Pillow 渲染成 PNG 和 PDF
├─ orders.csv             # 订单表（示例 7 条）
├─ gearbox_asm.dxf        # 齿轮箱装配图（DXF）
├─ gearbox_asm.pdf        # 齿轮箱装配图（A2 工程图 PDF）
├─ gearbox_asm_preview.png # 预览图
├─ gearbox_bom.csv/.md    # 装配明细栏（BOM）清单
├─ output/                # 批量生成的 DWG 放这里（自动创建）
├─ tests/
│  └─ test_parts_offline.py  # 离线测试（不需要打开 AutoCAD）
└─ README_零件库.md        # 本说明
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

在 `C:\Users\86157\Desktop\opencode文件夹` 打开终端：

```powershell
# 批量生成（二选一）
D:\digital-twin-workshop（CAD小组作业）\.venv\Scripts\python.exe batch.py
D:\digital-twin-workshop（CAD小组作业）\.venv\Scripts\python.exe -m parts.batch

# 指定订单表和输出目录
D:\digital-twin-workshop（CAD小组作业）\.venv\Scripts\python.exe batch.py orders.csv output

# 单独画一个示例
D:\digital-twin-workshop（CAD小组作业）\.venv\Scripts\python.exe parts\flange.py
D:\digital-twin-workshop（CAD小组作业）\.venv\Scripts\python.exe parts\shaft.py
D:\digital-twin-workshop（CAD小组作业）\.venv\Scripts\python.exe parts\bracket.py

# 离线测试（不依赖 AutoCAD）
D:\digital-twin-workshop（CAD小组作业）\.venv\Scripts\python.exe tests\test_parts_offline.py
```

## 3.1 生成齿轮箱装配图（ZP-15）

```powershell
# 在 C:\Users\86157\Desktop\opencode文件夹 下运行
D:\digital-twin-workshop（CAD小组作业）\.venv\Scripts\python.exe gearbox_asm.py
```

运行后会在当前目录生成 5 个文件：

| 文件 | 内容 |
|---|---|
| `gearbox_asm.dxf` | 装配图（主视图全剖，1:2，A2 图框） |
| `gearbox_asm.pdf` | 工程图 PDF（可直接打印/提交） |
| `gearbox_asm_preview.png` | 预览图（4752×3360 像素） |
| `gearbox_bom.csv` | 明细栏 BOM（Excel 可直接打开） |
| `gearbox_bom.md` | 明细栏 BOM（Markdown 版，含参数摘要） |

设计参数（在 `gearbox_asm.py` 顶部修改）：模数 m=3，齿数 z1=20 / z2=60，
中心距 a=m×(z1+z2)/2=120，齿宽 b=30，传动比 i=3。
输入轴心 (0,0)，输出轴心 (0,120)，齿轮与轴同轴。
BOM 共 7 项：箱体、箱盖、大齿轮、小齿轮、输入轴、输出轴、滚动轴承 6204/6206。

前提：电脑上要能启动 AutoCAD（pyautocad 通过 COM 控制它）。批量运行时会为每个订单新建一张图纸并另存为 `output\<id>.dwg`。

## 4. `orders.csv` 格式

列名必须与零件函数的参数名一致；不相关的列留空即可。`id` 可选，留空时自动命名为 `<name>_<序号>`。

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

1. 在 `parts/` 下新建 `nut.py`（文件名就是零件名）。
2. 在里面写同名函数 `def nut(size: float, hole_d: float) -> ...`。
3. 给参数加 `float` 或 `int` 类型注解（批量脚本靠它转换数字）。
4. 在 `orders.csv` 里加一行，`name` 填 `nut`，相关列填参数值。
5. 直接运行 `batch.py`，新零件会自动被发现并生成。

## 6. 常见问题

**Q1：报错 `[WinError -2147221164] 没有注册类`？**  
本机 AutoCAD 的 COM 注册指向了错误的老路径。需要把注册表里 `AutoCAD.Application` 的 `LocalServer32` 改到实际路径（本机是 `D:\CAD2020\AutoCAD 2020\acad.exe`）。改注册表前要先备份；也可以先手动打开 AutoCAD 再运行脚本试试。

**Q2：`SaveAs` 弹覆盖确认框导致卡住？**  
脚本会在保存前自动删掉同名旧文件，正常不会弹窗。若仍弹出，手动关掉弹窗即可。

**Q3：中文注释乱码？**  
文件都带 `# -*- coding: utf-8 -*-`，用 VS Code 以 UTF-8 打开即可。

**Q4：画出来的孔位置不对？**  
法兰的孔心放在分布圆半径 `d/2 - hole_d` 上；如果要和参考图一样放在外圆上，把 `pitch_r` 改成 `d / 2`。
