# -*- coding: utf-8 -*-
"""阶梯轴参数化绘图：最大直径 d、总长 length、台阶段数 steps。"""

try:  # 作为 parts 包导入时
    from ._cad import add_line, add_text
except ImportError:  # 直接运行本文件时
    from _cad import add_line, add_text


def shaft(d: float, length: float, steps: int):
    """画水平阶梯轴侧视图：直径从左到右逐段减小到 d/2。"""
    d = float(d)
    length = float(length)
    steps = int(steps)
    if d <= 0 or length <= 0 or steps < 1:
        raise ValueError("d、length 必须大于 0，steps 至少为 1")

    seg_len = length / steps  # 每一段的长度
    last = max(steps - 1, 1)  # 防止只有一段时除以零
    diameters = [d * (1 - 0.5 * i / last) for i in range(steps)]  # 各段直径，末段为 d/2

    for i in range(steps):  # 逐段画轴的上下轮廓
        x0 = i * seg_len  # 当前段左端 X
        x1 = (i + 1) * seg_len  # 当前段右端 X
        h = diameters[i] / 2  # 当前段半径
        add_line(x0, h, x1, h)  # 画上轮廓线
        add_line(x0, -h, x1, -h)  # 画下轮廓线
        if i == 0:  # 第一段左端
            add_line(x0, -h, x0, h)  # 画左端面
        else:  # 后面的段要画台阶
            prev_h = diameters[i - 1] / 2  # 上一段半径
            add_line(x0, h, x0, prev_h)  # 画上台阶竖线
            add_line(x0, -prev_h, x0, -h)  # 画下台阶竖线
        if i == steps - 1:  # 最后一段右端
            add_line(x1, -h, x1, h)  # 画右端面

    margin = max(5.0, d * 0.1)  # 中心线两端伸出的长度
    axis = add_line(-margin, 0, length + margin, 0)  # 画轴心线
    axis.Color = 1  # 轴心线设成红色（颜色号 1）

    text_h = max(2.5, d * 0.04)  # 按最大直径算文字高度
    label = f"D={d:g} L={length:g} steps={steps}"  # 拼出规格标注
    add_text(label, 0, -d / 2 - text_h * 2, text_h)  # 在图下方写规格
    return {"seg_len": seg_len, "diameters": diameters}


if __name__ == "__main__":  # 直接运行本文件时画示例
    shaft(40, 120, 4)  # 示例：直径 40、长 120、4 段
    print("阶梯轴示例已画好")  # 控制台提示
