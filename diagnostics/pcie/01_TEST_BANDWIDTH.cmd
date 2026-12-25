@echo off
setlocal
cd /d "%~dp0"
py.exe -3 --version >nul 2>&1
if not errorlevel 1 goto pylauncher
python.exe --version >nul 2>&1
if not errorlevel 1 goto python
echo Python 3 was not found.
set "RESULT=1"
goto finish
:pylauncher
py.exe -3 -B "%~dp0pcie_check.py"
set "RESULT=%errorlevel%"
goto finish
:python
python.exe -B "%~dp0pcie_check.py"
set "RESULT=%errorlevel%"
:finish
echo.
echo Exit code: %RESULT%
pause
exit /b %RESULT%
