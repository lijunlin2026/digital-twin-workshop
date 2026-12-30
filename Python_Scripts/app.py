# -*- coding: utf-8 -*-
"""
E 角色 —— 仪表板（tkinter）：数字孪生车间的"数字空间"界面

显示：车间栅格地图、实时轨迹、小车位置/朝向/电量/状态、事件日志
操作：点地图下目标、下发坐标、暂停/继续/急停/复位、一键回充

命令：
    python app.py                        # 先启动 Mosquitto 和 agv_sim.py

线程模型（答辩会问，务必理解）：
    paho 的 on_message 在"网络线程"里跑，tkinter 只能在"主线程"改界面。
    所以消息先进 queue.Queue，界面用 after(50ms) 轮询取出来 —— 千万不要在回调里直接
    操作控件，否则会随机会崩（这是 tkinter + MQTT 最常见的坑）。
"""

from __future__ import annotations

import math
import queue
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

import config
from grid_map import load_map, world_to_cell
from mqtt_client import MqttNode, wait_for_broker

BG = "#1b1d24"
PANEL = "#23262f"
FG = "#e6e8ee"
MUTED = "#9aa3b2"
ACCENT = "#22d3ee"
OK = "#34d399"
WARN = "#f59e0b"
ERR = "#f87171"
AGV_COLORS = ["#f59e0b", "#a78bfa", "#34d399", "#f472b6"]

FONT = ("Microsoft YaHei UI", 10)
FONT_S = ("Microsoft YaHei UI", 9)
FONT_B = ("Microsoft YaHei UI", 11, "bold")


