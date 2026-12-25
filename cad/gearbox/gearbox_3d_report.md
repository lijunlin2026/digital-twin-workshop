# 齿轮箱 3D 装配体生成报告（ZP-15 齿轮箱）

- **订单号**：MES-ZP15-20261225-001
- **来源**：MES 订单系统
- **客户**：南昌职业大学 数智学院
- **生成时间**：2026-12-25 20:23:16（耗时 5.4 秒）
- **生成方式**：JSON 订单 → Python 参数化 → AutoCAD COM 建模

## 1. 计算结果

| 项目 | 数值 |
|---|---|
| 模数 m | 3 mm |
| 齿数 z1 / z2 | 20 / 60 |
| 传动比 i | 3 |
| 中心距 a = m(z1+z2)/2 | 120 mm |
| 齿宽 b | 30 mm |
| 小齿轮 d / da / df | 60 / 66 / 52.5 mm |
| 大齿轮 d / da / df | 180 / 186 / 172.5 mm |
| 轴径 d1 / d2 | 20 / 30 mm |
| 轴承（小 / 大） | 6204 / 6206，共 4 件 |
| 箱体外廓（X×Y×Z） | 122 × 242 × 298 mm |
| 输入轴心 / 输出轴心 | (0, 0, 0) / (0, 0, 120) |
| 显示方式 | 上箱盖沿 Z 抬升 250 mm 分解显示 |

## 2. AutoCAD 模型统计

- 模型空间实体总数：**103**
- 3D 实体：98 个（含齿轮轮齿 80 个）
- 创建操作：长方体 88、圆柱 22、布尔运算 12
- 零件：箱体 1、箱盖 1、小齿轮 1、大齿轮 1、输入轴 1、输出轴 1、轴承 4、螺栓 4
- 关键实体体积：箱体 1,597,792 mm³、箱盖 2,192,632 mm³（大于 0 说明布尔运算成功）

## 3. 生成文件

- AutoCAD 3D 图纸：`D:\digital-twin-workshop（CAD小组作业）\cad\gearbox\gearbox_3d.dwg`
- AutoCAD 预览截图：`D:\digital-twin-workshop（CAD小组作业）\cad\gearbox\gearbox_3d_preview.png`
- BOM 明细清单：`D:\digital-twin-workshop（CAD小组作业）\cad\gearbox\gearbox_3d_bom.csv`
- JSON 回执：`D:\digital-twin-workshop（CAD小组作业）\cad\gearbox\gearbox_3d_result.json`
- 本报告：`D:\digital-twin-workshop（CAD小组作业）\cad\gearbox\gearbox_3d_report.md`

## 4. 复现方法

```powershell
.\.venv\Scripts\python.exe cad\gearbox\gearbox_3d.py cad\gearbox\gearbox_order.json
```

> 先手动打开 AutoCAD 2020；脚本通过 COM 连接当前 AutoCAD 实例并新建图纸。
