#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""角色 A · 工厂领域数据模型与几何工具。

提供：
* 机台 / 传感器 / 障碍物 / 任务点 / 装载口 / 安全区 / 通道 / 墙体 数据类；
* 2D 矩形、圆、点到形状距离与重叠判定；
* FactoryLayout 引用完整性校验与 factory_data.json 需要的序列化字典。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from factory_rules import (
    INTERIOR_BOUNDS_MM,
    LAYER_ENTITY_SPECS,
    MACHINE_PROFILES,
    REQUIRED_COUNTS,
    SENSOR_TYPES,
    TASK_KINDS,
)

Point = Tuple[float, float]
Rect = Tuple[float, float, float, float]
EPS = 1e-9


def r3(value: float) -> float:
    """四舍五入到 0.001 并消除 -0.0。"""
    v = round(float(value), 3)
    return 0.0 if v == 0 else v


def _pt(p: Sequence[float]) -> Point:
    return (float(p[0]), float(p[1]))


# ---------------------------------------------------------------------------
# 几何工具（所有坐标单位 mm）
# ---------------------------------------------------------------------------
def rect_center(rect: Sequence[float]) -> Point:
    x0, y0, x1, y1 = rect
    return ((x0 + x1) / 2.0, (y0 + y1) / 2.0)


def rect_wh(rect: Sequence[float]) -> Tuple[float, float]:
    x0, y0, x1, y1 = rect
    return (x1 - x0, y1 - y0)


def rects_overlap(a: Sequence[float], b: Sequence[float], tol: float = EPS) -> bool:
    """两个矩形是否有正面积重叠（仅边界接触不算重叠）。"""
    return (min(a[2], b[2]) - max(a[0], b[0]) > tol and
            min(a[3], b[3]) - max(a[1], b[1]) > tol)


def rect_inside(inner: Sequence[float], outer: Sequence[float], tol: float = 1e-6) -> bool:
    return (inner[0] >= outer[0] - tol and inner[1] >= outer[1] - tol and
            inner[2] <= outer[2] + tol and inner[3] <= outer[3] + tol)


def point_in_rect(p: Sequence[float], rect: Sequence[float], tol: float = 1e-9) -> bool:
    """点是否位于矩形内（含边界，容差 tol）。"""
    x, y = float(p[0]), float(p[1])
    return rect[0] - tol <= x <= rect[2] + tol and rect[1] - tol <= y <= rect[3] + tol


def point_in_rect_strict(p: Sequence[float], rect: Sequence[float], margin: float = 0.0) -> bool:
    x, y = float(p[0]), float(p[1])
    return rect[0] + margin < x < rect[2] - margin and rect[1] + margin < y < rect[3] - margin


def point_rect_distance(p: Sequence[float], rect: Sequence[float]) -> float:
    """点到矩形形状的距离；点在矩形内部时为 0（用于最近机台吸附/空间关联）。"""
    x, y = float(p[0]), float(p[1])
    dx = max(rect[0] - x, 0.0, x - rect[2])
    dy = max(rect[1] - y, 0.0, y - rect[3])
    return math.hypot(dx, dy)


def point_rect_edge_distance(p: Sequence[float], rect: Sequence[float]) -> float:
    """点到矩形边界的距离（内部点到最近边的距离；外部与 point_rect_distance 相同）。"""
    x, y = float(p[0]), float(p[1])
    if point_in_rect(p, rect):
        return min(x - rect[0], rect[2] - x, y - rect[1], rect[3] - y)
    return point_rect_distance(p, rect)


def point_circle_distance(p: Sequence[float], center: Sequence[float], radius: float) -> float:
    """点到圆周（形状边界）的距离；点在圆内时为 0。"""
    return max(0.0, math.hypot(float(p[0]) - center[0], float(p[1]) - center[1]) - radius)


def point_circle_edge_distance(p: Sequence[float], center: Sequence[float], radius: float) -> float:
    """点到圆周边的距离；点在圆内返回负值（到最近圆周的距离）。"""
    d = math.hypot(float(p[0]) - center[0], float(p[1]) - center[1])
    return d - radius


