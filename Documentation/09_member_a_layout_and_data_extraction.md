# 成员 A 交付说明：布局设计与数据提取

> 范围：7000 × 6000 mm 工厂布局设计脚本、CAD 网关、GB/T 风格 A4 图纸（DXF + 可选 DWG）、布局阶段审计与渲染、XDATA 数据提取（`factory_data.json`）、空间关联审计、独立验收测试，以及面向仓库既有 `grid_map.py` / `astar.py` / `agv_sim.py` / `app.py` 的只读兼容桥。
> 单位统一为 **mm**；原点在厂房左下角，x 向右、y 向上；图纸比例 **1:50**。
> 本文件为成员 A 文档；仓库原有 `README.md`、`CAD_Models/workshop.dxf`、`Python_Scripts/tests/test_offline.py` 等文件均已保留，未覆盖。

---

## 1. 快速开始

```powershell
# 一键：生成 CAD_Models/factory_layout.dxf -> 渲染 PNG -> 布局审计 -> 提取 factory_data.json
#       -> 提取/关联审计 -> 生成 Output_Data/build/factory/ 导航兼容栅格
# （若 CAD_Models/factory_layout.dwg 已存在，会自动通过 AutoCAD COM 刷新它，保证 DWG 与最新 DXF/审计一致）
.\.venv\Scripts\python.exe Python_Scripts\layout_generator.py

# 同时通过 AutoCAD COM 另存可选 DWG（默认 CAD_Models/factory_layout.dwg）
.\.venv\Scripts\python.exe Python_Scripts\layout_generator.py --dwg

# 只做布局阶段（不调用提取器）
.\.venv\Scripts\python.exe Python_Scripts\layout_generator.py --no-extract

# 仅从 DXF 重新提取数据（可重复、字节级确定性）
.\.venv\Scripts\python.exe Python_Scripts\dxf_extractor.py

# 仅把 factory_data.json 转成 B/C/D 导航栅格（默认 Output_Data/build/factory/）
.\.venv\Scripts\python.exe Python_Scripts\factory_map_adapter.py --rebuild

# 独立验收测试（T-01..T-20，结果可写入 Output_Data/audit/verify_role_a.log）
.\.venv\Scripts\python.exe Python_Scripts\tests\verify_role_a.py

# pytest 验收入口（包装 verify_role_a + 规则接口/负向校验 + B/C/D 兼容/可复现）
.\.venv\Scripts\python.exe -m pytest Python_Scripts\tests\test_member_a_layout.py -q

# 既有离线回归测试（原有 24m×14m CAD_Models/workshop.dxf / 默认 Output_Data/build/，不受本角色产物影响）
.\.venv\Scripts\python.exe Python_Scripts\tests\test_offline.py
```

依赖：Python 3.12（`.venv`）、`ezdxf>=1.1`（当前 1.4.5）、`numpy`、`matplotlib>=3.7`（布局预览渲染）、`Pillow`；DWG 导出可选，需要已安装并运行的 AutoCAD（`pyautocad` / `comtypes`）；字体 `simfang.ttf`（仿宋）；验收可选 `pytest`、`shapely`、`scipy`（见 `requirements.txt`）。

---

## 2. 交付物清单

| 路径 | 说明 |
|---|---|
| `Python_Scripts/factory_rules.py` | 唯一规则来源：图层规范、机台档案/载荷、传感器类型与阈值、AGV/通道/净距/安全区联锁规则、评估函数、自检；成员 C 告警阈值接口 `alarm_thresholds()/sensor_threshold_fields()`；布局合法性校验 `validate_layout_legality()/validate_factory_data()` 及记录级校验 |
| `Python_Scripts/domain_model.py` | 数据类（Wall/Machine/Sensor/Obstacle/TaskPoint/LoadingPort/SafetyZone/Aisle/FactoryLayout）、几何工具、不变量校验、`to_dict()` 序列化 |
| `Python_Scripts/cad_gateway.py` | CAD 网关：DXF 读写、XDATA 读写、要素/空间查询（图层/类别/ID/XDATA/包围盒/包含点/近邻）、可选 DWG 导出、CAD 更新审计（可复现保存）；含 `info/query/nearest/export-dwg` 命令行 |
| `Python_Scripts/drawing_frame.py` | A4 图框、GB/T 风格标题栏、右侧明细栏（机台/传感器/障碍/任务表）、纸面↔模型坐标换算、文字保守宽度估算 |
| `Python_Scripts/layout_generator.py` | 7000×6000 布局唯一数据源 `build_layout_data()`、DXF 生成、渲染 `Output_Data/factory_layout_preview.png`、布局阶段 33 项审计 `audit_layout_dxf()`、流水线 CLI |
| `Python_Scripts/dxf_extractor.py` | 从 DXF 主图层实体 + XDATA 提取领域对象，XDATA↔几何↔规则交叉校验，空间关联与净距复算，生成 `factory_data.json`（原生字段 + 用户契约顶层/别名字段）与提取审计 |
| `Python_Scripts/factory_map_adapter.py` | 成员 A 数据契约 → 仓库既有 B/C/D 导航契约的只读桥：`factory_data.json`（mm）→ 临时导航 DXF → `grid_map.build_map` → `Output_Data/build/factory/{grid.npz,map_meta.json,map_preview.png}`；不改动 `grid_map.py` 等队友代码 |
| `Python_Scripts/tests/verify_role_a.py` | 独立验收测试（不信任审计结论，独立解析 DXF、复算几何/净距/文字重叠/规则边界、临时目录复跑提取、用户契约、负向校验、B/C/D 兼容） |
| `Python_Scripts/tests/test_member_a_layout.py` | pytest 验收入口（包装 `verify_role_a.py` T-01..T-20，补充告警阈值深拷贝、布局合法性负向变异、导航兼容、CLI 读取、字节级可复现） |
| `CAD_Models/factory_layout.dxf` | 工厂布局图纸：R2010/AC1024、mm、A4 图框 1:50、13 图层、342 个实体、66 个领域实体带 XDATA（APPID `FACTORY_A`） |
| `Output_Data/factory_layout_preview.png` | 由 DXF 直接渲染的 A4 横向预览图（2338×1653 px，白底） |
| `Output_Data/audit/layout_audit.json` | 布局阶段审计报告：33 项检查（DXF 规范、图框、几何、关联、渲染） |
| `Output_Data/audit/cad_update_audit.json` | CAD 网关更新审计：`generate_layout_dxf`（ok）；若执行 `--dwg` 成功则追加 `export_dwg`（exported） |
| `Output_Data/audit/extraction_audit.json` | 数据提取与空间关联审计：15 项检查、66 实体几何核对、21 条传感器关联、13 条任务明细、2 条装载口核验 |
| `Output_Data/audit/layout_stage.log` | 布局阶段文本日志（UTF-8，逐项 PASS/FAIL + 提取/导航栅格摘要；已在 `.gitignore` 中设为例外保留，全新克隆也能通过验收 T-01） |
| `Output_Data/factory_data.json` | 下游规划/GUI/验证复用的确定性数据文件（67 158 bytes；原生字段 + `meta/tasks/zones/channels/spatial_relations` 用户契约别名，字节级可复现） |
| `Output_Data/build/factory/*` | 运行期导航兼容栅格（`grid.npz` / `map_meta.json` / `map_preview.png` / 临时 `factory_nav.dxf`）；位于被 `.gitignore` 忽略的 `Output_Data/build/factory/` 下，不占用默认的 `Output_Data/build/` |

