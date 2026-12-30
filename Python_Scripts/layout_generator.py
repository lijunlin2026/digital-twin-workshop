#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""角色 A · 工厂布局生成、DXF audit 与渲染输出。

用法::

    python Python_Scripts/layout_generator.py              # DXF + 渲染 + DXF audit + factory_data.json
                                                           # （若 CAD_Models/factory_layout.dwg 已存在则自动同步刷新）
    python Python_Scripts/layout_generator.py --dwg        # 另尝试 AutoCAD COM 导出可选 DWG
    python Python_Scripts/layout_generator.py --no-extract # 仅布局阶段

产物::

    CAD_Models/factory_layout.dxf          7000x6000 mm 工厂布局（A4 1:50，XDATA APPID=FACTORY_A）
    Output_Data/factory_layout_preview.png 由 DXF 直接渲染的布局预览
    Output_Data/audit/layout_audit.json    布局阶段 DXF audit / 几何 / 图框 / 文字检查（0 错误）
    Output_Data/audit/layout_stage.log     布局阶段文本日志
    Output_Data/audit/cad_update_audit.json CAD 网关更新审计（含可选 DWG 导出）
    Output_Data/factory_data.json          提取后的工厂数据（默认继续调用 dxf_extractor.py）
    Output_Data/audit/extraction_audit.json 数据提取与空间关联审计
    Output_Data/build/factory/             导航兼容栅格（grid.npz / map_meta.json / map_preview.png）
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import ezdxf
from ezdxf.enums import TextEntityAlignment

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
    set_entity_xdata,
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
    point_rect_distance,
    point_rect_edge_distance,
    r3,
    rect_inside,
    rects_overlap,
)
from drawing_frame import (  # noqa: E402
    add_text_paper,
    draw_sheet,
    frame_spec,
    model_to_paper,
    paper_to_model,
    text_bbox_paper,
)
from factory_rules import (  # noqa: E402
    APP_ID,
    FACTORY_HEIGHT_MM,
    FACTORY_WIDTH_MM,
    FRAME_MARGINS_MM,
    INNER_FRAME_PAPER_MM,
    INTERIOR_BOUNDS_MM,
    LAYER_ENTITY_SPECS,
    LAYER_SPECS,
    LOADING_OPENING_Y_MM,
    MACHINE_PROFILES,
    MAX_AGV_PAYLOAD_KG,
    MIN_AISLE_WIDTH_MM,
    MIN_TASK_OBSTACLE_CLEARANCE_MM,
    MIN_TASK_SAFETY_ZONE_CLEARANCE_MM,
    PANEL_PAPER_BOUNDS_MM,
    PAPER_HEIGHT_MM,
    PAPER_WIDTH_MM,
    PRIMARY_LAYERS,
    REQUIRED_COUNTS,
    ROLE,
    SCHEMA_VERSION,
    SENSOR_MOUNT_OFFSET_MM,
    SENSOR_RADIUS_MM,
    SENSOR_TYPES,
    TASK_RADIUS_MM,
    TEXT_FONT_FILE,
    TEXT_HEIGHT_SERIES_MM,
    TEXT_MIN_HEIGHT_MM,
    TEXT_STYLE_NAME,
    TITLE_BLOCK_PAPER_MM,
    WALL_THICKNESS_MM,
)

DEFAULT_DXF = ROOT / "CAD_Models" / "factory_layout.dxf"
DEFAULT_DWG = ROOT / "CAD_Models" / "factory_layout.dwg"
DEFAULT_PREVIEW = ROOT / "Output_Data" / "factory_layout_preview.png"
DEFAULT_AUDIT = ROOT / "Output_Data" / "audit" / "layout_audit.json"
DEFAULT_STAGE_LOG = ROOT / "Output_Data" / "audit" / "layout_stage.log"
DEFAULT_CAD_AUDIT = ROOT / "Output_Data" / "audit" / "cad_update_audit.json"
DEFAULT_DATA = ROOT / "Output_Data" / "factory_data.json"
DEFAULT_EXTRACTION_AUDIT = ROOT / "Output_Data" / "audit" / "extraction_audit.json"
DEFAULT_NAV_BUILD = ROOT / "Output_Data" / "build" / "factory"


# ===========================================================================
# 1. 布局唯一数据源（7000 x 6000 mm，原点左下角）
# ===========================================================================
_MACHINE_SPECS: List[Dict[str, Any]] = [
    {"id": "CNC_01",  "row": "top",    "rect": (650.0, 4450.0, 1650.0, 5150.0)},
    {"id": "CNC_02",  "row": "top",    "rect": (2150.0, 4450.0, 3150.0, 5150.0)},
    {"id": "CNC_03",  "row": "top",    "rect": (3650.0, 4450.0, 4650.0, 5150.0)},
    {"id": "CNC_04",  "row": "top",    "rect": (5150.0, 4450.0, 6150.0, 5150.0)},
    {"id": "WELD_01", "row": "bottom", "rect": (800.0, 650.0, 1800.0, 1450.0)},
    {"id": "ASM_01",  "row": "bottom", "rect": (2900.0, 650.0, 3900.0, 1450.0)},
    {"id": "PACK_01", "row": "bottom", "rect": (5000.0, 650.0, 6000.0, 1450.0)},
]

# (id, machine_id, sensor_type, placement)；placement=left/right/top/bottom
_SENSOR_SPECS: List[Tuple[str, str, str, str]] = [
    ("S01", "CNC_01",  "vibration",   "left"),   ("S02", "CNC_01",  "temperature", "top"),
    ("S03", "CNC_01",  "current",     "right"),
    ("S04", "CNC_02",  "vibration",   "left"),   ("S05", "CNC_02",  "temperature", "top"),
    ("S06", "CNC_02",  "current",     "right"),
    ("S07", "CNC_03",  "vibration",   "left"),   ("S08", "CNC_03",  "temperature", "top"),
    ("S09", "CNC_03",  "current",     "right"),
    ("S10", "CNC_04",  "vibration",   "left"),   ("S11", "CNC_04",  "temperature", "top"),
    ("S12", "CNC_04",  "current",     "right"),
    ("S13", "WELD_01", "smoke",       "left"),   ("S14", "WELD_01", "temperature", "bottom"),
    ("S15", "WELD_01", "current",     "right"),
    ("S16", "ASM_01",  "pressure",    "left"),   ("S17", "ASM_01",  "vibration",   "bottom"),
    ("S18", "ASM_01",  "current",     "right"),
    ("S19", "PACK_01", "pressure",    "left"),   ("S20", "PACK_01", "vibration",   "bottom"),
    ("S21", "PACK_01", "current",     "right"),
]

_WALL_SPECS: List[Dict[str, Any]] = [
    {"id": "WALL_BOTTOM",      "rect": (0.0, 0.0, 7000.0, 150.0)},
    {"id": "WALL_TOP",         "rect": (0.0, 5850.0, 7000.0, 6000.0)},
    {"id": "WALL_LEFT_LOWER",  "rect": (0.0, 150.0, 150.0, 2500.0)},
    {"id": "WALL_LEFT_UPPER",  "rect": (0.0, 3500.0, 150.0, 5850.0)},
    {"id": "WALL_RIGHT_LOWER", "rect": (6850.0, 150.0, 7000.0, 2500.0)},
    {"id": "WALL_RIGHT_UPPER", "rect": (6850.0, 3500.0, 7000.0, 5850.0)},
]

_OBSTACLE_SPECS: List[Dict[str, Any]] = [
    {"id": "OBST_01", "name": "Pillar P1",       "type": "pillar",   "shape": "circle",
     "center": (1950.0, 3470.0), "radius": 150.0},
    {"id": "OBST_02", "name": "Pillar P2",       "type": "pillar",   "shape": "circle",
     "center": (4850.0, 2380.0), "radius": 150.0},
    {"id": "OBST_03", "name": "Pallet 01",       "type": "pallet",   "shape": "rect",
     "rect": (1150.0, 5520.0, 1750.0, 5780.0)},
    {"id": "OBST_04", "name": "Pallet 02",       "type": "pallet",   "shape": "rect",
     "rect": (4400.0, 220.0, 5000.0, 500.0)},
    {"id": "OBST_05", "name": "Cabinet 01",      "type": "cabinet",  "shape": "rect",
     "rect": (6480.0, 1600.0, 6800.0, 2100.0)},
    {"id": "OBST_06", "name": "Waste Station",   "type": "waste",    "shape": "rect",
     "rect": (200.0, 1600.0, 520.0, 2100.0)},
    {"id": "OBST_07", "name": "Forklift Parking", "type": "forklift", "shape": "rect",
     "rect": (3300.0, 5400.0, 3800.0, 5800.0)},
]

_TASK_SPECS: List[Dict[str, Any]] = [
    {"id": "TP_01", "kind": "machine_service", "target_id": "CNC_01",  "name": "CNC_01 service point",      "position": (1150.0, 3500.0)},
    {"id": "TP_02", "kind": "machine_service", "target_id": "CNC_02",  "name": "CNC_02 service point",      "position": (2650.0, 3500.0)},
    {"id": "TP_03", "kind": "machine_service", "target_id": "CNC_03",  "name": "CNC_03 service point",      "position": (4150.0, 3500.0)},
    {"id": "TP_04", "kind": "machine_service", "target_id": "CNC_04",  "name": "CNC_04 service point",      "position": (5650.0, 3500.0)},
    {"id": "TP_05", "kind": "machine_service", "target_id": "WELD_01", "name": "WELD_01 service point",     "position": (1300.0, 2360.0)},
    {"id": "TP_06", "kind": "machine_service", "target_id": "ASM_01",  "name": "ASM_01 service point",      "position": (3400.0, 2360.0)},
    {"id": "TP_07", "kind": "machine_service", "target_id": "PACK_01", "name": "PACK_01 service point",     "position": (5500.0, 2360.0)},
    {"id": "TP_08", "kind": "loading_in",      "target_id": "LOAD_IN", "name": "Inbound loading point",     "position": (600.0, 3000.0)},
    {"id": "TP_09", "kind": "loading_out",     "target_id": "LOAD_OUT", "name": "Outbound loading point",   "position": (6400.0, 3000.0)},
    {"id": "TP_10", "kind": "charging",        "target_id": None,      "name": "AGV charging bay",          "position": (1300.0, 3000.0)},
    {"id": "TP_11", "kind": "parking",         "target_id": None,      "name": "AGV parking bay",           "position": (5700.0, 3000.0)},
    {"id": "TP_12", "kind": "buffer",          "target_id": None,      "name": "Buffer handover point",     "position": (4400.0, 3000.0)},
    {"id": "TP_13", "kind": "inspection",      "target_id": None,      "name": "Quality inspection point",  "position": (3000.0, 3000.0)},
]

_PORT_SPECS: List[Dict[str, Any]] = [
    {"id": "LOAD_IN",  "name": "Inbound Loading Port",  "type": "inbound",
     "rect": (150.0, 2500.0, 1050.0, 3500.0), "task_point_id": "TP_08"},
    {"id": "LOAD_OUT", "name": "Outbound Loading Port", "type": "outbound",
     "rect": (5950.0, 2500.0, 6850.0, 3500.0), "task_point_id": "TP_09"},
]

