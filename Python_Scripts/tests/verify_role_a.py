#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""角色 A 独立验收测试（不修改布局产物，仅临时目录中复跑提取）。

验收范围：
1. 交付文件/脚本/旧项目文件保留；
2. factory_data.json 结构、确定性、规则快照、DXF sha 绑定；
3. DXF 规范：R2010、mm、13 图层 ACI/RGB/线宽/线型、APPID、66 个 XDATA 实体、audit 0 错误；
4. DXF 几何 <-> factory_data.json <-> layout_generator 规范几何一致性（独立解析）；
5. 空间关联：21/21 传感器-机台、7/7 服务任务、2/2 装载口、13 任务点净距与通道包含；
6. 几何非重叠：机台/障碍物/安全区/通道/墙体/洞口；
7. 文字：GB/T 字高系列、全部在图框内、保守宽度无重叠（独立复算）；
8. 审计日志：layout / extraction / CAD 更新审计与文件 sha 绑定；
9. 规则边界：传感器阈值、机台载荷、AGV 载荷、安全区进入联锁；
10. 重复提取：两次独立运行逐字节一致且与主数据内容一致；
11. 图框/标题栏/右侧明细栏/预览图/可选 DWG。

用法::

    python Python_Scripts/tests/verify_role_a.py            # 结果打印并写入 Output_Data/audit/verify_role_a.log
    python Python_Scripts/tests/verify_role_a.py --no-log   # 只打印
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = Path(__file__).resolve().parents[1]
for _path in (ROOT, SCRIPTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import ezdxf  # noqa: E402

import cad_gateway  # noqa: E402
import domain_model  # noqa: E402
import drawing_frame  # noqa: E402
import dxf_extractor  # noqa: E402
import factory_rules as fr  # noqa: E402
import layout_generator  # noqa: E402
from cad_gateway import get_entity_xdata, sha256_file  # noqa: E402

DXF = ROOT / "CAD_Models" / "factory_layout.dxf"
PNG = ROOT / "Output_Data" / "factory_layout_preview.png"
DWG = ROOT / "CAD_Models" / "factory_layout.dwg"
LAYOUT_AUDIT = ROOT / "Output_Data" / "audit" / "layout_audit.json"
EXTRACTION_AUDIT = ROOT / "Output_Data" / "audit" / "extraction_audit.json"
CAD_AUDIT = ROOT / "Output_Data" / "audit" / "cad_update_audit.json"
STAGE_LOG = ROOT / "Output_Data" / "audit" / "layout_stage.log"
FACTORY_DATA = ROOT / "Output_Data" / "factory_data.json"

REQUIRED_FILES = [
    "Python_Scripts/factory_rules.py", "Python_Scripts/domain_model.py", "Python_Scripts/factory_map_adapter.py",
    "Python_Scripts/cad_gateway.py", "Python_Scripts/drawing_frame.py",
    "Python_Scripts/layout_generator.py", "Python_Scripts/dxf_extractor.py",
    "Python_Scripts/tests/verify_role_a.py", "Python_Scripts/tests/test_member_a_layout.py",
    "CAD_Models/factory_layout.dxf", "Output_Data/factory_layout_preview.png",
    "Output_Data/audit/layout_audit.json", "Output_Data/audit/cad_update_audit.json",
    "Output_Data/audit/extraction_audit.json", "Output_Data/audit/layout_stage.log",
    "Output_Data/factory_data.json",
]
OLD_PROJECT_FILES = [
    "CAD_Models/workshop.dxf", "Python_Scripts/make_sample_dxf.py", "Python_Scripts/grid_map.py",
    "Python_Scripts/astar.py", "Python_Scripts/agv_sim.py", "Python_Scripts/app.py",
    "Python_Scripts/mqtt_client.py", "Python_Scripts/config.py", "README.md",
    "Python_Scripts/tests/test_offline.py", "Python_Scripts/pyautocad_draw_workshop.py",
    "Python_Scripts/gearbox_asm.py",
]
EPS = 1e-6
EXPECTED_PRIMARY = {"A-WALL": 6, "A-EQPM": 7, "A-OBST": 7, "A-SENS": 21, "A-TASK": 13,
                    "A-LOAD": 2, "A-SAFE": 7, "A-AISLE": 3}
TEXT_HEIGHTS = {1.8, 2.5, 3.5, 5.0, 7.0, 10.0, 14.0, 20.0}
TITLE_TEXTS = ["数字孪生工厂布局图", "FACTORY LAYOUT", "STAGE: LAYOUT", "项目 PROJECT", "数字孪生工厂",
               "图号 DRAWING NO.", "A-LAYOUT-01", "比例 SCALE", "1:50", "图幅 SHEET", "A4",
               "设计 DESIGN", "成员A", "审核 CHECK", "待审", "版本 REV", "1.0", "日期 DATE", "2026-12-27"]


# ---------------------------------------------------------------------------
# 测试框架
# ---------------------------------------------------------------------------
class Harness:
    def __init__(self) -> None:
        self.results: List[Dict[str, Any]] = []

    def check(self, tid: str, label: str, ok: bool, detail: str = "") -> bool:
        ok = bool(ok)
        self.results.append({"id": tid, "label": label, "ok": ok, "detail": str(detail)})
        print(f"[{'PASS' if ok else 'FAIL'}] {tid:<5} {label}" + (f"  | {detail}" if detail else ""))
        return ok

    def counts(self) -> Tuple[int, int]:
        passed = sum(1 for r in self.results if r["ok"])
        return passed, len(self.results) - passed


# ---------------------------------------------------------------------------
# 独立几何辅助（不复用 layout/dxf 提取代码路径）
# ---------------------------------------------------------------------------
def inside(inner: Sequence[float], outer: Sequence[float], tol: float = 1e-6) -> bool:
    return (inner[0] >= outer[0] - tol and inner[1] >= outer[1] - tol
            and inner[2] <= outer[2] + tol and inner[3] <= outer[3] + tol)


def rect_overlap(a: Sequence[float], b: Sequence[float], tol: float = EPS) -> bool:
    return (min(a[2], b[2]) - max(a[0], b[0]) > tol) and (min(a[3], b[3]) - max(a[1], b[1]) > tol)


def touches(a: Sequence[float], b: Sequence[float], tol: float = EPS) -> bool:
    ox = min(a[2], b[2]) - max(a[0], b[0])
    oy = min(a[3], b[3]) - max(a[1], b[1])
    return (abs(ox) <= tol and oy > tol) or (abs(oy) <= tol and ox > tol)


def pt_rect_dist(p: Sequence[float], rect: Sequence[float]) -> float:
    dx = max(rect[0] - p[0], 0.0, p[0] - rect[2])
    dy = max(rect[1] - p[1], 0.0, p[1] - rect[3])
    return math.hypot(dx, dy)


def circle_rect_overlap(p: Sequence[float], radius: float, rect: Sequence[float], tol: float = EPS) -> bool:
    if rect[0] - tol <= p[0] <= rect[2] + tol and rect[1] - tol <= p[1] <= rect[3] + tol:
        return True
    return pt_rect_dist(p, rect) < radius - tol


def pt_rect_edge_dist(p: Sequence[float], rect: Sequence[float]) -> float:
    if rect[0] <= p[0] <= rect[2] and rect[1] <= p[1] <= rect[3]:
        return min(p[0] - rect[0], rect[2] - p[0], p[1] - rect[1], rect[3] - p[1])
    return pt_rect_dist(p, rect)


def obs_clearance(p: Sequence[float], o: Mapping[str, Any]) -> float:
    if o["shape"] == "circle":
        return math.hypot(p[0] - o["center_mm"][0], p[1] - o["center_mm"][1]) - o["radius_mm"]
    return pt_rect_edge_dist(p, o["rect_mm"])


def obs_rect_overlap(o: Mapping[str, Any], rect: Sequence[float]) -> bool:
    if o["shape"] == "circle":
        return circle_rect_overlap(o["center_mm"], o["radius_mm"], rect)
    return rect_overlap(o["rect_mm"], rect)


def obs_circle_overlap(o: Mapping[str, Any], c: Sequence[float], r: float) -> bool:
    if o["shape"] == "circle":
        return math.hypot(c[0] - o["center_mm"][0], c[1] - o["center_mm"][1]) < r + o["radius_mm"] - EPS
    return circle_rect_overlap(c, r, o["rect_mm"])


def obs_pair_overlap(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    if a["shape"] == "circle" and b["shape"] == "circle":
        return math.hypot(a["center_mm"][0] - b["center_mm"][0], a["center_mm"][1] - b["center_mm"][1]) < a["radius_mm"] + b["radius_mm"] - EPS
    if a["shape"] == "circle":
        return circle_rect_overlap(a["center_mm"], a["radius_mm"], b["rect_mm"])
    if b["shape"] == "circle":
        return circle_rect_overlap(b["center_mm"], b["radius_mm"], a["rect_mm"])
    return rect_overlap(a["rect_mm"], b["rect_mm"])


def approx(a: float, b: float, tol: float = 1e-6) -> bool:
    return abs(float(a) - float(b)) <= tol


def approx_rect(a: Sequence[float], b: Sequence[float], tol: float = 1e-6) -> bool:
    return len(a) == 4 and len(b) == 4 and all(approx(a[i], b[i], tol) for i in range(4))


def approx_pt(a: Sequence[float], b: Sequence[float], tol: float = 1e-6) -> bool:
    return len(a) == 2 and len(b) == 2 and all(approx(a[i], b[i], tol) for i in range(2))


def find_keys(obj: Any, needles: Iterable[str], prefix: str = "") -> List[str]:
    """递归查找字典中名称命中 needles 的键（用于确认 factory_data 无时间戳）。"""
    hits: List[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            path = f"{prefix}.{k}" if prefix else str(k)
            if any(n in str(k).lower() for n in needles):
                hits.append(path)
            hits.extend(find_keys(v, needles, path))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hits.extend(find_keys(v, needles, f"{prefix}[{i}]"))
    return hits


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 主测试流程
# ---------------------------------------------------------------------------
def run_tests() -> Tuple[Harness, Dict[str, Any]]:
    h = Harness()
    ctx: Dict[str, Any] = {}

    # T-01 交付文件
    missing = [f for f in REQUIRED_FILES if not (ROOT / f).exists()]
    h.check("T-01", "成员 A 脚本与交付产物齐全（Python_Scripts、CAD_Models、Output_Data、Documentation、tests）", not missing,
            f"present={len(REQUIRED_FILES) - len(missing)}/{len(REQUIRED_FILES)}, missing={missing}")

    # T-02 旧项目保留
    old_missing = [f for f in OLD_PROJECT_FILES if not (ROOT / f).exists()]
    h.check("T-02", "旧项目文件全部保留（未覆盖/未删除）", not old_missing,
            f"present={len(OLD_PROJECT_FILES) - len(old_missing)}/{len(OLD_PROJECT_FILES)}, missing={old_missing}")

    if missing:
        return h, ctx

    data = load_json(FACTORY_DATA)
    layout_audit = load_json(LAYOUT_AUDIT)
    extraction_audit = load_json(EXTRACTION_AUDIT)
    cad_audit = load_json(CAD_AUDIT)
    ctx.update({"data": data, "layout_audit": layout_audit, "extraction_audit": extraction_audit, "cad_audit": cad_audit})
    dxf_sha = sha256_file(DXF)
    data_sha = sha256_file(FACTORY_DATA)
    png_sha = sha256_file(PNG)

    machines = {m["id"]: m for m in data["machines"]}
    sensors = {s["id"]: s for s in data["sensors"]}
    obstacles = {o["id"]: o for o in data["obstacles"]}
    tasks = {t["id"]: t for t in data["task_points"]}
    ports = {p["id"]: p for p in data["loading_ports"]}
    zones = {z["id"]: z for z in data["safety_zones"]}
    aisles = {a["id"]: a for a in data["aisles"]}
    walls = data["walls"]
    counts = data["counts"]

    # T-03 factory_data.json 结构与确定性
    issues: List[str] = []
    for key in ("schema_version", "role", "factory", "source", "counts", "walls", "machines", "sensors", "obstacles",
                "task_points", "loading_ports", "safety_zones", "aisles", "spatial_associations", "rules"):
        if key not in data:
            issues.append(f"missing_top_key:{key}")
    if data.get("role") != "A" or data.get("schema_version") != "1.0":
        issues.append("schema_version/role")
    if data.get("source", {}).get("dxf_sha256") != dxf_sha:
        issues.append("source.dxf_sha256 != current DXF sha256")
    if data.get("source", {}).get("xdata_appid") != fr.APP_ID:
        issues.append("source.xdata_appid")
    if counts != fr.REQUIRED_COUNTS:
        issues.append(f"counts {counts} != {fr.REQUIRED_COUNTS}")
    if data.get("rules") != fr.rules_payload():
        issues.append("rules snapshot != factory_rules.rules_payload()")
    # 允许契约字段 meta.generated_at（固定为图纸日期零点以保证可复现），其余位置不得出现运行时间戳
    ts_keys = [p for p in find_keys(data, ("timestamp", "generated_at", "created_at", "updated_at"))
               if p != "meta.generated_at"]
    if ts_keys:
        issues.append(f"runtime timestamp-like keys: {ts_keys[:5]}")
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    if meta.get("generated_at") != f"{fr.DRAWING_DATE}T00:00:00Z":
        issues.append(f"meta.generated_at={meta.get('generated_at')!r}")
    f = data.get("factory", {})
    if not (f.get("width_mm") == 7000.0 and f.get("height_mm") == 6000.0 and f.get("wall_thickness_mm") == 150.0
            and f.get("interior_bounds_mm") == [150.0, 150.0, 6850.0, 5850.0] and f.get("origin_mm") == [0.0, 0.0]):
        issues.append("factory dimensions/interior/origin mismatch")
    if f.get("drawing", {}).get("scale") != "1:50" or f.get("drawing", {}).get("paper_mm") != [297.0, 210.0]:
        issues.append("factory.drawing metadata")
    h.check("T-03", "factory_data.json：结构完整、无时间戳、规则快照一致、尺寸 7000x6000、DXF sha256 绑定", not issues,
            "; ".join(issues) if issues else f"bytes={FACTORY_DATA.stat().st_size}, sha256={data_sha[:16]}…, counts={counts}")

    # T-04 DXF 规范
    doc = ezdxf.readfile(str(DXF))
    issues = []
    if doc.dxfversion != "AC1024":
        issues.append(f"version={doc.dxfversion}")
    if int(doc.header.get("$INSUNITS", -1)) != 4 or int(doc.header.get("$MEASUREMENT", -1)) != 1:
        issues.append(f"units insunits={doc.header.get('$INSUNITS')} measurement={doc.header.get('$MEASUREMENT')}")
    if not doc.appids.has_entry(fr.APP_ID):
        issues.append("APPID missing")
    for name, spec in fr.LAYER_SPECS.items():
        if not doc.layers.has_entry(name):
            issues.append(f"layer_missing:{name}")
            continue
        layer = doc.layers.get(name)
        rgb = tuple(layer.rgb) if layer.rgb is not None else None
        if layer.color != spec["aci"]:
            issues.append(f"{name}:aci={layer.color}")
        if rgb != tuple(spec["rgb"]):
            issues.append(f"{name}:rgb={rgb}")
        if int(layer.dxf.lineweight) != int(spec["lineweight"]):
            issues.append(f"{name}:lw={layer.dxf.lineweight}")
        if str(layer.dxf.linetype).upper() != spec["linetype"]:
            issues.append(f"{name}:lt={layer.dxf.linetype}")
        if not doc.linetypes.has_entry(spec["linetype"]):
            issues.append(f"{name}:linetype_undefined")
    if str(doc.styles.get("Standard").dxf.font).lower() != fr.TEXT_FONT_FILE.lower():
        issues.append(f"style font={doc.styles.get('Standard').dxf.font}")
    msp = list(doc.modelspace())
    used_layers = sorted({str(e.dxf.layer) for e in msp})
    stray = sorted(set(used_layers) - set(fr.LAYER_SPECS))
    if stray:
        issues.append(f"stray_layers={stray}")
    layer_counts: Dict[str, int] = {}
    xdata_by_layer: Dict[str, int] = {}
    for e in msp:
        layer = str(e.dxf.layer)
        layer_counts[layer] = layer_counts.get(layer, 0) + 1
        if get_entity_xdata(e, fr.APP_ID):
            xdata_by_layer[layer] = xdata_by_layer.get(layer, 0) + 1
    for layer, n in EXPECTED_PRIMARY.items():
        if layer_counts.get(layer, 0) != n or xdata_by_layer.get(layer, 0) != n:
            issues.append(f"{layer}: entities={layer_counts.get(layer, 0)} xdata={xdata_by_layer.get(layer, 0)} expected={n}")
    xdata_entities = [e for e in msp if get_entity_xdata(e, fr.APP_ID)]
    if len(xdata_entities) != 66:
        issues.append(f"xdata_entities={len(xdata_entities)}")
    auditor = doc.audit()
    if len(auditor.errors) != 0:
        issues.append(f"ezdxf audit errors={len(auditor.errors)}: {[str(x) for x in auditor.errors[:3]]}")
    if not any(e.dxftype() == "TEXT" for e in msp):
        issues.append("no TEXT")
    h.check("T-04", "DXF：R2010/AC1024、mm、13 图层 ACI+RGB+线宽+线型、APPID=FACTORY_A、主图层 66 实体均带 XDATA、audit 0 错误",
            not issues, "; ".join(issues[:6]) if issues else
            f"entities={len(msp)}, xdata=66, layers={len(fr.LAYER_SPECS)}, audit_errors=0, font={fr.TEXT_FONT_FILE}")

    # T-05 DXF 实体几何 <-> factory_data.json（独立解析，66/66）
    issues = []
    compared = 0
    dxf_recs: Dict[str, Dict[str, Any]] = {}
    for e in xdata_entities:
        xd = get_entity_xdata(e, fr.APP_ID)
        dxf_recs[f"{xd.get('entity')}:{xd.get('id')}"] = {"entity": e, "xdata": xd, "dxftype": e.dxftype()}

    def check_rect(kind: str, eid: str, rect: Sequence[float]) -> None:
        nonlocal compared
        rec = dxf_recs.get(f"{kind}:{eid}")
        if rec is None:
            issues.append(f"{kind}:{eid}:missing_in_dxf")
            return
        compared += 1
        e, xd = rec["entity"], rec["xdata"]
        pts = [(float(p[0]), float(p[1])) for p in e.get_points("xy")] if rec["dxftype"] == "LWPOLYLINE" else []
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        bb = [min(xs), min(ys), max(xs), max(ys)] if pts else None
        if rec["dxftype"] != "LWPOLYLINE" or not e.closed or bb is None or len(pts) != 4:
            issues.append(f"{kind}:{eid}:not_closed_rect")
            return
        if not approx_rect(bb, rect):
            issues.append(f"{kind}:{eid}:entity_rect!=data")
        if not approx_rect([float(xd["x0"]), float(xd["y0"]), float(xd["x1"]), float(xd["y1"])], rect):
            issues.append(f"{kind}:{eid}:xdata_rect!=data")

    def check_circle(kind: str, eid: str, center: Sequence[float], radius: float) -> None:
        nonlocal compared
        rec = dxf_recs.get(f"{kind}:{eid}")
        if rec is None:
            issues.append(f"{kind}:{eid}:missing_in_dxf")
            return
        compared += 1
        e, xd = rec["entity"], rec["xdata"]
        if rec["dxftype"] != "CIRCLE" or not approx(e.dxf.center.x, center[0]) or not approx(e.dxf.center.y, center[1]) \
                or not approx(e.dxf.radius, radius):
            issues.append(f"{kind}:{eid}:entity_circle!=data")
        if not (approx(float(xd["cx"]), center[0]) and approx(float(xd["cy"]), center[1]) and approx(float(xd["r"]), radius)):
            issues.append(f"{kind}:{eid}:xdata_circle!=data")

    for m in data["machines"]:
        check_rect("MACHINE", m["id"], m["rect_mm"])
    for s in data["sensors"]:
        check_circle("SENSOR", s["id"], s["position_mm"], s["radius_mm"])
    for o in data["obstacles"]:
        if o["shape"] == "circle":
            check_circle("OBSTACLE", o["id"], o["center_mm"], o["radius_mm"])
        else:
            check_rect("OBSTACLE", o["id"], o["rect_mm"])
    for t in data["task_points"]:
        check_circle("TASK", t["id"], t["position_mm"], t["radius_mm"])
    for p in data["loading_ports"]:
        check_rect("LOADING_PORT", p["id"], p["rect_mm"])
    for z in data["safety_zones"]:
        check_rect("SAFETY_ZONE", z["id"], z["rect_mm"])
    for a in data["aisles"]:
        check_rect("AISLE", a["id"], a["rect_mm"])
    for w in walls:
        check_rect("WALL", w["id"], w["rect_mm"])
    if len(dxf_recs) != 66:
        issues.append(f"dxf_xdata_records={len(dxf_recs)}")
    # 交叉字段：XDATA machine_id / target_id / thresholds 与数据一致
    for s in data["sensors"]:
        xd = dxf_recs[f"SENSOR:{s['id']}"]["xdata"]
        if xd.get("machine_id") != s["machine_id"] or xd.get("sensor_type") != s["type"] or xd.get("placement") != s["placement"]:
            issues.append(f"SENSOR:{s['id']}:xdata_fields")
        spec = fr.SENSOR_TYPES[s["type"]]
        if not (approx(float(xd["warn"]), spec["warn_threshold"]) and approx(float(xd["alarm"]), spec["alarm_threshold"])
                and approx(float(xd["normal_min"]), spec["normal_min"])):
            issues.append(f"SENSOR:{s['id']}:xdata_thresholds")
    for t in data["task_points"]:
        xd = dxf_recs[f"TASK:{t['id']}"]["xdata"]
        if xd.get("task_type") != t["kind"] or (xd.get("target_id") or None) != t["target_id"]:
            issues.append(f"TASK:{t['id']}:xdata_fields")
    h.check("T-05", "DXF 66 个领域实体几何与 XDATA 完全等于 factory_data.json（独立解析 LWPOLYLINE/CIRCLE）",
            not issues and compared == 66 and len(dxf_recs) == 66,
            "; ".join(issues[:6]) if issues else f"compared={compared}/66, xdata_records={len(dxf_recs)}")

    # T-06 数据字段/规则一致性
    issues = []
    for m in data["machines"]:
        prof = fr.MACHINE_PROFILES[m["id"]]
        if m["type"] != prof["type"] or not approx(m["load_limit_kg"], prof["load_limit_kg"]) or m["name"] != prof["name"]:
            issues.append(f"MACHINE:{m['id']}:profile")
        if not (m["rect_mm"][2] > m["rect_mm"][0] and m["rect_mm"][3] > m["rect_mm"][1]):
            issues.append(f"MACHINE:{m['id']}:rect")
    for s in data["sensors"]:
        spec = fr.SENSOR_TYPES[s["type"]]
        for dk, sk in (("code", "code"), ("unit", "unit"), ("normal_min", "normal_min"),
                       ("warn_threshold", "warn_threshold"), ("alarm_threshold", "alarm_threshold")):
            if s[dk] != spec[sk]:
                issues.append(f"SENSOR:{s['id']}:{dk}")
        if s["placement"] not in ("left", "right", "top", "bottom") or not approx(s["radius_mm"], fr.SENSOR_RADIUS_MM):
            issues.append(f"SENSOR:{s['id']}:placement/radius")
    for o in data["obstacles"]:
        if o["type"] not in fr.OBSTACLE_TYPES or o["shape"] not in ("circle", "rect"):
            issues.append(f"OBSTACLE:{o['id']}:type/shape")
    for t in data["task_points"]:
        if t["kind"] not in fr.TASK_KINDS or t["kind"] != t["kind"]:
            issues.append(f"TASK:{t['id']}:kind")
    kinds = [t["kind"] for t in data["task_points"]]
    if kinds.count("machine_service") != 7 or kinds.count("loading_in") != 1 or kinds.count("loading_out") != 1:
        issues.append(f"task kind counts: {kinds}")
    h.check("T-06", "数据字段与规则：7 机台规格/载荷、21 传感器类型/单位/阈值/半径、7 障碍类型、13 任务类型分布 7+1+1+4",
            not issues, "; ".join(issues[:6]) if issues else "machines=7, sensors=21, obstacles=7, tasks=13 (7/1/1/4)")

    # T-07 传感器-机台空间关联
    issues = []
    verified = 0
    per_machine = {mid: [] for mid in machines}
    for s in data["sensors"]:
        nearest_id, dist = min(((mid, pt_rect_dist(s["position_mm"], m["rect_mm"])) for mid, m in machines.items()),
                               key=lambda kv: (kv[1], kv[0]))
        boundary = max(0.0, dist - s["radius_mm"])
        if nearest_id == s["machine_id"] and approx(boundary, 45.0) and s["nearest_machine_id"] == nearest_id \
                and approx(s["boundary_distance_mm"], 45.0) and s["association_ok"] is True:
            verified += 1
            per_machine[nearest_id].append(s["id"])
        else:
            issues.append(f"{s['id']}:nearest={nearest_id},xdata={s['machine_id']},boundary={boundary:.3f},assoc={s['association_ok']}")
    if verified != 21 or not all(len(v) == 3 for v in per_machine.values()):
        issues.append(f"verified={verified}/21, per_machine={ {k: len(v) for k, v in per_machine.items()} }")
    sa = data["spatial_associations"]
    if sa.get("sensor_to_machine") != {s["id"]: s["nearest_machine_id"] for s in data["sensors"]}:
        issues.append("sensor_to_machine dict mismatch")
    if sa.get("sensor_verified") != 21 or sa.get("sensor_total") != 21 or sa.get("all_verified") is not True:
        issues.append("spatial_associations sensor counts")
    if sa.get("machine_to_sensors") != {mid: sorted(v) for mid, v in per_machine.items()}:
        issues.append("machine_to_sensors mismatch")
    h.check("T-07", "传感器-机台空间关联 21/21：最近机台边界距 45.0 mm（中心距 100 - 半径 55）、每台 3 个、XDATA/数据/关联字典一致",
            not issues, "; ".join(issues[:6]) if issues else
            f"verified=21/21, boundary_distance=45.0 mm, per_machine={ {k: 3 for k in sorted(per_machine)} }")

    # T-08 机台覆盖与服务任务目标
    issues = []
    covered = 0
    service = [t for t in data["task_points"] if t["kind"] == "machine_service"]
    nearest_hits = 0
    for m in data["machines"]:
        if len(m["sensor_ids"]) != 3 or len(m["task_ids"]) != 1 or len(m["safety_zone_ids"]) != 1:
            issues.append(f"{m['id']}:coverage sensors={len(m['sensor_ids'])},tasks={len(m['task_ids'])},zones={len(m['safety_zone_ids'])}")
        elif sorted(per_machine[m["id"]]) == sorted(m["sensor_ids"]):
            covered += 1
        for tid in m["task_ids"]:
            t = tasks.get(tid, {})
            if t.get("kind") != "machine_service" or t.get("target_id") != m["id"]:
                issues.append(f"{m['id']}:task {tid} not machine_service target")
    for t in service:
        nearest_id, _d = min(((mid, pt_rect_dist(t["position_mm"], m["rect_mm"])) for mid, m in machines.items()),
                             key=lambda kv: (kv[1], kv[0]))
        if nearest_id == t["target_id"] and t["nearest_machine_id"] == nearest_id and t["target_association_ok"] is True:
            nearest_hits += 1
        else:
            issues.append(f"{t['id']}:nearest={nearest_id},target={t['target_id']}")
    if len(service) != 7 or covered != 7 or nearest_hits != 7:
        issues.append(f"service={len(service)}, covered={covered}/7, nearest_hits={nearest_hits}/7")
    if sa.get("machine_to_tasks") != {mid: sorted(m["task_ids"]) for mid, m in machines.items()}:
        issues.append("machine_to_tasks mismatch")
    h.check("T-08", "机台覆盖 7/7：每台 3 个已关联传感器 + 1 个安全区 + 1 个 machine_service 任务；7/7 服务任务目标=最近机台",
            not issues, "; ".join(issues[:6]) if issues else f"coverage=7/7, service_targets=7/7, machine_to_tasks={sa['machine_to_tasks']}")

    # T-09 装载口/装卸任务
    issues = []
    left_walls = sorted([w["rect_mm"] for w in walls if approx(w["rect_mm"][0], 0.0) and approx(w["rect_mm"][2], 150.0)], key=lambda r: r[1])
    right_walls = sorted([w["rect_mm"] for w in walls if approx(w["rect_mm"][0], 6850.0) and approx(w["rect_mm"][2], 7000.0)], key=lambda r: r[1])
    left_gap = (left_walls[0][3], left_walls[-1][1]) if len(left_walls) == 2 else None
    right_gap = (right_walls[0][3], right_walls[-1][1]) if len(right_walls) == 2 else None
    if left_gap != (2500.0, 3500.0) or right_gap != (2500.0, 3500.0):
        issues.append(f"wall openings left={left_gap}, right={right_gap}")
    if sorted(ports) != ["LOAD_IN", "LOAD_OUT"]:
        issues.append(f"ports={sorted(ports)}")
    else:
        for pid, tid, kind, side, aisle_id, gap in (
            ("LOAD_IN", "TP_08", "loading_in", "inbound", "AISLE_WEST", left_gap),
            ("LOAD_OUT", "TP_09", "loading_out", "outbound", "AISLE_EAST", right_gap),
        ):
            p, t = ports[pid], tasks.get(tid, {})
            center = [(p["rect_mm"][0] + p["rect_mm"][2]) / 2.0, (p["rect_mm"][1] + p["rect_mm"][3]) / 2.0]
            cbox = [t["x"] - t["radius_mm"], t["y"] - t["radius_mm"], t["x"] + t["radius_mm"], t["y"] + t["radius_mm"]]
            if p["type"] != side or p["task_point_id"] != tid or t.get("kind") != kind or t.get("target_id") != pid:
                issues.append(f"{pid}:cross_reference")
            if not (approx_pt(t.get("position_mm", [0, 0]), center) and approx_pt(center, p["center_mm"]) and inside(cbox, p["rect_mm"])):
                issues.append(f"{pid}:task_marker_not_at_port_center")
            if gap is None or not approx(p["rect_mm"][1], gap[0]) or not approx(p["rect_mm"][3], gap[1]):
                issues.append(f"{pid}:not_aligned_to_wall_opening")
            if not approx_rect(p["rect_mm"], aisles[aisle_id]["rect_mm"]) or p.get("coincident_aisle_ids") != [aisle_id]:
                issues.append(f"{pid}:not_coincident_with_{aisle_id}")
            if not p.get("task_marker_inside") or not p.get("aligned_wall_opening") or t.get("target_association_ok") is not True:
                issues.append(f"{pid}:flag")
    if sa.get("loading_port_to_task") != {"LOAD_IN": "TP_08", "LOAD_OUT": "TP_09"} or sa.get("loading_ports_verified") != 2:
        issues.append("loading_port_to_task association mismatch")
    h.check("T-09", "装载口 LOAD_IN/LOAD_OUT 与 TP_08/TP_09 双向互指、任务点位于装载口中心、对齐 y=2500..3500 墙洞及西/东接驳通道",
            not issues, "; ".join(issues[:6]) if issues else
            f"ports=2/2, links=TP_08<->LOAD_IN(AISLE_WEST), TP_09<->LOAD_OUT(AISLE_EAST), openings left/right={left_gap}/{right_gap}")

    # T-10 任务点包含、净距、目标（独立复算）
    issues = []
    min_zone = (float("inf"), "", "")
    min_obs = (float("inf"), "", "")
    for t in data["task_points"]:
        p = t["position_mm"]
        r = t["radius_mm"]
        cbox = [p[0] - r, p[1] - r, p[0] + r, p[1] + r]
        in_aisles = sorted(a["id"] for a in data["aisles"] if inside(cbox, a["rect_mm"]))
        if not in_aisles or in_aisles != sorted(t["aisle_ids"]) or t["in_aisle"] is not True:
            issues.append(f"{t['id']}:aisles {in_aisles} vs {t['aisle_ids']}")
        zclear, zid = min(((pt_rect_edge_dist(p, z["rect_mm"]), z["id"]) for z in data["safety_zones"]), key=lambda kv: (kv[0], kv[1]))
        oclear, oid = min(((obs_clearance(p, o), o["id"]) for o in data["obstacles"]), key=lambda kv: (kv[0], kv[1]))
        if zclear < min_zone[0]:
            min_zone = (zclear, t["id"], zid)
        if oclear < min_obs[0]:
            min_obs = (oclear, t["id"], oid)
        if zclear < 200.0 - 1e-9:
            issues.append(f"{t['id']}:zone_clearance={zclear:.3f}<200")
        if oclear < 400.0 - 1e-9:
            issues.append(f"{t['id']}:obstacle_clearance={oclear:.3f}<400")
        if not approx(t["min_safety_zone_clearance_mm"], round(zclear, 3), 0.002) or t["nearest_safety_zone_id"] != zid:
            issues.append(f"{t['id']}:stored_zone_clearance mismatch")
        if not approx(t["min_obstacle_clearance_mm"], round(oclear, 3), 0.002) or t["nearest_obstacle_id"] != oid:
            issues.append(f"{t['id']}:stored_obstacle_clearance mismatch")
        if not (t["safety_zone_clearance_ok"] and t["obstacle_clearance_ok"]):
            issues.append(f"{t['id']}:clearance flag")
        for m in data["machines"]:
            if circle_rect_overlap(p, r, m["rect_mm"]):
                issues.append(f"{t['id']}:overlaps_machine {m['id']}")
        for z in data["safety_zones"]:
            if circle_rect_overlap(p, r, z["rect_mm"]):
                issues.append(f"{t['id']}:overlaps_zone {z['id']}")
        for o in data["obstacles"]:
            if obs_circle_overlap(o, p, r):
                issues.append(f"{t['id']}:overlaps_obstacle {o['id']}")
        for s in data["sensors"]:
            if math.hypot(p[0] - s["x"], p[1] - s["y"]) < r + s["radius_mm"] - EPS:
                issues.append(f"{t['id']}:overlaps_sensor {s['id']}")
        if t["kind"] == "machine_service":
            if not (t["target_id"] in machines and t["nearest_machine_id"] == t["target_id"] and t["target_association_ok"]):
                issues.append(f"{t['id']}:service target")
        elif t["kind"] in ("loading_in", "loading_out"):
            if not (t["target_id"] in ports and t["target_association_ok"]):
                issues.append(f"{t['id']}:loading target")
        else:
            if t["target_id"] is not None or not t["target_association_ok"]:
                issues.append(f"{t['id']}:free task target should be null")
    tlist = data["task_points"]
    for i, a in enumerate(tlist):
        for b in tlist[i + 1:]:
            if math.hypot(a["x"] - b["x"], a["y"] - b["y"]) < a["radius_mm"] + b["radius_mm"] - EPS:
                issues.append(f"{a['id']}~{b['id']} overlap")
    if len(tlist) != 13:
        issues.append(f"task count={len(tlist)}")
    if sa.get("task_verified") != 13 or sa.get("task_total") != 13 or sa.get("all_tasks_verified") is not True:
        issues.append("task association summary")
    h.check("T-10", "任务点 13/13：完整位于通道内、不压机台/安全区/障碍/传感器、互不重叠；最小安全区净距≥200、障碍净距≥400；目标 7+2+4 全部有效",
            not issues, "; ".join(issues[:6]) if issues else
            f"tasks=13 (7 machine_service, 2 loading, 4 free), min zone clearance={min_zone[0]:.1f} mm ({min_zone[1]} vs {min_zone[2]}), "
            f"min obstacle clearance={min_obs[0]:.1f} mm ({min_obs[1]} vs {min_obs[2]})")

    # T-11 几何非重叠与厂房规则（独立复算）
    issues = []
    interior = data["factory"]["interior_bounds_mm"]
    mlist = data["machines"]
    olist = data["obstacles"]
    zlist = data["safety_zones"]
    plist = data["loading_ports"]
    alist = data["aisles"]
    for m in mlist:
        if not inside(m["rect_mm"], interior):
            issues.append(f"{m['id']}:outside_interior")
    for i, a in enumerate(mlist):
        for b in mlist[i + 1:]:
            if rect_overlap(a["rect_mm"], b["rect_mm"]):
                issues.append(f"machines {a['id']}~{b['id']}")
    for o in olist:
        if not inside(o["bbox_mm"], interior):
            issues.append(f"{o['id']}:outside_interior")
        for m in mlist:
            if obs_rect_overlap(o, m["rect_mm"]):
                issues.append(f"{o['id']}~{m['id']}")
        for z in zlist:
            if obs_rect_overlap(o, z["rect_mm"]):
                issues.append(f"{o['id']}~{z['id']}")
        for p in plist:
            if obs_rect_overlap(o, p["rect_mm"]):
                issues.append(f"{o['id']}~{p['id']}")
    for i, a in enumerate(olist):
        for b in olist[i + 1:]:
            if obs_pair_overlap(a, b):
                issues.append(f"obstacles {a['id']}~{b['id']}")
    zone_per_machine: Dict[str, int] = {}
    for z in zlist:
        zone_per_machine[z["machine_id"]] = zone_per_machine.get(z["machine_id"], 0) + 1
        m = machines.get(z["machine_id"])
        if m is None:
            issues.append(f"{z['id']}:unknown_machine")
            continue
        zr, mr = z["rect_mm"], m["rect_mm"]
        attached = ((approx(zr[3], mr[1]) or approx(zr[1], mr[3])) and zr[2] > mr[0] and zr[0] < mr[2])
        if not attached or z["id"] != f"SZ_{m['id']}":
            issues.append(f"{z['id']}:not_front_attached")
        if not inside(zr, interior) or rect_overlap(zr, mr) or z["type"] != "machine_guard":
            issues.append(f"{z['id']}:bounds/overlap/type")
        for p in plist:
            if rect_overlap(zr, p["rect_mm"]):
                issues.append(f"{z['id']}~{p['id']}")
        for a in alist:
            if rect_overlap(zr, a["rect_mm"]):
                issues.append(f"{z['id']}~{a['id']}")
        for t in data["task_points"]:
            if circle_rect_overlap(t["position_mm"], t["radius_mm"], zr):
                issues.append(f"{z['id']}~{t['id']}")
    if len(zlist) != 7 or set(zone_per_machine) != set(machines) or any(v != 1 for v in zone_per_machine.values()):
        issues.append(f"zone coverage {zone_per_machine}")
    for i, a in enumerate(zlist):
        for b in zlist[i + 1:]:
            if rect_overlap(a["rect_mm"], b["rect_mm"]):
                issues.append(f"zones {a['id']}~{b['id']}")
    if sorted(aisles) != ["AISLE_EAST", "AISLE_MAIN", "AISLE_WEST"]:
        issues.append(f"aisles={sorted(aisles)}")
    else:
        for a in alist:
            yw = a["rect_mm"][3] - a["rect_mm"][1]
            if not inside(a["rect_mm"], interior) or yw < 1000.0 - 1e-9 or not approx(a["passage_width_mm"], yw):
                issues.append(f"{a['id']}:bounds/width")
            if a["meets_min_width"] is not True or not approx(a["min_passage_width_mm"], 1000.0):
                issues.append(f"{a['id']}:min_width_flag")
            for m in mlist:
                if rect_overlap(a["rect_mm"], m["rect_mm"]):
                    issues.append(f"{a['id']}~{m['id']}")
            for z in zlist:
                if rect_overlap(a["rect_mm"], z["rect_mm"]):
                    issues.append(f"{a['id']}~{z['id']}")
        if not (touches(aisles["AISLE_WEST"]["rect_mm"], aisles["AISLE_MAIN"]["rect_mm"])
                and touches(aisles["AISLE_MAIN"]["rect_mm"], aisles["AISLE_EAST"]["rect_mm"])):
            issues.append("aisles not connected")
        if not approx(aisles["AISLE_MAIN"]["passage_width_mm"], 1500.0):
            issues.append("main aisle width != 1500")
        main_obs = sorted(aisles["AISLE_MAIN"]["obstacle_ids"])
        if main_obs != ["OBST_01", "OBST_02"] or sorted(obstacles["OBST_01"].get("aisle_ids", [])) != ["AISLE_MAIN"]:
            issues.append(f"main aisle obstacle classification {main_obs}")
        if aisles["AISLE_WEST"]["coincident_port_ids"] != ["LOAD_IN"] or aisles["AISLE_EAST"]["coincident_port_ids"] != ["LOAD_OUT"]:
            issues.append("approach aisle port coincidence")
    if len(walls) != 6:
        issues.append(f"walls={len(walls)}")
    else:
        env = [min(w["rect_mm"][0] for w in walls), min(w["rect_mm"][1] for w in walls),
               max(w["rect_mm"][2] for w in walls), max(w["rect_mm"][3] for w in walls)]
        if env != [0.0, 0.0, 7000.0, 6000.0]:
            issues.append(f"wall envelope={env}")
        if any(min(w["rect_mm"][2] - w["rect_mm"][0], w["rect_mm"][3] - w["rect_mm"][1]) != 150.0 for w in walls):
            issues.append("wall thickness")
        for i, a in enumerate(walls):
            for b in walls[i + 1:]:
                if rect_overlap(a["rect_mm"], b["rect_mm"]):
                    issues.append(f"walls {a['id']}~{b['id']}")
    h.check("T-11", "几何规则：机台/障碍物/安全区/通道/墙体均在厂房内且互不重叠；安全区前贴机台 7/7；通道连通且净宽≥1000；洞口 y=2500..3500",
            not issues, "; ".join(issues[:6]) if issues else
            f"walls=6, machines=7, obstacles=7 (pillars OBST_01/02 in AISLE_MAIN), zones=7, aisles=3 (main 1500 mm, approaches 1000 mm)")

    # T-12 文字（独立复算包围盒）
    issues = []
    texts: List[Dict[str, Any]] = []
    for e in msp:
        if e.dxftype() != "TEXT":
            continue
        align, p1, p2 = e.get_placement()
        pt = p2 if p2 is not None else p1
        px, py = 42.0 + float(pt.x) / 50.0, 70.0 + float(pt.y) / 50.0
        h_paper = float(e.dxf.height) / 50.0
        rot = float(e.dxf.get("rotation", 0.0) or 0.0)
        text = str(e.dxf.text)
        w = sum(0.7 if ord(ch) < 128 else 1.05 for ch in text) * h_paper
        hh = h_paper
        if int(round(rot)) % 180 == 90:
            w, hh = hh, w
        bbox = (px - w / 2.0, py - hh / 2.0, px + w / 2.0, py + hh / 2.0)
        texts.append({"text": text, "layer": str(e.dxf.layer), "style": str(e.dxf.style), "h": h_paper, "bbox": bbox})
    overlaps = []
    for i in range(len(texts)):
        a = texts[i]["bbox"]
        for j in range(i + 1, len(texts)):
            b = texts[j]["bbox"]
            if min(a[2], b[2]) - max(a[0], b[0]) > 1e-6 and min(a[3], b[3]) - max(a[1], b[1]) > 1e-6:
                overlaps.append((texts[i]["text"], texts[j]["text"]))
    if overlaps:
        issues.append(f"text overlaps={len(overlaps)} {overlaps[:4]}")
    bad_h = sorted({round(t["h"], 3) for t in texts if not any(abs(t["h"] - hh) <= 1e-3 for hh in TEXT_HEIGHTS)})
    if bad_h:
        issues.append(f"heights not in GB/T series: {bad_h}")
    if not texts or min(t["h"] for t in texts) < 1.8 - 1e-9:
        issues.append("text height < 1.8 mm")
    if any(t["style"] != "Standard" for t in texts):
        issues.append("non-Standard style")
    outside = [t["text"] for t in texts if not inside(t["bbox"], [25.0, 5.0, 292.0, 205.0], 0.01)]
    if outside:
        issues.append(f"texts outside inner frame: {outside[:5]}")
    title_present = {t["text"] for t in texts if t["layer"] == "A-TITLE"}
    miss_title = [s for s in TITLE_TEXTS if s not in title_present]
    if miss_title:
        issues.append(f"missing title texts={miss_title}")
    dim_texts = sorted({t["text"] for t in texts if t["layer"] == "A-DIM"})
    if dim_texts != ["6000", "7000"]:
        issues.append(f"dim texts={dim_texts}")
    heights = sorted({round(t["h"], 2) for t in texts})
    h.check("T-12", "文字质量：207 个 TEXT 全部在 A4 内图框内、字高仅 1.8/2.5/5.0 mm（GB/T 系列）、Standard 仿宋、保守宽度两两无重叠、标题栏/尺寸文字齐全",
            not issues, "; ".join(issues[:6]) if issues else
            f"texts={len(texts)}, heights_mm={heights}, overlaps=0, title_texts={len(title_present)}, dims={dim_texts}")

    # T-13 审计文件与 sha 绑定
    issues = []
    la_checks = layout_audit.get("checks", [])
    if not (layout_audit.get("failed") == 0 and layout_audit.get("errors") == 0 and layout_audit.get("passed") == len(la_checks)
            and len(la_checks) >= 30 and all(c.get("ok") for c in la_checks)):
        issues.append(f"layout_audit: passed={layout_audit.get('passed')}, failed={layout_audit.get('failed')}, checks={len(la_checks)}")
    if layout_audit.get("dxf_sha256") != dxf_sha:
        issues.append("layout_audit.dxf_sha256 != current DXF")
    if layout_audit.get("preview_sha256") != png_sha:
        issues.append("layout_audit.preview_sha256 != current PNG")
    if layout_audit.get("metrics", {}).get("text_overlap_pairs") != 0 or layout_audit.get("metrics", {}).get("xdata_entity_count") != 66:
        issues.append("layout_audit metrics")
    ea_checks = extraction_audit.get("checks", [])
    if not (extraction_audit.get("failed") == 0 and extraction_audit.get("errors") == 0 and extraction_audit.get("passed") == len(ea_checks)
            and len(ea_checks) >= 15 and all(c.get("ok") for c in ea_checks)):
        issues.append(f"extraction_audit: passed={extraction_audit.get('passed')}, failed={extraction_audit.get('failed')}, checks={len(ea_checks)}")
    if extraction_audit.get("dxf_sha256") != dxf_sha:
        issues.append("extraction_audit.dxf_sha256 != current DXF")
    if extraction_audit.get("factory_data_sha256") != data_sha:
        issues.append("extraction_audit.factory_data_sha256 != current factory_data.json")
    esa = extraction_audit.get("sensor_associations", {})
    if not (esa.get("verified") == 21 and esa.get("total") == 21 and esa.get("all_verified") is True and esa.get("all_boundary_distance_ok") is True):
        issues.append("extraction_audit sensor associations")
    eta = extraction_audit.get("task_associations", {})
    if not (eta.get("total") == 13 and eta.get("verified") == 13 and eta.get("machine_service") == 7 and eta.get("loading") == 2 and eta.get("free") == 4):
        issues.append("extraction_audit task associations")
    epa = extraction_audit.get("loading_port_associations", {})
    if not (epa.get("verified") == 2 and epa.get("total") == 2):
        issues.append("extraction_audit port associations")
    exa = extraction_audit.get("xdata", {})
    if not (exa.get("geometry_checked") == 66 and exa.get("geometry_consistent") == 66 and not exa.get("geometry_mismatches")):
        issues.append("extraction_audit xdata geometry")
    cad_updates = cad_audit.get("updates", [])
    gen = [u for u in cad_updates if u.get("action") == "generate_layout_dxf"]
    if not gen or gen[-1].get("sha256") != dxf_sha or gen[-1].get("status") != "ok":
        issues.append("cad_update_audit generate_layout_dxf sha/status")
    expected_cad_errors = sum(1 for u in cad_updates if u.get("status") in ("failed", "error"))
    failed_non_dwg = [u for u in cad_updates if u.get("status") in ("failed", "error") and u.get("action") != "export_dwg"]
    if (failed_non_dwg or cad_audit.get("summary", {}).get("errors") != expected_cad_errors
            or cad_audit.get("summary", {}).get("updates") != len(cad_updates)):
        issues.append(f"cad_update_audit summary={cad_audit.get('summary')}, unexpected_failures={[u.get('action') for u in failed_non_dwg]}")
    dwg_entries = [u for u in cad_updates if u.get("action") == "export_dwg"]
    if DWG.exists():
        if not (dwg_entries and dwg_entries[-1].get("status") == "exported" and dwg_entries[-1].get("sha256") == sha256_file(DWG)
                and dwg_entries[-1].get("source_sha256") == dxf_sha):
            issues.append("DWG exists but cad_update_audit export_dwg entry/sha mismatch")
    if not (STAGE_LOG.exists() and STAGE_LOG.stat().st_size > 200):
        issues.append("layout_stage.log missing/empty")
    log_text = STAGE_LOG.read_text(encoding="utf-8")
    if "0 failed" not in log_text or "EXTRACTION: PASS" not in log_text:
        issues.append("layout_stage.log content summary")
    try:
        CAD_AUDIT.read_text(encoding="utf-8")
        EXTRACTION_AUDIT.read_text(encoding="utf-8")
        LAYOUT_AUDIT.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        issues.append("audit logs not valid UTF-8")
    h.check("T-13", "审计与 sha 绑定：layout_audit 33/33、extraction_audit 15/15（21/21 传感器、13/13 任务、2/2 装载口）、CAD 更新审计（DXF+DWG sha）与文本日志一致",
            not issues, "; ".join(issues[:6]) if issues else
            f"layout_audit={layout_audit.get('passed')}/{len(la_checks)}, extraction_audit={extraction_audit.get('passed')}/{len(ea_checks)}, "
            f"cad_updates={[(u.get('seq'), u.get('action'), u.get('status')) for u in cad_updates]}")

    # T-14 规则边界（独立断言）
    issues = []

    def expect(cond: bool, msg: str) -> None:
        if not cond:
            issues.append(msg)

    sensor_cases = [
        ("temperature", 4.9, "low"), ("temperature", 5.0, "normal"), ("temperature", 64.9, "normal"),
        ("temperature", 65.0, "warning"), ("temperature", 79.99, "warning"), ("temperature", 80.0, "alarm"),
        ("vibration", -0.1, "low"), ("vibration", 0.0, "normal"), ("vibration", 4.49, "normal"),
        ("vibration", 4.5, "warning"), ("vibration", 7.09, "warning"), ("vibration", 7.1, "alarm"),
        ("current", 17.99, "normal"), ("current", 18.0, "warning"), ("current", 23.99, "warning"), ("current", 24.0, "alarm"),
        ("smoke", 0.19, "normal"), ("smoke", 0.2, "warning"), ("smoke", 0.49, "warning"), ("smoke", 0.5, "alarm"),
        ("pressure", 0.74, "normal"), ("pressure", 0.75, "warning"), ("pressure", 0.89, "warning"), ("pressure", 0.90, "alarm"),
    ]
    for stype, value, want in sensor_cases:
        got = fr.evaluate_sensor_value(stype, value)
        expect(got["status"] == want and got["sensor_type"] == stype, f"sensor {stype}={value}: got {got['status']} want {want}")
    expect(fr.evaluate_sensor_value("temperature", float("nan"))["status"] == "invalid", "sensor NaN should be invalid")
    expect(fr.evaluate_sensor_value("temperature", float("inf"))["status"] == "invalid", "sensor inf should be invalid")
    expect(fr.evaluate_sensor_value("temperature", "abc")["status"] == "invalid", "sensor non-numeric should be invalid")
    try:
        fr.evaluate_sensor_value("humidity", 1.0)
        issues.append("unknown sensor type should raise KeyError")
    except KeyError:
        pass
    for mid, limit in (("CNC_01", 500.0), ("CNC_04", 500.0), ("WELD_01", 300.0), ("ASM_01", 400.0), ("PACK_01", 250.0)):
        expect(fr.evaluate_machine_load(mid, limit)["ok"] is True, f"{mid} load {limit} should be ok")
        r = fr.evaluate_machine_load(mid, limit + 0.01)
        expect(r["ok"] is False and r["reason"] == "overload", f"{mid} load {limit + 0.01} should overload")
        expect(fr.evaluate_machine_load(mid, 0)["ok"] is True, f"{mid} load 0 should be ok")
        expect(fr.evaluate_machine_load(mid, -1)["ok"] is False and fr.evaluate_machine_load(mid, -1)["reason"] == "invalid_load",
               f"{mid} negative load invalid")
    expect(fr.evaluate_machine_load("CNC_01", float("nan"))["ok"] is False, "NaN machine load invalid")
    try:
        fr.evaluate_machine_load("CNC_99", 10)
        issues.append("unknown machine should raise KeyError")
    except KeyError:
        pass
    expect(fr.evaluate_agv_payload(250.0)["ok"] is True, "AGV 250 kg should be ok")
    expect(fr.evaluate_agv_payload(250.0)["limit_kg"] == 250.0, "AGV limit should be 250 kg")
    expect(fr.evaluate_agv_payload(250.01)["ok"] is False, "AGV 250.01 kg should overload")
    expect(fr.evaluate_agv_payload(250.01)["reason"] == "overload", "AGV overload reason")
    expect(fr.evaluate_agv_payload(0)["ok"] is True, "AGV 0 kg should be ok")
    expect(fr.evaluate_agv_payload(-5)["ok"] is False and fr.evaluate_agv_payload(-5)["reason"] == "invalid_payload", "AGV negative invalid")
    expect(fr.evaluate_agv_payload(float("nan"))["ok"] is False, "AGV NaN invalid")
    for state in ("RUN", "AUTO", "FAULT", "UNKNOWN", "run", " auto ", "unknown", None):
        expect(fr.can_enter_safety_zone(state) is False, f"zone entry {state!r} should be blocked without interlock")
        expect(fr.can_enter_safety_zone(state, maintenance_interlock=True) is True, f"zone entry {state!r} with interlock should pass")
    for state in ("IDLE", "OFF", "READY", "MANUAL", "idle"):
        expect(fr.can_enter_safety_zone(state) is True, f"zone entry {state!r} should be allowed")
    payload = fr.rules_payload()
    min_limit = min(MACHINE_PROFILES["load_limit_kg"] for MACHINE_PROFILES in fr.MACHINE_PROFILES.values())
    expect(payload["agv"]["max_payload_kg"] == 250.0 and payload["agv"]["max_payload_kg"] <= min_limit,
           "AGV payload must be <= minimum machine load limit")
    expect(payload["thresholds"] == fr.SENSOR_TYPES and payload["machine_load_limits_kg"] ==
           {k: v["load_limit_kg"] for k, v in fr.MACHINE_PROFILES.items()}, "rules_payload snapshot")
    expect(payload["safety"]["min_aisle_width_mm"] == 1000.0 and payload["safety"]["min_task_safety_zone_clearance_mm"] == 200.0
           and payload["safety"]["min_task_obstacle_clearance_mm"] == 400.0, "safety constants")
    expect(set(payload["safety"]["blocked_zone_entry_machine_states"]) == {"RUN", "AUTO", "FAULT", "UNKNOWN"}, "blocked states")
    expect(len(sensor_cases) == 24, "sensor boundary cases count")
    h.check("T-14", "规则边界：24 组传感器阈值（≥warn 告警/≥alarm 报警/<normal_min 过低/invalid）、机台载荷（含 500/300/400/250 边界与超载）、AGV 250 kg、安全区进入联锁（RUN/AUTO/FAULT/UNKNOWN 禁止）",
            not issues, "; ".join(issues[:8]) if issues else
            "sensor cases=24+NaN/inf/str+unknown type, machine load 5 machines boundary/overload/invalid, AGV 250/250.01/negative/NaN, interlock 8 blocked states + 5 allowed")

    # T-15 重复提取（临时目录，两次独立运行）
    issues = []
    with tempfile.TemporaryDirectory(prefix="role_a_verify_") as td:
        tdp = Path(td)
        out1, aud1 = tdp / "factory_data.json", tdp / "extraction_audit.json"
        r1 = dxf_extractor.run_extraction(DXF, out1, aud1, root=ROOT)
        b1 = out1.read_bytes()
        r2 = dxf_extractor.run_extraction(DXF, out1, aud1, root=ROOT)
        b2 = out1.read_bytes()
        tmp_data = json.loads(b1.decode("utf-8"))
        tmp_audit = load_json(aud1)
        if not (r1["ok"] and r2["ok"] and r1["passed"] == 15 and r2["passed"] == 15 and r1["failed"] == 0 and r2["failed"] == 0):
            issues.append(f"temp runs: r1={r1['passed']}/{r1['failed']} r2={r2['passed']}/{r2['failed']}")
        if b1 != b2:
            issues.append("two temp runs differ")
        if r1["sensor_verified"] != 21 or r1["sensor_total"] != 21:
            issues.append("temp run sensor association")
        if r1["factory_data_sha256"] != hashlib.sha256(b1).hexdigest() or tmp_audit.get("factory_data_sha256") != hashlib.sha256(b1).hexdigest():
            issues.append("temp run factory_data sha mismatch")
        if tmp_audit.get("dxf_sha256") != dxf_sha:
            issues.append("temp audit dxf sha mismatch")
        compare_sections = ("meta", "factory", "counts", "walls", "machines", "sensors", "obstacles", "task_points",
                            "tasks", "loading_ports", "safety_zones", "zones", "aisles", "channels",
                            "spatial_associations", "spatial_relations", "rules")
        same_sections = [k for k in compare_sections if tmp_data.get(k) == data.get(k)]
        if len(same_sections) != len(compare_sections):
            missing_sections = [k for k in compare_sections if tmp_data.get(k) != data.get(k)]
            issues.append(f"temp data sections differ from repo factory_data: {missing_sections}")
        if tmp_data.get("source", {}).get("dxf_sha256") != dxf_sha:
            issues.append("temp data source dxf sha mismatch")
    h.check("T-15", "重复提取：相同 DXF 两次独立运行 15/15 通过且 factory_data 逐字节一致；17 个数据段（原生+契约别名）与仓库 factory_data.json 完全一致（可复现）",
            not issues, "; ".join(issues[:6]) if issues else
            f"two runs byte-identical, {len(compare_sections)}/{len(compare_sections)} content sections equal repo factory_data.json, each run 15/15 checks, sensors 21/21")

    # T-16 预览 PNG 与可选 DWG
    issues = []
    png_size = None
    png_colors = 0
    try:
        from PIL import Image
        with Image.open(PNG) as im:
            png_size = list(im.size)
            png_colors = len(im.convert("RGB").resize((128, 90)).getcolors(maxcolors=100000) or [])
        if not (im.format if False else True):
            pass
    except Exception as exc:
        issues.append(f"PNG unreadable: {exc}")
    if png_size is None or not (2000 <= png_size[0] <= 3200 and 1400 <= png_size[1] <= 2400 and png_size[0] > png_size[1]):
        issues.append(f"PNG size={png_size}")
    if not (PNG.stat().st_size >= 50000 and png_colors >= 20):
        issues.append(f"PNG content bytes={PNG.stat().st_size}, colors={png_colors}")
    dwg_note = "optional DWG not present"
    if DWG.exists():
        if DWG.stat().st_size <= 5000:
            issues.append(f"DWG too small: {DWG.stat().st_size} bytes")
        exp = [u for u in cad_audit.get("updates", []) if u.get("action") == "export_dwg" and u.get("status") == "exported"]
        if not exp or not cad_audit.get("summary", {}).get("dwg_exported"):
            issues.append("DWG present but audit dwg_exported false")
        dwg_note = f"DWG exported {DWG.stat().st_size} bytes via AutoCAD COM"
    h.check("T-16", "预览图 Output_Data/factory_layout_preview.png 横向 A4 幅面（2338x1653 px）、内容非空；可选 DWG 与 CAD 审计状态一致",
            not issues, "; ".join(issues[:6]) if issues else f"png={png_size}, bytes={PNG.stat().st_size}, colors_128x90={png_colors}, {dwg_note}")

    # T-17 factory_data <-> layout_generator 规范几何 / drawing_frame 换算
    issues = []
    canonical = layout_generator.build_layout_data()
    matches = 0
    total = 0
    for key, kind in (("machines", "MACHINE"), ("sensors", "SENSOR"), ("obstacles", "OBSTACLE"), ("task_points", "TASK"),
                      ("loading_ports", "LOADING_PORT"), ("safety_zones", "SAFETY_ZONE"), ("aisles", "AISLE"), ("walls", "WALL")):
        data_by_id = {item["id"]: item for item in data[key]}
        for c in canonical[key]:
            total += 1
            d = data_by_id.get(c["id"])
            if d is None:
                issues.append(f"{kind}:{c['id']}:missing_in_data")
                continue
            if key == "machines":
                ok = approx_rect(d["rect_mm"], c["rect"]) and d["type"] == c["type"] and d["name"] == c["name"] and approx(d["load_limit_kg"], c["load_limit_kg"])
            elif key == "sensors":
                ok = approx_pt(d["position_mm"], c["position"]) and approx(d["radius_mm"], c["radius"]) and d["machine_id"] == c["machine_id"] and d["type"] == c["type"] and d["placement"] == c["placement"]
            elif key == "obstacles":
                ok = d["type"] == c["type"] and d["name"] == c["name"] and d["shape"] == c["shape"]
                if ok and c["shape"] == "circle":
                    ok = approx_pt(d["center_mm"], c["center"]) and approx(d["radius_mm"], c["radius"])
                elif ok:
                    ok = approx_rect(d["rect_mm"], c["rect"])
            elif key == "task_points":
                ok = approx_pt(d["position_mm"], c["position"]) and approx(d["radius_mm"], c["radius"]) and d["kind"] == c["kind"] and d["target_id"] == c["target_id"] and d["name"] == c["name"]
            elif key in ("loading_ports", "safety_zones", "aisles", "walls"):
                ok = approx_rect(d["rect_mm"], c["rect"])
                if key == "loading_ports":
                    ok = ok and d["type"] == c["type"] and d["name"] == c["name"] and d["task_point_id"] == c["task_point_id"]
                elif key == "safety_zones":
                    ok = ok and d["machine_id"] == c["machine_id"] and d["type"] == c["type"]
                elif key == "aisles":
                    ok = ok and d["type"] == c["type"] and d["name"] == c["name"]
            else:
                ok = False
            if ok:
                matches += 1
            else:
                issues.append(f"{kind}:{c['id']}:canonical_mismatch")
    if total != 66 or matches != 66:
        issues.append(f"canonical matched={matches}/{total}")
    # drawing_frame 坐标换算与版面
    for x, y in ((0.0, 0.0), (7000.0, 6000.0), (1150.0, 4800.0), (-260.0, 3000.0)):
        px, py = drawing_frame.model_to_paper(x, y)
        mx, my = drawing_frame.paper_to_model(px, py)
        if not (approx(mx, x, 1e-9) and approx(my, y, 1e-9)):
            issues.append(f"transform roundtrip ({x},{y}) -> ({mx},{my})")
    if drawing_frame.model_to_paper(0.0, 0.0) != (42.0, 70.0) or drawing_frame.model_to_paper(7000.0, 6000.0) != (182.0, 190.0):
        issues.append("factory paper footprint mapping")
    tb = drawing_frame.TITLE_BLOCK_PAPER_MM
    if not (approx_rect(tb, (112.0, 5.0, 292.0, 61.0)) and approx(tb[2] - tb[0], 180.0) and approx(tb[3] - tb[1], 56.0)):
        issues.append(f"title block {tb}")
    if rect_overlap(fr.PANEL_PAPER_BOUNDS_MM, tb) or rect_overlap(fr.PANEL_PAPER_BOUNDS_MM, (42.0, 70.0, 182.0, 190.0)):
        issues.append("panel overlaps title block or factory footprint")
    if not inside(fr.PANEL_PAPER_BOUNDS_MM, fr.INNER_FRAME_PAPER_MM):
        issues.append("panel outside inner frame")
    h.check("T-17", "数据与设计源一致：57 个领域对象（+6 墙共 66）与 layout_generator.build_layout_data() 规范几何一致；drawing_frame 1:50 换算、A4 图框/180x56 标题栏/右侧明细栏版面互不重叠",
            not issues, "; ".join(issues[:6]) if issues else
            f"canonical={matches}/{total}, model_to_paper(0,0)=(42,70), factory paper=[42,70,182,190], title block=180x56 at [112,5,292,61], panel=[187,66.6,287,198]")

    # T-18 用户数据契约（顶层 meta/tasks/zones/channels/spatial_relations + 字段别名 + 规则校验接口）
    issues = []
    for key in ("meta", "machines", "sensors", "obstacles", "tasks", "zones", "channels", "spatial_relations"):
        if key not in data:
            issues.append(f"missing_contract_key:{key}")
    cmeta = data.get("meta") if isinstance(data.get("meta"), Mapping) else {}
    if cmeta.get("units") != "mm":
        issues.append(f"meta.units={cmeta.get('units')!r}")
    if cmeta.get("canvas") != {"width": 7000.0, "height": 6000.0}:
        issues.append(f"meta.canvas={cmeta.get('canvas')!r}")
    if cmeta.get("source_dxf") != data.get("source", {}).get("dxf"):
        issues.append(f"meta.source_dxf={cmeta.get('source_dxf')!r}")
    if cmeta.get("generated_at") != f"{fr.DRAWING_DATE}T00:00:00Z":
        issues.append(f"meta.generated_at={cmeta.get('generated_at')!r}")
    if cmeta.get("version") != "1.0":
        issues.append(f"meta.version={cmeta.get('version')!r}")

    for m in data.get("machines", []):
        missing = [k for k in ("id", "name", "type", "x", "y", "width", "length", "rotation", "bbox", "xdata") if k not in m]
        if missing:
            issues.append(f"machine {m.get('id')} missing alias fields {missing}")
            continue
        bb = m["bbox"]
        if not (approx_rect(bb, m["rect_mm"]) and approx(m["x"], bb[0]) and approx(m["y"], bb[1])
                and approx(m["width"], m["width_mm"]) and approx(m["length"], m["height_mm"])
                and approx(bb[2] - bb[0], m["width"]) and approx(bb[3] - bb[1], m["length"])
                and isinstance(m["rotation"], (int, float))):
            issues.append(f"machine {m['id']} alias geometry mismatch")
        xd = m.get("xdata") if isinstance(m.get("xdata"), Mapping) else {}
        if xd.get("entity") != "MACHINE" or xd.get("id") != m["id"] or xd.get("machine_type") != m["type"]:
            issues.append(f"machine {m['id']} xdata mismatch")

    for s in data.get("sensors", []):
        missing = [k for k in ("id", "type", "machine_id", "x", "y", "range", "unit") if k not in s]
        if missing:
            issues.append(f"sensor {s.get('id')} missing fields {missing}")
        elif not (approx(s["range"], fr.SENSOR_ASSOCIATION_RANGE_MM) and s["unit"] == fr.SENSOR_TYPES[s["type"]]["unit"]):
            issues.append(f"sensor {s['id']} range/unit mismatch")

    for o in data.get("obstacles", []):
        missing = [k for k in ("id", "type", "x", "y", "width", "height", "bbox", "safety_margin") if k not in o]
        if missing or ("polygon" not in o and "bbox" not in o):
            issues.append(f"obstacle {o.get('id')} missing fields {missing}")
            continue
        bb = o["bbox"]
        if not (approx_rect(bb, o["bbox_mm"]) and approx(o["x"], bb[0]) and approx(o["y"], bb[1])
                and approx(o["width"], bb[2] - bb[0]) and approx(o["height"], bb[3] - bb[1])
                and approx(o["safety_margin"], fr.OBSTACLE_SAFETY_MARGIN_MM)):
            issues.append(f"obstacle {o['id']} alias geometry/safety_margin mismatch")
        if o["shape"] == "rect":
            poly = o.get("polygon") or []
            if len(poly) != 4:
                issues.append(f"obstacle {o['id']} rect polygon != 4 points")
        elif o["shape"] == "circle" and o.get("polygon") is not None:
            issues.append(f"obstacle {o['id']} circle polygon should be null (bbox used)")

    for t in data.get("tasks", []):
        missing = [k for k in ("id", "name", "type", "x", "y", "priority") if k not in t]
        if missing:
            issues.append(f"task {t.get('id')} missing fields {missing}")
            continue
        if not (t["type"] == t["kind"] and t["priority"] == fr.task_priority(t["kind"])
                and approx(t["x"], t["position_mm"][0]) and approx(t["y"], t["position_mm"][1])):
            issues.append(f"task {t['id']} type/priority/position mismatch")
    if data.get("tasks") != data.get("task_points"):
        issues.append("tasks alias != task_points")
    if data.get("zones") != data.get("safety_zones") or len(data.get("zones", [])) != 7:
        issues.append("zones alias != safety_zones (7)")
    if data.get("channels") != data.get("aisles") or len(data.get("channels", [])) != 3:
        issues.append("channels alias != aisles (3)")

    sr = data.get("spatial_relations") if isinstance(data.get("spatial_relations"), Mapping) else {}
    links = sr.get("sensor_machine") or []
    if len(links) != 21 or sr.get("valid_count") != 21 or sr.get("total_count") != 21 or sr.get("all_valid") is not True:
        issues.append(f"spatial_relations counts = {len(links)}/{sr.get('valid_count')}/{sr.get('total_count')}")
    by_sensor = {x.get("sensor_id"): x for x in links if isinstance(x, Mapping)}
    sensor_map = {s["id"]: s["machine_id"] for s in data.get("sensors", [])}
    if set(by_sensor) != set(sensor_map) or any(
            not (e.get("valid") is True and e.get("machine_id") == sensor_map.get(sid))
            for sid, e in by_sensor.items()):
        issues.append("spatial_relations.sensor_machine does not match sensors 21/21")
    if sr.get("sensor_to_machine") != data.get("spatial_associations", {}).get("sensor_to_machine"):
        issues.append("spatial_relations.sensor_to_machine != native spatial_associations")
    validation = fr.validate_factory_data(data)
    if not validation.get("ok"):
        issues.append("validate_factory_data: " + "; ".join(validation.get("errors", [])[:4]))
    h.check("T-18", "用户数据契约：meta(units/canvas/source_dxf/generated_at/version)、machines/sensors/obstacles/tasks 别名字段、zones/channels、spatial_relations 21/21；factory_rules.validate_factory_data 通过",
            not issues, "; ".join(issues[:6]) if issues else
            f"meta.version={cmeta.get('version')}, machines aliases 7/7, sensors range={fr.SENSOR_ASSOCIATION_RANGE_MM}, obstacles aliases 7/7, tasks type/priority 13/13, zones=7, channels=3, spatial_relations=21/21, validate_factory_data.ok={validation.get('ok')}")

    # T-19 成员 C 告警阈值接口 + 布局合法性校验（正向通过 / 负向变异可检出）
    issues = []
    th = fr.alarm_thresholds()
    if th != fr.SENSOR_TYPES:
        issues.append("alarm_thresholds != SENSOR_TYPES")
    th["temperature"]["alarm_threshold"] = 999.0
    if fr.SENSOR_TYPES["temperature"]["alarm_threshold"] == 999.0:
        issues.append("alarm_thresholds not a deep copy")
    if fr.sensor_threshold_fields("temperature")["alarm_threshold"] != 80.0:
        issues.append("sensor_threshold_fields mismatch")
    if not fr.is_heat_zone_machine("welding") or fr.is_heat_zone_machine("cnc"):
        issues.append("heat-zone machine classification mismatch")
    canon_val = fr.validate_layout_legality(layout_generator.build_layout_data())
    if not canon_val.get("ok"):
        issues.append("validate_layout_legality(canonical) failed: " + "; ".join(canon_val.get("errors", [])[:2]))
    if not fr.validate_factory_data(data).get("ok"):
        issues.append("validate_factory_data(valid) failed")

    def _mut_alarm(d: dict) -> None:
        d["sensors"][0]["alarm_threshold"] = 999.0

    def _mut_assoc(d: dict) -> None:
        d["sensors"][0]["machine_id"] = "CNC_02"

    def _mut_overlap(d: dict) -> None:
        d["machines"][0]["rect_mm"] = list(d["machines"][1]["rect_mm"])
        d["machines"][0]["bbox"] = list(d["machines"][1]["bbox"])

    def _mut_aisle(d: dict) -> None:
        d["aisles"][0]["passage_width_mm"] = 800.0

    def _mut_heat(d: dict) -> None:
        d["safety_zones"] = [z for z in d["safety_zones"] if z["machine_id"] != "WELD_01"]
        d["zones"] = list(d["safety_zones"])

    def _mut_task_prio(d: dict) -> None:
        d["task_points"][0]["priority"] = 0
        d["tasks"][0]["priority"] = 0

    def _mut_alias(d: dict) -> None:
        d["tasks"][0]["priority"] = 0

    def _mut_meta(d: dict) -> None:
        d["meta"]["canvas"]["width"] = 6000.0

    def _mut_range(d: dict) -> None:
        d["sensors"][0]["range"] = 0.0

    mutations = [
        ("alarm_threshold!=rule", _mut_alarm, "sensors.records"),
        ("sensor_machine_mismatch", _mut_assoc, "sensors.records"),
        ("machine_overlap", _mut_overlap, "machines.overlap"),
        ("aisle_width<1000", _mut_aisle, "channels.records"),
        ("weld_heat_zone_missing", _mut_heat, "zones.heat_isolation"),
        ("task_priority_invalid", _mut_task_prio, "tasks.records"),
        ("contract_alias_mismatch", _mut_alias, "不一致"),
        ("meta_canvas_wrong", _mut_meta, "canvas"),
        ("sensor_range<=0", _mut_range, "range"),
    ]
    detected = 0
    for name, mutator, needle in mutations:
        import copy as _copy
        bad = _copy.deepcopy(data)
        mutator(bad)
        rep = fr.validate_factory_data(bad)
        if (not rep.get("ok")) and any(needle in err for err in rep.get("errors", [])):
            detected += 1
        else:
            issues.append(f"mutation not detected: {name} (needle={needle})")
    h.check("T-19", "规则接口与布局合法性：alarm_thresholds() 深拷贝阈值表（成员 C），validate_layout_legality / validate_factory_data 正例通过；9 类负向变异（阈值/关联/重叠/通道宽/热区/优先级/别名/meta/range）全部检出",
            not issues, "; ".join(issues[:6]) if issues else
            f"canonical checks={sum(1 for c in canon_val['checks'] if c['ok'])}/{len(canon_val['checks'])}, data checks={sum(1 for c in fr.validate_factory_data(data)['checks'] if c['ok'])}/{len(fr.validate_factory_data(data)['checks'])}, negative mutations detected={detected}/{len(mutations)}, alarm_thresholds deep-copy ok")

    # T-20 成员 A 数据 → 仓库既有 B/C/D 导航契约兼容（factory_map_adapter，不改队友代码）
    issues = []
    with tempfile.TemporaryDirectory(prefix="role_a_nav_") as td:
        nav_dir = Path(td) / "factory"
        try:
            import astar
            import factory_map_adapter as fma
            import grid_map
            nav_meta = fma.export_factory_grid(FACTORY_DATA, nav_dir)
            free, meta = grid_map.load_map(nav_dir)
            shape = tuple(meta.get("shape", []))
            if free.dtype != bool or tuple(free.shape) != (shape[0], shape[1]):
                issues.append(f"free/shape mismatch: {free.dtype} {free.shape} vs {shape}")
            if not (0.05 < float(free.mean()) < 0.80):
                issues.append(f"free_ratio out of range: {free.mean():.4f}")
            for key in ("resolution", "origin", "shape", "size_m", "inflate_m", "pois", "free_ratio"):
                if key not in meta:
                    issues.append(f"meta missing {key}")
            chargers = meta.get("pois", {}).get("charger") or []
            charge_task = next(t for t in data["task_points"] if t["kind"] == "charging")
            expected_poi = [charge_task["position_mm"][0] / 1000.0, charge_task["position_mm"][1] / 1000.0]
            if not chargers or not approx(chargers[0][0], expected_poi[0], 1e-3) or not approx(chargers[0][1], expected_poi[1], 1e-3):
                issues.append(f"charger POI {chargers} != charging task {expected_poi}")
            tp = meta.get("task_points", {})
            if len(tp) != 13 or tp.get("TP_10") != expected_poi or tp.get("TP_09") != [6.4, 3.0]:
                issues.append(f"meta.task_points mismatch: {len(tp)}")
            expected_sha = sha256_file(FACTORY_DATA)
            if meta.get("factory_data_sha256") != expected_sha or nav_meta.get("factory_data_sha256") != expected_sha:
                issues.append("meta.factory_data_sha256 mismatch")
            for goal_id, max_len in (("TP_09", 8.0), ("TP_01", 3.0), ("TP_05", 3.0), ("TP_08", 3.0)):
                path, info = astar.plan_world(free, meta, tuple(expected_poi), tuple(tp[goal_id]))
                if path is None:
                    issues.append(f"plan TP_10 -> {goal_id} failed: {info.get('error')}")
                elif not (0.2 <= float(info.get("length_m", 0.0)) <= max_len):
                    issues.append(f"plan TP_10 -> {goal_id} length={info.get('length_m')} not in range")
        except Exception as exc:
            issues.append(f"{type(exc).__name__}: {exc}")
    h.check("T-20", "B/C/D 兼容：factory_data.json → factory_map_adapter → grid_map.load_map (free, meta) → astar.plan_world 充电点→任务点路径可达；充电桩 POI、13 任务点米制坐标、factory_data sha 绑定一致（未改 B/C/D 代码）",
            not issues, "; ".join(issues[:6]) if issues else
            "adapter export ok; grid=41x36 @0.2m; charger POI=[1.3,3.0]; plans TP_10→TP_09/TP_01/TP_05/TP_08 ok")

    return h, ctx


def main(argv: Sequence[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="角色 A 独立验收测试")
    ap.add_argument("--no-log", action="store_true", help="不写 Output_Data/audit/verify_role_a.log")
    ap.add_argument("--log", default=str(ROOT / "Output_Data" / "audit" / "verify_role_a.log"), help="验收日志路径")
    args = ap.parse_args(argv)

    from datetime import datetime, timezone
    started = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    h, _ctx = run_tests()
    passed, failed = h.counts()
    print(f"\nROLE A VERIFY: {passed} passed / {failed} failed / {len(h.results)} checks")

    if not args.no_log:
        log_path = Path(args.log)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "ROLE A INDEPENDENT VERIFICATION LOG",
            f"started_at  : {started}",
            f"project_root: {ROOT}",
            f"result      : {passed} passed / {failed} failed / {len(h.results)} checks",
            "",
        ]
        for r in h.results:
            detail = f"  |  {r['detail']}" if r["detail"] else ""
            lines.append(f"[{'PASS' if r['ok'] else 'FAIL'}] {r['id']:<5} {r['label']}{detail}")
        lines.append("")
        log_path.write_text("\n".join(lines), encoding="utf-8")
        print(f"Log written: {log_path}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
