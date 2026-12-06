@echo off
setlocal enabledelayedexpansion
REM ------------------------------------------------------------------
REM J-Link 烧录（Windows）—— 直接用 SEGAR JLink.exe，不经 OpenOCD
REM
REM   只烧 .hex（构建时由 objcopy 从 elf 生成），elf 不参与烧录
REM   JLink 安装目录可用环境变量 JLINK_HOME 覆盖，默认 D:\Toolchain\Jlink\JLink_V958
REM
REM 用法：tool\JLink_flash.bat [Debug^|Release^|RelWithDebInfo]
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

REM 正斜杠：J-Link Commander 对反斜杠也能吃，但统一一下更稳
set "HEX_JLINK=%HEX_FILE:\=/%"

if not defined JLINK_HOME set "JLINK_HOME=D:\Toolchain\Jlink\JLink_V958"
set "JLINK_EXE=%JLINK_HOME%\JLink.exe"
if not exist "%JLINK_EXE%" set "JLINK_EXE=JLink.exe"

set "TEMP_SCRIPT=%PROJECT_DIR%\build\jlink_flash.jlink"
if not exist "%PROJECT_DIR%\build" mkdir "%PROJECT_DIR%\build"

(
echo device MSPM0G3519
echo if SWD
echo speed 4000
echo halt
echo loadfile %HEX_JLINK%
echo r
echo go
echo exit
) > "%TEMP_SCRIPT%"

echo Project : %PROJECT_NAME% ^(%BUILD_TYPE%^)
echo HEX     : %HEX_FILE%
echo J-Link  : %JLINK_EXE%
"%JLINK_EXE%" -CommanderScript "%TEMP_SCRIPT%"

del "%TEMP_SCRIPT%" 2>nul