仓库原有文件（`CAD_Models/workshop.dxf`、`README.md`，以及 `Python_Scripts/` 下的 `make_sample_dxf.py`、`grid_map.py`、`astar.py`、`agv_sim.py`、`app.py`、`config.py`、`tests/test_offline.py`、`pyautocad_draw_workshop.py`、`gearbox_asm.py`、`gearbox_3d.py` 等）全部保留在 `Capstone_GroupX` 四目录模板中，未被覆盖或删除（验收 T-02 检查）。对队友文件的唯一改动为：`agv_sim.py` CLI 增加可选 `--build` 透传给已有的 `AgvSim(..., build_dir=...)` 参数（非核心逻辑，向后兼容）；`requirements.txt` 增加 `matplotlib>=3.7`。

---

## 3. 模块结构

```
Python_Scripts/factory_rules.py          常量 / 阈值 / 图层规范 / 规则评估（不依赖 DXF，可被规划、GUI、验证直接 import）
      ↓
Python_Scripts/domain_model.py           dataclass + 几何函数（矩形/圆重叠、点-矩形距离、净距）+ validate_invariants()
      ↓
Python_Scripts/cad_gateway.py        DXF 读写 / XDATA / 空间查询 / DWG 导出 / cad_update_audit
      ↓
Python_Scripts/drawing_frame.py      A4 图框 / 标题栏 / 右侧明细栏 / 纸面-模型换算
      ↓
Python_Scripts/layout_generator.py   规范布局数据 -> DXF -> PNG -> 布局审计 -> 调用提取器 -> factory_map_adapter -> Output_Data/build/factory
      ↓
Python_Scripts/dxf_extractor.py      DXF -> 领域模型 -> 空间关联 -> factory_data.json + Output_Data/audit/extraction_audit.json
      ↓
Python_Scripts/factory_map_adapter.py    factory_data.json -> 导航 DXF -> grid_map.build_map -> Output_Data/build/factory/{grid.npz,map_meta.json}
      ↓
Python_Scripts/tests/verify_role_a.py    独立验收（重新解析与复算）
```

---

## 4. 图纸规范（GB/T 风格 A4，1:50）

| 项目 | 取值 |
|---|---|
| DXF 版本 / 单位 | R2010（`AC1024`），`$INSUNITS=4`（mm），`$MEASUREMENT=1`（公制），`$LTSCALE=25.0` |
| 图幅 | A4 横式 297 × 210 mm；外边界 `[0,0,297,210]`，内图框 `[25,5,292,205]`（左装订边 25，其余 5） |
| 标题栏 | 180 × 56 mm，位于内图框右下角 `[112,5,292,61]`；含标题「数字孪生工厂布局图」、图号 `A-LAYOUT-01`、比例 `1:50`、图幅 `A4`、设计「成员A」、审核「待审」、版本 `1.0`、日期 `2026-12-27` |
| 比例/坐标 | 1:50；`paper_to_model(px,py)=((px-42)*50,(py-70)*50)`，`model_to_paper(x,y)=(42+x/50,70+y/50)`；工厂外廓映射纸面 `[42,70,182,190]` |
| 文字 | 样式 `Standard`，字体 `simfang.ttf`，对齐 `MIDDLE_CENTER`；纸面字高仅用 GB/T 14691 系列 **1.8 / 2.5 / 5.0 mm**（模型字高 90 / 125 / 250），共 207 个 TEXT |
| 右侧明细栏 | `[187,66.6,287,198]`：抬头、说明（单位/数量/线型/阈值）、机台表 7 行、传感器汇总表 7 行、障碍物表 7 行、任务点表 13 行；与布局区、标题栏均不重叠 |
| 总尺寸 | `A-DIM`：上方 `7000`、左侧 `6000`（文字 2.5 mm，建筑斜线标记） |
| 文字审计 | 独立按 ASCII 0.7 em / 非 ASCII 1.05 em 估算包围盒，207 个 TEXT 两两重叠数 = **0** |

### 4.1 图层规范（13 层）

