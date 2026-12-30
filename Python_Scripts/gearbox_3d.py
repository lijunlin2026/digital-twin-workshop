# -*- coding: utf-8 -*-
r"""C2：MES 齿轮箱 —— JSON 订单 → AutoCAD 3D 装配体。

流程：
1. 读取 JSON 订单（默认 gearbox_order.json），校验模数、齿数、齿宽等参数；
2. 按齿轮公式计算分度圆、齿顶圆、齿根圆、中心距，再推导箱体尺寸；
3. 通过 COM 连接正在运行的 AutoCAD，新建一张图纸；
4. 分层创建 3D 实体：箱体、箱盖、齿轮（带齿）、轴、轴承、螺栓；
5. 切到等轴测 + 概念视图，保存 DWG，并输出预览截图、BOM、报告和 JSON 回执。

用法（先手动打开 AutoCAD 2020，再在仓库根目录运行）：
    .\.venv\Scripts\python.exe Python_Scripts\gearbox_3d.py
    ...python.exe Python_Scripts\gearbox_3d.py Output_Data\gearbox_order.json --out Output_Data --cad-dir CAD_Models
"""
import argparse
import csv
import ctypes
import json
import math
import re
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from pyautocad import APoint, Autocad  # AutoCAD COM 接口

BASE_DIR = Path(__file__).resolve().parent      # Python_Scripts 目录
ROOT = BASE_DIR.parent                           # 仓库根目录
OUT_DIR = ROOT / "Output_Data"                   # JSON/CSV/报告/预览图
CAD_DIR = ROOT / "CAD_Models"                    # DWG 图纸

# 深沟球轴承尺寸（GB/T 276）：型号 -> (内径 d, 外径 D, 宽度 B)，单位 mm
BEARING_TABLE = {
    "6204": (20.0, 47.0, 14.0),
    "6206": (30.0, 62.0, 16.0),
    "6205": (25.0, 52.0, 15.0),
    "6207": (35.0, 72.0, 17.0),
    "6208": (40.0, 80.0, 18.0),
}

# 图层名 -> AutoCAD 颜色号（ACI）
LAYERS = {
    "HOUSING": 8,   # 箱体：深灰
    "COVER": 9,     # 箱盖：浅灰
    "PINION": 30,   # 小齿轮：橙色
    "GEAR": 40,     # 大齿轮：金黄
    "HUB": 7,       # 轮毂：黑白自适应
    "SHAFT": 150,   # 轴：钢蓝
    "BEARING": 4,   # 轴承：青色
    "BOLT": 7,      # 螺栓
    "CENTER": 1,    # 中心线：红色
    "ANNO": 7,      # 标注文字
}


# ============================ 1. 订单解析与计算 ============================

def load_order(path):
    """读取 JSON 订单。"""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"找不到订单文件：{path}")
    return json.loads(path.read_text(encoding="utf-8"))


