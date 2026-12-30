@echo off
rem push server binary to device: deploy_one.bat <sn>
rem ASCII only
setlocal
set "SN=%~1"
set "HDC=%~dp0..\tools\hdc\hdc.exe"
set "BIN=%~dp0bin\aarch64\ohscrcpy_mini_server"
set "CFG=%~dp0ohscrcpy_mini.cfg"

if "%SN%"=="" (
    echo usage: deploy_one.bat ^<device_sn^>
    exit /b 1
)

"%HDC%" -t %SN% target mount
"%HDC%" -t %SN% shell "service_control stop ohscrcpy_mini"
"%HDC%" -t %SN% shell "service_control stop ohscrcpy_mini_snap"
"%HDC%" -t %SN% shell "killall -q ohscrcpy_mini_server"
"%HDC%" -t %SN% shell "rm -f /system/bin/ohscrcpy_mini_server"
"%HDC%" -t %SN% file send "%BIN%" "/system/bin/ohscrcpy_mini_server"
"%HDC%" -t %SN% file send "%CFG%" "/system/etc/init/ohscrcpy_mini.cfg"
"%HDC%" -t %SN% shell "chmod 755 /system/bin/ohscrcpy_mini_server"
"%HDC%" -t %SN% shell "mkdir -p /data/local/tmp/ohscrcpy_mini; chmod 777 /data/local/tmp/ohscrcpy_mini"
"%HDC%" -t %SN% shell "service_control start ohscrcpy_mini"
"%HDC%" -t %SN% shell "service_control start ohscrcpy_mini_snap"
"%HDC%" -t %SN% shell "sleep 1; ps -ef | grep ohscrcpy_mini_server | grep -v grep"
endlocal
