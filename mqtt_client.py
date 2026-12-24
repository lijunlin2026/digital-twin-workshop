# -*- coding: utf-8 -*-
"""
D 角色 —— MQTT 通信封装

全组所有模块（小车、仪表板、自检脚本）都通过 MqttNode 收发消息，
这样以后从本机 Mosquitto 换成老师给的服务器，只改 config.py 一处。

同时兼容 paho-mqtt 1.x 和 2.x（不同版本回调签名不一样，这里已经抹平）。

自检：
    python mqtt_client.py --selftest          # 连上 broker，发一条再收一条
"""

from __future__ import annotations

import json
import socket
import threading
import time

import paho.mqtt.client as mqtt

import config

try:                       # paho-mqtt >= 2.0
    from paho.mqtt.enums import CallbackAPIVersion
    _V2 = True
except Exception:          # paho-mqtt 1.x
    _V2 = False


def wait_for_broker(host=None, port=None, timeout=2.0):
    """broker 有没有起来？返回 True/False，不抛异常（给仪表板显示连接状态用）。"""
    host = host or config.MQTT_HOST
    port = int(port or config.MQTT_PORT)
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


class MqttNode:
    """
    用法：
        node = MqttNode("dashboard", on_message=lambda t, p: print(t, p))
        node.connect(timeout=3)          # 连不上会返回 False
        node.subscribe("dtw/agv/+/state")
        node.publish("dtw/agv/agv01/cmd/goal", {"x": 10, "y": 7})
        ...
        node.close()
    """

    def __init__(self, client_id, host=None, port=None, on_message=None,
                 on_connect=None, on_disconnect=None, clean_session=True):
        self.client_id = client_id
        self.host = host or config.MQTT_HOST
        self.port = int(port or config.MQTT_PORT)
        self.on_message_cb = on_message
        self.on_connect_cb = on_connect
        self.on_disconnect_cb = on_disconnect

        self._connected = threading.Event()
        self.is_connected = False
        self.msg_count = 0
        self.last_error = ""

        if _V2:
            self.client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=client_id)
        else:
            self.client = mqtt.Client(client_id=client_id, clean_session=clean_session)

        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message
        self.client.on_disconnect = self._on_disconnect
        self.client.reconnect_delay_set(min_delay=1, max_delay=10)

    # ---------- 内部回调 ----------
    def _on_connect(self, client, userdata, flags, rc, properties=None):
        ok = not getattr(rc, "is_failure", rc != 0)
        self.is_connected = bool(ok)
        if ok:
            self._connected.set()
            self.last_error = ""
        else:
            self.last_error = f"连接被拒绝: {rc}"
        if self.on_connect_cb:
            self.on_connect_cb(self.is_connected)

    def _on_disconnect(self, client, userdata, *args):
        self.is_connected = False
        self._connected.clear()
        self.last_error = "连接已断开"
        if self.on_disconnect_cb:
            self.on_disconnect_cb()

    def _on_message(self, client, userdata, msg):
        self.msg_count += 1
        if not self.on_message_cb:
            return
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except Exception:
            payload = {"_raw": msg.payload.decode("utf-8", errors="replace")}
        try:
            self.on_message_cb(msg.topic, payload)
        except Exception as exc:                    # 回调里出错不能把网络线程搞死
            print(f"[MqttNode] 消息处理异常 {msg.topic}: {exc}")

    # ---------- 对外方法 ----------
    def connect(self, timeout=3.0):
        try:
            self.client.connect(self.host, self.port, config.MQTT_KEEPALIVE)
        except OSError as exc:
            self.last_error = f"连不上 {self.host}:{self.port}（{exc}）"
            print(f"[MqttNode] {self.last_error}")
            return False
        self.client.loop_start()
        return self._connected.wait(timeout)

    def subscribe(self, topic, qos=1):
        self.client.subscribe(topic, qos=qos)
        return self

    def publish(self, topic, payload: dict, retain=False, qos=1):
        if not self.is_connected:
            return False
        data = json.dumps(payload, ensure_ascii=False)
        result = self.client.publish(topic, data, qos=qos, retain=retain)
        return result.rc == mqtt.MQTT_ERR_SUCCESS

    def close(self):
        try:
            self.client.disconnect()
        except Exception:
            pass
        try:
            self.client.loop_stop()
        except Exception:
            pass
        self.is_connected = False


def _selftest():
    print(f"[selftest] 目标 broker {config.MQTT_HOST}:{config.MQTT_PORT}")
    if not wait_for_broker():
        print("[selftest] 失败：broker 没启动。Windows 下先运行: net start mosquitto")
        raise SystemExit(1)

    got = {}

    def on_msg(topic, payload):
        got["topic"] = topic
        got["payload"] = payload
        got["ts"] = time.time()

    sub = MqttNode("selftest_sub", on_message=on_msg)
    pub = MqttNode("selftest_pub")
    if not (sub.connect() and pub.connect()):
        print("[selftest] 失败：连接 broker 超时")
        raise SystemExit(1)

    sub.subscribe("dtw/selftest/hello")
    time.sleep(0.3)
    t0 = time.time()
    pub.publish("dtw/selftest/hello", {"msg": "你好 MQTT", "ts": t0})

    for _ in range(50):
        if "payload" in got:
            break
        time.sleep(0.02)

    sub.close()
    pub.close()
    if "payload" not in got:
        print("[selftest] 失败：3 秒内没收到自己发的消息")
        raise SystemExit(1)
    print(f"[selftest] 通过：topic={got['topic']} payload={got['payload']} "
          f"单程延迟 {(got['ts']-t0)*1000:.1f} ms")


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        _selftest()
    else:
        print(__doc__)