_SAFETY_ZONE_SPECS: List[Dict[str, Any]] = [
    {"id": "SZ_CNC_01",  "machine_id": "CNC_01",  "rect": (550.0, 3750.0, 1750.0, 4450.0)},
    {"id": "SZ_CNC_02",  "machine_id": "CNC_02",  "rect": (2050.0, 3750.0, 3250.0, 4450.0)},
    {"id": "SZ_CNC_03",  "machine_id": "CNC_03",  "rect": (3550.0, 3750.0, 4750.0, 4450.0)},
    {"id": "SZ_CNC_04",  "machine_id": "CNC_04",  "rect": (5050.0, 3750.0, 6250.0, 4450.0)},
    {"id": "SZ_WELD_01", "machine_id": "WELD_01", "rect": (700.0, 1450.0, 1900.0, 2050.0)},
    {"id": "SZ_ASM_01",  "machine_id": "ASM_01",  "rect": (2800.0, 1450.0, 4000.0, 2050.0)},
    {"id": "SZ_PACK_01", "machine_id": "PACK_01", "rect": (4900.0, 1450.0, 6100.0, 2050.0)},
]

_AISLE_SPECS: List[Dict[str, Any]] = [
    {"id": "AISLE_MAIN", "name": "Main Aisle",          "type": "main",
     "rect": (1050.0, 2150.0, 5950.0, 3650.0)},
    {"id": "AISLE_WEST", "name": "West Loading Approach", "type": "loading_approach",
     "rect": (150.0, 2500.0, 1050.0, 3500.0)},
    {"id": "AISLE_EAST", "name": "East Loading Approach", "type": "loading_approach",
     "rect": (5950.0, 2500.0, 6850.0, 3500.0)},
]


def sensor_position_from_machine(rect: Sequence[float], placement: str,
                                 offset: float = SENSOR_MOUNT_OFFSET_MM) -> Tuple[float, float]:
    x0, y0, x1, y1 = rect
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    if placement == "left":
        return (x0 - offset, cy)
    if placement == "right":
        return (x1 + offset, cy)
    if placement == "top":
        return (cx, y1 + offset)
    if placement == "bottom":
        return (cx, y0 - offset)
    raise ValueError(f"未知传感器安装方位: {placement}")


def build_layout_data() -> Dict[str, Any]:
    """返回完整布局的独立副本（几何唯一来源，供绘图/审计/提取对照）。"""
    machines: List[Dict[str, Any]] = []
    rect_by_id: Dict[str, Tuple[float, float, float, float]] = {}
    for spec in _MACHINE_SPECS:
        mid = spec["id"]
        prof = MACHINE_PROFILES[mid]
        rect = tuple(float(v) for v in spec["rect"])
        rect_by_id[mid] = rect  # type: ignore[assignment]
        machines.append({
            "id": mid, "name": prof["name"], "type": prof["type"],
            "rect": rect, "load_limit_kg": float(prof["load_limit_kg"]),
            "row": spec["row"],
        })

    sensors: List[Dict[str, Any]] = []
    for sid, mid, stype, placement in _SENSOR_SPECS:
        pos = sensor_position_from_machine(rect_by_id[mid], placement)
        sensors.append({
            "id": sid, "machine_id": mid, "type": stype, "placement": placement,
            "position": pos, "radius": SENSOR_RADIUS_MM,
        })

    obstacles: List[Dict[str, Any]] = []
    for spec in _OBSTACLE_SPECS:
        item = copy.deepcopy(spec)
        if item["shape"] == "rect":
            item["rect"] = tuple(float(v) for v in item["rect"])
        else:
            item["center"] = tuple(float(v) for v in item["center"])
            item["radius"] = float(item["radius"])
        obstacles.append(item)

    task_points = [copy.deepcopy(t) for t in _TASK_SPECS]
    for t in task_points:
        t["position"] = tuple(float(v) for v in t["position"])
        t["radius"] = TASK_RADIUS_MM

    loading_ports = []
    for spec in _PORT_SPECS:
        item = copy.deepcopy(spec)
        item["rect"] = tuple(float(v) for v in item["rect"])
        loading_ports.append(item)

    safety_zones = []
    for spec in _SAFETY_ZONE_SPECS:
        item = copy.deepcopy(spec)
        item["rect"] = tuple(float(v) for v in item["rect"])
        item["type"] = "machine_guard"
        safety_zones.append(item)

    aisles = []
    for spec in _AISLE_SPECS:
        item = copy.deepcopy(spec)
        item["rect"] = tuple(float(v) for v in item["rect"])
        aisles.append(item)

    return {
        "width_mm": FACTORY_WIDTH_MM,
        "height_mm": FACTORY_HEIGHT_MM,
        "wall_thickness_mm": WALL_THICKNESS_MM,
        "walls": [copy.deepcopy(w) for w in _WALL_SPECS],
        "machines": machines,
        "sensors": sensors,
        "obstacles": obstacles,
        "task_points": task_points,
        "loading_ports": loading_ports,
        "safety_zones": safety_zones,
        "aisles": aisles,
    }


def layout_to_models(layout: Mapping[str, Any]) -> FactoryLayout:
    """把 build_layout_data() 的字典转换成 FactoryLayout 数据类集合。"""
    models = FactoryLayout(
        walls=[Wall(w["id"], tuple(w["rect"])) for w in layout["walls"]],
        machines=[Machine(m["id"], m["name"], m["type"], tuple(m["rect"]), float(m["load_limit_kg"]))
                  for m in layout["machines"]],
        sensors=[Sensor(s["id"], s["machine_id"], s["type"], s["placement"],
                        tuple(s["position"]), float(s["radius"])) for s in layout["sensors"]],
        obstacles=[Obstacle(o["id"], o["name"], o["type"], o["shape"],
                            center=tuple(o["center"]) if o["shape"] == "circle" else None,
                            radius_mm=float(o["radius"]) if o["shape"] == "circle" else None,
                            rect=tuple(o["rect"]) if o["shape"] == "rect" else None)
                   for o in layout["obstacles"]],
        task_points=[TaskPoint(t["id"], t["kind"], t["target_id"], t["name"],
                               tuple(t["position"]), float(t["radius"])) for t in layout["task_points"]],
        loading_ports=[LoadingPort(p["id"], p["name"], p["type"], tuple(p["rect"]), p["task_point_id"])
                       for p in layout["loading_ports"]],
        safety_zones=[SafetyZone(z["id"], z["machine_id"], z["type"], tuple(z["rect"]))
                      for z in layout["safety_zones"]],
        aisles=[Aisle(a["id"], a["name"], a["type"], tuple(a["rect"])) for a in layout["aisles"]],
    )
    models.validate_invariants()
    return models


# ===========================================================================
# 2. DXF 生成（图框 + 明细栏 + 领域实体 + XDATA + 标签/尺寸）
# ===========================================================================
def _rect_points(rect: Sequence[float]) -> List[Tuple[float, float]]:
    x0, y0, x1, y1 = rect
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _setup_document(doc: Any) -> None:
    doc.units = ezdxf.units.MM
    doc.header["$INSUNITS"] = 4                 # mm
    doc.header["$MEASUREMENT"] = 1              # metric
    doc.header["$LUNITS"] = 2                   # decimal
    doc.header["$LUPREC"] = 3
    doc.header["$LTSCALE"] = 25.0
    doc.header["$CELTSCALE"] = 1.0
    doc.header["$TEXTSTYLE"] = TEXT_STYLE_NAME
    doc.header["$TEXTSIZE"] = 90.0
    xmin, ymin = paper_to_model(0.0, 0.0)
    xmax, ymax = paper_to_model(PAPER_WIDTH_MM, PAPER_HEIGHT_MM)
    doc.header["$EXTMIN"] = (xmin, ymin, 0.0)
    doc.header["$EXTMAX"] = (xmax, ymax, 0.0)
    doc.header["$LIMMIN"] = (xmin, ymin)
    doc.header["$LIMMAX"] = (xmax, ymax)
    style = doc.styles.get(TEXT_STYLE_NAME)
    style.dxf.font = TEXT_FONT_FILE
    style.dxf.width = 1.0
    style.dxf.height = 0.0
    if not doc.appids.has_entry(APP_ID):
        doc.appids.add(APP_ID)


def _setup_layers(doc: Any) -> None:
    for name, spec in LAYER_SPECS.items():
        if doc.layers.has_entry(name):
            layer = doc.layers.get(name)
        else:
            layer = doc.layers.add(name, color=int(spec["aci"]), linetype=str(spec["linetype"]))
        layer.color = int(spec["aci"])
        layer.rgb = tuple(int(v) for v in spec["rgb"])
        layer.dxf.lineweight = int(spec["lineweight"])
        layer.dxf.linetype = str(spec["linetype"])
        layer.description = str(spec["description"])


def _xd_rect(rect: Sequence[float]) -> Dict[str, float]:
    return {"x0": float(rect[0]), "y0": float(rect[1]), "x1": float(rect[2]), "y1": float(rect[3])}


def _add_domain_rect(msp: Any, rect: Sequence[float], layer: str, xdata: Mapping[str, Any]) -> Any:
    ent = msp.add_lwpolyline(_rect_points(rect), close=True, dxfattribs={"layer": layer})
    set_entity_xdata(ent, xdata)
    return ent


def _add_domain_circle(msp: Any, center: Sequence[float], radius: float, layer: str,
                       xdata: Mapping[str, Any]) -> Any:
    ent = msp.add_circle((float(center[0]), float(center[1])), float(radius),
                         dxfattribs={"layer": layer})
    set_entity_xdata(ent, xdata)
    return ent


def _draw_domain_entities(msp: Any, layout: Mapping[str, Any]) -> None:
    # 墙体
    for w in layout["walls"]:
        _add_domain_rect(msp, w["rect"], "A-WALL",
                         {"entity": "WALL", "id": w["id"], **_xd_rect(w["rect"])})
    # 通道
    for a in layout["aisles"]:
        _add_domain_rect(msp, a["rect"], "A-AISLE",
                         {"entity": "AISLE", "id": a["id"], "name": a["name"],
                          "aisle_type": a["type"], **_xd_rect(a["rect"])})
    # 装载口
    for p in layout["loading_ports"]:
        _add_domain_rect(msp, p["rect"], "A-LOAD",
                         {"entity": "LOADING_PORT", "id": p["id"], "name": p["name"],
                          "port_type": p["type"], "task_point_id": p["task_point_id"],
                          **_xd_rect(p["rect"])})
    # 安全区
    for z in layout["safety_zones"]:
        _add_domain_rect(msp, z["rect"], "A-SAFE",
                         {"entity": "SAFETY_ZONE", "id": z["id"], "machine_id": z["machine_id"],
                          "zone_type": z["type"], **_xd_rect(z["rect"])})
    # 机器
    for m in layout["machines"]:
        _add_domain_rect(msp, m["rect"], "A-EQPM",
                         {"entity": "MACHINE", "id": m["id"], "name": m["name"],
                          "machine_type": m["type"], "load_limit_kg": m["load_limit_kg"],
                          **_xd_rect(m["rect"])})
    # 障碍物
    for o in layout["obstacles"]:
        base = {"entity": "OBSTACLE", "id": o["id"], "name": o["name"],
                "obstacle_type": o["type"], "shape": o["shape"]}
        if o["shape"] == "circle":
            cx, cy = o["center"]
            _add_domain_circle(msp, (cx, cy), o["radius"], "A-OBST",
                               {**base, "cx": cx, "cy": cy, "r": o["radius"]})
        else:
            _add_domain_rect(msp, o["rect"], "A-OBST", {**base, **_xd_rect(o["rect"])})
    # 传感器
    for s in layout["sensors"]:
        spec = SENSOR_TYPES[s["type"]]
        cx, cy = s["position"]
        _add_domain_circle(msp, (cx, cy), s["radius"], "A-SENS",
                           {"entity": "SENSOR", "id": s["id"], "machine_id": s["machine_id"],
                            "sensor_type": s["type"], "placement": s["placement"],
                            "warn": spec["warn_threshold"], "alarm": spec["alarm_threshold"],
                            "normal_min": spec["normal_min"], "cx": cx, "cy": cy, "r": s["radius"]})
    # 任务点
    for t in layout["task_points"]:
        cx, cy = t["position"]
        xd: Dict[str, Any] = {"entity": "TASK", "id": t["id"], "task_type": t["kind"],
                              "name": t["name"], "cx": cx, "cy": cy, "r": t["radius"]}
        if t["target_id"] is not None:
            xd["target_id"] = t["target_id"]
        _add_domain_circle(msp, (cx, cy), t["radius"], "A-TASK", xd)


