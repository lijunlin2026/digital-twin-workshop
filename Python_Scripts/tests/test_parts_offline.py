# -*- coding: utf-8 -*-
"""离线测试：用假的 pyautocad 模块验证几何与批量流程，不启动 AutoCAD。"""
import math
import sys
import tempfile
import types
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # Python_Scripts 目录
DATA_DIR = BASE_DIR.parent / "Output_Data"         # 订单与数据产物
sys.path.insert(0, str(BASE_DIR))

CALLS = {"circle": [], "line": [], "text": [], "save": [], "close": []}


class FakePoint:
    def __init__(self, x, y, z=0):
        self.x, self.y, self.z = float(x), float(y), float(z)


class FakeLine:
    def __init__(self, x1, y1, x2, y2):
        self.start, self.end = (x1, y1), (x2, y2)
        self.Color = 7
        CALLS["line"].append((round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)))


class FakeCircle:
    def __init__(self, x, y, radius):
        self.center, self.radius = (x, y), radius
        CALLS["circle"].append((round(x, 4), round(y, 4), round(radius, 4)))


class FakeText:
    def __init__(self, text, x, y, height):
        self.text, self.x, self.y, self.height = text, x, y, height
        CALLS["text"].append((text, round(x, 4), round(y, 4), round(height, 4)))


class FakeSpace:
    def AddCircle(self, center, radius):
        return FakeCircle(center.x, center.y, radius)

    def AddLine(self, start, end):
        return FakeLine(start.x, start.y, end.x, end.y)

    def AddText(self, text, point, height):
        return FakeText(text, point.x, point.y, height)


class FakeDoc:
    def __init__(self, name="Drawing"):
        self.ModelSpace = FakeSpace()
        self.name = name

    def SaveAs(self, filename):
        CALLS["save"].append(Path(filename).name)
        Path(filename).write_text("fake dwg", encoding="utf-8")

    def Close(self, save=False):
        CALLS["close"].append(self.name)


class FakeDocs:
    def __init__(self, app):
        self.app = app
        self.created = 0

    def Add(self):
        self.created += 1
        self.app.doc = FakeDoc(f"Drawing{self.created + 1}")
        return self.app.doc


class FakeApp:
    def __init__(self, acad):
        self.Documents = FakeDocs(acad)


class FakeAcad:
    def __init__(self, create_if_not_exists=False):
        self.doc = FakeDoc()
        self.model = self.doc.ModelSpace
        self.app = FakeApp(self)


def install_fake_pyautocad():
    mod = types.ModuleType("pyautocad")
    mod.Autocad = FakeAcad
    mod.APoint = FakePoint
    sys.modules["pyautocad"] = mod


def reset_calls():
    for key in CALLS:
        CALLS[key].clear()


def test_registry():
    import parts

    assert set(parts.PARTS) == {
        "flange", "shaft", "bracket", "gear", "shaft_section", "bearing_seat", "housing"
    }, parts.PARTS
    assert parts.flange is parts.PARTS["flange"]


def test_flange():
    from parts.flange import flange

    reset_calls()
    info = flange(120, 16, 4, 11)
    circles = CALLS["circle"]
    assert len(circles) == 5, circles
    assert circles[0] == (0, 0, 60.0), circles[0]
    assert info["pitch_r"] == 49.0
    for i, (x, y, r) in enumerate(circles[1:]):
        assert r == 5.5
        assert abs(math.hypot(x, y) - 49.0) < 1e-3
        ang = math.degrees(math.atan2(y, x)) % 360
        assert abs(ang - (90 * i)) < 1e-3 or abs(ang - (90 * (i + 4))) < 1e-3
    assert CALLS["text"] and "D=120" in CALLS["text"][0][0]
    # 参数校验
    for bad in [(0, 16, 4, 11), (120, 0, 4, 11), (120, 16, 0, 11), (120, 16, 4, 0), (20, 10, 4, 12)]:
        try:
            flange(*bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"应当报错：{bad}")


