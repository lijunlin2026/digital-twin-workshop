#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""成员 A 数据契约 → B/C/D 导航地图兼容桥。

成员 A 产出的 ``factory_data.json`` 使用 **mm** 和 13 层建筑图层；
而仓库已有的 ``grid_map.py`` / ``astar.py`` / ``agv_sim.py`` / ``app.py``
统一使用 **m + (free, meta) + build/grid.npz** 契约。本模块不改动 B/C/D 的
任何代码，只把 ``factory_data.json`` 当作唯一输入，生成一份与 B 角色
``grid_map.build_map`` 完全同格式的导航栅格目录（默认 ``Output_Data/build/factory/``）：

    Output_Data/build/factory/factory_nav.dxf    临时导航图纸（mm，B 可识别的图层关键字）
    Output_Data/build/factory/grid.npz           障碍栅格（1=障碍，与 grid_map.load_map 一致）
    Output_Data/build/factory/map_meta.json      分辨率/原点/充电桩 POI/任务点（m）
    Output_Data/build/factory/map_preview.png    栅格预览图

转换规则：
* 墙体（6 段 + 装载口临时封边）→ ``EQUIP_BOUNDARY`` 实心多边形（防止外部区域被当作可通行）；
* 机台 ``rect_mm`` → ``MACHINE`` 实心多边形；
* 障碍物圆形/矩形 → ``OBSTACLE`` 实心多边形；
* 充电任务点 → ``CHARGER`` 图层 POI（米制坐标进入 ``meta["pois"]["charger"]``）；
* 单位 mm → m 由 ``grid_map.read_dxf(unit_scale=0.001)`` 完成；
* 障碍膨脹、封外部、栅格化全部复用 ``grid_map.build_map``，不复制 B 角色逻辑。

这样 ``astar.plan_world(free, meta, ...)``、``agv_sim.AgvSim(..., build_dir=...)``
与 ``app.Dashboard(build_dir=...)`` / ``python Python_Scripts/app.py --build Output_Data/build/factory``
都能直接读取这份由 ``factory_data.json`` 生成的导航地图。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

_SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT = _SCRIPTS_DIR.parent
for _path in (ROOT, _SCRIPTS_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import config  # noqa: E402
import grid_map  # noqa: E402

DEFAULT_FACTORY_DATA = ROOT / "Output_Data" / "factory_data.json"
DEFAULT_BUILD_DIR = ROOT / "Output_Data" / "build" / "factory"
NAV_DXF_NAME = "factory_nav.dxf"
NAV_WALL_LAYER = "EQUIP_BOUNDARY"      # 含 equip、不含 wall → grid_map 按闭合实心多边形填充
NAV_MACHINE_LAYER = "MACHINE"
NAV_OBSTACLE_LAYER = "OBSTACLE"
NAV_CHARGER_LAYER = "CHARGER"
MM_TO_M = 0.001


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _rel_path(path: Path, base: Path = ROOT) -> str:
    p, b = Path(path).resolve(), Path(base).resolve()
    try:
        return p.relative_to(b).as_posix()
    except ValueError:
        return p.as_posix()


def _rect_of(item: Mapping[str, Any]) -> Optional[Tuple[float, float, float, float]]:
    for key in ("rect_mm", "rect", "rect_mm_xyxy", "bbox_mm", "bbox"):
        value = item.get(key)
        if isinstance(value, (list, tuple)) and len(value) == 4:
            return tuple(float(v) for v in value)  # type: ignore[return-value]
    return None


def _point_of(item: Mapping[str, Any]) -> Optional[Tuple[float, float]]:
    for key in ("position_mm", "position", "center_mm", "center"):
        value = item.get(key)
        if isinstance(value, (list, tuple)) and len(value) >= 2:
            return float(value[0]), float(value[1])
    x, y = item.get("x"), item.get("y")
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        # 契约别名字段 x/y 与 position_mm 同为 mm
        return float(x), float(y)
    return None


def _read_json(path: Path) -> Dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} 顶层不是 JSON 对象")
    return data


