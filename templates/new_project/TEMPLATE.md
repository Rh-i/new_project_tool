# 模板说明（开发者）

本目录是生成器使用的模板，随本仓库 git 版本化。

## 目录

- `vendor/`：从远程 `ti_car` clone 后原样复制的文件（FreeRTOS、tool、CMakePresets、clang 配置、VS Code tasks/settings、sysmem）。**不要手改**，用 `tools/sync_ticar_template.py --write` 刷新。
- `scaffold/`：以 ticar 为基准裁剪的最小工程模板（`.in` 占位符由生成器渲染）。手工维护。
- `SOURCE.json`：模板来源 URL/ref/commit、M0BSP pin、vendor 文件哈希。由刷新脚本更新。
- 当前基线：`ti_car@8dbee34`，M0BSP `f053a68`。

## 刷新 vendor

```bash
python3 tools/sync_ticar_template.py --check
python3 tools/sync_ticar_template.py --write
```

脚本只从远程 `https://github.com/Rh-i/ti_car.git` clone，不读取本地 `../ti_car`。
SVD、M0BSP、ticar 的 sysconfig/demo 任务不进入模板。

## 与 ticar 的刻意偏差

- `mspm0_base.cmake.in` 的 SDK 默认路径改为可移植的 `$ENV{HOME}`（ticar 版本硬编码 `/home/rh/...`）。
- `FreeRTOSConfig.h.in` 参数化 `configCPU_CLOCK_HZ` / `configTOTAL_HEAP_SIZE`。
- `board_cfg` / `board_irq` 只保留调试串口；没有 LED/KEY/CAN/I2C/QEI/PWM/SPI。
- `app_init()` 只创建 M0BSP `cpu_monitor_task`；没有 heartbeat/input/OLED/boot tune。
- `sysconfig/3519.syscfg.in`、`3507.syscfg.in` 只保留 `Board + SYSCTL + UART`。
- `tool/` 脚本由生成器做工程名/器件/路径替换；SDK/SysConfig 路径也写入脚本默认值。
- `scaffold/tool/SysConfig_open_and_generate.bat.in` 是 Windows 原生 SysConfig 启动器；
  生成器会给 `.vscode/tasks.json` 注入 `windows` 覆盖。
- `CMakePresets.json.in` 是 vendor presets 的 curated 副本，仅在 `base.cacheVariables` 增加 `MSPM0_SDK_PATH`。
- C++/H 文件遵循 ticar 的 `.clang-format`（Allman、ColumnLimit 0、namespace 不缩进）。
- SVD 不纳入模板；`--svd <path>` 只写 `launch.json`。

## 提交要求

正式使用前把 `templates/new_project/` 提交到本仓库；生成器 `--check` 会对未跟踪/未提交的模板改动给出警告。

## 格式检查

生成 3519/3507 后，对生成的 `.cpp/.hpp/.h` 运行：

```bash
clang-format --dry-run --Werror --style=file:<project>/.clang-format ...
```

注意：`FreeRTOSConfig.h.in` 的 `{{HEAP}}` 占位符如果被 clang-format 直接处理会被拆成花括号；
格式化前先把占位符替换成示例值，或只对生成后的文件做检查。