def test_shaft():
    from parts.shaft import shaft

    reset_calls()
    info = shaft(40, 120, 4)
    assert info["diameters"] == [40.0, 40.0 * (1 - 0.5 / 3), 40.0 * (1 - 1.0 / 3), 20.0]
    assert len(CALLS["line"]) == 4 * 4 + 1, len(CALLS["line"])
    assert len(CALLS["text"]) == 1 and "L=120" in CALLS["text"][0][0]
    xs = {p[0] for p in CALLS["line"]} | {p[2] for p in CALLS["line"]}
    assert 0 in xs and 120 in xs
    # 单段轴也应当正常
    reset_calls()
    shaft(30, 60, 1)
    assert len(CALLS["line"]) == 5, CALLS["line"]


def test_bracket():
    from parts.bracket import bracket

    reset_calls()
    info = bracket(80, 80, 8, 6)
    assert len(CALLS["line"]) == 6, CALLS["line"]
    assert len(CALLS["circle"]) == 2, CALLS["circle"]
    assert all(c[0] == 4.0 and c[2] == 3.0 for c in CALLS["circle"])
    assert info["holes_y"] == (80 * 0.62, 80 * 0.84)
    assert len(CALLS["text"]) == 1 and "W=80" in CALLS["text"][0][0]


def test_batch_csv_and_generate():
    import parts.batch as batch_mod

    lines = (DATA_DIR / "orders.csv").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) - 1 == 7, len(lines)
    for line in lines[1:]:
        assert len(line.split(",")) == 10, line

    with tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp) / "out"
        reset_calls()
        logs = []
        ok, total = batch_mod.generate(DATA_DIR / "orders.csv", out_dir, echo=logs.append)
        assert (ok, total) == (7, 7), (ok, total, logs)
        saved = sorted(CALLS["save"])
        assert saved == sorted([
            "flange_120.dwg", "flange_150.dwg", "flange_200.dwg",
            "shaft_40x120.dwg", "shaft_50x160.dwg",
            "bracket_80x80.dwg", "bracket_100x80.dwg",
        ]), saved
        assert len(list(out_dir.glob("*.dwg"))) == 7
        # 3 法兰：外圆 3 个 + 孔 4+6+8 个；2 支架：各 2 个孔
        assert len(CALLS["circle"]) == 3 + (4 + 6 + 8) + 2 * 2, len(CALLS["circle"])
        assert len(CALLS["line"]) == (4 * 5 + 1) + (4 * 4 + 1) + 2 * 6, len(CALLS["line"])


def test_gear_and_housing_parts():
    """齿轮剖视、轴段、轴承座、箱体四个装配用零件函数。"""
    from parts._sketch import DxfSketch
    from parts.bearing_seat import bearing_seat
    from parts.gear import gear
    from parts.housing import _subtract, housing
    from parts.shaft_section import shaft_section

    # 齿轮：m=3,z=20 -> d=60, da=66, df=52.5
    sk = DxfSketch()
    info = gear(3, 20, 30, 20, x=0, y=0, sketch=sk)
    assert (info["d"], info["da"], info["df"]) == (60.0, 66.0, 52.5)
    assert info["pitch_r"] == 30.0 and info["tip_r"] == 33.0 and info["root_r"] == 26.25
    info2 = gear(3, 60, 30, 30, x=0, y=120, hatch_angle=90, sketch=sk)
    assert (info2["d"], info2["da"], info2["df"]) == (180.0, 186.0, 172.5)
    for bad in [(0, 20, 30, 20), (3, 5, 30, 20), (3, 20, 0, 20), (3, 20, 30, 60)]:
        try:
            gear(*bad, sketch=sk)
        except ValueError:
            pass
        else:
            raise AssertionError(f"应当报错：{bad}")

    # 轴段：每段上下两条轮廓线 + 两端面
    sk = DxfSketch()
    s_info = shaft_section([(-110, -70, 16), (-70, 72, 20)], y=0, sketch=sk)
    assert len(s_info["segments"]) == 2

    # 轴承座：6204 -> 外框 4 点 + 座孔 2 条边线
    sk = DxfSketch()
    b = bearing_seat(55, 0, 20, 47, 14, 45, 65, sketch=sk)
    assert b["seat"][2:] == (-23.5, 23.5)
    for bad in [(0, 0, 0, 47, 14), (0, 0, 20, 10, 14), (0, 0, 20, 47, 0)]:
        try:
            bearing_seat(*bad, sketch=sk)
        except ValueError:
            pass
        else:
            raise AssertionError(f"应当报错：{bad}")

    # 箱体：区间挖孔后剩余 3 段，分箱后箱体/箱盖各得一部分
    assert _subtract(0, 100, [(40, 60)]) == [(0, 40), (60, 100)]
    sk = DxfSketch()
    h = housing(45, -45, 225, 20, 60, [(0, 47), (120, 62)], sketch=sk)
    assert h["x_outer"] == 65.0 and h["ear_x"] == 87.0
    assert h["openings"] == [(-23.5, 23.5), (89.0, 151.0)]
    try:
        housing(45, -45, 225, 20, 300, [(0, 47)], sketch=sk)
    except ValueError:
        pass
    else:
        raise AssertionError("分箱面超出内腔应当报错")