| 图层 | ACI | RGB | 线宽 (1/100 mm) | 线型 | 用途 | 领域实体 |
|---|---|---|---|---|---|---|
| `A-WALL` | 7 | (52,58,64) | 50 | CONTINUOUS | 厂房外墙与洞口 | 6 |
| `A-EQPM` | 5 | (38,112,168) | 35 | CONTINUOUS | 机器设备 | 7 |
| `A-OBST` | 1 | (190,60,50) | 35 | CONTINUOUS | 静态障碍物 | 7（2 圆 + 5 矩形） |
| `A-SENS` | 3 | (30,150,90) | 25 | CONTINUOUS | 传感器点位（r=55） | 21 |
| `A-TASK` | 6 | (160,70,160) | 30 | CONTINUOUS | 任务点（r=90） | 13 |
| `A-LOAD` | 30 | (220,120,20) | 35 | DASHED | 装载口区域 | 2 |
| `A-SAFE` | 2 | (176,128,0) | 25 | DASHED | 机台安全区 | 7 |
| `A-AISLE` | 4 | (0,140,160) | 25 | CENTER | 主通道与接驳通道 | 3 |
| `A-TEXT` | 7 | (35,35,35) | 18 | CONTINUOUS | 设备/传感器/任务标签、明细栏文字 | — |
| `A-DIM` | 8 | (90,90,90) | 18 | CONTINUOUS | 总尺寸标注 | — |
| `A-FRAME` | 7 | (0,0,0) | 50 | CONTINUOUS | 图纸边界与内图框 | — |
| `A-TITLE` | 7 | (15,15,15) | 25 | CONTINUOUS | 标题栏线框与文字 | — |
| `A-TABLE` | 7 | (15,15,15) | 25 | CONTINUOUS | 右侧明细栏表格线 | — |

所有图层均按 `LAYER_SPECS` 设置 ACI、真彩色 RGB、线宽、线型与说明；实体只使用上述 13 个图层，且均 `BYLAYER` 线型。

### 4.2 XDATA 约定（APPID = `FACTORY_A`）

每个 1000 标签为 `key=value` 字符串，领域类别记录在 `entity` 键；66 个领域实体**全部**带 XDATA，其他图层实体（图框/标题/表格/标签/尺寸线）不带。`Python_Scripts/dxf_extractor.py` 仅依赖这些 XDATA 即可重新提取出与 `factory_data.json` 一致的数据。

| `entity` | 图层 | 实体类型 | XDATA 键（除 `entity` 外） |
|---|---|---|---|
| `MACHINE` | `A-EQPM` | LWPOLYLINE（闭合 4 点） | `id,name,machine_type,load_limit_kg,x0,y0,x1,y1` |
| `SENSOR` | `A-SENS` | CIRCLE | `id,machine_id,sensor_type,placement,warn,alarm,normal_min,cx,cy,r` |
| `OBSTACLE` | `A-OBST` | CIRCLE / LWPOLYLINE | `id,name,obstacle_type,shape` + 圆 `cx,cy,r` 或矩形 `x0,y0,x1,y1` |
| `TASK` | `A-TASK` | CIRCLE | `id,task_type,target_id`（自由任务省略）,`name,cx,cy,r` |
| `LOADING_PORT` | `A-LOAD` | LWPOLYLINE | `id,name,port_type,task_point_id,x0,y0,x1,y1` |
| `SAFETY_ZONE` | `A-SAFE` | LWPOLYLINE | `id,machine_id,zone_type,x0,y0,x1,y1` |
| `AISLE` | `A-AISLE` | LWPOLYLINE | `id,name,aisle_type,x0,y0,x1,y1` |
| `WALL` | `A-WALL` | LWPOLYLINE | `id,x0,y0,x1,y1` |

---

## 5. 布局设计（模型空间 mm）

- **厂房**：外廓 7000 × 6000，墙厚 150，内净空 `[150,150,6850,5850]`；6 段墙：底 `[0,0,7000,150]`、顶 `[0,5850,7000,6000]`、左 `[0,150,150,2500]` + `[0,3500,150,5850]`、右 `[6850,150,7000,2500]` + `[6850,3500,7000,5850]`；左右装载口洞口均为 y = 2500..3500。
- **通道**（沿 x 通行，通行净宽取 y 向尺寸）：
  - `AISLE_MAIN` 主通道 `[1050,2150,5950,3650]`，净宽 1500；
  - `AISLE_WEST` `[150,2500,1050,3500]`（= `LOAD_IN`），净宽 1000；
  - `AISLE_EAST` `[5950,2500,6850,3500]`（= `LOAD_OUT`），净宽 1000；
  - 主通道与东/西接驳通道边对边连通，均满足最小通道净宽 1000 mm。
- **机台**（7 台，均 1000 × 700，位于内净空内且两两不重叠）：

| 机台 | 类型 | 矩形 `[x0,y0,x1,y1]` | 额定载荷 | 传感器 | 服务任务 | 安全区 |
|---|---|---|---|---|---|---|
| `CNC_01` | cnc | `[650,4450,1650,5150]` | 500 kg | S01–S03 | TP_01 | `SZ_CNC_01` |
| `CNC_02` | cnc | `[2150,4450,3150,5150]` | 500 kg | S04–S06 | TP_02 | `SZ_CNC_02` |
| `CNC_03` | cnc | `[3650,4450,4650,5150]` | 500 kg | S07–S09 | TP_03 | `SZ_CNC_03` |
| `CNC_04` | cnc | `[5150,4450,6150,5150]` | 500 kg | S10–S12 | TP_04 | `SZ_CNC_04` |
| `WELD_01` | welding | `[800,650,1800,1450]` | 300 kg | S13–S15 | TP_05 | `SZ_WELD_01` |
| `ASM_01` | assembly | `[2900,650,3900,1450]` | 400 kg | S16–S18 | TP_06 | `SZ_ASM_01` |
| `PACK_01` | packaging | `[5000,650,6000,1450]` | 250 kg | S19–S21 | TP_07 | `SZ_PACK_01` |

- **传感器**（21 个，半径 55；安装中心距机台边界 100，传感器边界距机台 = 100 − 55 = **45**；每台 3 个：左/右贴角点 + 上排顶部/下排底部；21/21 最近机台与 XDATA `machine_id` 一致）：

