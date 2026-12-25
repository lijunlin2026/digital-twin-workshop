# -*- coding: utf-8 -*-
"""把生成的 DXF 渲染成 PNG 预览图和 PDF（基于 Pillow，不依赖 AutoCAD）。"""
import math
from pathlib import Path

import ezdxf
from PIL import Image, ImageDraw, ImageFont

FONT_PATH = r"C:\Windows\Fonts\simhei.ttf"
LAYER_COLORS = {
    "OUTLINE": (0, 0, 0),
    "THIN": (0, 0, 0),
    "HATCH": (60, 60, 60),
    "CENTER": (185, 35, 35),
    "DIM": (20, 75, 165),
    "TEXT": (0, 0, 0),
    "FRAME": (0, 0, 0),
}
_font_cache = {}


def _font(size):
    size = max(6, int(round(size)))
    if size not in _font_cache:
        _font_cache[size] = ImageFont.truetype(FONT_PATH, size)
    return _font_cache[size]


def _color(layer_name):
    return LAYER_COLORS.get(layer_name.upper(), (0, 0, 0))


def _hatch_polygons(entity):
    polys = []
    for path in entity.paths:
        pts = getattr(path, "vertices", None)
        if pts:
            polys.append([(float(p[0]), float(p[1])) for p in pts])
    return polys


def _clip_hatch_line(poly, ux, uy, nx, ny, c):
    """求直线 dot(p,n)=c 与多边形各边交点，按沿 u 方向参数排序返回线段。"""
    ts = []
    m = len(poly)
    for i in range(m):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % m]
        da = ax * nx + ay * ny - c
        db = bx * nx + by * ny - c
        if (da > 0 and db > 0) or (da < 0 and db < 0):
            continue
        if abs(db - da) < 1e-12:
            continue
        s = da / (da - db)
        if 0.0 <= s <= 1.0:
            px = ax + (bx - ax) * s
            py = ay + (by - ay) * s
            ts.append(px * ux + py * uy)
    ts.sort()
    return [(ts[i], ts[i + 1]) for i in range(0, len(ts) - 1, 2)]


def _draw_hatch(draw, entity, to_px, width_px, color):
    pattern = entity.pattern
    if pattern is None:
        return
    polys = _hatch_polygons(entity)
    if not polys:
        return
    for poly in polys:
        for pline in pattern.lines:
            angle = math.radians(pline.angle)
            ux, uy = math.cos(angle), math.sin(angle)
            nx, ny = -uy, ux
            bx, by = pline.base_point[0], pline.base_point[1]
            ox, oy = pline.offset[0], pline.offset[1]
            step = ox * nx + oy * ny
            if abs(step) < 1e-9:
                continue
            c0 = bx * nx + by * ny
            cs = [px * nx + py * ny for px, py in poly]
            k0 = math.floor((min(cs) - c0) / step) - 1
            k1 = math.ceil((max(cs) - c0) / step) + 1
            if k0 > k1:
                k0, k1 = k1, k0
            for k in range(k0, k1 + 1):
                c = c0 + k * step
                for t0, t1 in _clip_hatch_line(poly, ux, uy, nx, ny, c):
                    x0, y0 = ux * t0 + nx * c, uy * t0 + ny * c
                    x1, y1 = ux * t1 + nx * c, uy * t1 + ny * c
                    draw.line([to_px(x0, y0), to_px(x1, y1)], fill=color, width=1)


def _text_anchor(halign, valign):
    h = {0: "l", 1: "m", 2: "r"}.get(int(halign), "l")
    v = {0: "s", 1: "b", 2: "m", 3: "t"}.get(int(valign), "s")
    if v == "s":
        v = "s"
    return h + v


