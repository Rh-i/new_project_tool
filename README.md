# new_project_tool

从 **ti_car** 提取的最小 MSPM0 宿主工程生成器：CMake + SysConfig + FreeRTOS + M0BSP，
只保留一个调试串口和 M0BSP 的 `cpu_monitor_task`。

- 模板随本仓库 git 版本化：`templates/new_project/{vendor,scaffold}`。
- 模板来源：`https://github.com/Rh-i/ti_car.git`，当前提取 commit 记录在 `templates/new_project/SOURCE.json`
  （当前为 `8dbee34`，M0BSP pin `f053a68`）。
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
| SDK | 自动检测 `~/ti/mspm0_sdk_*`、`/opt/ti/...`、`C:/ti/mspm0_sdk_*` 等 | `--sdk` / `MSPM0_SDK_ROOT` / TUI |
| SysConfig | 自动检测 `~/ti/sysconfig_*`、`~/ti/ccs*/...`、`C:/ti/sysconfig_*`、`D:/CCS/sysconfig` | `--sysconfig` / `TI_SYSCONFIG_DIR` / TUI |
| M0BSP | `https://github.com/Rh-i/M0BSP.git` | `--m0bsp-url` |
| M0BSP ref | `SOURCE.json.m0bsp_commit` | `--m0bsp-ref` |
| FreeRTOS / tool | 随本仓库模板 | 不提供本地源覆盖 |
| git | 必须 | — |

`--no-sysconfig` 仍写 `.syscfg`，但跳过 SysConfig CLI 和构建；`--no-build` 只生成/校验布局。

## TUI

无参数且 stdin/stdout 都是 TTY 时进入 curses 界面；`--tui --plain` 或非 TTY 使用行式菜单。
Windows 的 Python 标准库没有 curses：默认自动使用行式菜单（含分组、校验、确认、进度、路径规范化/目录浏览）；
安装 `windows-curses` 后也可使用 curses 界面。

- 分组：项目 / 生成 / 环境 / 固定策略 / 动作。
- `↑↓` / `j k` 移动，`Tab` 下一个，`Enter` 编辑/执行，`Space` 切换，`Esc` 取消。
- `c` 预检、`r` 重新检测 SDK/SysConfig、`g` 生成、`?` 帮助、`q` 退出。
- 生成前有确认页；生成中显示步骤/日志；结束后显示成功/失败与下一步。
- 字段校验：项目名 C 标识符、目标目录为空/不存在、M0BSP URL、SDK/SysConfig/SVD 路径。
- 任务/外设固定为“仅 cpu_monitor / 仅调试串口”，TUI 中只读展示。
- 路径输入：`Tab` 补全、公共前缀/候选列表；`Ctrl-O`/`F2` 目录浏览器；支持 `~`、环境变量、
  Windows 引号路径（“复制为路径”）。行式菜单输入路径时可输入 `b` 打开简化目录浏览。
- TUI 会记住上次配置（见下节），启动自动加载，退出/生成后保存。

## 本地配置

TUI 默认读取/保存：

- Linux：`$XDG_CONFIG_HOME/new_project_tool/config.json`（默认 `~/.config/...`）
- Windows：`%APPDATA%/new_project_tool/config.json`
- macOS：`~/Library/Application Support/new_project_tool/config.json`

JSON 文本，可用任意编辑器修改；保存项目名、目标目录、器件、M0BSP URL/ref、预设、
自动 SysConfig/构建、SDK/SysConfig/SVD 路径。可用 `NEW_PROJECT_TOOL_CONFIG`、
`--config <path>` 覆盖路径，或 `--no-config` 禁用。配置文件损坏会回退默认并保留 `.bak`。

## SDK / SysConfig 检测

- 优先级：显式 `--sdk`/`--sysconfig` → 环境变量 → 常见安装目录 → 平台默认。
- 目录可填 SDK 根目录或它的父目录（自动选最高版本子目录）；SysConfig 可填目录或 CLI 文件。
- TUI 启动自动填充；`r` 或 `[ 重新检测 ]` 重新扫描。
- 生成时把有效 SDK 路径写入生成工程的 `CMakePresets.json`（`MSPM0_SDK_PATH`），
  SysConfig/SDK 路径写入 `tool/SysConfig_open_and_generate.sh` 默认值；VS Code 和命令行可直接编译。
- 编译器仍是 ARM GNU `arm-none-eabi-gcc` + PATH，不写入配置。

## Windows

- 生成器本身是跨平台 Python；SDK/SysConfig 路径检测、路径规范化和 git submodule 均支持 Windows。
- TUI：Windows 标准库没有 curses，默认使用行式菜单（含分组、校验、确认、进度、路径浏览）；
  可选 `pip install windows-curses` 使用完整 curses 界面。
- 生成工程：`[⚙️ SysConfig]` / `[🧩 生成配置]` 任务在 Windows 下走
  `tool/SysConfig_open_and_generate.bat`；J-Link/OpenOCD 烧录走 `.bat`。
- CMSIS-DAP 调试配置里的 `tool/openocd-server` 仍是 bash 启动器；Windows 建议用 J-Link 调试，
  或手动把 `launch.json` 的 `serverpath` 指向 `openocd.exe`。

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
- 完整 3519/3507 生成 + 编译需要 SDK/SysConfig/工具链；本机已验证通过（M0BSP `f053a68`）。
- 新增 TUI 编辑布局、路径补全、配置持久化、SDK/SysConfig 检测测试。

## 与旧版的差异

删除：`--ti-car`、`--m0bsp-mode copy`、`--m0bsp-source`、`--freertos-source`、
`--tool-source`、`--with-can/--with-oled/--with-qei/--with-track`、`--all`、`--force`、
`--no-tool`、`--no-vscode`。

旧版从本地 ti_car 复制 FreeRTOS/tool/M0BSP；新版只从本仓库模板复制，M0BSP 只走 git submodule。
