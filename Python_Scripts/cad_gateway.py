#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""角色 A · CAD 网关：DXF 读写、XDATA、空间查询、可选 DWG 导出与更新审计。

命令行示例::

    python Python_Scripts/cad_gateway.py info CAD_Models/factory_layout.dxf
    python Python_Scripts/cad_gateway.py query CAD_Models/factory_layout.dxf --layer A-SENS --xdata machine_id=CNC_02
    python Python_Scripts/cad_gateway.py query CAD_Models/factory_layout.dxf --bbox 150,2500,1050,3500 --entity TASK
    python Python_Scripts/cad_gateway.py nearest CAD_Models/factory_layout.dxf --point 1200,3300 --layer A-EQPM
    python Python_Scripts/cad_gateway.py export-dwg CAD_Models/factory_layout.dxf CAD_Models/factory_layout.dwg

XDATA 约定：应用名 ``FACTORY_A``，每个 1000 字符串标签为 ``key=value``；
领域实体的类别记录在 ``entity`` 键（MACHINE/SENSOR/OBSTACLE/TASK/LOADING_PORT/
SAFETY_ZONE/AISLE/WALL），其余键见 layout_generator.py。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

import ezdxf

CAD_DIR = Path(__file__).resolve().parent
ROOT = CAD_DIR.parent
for _path in (ROOT, CAD_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from factory_rules import APP_ID, SCHEMA_VERSION  # noqa: E402

DEFAULT_AUDIT_PATH = ROOT / "Output_Data" / "audit" / "cad_update_audit.json"

_XDATA_APPID = APP_ID


class CadGatewayError(RuntimeError):
    """CAD 网关异常。"""


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_file(path: Union[str, Path]) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def rel_path(path: Union[str, Path], base: Optional[Union[str, Path]] = None) -> str:
    """返回相对项目根目录的 POSIX 风格路径；位于根目录外则返回绝对路径。"""
    p = Path(path).resolve()
    b = Path(base or ROOT).resolve()
    try:
        return p.relative_to(b).as_posix()
    except ValueError:
        return p.as_posix()


def _fmt_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int,)):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CadGatewayError(f"XDATA 数值非法: {value!r}")
        if value.is_integer():
            return str(int(value))
        return format(value, ".10g")
    return str(value).replace("\n", " ").replace("\r", " ")


def _parse_value(text: str) -> str:
    return text


def register_appid(doc: Any, appid: str = _XDATA_APPID) -> None:
    if not doc.appids.has_entry(appid):
        doc.appids.add(appid)


def set_entity_xdata(entity: Any, payload: Mapping[str, Any], appid: str = _XDATA_APPID) -> None:
    """把扁平 key/value 写入实体 XDATA（1000 字符串标签，自动注册 APPID）。"""
    doc = entity.doc
    register_appid(doc, appid)
    tags: List[Tuple[int, str]] = []
    for key, value in payload.items():
        if not isinstance(key, str) or not key or "=" in key:
            raise CadGatewayError(f"非法 XDATA 键: {key!r}")
        text = f"{key}={_fmt_value(value)}"
        if len(text.encode("utf-8")) > 250:
            raise CadGatewayError(f"XDATA 标签过长: {key}")
        tags.append((1000, text))
    entity.set_xdata(appid, tags)


def get_entity_xdata(entity: Any, appid: str = _XDATA_APPID) -> Dict[str, str]:
    """读取 key=value 形式的 XDATA；无该 APPID 时返回空字典。"""
    try:
        tags = entity.get_xdata(appid)
    except Exception:
        return {}
    result: Dict[str, str] = {}
    for code, value in tags:
        if int(code) == 1000:
            text = str(value)
            if "=" in text:
                k, v = text.split("=", 1)
                result[k] = v
    return result


def xdata_float(xd: Mapping[str, str], key: str) -> float:
    if key not in xd:
        raise CadGatewayError(f"XDATA 缺少字段 {key}")
    try:
        return float(xd[key])
    except ValueError as exc:
        raise CadGatewayError(f"XDATA 字段 {key}={xd[key]!r} 不是数值") from exc


def xdata_int(xd: Mapping[str, str], key: str) -> int:
    val = xdata_float(xd, key)
    if abs(val - round(val)) > 1e-9:
        raise CadGatewayError(f"XDATA 字段 {key}={xd[key]!r} 不是整数")
    return int(round(val))


