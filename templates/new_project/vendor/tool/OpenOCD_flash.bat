@echo off
setlocal enabledelayedexpansion
REM ------------------------------------------------------------------
REM OpenOCD + CMSIS-DAP 烧录（Windows）
REM
REM   只烧 .hex（构建时由 objcopy 从 elf 生成），elf 不参与烧录
REM   OpenOCD 路径可用环境变量 OPENOCD_HOME 覆盖，默认 D:\Toolchain\OpenOCD-20260302
REM   需要 OpenOCD 自带 target/ti/mspm0.cfg；MSPM0 优先用 J-Link（tool\JLink_flash.bat）
REM
REM 用法：tool\OpenOCD_flash.bat [Debug^|Release^|RelWithDebInfo]
REM ------------------------------------------------------------------

set "BUILD_TYPE=%~1"
if "%BUILD_TYPE%"=="" set "BUILD_TYPE=Debug"

for %%i in ("%~dp0..") do (
    set "PROJECT_DIR=%%~fi"
    set "PROJECT_NAME=%%~nxi"
)

set "HEX_FILE=%PROJECT_DIR%\build\%BUILD_TYPE%\%PROJECT_NAME%.hex"
if not exist "%HEX_FILE%" (
    echo [WARN] 没找到 %HEX_FILE%，在 build 下兜底搜索...
    for /r "%PROJECT_DIR%\build" %%f in (*.hex) do set "HEX_FILE=%%f"
)
if not exist "%HEX_FILE%" (
    echo [ERROR] 找不到 .hex，请先编译（构建会生成 hex）
    exit /b 1
)
set "HEX_FILE=%HEX_FILE:\=/%"

if not defined OPENOCD_HOME set "OPENOCD_HOME=D:\Toolchain\OpenOCD-20260302"
set "OPENOCD_EXE=%OPENOCD_HOME%\bin\openocd.exe"
if not exist "%OPENOCD_EXE%" set "OPENOCD_EXE=openocd"

echo Project : %PROJECT_NAME% ^(%BUILD_TYPE%^)
echo HEX     : %HEX_FILE%
echo OpenOCD : %OPENOCD_EXE%

"%OPENOCD_EXE%" -f "%~dp0daplink.cfg" -c "program \"%HEX_FILE%\" verify reset exit"
