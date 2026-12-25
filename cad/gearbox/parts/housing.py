# -*- coding: utf-8 -*-
"""箱体/箱盖（分箱式）：画带轴承座孔、结合面法兰和螺栓的剖视轮廓。"""
try:  # 作为 parts 包导入时
    from ._sketch import DxfSketch
except ImportError:  # 直接运行本文件时
    from _sketch import DxfSketch


def _subtract(y0, y1, cuts):
    """从区间 [y0,y1] 中挖掉若干区间，返回剩余区间列表。"""
    pieces = [(y0, y1)]
    for c0, c1 in sorted(cuts):
        nxt = []
        for a, b in pieces:
            if c1 <= a or c0 >= b:
                nxt.append((a, b))
                continue
            if c0 > a:
                nxt.append((a, min(c0, b)))
            if c1 < b:
                nxt.append((max(c1, a), b))
        pieces = nxt
    return [(a, b) for a, b in pieces if b - a > 1e-6]


def _split_at(intervals, split_y):
    """把区间按 split_y 分成箱体（下）与箱盖（上）两部分。"""
    body, cover = [], []
    for a, b in intervals:
        if a < split_y:
            body.append((a, min(b, split_y)))
        if b > split_y:
            cover.append((max(a, split_y), b))
    return body, cover


