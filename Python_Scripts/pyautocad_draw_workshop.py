# -*- coding: utf-8 -*-
"""
CAD 建模负责人交付脚本：用 pyautocad 在 AutoCAD 里自动画出车间平面图
=====================================================================

为什么要有这个脚本？
  示例图纸 workshop.dxf 是用 ezdxf 生成的（不依赖 AutoCAD，谁都能跑）；
  这个脚本则演示"用 Python 控制真实 AutoCAD 建模"——打开 AutoCAD 后运行它，
  会自动建图层、画墙 / 设备 / 立柱 / 充电桩 / 文字，并另存为 DWG。

运行前提：
  1. 本机已安装 AutoCAD（2020 及以上均可，本机为 AutoCAD 2020）；
  2. 已安装 pyautocad：  .\\.venv\\Scripts\\pip install -r requirements-cad.txt
  3. 建议先在 AutoCAD 里新建一张空白图纸（脚本会画在当前图纸上）。

运行方法（在项目根目录）：
  .\\.venv\\Scripts\\python.exe Python_Scripts\\pyautocad_draw_workshop.py
  .\\.venv\\Scripts\\python.exe Python_Scripts\\pyautocad_draw_workshop.py --out CAD_Models\\my_workshop.dwg

画完后：
  - AutoCAD 里看到 24m × 14m 的车间平面图（单位：毫米）；
  - 在 AutoCAD 里"另存为 → DXF 2013"导出 DXF，就能交给 grid_map.py 栅格化；
  - 图层规范与 make_sample_dxf.py 完全一致：WALL / EQUIPMENT / PILLAR / CHARGER / ANNO。
"""

import argparse
import sys
from pathlib import Path

# 让脚本无论从哪个目录运行，都能找到项目根目录
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from pyautocad import APoint, Autocad, aDouble
except ImportError:
    print("[错误] 没有安装 pyautocad。请先运行：")
    print(r"       .\.venv\Scripts\python.exe -m pip install -r requirements-cad.txt")
    sys.exit(1)

# 图层名 -> AutoCAD 标准索引色（和 make_sample_dxf.py 一致）
LAYERS = {
    "WALL": 7,        # 白：墙
    "EQUIPMENT": 5,   # 蓝：设备 / 货架
    "PILLAR": 8,      # 灰：立柱
    "CHARGER": 3,     # 绿：充电桩（位置标记，不是障碍）
    "ANNO": 2,        # 黄：文字标注
}

M = 1000.0  # 1 米 = 1000 毫米（与国内 CAD 习惯一致）


# ---------------------------------------------------------------------------
# 基础绘图封装
# ---------------------------------------------------------------------------
def ensure_layer(doc, name, color):
    """拿不到图层就新建，并设置颜色"""
    try:
        layer = doc.Layers.Item(name)
    except Exception:
        layer = doc.Layers.Add(name)
    layer.Color = color
    return layer


def add_rect(msp, x0, y0, x1, y1, layer):
    """画闭合矩形（输入单位：米；AutoCAD 里按毫米画）"""
    coords = [x0 * M, y0 * M, x1 * M, y0 * M, x1 * M, y1 * M, x0 * M, y1 * M]
    pl = msp.AddLightWeightPolyline(aDouble(coords))
    pl.Closed = True
    pl.Layer = layer
    return pl


def add_wall_line(msp, x0, y0, x1, y1, layer="WALL"):
    """画一段墙体中心线（不闭合的多段线，grid_map.py 会按墙厚向两侧描边）"""
    pl = msp.AddLightWeightPolyline(aDouble([x0 * M, y0 * M, x1 * M, y1 * M]))
    pl.Layer = layer
    return pl


def add_circle(msp, cx, cy, r, layer):
    """画圆（输入单位：米）"""
    c = msp.AddCircle(APoint(cx * M, cy * M, 0), r * M)
    c.Layer = layer
    return c


def add_text(msp, x, y, text, height=0.35, layer="ANNO"):
    """写文字并尽量居中对齐"""
    t = msp.AddText(text, APoint(x * M, y * M, 0), height * M)
    t.Layer = layer
    try:
        t.Alignment = 10  # acAlignmentMiddleCenter（正中对齐）
        t.TextAlignmentPoint = APoint(x * M, y * M, 0)
    except Exception:
        pass  # 个别 AutoCAD 版本不支持对齐属性时，保持默认左对齐即可
    return t


