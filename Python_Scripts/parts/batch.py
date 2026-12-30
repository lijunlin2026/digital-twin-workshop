# -*- coding: utf-8 -*-
"""批量生成入口：读取 orders.csv，按 name 列调用零件函数并保存 DWG。"""
import csv
import inspect
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # Python_Scripts 目录（parts 的上一级）
ROOT = BASE_DIR.parent                             # 仓库根目录
if __package__ in (None, ""):  # 直接运行 parts/batch.py 时
    sys.path.insert(0, str(BASE_DIR))  # 把项目根目录加入模块搜索路径

from parts import PARTS  # 零件注册表：零件名 -> 画图函数
from parts._cad import close_drawing, new_drawing, save_dwg  # 新建、保存、关闭图纸

ORDERS_FILE = ROOT / "Output_Data" / "orders.csv"  # 默认订单表路径
OUTPUT_DIR = ROOT / "CAD_Models" / "batch_output"  # 默认输出目录（批量生成的 DWG）


def _parse_value(raw, annotation, column, row_no):
    """把 CSV 里的文字转换成数字，类型看函数参数注解。"""
    text = (raw or "").strip()
    if text == "":
        raise ValueError(f"第 {row_no} 行缺少列 {column}")
    try:
        if annotation is int:
            return int(float(text))
        if annotation is float:
            return float(text)
        return text
    except ValueError as exc:
        raise ValueError(f"第 {row_no} 行 {column}={text!r} 不是数字") from exc


def _safe_name(text):
    """清理文件名里的非法字符，防止保存 DWG 失败。"""
    for ch in '<>:"/\\|?*':
        text = text.replace(ch, "_")
    return text.strip() or "drawing"


def generate(orders_file=None, output_dir=None, echo=print):
    """逐个订单生成 DWG，返回 (成功数, 总行数)。"""
    orders_path = Path(orders_file or ORDERS_FILE).resolve()
    out_dir = Path(output_dir or OUTPUT_DIR).resolve()
    if not orders_path.exists():
        raise FileNotFoundError(f"找不到订单表：{orders_path}")
    out_dir.mkdir(parents=True, exist_ok=True)

    with open(orders_path, "r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError("orders.csv 里没有订单")

    total = len(rows)
    ok = 0
    for idx, row in enumerate(rows, 1):
        row_no = idx + 1  # 表头占第 1 行，数据从第 2 行开始
        part = (row.get("name") or "").strip()
        if not part:
            echo(f"[跳过] 第 {row_no} 行 name 为空")
            continue
        if part not in PARTS:
            names = "、".join(sorted(PARTS))
            echo(f"[失败] 第 {row_no} 行未知零件 {part}，可选：{names}")
            continue

        fn = PARTS[part]
        try:
            kwargs = {}
            for pname, param in inspect.signature(fn).parameters.items():
                raw = row.get(pname)
                if raw is None or str(raw).strip() == "":
                    if param.default is not inspect.Parameter.empty:
                        continue
                    raise ValueError(f"第 {row_no} 行缺少列 {pname}")
                kwargs[pname] = _parse_value(raw, param.annotation, pname, row_no)

            out_id = (row.get("id") or "").strip() or f"{part}_{idx:02d}"
            out_file = out_dir / f"{_safe_name(out_id)}.dwg"
            new_drawing()  # 每个订单新建一张图
            fn(**kwargs)  # 调用零件函数画图
            saved = save_dwg(out_file)  # 保存成 DWG
            close_drawing()  # 关闭图纸，释放文件占用
            echo(f"[{idx}/{total}] 已生成：{saved.name}")
            ok += 1
        except Exception as exc:
            echo(f"[失败] 第 {row_no} 行 {part}：{exc}")

    echo(f"完成：成功 {ok}/{total} 张，输出目录 {out_dir}")
    return ok, total


def main(argv=None):
    """命令行入口：可传订单表路径和输出目录。"""
    args = list(sys.argv[1:] if argv is None else argv)
    orders_file = Path(args[0]).resolve() if args else ORDERS_FILE
    output_dir = Path(args[1]).resolve() if len(args) > 1 else OUTPUT_DIR
    try:
        ok, total = generate(orders_file, output_dir)
    except Exception as exc:
        print(f"批处理失败：{exc}")
        return 1
    return 0 if ok == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