def circle_rect_overlap(center: Sequence[float], radius: float, rect: Sequence[float],
                        tol: float = EPS) -> bool:
    """圆与矩形是否有正面积重叠（相切不算）。"""
    dist = point_rect_distance(center, rect)
    if dist == 0.0 and point_in_rect(center, rect):
        return True
    return dist < radius - tol


def circle_circle_overlap(c1: Sequence[float], r1: float, c2: Sequence[float], r2: float,
                          tol: float = EPS) -> bool:
    """两圆是否有正面积重叠（相切不算）。"""
    return math.hypot(c1[0] - c2[0], c1[1] - c2[1]) < r1 + r2 - tol


def rect_circle_overlap(rect: Sequence[float], center: Sequence[float], radius: float,
                        tol: float = EPS) -> bool:
    return circle_rect_overlap(center, radius, rect, tol)


def rect_distance(a: Sequence[float], b: Sequence[float]) -> float:
    """两个矩形（含内部）之间的最小距离；重叠时为 0。"""
    dx = max(a[0] - b[2], b[0] - a[2], 0.0)
    dy = max(a[1] - b[3], b[1] - a[3], 0.0)
    return math.hypot(dx, dy)


def point_bbox_distance(p: Sequence[float], bbox: Sequence[float]) -> float:
    """点到轴对齐包围盒的欧氏距离；包围盒内部为 0。"""
    x, y = float(p[0]), float(p[1])
    dx = max(bbox[0] - x, 0.0, x - bbox[2])
    dy = max(bbox[1] - y, 0.0, y - bbox[3])
    return math.hypot(dx, dy)


# ---------------------------------------------------------------------------
# 数据类
# ---------------------------------------------------------------------------
@dataclass
class Wall:
    id: str
    rect: Rect

    @property
    def rect_mm(self) -> Rect:
        return tuple(r3(v) for v in self.rect)  # type: ignore[return-value]

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "rect_mm": list(self.rect_mm)}


@dataclass
class Machine:
    id: str
    name: str
    type: str
    rect: Rect
    load_limit_kg: float

    @property
    def rect_mm(self) -> Rect:
        return tuple(r3(v) for v in self.rect)  # type: ignore[return-value]

    @property
    def x(self) -> float:
        return r3(self.rect[0])

    @property
    def y(self) -> float:
        return r3(self.rect[1])

    @property
    def width_mm(self) -> float:
        return r3(self.rect[2] - self.rect[0])

    @property
    def height_mm(self) -> float:
        return r3(self.rect[3] - self.rect[1])

    @property
    def center_mm(self) -> Point:
        c = rect_center(self.rect)
        return (r3(c[0]), r3(c[1]))

    def to_dict(self, sensor_ids: Optional[Iterable[str]] = None,
                task_ids: Optional[Iterable[str]] = None) -> Dict[str, Any]:
        x, y = self.center_mm
        return {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "rect_mm": list(self.rect_mm),
            "x": self.x,
            "y": self.y,
            "width_mm": self.width_mm,
            "height_mm": self.height_mm,
            "center_mm": [x, y],
            "load_limit_kg": r3(self.load_limit_kg),
            "sensor_ids": sorted(sensor_ids or []),
            "task_ids": sorted(task_ids or []),
        }


@dataclass
class Sensor:
    id: str
    machine_id: str
    type: str
    placement: str
    position: Tuple[float, float]
    radius_mm: float

    def __post_init__(self) -> None:
        if self.type not in SENSOR_TYPES:
            raise ValueError(f"{self.id}: 未知传感器类型 {self.type!r}")

    def rule_spec(self) -> Dict[str, Any]:
        return SENSOR_TYPES[self.type]

    def to_dict(self) -> Dict[str, Any]:
        spec = self.rule_spec()
        x, y = r3(self.position[0]), r3(self.position[1])
        return {
            "id": self.id,
            "machine_id": self.machine_id,
            "type": self.type,
            "code": spec["code"],
            "unit": spec["unit"],
            "normal_min": spec["normal_min"],
            "warn_threshold": spec["warn_threshold"],
            "alarm_threshold": spec["alarm_threshold"],
            "placement": self.placement,
            "position_mm": [x, y],
            "x": x,
            "y": y,
            "radius_mm": r3(self.radius_mm),
        }


