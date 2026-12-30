# -*- coding: utf-8 -*-
"""齿轮轴向剖视（装配图用）：画轮体剖面线、齿顶线、齿根线、分度线。"""
try:  # 作为 parts 包导入时
    from ._sketch import DxfSketch
except ImportError:  # 直接运行本文件时
    from _sketch import DxfSketch


def gear(
    m: float,
    z: int,
    b: float,
    shaft_d: float,
    x: float = 0.0,
    y: float = 0.0,
    hatch_angle: float = 0.0,
    sketch=None,
):
    """画齿轮剖视：模数 m、齿数 z、齿宽 b、轴径 shaft_d，圆心 (x,y)。"""
    m = float(m)
    z = int(z)
    b = float(b)
    shaft_d = float(shaft_d)
    if m <= 0 or z < 6 or b <= 0 or shaft_d <= 0:
        raise ValueError("m、b、shaft_d 必须大于 0，z 至少为 6")
    if sketch is None:
        sketch = DxfSketch()

    d = m * z  # 分度圆直径
    da = m * (z + 2)  # 齿顶圆直径
    df = m * (z - 2.5)  # 齿根圆直径
    r_shaft = shaft_d / 2  # 轴半径
    r_pitch = d / 2  # 分度圆半径
    r_tip = da / 2  # 齿顶圆半径
    r_root = df / 2  # 齿根圆半径
    if r_root <= r_shaft:
        raise ValueError("齿根圆必须大于轴径，请减小 shaft_d 或增大 z")

    x0, x1 = x - b / 2, x + b / 2
    # 轮体剖面（轴表面到齿根圆之间）画剖面线，轮齿部分按制图规范不剖
    for sign in (1, -1):
        ya, yb = sorted((y + sign * r_shaft, y + sign * r_root))
        sketch.hatch_polygon(
            [(x0, ya), (x1, ya), (x1, yb), (x0, yb)],
            pattern="ANSI31",
            scale=1.4,
            angle=hatch_angle,
        )
        # 齿顶线、齿根线
        sketch.line(x0, y + sign * r_tip, x1, y + sign * r_tip, layer="OUTLINE")
        sketch.line(x0, y + sign * r_root, x1, y + sign * r_root, layer="OUTLINE")
        # 齿轮两端面：从轴表面画到齿顶（含轮体与轮齿）
        sketch.line(x0, y + sign * r_shaft, x0, y + sign * r_tip, layer="OUTLINE")
        sketch.line(x1, y + sign * r_shaft, x1, y + sign * r_tip, layer="OUTLINE")
        # 分度线（点划线）
        yp = y + sign * r_pitch
        sketch.line(x0 - 3, yp, x1 + 3, yp, layer="CENTER")

    return {
        "d": d,
        "da": da,
        "df": df,
        "b": b,
        "pitch_r": r_pitch,
        "tip_r": r_tip,
        "root_r": r_root,
        "center": (x, y),
    }


if __name__ == "__main__":  # 直接运行：生成一个齿轮示例 DXF
    s = DxfSketch()
    gear(3, 20, 30, 20, 0, 0, sketch=s)
    s.save("gear_demo.dxf")
    print("已生成 gear_demo.dxf")