def compute_geometry(data):
    """由订单参数计算全部几何尺寸。"""
    p = data["parameters"]
    m = float(p["module"])
    z1 = int(p["z1"])
    z2 = int(p["z2"])
    b = float(p["face_width"])
    d1 = float(p["shaft_d1"])
    d2 = float(p["shaft_d2"])
    alpha = float(p.get("pressure_angle", 20.0))
    if m <= 0 or b <= 0 or d1 <= 0 or d2 <= 0:
        raise ValueError("订单参数不合法：m、b、轴径必须大于 0")
    if z1 < 8 or z2 < 8:
        raise ValueError("订单参数不合法：齿数至少为 8")

    pitch_r1, pitch_r2 = m * z1 / 2, m * z2 / 2  # 分度圆半径
    tip_r1, tip_r2 = m * (z1 + 2) / 2, m * (z2 + 2) / 2  # 齿顶圆半径
    root_r1, root_r2 = m * (z1 - 2.5) / 2, m * (z2 - 2.5) / 2  # 齿根圆半径
    a = m * (z1 + z2) / 2  # 中心距 = 两分度圆半径之和
    if root_r1 <= d1 / 2 + 3 or root_r2 <= d2 / 2 + 3:
        raise ValueError("齿根圆太小，放不下轴：请减小轴径或增大齿数")

    # 轴承型号与轴径匹配检查
    bearings = {}
    for key, shaft_d in (("pinion", d1), ("gear", d2)):
        model = str(data["bearings"][key])
        if model not in BEARING_TABLE:
            raise ValueError(f"未知轴承型号：{model}（可用：{', '.join(BEARING_TABLE)}）")
        bd, bD, bB = BEARING_TABLE[model]
        if abs(bd - shaft_d) > 0.5:
            raise ValueError(f"轴承 {model} 内径 {bd:g} 与轴径 {shaft_d:g} 不匹配")
        if bB > 20:
            raise ValueError(f"轴承 {model} 宽度过大")
        bearings[key] = {"model": model, "d": bd, "D": bD, "B": bB}

    # 箱体尺寸：由齿轮外廓 + 间隙 + 壁厚推导
    h = data.get("housing", {})
    wall = float(h.get("wall", 16.0))
    clear = float(h.get("clearance", 12.0))
    axial_half = float(h.get("axial_half", 45.0))
    floor = float(h.get("floor", 14.0))
    top = float(h.get("top", 14.0))
    flange_ext = float(h.get("flange_ext", 20.0))
    flange_h = float(h.get("flange_h", 8.0))
    if wall <= 4 or clear <= 0 or floor <= 2 or top <= 2 or flange_h <= 0 or flange_ext < 0:
        raise ValueError("箱体尺寸不合法：壁厚/间隙/底板/顶板/法兰必须为正数")
    if axial_half < b / 2 + 4:
        axial_half = b / 2 + 8.0  # 齿宽不能顶到箱壁，自动加大内腔

    inner_y = tip_r2 + clear  # 内腔横向半宽（按大齿轮外径定）
    inner_z_bottom = -(tip_r1 + clear)  # 内腔底面
    inner_z_top = a + tip_r2 + clear  # 内腔顶面
    outer_x = axial_half + wall  # 箱体外半长（轴向 X）
    outer_y = inner_y + wall  # 箱体外半宽（横向 Y）
    outer_z_bottom = inner_z_bottom - floor  # 箱体外底面
    outer_z_top = inner_z_top + top  # 箱盖外顶面
    split_z = a / 2  # 分箱面高度：两轴心正中间

    # 座孔半径 = 轴承外径/2 + 1 mm 间隙
    bore1 = bearings["pinion"]["D"] / 2 + 1.0
    bore2 = bearings["gear"]["D"] / 2 + 1.0
    # 小齿轮座孔必须在箱体侧壁（分箱面以下），大齿轮座孔必须在箱盖侧壁
    if 0 + bore1 > split_z - flange_h or a - bore2 < split_z + flange_h or a + bore2 > inner_z_top:
        raise ValueError("分箱面位置不合理：轴承座孔跨过了结合面，请调整齿数/箱体参数")
    if flange_ext > 0 and flange_ext < 10:
        raise ValueError("结合面法兰外伸量太小（至少 10 mm）")

    disp = data.get("display", {})
    exploded = bool(disp.get("exploded", True))
    lift = float(disp.get("cover_lift", 250.0)) if exploded else 0.0
    direction = tuple(float(v) for v in disp.get("view_direction", [1.0, -1.4, 0.85]))
    if len(direction) != 3 or abs(direction[0]) + abs(direction[1]) + abs(direction[2]) < 1e-6:
        direction = (1.0, -1.4, 0.85)
    style = str(disp.get("visual_style", "Conceptual"))

    return {
        "m": m, "z1": z1, "z2": z2, "b": b, "d1": d1, "d2": d2, "alpha": alpha,
        "ratio": z2 / z1, "a": a,
        "pitch_r1": pitch_r1, "pitch_r2": pitch_r2,
        "tip_r1": tip_r1, "tip_r2": tip_r2,
        "root_r1": root_r1, "root_r2": root_r2,
        "brg1": bearings["pinion"], "brg2": bearings["gear"],
        "wall": wall, "clear": clear, "axial_half": axial_half,
        "floor": floor, "top": top, "flange_ext": flange_ext, "flange_h": flange_h,
        "inner_y": inner_y, "inner_z_bottom": inner_z_bottom, "inner_z_top": inner_z_top,
        "outer_x": outer_x, "outer_y": outer_y,
        "outer_z_bottom": outer_z_bottom, "outer_z_top": outer_z_top,
        "split_z": split_z, "bore1": bore1, "bore2": bore2,
        "exploded": exploded, "lift": lift, "direction": direction, "style": style,
    }


# ============================ 2. AutoCAD COM 封装 ============================