def test_gearbox_dxf_and_bom():
    """齿轮箱装配图：DXF 可读、无审计错误、关键文字与 BOM 齐全。"""
    import ezdxf
    import gearbox_asm

    with tempfile.TemporaryDirectory() as tmp:
        files = gearbox_asm.generate(Path(tmp), make_preview=False)
        assert files["dxf"].exists() and files["bom_csv"].exists() and files["bom_md"].exists()
        doc = ezdxf.readfile(str(files["dxf"]))
        auditor = doc.audit()
        assert not auditor.has_errors, auditor.errors
        msp = doc.modelspace()
        texts = [e.dxf.text for e in msp.query("TEXT")]
        joined = "\n".join(texts)
        for must in [
            "南昌职业大学", "齿轮箱装配示意", "ZP-15", "张硕凯", "2026.10", "1:2",
            "共 1 张      第 1 张", "主视图（全剖） 1:2", "a=120", "b=30",
            "中心距 a", "模数 m", "齿数 z1/z2", "20/60", "传动比 i", "技术要求",
            "1. 未注尺寸按装配关系确定，单位为 mm。",
            "2. 齿轮啮合侧隙按 GB/T 10095 执行。",
            "3. 轴承内圈轴向固定，外圈一端定位。",
            "4. 箱体与箱盖结合面涂密封胶。",
            "序号", "代号", "名称", "数量", "材料", "备注",
            "XT-15", "GG-15", "CL-15A", "大齿轮 m3 z60", "CL-15B", "小齿轮 m3 z20",
            "ZC-15A", "输入轴 Φ20", "ZC-15B", "输出轴 Φ30",
            "GB/T 276", "滚动轴承", "6204/6206", "HT200", "45钢", "GCr15",
        ]:
            assert must in joined, f"缺少文字：{must}"
        # 件号球 1~7 都在
        for n in range(1, 8):
            assert str(n) in texts, f"缺少件号 {n}"

        # 图层齐全，核心实体数量合理
        for layer in ["OUTLINE", "THIN", "HATCH", "CENTER", "DIM", "TEXT", "FRAME"]:
            assert layer in doc.layers, layer
        assert len(msp.query("LINE")) >= 145
        assert len(msp.query("HATCH")) >= 20
        assert len(msp.query("CIRCLE")) >= 8
        assert len(msp.query("TEXT")) >= 80

        # 轴心线：输入轴 y=0、输出轴 y=120（CENTER 图层上的水平线）
        center_ys = set()
        for e in msp.query('LINE[layer=="CENTER"]'):
            if abs(e.dxf.start.y - e.dxf.end.y) < 1e-9:
                center_ys.add(round(e.dxf.start.y, 3))
        assert 0.0 in center_ys and 120.0 in center_ys, center_ys
        # 齿轮分度线：小齿轮 y=±30，大齿轮 y=120±90
        assert 30.0 in center_ys and 210.0 in center_ys and 30.0 in center_ys

        # BOM CSV：7 行，数量与代号正确
        import csv as csv_mod
        with open(files["bom_csv"], encoding="utf-8-sig", newline="") as f:
            rows = list(csv_mod.DictReader(f))
        assert len(rows) == 7, rows
        assert [r["序号"] for r in rows] == [str(i) for i in range(1, 8)]
        assert rows[6]["数量"] == "4" and rows[6]["代号"] == "GB/T 276"
        md = files["bom_md"].read_text(encoding="utf-8")
        assert "模数 m = 3 mm" in md and "中心距 a = m×(z1+z2)/2 = 120 mm" in md
        assert "输入轴心 (0, 0)，输出轴心 (0, 120)" in md


