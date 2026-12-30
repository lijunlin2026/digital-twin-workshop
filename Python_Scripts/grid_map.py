# -*- coding: utf-8 -*-
"""
B 角色 —— 数字孪生车间地图：DXF 图纸  ->  栅格地图

命令：
    python Python_Scripts\grid_map.py               # 读 CAD_Models/workshop.dxf，输出到 Output_Data/build/
    python grid_map.py --res 0.1 --inflate 0.4      # 换分辨率 / 换安全膨胀

产出（三个文件，全组都依赖它）：
    Output_Data/build/grid.npz        obstacle: uint8 二维数组，1=障碍，0=可通行
    Output_Data/build/map_meta.json   分辨率、坐标原点、尺寸、充电桩坐标
    Output_Data/build/map_preview.png 人眼可看的预览图（写测试报告时截图用）

对外的接口（A 角色定的契约，其他模块只准这样调用）：
    load_map(build_dir)              -> (free: bool[H,W], meta: dict)
    world_to_cell(x, y, meta)        -> (i, j)
    cell_to_world(i, j, meta)        -> (x, y)

坐标约定（非常重要，写在接口文档里）：
    * 世界坐标（米），原点 = 图纸左下角
    * 栅格下标 (i=行/对应 y, j=列/对应 x)，i 向上为增，j 向右为增
    * 栅格 (i,j) 的中心点 = (origin_x + (j+0.5)*res, origin_y + (i+0.5)*res)
"""

from __future__ import annotations

import argparse
import json
import math
from collections import deque
from pathlib import Path

import numpy as np

import config

# 图层名包含这些关键字 -> 当作障碍物建模（大小写不敏感）
OBSTACLE_LAYER_KEYS = ("wall", "equip", "machine", "shelf", "pillar", "obstacle", "rack")
# 图层名包含这些关键字 -> 只记录坐标，不当障碍（小车要去的地方）
POI_LAYER_KEYS = {"charger": "charger", "charge": "charger", "station": "charger"}


# ============================================================
# 一、读 DXF
# ============================================================
def _explode(entity):
    """INSERT（图块）展开成里面的实体；普通实体原样返回。"""
    if entity.dxftype() == "INSERT":
        try:
            return list(entity.virtual_entities())
        except Exception:
            return []
    return [entity]


def _flatten(entity, tol_mm=10.0):
    """任意 DXF 实体 -> 折线点列 [(x,y), ...] + 是否闭合。单位仍是图纸单位。"""
    from ezdxf import path as ezpath

    try:
        p = ezpath.make_path(entity)
    except Exception:
        return [], False
    if p is None:
        return [], False
    try:
        pts = [(v.x, v.y) for v in p.flattening(tol_mm)]
    except Exception:
        return [], False
    if len(pts) < 2:
        return [], False
    return pts, bool(p.is_closed)


def read_dxf(dxf_path, unit_scale=0.001):
    """
    解析 DXF，返回:
        shapes: [("fill", [(x,y)...]) 或 ("stroke", [(x,y)...])]  单位：米
        pois:   {"charger": [(x,y), ...]}
    """
    import ezdxf

    doc = ezdxf.readfile(str(dxf_path))
    msp = doc.modelspace()

    shapes, pois = [], []

    for entity in msp:
        layer = (entity.dxf.layer or "").lower()

        # 1) 充电桩之类的兴趣点
        poi_key = next((v for k, v in POI_LAYER_KEYS.items() if k in layer), None)
        if poi_key:
            pts, _ = _flatten(entity, 20.0)
            if pts:
                xs = [p[0] * unit_scale for p in pts]
                ys = [p[1] * unit_scale for p in pts]
                pois.append((poi_key, ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)))
            continue

        # 2) 障碍物
        if not any(k in layer for k in OBSTACLE_LAYER_KEYS):
            continue

        is_wall = "wall" in layer
        for sub in _explode(entity):
            pts, closed = _flatten(sub, 10.0)
            if len(pts) < 2:
                continue
            pts = [(x * unit_scale, y * unit_scale) for x, y in pts]
            # 墙：闭合多段线代表"墙体中心线"，要按厚度描边，不能填充
            # 设备：闭合多段线代表"实心设备"，填充
            if closed and not is_wall:
                shapes.append(("fill", pts))
            else:
                shapes.append(("stroke", pts))

    poi_map = {}
    for key, xy in pois:
        poi_map.setdefault(key, []).append([round(xy[0], 3), round(xy[1], 3)])
    return shapes, poi_map


