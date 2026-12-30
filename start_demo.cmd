@echo off
title 数字孪生车间 - 一键演示
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" goto NOVENV

if not exist "Output_Data\build\grid.npz" (
    echo [1/3] 没有地图，正在生成...
    ".venv\Scripts\python.exe" Python_Scripts\make_sample_dxf.py
    ".venv\Scripts\python.exe" Python_Scripts\grid_map.py
)

echo [2/3] 启动演示：2 台仿真小车 + 仪表板
echo        关闭仪表板窗口 = 结束演示
echo.
".venv\Scripts\python.exe" Python_Scripts\run_demo.py

echo.
echo [3/3] 演示结束，按任意键关闭本窗口。
pause >nul
exit /b 0

:NOVENV
echo [X] 没找到虚拟环境 .venv
echo     请在本目录执行：
echo         python -m venv .venv
echo         .venv\Scripts\activate
echo         pip install -r requirements.txt
pause
exit /b 1
