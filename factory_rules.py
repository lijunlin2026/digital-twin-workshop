#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""角色 A · 工厂规则与阈值/载荷/安全约束（唯一规则来源）。

本模块不依赖 DXF，可被布局设计、数据提取、路径重规划、GUI 与验证脚本直接引用。
所有长度单位均为 mm，时间单位 s，载荷 kg，阈值单位见 SENSOR_TYPES。
"""
from __future__ import annotations

import copy
import math
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# 图纸 / 项目常量
# ---------------------------------------------------------------------------
SCHEMA_VERSION = "1.0"
ROLE = "A"
APP_ID = "FACTORY_A"
PROJECT_NAME = "Digital Twin Factory A"
PROJECT_NAME_ZH = "数字孪生工厂"
DRAWING_TITLE_ZH = "数字孪生工厂布局图"
DRAWING_NO = "A-LAYOUT-01"
DRAWING_REV = "1.0"
DRAWING_DATE = "2026-12-27"
DRAWING_STANDARD = "GB/T 14689-2008 / GB/T 10609.1-2008 / GB/T 14691-1993"
DRAWING_SCALE = 1.0 / 50.0           # 图纸比例 1:50（1 paper mm = 50 model mm）
DRAWING_SCALE_TEXT = "1:50"
SCALE_DENOMINATOR = 50.0

# 工厂外廓（模型空间 mm，原点在左下角，x 向右、y 向上）
FACTORY_WIDTH_MM = 7000.0
FACTORY_HEIGHT_MM = 6000.0
WALL_THICKNESS_MM = 150.0
INTERIOR_BOUNDS_MM = (
    WALL_THICKNESS_MM,
    WALL_THICKNESS_MM,
    FACTORY_WIDTH_MM - WALL_THICKNESS_MM,
    FACTORY_HEIGHT_MM - WALL_THICKNESS_MM,
)
# 左右墙装载口（同时也是西/东通道的 y 范围）
LOADING_OPENING_Y_MM = (2500.0, 3500.0)

# ---------------------------------------------------------------------------
# A4 图框 / 标题栏（GB/T 14689-2008、GB/T 10609.1-2008）
# ---------------------------------------------------------------------------
PAPER_WIDTH_MM = 297.0
PAPER_HEIGHT_MM = 210.0
FRAME_MARGINS_MM = {
    "left": 25.0,     # 装订边 a
    "right": 5.0,     # 其余边 c
    "top": 5.0,
    "bottom": 5.0,
}
INNER_FRAME_PAPER_MM = (25.0, 5.0, 292.0, 205.0)        # x0, y0, x1, y1
TITLE_BLOCK_PAPER_MM = (112.0, 5.0, 292.0, 61.0)        # 180 mm x 56 mm，右下角
TITLE_BLOCK_SIZE_MM = (180.0, 56.0)
# 工厂外廓在图纸上的左下角位置（比例 1:50 时 7000x6000 -> 140x120 mm）
LAYOUT_PAPER_ORIGIN_MM = (42.0, 70.0)
# 右侧明细栏（纸面 mm）
PANEL_PAPER_BOUNDS_MM = (187.0, 66.6, 287.0, 198.0)

# GB/T 14691 推荐字高系列（纸面 mm，本图实际使用 1.8 / 2.5 / 5.0）
TEXT_HEIGHT_SERIES_MM = (1.8, 2.5, 3.5, 5.0, 7.0, 10.0, 14.0, 20.0)
TEXT_STYLE_NAME = "Standard"
TEXT_FONT_FILE = "simfang.ttf"       # 仿宋（长仿宋体）
TEXT_WIDTH_FACTOR = 1.0
TEXT_MIN_HEIGHT_MM = 1.8

# 图层规范：name -> {aci, rgb, lineweight(1/100 mm), linetype, description}
LAYER_SPECS: Dict[str, Dict[str, Any]] = {
    "A-WALL":  {"aci": 7,  "rgb": (52, 58, 64),    "lineweight": 50, "linetype": "CONTINUOUS", "description": "厂房外墙与装载口洞口"},
    "A-EQPM":  {"aci": 5,  "rgb": (38, 112, 168),  "lineweight": 35, "linetype": "CONTINUOUS", "description": "机器设备外轮廓（7 台）"},
    "A-OBST":  {"aci": 1,  "rgb": (190, 60, 50),   "lineweight": 35, "linetype": "CONTINUOUS", "description": "静态障碍物（7 个）"},
    "A-SENS":  {"aci": 3,  "rgb": (30, 150, 90),   "lineweight": 25, "linetype": "CONTINUOUS", "description": "传感器点位（21 个）"},
    "A-TASK":  {"aci": 6,  "rgb": (160, 70, 160),  "lineweight": 30, "linetype": "CONTINUOUS", "description": "任务点（13 个）"},
    "A-LOAD":  {"aci": 30, "rgb": (220, 120, 20),  "lineweight": 35, "linetype": "DASHED",     "description": "装载口区域（2 个）"},
    "A-SAFE":  {"aci": 2,  "rgb": (176, 128, 0),   "lineweight": 25, "linetype": "DASHED",     "description": "机器安全区（7 个）"},
    "A-AISLE": {"aci": 4,  "rgb": (0, 140, 160),   "lineweight": 25, "linetype": "CENTER",     "description": "主通道与装卸通道（3 个）"},
    "A-TEXT":  {"aci": 7,  "rgb": (35, 35, 35),    "lineweight": 18, "linetype": "CONTINUOUS", "description": "设备/传感器/任务标签与明细栏文字"},
    "A-DIM":   {"aci": 8,  "rgb": (90, 90, 90),    "lineweight": 18, "linetype": "CONTINUOUS", "description": "总尺寸标注（7000 / 6000）"},
    "A-FRAME": {"aci": 7,  "rgb": (0, 0, 0),       "lineweight": 50, "linetype": "CONTINUOUS", "description": "A4 图纸边界与图框"},
    "A-TITLE": {"aci": 7,  "rgb": (15, 15, 15),    "lineweight": 25, "linetype": "CONTINUOUS", "description": "标题栏线框与文字"},
    "A-TABLE": {"aci": 7,  "rgb": (15, 15, 15),    "lineweight": 25, "linetype": "CONTINUOUS", "description": "右侧明细栏表格线框"},
}
PRIMARY_LAYERS = (
    "A-WALL", "A-EQPM", "A-OBST", "A-SENS", "A-TASK",
    "A-LOAD", "A-SAFE", "A-AISLE",
)
# 图层 -> (实体类别, 期望数量)
LAYER_ENTITY_SPECS = {
    "A-WALL":  ("WALL", 6),
    "A-EQPM":  ("MACHINE", 7),
    "A-OBST":  ("OBSTACLE", 7),
    "A-SENS":  ("SENSOR", 21),
    "A-TASK":  ("TASK", 13),
    "A-LOAD":  ("LOADING_PORT", 2),
    "A-SAFE":  ("SAFETY_ZONE", 7),
    "A-AISLE": ("AISLE", 3),
}
REQUIRED_COUNTS = {
    "machines": 7,
    "sensors": 21,
    "obstacles": 7,
    "task_points": 13,
    "loading_ports": 2,
    "safety_zones": 7,
    "aisles": 3,
    "walls": 6,
}

# ---------------------------------------------------------------------------
# 机器规则 / 额定载荷（kg）
# ---------------------------------------------------------------------------
MACHINE_TYPES: Dict[str, Dict[str, Any]] = {
    "cnc":      {"name": "CNC Machining Center", "load_limit_kg": 500.0},
    "welding":  {"name": "Welding Station",      "load_limit_kg": 300.0},
    "assembly": {"name": "Assembly Station",     "load_limit_kg": 400.0},
    "packaging": {"name": "Packaging Station",   "load_limit_kg": 250.0},
}
MACHINE_PROFILES: Dict[str, Dict[str, Any]] = {
    "CNC_01":  {"name": "CNC Machining Center 01", "type": "cnc",      "load_limit_kg": 500.0},
    "CNC_02":  {"name": "CNC Machining Center 02", "type": "cnc",      "load_limit_kg": 500.0},
    "CNC_03":  {"name": "CNC Machining Center 03", "type": "cnc",      "load_limit_kg": 500.0},
    "CNC_04":  {"name": "CNC Machining Center 04", "type": "cnc",      "load_limit_kg": 500.0},
    "WELD_01": {"name": "Welding Station 01",      "type": "welding",  "load_limit_kg": 300.0},
    "ASM_01":  {"name": "Assembly Station 01",     "type": "assembly", "load_limit_kg": 400.0},
    "PACK_01": {"name": "Packaging Station 01",    "type": "packaging", "load_limit_kg": 250.0},
}
MACHINE_ORDER = tuple(MACHINE_PROFILES.keys())
OBSTACLE_TYPES = ("pillar", "pallet", "cabinet", "waste", "forklift")
TASK_KINDS = (
    "machine_service", "loading_in", "loading_out",
    "charging", "parking", "buffer", "inspection",
)

# ---------------------------------------------------------------------------
# 传感器类型 / 告警阈值（warn <= value < alarm => warning；value >= alarm => alarm）
# ---------------------------------------------------------------------------
SENSOR_TYPES: Dict[str, Dict[str, Any]] = {
    "temperature": {"code": "T", "unit": "degC",   "normal_min": 5.0,  "warn_threshold": 65.0, "alarm_threshold": 80.0},
    "vibration":   {"code": "V", "unit": "mm/s",   "normal_min": 0.0,  "warn_threshold": 4.5,  "alarm_threshold": 7.1},
    "current":     {"code": "I", "unit": "A",      "normal_min": 0.0,  "warn_threshold": 18.0, "alarm_threshold": 24.0},
    "smoke":       {"code": "S", "unit": "%obs/m", "normal_min": 0.0,  "warn_threshold": 0.2,  "alarm_threshold": 0.5},
    "pressure":    {"code": "P", "unit": "MPa",    "normal_min": 0.0,  "warn_threshold": 0.75, "alarm_threshold": 0.90},
}

# ---------------------------------------------------------------------------
# AGV / 通道 / 安全规则
# ---------------------------------------------------------------------------
MAX_AGV_PAYLOAD_KG = 250.0
MAX_SPEED_LOADED_MPS = 0.6
MAX_SPEED_EMPTY_MPS = 0.8
MIN_AISLE_WIDTH_MM = 1000.0
MIN_TASK_SAFETY_ZONE_CLEARANCE_MM = 200.0     # 任务点中心到最近安全区边界
MIN_TASK_OBSTACLE_CLEARANCE_MM = 400.0        # 任务点中心到最近障碍物边界
AGV_FOOTPRINT_MM = (800.0, 600.0)
SENSOR_MOUNT_OFFSET_MM = 100.0
SENSOR_RADIUS_MM = 55.0
TASK_RADIUS_MM = 90.0
BLOCKED_ZONE_ENTRY_MACHINE_STATES = ("RUN", "AUTO", "FAULT", "UNKNOWN")


if MAX_AGV_PAYLOAD_KG > min(p["load_limit_kg"] for p in MACHINE_PROFILES.values()):
    raise RuntimeError("AGV 额定载荷不应大于最小机台额定载荷，请检查工厂规则")


def rules_payload() -> Dict[str, Any]:
    """返回写入 factory_data.json 的规则快照（深拷贝，防止调用方修改常量）。"""
    return {
        "thresholds": copy.deepcopy(SENSOR_TYPES),
        "machine_load_limits_kg": {k: v["load_limit_kg"] for k, v in MACHINE_PROFILES.items()},
        "agv": {
            "max_payload_kg": MAX_AGV_PAYLOAD_KG,
            "max_speed_loaded_mps": MAX_SPEED_LOADED_MPS,
            "max_speed_empty_mps": MAX_SPEED_EMPTY_MPS,
            "footprint_mm": list(AGV_FOOTPRINT_MM),
        },
        "safety": {
            "min_aisle_width_mm": MIN_AISLE_WIDTH_MM,
            "min_task_safety_zone_clearance_mm": MIN_TASK_SAFETY_ZONE_CLEARANCE_MM,
            "min_task_obstacle_clearance_mm": MIN_TASK_OBSTACLE_CLEARANCE_MM,
            "blocked_zone_entry_machine_states": list(BLOCKED_ZONE_ENTRY_MACHINE_STATES),
            "zone_entry_requires_interlock_for_blocked_states": True,
            "sensor_alarm_requires_stop": True,
            "sensor_warning_requires_attention": True,
            "replan_route_on_alarm_or_fault": True,
        },
    }


def sensor_type_spec(sensor_type: str) -> Dict[str, Any]:
    """返回传感器类型规则；未知类型抛出 KeyError。"""
    if sensor_type not in SENSOR_TYPES:
        raise KeyError(f"未知传感器类型: {sensor_type}")
    return SENSOR_TYPES[sensor_type]


def evaluate_sensor_value(sensor_type: str, value: float) -> Dict[str, Any]:
    """按阈值评估单个传感器读数。

    返回 status ∈ {normal, warning, alarm, low, invalid}、code 以及规则快照。
    规则：value >= alarm -> alarm；value >= warn -> warning；value < normal_min -> low。
    """
    spec = sensor_type_spec(sensor_type)
    result = {
        "sensor_type": sensor_type,
        "code": spec["code"],
        "unit": spec["unit"],
        "normal_min": spec["normal_min"],
        "warn_threshold": spec["warn_threshold"],
        "alarm_threshold": spec["alarm_threshold"],
    }
    try:
        v = float(value)
    except (TypeError, ValueError):
        return {**result, "value": value, "status": "invalid", "reason": "non_numeric"}
    if not math.isfinite(v):
        return {**result, "value": value, "status": "invalid", "reason": "non_finite"}
    if v >= spec["alarm_threshold"]:
        status = "alarm"
    elif v >= spec["warn_threshold"]:
        status = "warning"
    elif v < spec["normal_min"]:
        status = "low"
    else:
        status = "normal"
    return {**result, "value": v, "status": status}


def evaluate_machine_load(machine_id: str, load_kg: float) -> Dict[str, Any]:
    """检查机台载荷是否超过额定值。"""
    if machine_id not in MACHINE_PROFILES:
        raise KeyError(f"未知机台: {machine_id}")
    limit = float(MACHINE_PROFILES[machine_id]["load_limit_kg"])
    try:
        load = float(load_kg)
    except (TypeError, ValueError):
        return {"machine_id": machine_id, "load_kg": load_kg, "limit_kg": limit,
                "ok": False, "utilization": None, "reason": "non_numeric"}
    if not math.isfinite(load) or load < 0:
        return {"machine_id": machine_id, "load_kg": load, "limit_kg": limit,
                "ok": False, "utilization": None, "reason": "invalid_load"}
    return {
        "machine_id": machine_id,
        "load_kg": load,
        "limit_kg": limit,
        "ok": load <= limit,
        "utilization": round(load / limit, 4),
        "reason": "ok" if load <= limit else "overload",
    }


def evaluate_agv_payload(payload_kg: float) -> Dict[str, Any]:
    """检查 AGV 载荷是否超过额定值。"""
    try:
        payload = float(payload_kg)
    except (TypeError, ValueError):
        return {"payload_kg": payload_kg, "limit_kg": MAX_AGV_PAYLOAD_KG,
                "ok": False, "reason": "non_numeric"}
    if not math.isfinite(payload) or payload < 0:
        return {"payload_kg": payload, "limit_kg": MAX_AGV_PAYLOAD_KG,
                "ok": False, "reason": "invalid_payload"}
    return {
        "payload_kg": payload,
        "limit_kg": MAX_AGV_PAYLOAD_KG,
        "ok": payload <= MAX_AGV_PAYLOAD_KG,
        "utilization": round(payload / MAX_AGV_PAYLOAD_KG, 4),
        "reason": "ok" if payload <= MAX_AGV_PAYLOAD_KG else "overload",
    }


def can_enter_safety_zone(machine_state: str, maintenance_interlock: bool = False) -> bool:
    """安全区进入规则：机台 RUN/AUTO/FAULT/UNKNOWN 时禁止进入，除非维护联锁已激活。"""
    state = str(machine_state or "UNKNOWN").strip().upper()
    if maintenance_interlock:
        return True
    return state not in BLOCKED_ZONE_ENTRY_MACHINE_STATES


def _self_check() -> None:
    """模块级轻量自检：保证规则表自身一致。"""
    for mid, prof in MACHINE_PROFILES.items():
        mtype = MACHINE_TYPES.get(prof["type"])
        assert mtype is not None, mid
        assert float(prof["load_limit_kg"]) > 0
    for stype, spec in SENSOR_TYPES.items():
        assert 0 <= spec["normal_min"] < spec["warn_threshold"] < spec["alarm_threshold"], stype
    assert REQUIRED_COUNTS["sensors"] == 3 * REQUIRED_COUNTS["machines"]
    assert len(MACHINE_PROFILES) == REQUIRED_COUNTS["machines"]
    assert len(LAYER_SPECS) == 13
    assert set(LAYER_ENTITY_SPECS) == set(PRIMARY_LAYERS)
    assert sum(v[1] for v in LAYER_ENTITY_SPECS.values()) == 66


_self_check()


# ---------------------------------------------------------------------------
# 任务优先级 / 告警阈值 / 数据校验与布局合法性（供 A/B/C/D 共用）
# ---------------------------------------------------------------------------
# 任务优先级（1 最高）：机台服务 > 装卸 > 质检 > 充电/缓存 > 停车
TASK_PRIORITIES: Dict[str, int] = {
    "machine_service": 1,
    "loading_in": 2,
    "loading_out": 2,
    "inspection": 3,
    "charging": 4,
    "buffer": 4,
    "parking": 5,
}
DEFAULT_TASK_PRIORITY = 5

# 热区隔离：焊接机台的安全区同时视为热区隔离带（任务点需保持 >= 200 mm 净距）
HEAT_ZONE_MACHINE_TYPES: Tuple[str, ...] = ("welding",)
# 传感器-机台空间关联的默认判定半径（传感器中心到所属机台外廓）
SENSOR_ASSOCIATION_RANGE_MM = 300.0
# 障碍物安全裕度（写入 factory_data.json 的 safety_margin 字段）
OBSTACLE_SAFETY_MARGIN_MM = 100.0
# 允许的机台旋转角（度）
ALLOWED_ROTATIONS = (0, 90, 180, 270)


def task_priority(kind: str) -> int:
    """返回任务类型对应的优先级（未知类型使用默认值）。"""
    return int(TASK_PRIORITIES.get(str(kind), DEFAULT_TASK_PRIORITY))


def alarm_thresholds() -> Dict[str, Dict[str, Any]]:
    """告警阈值表接口（成员 C 使用）：返回 SENSOR_TYPES 的深拷贝。"""
    return copy.deepcopy(SENSOR_TYPES)


def sensor_threshold_fields(sensor_type: str) -> Dict[str, Any]:
    """返回单个传感器类型的阈值字段（code/unit/normal_min/warn/alarm）。"""
    return copy.deepcopy(sensor_type_spec(sensor_type))


def is_heat_zone_machine(machine_type: str) -> bool:
    """该机台类型是否要求热区隔离带。"""
    return str(machine_type) in HEAT_ZONE_MACHINE_TYPES


# -- 记录读取 / 几何辅助（同时支持 dict 与 domain_model 数据类） ------------
def _rec_get(rec: Any, key: str, default: Any = None) -> Any:
    if isinstance(rec, Mapping):
        return rec.get(key, default)
    return getattr(rec, key, default)


def _as_float(value: Any) -> Optional[float]:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _rect_valid(rect: Any) -> bool:
    if rect is None or len(rect) != 4:
        return False
    vals = [_as_float(v) for v in rect]
    return all(v is not None for v in vals) and vals[2] > vals[0] and vals[3] > vals[1]


def _inside_interior(rect: Sequence[float], tol: float = 1e-6) -> bool:
    b = INTERIOR_BOUNDS_MM
    return (rect[0] >= b[0] - tol and rect[1] >= b[1] - tol and
            rect[2] <= b[2] + tol and rect[3] <= b[3] + tol)


def _point_inside(rect: Sequence[float], x: float, y: float, tol: float = 1e-6) -> bool:
    return rect[0] - tol <= x <= rect[2] + tol and rect[1] - tol <= y <= rect[3] + tol


def _rects_overlap(a: Sequence[float], b: Sequence[float], tol: float = 1e-6) -> bool:
    return (min(a[2], b[2]) - max(a[0], b[0]) > tol and
            min(a[3], b[3]) - max(a[1], b[1]) > tol)


def _point_rect_distance(x: float, y: float, rect: Sequence[float]) -> float:
    dx = max(rect[0] - x, 0.0, x - rect[2])
    dy = max(rect[1] - y, 0.0, y - rect[3])
    return math.hypot(dx, dy)


def _circle_rect_overlap(center: Sequence[float], radius: float, rect: Sequence[float]) -> bool:
    return _point_rect_distance(float(center[0]), float(center[1]), rect) < radius - 1e-6


def _rect_of(rec: Any) -> Optional[Tuple[float, float, float, float]]:
    """从 dict/数据类解析矩形：rect/rect_mm/bbox/bbox_mm；圆障碍由 center+radius 推导。"""
    for key in ("rect", "rect_mm", "bbox", "bbox_mm"):
        val = _rec_get(rec, key)
        if val is not None and len(val) == 4:
            r = tuple(float(v) for v in val)
            return r if _rect_valid(r) else None
    shape = _rec_get(rec, "shape")
    if shape == "circle" or _rec_get(rec, "radius_mm") is not None or _rec_get(rec, "radius") is not None:
        center = _rec_get(rec, "center") or _rec_get(rec, "center_mm")
        radius = _as_float(_rec_get(rec, "radius") if _rec_get(rec, "radius") is not None
                           else _rec_get(rec, "radius_mm"))
        if center is not None and radius is not None and radius > 0:
            cx, cy = float(center[0]), float(center[1])
            return (cx - radius, cy - radius, cx + radius, cy + radius)
    return None


def _point_of(rec: Any) -> Optional[Tuple[float, float]]:
    pos = _rec_get(rec, "position") or _rec_get(rec, "position_mm")
    if pos is not None and len(pos) >= 2:
        x, y = _as_float(pos[0]), _as_float(pos[1])
        if x is not None and y is not None:
            return (x, y)
    x, y = _as_float(_rec_get(rec, "x")), _as_float(_rec_get(rec, "y"))
    if x is not None and y is not None:
        return (x, y)
    return None


def _obstacle_parts(rec: Any) -> Tuple[str, Optional[Tuple[float, float, float, float]],
                                     Optional[Tuple[float, float]], Optional[float]]:
    shape = str(_rec_get(rec, "shape") or ("rect" if _rec_get(rec, "rect") is not None else "circle"))
    center = _rec_get(rec, "center") or _rec_get(rec, "center_mm")
    radius = _as_float(_rec_get(rec, "radius") if _rec_get(rec, "radius") is not None
                       else _rec_get(rec, "radius_mm"))
    rect = _rect_of(rec)
    if shape == "circle" and center is not None and radius is not None:
        return shape, rect, (float(center[0]), float(center[1])), radius
    return shape, rect, None, None


def _obstacle_clearance(x: float, y: float, rec: Any) -> float:
    shape, rect, center, radius = _obstacle_parts(rec)
    if shape == "circle" and center is not None and radius is not None:
        return max(0.0, math.hypot(x - center[0], y - center[1]) - radius)
    if rect is None:
        return float("inf")
    return _point_rect_distance(x, y, rect)


# -- 单条记录校验规则 -------------------------------------------------------
def validate_machine_record(record: Any) -> List[str]:
    """校验单台机器：ID/类型/载荷/矩形/旋转/边界。返回错误列表。"""
    errs: List[str] = []
    mid = _rec_get(record, "id")
    if not mid:
        errs.append("machine 缺少 id")
        return errs
    prof = MACHINE_PROFILES.get(str(mid))
    if prof is None:
        errs.append(f"{mid}: 不在 MACHINE_PROFILES 中")
    else:
        mtype = _rec_get(record, "type") or _rec_get(record, "machine_type")
        if mtype is not None and mtype != prof["type"]:
            errs.append(f"{mid}: 类型 {mtype!r} != 规则 {prof['type']!r}")
        load = _as_float(_rec_get(record, "load_limit_kg"))
        if load is not None and abs(load - float(prof["load_limit_kg"])) > 1e-9:
            errs.append(f"{mid}: 额定载荷 {load} != 规则 {prof['load_limit_kg']}")
    rect = _rect_of(record)
    if rect is None:
        errs.append(f"{mid}: 缺少合法矩形")
    else:
        if not _inside_interior(rect):
            errs.append(f"{mid}: 矩形超出厂房内边界 {INTERIOR_BOUNDS_MM}: {rect}")
    rot = _rec_get(record, "rotation", 0)
    rot_f = _as_float(rot)
    if rot_f is None or int(round(rot_f)) % 90 != 0:
        errs.append(f"{mid}: 旋转角 {rot!r} 非法（需为 90 的倍数）")
    return errs


def validate_sensor_record(record: Any, machines: Optional[Mapping[str, Any]] = None) -> List[str]:
    """校验传感器记录；给出 machines(id->记录) 时同时校验告警阈值与空间关联。"""
    errs: List[str] = []
    sid = _rec_get(record, "id")
    if not sid:
        errs.append("sensor 缺少 id")
        return errs
    stype = _rec_get(record, "type") or _rec_get(record, "sensor_type")
    spec = SENSOR_TYPES.get(str(stype))
    if spec is None:
        errs.append(f"{sid}: 未知传感器类型 {stype!r}")
    else:
        if abs(float(spec["warn_threshold"]) - float(spec["alarm_threshold"])) <= 1e-9:
            errs.append(f"{sid}: warn_threshold 必须小于 alarm_threshold")
        for key, rule_key in (("warn_threshold", "warn_threshold"), ("alarm_threshold", "alarm_threshold"),
                              ("normal_min", "normal_min")):
            if (key in record) if isinstance(record, Mapping) else hasattr(record, key):
                val = _as_float(_rec_get(record, key))
                if val is None:
                    errs.append(f"{sid}: {key} 非数值")
                elif abs(val - float(spec[rule_key])) > 1e-6:
                    errs.append(f"{sid}: {key}={val} 与规则 {spec[rule_key]} 不一致")
        present = (lambda k: k in record) if isinstance(record, Mapping) else (lambda k: hasattr(record, k))
        if present("warn"):
            warn = _as_float(_rec_get(record, "warn"))
            if warn is None or abs(warn - float(spec["warn_threshold"])) > 1e-6:
                errs.append(f"{sid}: warn={warn} 与规则不一致")
        if present("alarm"):
            alarm = _as_float(_rec_get(record, "alarm"))
            if alarm is None or abs(alarm - float(spec["alarm_threshold"])) > 1e-6:
                errs.append(f"{sid}: alarm={alarm} 与规则不一致")
    mid = _rec_get(record, "machine_id")
    p = _point_of(record)
    if p is None:
        errs.append(f"{sid}: 缺少坐标")
    elif not _point_inside(INTERIOR_BOUNDS_MM, p[0], p[1]):
        errs.append(f"{sid}: 坐标 {p} 超出厂房内边界")
    if machines is not None:
        if mid not in machines:
            errs.append(f"{sid}: 关联未知机台 {mid!r}")
        elif p is not None:
            dists: Dict[str, float] = {}
            for other_id, other in machines.items():
                rect = _rect_of(other)
                if rect is not None:
                    dists[other_id] = _point_rect_distance(p[0], p[1], rect)
            if dists:
                nearest = min(sorted(dists), key=lambda k: (round(dists[k], 9), k))
                if nearest != mid:
                    errs.append(f"{sid}: 最近机台是 {nearest}（{dists[nearest]:.1f} mm），声明机台为 {mid}")
                if dists[mid] > SENSOR_ASSOCIATION_RANGE_MM + 1e-6:
                    errs.append(f"{sid}: 到 {mid} 距离 {dists[mid]:.1f} mm 超过关联半径 "
                                f"{SENSOR_ASSOCIATION_RANGE_MM} mm")
    r = _as_float(_rec_get(record, "radius") if _rec_get(record, "radius") is not None
                  else _rec_get(record, "radius_mm"))
    if r is not None and r <= 0:
        errs.append(f"{sid}: 半径必须为正")
    return errs


def validate_obstacle_record(record: Any) -> List[str]:
    """校验障碍物：ID/类型/形状/几何/安全裕度/边界。"""
    errs: List[str] = []
    oid = _rec_get(record, "id")
    if not oid:
        errs.append("obstacle 缺少 id")
        return errs
    otype = _rec_get(record, "type") or _rec_get(record, "obstacle_type")
    if otype not in OBSTACLE_TYPES:
        errs.append(f"{oid}: 未知障碍类型 {otype!r}")
    shape = _rec_get(record, "shape")
    if shape not in ("circle", "rect"):
        errs.append(f"{oid}: 未知形状 {shape!r}")
    rect = _rect_of(record)
    if rect is None:
        errs.append(f"{oid}: 缺少合法几何/包围盒")
    elif not _inside_interior(rect):
        errs.append(f"{oid}: 几何超出厂房内边界: {rect}")
    if shape == "circle":
        _, _, center, radius = _obstacle_parts(record)
        if center is None or radius is None or radius <= 0:
            errs.append(f"{oid}: 圆形障碍缺少合法 center/radius")
    margin = _as_float(_rec_get(record, "safety_margin_mm", _rec_get(record, "safety_margin")))
    if margin is not None and margin < 0:
        errs.append(f"{oid}: safety_margin 不能为负")
    return errs


def validate_task_record(record: Any, *, machine_ids: Optional[Iterable[str]] = None,
                         obstacles: Optional[Iterable[Any]] = None,
                         zone_rects: Optional[Iterable[Sequence[float]]] = None) -> List[str]:
    """校验任务点：ID/类型/目标/优先级/边界/安全区与障碍净距。"""
    errs: List[str] = []
    tid = _rec_get(record, "id")
    if not tid:
        errs.append("task 缺少 id")
        return errs
    kind = _rec_get(record, "kind") or _rec_get(record, "type") or _rec_get(record, "task_type")
    if kind not in TASK_KINDS:
        errs.append(f"{tid}: 未知任务类型 {kind!r}")
    target = _rec_get(record, "target_id")
    if target == "":
        target = None
    if kind == "machine_service":
        if machine_ids is not None and target not in set(machine_ids):
            errs.append(f"{tid}: machine_service 目标未知 {target!r}")
    elif kind in ("loading_in", "loading_out"):
        if not target:
            errs.append(f"{tid}: 装卸任务必须指定 target_id")
    elif target is not None:
        errs.append(f"{tid}: 非机台/装卸任务不应有 target_id={target!r}")
    prio = _rec_get(record, "priority")
    if prio is not None and (not isinstance(prio, int) or isinstance(prio, bool) or not 1 <= prio <= 9):
        errs.append(f"{tid}: priority={prio!r} 非法（需为 1..9 整数）")
    p = _point_of(record)
    if p is None:
        errs.append(f"{tid}: 缺少坐标")
        return errs
    if not _point_inside(INTERIOR_BOUNDS_MM, p[0], p[1]):
        errs.append(f"{tid}: 坐标 {p} 超出厂房内边界")
    r = _as_float(_rec_get(record, "radius") if _rec_get(record, "radius") is not None
                  else _rec_get(record, "radius_mm"))
    if r is not None and r <= 0:
        errs.append(f"{tid}: 半径必须为正")
    if zone_rects is not None:
        min_d = min((_point_rect_distance(p[0], p[1], z) for z in zone_rects if _rect_valid(z)),
                    default=float("inf"))
        if min_d < MIN_TASK_SAFETY_ZONE_CLEARANCE_MM - 1e-6:
            errs.append(f"{tid}: 到安全区/热区隔离带净距 {min_d:.1f} mm < "
                        f"{MIN_TASK_SAFETY_ZONE_CLEARANCE_MM} mm")
    if obstacles is not None:
        min_o = min((_obstacle_clearance(p[0], p[1], o) for o in obstacles), default=float("inf"))
        if min_o < MIN_TASK_OBSTACLE_CLEARANCE_MM - 1e-6:
            errs.append(f"{tid}: 到障碍物净距 {min_o:.1f} mm < {MIN_TASK_OBSTACLE_CLEARANCE_MM} mm")
    return errs


def validate_zone_record(record: Any) -> List[str]:
    """校验单个安全区/热区隔离带矩形。"""
    errs: List[str] = []
    zid = _rec_get(record, "id")
    rect = _rect_of(record)
    if not zid:
        errs.append("zone 缺少 id")
    if rect is None:
        errs.append(f"{zid}: 缺少合法矩形")
    elif not _inside_interior(rect):
        errs.append(f"{zid}: 矩形超出厂房内边界")
    return errs


def validate_channel_record(record: Any) -> List[str]:
    """校验单条通道：矩形合法、位于内边界、通行净宽 >= MIN_AISLE_WIDTH_MM。

    通行净宽定义：优先读取记录中的 ``passage_width_mm``/``passage_width``；
    否则按布局约定取 y 向尺寸（本项目三条通道均沿 x 方向通行）。
    """
    errs: List[str] = []
    cid = _rec_get(record, "id")
    rect = _rect_of(record)
    if not cid:
        errs.append("channel 缺少 id")
    if rect is None:
        errs.append(f"{cid}: 缺少合法矩形")
        return errs
    if not _inside_interior(rect):
        errs.append(f"{cid}: 通道超出厂房内边界")
    width = _as_float(_rec_get(record, "passage_width_mm", _rec_get(record, "passage_width")))
    if width is None:
        width = rect[3] - rect[1]
    if width < MIN_AISLE_WIDTH_MM - 1e-6:
        errs.append(f"{cid}: 通道净宽 {width:.1f} mm < {MIN_AISLE_WIDTH_MM} mm")
    return errs


# ---------------------------------------------------------------------------
# 布局字典/数据类归一化与合法性校验
# ---------------------------------------------------------------------------
def _normalize_layout(source: Any) -> Dict[str, List[Dict[str, Any]]]:
    """把 FactoryLayout / layout_generator 字典 / factory_data 字典归一化为纯字典列表。"""
    def _first(rec: Any, *keys: str) -> Any:
        for k in keys:
            v = _rec_get(rec, k)
            if v is not None:
                return v
        return None

    if isinstance(source, Mapping):
        machines_src = source.get("machines") or []
        sensors_src = source.get("sensors") or []
        obstacles_src = source.get("obstacles") or []
        tasks_src = source.get("task_points") or source.get("tasks") or []
        zones_src = source.get("safety_zones") or source.get("zones") or []
        ports_src = source.get("loading_ports") or []
        aisles_src = source.get("aisles") or source.get("channels") or []
        walls_src = source.get("walls") or []
    else:
        machines_src = getattr(source, "machines", [])
        sensors_src = getattr(source, "sensors", [])
        obstacles_src = getattr(source, "obstacles", [])
        tasks_src = getattr(source, "task_points", [])
        zones_src = getattr(source, "safety_zones", [])
        ports_src = getattr(source, "loading_ports", [])
        aisles_src = getattr(source, "aisles", [])
        walls_src = getattr(source, "walls", [])

    def norm_machine(m: Any) -> Dict[str, Any]:
        return {
            "id": _first(m, "id"),
            "name": _first(m, "name"),
            "type": _first(m, "type", "machine_type"),
            "rect": _rect_of(m),
            "load_limit_kg": _first(m, "load_limit_kg"),
            "rotation": _first(m, "rotation") or 0,
        }

    def norm_sensor(s: Any) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "id": _first(s, "id"),
            "machine_id": _first(s, "machine_id"),
            "type": _first(s, "type", "sensor_type"),
            "position": _point_of(s),
            "radius_mm": _first(s, "radius", "radius_mm"),
        }
        present = (lambda k: k in s) if isinstance(s, Mapping) else (lambda k: hasattr(s, k))
        for key in ("warn_threshold", "alarm_threshold", "normal_min"):
            if present(key):
                d[key] = _first(s, key)
        return d

    def norm_obstacle(o: Any) -> Dict[str, Any]:
        shape, rect, center, radius = _obstacle_parts(o)
        return {
            "id": _first(o, "id"), "name": _first(o, "name"),
            "type": _first(o, "type", "obstacle_type"), "shape": shape,
            "bbox": rect, "center": center, "radius": radius,
            "safety_margin_mm": _first(o, "safety_margin_mm", "safety_margin"),
        }

    def norm_task(t: Any) -> Dict[str, Any]:
        d = {
            "id": _first(t, "id"), "name": _first(t, "name"),
            "kind": _first(t, "kind", "type", "task_type"),
            "target_id": _first(t, "target_id"),
            "position": _point_of(t),
            "radius_mm": _first(t, "radius", "radius_mm"),
            "priority": _first(t, "priority"),
        }
        if d["target_id"] == "":
            d["target_id"] = None
        if d["priority"] is None and d["kind"] is not None:
            d["priority"] = task_priority(str(d["kind"]))
        return d

    def norm_zone(z: Any) -> Dict[str, Any]:
        return {"id": _first(z, "id"), "machine_id": _first(z, "machine_id"),
                "type": _first(z, "type", "zone_type"), "rect": _rect_of(z)}

    def norm_aisle(a: Any) -> Dict[str, Any]:
        d: Dict[str, Any] = {"id": _first(a, "id"), "name": _first(a, "name"),
                             "type": _first(a, "type", "aisle_type"), "rect": _rect_of(a)}
        pw = _first(a, "passage_width_mm", "passage_width")
        if pw is not None:
            d["passage_width_mm"] = pw
        return d

    def norm_port(p: Any) -> Dict[str, Any]:
        return {"id": _first(p, "id"), "type": _first(p, "type", "port_type"),
                "rect": _rect_of(p), "task_point_id": _first(p, "task_point_id")}

    return {
        "machines": [norm_machine(x) for x in machines_src],
        "sensors": [norm_sensor(x) for x in sensors_src],
        "obstacles": [norm_obstacle(x) for x in obstacles_src],
        "tasks": [norm_task(x) for x in tasks_src],
        "zones": [norm_zone(x) for x in zones_src],
        "ports": [norm_port(x) for x in ports_src],
        "aisles": [norm_aisle(x) for x in aisles_src],
        "walls": [{"id": _first(w, "id"), "rect": _rect_of(w)} for w in walls_src],
    }


def validate_layout_legality(source: Any) -> Dict[str, Any]:
    """布局合法性校验（适用于 FactoryLayout、layout_generator 字典或 factory_data 字典）。

    校验项：数量、ID 唯一、内边界、机台/障碍矩形、机台-障碍/机台互不重叠、
    安全区/热区隔离带覆盖、任务点净距（安全区 >=200 mm，障碍 >=400 mm）、
    通道宽度 >=1000 mm 且连通、传感器-机台最近邻关联 21/21。
    返回 ``{"ok", "errors", "checks", "counts", ...}``，不抛异常。
    """
    norm = _normalize_layout(source)
    checks: List[Dict[str, Any]] = []
    errors: List[str] = []

    def add(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": str(detail)})
        if not ok:
            errors.append(f"{name}: {detail}")

    counts = {
        "machines": len(norm["machines"]), "sensors": len(norm["sensors"]),
        "obstacles": len(norm["obstacles"]), "task_points": len(norm["tasks"]),
        "loading_ports": len(norm["ports"]), "safety_zones": len(norm["zones"]),
        "aisles": len(norm["aisles"]), "walls": len(norm["walls"]),
    }
    for key, expected in REQUIRED_COUNTS.items():
        add(f"count.{key}", counts[key] == expected, f"{counts[key]} vs {expected}")
    for key, items in (("machine", norm["machines"]), ("sensor", norm["sensors"]),
                       ("obstacle", norm["obstacles"]), ("task", norm["tasks"]),
                       ("zone", norm["zones"]), ("aisle", norm["aisles"])):
        ids = [str(x.get("id")) for x in items]
        add(f"unique.{key}_ids", len(ids) == len(set(ids)), f"ids={ids}")

    machines = {str(m["id"]): m for m in norm["machines"]}
    # 机台
    m_errs: List[str] = []
    for m in norm["machines"]:
        m_errs.extend(validate_machine_record(m))
    add("machines.records", not m_errs, "; ".join(m_errs[:6]))
    for i, a in enumerate(norm["machines"]):
        for b in norm["machines"][i + 1:]:
            if a["rect"] and b["rect"] and _rects_overlap(a["rect"], b["rect"]):
                add("machines.overlap", False, f"{a['id']} <-> {b['id']}")
    # 障碍
    o_errs: List[str] = []
    for o in norm["obstacles"]:
        o_errs.extend(validate_obstacle_record(o))
    add("obstacles.records", not o_errs, "; ".join(o_errs[:6]))
    for i, a in enumerate(norm["obstacles"]):
        for b in norm["obstacles"][i + 1:]:
            if a["bbox"] and b["bbox"] and _rects_overlap(a["bbox"], b["bbox"]):
                add("obstacles.overlap", False, f"{a['id']} <-> {b['id']}")
    for o in norm["obstacles"]:
        for m in norm["machines"]:
            if not o["bbox"] or not m["rect"]:
                continue
            hit = (_circle_rect_overlap(o["center"], o["radius"], m["rect"])
                   if o["shape"] == "circle" and o["center"] and o["radius"]
                   else _rects_overlap(o["bbox"], m["rect"]))
            if hit:
                add("machines_obstacles.clear", False, f"{o['id']} overlaps {m['id']}")
    # 安全区 / 热区隔离带
    z_errs: List[str] = []
    for z in norm["zones"]:
        z_errs.extend(validate_zone_record(z))
        if z["rect"] and z["machine_id"] not in machines:
            z_errs.append(f"{z['id']}: 指向未知机台 {z['machine_id']}")
        if z["rect"]:
            for m in norm["machines"]:
                if m["rect"] and _rects_overlap(z["rect"], m["rect"]):
                    z_errs.append(f"{z['id']}: 与机台 {m['id']} 重叠")
            for a in norm["aisles"]:
                if a["rect"] and _rects_overlap(z["rect"], a["rect"]):
                    z_errs.append(f"{z['id']}: 与通道 {a['id']} 重叠")
    add("zones.records", not z_errs, "; ".join(z_errs[:6]))
    zone_ids_by_machine = {mid: 0 for mid in machines}
    for z in norm["zones"]:
        if z["machine_id"] in zone_ids_by_machine:
            zone_ids_by_machine[z["machine_id"]] += 1
    add("zones.per_machine", all(n == 1 for n in zone_ids_by_machine.values()),
        str(zone_ids_by_machine))
    heat_missing = [m["id"] for m in norm["machines"]
                    if is_heat_zone_machine(str(m.get("type"))) and zone_ids_by_machine.get(str(m["id"]), 0) < 1]
    add("zones.heat_isolation", not heat_missing, f"missing={heat_missing}")
    # 通道
    a_errs: List[str] = []
    for a in norm["aisles"]:
        a_errs.extend(validate_channel_record(a))
    add("channels.records", not a_errs, "; ".join(a_errs[:6]))
    aisle_rects = [(str(a["id"]), a["rect"]) for a in norm["aisles"] if a["rect"]]
    if aisle_rects:
        parent = {aid: aid for aid, _ in aisle_rects}

        def find(x: str) -> str:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def touch(a: Sequence[float], b: Sequence[float], tol: float = 1.0) -> bool:
            return not (a[2] < b[0] - tol or b[2] < a[0] - tol or
                        a[3] < b[1] - tol or b[3] < a[1] - tol)

        for i, (aid, ar) in enumerate(aisle_rects):
            for bid, br in aisle_rects[i + 1:]:
                if touch(ar, br):
                    parent[find(aid)] = find(bid)
        comps = {find(aid) for aid, _ in aisle_rects}
        add("channels.connected", len(comps) == 1, f"components={len(comps)}")
    # 任务点
    zone_rects = [z["rect"] for z in norm["zones"] if z["rect"]]
    t_errs: List[str] = []
    for t in norm["tasks"]:
        t_errs.extend(validate_task_record(t, machine_ids=machines.keys(),
                                           obstacles=norm["obstacles"], zone_rects=zone_rects))
        p = t["position"]
        if p is not None and aisle_rects:
            in_aisle = any(_point_inside(r, p[0], p[1]) for _, r in aisle_rects)
            if not in_aisle:
                t_errs.append(f"{t['id']}: 任务点 {p} 不在任何通道内")
        if t["kind"] == "machine_service" and t["target_id"] in machines:
            mrect = machines[t["target_id"]]["rect"]
            if mrect and p is not None:
                if _point_rect_distance(p[0], p[1], mrect) > 1500.0 + 1e-6:
                    t_errs.append(f"{t['id']}: 距目标机台 {t['target_id']} 过远")
    add("tasks.records", not t_errs, "; ".join(t_errs[:8]))
    # 装卸口与任务互指
    p_errs: List[str] = []
    task_by_id = {str(t["id"]): t for t in norm["tasks"]}
    for port in norm["ports"]:
        if port["rect"] is None or not _inside_interior(port["rect"]):
            p_errs.append(f"{port['id']}: 矩形非法或越界")
        tp = task_by_id.get(str(port["task_point_id"]))
        if tp is None:
            p_errs.append(f"{port['id']}: 指向未知任务点 {port['task_point_id']}")
        elif tp.get("target_id") != port["id"]:
            p_errs.append(f"{port['id']}: 与任务 {tp['id']} 未互指")
    add("ports.cross_reference", not p_errs, "; ".join(p_errs[:6]))
    # 墙体
    w_errs: List[str] = []
    for w in norm["walls"]:
        if w["rect"] is None:
            w_errs.append(f"{w['id']}: 矩形非法")
    add("walls.records", not w_errs, "; ".join(w_errs[:6]))
    # 传感器-机台最近邻关联
    s_errs: List[str] = []
    valid_assoc = 0
    for s in norm["sensors"]:
        errs = validate_sensor_record(s, machines=machines)
        s_errs.extend(errs)
        if not errs:
            valid_assoc += 1
    add("sensors.records", not s_errs, "; ".join(s_errs[:8]))
    add("sensors.association_21_of_21", valid_assoc == len(norm["sensors"]) == 21,
        f"{valid_assoc}/{len(norm['sensors'])}")
    per_machine = {mid: 0 for mid in machines}
    for s in norm["sensors"]:
        if s["machine_id"] in per_machine:
            per_machine[s["machine_id"]] += 1
    add("sensors.per_machine_3", all(n == 3 for n in per_machine.values()), str(per_machine))
    return {
        "ok": not errors, "errors": errors, "checks": checks,
        "counts": counts, "sensor_associations": valid_assoc,
        "sensor_total": len(norm["sensors"]),
    }


def validate_factory_data(data: Mapping[str, Any]) -> Dict[str, Any]:
    """校验 factory_data.json（支持契约别名与提取器原生字段）。"""
    report = validate_layout_legality(data)
    extra: List[str] = []
    for m in data.get("machines") or []:
        for key in ("id", "name", "type", "x", "y", "width", "length", "rotation", "bbox", "xdata"):
            if not (isinstance(m, Mapping) and key in m):
                extra.append(f"machine {m.get('id')}: 缺少字段 {key}")
    for s in data.get("sensors") or []:
        for key in ("id", "type", "machine_id", "x", "y", "range", "unit"):
            if key not in s:
                extra.append(f"sensor {s.get('id')}: 缺少字段 {key}")
        if "range" in s:
            rg = _as_float(s.get("range"))
            if rg is None or rg <= 0:
                extra.append(f"sensor {s.get('id')}: range={s.get('range')!r} 必须为正数")
    # 用户契约别名必须与原生字段逐项一致
    for alias_key, native_key in (("tasks", "task_points"), ("zones", "safety_zones"), ("channels", "aisles")):
        if alias_key in data and data.get(alias_key) != data.get(native_key):
            extra.append(f"{alias_key} 别名与 {native_key} 不一致")
    for o in data.get("obstacles") or []:
        for key in ("id", "type", "x", "y", "width", "height", "bbox", "safety_margin"):
            if key not in o:
                extra.append(f"obstacle {o.get('id')}: 缺少字段 {key}")
        if "polygon" not in o and "bbox" not in o:
            extra.append(f"obstacle {o.get('id')}: 缺少 polygon/bbox")
    for t in data.get("tasks") or []:
        for key in ("id", "name", "type", "x", "y", "priority"):
            if key not in t:
                extra.append(f"task {t.get('id')}: 缺少字段 {key}")
    for key in ("meta", "zones", "channels", "spatial_relations"):
        if key not in data:
            extra.append(f"缺少顶层字段 {key}")
    sr = data.get("spatial_relations")
    if not isinstance(sr, Mapping):
        extra.append("spatial_relations 不是对象")
    else:
        if sr.get("valid_count") != 21 or sr.get("total_count") != 21:
            extra.append(f"spatial_relations 计数 {sr.get('valid_count')}/{sr.get('total_count')} != 21/21")
        if len(sr.get("sensor_machine") or []) != 21:
            extra.append("spatial_relations.sensor_machine 长度 != 21")
    meta = data.get("meta") if isinstance(data.get("meta"), Mapping) else {}
    if meta:
        if meta.get("units") != "mm":
            extra.append("meta.units != mm")
        canvas = meta.get("canvas") or {}
        if canvas.get("width") != FACTORY_WIDTH_MM or canvas.get("height") != FACTORY_HEIGHT_MM:
            extra.append("meta.canvas 尺寸不符")
        if not meta.get("source_dxf"):
            extra.append("meta.source_dxf 缺失")
        if not meta.get("generated_at"):
            extra.append("meta.generated_at 缺失")
    report["errors"] = list(report["errors"]) + extra
    report["ok"] = not report["errors"]
    report["contract_errors"] = extra
    return report


validate_layout = validate_layout_legality


__all__ = [
    "SCHEMA_VERSION", "ROLE", "APP_ID", "PROJECT_NAME", "PROJECT_NAME_ZH",
    "DRAWING_TITLE_ZH", "DRAWING_NO", "DRAWING_REV", "DRAWING_DATE", "DRAWING_STANDARD",
    "FACTORY_WIDTH_MM", "FACTORY_HEIGHT_MM", "WALL_THICKNESS_MM", "INTERIOR_BOUNDS_MM",
    "LOADING_OPENING_Y_MM", "LAYER_SPECS", "PRIMARY_LAYERS", "LAYER_ENTITY_SPECS",
    "REQUIRED_COUNTS", "MACHINE_TYPES", "MACHINE_PROFILES", "MACHINE_ORDER",
    "OBSTACLE_TYPES", "TASK_KINDS", "SENSOR_TYPES", "TASK_PRIORITIES",
    "DEFAULT_TASK_PRIORITY", "HEAT_ZONE_MACHINE_TYPES", "SENSOR_ASSOCIATION_RANGE_MM",
    "OBSTACLE_SAFETY_MARGIN_MM", "ALLOWED_ROTATIONS",
    "MIN_AISLE_WIDTH_MM", "MIN_TASK_SAFETY_ZONE_CLEARANCE_MM", "MIN_TASK_OBSTACLE_CLEARANCE_MM",
    "MAX_AGV_PAYLOAD_KG", "MAX_SPEED_LOADED_MPS", "MAX_SPEED_EMPTY_MPS",
    "AGV_FOOTPRINT_MM", "SENSOR_MOUNT_OFFSET_MM", "SENSOR_RADIUS_MM", "TASK_RADIUS_MM",
    "BLOCKED_ZONE_ENTRY_MACHINE_STATES", "TEXT_HEIGHT_SERIES_MM", "TEXT_MIN_HEIGHT_MM",
    "rules_payload", "sensor_type_spec", "evaluate_sensor_value", "evaluate_machine_load",
    "evaluate_agv_payload", "can_enter_safety_zone", "task_priority", "alarm_thresholds",
    "sensor_threshold_fields", "is_heat_zone_machine",
    "validate_machine_record", "validate_sensor_record", "validate_obstacle_record",
    "validate_task_record", "validate_zone_record", "validate_channel_record",
    "validate_factory_data", "validate_layout_legality", "validate_layout",
]
