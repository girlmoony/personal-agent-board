@echo off
setlocal DisableDelayedExpansion
for %%P in ("%~dp0.venv\Scripts\python.exe" "py.exe" "python.exe" "python3.exe" "%USERPROFILE%\AppData\Local\Python\bin\python.exe") do (
    set "boardPython=%%~P"
    %%P -I -S -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
    if not errorlevel 1 goto run
)
echo Python 3.10 or later is required. Install Python or create a .venv in this folder. 1>&2
pause
exit /b 1
:run
"%boardPython%" -B -X utf8 "%~dp0server.py" --open %*
if errorlevel 1 pause