def xdata_str(xd: Mapping[str, str], key: str, default: Optional[str] = None) -> str:
    if key not in xd:
        if default is not None:
            return default
        raise CadGatewayError(f"XDATA 缺少字段 {key}")
    return xd[key]


# ---------------------------------------------------------------------------
# 实体几何解析
# ---------------------------------------------------------------------------
def _lwpolyline_points(entity: Any) -> List[Tuple[float, float]]:
    return [(float(p[0]), float(p[1])) for p in entity.get_points("xy")]


def entity_geometry(entity: Any) -> Dict[str, Any]:
    """返回实体几何摘要（points/rect/center/radius/bbox 等）。"""
    etype = entity.dxftype()
    if etype == "LWPOLYLINE":
        pts = _lwpolyline_points(entity)
        if not pts:
            return {"dxftype": etype, "points": [], "closed": bool(entity.closed), "bbox": None}
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        bbox = [min(xs), min(ys), max(xs), max(ys)]
        geo: Dict[str, Any] = {
            "dxftype": etype,
            "points": [[x, y] for x, y in pts],
            "closed": bool(entity.closed),
            "bbox": bbox,
        }
        if len(pts) == 4:
            geo["rect"] = bbox
        return geo
    if etype == "CIRCLE":
        c = entity.dxf.center
        r = float(entity.dxf.radius)
        return {
            "dxftype": etype,
            "center": [float(c.x), float(c.y)],
            "radius": r,
            "bbox": [float(c.x) - r, float(c.y) - r, float(c.x) + r, float(c.y) + r],
        }
    if etype == "LINE":
        s, e = entity.dxf.start, entity.dxf.end
        xs, ys = [float(s.x), float(e.x)], [float(s.y), float(e.y)]
        return {
            "dxftype": etype,
            "start": [float(s.x), float(s.y)],
            "end": [float(e.x), float(e.y)],
            "bbox": [min(xs), min(ys), max(xs), max(ys)],
        }
    if etype == "TEXT":
        p = entity.dxf.insert
        return {"dxftype": etype, "text": str(entity.dxf.text), "bbox": None}
    return {"dxftype": etype, "bbox": None}


def _shape_distance(feature: Mapping[str, Any], point: Sequence[float]) -> float:
    """点到要素几何形状的距离（内部为 0）。"""
    x, y = float(point[0]), float(point[1])
    dxf = feature.get("dxftype")
    if dxf == "CIRCLE":
        cx, cy = feature["center"]
        return max(0.0, math.hypot(x - cx, y - cy) - float(feature["radius"]))
    if dxf == "LWPOLYLINE" and feature.get("bbox"):
        x0, y0, x1, y1 = feature["bbox"]
        ddx = max(x0 - x, 0.0, x - x1)
        ddy = max(y0 - y, 0.0, y - y1)
        return math.hypot(ddx, ddy)
    if dxf == "LINE" and feature.get("start") and feature.get("end"):
        (ax, ay), (bx, by) = feature["start"], feature["end"]
        vx, vy = bx - ax, by - ay
        denom = vx * vx + vy * vy
        t = 0.0 if denom == 0 else max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / denom))
        return math.hypot(x - (ax + t * vx), y - (ay + t * vy))
    bbox = feature.get("bbox")
    if bbox:
        ddx = max(bbox[0] - x, 0.0, x - bbox[2])
        ddy = max(bbox[1] - y, 0.0, y - bbox[3])
        return math.hypot(ddx, ddy)
    return float("inf")


def _contains_point(feature: Mapping[str, Any], point: Sequence[float], tol: float = 1e-9) -> bool:
    x, y = float(point[0]), float(point[1])
    dxf = feature.get("dxftype")
    if dxf == "CIRCLE":
        cx, cy = feature["center"]
        return math.hypot(x - cx, y - cy) <= float(feature["radius"]) + tol
    if dxf in ("LWPOLYLINE", "LINE") and feature.get("bbox"):
        x0, y0, x1, y1 = feature["bbox"]
        return x0 - tol <= x <= x1 + tol and y0 - tol <= y <= y1 + tol
    return False


