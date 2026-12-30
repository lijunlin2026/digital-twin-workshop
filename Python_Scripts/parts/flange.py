# -*- coding: utf-8 -*-
"""法兰参数化绘图：外径 d、厚度 t、均布孔 holes 个、孔径 hole_d。"""
import math

try:  # 作为 parts 包导入时
    from ._cad import add_circle, add_text
except ImportError:  # 直接运行本文件时
    from _cad import add_circle, add_text


def flange(d: float, t: float, holes: int, hole_d: float):
    """画法兰前视图：外圆、均布螺栓孔、规格标注。"""
    d = float(d)
    t = float(t)
    holes = int(holes)
    hole_d = float(hole_d)
    if d <= 0 or t <= 0 or holes < 1 or hole_d <= 0:
        raise ValueError("d、t、holes、hole_d 必须大于 0")

    outer_r = d / 2  # 外圆半径等于外径的一半
    hole_r = hole_d / 2  # 小孔半径等于孔径的一半
    pitch_r = outer_r - hole_d  # 孔心分布圆半径，边缘留半个孔径
    if pitch_r <= hole_r:
        raise ValueError("孔径太大，请减小 hole_d")

    add_circle(0, 0, outer_r)  # 在原点画法兰外圆
    for i in range(holes):  # 循环画每一个均布螺栓孔
        angle = 360 / holes * i  # 第 i 个孔的角度，单位是度
        rad = math.radians(angle)  # 把角度换算成弧度
        x = pitch_r * math.cos(rad)  # 用余弦算孔心 X 坐标
        y = pitch_r * math.sin(rad)  # 用正弦算孔心 Y 坐标
        add_circle(x, y, hole_r)  # 在孔心位置画小圆孔

    text_h = max(2.5, d * 0.04)  # 按外径算标注文字高度
    label = f"D={d:g} T={t:g} {holes}-Phi{hole_d:g}"  # 拼出规格标注
    add_text(label, -outer_r, -outer_r - text_h * 2, text_h)  # 在图下方写规格
    return {"outer_r": outer_r, "pitch_r": pitch_r, "holes": holes}


if __name__ == "__main__":  # 直接运行本文件时画示例
    flange(120, 16, 4, 11)  # 示例：外径 120、厚 16、4 孔、孔径 11
    print("法兰示例已画好")  # 控制台提示
