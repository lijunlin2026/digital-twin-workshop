# -*- coding: utf-8 -*-
"""
A 角色 —— 离线自测（不需要 MQTT，答辩前 30 秒跑一遍，证明算法链是好的）

命令：
    python Python_Scripts/tests/test_offline.py

覆盖：
    T1 DXF 能解析、地图能栅格化
    T2 主通道任意两点可达
    T3 路径上每个格子都必须是可通行格（不穿墙）
    T4 禁止贴角穿越（对角线两侧不能都是障碍）
    T5 设备内部的点会被吸附到最近可行点，而不是直接报错
    T6 被围死的区域返回 None（有解/无解判断正确）
    T7 八方向 vs 四方向：八方向路径不更长
    T8 A* 平均规划耗时（性能指标，写进测试报告）
"""

from __future__ import annotations

import math
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np

import config
from astar import AStarPlanner, nearest_free, plan_world
from grid_map import cell_to_world, load_map, world_to_cell

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  [PASS] {name}" + (f"  {detail}" if detail else ""))
    else:
        failed += 1
        print(f"  [FAIL] {name}  {detail}")


def ensure_map():
    if not (config.BUILD_DIR / "grid.npz").exists():
        print("[准备] 生成地图…")
        if not config.DXF_PATH.exists():
            subprocess.run([sys.executable, str(ROOT / "make_sample_dxf.py")], check=True)
        subprocess.run([sys.executable, str(ROOT / "grid_map.py")], check=True)


def main():
    ensure_map()
    free, meta = load_map()
    h, w = free.shape
    print(f"\n地图: {w}x{h} 格 @ {meta['resolution']} m，可通行占比 {free.mean()*100:.1f}%")

    print("\nT1 地图基本有效性")
    check("障碍物不为空", (~free).sum() > 0, f"障碍格 {(~free).sum()}")
    check("可通行面积在 20%~90% 之间", 0.2 < free.mean() < 0.9, f"{free.mean()*100:.1f}%")
    check("地图带充电桩坐标", bool(meta.get("pois", {}).get("charger")),
          str(meta.get("pois")))

    print("\nT2 主通道可达性")
    start = (2.0, 8.0)
    goal = (21.0, 7.5)
    path, info = plan_world(free, meta, start, goal)
    check("从左侧通道到右侧通道有解", path is not None, f"{info.get('error', '')}")
    if path:
        check("路径长度合理", 15 < info["length_m"] < 40, f"{info['length_m']} m")
        check("航点数被剪枝", info["waypoints"] < info["cells_raw"],
              f"{info['cells_raw']} -> {info['waypoints']}")

    print("\nT3 路径不穿墙（逐格校验）")
    planner = AStarPlanner(free)
    s_cell = nearest_free(free, world_to_cell(*start, meta))
    g_cell = nearest_free(free, world_to_cell(*goal, meta))
    cells = planner.plan(s_cell, g_cell)
    check("原始栅格路径存在", cells is not None)
    if cells:
        bad = [c for c in cells if not free[c[0], c[1]]]
        check("所有路径格均可通行", len(bad) == 0, f"违规 {len(bad)} 格")

        print("\nT4 禁止贴角穿越")
        corner_bad = 0
        for (i1, j1), (i2, j2) in zip(cells[:-1], cells[1:]):
            if abs(i1 - i2) == 1 and abs(j1 - j2) == 1:
                if not (free[i1, j2] and free[i2, j1]):
                    corner_bad += 1
        check("无对角线擦角", corner_bad == 0, f"违规 {corner_bad} 处")

    print("\nT5 障碍点自动吸附")
    # (11.6, 3.0) 在"加工中心 B"设备内部
    path2, info2 = plan_world(free, meta, start, (11.6, 3.0))
    snapped = info2["snapped"]["goal"]
    check("设备内部目标被吸附", snapped is not None and tuple(snapped) != tuple(info2["goal_cell"]),
          f"{info2['goal_cell']} -> {snapped}")
    check("吸附后仍能规划", path2 is not None)

    print("\nT6 无解场景")
    isolated = free.copy()
    # 人为挖一个被墙包住的 1 格空间，验证"无解返回 None"
    isolated[3, 3] = False
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            if (di, dj) != (0, 0):
                isolated[3 + di, 3 + dj] = False
    planner2 = AStarPlanner(isolated)
    check("被围死的格子规划返回 None",
          planner2.plan((10, 10), (3, 3)) is None)

    print("\nT7 八方向 vs 四方向")
    diag = AStarPlanner(free, allow_diagonal=True)
    orth = AStarPlanner(free, allow_diagonal=False)
    p_diag = diag.plan(s_cell, g_cell)
    p_orth = orth.plan(s_cell, g_cell)
    if p_diag and p_orth:
        def plen(ps):
            return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(ps[:-1], ps[1:]))
        check("八方向路径代价 <= 四方向", plen(p_diag) <= plen(p_orth) + 1e-6,
              f"{plen(p_diag):.1f} vs {plen(p_orth):.1f}")
        check("八方向扩展节点更少", diag.expanded <= orth.expanded,
              f"{diag.expanded} vs {orth.expanded}")

    print("\nT8 性能（40 次随机起终点）")
    rng = np.random.default_rng(7)
    free_cells = np.argwhere(free)
    times, ok = [], 0
    for _ in range(40):
        a = tuple(free_cells[rng.integers(len(free_cells))])
        b = tuple(free_cells[rng.integers(len(free_cells))])
        t0 = time.perf_counter()
        r = planner.plan(a, b)
        times.append((time.perf_counter() - t0) * 1000)
        ok += r is not None
    avg, mx = sum(times) / len(times), max(times)
    check("平均规划耗时 < 50 ms", avg < 50, f"平均 {avg:.2f} ms，最大 {mx:.2f} ms")
    check("随机样本成功率 > 90%", ok / 40 > 0.9, f"{ok}/40")

    print(f"\n===== 结果：{passed} 通过 / {failed} 失败 =====")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