# ============================================================
# 二、栅格化
# ============================================================
def _polygon_mask(px, py, poly):
    """向量化"点在多边形内"判断（射线交叉法，支持凹多边形）。"""
    inside = np.zeros(px.shape, dtype=bool)
    n = len(poly)
    for k in range(n):
        x1, y1 = poly[k]
        x2, y2 = poly[(k + 1) % n]
        if y1 == y2:
            continue
        cond = (y1 > py) != (y2 > py)
        xin = (x2 - x1) * (py - y1) / (y2 - y1) + x1
        inside ^= cond & (px < xin)
    return inside


def _segment_mask(px, py, a, b, half_w):
    """点到线段的距离 <= half_w 的格子置 1（把线当成有宽度的墙来糊）。"""
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return (px - ax) ** 2 + (py - ay) ** 2 <= half_w ** 2
    t = np.clip(((px - ax) * dx + (py - ay) * dy) / l2, 0.0, 1.0)
    qx, qy = ax + t * dx, ay + t * dy
    return (px - qx) ** 2 + (py - qy) ** 2 <= half_w ** 2


def _bounds(shapes, res, margin=0.6):
    xs = [p[0] for _, pts in shapes for p in pts]
    ys = [p[1] for _, pts in shapes for p in pts]
    if not xs:
        raise ValueError("DXF 里没有找到任何障碍物实体，请检查图层名是否包含 WALL/EQUIPMENT 等关键字")
    x0 = math.floor((min(xs) - margin) / res) * res
    y0 = math.floor((min(ys) - margin) / res) * res
    x1 = math.ceil((max(xs) + margin) / res) * res
    y1 = math.ceil((max(ys) + margin) / res) * res
    return x0, y0, x1, y1


def _shift_or(acc, mask, di, dj):
    """把 mask 整体平移 (di,dj) 后按位或进 acc（用于膨胀，避免依赖 scipy）。"""
    h, w = mask.shape
    si0, si1 = max(0, -di), h - max(0, di)
    sj0, sj1 = max(0, -dj), w - max(0, dj)
    di0, di1 = max(0, di), h - max(0, -di)
    dj0, dj1 = max(0, dj), w - max(0, -dj)
    if si0 >= si1 or sj0 >= sj1:
        return
    acc[di0:di1, dj0:dj1] |= mask[si0:si1, sj0:sj1]


def inflate(mask, radius_cells):
    """
    圆形膨胀：障碍物向外扩 radius_cells 个格子 = 给小车半径留安全距离。

    注意这里用 ceil 向上取整：宁可多膨胀半格保守一点，也不能少膨胀半格导致擦墙。
    """
    r = int(math.ceil(radius_cells - 1e-9))
    if r <= 0:
        return mask
    offsets = [(di, dj) for di in range(-r, r + 1) for dj in range(-r, r + 1)
               if di * di + dj * dj <= r * r]
    out = np.zeros_like(mask)
    for di, dj in offsets:
        _shift_or(out, mask, di, dj)
    return out