def housing(
    inner_half: float,
    y_inner_bottom: float,
    y_inner_top: float,
    wall: float,
    split_y: float,
    openings,
    sketch=None,
    ear_ext: float = 22.0,
    ear_half: float = 8.0,
    bolt_half: float = 3.0,
):
    """画分箱式箱体与箱盖剖视。

    openings 为 [(轴心 y, 轴承外径 D), ...]，会在左右箱壁留出座孔。
    返回几何信息字典，供装配图标注使用。
    """
    if sketch is None:
        sketch = DxfSketch()
    ih, wl = float(inner_half), float(wall)
    yib, yit = float(y_inner_bottom), float(y_inner_top)
    split_y = float(split_y)
    if ih <= 0 or wl <= 0 or yit <= yib:
        raise ValueError("箱体尺寸不合法")
    if not (yib < split_y < yit):
        raise ValueError("split_y 必须位于箱体内腔范围内")

    xo = ih + wl  # 外壁半宽
    yb, yt = yib - wl, yit + wl  # 外底、外顶
    holes = [(float(cy) - float(D) / 2, float(cy) + float(D) / 2) for cy, D in openings]

    # 左右侧壁：挖掉座孔，再按结合面分成箱体（下）和箱盖（上）
    wall_ranges = _subtract(yb, yt, holes)
    body_ranges, cover_ranges = _split_at(wall_ranges, split_y)
    for x0, x1 in ((-xo, -ih), (ih, xo)):
        for a, b in body_ranges:
            sketch.hatch_polygon([(x0, a), (x1, a), (x1, b), (x0, b)],
                                 scale=2.0, angle=0.0)
        for a, b in cover_ranges:
            sketch.hatch_polygon([(x0, a), (x1, a), (x1, b), (x0, b)],
                                 scale=2.0, angle=90.0)

    # 底板（箱体）与顶板（箱盖）
    sketch.hatch_polygon([(-ih, yb), (ih, yb), (ih, yib), (-ih, yib)],
                         scale=2.0, angle=0.0)
    sketch.hatch_polygon([(-ih, yit), (ih, yit), (ih, yt), (-ih, yt)],
                         scale=2.0, angle=90.0)

    # 结合面法兰耳与连接螺栓
    if ear_ext > 0:
        ear_y0, ear_y1 = split_y - ear_half, split_y + ear_half
        for side in (-1, 1):
            ex_in = side * xo
            ex_out = side * (xo + ear_ext)
            xa, xb_ = sorted((ex_in, ex_out))
            bx = side * (xo + ear_ext / 2)  # 螺栓中心 X
            pieces = _subtract(xa, xb_, [(bx - bolt_half, bx + bolt_half)])
            for pa, pb in pieces:
                sketch.hatch_polygon([(pa, ear_y0), (pb, ear_y0), (pb, split_y), (pa, split_y)],
                                     scale=2.0, angle=0.0)
                sketch.hatch_polygon([(pa, split_y), (pb, split_y), (pb, ear_y1), (pa, ear_y1)],
                                     scale=2.0, angle=90.0)
            # 法兰耳外轮廓
            sketch.line(ex_out, ear_y0, ex_out, ear_y1, layer="OUTLINE")
            sketch.line(ex_out, ear_y1, ex_in, ear_y1, layer="OUTLINE")
            sketch.line(ex_out, ear_y0, ex_in, ear_y0, layer="OUTLINE")
            # 螺栓：六角头/螺母用矩形简化，中间为光杆
            bh = bolt_half + 2.3  # 头/螺母半宽
            ext = 7.0  # 头/螺母高度
            sh0, sh1 = ear_y0 - ext, ear_y1 + ext
            sketch.line(bx - bolt_half, ear_y0, bx - bolt_half, ear_y1, layer="THIN")
            sketch.line(bx + bolt_half, ear_y0, bx + bolt_half, ear_y1, layer="THIN")
            sketch.line(bx - bolt_half, sh0, bx - bolt_half, ear_y0, layer="THIN")
            sketch.line(bx + bolt_half, sh0, bx + bolt_half, ear_y0, layer="THIN")
            sketch.line(bx - bolt_half, ear_y1, bx - bolt_half, sh1, layer="THIN")
            sketch.line(bx + bolt_half, ear_y1, bx + bolt_half, sh1, layer="THIN")
            for ya, yb2 in ((sh0, ear_y0), (ear_y1, sh1)):
                sketch.polyline([(bx - bh, ya), (bx + bh, ya), (bx + bh, yb2), (bx - bh, yb2)],
                                closed=True, layer="THIN")
            sketch.line(bx, sh0 - 9, bx, sh1 + 9, layer="CENTER")

    # 外轮廓粗实线（有法兰耳的位置不画外壁竖线，耳与壁连成一体）
    sketch.line(-xo, yb, xo, yb, layer="OUTLINE")
    sketch.line(-xo, yt, xo, yt, layer="OUTLINE")
    for side in (-1, 1):
        xw = side * xo
        if ear_ext > 0:
            sketch.line(xw, yb, xw, split_y - ear_half, layer="OUTLINE")
            sketch.line(xw, split_y + ear_half, xw, yt, layer="OUTLINE")
        else:
            sketch.line(xw, yb, xw, yt, layer="OUTLINE")
    # 结合面分箱线（穿过侧壁与法兰耳，不穿内腔）
    echo = 0.0 if ear_ext <= 0 else ear_ext
    sketch.line(-xo - echo, split_y, -ih, split_y, layer="OUTLINE")
    sketch.line(ih, split_y, xo + echo, split_y, layer="OUTLINE")

    # 内腔轮廓（座孔处断开）
    inner_ranges = _subtract(yib, yit, holes)
    for x in (-ih, ih):
        for a, b in inner_ranges:
            sketch.line(x, a, x, b, layer="OUTLINE")
    sketch.line(-ih, yib, ih, yib, layer="OUTLINE")
    sketch.line(-ih, yit, ih, yit, layer="OUTLINE")

    return {
        "inner_half": ih,
        "wall": wl,
        "x_outer": xo,
        "y_outer_bottom": yb,
        "y_outer_top": yt,
        "split_y": split_y,
        "openings": holes,
        "ear_x": xo + ear_ext if ear_ext > 0 else xo,
    }


if __name__ == "__main__":  # 直接运行：生成一个箱体示例 DXF
    from .bearing_seat import bearing_seat

    s = DxfSketch()
    housing(45, -45, 225, 20, 60, [(0, 47), (120, 62)], sketch=s)
    for x in (-55, 55):
        bearing_seat(x, 0, 20, 47, 14, 45, 65, sketch=s)
        bearing_seat(x, 120, 30, 62, 16, 45, 65, sketch=s)
    s.save("housing_demo.dxf")
    print("已生成 housing_demo.dxf")