@dataclass
class Obstacle:
    id: str
    name: str
    type: str
    shape: str                         # "circle" | "rect"
    center: Optional[Tuple[float, float]] = None
    radius_mm: Optional[float] = None
    rect: Optional[Rect] = None

    def __post_init__(self) -> None:
        if self.shape == "circle":
            if self.center is None or self.radius_mm is None or self.radius_mm <= 0:
                raise ValueError(f"{self.id}: 圆形障碍缺少 center/radius")
        elif self.shape == "rect":
            if self.rect is None or self.rect[2] <= self.rect[0] or self.rect[3] <= self.rect[1]:
                raise ValueError(f"{self.id}: 矩形障碍缺少合法 rect")
        else:
            raise ValueError(f"{self.id}: 未知障碍形状 {self.shape!r}")

    @property
    def bbox(self) -> Rect:
        if self.shape == "circle":
            cx, cy = self.center  # type: ignore[misc]
            r = float(self.radius_mm)  # type: ignore[arg-type]
            return (cx - r, cy - r, cx + r, cy + r)
        return tuple(self.rect)  # type: ignore[return-value]

    def to_dict(self) -> Dict[str, Any]:
        bbox = tuple(r3(v) for v in self.bbox)
        center = rect_center(bbox)
        base: Dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "shape": self.shape,
            "bbox_mm": list(bbox),
            "center_mm": [r3(center[0]), r3(center[1])],
        }
        if self.shape == "circle":
            base["radius_mm"] = r3(self.radius_mm)  # type: ignore[arg-type]
        else:
            base["rect_mm"] = [r3(v) for v in self.rect]  # type: ignore[union-attr]
            base["width_mm"] = r3(self.rect[2] - self.rect[0])  # type: ignore[index]
            base["height_mm"] = r3(self.rect[3] - self.rect[1])  # type: ignore[index]
        return base


@dataclass
class TaskPoint:
    id: str
    kind: str
    target_id: Optional[str]
    name: str
    position: Tuple[float, float]
    radius_mm: float

    def __post_init__(self) -> None:
        if self.kind not in TASK_KINDS:
            raise ValueError(f"{self.id}: 未知任务类型 {self.kind!r}")

    def to_dict(self, aisle_ids: Optional[Iterable[str]] = None,
                nearest_machine_id: Optional[str] = None) -> Dict[str, Any]:
        x, y = r3(self.position[0]), r3(self.position[1])
        d: Dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "target_id": self.target_id,
            "position_mm": [x, y],
            "x": x,
            "y": y,
            "radius_mm": r3(self.radius_mm),
        }
        if aisle_ids is not None:
            d["aisle_ids"] = sorted(aisle_ids)
        if nearest_machine_id is not None:
            d["nearest_machine_id"] = nearest_machine_id
        return d


@dataclass
class LoadingPort:
    id: str
    name: str
    type: str                          # "inbound" | "outbound"
    rect: Rect
    task_point_id: str

    def to_dict(self) -> Dict[str, Any]:
        c = rect_center(self.rect)
        w, h = rect_wh(self.rect)
        return {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "rect_mm": [r3(v) for v in self.rect],
            "x": r3(self.rect[0]),
            "y": r3(self.rect[1]),
            "width_mm": r3(w),
            "height_mm": r3(h),
            "center_mm": [r3(c[0]), r3(c[1])],
            "task_point_id": self.task_point_id,
        }