def task_points_m(data: Mapping[str, Any]) -> Dict[str, List[float]]:
    """返回 {task_id: [x_m, y_m]}，供调用方/测试直接作为 A* 目标点使用。"""
    tasks = data.get("task_points") or data.get("tasks") or []
    result: Dict[str, List[float]] = {}
    for task in tasks:
        if not isinstance(task, Mapping) or "id" not in task:
            continue
        pos = _point_of(task)
        if pos is not None:
            result[str(task["id"])] = [round(pos[0] * MM_TO_M, 4), round(pos[1] * MM_TO_M, 4)]
    return result


# ---------------------------------------------------------------------------
# 由 factory_data.json 生成 B 角色可识别的临时导航 DXF
# ---------------------------------------------------------------------------
def _add_closed_polyline(msp: Any, layer: str, points: Sequence[Sequence[float]]) -> None:
    msp.add_lwpolyline([(float(x), float(y)) for x, y in points], close=True,
                       dxfattribs={"layer": layer})


def _add_rect(msp: Any, layer: str, rect: Sequence[float]) -> None:
    x0, y0, x1, y1 = (float(v) for v in rect)
    _add_closed_polyline(msp, layer, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def _add_circle_polygon(msp: Any, layer: str, center: Sequence[float], radius: float,
                        segments: int = 64) -> None:
    cx, cy, r = float(center[0]), float(center[1]), float(radius)
    pts = [(cx + r * math.cos(2.0 * math.pi * k / segments),
            cy + r * math.sin(2.0 * math.pi * k / segments)) for k in range(segments)]
    _add_closed_polyline(msp, layer, pts)


def write_factory_navigation_dxf(factory_data: Mapping[str, Any], out_dxf: Path) -> Path:
    """把 factory_data.json 的 mm 几何写成 grid_map.py 可识别的 DXF（mm，R2010）。"""
    import ezdxf

    out = Path(out_dxf)
    out.parent.mkdir(parents=True, exist_ok=True)
    factory = factory_data.get("factory") if isinstance(factory_data.get("factory"), Mapping) else {}
    width = float(factory.get("width_mm", 7000.0))
    height = float(factory.get("height_mm", 6000.0))
    wall_t = float(factory.get("wall_thickness_mm", 150.0))

    doc = ezdxf.new("R2010", setup=True)
    doc.header["$INSUNITS"] = 4
    doc.header["$MEASUREMENT"] = 1
    for layer in (NAV_WALL_LAYER, NAV_MACHINE_LAYER, NAV_OBSTACLE_LAYER, NAV_CHARGER_LAYER):
        if not doc.layers.has_entry(layer):
            doc.layers.add(layer)
    msp = doc.modelspace()

    # 1) 墙体：6 段墙按实心矩形；左右装载口临时封边，保证外部区域被 grid_map 封闭。
    walls = factory_data.get("walls") or []
    wall_rects: List[Tuple[float, float, float, float]] = []
    for wall in walls:
        rect = _rect_of(wall) if isinstance(wall, Mapping) else None
        if rect is not None:
            wall_rects.append(rect)
            _add_rect(msp, NAV_WALL_LAYER, rect)

    ports = factory_data.get("loading_ports") or []
    for port in ports:
        if not isinstance(port, Mapping):
            continue
        rect = _rect_of(port)
        if rect is None:
            continue
        x0, y0, x1, y1 = rect
        if x0 <= wall_t + 1e-6:                      # 西侧装载口 → 封 x ∈ [0, wall_t]
            _add_rect(msp, NAV_WALL_LAYER, (0.0, y0, wall_t, y1))
        elif x1 >= width - wall_t - 1e-6:            # 东侧装载口 → 封 x ∈ [width-wall_t, width]
            _add_rect(msp, NAV_WALL_LAYER, (width - wall_t, y0, width, y1))

    if not wall_rects:
        # 兜底：没有墙体记录时至少给出厂房外框，防止外部无限可通行
        _add_rect(msp, NAV_WALL_LAYER, (0.0, 0.0, width, wall_t))
        _add_rect(msp, NAV_WALL_LAYER, (0.0, height - wall_t, width, height))
        _add_rect(msp, NAV_WALL_LAYER, (0.0, 0.0, wall_t, height))
        _add_rect(msp, NAV_WALL_LAYER, (width - wall_t, 0.0, width, height))

    # 2) 机台：实心矩形
    for machine in factory_data.get("machines") or []:
        if not isinstance(machine, Mapping):
            continue
        rect = _rect_of(machine)
        if rect is not None:
            _add_rect(msp, NAV_MACHINE_LAYER, rect)

    # 3) 障碍物：圆近似为 64 边闭合多边形，矩形直接闭合多段线（均为实心）
    for obstacle in factory_data.get("obstacles") or []:
        if not isinstance(obstacle, Mapping):
            continue
        shape = str(obstacle.get("shape", "rect")).lower()
        if shape == "circle":
            center = _point_of(obstacle)
            bbox = _rect_of(obstacle)
            radius = obstacle.get("radius_mm", obstacle.get("radius"))
            if center is None and bbox is not None:
                center = ((bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0)
            if radius is None and bbox is not None:
                radius = (bbox[2] - bbox[0]) / 2.0
            if center is not None and radius is not None:
                _add_circle_polygon(msp, NAV_OBSTACLE_LAYER, center, float(radius))
        else:
            rect = _rect_of(obstacle)
            polygon = obstacle.get("polygon")
            if rect is not None:
                _add_rect(msp, NAV_OBSTACLE_LAYER, rect)
            elif isinstance(polygon, (list, tuple)) and len(polygon) >= 3:
                _add_closed_polyline(msp, NAV_OBSTACLE_LAYER, polygon)

    # 4) 充电任务点 → CHARGER POI 图层（grid_map 记录其中心到 meta["pois"]["charger"]）
    for task in factory_data.get("task_points") or factory_data.get("tasks") or []:
        if not isinstance(task, Mapping):
            continue
        kind = str(task.get("kind") or task.get("type") or "").lower()
        if kind != "charging":
            continue
        pos = _point_of(task)
        if pos is not None:
            msp.add_circle((pos[0], pos[1]), 50.0, dxfattribs={"layer": NAV_CHARGER_LAYER})

    doc.saveas(str(out))
    return out


# ---------------------------------------------------------------------------
# 导出 / 读取导航栅格（B/C/D 现有接口）
# ---------------------------------------------------------------------------
def export_factory_grid(factory_data_path: Optional[Path] = None,
                        out_dir: Optional[Path] = None,
                        *, res: Optional[float] = None,
                        inflate_m: Optional[float] = None,
                        preview: bool = True) -> Dict[str, Any]:
    """由 factory_data.json 生成 ``Output_Data/build/factory/`` 导航栅格并返回 meta。

    产物与 ``grid_map.build_map`` 完全一致，额外在 map_meta.json 中记录
    factory_data 路径/sha256 与米制任务点，便于追溯。
    """
    data_path = Path(factory_data_path) if factory_data_path else DEFAULT_FACTORY_DATA
    out = Path(out_dir) if out_dir else DEFAULT_BUILD_DIR
    out.mkdir(parents=True, exist_ok=True)
    data = _read_json(data_path)

    nav_dxf = write_factory_navigation_dxf(data, out / NAV_DXF_NAME)
    factory = data.get("factory") if isinstance(data.get("factory"), Mapping) else {}
    wall_t_m = float(factory.get("wall_thickness_mm", 150.0)) * MM_TO_M

    meta = grid_map.build_map(
        dxf_path=nav_dxf,
        out_dir=out,
        res=float(res) if res is not None else config.MAP_RESOLUTION_M,
        inflate_m=float(inflate_m) if inflate_m is not None else config.ROBOT_RADIUS_M,
        wall_thickness=wall_t_m,
        seal=True,
        unit_scale=MM_TO_M,
        preview=preview,
    )

    # 补充可追溯字段（不改变 B/C/D 已使用的任何键）
    meta["factory_data"] = _rel_path(data_path)
    meta["factory_data_sha256"] = _sha256_file(data_path)
    meta["factory_layout_dxf"] = str((data.get("source") or {}).get("dxf", "CAD_Models/factory_layout.dxf"))
    meta["factory_units"] = "mm->m"
    meta["factory_counts"] = dict(data.get("counts") or {})
    meta["nav_dxf"] = NAV_DXF_NAME
    meta["nav_dxf_sha256"] = _sha256_file(nav_dxf)
    meta["task_points"] = task_points_m(data)
    (out / "map_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def ensure_factory_grid(factory_data_path: Optional[Path] = None,
                        out_dir: Optional[Path] = None,
                        *, res: Optional[float] = None,
                        inflate_m: Optional[float] = None,
                        force_rebuild: bool = False) -> Path:
    """确保 Output_Data/build/factory 下的栅格与当前 factory_data.json sha256 一致，返回目录。"""
    data_path = Path(factory_data_path) if factory_data_path else DEFAULT_FACTORY_DATA
    out = Path(out_dir) if out_dir else DEFAULT_BUILD_DIR
    grid_file, meta_file = out / "grid.npz", out / "map_meta.json"
    if not force_rebuild and grid_file.exists() and meta_file.exists():
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            same_sha = meta.get("factory_data_sha256") == _sha256_file(data_path)
            same_res = res is None or abs(float(meta.get("resolution", -1)) - float(res)) < 1e-9
            same_inflate = inflate_m is None or abs(float(meta.get("robot_radius_m", -1)) - float(inflate_m)) < 1e-9
            if same_sha and same_res and same_inflate:
                return out
        except Exception:
            pass
    export_factory_grid(data_path, out, res=res, inflate_m=inflate_m, preview=True)
    return out


def load_factory_map(factory_data_path: Optional[Path] = None,
                     build_dir: Optional[Path] = None,
                     *, res: Optional[float] = None,
                     inflate_m: Optional[float] = None,
                     force_rebuild: bool = False) -> Tuple[Any, Dict[str, Any]]:
    """返回 (free, meta)，与 ``grid_map.load_map(build_dir)`` 完全同契约。"""
    out = ensure_factory_grid(factory_data_path, build_dir, res=res,
                              inflate_m=inflate_m, force_rebuild=force_rebuild)
    return grid_map.load_map(out)


def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="factory_data.json → B/C/D 导航栅格（Output_Data/build/factory）")
    ap.add_argument("--data", default=str(DEFAULT_FACTORY_DATA), help="factory_data.json 路径")
    ap.add_argument("--out", default=str(DEFAULT_BUILD_DIR), help="导航栅格输出目录")
    ap.add_argument("--res", type=float, default=None, help="栅格分辨率 m/格（默认 config.MAP_RESOLUTION_M）")
    ap.add_argument("--inflate", type=float, default=None, help="障碍膨胀 m（默认 config.ROBOT_RADIUS_M）")
    ap.add_argument("--rebuild", action="store_true", help="强制重新生成")
    args = ap.parse_args(argv)

    meta = export_factory_grid(Path(args.data), Path(args.out), res=args.res,
                               inflate_m=args.inflate, preview=True) if args.rebuild else (
        grid_map.load_map(ensure_factory_grid(Path(args.data), Path(args.out), res=args.res,
                                              inflate_m=args.inflate))[1])
    out = Path(args.out)
    print(f"[OK] 导航栅格: {_rel_path(out / 'grid.npz')} ({meta['shape'][1]}x{meta['shape'][0]} 格 @ {meta['resolution']} m)")
    print(f"     来源: {meta.get('factory_data')} sha256={str(meta.get('factory_data_sha256', ''))[:16]}…")
    print(f"     可通行占比: {meta.get('free_ratio', 0) * 100:.1f}%  充电桩 POI: {meta.get('pois', {}).get('charger')}")
    print(f"     任务点(m): {meta.get('task_points')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
