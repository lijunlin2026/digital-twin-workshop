# -*- coding: utf-8 -*-
"""标准零件库：自动发现 parts 下的零件模块与同名函数。

新增一种零件只需两步：
1. 在 parts 下新建 <零件名>.py；
2. 写一个同名函数，参数名与 orders.csv 列名一致。
batch.py 不用改，会自动识别新零件。
"""
import importlib
import pkgutil
from pathlib import Path

PARTS = {}  # 零件名 -> 画图函数，例如 {"flange": flange}

for _info in pkgutil.iter_modules([str(Path(__file__).resolve().parent)]):
    _name = _info.name
    if _name.startswith("_") or _name == "batch":
        continue  # 跳过私有模块和批处理入口
    try:
        _mod = importlib.import_module(f"{__name__}.{_name}")
    except ImportError:
        continue  # 依赖 AutoCAD（pyautocad）的模块：没装时跳过，不影响 DXF 画图
    _fn = getattr(_mod, _name, None)  # 取与模块同名的函数
    if callable(_fn):
        PARTS[_name] = _fn
        globals()[_name] = _fn  # 支持 from parts import flange

__all__ = ["PARTS"] + list(PARTS)
__version__ = "1.0.0"
