#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""角色 A · A4 图框、标题栏、右侧明细栏与纸面/模型坐标换算。

图纸约定（GB/T 14689-2008 / GB/T 10609.1-2008 / GB/T 14691-1993）：
* A4 横式 297 mm x 210 mm；装订边 a=25 mm，其余边 c=5 mm；
* 标题栏 180 mm x 56 mm，置于图框右下角 (112,5)-(292,61)；
* 比例 1:50，工厂模型原点 (0,0) 对应纸面 (42,70) mm；
* 文字采用 ``Standard`` 样式（simfang.ttf，仿宋），字高只使用 1.8/2.5/5.0 mm 系列值。

所有 ``*_paper`` 参数单位为纸面 mm，内部按 1:50 换算到 DXF 模型空间 mm。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

from ezdxf.enums import TextEntityAlignment

_CAD_DIR = Path(__file__).resolve().parent
_ROOT = _CAD_DIR.parent
for _path in (_ROOT, _CAD_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from factory_rules import (
    APP_ID,
    FRAME_MARGINS_MM,
    INNER_FRAME_PAPER_MM,
    LAYOUT_PAPER_ORIGIN_MM,
    PANEL_PAPER_BOUNDS_MM,
    PAPER_HEIGHT_MM,
    PAPER_WIDTH_MM,
    SCALE_DENOMINATOR,
    SENSOR_TYPES,
    TEXT_FONT_FILE,
    TEXT_HEIGHT_SERIES_MM,
    TEXT_STYLE_NAME,
    TEXT_WIDTH_FACTOR,
    TITLE_BLOCK_PAPER_MM,
)

PaperPoint = Tuple[float, float]
PaperBBox = Tuple[float, float, float, float]


# ---------------------------------------------------------------------------
# 坐标换算与文字尺寸估算
# ---------------------------------------------------------------------------
def paper_to_model(px: float, py: float) -> PaperPoint:
    ox, oy = LAYOUT_PAPER_ORIGIN_MM
    return ((px - ox) * SCALE_DENOMINATOR, (py - oy) * SCALE_DENOMINATOR)


def model_to_paper(x: float, y: float) -> PaperPoint:
    ox, oy = LAYOUT_PAPER_ORIGIN_MM
    return (ox + x / SCALE_DENOMINATOR, oy + y / SCALE_DENOMINATOR)


def paper_len_to_model(mm: float) -> float:
    return mm * SCALE_DENOMINATOR


def model_len_to_paper(mm: float) -> float:
    return mm / SCALE_DENOMINATOR


def char_width_em(ch: str) -> float:
    """保守估算单字宽度（em）：非 ASCII / 中文按 1.05，ASCII 按 0.7（含空格）。"""
    return 1.05 if ord(ch) > 127 else 0.7


def text_width_paper_mm(text: str, height_mm: float, width_factor: float = TEXT_WIDTH_FACTOR) -> float:
    return sum(char_width_em(c) for c in str(text)) * height_mm * width_factor


def text_bbox_paper(text: str, px: float, py: float, height_mm: float,
                    rotation: float = 0.0, width_factor: float = TEXT_WIDTH_FACTOR) -> PaperBBox:
    """估算居中文字的纸面包围盒（支持 0/90/180/270 度）。"""
    w = text_width_paper_mm(text, height_mm, width_factor)
    h = height_mm
    if int(round(rotation)) % 180 == 90:
        w, h = h, w
    return (px - w / 2.0, py - h / 2.0, px + w / 2.0, py + h / 2.0)


# ---------------------------------------------------------------------------
# 绘图基元
# ---------------------------------------------------------------------------
def add_line_paper(msp: Any, x0: float, y0: float, x1: float, y1: float, layer: str) -> Any:
    return msp.add_line(paper_to_model(x0, y0), paper_to_model(x1, y1),
                        dxfattribs={"layer": layer})


def add_rect_paper(msp: Any, x0: float, y0: float, x1: float, y1: float, layer: str) -> Any:
    pts = [paper_to_model(x0, y0), paper_to_model(x1, y0),
           paper_to_model(x1, y1), paper_to_model(x0, y1)]
    return msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})