| 机台 | 传感器（编号 / 类型 / 安装方位 / 中心坐标） |
|---|---|
| `CNC_01` | S01 vibration/left (550,4800)；S02 temperature/top (1150,5250)；S03 current/right (1750,4800) |
| `CNC_02` | S04 vibration/left (2050,4800)；S05 temperature/top (2650,5250)；S06 current/right (3250,4800) |
| `CNC_03` | S07 vibration/left (3550,4800)；S08 temperature/top (4150,5250)；S09 current/right (4750,4800) |
| `CNC_04` | S10 vibration/left (5050,4800)；S11 temperature/top (5650,5250)；S12 current/right (6250,4800) |
| `WELD_01` | S13 smoke/left (700,1050)；S14 temperature/bottom (1300,550)；S15 current/right (1900,1050) |
| `ASM_01` | S16 pressure/left (2800,1050)；S17 vibration/bottom (3400,550)；S18 current/right (4000,1050) |
| `PACK_01` | S19 pressure/left (4900,1050)；S20 vibration/bottom (5500,550)；S21 current/right (6100,1050) |

- **障碍物**（7 个，位于内净空内、两两不重叠，且不压机台/安全区/装载口/任务点；`OBST_01`、`OBST_02` 两根立柱完整位于 `AISLE_MAIN` 内，供路径规划绕障）：

| 障碍物 | 名称 | 类型 | 形状/几何 |
|---|---|---|---|
| `OBST_01` | Pillar P1 | pillar | 圆 圆心 (1950,3470)，r=150（主通道内） |
| `OBST_02` | Pillar P2 | pillar | 圆 圆心 (4850,2380)，r=150（主通道内） |
| `OBST_03` | Pallet 01 | pallet | 矩形 `[1150,5520,1750,5780]` |
| `OBST_04` | Pallet 02 | pallet | 矩形 `[4400,220,5000,500]` |
| `OBST_05` | Cabinet 01 | cabinet | 矩形 `[6480,1600,6800,2100]` |
| `OBST_06` | Waste Station 01 | waste | 矩形 `[200,1600,520,2100]` |
| `OBST_07` | Forklift Parking 01 | forklift | 矩形 `[3300,5400,3800,5800]` |

- **任务点**（13 个，半径 90；全部完整位于至少一条通道内，不压机台/安全区/障碍/传感器/彼此；中心到安全区边界净距 ≥ 200、到障碍物边界净距 ≥ 400）：

| 任务点 | 类型 `kind` | 目标 `target_id` | 中心坐标 | 所属通道 | 说明 |
|---|---|---|---|---|---|
| `TP_01` | machine_service | `CNC_01` | (1150,3500) | AISLE_MAIN | 最近机台 = CNC_01 |
| `TP_02` | machine_service | `CNC_02` | (2650,3500) | AISLE_MAIN | 最近机台 = CNC_02 |
| `TP_03` | machine_service | `CNC_03` | (4150,3500) | AISLE_MAIN | 最近机台 = CNC_03 |
| `TP_04` | machine_service | `CNC_04` | (5650,3500) | AISLE_MAIN | 最近机台 = CNC_04 |
| `TP_05` | machine_service | `WELD_01` | (1300,2360) | AISLE_MAIN | 最近机台 = WELD_01 |
| `TP_06` | machine_service | `ASM_01` | (3400,2360) | AISLE_MAIN | 最近机台 = ASM_01 |
| `TP_07` | machine_service | `PACK_01` | (5500,2360) | AISLE_MAIN | 最近机台 = PACK_01 |
| `TP_08` | loading_in | `LOAD_IN` | (600,3000) | AISLE_WEST | 位于 LOAD_IN 中心 |
| `TP_09` | loading_out | `LOAD_OUT` | (6400,3000) | AISLE_EAST | 位于 LOAD_OUT 中心 |
| `TP_10` | charging | — | (1300,3000) | AISLE_MAIN | 自由任务点（充电位） |
| `TP_11` | parking | — | (5700,3000) | AISLE_MAIN | 自由任务点 |
| `TP_12` | buffer | — | (4400,3000) | AISLE_MAIN | 自由任务点 |
| `TP_13` | inspection | — | (3000,3000) | AISLE_MAIN | 自由任务点 |

- **装载口**（2 个，与西/东接驳通道及墙体洞口重合，互不重叠且不压机台/安全区/障碍）：
  - `LOAD_IN`：inbound，`[150,2500,1050,3500]`，中心 (600,3000)，关联 `TP_08`；
  - `LOAD_OUT`：outbound，`[5950,2500,6850,3500]`，中心 (6400,3000)，关联 `TP_09`。
- **安全区**（7 个，`zone_type = machine_guard`，`SZ_<machine_id>`，贴合对应机台正面边（底排机台上边 / 上排机台底边），无正面积重叠，且不压通道/装载口/障碍/任务点）：
  - `SZ_CNC_01..04`：`[550,3750,1750,4450]`、`[2050,3750,3250,4450]`、`[3550,3750,4750,4450]`、`[5050,3750,6250,4450]`；
  - `SZ_WELD_01` `[700,1450,1900,2050]`、`SZ_ASM_01` `[2800,1450,4000,2050]`、`SZ_PACK_01` `[4900,1450,6100,2050]`。

**关键净距（提取器复算，写入 `factory_data.json` 与 `Output_Data/audit/extraction_audit.json`）**：
- 任务点中心 → 最近安全区边界：最小 **250.0 mm**（`TP_01` vs `SZ_CNC_01`，阈值 200）；
- 任务点中心 → 最近障碍物边界：最小 **500.308 mm**（`TP_07` vs `OBST_02`，阈值 400）；
- 传感器边界 → 最近机台边界：**45.0 mm**（21/21）。

---

## 6. 工厂规则（`factory_rules.py`）

### 6.1 传感器阈值（`SENSOR_TYPES`）

| 类型 | 代码 | 单位 | `normal_min` | `warn_threshold` | `alarm_threshold` |
|---|---|---|---|---|---|
| temperature | T | degC | 5.0 | 65.0 | 80.0 |
| vibration | V | mm/s | 0.0 | 4.5 | 7.1 |
| current | I | A | 0.0 | 18.0 | 24.0 |
| smoke | S | %obs/m | 0.0 | 0.2 | 0.5 |
| pressure | P | MPa | 0.0 | 0.75 | 0.90 |