def _flood_from_border(free):
    """从图幅边界向内洪水填充，返回"厂房外部"的格子。"""
    h, w = free.shape
    outside = np.zeros_like(free)
    q = deque()
    for i in range(h):
        for j in (0, w - 1):
            if free[i, j] and not outside[i, j]:
                outside[i, j] = True
                q.append((i, j))
    for j in range(w):
        for i in (0, h - 1):
            if free[i, j] and not outside[i, j]:
                outside[i, j] = True
                q.append((i, j))
    while q:
        i, j = q.popleft()
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ni, nj = i + di, j + dj
            if 0 <= ni < h and 0 <= nj < w and free[ni, nj] and not outside[ni, nj]:
                outside[ni, nj] = True
                q.append((ni, nj))
    return outside


def build_map(dxf_path=None, out_dir=None, res=None, inflate_m=None,
              wall_thickness=None, seal=True, unit_scale=0.001, preview=True):
    dxf_path = Path(dxf_path or config.DXF_PATH)
    out_dir = Path(out_dir or config.BUILD_DIR)
    res = float(res if res is not None else config.MAP_RESOLUTION_M)
    inflate_m = float(inflate_m if inflate_m is not None else config.ROBOT_RADIUS_M)
    wall_thickness = float(wall_thickness if wall_thickness is not None else config.WALL_THICKNESS_M)
    out_dir.mkdir(parents=True, exist_ok=True)

    shapes, pois = read_dxf(dxf_path, unit_scale)
    if not shapes:
        raise ValueError(f"{dxf_path} 里没有解析到障碍物，请确认图层名（WALL / EQUIPMENT / PILLAR ...）")

    x0, y0, x1, y1 = _bounds(shapes, res)
    w = int(round((x1 - x0) / res))
    h = int(round((y1 - y0) / res))

    xs = x0 + (np.arange(w) + 0.5) * res
    ys = y0 + (np.arange(h) + 0.5) * res
    px, py = np.meshgrid(xs, ys)          # py 随行(i)变化，px 随列(j)变化
    flat_x, flat_y = px.ravel(), py.ravel()

    raw = np.zeros((h, w), dtype=bool)
    for kind, pts in shapes:
        if kind == "fill":
            raw |= _polygon_mask(flat_x, flat_y, pts).reshape(h, w)
        else:
            half = wall_thickness / 2.0
            for a, b in zip(pts[:-1], pts[1:]):
                raw |= _segment_mask(px, py, a, b, half)
            if pts[0] == pts[-1] and len(pts) > 3:   # 兜底：闭合但没标记 closed
                raw |= _segment_mask(px, py, pts[-1], pts[0], half)

    sealed = 0
    if seal:
        outside = _flood_from_border(~raw)
        free_total = (~raw).sum()
        if free_total and outside.sum() > 0.6 * free_total:
            print("[警告] 厂房外墙不是闭合的（可能开了大门），已跳过“封外部”处理")
        else:
            raw |= outside
            sealed = int(outside.sum())

    # 保守膨胀：除了小车半径，再加"半格对角线"。
    # 因为栅格是按格心判定通行的，一个"可通行格"的角落可能比格心更靠近障碍；
    # 加上 0.707*res 之后，任何穿过可通行格的路径，与真实障碍的距离都 >= 小车半径。
    inflate_eff = inflate_m + res * 0.7071
    obstacle = inflate(raw, inflate_eff / res)

    meta = {
        "source": str(dxf_path.name),
        "resolution": res,
        "origin": [round(x0, 4), round(y0, 4)],
        "shape": [h, w],
        "size_m": [round(w * res, 3), round(h * res, 3)],
        "robot_radius_m": inflate_m,
        "inflate_m": round(inflate_eff, 3),
        "wall_thickness_m": wall_thickness,
        "unit": "m",
        "sealed_cells": sealed,
        "pois": pois,
        "free_ratio": round(float((~obstacle).mean()), 4),
    }

    np.savez_compressed(out_dir / "grid.npz", obstacle=obstacle.astype(np.uint8))
    (out_dir / "map_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    if preview:
        save_preview(out_dir / "map_preview.png", ~obstacle, meta)

    print(f"[OK] 栅格地图已生成: {out_dir/'grid.npz'}")
    print(f"     图纸 {dxf_path.name} -> {w} x {h} 格, 分辨率 {res} m/格, "
          f"实际尺寸 {w*res:.1f} x {h*res:.1f} m")
    print(f"     可通行面积占比 {meta['free_ratio']*100:.1f}%")
    if pois:
        print(f"     兴趣点: {pois}")
    return meta


def save_preview(png_path, free, meta, scale=5):
    """生成 RGB 预览图：白=可通行，深灰=障碍/膨胀区，绿=充电桩。"""
    from PIL import Image, ImageDraw

    h, w = free.shape
    img = Image.new("RGB", (w, h), (246, 246, 246))
    px = img.load()
    for i in range(h):
        for j in range(w):
            if not free[i, j]:
                px[j, h - 1 - i] = (38, 40, 46)      # 图像行号向下增，世界 y 向上增，要翻转
    for xy in meta.get("pois", {}).get("charger", []):
        i, j = world_to_cell(xy[0], xy[1], meta)
        if 0 <= i < h and 0 <= j < w:
            for di in range(-2, 3):
                for dj in range(-2, 3):
                    if 0 <= i + di < h and 0 <= j + dj < w:
                        px[j + dj, h - 1 - (i + di)] = (0, 190, 100)
    img = img.resize((w * scale, h * scale), Image.NEAREST)
    draw = ImageDraw.Draw(img)
    draw.text((6, 4), f"{meta['source']}  {w}x{h} @ {meta['resolution']}m  free {meta['free_ratio']*100:.0f}%",
              fill=(20, 20, 20))
    img.save(png_path)
    return png_path


# ============================================================
# 三、给其他模块用的接口
# ============================================================
def load_map(build_dir=None):
    """返回 (free, meta)。free[i, j] = True 表示小车可以走。"""
    build_dir = Path(build_dir or config.BUILD_DIR)
    grid_file = build_dir / "grid.npz"
    meta_file = build_dir / "map_meta.json"
    if not grid_file.exists():
        raise FileNotFoundError(
            f"找不到 {grid_file}，请先运行: python grid_map.py   (或 python make_sample_dxf.py 先生成图纸)")
    obstacle = np.load(grid_file)["obstacle"].astype(bool)
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    return ~obstacle, meta


def world_to_cell(x, y, meta):
    i = int(math.floor((y - meta["origin"][1]) / meta["resolution"]))
    j = int(math.floor((x - meta["origin"][0]) / meta["resolution"]))
    return i, j


def cell_to_world(i, j, meta):
    res = meta["resolution"]
    return (meta["origin"][0] + (j + 0.5) * res,
            meta["origin"][1] + (i + 0.5) * res)


def main(argv=None):
    ap = argparse.ArgumentParser(description="DXF -> 栅格地图")
    ap.add_argument("--dxf", default=str(config.DXF_PATH), help="输入 DXF 路径")
    ap.add_argument("--out", default=str(config.BUILD_DIR), help="输出目录")
    ap.add_argument("--res", type=float, default=config.MAP_RESOLUTION_M, help="栅格分辨率(米/格)")
    ap.add_argument("--inflate", type=float, default=config.ROBOT_RADIUS_M, help="障碍膨胀半径(米)")
    ap.add_argument("--wall", type=float, default=config.WALL_THICKNESS_M, help="墙厚(米)")
    ap.add_argument("--unit-scale", type=float, default=0.001, help="图纸单位 -> 米 的比例，mm 图纸填 0.001")
    ap.add_argument("--no-seal", action="store_true", help="不把厂房外部当障碍")
    args = ap.parse_args(argv)
    build_map(args.dxf, args.out, args.res, args.inflate, args.wall,
              seal=not args.no_seal, unit_scale=args.unit_scale)


if __name__ == "__main__":
    main()
