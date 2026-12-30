#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""角色 A · DXF -> factory_data.json 数据提取与空间关联审计。

流程：读取 DXF -> 仅从主图层实体 + XDATA(APPID=FACTORY_A) 解析 8 类领域对象 ->
XDATA 与实体几何/规则交叉校验 -> 数据模型不变量校验 -> 空间最近邻/净距关联 ->
输出确定性 ``Output_Data/factory_data.json``（无时间戳）与 ``Output_Data/audit/extraction_audit.json``。

用法::

    python Python_Scripts/dxf_extractor.py
    python Python_Scripts/dxf_extractor.py --dxf CAD_Models/factory_layout.dxf --output Output_Data/factory_data.json \
        --audit Output_Data/audit/extraction_audit.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

CAD_DIR = Path(__file__).resolve().parent
ROOT = CAD_DIR.parent
for _path in (ROOT, CAD_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from cad_gateway import (  # noqa: E402
    CadGateway,
    entity_geometry,
    get_entity_xdata,
    rel_path,
    sha256_file,
    utc_now,
)
from domain_model import (  # noqa: E402
    Aisle,
    FactoryLayout,
    LoadingPort,
    Machine,
    Obstacle,
    SafetyZone,
    Sensor,
    TaskPoint,
    Wall,
    circle_circle_overlap,
    circle_rect_overlap,
    point_circle_edge_distance,
    point_in_rect,
    point_rect_distance,
    point_rect_edge_distance,
    r3,
    rect_inside,
    rects_overlap,
)
from drawing_frame import frame_spec  # noqa: E402
from factory_rules import (  # noqa: E402
    APP_ID,
    DRAWING_DATE,
    DRAWING_NO,
    DRAWING_REV,
    DRAWING_STANDARD,
    DRAWING_TITLE_ZH,
    FACTORY_HEIGHT_MM,
    FACTORY_WIDTH_MM,
    INTERIOR_BOUNDS_MM,
    LAYER_ENTITY_SPECS,
    LOADING_OPENING_Y_MM,
    MACHINE_PROFILES,
    MACHINE_TYPES,
    MIN_AISLE_WIDTH_MM,
    MIN_TASK_OBSTACLE_CLEARANCE_MM,
    MIN_TASK_SAFETY_ZONE_CLEARANCE_MM,
    OBSTACLE_SAFETY_MARGIN_MM,
    OBSTACLE_TYPES,
    PROJECT_NAME,
    PROJECT_NAME_ZH,
    REQUIRED_COUNTS,
    ROLE,
    SCHEMA_VERSION,
    SENSOR_ASSOCIATION_RANGE_MM,
    SENSOR_MOUNT_OFFSET_MM,
    SENSOR_RADIUS_MM,
    SENSOR_TYPES,
    TASK_KINDS,
    WALL_THICKNESS_MM,
    rules_payload,
    task_priority,
)

DEFAULT_DXF = ROOT / "CAD_Models" / "factory_layout.dxf"
DEFAULT_OUTPUT = ROOT / "Output_Data" / "factory_data.json"
DEFAULT_AUDIT = ROOT / "Output_Data" / "audit" / "extraction_audit.json"

EXTRACTOR_NAME = "dxf_extractor.py"
_KIND_ORDER = ("MACHINE", "SENSOR", "OBSTACLE", "TASK", "LOADING_PORT", "SAFETY_ZONE", "AISLE", "WALL")
_RECT_KINDS = ("WALL", "AISLE", "LOADING_PORT", "SAFETY_ZONE", "MACHINE")
_CIRCLE_KINDS = ("SENSOR", "TASK")
_PLACEMENTS = ("left", "right", "top", "bottom")
_AISLE_TYPES = ("main", "loading_approach")
_PORT_TYPES = ("inbound", "outbound")
_EXPECTED_BOUNDARY_MM = SENSOR_MOUNT_OFFSET_MM - SENSOR_RADIUS_MM

_REQUIRED_XDATA_KEYS: Dict[str, Tuple[str, ...]] = {
    "WALL": ("id", "x0", "y0", "x1", "y1"),
    "AISLE": ("id", "name", "aisle_type", "x0", "y0", "x1", "y1"),
    "LOADING_PORT": ("id", "name", "port_type", "task_point_id", "x0", "y0", "x1", "y1"),
    "SAFETY_ZONE": ("id", "machine_id", "zone_type", "x0", "y0", "x1", "y1"),
    "MACHINE": ("id", "name", "machine_type", "load_limit_kg", "x0", "y0", "x1", "y1"),
    "SENSOR": ("id", "machine_id", "sensor_type", "placement", "warn", "alarm", "normal_min", "cx", "cy", "r"),
    "TASK": ("id", "task_type", "name", "cx", "cy", "r"),
    "OBSTACLE": ("id", "name", "obstacle_type", "shape"),
}


# ===========================================================================
# 1. 基础解析
# ===========================================================================
def _xf(xd: Mapping[str, str], key: str) -> float:
    return float(xd[key])


def _rect_from_xd(xd: Mapping[str, str]) -> Tuple[float, float, float, float]:
    return (_xf(xd, "x0"), _xf(xd, "y0"), _xf(xd, "x1"), _xf(xd, "y1"))


def _approx(a: float, b: float, tol: float = 1e-6) -> bool:
    return abs(float(a) - float(b)) <= tol


def _validate_record(rec: Mapping[str, Any]) -> Tuple[bool, str]:
    """校验单条领域实体的 XDATA 完整性、与 DXF 几何一致、与规则一致。"""
    kind = rec["entity"]
    xd = rec["xdata"]
    geo = rec["geometry"]
    dxftype = rec["dxftype"]
    eid = rec["id"]
    missing = [k for k in _REQUIRED_XDATA_KEYS.get(kind, ()) if k not in xd]
    if missing:
        return False, "missing_xdata:" + ",".join(missing)
    try:
        if kind in _RECT_KINDS or (kind == "OBSTACLE" and xd.get("shape") == "rect"):
            if dxftype != "LWPOLYLINE" or not geo.get("closed") or geo.get("rect") is None:
                return False, "expected_closed_lwpolyline_rect"
            rect = geo["rect"]
            xd_rect = _rect_from_xd(xd)
            if not all(_approx(xd_rect[i], rect[i]) for i in range(4)):
                return False, "xdata_rect_mismatch"
        elif kind in _CIRCLE_KINDS or (kind == "OBSTACLE" and xd.get("shape") == "circle"):
            if dxftype != "CIRCLE" or geo.get("center") is None or geo.get("radius") is None:
                return False, "expected_circle"
            if not (_approx(_xf(xd, "cx"), geo["center"][0]) and _approx(_xf(xd, "cy"), geo["center"][1])
                    and _approx(_xf(xd, "r"), geo["radius"])):
                return False, "xdata_circle_mismatch"
        else:
            return False, "unknown_kind_or_shape"

        if kind == "MACHINE":
            prof = MACHINE_PROFILES.get(eid)
            if prof is None:
                return False, "unknown_machine_id"
            if xd["machine_type"] != prof["type"] or not _approx(_xf(xd, "load_limit_kg"), prof["load_limit_kg"]):
                return False, "machine_rule_mismatch"
            if xd["name"] != prof["name"]:
                return False, "machine_name_mismatch"
        elif kind == "SENSOR":
            spec = SENSOR_TYPES.get(xd["sensor_type"])
            if spec is None:
                return False, "unknown_sensor_type"
            if xd["placement"] not in _PLACEMENTS:
                return False, "bad_placement"
            if not (_approx(_xf(xd, "normal_min"), spec["normal_min"])
                    and _approx(_xf(xd, "warn"), spec["warn_threshold"])
                    and _approx(_xf(xd, "alarm"), spec["alarm_threshold"])):
                return False, "sensor_threshold_mismatch"
            if xd["machine_id"] not in MACHINE_PROFILES:
                return False, "unknown_machine_ref"
        elif kind == "OBSTACLE":
            if xd["obstacle_type"] not in OBSTACLE_TYPES:
                return False, "unknown_obstacle_type"
            if xd["shape"] not in ("circle", "rect"):
                return False, "unknown_shape"
        elif kind == "TASK":
            if xd["task_type"] not in TASK_KINDS:
                return False, "unknown_task_type"
            if xd["task_type"] == "machine_service" and not xd.get("target_id"):
                return False, "missing_target_id"
        elif kind == "LOADING_PORT":
            if xd["port_type"] not in _PORT_TYPES:
                return False, "unknown_port_type"
            if not xd.get("task_point_id"):
                return False, "missing_task_point_id"
        elif kind == "SAFETY_ZONE":
            if xd.get("zone_type") != "machine_guard":
                return False, "zone_type_mismatch"
            if xd["machine_id"] not in MACHINE_PROFILES:
                return False, "unknown_machine_ref"
        elif kind == "AISLE":
            if xd.get("aisle_type") not in _AISLE_TYPES:
                return False, "unknown_aisle_type"
        elif kind == "WALL":
            x0, y0, x1, y1 = _rect_from_xd(xd)
            if x1 <= x0 or y1 <= y0:
                return False, "degenerate_wall"
    except (KeyError, TypeError, ValueError) as exc:
        return False, f"bad_xdata_value:{type(exc).__name__}"
    return True, "ok"


def scan_domain_entities(doc: Any, appid: str = APP_ID) -> Dict[str, Any]:
    """扫描模型空间，收集主图层领域实体、XDATA 结构问题与几何一致性统计。"""
    expected = {layer: spec for layer, spec in LAYER_ENTITY_SPECS.items()}
    cats: Dict[str, Dict[str, Dict[str, Any]]] = {spec[0]: {} for spec in LAYER_ENTITY_SPECS.values()}
    primary_counts: Dict[str, int] = {layer: 0 for layer in LAYER_ENTITY_SPECS}
    issues: Dict[str, List[str]] = {
        "missing_xdata": [], "wrong_entity": [], "duplicates": [], "unknown_xdata": [],
        "bad_geometry": [],
    }
    xdata_count = 0
    primary_total = 0
    for entity in doc.modelspace():
        xd = get_entity_xdata(entity, appid)
        if xd:
            xdata_count += 1
        layer = str(entity.dxf.layer)
        if layer in expected:
            primary_total += 1
            primary_counts[layer] += 1
            expected_kind = expected[layer][0]
            if not xd:
                issues["missing_xdata"].append(f"{layer}:{entity.dxf.handle}")
                continue
            actual_kind = xd.get("entity")
            eid = xd.get("id")
            if actual_kind != expected_kind:
                issues["wrong_entity"].append(f"{layer}:{actual_kind}:{eid}")
                continue
            if not eid:
                issues["wrong_entity"].append(f"{layer}:<no id>:{entity.dxf.handle}")
                continue
            bucket = cats.setdefault(expected_kind, {})
            if eid in bucket:
                issues["duplicates"].append(f"{expected_kind}:{eid}")
                continue
            bucket[eid] = {
                "id": eid, "entity": expected_kind, "layer": layer, "dxftype": entity.dxftype(),
                "handle": str(entity.dxf.handle), "xdata": dict(xd), "geometry": entity_geometry(entity),
            }
        elif xd:
            issues["unknown_xdata"].append(f"{layer}:{xd.get('entity')}:{xd.get('id')}:{entity.dxf.handle}")

    geom_checked = 0
    geom_ok = 0
    geom_bad: List[str] = []
    for kind in _KIND_ORDER:
        for eid, rec in sorted(cats.get(kind, {}).items()):
            geom_checked += 1
            ok, reason = _validate_record(rec)
            if ok:
                geom_ok += 1
            else:
                geom_bad.append(f"{kind}:{eid}:{reason}")
    return {
        "categories": cats,
        "primary_counts": primary_counts,
        "primary_total": primary_total,
        "xdata_count": xdata_count,
        "issues": issues,
        "geometry_checked": geom_checked,
        "geometry_ok": geom_ok,
        "geometry_mismatches": geom_bad,
    }


def build_models(categories: Mapping[str, Mapping[str, Mapping[str, Any]]]) -> FactoryLayout:
    """由扫描到的 XDATA 记录构造 FactoryLayout 数据模型（不做容错修复）。"""
    def items(kind: str) -> List[Tuple[str, Mapping[str, str]]]:
        return [(eid, rec["xdata"]) for eid, rec in sorted(categories.get(kind, {}).items())]

    walls = [Wall(eid, _rect_from_xd(xd)) for eid, xd in items("WALL")]
    machines = [Machine(eid, xd["name"], xd["machine_type"], _rect_from_xd(xd), _xf(xd, "load_limit_kg"))
                for eid, xd in items("MACHINE")]
    sensors = [Sensor(eid, xd["machine_id"], xd["sensor_type"], xd["placement"],
                      (_xf(xd, "cx"), _xf(xd, "cy")), _xf(xd, "r"))
               for eid, xd in items("SENSOR")]
    obstacles: List[Obstacle] = []
    for eid, xd in items("OBSTACLE"):
        if xd["shape"] == "circle":
            obstacles.append(Obstacle(eid, xd["name"], xd["obstacle_type"], "circle",
                                      center=(_xf(xd, "cx"), _xf(xd, "cy")), radius_mm=_xf(xd, "r")))
        else:
            obstacles.append(Obstacle(eid, xd["name"], xd["obstacle_type"], "rect", rect=_rect_from_xd(xd)))
    task_points = [TaskPoint(eid, xd["task_type"], xd.get("target_id") or None, xd["name"],
                             (_xf(xd, "cx"), _xf(xd, "cy")), _xf(xd, "r"))
                   for eid, xd in items("TASK")]
    loading_ports = [LoadingPort(eid, xd["name"], xd["port_type"], _rect_from_xd(xd), xd["task_point_id"])
                     for eid, xd in items("LOADING_PORT")]
    safety_zones = [SafetyZone(eid, xd["machine_id"], xd["zone_type"], _rect_from_xd(xd))
                    for eid, xd in items("SAFETY_ZONE")]
    aisles = [Aisle(eid, xd["name"], xd["aisle_type"], _rect_from_xd(xd)) for eid, xd in items("AISLE")]
    return FactoryLayout(walls=walls, machines=machines, sensors=sensors, obstacles=obstacles,
                         task_points=task_points, loading_ports=loading_ports,
                         safety_zones=safety_zones, aisles=aisles)


# ===========================================================================
# 2. 空间几何辅助
# ===========================================================================
def _circle_box(p: Sequence[float], r: float) -> Tuple[float, float, float, float]:
    return (p[0] - r, p[1] - r, p[0] + r, p[1] + r)


def _rect_center(rect: Sequence[float]) -> Tuple[float, float]:
    return ((rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0)


def _obstacle_clearance(p: Sequence[float], o: Obstacle) -> float:
    """点到障碍物边界的净距；点位于障碍物内部时为负。"""
    if o.shape == "circle":
        return point_circle_edge_distance(p, o.center, o.radius_mm)  # type: ignore[arg-type]
    rect = o.rect
    if point_in_rect(p, rect):  # type: ignore[arg-type]
        x, y = float(p[0]), float(p[1])
        return -min(x - rect[0], rect[2] - x, y - rect[1], rect[3] - y)  # type: ignore[index]
    return point_rect_distance(p, rect)  # type: ignore[arg-type]


def _obstacle_rect_overlap(o: Obstacle, rect: Sequence[float]) -> bool:
    if o.shape == "circle":
        return circle_rect_overlap(o.center, o.radius_mm, rect)  # type: ignore[arg-type]
    return rects_overlap(o.rect, rect)  # type: ignore[arg-type]


def _obstacle_circle_overlap(o: Obstacle, center: Sequence[float], radius: float) -> bool:
    if o.shape == "circle":
        return circle_circle_overlap(o.center, o.radius_mm, center, radius)  # type: ignore[arg-type]
    return circle_rect_overlap(center, radius, o.rect)  # type: ignore[arg-type]


def _obstacle_overlap(a: Obstacle, b: Obstacle) -> bool:
    if a.shape == "circle" and b.shape == "circle":
        return circle_circle_overlap(a.center, a.radius_mm, b.center, b.radius_mm)  # type: ignore[arg-type]
    if a.shape == "circle":
        return circle_rect_overlap(a.center, a.radius_mm, b.rect)  # type: ignore[arg-type]
    if b.shape == "circle":
        return circle_rect_overlap(b.center, b.radius_mm, a.rect)  # type: ignore[arg-type]
    return rects_overlap(a.rect, b.rect)  # type: ignore[arg-type]


def _touches(a: Sequence[float], b: Sequence[float], tol: float = 1e-6) -> bool:
    ox = min(a[2], b[2]) - max(a[0], b[0])
    oy = min(a[3], b[3]) - max(a[1], b[1])
    return (abs(ox) <= tol and oy > tol) or (abs(oy) <= tol and ox > tol)


# ===========================================================================
# 3. 空间关联分析
# ===========================================================================
def analyze_layout(models: FactoryLayout) -> Dict[str, Any]:
    """基于提取后的模型做全部空间关联、净距与几何规则校核。"""
    interior = INTERIOR_BOUNDS_MM
    machines = models.machine_map()
    tasks = models.task_map()
    ports = models.port_map()
    aisles = models.aisle_map()
    machine_list = sorted(models.machines, key=lambda m: m.id)
    sensor_list = sorted(models.sensors, key=lambda s: s.id)
    task_list = sorted(models.task_points, key=lambda t: t.id)
    zone_list = sorted(models.safety_zones, key=lambda z: z.id)
    aisle_list = sorted(models.aisles, key=lambda a: a.id)
    obstacle_list = sorted(models.obstacles, key=lambda o: o.id)
    port_list = sorted(models.loading_ports, key=lambda p: p.id)
    wall_list = sorted(models.walls, key=lambda w: w.id)

    # ---- 规则一致性 ----
    rule_issues: List[str] = []
    for m in machine_list:
        prof = MACHINE_PROFILES.get(m.id)
        if prof is None or m.type != prof["type"] or not _approx(m.load_limit_kg, prof["load_limit_kg"]) \
                or m.name != prof["name"]:
            rule_issues.append(f"machine:{m.id}")
        if m.type not in MACHINE_TYPES:
            rule_issues.append(f"machine_type:{m.type}")
    for s in sensor_list:
        if s.type not in SENSOR_TYPES or s.placement not in _PLACEMENTS or not _approx(s.radius_mm, SENSOR_RADIUS_MM):
            rule_issues.append(f"sensor:{s.id}")

    # ---- 机台 ----
    machine_issues: List[str] = []
    for m in machine_list:
        if not rect_inside(m.rect, interior):
            machine_issues.append(f"{m.id}:outside")
        if not (m.rect[2] > m.rect[0] and m.rect[3] > m.rect[1]):
            machine_issues.append(f"{m.id}:degenerate")
        if m.id not in MACHINE_PROFILES:
            machine_issues.append(f"{m.id}:unknown")
    for i, a in enumerate(machine_list):
        for b in machine_list[i + 1:]:
            if rects_overlap(a.rect, b.rect):
                machine_issues.append(f"{a.id}~{b.id}")
    for m in machine_list:
        for o in obstacle_list:
            if _obstacle_rect_overlap(o, m.rect):
                machine_issues.append(f"{m.id}:obstacle:{o.id}")
        for z in zone_list:
            if rects_overlap(z.rect, m.rect):
                machine_issues.append(f"{m.id}:zone_overlap:{z.id}")
        for p in port_list:
            if rects_overlap(p.rect, m.rect):
                machine_issues.append(f"{m.id}:port_overlap:{p.id}")
        for t in task_list:
            if circle_rect_overlap(t.position, t.radius_mm, m.rect):
                machine_issues.append(f"{m.id}:task_overlap:{t.id}")

    # ---- 传感器空间关联（最近机台边界距离） ----
    sensor_links: List[Dict[str, Any]] = []
    machine_to_sensors: Dict[str, List[str]] = {m.id: [] for m in machine_list}
    sensor_placement_issues: List[str] = []
    for s in sensor_list:
        nearest_id, center_dist = min(
            ((m.id, point_rect_distance(s.position, m.rect)) for m in machine_list),
            key=lambda kv: (kv[1], kv[0]),
        )
        boundary = max(0.0, center_dist - s.radius_mm)
        ok = (nearest_id == s.machine_id) and _approx(boundary, _EXPECTED_BOUNDARY_MM)
        machine_to_sensors.setdefault(nearest_id, []).append(s.id)
        cbox = _circle_box(s.position, s.radius_mm)
        if not rect_inside(cbox, interior):
            sensor_placement_issues.append(f"{s.id}:outside")
        if any(circle_rect_overlap(s.position, s.radius_mm, m.rect) for m in machine_list):
            sensor_placement_issues.append(f"{s.id}:machine_overlap")
        if any(_obstacle_circle_overlap(o, s.position, s.radius_mm) for o in obstacle_list):
            sensor_placement_issues.append(f"{s.id}:obstacle_overlap")
        if any(circle_rect_overlap(s.position, s.radius_mm, z.rect) for z in zone_list):
            sensor_placement_issues.append(f"{s.id}:zone_overlap")
        if any(circle_circle_overlap(s.position, s.radius_mm, t.position, t.radius_mm) for t in task_list):
            sensor_placement_issues.append(f"{s.id}:task_overlap")
        sensor_links.append({
            "sensor_id": s.id,
            "xdata_machine_id": s.machine_id,
            "nearest_machine_id": nearest_id,
            "nearest_machine_center_distance_mm": round(center_dist, 3),
            "boundary_distance_mm": round(boundary, 3),
            "association_ok": bool(ok),
        })
    for i, a in enumerate(sensor_list):
        for b in sensor_list[i + 1:]:
            if circle_circle_overlap(a.position, a.radius_mm, b.position, b.radius_mm):
                sensor_placement_issues.append(f"{a.id}~{b.id}")
    sensor_verified = sum(1 for link in sensor_links if link["association_ok"])
    sensor_total = len(sensor_links)
    all_boundary_45 = all(_approx(link["boundary_distance_mm"], _EXPECTED_BOUNDARY_MM) for link in sensor_links)
    sensor_mismatches = [link["sensor_id"] for link in sensor_links if not link["association_ok"]]

    # ---- 任务点关联与净距 ----
    task_details: List[Dict[str, Any]] = []
    task_placement_issues: List[str] = []
    task_target_issues: List[str] = []
    machine_to_tasks: Dict[str, List[str]] = {m.id: [] for m in machine_list}
    for t in task_list:
        cbox = _circle_box(t.position, t.radius_mm)
        aisle_ids = sorted(a.id for a in aisle_list if rect_inside(cbox, a.rect))
        if not aisle_ids:
            task_placement_issues.append(f"{t.id}:not_in_aisle")
        if not rect_inside(cbox, interior):
            task_placement_issues.append(f"{t.id}:outside")
        if any(circle_rect_overlap(t.position, t.radius_mm, m.rect) for m in machine_list):
            task_placement_issues.append(f"{t.id}:machine_overlap")
        if any(circle_rect_overlap(t.position, t.radius_mm, z.rect) for z in zone_list):
            task_placement_issues.append(f"{t.id}:zone_overlap")
        if any(_obstacle_circle_overlap(o, t.position, t.radius_mm) for o in obstacle_list):
            task_placement_issues.append(f"{t.id}:obstacle_overlap")
        if any(circle_circle_overlap(t.position, t.radius_mm, s.position, s.radius_mm) for s in sensor_list):
            task_placement_issues.append(f"{t.id}:sensor_overlap")
        for u in task_list:
            if u.id > t.id and circle_circle_overlap(t.position, t.radius_mm, u.position, u.radius_mm):
                task_placement_issues.append(f"{t.id}~{u.id}")

        nearest_id, nearest_dist = min(
            ((m.id, point_rect_distance(t.position, m.rect)) for m in machine_list),
            key=lambda kv: (kv[1], kv[0]),
        )
        zone_clear, zone_id = min(
            ((point_rect_edge_distance(t.position, z.rect), z.id) for z in zone_list),
            key=lambda kv: (kv[0], kv[1]),
        )
        obs_clear, obs_id = min(
            ((_obstacle_clearance(t.position, o), o.id) for o in obstacle_list),
            key=lambda kv: (kv[0], kv[1]),
        )
        zone_ok = zone_clear >= MIN_TASK_SAFETY_ZONE_CLEARANCE_MM - 1e-9
        obs_ok = obs_clear >= MIN_TASK_OBSTACLE_CLEARANCE_MM - 1e-9
        if not zone_ok:
            task_placement_issues.append(f"{t.id}:zone_clearance={zone_clear:.1f}")
        if not obs_ok:
            task_placement_issues.append(f"{t.id}:obstacle_clearance={obs_clear:.1f}")

        if t.kind == "machine_service":
            target_ok = (t.target_id in machines) and (nearest_id == t.target_id)
            target_detail = (f"nearest machine {nearest_id} == target {t.target_id}" if target_ok
                             else f"nearest machine {nearest_id} != target {t.target_id}")
        elif t.kind in ("loading_in", "loading_out"):
            port = ports.get(t.target_id or "")
            expected = "loading_in" if (port is not None and port.type == "inbound") else "loading_out"
            target_ok = bool(port is not None and port.task_point_id == t.id and t.kind == expected
                             and rect_inside(cbox, port.rect))
            target_detail = (f"marker inside port {t.target_id} and port.task_point_id == {t.id}" if target_ok
                             else f"invalid port link for {t.target_id}")
        else:
            target_ok = t.target_id is None
            target_detail = "free task point (target_id is null)"
        if not target_ok:
            task_target_issues.append(f"{t.id}:{target_detail}")
        if t.kind == "machine_service" and target_ok and t.target_id is not None:
            machine_to_tasks.setdefault(t.target_id, []).append(t.id)

        task_details.append({
            "id": t.id, "name": t.name, "kind": t.kind, "target_id": t.target_id,
            "position_mm": [r3(t.position[0]), r3(t.position[1])], "radius_mm": r3(t.radius_mm),
            "aisle_ids": aisle_ids,
            "nearest_machine_id": nearest_id, "nearest_machine_distance_mm": round(nearest_dist, 3),
            "nearest_safety_zone_id": zone_id, "min_safety_zone_clearance_mm": round(zone_clear, 3),
            "safety_zone_clearance_ok": bool(zone_ok),
            "nearest_obstacle_id": obs_id, "min_obstacle_clearance_mm": round(obs_clear, 3),
            "obstacle_clearance_ok": bool(obs_ok),
            "target_association_ok": bool(target_ok), "target_detail": target_detail,
            "ok": bool(aisle_ids and zone_ok and obs_ok and target_ok),
        })

    kind_counts = {k: sum(1 for t in task_list if t.kind == k) for k in TASK_KINDS}
    verified_tasks = sum(1 for d in task_details if d["ok"])
    min_zone_detail = min(task_details, key=lambda d: d["min_safety_zone_clearance_mm"])
    min_obs_detail = min(task_details, key=lambda d: d["min_obstacle_clearance_mm"])
    machine_coverage = {
        m.id: {"sensors": len(machine_to_sensors.get(m.id, [])), "tasks": len(machine_to_tasks.get(m.id, [])),
               "sensor_ids": sorted(machine_to_sensors.get(m.id, [])),
               "task_ids": sorted(machine_to_tasks.get(m.id, []))}
        for m in machine_list
    }
    service_targets_ok = all(
        d["target_association_ok"] for d in task_details if d["kind"] == "machine_service"
    ) and sum(1 for d in task_details if d["kind"] == "machine_service") == 7

    # ---- 装载口 ----
    left_walls = sorted([w.rect for w in wall_list
                         if _approx(w.rect[0], 0.0) and _approx(w.rect[2], WALL_THICKNESS_MM)], key=lambda r: r[1])
    right_walls = sorted([w.rect for w in wall_list
                          if _approx(w.rect[0], FACTORY_WIDTH_MM - WALL_THICKNESS_MM)
                          and _approx(w.rect[2], FACTORY_WIDTH_MM)], key=lambda r: r[1])
    left_gap = (left_walls[0][3], left_walls[-1][1]) if len(left_walls) == 2 else None
    right_gap = (right_walls[0][3], right_walls[-1][1]) if len(right_walls) == 2 else None
    port_links: List[Dict[str, Any]] = []
    port_issues: List[str] = []
    for p in port_list:
        t = tasks.get(p.task_point_id)
        expected_kind = "loading_in" if p.type == "inbound" else "loading_out"
        center = _rect_center(p.rect)
        marker_inside = bool(t is not None and rect_inside(_circle_box(t.position, t.radius_mm), p.rect))
        at_center = bool(t is not None and _approx(t.position[0], center[0]) and _approx(t.position[1], center[1]))
        if p.type == "inbound":
            opening_ok = bool(left_gap is not None and _approx(p.rect[1], left_gap[0]) and _approx(p.rect[3], left_gap[1])
                              and _approx(p.rect[0], WALL_THICKNESS_MM))
            side = "west"
        else:
            opening_ok = bool(right_gap is not None and _approx(p.rect[1], right_gap[0]) and _approx(p.rect[3], right_gap[1])
                              and _approx(p.rect[2], FACTORY_WIDTH_MM - WALL_THICKNESS_MM))
            side = "east"
        coincident = sorted(a.id for a in aisle_list if all(_approx(a.rect[i], p.rect[i]) for i in range(4)))
        if not rect_inside(p.rect, interior):
            port_issues.append(f"{p.id}:outside_interior")
        if any(rects_overlap(p.rect, q.rect) for q in port_list if q.id != p.id):
            port_issues.append(f"{p.id}:port_overlap")
        if any(rects_overlap(p.rect, m.rect) for m in machine_list):
            port_issues.append(f"{p.id}:machine_overlap")
        if any(_obstacle_rect_overlap(o, p.rect) for o in obstacle_list):
            port_issues.append(f"{p.id}:obstacle_overlap")
        if any(rects_overlap(p.rect, z.rect) for z in zone_list):
            port_issues.append(f"{p.id}:zone_overlap")
        link_ok = bool(t is not None and t.kind == expected_kind and t.target_id == p.id and marker_inside
                       and at_center and opening_ok and len(coincident) == 1 and p.id not in [i.split(":")[0] for i in port_issues])
        if not link_ok:
            port_issues.append(f"{p.id}:link_invalid")
        port_links.append({
            "port_id": p.id, "port_type": p.type, "side": side,
            "task_point_id": p.task_point_id, "task_kind": t.kind if t else None,
            "task_target_id": t.target_id if t else None,
            "cross_reference_ok": bool(t is not None and t.target_id == p.id and p.task_point_id == t.id
                                       and t.kind == expected_kind),
            "task_marker_inside_port": marker_inside, "task_at_port_center": at_center,
            "aligned_wall_opening": opening_ok, "coincident_aisle_ids": coincident, "ok": link_ok,
        })
    ports_verified = sum(1 for link in port_links if link["ok"])
    port_to_task = {p.id: p.task_point_id for p in port_list}

    # ---- 安全区 ----
    zone_issues: List[str] = []
    zones_by_machine: Dict[str, List[str]] = {}
    for z in zone_list:
        zones_by_machine.setdefault(z.machine_id, []).append(z.id)
        if not rect_inside(z.rect, interior):
            zone_issues.append(f"{z.id}:outside")
        m = machines.get(z.machine_id)
        if m is None:
            zone_issues.append(f"{z.id}:unknown_machine")
            continue
        front_attached = (
            (_approx(z.rect[3], m.rect[1]) or _approx(z.rect[1], m.rect[3]))
            and z.rect[2] > m.rect[0] and z.rect[0] < m.rect[2]
        )
        if not front_attached or z.id != f"SZ_{m.id}":
            zone_issues.append(f"{z.id}:not_front_attached_to_{m.id}")
        if rects_overlap(z.rect, m.rect):
            zone_issues.append(f"{z.id}:overlaps_machine")
        if any(_obstacle_rect_overlap(o, z.rect) for o in obstacle_list):
            zone_issues.append(f"{z.id}:obstacle_overlap")
        if any(rects_overlap(z.rect, p.rect) for p in port_list):
            zone_issues.append(f"{z.id}:port_overlap")
        if any(rects_overlap(z.rect, a.rect) for a in aisle_list):
            zone_issues.append(f"{z.id}:aisle_overlap")
        if any(circle_rect_overlap(t.position, t.radius_mm, z.rect) for t in task_list):
            zone_issues.append(f"{z.id}:task_overlap")
    for i, a in enumerate(zone_list):
        for b in zone_list[i + 1:]:
            if rects_overlap(a.rect, b.rect):
                zone_issues.append(f"{a.id}~{b.id}")
    zones_cover_machines = (len(zone_list) == 7 and set(zones_by_machine) == set(machines)
                            and all(len(v) == 1 for v in zones_by_machine.values()))

    # ---- 通道 ----
    aisle_issues: List[str] = []
    passage_widths: Dict[str, float] = {}
    for a in aisle_list:
        width_y = a.rect[3] - a.rect[1]
        passage_widths[a.id] = round(width_y, 3)
        if not rect_inside(a.rect, interior):
            aisle_issues.append(f"{a.id}:outside")
        if width_y < MIN_AISLE_WIDTH_MM - 1e-9:
            aisle_issues.append(f"{a.id}:passage_width={width_y:.1f}<{MIN_AISLE_WIDTH_MM:.0f}")
        if any(rects_overlap(a.rect, m.rect) for m in machine_list):
            aisle_issues.append(f"{a.id}:machine_overlap")
        if any(rects_overlap(a.rect, z.rect) for z in zone_list):
            aisle_issues.append(f"{a.id}:zone_overlap")
    for i, a in enumerate(aisle_list):
        for b in aisle_list[i + 1:]:
            if rects_overlap(a.rect, b.rect):
                aisle_issues.append(f"{a.id}~{b.id}")
    aw, am, ae = aisles.get("AISLE_WEST"), aisles.get("AISLE_MAIN"), aisles.get("AISLE_EAST")
    aisles_connected = bool(aw is not None and am is not None and ae is not None
                            and _touches(aw.rect, am.rect) and _touches(am.rect, ae.rect))
    if not aisles_connected:
        aisle_issues.append("aisles_not_connected")
    if am is not None and not _approx(am.rect[3] - am.rect[1], 1500.0):
        aisle_issues.append("main_aisle_width!=1500")
    obstacle_aisles = {o.id: sorted(a.id for a in aisle_list if rect_inside(o.bbox, a.rect)) for o in obstacle_list}

    # ---- 障碍物 ----
    obstacle_issues: List[str] = []
    for o in obstacle_list:
        if not rect_inside(o.bbox, interior):
            obstacle_issues.append(f"{o.id}:outside")
        if any(_obstacle_rect_overlap(o, m.rect) for m in machine_list):
            obstacle_issues.append(f"{o.id}:machine_overlap")
        if any(_obstacle_rect_overlap(o, z.rect) for z in zone_list):
            obstacle_issues.append(f"{o.id}:zone_overlap")
        if any(_obstacle_rect_overlap(o, p.rect) for p in port_list):
            obstacle_issues.append(f"{o.id}:port_overlap")
        if any(_obstacle_circle_overlap(o, t.position, t.radius_mm) for t in task_list):
            obstacle_issues.append(f"{o.id}:task_overlap")
    for i, a in enumerate(obstacle_list):
        for b in obstacle_list[i + 1:]:
            if _obstacle_overlap(a, b):
                obstacle_issues.append(f"{a.id}~{b.id}")

    # ---- 墙体 / 外廓 ----
    wall_issues: List[str] = []
    if len(wall_list) != 6:
        wall_issues.append(f"count={len(wall_list)}")
    envelope = None
    if wall_list:
        envelope = (min(w.rect[0] for w in wall_list), min(w.rect[1] for w in wall_list),
                    max(w.rect[2] for w in wall_list), max(w.rect[3] for w in wall_list))
        if not all(_approx(envelope[i], v) for i, v in enumerate((0.0, 0.0, FACTORY_WIDTH_MM, FACTORY_HEIGHT_MM))):
            wall_issues.append(f"envelope={envelope}")
        if not all(min(w.rect[2] - w.rect[0], w.rect[3] - w.rect[1]) == WALL_THICKNESS_MM for w in wall_list):
            wall_issues.append("wall_thickness!=150")
        if any(not rect_inside(w.rect, (-1e-6, -1e-6, FACTORY_WIDTH_MM + 1e-6, FACTORY_HEIGHT_MM + 1e-6), 1e-6)
               for w in wall_list):
            wall_issues.append("wall_outside_envelope")
        for i, a in enumerate(wall_list):
            for b in wall_list[i + 1:]:
                if rects_overlap(a.rect, b.rect):
                    wall_issues.append(f"{a.id}~{b.id}")
    openings_ok = (left_gap is not None and right_gap is not None
                   and all(_approx(left_gap[i], LOADING_OPENING_Y_MM[i]) for i in range(2))
                   and all(_approx(right_gap[i], LOADING_OPENING_Y_MM[i]) for i in range(2)))
    if not openings_ok:
        wall_issues.append(f"openings_left={left_gap},right={right_gap}")

    return {
        "rule_issues": rule_issues,
        "machines": {"issues": machine_issues, "count": len(machine_list)},
        "sensors": {
            "links": sensor_links, "verified": sensor_verified, "total": sensor_total,
            "all_boundary_45": all_boundary_45, "mismatches": sensor_mismatches,
            "placement_issues": sensor_placement_issues,
            "per_machine": {mid: len(ids) for mid, ids in sorted(machine_to_sensors.items())},
            "machine_to_sensors": {mid: sorted(ids) for mid, ids in sorted(machine_to_sensors.items())},
        },
        "tasks": {
            "details": task_details, "placement_issues": task_placement_issues,
            "target_issues": task_target_issues, "verified": verified_tasks, "total": len(task_details),
            "kind_counts": kind_counts, "machine_to_tasks": {mid: sorted(ids) for mid, ids in sorted(machine_to_tasks.items())},
            "service_targets_ok": service_targets_ok,
            "min_safety_zone_clearance_mm": min_zone_detail["min_safety_zone_clearance_mm"],
            "min_safety_zone_clearance": {k: min_zone_detail[k] for k in ("id", "nearest_safety_zone_id")},
            "min_obstacle_clearance_mm": min_obs_detail["min_obstacle_clearance_mm"],
            "min_obstacle_clearance": {k: min_obs_detail[k] for k in ("id", "nearest_obstacle_id")},
        },
        "machine_coverage": machine_coverage,
        "ports": {
            "links": port_links, "verified": ports_verified, "total": len(port_list),
            "issues": port_issues, "port_to_task": port_to_task,
            "left_gap_mm": list(left_gap) if left_gap else None,
            "right_gap_mm": list(right_gap) if right_gap else None,
        },
        "zones": {"issues": zone_issues, "count": len(zone_list), "covered": zones_cover_machines,
                  "by_machine": {mid: sorted(ids) for mid, ids in sorted(zones_by_machine.items())}},
        "aisles": {"issues": aisle_issues, "count": len(aisle_list), "connected": aisles_connected,
                   "passage_widths_mm": passage_widths},
        "obstacles": {"issues": obstacle_issues, "count": len(obstacle_list), "aisle_membership": obstacle_aisles},
        "walls": {"issues": wall_issues, "count": len(wall_list), "envelope_mm": list(envelope) if envelope else None,
                  "openings_ok": openings_ok, "left_gap_mm": list(left_gap) if left_gap else None,
                  "right_gap_mm": list(right_gap) if right_gap else None},
    }


# ===========================================================================
# 4. factory_data.json 组装（确定性：无时间戳、固定排序、固定键序）
# ===========================================================================
def build_factory_data(models: FactoryLayout, analysis: Mapping[str, Any],
                       dxf_file: Path, audit_file: Path, root: Path,
                       categories: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    links_by_sensor = {link["sensor_id"]: link for link in analysis["sensors"]["links"]}
    details_by_task = {detail["id"]: detail for detail in analysis["tasks"]["details"]}
    links_by_port = {link["port_id"]: link for link in analysis["ports"]["links"]}
    zones_by_machine = analysis["zones"]["by_machine"]
    obstacle_aisles = analysis["obstacles"]["aisle_membership"]
    coverage = analysis["machine_coverage"]

    # 原始 XDATA（按类别/ID 索引），供契约字段 machines[].xdata 使用
    xdata_by_kind: Dict[str, Dict[str, Dict[str, str]]] = {}
    for kind, recs in (categories or {}).items():
        if not isinstance(recs, Mapping):
            continue
        xdata_by_kind[str(kind)] = {
            str(eid): {str(k): str(v) for k, v in (rec.get("xdata") or {}).items()}
            for eid, rec in recs.items() if isinstance(rec, Mapping)
        }

    walls: List[Dict[str, Any]] = []
    for w in sorted(models.walls, key=lambda item: item.id):
        d = w.to_dict()
        rect = w.rect_mm
        d.update({
            "x": rect[0], "y": rect[1],
            "width_mm": r3(rect[2] - rect[0]), "height_mm": r3(rect[3] - rect[1]),
            "center_mm": [r3((rect[0] + rect[2]) / 2.0), r3((rect[1] + rect[3]) / 2.0)],
        })
        walls.append(d)

    machines: List[Dict[str, Any]] = []
    for m in sorted(models.machines, key=lambda item: item.id):
        cov = coverage.get(m.id, {})
        d = m.to_dict(cov.get("sensor_ids", []), cov.get("task_ids", []))
        d["safety_zone_ids"] = zones_by_machine.get(m.id, [])
        xd = xdata_by_kind.get("MACHINE", {}).get(m.id, {})
        d.update({
            # 用户数据契约别名：width(x 向)、length(y 向)、rotation、bbox、xdata
            "width": d["width_mm"],
            "length": d["height_mm"],
            "rotation": _xf(xd, "rotation") if "rotation" in xd else 0.0,
            "bbox": list(m.rect_mm),
            "xdata": xd,
        })
        machines.append(d)

    sensors: List[Dict[str, Any]] = []
    for s in sorted(models.sensors, key=lambda item: item.id):
        link = links_by_sensor[s.id]
        d = s.to_dict()
        d.update({
            "range": SENSOR_ASSOCIATION_RANGE_MM,
            "nearest_machine_id": link["nearest_machine_id"],
            "nearest_machine_center_distance_mm": link["nearest_machine_center_distance_mm"],
            "boundary_distance_mm": link["boundary_distance_mm"],
            "association_ok": link["association_ok"],
        })
        sensors.append(d)

    obstacles: List[Dict[str, Any]] = []
    for o in sorted(models.obstacles, key=lambda item: item.id):
        d = o.to_dict()
        d["aisle_ids"] = obstacle_aisles.get(o.id, [])
        d["in_main_aisle"] = "AISLE_MAIN" in d["aisle_ids"]
        bx0, by0, bx1, by1 = (r3(v) for v in o.bbox)
        d.update({
            # 用户数据契约别名：x/y/width/height、bbox、polygon（矩形四角）、safety_margin
            "x": bx0,
            "y": by0,
            "width": r3(bx1 - bx0),
            "height": r3(by1 - by0),
            "bbox": [bx0, by0, bx1, by1],
            "polygon": ([[bx0, by0], [bx1, by0], [bx1, by1], [bx0, by1]]
                        if o.shape == "rect" else None),
            "safety_margin": OBSTACLE_SAFETY_MARGIN_MM,
        })
        obstacles.append(d)

    task_points: List[Dict[str, Any]] = []
    for t in sorted(models.task_points, key=lambda item: item.id):
        det = details_by_task[t.id]
        d = t.to_dict()
        d.update({
            "aisle_ids": det["aisle_ids"],
            "in_aisle": bool(det["aisle_ids"]),
            "nearest_machine_id": det["nearest_machine_id"],
            "nearest_machine_distance_mm": det["nearest_machine_distance_mm"],
            "nearest_safety_zone_id": det["nearest_safety_zone_id"],
            "min_safety_zone_clearance_mm": det["min_safety_zone_clearance_mm"],
            "safety_zone_clearance_ok": det["safety_zone_clearance_ok"],
            "nearest_obstacle_id": det["nearest_obstacle_id"],
            "min_obstacle_clearance_mm": det["min_obstacle_clearance_mm"],
            "obstacle_clearance_ok": det["obstacle_clearance_ok"],
            "target_association_ok": det["target_association_ok"],
            "target_detail": det["target_detail"],
            # 用户数据契约别名：type(kind) 与 priority（1 最高）
            "type": t.kind,
            "priority": task_priority(t.kind),
        })
        task_points.append(d)

    loading_ports: List[Dict[str, Any]] = []
    for p in sorted(models.loading_ports, key=lambda item: item.id):
        link = links_by_port[p.id]
        d = p.to_dict()
        d.update({
            "coincident_aisle_ids": link["coincident_aisle_ids"],
            "opening_y_range_mm": [r3(p.rect[1]), r3(p.rect[3])],
            "task_marker_inside": link["task_marker_inside_port"],
            "aligned_wall_opening": link["aligned_wall_opening"],
        })
        loading_ports.append(d)

    safety_zones = [z.to_dict() for z in sorted(models.safety_zones, key=lambda item: item.id)]

    aisles: List[Dict[str, Any]] = []
    for a in sorted(models.aisles, key=lambda item: item.id):
        d = a.to_dict()
        passage = analysis["aisles"]["passage_widths_mm"][a.id]
        d.update({
            "passage_width_mm": passage,
            "min_passage_width_mm": MIN_AISLE_WIDTH_MM,
            "meets_min_width": bool(passage >= MIN_AISLE_WIDTH_MM - 1e-9),
            "obstacle_ids": sorted(o.id for o in models.obstacles if a.id in obstacle_aisles.get(o.id, [])),
            "coincident_port_ids": sorted(pid for pid, link in links_by_port.items()
                                          if a.id in link["coincident_aisle_ids"]),
        })
        aisles.append(d)

    sensor_assoc = analysis["sensors"]
    task_assoc = analysis["tasks"]
    port_assoc = analysis["ports"]
    spatial_associations = {
        "method": "nearest machine boundary distance; task target/aisle/clearance checks",
        "sensor_to_machine": {link["sensor_id"]: link["nearest_machine_id"] for link in sensor_assoc["links"]},
        "machine_to_sensors": sensor_assoc["machine_to_sensors"],
        "machine_to_tasks": task_assoc["machine_to_tasks"],
        "loading_port_to_task": port_assoc["port_to_task"],
        "task_to_target": {t.id: t.target_id for t in sorted(models.task_points, key=lambda item: item.id)},
        "sensor_verified": sensor_assoc["verified"],
        "sensor_total": sensor_assoc["total"],
        "all_verified": bool(sensor_assoc["verified"] == sensor_assoc["total"] == 21),
        "task_verified": task_assoc["verified"],
        "task_total": task_assoc["total"],
        "all_tasks_verified": bool(task_assoc["verified"] == task_assoc["total"] == 13),
        "loading_ports_verified": port_assoc["verified"],
        "loading_ports_total": port_assoc["total"],
    }

    # 用户数据契约：spatial_relations（sensor_machine 列表 + 21/21 计数）
    sensor_machine_relations = [
        {
            "sensor_id": link["sensor_id"],
            "machine_id": link["nearest_machine_id"],
            "xdata_machine_id": link["xdata_machine_id"],
            "boundary_distance_mm": link["boundary_distance_mm"],
            "valid": bool(link["association_ok"]),
        }
        for link in sorted(sensor_assoc["links"], key=lambda item: item["sensor_id"])
    ]
    spatial_relations = {
        "method": spatial_associations["method"],
        "sensor_machine": sensor_machine_relations,
        "sensor_to_machine": spatial_associations["sensor_to_machine"],
        "machine_to_sensors": spatial_associations["machine_to_sensors"],
        "valid_count": sensor_assoc["verified"],
        "total_count": sensor_assoc["total"],
        "all_valid": bool(sensor_assoc["verified"] == sensor_assoc["total"] == 21),
    }

    # 用户数据契约：meta（generated_at 固定为图纸日期零点，保证字节级可复现，不使用运行时钟）
    meta = {
        "units": "mm",
        "canvas": {"width": float(FACTORY_WIDTH_MM), "height": float(FACTORY_HEIGHT_MM)},
        "source_dxf": rel_path(dxf_file, root),
        "generated_at": f"{DRAWING_DATE}T00:00:00Z",
        "version": SCHEMA_VERSION,
    }

    frame = frame_spec()
    frame.update({
        "title_zh": DRAWING_TITLE_ZH, "drawing_no": DRAWING_NO,
        "rev": DRAWING_REV, "date": DRAWING_DATE, "standard": DRAWING_STANDARD,
    })
    factory = {
        "name": PROJECT_NAME,
        "name_zh": PROJECT_NAME_ZH,
        "width_mm": float(FACTORY_WIDTH_MM),
        "height_mm": float(FACTORY_HEIGHT_MM),
        "wall_thickness_mm": float(WALL_THICKNESS_MM),
        "origin_mm": [0.0, 0.0],
        "coordinate_system": "Cartesian; x right, y up; origin at factory bottom-left; all lengths in mm",
        "interior_bounds_mm": [float(v) for v in INTERIOR_BOUNDS_MM],
        "loading_openings": [
            {"side": "west", "x_mm": [0.0, float(WALL_THICKNESS_MM)],
             "y_mm": [float(LOADING_OPENING_Y_MM[0]), float(LOADING_OPENING_Y_MM[1])], "port_id": "LOAD_IN"},
            {"side": "east", "x_mm": [float(FACTORY_WIDTH_MM - WALL_THICKNESS_MM), float(FACTORY_WIDTH_MM)],
             "y_mm": [float(LOADING_OPENING_Y_MM[0]), float(LOADING_OPENING_Y_MM[1])], "port_id": "LOAD_OUT"},
        ],
        "drawing": frame,
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "role": ROLE,
        "meta": meta,
        "factory": factory,
        "source": {
            "dxf": rel_path(dxf_file, root),
            "dxf_sha256": sha256_file(dxf_file),
            "xdata_appid": APP_ID,
            "extractor": EXTRACTOR_NAME,
            "units": "mm",
            "extraction_audit": rel_path(audit_file, root),
        },
        "counts": models.counts(),
        "walls": walls,
        "machines": machines,
        "sensors": sensors,
        "obstacles": obstacles,
        "task_points": task_points,
        "tasks": task_points,               # 用户数据契约别名
        "loading_ports": loading_ports,
        "safety_zones": safety_zones,
        "zones": safety_zones,              # 用户数据契约别名
        "aisles": aisles,
        "channels": aisles,                 # 用户数据契约别名
        "spatial_associations": spatial_associations,
        "spatial_relations": spatial_relations,  # 用户数据契约别名
        "rules": rules_payload(),
    }


def _serialize(data: Mapping[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


# ===========================================================================
# 5. 提取流水线
# ===========================================================================
class _Checks:
    def __init__(self) -> None:
        self.items: List[Dict[str, Any]] = []

    def add(self, cid: str, group: str, label: str, ok: bool, detail: str = "") -> bool:
        self.items.append({"id": cid, "group": group, "label": label, "ok": bool(ok), "detail": str(detail)})
        return bool(ok)

    def counts(self) -> Tuple[int, int]:
        passed = sum(1 for c in self.items if c["ok"])
        return passed, len(self.items) - passed


def _finalize(audit: Dict[str, Any], checks: _Checks, audit_file: Path, out_file: Path, root: Path) -> Dict[str, Any]:
    passed, failed = checks.counts()
    audit.update({
        "checks": checks.items, "passed": passed, "failed": failed, "errors": failed, "ok": failed == 0,
        "summary": f"{passed} passed / {failed} failed; factory_data.json extracted from DXF XDATA (APPID {APP_ID})",
    })
    audit_file.parent.mkdir(parents=True, exist_ok=True)
    audit_file.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sa = audit.get("sensor_associations", {})
    return {
        "ok": failed == 0, "passed": passed, "failed": failed, "errors": failed,
        "checks": checks.items,
        "factory_data_path": rel_path(out_file, root),
        "factory_data_sha256": audit.get("factory_data_sha256"),
        "sensor_verified": sa.get("verified", 0), "sensor_total": sa.get("total", 0),
        "audit_path": rel_path(audit_file, root), "audit": audit,
    }


def run_extraction(dxf_path: Optional[Path] = None, output_path: Optional[Path] = None,
                   audit_path: Optional[Path] = None, root: Path = ROOT) -> Dict[str, Any]:
    """执行完整提取：DXF -> 校验 -> 空间关联 -> factory_data.json + extraction_audit.json。"""
    root = Path(root).resolve()
    dxf_file = Path(dxf_path) if dxf_path else root / "CAD_Models" / "factory_layout.dxf"
    out_file = Path(output_path) if output_path else root / "Output_Data" / "factory_data.json"
    audit_file = Path(audit_path) if audit_path else root / "Output_Data" / "audit" / "extraction_audit.json"
    audit: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "role": ROLE,
        "stage": "extraction",
        "generated_at": utc_now(),
        "dxf": rel_path(dxf_file, root),
        "dxf_sha256": None,
        "factory_data": rel_path(out_file, root),
        "factory_data_sha256": None,
        "factory_data_bytes": 0,
        "xdata_appid": APP_ID,
    }
    checks = _Checks()

    if not dxf_file.exists():
        checks.add("X-00", "extract", "DXF file exists", False, str(dxf_file))
        return _finalize(audit, checks, audit_file, out_file, root)
    try:
        doc = CadGateway(appid=APP_ID).open_dxf(dxf_file)
    except Exception as exc:
        checks.add("X-00", "extract", "DXF readable", False, f"{type(exc).__name__}: {exc}")
        return _finalize(audit, checks, audit_file, out_file, root)
    audit["dxf_sha256"] = sha256_file(dxf_file)

    scanned = scan_domain_entities(doc)
    cats = scanned["categories"]
    issues = scanned["issues"]

    # X-01 文件结构与清单
    count_bad = [f"{layer}={scanned['primary_counts'].get(layer, 0)}/{expected}"
                 for layer, (_kind, expected) in LAYER_ENTITY_SPECS.items()
                 if scanned["primary_counts"].get(layer, 0) != expected]
    appid_ok = bool(doc.appids.has_entry(APP_ID))
    checks.add(
        "X-01", "extract",
        "DXF readable; APPID FACTORY_A registered; 8 primary layers carry 6 walls/7 machines/7 obstacles/21 sensors/13 tasks/2 ports/7 zones/3 aisles",
        appid_ok and not count_bad and scanned["primary_total"] == 66,
        f"appid={appid_ok}, primary_total={scanned['primary_total']}, counts={scanned['primary_counts']}, errors={count_bad}",
    )

    # X-02 XDATA 结构
    issue_counts = {k: len(v) for k, v in issues.items()}
    checks.add(
        "X-02", "extract",
        "Exactly 66 primary domain entities carry complete XDATA; no duplicates, wrong categories, missing XDATA or stray domain XDATA",
        scanned["xdata_count"] == 66 and scanned["primary_total"] == 66 and sum(issue_counts.values()) == 0,
        f"xdata_entities={scanned['xdata_count']}, primary_entities={scanned['primary_total']}, issue_counts={issue_counts}",
    )

    # X-03 XDATA <-> 实体几何 / 规则
    checks.add(
        "X-03", "extract",
        "XDATA geometry agrees with DXF entity geometry; machine loads, sensor thresholds/types and domain enums agree with factory_rules",
        scanned["geometry_checked"] == 66 and scanned["geometry_ok"] == 66 and not scanned["geometry_mismatches"],
        f"checked={scanned['geometry_checked']}, consistent={scanned['geometry_ok']}, mismatches={scanned['geometry_mismatches'][:8]}",
    )

    # X-04 数据模型不变量
    models: Optional[FactoryLayout] = None
    build_error = ""
    try:
        models = build_models(cats)
        models.validate_invariants()
    except Exception as exc:
        build_error = f"{type(exc).__name__}: {exc}"
    checks.add(
        "X-04", "extract",
        "FactoryLayout invariants: counts 7/21/7/13/2/7/3/6, unique IDs and valid cross-references",
        models is not None and not build_error,
        build_error or f"counts={models.counts() if models else None}",
    )
    if models is None:
        for cid, label in (
            ("X-05", "Rules consistency"), ("X-06", "Sensor-machine spatial association"),
            ("X-07", "Machine coverage / service task targets"), ("X-08", "Loading port cross-links"),
            ("X-09", "Task point placement and clearances"), ("X-10", "Safety zones"),
            ("X-11", "Aisles"), ("X-12", "Obstacles"), ("X-13", "Walls / openings"),
            ("X-14", "Deterministic factory_data.json"), ("X-15", "factory_data.json read-back"),
        ):
            checks.add(cid, "extract", label, False, "not evaluated: model build failed")
        return _finalize(audit, checks, audit_file, out_file, root)

    analysis = analyze_layout(models)
    sa = analysis["sensors"]
    ta = analysis["tasks"]
    pa = analysis["ports"]
    za = analysis["zones"]
    aa = analysis["aisles"]
    oa = analysis["obstacles"]
    wa = analysis["walls"]
    coverage = analysis["machine_coverage"]
    kind_counts = ta["kind_counts"]

    # X-05 规则一致性
    checks.add(
        "X-05", "rules",
        "7 machines and 21 sensors match factory_rules.py profiles/thresholds/placements (loads 500/500/500/500/300/400/250 kg)",
        not analysis["rule_issues"] and len(models.machines) == 7 and len(models.sensors) == 21,
        f"machines={len(models.machines)}, sensors={len(models.sensors)}, rule_issues={analysis['rule_issues'][:6]}",
    )

    # X-06 传感器空间关联
    per_machine_3 = all(v == 3 for v in sa["per_machine"].values()) and len(sa["per_machine"]) == 7
    checks.add(
        "X-06", "association",
        "Sensor-machine spatial association 21/21: nearest machine boundary == XDATA machine_id, boundary distance 45.0 mm, 3 sensors per machine, no overlaps",
        sa["verified"] == 21 and sa["total"] == 21 and sa["all_boundary_45"] and not sa["placement_issues"] and per_machine_3,
        f"verified={sa['verified']}/{sa['total']}, boundary_distance_mm=45.0, per_machine={sa['per_machine']}, "
        f"mismatches={sa['mismatches']}, placement_issues={sa['placement_issues'][:5]}",
    )

    # X-07 机台覆盖与服务任务目标
    cov_ok = len(coverage) == 7 and all(v["sensors"] == 3 and v["tasks"] == 1 for v in coverage.values())
    checks.add(
        "X-07", "association",
        "Machine coverage 7/7: each machine owns 3 associated sensors and 1 machine_service task; all 7 service tasks target their nearest machine",
        cov_ok and ta["service_targets_ok"] and kind_counts["machine_service"] == 7,
        f"machine_service={kind_counts['machine_service']}, service_targets_ok={ta['service_targets_ok']}, "
        f"coverage={{machine:(sensors,tasks)}}=" + str({k: (v["sensors"], v["tasks"]) for k, v in coverage.items()}),
    )

    # X-08 装载口
    checks.add(
        "X-08", "association",
        "Loading ports LOAD_IN/LOAD_OUT <-> TP_08/TP_09 cross-linked, markers at port centers, aligned with wall openings y=2500..3500 and west/east approach aisles",
        pa["verified"] == 2 and pa["total"] == 2 and not pa["issues"],
        f"verified={pa['verified']}/{pa['total']}, links="
        + str([{"port": l["port_id"], "task": l["task_point_id"], "ok": l["ok"]} for l in pa["links"]])
        + f", issues={pa['issues']}",
    )

    # X-09 任务点布置与净距
    loading_n = kind_counts["loading_in"] + kind_counts["loading_out"]
    free_n = sum(kind_counts[k] for k in ("charging", "parking", "buffer", "inspection"))
    checks.add(
        "X-09", "layout",
        "13 task points: valid targets (7 machine / 2 loading / 4 free), fully inside aisles, clear of machines, >=200 mm from safety zones and >=400 mm from obstacles",
        ta["total"] == 13 and not ta["placement_issues"] and not ta["target_issues"] and ta["verified"] == ta["total"],
        f"tasks={ta['total']}, machine={kind_counts['machine_service']}, loading={loading_n}, free={free_n}, "
        f"min_safety_zone_clearance={ta['min_safety_zone_clearance_mm']} mm (>=200), "
        f"min_obstacle_clearance={ta['min_obstacle_clearance_mm']} mm (>=400), "
        f"placement_issues={ta['placement_issues'][:5]}, target_issues={ta['target_issues'][:5]}",
    )

    # X-10 安全区
    checks.add(
        "X-10", "layout",
        "7 safety zones: one per machine (SZ_<machine_id>), attached to machine front edge, disjoint from machines/ports/aisles/tasks/obstacles",
        za["covered"] and not za["issues"] and za["count"] == 7,
        f"zones={za['count']}, covered={za['covered']}, issues={za['issues'][:6]}",
    )

    # X-11 通道
    checks.add(
        "X-11", "layout",
        "3 connected aisles inside interior: passage width >=1000 mm (main 1500 mm, door approaches 1000 mm), clear of machines and safety zones",
        aa["count"] == 3 and aa["connected"] and not aa["issues"],
        f"aisles={aa['count']}, connected={aa['connected']}, passage_widths_mm={aa['passage_widths_mm']}, issues={aa['issues'][:5]}",
    )

    # X-12 障碍物
    checks.add(
        "X-12", "layout",
        "7 obstacles (2 pillars in main aisle + pallets/cabinet/waste/forklift): valid types, inside interior, pairwise disjoint, clear of machines/zones/ports/tasks",
        oa["count"] == 7 and not oa["issues"],
        f"obstacles={oa['count']}, in_main_aisle={[k for k, v in oa['aisle_membership'].items() if 'AISLE_MAIN' in v]}, "
        f"issues={oa['issues'][:6]}",
    )

    # X-13 墙体 / 洞口
    checks.add(
        "X-13", "layout",
        "Facility envelope 7000x6000 mm enclosed by 6 wall segments (150 mm); west/east loading openings y=2500..3500 match LOAD_IN/LOAD_OUT",
        wa["count"] == 6 and not wa["issues"] and wa["openings_ok"],
        f"walls={wa['count']}, envelope={wa['envelope_mm']}, openings(left,right)=({wa['left_gap_mm']},{wa['right_gap_mm']}), "
        f"issues={wa['issues'][:5]}",
    )

    # ---- 生成 factory_data.json（两次独立组装验证确定性） ----
    data = build_factory_data(models, analysis, dxf_file, audit_file, root, categories=cats)
    raw = _serialize(data)
    models_again = build_models(cats)
    analysis_again = analyze_layout(models_again)
    raw_again = _serialize(build_factory_data(models_again, analysis_again, dxf_file, audit_file, root,
                                             categories=cats))
    checks.add(
        "X-14", "data",
        "factory_data.json is deterministic: two independent assemblies from the same DXF are byte-identical (fixed meta.generated_at; no runtime timestamps)",
        raw == raw_again,
        f"bytes={len(raw.encode('utf-8'))}, sha256={hashlib.sha256(raw.encode('utf-8')).hexdigest()}",
    )

    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_bytes(raw.encode("utf-8"))
    data_sha = sha256_file(out_file)
    data_bytes = out_file.stat().st_size
    reloaded = json.loads(out_file.read_text(encoding="utf-8"))
    sha_ok = data_sha == hashlib.sha256(raw.encode("utf-8")).hexdigest()
    rb_checks = {
        "sha256_matches_serialized_bytes": sha_ok,
        "counts_match": reloaded.get("counts") == models.counts(),
        "sensor_count_21": len(reloaded.get("sensors", [])) == 21,
        "sensor_assoc_21": all(s.get("association_ok") is True for s in reloaded.get("sensors", []))
                           and reloaded.get("spatial_associations", {}).get("sensor_verified") == 21
                           and reloaded.get("spatial_associations", {}).get("all_verified") is True,
        "machine_count_7": len(reloaded.get("machines", [])) == 7,
        "obstacle_count_7": len(reloaded.get("obstacles", [])) == 7,
        "task_count_13": len(reloaded.get("task_points", [])) == 13,
        "all_task_targets_ok": all(t.get("target_association_ok") is True for t in reloaded.get("task_points", [])),
        "rules_match": reloaded.get("rules") == rules_payload(),
        "dxf_sha_matches": reloaded.get("source", {}).get("dxf_sha256") == audit["dxf_sha256"],
        # 用户数据契约（meta/machines/sensors/obstacles/tasks/zones/channels/spatial_relations）
        "contract_top_keys": all(k in reloaded for k in
                                 ("meta", "tasks", "zones", "channels", "spatial_relations")),
        "contract_meta_ok": (reloaded.get("meta", {}).get("units") == "mm"
                             and reloaded.get("meta", {}).get("canvas") ==
                             {"width": float(FACTORY_WIDTH_MM), "height": float(FACTORY_HEIGHT_MM)}
                             and bool(reloaded.get("meta", {}).get("source_dxf"))
                             and bool(reloaded.get("meta", {}).get("generated_at"))
                             and reloaded.get("meta", {}).get("version") == SCHEMA_VERSION),
        "contract_machine_fields": all(
            all(k in m for k in ("id", "name", "type", "x", "y", "width", "length",
                                 "rotation", "bbox", "xdata"))
            for m in reloaded.get("machines", [])),
        "contract_sensor_fields": all(
            all(k in s for k in ("id", "type", "machine_id", "x", "y", "range", "unit"))
            for s in reloaded.get("sensors", [])),
        "contract_obstacle_fields": all(
            all(k in o for k in ("id", "type", "x", "y", "width", "height", "bbox", "safety_margin"))
            and ("polygon" in o or "bbox" in o)
            for o in reloaded.get("obstacles", [])),
        "contract_task_fields": all(
            all(k in t for k in ("id", "name", "type", "x", "y", "priority"))
            for t in reloaded.get("tasks", [])),
        "contract_zones_channels": (len(reloaded.get("zones", [])) == 7
                                    and len(reloaded.get("channels", [])) == 3),
        "contract_spatial_relations": (
            len(reloaded.get("spatial_relations", {}).get("sensor_machine", [])) == 21
            and reloaded.get("spatial_relations", {}).get("valid_count") == 21
            and reloaded.get("spatial_relations", {}).get("total_count") == 21),
    }
    checks.add(
        "X-15", "data",
        "factory_data.json written (UTF-8) and re-parsed: sha256, counts, 21/21 sensor association, 13 task targets, rules snapshot, DXF sha256 and user contract aliases consistent",
        all(rb_checks.values()),
        f"path={rel_path(out_file, root)}, bytes={data_bytes}, sha256={data_sha}, checks={rb_checks}",
    )

    audit.update({
        "factory_data_sha256": data_sha,
        "factory_data_bytes": data_bytes,
        "counts": models.counts(),
        "xdata": {
            "primary_entities": scanned["primary_total"],
            "xdata_entities": scanned["xdata_count"],
            "geometry_checked": scanned["geometry_checked"],
            "geometry_consistent": scanned["geometry_ok"],
            "geometry_mismatches": scanned["geometry_mismatches"],
            "issue_counts": issue_counts,
            "structure_issues": {k: v[:10] for k, v in issues.items()},
        },
        "sensor_associations": {
            "verified": sa["verified"], "total": sa["total"],
            "all_verified": bool(sa["verified"] == sa["total"] == 21),
            "expected_boundary_distance_mm": _EXPECTED_BOUNDARY_MM,
            "all_boundary_distance_ok": sa["all_boundary_45"],
            "per_machine_sensor_counts": sa["per_machine"],
            "mismatches": sa["mismatches"], "placement_issues": sa["placement_issues"],
            "links": sa["links"],
        },
        "task_associations": {
            "total": ta["total"], "verified": ta["verified"], "kind_counts": kind_counts,
            "machine_service": kind_counts["machine_service"], "loading": loading_n, "free": free_n,
            "service_targets_ok": ta["service_targets_ok"],
            "placement_issues": ta["placement_issues"], "target_issues": ta["target_issues"],
            "min_safety_zone_clearance_mm": ta["min_safety_zone_clearance_mm"],
            "min_safety_zone_clearance": ta["min_safety_zone_clearance"],
            "min_obstacle_clearance_mm": ta["min_obstacle_clearance_mm"],
            "min_obstacle_clearance": ta["min_obstacle_clearance"],
            "details": ta["details"],
        },
        "loading_port_associations": {
            "verified": pa["verified"], "total": pa["total"], "issues": pa["issues"],
            "wall_openings_mm": {"left": pa["left_gap_mm"], "right": pa["right_gap_mm"]},
            "links": pa["links"],
        },
        "machine_coverage": coverage,
        "geometry_checks": {"machines": analysis["machines"], "zones": za, "aisles": aa, "obstacles": oa, "walls": wa},
        "factory_data_readback": rb_checks,
    })
    return _finalize(audit, checks, audit_file, out_file, root)


# ===========================================================================
# 6. 命令行
# ===========================================================================
def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="角色 A：从布局 DXF 的 XDATA 提取 factory_data.json 并输出提取/空间关联审计")
    ap.add_argument("--dxf", default=str(DEFAULT_DXF), help="输入布局 DXF")
    ap.add_argument("--output", default=str(DEFAULT_OUTPUT), help="输出 factory_data.json")
    ap.add_argument("--audit", default=str(DEFAULT_AUDIT), help="输出 extraction_audit.json")
    args = ap.parse_args(argv)

    result = run_extraction(Path(args.dxf), Path(args.output), Path(args.audit), root=ROOT)
    audit = result["audit"]
    print(f"DXF          : {audit.get('dxf')} sha256={audit.get('dxf_sha256')}")
    print(f"factory_data : {result['factory_data_path']} ({audit.get('factory_data_bytes', 0)} bytes) sha256={result['factory_data_sha256']}")
    print(f"Data audit   : {result['passed']} passed / {result['failed']} failed -> {result['audit_path']}")
    print(f"Associations : sensors {result['sensor_verified']}/{result['sensor_total']}"
          f" | tasks {audit.get('task_associations', {}).get('verified', 0)}/{audit.get('task_associations', {}).get('total', 0)}"
          f" | ports {audit.get('loading_port_associations', {}).get('verified', 0)}/{audit.get('loading_port_associations', {}).get('total', 0)}")
    for c in result["checks"]:
        if not c["ok"]:
            print(f"  [FAIL] {c['id']} {c['label']}  {c.get('detail', '')}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

