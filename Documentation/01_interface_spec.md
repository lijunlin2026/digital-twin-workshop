# 接口文档（A 角色 · 系统集成）

> 版本 v1.0 · 冻结日期：第 3 天 · 变更需 A 同意并在文末记录
> 这份文档是全组唯一的"合同"。**任何人不许私自改 topic 名、字段名、坐标约定**，
> 否则联调时会出现"仪表板收不到数据"这种查一整晚的 bug。

---

## 1. 分层架构

```
┌──────────────────────────── 数字空间（上位机） ────────────────────────────┐
│  仪表板 app.py（E）                                                       │
│    ├─ 读 Output_Data/build/grid.npz 显示地图                                          │
│    ├─ 发 cmd/goal、cmd/mode                                               │
│    └─ 订阅 state、event 显示位姿与日志                                     │
└───────────────────────────────┬──────────────────────────────────────────┘
                                │ MQTT（Mosquitto，1883）
┌───────────────────────────────┴──────────────────────────────────────────┐
│  物理设备仿真 agv_sim.py（D）                                              │
│    ├─ 订阅 cmd/goal  → 调 astar.plan_world()（C）                          │
│    ├─ 沿航点行驶（20 Hz 积分）                                             │
│    └─ 发布 state（5 Hz）/ event                                           │
└──────────────────────────────────────────────────────────────────────────┘
        ▲ 静态数据：CAD_Models/workshop.dxf → grid_map.py（B）→ Output_Data/build/grid.npz
```

---

## 2. 坐标与单位约定（最容易出错，先记住）

| 项 | 约定 |
|---|---|
| 世界坐标 | **米**，右手系，原点 = 图纸左下角（DXF 的 0,0 附近） |
| 角度 | `yaw` 弧度，0 = +X 方向，逆时针为正（和数学一致） |
| 栅格下标 | `(i, j)`，`i` = 行（对应 y），`j` = 列（对应 x），**i 向上增、j 向右增** |
| 栅格中心 | `x = origin_x + (j+0.5)*res`，`y = origin_y + (i+0.5)*res` |
| 地图数据 | `obstacle[i][j] = 1` 表示**不可通行**（已按小车半径膨胀 0.35 m） |
| 时间 | Unix 时间戳（秒，浮点） |
| 单位统一 | 图纸里 mm → 代码里一律 m，转换只在 `grid_map.read_dxf()` 里做 |

---

## 3. MQTT 主题规范

前缀固定 `dtw/agv/<agv_id>/...`，`agv_id` 形如 `agv01`。

| 主题 | 方向 | QoS | retain | 说明 |
|---|---|---|---|---|
| `dtw/agv/{id}/cmd/goal` | 仪表板 → 小车 | 1 | 否 | 下发目标点 |
| `dtw/agv/{id}/cmd/mode` | 仪表板 → 小车 | 1 | 否 | 暂停/继续/急停/复位 |
| `dtw/agv/{id}/state` | 小车 → 仪表板 | 1 | **是** | 位姿+状态+剩余路径，5 Hz |
| `dtw/agv/{id}/event` | 小车 → 全部 | 1 | 否 | 事件日志（到达、失败、急停…） |
| `dtw/selftest/hello` | 自检 | 1 | 否 | `python Python_Scripts\mqtt_client.py --selftest` 用 |

> 用 `retain=True` 的目的：仪表板中途打开或重连后，能立刻拿到小车最后一次状态，
> 不用等下一帧（否则界面会空白 200 ms）。

### 3.1 `cmd/goal` 载荷

```json
{ "x": 12.0, "y": 7.0, "who": "dashboard" }
```

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| x, y | float | 是 | 目标点世界坐标（米）；落在障碍上小车会自动吸附到最近可行点 |
| who | string | 否 | 谁发的，用于日志追溯 |

### 3.2 `cmd/mode` 载荷

```json
{ "mode": "pause" }
```

`mode` 取值：`pause`（暂停，保留路径）｜ `resume`（继续）｜ `estop`（急停，清空路径）｜ `reset`（复位，清目标）。

> 语义约定：**急停不会被 resume 解除**，必须先 `reset`，这是安全逻辑，答辩可以强调。

### 3.3 `state` 载荷（5 Hz）

```json
{
  "agv_id": "agv01",
  "seq": 128,
  "t": 1733900000.123,
  "x": 6.42, "y": 8.01, "yaw": 0.02,
  "status": "moving",
  "battery": 96.4,
  "goal": [12.0, 7.0],
  "path": [[6.42,8.01],[10.0,8.0],[12.0,7.0]],
  "wp": 1,
  "odo_m": 4.37,
  "speed": 0.9
}
```

