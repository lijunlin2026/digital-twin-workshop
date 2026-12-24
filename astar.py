# -*- coding: utf-8 -*-
"""
C 角色 —— A* 路径规划（八方向 + 禁止贴角穿越 + 视线剪枝）

命令：
    python astar.py --start 2.0 7.0 --goal 21.0 7.5
    python astar.py --start 2.0 7.0 --goal 21.0 7.5 --no-diag     # 只走四方向，对比用
    python astar.py --start 12.0 3.0 --goal 5.0 2.0 --json out.json

对外的接口（A 角色定的契约）：
    planner = AStarPlanner(free)                 # free 来自 grid_map.load_map()
    cells   = planner.plan(start_ij, goal_ij)    # [(i,j), ...]，无解返回 None
    world_path, info = plan_world(free, meta, start_xy, goal_xy)

算法要点（答辩会被问，写在这里方便你背）：
    1. f(n) = g(n) + h(n)，g 是已走代价，h 用 octile 距离（八方向可采纳且一致）
    2. 直走代价 1，斜走代价 √2  -> 栅格距离近似欧氏距离
    3. 斜走时如果两个相邻直角格有障碍就禁止，否则小车会"贴角"擦过设备
    4. 规划完用视线检测做剪枝（line of sight），把锯齿状折线压成 3~5 个航点，
       仪表板上看起来才像人开的路线，也减少小车转向次数
"""

from __future__ import annotations

import argparse
import heapq
import json
import math
import time
from pathlib import Path

import numpy as np

import config
from grid_map import cell_to_world, load_map, world_to_cell

SQRT2 = math.sqrt(2.0)


class AStarPlanner:
    def __init__(self, free: np.ndarray, allow_diagonal: bool = True):
        self.free = np.ascontiguousarray(free, dtype=bool)
        self.h, self.w = self.free.shape
        self.allow_diagonal = allow_diagonal
        self.expanded = 0          # 本次搜索扩展了多少节点（测试报告里要用）

    # ---------- 基础工具 ----------
    def in_bounds(self, i, j):
        return 0 <= i < self.h and 0 <= j < self.w

    def walkable(self, i, j):
        return self.in_bounds(i, j) and self.free[i, j]

    def _neighbors(self, i, j):
        yield i + 1, j, 1.0
        yield i - 1, j, 1.0
        yield i, j + 1, 1.0
        yield i, j - 1, 1.0
        if self.allow_diagonal:
            # 只有当两条直角边都空时才允许斜走（禁止贴角穿越）
            if self.walkable(i + 1, j) and self.walkable(i, j + 1):
                yield i + 1, j + 1, SQRT2
            if self.walkable(i + 1, j) and self.walkable(i, j - 1):
                yield i + 1, j - 1, SQRT2
            if self.walkable(i - 1, j) and self.walkable(i, j + 1):
                yield i - 1, j + 1, SQRT2
            if self.walkable(i - 1, j) and self.walkable(i, j - 1):
                yield i - 1, j - 1, SQRT2

    @staticmethod
    def _heuristic(a, b):
        di = abs(a[0] - b[0])
        dj = abs(a[1] - b[1])
        return (di + dj) + (SQRT2 - 2.0) * min(di, dj)      # octile

    # ---------- 主过程 ----------
    def plan(self, start, goal):
        start = (int(start[0]), int(start[1]))
        goal = (int(goal[0]), int(goal[1]))
        if not self.walkable(*start) or not self.walkable(*goal):
            return None
        if start == goal:
            return [start]

        self.expanded = 0
        g = {start: 0.0}
        parent = {start: None}
        open_heap = [(self._heuristic(start, goal), 0.0, start)]
        closed = set()

        while open_heap:
            _, gc, cur = heapq.heappop(open_heap)
            if cur in closed:
                continue
            if cur == goal:
                return self._reconstruct(parent, goal)
            closed.add(cur)
            self.expanded += 1

            for ni, nj, step in self._neighbors(*cur):
                if not self.walkable(ni, nj):
                    continue
                nxt = (ni, nj)
                if nxt in closed:
                    continue
                ng = gc + step
                if ng < g.get(nxt, math.inf):
                    g[nxt] = ng
                    parent[nxt] = cur
                    heapq.heappush(open_heap, (ng + self._heuristic(nxt, goal), ng, nxt))
        return None                                   # 无解（目标被围死 / 起终点不连通）

    @staticmethod
    def _reconstruct(parent, goal):
        path = [goal]
        while parent[path[-1]] is not None:
            path.append(parent[path[-1]])
        return path[::-1]


