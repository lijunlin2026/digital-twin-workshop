# -*- coding: utf-8 -*-
"""齿轮箱装配图参数化生成：调用零件库绘图，输出 DXF、BOM 和预览。"""
import csv
import math
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent  # Python_Scripts 目录
ROOT = BASE_DIR.parent                      # 仓库根目录
CAD_DIR = ROOT / "CAD_Models"               # DWG/DXF/PDF 图纸
OUT_DIR = ROOT / "Output_Data"              # JSON/CSV/PNG 产物
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from parts._sketch import DxfSketch  # noqa: E402
from parts.bearing_seat import bearing_seat  # noqa: E402
from parts.gear import gear  # noqa: E402
from parts.housing import housing  # noqa: E402
from parts.shaft_section import shaft_section  # noqa: E402

# ------------------------- 设计参数 -------------------------
M = 3.0  # 模数
Z1, Z2 = 20, 60  # 小齿轮、大齿轮齿数
A = M * (Z1 + Z2) / 2  # 中心距 a = 120
B = 30.0  # 齿宽
ALPHA = 20.0  # 压力角
RATIO = Z2 / Z1  # 传动比 i = 3
SHAFT_D1, SHAFT_D2 = 20.0, 30.0  # 输入轴、输出轴直径
BRG1 = {"name": "6204", "d": 20.0, "D": 47.0, "B": 14.0}  # 输入轴轴承
BRG2 = {"name": "6206", "d": 30.0, "D": 62.0, "B": 16.0}  # 输出轴轴承

# ------------------------- 箱体几何 -------------------------
INNER_HALF = 45.0  # 内腔半宽（沿轴向）
WALL = 20.0  # 箱壁厚度
CLEAR = 12.0  # 齿轮与内腔的径向间隙
SPLIT_Y = A / 2  # 分箱面高度
EAR_EXT, EAR_HALF = 22.0, 8.0  # 法兰耳外伸、半高
BOLT_HALF = 3.0  # 连接螺栓半宽
TIP1 = M * (Z1 + 2) / 2  # 小齿轮齿顶半径 33
TIP2 = M * (Z2 + 2) / 2  # 大齿轮齿顶半径 93
Y_INNER_BOTTOM = -(TIP1 + CLEAR)  # 内腔底 -45
Y_INNER_TOP = A + TIP2 + CLEAR  # 内腔顶 225
WALL_CX = INNER_HALF + WALL / 2  # 轴承座中心 X = 55
WALL_OUTER = INNER_HALF + WALL  # 外壁半宽 65

# ------------------------- BOM 明细 -------------------------
BOM_ITEMS = [
    {"no": 1, "code": "XT-15", "name": "箱体", "qty": 1, "material": "HT200", "remark": "分箱式"},
    {"no": 2, "code": "GG-15", "name": "箱盖", "qty": 1, "material": "HT200", "remark": ""},
    {"no": 3, "code": "CL-15A", "name": "大齿轮 m3 z60", "qty": 1, "material": "45钢", "remark": ""},
    {"no": 4, "code": "CL-15B", "name": "小齿轮 m3 z20", "qty": 1, "material": "45钢", "remark": ""},
    {"no": 5, "code": "ZC-15A", "name": "输入轴 Φ20", "qty": 1, "material": "45钢", "remark": ""},
    {"no": 6, "code": "ZC-15B", "name": "输出轴 Φ30", "qty": 1, "material": "45钢", "remark": ""},
    {"no": 7, "code": "GB/T 276", "name": "滚动轴承", "qty": 4, "material": "GCr15", "remark": "6204/6206"},
]

SHEET_OUTER = (-350.0, -350.0, 838.0, 490.0)  # A2 图纸 1:2 对应模型边界
FRAME = (-330.0, -330.0, 818.0, 470.0)  # 内图框