`evaluate_sensor_value(type, value)` 返回 `status ∈ {alarm, warning, normal, low, invalid}`：`value >= alarm` → alarm；`value >= warn` → warning；`value < normal_min` → low；非数值/NaN/Inf → invalid。

### 6.2 机台载荷与 AGV

- 机台额定载荷：CNC_01..04 **500 kg**，WELD_01 **300 kg**，ASM_01 **400 kg**，PACK_01 **250 kg**；`evaluate_machine_load(id, kg)`：`load <= limit` 为 ok，超过为 `overload`，负数/NaN 为 `invalid_load`，未知机台抛 `KeyError`。
- AGV 最大载荷 **250 kg**（= 最小机台载荷 PACK_01 250 kg；模块自检强制“AGV 额定载荷不得大于最小机台额定载荷”）；重载速度 0.6 m/s、空载 0.8 m/s、外形 800 × 600 mm；`evaluate_agv_payload(kg)` 同样返回 `ok/reason/limit/utilization`。
- 通道最小净宽 1000 mm；任务点安全区净距 ≥ 200 mm；任务点障碍物净距 ≥ 400 mm。

### 6.3 安全区进入规则

`can_enter_safety_zone(machine_state, maintenance_interlock=False)`：
- 机台状态为 `RUN / AUTO / FAULT / UNKNOWN`（大小写与空白不敏感，空/None 视为 UNKNOWN）时禁止进入；
- 若 `maintenance_interlock=True`（维护联锁已激活）则允许进入；
- 其他状态（如 `IDLE / OFF / READY / MANUAL`）允许进入。

### 6.4 公开函数

`rules_payload()`、`sensor_type_spec(type)`、`evaluate_sensor_value()`、`evaluate_machine_load()`、`evaluate_agv_payload()`、`can_enter_safety_zone()`；导入时执行 `_self_check()`（13 层、66 领域实体、7 机台、21 传感器、载荷/阈值一致）。

成员 C / 校验接口：`alarm_thresholds()`（返回 `SENSOR_TYPES` 深拷贝）、`sensor_threshold_fields(type)`、`task_priority(kind)`、`is_heat_zone_machine(type)`、`validate_machine_record()`、`validate_sensor_record()`、`validate_obstacle_record()`、`validate_task_record()`、`validate_zone_record()`、`validate_channel_record()`、`validate_layout_legality()`（支持 `FactoryLayout` / `layout_generator.build_layout_data()` / `factory_data.json`）、`validate_factory_data()`（另校验用户契约字段、别名一致性与 21/21 关联）。

---

## 7. `factory_data.json` 数据契约

顶层键（固定顺序，原生字段与用户契约别名同时保留，ID 排序，UTF-8 无 BOM，`indent=2`）：

`schema_version`、`role`、`meta`、`factory`、`source`、`counts`、`walls`、`machines`、`sensors`、`obstacles`、`task_points`、`tasks`、`loading_ports`、`safety_zones`、`zones`、`aisles`、`channels`、`spatial_associations`、`spatial_relations`、`rules`。

> 对下游同时保留两套键：原生键（`task_points/safety_zones/aisles/spatial_associations/...`）不破坏既有接口；用户要求的数据契约键（`meta/tasks/zones/channels/spatial_relations` 及各对象别名字段）直接可读，`tasks/zones/channels` 与原生列表逐项相等。

| 段 | 关键字段 |
|---|---|
| `meta` | 用户契约：`units="mm"`、`canvas={"width":7000,"height":6000}`、`source_dxf`（同 `source.dxf`，仓库相对路径 `CAD_Models/factory_layout.dxf`）、`generated_at="2026-12-27T00:00:00Z"`（固定为图纸日期零点）、`version="1.0"` |
| `factory` | `name/name_zh`、`width_mm=7000`、`height_mm=6000`、`wall_thickness_mm=150`、`origin_mm=[0,0]`、`coordinate_system`、`interior_bounds_mm=[150,150,6850,5850]`、`loading_openings`（西/东洞口 + 对应 port）、`drawing`（A4/比例 1:50/图框/标题栏/明细栏/字高系列/APPID 等） |
| `source` | `dxf`（相对路径 `CAD_Models/factory_layout.dxf`）、`dxf_sha256`、`xdata_appid="FACTORY_A"`、`extractor="dxf_extractor.py"`、`units="mm"`、`extraction_audit="Output_Data/audit/extraction_audit.json"` |
| `walls[]` | `id`、`rect_mm`、`x/y/width_mm/height_mm/center_mm` |
| `machines[]` | `id,name,type,rect_mm,x,y,width_mm,height_mm,center_mm,load_limit_kg,sensor_ids(3),task_ids(1),safety_zone_ids(1)`；契约别名 `width`(x 向)、`length`(y 向)、`rotation`、`bbox`、`xdata`（XDATA 键值字典） |
| `sensors[]` | `id,machine_id,type,code,unit,normal_min,warn_threshold,alarm_threshold,placement,position_mm,x,y,radius_mm` + 契约字段 `range=300.0`（传感器-机台关联半径）+ 空间关联 `nearest_machine_id,nearest_machine_center_distance_mm(100),boundary_distance_mm(45),association_ok` |
| `obstacles[]` | `id,name,type,shape,bbox_mm,center_mm` + 圆 `radius_mm` 或矩形 `rect_mm,width_mm,height_mm`；+ `aisle_ids,in_main_aisle`；契约别名 `x,y,width,height,bbox,polygon`（矩形四角 / 圆为 `null`）、`safety_margin=100.0` |
| `task_points[]` / `tasks[]` | `id,name,kind,target_id(可空),position_mm,x,y,radius_mm` + `aisle_ids,in_aisle,nearest_machine_id,nearest_machine_distance_mm,nearest_safety_zone_id,min_safety_zone_clearance_mm,safety_zone_clearance_ok,nearest_obstacle_id,min_obstacle_clearance_mm,obstacle_clearance_ok,target_association_ok,target_detail`；契约别名 `type`(=kind)、`priority`(1 最高)；`tasks` 与 `task_points` 完全相同 |
| `loading_ports[]` | `id,name,type,rect_mm,x,y,width_mm,height_mm,center_mm,task_point_id` + `coincident_aisle_ids,opening_y_range_mm,task_marker_inside,aligned_wall_opening` |
| `safety_zones[]` / `zones[]` | `id,machine_id,type="machine_guard",rect_mm,center_mm,width_mm,height_mm`；`zones` 与 `safety_zones` 完全相同（7 个） |
| `aisles[]` / `channels[]` | `id,name,type,rect_mm,center_mm,width_mm,height_mm` + `passage_width_mm,min_passage_width_mm=1000,meets_min_width,obstacle_ids,coincident_port_ids`；`channels` 与 `aisles` 完全相同（3 条） |
| `spatial_associations` | `method`、`sensor_to_machine{S01:CNC_01,…}`、`machine_to_sensors{CNC_01:[S01,S02,S03],…}`、`machine_to_tasks{…}`、`loading_port_to_task{LOAD_IN:TP_08,LOAD_OUT:TP_09}`、`task_to_target`、`sensor_verified=21,sensor_total=21,all_verified=true`、`task_verified=13,task_total=13,all_tasks_verified=true`、`loading_ports_verified=2,loading_ports_total=2` |
| `spatial_relations` | 用户契约：`sensor_machine`（21 条 `{sensor_id,machine_id,xdata_machine_id,boundary_distance_mm,valid}`）、`sensor_to_machine`、`machine_to_sensors`、`valid_count=21`、`total_count=21`、`all_valid=true`、`method` |
| `rules` | `thresholds`（同 `SENSOR_TYPES`）、`machine_load_limits_kg`、`agv`、`safety`（最小通道宽/净距/禁入状态/联锁/报警停机等） |

