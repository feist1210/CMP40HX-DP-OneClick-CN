@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
if exist "%~dp0runtime\python.exe" (
  "%~dp0runtime\python.exe" "%~dp0wizard\launcher_cn.py"
  goto finish
)
py.exe -3 -c "import sys,struct; sys.exit(0 if sys.version_info >= (3,8) and struct.calcsize('P')==8 else 1)" >nul 2>&1
if not errorlevel 1 (
  py.exe -3 "%~dp0wizard\launcher_cn.py"
  goto finish
)
python.exe -c "import sys,struct; sys.exit(0 if sys.version_info >= (3,8) and struct.calcsize('P')==8 else 1)" >nul 2>&1
if not errorlevel 1 (
  python.exe "%~dp0wizard\launcher_cn.py"
  goto finish
)
echo 未找到 64 位 Python 3.8 或更新版本。
echo 请从 https://www.python.org/downloads/windows/ 安装官方 Python，并勾选 Add Python to PATH。
echo 完成后再次双击 START.cmd。未修改系统启动或显卡。
:finish
echo.
pause