def _bbox_intersects(a: Sequence[float], b: Sequence[float], tol: float = 1e-9) -> bool:
    return not (a[2] < b[0] - tol or b[2] < a[0] - tol or
                a[3] < b[1] - tol or b[3] < a[1] - tol)


# ---------------------------------------------------------------------------
# 网关
# ---------------------------------------------------------------------------
class CadGateway:
    """DXF 访问、XDATA 读写、空间查询、DWG 导出与审计日志。"""

    def __init__(self, appid: str = APP_ID, audit_path: Optional[Union[str, Path]] = None):
        self.appid = appid
        self.audit_path = Path(audit_path) if audit_path else DEFAULT_AUDIT_PATH

    # -- 文档 --------------------------------------------------------------
    def open_dxf(self, path: Union[str, Path]) -> Any:
        p = Path(path)
        if not p.exists():
            raise CadGatewayError(f"DXF 文件不存在: {p}")
        try:
            return ezdxf.readfile(str(p))
        except Exception as exc:
            raise CadGatewayError(f"无法读取 DXF {p}: {exc}") from exc

    def features(self, source: Union[str, Path, Any], include_unlabeled: bool = False) -> List[Dict[str, Any]]:
        """读取所有带 FACTORY_A XDATA 的模型空间实体（含几何摘要）。"""
        doc = source if hasattr(source, "modelspace") else self.open_dxf(source)
        out: List[Dict[str, Any]] = []
        for entity in doc.modelspace():
            xd = get_entity_xdata(entity, self.appid)
            if not xd and not include_unlabeled:
                continue
            rec: Dict[str, Any] = {
                "handle": str(entity.dxf.handle),
                "layer": str(entity.dxf.layer),
                "dxftype": entity.dxftype(),
                "entity": xd.get("entity"),
                "id": xd.get("id"),
                "xdata": dict(xd),
            }
            rec.update(entity_geometry(entity))
            out.append(rec)
        out.sort(key=lambda r: (str(r.get("entity") or ""), str(r.get("id") or ""), r["handle"]))
        return out

    # -- 空间查询 ----------------------------------------------------------
    def query(self, source: Union[str, Path, Any], *, layer: Optional[str] = None,
              entity: Optional[str] = None, feature_id: Optional[str] = None,
              xdata: Optional[Mapping[str, Any]] = None,
              bbox: Optional[Sequence[float]] = None,
              contains_point: Optional[Sequence[float]] = None,
              near: Optional[Sequence[float]] = None) -> List[Dict[str, Any]]:
        """按图层/类别/ID/XDATA/包围盒/包含点/邻近半径组合过滤，返回带几何的要素列表。

        ``near`` 为 ``(x, y, radius)``，按点到形状的距离 <= radius 过滤，并补充 ``distance_mm``。
        """
        items = self.features(source)
        result: List[Dict[str, Any]] = []
        for rec in items:
            if layer is not None and rec["layer"] != layer:
                continue
            if entity is not None and rec.get("entity") != entity:
                continue
            if feature_id is not None and rec.get("id") != feature_id:
                continue
            if xdata:
                ok = True
                for k, v in xdata.items():
                    if rec["xdata"].get(k) != _fmt_value(v):
                        ok = False
                        break
                if not ok:
                    continue
            if bbox is not None:
                if not rec.get("bbox") or not _bbox_intersects(rec["bbox"], bbox):
                    continue
            if contains_point is not None and not _contains_point(rec, contains_point):
                continue
            if near is not None:
                nx, ny, radius = float(near[0]), float(near[1]), float(near[2])
                dist = _shape_distance(rec, (nx, ny))
                if dist > radius + 1e-9:
                    continue
                rec = dict(rec)
                rec["distance_mm"] = round(dist, 3)
            result.append(rec)
        return result

    def nearest(self, source: Union[str, Path, Any], point: Sequence[float], *,
                layer: Optional[str] = None, entity: Optional[str] = None,
                xdata: Optional[Mapping[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """返回距离给定点最近的要素（按到形状的距离，内部为 0），附加 distance_mm。"""
        x, y = float(point[0]), float(point[1])
        candidates = self.query(source, layer=layer, entity=entity, xdata=xdata)
        best: Optional[Dict[str, Any]] = None
        best_key: Optional[Tuple[float, str, str]] = None
        for rec in candidates:
            dist = _shape_distance(rec, (x, y))
            key = (round(dist, 9), str(rec.get("id") or ""), rec["handle"])
            if best_key is None or key < best_key:
                best_key = key
                best = rec
        if best is None:
            return None
        out = dict(best)
        out["distance_mm"] = round(float(best_key[0]), 3)  # type: ignore[index]
        return out

    # -- 文档信息 ----------------------------------------------------------
    def document_info(self, source: Union[str, Path, Any]) -> Dict[str, Any]:
        doc = source if hasattr(source, "modelspace") else self.open_dxf(source)
        msp = list(doc.modelspace())
        by_layer: Dict[str, int] = {}
        by_type: Dict[str, int] = {}
        by_entity: Dict[str, int] = {}
        xdata_count = 0
        for e in msp:
            layer = str(e.dxf.layer)
            etype = e.dxftype()
            by_layer[layer] = by_layer.get(layer, 0) + 1
            by_type[etype] = by_type.get(etype, 0) + 1
            xd = get_entity_xdata(e, self.appid)
            if xd:
                xdata_count += 1
                ent = xd.get("entity", "<missing>")
                by_entity[ent] = by_entity.get(ent, 0) + 1
        return {
            "dxfversion": doc.dxfversion,
            "insunits": int(doc.header.get("$INSUNITS", -1)),
            "measurement": int(doc.header.get("$MEASUREMENT", -1)),
            "entity_count": len(msp),
            "xdata_entity_count": xdata_count,
            "appid_registered": bool(doc.appids.has_entry(self.appid)),
            "entities_by_layer": dict(sorted(by_layer.items())),
            "entities_by_type": dict(sorted(by_type.items())),
            "xdata_entities_by_entity": dict(sorted(by_entity.items())),
            "layers": sorted(l.dxf.name for l in doc.layers),
        }

    # -- 审计日志 ----------------------------------------------------------
    def append_audit(self, entry: Mapping[str, Any], *, reset: bool = False,
                     audit_path: Optional[Union[str, Path]] = None) -> Dict[str, Any]:
        path = Path(audit_path) if audit_path else self.audit_path
        path.parent.mkdir(parents=True, exist_ok=True)
        if reset or not path.exists():
            log: Dict[str, Any] = {
                "schema_version": SCHEMA_VERSION,
                "appid": self.appid,
                "audit_path": rel_path(path),
                "updates": [],
            }
        else:
            try:
                log = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(log, dict) or not isinstance(log.get("updates"), list):
                    raise ValueError("invalid audit structure")
            except Exception:
                log = {
                    "schema_version": SCHEMA_VERSION,
                    "appid": self.appid,
                    "audit_path": rel_path(path),
                    "updates": [],
                }
        item = dict(entry)
        item["seq"] = len(log["updates"]) + 1
        # 固定键顺序：seq/timestamp/action/status 在前
        ordered = {
            "seq": item.pop("seq"),
            "timestamp": item.pop("timestamp", utc_now()),
            "action": item.pop("action", "unspecified"),
            "status": item.pop("status", "ok"),
        }
        ordered.update(item)
        log["updates"].append(ordered)
        updates = log["updates"]
        log["updated_at"] = ordered["timestamp"]
        log["summary"] = {
            "updates": len(updates),
            "dxf_updates": sum(1 for u in updates if str(u.get("action", "")).startswith("generate_")
                               and u.get("status") == "ok"),
            "dwg_exported": any(u.get("action") == "export_dwg" and u.get("status") == "exported"
                                for u in updates),
            "errors": sum(1 for u in updates if u.get("status") in ("failed", "error")),
            "last_status": updates[-1].get("status", "unknown"),
        }
        path.write_text(json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return log

    def save_dxf(self, doc: Any, path: Union[str, Path], *, operation: str = "save_dxf",
                 reset_audit: bool = False, audit_path: Optional[Union[str, Path]] = None,
                 extra: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        """保存 DXF 并通过网关写入更新审计条目，返回该条目。"""
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        # 可复现保存：固定 DXF 元数据（时间戳/GUID）并排序 CLASSES，保证多次生成字节一致。
        previous_meta_flag = bool(ezdxf.options.write_fixed_meta_data_for_testing)
        try:
            ezdxf.options.write_fixed_meta_data_for_testing = True
            doc.update_all()
            from collections import OrderedDict
            doc.classes.classes = OrderedDict(
                sorted(doc.classes.classes.items(), key=lambda item: (item[0][0], item[0][1]))
            )
            doc.saveas(str(out))
        finally:
            ezdxf.options.write_fixed_meta_data_for_testing = previous_meta_flag
        info = self.document_info(doc)
        entry: Dict[str, Any] = {
            "timestamp": utc_now(),
            "action": operation,
            "status": "ok",
            "path": rel_path(out),
            "bytes": out.stat().st_size,
            "sha256": sha256_file(out),
            "dxfversion": info["dxfversion"],
            "insunits": info["insunits"],
            "measurement": info["measurement"],
            "entity_count": info["entity_count"],
            "xdata_entity_count": info["xdata_entity_count"],
            "xdata_entities_by_entity": info["xdata_entities_by_entity"],
            "layers_used": sorted(info["entities_by_layer"].keys()),
            "audit_reset": bool(reset_audit),
        }
        if extra:
            entry.update(extra)
        self.append_audit(entry, reset=reset_audit, audit_path=audit_path)
        return entry

    # -- 可选 DWG 导出 -----------------------------------------------------
    def export_dwg(self, dxf_path: Union[str, Path], dwg_path: Optional[Union[str, Path]] = None,
                   *, audit_path: Optional[Union[str, Path]] = None, reset_audit: bool = False,
                   create_if_not_exists: bool = False,
                   record_audit: bool = True) -> Dict[str, Any]:
        """通过 AutoCAD COM 把 DXF 另存为 DWG；AutoCAD 不可用时返回 skipped，不抛异常。"""
        src = Path(dxf_path).resolve()
        dst = Path(dwg_path).resolve() if dwg_path else src.with_suffix(".dwg")
        entry: Dict[str, Any] = {
            "timestamp": utc_now(),
            "action": "export_dwg",
            "status": "skipped",
            "method": "AutoCAD COM (pyautocad)",
            "source_dxf": rel_path(src),
            "output_dwg": rel_path(dst),
            "detail": "",
        }
        if src.exists():
            entry["source_sha256"] = sha256_file(src)
        else:
            entry["status"] = "failed"
            entry["detail"] = f"DXF 不存在: {src}"
            if record_audit:
                self.append_audit(entry, reset=reset_audit, audit_path=audit_path)
            return entry

        acad = None
        doc = None
        try:
            from pyautocad import Autocad
            acad = Autocad(create_if_not_exists=create_if_not_exists, visible=True)
        except Exception as exc:
            entry["status"] = "skipped"
            entry["detail"] = f"AutoCAD 不可用或未启动: {type(exc).__name__}: {exc}"
            if record_audit:
                self.append_audit(entry, reset=reset_audit, audit_path=audit_path)
            return entry

        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists():
                dst.unlink()
            app = acad.app
            try:
                app.Visible = True
            except Exception:
                pass
            try:
                acad.doc.SetVariable("FILEDIA", 0)
            except Exception:
                pass
            docs = app.Documents
            try:
                doc = docs.Open(str(src))
            except Exception:
                doc = docs.Open(str(src), False)
            try:
                doc.SetVariable("FILEDIA", 0)
            except Exception:
                pass
            doc.SaveAs(str(dst))
            try:
                doc.Close(False)
            except Exception:
                pass
            doc = None
            if dst.exists() and dst.stat().st_size > 5000:
                entry["status"] = "exported"
                entry["bytes"] = dst.stat().st_size
                entry["sha256"] = sha256_file(dst)
                entry["detail"] = "AutoCAD COM Documents.Open(dxf) + SaveAs(dwg) 成功"
            else:
                entry["status"] = "failed"
                entry["detail"] = "SaveAs 后未找到有效 DWG 文件"
        except Exception as exc:
            entry["status"] = "failed"
            entry["detail"] = f"{type(exc).__name__}: {exc}"
        finally:
            if doc is not None:
                try:
                    doc.Close(False)
                except Exception:
                    pass

        if record_audit:
            self.append_audit(entry, reset=reset_audit, audit_path=audit_path)
        return entry


# ---------------------------------------------------------------------------
# 命令行
# ---------------------------------------------------------------------------
def _parse_pair(text: str) -> Tuple[float, float]:
    parts = [p.strip() for p in text.split(",")]
    if len(parts) != 2:
        raise argparse.ArgumentTypeError("需要 x,y")
    return (float(parts[0]), float(parts[1]))


def _parse_bbox(text: str) -> Tuple[float, float, float, float]:
    parts = [p.strip() for p in text.split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("需要 x0,y0,x1,y1")
    x0, y0, x1, y1 = (float(v) for v in parts)
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    return (x0, y0, x1, y1)


def _parse_near(text: str) -> Tuple[float, float, float]:
    parts = [p.strip() for p in text.split(",")]
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("需要 x,y,radius")
    return (float(parts[0]), float(parts[1]), float(parts[2]))


def _parse_kv(items: Optional[List[str]]) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for item in items or []:
        if "=" not in item:
            raise SystemExit(f"--xdata 需要 key=value，收到 {item!r}")
        k, v = item.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def _add_filter_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--layer", default=None, help="按图层过滤，如 A-SENS")
    p.add_argument("--entity", default=None, help="按 XDATA entity 过滤，如 MACHINE/SENSOR/TASK")
    p.add_argument("--id", dest="feature_id", default=None, help="按 XDATA id 过滤，如 CNC_01")
    p.add_argument("--xdata", action="append", metavar="KEY=VALUE", help="按 XDATA 键值过滤，可重复")


def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="角色 A CAD 网关：信息、空间查询、可选 DWG 导出")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_info = sub.add_parser("info", help="输出 DXF 文档与 XDATA 摘要")
    p_info.add_argument("dxf")
    p_info.add_argument("--audit", default=str(DEFAULT_AUDIT_PATH))

    p_query = sub.add_parser("query", help="按图层/XDATA/包围盒/点/半径联合查询")
    p_query.add_argument("dxf")
    _add_filter_args(p_query)
    p_query.add_argument("--bbox", type=_parse_bbox, default=None, help="x0,y0,x1,y1")
    p_query.add_argument("--contains", type=_parse_pair, default=None, help="x,y 包含点")
    p_query.add_argument("--near", type=_parse_near, default=None, help="x,y,radius")
    p_query.add_argument("--audit", default=str(DEFAULT_AUDIT_PATH))
    p_query.add_argument("--pretty", action="store_true")

    p_near = sub.add_parser("nearest", help="查询距给定点最近的要素")
    p_near.add_argument("dxf")
    p_near.add_argument("--point", type=_parse_pair, required=True, help="x,y")
    _add_filter_args(p_near)
    p_near.add_argument("--audit", default=str(DEFAULT_AUDIT_PATH))

    p_dwg = sub.add_parser("export-dwg", help="可选：通过 AutoCAD COM 把 DXF 另存为 DWG")
    p_dwg.add_argument("dxf")
    p_dwg.add_argument("dwg", nargs="?", default=None)
    p_dwg.add_argument("--audit", default=str(DEFAULT_AUDIT_PATH))
    p_dwg.add_argument("--reset-audit", action="store_true", help="清空并重写更新审计日志")
    p_dwg.add_argument("--create-acad", action="store_true", help="AutoCAD 未运行时尝试启动")

    args = ap.parse_args(argv)
    gw = CadGateway(audit_path=getattr(args, "audit", DEFAULT_AUDIT_PATH))

    if args.cmd == "info":
        info = gw.document_info(args.dxf)
        info["path"] = rel_path(args.dxf)
        print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "query":
        rows = gw.query(
            args.dxf, layer=args.layer, entity=args.entity, feature_id=args.feature_id,
            xdata=_parse_kv(args.xdata), bbox=args.bbox, contains_point=args.contains, near=args.near,
        )
        payload = {"count": len(rows), "features": rows}
        print(json.dumps(payload, ensure_ascii=False, indent=2 if args.pretty else None))
        return 0

    if args.cmd == "nearest":
        row = gw.nearest(args.dxf, args.point, layer=args.layer, entity=args.entity,
                         xdata=_parse_kv(args.xdata))
        print(json.dumps({"query_point": list(args.point), "nearest": row}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "export-dwg":
        entry = gw.export_dwg(args.dxf, args.dwg, reset_audit=args.reset_audit,
                              create_if_not_exists=args.create_acad)
        print(json.dumps(entry, ensure_ascii=False, indent=2))
        return 0 if entry.get("status") in ("exported", "skipped") else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
