# -*- coding: utf-8 -*-
"""轴类零件剖视（装配图用）：按轴段列表画水平阶梯轴外形。"""
try:  # 作为 parts 包导入时
    from ._sketch import DxfSketch
except ImportError:  # 直接运行本文件时
    from _sketch import DxfSketch


def shaft_section(segments, y: float = 0.0, sketch=None):
    """画水平轴：segments 为 [(x0, x1, d), ...]，y 为轴心线高度。"""
    if not segments:
        raise ValueError("segments 不能为空，格式 [(x0,x1,d), ...]")
    if sketch is None:
        sketch = DxfSketch()

    segs = []
    for x0, x1, d in segments:
        x0, x1, d = float(x0), float(x1), float(d)
        if d <= 0 or x1 <= x0:
            raise ValueError("轴段必须满足 d>0 且 x1>x0")
        segs.append((x0, x1, d))
    segs.sort(key=lambda item: item[0])

    for i, (x0, x1, d) in enumerate(segs):
        r = d / 2
        # 上、下轮廓线
        sketch.line(x0, y + r, x1, y + r, layer="OUTLINE")
        sketch.line(x0, y - r, x1, y - r, layer="OUTLINE")
        # 左端面：第一段，或与前一段不连续时
        if i == 0 or x0 > segs[i - 1][1] + 1e-9:
            sketch.line(x0, y - r, x0, y + r, layer="OUTLINE")
        # 与前一段的台阶肩线
        if i > 0 and abs(x0 - segs[i - 1][1]) <= 1e-9:
            prev_r = segs[i - 1][2] / 2
            if abs(prev_r - r) > 1e-9:
                lo, hi = sorted((prev_r, r))
                for sign in (1, -1):
                    ya, yb = sorted((y + sign * lo, y + sign * hi))
                    sketch.line(x0, ya, x0, yb, layer="OUTLINE")
        # 右端面：最后一段，或与后一段不连续时
        if i == len(segs) - 1 or x1 < segs[i + 1][0] - 1e-9:
            sketch.line(x1, y - r, x1, y + r, layer="OUTLINE")

    return {"segments": segs, "y": y}


if __name__ == "__main__":  # 直接运行：生成一个阶梯轴示例 DXF
    s = DxfSketch()
    shaft_section([(-110, -70, 16), (-70, 72, 20)], y=0, sketch=s)
    s.save("shaft_section_demo.dxf")
    print("已生成 shaft_section_demo.dxf")