# ============================================================
# 视线剪枝 / 目标吸附
# ============================================================
def _supercover_free(free, i0, j0, i1, j1, step=0.05):
    """
    超覆盖检查：连续栅格坐标里 (i0,j0)->(i1,j1) 线段**经过的每一个格子**都必须可通行。

    为什么不能用 round()：线段斜穿格子时，round 会把采样点吸到相邻格子，
    实测会出现"路径看着贴着立柱过去"的擦边碰撞（间距 0.613 m < 0.65 m 安全半径）。
    这里改为每 0.05 格采样 + floor 取格，保证不漏掉任何一个被穿越的格子。
    """
    h, w = free.shape
    dist = math.hypot(i1 - i0, j1 - j0)
    steps = max(1, int(math.ceil(dist / step)))
    for k in range(steps + 1):
        t = k / steps
        i = int(math.floor(i0 + (i1 - i0) * t))
        j = int(math.floor(j0 + (j1 - j0) * t))
        if not (0 <= i < h and 0 <= j < w) or not free[i, j]:
            return False
    return True


def line_of_sight(free, a, b):
    """栅格 a->b 的直线是否全程可通行（a、b 为格子下标，按格心连线检查）。"""
    return _supercover_free(free, a[0] + 0.5, a[1] + 0.5, b[0] + 0.5, b[1] + 0.5)


def segment_is_free(free, meta, p_xy, q_xy):
    """世界坐标线段 p->q 是否全程在可通行区域内（给最终路径做几何复检）。"""
    res, (ox, oy) = meta["resolution"], meta["origin"]
    i0, j0 = (p_xy[1] - oy) / res, (p_xy[0] - ox) / res
    i1, j1 = (q_xy[1] - oy) / res, (q_xy[0] - ox) / res
    return _supercover_free(free, i0, j0, i1, j1)


def simplify_world(free, meta, pts):
    """
    贪心视线剪枝（世界坐标版）：能直线安全到达就跳过中间点。

    每一段都用 _supercover_free 逐格复检，所以"剪枝后"的路径依然保证不擦到障碍：
    宁可少剪几个点，也不能出现"看着贴着立柱过去"的假优化。
    """
    if len(pts) <= 2:
        return list(pts)
    out = [pts[0]]
    anchor = 0
    while anchor < len(pts) - 1:
        best, nxt = anchor + 1, anchor + 2
        while nxt < len(pts) and segment_is_free(free, meta, pts[anchor], pts[nxt]):
            best = nxt
            nxt += 1
        out.append(pts[best])
        anchor = best
    return out


def nearest_free(free, ij, max_r=30):
    """点到了障碍/膨胀区上（比如鼠标点在设备上），找附近最近的可行格。"""
    i, j = int(ij[0]), int(ij[1])
    h, w = free.shape
    if 0 <= i < h and 0 <= j < w and free[i, j]:
        return (i, j)
    for r in range(1, max_r + 1):
        best, best_d = None, math.inf
        for di in range(-r, r + 1):
            for dj in range(-r, r + 1):
                if max(abs(di), abs(dj)) != r:
                    continue
                ni, nj = i + di, j + dj
                if 0 <= ni < h and 0 <= nj < w and free[ni, nj]:
                    d = di * di + dj * dj
                    if d < best_d:
                        best, best_d = (ni, nj), d
        if best:
            return best
    return None