示例（`sensors[0]`，S01）：

```json
{
  "id": "S01", "machine_id": "CNC_01", "type": "vibration", "code": "V", "unit": "mm/s",
  "normal_min": 0.0, "warn_threshold": 4.5, "alarm_threshold": 7.1,
  "placement": "left", "position_mm": [550.0, 4800.0], "x": 550.0, "y": 4800.0, "radius_mm": 55.0,
  "range": 300.0, "nearest_machine_id": "CNC_01", "nearest_machine_center_distance_mm": 100.0,
  "boundary_distance_mm": 45.0, "association_ok": true
}
```

**可重复性**：`meta.generated_at` 固定为图纸日期零点（`2026-12-27T00:00:00Z`），不使用运行时钟；DXF 保存时固定 ezdxf 元数据（`write_fixed_meta_data_for_testing`）并排序 CLASSES，因此重复运行 `Python_Scripts/layout_generator.py` 得到的 `CAD_Models/factory_layout.dxf`、`Output_Data/factory_layout_preview.png`、`factory_data.json` 逐字节一致（验收 T-15 与 pytest `test_repeated_layout_generation_is_byte_identical` 均校验）。注意 `source.dxf_sha256` 绑定当前 DXF——重新生成 DXF 后必须重新运行提取（`layout_generator.py` 默认自动执行；若用 `--no-extract` 请随后单独运行 `Python_Scripts/dxf_extractor.py`）。

---

## 8. B/C/D 现有模块兼容（`factory_map_adapter.py`）

仓库既有 `grid_map.py` / `astar.py` / `agv_sim.py` / `app.py` 使用 **m + `(free, meta)` + `build/*.npz`** 契约，且 `grid_map.read_dxf` 仅识别 `EQUIP_*` / `MACHINE` / `OBSTACLE` / `CHARGER` 等图层关键字；成员 A 的 `CAD_Models/factory_layout.dxf` 使用 13 层建筑图层（mm）。为不改动队友核心代码，新增只读桥 `factory_map_adapter.py`：

1. 读取 `factory_data.json`（不修改该文件）；
2. 在 `Output_Data/build/factory/factory_nav.dxf` 写出仅含导航要素的临时 DXF（mm）：墙体与装载口封边 → `EQUIP_BOUNDARY`，机台 → `MACHINE`，障碍 → `OBSTACLE`，充电任务点 `TP_10` → `CHARGER`；
3. 调用既有 `grid_map.build_map(..., unit_scale=0.001, inflate_m=config.ROBOT_RADIUS_M, res=config.MAP_RESOLUTION_M)` 生成 `Output_Data/build/factory/{grid.npz,map_meta.json,map_preview.png}`，并在 `map_meta.json` 中追加 `factory_data`、`factory_data_sha256`、`factory_counts`、`task_points`（13 个任务点的米制坐标）等可追溯字段；
4. 不触碰默认 `Output_Data/build/` 与 `CAD_Models/workshop.dxf`，`Python_Scripts/tests/test_offline.py` 16/16 继续通过。

当前转换结果（`Output_Data/build/factory/`，32-bit 栅格 `36×41`，分辨率 0.2 m/格）：

- 可通行占比 13.9%（机台/障碍/墙 + 0.35 m 膨胀）；
- `meta["pois"]["charger"] == [[1.3, 3.0]]`（对应 `TP_10` 充电任务点）；
- `meta["task_points"]` 含 13 个任务点（`TP_10=[1.3,3.0]`、`TP_09=[6.4,3.0]` 等）；
- `astar.plan_world(free, meta, (1.3,3.0), goal)` 对 `TP_09`/`TP_01`/`TP_05`/`TP_08` 均可规划出合法路径（不穿墙/不穿机台）。

下游直接用法（无需修改任何 B/C/D 源文件）：