def add_text_paper(msp: Any, text: str, px: float, py: float, height_mm: float,
                   layer: str = "A-TEXT", rotation: float = 0.0,
                   style: str = TEXT_STYLE_NAME) -> Any:
    """在纸面坐标 (px,py) 居中写文字，模型字高 = 纸面字高 x 50。"""
    mx, my = paper_to_model(px, py)
    ent = msp.add_text(
        str(text),
        height=float(height_mm) * SCALE_DENOMINATOR,
        dxfattribs={"layer": layer, "style": style, "rotation": float(rotation)},
    )
    ent.set_placement((mx, my), align=TextEntityAlignment.MIDDLE_CENTER)
    return ent


def _add_table(msp: Any, x0: float, top: float, col_widths: Sequence[float],
               rows: Sequence[Sequence[str]], header_h: float, row_h: float,
               *, header_text_h: float = 2.5, body_text_h: float = 1.8,
               lines_layer: str = "A-TABLE", text_layer: str = "A-TEXT") -> float:
    """绘制表格（表头 + 数据行），返回表格底边 y（纸面 mm）。"""
    if not rows:
        raise ValueError("表格至少需要一行")
    width = sum(col_widths)
    header = rows[0]
    body = rows[1:]
    if any(len(r) != len(col_widths) for r in rows):
        raise ValueError(f"表格列数不一致: {[len(r) for r in rows]} vs {len(col_widths)}")
    bottom = top - header_h - row_h * len(body)

    # 外框与横线
    add_rect_paper(msp, x0, bottom, x0 + width, top, lines_layer)
    y = top - header_h
    add_line_paper(msp, x0, y, x0 + width, y, lines_layer)
    for i in range(1, len(body)):
        yy = top - header_h - row_h * i
        add_line_paper(msp, x0, yy, x0 + width, yy, lines_layer)
    # 竖线（含外框两侧由外框提供，仅画内部竖线）
    col_edges = [x0]
    for w in col_widths:
        col_edges.append(col_edges[-1] + float(w))
    for xx in col_edges[1:-1]:
        add_line_paper(msp, xx, bottom, xx, top, lines_layer)

    # 表头
    cell_centers_x = [(col_edges[i] + col_edges[i + 1]) / 2.0 for i in range(len(col_widths))]
    header_cy = top - header_h / 2.0
    for cx, value in zip(cell_centers_x, header):
        add_text_paper(msp, value, cx, header_cy, header_text_h, text_layer)
    # 数据行
    for r_idx, row in enumerate(body):
        cy = top - header_h - row_h * (r_idx + 0.5)
        for cx, value in zip(cell_centers_x, row):
            add_text_paper(msp, value, cx, cy, body_text_h, text_layer)
    return bottom


# ---------------------------------------------------------------------------
# 图框 / 标题栏
# ---------------------------------------------------------------------------
def draw_frame(msp: Any) -> None:
    """图纸边界（纸面 297x210）与内图框（左 25、其余 5）。"""
    add_rect_paper(msp, 0.0, 0.0, PAPER_WIDTH_MM, PAPER_HEIGHT_MM, "A-FRAME")
    x0, y0, x1, y1 = INNER_FRAME_PAPER_MM
    add_rect_paper(msp, x0, y0, x1, y1, "A-FRAME")


def draw_title_block(msp: Any) -> None:
    """GB/T 10609.1 风格标题栏：180 x 56 mm，位于内图框右下角。"""
    x0, y0, x1, y1 = TITLE_BLOCK_PAPER_MM
    add_rect_paper(msp, x0, y0, x1, y1, "A-TITLE")
    # 标题行底边 y=43；日期/签署行底边 y=25
    add_line_paper(msp, x0, 43.0, x1, 43.0, "A-TITLE")
    add_line_paper(msp, x0, 25.0, x1, 25.0, "A-TITLE")
    # 标题行竖向分隔
    add_line_paper(msp, 227.0, 43.0, 227.0, y1, "A-TITLE")
    # 数据行竖向分隔
    for xx in (160.0, 204.0, 248.0):
        add_line_paper(msp, xx, y0, xx, 43.0, "A-TITLE")

    # 标题行
    add_text_paper(msp, "数字孪生工厂布局图", 169.5, 52.0, 5.0, "A-TITLE")
    add_text_paper(msp, "FACTORY LAYOUT", 259.5, 53.6, 2.5, "A-TITLE")
    add_text_paper(msp, "STAGE: LAYOUT", 259.5, 48.6, 2.5, "A-TITLE")

    # 第 2 行
    centers = (136.0, 182.0, 226.0, 270.0)
    row2 = (
        ("项目 PROJECT", "数字孪生工厂"),
        ("图号 DRAWING NO.", "A-LAYOUT-01"),
        ("比例 SCALE", "1:50"),
        ("图幅 SHEET", "A4"),
    )
    for cx, (label, value) in zip(centers, row2):
        add_text_paper(msp, label, cx, 40.2, 1.8, "A-TITLE")
        add_text_paper(msp, value, cx, 31.8, 2.5, "A-TITLE")

    # 第 3 行
    row3 = (
        ("设计 DESIGN", "成员A"),
        ("审核 CHECK", "待审"),
        ("版本 REV", "1.0"),
        ("日期 DATE", "2026-12-27"),
    )
    for cx, (label, value) in zip(centers, row3):
        add_text_paper(msp, label, cx, 22.0, 1.8, "A-TITLE")
        add_text_paper(msp, value, cx, 13.5, 2.5, "A-TITLE")


