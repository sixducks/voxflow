@echo off
setlocal

rem -- Go to project root (parent of this script's folder)
pushd "%~dp0.."
echo Working directory: %CD%

rem -- Step 1: activate virtual environment
echo [1/3] Activating virtual environment...
if not exist ".venv\Scripts\activate.bat" (
    echo ERROR: .venv not found at %CD%\.venv
    echo Please run:  python -m venv .venv
    popd
    pause
    exit /b 1
)
call .venv\Scripts\activate.bat

rem -- Step 2: ensure PyInstaller is present
echo [2/3] Checking PyInstaller...
python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo Installing PyInstaller...
    pip install pyinstaller
)

rem -- Step 3: build
rem    --distpath  puts dist\VoxFlow\ inside packaging\
rem    --workpath  puts the temp build cache inside packaging\
echo [3/3] Building...
pyinstaller "%~dp0voxflow.spec" --noconfirm --clean ^
    --distpath "%~dp0dist" ^
    --workpath "%~dp0build"

echo.
if errorlevel 1 goto build_failed
if not exist "%~dp0dist\VoxFlow\VoxFlow.exe" goto build_failed

echo Build successful!
echo Output : %~dp0dist\VoxFlow\
echo Next   : open packaging\installer.iss in Inno Setup then Build - Compile
popd
pause
exit /b 0

:build_failed
echo Build FAILED - check errors above.
popd
pause
exit /b 1
