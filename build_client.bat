@echo off
rem OHScrcpyMini client build script (PyInstaller), ASCII only
setlocal
set "ROOT=%~dp0"
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] python not found in PATH
    exit /b 1
)

echo [INFO] installing runtime dependencies ...
python -m pip install --upgrade pyav pillow sounddevice
if errorlevel 1 (
    echo [WARN] dependency install failed, continue if already installed
)
python -c "import tkinterdnd2" >nul 2>&1
if errorlevel 1 (
    echo [INFO] optional drag and drop support: pip install tkinterdnd2
)

echo [INFO] building with PyInstaller ...
python -m PyInstaller --noconfirm --windowed --onedir --name OHScrcpyMini ^
  --paths "%ROOT%." ^
  --add-data "%ROOT%tools\hdc;hdc" ^
  --add-data "%ROOT%server\bin;server\bin" ^
  --collect-binaries sounddevice ^
  "%ROOT%client\main.py"
if errorlevel 1 (
    echo [ERROR] build failed
    exit /b 1
)
echo [OK] output: %ROOT%dist\OHScrcpyMini
endlocal