# ---------------------------------------------------------------------------
# 右侧明细栏（由布局数据动态生成，保证与 DXF/XDATA/factory_data 一致）
# ---------------------------------------------------------------------------
def _compact_ids(ids: Sequence[str]) -> str:
    ids = list(ids)
    if not ids:
        return "-"
    if len(ids) == 1:
        return ids[0]
    nums: List[int] = []
    prefix = None
    for item in ids:
        head, _, tail = item.rpartition("_")
        if not head.isalnum() or not tail.isdigit():
            return ",".join(ids)
        prefix = head if prefix is None else prefix
        if head != prefix:
            return ",".join(ids)
        nums.append(int(tail))
    if nums == list(range(nums[0], nums[0] + len(nums))) and len(ids) > 1:
        return f"{ids[0]}-{ids[-1]}"
    return ",".join(ids)


def _fmt_num(v: float) -> str:
    return str(int(round(float(v))))


def _compact_geom(obstacle: Mapping[str, Any]) -> str:
    if obstacle["shape"] == "circle":
        cx, cy = obstacle["center"]
        return f"C {_fmt_num(cx)},{_fmt_num(cy)} r{_fmt_num(obstacle['radius'])}"
    x0, y0, x1, y1 = obstacle["rect"]
    return f"{_fmt_num(x0)},{_fmt_num(y0)} +{_fmt_num(x1 - x0)}x{_fmt_num(y1 - y0)}"


def panel_payload(layout: Mapping[str, Any]) -> Dict[str, Any]:
    """根据布局字典生成明细栏的全部表格/文字内容（纯数据，便于测试）。"""
    sensors_by_machine: Dict[str, List[Mapping[str, Any]]] = {m["id"]: [] for m in layout["machines"]}
    for s in sorted(layout["sensors"], key=lambda x: x["id"]):
        sensors_by_machine.setdefault(s["machine_id"], []).append(s)

    machine_rows: List[List[str]] = [["MACHINE", "TYPE", "RECT (mm)", "LOAD", "SENSORS"]]
    sensor_rows: List[List[str]] = [["MACHINE", "IDS", "TYPES"]]
    for m in layout["machines"]:
        ids = [s["id"] for s in sensors_by_machine.get(m["id"], [])]
        codes = [str(SENSOR_TYPES[s["type"]]["code"]) for s in sensors_by_machine.get(m["id"], [])]
        x0, y0, x1, y1 = m["rect"]
        machine_rows.append([
            m["id"], m["type"],
            f"{_fmt_num(x0)},{_fmt_num(y0)}-{_fmt_num(x1)},{_fmt_num(y1)}",
            f"{_fmt_num(m['load_limit_kg'])}kg", _compact_ids(ids),
        ])
        sensor_rows.append([m["id"], _compact_ids(ids), "/".join(codes)])

    display_obstacle_type = {"pillar": "pillar", "pallet": "pallet", "cabinet": "cabinet",
                             "waste": "waste", "forklift": "lift"}
    obstacle_rows: List[List[str]] = [["OBST.", "TYPE", "GEOM (mm)"]]
    for o in layout["obstacles"]:
        obstacle_rows.append([
            o["id"], display_obstacle_type.get(o["type"], o["type"]), _compact_geom(o),
        ])

    task_rows: List[List[str]] = [["ID", "KIND", "TARGET"]]
    for t in layout["task_points"]:
        task_rows.append([t["id"], t["kind"], t["target_id"] or "-"])

    return {
        "header": "FACTORY A LAYOUT DATA  |  STAGE: LAYOUT",
        "notes_title": "NOTES 说明",
        "notes": [
            "UNITS mm | SCALE 1:50 | SHEET A4 | XDATA APPID FACTORY_A",
            "COUNTS 7 MACHINES | 21 SENSORS | 7 OBSTACLES | 13 TASKS",
            "LINES AISLE cyan-center | SAFE amber-dashed | LOAD orange-dashed",
            "LIMITS T 65/80C | V 4.5/7.1mm/s | I 18/24A | S 0.2/0.5 | P 0.75/0.9MPa",
        ],
        "machine_rows": machine_rows,
        "sensor_rows": sensor_rows,
        "obstacle_rows": obstacle_rows,
        "task_rows": task_rows,
    }