def draw_balloon(sk, num, bx, by, tx, ty, r=10.0):
    """画序号球和引出线，指向零件上的点 (tx, ty)。"""
    sk.circle(bx, by, r, layer="OUTLINE")
    sk.text(str(num), bx, by, height=10.0, align="middle_center")
    dx, dy = tx - bx, ty - by
    length = math.hypot(dx, dy) or 1.0
    ux, uy = dx / length, dy / length
    sk.line(bx + ux * r, by + uy * r, tx, ty, layer="THIN")
    sk.arrow(tx, ty, ux, uy, length=10.0, half_w=2.2, layer="THIN")


def dim_vertical(sk, x_dim, y1, y2, x_ext_start, label, text_h=8.5):
    """竖直尺寸：y1 到 y2，尺寸线在 x_dim，尺寸界线从 x_ext_start 引出。"""
    sk.line(x_ext_start, y1, x_dim - 6, y1, layer="DIM")
    sk.line(x_ext_start, y2, x_dim - 6, y2, layer="DIM")
    sk.line(x_dim, y1, x_dim, y2, layer="DIM")
    sk.arrow(x_dim, y1, 0, -1, length=11, half_w=2.2, layer="DIM")
    sk.arrow(x_dim, y2, 0, 1, length=11, half_w=2.2, layer="DIM")
    sk.text(label, x_dim - 8, (y1 + y2) / 2, height=text_h, align="middle_center", rotation=90)


def dim_horizontal(sk, y_dim, x1, x2, y_ext_start, label, text_h=8.5):
    """水平尺寸：x1 到 x2，尺寸线在 y_dim，尺寸界线从 y_ext_start 引出。"""
    sk.line(x1, y_ext_start, x1, y_dim + 6, layer="DIM")
    sk.line(x2, y_ext_start, x2, y_dim + 6, layer="DIM")
    sk.line(x1, y_dim, x2, y_dim, layer="DIM")
    sk.arrow(x1, y_dim, -1, 0, length=10, half_w=2.2, layer="DIM")
    sk.arrow(x2, y_dim, 1, 0, length=10, half_w=2.2, layer="DIM")
    sk.text(label, (x1 + x2) / 2, y_dim + 4, height=text_h, align="bottom_center")


def draw_grid(sk, x0, y_top, widths, heights, layer="THIN"):
    """画表格网格，返回列边界 xs 与行边界 ys（自上而下）。"""
    xs = [x0]
    for width in widths:
        xs.append(xs[-1] + width)
    ys = [y_top]
    for height in heights:
        ys.append(ys[-1] - height)
    for x in xs:
        sk.line(x, ys[0], x, ys[-1], layer=layer)
    for y in ys:
        sk.line(xs[0], y, xs[-1], y, layer=layer)
    return xs, ys


def draw_bom_table(sk, x0=250.0, y_top=54.0, row_h=28.0):
    """按 GB/T 10609.2 风格画明细栏：表头在最下，序号 1 紧挨表头。"""
    widths = [40, 110, 200, 50, 70, 98]
    heights = [row_h] * (len(BOM_ITEMS) + 1)
    xs, ys = draw_grid(sk, x0, y_top, widths, heights)
    rows = []
    for item in sorted(BOM_ITEMS, key=lambda d: d["no"], reverse=True):
        rows.append([str(item["no"]), item["code"], item["name"], str(item["qty"]),
                     item["material"], item["remark"]])
    rows.append(["序号", "代号", "名称", "数量", "材料", "备注"])
    aligns = ["middle_center", "middle_center", "middle_left", "middle_center",
              "middle_center", "middle_left"]
    for r, row in enumerate(rows):
        cy = (ys[r] + ys[r + 1]) / 2
        is_header = r == len(rows) - 1
        for c, value in enumerate(row):
            if not value:
                continue
            if aligns[c] == "middle_left":
                sk.text(value, xs[c] + 6, cy, height=8.5, align="middle_left")
            else:
                sk.text(value, (xs[c] + xs[c + 1]) / 2, cy, height=9.0 if is_header else 8.5,
                        align="middle_center")
    # 明细栏外框加粗
    sk.polyline([(xs[0], ys[0]), (xs[-1], ys[0]), (xs[-1], ys[-1]), (xs[0], ys[-1])],
                closed=True, layer="OUTLINE")
    return xs, ys


