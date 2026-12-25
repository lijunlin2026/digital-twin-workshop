# -*- coding: utf-8 -*-
"""DXF 草图工具：封装 ezdxf，供零件库与齿轮箱装配图共用。"""
import ezdxf
from ezdxf import enums, units

# 图层名 -> (颜色号, 线型, 线宽 1/100 mm)
LAYERS = {
    "OUTLINE": (7, "Continuous", 50),  # 粗实线：可见轮廓
    "THIN": (7, "Continuous", 25),  # 细实线：表格、引出线
    "HATCH": (8, "Continuous", 15),  # 剖面线
    "CENTER": (1, "CENTER", 18),  # 点划线：中心线、分度圆
    "DIM": (3, "Continuous", 18),  # 尺寸线
    "TEXT": (7, "Continuous", 18),  # 文字
    "FRAME": (7, "Continuous", 35),  # 图框
}

_ALIGN = {
    "left": enums.TextEntityAlignment.LEFT,
    "center": enums.TextEntityAlignment.CENTER,
    "right": enums.TextEntityAlignment.RIGHT,
    "middle_left": enums.TextEntityAlignment.MIDDLE_LEFT,
    "middle_center": enums.TextEntityAlignment.MIDDLE_CENTER,
    "middle_right": enums.TextEntityAlignment.MIDDLE_RIGHT,
    "top_left": enums.TextEntityAlignment.TOP_LEFT,
    "top_center": enums.TextEntityAlignment.TOP_CENTER,
    "top_right": enums.TextEntityAlignment.TOP_RIGHT,
    "bottom_left": enums.TextEntityAlignment.BOTTOM_LEFT,
    "bottom_center": enums.TextEntityAlignment.BOTTOM_CENTER,
    "bottom_right": enums.TextEntityAlignment.BOTTOM_RIGHT,
}


class DxfSketch:
    """用 ezdxf 在模型空间画线、圆、文字和剖面线。"""

    def __init__(self, doc=None):
        if doc is None:
            doc = ezdxf.new("R2010", setup=True)  # setup=True 加载线型
            doc.units = units.MM
        self.doc = doc
        self.msp = doc.modelspace()
        self._setup()

    def _setup(self):
        for name, (color, ltype, lw) in LAYERS.items():
            if name not in self.doc.layers:
                layer = self.doc.layers.add(name)
                layer.dxf.color = color
                layer.dxf.linetype = ltype
                layer.dxf.lineweight = lw
        if "CN" not in self.doc.styles:
            self.doc.styles.add("CN", font="simhei.ttf")  # 黑体，支持中文
        self.doc.header["$LTSCALE"] = 1.0
        self.doc.header["$LWDISPLAY"] = 1

    def line(self, x1, y1, x2, y2, layer="OUTLINE"):
        return self.msp.add_line((x1, y1), (x2, y2), dxfattribs={"layer": layer})

    def polyline(self, points, closed=False, layer="OUTLINE"):
        return self.msp.add_lwpolyline(
            points, close=closed, dxfattribs={"layer": layer}
        )

    def circle(self, cx, cy, r, layer="OUTLINE"):
        return self.msp.add_circle((cx, cy), r, dxfattribs={"layer": layer})

    def text(self, content, x, y, height=7.0, layer="TEXT", align="left", rotation=0.0):
        entity = self.msp.add_text(
            str(content),
            dxfattribs={
                "height": height,
                "style": "CN",
                "layer": layer,
                "rotation": rotation,
            },
        )
        entity.set_placement((x, y), align=_ALIGN.get(align, _ALIGN["left"]))
        return entity

    def hatch_polygon(self, points, pattern="ANSI31", scale=2.0, angle=0.0, layer="HATCH"):
        hatch = self.msp.add_hatch(color=256, dxfattribs={"layer": layer})
        hatch.paths.add_polyline_path(points, is_closed=True)
        hatch.set_pattern_fill(pattern, scale=scale, angle=angle)
        return hatch

    def arrow(self, x, y, dx, dy, length=12.0, half_w=2.2, layer="DIM"):
        """在 (x,y) 画箭头，尖端为 (x,y)，方向由 (dx,dy) 指定。"""
        import math

        norm = math.hypot(dx, dy) or 1.0
        ux, uy = dx / norm, dy / norm
        bx, by = x - ux * length, y - uy * length  # 底边中点
        px, py = -uy * half_w, ux * half_w  # 垂直方向
        return self.solid_triangle(
            (x, y), (bx + px, by + py), (bx - px, by - py), layer=layer
        )

    def solid_triangle(self, p1, p2, p3, layer="DIM"):
        return self.msp.add_solid([p1, p2, p3, p3], dxfattribs={"layer": layer})

    def dot(self, x, y, r=1.6, layer="DIM"):
        """实心小圆点：用窄三角形绕成的填充圆近似。"""
        import math

        pts = [(x + r * math.cos(i * math.pi / 4), y + r * math.sin(i * math.pi / 4)) for i in range(8)]
        for i in range(1, 7):
            self.solid_triangle(pts[0], pts[i], pts[i + 1], layer=layer)
        return None

    def save(self, path):
        self.doc.saveas(str(path))
        return path