def _label(msp: Any, text: str, mx: float, my: float, height_mm: float,
           layer: str = "A-TEXT", rotation: float = 0.0) -> Any:
    px, py = model_to_paper(mx, my)
    return add_text_paper(msp, text, px, py, height_mm, layer, rotation)


def _draw_labels_and_dims(msp: Any, layout: Mapping[str, Any]) -> None:
    # 机器标签：编号 2.5 mm + 类型 1.8 mm，位于设备轮廓内部
    for m in layout["machines"]:
        x0, y0, x1, y1 = m["rect"]
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        _label(msp, m["id"], cx, cy + 70.0, 2.5)
        _label(msp, m["type"], cx, cy - 105.0, 1.8)
    # 传感器标签 1.8 mm
    for s in layout["sensors"]:
        sx, sy = s["position"]
        pl = s["placement"]
        if pl == "left":
            tx, ty = sx + 80.0, sy - 175.0
        elif pl == "right":
            tx, ty = sx - 80.0, sy - 175.0
        elif pl == "top":
            tx, ty = sx, sy + 180.0
        else:  # bottom
            tx, ty = sx, sy - 180.0
        _label(msp, s["id"], tx, ty, 1.8)
    # 任务点标签 1.8 mm
    for t in layout["task_points"]:
        tx, ty = t["position"]
        _label(msp, t["id"], tx, ty - 190.0, 1.8)
    # 装载口名称
    for p in layout["loading_ports"]:
        x0, y0, x1, y1 = p["rect"]
        _label(msp, p["id"].replace("_", "-"), (x0 + x1) / 2.0, 3300.0, 1.8)

    # 总尺寸：7000（上侧）与 6000（左侧），建筑标记风格斜线，文字 2.5 mm
    dim = "A-DIM"
    msp.add_line((0.0, 6240.0), (7000.0, 6240.0), dxfattribs={"layer": dim})
    msp.add_line((0.0, 6040.0), (0.0, 6440.0), dxfattribs={"layer": dim})
    msp.add_line((7000.0, 6040.0), (7000.0, 6440.0), dxfattribs={"layer": dim})
    msp.add_line((-60.0, 6180.0), (60.0, 6300.0), dxfattribs={"layer": dim})
    msp.add_line((6940.0, 6180.0), (7060.0, 6300.0), dxfattribs={"layer": dim})
    _label(msp, "7000", 3500.0, 6320.0, 2.5, dim)

    msp.add_line((-260.0, 0.0), (-260.0, 6000.0), dxfattribs={"layer": dim})
    msp.add_line((-380.0, 0.0), (80.0, 0.0), dxfattribs={"layer": dim})
    msp.add_line((-380.0, 6000.0), (80.0, 6000.0), dxfattribs={"layer": dim})
    msp.add_line((-320.0, -60.0), (-200.0, 60.0), dxfattribs={"layer": dim})
    msp.add_line((-320.0, 5940.0), (-200.0, 6060.0), dxfattribs={"layer": dim})
    _label(msp, "6000", -400.0, 3000.0, 2.5, dim, rotation=90.0)


def create_layout_dxf(path: Optional[Path] = None, *, reset_audit: bool = True,
                      cad_audit: Optional[Path] = None) -> Path:
    """生成布局 DXF 并通过 CAD 网关写入更新审计，返回 DXF 路径。"""
    out = Path(path) if path else DEFAULT_DXF
    layout = build_layout_data()
    layout_to_models(layout)             # 生成前先做模型不变量自检
    audit_path = Path(cad_audit) if cad_audit else DEFAULT_CAD_AUDIT
    gateway = CadGateway(appid=APP_ID, audit_path=audit_path)
    # 固定 ezdxf 内部标记串（对象创建时写入），保证跨进程重复生成 DXF 字节一致。
    previous_meta_flag = bool(ezdxf.options.write_fixed_meta_data_for_testing)
    try:
        ezdxf.options.write_fixed_meta_data_for_testing = True
        doc = ezdxf.new("R2010", setup=True)
        _setup_document(doc)
        _setup_layers(doc)
        msp = doc.modelspace()
        draw_sheet(msp, layout)
        _draw_domain_entities(msp, layout)
        _draw_labels_and_dims(msp, layout)
        gateway.save_dxf(
            doc, out, operation="generate_layout_dxf", reset_audit=reset_audit,
            audit_path=audit_path,
            extra={
                "role": ROLE,
                "stage": "layout",
                "factory_mm": [FACTORY_WIDTH_MM, FACTORY_HEIGHT_MM],
                "counts": dict(REQUIRED_COUNTS),
                "layout_generator": rel_path(Path(__file__).resolve()),
            },
        )
    finally:
        ezdxf.options.write_fixed_meta_data_for_testing = previous_meta_flag
    return out


def render_layout_preview(dxf_path: Optional[Path] = None,
                          png_path: Optional[Path] = None, dpi: int = 200) -> Path:
    """用 ezdxf drawing add-on（matplotlib 后端）按 A4 纸面直接渲染 DXF -> PNG。"""
    src = Path(dxf_path) if dxf_path else DEFAULT_DXF
    out = Path(png_path) if png_path else DEFAULT_PREVIEW
    out.parent.mkdir(parents=True, exist_ok=True)

    import matplotlib
    matplotlib.use("Agg", force=False)
    import matplotlib.pyplot as plt
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import (
        BackgroundPolicy,
        ColorPolicy,
        Configuration,
        LineweightPolicy,
    )
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

    doc = ezdxf.readfile(str(src))
    fig = plt.figure(figsize=(PAPER_WIDTH_MM / 25.4, PAPER_HEIGHT_MM / 25.4), dpi=dpi)
    ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
    ctx = RenderContext(doc)
    cfg = Configuration(
        background_policy=BackgroundPolicy.WHITE,
        color_policy=ColorPolicy.COLOR,
        lineweight_policy=LineweightPolicy.ABSOLUTE,
        lineweight_scaling=1.15,
        min_lineweight=0.12,
    )
    backend = MatplotlibBackend(ax, adjust_figure=False)
    Frontend(ctx, backend, config=cfg).draw_layout(doc.modelspace(), finalize=True)
    xmin, ymin = paper_to_model(0.0, 0.0)
    xmax, ymax = paper_to_model(PAPER_WIDTH_MM, PAPER_HEIGHT_MM)
    ax.set_xlim(xmin, xmax)
    ax.set_ylim(ymin, ymax)
    ax.set_aspect("equal", adjustable="box")
    ax.axis("off")
    fig.savefig(str(out), dpi=dpi, facecolor="white")
    plt.close(fig)
    return out


# ===========================================================================
# 3. 布局阶段 DXF audit / 几何校核
# ===========================================================================
class _CheckList:
    def __init__(self) -> None:
        self.items: List[Dict[str, Any]] = []

    def add(self, cid: str, group: str, label: str, ok: bool, detail: str = "") -> bool:
        self.items.append({"id": cid, "group": group, "label": label,
                           "ok": bool(ok), "detail": str(detail)})
        return bool(ok)

    def counts(self) -> Tuple[int, int]:
        passed = sum(1 for c in self.items if c["ok"])
        return passed, len(self.items) - passed


def _rect_sig(values: Iterable[float]) -> Tuple[float, float, float, float]:
    vals = [r3(v) for v in values]
    return (vals[0], vals[1], vals[2], vals[3])


def _primary_from_doc(doc: Any) -> Dict[str, Any]:
    """解析主图层实体（XDATA + 几何），统计缺失/重复/类别不符。"""
    categories = {spec[0]: {} for spec in LAYER_ENTITY_SPECS.values()}
    missing_xdata: List[str] = []
    wrong_entity: List[str] = []
    duplicates: List[str] = []
    unknown_xdata: List[str] = []
    primary_entity_handles = set()
    for e in doc.modelspace():
        layer = str(e.dxf.layer)
        if layer not in LAYER_ENTITY_SPECS:
            continue
        expected_entity, _expected_count = LAYER_ENTITY_SPECS[layer]
        primary_entity_handles.add(str(e.dxf.handle))
        xd = get_entity_xdata(e, APP_ID)
        if not xd:
            missing_xdata.append(f"{layer}:{e.dxftype()}:{e.dxf.handle}")
            continue
        actual_entity = xd.get("entity")
        eid = xd.get("id")
        if actual_entity != expected_entity:
            wrong_entity.append(f"{layer}:{actual_entity}:{eid}")
            continue
        if not eid:
            wrong_entity.append(f"{layer}:<empty id>:<handle {e.dxf.handle}>")
            continue
        bucket = categories.setdefault(expected_entity, {})
        if eid in bucket:
            duplicates.append(f"{expected_entity}:{eid}")
            continue
        bucket[eid] = {
            "id": eid, "entity": expected_entity, "layer": layer,
            "dxftype": e.dxftype(), "xdata": dict(xd),
            "geometry": entity_geometry(e), "handle": str(e.dxf.handle),
        }
    # 非主图层出现领域 XDATA 视为未知
    for e in doc.modelspace():
        xd = get_entity_xdata(e, APP_ID)
        if xd and str(e.dxf.handle) not in primary_entity_handles:
            unknown_xdata.append(f"{e.dxf.layer}:{xd.get('entity')}:{xd.get('id')}")
    return {
        "categories": categories,
        "missing_xdata": missing_xdata,
        "wrong_entity": wrong_entity,
        "duplicates": duplicates,
        "unknown_xdata": unknown_xdata,
        "primary_entity_handles": primary_entity_handles,
    }


