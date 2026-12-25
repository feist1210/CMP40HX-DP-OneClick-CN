@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
py.exe -3 --version >nul 2>&1
if not errorlevel 1 goto pylauncher
python.exe --version >nul 2>&1
if not errorlevel 1 goto python
echo 未找到 Python 3，请安装官网 64 位 Python 后再试。
set "RESULT=1"
goto finish
:pylauncher
py.exe -3 "%~dp0trial.py" collect
set "RESULT=%errorlevel%"
goto finish
:python
python.exe "%~dp0trial.py" collect
set "RESULT=%errorlevel%"
:finish
echo.
echo 退出码: %RESULT%
pause
exit /b %RESULT%