```powershell
# 1) 生成地图（layout_generator.py 默认已自动生成；也可单独运行）
.\.venv\Scripts\python.exe Python_Scriptsactory_map_adapter.py --rebuild

# 2) A* 用成员 A 工厂布局地图/任务点米制坐标
.\.venv\Scripts\python.exe Python_Scriptsstar.py --build Output_Data/build/factory --start 1.3 3.0 --goal 6.4 3.0

# 3) 仪表盘使用成员 A 工厂布局地图
.\.venv\Scripts\python.exe Python_Scriptspp.py --build Output_Data/build/factory

# 4) AGV 仿真（成员 A 为 agv_sim.py CLI 补充可选 --build，透传已有 build_dir 参数）
.\.venv\Scripts\python.exe Python_Scriptsgv_sim.py --build Output_Data/build/factory --x 1.3 --y 3.0
```

```python
import grid_map, astar, agv_sim, factory_map_adapter as fma

free, meta = fma.load_factory_map()            # 默认读 Output_Data/factory_data.json，重建/复用 Output_Data/build/factory
path, info = astar.plan_world(free, meta, meta["task_points"]["TP_10"], meta["task_points"]["TP_09"])
sim = agv_sim.AgvSim("agv01", 1.3, 3.0, build_dir="Output_Data/build/factory")
```

说明：
- `factory_data.json` 本身是 mm 制、带用户契约别名，B/C/D 既有代码不直接解析它；统一通过 `factory_map_adapter.load_factory_map()` / `ensure_factory_grid()` 转成既有 `(free, meta)` 契约即可直接喂给 `astar.plan_world`、`AgvSim(..., build_dir=...)`、`app.Dashboard(build_dir=...)` / `grid_map.load_map`。
- `Output_Data/build/factory/` 在 `layout_generator.py` 每次成功提取后自动重建，并以 `factory_data_sha256` 绑定数据版本；`ensure_factory_grid()` 在数据未变时复用缓存。
- 对成员 C 监控侧的告警阈值/热区接口：`factory_rules.alarm_thresholds()`、`sensor_threshold_fields()`、`can_enter_safety_zone()`、`evaluate_sensor_value()` 可直接导入。

---

## 9. 审计与验证结果（当前产物）

| 审计 / 日志 | 结果 | 说明 |
|---|---|---|
| `Output_Data/audit/layout_audit.json` | **33 passed / 0 failed / errors=0** | `DXF-01..10` 规范与 XDATA；`FRM-01..07` 图框/标题栏/明细栏/文字重叠/尺寸；`GEO-01..14` 几何、非重叠、净距、传感器 21/21 关联、机台覆盖；`REN-01..02` 预览图 |
| `Output_Data/audit/extraction_audit.json` | **15 passed / 0 failed / errors=0** | `X-01..15`：读取/结构、XDATA 完整、XDATA↔几何↔规则 66/66、模型不变量、规则一致、传感器 21/21、机台覆盖 7/7、装载口 2/2、任务 13/13、安全区 7/7、通道 3/3、障碍 7/7、墙体/洞口、确定性、写回校验 |
| `Output_Data/audit/cad_update_audit.json` | 1 条更新，`errors=0` | `seq=1 generate_layout_dxf ok`（`CAD_Models/factory_layout.dxf`，126 574 bytes）；未执行 DWG 导出时 `dwg_exported=false`，`--dwg` 成功时追加 `export_dwg exported` |
| `Output_Data/audit/layout_stage.log` | 33 项 PASS + `EXTRACTION: PASS` + `NAV GRID: PASS` | UTF-8 文本日志（`.gitignore` 已设例外保留） |
| `Python_Scripts/tests/verify_role_a.py` | **20 passed / 0 failed (T-01..T-20)** | 独立验收：规则边界 24 组阈值、载荷/AGV/联锁、重复提取逐字节一致、旧文件保留、用户契约 T-18、告警阈值接口与 9 类负向校验 T-19、B/C/D 导航兼容 T-20 |
| `Python_Scripts/tests/test_member_a_layout.py` | **6 passed** | pytest 验收入口（T-01..T-20 + 阈值深拷贝 + 负向变异 + 导航/CLI 兼容 + 字节级可复现） |
| `Python_Scripts/tests/test_offline.py` | **16 passed / 0 failed** | 仓库原有离线回归（默认 `CAD_Models/workshop.dxf` / `Output_Data/build/` 未被改动） |
| `factory_rules.validate_factory_data(factory_data.json)` | **ok=True，27/27 项通过** | 数据契约、别名、关联与布局合法性 |

布局审计关键指标：DXF 实体 342 个、领域 XDATA 实体 66 个、TEXT 207 个（字高 1.8/2.5/5.0 mm，重叠 0）、标题栏 `[112,5,292,61]`、明细栏并集 `[187,66.6,287,198]`、厂房纸面 `[42,70,182,190]`、最小任务安全区净距 250.0 mm、最小任务障碍净距 500.308 mm、传感器关联 21/21（边界距 45.0 mm）、预览图 2338×1653 px。

### 当前产物指纹（sha256）

| 文件 | 字节数 | sha256 |
|---|---|---|
| `CAD_Models/factory_layout.dxf` | 126 574 | `c0d5fc9e92ff046d07be1fb8f5b037a7a1e00be7c858a4bfdf01378f9b90bfc3` |
| `Output_Data/factory_layout_preview.png` | 392 697 | `d68ab652cf211efa638d823517cddb82e557ce74b9a841228310f2a88b8aacfb` |
| `Output_Data/factory_data.json` | 67 158 | `9965bf2ed8b84877b75de5ccc4dea43c220e61953f97d0cba3fde4119eedc861` |

> 说明：由于固定了 ezdxf 元数据并排序 CLASSES，重复运行 `Python_Scripts/layout_generator.py` 生成的上述三个文件 sha256 保持不变；`Output_Data/audit/*.json` 审计文件含运行时间戳 `generated_at`（允许变化），三者的绑定以同一次流水线写出的 `Output_Data/audit/layout_audit.json`、`Output_Data/audit/extraction_audit.json`、`Output_Data/audit/cad_update_audit.json` 与 `factory_data.json.source.dxf_sha256` 为准。验收 T-13 会核对当前文件 sha 与审计记录一致；若重新生成后未重跑提取，T-13 会明确报出不一致。

---

## 10. CAD 网关用法