@dataclass
class SafetyZone:
    id: str
    machine_id: str
    zone_type: str
    rect: Rect

    def to_dict(self) -> Dict[str, Any]:
        c = rect_center(self.rect)
        w, h = rect_wh(self.rect)
        return {
            "id": self.id,
            "machine_id": self.machine_id,
            "type": self.zone_type,
            "rect_mm": [r3(v) for v in self.rect],
            "center_mm": [r3(c[0]), r3(c[1])],
            "width_mm": r3(w),
            "height_mm": r3(h),
        }


@dataclass
class Aisle:
    id: str
    name: str
    type: str
    rect: Rect

    def to_dict(self) -> Dict[str, Any]:
        c = rect_center(self.rect)
        w, h = rect_wh(self.rect)
        return {
            "id": self.id,
            "name": self.name,
            "type": self.type,
            "rect_mm": [r3(v) for v in self.rect],
            "center_mm": [r3(c[0]), r3(c[1])],
            "width_mm": r3(w),
            "height_mm": r3(h),
        }


@dataclass
class FactoryLayout:
    walls: List[Wall] = field(default_factory=list)
    machines: List[Machine] = field(default_factory=list)
    sensors: List[Sensor] = field(default_factory=list)
    obstacles: List[Obstacle] = field(default_factory=list)
    task_points: List[TaskPoint] = field(default_factory=list)
    loading_ports: List[LoadingPort] = field(default_factory=list)
    safety_zones: List[SafetyZone] = field(default_factory=list)
    aisles: List[Aisle] = field(default_factory=list)

    # -- 索引辅助 ----------------------------------------------------------
    def machine_map(self) -> Dict[str, Machine]:
        return {m.id: m for m in self.machines}

    def sensor_map(self) -> Dict[str, Sensor]:
        return {s.id: s for s in self.sensors}

    def obstacle_map(self) -> Dict[str, Obstacle]:
        return {o.id: o for o in self.obstacles}

    def task_map(self) -> Dict[str, TaskPoint]:
        return {t.id: t for t in self.task_points}

    def port_map(self) -> Dict[str, LoadingPort]:
        return {p.id: p for p in self.loading_ports}

    def zone_map(self) -> Dict[str, SafetyZone]:
        return {z.id: z for z in self.safety_zones}

    def aisle_map(self) -> Dict[str, Aisle]:
        return {a.id: a for a in self.aisles}

    def counts(self) -> Dict[str, int]:
        return {
            "machines": len(self.machines),
            "sensors": len(self.sensors),
            "obstacles": len(self.obstacles),
            "task_points": len(self.task_points),
            "loading_ports": len(self.loading_ports),
            "safety_zones": len(self.safety_zones),
            "aisles": len(self.aisles),
            "walls": len(self.walls),
        }

    def machine_sensor_ids(self) -> Dict[str, List[str]]:
        out: Dict[str, List[str]] = {m.id: [] for m in self.machines}
        for s in sorted(self.sensors, key=lambda x: x.id):
            out.setdefault(s.machine_id, []).append(s.id)
        return out

    def machine_task_ids(self) -> Dict[str, List[str]]:
        out: Dict[str, List[str]] = {m.id: [] for m in self.machines}
        for t in sorted(self.task_points, key=lambda x: x.id):
            if t.kind == "machine_service" and t.target_id in out:
                out[t.target_id].append(t.id)
        return out

    # -- 引用完整性校验 ----------------------------------------------------
    def validate_invariants(self) -> None:
        """检查数量、ID 唯一性、交叉引用与基本矩形合法性；失败抛 ValueError。"""
        errors: List[str] = []
        counts = self.counts()
        for key, expected in REQUIRED_COUNTS.items():
            if counts.get(key) != expected:
                errors.append(f"{key} 数量 {counts.get(key)} != {expected}")

        def _unique(ids: List[str], label: str) -> None:
            dup = sorted({i for i in ids if ids.count(i) > 1})
            if dup:
                errors.append(f"{label} ID 重复: {dup}")

        _unique([w.id for w in self.walls], "wall")
        _unique([m.id for m in self.machines], "machine")
        _unique([s.id for s in self.sensors], "sensor")
        _unique([o.id for o in self.obstacles], "obstacle")
        _unique([t.id for t in self.task_points], "task_point")
        _unique([p.id for p in self.loading_ports], "loading_port")
        _unique([z.id for z in self.safety_zones], "safety_zone")
        _unique([a.id for a in self.aisles], "aisle")

        machines = self.machine_map()
        tasks = self.task_map()
        ports = self.port_map()
        sensors = self.sensor_map()

        if set(machines) != set(MACHINE_PROFILES):
            errors.append(f"机台 ID 集合与规则不一致: {sorted(machines)}")
        for m in self.machines:
            if m.rect[2] <= m.rect[0] or m.rect[3] <= m.rect[1]:
                errors.append(f"{m.id} 矩形非法: {m.rect}")
            prof = MACHINE_PROFILES.get(m.id)
            if prof and (m.type != prof["type"] or abs(m.load_limit_kg - prof["load_limit_kg"]) > 1e-9):
                errors.append(f"{m.id} 类型/载荷与规则不一致")

        per_machine_sensor = {mid: 0 for mid in machines}
        for s in self.sensors:
            if s.machine_id not in machines:
                errors.append(f"{s.id} 指向未知机台 {s.machine_id}")
            else:
                per_machine_sensor[s.machine_id] += 1
        for mid, n in per_machine_sensor.items():
            if n != 3:
                errors.append(f"{mid} 传感器数量 {n} != 3")

        port_tasks = {p.task_point_id: p for p in self.loading_ports}
        for p in self.loading_ports:
            if p.task_point_id not in tasks:
                errors.append(f"{p.id} 指向未知任务点 {p.task_point_id}")
            if p.type not in ("inbound", "outbound"):
                errors.append(f"{p.id} 装载口类型非法: {p.type}")

        service_count = {mid: 0 for mid in machines}
        for t in self.task_points:
            if t.kind == "machine_service":
                if t.target_id not in machines:
                    errors.append(f"{t.id} 机台服务任务指向未知机台 {t.target_id}")
                else:
                    service_count[t.target_id] += 1
            elif t.kind in ("loading_in", "loading_out"):
                if t.target_id not in ports:
                    errors.append(f"{t.id} 装卸任务指向未知装载口 {t.target_id}")
                else:
                    port = ports[t.target_id]
                    if port.task_point_id != t.id:
                        errors.append(f"{t.id} 与 {port.id}.task_point_id 不互指")
                    expected_kind = "loading_in" if port.type == "inbound" else "loading_out"
                    if t.kind != expected_kind:
                        errors.append(f"{t.id} 类型 {t.kind} 与装载口 {port.id} 不匹配")
            elif t.target_id is not None:
                errors.append(f"{t.id} 非机台/装卸任务不应有 target_id={t.target_id!r}")
            if t.radius_mm <= 0:
                errors.append(f"{t.id} 半径非法")
        for mid, n in service_count.items():
            if n != 1:
                errors.append(f"{mid} 机台服务任务数量 {n} != 1")

        zone_count = {mid: 0 for mid in machines}
        for z in self.safety_zones:
            if z.machine_id not in machines:
                errors.append(f"{z.id} 指向未知机台 {z.machine_id}")
            else:
                zone_count[z.machine_id] += 1
        for mid, n in zone_count.items():
            if n != 1:
                errors.append(f"{mid} 安全区数量 {n} != 1")

        for a in self.aisles:
            if a.rect[2] <= a.rect[0] or a.rect[3] <= a.rect[1]:
                errors.append(f"{a.id} 矩形非法")

        if errors:
            raise ValueError("FactoryLayout 不变量校验失败: " + "；".join(errors))


def validate_rect(rect: Sequence[float]) -> bool:
    return len(rect) == 4 and rect[2] > rect[0] and rect[3] > rect[1]


def validate_interior(rect: Sequence[float], bounds: Sequence[float] = INTERIOR_BOUNDS_MM,
                      tol: float = 1e-6) -> bool:
    return rect_inside(rect, bounds, tol)
