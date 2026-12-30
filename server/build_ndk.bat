@echo off
rem OHScrcpyMini NDK cross build script (aarch64), ASCII only
setlocal enabledelayedexpansion

set "SCRIPT_DIR=%~dp0"
set "SDK=%OHOS_SDK%"
if "%SDK%"=="" set "SDK=C:\Users\%USERNAME%\AppData\Local\OpenHarmony\Sdk\12\native"
if not exist "%SDK%\llvm\bin\clang++.exe" (
    echo [ERROR] NDK not found: %SDK%
    echo         Set OHOS_SDK to ...\OpenHarmony\Sdk\12\native
    exit /b 1
)

set "SYSROOT=%SDK%\sysroot"
set "TARGET=aarch64-linux-ohos"
set "OUT=%SCRIPT_DIR%bin\aarch64"
set "INC=-I%SYSROOT%\usr\include\multimedia\player_framework -I%SYSROOT%\usr\include\multimedia -I%SYSROOT%\usr\include\native_buffer -I%SYSROOT%\usr\include\window_manager -I%SCRIPT_DIR%include"
set "SRC=%SCRIPT_DIR%src\main.cpp %SCRIPT_DIR%src\capture.cpp %SCRIPT_DIR%src\sender.cpp %SCRIPT_DIR%src\network.cpp %SCRIPT_DIR%src\logger.cpp %SCRIPT_DIR%src\protocol.cpp %SCRIPT_DIR%src\clipboard.cpp"
set "LIBS=-lnative_avscreen_capture -lnative_media_venc -lnative_media_core -lnative_media_codecbase -lnative_buffer -ldl"

if not exist "%OUT%" mkdir "%OUT%"

echo [INFO] NDK: %SDK%
echo [INFO] building ohscrcpy_mini_server ...
"%SDK%\llvm\bin\clang++.exe" --target=%TARGET% --sysroot="%SYSROOT%" -D__MUSL__ -std=c++17 -O2 ^
 -fPIE -pie -static-libstdc++ -Wall -Wextra -Wno-unused-parameter ^
 %INC% %SRC% -L"%SYSROOT%\usr\lib\%TARGET%" %LIBS% ^
 -o "%OUT%\ohscrcpy_mini_server"
if errorlevel 1 (
    echo [ERROR] build failed
    exit /b 1
)

if exist "%SDK%\llvm\bin\llvm-strip.exe" "%SDK%\llvm\bin\llvm-strip.exe" "%OUT%\ohscrcpy_mini_server"
echo built=%DATE% %TIME%> "%OUT%\version.txt"
echo server=v1.0.0>> "%OUT%\version.txt"
echo [OK] output: %OUT%\ohscrcpy_mini_server
endlocal
