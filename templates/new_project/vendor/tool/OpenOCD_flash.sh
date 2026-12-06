#!/usr/bin/env bash
# ------------------------------------------------------------------
# OpenOCD + CMSIS-DAP 烧录（Linux）
#
#   OpenOCD 由 tool/openocd-server 自动挑选"支持 MSPM0"的版本
#   （Ubuntu 源里的 0.12.0 没有 target/ti/mspm0.cfg / mspm0 驱动，会直接失败）。
#   只烧 .hex（构建时由 objcopy 从 elf 生成），elf 不参与烧录。
#   MSPM0 更推荐 J-Link：bash tool/JLink_flash.sh
#
# 用法：bash tool/OpenOCD_flash.sh [Debug|Release|RelWithDebInfo]
# ------------------------------------------------------------------
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
PROJECT_NAME="$(basename "$PROJECT_DIR")"
BUILD_TYPE="${1:-Debug}"

cd "$PROJECT_DIR"

HEX_FILE="build/${BUILD_TYPE}/${PROJECT_NAME}.hex"
if [ ! -f "$HEX_FILE" ]; then
    HEX_FILE="$(find build -name '*.hex' -type f 2>/dev/null | head -n 1 || true)"
fi
if [ -z "${HEX_FILE}" ] || [ ! -f "$HEX_FILE" ]; then
    echo "❌ 找不到 .hex，请先编译（cmake --build --preset Debug，构建会生成 hex）"
    exit 1
fi
HEX_FILE="$(realpath "$HEX_FILE")"

if ! command -v lsusb >/dev/null 2>&1 || lsusb | grep -qiE "cmsis|dap"; then
    : # 探针存在（或无法检测）
else
    echo "⚠️  lsusb 里没看到 CMSIS-DAP 探针，请先插好 DAPLink（或改用 J-Link）"
fi

echo "🔧 项目：$PROJECT_NAME（$BUILD_TYPE）"
echo "📦 HEX ：$HEX_FILE"
echo "⚡ OpenOCD 烧录中（自动选择支持 MSPM0 的 openocd）..."

OPENOCD_VERBOSE=1 "$SCRIPT_DIR/openocd-server" \
    -f "$SCRIPT_DIR/daplink.cfg" \
    -c "gdb_port disabled" \
    -c "tcl_port disabled" \
    -c "telnet_port disabled" \
    -c "program \"$HEX_FILE\" verify reset exit"

echo "✅ 烧录完成"
