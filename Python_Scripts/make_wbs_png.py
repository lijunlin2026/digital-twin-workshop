# -*- coding: utf-8 -*-
"""
生成 WBS（工作分解结构）图 Documentation/wbs.png

用途：项目计划提交材料里的"WBS 截图"，内容与 Documentation/08_wbs_and_project_plan.md 保持一致。
运行：python Python_Scripts/make_wbs_png.py
依赖：Pillow（已在本项目 requirements.txt 中）
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent  # 仓库根目录
OUT = ROOT / "Documentation" / "wbs.png"

# ---------- 画面尺寸与配色 ----------
W = 1920
MARGIN = 48
GAP = 24
COL_W = (W - MARGIN * 2 - GAP * 3) // 4

BG = "#F3F6FB"
INK = "#1E293B"
MUTED = "#64748B"
CARD = "#FFFFFF"
CARD_LINE = "#DCE3EE"
NAVY = "#16324F"

# 4 个阶段（= 4 个里程碑），每个阶段一个主色
PHASES = [
    {
        "color": "#2563EB",
        "light": "#EAF1FF",
        "no": "①",
        "name": "立项与设计",
        "ms": "M1 立项与方案冻结",
        "time": "D1–D3 · 3.5 h",
        "tasks": [
            ("1.1", "需求分析与技术选型", "组长/架构师", "0.5 h"),
            ("1.2", "建仓库 / 看板 / 分工表", "组长/架构师", "0.5 h"),
            ("1.3", "模块接口设计与冻结", "组长/架构师", "1.0 h"),
            ("1.4", "AutoCAD 车间建模", "CAD建模负责人", "1.5 h"),
        ],
    },
    {
        "color": "#0F766E",
        "light": "#E6F6F3",
        "no": "②",
        "name": "模块开发",
        "ms": "M2 各模块独立跑通",
        "time": "D4–D7 · 6.5 h",
        "tasks": [
            ("2.1", "pyautocad 脚本调试", "CAD建模负责人", "1.0 h"),
            ("2.2", "DXF 导出与栅格地图验证", "CAD建模负责人", "1.5 h"),
            ("2.3", "opencode 生成 Python 脚本", "Python开发负责人", "1.5 h"),
            ("2.4", "调试脚本 + 16 项离线测试", "Python开发负责人", "1.5 h"),
            ("2.5", "README 与用户手册", "文档/展示负责人", "1.0 h"),
        ],
    },
    {
        "color": "#D97706",
        "light": "#FFF3E0",
        "no": "③",
        "name": "联调测试",
        "ms": "M3 全链路联调通过",
        "time": "D8–D9 · 3.5 h",
        "tasks": [
            ("3.1", "MQTT 联调与性能优化", "Python开发负责人", "1.0 h"),
            ("3.2", "集成联调与问题跟踪", "组长/架构师", "1.5 h"),
            ("3.3", "测试日志与测试报告", "文档/展示负责人", "1.0 h"),
        ],
    },
    {
        "color": "#7C3AED",
        "light": "#F1EBFF",
        "no": "④",
        "name": "验收交付",
        "ms": "M4 验收与答辩交付",
        "time": "D10 · 2.5 h",
        "tasks": [
            ("4.1", "验收检查与答辩组织", "组长/架构师", "0.5 h"),
            ("4.2", "答辩 PPT 制作", "文档/展示负责人", "1.0 h"),
            ("4.3", "演示视频录制与材料提交", "文档/展示负责人", "1.0 h"),
        ],
    },
]

# ---------- 字体 ----------
FONT_REG = r"C:\Windows\Fonts\msyh.ttc"
FONT_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"


def font(size, bold=False):
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, size)


F_TITLE = font(46, True)
F_SUB = font(21)
F_PROJECT = font(27, True)
F_PHASE = font(27, True)
F_PHASE_SUB = font(17)
F_CODE = font(18, True)
F_TASK = font(23, True)
F_OWNER = font(16)
F_HOURS = font(18, True)
F_FOOT = font(17)


# ---------- 工具函数 ----------
def text_w(draw, s, f):
    return draw.textlength(s, font=f)


def wrap(draw, text, f, max_w):
    """按像素宽度自动换行（中文逐字折行）"""
    lines, cur = [], ""
    for ch in text:
        if text_w(draw, cur + ch, f) <= max_w:
            cur += ch
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines


def fit_text(draw, text, f, max_w):
    """单行太长时截断加省略号"""
    if text_w(draw, text, f) <= max_w:
        return text
    while text and text_w(draw, text + "…", f) > max_w:
        text = text[:-1]
    return text + "…"


def rounded(draw, box, r, fill, outline=None, width=1):
    draw.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def draw_card(draw, x, y, w, h, phase, code, task, owner, hours):
    color, light = phase["color"], phase["light"]
    # 卡片主体
    rounded(draw, (x, y, x + w, y + h), 16, CARD, CARD_LINE, 1)
    # 左侧色条
    draw.rounded_rectangle((x, y, x + 8, y + h), radius=4, fill=color)

    # 第一行：WBS 编号 + 工时
    badge = code
    bw = text_w(draw, badge, F_CODE) + 22
    rounded(draw, (x + 24, y + 14, x + 24 + bw, y + 44), 9, light)
    draw.text((x + 24 + bw / 2, y + 29), badge, font=F_CODE, fill=color, anchor="mm")

    hw = text_w(draw, hours, F_HOURS) + 22
    rounded(draw, (x + w - 18 - hw, y + 14, x + w - 18, y + 44), 9, color)
    draw.text((x + w - 18 - hw / 2, y + 29), hours, font=F_HOURS, fill="white", anchor="mm")

    # 第二块：任务名（最多两行）
    lines = wrap(draw, task, F_TASK, w - 46)[:2]
    ty = y + 52
    for i, line in enumerate(lines):
        draw.text((x + 24, ty + i * 30), line, font=F_TASK, fill=INK)

    # 第三行：负责人
    oy = y + h - 32
    draw.ellipse((x + 25, oy + 6, x + 35, oy + 16), fill=color)
    draw.text((x + 44, oy), "负责人：" + owner, font=F_OWNER, fill=MUTED)


def main():
    # ---------- 先量高度 ----------
    tmp = Image.new("RGB", (10, 10))
    d = ImageDraw.Draw(tmp)

    CARD_H, CARD_GAP = 128, 12
    max_tasks = max(len(p["tasks"]) for p in PHASES)
    phase_h = 92 + 14 + max_tasks * CARD_H + (max_tasks - 1) * CARD_GAP + 16

    HEADER_H = 122
    TOP_Y = HEADER_H + 26            # 项目框顶部
    PROJECT_H = 66
    BUS_Y = TOP_Y + PROJECT_H + 28   # 水平母线
    PHASE_Y = BUS_Y + 28             # 阶段框顶部
    FOOT_H = 64
    H = PHASE_Y + phase_h + 26 + FOOT_H

    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)

    # ---------- 顶部标题栏 ----------
    draw.rectangle((0, 0, W, HEADER_H), fill=NAVY)
    draw.text((MARGIN, 24), "数字孪生车间 —— 路径规划 · WBS 工作分解结构", font=F_TITLE, fill="white")
    draw.text(
        (MARGIN + 2, 84),
        "《智能制造工程技术》期末综合项目 ｜ 4 个角色（各 4 h） ｜ 15 个任务 ｜ 4 个里程碑 ｜ 总工时 18–20 h",
        font=F_SUB,
        fill="#BFD3EA",
    )
    # 右上角小标签
    tag = "opencode 生成"
    tw = text_w(draw, tag, F_SUB) + 28
    rounded(draw, (W - MARGIN - tw, 34, W - MARGIN, 74), 20, "#27496D")
    draw.text((W - MARGIN - tw / 2, 54), tag, font=F_SUB, fill="#DCE9F7", anchor="mm")

    # ---------- 项目框 ----------
    pw = 760
    px = (W - pw) // 2
    rounded(draw, (px, TOP_Y, px + pw, TOP_Y + PROJECT_H), 18, NAVY)
    draw.text(
        (W // 2, TOP_Y + PROJECT_H / 2),
        "项目 1000 ｜ 数字孪生车间 —— 路径规划（总工时 18–20 h）",
        font=F_PROJECT,
        fill="white",
        anchor="mm",
    )

    # ---------- 连接线：项目框 -> 4 个阶段 ----------
    col_x = [MARGIN + i * (COL_W + GAP) for i in range(4)]
    centers = [x + COL_W // 2 for x in col_x]
    draw.line((W // 2, TOP_Y + PROJECT_H, W // 2, BUS_Y), fill="#94A3B8", width=3)
    draw.line((centers[0], BUS_Y, centers[-1], BUS_Y), fill="#94A3B8", width=3)
    for cx in centers:
        draw.line((cx, BUS_Y, cx, PHASE_Y), fill="#94A3B8", width=3)
        draw.ellipse((cx - 5, BUS_Y - 5, cx + 5, BUS_Y + 5), fill="#94A3B8")

    # ---------- 4 个阶段列 ----------
    for i, phase in enumerate(PHASES):
        x = col_x[i]
        color, light = phase["color"], phase["light"]

        # 阶段容器（淡色底）
        rounded(draw, (x, PHASE_Y, x + COL_W, PHASE_Y + phase_h), 20, "#FFFFFF", CARD_LINE, 1)
        # 阶段标题栏
        draw.rounded_rectangle((x, PHASE_Y, x + COL_W, PHASE_Y + 92), radius=20, fill=color)
        draw.rectangle((x, PHASE_Y + 60, x + COL_W, PHASE_Y + 92), fill=color)
        draw.text((x + 22, PHASE_Y + 16), f"{phase['no']} {phase['name']}", font=F_PHASE, fill="white")
        draw.text(
            (x + 22, PHASE_Y + 56),
            f"里程碑 {phase['ms']} ｜ {phase['time']}",
            font=F_PHASE_SUB,
            fill="#FFFFFF",
        )

        # 任务卡片
        cy = PHASE_Y + 92 + 14
        for code, task, owner, hours in phase["tasks"]:
            draw_card(draw, x + 12, cy, COL_W - 24, CARD_H, phase, code, task, owner, hours)
            cy += CARD_H + CARD_GAP

    # ---------- 底部说明 ----------
    fy = PHASE_Y + phase_h + 26
    rounded(draw, (MARGIN, fy, W - MARGIN, fy + FOOT_H - 8), 14, "#E8EEF7")
    legend = (
        "工时核对：组长/架构师 4 h　｜　CAD建模负责人 4 h　｜　Python开发负责人 4 h　｜　文档/展示负责人 4 h"
        "　｜　联调机动 2–4 h　→　合计 18–20 h"
    )
    draw.text((W // 2, fy + (FOOT_H - 8) / 2), legend, font=F_FOOT, fill="#334155", anchor="mm")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT)
    print(f"[OK] 已生成 WBS 图：{OUT}（{W}×{H}）")


if __name__ == "__main__":
    main()
