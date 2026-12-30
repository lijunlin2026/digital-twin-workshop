# -*- coding: utf-8 -*-
"""
A 角色 —— 一键联调启动器（答辩现场就按这个来）

它依次做：
    1. 检查 MQTT broker 是否在跑
    2. 没有地图就自动生成（示例 DXF -> 栅格）
    3. 拉起 2 台仿真小车（agv01 / agv02）
    4. 打开仪表板

命令：
    python run_demo.py               # 全量启动
    python run_demo.py --agvs 1      # 只启动一台车
    python run_demo.py --no-gui      # 只启动小车，不开界面（用 mosquitto_sub 看数据）

退出：在终端按 Ctrl+C，会一起关掉小车进程。
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import config
from mqtt_client import wait_for_broker

ROOT = Path(__file__).resolve().parent
PY = sys.executable          # 当前解释器，保证子进程用同一个虚拟环境

# 两台车的初始位置（都在主通道里，可通行）
SPAWNS = [("agv01", 2.0, 8.0), ("agv02", 21.0, 7.5)]


def ensure_map():
    grid = config.BUILD_DIR / "grid.npz"
    if grid.exists():
        print(f"[1/4] 地图已存在：{grid}")
        return
    print("[1/4] 没有地图，开始生成…")
    if not config.DXF_PATH.exists():
        subprocess.run([PY, str(ROOT / "make_sample_dxf.py")], cwd=ROOT, check=True)
    subprocess.run([PY, str(ROOT / "grid_map.py")], cwd=ROOT, check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agvs", type=int, default=len(SPAWNS), help="启动几台仿真小车")
    ap.add_argument("--no-gui", action="store_true", help="不打开仪表板")
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", type=int, default=None)
    args = ap.parse_args()

    host = args.host or config.MQTT_HOST
    port = args.port or config.MQTT_PORT

    print(f"[0/4] 检查 broker {host}:{port} …")
    if not wait_for_broker(host, port):
        print("\n[X] MQTT broker 没启动。Windows 下二选一：")
        print("    ① 以管理员身份打开 PowerShell：net start mosquitto")
        print("    ② 手动前台运行：mosquitto -c \"C:\\Program Files\\mosquitto\\mosquitto.conf\" -v")
        print("    装好之后重新运行本脚本。\n")
        raise SystemExit(1)
    print("      broker 正常")

    ensure_map()

    procs = []
    try:
        print(f"[2/4] 启动 {min(args.agvs, len(SPAWNS))} 台仿真小车…")
        for aid, x, y in SPAWNS[:args.agvs]:
            p = subprocess.Popen([PY, str(ROOT / "agv_sim.py"), "--id", aid,
                                  "--x", str(x), "--y", str(y), "--host", host, "--port", str(port)],
                                 cwd=ROOT)
            procs.append(p)
            print(f"      {aid} @ ({x}, {y})  pid={p.pid}")
            time.sleep(0.6)

        print("[3/4] 等待小车完成上线握手…")
        time.sleep(1.2)

        if args.no_gui:
            print("[4/4] --no-gui：小车在后台跑，Ctrl+C 结束")
            while all(p.poll() is None for p in procs):
                time.sleep(0.5)
        else:
            print("[4/4] 打开仪表板（关掉仪表板窗口即可结束演示）")
            subprocess.run([PY, str(ROOT / "app.py"), "--host", host, "--port", str(port)], cwd=ROOT)

    except KeyboardInterrupt:
        print("\n[中断] 正在退出…")
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=3)
            except Exception:
                p.kill()
        print("[完成] 全部进程已关闭")


if __name__ == "__main__":
    main()
