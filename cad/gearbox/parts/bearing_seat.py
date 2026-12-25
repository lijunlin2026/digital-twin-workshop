# -*- coding: utf-8 -*-
"""轴承座（含滚动轴承简化画法）：座孔边界、轴承外框与交叉线。"""
try:  # 作为 parts 包导入时
    from ._sketch import DxfSketch
except ImportError:  # 直接运行本文件时
    from _sketch import DxfSketch


def bearing_seat(
    cx: float,
    cy: float,
    d: float,
    D: float,
    B: float,
    wall_x0: float = None,
    wall_x1: float = None,
    sketch=None,
):
    """在 (cx,cy) 画轴承座与轴承简化符号：内径 d、外径 D、宽度 B。"""
    d, D, B = float(d), float(D), float(B)
    if d <= 0 or D <= 0 or B <= 0 or D <= d:
        raise ValueError("需满足 D > d > 0 且 B > 0")
    if sketch is None:
        sketch = DxfSketch()

    bx0, bx1 = cx - B / 2, cx + B / 2
    by0, by1 = cy - D / 2, cy + D / 2
    # 轴承座孔边界：贯穿箱壁的座孔上下边线，以及两侧座孔端面线
    if wall_x0 is not None and wall_x1 is not None:
        for yy in (by0, by1):
            sketch.line(wall_x0, yy, wall_x1, yy, layer="OUTLINE")
        for xx in (wall_x0, wall_x1):
            sketch.line(xx, by0, xx, by1, layer="OUTLINE")
    # 滚动轴承简化画法：矩形外框 + 交叉对角线
    sketch.polyline([(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)],
                    closed=True, layer="OUTLINE")
    sketch.line(bx0, by0, bx1, by1, layer="THIN")
    sketch.line(bx0, by1, bx1, by0, layer="THIN")

    return {"center": (cx, cy), "d": d, "D": D, "B": B,
            "seat": (wall_x0, wall_x1, by0, by1)}


if __name__ == "__main__":  # 直接运行：生成一个轴承座示例 DXF
    s = DxfSketch()
    bearing_seat(55, 0, 20, 47, 14, 45, 65, sketch=s)
    s.save("bearing_seat_demo.dxf")
    print("已生成 bearing_seat_demo.dxf")
