@echo off
rem OHScrcpyMini client build script (PyInstaller), ASCII only
rem Requires Python 3.10 because the av wheel is not available on 3.13.
setlocal
set "ROOT=%~dp0"
set "VERSION=v1.0.0"

set "PY=python"
py -3.10 -V >nul 2>&1
if not errorlevel 1 set "PY=py -3.10"

%PY% -V >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.10 not found. Install Python 3.10 and retry.
    exit /b 1
)
echo [INFO] using interpreter: %PY%

echo [INFO] installing build dependencies ...
%PY% -m pip install --disable-pip-version-check -q --upgrade pip
%PY% -m pip install --disable-pip-version-check -q pyinstaller av pillow sounddevice
if errorlevel 1 (
    echo [ERROR] dependency install failed
    exit /b 1
)
%PY% -m pip install --disable-pip-version-check -q tkinterdnd2
if errorlevel 1 echo [WARN] tkinterdnd2 missing, drag and drop will be disabled

echo [INFO] building with PyInstaller ...
%PY% -m PyInstaller --noconfirm --clean --windowed --onedir --name OHScrcpyMini ^
  --paths "%ROOT%." ^
  --add-data "%ROOT%tools\hdc;tools\hdc" ^
  --add-data "%ROOT%server\bin;server\bin" ^
  --add-data "%ROOT%server\ohscrcpy_mini.cfg;server" ^
  --collect-binaries sounddevice ^
  --hidden-import av --hidden-import PIL --hidden-import tkinterdnd2 ^
  "%ROOT%client\main.py"
if errorlevel 1 (
    echo [ERROR] build failed
    exit /b 1
)

rem Remove runtime artifacts so the release keeps program files only
for %%D in (logs recordings screenshots) do (
    if exist "%ROOT%dist\OHScrcpyMini\%%D" rd /s /q "%ROOT%dist\OHScrcpyMini\%%D"
)
if exist "%ROOT%dist\OHScrcpyMini\theme.json" del /q "%ROOT%dist\OHScrcpyMini\theme.json"
if exist "%ROOT%dist\OHScrcpyMini\settings.json" del /q "%ROOT%dist\OHScrcpyMini\settings.json"

echo [INFO] packaging release zip ...
powershell -NoProfile -Command "Compress-Archive -Path '%ROOT%dist\OHScrcpyMini' -DestinationPath '%ROOT%dist\OHScrcpyMini-%VERSION%-win64.zip' -Force"
if errorlevel 1 echo [WARN] zip packaging failed, folder is ready at %ROOT%dist\OHScrcpyMini

echo [OK] output: %ROOT%dist\OHScrcpyMini\OHScrcpyMini.exe
echo [OK] package: %ROOT%dist\OHScrcpyMini-%VERSION%-win64.zip
endlocal