| 字段 | 说明 |
|---|---|
| `status` | `idle` 空闲 / `moving` 行驶 / `paused` 暂停 / `estop` 急停 / `arrived` 已到达 / `no_path` 规划失败 |
| `path` | 剩余航点（世界坐标，已剪枝）；为空数组表示无路径 |
| `wp` | 当前正在追的航点下标 |
| `seq` | 自增序号，仪表板可用它算丢包 |
| `odo_m` | 累计里程（米） |
| `battery` | 0~100（%） |

### 3.4 `event` 载荷

```json
{ "agv_id": "agv01", "level": "info", "msg": "到达 (12.00,7.00)，耗电至 96.1%", "t": 1733900002.4 }
```

`level` ∈ `info` / `warn` / `error`，仪表板按等级上色。

---

## 4. Python 模块接口（代码级契约）

### 4.1 `grid_map.py`（B）

```python
free, meta = load_map(build_dir="build")
#   free: numpy bool[H, W]，True = 可通行
#   meta: {"resolution":0.2, "origin":[x0,y0], "shape":[H,W], "size_m":[w,h],
#          "inflate_m":0.35, "pois":{"charger":[[x,y],...]}, "free_ratio":0.376, ...}

i, j = world_to_cell(x, y, meta)      # 米 -> 栅格（不检查越界）
x, y = cell_to_world(i, j, meta)      # 栅格中心 -> 米
```

### 4.2 `astar.py`（C）

```python
class AStarPlanner:
    def __init__(self, free, allow_diagonal=True)
    def plan(self, start_ij, goal_ij) -> list[(i,j)] | None    # None = 无解
    # 属性：expanded（扩展节点数，用于性能报告）

path_xy, info = plan_world(free, meta, start_xy, goal_xy,
                           allow_diagonal=True, simplify=True)
#   path_xy: [(x,y), ...]，首点=起点真实坐标，末点=目标真实坐标；无解为 None
#   info: {"start_cell","goal_cell","snapped":{"start","goal"},
#          "expanded","cells_raw","waypoints","length_m","elapsed_ms"} 或含 "error"
```

**硬性要求**：返回路径上每一格必须满足 `free[i][j] == True`（自测 T3 会逐格校验）。

### 4.3 `mqtt_client.py`（D）

```python
node = MqttNode(client_id, host=None, port=None, on_message=None, on_connect=None)
ok   = node.connect(timeout=3.0)          # False = broker 没起
node.subscribe("dtw/agv/+/state", qos=1)  # 支持 + 通配
node.publish("dtw/agv/agv01/cmd/goal", {"x":1,"y":2}, retain=False, qos=1)
node.close()
```

回调线程说明：`on_message(topic: str, payload: dict)` 运行在 **paho 网络线程**，
GUI 里必须转 `queue.Queue` 再回主线程，禁止直接操作控件。

### 4.4 `agv_sim.py`（D）

命令行契约（`run_demo.py` 依赖它，不能改名）：

```
python Python_Scripts\agv_sim.py --id agv01 --x 2.0 --y 8.0 [--speed 0.9] [--host 127.0.0.1] [--port 1883]
```

---

## 5. 时序（一次完整下发的消息流）

```
仪表板                 broker                 小车
  │  publish cmd/goal     │                     │
  ├──────────────────────►│────────────────────►│ on_message
  │                       │                     │ world_to_cell → A* → 剪枝
  │                       │◄────────────────────┤ publish state(status=moving, path=[...])
  │◄──────────────────────┤                     │
  │  画轨迹、刷新表格       │                     │ 每 50ms 前进一步
  │                       │◄────────────────────┤ publish state ... (5 Hz)
  │                       │◄────────────────────┤ publish event("到达")
  │  日志显示"到达"        │                     │
```

---

## 6. 异常与降级约定

| 场景 | 约定行为 |
|---|---|
| broker 未启动 | 仪表板显示"未连接"但界面可用；小车启动即退出并打印启动命令 |
| 目标落在障碍上 | 吸附到最近可行格，发 `event(level=warn)` 说明 |
| 起终点不连通 | `no_path` 状态 + `event(level=error)`，保留原路径不清空 |
| 电量 < 5% | 仪表板标红，建议回充（一键回充按钮） |
| 状态 6 秒未更新 | 仪表板判定"离线"（灰色），不删除该车记录 |

---

## 7. 变更记录

| 版本 | 日期 | 内容 | 提出人 | 影响文件 |
|---|---|---|---|---|
| v1.0 | 第 3 天 | 首次冻结 topic 与字段 | A | 全部 |
|  |  |  |  |  |