def _text_records(doc: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for e in doc.modelspace():
        if e.dxftype() != "TEXT":
            continue
        align, p1, p2 = e.get_placement()
        pt = p2 if p2 is not None else p1
        px, py = model_to_paper(float(pt.x), float(pt.y))
        height_paper = float(e.dxf.height) / float(paper_to_model(1.0, 0.0)[0] - paper_to_model(0.0, 0.0)[0])
        rotation = float(getattr(e.dxf, "rotation", 0.0) or 0.0)
        text = str(e.dxf.text)
        bbox = text_bbox_paper(text, px, py, height_paper, rotation)
        out.append({
            "handle": str(e.dxf.handle), "text": text, "layer": str(e.dxf.layer),
            "style": str(e.dxf.style), "height_paper_mm": round(height_paper, 4),
            "rotation": rotation, "align": str(align), "center_paper_mm": [px, py],
            "bbox_paper_mm": [round(v, 4) for v in bbox],
        })
    return out


def _paper_bbox_of_entities(entities: Iterable[Any]) -> Optional[Tuple[float, float, float, float]]:
    xs: List[float] = []
    ys: List[float] = []
    for e in entities:
        geo = entity_geometry(e)
        bbox = geo.get("bbox")
        if not bbox:
            continue
        px0, py0 = model_to_paper(bbox[0], bbox[1])
        px1, py1 = model_to_paper(bbox[2], bbox[3])
        xs.extend([px0, px1])
        ys.extend([py0, py1])
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _bbox_overlap_2d(a: Sequence[float], b: Sequence[float], tol: float = 1e-9) -> bool:
    return (min(a[2], b[2]) - max(a[0], b[0]) > tol and
            min(a[3], b[3]) - max(a[1], b[1]) > tol)


def _in_bbox(inner: Sequence[float], outer: Sequence[float], tol: float = 0.05) -> bool:
    return (inner[0] >= outer[0] - tol and inner[1] >= outer[1] - tol and
            inner[2] <= outer[2] + tol and inner[3] <= outer[3] + tol)


def _canonical_signatures(models: FactoryLayout) -> Dict[str, Dict[str, Any]]:
    return {
        "MACHINE": {m.id: _rect_sig(m.rect) for m in models.machines},
        "SENSOR": {s.id: (s.machine_id, r3(s.position[0]), r3(s.position[1]), r3(s.radius_mm))
                   for s in models.sensors},
        "OBSTACLE": {
            o.id: (("circle", r3(o.center[0]), r3(o.center[1]), r3(o.radius_mm))  # type: ignore[index]
                   if o.shape == "circle" else ("rect",) + _rect_sig(o.rect))     # type: ignore[arg-type]
            for o in models.obstacles
        },
        "TASK": {t.id: (t.kind, t.target_id or "", r3(t.position[0]), r3(t.position[1]), r3(t.radius_mm))
                 for t in models.task_points},
        "LOADING_PORT": {p.id: (p.type, _rect_sig(p.rect), p.task_point_id) for p in models.loading_ports},
        "SAFETY_ZONE": {z.id: (z.machine_id, _rect_sig(z.rect)) for z in models.safety_zones},
        "AISLE": {a.id: (a.type, _rect_sig(a.rect)) for a in models.aisles},
        "WALL": {w.id: _rect_sig(w.rect) for w in models.walls},
    }


def _actual_signatures(primary: Mapping[str, Any]) -> Tuple[Dict[str, Dict[str, Any]], List[str]]:
    cats = primary["categories"]
    bad: List[str] = []
    actual: Dict[str, Dict[str, Any]] = {k: {} for k in
                                         ("MACHINE", "SENSOR", "OBSTACLE", "TASK", "LOADING_PORT",
                                          "SAFETY_ZONE", "AISLE", "WALL")}

    def need_rect(rec: Mapping[str, Any]) -> Optional[Tuple[float, float, float, float]]:
        geo = rec["geometry"]
        rect = geo.get("rect")
        if not geo.get("closed") or rect is None or rec["dxftype"] != "LWPOLYLINE":
            return None
        return _rect_sig(rect)

    def need_circle(rec: Mapping[str, Any]) -> Optional[Tuple[float, float, float]]:
        geo = rec["geometry"]
        if rec["dxftype"] != "CIRCLE" or "center" not in geo or "radius" not in geo:
            return None
        return (r3(geo["center"][0]), r3(geo["center"][1]), r3(geo["radius"]))

    for eid, rec in sorted(cats.get("MACHINE", {}).items()):
        rect = need_rect(rec)
        if rect is None:
            bad.append(f"MACHINE:{eid}")
        else:
            actual["MACHINE"][eid] = rect
    for eid, rec in sorted(cats.get("SENSOR", {}).items()):
        c = need_circle(rec)
        if c is None:
            bad.append(f"SENSOR:{eid}")
        else:
            actual["SENSOR"][eid] = (rec["xdata"].get("machine_id"), c[0], c[1], c[2])
    for eid, rec in sorted(cats.get("OBSTACLE", {}).items()):
        shape = rec["xdata"].get("shape")
        if shape == "circle":
            c = need_circle(rec)
            if c is None:
                bad.append(f"OBSTACLE:{eid}")
            else:
                actual["OBSTACLE"][eid] = ("circle", c[0], c[1], c[2])
        elif shape == "rect":
            rect = need_rect(rec)
            if rect is None:
                bad.append(f"OBSTACLE:{eid}")
            else:
                actual["OBSTACLE"][eid] = ("rect",) + rect
        else:
            bad.append(f"OBSTACLE:{eid}")
    for eid, rec in sorted(cats.get("TASK", {}).items()):
        c = need_circle(rec)
        if c is None:
            bad.append(f"TASK:{eid}")
        else:
            actual["TASK"][eid] = (rec["xdata"].get("task_type"), rec["xdata"].get("target_id", ""),
                                   c[0], c[1], c[2])
    for eid, rec in sorted(cats.get("LOADING_PORT", {}).items()):
        rect = need_rect(rec)
        if rect is None:
            bad.append(f"LOADING_PORT:{eid}")
        else:
            actual["LOADING_PORT"][eid] = (rec["xdata"].get("port_type"), rect,
                                           rec["xdata"].get("task_point_id"))
    for eid, rec in sorted(cats.get("SAFETY_ZONE", {}).items()):
        rect = need_rect(rec)
        if rect is None:
            bad.append(f"SAFETY_ZONE:{eid}")
        else:
            actual["SAFETY_ZONE"][eid] = (rec["xdata"].get("machine_id"), rect)
    for eid, rec in sorted(cats.get("AISLE", {}).items()):
        rect = need_rect(rec)
        if rect is None:
            bad.append(f"AISLE:{eid}")
        else:
            actual["AISLE"][eid] = (rec["xdata"].get("aisle_type"), rect)
    for eid, rec in sorted(cats.get("WALL", {}).items()):
        rect = need_rect(rec)
        if rect is None:
            bad.append(f"WALL:{eid}")
        else:
            actual["WALL"][eid] = rect
    return actual, bad


def _xdata_consistency(primary: Mapping[str, Any]) -> Tuple[int, int, List[str]]:
    """检查全部 66 个领域实体的 XDATA 几何字段与实体几何、规则参数一致。"""
    cats = primary["categories"]
    checked = 0
    ok_count = 0
    bad: List[str] = []

    def approx(a: float, b: float, tol: float = 1e-6) -> bool:
        return abs(float(a) - float(b)) <= tol

    def check_rect(rec: Mapping[str, Any]) -> None:
        nonlocal checked, ok_count
        checked += 1
        xd = rec["xdata"]
        rect = rec["geometry"].get("rect")
        keys = ("x0", "y0", "x1", "y1")
        good = rect is not None and all(k in xd for k in keys) and all(
            approx(float(xd[k]), rect[i]) for i, k in enumerate(keys))
        if good:
            ok_count += 1
        else:
            bad.append(f"{rec['entity']}:{rec['id']}:geometry")

    def check_circle(rec: Mapping[str, Any], cx_key: str = "cx", cy_key: str = "cy", r_key: str = "r") -> None:
        nonlocal checked, ok_count
        checked += 1
        xd = rec["xdata"]
        geo = rec["geometry"]
        good = (geo.get("center") is not None and all(k in xd for k in (cx_key, cy_key, r_key)) and
                approx(float(xd[cx_key]), geo["center"][0]) and
                approx(float(xd[cy_key]), geo["center"][1]) and
                approx(float(xd[r_key]), geo["radius"]))
        if good:
            ok_count += 1
        else:
            bad.append(f"{rec['entity']}:{rec['id']}:geometry")

    for eid, rec in sorted(cats.get("WALL", {}).items()):
        check_rect(rec)
    for eid, rec in sorted(cats.get("AISLE", {}).items()):
        check_rect(rec)
    for eid, rec in sorted(cats.get("LOADING_PORT", {}).items()):
        check_rect(rec)
    for eid, rec in sorted(cats.get("SAFETY_ZONE", {}).items()):
        check_rect(rec)
    for eid, rec in sorted(cats.get("MACHINE", {}).items()):
        check_rect(rec)
        prof = MACHINE_PROFILES.get(eid)
        xd = rec["xdata"]
        checked += 1
        if prof and "load_limit_kg" in xd and approx(float(xd["load_limit_kg"]), prof["load_limit_kg"]):
            ok_count += 1
        else:
            bad.append(f"MACHINE:{eid}:load_limit_kg")
    for eid, rec in sorted(cats.get("OBSTACLE", {}).items()):
        if rec["xdata"].get("shape") == "circle":
            check_circle(rec)
        else:
            check_rect(rec)
    for eid, rec in sorted(cats.get("SENSOR", {}).items()):
        check_circle(rec)
        xd = rec["xdata"]
        spec = SENSOR_TYPES.get(xd.get("sensor_type", ""))
        checked += 1
        if (spec and all(k in xd for k in ("warn", "alarm", "normal_min")) and
                approx(float(xd["warn"]), spec["warn_threshold"]) and
                approx(float(xd["alarm"]), spec["alarm_threshold"]) and
                approx(float(xd["normal_min"]), spec["normal_min"])):
            ok_count += 1
        else:
            bad.append(f"SENSOR:{eid}:thresholds")
    for eid, rec in sorted(cats.get("TASK", {}).items()):
        check_circle(rec)
    return checked, ok_count, bad


def audit_layout_dxf(dxf_path: Optional[Path] = None,
                     preview_path: Optional[Path] = None) -> Dict[str, Any]:
    """对布局 DXF 做自动审计，返回 JSON 可序列化报告（全部检查项含 ok/detail）。"""
    dxf_file = Path(dxf_path) if dxf_path else DEFAULT_DXF
    preview_file = Path(preview_path) if preview_path else DEFAULT_PREVIEW
    checks = _CheckList()
    report: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "role": ROLE,
        "stage": "layout",
        "dxf": rel_path(dxf_file),
        "preview": rel_path(preview_file),
        "generated_at": utc_now(),
    }
    if not dxf_file.exists():
        checks.add("DXF-00", "dxf", "DXF file exists", False, str(dxf_file))
        passed, failed = checks.counts()
        report.update({"passed": passed, "failed": failed, "errors": failed, "checks": checks.items})
        return report

    report["dxf_bytes"] = dxf_file.stat().st_size
    report["dxf_sha256"] = sha256_file(dxf_file)
    try:
        doc = ezdxf.readfile(str(dxf_file))
    except Exception as exc:
        checks.add("DXF-00", "dxf", "DXF readable", False, str(exc))
        passed, failed = checks.counts()
        report.update({"passed": passed, "failed": failed, "errors": failed, "checks": checks.items})
        return report

    layout = build_layout_data()
    models = layout_to_models(layout)
    msp = list(doc.modelspace())
    primary = _primary_from_doc(doc)
    cats = primary["categories"]
    expected_sigs = _canonical_signatures(models)
    actual_sigs, bad_geom = _actual_signatures(primary)

    # ---------------- DXF 规范 ----------------
    version = doc.dxfversion
    insunits = int(doc.header.get("$INSUNITS", -1))
    measurement = int(doc.header.get("$MEASUREMENT", -1))
    checks.add("DXF-01", "dxf", "DXF R2010 / mm units / metric",
               version == "AC1024" and insunits == 4 and measurement == 1,
               f"version={version}, $INSUNITS={insunits}, $MEASUREMENT={measurement}")

    layer_errors: List[str] = []
    for name, spec in LAYER_SPECS.items():
        if not doc.layers.has_entry(name):
            layer_errors.append(f"{name}:missing")
            continue
        layer = doc.layers.get(name)
        rgb = tuple(layer.rgb) if layer.rgb is not None else None
        actual_lt = str(layer.dxf.linetype).upper()
        if layer.color != spec["aci"]:
            layer_errors.append(f"{name}:aci={layer.color}")
        if rgb != tuple(spec["rgb"]):
            layer_errors.append(f"{name}:rgb={rgb}")
        if int(layer.dxf.lineweight) != int(spec["lineweight"]):
            layer_errors.append(f"{name}:lw={layer.dxf.lineweight}")
        if actual_lt != spec["linetype"]:
            layer_errors.append(f"{name}:lt={actual_lt}")
        if not doc.linetypes.has_entry(spec["linetype"]):
            layer_errors.append(f"{name}:linetype_undefined={spec['linetype']}")
    checks.add("DXF-02", "dxf", "13 protocol layers match GB/T layer/linetype/lineweight spec",
               not layer_errors, f"layers={len(LAYER_SPECS)}, errors={layer_errors[:6]}")

    used_layers = sorted({str(e.dxf.layer) for e in msp})
    stray_layers = sorted(set(used_layers) - set(LAYER_SPECS))
    bad_linetype_refs = []
    for e in msp:
        lt = str(e.dxf.linetype)
        if lt.upper() != "BYLAYER" and not doc.linetypes.has_entry(lt):
            bad_linetype_refs.append(f"{e.dxftype()}:{lt}")
    checks.add("DXF-03", "dxf", "Entities use only protocol layers and valid linetypes",
               not stray_layers and not bad_linetype_refs,
               f"stray={stray_layers}, bad_linetypes={bad_linetype_refs[:5]}")

    xdata_entities = [e for e in msp if get_entity_xdata(e, APP_ID)]
    primary_total = sum(len(v) for v in cats.values())
    xdata_structure_ok = (bool(doc.appids.has_entry(APP_ID)) and len(xdata_entities) == 66 and
                          primary_total == 66 and not primary["missing_xdata"] and
                          not primary["wrong_entity"] and not primary["duplicates"] and
                          not primary["unknown_xdata"])
    checks.add("DXF-04", "dxf", "APPID FACTORY_A registered; 66 domain entities carry complete XDATA",
               xdata_structure_ok,
               f"appid={doc.appids.has_entry(APP_ID)}, xdata_entities={len(xdata_entities)}, "
               f"primary={primary_total}, missing={len(primary['missing_xdata'])}, "
               f"wrong={len(primary['wrong_entity'])}, dup={len(primary['duplicates'])}")

    layer_entity_counts: Dict[str, int] = {}
    for e in msp:
        layer = str(e.dxf.layer)
        layer_entity_counts[layer] = layer_entity_counts.get(layer, 0) + 1
    count_errors: List[str] = []
    for layer, (entity_kind, expected_count) in LAYER_ENTITY_SPECS.items():
        actual_n = layer_entity_counts.get(layer, 0)
        if actual_n != expected_count:
            count_errors.append(f"{layer}={actual_n} (expected {expected_count})")
        if len(cats.get(entity_kind, {})) != expected_count:
            count_errors.append(f"XDATA {entity_kind}={len(cats.get(entity_kind, {}))} "
                                f"(expected {expected_count})")
    checks.add("DXF-05", "dxf", "Domain inventory: 7 machines / 21 sensors / 7 obstacles / 13 tasks / "
               "2 ports / 7 safety zones / 3 aisles / 6 walls",
               not count_errors and not bad_geom,
               f"errors={count_errors or bad_geom}, primary_xdata={primary_total}")

    matched = 0
    total_expected = 0
    geom_mismatches: List[str] = []
    for kind, exp in expected_sigs.items():
        total_expected += len(exp)
        act = actual_sigs.get(kind, {})
        for eid, sig in exp.items():
            if act.get(eid) == sig:
                matched += 1
            else:
                geom_mismatches.append(f"{kind}:{eid}")
        for eid in sorted(set(act) - set(exp)):
            geom_mismatches.append(f"{kind}:{eid}:unexpected")
    checks.add("DXF-06", "dxf", "DXF geometry equals layout_generator.build_layout_data() "
               "(canonical layout source)",
               matched == total_expected and not geom_mismatches,
               f"matched={matched}/{total_expected}, mismatches={geom_mismatches[:8]}")

    x_checked, x_ok, x_bad = _xdata_consistency(primary)
    checks.add("DXF-07", "dxf", "XDATA geometry, thresholds and load limits agree with DXF entities and rules",
               x_checked >= 66 and x_ok == x_checked and not x_bad,
               f"checked={x_checked}, consistent={x_ok}, errors={x_bad[:8]}")

    style_ok = False
    style_font = ""
    if doc.styles.has_entry(TEXT_STYLE_NAME):
        style_font = str(doc.styles.get(TEXT_STYLE_NAME).dxf.font)
        style_ok = style_font.lower() == TEXT_FONT_FILE.lower()
    text_records = _text_records(doc)
    style_bad = [t["text"] for t in text_records if t["style"] != TEXT_STYLE_NAME]
    checks.add("DXF-08", "dxf", "Standard text style uses simfang.ttf; all TEXT use Standard style",
               style_ok and not style_bad,
               f"font={style_font}, non_standard={style_bad[:5]}")

    heights = sorted({t["height_paper_mm"] for t in text_records})
    height_bad = [t["text"] for t in text_records
                  if not any(abs(t["height_paper_mm"] - h) <= 1e-3 for h in TEXT_HEIGHT_SERIES_MM)
                  or t["height_paper_mm"] < TEXT_MIN_HEIGHT_MM - 1e-6]
    checks.add("DXF-09", "dxf", "GB/T 14691 preferred text heights (paper mm), minimum 1.8 mm",
               bool(text_records) and not height_bad,
               f"heights_mm={heights}, invalid={height_bad[:5]}")

    try:
        auditor = doc.audit()
        audit_errors = [str(e) for e in auditor.errors]
    except Exception as exc:
        audit_errors = [f"exception: {exc}"]
    checks.add("DXF-10", "dxf", "ezdxf structural audit reports 0 errors",
               len(audit_errors) == 0, f"errors={len(audit_errors)} {audit_errors[:3]}")

    # ---------------- 图框 / 标题栏 / 文字 ----------------
    frame_ents = [e for e in msp if str(e.dxf.layer) == "A-FRAME"]
    frame_boxes = []
    for e in frame_ents:
        bb = _paper_bbox_of_entities([e])
        if bb:
            frame_boxes.append(bb)
    frame_boxes.sort(key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)
    inner_frame = INNER_FRAME_PAPER_MM
    frame_ok = (len(frame_ents) == 2 and len(frame_boxes) == 2 and
                all(abs(a - b) <= 0.01 for a, b in zip(frame_boxes[0], (0.0, 0.0, PAPER_WIDTH_MM, PAPER_HEIGHT_MM))) and
                all(abs(a - b) <= 0.01 for a, b in zip(frame_boxes[1], inner_frame)))
    margins = dict(
        left=round(inner_frame[0] - 0.0, 3),
        bottom=round(inner_frame[1] - 0.0, 3),
        right=round(PAPER_WIDTH_MM - inner_frame[2], 3),
        top=round(PAPER_HEIGHT_MM - inner_frame[3], 3),
    )
    frame_ok = frame_ok and all(abs(margins[k] - FRAME_MARGINS_MM[k]) <= 0.01 for k in margins)
    checks.add("FRM-01", "frame", "A4 297x210 mm landscape frame; margins left 25 mm, others 5 mm (GB/T 14689)",
               frame_ok, f"boxes={[[round(v, 2) for v in b] for b in frame_boxes]}, margins={margins}")

    title_ents = [e for e in msp if str(e.dxf.layer) == "A-TITLE"]
    title_polys = []
    for e in title_ents:
        if e.dxftype() == "LWPOLYLINE":
            bb = _paper_bbox_of_entities([e])
            if bb:
                title_polys.append(bb)
    title_polys.sort(key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)
    title_bbox = title_polys[0] if title_polys else (0.0, 0.0, 0.0, 0.0)
    title_ok = (len(title_polys) >= 1 and
                all(abs(a - b) <= 0.01 for a, b in zip(title_bbox, TITLE_BLOCK_PAPER_MM)) and
                abs((title_bbox[2] - title_bbox[0]) - 180.0) <= 0.01 and
                abs((title_bbox[3] - title_bbox[1]) - 56.0) <= 0.01 and
                abs(title_bbox[2] - inner_frame[2]) <= 0.01 and
                abs(title_bbox[1] - inner_frame[1]) <= 0.01)
    checks.add("FRM-02", "frame", "Title block 180x56 mm at bottom-right of inner frame (GB/T 10609.1)",
               title_ok, f"title_bbox_paper_mm={[round(v, 3) for v in title_bbox]}")

    title_texts = [t for t in text_records if t["layer"] == "A-TITLE"]
    required_title_texts = [
        "数字孪生工厂布局图", "FACTORY LAYOUT", "STAGE: LAYOUT", "项目 PROJECT", "数字孪生工厂",
        "图号 DRAWING NO.", "A-LAYOUT-01", "比例 SCALE", "1:50", "图幅 SHEET", "A4",
        "设计 DESIGN", "成员A", "审核 CHECK", "待审", "版本 REV", "1.0", "日期 DATE", "2026-12-27",
    ]
    present_title = {t["text"] for t in title_texts}
    missing_title_texts = [s for s in required_title_texts if s not in present_title]
    title_texts_outside = [t["text"] for t in title_texts if not _in_bbox(t["bbox_paper_mm"], title_bbox, 0.02)]
    checks.add("FRM-03", "frame", "Title block contains title, drawing no., scale, sheet, project, sign-off, rev, date",
               not missing_title_texts and not title_texts_outside and len(title_texts) >= len(required_title_texts),
               f"texts={len(title_texts)}, missing={missing_title_texts}, outside={title_texts_outside}")

    table_ents = [e for e in msp if str(e.dxf.layer) == "A-TABLE"]
    table_boxes = [bb for bb in (_paper_bbox_of_entities([e]) for e in table_ents) if bb]
    table_union = None
    if table_boxes:
        table_union = (min(b[0] for b in table_boxes), min(b[1] for b in table_boxes),
                       max(b[2] for b in table_boxes), max(b[3] for b in table_boxes))
    factory_paper = (model_to_paper(0.0, 0.0)[0], model_to_paper(0.0, 0.0)[1],
                     model_to_paper(FACTORY_WIDTH_MM, FACTORY_HEIGHT_MM)[0],
                     model_to_paper(FACTORY_WIDTH_MM, FACTORY_HEIGHT_MM)[1])
    panel_ok = (table_union is not None and len(table_ents) >= 20 and
                _in_bbox(table_union, PANEL_PAPER_BOUNDS_MM, 0.05) and
                _in_bbox(PANEL_PAPER_BOUNDS_MM, table_union, 0.05) and
                not _bbox_overlap_2d(table_union, title_bbox) and
                not _bbox_overlap_2d(table_union, factory_paper))
    checks.add("FRM-04", "frame", "Right-side data panel/table block lies inside frame, clear of title block and layout",
               panel_ok,
               f"entities={len(table_ents)}, union_paper_mm={[round(v, 2) for v in table_union] if table_union else None}")

    outside_frame = []
    for t in text_records:
        if not _in_bbox(t["bbox_paper_mm"], inner_frame, 0.01):
            outside_frame.append(t["text"])
    checks.add("FRM-05", "frame", "All TEXT bounding boxes lie inside inner frame",
               not outside_frame and len(text_records) > 0,
               f"texts={len(text_records)}, outside={outside_frame[:6]}")

    overlaps: List[Tuple[str, str]] = []
    for i in range(len(text_records)):
        bi = text_records[i]["bbox_paper_mm"]
        for j in range(i + 1, len(text_records)):
            bj = text_records[j]["bbox_paper_mm"]
            if _bbox_overlap_2d(bi, bj, tol=1e-6):
                overlaps.append((text_records[i]["text"], text_records[j]["text"]))
    checks.add("FRM-06", "frame", "No overlap among all TEXT/TITLE/TABLE/LABEL bounding boxes (conservative width)",
               len(overlaps) == 0, f"texts={len(text_records)}, overlaps={len(overlaps)} {overlaps[:4]}")

    dim_texts = [t for t in text_records if t["layer"] == "A-DIM"]
    dim_values = {t["text"] for t in dim_texts}
    dim_count = sum(1 for e in msp if str(e.dxf.layer) == "A-DIM" and e.dxftype() == "LINE")
    checks.add("FRM-07", "frame", "Overall dimensions 7000 and 6000 annotated on A-DIM",
               {"7000", "6000"} <= dim_values and dim_count >= 6,
               f"texts={sorted(dim_values)}, dim_lines={dim_count}")

    report["metrics"] = {
        "entity_count": len(msp),
        "dxf_version": version,
        "insunits": insunits,
        "layers_protocol": len(LAYER_SPECS),
        "layers_used": used_layers,
        "domain_entity_count": primary_total,
        "xdata_entity_count": len(xdata_entities),
        "counts": {k: len(v) for k, v in sorted(cats.items())},
        "text_count": len(text_records),
        "text_heights_mm": heights,
        "text_overlap_pairs": len(overlaps),
        "title_bbox_paper_mm": [round(v, 3) for v in title_bbox],
        "table_union_paper_mm": [round(v, 3) for v in table_union] if table_union else None,
        "factory_paper_mm": [round(v, 3) for v in factory_paper],
        "frame_margins_mm": margins,
    }

    # ---------------- 平面几何 / 安全 / 空间关联校核 ----------------
    machines = models.machine_map()
    sensors = models.sensor_map()
    obstacles = models.obstacle_map()
    tasks = models.task_map()
    ports = models.port_map()
    zones = models.zone_map()
    aisles = models.aisle_map()
    interior = INTERIOR_BOUNDS_MM

    def obstacle_overlap(a: Obstacle, b: Obstacle) -> bool:
        if a.shape == "circle" and b.shape == "circle":
            return circle_circle_overlap(a.center, a.radius_mm, b.center, b.radius_mm)  # type: ignore[arg-type]
        if a.shape == "circle" and b.shape == "rect":
            return circle_rect_overlap(a.center, a.radius_mm, b.rect)  # type: ignore[arg-type]
        if a.shape == "rect" and b.shape == "circle":
            return circle_rect_overlap(b.center, b.radius_mm, a.rect)  # type: ignore[arg-type]
        return rects_overlap(a.rect, b.rect)  # type: ignore[arg-type]

    def obstacle_rect_overlap(o: Obstacle, rect: Sequence[float]) -> bool:
        if o.shape == "circle":
            return circle_rect_overlap(o.center, o.radius_mm, rect)  # type: ignore[arg-type]
        return rects_overlap(o.rect, rect)  # type: ignore[arg-type]

    def obstacle_circle_overlap(o: Obstacle, center: Sequence[float], radius: float) -> bool:
        if o.shape == "circle":
            return circle_circle_overlap(o.center, o.radius_mm, center, radius)  # type: ignore[arg-type]
        return circle_rect_overlap(center, radius, o.rect)  # type: ignore[arg-type]

    def point_obstacle_edge_distance(p: Sequence[float], o: Obstacle) -> float:
        if o.shape == "circle":
            return point_circle_edge_distance(p, o.center, o.radius_mm)  # type: ignore[arg-type]
        rect = o.rect
        if rect_inside((p[0], p[1], p[0], p[1]), rect):   # type: ignore[arg-type]
            return -min(p[0] - rect[0], rect[2] - p[0], p[1] - rect[1], rect[3] - p[1])  # type: ignore[index]
        return point_rect_distance(p, rect)               # type: ignore[arg-type]

    # GEO-01 厂房外廓与墙体
    wall_list = models.walls
    wu = (min(w.rect[0] for w in wall_list), min(w.rect[1] for w in wall_list),
          max(w.rect[2] for w in wall_list), max(w.rect[3] for w in wall_list))
    wall_overlap = any(rects_overlap(a.rect, b.rect) for i, a in enumerate(wall_list)
                       for b in wall_list[i + 1:])
    thickness_ok = all(min(w.rect[2] - w.rect[0], w.rect[3] - w.rect[1]) == WALL_THICKNESS_MM
                       for w in wall_list)
    left_walls = sorted([w.rect for w in wall_list if w.rect[0] == 0.0 and w.rect[2] == WALL_THICKNESS_MM],
                        key=lambda r: r[1])
    right_walls = sorted([w.rect for w in wall_list if w.rect[0] == FACTORY_WIDTH_MM - WALL_THICKNESS_MM
                          and w.rect[2] == FACTORY_WIDTH_MM], key=lambda r: r[1])
    opening_ok = (len(left_walls) == 2 and len(right_walls) == 2 and
                  left_walls[0][3] == LOADING_OPENING_Y_MM[0] and left_walls[1][1] == LOADING_OPENING_Y_MM[1] and
                  right_walls[0][3] == LOADING_OPENING_Y_MM[0] and right_walls[1][1] == LOADING_OPENING_Y_MM[1] and
                  all(_in_bbox(w.rect, (-1e-6, -1e-6, FACTORY_WIDTH_MM + 1e-6, FACTORY_HEIGHT_MM + 1e-6), 1e-6)
                      for w in wall_list))
    checks.add("GEO-01", "layout", "Facility envelope 7000x6000 mm, 6 wall segments (150 mm), loading openings y=2500..3500",
               len(wall_list) == 6 and _rect_sig(wu) == (0.0, 0.0, 7000.0, 6000.0) and
               not wall_overlap and thickness_ok and opening_ok,
               f"walls={len(wall_list)}, bbox={_rect_sig(wu)}, overlap={wall_overlap}, opening_ok={opening_ok}")

    # GEO-02 机器
    machine_list = models.machines
    m_bad = [m.id for m in machine_list if not rect_inside(m.rect, interior)]
    m_overlap = [(a.id, b.id) for i, a in enumerate(machine_list) for b in machine_list[i + 1:]
                 if rects_overlap(a.rect, b.rect)]
    checks.add("GEO-02", "layout", "7 machines inside interior and pairwise non-overlapping",
               len(machine_list) == 7 and not m_bad and not m_overlap,
               f"machines={len(machine_list)}, outside={m_bad}, overlaps={m_overlap}")

    # GEO-03 障碍物
    obstacle_list = models.obstacles
    o_bad = [o.id for o in obstacle_list if not rect_inside(o.bbox, interior)]
    o_overlap = [(a.id, b.id) for i, a in enumerate(obstacle_list) for b in obstacle_list[i + 1:]
                 if obstacle_overlap(a, b)]
    checks.add("GEO-03", "layout", "7 obstacles inside interior, valid geometry, pairwise non-overlapping",
               len(obstacle_list) == 7 and not o_bad and not o_overlap,
               f"obstacles={len(obstacle_list)}, outside={o_bad}, overlaps={o_overlap}")

    # GEO-04 机器 vs 障碍物
    mo_pairs = [(m.id, o.id) for m in machine_list for o in obstacle_list
                if obstacle_rect_overlap(o, m.rect)]
    checks.add("GEO-04", "layout", "Machines and obstacles do not overlap (7x7 pairs checked)",
               not mo_pairs, f"pairs=49, overlapping={mo_pairs}")

    # GEO-05 装载口
    port_list = models.loading_ports
    p_bad = [p.id for p in port_list if not rect_inside(p.rect, interior)]
    p_in = [p for p in port_list if p.type == "inbound"]
    p_out = [p for p in port_list if p.type == "outbound"]
    p_align = (len(p_in) == 1 and len(p_out) == 1 and
               p_in[0].rect[0] == WALL_THICKNESS_MM and p_in[0].rect[2] == 1050.0 and
               p_out[0].rect[0] == 5950.0 and p_out[0].rect[2] == FACTORY_WIDTH_MM - WALL_THICKNESS_MM and
               p_in[0].rect[1] == LOADING_OPENING_Y_MM[0] and p_in[0].rect[3] == LOADING_OPENING_Y_MM[1] and
               p_out[0].rect[1] == LOADING_OPENING_Y_MM[0] and p_out[0].rect[3] == LOADING_OPENING_Y_MM[1])
    p_overlap = [(a.id, b.id) for i, a in enumerate(port_list) for b in port_list[i + 1:]
                 if rects_overlap(a.rect, b.rect)]
    p_overlap += [(p.id, m.id) for p in port_list for m in machine_list if rects_overlap(p.rect, m.rect)]
    p_overlap += [(p.id, o.id) for p in port_list for o in obstacle_list if obstacle_rect_overlap(o, p.rect)]
    p_overlap += [(p.id, z.id) for p in port_list for z in models.safety_zones if rects_overlap(p.rect, z.rect)]
    checks.add("GEO-05", "layout", "2 loading ports align with wall openings, inside interior, clear of machines/obstacles/zones",
               len(port_list) == 2 and not p_bad and p_align and not p_overlap,
               f"ports={len(port_list)}, aligned={p_align}, overlaps={p_overlap}")

    # GEO-06 安全区
    zone_list = models.safety_zones
    z_by_machine = {z.machine_id: z for z in zone_list}
    z_bad: List[str] = []
    for z in zone_list:
        if not rect_inside(z.rect, interior):
            z_bad.append(f"{z.id}:outside")
        m = machines.get(z.machine_id)
        if m is None:
            z_bad.append(f"{z.id}:unknown_machine")
            continue
        touches_front = ((abs(z.rect[3] - m.rect[1]) <= 1e-9 and z.rect[2] > m.rect[0] and z.rect[0] < m.rect[2]) or
                         (abs(z.rect[1] - m.rect[3]) <= 1e-9 and z.rect[2] > m.rect[0] and z.rect[0] < m.rect[2]))
        if not touches_front:
            z_bad.append(f"{z.id}:not_attached")
        if rects_overlap(z.rect, m.rect):
            z_bad.append(f"{z.id}:overlaps_machine")
    z_pairs = [(a.id, b.id) for i, a in enumerate(zone_list) for b in zone_list[i + 1:]
               if rects_overlap(a.rect, b.rect)]
    z_obs = [(z.id, o.id) for z in zone_list for o in obstacle_list if obstacle_rect_overlap(o, z.rect)]
    z_ports = [(z.id, p.id) for z in zone_list for p in port_list if rects_overlap(z.rect, p.rect)]
    z_aisles = [(z.id, a.id) for z in zone_list for a in models.aisles if rects_overlap(z.rect, a.rect)]
    z_tasks = [(z.id, t.id) for z in zone_list for t in models.task_points
               if circle_rect_overlap(t.position, t.radius_mm, z.rect)]
    checks.add("GEO-06", "layout", "7 safety zones: one per machine, attached to machine front, clear of obstacles/ports/aisles/tasks",
               len(zone_list) == 7 and len(z_by_machine) == 7 and set(z_by_machine) == set(machines) and
               not z_bad and not z_pairs and not z_obs and not z_ports and not z_aisles and not z_tasks,
               f"zones={len(zone_list)}, issues={z_bad}, overlaps={{zones:{z_pairs}, obst:{z_obs}, ports:{z_ports}, "
               f"aisles:{z_aisles}, tasks:{z_tasks}}}")

    # GEO-07 通道
    aisle_list = models.aisles
    # 三条通道均沿 x 向通行，通行净宽取 y 向尺寸（主通道 1500；门洞接驳通道 1000）
    a_bad = [a.id for a in aisle_list if not rect_inside(a.rect, interior) or
             (a.rect[3] - a.rect[1]) < MIN_AISLE_WIDTH_MM]
    a_overlap = [(a.id, b.id) for i, a in enumerate(aisle_list) for b in aisle_list[i + 1:]
                 if rects_overlap(a.rect, b.rect)]

    def _touches(a: Sequence[float], b: Sequence[float], tol: float = 1e-6) -> bool:
        ox = min(a[2], b[2]) - max(a[0], b[0])
        oy = min(a[3], b[3]) - max(a[1], b[1])
        return ((abs(ox) <= tol and oy > tol) or (abs(oy) <= tol and ox > tol))

    aw, am, ae = aisles.get("AISLE_WEST"), aisles.get("AISLE_MAIN"), aisles.get("AISLE_EAST")
    aisle_connected = (aw is not None and am is not None and ae is not None and
                       _touches(aw.rect, am.rect) and _touches(am.rect, ae.rect))
    a_blocked = [(a.id, m.id) for a in aisle_list for m in machine_list if rects_overlap(a.rect, m.rect)]
    a_blocked += [(a.id, z.id) for a in aisle_list for z in zone_list if rects_overlap(a.rect, z.rect)]
    main_w = (am.rect[3] - am.rect[1]) if am else 0.0
    checks.add("GEO-07", "layout", "3 connected aisles: passage width >=1000 mm (main aisle 1500 mm, door approaches 1000 mm), clear of machines/safety zones",
               len(aisle_list) == 3 and not a_bad and not a_overlap and aisle_connected and not a_blocked and
               abs(main_w - 1500.0) <= 1e-9,
               f"aisles={len(aisle_list)}, az_bad={a_bad}, overlaps={a_overlap}, connected={aisle_connected}, "
               f"blocked={a_blocked}, main_width={main_w}")

    # GEO-08 任务点
    task_list = models.task_points
    t_out: List[str] = []
    t_not_in_aisle: List[str] = []
    for t in task_list:
        circle_box = (t.position[0] - t.radius_mm, t.position[1] - t.radius_mm,
                      t.position[0] + t.radius_mm, t.position[1] + t.radius_mm)
        if not rect_inside(circle_box, interior):
            t_out.append(t.id)
        if not any(rect_inside(circle_box, a.rect) for a in models.aisles):
            t_not_in_aisle.append(t.id)
    t_machines = [(t.id, m.id) for t in task_list for m in machine_list
                  if circle_rect_overlap(t.position, t.radius_mm, m.rect)]
    t_obstacles = [(t.id, o.id) for t in task_list for o in obstacle_list
                   if obstacle_circle_overlap(o, t.position, t.radius_mm)]
    t_zones = [(t.id, z.id) for t in task_list for z in zone_list
               if circle_rect_overlap(t.position, t.radius_mm, z.rect)]
    t_pairs = [(a.id, b.id) for i, a in enumerate(task_list) for b in task_list[i + 1:]
               if circle_circle_overlap(a.position, a.radius_mm, b.position, b.radius_mm)]
    checks.add("GEO-08", "layout", "13 task markers fully inside aisles/interior, clear of machines/obstacles/safety zones/each other",
               len(task_list) == 13 and not t_out and not t_not_in_aisle and not t_machines and
               not t_obstacles and not t_zones and not t_pairs,
               f"tasks={len(task_list)}, outside={t_out}, not_in_aisle={t_not_in_aisle}, "
               f"overlaps={{machines:{t_machines}, obst:{t_obstacles}, zones:{t_zones}, tasks:{t_pairs}}}")

    # GEO-09 任务点-安全区净距
    zone_clearances = [(t.id, z.id, point_rect_edge_distance(t.position, z.rect))
                       for t in task_list for z in zone_list]
    min_zone = min(zone_clearances, key=lambda v: v[2])
    checks.add("GEO-09", "layout", f"Task center to safety-zone clearance >= {MIN_TASK_SAFETY_ZONE_CLEARANCE_MM:.0f} mm",
               min_zone[2] >= MIN_TASK_SAFETY_ZONE_CLEARANCE_MM - 1e-9,
               f"min={min_zone[2]:.1f} mm ({min_zone[0]} vs {min_zone[1]})")

    # GEO-10 任务点-障碍物净距
    obs_clearances = [(t.id, o.id, point_obstacle_edge_distance(t.position, o))
                      for t in task_list for o in obstacle_list]
    min_obs = min(obs_clearances, key=lambda v: v[2])
    checks.add("GEO-10", "layout", f"Task center to obstacle edge clearance >= {MIN_TASK_OBSTACLE_CLEARANCE_MM:.0f} mm",
               min_obs[2] >= MIN_TASK_OBSTACLE_CLEARANCE_MM - 1e-9,
               f"min={min_obs[2]:.1f} mm ({min_obs[0]} vs {min_obs[1]})")

    # GEO-11 装卸任务与装载口互指
    load_tasks = [t for t in task_list if t.kind in ("loading_in", "loading_out")]
    load_issues: List[str] = []
    for p in port_list:
        t = tasks.get(p.task_point_id)
        if t is None:
            load_issues.append(f"{p.id}:missing_task")
            continue
        expected_kind = "loading_in" if p.type == "inbound" else "loading_out"
        if t.kind != expected_kind or t.target_id != p.id:
            load_issues.append(f"{p.id}:link_mismatch")
        if not rect_inside((t.position[0] - t.radius_mm, t.position[1] - t.radius_mm,
                            t.position[0] + t.radius_mm, t.position[1] + t.radius_mm), p.rect):
            load_issues.append(f"{p.id}:task_marker_outside_port")
    checks.add("GEO-11", "layout", "Loading tasks TP_08/TP_09 lie inside LOAD_IN/LOAD_OUT and cross-reference ports",
               len(load_tasks) == 2 and len(port_list) == 2 and not load_issues,
               f"loading_tasks={[t.id for t in load_tasks]}, issues={load_issues}")

    # GEO-12 传感器布置与无重叠
    sensor_list = models.sensors
    s_bad: List[str] = []
    for s in sensor_list:
        box = (s.position[0] - s.radius_mm, s.position[1] - s.radius_mm,
               s.position[0] + s.radius_mm, s.position[1] + s.radius_mm)
        if not rect_inside(box, interior):
            s_bad.append(f"{s.id}:outside")
        if any(circle_rect_overlap(s.position, s.radius_mm, m.rect) for m in machine_list):
            s_bad.append(f"{s.id}:machine_overlap")
        if any(obstacle_circle_overlap(o, s.position, s.radius_mm) for o in obstacle_list):
            s_bad.append(f"{s.id}:obstacle_overlap")
        if any(circle_rect_overlap(s.position, s.radius_mm, z.rect) for z in zone_list):
            s_bad.append(f"{s.id}:zone_overlap")
        if any(circle_circle_overlap(s.position, s.radius_mm, t.position, t.radius_mm) for t in task_list):
            s_bad.append(f"{s.id}:task_overlap")
    s_pairs = [(a.id, b.id) for i, a in enumerate(sensor_list) for b in sensor_list[i + 1:]
               if circle_circle_overlap(a.position, a.radius_mm, b.position, b.radius_mm)]
    checks.add("GEO-12", "layout", "21 sensors: inside interior, clear of machines/obstacles/zones/tasks and each other, 3 per machine",
               len(sensor_list) == 21 and not s_bad and not s_pairs and
               all(len(ids) == 3 for ids in models.machine_sensor_ids().values()),
               f"sensors={len(sensor_list)}, issues={s_bad}, overlaps={s_pairs}")

    # GEO-13 传感器-机台空间关联 21/21
    sensor_links = []
    assoc_verified = 0
    for s in sorted(sensor_list, key=lambda item: item.id):
        nearest_id, nearest_center_dist = min(((m.id, point_rect_distance(s.position, m.rect)) for m in machine_list),
                                              key=lambda kv: (kv[1], kv[0]))
        nearest_boundary_dist = max(0.0, nearest_center_dist - s.radius_mm)
        ok = nearest_id == s.machine_id
        assoc_verified += int(ok)
        sensor_links.append({
            "sensor_id": s.id, "xdata_machine_id": s.machine_id,
            "nearest_machine_id": nearest_id, "center_distance_mm": round(nearest_center_dist, 3),
            "boundary_distance_mm": round(nearest_boundary_dist, 3), "ok": ok,
        })
    all_dist_45 = all(abs(link["boundary_distance_mm"] - (SENSOR_MOUNT_OFFSET_MM - SENSOR_RADIUS_MM)) <= 1e-6
                      for link in sensor_links)
    checks.add("GEO-13", "layout", "Sensor-machine spatial association 21/21 by nearest machine boundary distance",
               assoc_verified == 21 and all_dist_45 and len(sensor_links) == 21,
               f"verified={assoc_verified}/21, boundary_distance_mm=45.0, mismatches="
               f"{[l['sensor_id'] for l in sensor_links if not l['ok']]}")

    # GEO-14 机台覆盖 + 服务任务目标机台为最近机台
    mach_sensor_ids = models.machine_sensor_ids()
    mach_task_ids = models.machine_task_ids()
    coverage = {m.id: (len(mach_sensor_ids.get(m.id, [])), len(mach_task_ids.get(m.id, [])))
                for m in machine_list}
    coverage_ok = all(v == (3, 1) for v in coverage.values()) and len(coverage) == 7
    target_issues: List[str] = []
    for t in task_list:
        if t.kind != "machine_service":
            continue
        nearest_id, _d = min(((m.id, point_rect_distance(t.position, m.rect)) for m in machine_list),
                             key=lambda kv: (kv[1], kv[0]))
        if nearest_id != t.target_id:
            target_issues.append(f"{t.id}:{nearest_id}!={t.target_id}")
    checks.add("GEO-14", "layout", "Each machine has 3 sensors + 1 service task; all 7 service tasks target their nearest machine",
               coverage_ok and not target_issues,
               f"coverage={{machine:(sensors,tasks)}}={coverage}, target_issues={target_issues}")

    report["metrics"].update({
        "association": {"sensor_verified": assoc_verified, "sensor_total": len(sensor_links),
                        "sensor_links": sensor_links},
        "min_task_safety_zone_clearance_mm": round(min_zone[2], 3),
        "min_task_obstacle_clearance_mm": round(min_obs[2], 3),
        "machine_coverage": coverage,
    })

    # ---------------- 渲染输出检查 ----------------
    png_size = None
    png_format = None
    unique_colors = 0
    render_ok = False
    try:
        from PIL import Image
        with Image.open(preview_file) as im:
            png_format = im.format
            png_size = list(im.size)
            unique_colors = len(im.convert("RGB").resize((128, 90)).getcolors(maxcolors=100000) or [])
        render_ok = (png_format == "PNG" and png_size is not None and png_size[0] > png_size[1] and
                     2000 <= png_size[0] <= 3200 and 1400 <= png_size[1] <= 2400)
    except Exception:
        render_ok = False
    checks.add("REN-01", "render", "Preview PNG rendered from DXF exists with landscape A4 aspect (~297:210), >=2000 px wide",
               render_ok, f"format={png_format}, size_px={png_size}, bytes={preview_file.stat().st_size if preview_file.exists() else 0}")
    content_ok = preview_file.exists() and preview_file.stat().st_size >= 50000 and unique_colors >= 20
    checks.add("REN-02", "render", "Preview PNG has non-trivial rendered content (file size and color variety)",
               content_ok, f"bytes={preview_file.stat().st_size if preview_file.exists() else 0}, "
                           f"colors_128x90={unique_colors}")
    if preview_file.exists():
        report["preview_sha256"] = sha256_file(preview_file)
        report["preview_bytes"] = preview_file.stat().st_size
        report["preview_size_px"] = png_size

    passed, failed = checks.counts()
    report.update({"passed": passed, "failed": failed, "errors": failed, "checks": checks.items})
    return report


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_stage_log(path: Path, report: Mapping[str, Any], extra_lines: Sequence[str] = ()) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines: List[str] = [
        "ROLE A / LAYOUT STAGE AUDIT LOG",
        f"generated_at : {report.get('generated_at', '')}",
        f"dxf          : {report.get('dxf', '')}",
        f"dxf_sha256   : {report.get('dxf_sha256', '')}",
        f"preview      : {report.get('preview', '')}",
        f"result       : {report.get('passed', 0)} passed / {report.get('failed', 0)} failed",
        "",
        "CHECKS:",
    ]
    for c in report.get("checks", []):
        detail = f"  {c['detail']}" if c.get("detail") else ""
        lines.append(f"[{'PASS' if c['ok'] else 'FAIL'}] {c['id']:<7} {c['label']}{detail}")
    if extra_lines:
        lines.extend(["", *extra_lines])
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def run_pipeline(out_dxf: Optional[Path] = None, preview: Optional[Path] = None,
                 audit_json: Optional[Path] = None, stage_log: Optional[Path] = None,
                 *, extract: bool = True, data_json: Optional[Path] = None,
                 extraction_audit: Optional[Path] = None,
                 dwg: Optional[Path] = None, dpi: int = 200,
                 nav_build_dir: Optional[Path] = None, build_nav: bool = True,
                 cad_audit: Optional[Path] = None) -> Tuple[int, Dict[str, Any]]:
    """一键执行：生成 DXF -> 渲染 -> 布局审计 -> 提取 factory_data -> 可选 DWG/导航栅格。"""
    out_dxf = Path(out_dxf) if out_dxf else DEFAULT_DXF
    preview = Path(preview) if preview else DEFAULT_PREVIEW
    audit_json = Path(audit_json) if audit_json else DEFAULT_AUDIT
    stage_log = Path(stage_log) if stage_log else DEFAULT_STAGE_LOG
    cad_audit_path = Path(cad_audit) if cad_audit else DEFAULT_CAD_AUDIT

    create_layout_dxf(out_dxf, reset_audit=True, cad_audit=cad_audit_path)
    render_layout_preview(out_dxf, preview, dpi=dpi)
    report = audit_layout_dxf(out_dxf, preview)
    _write_json(audit_json, report)

    extra_lines: List[str] = []
    extraction: Optional[Dict[str, Any]] = None
    dwg_entry: Optional[Dict[str, Any]] = None
    rc = 0 if report.get("failed", 1) == 0 else 1

    if rc == 0 and extract:
        from dxf_extractor import run_extraction
        extraction = run_extraction(
            dxf_path=out_dxf,
            output_path=Path(data_json) if data_json else DEFAULT_DATA,
            audit_path=Path(extraction_audit) if extraction_audit else DEFAULT_EXTRACTION_AUDIT,
            root=ROOT,
        )
        extra_lines.append(
            "EXTRACTION: {status} | passed={passed} failed={failed} | sensors={sv}/{st} | "
            "factory_data_sha256={sha}".format(
                status="PASS" if extraction.get("ok") else "FAIL",
                passed=extraction.get("passed", 0), failed=extraction.get("failed", 0),
                sv=extraction.get("sensor_verified", 0), st=extraction.get("sensor_total", 0),
                sha=extraction.get("factory_data_sha256", ""),
            )
        )
        if not extraction.get("ok"):
            rc = 1
    elif rc == 0:
        extra_lines.append("EXTRACTION: skipped (--no-extract)")

    # factory_data.json -> B/C/D 现有导航契约（Output_Data/build/factory/grid.npz + map_meta.json）
    nav_info: Optional[Dict[str, Any]] = None
    if rc == 0 and extract and build_nav and extraction and extraction.get("ok"):
        from factory_map_adapter import export_factory_grid
        data_file = Path(data_json) if data_json else DEFAULT_DATA
        nav_dir = Path(nav_build_dir) if nav_build_dir else DEFAULT_NAV_BUILD
        nav_meta = export_factory_grid(data_file, nav_dir)
        nav_info = {
            "build_dir": rel_path(nav_dir),
            "grid": rel_path(nav_dir / "grid.npz"),
            "meta": rel_path(nav_dir / "map_meta.json"),
            "preview": rel_path(nav_dir / "map_preview.png"),
            "shape": nav_meta.get("shape"),
            "free_ratio": nav_meta.get("free_ratio"),
            "pois": nav_meta.get("pois"),
        }
        extra_lines.append(
            "NAV GRID: PASS | dir={dir} | shape={shape} | free_ratio={ratio} | pois={pois}".format(
                dir=nav_info["build_dir"], shape=nav_meta.get("shape"),
                ratio=nav_meta.get("free_ratio"), pois=nav_meta.get("pois"),
            )
        )

    # 若默认 DWG 已存在但本次未显式 --dwg，自动刷新它，避免 DXF 更新后 DWG/审计过期。
    dwg_target = Path(dwg) if dwg is not None else (
        DEFAULT_DWG if out_dxf.resolve() == DEFAULT_DXF.resolve() and DEFAULT_DWG.exists() else None
    )
    if dwg_target is not None:
        gw = CadGateway(appid=APP_ID, audit_path=cad_audit_path)
        dwg_entry = gw.export_dwg(out_dxf, dwg_target, audit_path=cad_audit_path,
                                  reset_audit=False)
        # 导出未成功时不留下与当前 DXF/审计不一致的旧 DWG。
        if dwg_entry.get("status") != "exported" and dwg_target.exists():
            try:
                dwg_target.unlink()
                dwg_entry["detail"] = f"{dwg_entry.get('detail', '')}；已移除过期 DWG 以保持审计一致".strip("；")
            except OSError:
                pass
        extra_lines.append(
            "DWG EXPORT (optional): {status} | {out} | {detail}".format(
                status=dwg_entry.get("status"), out=dwg_entry.get("output_dwg"),
                detail=dwg_entry.get("detail", ""),
            )
        )

    _write_stage_log(stage_log, report, extra_lines)
    result = {"report": report, "extraction": extraction, "dwg": dwg_entry,
              "navigation": nav_info, "rc": rc}
    return rc, result