def draw_parameter_table(sk, x0=548.0, y_top=438.0, row_h=28.0):
    """右上角主要参数表。"""
    rows = [
        ("项目", "数值"),
        ("中心距 a", f"{A:g} mm"),
        ("模数 m", f"{M:g} mm"),
        ("齿数 z1/z2", f"{Z1}/{Z2}"),
        ("齿宽 b", f"{B:g} mm"),
        ("传动比 i", f"{RATIO:g}"),
        ("压力角 α", f"{ALPHA:g}°"),
    ]
    widths = [110, 160]
    xs, ys = draw_grid(sk, x0, y_top, widths, [row_h] * len(rows))
    for r, (key, value) in enumerate(rows):
        cy = (ys[r] + ys[r + 1]) / 2
        h = 9.5 if r == 0 else 9.0
        sk.text(key, xs[0] + 8, cy, height=h, align="middle_left")
        sk.text(value, xs[1] + 8, cy, height=h, align="middle_left")
    sk.polyline([(xs[0], ys[0]), (xs[-1], ys[0]), (xs[-1], ys[-1]), (xs[0], ys[-1])],
                closed=True, layer="OUTLINE")
    return xs, ys


def draw_title_block(sk, x0=250.0, y_top=-170.0, x1=818.0, y_bottom=-330.0, xm=560.0):
    """标题栏：左侧签署栏，右侧校名、图名、图号。"""
    sk.polyline([(x0, y_top), (x1, y_top), (x1, y_bottom), (x0, y_bottom)],
                closed=True, layer="OUTLINE")
    sk.line(xm, y_top, xm, y_bottom, layer="OUTLINE")  # 左右分界
    # 左侧 5 行，每行高 32
    row_ys = [-170.0, -202.0, -234.0, -266.0, -298.0, -330.0]
    for y in row_ys[1:-1]:
        sk.line(x0, y, xm, y, layer="THIN")
    # 前 4 行的竖向分格：标签1 58 / 值1 112 / 标签2 58 / 值2 82
    xs = [250.0, 308.0, 420.0, 478.0, 560.0]
    for x in xs[1:-1]:
        sk.line(x, row_ys[0], x, row_ys[-2], layer="THIN")
    cells = [
        ("设计", "张硕凯", "日期", "2026.10"),
        ("审核", "", "比例", "1:2"),
        ("工艺", "", "阶段标记", ""),
        ("批准", "", "图幅", "A2"),
    ]
    for r, (l1, v1, l2, v2) in enumerate(cells):
        cy = (row_ys[r] + row_ys[r + 1]) / 2
        sk.text(l1, (xs[0] + xs[1]) / 2, cy, height=9.0, align="middle_center")
        if v1:
            sk.text(v1, (xs[1] + xs[2]) / 2, cy, height=9.0, align="middle_center")
        sk.text(l2, (xs[2] + xs[3]) / 2, cy, height=9.0, align="middle_center")
        if v2:
            sk.text(v2, (xs[3] + xs[4]) / 2, cy, height=9.0, align="middle_center")
    # 第 5 行：张数
    cy = (row_ys[4] + row_ys[5]) / 2
    sk.text("张数", (xs[0] + xs[1]) / 2, cy, height=9.0, align="middle_center")
    sk.text("共 1 张      第 1 张", (xs[1] + xs[4]) / 2, cy, height=9.0, align="middle_center")
    # 右侧：校名 / 图名 / 图号
    sk.line(xm, -222.0, x1, -222.0, layer="THIN")
    sk.line(xm, -282.0, x1, -282.0, layer="THIN")
    sk.text("南昌职业大学", (xm + x1) / 2, (-170 - 222) / 2, height=14.0, align="middle_center")
    sk.text("齿轮箱装配示意", (xm + x1) / 2, (-222 - 282) / 2, height=16.0, align="middle_center")
    sk.text("ZP-15", (xm + x1) / 2, (-282 - 330) / 2, height=15.0, align="middle_center")