def _draw_text(img, draw, entity, to_px, px_per_mm, color):
    text = entity.dxf.text
    if not text:
        return
    halign = entity.dxf.get("halign", 0)
    valign = entity.dxf.get("valign", 0)
    if halign == 0 and valign == 0:
        pos = entity.dxf.insert
    else:
        pos = entity.dxf.get("align_point", entity.dxf.insert)
    px, py = to_px(pos[0], pos[1])
    height = float(entity.dxf.get("height", 5.0))
    font = _font(height * px_per_mm * 1.18)
    rotation = float(entity.dxf.get("rotation", 0.0)) % 360.0
    anchor = _text_anchor(halign, valign)
    if abs(rotation) < 1e-6:
        draw.text((px, py), text, font=font, fill=color, anchor=anchor)
        return
    # 非水平文字：先在临时透明图上绘制，再旋转贴回
    tmp = Image.new("RGBA", (10, 10))
    td = ImageDraw.Draw(tmp)
    bbox = td.textbbox((0, 0), text, font=font, anchor="lt")
    tw, th = max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1])
    pad = 4
    tile = Image.new("RGBA", (tw + 2 * pad, th + 2 * pad), (255, 255, 255, 0))
    ImageDraw.Draw(tile).text((pad, pad), text, font=font, fill=color + (255,), anchor="lt")
    rot = tile.rotate(rotation, expand=True, resample=Image.BICUBIC)
    # 以文字中心为旋转中心
    img.paste(rot, (int(round(px - rot.width / 2)), int(round(py - rot.height / 2))), rot)


def _entity_width(entity, layer, px_per_mm):
    lw = 25
    try:
        lw = int(layer.dxf.get("lineweight", 25))
    except Exception:
        pass
    if lw <= 0:
        lw = 25
    return max(1, int(round(lw / 100.0 * px_per_mm)))


def render_dxf(dxf_path, png_path, pdf_path=None, bounds=(-350, -350, 838, 490), px_per_mm=4.0):
    """读取 DXF 并渲染：px_per_mm 为每模型毫米像素数，4 即约 A2/200dpi。"""
    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()
    xmin, ymin, xmax, ymax = bounds
    width = int(round((xmax - xmin) * px_per_mm))
    height = int(round((ymax - ymin) * px_per_mm))
    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    def to_px(x, y):
        return ((x - xmin) * px_per_mm, (ymax - y) * px_per_mm)

    for entity in msp:
        etype = entity.dxftype()
        layer_name = entity.dxf.get("layer", "0")
        layer = doc.layers.get(layer_name) if layer_name in doc.layers else None
        color = _color(layer_name)
        lw = _entity_width(entity, layer, px_per_mm) if layer is not None else max(1, int(px_per_mm * 0.25))
        if etype == "LINE":
            s, e = entity.dxf.start, entity.dxf.end
            draw.line([to_px(s.x, s.y), to_px(e.x, e.y)], fill=color, width=lw)
        elif etype == "LWPOLYLINE":
            pts = [to_px(float(x), float(y)) for x, y in entity.get_points("xy")]
            if entity.closed and pts:
                pts.append(pts[0])
            if len(pts) >= 2:
                draw.line(pts, fill=color, width=lw, joint="curve")
        elif etype == "CIRCLE":
            c = entity.dxf.center
            r = float(entity.dxf.radius)
            x, y = to_px(c.x, c.y)
            rp = r * px_per_mm
            draw.ellipse([x - rp, y - rp, x + rp, y + rp], outline=color, width=lw)
        elif etype == "SOLID":
            verts = [(float(v.x), float(v.y)) for v in entity.wcs_vertices()]
            if len(verts) >= 3:
                draw.polygon([to_px(x, y) for x, y in verts], fill=color)
        elif etype == "HATCH":
            _draw_hatch(draw, entity, to_px, lw, color)
        elif etype == "TEXT":
            _draw_text(img, draw, entity, to_px, px_per_mm, color)

    png_path = Path(png_path)
    png_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(png_path)
    if pdf_path:
        pdf_path = Path(pdf_path)
        # 图纸按 1:2 打印为 A2（594×420 mm）；模型像素密度 4 px/mm 对应纸张 8 px/mm = 203.2 dpi
        dpi = px_per_mm * 2.0 * 25.4
        img.save(pdf_path, "PDF", resolution=dpi)
    return png_path, pdf_path