```powershell
# 文档与 XDATA 摘要
.\.venv\Scripts\python.exe Python_Scripts\cad_gateway.py info CAD_Models/factory_layout.dxf

# 组合查询：CNC_02 的 3 个传感器
.\.venv\Scripts\python.exe Python_Scripts\cad_gateway.py query CAD_Models/factory_layout.dxf --layer A-SENS --xdata machine_id=CNC_02

# 包围盒 / 包含点 / 近邻半径查询
.\.venv\Scripts\python.exe Python_Scripts\cad_gateway.py query CAD_Models/factory_layout.dxf --bbox 150,2500,1050,3500 --entity TASK
.\.venv\Scripts\python.exe Python_Scripts\cad_gateway.py query CAD_Models/factory_layout.dxf --contains 600,3000 --entity TASK
.\.venv\Scripts\python.exe Python_Scripts\cad_gateway.py query CAD_Models/factory_layout.dxf --near 1150,3300,600 --layer A-EQPM

# 最近要素（按点到形状距离，内部为 0）
.\.venv\Scripts\python.exe Python_Scripts\cad_gateway.py nearest CAD_Models/factory_layout.dxf --point 1200,3300 --layer A-EQPM

# 可选 DWG 导出（AutoCAD COM；不可用时返回 skipped，不抛异常）
.\.venv\Scripts\python.exe Python_Scripts\cad_gateway.py export-dwg CAD_Models/factory_layout.dxf CAD_Models/factory_layout.dwg
```

Python API 示例：

```python
import sys
sys.path.insert(0, "Python_Scripts")
from cad_gateway import CadGateway
from factory_rules import evaluate_sensor_value, rules_payload

gw = CadGateway()                                   # 默认 APPID=FACTORY_A, 审计 Output_Data/audit/cad_update_audit.json
sensors = gw.query("CAD_Models/factory_layout.dxf", layer="A-SENS", xdata={"machine_id": "CNC_02"})
nearest = gw.nearest("CAD_Models/factory_layout.dxf", (1200, 3300), layer="A-EQPM")
print([s["id"] for s in sensors], nearest["id"], nearest["distance_mm"])
print(evaluate_sensor_value("temperature", 66.0)["status"])   # "warning"
```

`CadGateway` 主要方法：`open_dxf`、`features`、`query`、`nearest`、`document_info`、`save_dxf`（自动写更新审计，`reset_audit=True` 用于布局生成时重置审计）、`export_dwg`（可选）、`append_audit`。

---

## 11. 设计决策与注意事项

1. **AGV 额定载荷取 250 kg**：`factory_rules.py` 导入自检要求“AGV 额定载荷不得大于最小机台额定载荷”，布局中最小机台 `PACK_01` 为 250 kg，因此取 250 kg，保证任意机台服务任务都不超 AGV 额定载荷。
2. **通道净宽定义**：三条通道均沿 x 向通行，通行净宽取 y 向尺寸——主通道 1500 mm（满足 ≥1000），东/西接驳通道 1000 mm（与 1000 mm 宽墙洞一致）；西/东接驳通道矩形与 `LOAD_IN`/`LOAD_OUT` 完全重合。
3. **传感器标签位置**：上排左/右传感器标签放在传感器靠机台一侧，避免相邻机台（如 S03 与 S04）标签重叠；独立文字重叠复算为 0。
4. **安全区贴合**：上排 CNC 安全区贴机台底边（y=3750..4450），底排机台安全区贴机台上边（y=1450..2050），与主通道（y=2150..3650）无缝但不重叠。
5. **可选 DWG**：`Python_Scripts/layout_generator.py --dwg` 在布局/提取完成后调用 AutoCAD COM（`Documents.Open(dxf)` + `SaveAs(dwg)` + 仅关闭本次新开文档），不关闭用户已打开的其他图纸；AutoCAD 不可用 → `skipped`，导出异常 → `failed`（均记入 `Output_Data/audit/cad_update_audit.json`，不影响 DXF/数据/审计主产物；测试在 DWG 存在时要求审计为 `exported` 且 sha 与当前 DXF 一致）。不带 `--dwg` 运行时，若默认 `CAD_Models/factory_layout.dwg` 已存在会自动尝试刷新以匹配最新 DXF；若刷新失败则移除旧 DWG 并保持审计一致。
6. **确定性**：`factory_data.json` 的 `meta.generated_at` 固定为图纸日期零点（`2026-12-27T00:00:00Z`）；DXF 保存时固定 ezdxf 元数据并排序 CLASSES；预览 PNG 由固定 DPI 的 Agg 后端生成，两次独立运行三者逐字节一致；`Output_Data/audit/*.json` 审计文件允许 `generated_at` 时间戳变化。
7. **与仓库原有内容隔离**：`README.md`、`CAD_Models/workshop.dxf`、`Python_Scripts/tests/test_offline.py` 等原有文件未被覆盖或修改；成员 A 产物输出到 `CAD_Models/factory_layout.*`、`Output_Data/audit/*.json`、`Output_Data/factory_data.json` 与 `.gitignore` 忽略的 `Output_Data/build/factory/`，不占用默认 `Output_Data/build/`。默认 `Output_Data/build/` 仍由原有 `CAD_Models/workshop.dxf` 构建（`Python_Scripts/tests/test_offline.py` 可重跑 16/16）。
8. **对队友文件的最小增量改动**：`agv_sim.py` 仅在 `main()` 增加可选 `--build` 参数（透传已存在的 `build_dir` 形参，默认行为不变）；`requirements.txt` 增加 `matplotlib>=3.7`（布局预览渲染依赖）。B/C/D 的核心算法与 `grid_map.py` / `astar.py` / `app.py` / `config.py` 均未改动。
9. **测试不污染仓库审计**：`Python_Scripts/tests/test_member_a_layout.py` 中可复现用例通过 `layout_generator.run_pipeline(..., cad_audit=tmp)` 将 CAD 审计写入临时目录；`Output_Data/audit/cad_update_audit.json` 始终对应仓库内 `CAD_Models/factory_layout.dxf`。