# ---------------------------------------------------------------------------
# 车间平面图（与 make_sample_dxf.py 完全相同的布局）
# ---------------------------------------------------------------------------
def draw_workshop(doc):
    msp = doc.ModelSpace

    for name, color in LAYERS.items():
        ensure_layer(doc, name, color)

    # ---------- 厂房外壳 24m × 14m ----------
    add_rect(msp, 0.0, 0.0, 24.0, 14.0, "WALL")

    # ---------- 内部隔墙（留出 y=6.5~9.5 米的主通道） ----------
    add_wall_line(msp, 18.0, 0.0, 18.0, 5.5)      # 立体料仓隔断（按中心线画）
    add_wall_line(msp, 9.0, 0.0, 9.0, 1.2)        # 短隔断

    # ---------- 下排设备（y 1.2 ~ 4.8） ----------
    for (x0, y0, x1, y1, label) in [
        (1.6, 1.2, 6.0, 4.8, "加工中心 A"),
        (9.6, 1.2, 13.6, 4.8, "加工中心 B"),
        (14.4, 1.2, 17.4, 4.8, "机器人工作站"),
        (19.0, 1.2, 23.0, 4.8, "立体料仓"),
    ]:
        add_rect(msp, x0, y0, x1, y1, "EQUIPMENT")
        add_text(msp, (x0 + x1) / 2, (y0 + y1) / 2, label)

    # ---------- 上排设备（y 10.4 ~ 13.2） ----------
    for (x0, y0, x1, y1, label) in [
        (2.4, 10.4, 8.0, 13.2, "装配线"),
        (10.6, 10.4, 16.0, 13.2, "检测线"),
        (18.4, 10.4, 23.2, 13.2, "成品暂存区"),
    ]:
        add_rect(msp, x0, y0, x1, y1, "EQUIPMENT")
        add_text(msp, (x0 + x1) / 2, (y0 + y1) / 2, label)

    # ---------- 主通道里的两根立柱（演示"绕障"） ----------
    for cx, cy in ((7.2, 8.0), (15.2, 8.0)):
        add_circle(msp, cx, cy, 0.30, "PILLAR")
        add_text(msp, cx, cy + 1.0, "立柱", 0.25)

    # ---------- 充电桩（不是障碍，只是位置） ----------
    add_rect(msp, 0.6, 12.0, 1.6, 13.2, "CHARGER")
    add_text(msp, 1.1, 11.4, "充电桩", 0.30)

    # ---------- 主通道标注 ----------
    add_text(msp, 12.0, 8.0, "主通道 MAIN AISLE", 0.50)


def main():
    parser = argparse.ArgumentParser(description="用 pyautocad 在 AutoCAD 中自动绘制车间平面图")
    parser.add_argument(
        "--out",
        default=str(ROOT / "CAD_Models" / "workshop_pyautocad.dwg"),
        help="另存为的 DWG 路径（默认：CAD_Models/workshop_pyautocad.dwg）",
    )
    args = parser.parse_args()

    print("[1/4] 正在连接 AutoCAD（没打开时会自动启动，请稍等）...")
    try:
        acad = Autocad(create_if_not_exists=True)
        doc = acad.doc
    except Exception as exc:  # 没装 AutoCAD / COM 调用失败
        print("[错误] 无法连接 AutoCAD：", exc)
        print("       请确认本机已安装并激活 AutoCAD 2020 及以上版本。")
        print("       没有 AutoCAD 也能做作业：直接使用仓库自带的 CAD_Models/workshop.dxf 即可。")
        sys.exit(1)

    print(f"[2/4] 已连接：{doc.Name}")
    print("[3/4] 正在绘制图层、墙、设备、立柱、充电桩、文字...")
    draw_workshop(doc)

    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        doc.SaveAs(str(out))
        print(f"[4/4] 已另存为：{out}")
    except Exception as exc:
        print("[提示] 自动另存失败（可在 AutoCAD 里手动另存为 DWG/DXF）：", exc)

    print("完成！在 AutoCAD 里点'另存为 → DXF 2013'导出 DXF 后，即可被 grid_map.py 读取。")


if __name__ == "__main__":
    main()
