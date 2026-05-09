@echo off
rem VoxFlow -- Remove auto-start task from Task Scheduler

schtasks /delete /tn "VoxFlow\AutoStart" /f

if errorlevel 1 (
    echo Task not found or failed to remove.
) else (
    echo VoxFlow auto-start task removed.
)
pause