def draw_tech_requirements(sk, x=-310.0, y=-174.0):
    """左下角技术要求。"""
    sk.text("技术要求", x, y, height=10.0, align="left")
    lines = [
        "1. 未注尺寸按装配关系确定，单位为 mm。",
        "2. 齿轮啮合侧隙按 GB/T 10095 执行。",
        "3. 轴承内圈轴向固定，外圈一端定位。",
        "4. 箱体与箱盖结合面涂密封胶。",
    ]
    for i, line in enumerate(lines, 1):
        sk.text(line, x + 6, y - 6 - i * 22, height=7.5, align="left")


def build_assembly(sketch):
    """在 sketch 上画齿轮箱主视图及各零件。"""
    # 1) 箱体 + 箱盖（含左右壁座孔、结合面法兰）
    housing(
        INNER_HALF, Y_INNER_BOTTOM, Y_INNER_TOP, WALL, SPLIT_Y,
        openings=[(0.0, BRG1["D"]), (A, BRG2["D"])],
        sketch=sketch, ear_ext=EAR_EXT, ear_half=EAR_HALF, bolt_half=BOLT_HALF,
    )
    # 2) 齿轮：小齿轮在输入轴 (0,0)，大齿轮在输出轴 (0,a)
    g1 = gear(M, Z1, B, SHAFT_D1, x=0.0, y=0.0, hatch_angle=0.0, sketch=sketch)
    g2 = gear(M, Z2, B, SHAFT_D2, x=0.0, y=A, hatch_angle=90.0, sketch=sketch)
    # 3) 输入轴、输出轴（与对应齿轮同轴线）
    shaft_section([(-110, -70, 16.0), (-70, 72, SHAFT_D1)], y=0.0, sketch=sketch)
    shaft_section([(-72, 72, SHAFT_D2), (72, 110, 24.0)], y=A, sketch=sketch)
    # 4) 四个轴承座（含滚动轴承简化符号）：6204 两个、6206 两个
    for cx in (-WALL_CX, WALL_CX):
        wx0, wx1 = cx - WALL / 2, cx + WALL / 2
        bearing_seat(cx, 0.0, BRG1["d"], BRG1["D"], BRG1["B"], wx0, wx1, sketch=sketch)
        bearing_seat(cx, A, BRG2["d"], BRG2["D"], BRG2["B"], wx0, wx1, sketch=sketch)

    # 5) 两条轴心线（点划线）与齿轮啮合分度线
    for y_axis in (0.0, A):
        sketch.line(-132, y_axis, 132, y_axis, layer="CENTER")
    # 啮合节点标记
    sketch.circle(0.0, g1["pitch_r"], 1.8, layer="CENTER")
    sketch.line(-20, g1["pitch_r"], 20, g1["pitch_r"], layer="CENTER")

    # 6) 尺寸标注
    dim_vertical(sketch, -238.0, 0.0, A, -112.0, "a=120")
    dim_horizontal(sketch, 278.0, -B / 2, B / 2, 216.0, "b=30")

    # 7) 件号引出标注（序号与 BOM 一致）
    draw_balloon(sketch, 1, -190.0, -118.0, -26.0, -55.0)  # 箱体
    draw_balloon(sketch, 2, -190.0, 318.0, -28.0, 235.0)  # 箱盖
    draw_balloon(sketch, 3, 178.0, 195.0, 13.0, 165.0)  # 大齿轮
    draw_balloon(sketch, 4, -190.0, -42.0, -13.0, -12.0)  # 小齿轮
    draw_balloon(sketch, 5, -190.0, 72.0, -98.0, 5.0)  # 输入轴
    draw_balloon(sketch, 6, 178.0, 158.0, 106.0, 127.0)  # 输出轴
    draw_balloon(sketch, 7, 178.0, 55.0, 62.0, 7.0)  # 滚动轴承

    # 8) 视图名称
    sketch.text("主视图（全剖） 1:2", 0.0, -138.0, height=9.0, align="middle_center")
    return {"gear1": g1, "gear2": g2}


