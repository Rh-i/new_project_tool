# new_project_tool

从 **ti_car** 提取的最小 MSPM0 宿主工程生成器：CMake + SysConfig + FreeRTOS + M0BSP，
只保留一个调试串口和 M0BSP 的 `cpu_monitor_task`。

- 模板随本仓库 git 版本化：`templates/new_project/{vendor,scaffold}`。
- 模板来源：`https://github.com/Rh-i/ti_car.git`，当前提取 commit 记录在 `templates/new_project/SOURCE.json`。
- **生成时只复制本仓库模板**；不读取/复制本地 `../ti_car`。
- M0BSP 通过 **git submodule** 拉取，默认 pin 到 ticar 记录的 commit（可用 `--m0bsp-ref` 覆盖）。
- 支持 `3519`（实板）和 `3507`（仅编译验证）；两者都只保留调试串口。
- 默认任务：只有 M0BSP `cpu_monitor_task`；没有 heartbeat/input/OLED/上电音等 demo 任务。
- SVD 不纳入模板；`--svd <path>` 只把路径写进 `launch.json`，不复制文件。

## 快速开始

```bash
# 无参数 + TTY：进入 TUI
python3 new_project.py

# 3519：生成 + SysConfig + 构建
python3 new_project.py ../my_car --name my_car --device 3519

# 3507：仅编译验证
python3 new_project.py ../my_car_3507 --name my_car_3507 --device 3507

# 只检查环境；只预览不写盘
python3 new_project.py --check
python3 new_project.py ../my_car --name my_car --device 3519 --dry-run
```

生成后：

```bash
cd my_car
git add -A && git commit -m "init"
cmake --preset Debug && cmake --build --preset Debug
bash tool/JLink_flash.sh Debug
```

## 依赖

| 项 | 默认 | 覆盖 |
| --- | --- | --- |
| SDK | `~/ti/mspm0_sdk_2_10_00_04`（Windows `C:/ti/...`） | `--sdk` / `MSPM0_SDK_ROOT` |
| SysConfig | `~/ti/sysconfig_1.27.0`（Windows `D:/CCS/sysconfig`） | `--sysconfig` / `TI_SYSCONFIG_DIR` |
| M0BSP | `https://github.com/Rh-i/M0BSP.git` | `--m0bsp-url` |
| M0BSP ref | `SOURCE.json.m0bsp_commit` | `--m0bsp-ref` |
| FreeRTOS / tool | 随本仓库模板 | 不提供本地源覆盖 |
| git | 必须 | — |

`--no-sysconfig` 仍写 `.syscfg`，但跳过 SysConfig CLI 和构建；`--no-build` 只生成/校验布局。

## TUI

无参数且 stdin/stdout 都是 TTY 时进入 curses 界面；`--tui --plain` 或非 TTY 使用行式菜单。

- 分组：项目 / 生成 / 环境 / 固定策略 / 动作。
- `↑↓` / `j k` 移动，`Tab` 下一个，`Enter` 编辑/执行，`Space` 切换，`Esc` 取消。
- `c` 预检、`g` 生成、`?` 帮助、`q` 退出。
- 生成前有确认页；生成中显示步骤/日志；结束后显示成功/失败与下一步。
- 字段校验：项目名 C 标识符、目标目录为空/不存在、M0BSP URL、SDK/SysConfig/SVD 路径。
- 任务/外设固定为“仅 cpu_monitor / 仅调试串口”，TUI 中只读展示。

## 生成工程结构

```text
<project>/
├─ CMakeLists.txt / CMakePresets.json / mspm0g351x_base.cmake | mspm0g350x_base.cmake
├─ .clang-format / .clangd / .gitignore / README.md / .gitmodules
├─ middlewares/{FreeRTOS, M0BSP}   # M0BSP = git submodule
├─ sysconfig/                      # <project>.syscfg + SysConfig 生成物
├─ user/board/                     # board_cfg / board_irq / FreeRTOSConfig / sysmem
├─ user/module/                    # module_cfg（空 module_init 挂点）
├─ user/app/                       # main.cpp / app_task.* / task/app_tasks.hpp
├─ user/docs/                      # 文档入口 + SysConfig 说明
├─ tool/                           # J-Link / OpenOCD / SysConfig 脚本
└─ .vscode/                        # tasks / settings / launch
```

- 目录名、CMake 结构、分层、工具脚本和文档风格与 ticar 对齐。
- `board_cfg` / `board_irq` 是唯一出现 SysConfig 实例名的地方。
- SysConfig 只有 `Board + SYSCTL + UART`；没有 GPIO/LED/KEY/CAN/I2C/QEI/PWM/SPI。
- `app_init()` 只做：空 `module_init()`、短调试串口横幅、创建 `cpu_monitor_task`。
- 3519：UART7 PB17 TX / PB18 RX，DMA_CH4；3507：UART3 PA14 TX / PA13 RX，DMA_CH2。

## 模板来源与刷新

`templates/new_project/vendor/` 由远程 ticar clone 提取；`scaffold/` 是手工维护的最小化模板。
`SOURCE.json` 记录 source URL/ref/commit、M0BSP pin、vendor 哈希。

```bash
python3 tools/sync_ticar_template.py --check   # clone 远程并比对 vendor
python3 tools/sync_ticar_template.py --write   # 刷新 vendor/ 与 SOURCE.json
```

脚本只 clone 远程 `ti_car`，不读取本地 `../ti_car`；不执行 clone 出来的脚本。
正式使用前请把 `templates/new_project/` 提交到本仓库；`--check` 会对未跟踪/未提交的模板改动给出警告。

## 测试

```bash
python3 -m unittest discover -s tests
```

- 离线测试：临时 git 仓库作 M0BSP fixture（`file://`），不依赖本地 ti_car / SDK / SysConfig。
- 断言布局、任务/外设策略、sysconfig 模块、器件串、工具可执行位、模板完整性。
- 完整 3519/3507 生成 + 编译需要 SDK/SysConfig/工具链；本机已验证通过。

## 与旧版的差异

删除：`--ti-car`、`--m0bsp-mode copy`、`--m0bsp-source`、`--freertos-source`、
`--tool-source`、`--with-can/--with-oled/--with-qei/--with-track`、`--all`、`--force`、
`--no-tool`、`--no-vscode`。

旧版从本地 ti_car 复制 FreeRTOS/tool/M0BSP；新版只从本仓库模板复制，M0BSP 只走 git submodule。
