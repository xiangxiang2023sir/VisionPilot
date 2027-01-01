@echo off
setlocal
pushd "%~dp0"
py -3 -c "import sys, tkinter; assert sys.version_info >= (3,10)" >nul 2>&1
if not errorlevel 1 goto launchpy
python -c "import sys, tkinter; assert sys.version_info >= (3,10)" >nul 2>&1
if not errorlevel 1 goto launchpython
set "vpPython=%LOCALAPPDATA%\Programs\VisionPilot\runtime\python.exe"
if not exist "%vpPython%" goto missing
"%vpPython%" -c "import sys, tkinter; assert sys.version_info >= (3,10)" >nul 2>&1
if errorlevel 1 goto missing
"%vpPython%" main.py
goto finish
:missing
echo Python 3.10+ including Tcl/Tk is required. See README.md.
pause
popd
exit /b 1
:launchpy
py -3 main.py
goto finish
:launchpython
python main.py
:finish
if errorlevel 1 pause
popd
endlocal