def draw_data_panel(msp: Any, layout: Mapping[str, Any]) -> None:
    """绘制右侧 100 mm 宽明细栏：说明、机台表、传感器/障碍表、任务表。"""
    payload = panel_payload(layout)
    x0, _py0, x1, _py1 = PANEL_PAPER_BOUNDS_MM
    xc = (x0 + x1) / 2.0

    # 栏目抬头
    add_rect_paper(msp, x0, 190.5, x1, 198.0, "A-TABLE")
    add_text_paper(msp, payload["header"], xc, 194.25, 2.5, "A-TEXT")

    # 说明栏
    add_rect_paper(msp, x0, 171.0, x1, 189.5, "A-TABLE")
    add_text_paper(msp, payload["notes_title"], xc, 187.2, 2.5, "A-TEXT")
    for cy, line in zip((183.6, 180.6, 177.6, 174.6), payload["notes"]):
        add_text_paper(msp, line, xc, cy, 1.8, "A-TEXT")

    # 机台表：x 187..287，top=169.0，bottom=134.8
    _add_table(msp, x0, 169.0, (15.0, 14.0, 41.0, 12.0, 18.0), payload["machine_rows"], 4.8, 4.2)

    # 左下：传感器汇总表 x 187..236（49 mm），top=133.0，bottom=98.8
    _add_table(msp, x0, 133.0, (16.0, 17.0, 16.0), payload["sensor_rows"], 4.8, 4.2)
    # 左下：障碍物表 x 187..236，top=97.3，bottom=66.6
    _add_table(msp, x0, 97.3, (13.0, 10.0, 26.0), payload["obstacle_rows"], 4.8, 3.7)
    # 右下：任务点表 x 238..287（49 mm），top=133.0，bottom=80.1
    _add_table(msp, 238.0, 133.0, (13.0, 21.0, 15.0), payload["task_rows"], 4.8, 3.7)


def draw_sheet(msp: Any, layout: Mapping[str, Any]) -> None:
    draw_frame(msp)
    draw_title_block(msp)
    draw_data_panel(msp, layout)


def frame_spec() -> Dict[str, Any]:
    """返回图框/标题栏/比例规格快照，写入审计与数据源信息。"""
    return {
        "sheet": "A4",
        "orientation": "landscape",
        "paper_mm": [PAPER_WIDTH_MM, PAPER_HEIGHT_MM],
        "standard": "GB/T 14689-2008 / GB/T 10609.1-2008 / GB/T 14691-1993",
        "scale": "1:50",
        "scale_denominator": SCALE_DENOMINATOR,
        "frame_margins_mm": dict(FRAME_MARGINS_MM),
        "inner_frame_paper_mm": list(INNER_FRAME_PAPER_MM),
        "title_block_paper_mm": list(TITLE_BLOCK_PAPER_MM),
        "title_block_size_mm": [TITLE_BLOCK_PAPER_MM[2] - TITLE_BLOCK_PAPER_MM[0],
                                TITLE_BLOCK_PAPER_MM[3] - TITLE_BLOCK_PAPER_MM[1]],
        "layout_paper_origin_mm": list(LAYOUT_PAPER_ORIGIN_MM),
        "panel_paper_bounds_mm": list(PANEL_PAPER_BOUNDS_MM),
        "text_style": TEXT_STYLE_NAME,
        "text_font": TEXT_FONT_FILE,
        "text_height_series_mm": list(TEXT_HEIGHT_SERIES_MM),
        "xdata_appid": APP_ID,
    }