def test_gearbox_3d_order_and_geometry():
    """C2 3D 订单：JSON 读取、齿轮/箱体几何计算与参数校验（不启动 AutoCAD）。"""
    import copy
    import gearbox_3d

    data = gearbox_3d.load_order(DATA_DIR / "gearbox_order.json")
    assert data["order_id"] == "MES-ZP15-20261225-001"
    assert data["product"] == "ZP-15 齿轮箱"
    assert len(data["bom"]) == 7 and data["bom"][6]["qty"] == 4

    g = gearbox_3d.compute_geometry(data)
    assert (g["m"], g["z1"], g["z2"], g["b"]) == (3.0, 20, 60, 30.0)
    assert (g["pitch_r1"], g["pitch_r2"]) == (30.0, 90.0)
    assert (2 * g["tip_r1"], 2 * g["root_r1"]) == (66.0, 52.5)
    assert (2 * g["tip_r2"], 2 * g["root_r2"]) == (186.0, 172.5)
    assert g["a"] == 120.0 and g["ratio"] == 3.0
    assert g["brg1"]["model"] == "6204" and g["brg2"]["model"] == "6206"
    assert (g["brg1"]["D"], g["brg1"]["B"]) == (47.0, 14.0)
    assert (g["brg2"]["d"], g["brg2"]["D"], g["brg2"]["B"]) == (30.0, 62.0, 16.0)
    # 箱体：内腔按齿轮外廓 + 12 mm 间隙，壁厚 16、底板/顶板 14、分箱面在两轴心中间
    assert (g["inner_y"], g["inner_z_bottom"], g["inner_z_top"]) == (105.0, -45.0, 225.0)
    assert (g["outer_x"], g["outer_y"]) == (61.0, 121.0)
    assert (g["outer_z_bottom"], g["outer_z_top"]) == (-59.0, 239.0)
    assert (g["split_z"], g["bore1"], g["bore2"]) == (60.0, 24.5, 32.0)
    assert g["exploded"] is True and g["lift"] == 250.0

    def should_fail(mutate, hint):
        bad = copy.deepcopy(data)
        mutate(bad)
        try:
            gearbox_3d.compute_geometry(bad)
        except ValueError:
            return
        raise AssertionError(f"应当报错：{hint}")

    should_fail(lambda d: d["parameters"].update(module=-1), "负模数")
    should_fail(lambda d: d["parameters"].update(z1=5), "齿数小于 8")
    should_fail(lambda d: d["parameters"].update(shaft_d1=60), "轴径放不进齿根圆")
    should_fail(lambda d: d["bearings"].update(pinion="6206"), "轴承 6206 内径与 Ø20 轴不匹配")
    should_fail(lambda d: d["bearings"].update(gear="9999"), "未知轴承型号")

    try:
        gearbox_3d.load_order(DATA_DIR / "no_such_order.json")
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("缺少订单文件应当报错")


def main():
    install_fake_pyautocad()
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for fn in tests:
        try:
            fn()
        except Exception as exc:
            failed += 1
            print(f"[FAIL] {fn.__name__}: {exc}")
        else:
            print(f"[PASS] {fn.__name__}")
    print(f"离线测试：{len(tests) - failed} 通过 / {failed} 失败")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