class Dashboard(tk.Tk):
    def __init__(self, build_dir=None, host=None, port=None):
        super().__init__()
        self.title("数字孪生车间 · 路径规划与调度仪表板")
        self.configure(bg=BG)
        self.geometry("1280x820")
        self.minsize(1080, 700)

        self.free, self.meta = load_map(build_dir)
        self.h, self.w = self.free.shape
        self.res = self.meta["resolution"]
        self.ox, self.oy = self.meta["origin"]

        self.q: queue.Queue = queue.Queue()
        self.agvs: dict[str, dict] = {}
        self.event_count = 0

        self._build_ui()
        self._render_static_map()
        self._connect(host, port)
        self.after(60, self._drain_queue)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ================= UI =================
    def _build_ui(self):
        top = tk.Frame(self, bg=BG, height=52)
        top.pack(side=tk.TOP, fill=tk.X, padx=14, pady=(10, 6))
        tk.Label(top, text="数字孪生车间 · 路径规划与调度", bg=BG, fg=FG,
                 font=("Microsoft YaHei UI", 15, "bold")).pack(side=tk.LEFT)
        tk.Label(top, text=f"{self.meta['source']}  |  {self.w}×{self.h} 格  |  "
                           f"{self.res} m/格  |  {self.w*self.res:.1f}×{self.h*self.res:.1f} m",
                 bg=BG, fg=MUTED, font=FONT_S).pack(side=tk.LEFT, padx=16, pady=(6, 0))

        self.lbl_mqtt = tk.Label(top, text="● 未连接", bg=BG, fg=ERR, font=FONT)
        self.lbl_mqtt.pack(side=tk.RIGHT, padx=(8, 0))
        tk.Button(top, text="重连", command=self._reconnect, bg=PANEL, fg=FG, font=FONT_S,
                  relief=tk.FLAT, padx=10).pack(side=tk.RIGHT)

        body = tk.Frame(self, bg=BG)
        body.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=14)

        # ---- 左：地图 ----
        left = tk.Frame(body, bg=BG)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.canvas = tk.Canvas(left, bg="#14151a", highlightthickness=0, bd=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.canvas.bind("<Configure>", lambda e: self._render_static_map())

        legend = tk.Frame(left, bg=BG)
        legend.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 0))
        for text, color in (("可通行", "#eef0f3"), ("障碍/膨胀区", "#2b2f38"),
                            ("实时轨迹", ACCENT), ("小车", AGV_COLORS[0]),
                            ("充电桩", OK)):
            tk.Label(legend, text="■", bg=BG, fg=color, font=("Segoe UI", 11)).pack(side=tk.LEFT)
            tk.Label(legend, text=text, bg=BG, fg=MUTED, font=FONT_S).pack(side=tk.LEFT, padx=(0, 14))

        # ---- 右：控制面板 ----
        right = tk.Frame(body, bg=PANEL, width=330)
        right.pack(side=tk.RIGHT, fill=tk.Y, padx=(12, 0))
        right.pack_propagate(False)

        def section(title):
            f = tk.Frame(right, bg=PANEL)
            f.pack(fill=tk.X, padx=14, pady=(12, 0))
            tk.Label(f, text=title, bg=PANEL, fg=ACCENT, font=FONT_B).pack(anchor="w")
            return f

        section("① 目标下发")
        row = tk.Frame(right, bg=PANEL)
        row.pack(fill=tk.X, padx=14, pady=(8, 0))
        tk.Label(row, text="X(m)", bg=PANEL, fg=MUTED, font=FONT_S).pack(side=tk.LEFT)
        self.ent_x = tk.Entry(row, width=7, bg="#15171d", fg=FG, insertbackground=FG,
                              relief=tk.FLAT, font=FONT)
        self.ent_x.pack(side=tk.LEFT, padx=(4, 10))
        tk.Label(row, text="Y(m)", bg=PANEL, fg=MUTED, font=FONT_S).pack(side=tk.LEFT)
        self.ent_y = tk.Entry(row, width=7, bg="#15171d", fg=FG, insertbackground=FG,
                              relief=tk.FLAT, font=FONT)
        self.ent_y.pack(side=tk.LEFT, padx=4)
        default_x = self.ox + self.w * self.res * 0.75
        default_y = self.oy + self.h * self.res * 0.5
        self.ent_x.insert(0, f"{default_x:.1f}")
        self.ent_y.insert(0, f"{default_y:.1f}")

        self.var_click = tk.BooleanVar(value=True)
        tk.Checkbutton(right, text="点击地图直接下发目标（演示推荐）", variable=self.var_click,
                       bg=PANEL, fg=MUTED, selectcolor=PANEL, activebackground=PANEL,
                       activeforeground=FG, font=FONT_S, anchor="w").pack(fill=tk.X, padx=10, pady=(6, 0))

        btns = tk.Frame(right, bg=PANEL)
        btns.pack(fill=tk.X, padx=14, pady=8)
        self._btn(btns, "下发目标", self._send_from_entry, ACCENT).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 6))
        self._btn(btns, "一键回充", self._send_charge, OK).pack(side=tk.LEFT, expand=True, fill=tk.X)

        section("② 车辆控制")
        row2 = tk.Frame(right, bg=PANEL)
        row2.pack(fill=tk.X, padx=14, pady=(8, 0))
        for text, mode, color in (("暂停", "pause", WARN), ("继续", "resume", OK),
                                  ("急停", "estop", ERR), ("复位", "reset", MUTED)):
            self._btn(row2, text, lambda m=mode: self._send_mode(m), color, small=True)\
                .pack(side=tk.LEFT, expand=True, fill=tk.X, padx=2)

        section("③ 车辆状态")
        self.tree = ttk.Treeview(right, columns=("id", "st", "bat", "x", "y"),
                                 show="headings", height=5)
        for col, text, width in (("id", "编号", 62), ("st", "状态", 66),
                                 ("bat", "电量", 54), ("x", "X", 54), ("y", "Y", 54)):
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor="center")
        self.tree.pack(fill=tk.X, padx=14, pady=6)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._sync_selected())

        self.lbl_info = tk.Label(right, text="等待小车上线…", bg=PANEL, fg=MUTED,
                                 font=FONT_S, justify="left", anchor="w", wraplength=300)
        self.lbl_info.pack(fill=tk.X, padx=14, pady=(0, 6))

        self.lbl_hint = tk.Label(right, text="提示：先运行 agv_sim.py 让小车上线，再点地图下发目标",
                                 bg=PANEL, fg="#6b7280", font=("Microsoft YaHei UI", 8),
                                 justify="left", anchor="w", wraplength=300)
        self.lbl_hint.pack(fill=tk.X, padx=14, pady=(0, 10))

        # ---- 底部：日志 ----
        logf = tk.Frame(self, bg=BG)
        logf.pack(side=tk.BOTTOM, fill=tk.X, padx=14, pady=(8, 12))
        tk.Label(logf, text="事件日志", bg=BG, fg=MUTED, font=FONT_S).pack(anchor="w")
        wrap = tk.Frame(logf, bg=BG)
        wrap.pack(fill=tk.X)
        self.log_text = tk.Text(wrap, height=7, bg="#15171d", fg=MUTED, relief=tk.FLAT,
                                font=("Consolas", 9), insertbackground=FG, state=tk.DISABLED)
        self.log_text.pack(side=tk.LEFT, fill=tk.X, expand=True)
        sb = tk.Scrollbar(wrap, command=self.log_text.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_text.configure(yscrollcommand=sb.set)
        for tag, color in (("info", "#9aa3b2"), ("warn", WARN), ("error", ERR), ("ok", OK)):
            self.log_text.tag_configure(tag, foreground=color)

    def _btn(self, parent, text, cmd, color, small=False):
        return tk.Button(parent, text=text, command=cmd, bg=PANEL, fg=color,
                         activebackground="#2c3040", activeforeground=color,
                         relief=tk.FLAT, bd=0, cursor="hand2",
                         font=(FONT_S if small else FONT))

    # ================= 地图绘制 =================
    def _render_static_map(self):
        cw = max(self.canvas.winfo_width(), 200)
        ch = max(self.canvas.winfo_height(), 200)
        self.cell = max(2, min((cw - 8) / self.w, (ch - 8) / self.h))
        self.map_px_w = int(self.w * self.cell)
        self.map_px_h = int(self.h * self.cell)

        img = Image.new("RGB", (self.w, self.h), (238, 240, 243))
        pix = img.load()
        for i in range(self.h):
            row = self.free[i]
            for j in range(self.w):
                if not row[j]:
                    pix[j, self.h - 1 - i] = (43, 47, 56)   # 图像行向下增，世界 y 向上增
        img = img.resize((self.map_px_w, self.map_px_h), Image.NEAREST)
        self.photo = ImageTk.PhotoImage(img)

        self.canvas.delete("all")
        self.canvas.create_image(4, 4, image=self.photo, anchor="nw", tags="map")
        for xy in self.meta.get("pois", {}).get("charger", []):
            cx, cy = self._w2c(*xy)
            self._oval(cx, cy, 9, fill="", outline=OK, width=2, tags="static")
            # 充电桩常贴在图纸边缘，标签按上下空间自动翻转，避免被画布裁掉
            self.canvas.create_text(cx, cy + 18 if cy < 40 else cy - 18,
                                    text="充电桩", fill=OK, font=FONT_S, tags="static")
        self.canvas.create_rectangle(4, 4, 4 + self.map_px_w, 4 + self.map_px_h,
                                     outline="#3a3f4b", tags="static")
        self.canvas.tag_lower("map")

    def _w2c(self, x, y):
        return 4 + (x - self.ox) / self.res * self.cell, \
               4 + self.map_px_h - (y - self.oy) / self.res * self.cell

    def _c2w(self, cx, cy):
        return (self.ox + (cx - 4) / self.cell * self.res,
                self.oy + (self.map_px_h - (cy - 4)) / self.cell * self.res)

    def _oval(self, cx, cy, r, **kw):
        return self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r, **kw)

    def _redraw_dynamic(self):
        self.canvas.delete("dyn")
        for idx, (aid, st) in enumerate(sorted(self.agvs.items())):
            color = AGV_COLORS[idx % len(AGV_COLORS)]

            path = st.get("path") or []
            if len(path) >= 2:
                pts = [c for p in path for c in self._w2c(*p)]
                self.canvas.create_line(*pts, fill=ACCENT, width=2, dash=(6, 4), tags="dyn")
                for p in path:
                    x, y = self._w2c(*p)
                    self._oval(x, y, 2.2, fill=ACCENT, outline="", tags="dyn")

            gx, gy = self._w2c(st["x"], st["y"])
            yaw = st.get("yaw", 0.0)
            tip = (gx + math.cos(yaw) * 13, gy - math.sin(yaw) * 13)
            l = (gx + math.cos(yaw + 2.5) * 11, gy - math.sin(yaw + 2.5) * 11)
            r = (gx + math.cos(yaw - 2.5) * 11, gy - math.sin(yaw - 2.5) * 11)
            self.canvas.create_polygon(*tip, *l, *r, fill=color, outline="#0b0c10",
                                       width=2, tags="dyn")
            self.canvas.create_text(gx, gy - 20, text=aid, fill=color,
                                    font=("Consolas", 9, "bold"), tags="dyn")
            if st.get("goal"):
                tgx, tgy = self._w2c(*st["goal"])
                self.canvas.create_line(tgx - 6, tgy, tgx + 6, tgy, fill=WARN, width=2, tags="dyn")
                self.canvas.create_line(tgx, tgy - 6, tgx, tgy + 6, fill=WARN, width=2, tags="dyn")

    # ================= MQTT =================
    def _connect(self, host=None, port=None):
        self.lbl_mqtt.configure(text="● 连接中…", fg=WARN)
        self.node = MqttNode("dashboard", host=host, port=port,
                             on_message=lambda t, p: self.q.put((t, p)),
                             on_connect=self._on_connect,
                             on_disconnect=lambda: self.q.put(("__status__", False)))

        def worker():
            self.node.connect(timeout=3.0)
        threading.Thread(target=worker, daemon=True).start()

    def _on_connect(self, ok):
        if ok:
            self.node.subscribe(config.TOPIC_PREFIX + "/agv/+/state", qos=1)
            self.node.subscribe(config.TOPIC_PREFIX + "/agv/+/event", qos=1)
        self.q.put(("__status__", ok))

    def _reconnect(self):
        try:
            self.node.close()
        except Exception:
            pass
        self._connect()

    # ================= 消息处理（主线程） =================
    def _drain_queue(self):
        dirty = False
        for _ in range(200):
            try:
                topic, payload = self.q.get_nowait()
            except queue.Empty:
                break

            if topic == "__status__":
                if payload:
                    self.lbl_mqtt.configure(text="● 已连接", fg=OK)
                    self._log("ok", f"MQTT 已连接 {self.node.host}:{self.node.port}")
                else:
                    self.lbl_mqtt.configure(text="● 未连接", fg=ERR)
                    self._log("error", "MQTT 未连接，请检查 Mosquitto 是否启动")
                continue

            if topic.endswith("/state"):
                aid = payload.get("agv_id") or topic.split("/")[2]
                payload["_rx"] = time.time()
                self.agvs[aid] = payload
                dirty = True
            elif topic.endswith("/event"):
                self.event_count += 1
                self._log(payload.get("level", "info"),
                          f"[{payload.get('agv_id', '?')}] {payload.get('msg', '')}")

        if dirty:
            self._refresh_agv_table()
            self._redraw_dynamic()

        if self.agvs:
            self.lbl_info.configure(text=self._info_text())
        self.after(60, self._drain_queue)

    def _refresh_agv_table(self):
        ids = sorted(self.agvs)
        for i, aid in enumerate(ids):
            st = self.agvs[aid]
            stale = time.time() - st.get("_rx", 0) > 6
            status = "离线" if stale else st.get("status", "?")
            values = (aid, status, f"{st.get('battery', 0):.0f}%",
                      f"{st.get('x', 0):.2f}", f"{st.get('y', 0):.2f}")
            if not self.tree.exists(aid):
                self.tree.insert("", tk.END, iid=aid, values=values)
            else:
                self.tree.item(aid, values=values)
        if ids and not self.tree.selection():
            self.tree.selection_set(ids[0])
            self._sync_selected()

    def _selected(self):
        sel = self.tree.selection()
        if sel:
            return sel[0]
        return sorted(self.agvs)[0] if self.agvs else None

    def _sync_selected(self):
        aid = self._selected()
        if aid and aid in self.agvs:
            st = self.agvs[aid]
            if st.get("goal"):
                self.ent_x.delete(0, tk.END)
                self.ent_x.insert(0, f"{st['goal'][0]:.1f}")
                self.ent_y.delete(0, tk.END)
                self.ent_y.insert(0, f"{st['goal'][1]:.1f}")

    def _info_text(self):
        aid = self._selected()
        if not aid or aid not in self.agvs:
            return "等待小车上线…"
        st = self.agvs[aid]
        stale = time.time() - st.get("_rx", 0) > 6
        return (f"编号 {aid}   状态 {'离线' if stale else st.get('status')}\n"
                f"位姿 ({st.get('x', 0):.2f}, {st.get('y', 0):.2f})  "
                f"朝向 {st.get('yaw', 0):.2f} rad\n"
                f"电量 {st.get('battery', 0):.1f}%   里程 {st.get('odo_m', 0):.1f} m\n"
                f"剩余航点 {max(0, len(st.get('path') or []) - st.get('wp', 0))} 个  "
                f"消息序号 {st.get('seq', 0)}")

    # ================= 操作 =================
    def _on_canvas_click(self, event):
        x, y = self._c2w(event.x, event.y)
        x = min(max(x, self.ox), self.ox + self.w * self.res)
        y = min(max(y, self.oy), self.oy + self.h * self.res)
        self.ent_x.delete(0, tk.END)
        self.ent_x.insert(0, f"{x:.1f}")
        self.ent_y.delete(0, tk.END)
        self.ent_y.insert(0, f"{y:.1f}")
        if self.var_click.get():
            self._publish_goal(x, y)

    def _send_from_entry(self):
        try:
            x, y = float(self.ent_x.get()), float(self.ent_y.get())
        except ValueError:
            messagebox.showwarning("输入有误", "X / Y 必须是数字（单位：米）")
            return
        self._publish_goal(x, y)

    def _send_charge(self):
        chargers = self.meta.get("pois", {}).get("charger", [])
        if not chargers:
            messagebox.showinfo("没有充电桩", "DXF 里没有 CHARGER 图层，先补一个充电桩位置")
            return
        self._publish_goal(*chargers[0])

    def _publish_goal(self, x, y):
        aid = self._selected()
        if not aid:
            self._log("warn", "还没有小车上线：先运行  python agv_sim.py --id agv01 --x 2 --y 8")
            return
        i, j = world_to_cell(x, y, self.meta)
        if 0 <= i < self.h and 0 <= j < self.w and not self.free[i, j]:
            self._log("warn", f"目标 ({x:.1f},{y:.1f}) 落在障碍上，小车会自动吸附到最近可行点")
        self.node.publish(config.topic(aid, "cmd", "goal"),
                          {"x": round(x, 2), "y": round(y, 2), "who": "dashboard"})
        self._log("info", f"→ {aid} 目标 ({x:.2f}, {y:.2f})")

    def _send_mode(self, mode):
        aid = self._selected()
        if not aid:
            self._log("warn", "还没有小车上线")
            return
        self.node.publish(config.topic(aid, "cmd", "mode"), {"mode": mode, "who": "dashboard"})
        self._log("info", f"→ {aid} 指令 {mode}")

    # ================= 日志 / 退出 =================
    def _log(self, level, msg):
        ts = time.strftime("%H:%M:%S")
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, f"[{ts}] {msg}\n", level if level in ("info", "warn", "error", "ok") else "info")
        if int(self.log_text.index("end-1c").split(".")[0]) > 400:
            self.log_text.delete("1.0", "80.0")
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _on_close(self):
        try:
            self.node.close()
        except Exception:
            pass
        self.destroy()


def main():
    import argparse
    ap = argparse.ArgumentParser(description="数字孪生车间仪表板")
    ap.add_argument("--build", default=str(config.BUILD_DIR))
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", type=int, default=None)
    args = ap.parse_args()
    if not wait_for_broker(args.host, args.port):
        print(f"[app] 提示：{config.MQTT_HOST}:{config.MQTT_PORT} 上没有 broker，界面会显示“未连接”")
        print("      先启动 Mosquitto： net start mosquitto")
    Dashboard(args.build, args.host, args.port).mainloop()


if __name__ == "__main__":
    main()