def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="角色 A：生成 7000x6000 工厂布局 DXF / 渲染 / 审计 / 数据提取")
    ap.add_argument("--out", default=str(DEFAULT_DXF), help="输出 DXF 路径")
    ap.add_argument("--preview", default=str(DEFAULT_PREVIEW), help="布局预览 PNG 路径")
    ap.add_argument("--audit", default=str(DEFAULT_AUDIT), help="布局阶段审计 JSON 路径")
    ap.add_argument("--cad-audit", default=str(DEFAULT_CAD_AUDIT), help="CAD 网关更新审计 JSON 路径")
    ap.add_argument("--stage-log", default=str(DEFAULT_STAGE_LOG), help="布局阶段文本日志路径")
    ap.add_argument("--no-extract", action="store_true", help="只做布局阶段，不调用 dxf_extractor")
    ap.add_argument("--data", default=str(DEFAULT_DATA), help="factory_data.json 输出路径")
    ap.add_argument("--extract-audit", default=str(DEFAULT_EXTRACTION_AUDIT),
                    help="数据提取审计 JSON 路径")
    ap.add_argument("--nav-build-dir", default=str(DEFAULT_NAV_BUILD),
                    help="导航兼容栅格输出目录（默认 Output_Data/build/factory；传空字符串跳过）")
    ap.add_argument("--dwg", nargs="?", const=str(DEFAULT_DWG), default=None,
                    help="可选：通过 AutoCAD COM 导出 DWG（可跟路径，默认 CAD_Models/factory_layout.dwg）；"
                         "默认 DWG 已存在时即使不带 --dwg 也会自动刷新以保持与 DXF/审计一致")
    ap.add_argument("--dpi", type=int, default=200, help="预览 PNG 分辨率（默认 200 dpi）")
    args = ap.parse_args(argv)

    rc, result = run_pipeline(
        Path(args.out), Path(args.preview), Path(args.audit), Path(args.stage_log),
        extract=not args.no_extract, data_json=Path(args.data), extraction_audit=Path(args.extract_audit),
        dwg=Path(args.dwg) if args.dwg else None, dpi=args.dpi,
        nav_build_dir=Path(args.nav_build_dir) if args.nav_build_dir else None,
        build_nav=bool(args.nav_build_dir),
        cad_audit=Path(args.cad_audit),
    )
    report = result["report"]
    print(f"Layout DXF: {report.get('dxf')} ({report.get('dxf_bytes', 0)} bytes) sha256={report.get('dxf_sha256', '')}")
    print(f"Preview   : {report.get('preview')} ({report.get('preview_size_px')}) sha256={report.get('preview_sha256', '')}")
    print(f"DXF audit : {report.get('passed', 0)} passed / {report.get('failed', 0)} failed -> {rel_path(Path(args.audit))}")
    for c in report.get("checks", []):
        if not c["ok"]:
            print(f"  [FAIL] {c['id']} {c['label']}  {c.get('detail', '')}")
    ex = result.get("extraction")
    if ex is not None:
        print(f"Extraction: passed={ex.get('passed')} failed={ex.get('failed')} "
              f"sensor_assoc={ex.get('sensor_verified')}/{ex.get('sensor_total')} "
              f"factory_data={ex.get('factory_data_path')} sha256={ex.get('factory_data_sha256')}")
        for c in ex.get("checks", []):
            if not c["ok"]:
                print(f"  [FAIL] {c['id']} {c['label']}  {c.get('detail', '')}")
    nav_info = result.get("navigation")
    if nav_info is not None:
        print(f"Nav grid  : {nav_info.get('grid')} shape={nav_info.get('shape')} "
              f"free_ratio={nav_info.get('free_ratio')} pois={nav_info.get('pois')}")
    dwg_info = result.get("dwg")
    if dwg_info is not None:
        print(f"Optional DWG: status={dwg_info.get('status')} path={dwg_info.get('output_dwg')} "
              f"detail={dwg_info.get('detail', '')}")
    print(f"Stage log : {rel_path(Path(args.stage_log))}")
    return int(result["rc"])


if __name__ == "__main__":
    raise SystemExit(main())