def plan_world(free, meta, start_xy, goal_xy, allow_diagonal=True, simplify=True):
    """
    世界坐标（米）进 -> 世界坐标路径出。agv_sim.py 和 app.py 都用这个函数。
    返回 (path_xy 或 None, info)
    """
    t0 = time.perf_counter()
    s = world_to_cell(start_xy[0], start_xy[1], meta)
    g = world_to_cell(goal_xy[0], goal_xy[1], meta)
    s2 = nearest_free(free, s)
    g2 = nearest_free(free, g)
    info = {"start_cell": s, "goal_cell": g, "snapped": {"start": s2, "goal": g2}}
    if s2 is None or g2 is None:
        info["error"] = "起点或终点附近没有可通行栅格"
        info["elapsed_ms"] = (time.perf_counter() - t0) * 1000
        return None, info

    planner = AStarPlanner(free, allow_diagonal)
    cells = planner.plan(s2, g2)
    info["expanded"] = planner.expanded
    if cells is None:
        info["error"] = "起点与终点不连通"
        info["elapsed_ms"] = (time.perf_counter() - t0) * 1000
        return None, info

    raw_len = len(cells)

    def to_world(cs):
        p = [cell_to_world(i, j, meta) for i, j in cs]
        p[0] = tuple(start_xy)        # 首尾补真实坐标，避免路径头尾跳半格
        p[-1] = tuple(goal_xy)
        return p

    path = to_world(cells)
    simplified = False
    if simplify:
        cand = simplify_world(free, meta, path)
        if len(cand) < len(path):
            path, simplified = cand, True

    info.update({
        "cells_raw": raw_len,
        "waypoints": len(path),
        "simplified": simplified,
        "length_m": round(sum(math.dist(path[k], path[k + 1]) for k in range(len(path) - 1)), 3),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
    })
    return path, info


# ============================================================
def main(argv=None):
    ap = argparse.ArgumentParser(description="A* 路径规划测试")
    ap.add_argument("--build", default=str(config.BUILD_DIR))
    ap.add_argument("--start", nargs=2, type=float, required=True, metavar=("X", "Y"))
    ap.add_argument("--goal", nargs=2, type=float, required=True, metavar=("X", "Y"))
    ap.add_argument("--no-diag", action="store_true", help="只用四方向（对照组）")
    ap.add_argument("--no-simplify", action="store_true", help="不做视线剪枝")
    ap.add_argument("--json", default=None, help="把路径保存成 json")
    args = ap.parse_args(argv)

    free, meta = load_map(args.build)
    path, info = plan_world(free, meta, tuple(args.start), tuple(args.goal),
                            allow_diagonal=not args.no_diag, simplify=not args.no_simplify)

    print(f"地图 {free.shape[1]}x{free.shape[0]} 格 @ {meta['resolution']}m")
    print(f"起点 {args.start} -> 栅格 {info['start_cell']}，吸附后 {info['snapped']['start']}")
    print(f"终点 {args.goal} -> 栅格 {info['goal_cell']}，吸附后 {info['snapped']['goal']}")

    if path is None:
        print(f"[失败] {info.get('error')}  ({info['elapsed_ms']:.1f} ms)")
        raise SystemExit(2)

    print(f"[成功] 扩展节点 {info['expanded']} 个，原始 {info['cells_raw']} 格 -> "
          f"剪枝后 {info['waypoints']} 个航点")
    print(f"       路径长度 {info['length_m']:.2f} m，耗时 {info['elapsed_ms']:.1f} ms")
    for k, p in enumerate(path):
        print(f"       #{k:02d} ({p[0]:7.2f}, {p[1]:7.2f})")

    if args.json:
        Path(args.json).write_text(
            json.dumps({"path": [list(p) for p in path], "info": info}, ensure_ascii=False, indent=2),
            encoding="utf-8")
        print(f"       已保存 {args.json}")


if __name__ == "__main__":
    main()
