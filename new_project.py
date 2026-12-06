#!/usr/bin/env python3
"""new_project_tool —— 从 0 到 1 生成最小 MSPM0 + FreeRTOS + M0BSP 宿主工程。

模板随本仓库 git 版本化：templates/new_project/{vendor,scaffold}。
生成时只复制本仓库模板，不读取任何本地 ti_car checkout；
M0BSP 通过 git submodule 拉取。

用法：
    python3 new_project.py                  # 无参数 + TTY：TUI
    python3 new_project.py <target> --name <project> --device 3519|3507 [选项]
    python3 new_project.py --check
    python3 new_project.py <target> ... --dry-run
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

TOOL_ROOT = Path(__file__).resolve().parent
TEMPLATE_ROOT = TOOL_ROOT / "templates" / "new_project"
VENDOR = TEMPLATE_ROOT / "vendor"
SCAFFOLD = TEMPLATE_ROOT / "scaffold"
SOURCE_JSON = TEMPLATE_ROOT / "SOURCE.json"
MANIFEST = TOOL_ROOT / "layout_manifest.json"

DEFAULT_M0BSP_URL = "https://github.com/Rh-i/M0BSP.git"

DEVICES = {
    "3519": {
        "chip": "MSPM0G3519",
        "family_cli": "MSPM0G351X",
        "family": "351x",
        "family_chip": "G351x",
        "series_assert": "M0BSP_SERIES_351X",
        "package": "LQFP-64(PM)",
        "base_cmake": "mspm0g351x_base.cmake",
        "startup": "startup_mspm0g351x_gcc.c",
        "jlink": "MSPM0G3519",
        "heap": 1024 * 32,
        "clock": 80000000,
        "uart": {
            "inst": "UART_7_INST",
            "handler": "UART7_IRQHandler",
            "irqn": "UART_7_INST_INT_IRQN",
            "dma_chan": "DMA_CH4_CHAN_ID",
            "dma_trigger": "UART_7_INST_DMA_TRIGGER",
            "name": "UART_7",
            "peripheral": "UART7",
            "tx": "PB17",
            "rx": "PB18",
            "dma": "DMA_CH4",
            "object": "bsp_uart7",
            "pins": "PB17 TX / PB18 RX",
        },
        "support": "实板 G3519",
    },
    "3507": {
        "chip": "MSPM0G3507",
        "family_cli": "MSPM0G350X",
        "family": "350x",
        "family_chip": "G350x",
        "series_assert": "M0BSP_SERIES_350X",
        "package": "LQFP-64(PM)",
        "base_cmake": "mspm0g350x_base.cmake",
        "startup": "startup_mspm0g350x_gcc.c",
        "jlink": "MSPM0G3507",
        "heap": 1024 * 8,
        "clock": 80000000,
        "uart": {
            "inst": "UART_3_INST",
            "handler": "UART3_IRQHandler",
            "irqn": "UART_3_INST_INT_IRQN",
            "dma_chan": "DMA_CH2_CHAN_ID",
            "dma_trigger": "UART_3_INST_DMA_TRIGGER",
            "name": "UART_3",
            "peripheral": "UART3",
            "tx": "PA14",
            "rx": "PA13",
            "dma": "DMA_CH2",
            "object": "bsp_uart3",
            "pins": "PA14 TX / PA13 RX",
        },
        "support": "仅编译验证 G3507",
    },
}


@dataclass
class Diagnostic:
    severity: str  # error | warning | info
    code: str
    message: str
    field: str = ""
    hint: str = ""


@dataclass
class GenerationResult:
    target: Path
    device: str
    template_commit: str
    log_path: Path
    built: bool


class GenerationError(Exception):
    def __init__(self, step: str, message: str, log_path: Path | None = None,
                 details: str = ""):
        super().__init__(message)
        self.step = step
        self.message = message
        self.log_path = log_path
        self.details = details


@dataclass
class ProjectConfig:
    target: Path
    name: str
    device: str = "3519"
    package: str = "LQFP-64(PM)"
    m0bsp_url: str = DEFAULT_M0BSP_URL
    m0bsp_ref: str = ""
    sdk: str = ""
    sysconfig: str = ""
    preset: str = "Debug"
    svd: str = ""
    no_sysconfig: bool = False
    no_build: bool = False
    dry_run: bool = False
    check: bool = False
    verbose: bool = False
    target_provided: bool = True
    explicit: set[str] = field(default_factory=set)

    @property
    def dev(self) -> dict:
        return DEVICES[self.device]


# ==============================================================================
# 模板 / 渲染
# ==============================================================================


def template_provenance() -> dict:
    try:
        return json.loads(SOURCE_JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def template_commit() -> str:
    return str(template_provenance().get("source_commit", "unknown"))


def default_m0bsp_ref() -> str:
    return str(template_provenance().get("m0bsp_commit", ""))


def _first_env(names: list[str]) -> str:
    for n in names:
        v = os.environ.get(n)
        if v:
            return v
    return ""


@dataclass
class Detection:
    path: Path | None
    source: str
    candidates: list[Path] = field(default_factory=list)
    valid: bool = False


def _version_key(p: Path) -> tuple[int, ...]:
    nums = re.findall(r"\d+", p.name)
    return tuple(int(n) for n in nums) if nums else (0,)


def _valid_sdk(p: Path) -> bool:
    return (p / "source" / "ti" / "driverlib").is_dir() and (p / ".metadata" / "product.json").is_file()


def sysconfig_cli_path(p: Path) -> Path | None:
    for name in ("sysconfig_cli.bat", "sysconfig_cli.cmd", "sysconfig_cli.exe",
                 "sysconfig_cli.sh", "sysconfig_cli"):
        q = p / name
        if q.is_file():
            return q
    return None


def _valid_sysconfig(p: Path) -> bool:
    return sysconfig_cli_path(p) is not None


def normalize_input_path(value: str) -> str:
    s = (value or "").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        s = s[1:-1]
    return os.path.expandvars(os.path.expanduser(s))


def _resolve_sdk_dir(p: Path) -> Path:
    p = Path(normalize_input_path(str(p))).expanduser()
    if _valid_sdk(p) or not p.is_dir():
        return p
    children = [Path(x) for x in glob.glob(str(p / "mspm0_sdk_*"))]
    valid = [c for c in children if _valid_sdk(c)]
    return max(valid, key=_version_key) if valid else p


def _resolve_sysconfig_dir(p: Path) -> Path:
    p = Path(normalize_input_path(str(p))).expanduser()
    if p.is_file():
        p = p.parent
    if _valid_sysconfig(p) or not p.is_dir():
        return p
    children = [Path(x) for x in glob.glob(str(p / "sysconfig_*"))]
    valid = [c for c in children if _valid_sysconfig(c)]
    return max(valid, key=_version_key) if valid else p


def _default_sdk() -> Path:
    if os.name == "nt":
        return Path("C:/ti/mspm0_sdk_2_10_00_04")
    return Path.home() / "ti" / "mspm0_sdk_2_10_00_04"


def _default_sysconfig() -> Path:
    if os.name == "nt":
        return Path("D:/CCS/sysconfig")
    return Path.home() / "ti" / "sysconfig_1.27.0"


def _glob_candidates(patterns: list[str]) -> list[Path]:
    out: list[Path] = []
    seen: set[str] = set()
    for pat in patterns:
        for raw in glob.glob(pat):
            p = Path(raw)
            try:
                key = str(p.resolve()) if p.exists() else str(p)
            except OSError:
                key = str(p)
            if key not in seen:
                seen.add(key)
                out.append(p)
    return out


def _sdk_patterns() -> list[str]:
    home = Path.home()
    pats = [
        str(home / "ti" / "mspm0_sdk_*"),
        str(home / "ti" / "ccs*" / "ccs" / "mspm0_sdk_*"),
    ]
    for env in ("CCS_ROOT", "CCS_HOME", "TI_CCS_HOME", "TI_CCS_ROOT"):
        root = os.environ.get(env)
        if root:
            pats += [str(Path(root) / "mspm0_sdk_*"),
                     str(Path(root) / "ccs" / "mspm0_sdk_*")]
    if os.name == "nt":
        pats += [
            "C:/ti/mspm0_sdk_*",
            "C:/ti/ccs*/ccs/mspm0_sdk_*",
            "D:/ti/mspm0_sdk_*",
            str(home / "TexasInstruments" / "mspm0_sdk_*"),
        ]
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            root = os.environ.get(env)
            if root:
                pats += [str(Path(root) / "Texas Instruments" / "mspm0_sdk_*")]
    else:
        pats += [
            "/opt/ti/mspm0_sdk_*",
            "/opt/TexasInstruments/mspm0_sdk_*",
            "/usr/local/ti/mspm0_sdk_*",
        ]
    return pats


def _sysconfig_patterns() -> list[str]:
    home = Path.home()
    pats = [
        str(home / "ti" / "sysconfig_*"),
        str(home / "ti" / "ccs*" / "ccs" / "utils" / "sysconfig_*"),
        str(home / "ti" / "ccs*" / "ccs" / "sysconfig_*"),
    ]
    for env in ("CCS_ROOT", "CCS_HOME", "TI_CCS_HOME", "TI_CCS_ROOT"):
        root = os.environ.get(env)
        if root:
            pats += [str(Path(root) / "sysconfig_*"),
                     str(Path(root) / "ccs" / "utils" / "sysconfig_*")]
    if os.name == "nt":
        pats += [
            "C:/ti/sysconfig_*",
            "C:/ti/ccs*/ccs/utils/sysconfig_*",
            "C:/ti/ccs*/utils/sysconfig_*",
            "D:/CCS/sysconfig",
            "D:/ti/sysconfig_*",
            str(home / "TexasInstruments" / "sysconfig_*"),
        ]
    else:
        pats += [
            "/opt/ti/sysconfig_*",
            "/usr/local/ti/sysconfig_*",
        ]
    return pats


def detect_sdk(cfg: ProjectConfig, use_explicit: bool = True) -> Detection:
    if use_explicit and cfg.sdk:
        p = _resolve_sdk_dir(Path(cfg.sdk))
        return Detection(p, "手动", [p], _valid_sdk(p))
    env = _first_env(["MSPM0_SDK_ROOT", "MSPM0_SDK_PATH", "MSPM0_SDK_INSTALL_DIR"])
    if env:
        p = _resolve_sdk_dir(Path(env))
        return Detection(p, "环境变量", [p], _valid_sdk(p))
    candidates = _glob_candidates(_sdk_patterns())
    candidates += [_default_sdk()]
    valid = [p for p in candidates if _valid_sdk(p)]
    if valid:
        best = max(valid, key=_version_key)
        return Detection(best, "常见目录", sorted(valid, key=_version_key, reverse=True), True)
    return Detection(_default_sdk(), "默认", candidates, False)


def detect_sysconfig(cfg: ProjectConfig, use_explicit: bool = True) -> Detection:
    if use_explicit and cfg.sysconfig:
        p = _resolve_sysconfig_dir(Path(cfg.sysconfig))
        return Detection(p, "手动", [p], _valid_sysconfig(p))
    env = _first_env(["TI_SYSCONFIG_DIR", "SYSCONFIG_DIR", "SYSCONFIG_ROOT",
                      "TI_SYSCONFIG_PATH", "SYSCONFIG_INSTALL_DIR"])
    if env:
        p = _resolve_sysconfig_dir(Path(env))
        return Detection(p, "环境变量", [p], _valid_sysconfig(p))
    candidates = _glob_candidates(_sysconfig_patterns())
    for exe in ("sysconfig_cli.bat", "sysconfig_cli.cmd", "sysconfig_cli.exe",
                "sysconfig_cli.sh", "sysconfig_cli"):
        found = shutil.which(exe)
        if found:
            candidates.append(Path(found).parent)
    candidates += [_default_sysconfig()]
    valid = [p for p in candidates if _valid_sysconfig(p)]
    if valid:
        best = max(valid, key=_version_key)
        return Detection(best, "常见目录", sorted(valid, key=_version_key, reverse=True), True)
    return Detection(_default_sysconfig(), "默认", candidates, False)


def find_sdk(cfg: ProjectConfig) -> Path:
    return detect_sdk(cfg).path or _default_sdk()


def find_sysconfig(cfg: ProjectConfig) -> Path:
    return detect_sysconfig(cfg).path or _default_sysconfig()


def _shell_path(path: Path) -> str:
    s = str(path).replace("\\", "/")
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`")


def _windows_path(path: Path) -> str:
    s = str(path).replace("/", "\\")
    if re.match(r"^[A-Za-z]:\\", s) or s.startswith("\\\\"):
        return s
    return ""


def mapping(cfg: ProjectConfig) -> dict[str, str]:
    d = cfg.dev
    u = d["uart"]
    sdk_det = detect_sdk(cfg)
    sys_det = detect_sysconfig(cfg)
    sdk_path = sdk_det.path.as_posix() if sdk_det.valid and sdk_det.path else ""
    sys_path = _shell_path(sys_det.path) if sys_det.valid and sys_det.path else ""
    svd_line = ""
    svd_note = "未配置 SVD（可用 --svd 指定）"
    if cfg.svd:
        p = Path(cfg.svd).expanduser().resolve()
        svd_line = f'      "svdFile": {json.dumps(str(p))},'
        svd_note = f"SVD：{p}"
    return {
        "PROJECT": cfg.name,
        "PACKAGE": cfg.package,
        "DEVICE": d["chip"],
        "FAMILY_CLI": d["family_cli"],
        "FAMILY": d["family"],
        "FAMILY_CHIP": d["family_chip"],
        "BASE_CMAKE": d["base_cmake"],
        "STARTUP": d["startup"],
        "SERIES_ASSERT": d["series_assert"],
        "CLOCK": str(d["clock"]),
        "HEAP": str(d["heap"]),
        "JLINK_DEVICE": d["jlink"],
        "SUPPORT_NOTE": d["support"],
        "DEBUG_UART_INST": u["inst"],
        "DEBUG_UART_HANDLER": u["handler"],
        "DEBUG_UART_IRQN": u["irqn"],
        "DEBUG_UART_DMA_CHAN": u["dma_chan"],
        "DEBUG_UART_DMA_TRIGGER": u["dma_trigger"],
        "DEBUG_UART_NAME": u["name"],
        "DEBUG_UART_PERIPHERAL": u["peripheral"],
        "DEBUG_UART_TX": u["tx"],
        "DEBUG_UART_RX": u["rx"],
        "DEBUG_UART_DMA": u["dma"],
        "DEBUG_UART_OBJECT": u["object"],
        "DEBUG_UART_PINS": u["pins"],
        "TEMPLATE_COMMIT": template_commit(),
        "SVD_LINE": svd_line,
        "SVD_NOTE": svd_note,
        "SDK_PATH_JSON": json.dumps(sdk_path),
        "SDK_SHELL": _shell_path(sdk_det.path) if sdk_det.valid and sdk_det.path else "",
        "SYSCONFIG_SHELL": sys_path,
        "SDK_WIN": ((_windows_path(sdk_det.path) if sdk_det.valid and sdk_det.path else "")
                    or "C:\\ti\\mspm0_sdk_2_10_00_04"),
        "SYSCONFIG_WIN": ((_windows_path(sys_det.path) if sys_det.valid and sys_det.path else "")
                          or "D:\\CCS\\sysconfig"),
    }


def render(text: str, mp: dict[str, str], strict: bool = True) -> str:
    for key, value in mp.items():
        text = text.replace("{{" + key + "}}", str(value))
    bad = re.findall(r"\{\{[A-Za-z0-9_]+\}\}", text)
    if bad or (strict and ("{{" in text or "}}" in text)):
        raise GenerationError("render", f"模板存在未替换占位符: {bad}")
    return text


def copy_or_render(src: Path, dst: Path, mp: dict[str, str]) -> None:
    if not src.is_file():
        raise GenerationError("render", f"模板文件不存在: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix == ".in":
        dst.write_text(render(src.read_text(encoding="utf-8"), mp), encoding="utf-8")
    else:
        shutil.copy2(src, dst)
    if dst.suffix == ".sh" or dst.name == "openocd-server":
        dst.chmod(0o755)


# ==============================================================================
# 预检
# ==============================================================================


def _run_capture(cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None,
                 check: bool = False) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, cwd=str(cwd) if cwd else None, text=True,
                              capture_output=True, env=env, check=check)
    except OSError as exc:
        return subprocess.CompletedProcess(cmd, 127, "", str(exc))


def _template_check() -> list[Diagnostic]:
    out: list[Diagnostic] = []
    required = [
        VENDOR / "middlewares/FreeRTOS/tasks.c",
        VENDOR / "tool/JLink_flash.sh",
        VENDOR / "tool/JLink_flash.bat",
        VENDOR / "tool/OpenOCD_flash.sh",
        VENDOR / "tool/OpenOCD_flash.bat",
        VENDOR / "tool/SysConfig_open_and_generate.sh",
        VENDOR / "tool/openocd-server",
        VENDOR / "CMakePresets.json",
        VENDOR / ".clangd",
        VENDOR / ".clang-format",
        VENDOR / ".vscode/tasks.json",
        VENDOR / ".vscode/settings.json",
        VENDOR / "user/board/sysmem.c",
        SCAFFOLD / "CMakeLists.txt.in",
        SCAFFOLD / "CMakePresets.json.in",
        SCAFFOLD / "mspm0_base.cmake.in",
        SCAFFOLD / "README.md.in",
        SCAFFOLD / ".gitignore.in",
        SCAFFOLD / "sysconfig/3519.syscfg.in",
        SCAFFOLD / "sysconfig/3507.syscfg.in",
        SCAFFOLD / "user/board/board_cfg.hpp.in",
        SCAFFOLD / "user/board/board_cfg.cpp.in",
        SCAFFOLD / "user/board/board_irq.hpp.in",
        SCAFFOLD / "user/board/board_irq.cpp.in",
        SCAFFOLD / "user/board/FreeRTOSConfig.h.in",
        SCAFFOLD / "user/module/module_cfg.hpp.in",
        SCAFFOLD / "user/module/module_cfg.cpp.in",
        SCAFFOLD / "user/app/main.cpp.in",
        SCAFFOLD / "user/app/app_task.hpp.in",
        SCAFFOLD / "user/app/app_task.cpp.in",
        SCAFFOLD / "user/app/task/app_tasks.hpp.in",
        SCAFFOLD / "user/docs/README.md.in",
        SCAFFOLD / "user/docs/SysConfig配置说明.md.in",
        SCAFFOLD / ".vscode/launch.json.in",
        SCAFFOLD / "tool/SysConfig_open_and_generate.bat.in",
        SOURCE_JSON,
    ]
    missing = [str(p.relative_to(TOOL_ROOT)) for p in required if not p.is_file()]
    if missing:
        out.append(Diagnostic("error", "template", f"模板缺少文件: {', '.join(missing)}"))
    # 模板来源提示：正式使用建议已提交
    env = os.environ.copy()
    tracked = _run_capture(["git", "ls-files", "--error-unmatch", "templates/new_project/SOURCE.json"],
                           cwd=TOOL_ROOT, env=env)
    if tracked.returncode != 0:
        out.append(Diagnostic("warning", "template-git",
                              "templates/new_project 尚未被本仓库 git 跟踪；正式使用前请提交模板"))
    else:
        dirty = _run_capture(["git", "status", "--porcelain", "--", "templates/new_project"],
                             cwd=TOOL_ROOT, env=env)
        if dirty.stdout.strip():
            out.append(Diagnostic("warning", "template-git",
                                  "templates/new_project 有未提交改动；正式生成建议先提交模板"))
    return out


def preflight(cfg: ProjectConfig) -> list[Diagnostic]:
    out: list[Diagnostic] = []

    if cfg.name and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", cfg.name):
        out.append(Diagnostic("error", "name", f"项目名必须是 C 标识符: {cfg.name!r}", "name"))

    target = cfg.target
    if cfg.target_provided:
        if target.exists():
            if target.is_file():
                out.append(Diagnostic("error", "target", f"目标路径是文件: {target}", "target"))
            elif any(target.iterdir()):
                out.append(Diagnostic("error", "target", f"目标目录非空: {target}", "target"))
        try:
            if target.resolve() == TOOL_ROOT.resolve():
                out.append(Diagnostic("error", "target", "目标目录不能是工具仓库本身", "target"))
        except OSError:
            pass

    sdk_det = detect_sdk(cfg)
    syscfg_det = detect_sysconfig(cfg)
    if not cfg.no_sysconfig:
        sdk = sdk_det.path or _default_sdk()
        if not sdk_det.valid:
            cand = "；候选: " + ", ".join(str(p) for p in sdk_det.candidates[:5]) if sdk_det.candidates else ""
            out.append(Diagnostic("error", "sdk",
                                  f"没找到有效 MSPM0 SDK: {sdk}（来源 {sdk_det.source}）{cand}", "sdk",
                                  "用 --sdk 指定，或把 SDK 放到 ~/ti/mspm0_sdk_* / C:/ti/mspm0_sdk_*"))
        sysdir = syscfg_det.path or _default_sysconfig()
        cli = sysconfig_cli_path(sysdir)
        if not syscfg_det.valid or cli is None:
            cand = "；候选: " + ", ".join(str(p) for p in syscfg_det.candidates[:5]) if syscfg_det.candidates else ""
            out.append(Diagnostic("error", "sysconfig",
                                  f"没找到有效 SysConfig: {syscfg_det.path}（来源 {syscfg_det.source}）{cand}",
                                  "sysconfig",
                                  "用 --sysconfig 指定，或把 SysConfig 放到 ~/ti/sysconfig_* / C:/ti/sysconfig_*"))

    if not cfg.no_build and not cfg.no_sysconfig:
        for exe in ("arm-none-eabi-gcc", "arm-none-eabi-g++", "cmake", "ninja"):
            if shutil.which(exe) is None:
                out.append(Diagnostic("error", "toolchain", f"缺少工具: {exe}"))

    if shutil.which("git") is None:
        out.append(Diagnostic("error", "git", "缺少 git（M0BSP submodule 需要）"))

    out.extend(_template_check())

    if not cfg.m0bsp_url or cfg.m0bsp_url.startswith("-"):
        out.append(Diagnostic("error", "m0bsp", "M0BSP URL 不能为空或以 - 开头", "m0bsp_url"))
    if cfg.m0bsp_ref.startswith("-"):
        out.append(Diagnostic("error", "m0bsp-ref", "M0BSP ref 不能以 - 开头", "m0bsp_ref"))
    if cfg.svd and not Path(cfg.svd).expanduser().is_file():
        out.append(Diagnostic("error", "svd", f"SVD 文件不存在: {cfg.svd}", "svd"))

    if cfg.device == "3507":
        out.append(Diagnostic("warning", "device3507", "3507 仅做编译验证，不宣称实板", "device"))

    if cfg.check and shutil.which("git") is not None and cfg.m0bsp_url:
        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        p = _run_capture(["git", "ls-remote", "--exit-code", cfg.m0bsp_url, "HEAD"], env=env)
        if p.returncode != 0:
            out.append(Diagnostic("warning", "m0bsp-network",
                                  f"无法访问 M0BSP 仓库（{cfg.m0bsp_url}）：{p.stderr.strip()[:200]}",
                                  "m0bsp_url"))

    if cfg.check:
        sdk_state = "OK" if sdk_det.valid else "未找到"
        sys_state = "OK" if syscfg_det.valid else "未找到"
        out.append(Diagnostic("info", "detect-sdk",
                              f"TI SDK: {sdk_det.path}（{sdk_det.source}，{sdk_state}）"))
        out.append(Diagnostic("info", "detect-sysconfig",
                              f"SysConfig: {syscfg_det.path}（{syscfg_det.source}，{sys_state}）"))
        for exe in ("arm-none-eabi-gcc", "arm-none-eabi-g++", "cmake", "ninja", "git"):
            out.append(Diagnostic("info", "detect-tool", f"{exe}: {shutil.which(exe) or '未找到'}"))
    return out


# ==============================================================================
# Git / 生成
# ==============================================================================


class Reporter:
    def phase(self, name: str) -> None:
        pass

    def info(self, message: str) -> None:
        pass

    def warn(self, message: str) -> None:
        pass

    def error(self, message: str) -> None:
        self.warn(message)

    def output(self, line: str) -> None:
        pass


class PrintReporter(Reporter):
    def __init__(self, verbose: bool = False):
        self.verbose = verbose

    def phase(self, name: str) -> None:
        print(f"  ▶ {name}")

    def info(self, message: str) -> None:
        print(f"  {message}")

    def warn(self, message: str) -> None:
        print(f"  ⚠ {message}")

    def error(self, message: str) -> None:
        print(f"  ❌ {message}")

    def output(self, line: str) -> None:
        if self.verbose:
            print(f"    {line}")


def _git_env() -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _run_streaming(cmd: list[str], cwd: Path, reporter: Reporter,
                   log_path: Path | None = None,
                   env: dict[str, str] | None = None) -> tuple[int, str]:
    lines: list[str] = []
    try:
        proc = subprocess.Popen(cmd, cwd=str(cwd), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, env=env)
    except OSError as exc:
        raise GenerationError("run", f"无法执行 {cmd[0]}: {exc}") from exc
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.rstrip("\r\n")
        lines.append(line)
        reporter.output(line)
    rc = proc.wait()
    text = "\n".join(lines)
    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write("$ " + " ".join(cmd) + "\n")
            f.write(text + "\n")
    return rc, text


def ensure_m0bsp_submodule(stage: Path, cfg: ProjectConfig, reporter: Reporter) -> None:
    env = _git_env()
    ref = cfg.m0bsp_ref or default_m0bsp_ref() or "HEAD"
    mw = stage / "middlewares" / "M0BSP"
    if mw.exists():
        raise GenerationError("m0bsp", f"{mw} 已存在；拒绝覆盖")

    rc, out = _run_streaming(["git", "init", "-b", "main"], stage, reporter, env=env)
    if rc != 0:
        rc, out = _run_streaming(["git", "init"], stage, reporter, env=env)
        if rc == 0:
            _run_streaming(["git", "symbolic-ref", "HEAD", "refs/heads/main"], stage, reporter, env=env)
    if rc != 0:
        raise GenerationError("git", "git init 失败", details=out[-1000:])

    reporter.phase(f"git submodule add {cfg.m0bsp_url} middlewares/M0BSP")
    cmd = ["git", "-c", "protocol.file.allow=always", "submodule", "add",
           "--", cfg.m0bsp_url, "middlewares/M0BSP"]
    rc, out = _run_streaming(cmd, stage, reporter, stage / "build" / "git.log", env=env)
    if rc != 0:
        raise GenerationError("m0bsp", f"M0BSP submodule 拉取失败: {cfg.m0bsp_url}",
                              stage / "build" / "git.log", out[-2000:])

    if ref and ref != "HEAD":
        reporter.phase(f"M0BSP checkout {ref}")
        rc, out = _run_streaming(["git", "checkout", ref], mw, reporter,
                                 stage / "build" / "git.log", env=env)
        if rc != 0:
            _run_streaming(["git", "fetch", "--depth", "1", "origin", ref], mw, reporter,
                           stage / "build" / "git.log", env=env)
            rc, out = _run_streaming(["git", "checkout", ref], mw, reporter,
                                     stage / "build" / "git.log", env=env)
        if rc != 0:
            raise GenerationError("m0bsp", f"M0BSP checkout {ref} 失败",
                                  stage / "build" / "git.log", out[-1000:])


def patch_tool(stage: Path, cfg: ProjectConfig, mp: dict[str, str]) -> None:
    tool = stage / "tool"
    if not tool.is_dir():
        raise GenerationError("tool", "模板中缺少 tool/")

    def patch(path: Path, pairs: list[tuple[str, str]]) -> None:
        if not path.is_file():
            return
        text = path.read_text(encoding="utf-8")
        for old, new in pairs:
            text = text.replace(old, new)
        text = render(text, mp, strict=False)
        path.write_text(text, encoding="utf-8")

    project_pairs = [("PROJECT_NAME=\"$(basename \"$PROJECT_DIR\")\"",
                      'PROJECT_NAME="{{PROJECT}}"')]
    patch(tool / "JLink_flash.sh", project_pairs + [
        ("device MSPM0G3519", "device {{JLINK_DEVICE}}"),
        ("MSPM0G3519", "{{DEVICE}}"),
    ])
    patch(tool / "JLink_flash.bat", [
        ('set "PROJECT_NAME=%%~nxi"', 'set "PROJECT_NAME={{PROJECT}}"'),
        ("device MSPM0G3519", "device {{JLINK_DEVICE}}"),
        ("MSPM0G3519", "{{DEVICE}}"),
    ])
    for name in ("OpenOCD_flash.sh", "OpenOCD_flash.bat"):
        patch(tool / name, project_pairs if name.endswith(".sh") else [
            ('set "PROJECT_NAME=%%~nxi"', 'set "PROJECT_NAME={{PROJECT}}"'),
        ])

    sys_pairs = [
        ("SYSCFG=\"$ROOT/sysconfig/MSPM0G3519_CAR.syscfg\"",
         "SYSCFG=\"$ROOT/sysconfig/{{PROJECT}}.syscfg\""),
        ("LOG=\"/tmp/ti_car_sysconfig_gui.log\"", "LOG=\"/tmp/{{PROJECT}}_sysconfig_gui.log\""),
        ("DEVICE=\"MSPM0G3519\"", "DEVICE=\"{{DEVICE}}\""),
        ("PACKAGE=\"LQFP-64(PM)\"", "PACKAGE=\"{{PACKAGE}}\""),
        ("# 本工程固定 3519 / LQFP-64(PM)；换板时同步修改这里和 .syscfg",
         "# 器件：{{DEVICE}} / {{PACKAGE}}；换板时同步修改这里和 .syscfg"),
        ("MSPM0G351X", "{{FAMILY_CLI}}"),
        ("MSPM0G3519_CAR.syscfg", "{{PROJECT}}.syscfg"),
        ("MSPM0G3519", "{{DEVICE}}"),
        ("ti_car", "{{PROJECT}}"),
    ]
    if mp.get("SDK_SHELL"):
        sys_pairs.append(("$HOME/ti/mspm0_sdk_2_10_00_04", mp["SDK_SHELL"]))
    if mp.get("SYSCONFIG_SHELL"):
        sys_pairs.append(("$HOME/ti/sysconfig_1.27.0", mp["SYSCONFIG_SHELL"]))
    patch(tool / "SysConfig_open_and_generate.sh", sys_pairs)
    patch(tool / "openocd-server", [
        ("MSPM0G3519", "{{DEVICE}}"),
    ])
    patch(tool / "README.md", [
        ("工程名、构建类型都不写死", "构建类型不写死；工程名在生成时写入"),
        ("MSPM0G351X.svd", "SVD（可选，--svd 指定）"),
        ("MSPM0G351X", "{{FAMILY_CLI}}"),
        ("MSPM0G3519_CAR.syscfg", "{{PROJECT}}.syscfg"),
        ("MSPM0G3519", "{{DEVICE}}"),
        ("ti_car", "{{PROJECT}}"),
    ])
    readme = tool / "README.md"
    if readme.is_file():
        text = readme.read_text(encoding="utf-8")
        if "SysConfig_open_and_generate.bat" not in text:
            text += "\n\n## Windows\n\n`tool\\SysConfig_open_and_generate.bat` 提供等价的 SysConfig GUI/CLI 生成功能，不依赖 bash。\n"
            readme.write_text(text, encoding="utf-8")
    for p in (tool / "JLink_flash.sh", tool / "OpenOCD_flash.sh",
              tool / "SysConfig_open_and_generate.sh", tool / "openocd-server"):
        if p.is_file():
            p.chmod(0o755)


def patch_vscode_tasks(stage: Path) -> None:
    path = stage / ".vscode" / "tasks.json"
    if not path.is_file():
        raise GenerationError("tool", "模板缺少 .vscode/tasks.json")
    text = path.read_text(encoding="utf-8")
    pairs = [
        (
            '"command": "bash",\n            "args": ["${workspaceFolder}/tool/SysConfig_open_and_generate.sh"],',
            '"command": "bash",\n'
            '            "args": ["${workspaceFolder}/tool/SysConfig_open_and_generate.sh"],\n'
            '            "windows": { "command": "${workspaceFolder}\\\\tool\\\\SysConfig_open_and_generate.bat", "args": [] },',
        ),
        (
            '"command": "bash",\n            "args": ["${workspaceFolder}/tool/SysConfig_open_and_generate.sh", "--gen-only"],',
            '"command": "bash",\n'
            '            "args": ["${workspaceFolder}/tool/SysConfig_open_and_generate.sh", "--gen-only"],\n'
            '            "windows": { "command": "${workspaceFolder}\\\\tool\\\\SysConfig_open_and_generate.bat", "args": ["--gen-only"] },',
        ),
    ]
    for old, new in pairs:
        if old not in text:
            raise GenerationError("tool", "tasks.json 结构与模板不一致，无法注入 Windows SysConfig 任务")
        text = text.replace(old, new, 1)
    path.write_text(text, encoding="utf-8")


def write_scaffold(stage: Path, cfg: ProjectConfig, mp: dict[str, str]) -> None:
    s = SCAFFOLD
    files = [
        (s / "CMakeLists.txt.in", stage / "CMakeLists.txt"),
        (s / "CMakePresets.json.in", stage / "CMakePresets.json"),
        (s / "mspm0_base.cmake.in", stage / cfg.dev["base_cmake"]),
        (s / "README.md.in", stage / "README.md"),
        (s / ".gitignore.in", stage / ".gitignore"),
        (s / "user/board/board_cfg.hpp.in", stage / "user/board/board_cfg.hpp"),
        (s / "user/board/board_cfg.cpp.in", stage / "user/board/board_cfg.cpp"),
        (s / "user/board/board_irq.hpp.in", stage / "user/board/board_irq.hpp"),
        (s / "user/board/board_irq.cpp.in", stage / "user/board/board_irq.cpp"),
        (s / "user/module/module_cfg.hpp.in", stage / "user/module/module_cfg.hpp"),
        (s / "user/module/module_cfg.cpp.in", stage / "user/module/module_cfg.cpp"),
        (s / "user/app/main.cpp.in", stage / "user/app/main.cpp"),
        (s / "user/app/app_task.hpp.in", stage / "user/app/app_task.hpp"),
        (s / "user/app/app_task.cpp.in", stage / "user/app/app_task.cpp"),
        (s / "user/app/task/app_tasks.hpp.in", stage / "user/app/task/app_tasks.hpp"),
        (s / "user/docs/README.md.in", stage / "user/docs/README.md"),
        (s / "user/docs/SysConfig配置说明.md.in", stage / "user/docs/SysConfig配置说明.md"),
        (s / ".vscode/launch.json.in", stage / ".vscode/launch.json"),
        (s / "tool/SysConfig_open_and_generate.bat.in",
         stage / "tool/SysConfig_open_and_generate.bat"),
    ]
    for src, dst in files:
        copy_or_render(src, dst, mp)

    syscfg_src = s / "sysconfig" / f"{cfg.device}.syscfg.in"
    syscfg_dst = stage / "sysconfig" / f"{cfg.name}.syscfg"
    syscfg_dst.parent.mkdir(parents=True, exist_ok=True)
    syscfg_dst.write_text(render(syscfg_src.read_text(encoding="utf-8"), mp), encoding="utf-8")


def write_freertos_config(cfg: ProjectConfig, clock: int) -> None:
    src = SCAFFOLD / "user/board/FreeRTOSConfig.h.in"
    dst = cfg.target / "user/board/FreeRTOSConfig.h"
    text = src.read_text(encoding="utf-8")
    text = text.replace("{{CLOCK}}", str(clock)).replace("{{HEAP}}", str(cfg.dev["heap"]))
    if "{{" in text or "}}" in text:
        raise GenerationError("freertos", "FreeRTOSConfig.h 存在未替换占位符")
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(text, encoding="utf-8")


def run_sysconfig(cfg: ProjectConfig, reporter: Reporter) -> int:
    script = cfg.target / "sysconfig" / f"{cfg.name}.syscfg"
    if not script.is_file():
        raise GenerationError("sysconfig", f"缺少 {script}")
    cli = sysconfig_cli_path(find_sysconfig(cfg))
    sdk = find_sdk(cfg)
    cli_args = ["--product", str(sdk / ".metadata" / "product.json"),
                "--device", cfg.dev["chip"], "--package", cfg.package,
                "--script", str(script), "--output", str(script.parent)]
    if cli is not None and os.name == "nt" and cli.suffix.lower() in (".bat", ".cmd"):
        cmd = ["cmd", "/c", str(cli), *cli_args]
    elif cli is not None:
        cmd = [str(cli), *cli_args]
    else:
        cmd = ["<sysconfig_cli>", *cli_args]
    if cfg.no_sysconfig:
        reporter.info("跳过 SysConfig；手动命令：")
        reporter.info(" ".join(cmd))
        return cfg.dev["clock"]
    if cli is None:
        raise GenerationError("sysconfig", f"没找到 SysConfig CLI: {find_sysconfig(cfg)}")

    reporter.phase("SysConfig")
    rc, out = _run_streaming(cmd, cfg.target, reporter, cfg.target / "build" / "sysconfig.log")
    if rc != 0:
        raise GenerationError("sysconfig", "SysConfig 生成失败",
                              cfg.target / "build" / "sysconfig.log", out[-2000:])
    header = script.parent / "ti_msp_dl_config.h"
    clock = cfg.dev["clock"]
    if header.is_file():
        m = re.search(r"#define\s+CPUCLK_FREQ\s+(\d+)", header.read_text(encoding="utf-8"))
        if m:
            clock = int(m.group(1))
    reporter.info(f"CPUCLK_FREQ = {clock}")
    return clock


def build_project(cfg: ProjectConfig, reporter: Reporter) -> bool:
    if cfg.no_build or cfg.check:
        return False
    if cfg.no_sysconfig:
        reporter.warn("跳过构建：--no-sysconfig 没有生成 ti_msp_dl_config.*")
        return False
    log = cfg.target / "build" / "new_project.log"
    configure = ["cmake", "--preset", cfg.preset]
    sdk_det = detect_sdk(cfg)
    if sdk_det.valid and sdk_det.path:
        configure.append(f"-DMSPM0_SDK_PATH={sdk_det.path.as_posix()}")
    for cmd in (configure, ["cmake", "--build", "--preset", cfg.preset]):
        reporter.phase(" ".join(cmd))
        rc, out = _run_streaming(cmd, cfg.target, reporter, log)
        if rc != 0:
            raise GenerationError("build", "构建失败", log, out[-3000:])
    reporter.info(f"✅ 构建通过，日志: {log}")
    return True


# ==============================================================================
# 生成后校验
# ==============================================================================


def _text_files(root: Path, roots: list[str]) -> list[Path]:
    out: list[Path] = []
    for rel in roots:
        base = root / rel
        if base.is_file():
            out.append(base)
        elif base.is_dir():
            for p in base.rglob("*"):
                rel = p.relative_to(root).as_posix()
                if rel.startswith("middlewares/"):
                    continue
                if p.is_file() and not any(part in {".git", "build", "__pycache__"}
                                           for part in p.parts):
                    out.append(p)
    return out


def validate_generated(cfg: ProjectConfig) -> list[Diagnostic]:
    out: list[Diagnostic] = []
    try:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [Diagnostic("error", "manifest", f"无法读取 layout_manifest.json: {exc}")]

    for rel in manifest.get("dirs", []):
        if not (cfg.target / rel).is_dir():
            out.append(Diagnostic("error", "layout", f"缺少目录: {rel}"))
    for rel in manifest.get("required_files", []):
        rel = rel.replace("<project>", cfg.name).replace("<base_cmake>", cfg.dev["base_cmake"])
        if not (cfg.target / rel).is_file():
            out.append(Diagnostic("error", "layout", f"缺少文件: {rel}"))
    for rel in manifest.get("forbidden_files", []):
        if (cfg.target / rel).exists():
            out.append(Diagnostic("error", "layout", f"不应生成: {rel}"))

    scan_roots = manifest.get("scan_roots", [".", "user", "sysconfig", "tool", ".vscode"])
    forbidden = manifest.get("forbidden_text", [])
    for path in _text_files(cfg.target, scan_roots):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = path.relative_to(cfg.target).as_posix()
        for token in forbidden:
            if token in text:
                # README 允许记录模板来源 ti_car@commit
                if token == "ti_car" and rel == "README.md" and "ti_car@" in text:
                    continue
                out.append(Diagnostic("error", "content", f"{rel} 含禁止内容: {token}"))
                break
        if rel != "README.md":
            for token in manifest.get("device_forbidden", {}).get(cfg.device, []):
                if token in text:
                    out.append(Diagnostic("error", "device", f"{rel} 含错误器件: {token}"))
                    break

    if "{{" in (cfg.target / "CMakeLists.txt").read_text(encoding="utf-8", errors="replace"):
        out.append(Diagnostic("error", "content", "CMakeLists.txt 含未替换占位符"))
    if f"project({cfg.name}" not in (cfg.target / "CMakeLists.txt").read_text(encoding="utf-8"):
        out.append(Diagnostic("error", "content", "CMakeLists.txt 工程名不正确"))

    syscfg = cfg.target / "sysconfig" / f"{cfg.name}.syscfg"
    if syscfg.is_file():
        imports = set(re.findall(r'scripting\.addModule\("([^"]+)"', syscfg.read_text(encoding="utf-8")))
        allowed = {"/ti/driverlib/Board", "/ti/driverlib/SYSCTL", "/ti/driverlib/UART"}
        if imports - allowed:
            out.append(Diagnostic("error", "sysconfig",
                                  f"syscfg 含额外模块: {sorted(imports - allowed)}"))

    app_task = cfg.target / "user/app/app_task.cpp"
    if app_task.is_file():
        text = app_task.read_text(encoding="utf-8")
        if "cpu_monitor_task" not in text:
            out.append(Diagnostic("error", "tasks", "app_task.cpp 没有 cpu_monitor_task"))

    gitmodules = cfg.target / ".gitmodules"
    if not gitmodules.is_file() or "M0BSP" not in gitmodules.read_text(encoding="utf-8"):
        out.append(Diagnostic("error", "m0bsp", ".gitmodules 缺少 M0BSP"))

    for rel in ("tool/JLink_flash.sh", "tool/OpenOCD_flash.sh",
                "tool/SysConfig_open_and_generate.sh", "tool/openocd-server"):
        p = cfg.target / rel
        if p.is_file() and not os.access(p, os.X_OK):
            out.append(Diagnostic("error", "mode", f"{rel} 缺少可执行位"))

    if not cfg.no_sysconfig:
        header = cfg.target / "sysconfig" / "ti_msp_dl_config.h"
        opt = cfg.target / "sysconfig" / "device.opt"
        if not header.is_file() or not opt.is_file():
            out.append(Diagnostic("error", "sysconfig", "缺少 SysConfig 生成物"))
        else:
            h = header.read_text(encoding="utf-8", errors="replace")
            for macro in (cfg.dev["uart"]["inst"], cfg.dev["uart"]["dma_chan"]):
                if macro not in h:
                    out.append(Diagnostic("error", "sysconfig", f"生成头缺少 {macro}"))
            chip_define = f"__{cfg.dev['chip']}__"
            if chip_define not in opt.read_text(encoding="utf-8", errors="replace"):
                out.append(Diagnostic("error", "sysconfig", f"device.opt 缺少 {chip_define}"))
    return out


# ==============================================================================
# 主流程
# ==============================================================================


def generate(cfg: ProjectConfig, reporter: Reporter | None = None) -> GenerationResult:
    rep = reporter or PrintReporter(cfg.verbose)
    diagnostics = preflight(cfg)
    for d in diagnostics:
        if d.severity == "error":
            rep.error(d.message)
        elif d.severity == "warning":
            rep.warn(d.message)
        elif d.severity == "info":
            rep.info(d.message)
    if any(d.severity == "error" for d in diagnostics):
        details = "\n".join(d.message for d in diagnostics if d.severity == "error")
        raise GenerationError("preflight", "预检失败", details=details)

    if cfg.check:
        rep.info("✅ 预检通过（--check 不写盘）")
        return GenerationResult(cfg.target, cfg.device, template_commit(),
                                cfg.target / "build" / "new_project.log", False)

    if cfg.dry_run:
        rep.info(f"Dry-run：目标 {cfg.target}")
        rep.info(f"器件: {cfg.dev['chip']}  任务: 仅 cpu_monitor  外设: 仅 {cfg.dev['uart']['name']}")
        rep.info(f"模板: ti_car@{template_commit()}  M0BSP: {cfg.m0bsp_url} @ {cfg.m0bsp_ref or default_m0bsp_ref()}")
        rep.info(f"SysConfig: {'跳过' if cfg.no_sysconfig else '自动'}  构建: {'跳过' if cfg.no_build else cfg.preset}")
        return GenerationResult(cfg.target, cfg.device, template_commit(),
                                cfg.target / "build" / "new_project.log", False)

    try:
        cfg.target.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=f".{cfg.name}.new-", dir=str(cfg.target.parent)))
    except OSError as exc:
        raise GenerationError("target", f"无法创建目标父目录/临时目录: {exc}") from exc
    moved = False
    try:
        rep.phase("展开模板")
        if not VENDOR.is_dir() or not SCAFFOLD.is_dir():
            raise GenerationError("template", "缺少 templates/new_project/vendor 或 scaffold")
        shutil.copytree(VENDOR, stage, dirs_exist_ok=True)
        mp = mapping(cfg)
        patch_tool(stage, cfg, mp)
        write_scaffold(stage, cfg, mp)
        patch_vscode_tasks(stage)

        ensure_m0bsp_submodule(stage, cfg, rep)

        if cfg.target.exists():
            if any(cfg.target.iterdir()):
                raise GenerationError("target", f"目标目录非空: {cfg.target}")
            cfg.target.rmdir()
        os.replace(stage, cfg.target)
        moved = True

        clock = run_sysconfig(cfg, rep)
        write_freertos_config(cfg, clock)
        built = build_project(cfg, rep)

        rep.phase("校验生成结果")
        errors = validate_generated(cfg)
        for d in errors:
            rep.error(d.message)
        if any(d.severity == "error" for d in errors):
            raise GenerationError("validate", "生成后校验失败",
                                  details="\n".join(d.message for d in errors))

        rep.info(f"模板: ti_car@{template_commit()}")
        rep.info("任务: 仅 M0BSP cpu_monitor_task")
        rep.info(f"外设: 仅调试串口 {cfg.dev['uart']['name']}（{cfg.dev['uart']['pins']}）")
        rep.info(f"下一步: cd {cfg.target} && cmake --preset {cfg.preset} && cmake --build --preset {cfg.preset}")
        return GenerationResult(cfg.target, cfg.device, template_commit(),
                                cfg.target / "build" / "new_project.log", built)
    except GenerationError:
        if not moved and stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
        raise
    except Exception as exc:  # noqa: BLE001
        if not moved and stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
        raise GenerationError("unexpected", str(exc)) from exc


def parse_args(argv: list[str]) -> tuple[argparse.Namespace, ProjectConfig]:
    p = argparse.ArgumentParser(description="new_project_tool —— 生成最小 MSPM0 宿主工程")
    p.add_argument("target", nargs="?")
    p.add_argument("--name")
    p.add_argument("--device", choices=["3519", "3507"], default="3519")
    p.add_argument("--package", default="LQFP-64(PM)")
    p.add_argument("--m0bsp-url", default=DEFAULT_M0BSP_URL)
    p.add_argument("--m0bsp-ref", default="")
    p.add_argument("--sdk", default="")
    p.add_argument("--sysconfig", default="")
    p.add_argument("--preset", default="Debug")
    p.add_argument("--svd", default="")
    p.add_argument("--no-sysconfig", action="store_true")
    p.add_argument("--no-build", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--check", action="store_true")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--tui", action="store_true")
    p.add_argument("--no-tui", action="store_true")
    p.add_argument("--plain", action="store_true")
    p.add_argument("--config", default="")
    p.add_argument("--no-config", action="store_true")
    a = p.parse_args(argv)

    target = Path(normalize_input_path(a.target)) if a.target else Path(".")
    name = a.name or (target.name if a.target else "")
    explicit: set[str] = set()
    if a.target:
        explicit.add("target")
    for opt, key in (("--name", "name"), ("--device", "device"),
                     ("--m0bsp-url", "m0bsp_url"), ("--m0bsp-ref", "m0bsp_ref"),
                     ("--sdk", "sdk"), ("--sysconfig", "sysconfig"),
                     ("--preset", "preset"), ("--svd", "svd")):
        if any(x == opt or x.startswith(opt + "=") for x in argv):
            explicit.add(key)
    if a.no_sysconfig:
        explicit.add("auto_sysconfig")
    if a.no_build:
        explicit.add("auto_build")
    cfg = ProjectConfig(
        target=target,
        name=name,
        device=a.device,
        package=a.package,
        m0bsp_url=a.m0bsp_url,
        m0bsp_ref=a.m0bsp_ref,
        sdk=normalize_input_path(a.sdk),
        sysconfig=normalize_input_path(a.sysconfig),
        preset=a.preset,
        svd=normalize_input_path(a.svd),
        no_sysconfig=a.no_sysconfig,
        no_build=a.no_build,
        dry_run=a.dry_run,
        check=a.check,
        verbose=a.verbose,
        target_provided=bool(a.target),
        explicit=explicit,
    )
    return a, cfg


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    if not argv and sys.stdout.isatty():
        from new_project_tui import run_tui
        return run_tui()

    a, cfg = parse_args(argv)
    if a.tui and not a.no_tui:
        from new_project_tui import run_tui
        return run_tui(cfg, plain=a.plain, use_config=not a.no_config,
                       config_file=a.config)

    if not a.target and not a.check:
        print("需要目标目录，或使用 --check；无参数运行可进入 TUI。")
        return 2

    try:
        generate(cfg)
    except GenerationError as exc:
        print(f"❌ {exc.step}: {exc.message}")
        if exc.details:
            print(exc.details)
        if exc.log_path:
            print(f"日志: {exc.log_path}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
