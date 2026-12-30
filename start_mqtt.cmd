@echo off
title MQTT Broker (Mosquitto)
cd /d "%~dp0"

netstat -ano | findstr ":1883" | findstr "LISTENING" >nul 2>&1
if not errorlevel 1 goto ALREADY

if not exist "D:\Mosquitto\mosquitto.exe" goto NOBROKER

echo [OK] 正在启动 Mosquitto（本窗口不能关，关掉就等于停了 MQTT）
echo.
"D:\Mosquitto\mosquitto.exe" -c "%~dp0mosquitto_local.conf" -v

echo.
echo broker 已退出，按任意键关闭本窗口。
pause >nul
exit /b 0

:ALREADY
echo [OK] 1883 端口已经在监听，broker 正在运行，无需再次启动。
echo      本窗口可以直接关掉。
echo.
echo      如果仪表板显示未连接，先以管理员身份重启服务：
echo          net stop mosquitto
echo          net start mosquitto
echo.
pause >nul
exit /b 0

:NOBROKER
echo [X] 没找到 D:\Mosquitto\mosquitto.exe
echo     请先安装 Mosquitto（见 Documentation\07_software_install_guide.md）
pause
exit /b 1
