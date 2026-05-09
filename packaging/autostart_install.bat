@echo off
rem VoxFlow -- Register auto-start via Task Scheduler (no UAC prompt on boot)
rem Run this script once as Administrator.

set "VENV=%~dp0..\venv\Scripts\pythonw.exe"
set "VENV2=%~dp0..\.venv\Scripts\pythonw.exe"
set "SCRIPT=%~dp0..\run.py"
set "WORKDIR=%~dp0.."

rem Prefer .venv, fall back to venv
if exist "%VENV2%" set "PYTHONW=%VENV2%"
if exist "%VENV%"  set "PYTHONW=%VENV%"

if not defined PYTHONW (
    echo ERROR: Cannot find pythonw.exe in .venv or venv.
    pause
    exit /b 1
)

rem Resolve absolute paths
for %%I in ("%PYTHONW%") do set "PYTHONW=%%~fI"
for %%I in ("%SCRIPT%")  do set "SCRIPT=%%~fI"
for %%I in ("%WORKDIR%") do set "WORKDIR=%%~fI"

echo Installing VoxFlow auto-start task...
echo   pythonw : %PYTHONW%
echo   script  : %SCRIPT%
echo   workdir : %WORKDIR%
echo.

schtasks /create ^
  /tn "VoxFlow\AutoStart" ^
  /tr "\"%PYTHONW%\" \"%SCRIPT%\"" ^
  /sc onlogon ^
  /rl highest ^
  /sd 01/01/2000 ^
  /f

if errorlevel 1 (
    echo FAILED. Make sure you are running this script as Administrator.
) else (
    echo SUCCESS. VoxFlow will start automatically at next logon.
    echo To remove: run autostart_uninstall.bat
)
pause