def draw_sheet(sketch):
    """图框、明细栏、参数表、标题栏、技术要求。"""
    # 外图框（裁切线）与内图框
    x0, y0, x1, y1 = SHEET_OUTER
    sketch.polyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], closed=True, layer="THIN")
    fx0, fy0, fx1, fy1 = FRAME
    sketch.polyline([(fx0, fy0), (fx1, fy0), (fx1, fy1), (fx0, fy1)],
                    closed=True, layer="FRAME")
    draw_bom_table(sketch)
    draw_parameter_table(sketch)
    draw_title_block(sketch)
    draw_tech_requirements(sketch)


def export_bom(out_dir: Path):
    """导出 BOM 清单：CSV（Excel 可直接打开）和 Markdown。"""
    csv_path = out_dir / "gearbox_bom.csv"
    md_path = out_dir / "gearbox_bom.md"
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["序号", "代号", "名称", "数量", "材料", "备注"])
        for item in BOM_ITEMS:
            writer.writerow([item["no"], item["code"], item["name"], item["qty"],
                             item["material"], item["remark"]])
    lines = [
        "# 齿轮箱装配示意 BOM 清单（ZP-15）",
        "",
        "| 序号 | 代号 | 名称 | 数量 | 材料 | 备注 |",
        "|---|---|---|---|---|---|",
    ]
    for item in BOM_ITEMS:
        lines.append(
            f"| {item['no']} | {item['code']} | {item['name']} | {item['qty']} | "
            f"{item['material']} | {item['remark']} |"
        )
    lines += [
        "",
        "## 主要参数",
        "",
        f"- 模数 m = {M:g} mm",
        f"- 齿数 z1 / z2 = {Z1} / {Z2}",
        f"- 中心距 a = m×(z1+z2)/2 = {A:g} mm",
        f"- 齿宽 b = {B:g} mm",
        f"- 传动比 i = z2/z1 = {RATIO:g}",
        f"- 压力角 α = {ALPHA:g}°",
        f"- 输入轴心 (0, 0)，输出轴心 (0, {A:g})，齿轮与轴同轴。",
    ]
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return csv_path, md_path


def generate(out_dir=None, make_preview=True, cad_dir=None):
    """生成 DXF、PDF、BOM、预览图，返回生成的文件路径字典。

    默认：DXF/PDF 放 CAD_Models/，BOM/预览图放 Output_Data/；
    测试传入 out_dir 时，所有文件都放到该目录。
    """
    custom = out_dir is not None
    out_dir = Path(out_dir or OUT_DIR).resolve()
    cad_dir = Path(cad_dir or (out_dir if custom else CAD_DIR)).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    cad_dir.mkdir(parents=True, exist_ok=True)
    sketch = DxfSketch()
    sketch.doc.header["$INSUNITS"] = 4  # 毫米
    sketch.doc.header["$PROJECTNAME"] = "ZP-15 齿轮箱装配图"
    build_assembly(sketch)
    draw_sheet(sketch)

    auditor = sketch.doc.audit()
    if auditor.has_errors:
        raise RuntimeError(f"DXF 检查发现 {len(auditor.errors)} 个错误")

    dxf_path = cad_dir / "gearbox_asm.dxf"
    sketch.save(dxf_path)
    csv_path, md_path = export_bom(out_dir)
    files = {"dxf": dxf_path, "bom_csv": csv_path, "bom_md": md_path}
    if make_preview:
        try:
            from dxf_preview import render_dxf
            png_path = out_dir / "gearbox_asm_preview.png"
            pdf_path = cad_dir / "gearbox_asm.pdf"
            render_dxf(dxf_path, png_path, pdf_path, bounds=SHEET_OUTER)
            files["preview_png"] = png_path
            files["pdf"] = pdf_path
        except Exception as exc:  # 预览失败不影响主交付文件
            print(f"[提示] 预览生成失败：{exc}")
    return files


def main():
    files = generate()
    print("齿轮箱装配图生成完成：")
    for key, path in files.items():
        print(f"  {key}: {path.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
