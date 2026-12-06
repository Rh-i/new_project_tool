#!/usr/bin/env bash
# ==============================================================================
# 打开图形化 SysConfig；用户关闭窗口后，自动用 CLI 重新生成代码。
#
# 用法：
#   bash tool/SysConfig_open_and_generate.sh            # 打开 GUI，关闭后生成
#   bash tool/SysConfig_open_and_generate.sh --gen-only # 只跑 CLI 生成（不打开 GUI）
#
# 路径可用环境变量覆盖：
#   TI_SYSCONFIG_DIR   SysConfig 安装目录（默认 ~/ti/sysconfig_1.27.0）
#   MSPM0_SDK_ROOT      MSPM0 SDK 根目录（默认 ~/ti/mspm0_sdk_2_10_00_04）
# ==============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SYSCFG="$ROOT/sysconfig/MSPM0G3519_CAR.syscfg"
OUT="$ROOT/sysconfig"
LOG="/tmp/ti_car_sysconfig_gui.log"

SYSCONFIG_DIR="${TI_SYSCONFIG_DIR:-$HOME/ti/sysconfig_1.27.0}"
SDK_ROOT="${MSPM0_SDK_ROOT:-${MSPM0_SDK_PATH:-$HOME/ti/mspm0_sdk_2_10_00_04}}"
PRODUCT="$SDK_ROOT/.metadata/product.json"

# 本工程固定 3519 / LQFP-64(PM)；换板时同步修改这里和 .syscfg
DEVICE="MSPM0G3519"
PACKAGE="LQFP-64(PM)"

gen() {
  echo "▶ 生成：$SYSCFG -> $OUT"
  "$SYSCONFIG_DIR/sysconfig_cli.sh" \
    --product "$PRODUCT" \
    --device "$DEVICE" \
    --package "$PACKAGE" \
    --script "$SYSCFG" \
    --output "$OUT"
}

if [[ ! -f "$SYSCFG" ]]; then
  echo "❌ 找不到 $SYSCFG"
  exit 1
fi
if [[ ! -f "$PRODUCT" ]]; then
  echo "❌ 找不到 SDK product.json：$PRODUCT"
  exit 1
fi
if [[ ! -x "$SYSCONFIG_DIR/sysconfig_cli.sh" ]]; then
  echo "❌ 找不到 SysConfig CLI：$SYSCONFIG_DIR/sysconfig_cli.sh"
  exit 1
fi

if [[ "${1:-}" == "--gen-only" ]]; then
  gen
  exit $?
fi

if [[ ! -x "$SYSCONFIG_DIR/nw/nw" ]]; then
  echo "❌ 找不到 SysConfig GUI：$SYSCONFIG_DIR/nw/nw"
  exit 1
fi

echo "▶ 打开图形化 SysConfig：$SYSCFG"
echo "  关闭窗口后将自动生成代码；若未自动打开文件，请在 GUI 里 File → Open 选择它。"
echo "  GUI 日志：$LOG"

# sysconfig_gui.sh 会把 nw 放到后台后立即返回；这里直接启动 nw 并等待它退出。
"$SYSCONFIG_DIR/nw/nw" --disable-gpu "$SYSCONFIG_DIR/app" "$SYSCFG" >"$LOG" 2>&1 &
GUI_PID=$!

set +e
wait "$GUI_PID"
GUI_STATUS=$?
set -e

if [[ "$GUI_STATUS" -ne 0 ]]; then
  echo "⚠ GUI 退出码 $GUI_STATUS（日志：$LOG）"
fi

# 无论 GUI 正常关闭还是异常退出，都按当前 .syscfg 重新生成一次
gen
echo "✅ 生成完成。"
