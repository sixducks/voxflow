@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "CPU_OPTION="
if /i "%~1"=="--cpu" set "CPU_OPTION=-Cpu"

if exist ".venv\Scripts\python.exe" if exist ".venv\Scripts\pythonw.exe" (
    ".venv\Scripts\python.exe" -I -X utf8 "setup\dependencies.py" --check
    if not errorlevel 1 goto ready
)
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "setup\prepare.ps1" %CPU_OPTION%
if errorlevel 1 goto failed

:ready
if /i "%~1"=="--debug" (
    ".venv\Scripts\python.exe" run.py
) else (
    start "" /B ".venv\Scripts\pythonw.exe" run.py
)
if not errorlevel 1 exit /b 0

:failed
echo VoxFlow could not start. Check the messages above, then retry.
pause
exit /b 1