class Cad3D:
    """对 pyautocad 的薄封装：自动重试 + 实体创建校验 + 几何工具。"""

    def __init__(self, acad):
        self.acad = acad
        self.app = acad.app
        self.doc = acad.doc
        self.model = acad.model
        self.stats = {
            "boxes": 0, "cylinders": 0, "teeth": 0,
            "booleans": 0, "lines": 0, "texts": 0,
            "parts": {"箱体": 0, "箱盖": 0, "小齿轮": 0, "大齿轮": 0, "输入轴": 0, "输出轴": 0, "轴承": 0, "螺栓": 0},
        }

    # ---------- 基础重试 ----------
    def _count(self):
        return self.retry(lambda: self.model.Count)

    def retry(self, fn, tries=30, delay=0.25):
        """AutoCAD 忙碌时等待后重试。"""
        last = None
        for _ in range(tries):
            try:
                return fn()
            except Exception as exc:  # noqa: BLE001
                last = exc
                time.sleep(delay)
        raise RuntimeError(f"AutoCAD 调用失败：{last}")

    def _last_entity(self):
        def get():
            objs = list(self.acad.iter_objects(dont_cast=True))
            return objs[-1]
        return self.retry(get)

    def _add(self, fn, what):
        """创建实体：偶发“参数无效”时实体其实已创建，用数量变化判断。"""
        n0 = self._count()
        last = None
        for _ in range(30):
            try:
                return fn()
            except Exception as exc:  # noqa: BLE001
                last = exc
                time.sleep(0.25)
                if self._count() > n0:
                    return self._last_entity()
        raise RuntimeError(f"创建{what}失败：{last}")

    def _set_layer(self, ent, layer):
        self.retry(lambda: setattr(ent, "Layer", layer))

    def _set_color(self, ent, color):
        try:
            self.retry(lambda: setattr(ent, "Color", color), tries=5)
        except Exception:  # noqa: BLE001
            pass

    # ---------- 图层 / 文字样式 ----------
    def setup_layers(self):
        doc = self.doc
        names = {}
        for i in range(self.retry(lambda: doc.Layers.Count)):
            layer = self.retry(lambda i=i: doc.Layers.Item(i))
            names[self.retry(lambda layer=layer: layer.Name)] = layer
        for name, color in LAYERS.items():
            if name not in names:
                layer = self.retry(lambda name=name: doc.Layers.Add(name))
                names[name] = layer
            self.retry(lambda layer=names[name], color=color: setattr(layer, "Color", color))

    def setup_text_style(self):
        """建一个黑体文字样式，保证中文标注正常显示。"""
        try:
            styles = self.doc.TextStyles
            style_names = {self.retry(lambda i=i: styles.Item(i).Name) for i in range(self.retry(lambda: styles.Count))}
            if "CN3D" not in style_names:
                self.retry(lambda: styles.Add("CN3D"))
            style = self.retry(lambda: styles.Item("CN3D"))
            # 用 SetFont 指定 Windows 黑体（simhei.ttf），中文才不会是方框
            self.retry(lambda: style.SetFont("SimHei", False, False, 134, 0), tries=8)
            for attr, value in (("Height", 0.0), ("Width", 1.0)):
                try:
                    self.retry(lambda attr=attr, value=value: setattr(style, attr, value), tries=5)
                except Exception:  # noqa: BLE001
                    pass
            return "CN3D"
        except Exception:  # noqa: BLE001
            return None

    # ---------- 实体创建 ----------
    # 注意：AutoCAD COM 的 AddBox / AddCylinder 第一个参数是“中心点”，
    # 不是角点或底面圆心（实测验证），所以下面统一用最小/最大坐标换算中心。
    def add_box(self, x0, x1, y0, y1, z0, z1, layer):
        """按边界 [x0,x1]×[y0,y1]×[z0,z1] 建长方体。"""
        cx, cy, cz = (x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0
        ent = self._add(
            lambda: self.model.AddBox(APoint(cx, cy, cz), float(x1 - x0), float(y1 - y0), float(z1 - z0)),
            "长方体",
        )
        self._set_layer(ent, layer)
        self.stats["boxes"] += 1
        return ent

    def add_cyl_z(self, cx, cy, z0, z1, r, layer):
        """竖直圆柱：轴沿 +Z，从 z0 到 z1。"""
        ent = self._add(
            lambda: self.model.AddCylinder(APoint(cx, cy, (z0 + z1) / 2.0), float(r), float(z1 - z0)),
            "圆柱",
        )
        self._set_layer(ent, layer)
        self.stats["cylinders"] += 1
        return ent

    def add_cyl_x(self, x0, x1, y, z, r, layer):
        """水平圆柱：先沿 +Z 建在 x 中点，再绕 Y 轴转 90°，从 x0 到 x1。"""
        xm = (x0 + x1) / 2.0
        ent = self._add(
            lambda: self.model.AddCylinder(APoint(xm, y, z), float(r), float(x1 - x0)),
            "圆柱",
        )
        self._set_layer(ent, layer)
        if abs(x1 - x0) > 1e-9:
            self.rotate(ent, (xm, y, z), (xm, y + 1.0, z), math.pi / 2)
        self.stats["cylinders"] += 1
        return ent

    def add_line(self, p1, p2, layer):
        ent = self._add(lambda: self.model.AddLine(APoint(*p1), APoint(*p2)), "直线")
        self._set_layer(ent, layer)
        self.stats["lines"] += 1
        return ent

    def add_text(self, text, x, y, z, height, layer, style=None):
        ent = self._add(lambda: self.model.AddText(text, APoint(x, y, z), float(height)), "文字")
        self._set_layer(ent, layer)
        if style:
            try:
                self.retry(lambda: setattr(ent, "StyleName", style), tries=5)
            except Exception:  # noqa: BLE001
                pass
        self.stats["texts"] += 1
        return ent

    def add_text_front(self, text, x, y, z, height, layer, style=None):
        """建竖排文字：绕 X 轴立起来，正面朝 -Y（面向等轴测视角）。"""
        ent = self.add_text(text, x, y, z, height, layer, style)
        self.rotate(ent, (x, y, z), (x + 1.0, y, z), math.pi / 2)
        return ent

    def volume(self, ent):
        """读取 3D 实体体积（mm³），用于检查布尔运算是否成功。"""
        try:
            return round(float(self.retry(lambda: ent.Volume, tries=8, delay=0.2)), 1)
        except Exception:  # noqa: BLE001
            return 0.0

    # ---------- 变换与布尔 ----------
    def rotate(self, ent, p1, p2, angle):
        if abs(angle) < 1e-12:
            return
        self.retry(lambda: ent.Rotate3D(APoint(*p1), APoint(*p2), float(angle)))

    def move(self, ent, dx, dy, dz):
        self.retry(lambda: ent.Move(APoint(0, 0, 0), APoint(dx, dy, dz)))

    def subtract(self, target, tool):
        """布尔减：target - tool（tool 会被消耗）。"""
        n0 = self._count()
        last = None
        for _ in range(30):
            try:
                target.Boolean(2, tool)  # 2 = acSubtraction
                self.stats["booleans"] += 1
                return target
            except Exception as exc:  # noqa: BLE001
                last = exc
                time.sleep(0.25)
                if self._count() < n0:  # 其实已经减成功了
                    self.stats["booleans"] += 1
                    return target
        raise RuntimeError(f"布尔减失败：{last}")

    def union(self, target, tool):
        """布尔并：target + tool（tool 会被消耗）。AutoCAD 常量：0=并、1=交、2=差。"""
        n0 = self._count()
        last = None
        for _ in range(30):
            try:
                target.Boolean(0, tool)  # 0 = 并集（实测：0并、1交、2差）
                self.stats["booleans"] += 1
                return target
            except Exception as exc:  # noqa: BLE001
                last = exc
                time.sleep(0.25)
                if self._count() < n0:
                    self.stats["booleans"] += 1
                    return target
        raise RuntimeError(f"布尔并失败：{last}")

    def count_objects(self):
        """统计模型空间实体数量（按对象名）。"""
        def get():
            result = {}
            for obj in self.acad.iter_objects(dont_cast=True):
                name = obj.ObjectName
                result[name] = result.get(name, 0) + 1
            return result
        return self.retry(get)


# ============================ 3. 3D 建模 ============================

def add_bearing_ring(cad, x0, x1, z_center, brg):
    """画轴承简化环：外圆柱减去内孔圆柱。"""
    ring = cad.add_cyl_x(x0, x1, 0.0, z_center, brg["D"] / 2, "BEARING")
    hole = cad.add_cyl_x(x0 - 1.0, x1 + 1.0, 0.0, z_center, brg["d"] / 2 + 0.25, "BEARING")
    cad.subtract(ring, hole)
    return ring


def add_gear(cad, g, z_teeth, z_center, layer_body, layer_hub, phase, hub_r, hub_half):
    """画直齿圆柱齿轮：齿根圆轮体 + 轮毂 + 一圈轮齿（长方体旋转阵列）。"""
    m, b = g["m"], g["b"]
    r_root = m * (z_teeth - 2.5) / 2
    r_tip = m * (z_teeth + 2) / 2
    cad.add_cyl_x(-b / 2, b / 2, 0.0, z_center, r_root, layer_body)  # 轮体
    cad.add_cyl_x(-hub_half, hub_half, 0.0, z_center, hub_r, layer_hub)  # 轮毂
    tooth_w = 0.44 * math.pi * m  # 轮齿切向宽度（约 0.44 个周节，保证啮合间隙）
    embed = 0.8  # 齿根嵌入轮体 0.8 mm，避免出现缝隙
    for k in range(z_teeth):
        theta = phase + 2.0 * math.pi * k / z_teeth
        tooth = cad.add_box(
            -b / 2, b / 2, -tooth_w / 2, tooth_w / 2,
            z_center + r_root - embed, z_center + r_tip, layer_body,
        )
        # 绕齿轮轴线（平行 X 轴，过 (0,0,z_center)）旋转到角度 theta
        cad.rotate(tooth, (0.0, 0.0, z_center), (1.0, 0.0, z_center), -theta)
        cad.stats["teeth"] += 1


def build_model(cad, g, data, style_name):
    """按几何参数创建全部 3D 实体。"""
    ox, oy = g["outer_x"], g["outer_y"]
    zb, zt = g["outer_z_bottom"], g["outer_z_top"]
    izb, izt = g["inner_z_bottom"], g["inner_z_top"]
    split, ah, iy = g["split_z"], g["axial_half"], g["inner_y"]
    fe, fh, a = g["flange_ext"], g["flange_h"], g["a"]
    lift = g["lift"]

    # ---------- 3.1 箱体（下半部）：外箱体 - 内腔 + 结合面法兰 - 小齿轮座孔 ----------
    print("  [1/6] 箱体（含结合面法兰、小齿轮轴承座孔）...", flush=True)
    base = cad.add_box(-ox, ox, -oy, oy, zb, split, "HOUSING")
    cavity = cad.add_box(-ah, ah, -iy, iy, izb, split + 2.0, "HOUSING")
    cad.subtract(base, cavity)
    flange = cad.add_box(-(ox + fe), ox + fe, -(oy + fe), oy + fe, split - fh, split, "HOUSING")
    flange_cut = cad.add_box(-ah, ah, -iy, iy, split - fh - 2.0, split + 2.0, "HOUSING")
    cad.subtract(flange, flange_cut)
    cad.union(base, flange)
    bore = cad.add_cyl_x(-(ox + fe + 5.0), ox + fe + 5.0, 0.0, 0.0, g["bore1"], "HOUSING")
    cad.subtract(base, bore)
    cad.stats["parts"]["箱体"] = 1
    cad.stats.setdefault("volumes", {})["箱体"] = cad.volume(base)

    # ---------- 3.2 箱盖（上半部）+ 4 个螺栓，整体沿 Z 抬升（分解显示） ----------
    print("  [2/6] 箱盖（含法兰、大齿轮轴承座孔、螺栓）...", flush=True)
    cover = cad.add_box(-ox, ox, -oy, oy, split, zt, "COVER")
    cavity2 = cad.add_box(-ah, ah, -iy, iy, split - 2.0, izt, "COVER")
    cad.subtract(cover, cavity2)
    cflange = cad.add_box(-(ox + fe), ox + fe, -(oy + fe), oy + fe, split, split + fh, "COVER")
    cflange_cut = cad.add_box(-ah, ah, -iy, iy, split - 2.0, split + fh + 2.0, "COVER")
    cad.subtract(cflange, cflange_cut)
    cad.union(cover, cflange)
    bore2 = cad.add_cyl_x(-(ox + fe + 5.0), ox + fe + 5.0, 0.0, a, g["bore2"], "COVER")
    cad.subtract(cover, bore2)
    cad.stats.setdefault("volumes", {})["箱盖"] = cad.volume(cover)
    if lift > 0:
        cad.move(cover, 0.0, 0.0, lift)
    cad.stats["parts"]["箱盖"] = 1
    bolt_z = split + fh + lift
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            bx = sx * (ox + fe * 0.55)
            by = sy * (oy + fe * 0.55)
            cad.add_cyl_z(bx, by, bolt_z, bolt_z + 9.0, 5.5, "BOLT")
            cad.stats["parts"]["螺栓"] += 1

    # ---------- 3.3 两根轴 ----------
    print("  [3/6] 输入轴、输出轴...", flush=True)
    r1, r2 = g["d1"] / 2, g["d2"] / 2
    cad.add_cyl_x(-(ox + 9.0), ox, 0.0, 0.0, r1, "SHAFT")  # 输入轴主轴段 Ø20
    cad.add_cyl_x(-(ox + 67.0), -(ox + 9.0), 0.0, 0.0, r1 - 2.0, "SHAFT")  # 输入端 Ø16
    cad.add_cyl_x(-ox, ox + 11.0, 0.0, a, r2, "SHAFT")  # 输出轴主轴段 Ø30
    cad.add_cyl_x(ox + 11.0, ox + 75.0, 0.0, a, r2 - 3.0, "SHAFT")  # 输出端 Ø24
    cad.stats["parts"]["输入轴"] = 1
    cad.stats["parts"]["输出轴"] = 1

    # ---------- 3.4 小齿轮、大齿轮（含轮齿，大齿轮错开半个齿距以便啮合） ----------
    print(f"  [4/6] 小齿轮（{g['z1']} 齿）、大齿轮（{g['z2']} 齿）...", flush=True)
    add_gear(cad, g, g["z1"], 0.0, "PINION", "HUB", 0.0, r1 + 6.0, g["b"] / 2 + 8.0)
    add_gear(cad, g, g["z2"], a, "GEAR", "HUB", math.pi / g["z2"], r2 + 9.0, g["b"] / 2 + 9.0)
    cad.stats["parts"]["小齿轮"] = 1
    cad.stats["parts"]["大齿轮"] = 1

    # ---------- 3.5 四个滚动轴承（6204 × 2 + 6206 × 2） ----------
    print("  [5/6] 滚动轴承 6204 × 2、6206 × 2...", flush=True)
    bx = ah + g["wall"] / 2  # 轴承中心 X = 53，位于左右箱壁中间
    for sign in (-1.0, 1.0):
        for key, zc in (("brg1", 0.0), ("brg2", a)):
            brg = g[key]
            half = brg["B"] / 2
            x0, x1 = sorted((sign * bx - half, sign * bx + half))
            add_bearing_ring(cad, x0, x1, zc, brg)
            cad.stats["parts"]["轴承"] += 1

    # ---------- 3.6 中心线与正面文字 ----------
    print("  [6/6] 中心线与标注...", flush=True)
    cad.add_line((-(ox + 100.0), 0.0, 0.0), (ox + 100.0, 0.0, 0.0), "CENTER")
    cad.add_line((-(ox + 100.0), 0.0, a), (ox + 100.0, 0.0, a), "CENTER")
    title = "ZP-15 齿轮箱 3D 装配体"
    mode = f"上箱盖抬升 {lift:g} mm 分解显示" if lift > 0 else "整机闭合装配状态"
    params = (
        f"m={g['m']:g}  z1={g['z1']}  z2={g['z2']}  a={a:g}  b={g['b']:g}  i={g['ratio']:g}"
        f"  |  {mode}"
    )
    caption = "MES 订单 → JSON → AutoCAD 自动建模"
    ty = -(oy + fe + 55.0)  # 放在箱体正前方（-Y 一侧）
    cad.add_text_front(title, -(ox + 21.0), ty, zb - 22.0, 14.0, "ANNO", style_name)
    cad.add_text_front(params, -(ox + 71.0), ty, zb - 39.0, 8.0, "ANNO", style_name)
    cad.add_text_front(caption, -(ox + 12.0), ty, zb - 52.0, 8.0, "ANNO", style_name)


# ============================ 4. 视图、保存与截图 ============================

def enable_dpi_awareness():
    """开启 DPI 感知：高分屏下窗口坐标和截图才是真实像素，避免画面被裁掉。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


def apply_view(app, doc, g):
    """概念视觉样式 + 等轴测视角 + 充满视图。"""
    style = g["style"] or "Conceptual"
    try:
        doc.SendCommand(f"_.VSCURRENT\n_{style}\n")
        time.sleep(0.8)
    except Exception as exc:  # noqa: BLE001
        print(f"  [提示] 视觉样式切换失败：{exc}")
    center_z = (g["outer_z_bottom"] + g["outer_z_top"] + g["lift"]) / 2.0
    for _ in range(15):
        try:
            vp = doc.ActiveViewport
            vp.Direction = APoint(*g["direction"])
            vp.Target = APoint(0.0, 0.0, center_z)
            # 关键：把 Viewport 对象重新赋回 ActiveViewport，视角才会真正生效
            doc.ActiveViewport = vp
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.3)
    for _ in range(15):
        try:
            app.ZoomExtents()
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.3)
    time.sleep(0.8)
    try:
        vdir = doc.GetVariable("VIEWDIR")
        print(f"  当前视图方向：{tuple(round(float(v), 3) for v in vdir)}", flush=True)
    except Exception:  # noqa: BLE001
        pass


def save_dwg(doc, path):
    """另存为 DWG；旧文件先删掉，失败自动重试。"""
    path = Path(path).resolve()
    last = None
    for _ in range(30):
        try:
            if path.exists():
                path.unlink()
            doc.SaveAs(str(path))
            return path
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.3)
            try:
                if path.exists() and path.stat().st_size > 20000 and doc.Name.lower() == path.name.lower():
                    return path
            except Exception:  # noqa: BLE001
                pass
    raise RuntimeError(f"保存 DWG 失败：{last}")


def maximize_window(app):
    """把 AutoCAD 窗口最大化（不改绘图内容）；调用前需已开启 DPI 感知。"""
    user32 = ctypes.windll.user32
    hwnd = int(app.HWND)
    try:
        user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
    except Exception:  # noqa: BLE001
        pass
    time.sleep(1.0)
    return hwnd


def bring_to_front(hwnd):
    """把 AutoCAD 窗口切到最前（Windows 前台锁定时用 AttachThreadInput 绕过）。"""
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    try:
        fg = user32.GetForegroundWindow()
        tid_fg = user32.GetWindowThreadProcessId(fg, None)
        tid_tgt = user32.GetWindowThreadProcessId(hwnd, None)
        tid_cur = kernel32.GetCurrentThreadId()
        for tid in (tid_fg, tid_tgt):
            if tid and tid != tid_cur:
                user32.AttachThreadInput(tid_cur, tid, True)
        user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
        user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)  # TOPMOST
        user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)  # 取消 TOPMOST
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
        for tid in (tid_fg, tid_tgt):
            if tid and tid != tid_cur:
                user32.AttachThreadInput(tid_cur, tid, False)
    except Exception:  # noqa: BLE001
        pass


def capture_window(hwnd, out_png):
    """用 PrintWindow 截取 AutoCAD 窗口画面（窗口在后台也能截）。"""
    from PIL import Image

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                                ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
    gdi32.GetDIBits.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    user32.GetWindowDC.argtypes = [wintypes.HWND]
    user32.GetWindowDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    user32.PrintWindow.restype = wintypes.BOOL

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w < 800 or h < 600:
        raise RuntimeError(f"AutoCAD 窗口太小（{w}×{h}），无法截图")
    hdc = user32.GetWindowDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    old = gdi32.SelectObject(mdc, bmp)
    ok = user32.PrintWindow(hwnd, mdc, 2)  # 2 = PW_RENDERFULLCONTENT
    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth, bi.biHeight = w, -h
    bi.biPlanes, bi.biBitCount = 1, 32
    buf = ctypes.create_string_buffer(w * h * 4)
    got = gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    img = Image.frombuffer("RGB", (w, h), buf, "raw", "BGRX", 0, 1)
    if not ok or got != h:
        raise RuntimeError(f"PrintWindow 截图失败：ok={ok}, lines={got}/{h}")
    gdi32.SelectObject(mdc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(hwnd, hdc)
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png)
    return img.size


# ============================ 5. 报告与 BOM ============================

def _display_path(path):
    """优先显示相对仓库根目录的路径，换电脑/改文件夹名也不会失效。"""
    p = Path(path).resolve()
    try:
        return p.relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


def export_outputs(data, g, stats, counts, files, elapsed, out_dir):
    """输出 BOM CSV、Markdown 报告、JSON 回执。"""
    out_dir = Path(out_dir)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 5.1 BOM（与订单里的 bom 一致，导出成 Excel 可读 CSV）
    bom = data.get("bom", [])
    bom_csv = out_dir / "gearbox_3d_bom.csv"
    with open(bom_csv, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["序号", "代号", "名称", "数量", "材料", "备注"])
        for item in bom:
            writer.writerow([item.get("no"), item.get("code"), item.get("name"),
                             item.get("qty"), item.get("material", ""), item.get("remark", "")])

    # 5.2 JSON 回执（给 MES 系统回传“订单已完成”）
    result = {
        "order_id": data.get("order_id", ""),
        "status": "DONE",
        "product": data.get("product", ""),
        "customer": data.get("customer", ""),
        "generated_at": now,
        "elapsed_seconds": round(elapsed, 1),
        "cad": {"application": "AutoCAD 2020（COM 参数化建模）", "view": "等轴测 + 概念样式"},
        "order_parameters": data["parameters"],
        "computed": {
            "module": g["m"], "z1": g["z1"], "z2": g["z2"], "ratio": g["ratio"],
            "center_distance_a": g["a"], "face_width_b": g["b"],
            "pitch_d1": 2 * g["pitch_r1"], "pitch_d2": 2 * g["pitch_r2"],
            "tip_d1": 2 * g["tip_r1"], "tip_d2": 2 * g["tip_r2"],
            "root_d1": 2 * g["root_r1"], "root_d2": 2 * g["root_r2"],
            "pinion_axis": [0.0, 0.0, 0.0], "gear_axis": [0.0, 0.0, g["a"]],
            "bearing_pinion": g["brg1"]["model"], "bearing_gear": g["brg2"]["model"],
            "housing_outer": {"x_half": g["outer_x"], "y_half": g["outer_y"],
                              "z_min": g["outer_z_bottom"], "z_max": g["outer_z_top"]},
            "split_z": g["split_z"], "cover_lift": g["lift"],
        },
        "entity_counts": {"model_space_total": counts.get("total", 0), "by_type": counts.get("by_type", {}),
                          **{k: stats[k] for k in ("boxes", "cylinders", "teeth", "booleans", "lines", "texts")},
                          "parts": stats["parts"], "key_volumes_mm3": stats.get("volumes", {})},
        "files": {k: _display_path(v) for k, v in files.items()},
        "bom_rows": bom,
    }
    result_path = out_dir / "gearbox_3d_result.json"
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 5.3 Markdown 报告
    lines = [
        f"# 齿轮箱 3D 装配体生成报告（{data.get('product', 'ZP-15')}）",
        "",
        f"- **订单号**：{data.get('order_id', '')}",
        f"- **来源**：{data.get('source', '')}",
        f"- **客户**：{data.get('customer', '')}",
        f"- **生成时间**：{now}（耗时 {elapsed:.1f} 秒）",
        f"- **生成方式**：JSON 订单 → Python 参数化 → AutoCAD COM 建模",
        "",
        "## 1. 计算结果",
        "",
        "| 项目 | 数值 |",
        "|---|---|",
        f"| 模数 m | {g['m']:g} mm |",
        f"| 齿数 z1 / z2 | {g['z1']} / {g['z2']} |",
        f"| 传动比 i | {g['ratio']:g} |",
        f"| 中心距 a = m(z1+z2)/2 | {g['a']:g} mm |",
        f"| 齿宽 b | {g['b']:g} mm |",
        f"| 小齿轮 d / da / df | {2*g['pitch_r1']:g} / {2*g['tip_r1']:g} / {2*g['root_r1']:g} mm |",
        f"| 大齿轮 d / da / df | {2*g['pitch_r2']:g} / {2*g['tip_r2']:g} / {2*g['root_r2']:g} mm |",
        f"| 轴径 d1 / d2 | {g['d1']:g} / {g['d2']:g} mm |",
        f"| 轴承（小 / 大） | {g['brg1']['model']} / {g['brg2']['model']}，共 4 件 |",
        f"| 箱体外廓（X×Y×Z） | {2*g['outer_x']:g} × {2*g['outer_y']:g} × {g['outer_z_top']-g['outer_z_bottom']:g} mm |",
        f"| 输入轴心 / 输出轴心 | (0, 0, 0) / (0, 0, {g['a']:g}) |",
        f"| 显示方式 | {'上箱盖沿 Z 抬升 %g mm 分解显示' % g['lift'] if g['lift'] > 0 else '整机闭合装配'} |",
        "",
        "## 2. AutoCAD 模型统计",
        "",
        f"- 模型空间实体总数：**{counts.get('total', 0)}**",
        f"- 3D 实体：{counts.get('by_type', {}).get('AcDb3dSolid', 0)} 个（含齿轮轮齿 {stats['teeth']} 个）",
        f"- 创建操作：长方体 {stats['boxes']}、圆柱 {stats['cylinders']}、布尔运算 {stats['booleans']}",
        f"- 零件：箱体 {stats['parts']['箱体']}、箱盖 {stats['parts']['箱盖']}、"
        f"小齿轮 {stats['parts']['小齿轮']}、大齿轮 {stats['parts']['大齿轮']}、"
        f"输入轴 {stats['parts']['输入轴']}、输出轴 {stats['parts']['输出轴']}、"
        f"轴承 {stats['parts']['轴承']}、螺栓 {stats['parts']['螺栓']}",
        f"- 关键实体体积：箱体 {stats.get('volumes', {}).get('箱体', 0):,.0f} mm³、"
        f"箱盖 {stats.get('volumes', {}).get('箱盖', 0):,.0f} mm³（大于 0 说明布尔运算成功）",
        "",
        "## 3. 生成文件",
        "",
    ]
    for key, label in (("dwg", "AutoCAD 3D 图纸"), ("preview", "AutoCAD 预览截图"),
                       ("bom", "BOM 明细清单"), ("result", "JSON 回执"), ("report", "本报告")):
        if key in files:
            lines.append(f"- {label}：`{_display_path(files[key])}`")
    report_path = out_dir / "gearbox_3d_report.md"
    lines += [
        "",
        "## 4. 复现方法",
        "",
        "```powershell",
        r".\.venv\Scripts\python.exe Python_Scripts\gearbox_3d.py Output_Data\gearbox_order.json",
        "```",
        "",
        "> 先手动打开 AutoCAD 2020；脚本通过 COM 连接当前 AutoCAD 实例并新建图纸。",
    ]
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return bom_csv, result_path, report_path


# ============================ 6. 主流程 ============================

def main(argv=None):
    parser = argparse.ArgumentParser(description="MES 齿轮箱 JSON 订单 → AutoCAD 3D 装配体")
    parser.add_argument("order", nargs="?", default=str(OUT_DIR / "gearbox_order.json"), help="JSON 订单文件（默认 Output_Data/gearbox_order.json）")
    parser.add_argument("--out", default=str(OUT_DIR), help="数据输出目录（默认 Output_Data）")
    parser.add_argument("--cad-dir", default=str(CAD_DIR), help="DWG 图纸目录（默认 CAD_Models）")
    parser.add_argument("--no-shot", action="store_true", help="不截取 AutoCAD 窗口预览图")
    args = parser.parse_args(argv)

    enable_dpi_awareness()  # 必须在窗口/截图操作之前调用
    order_path = Path(args.order).resolve()
    out_dir = Path(args.out).resolve()
    cad_dir = Path(args.cad_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    cad_dir.mkdir(parents=True, exist_ok=True)
    data = load_order(order_path)
    g = compute_geometry(data)
    print("订单校验通过：", flush=True)
    print(f"  order_id = {data.get('order_id')}", flush=True)
    print(f"  m={g['m']:g} z1={g['z1']} z2={g['z2']} a={g['a']:g} b={g['b']:g} i={g['ratio']:g}", flush=True)
    print(f"  轴承：{g['brg1']['model']} × 2 + {g['brg2']['model']} × 2", flush=True)

    # 连接正在运行的 AutoCAD（不自动启动，避免 COM 注册问题）
    try:
        acad = Autocad(create_if_not_exists=False)
        app = acad.app
        _ = app.Documents.Count
    except Exception as exc:  # noqa: BLE001
        raise SystemExit("连接 AutoCAD 失败：请先手动打开 AutoCAD 2020 再运行本脚本。\n" + str(exc))
    print(f"已连接 AutoCAD：{app.Version}，当前图纸 {app.Documents.Count} 张", flush=True)

    # 关掉旧的 gearbox_3d.dwg 和上次生成的临时 DrawingN.dwg，避免文件占用
    out_dwg = cad_dir / "gearbox_3d.dwg"
    for i in range(app.Documents.Count - 1, -1, -1):
        try:
            old = app.Documents.Item(i)
            old_name = str(old.Name)
            if old_name.lower() == out_dwg.name.lower() or re.match(r"^Drawing\d+\.dwg$", old_name, re.I):
                print(f"  关闭旧的 {old_name} ...", flush=True)
                old.Close(False)
                time.sleep(0.5)
        except Exception as exc:  # noqa: BLE001
            print(f"  [提示] 关闭旧图纸失败：{exc}", flush=True)

    # 新建一张图纸并绑定
    print("新建图纸 ...", flush=True)
    app.Documents.Add()
    time.sleep(1.0)
    acad = Autocad(create_if_not_exists=False)
    acad.app  # 触发连接
    doc = acad.doc
    cad = Cad3D(acad)

    t0 = time.time()
    print("建立图层与文字样式 ...", flush=True)
    cad.setup_layers()
    style_name = cad.setup_text_style()
    print(f"开始三维建模（图纸：{doc.Name}）...", flush=True)
    build_model(cad, g, data, style_name)
    volumes = cad.stats.get("volumes", {})
    print(f"  箱体体积 {volumes.get('箱体', 0):,.0f} 立方毫米，箱盖体积 {volumes.get('箱盖', 0):,.0f} 立方毫米", flush=True)
    if volumes.get("箱体", 0) <= 0 or volumes.get("箱盖", 0) <= 0:
        raise RuntimeError(f"箱体/箱盖布尔运算结果异常：{volumes}")

    # 统计模型空间实体
    by_type = cad.count_objects()
    total = sum(by_type.values())
    print(f"建模完成：实体总数 {total}，耗时 {time.time() - t0:.1f} 秒", flush=True)

    # 先把窗口最大化，再切视角并 ZoomExtents，这样视图正好铺满窗口
    hwnd = None
    if not args.no_shot:
        try:
            hwnd = maximize_window(app)
        except Exception as exc:  # noqa: BLE001
            print(f"  [提示] 窗口最大化失败：{exc}", flush=True)

    # 视图 + 保存 + 截图
    print("切换等轴测视图并保存 DWG ...", flush=True)
    apply_view(app, doc, g)
    save_dwg(doc, out_dwg)
    print(f"  已保存 {out_dwg}（{out_dwg.stat().st_size / 1024:.0f} KB）", flush=True)

    files = {"dwg": out_dwg}
    if not args.no_shot:
        try:
            if hwnd is None:
                hwnd = int(app.HWND)
            time.sleep(0.6)
            preview = out_dir / "gearbox_3d_preview.png"
            size = capture_window(hwnd, preview)
            files["preview"] = preview
            print(f"  已截取 AutoCAD 画面 {size[0]}×{size[1]} → {preview}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"  [提示] 预览截图失败：{exc}", flush=True)
    try:
        bring_to_front(int(app.HWND))
    except Exception:  # noqa: BLE001
        pass

    elapsed = time.time() - t0
    counts = {"total": total, "by_type": by_type}
    bom_csv, result_path, report_path = export_outputs(
        data, g, cad.stats, counts,
        {**files, "bom": out_dir / "gearbox_3d_bom.csv", "result": out_dir / "gearbox_3d_result.json",
         "report": out_dir / "gearbox_3d_report.md"},
        elapsed, out_dir,
    )
    print("全部完成：", flush=True)
    for key, path in (("dwg", out_dwg), ("preview", files.get("preview")), ("bom", bom_csv),
                      ("result", result_path), ("report", report_path)):
        if path:
            print(f"  {key}: {Path(path).resolve()}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
