# -*- coding: utf-8 -*-
"""L 型支架参数化绘图：宽 w、高 h、板厚 t、安装孔 hole_d。"""

try:  # 作为 parts 包导入时
    from ._cad import add_circle, add_line, add_text
except ImportError:  # 直接运行本文件时
    from _cad import add_circle, add_line, add_text


def bracket(w: float, h: float, t: float, hole_d: float):
    """画 L 型支架前视图：L 形轮廓、立板两个圆孔、规格标注。"""
    w = float(w)
    h = float(h)
    t = float(t)
    hole_d = float(hole_d)
    if w <= 0 or h <= 0 or t <= 0 or hole_d <= 0:
        raise ValueError("w、h、t、hole_d 必须大于 0")
    if t >= w or t >= h:
        raise ValueError("板厚 t 必须小于宽 w 和高 h")
    if hole_d >= t:
        raise ValueError("孔径 hole_d 必须小于板厚 t")
    y1 = h * 0.62  # 下方圆孔圆心 Y 坐标
    y2 = h * 0.84  # 上方圆孔圆心 Y 坐标
    if y1 - hole_d / 2 <= t or y2 + hole_d / 2 >= h:
        raise ValueError("高度太小，立板放不下两个孔")

    points = [  # L 形外轮廓的六个顶点
        (0, 0),  # 左下角
        (w, 0),  # 右下角
        (w, t),  # 底板右端上方
        (t, t),  # 内拐角
        (t, h),  # 立板右上角
        (0, h),  # 立板左上角
    ]
    for i in range(len(points)):  # 依次连接六个顶点
        x1, y1p = points[i]  # 当前顶点
        x2, y2p = points[(i + 1) % len(points)]  # 下一个顶点，首尾闭合
        add_line(x1, y1p, x2, y2p)  # 画一条轮廓线

    add_circle(t / 2, y1, hole_d / 2)  # 画立板下方安装孔
    add_circle(t / 2, y2, hole_d / 2)  # 画立板上方安装孔

    text_h = max(2.5, w * 0.03)  # 按宽度算文字高度
    label = f"W={w:g} H={h:g} T={t:g} hole={hole_d:g}"  # 拼出规格标注
    add_text(label, 0, -text_h * 2, text_h)  # 在底板上方写规格
    return {"holes_y": (y1, y2), "hole_r": hole_d / 2}


if __name__ == "__main__":  # 直接运行本文件时画示例
    bracket(80, 80, 8, 6)  # 示例：宽 80、高 80、板厚 8、孔径 6
    print("支架示例已画好")  # 控制台提示
