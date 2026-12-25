# -*- coding: utf-8 -*-
"""AutoCAD 连接与通用绘图工具：懒加载、切换图纸、保存 DWG。"""
import time
from pathlib import Path

from pyautocad import APoint, Autocad

_acad = None  # 缓存的 AutoCAD 连接对象

# AutoCAD 忙碌时会拒绝调用，这两类错误等一会儿重试即可
_BUSY_HRESULTS = {-2147418111, -2147417846}


def _hresult(exc):
    """从异常里取出 HRESULT 错误码，取不到就返回 None。"""
    hr = getattr(exc, "hresult", None)
    if isinstance(hr, int):
        return hr
    if getattr(exc, "args", None) and isinstance(exc.args[0], int):
        return exc.args[0]
    return None


def _is_busy(exc):
    """判断异常是否是 AutoCAD 暂时忙碌引起的。"""
    if isinstance(exc, AttributeError):
        return True  # comtypes 找不到属性，常因 AutoCAD 正忙
    return _hresult(exc) in _BUSY_HRESULTS


def _retry(func, tries=40, delay=0.3):
    """执行 func；遇到 AutoCAD 忙碌就等待后重试。"""
    for attempt in range(tries):
        try:
            return func()
        except Exception as exc:
            if _is_busy(exc) and attempt < tries - 1:
                time.sleep(delay)  # 等 AutoCAD 忙完再试
                continue
            raise
    raise RuntimeError("AutoCAD 一直忙碌，重试超时")


def get_acad():
    """获取 AutoCAD 连接；第一次调用时才真正启动 AutoCAD。"""
    global _acad
    if _acad is None:
        try:
            obj = Autocad(create_if_not_exists=True)
            obj.app  # 触发实际连接，连不上会在这里报错
            _acad = obj
        except Exception as exc:
            raise RuntimeError(
                "连接 AutoCAD 失败：请先手动打开 AutoCAD 再运行；"
                "若仍失败，需要修复 AutoCAD 的 COM 注册。"
            ) from exc
    return _acad


def new_drawing():
    """新建一张空白图纸，并把连接切到新图纸。"""
    global _acad
    get_acad()  # 先确保 AutoCAD 已连接，连不上时给友好提示
    # 每次都取新连接，避免关掉图纸后旧连接失效
    _retry(lambda: Autocad(create_if_not_exists=True).app.Documents.Add())
    _acad = _retry(lambda: Autocad(create_if_not_exists=True))  # 重新绑定
    return _acad


def add_circle(x, y, radius):
    """在模型空间画圆，返回圆对象。"""
    return _retry(lambda: get_acad().model.AddCircle(APoint(x, y), radius))


def add_line(x1, y1, x2, y2):
    """在模型空间画直线，返回直线对象。"""
    return _retry(
        lambda: get_acad().model.AddLine(APoint(x1, y1), APoint(x2, y2))
    )


def add_text(text, x, y, height):
    """在模型空间写文字，返回文字对象。"""
    return _retry(lambda: get_acad().model.AddText(text, APoint(x, y), height))


def save_dwg(path):
    """把当前图纸保存为 DWG，自动建目录并覆盖旧文件。"""
    target = Path(path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()  # 先删旧文件，避免覆盖弹窗
    _retry(lambda: get_acad().doc.SaveAs(str(target)))
    return target


def close_drawing(save=False):
    """关闭当前活动图纸，释放 DWG 文件占用。"""
    global _acad
    _retry(lambda: get_acad().doc.Close(save))
    _acad = None  # 连接缓存作废，下次重新获取
