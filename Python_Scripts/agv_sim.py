# -*- coding: utf-8 -*-
"""
D 角色 —— AGV 仿真小车（数字孪生里的"物理设备"）

它扮演真车：订阅指令 -> 用 A* 规划 -> 沿路径行驶 -> 每 5Hz 上报位姿和电量。
仪表板下发目标、显示轨迹，全靠它发布的消息。

命令：
    python agv_sim.py --id agv01 --x 2.0 --y 8.0
    python agv_sim.py --id agv02 --x 20.0 --y 7.5 --speed 1.2

订阅：
    dtw/agv/<id>/cmd/goal   {"x": 12.0, "y": 7.0, "who": "dashboard"}
    dtw/agv/<id>/cmd/mode   {"mode": "pause" | "resume" | "estop" | "reset"}
发布：
    dtw/agv/<id>/state      位姿/状态/路径（retain=True，仪表板后开也能看到）
    dtw/agv/<id>/event      事件日志
"""

from __future__ import annotations

import argparse
import math
import sys
import time

import config
from astar import plan_world
from grid_map import load_map
from mqtt_client import MqttNode


class AgvSim:
    def __init__(self, agv_id="agv01", x=2.0, y=8.0, yaw=0.0, speed=None,
                 battery=100.0, host=None, port=None, build_dir=None):
        self.id = agv_id
        self.x, self.y, self.yaw = float(x), float(y), float(yaw)
        self.speed = float(speed or config.AGV_SPEED_MPS)
        self.battery = float(battery)
        self.status = "idle"          # idle / moving / paused / estop / arrived / no_path
        self.mode = "auto"
        self.goal = None
        self.path = []
        self.wp = 0
        self.seq = 0
        self.odo = 0.0                # 累计里程

        self.free, self.meta = load_map(build_dir)
        self.node = MqttNode(agv_id, host=host, port=port, on_message=self.on_message)
        self._last_state_t = 0.0

    # ---------------- 通信 ----------------
    def start(self):
        ok = self.node.connect(timeout=3.0)
        if not ok:
            print("[agv_sim] 连不上 MQTT broker。请先启动 Mosquitto：")
            print("          Windows: net start mosquitto   或   mosquitto -c mosquitto.conf -v")
            raise SystemExit(1)
        self.node.subscribe(config.topic(self.id, "cmd", "goal"))
        self.node.subscribe(config.topic(self.id, "cmd", "mode"))
        self.log("info", f"小车 {self.id} 上线，位置 ({self.x:.2f}, {self.y:.2f})")
        self.publish_state(force=True)

    def log(self, level, msg):
        print(f"[{self.id}] {msg}")
        self.node.publish(config.topic(self.id, "event"),
                          {"agv_id": self.id, "level": level, "msg": msg, "t": time.time()})

    def on_message(self, topic, payload):
        kind = topic.rsplit("/", 1)[-1]
        if topic.endswith("cmd/goal"):
            self.set_goal(float(payload["x"]), float(payload["y"]), payload.get("who", "?"))

        elif topic.endswith("cmd/mode"):
            mode = payload.get("mode", "")
            if mode == "pause" and self.status == "moving":
                self.status = "paused"
                self.log("warn", "收到暂停指令")
            elif mode == "resume" and self.status in ("paused", "estop"):
                self.status = "moving" if self.path else "idle"
                self.log("info", "收到恢复指令")
            elif mode == "estop":
                self.status = "estop"
                self.path, self.wp = [], 0
                self.log("error", "急停！路径已清空")
            elif mode == "reset":
                self.status = "idle"
                self.goal, self.path, self.wp = None, [], 0
                self.log("info", "已复位")
            self.publish_state(force=True)

    # ---------------- 业务 ----------------
    def set_goal(self, gx, gy, who="?"):
        if self.status == "estop":
            self.log("error", "急停状态下不接受新目标，请先复位")
            return
        t0 = time.perf_counter()
        path, info = plan_world(self.free, self.meta, (self.x, self.y), (gx, gy))
        ms = (time.perf_counter() - t0) * 1000
        if path is None:
            self.status = "no_path"
            self.log("error", f"目标 ({gx:.2f},{gy:.2f}) 规划失败：{info.get('error')}")
            self.publish_state(force=True)
            return

        self.goal = (gx, gy)
        self.path = path
        self.wp = 1 if len(path) > 1 else 0
        self.status = "moving" if len(path) > 1 else "arrived"
        self.log("info", f"收到 {who} 目标 ({gx:.2f},{gy:.2f})："
                         f"{info['waypoints']} 个航点 / {info['length_m']:.2f} m / 规划 {ms:.1f} ms")
        self.publish_state(force=True)

    def tick(self, dt):
        """沿着航点前进一小步（里程式，不依赖真实运动学）"""
        if self.status != "moving" or self.wp >= len(self.path):
            return
        remain = self.speed * dt
        moved = 0.0
        while remain > 1e-9 and self.wp < len(self.path):
            tx, ty = self.path[self.wp]
            dx, dy = tx - self.x, ty - self.y
            dist = math.hypot(dx, dy)
            if dist < 1e-6:
                self.wp += 1
                continue
            step = min(remain, dist)
            self.x += dx / dist * step
            self.y += dy / dist * step
            self.yaw = math.atan2(dy, dx)
            moved += step
            remain -= step
            if step >= dist - 1e-9:
                self.x, self.y = tx, ty
                self.wp += 1

        self.odo += moved
        self.battery = max(0.0, self.battery - moved * config.BATTERY_DRAIN_PER_S / max(self.speed, 1e-6))

        if self.wp >= len(self.path):
            self.status = "arrived"
            self.path = []
            self.log("info", f"到达 ({self.x:.2f},{self.y:.2f})，耗电至 {self.battery:.1f}%")

    # ---------------- 上报 ----------------
    def publish_state(self, force=False):
        now = time.time()
        if not force and now - self._last_state_t < 1.0 / config.STATE_PUB_HZ:
            return
        self._last_state_t = now
        self.seq += 1
        self.node.publish(config.topic(self.id, "state"), {
            "agv_id": self.id,
            "seq": self.seq,
            "t": round(now, 3),
            "x": round(self.x, 3),
            "y": round(self.y, 3),
            "yaw": round(self.yaw, 3),
            "status": self.status,
            "battery": round(self.battery, 1),
            "goal": list(self.goal) if self.goal else None,
            "path": [[round(px, 2), round(py, 2)] for px, py in self.path],
            "wp": self.wp,
            "odo_m": round(self.odo, 2),
            "speed": self.speed,
        }, retain=True)

    def run(self):
        self.start()
        dt = 1.0 / config.AGV_TICK_HZ
        next_t = time.perf_counter()
        try:
            while True:
                self.tick(dt)
                self.publish_state()
                next_t += dt
                sleep = next_t - time.perf_counter()
                if sleep > 0:
                    time.sleep(sleep)
                else:
                    next_t = time.perf_counter()
        except KeyboardInterrupt:
            print(f"\n[{self.id}] 退出")
        finally:
            self.node.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="AGV 仿真小车")
    ap.add_argument("--id", default="agv01")
    ap.add_argument("--x", type=float, default=2.0)
    ap.add_argument("--y", type=float, default=8.0)
    ap.add_argument("--yaw", type=float, default=0.0)
    ap.add_argument("--speed", type=float, default=config.AGV_SPEED_MPS)
    ap.add_argument("--battery", type=float, default=100.0)
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--build", default=None,
                    help="地图目录（默认 build/；成员 A 工厂布局可传 build/factory）")
    args = ap.parse_args(argv)

    AgvSim(args.id, args.x, args.y, args.yaw, args.speed, args.battery,
           args.host, args.port, build_dir=args.build).run()


if __name__ == "__main__":
    main()
