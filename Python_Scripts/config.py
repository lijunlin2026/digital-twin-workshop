# -*- coding: utf-8 -*-
"""
全局配置 —— 全组 4 个角色共用的唯一参数来源。

谁要改参数（比如换 MQTT 服务器 IP、改地图分辨率），只改这里，
不要在自己模块里写死数字，否则联调必然对不上。
"""

from pathlib import Path

# ---------- 路径 ----------
ROOT = Path(__file__).resolve().parent.parent   # 项目根目录（Python_Scripts 的上一级）
BUILD_DIR = ROOT / "Output_Data" / "build"      # 地图生成物（栅格地图、预览图）
DXF_PATH = ROOT / "CAD_Models" / "workshop.dxf"  # 车间平面图（B 角色的交付物）

# ---------- MQTT ----------
MQTT_HOST = "127.0.0.1"      # 本机 Mosquitto；如果服务器在别的电脑，改成那台电脑的局域网 IP
MQTT_PORT = 1883
MQTT_KEEPALIVE = 30
TOPIC_PREFIX = "dtw"         # dtw = digital twin workshop

# ---------- 地图 ----------
MAP_RESOLUTION_M = 0.2       # 一个栅格 = 0.2 米（越大越粗、规划越快）
ROBOT_RADIUS_M = 0.35        # 小车半径，用于给障碍物做"安全膨胀"，防止贴墙
WALL_THICKNESS_M = 0.24      # 墙体中心线按 24cm 厚画（真实车间常见 240 墙）

# ---------- 小车 ----------
AGV_SPEED_MPS = 2.5          # 仿真车速 m/s（答辩 1.5~2.5 都合适；改这个数就改全局速度）
AGV_TICK_HZ = 20             # 动力学刷新频率
STATE_PUB_HZ = 5             # 状态上报频率（仪表板刷新跟着这个走）
BATTERY_DRAIN_PER_S = 0.01   # 行驶时每秒掉多少电（百分比）


def topic(agv_id: str, *parts: str) -> str:
    """拼 topic：topic('agv01', 'cmd', 'goal') -> 'dtw/agv/agv01/cmd/goal'"""
    return "/".join([TOPIC_PREFIX, "agv", agv_id, *parts])
