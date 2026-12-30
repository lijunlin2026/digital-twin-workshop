# -*- coding: utf-8 -*-
"""
B 角色工具 —— 生成一张"示例车间平面图" workshop.dxf


图层规则（B 角色必须遵守，A 的接口文档里也写了）：
  WALL       墙 —— 按中心线 + WALL_THICKNESS_M 厚度描边
  EQUIPMENT  设备/机床/货架 —— 闭合多段线，按内部填充障碍
  PILLAR     立柱 —— 圆，按内部填充
  CHARGER    充电桩 —— 只是一个位置标记，不是障碍（小车要去这里）
  ANNO       文字标注 —— 不参与建模

单位：毫米（和国内 CAD 习惯一致，grid_map.py 会统一换成米）
用法：python Python_Scripts\make_sample_dxf.py
"""

from pathlib import Path

import ezdxf
from ezdxf.enums import TextEntityAlignment

import config

# 图层名 -> 颜色号（AutoCAD 标准索引色）
LAYERS = {
    "WALL": 7,        # 白
    "EQUIPMENT": 5,   # 蓝
    "PILLAR": 8,      # 灰
    "CHARGER": 3,     # 绿
    "ANNO": 2,        # 黄
}

M = 1000.0  # 1 米 = 1000 毫米


def rect_points(x0, y0, x1, y1):
    """矩形四个角（米）-> 闭合点列（毫米）"""
    return [(x0 * M, y0 * M), (x1 * M, y0 * M), (x1 * M, y1 * M), (x0 * M, y1 * M)]


def main(out_path=None):
    out_path = Path(out_path or config.DXF_PATH)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = ezdxf.new("R2010", setup=True)
    doc.units = ezdxf.units.MM          # 告诉别人：这张图单位是毫米
    doc.header["$INSUNITS"] = 4

    for name, color in LAYERS.items():
        doc.layers.add(name, color=color)

    msp = doc.modelspace()

    def wall(x0, y0, x1, y1):
        """墙：闭合矩形，代表墙体中心线"""
        msp.add_lwpolyline(rect_points(x0, y0, x1, y1), close=True, dxfattribs={"layer": "WALL"})

    def block(x0, y0, x1, y1, layer="EQUIPMENT"):
        """设备：闭合矩形，内部实心障碍"""
        msp.add_lwpolyline(rect_points(x0, y0, x1, y1), close=True, dxfattribs={"layer": layer})

    def text(x, y, s, h=0.35):
        t = msp.add_text(s, height=h * M, dxfattribs={"layer": "ANNO"})
        t.set_placement((x * M, y * M), align=TextEntityAlignment.MIDDLE_CENTER)

    # ---------- 厂房外壳 24m x 14m ----------
    wall(0.0, 0.0, 24.0, 14.0)

    # ---------- 内部隔墙（下端一段，留出 6.5~9.5 米的主通道） ----------
    wall(18.0, 0.0, 18.0, 5.5)      # 右下角立体仓库的隔断
    wall(9.0, 0.0, 9.0, 1.2)        # 短隔断

    # ---------- 下排设备（y 1.2 ~ 4.8） ----------
    block(1.6, 1.2, 6.0, 4.8)
    text(3.8, 3.0, "加工中心 A")
    block(9.6, 1.2, 13.6, 4.8)
    text(11.6, 3.0, "加工中心 B")
    block(14.4, 1.2, 17.4, 4.8)
    text(15.9, 3.0, "机器人工作站")
    block(19.0, 1.2, 23.0, 4.8)
    text(21.0, 3.0, "立体料仓")

    # ---------- 上排设备（y 10.4 ~ 13.2） ----------
    block(2.4, 10.4, 8.0, 13.2)
    text(5.2, 11.8, "装配线")
    block(10.6, 10.4, 16.0, 13.2)
    text(13.3, 11.8, "检测线")
    block(18.4, 10.4, 23.2, 13.2)
    text(20.8, 11.8, "成品暂存区")

    # ---------- 主通道里的两根立柱（故意放的，用来演示"绕障"） ----------
    for cx, cy in ((7.2, 8.0), (15.2, 8.0)):
        msp.add_circle((cx * M, cy * M), 0.30 * M, dxfattribs={"layer": "PILLAR"})
    text(7.2, 9.0, "立柱", 0.25)
    text(15.2, 9.0, "立柱", 0.25)

    # ---------- 充电桩（不是障碍，只是位置） ----------
    msp.add_lwpolyline(rect_points(0.6, 12.0, 1.6, 13.2), close=True, dxfattribs={"layer": "CHARGER"})
    msp.add_text("充电桩", height=0.3 * M, dxfattribs={"layer": "ANNO"}).set_placement(
        (1.1 * M, 11.4 * M), align=TextEntityAlignment.MIDDLE_CENTER
    )

    text(12.0, 8.0, "主通道 MAIN AISLE", 0.5)

    doc.saveas(out_path)
    print(f"[OK] 已生成示例图纸: {out_path}")
    print("     尺寸 24m x 14m，主通道 y=6.5~9.5m，通道内 2 根立柱用于测试绕障")
    return out_path


if __name__ == "__main__":
    main()
