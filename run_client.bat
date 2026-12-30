@echo off
rem OHScrcpyMini client launcher, ASCII only
setlocal
set "ROOT=%~dp0"
py -3.10 -c "import av, sounddevice, PIL, tkinter" >nul 2>&1
if not errorlevel 1 (
    py -3.10 "%ROOT%client\main.py" %*
    goto :eof
)
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] python not found in PATH
    exit /b 1
)
python "%ROOT%client\main.py" %*
endlocal
