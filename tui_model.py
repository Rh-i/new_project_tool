"""TUI 的纯数据模型：字段、校验、导航、配置转换。不 import curses。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import new_project as core


TEXT = "text"
PATH = "path"
CHOICE = "choice"
BOOL = "bool"
INFO = "info"
ACTION = "action"


@dataclass
class Field:
    key: str
    label: str
    section: str
    kind: str
    help: str = ""
    choices: tuple[str, ...] = ()
    get: Callable[["FormModel"], str] | None = None
    set: Callable[["FormModel", str], None] | None = None
    validator: Callable[[str], str | None] | None = None


class FormModel:
    def __init__(self, cfg: core.ProjectConfig | None = None,
                 saved: dict | None = None) -> None:
        if cfg is None:
            name = "m0bsp_project"
            cfg = core.ProjectConfig(target=Path.cwd() / name, name=name,
                                     target_provided=False)
        if not cfg.name:
            cfg.name = "m0bsp_project"
        auto_target = not cfg.target_provided
        if auto_target:
            cfg.target = Path.cwd() / cfg.name
            cfg.target_provided = True
        self.cfg = cfg
        self._target_auto = auto_target
        self.auto_sysconfig = not cfg.no_sysconfig
        self.auto_build = not cfg.no_build and self.auto_sysconfig
        self.sdk_source = ""
        self.sysconfig_source = ""
        if saved:
            self.apply_saved(saved)
        self._refresh_detection()
        self.focus = 0
        self.scroll = 0
        self.errors: dict[str, str] = {}
        self.note = ""
        self.config_path = ""
        self.fields = self._build_fields()

    def _refresh_detection(self) -> None:
        if not self.cfg.sdk:
            det = core.detect_sdk(self.cfg, use_explicit=False)
            if det.path:
                self.cfg.sdk = str(det.path)
            self.sdk_source = det.source if det.valid else f"{det.source}（未找到）"
        else:
            det = core.detect_sdk(self.cfg)
            self.sdk_source = "手动" if det.valid else "手动（无效）"
        if not self.cfg.sysconfig:
            det = core.detect_sysconfig(self.cfg, use_explicit=False)
            if det.path:
                self.cfg.sysconfig = str(det.path)
            self.sysconfig_source = det.source if det.valid else f"{det.source}（未找到）"
        else:
            det = core.detect_sysconfig(self.cfg)
            self.sysconfig_source = "手动" if det.valid else "手动（无效）"

    def redetect(self) -> None:
        self.cfg.sdk = ""
        self.cfg.sysconfig = ""
        self._refresh_detection()
        for key, source in (("sdk", self.sdk_source), ("sysconfig", self.sysconfig_source)):
            f = self.by_key(key)
            if f:
                f.help = f"MSPM0 SDK 根目录；来源：{source}" if key == "sdk" else f"SysConfig 安装目录；来源：{source}"
        self.validate_field("sdk")
        self.validate_field("sysconfig")

    def apply_saved(self, data: dict) -> None:
        explicit = self.cfg.explicit

        def s(key: str, default: str = "") -> str:
            v = data.get(key, default)
            return v if isinstance(v, str) else default

        if "name" not in explicit and "target" not in explicit and s("name"):
            self.cfg.name = s("name")
        if "target" not in explicit and "name" not in explicit:
            target_auto = data.get("target_auto")
            if target_auto is True or (target_auto is None and not s("target")):
                self._target_auto = True
                self.cfg.target = Path.cwd() / self.cfg.name
            elif s("target"):
                self.cfg.target = Path(s("target")).expanduser()
                self._target_auto = False
        if "device" not in explicit and s("device") in core.DEVICES:
            self.cfg.device = s("device")
        if "m0bsp_url" not in explicit and s("m0bsp_url"):
            self.cfg.m0bsp_url = s("m0bsp_url")
        if "m0bsp_ref" not in explicit:
            self.cfg.m0bsp_ref = s("m0bsp_ref")
        if "preset" not in explicit and s("preset") in ("Debug", "Release", "RelWithDebInfo"):
            self.cfg.preset = s("preset")
        if "svd" not in explicit and s("svd"):
            self.cfg.svd = s("svd")
        if "auto_sysconfig" not in explicit and isinstance(data.get("auto_sysconfig"), bool):
            self.auto_sysconfig = data["auto_sysconfig"]
        if "auto_build" not in explicit and isinstance(data.get("auto_build"), bool):
            self.auto_build = data["auto_build"] and self.auto_sysconfig
        # 无效的保存路径不直接使用，交给自动检测
        if "sdk" not in explicit:
            sdk = s("sdk")
            sdk_p = Path(sdk).expanduser() if sdk else None
            self.cfg.sdk = sdk if sdk_p and core._valid_sdk(sdk_p) else ""
        if "sysconfig" not in explicit:
            sysconfig = s("sysconfig")
            sys_p = Path(sysconfig).expanduser() if sysconfig else None
            self.cfg.sysconfig = (sysconfig if sys_p and core._valid_sysconfig(sys_p)
                                  else "")

    def save_data(self) -> dict:
        return {
            "name": self.cfg.name,
            "target": str(self.cfg.target),
            "target_auto": self._target_auto,
            "device": self.cfg.device,
            "m0bsp_url": self.cfg.m0bsp_url,
            "m0bsp_ref": self.cfg.m0bsp_ref,
            "preset": self.cfg.preset,
            "auto_sysconfig": self.auto_sysconfig,
            "auto_build": self.auto_build,
            "sdk": self.cfg.sdk,
            "sysconfig": self.cfg.sysconfig,
            "svd": self.cfg.svd,
        }

    # ---- 字段定义 ---------------------------------------------------------
    def _build_fields(self) -> list[Field]:
        def get(attr: str):
            return lambda m: str(getattr(m.cfg, attr))

        def set_(attr: str, after=None):
            def f(m: "FormModel", v: str) -> None:
                setattr(m.cfg, attr, v)
                if after:
                    after(m)
            return f

        def set_name(m: "FormModel", v: str) -> None:
            old = m.cfg.name
            m.cfg.name = v
            if m._target_auto:
                old_default = Path.cwd() / old
                if m.cfg.target == old_default:
                    m.cfg.target = Path.cwd() / v

        def set_target(m: "FormModel", v: str) -> None:
            m.cfg.target = Path(v).expanduser()
            m._target_auto = False

        fields = [
            Field("name", "项目名", "项目", TEXT, "C 标识符",
                  get=lambda m: m.cfg.name, set=set_name, validator=valid_name),
            Field("target", "目标目录", "项目", PATH, "必须为空或不存在；默认随项目名",
                  get=lambda m: str(m.cfg.target), set=set_target, validator=valid_target),
            Field("device", "器件", "项目", CHOICE,
                  "3507 仅编译验证",
                  choices=tuple(core.DEVICES.keys()),
                  get=lambda m: m.cfg.device,
                  set=lambda m, v: setattr(m.cfg, "device", v)),
            Field("m0bsp_url", "M0BSP 仓库", "生成", TEXT,
                  "git URL；生成时通过 submodule 拉取",
                  get=lambda m: m.cfg.m0bsp_url,
                  set=lambda m, v: setattr(m.cfg, "m0bsp_url", v),
                  validator=valid_url),
            Field("m0bsp_ref", "M0BSP 引用", "生成", TEXT,
                  "空=模板记录的 commit；可填 branch/tag/commit",
                  get=lambda m: m.cfg.m0bsp_ref,
                  set=lambda m, v: setattr(m.cfg, "m0bsp_ref", v)),
            Field("preset", "构建预设", "生成", CHOICE,
                  choices=("Debug", "Release", "RelWithDebInfo"),
                  get=lambda m: m.cfg.preset,
                  set=lambda m, v: setattr(m.cfg, "preset", v)),
            Field("auto_sysconfig", "自动 SysConfig", "生成", BOOL,
                  "生成后运行 SysConfig CLI",
                  get=lambda m: "on" if m.auto_sysconfig else "off",
                  set=lambda m, v: m._set_auto_sysconfig(v == "on")),
            Field("auto_build", "自动构建", "生成", BOOL,
                  "SysConfig 关闭时自动关闭",
                  get=lambda m: "on" if m.auto_build else "off",
                  set=lambda m, v: m._set_auto_build(v == "on")),
            Field("sdk", "SDK 路径", "环境", PATH,
                  f"MSPM0 SDK 根目录；来源：{self.sdk_source}",
                  get=lambda m: m.cfg.sdk, set=set_("sdk"), validator=valid_sdk_if_set),
            Field("sysconfig", "SysConfig 路径", "环境", PATH,
                  f"SysConfig 安装目录；来源：{self.sysconfig_source}",
                  get=lambda m: m.cfg.sysconfig, set=set_("sysconfig"),
                  validator=valid_sysconfig_if_set),
            Field("redetect", "[ 重新检测 ]", "环境", ACTION,
                  "重新扫描 TI SDK / SysConfig 常见安装目录"),
            Field("svd", "SVD（可选）", "环境", PATH, "只写 launch.json，不复制",
                  get=lambda m: m.cfg.svd, set=set_("svd"), validator=valid_file_if_set),
            Field("task_info", "任务", "固定策略", INFO,
                  get=lambda m: "仅 M0BSP cpu_monitor_task"),
            Field("periph_info", "外设", "固定策略", INFO,
                  get=lambda m: f"仅调试串口 {m.cfg.dev['uart']['name']}（{m.cfg.dev['uart']['pins']}）"),
            Field("template_info", "模板", "固定策略", INFO,
                  get=lambda m: f"ti_car@{core.template_commit()}（本仓库模板，无本地 ti_car 依赖）"),
            Field("check", "[ 预检 ]", "动作", ACTION, "检查环境/模板，不写盘"),
            Field("generate", "[ 生成 ]", "动作", ACTION, "确认后生成工程"),
            Field("quit", "[ 退出 ]", "动作", ACTION),
        ]
        return fields

    def _set_auto_sysconfig(self, on: bool) -> None:
        self.auto_sysconfig = on
        if not on:
            self.auto_build = False

    def _set_auto_build(self, on: bool) -> None:
        if on and not self.auto_sysconfig:
            self.auto_sysconfig = True
        self.auto_build = on

    # ---- 导航/取值 --------------------------------------------------------
    def value(self, f: Field) -> str:
        if f.kind == INFO and f.get is None and f.key == "task_info":
            return "仅 M0BSP cpu_monitor_task"
        return f.get(self) if f.get else ""

    def sections(self) -> list[str]:
        out: list[str] = []
        for f in self.fields:
            if f.section not in out:
                out.append(f.section)
        return out

    def move(self, delta: int) -> None:
        if not self.fields:
            return
        self.focus = (self.focus + delta) % len(self.fields)

    def toggle(self) -> None:
        f = self.fields[self.focus]
        if f.kind == BOOL:
            f.set(self, "off" if self.value(f) == "on" else "on")
            self.validate_field(f.key)
        elif f.kind == CHOICE:
            self.cycle(1)

    def cycle(self, delta: int) -> None:
        f = self.fields[self.focus]
        if f.kind != CHOICE or not f.choices:
            return
        cur = self.value(f)
        idx = f.choices.index(cur) if cur in f.choices else 0
        f.set(self, f.choices[(idx + delta) % len(f.choices)])
        self.validate_field(f.key)

    def set_text(self, key: str, value: str) -> None:
        f = self.by_key(key)
        if f and f.set:
            if f.kind == PATH:
                value = core.normalize_input_path(value)
            f.set(self, value)
            self.validate_field(key)

    def by_key(self, key: str) -> Field | None:
        return next((f for f in self.fields if f.key == key), None)

    # ---- 校验 -------------------------------------------------------------
    def validate_field(self, key: str) -> str | None:
        f = self.by_key(key)
        if not f:
            return None
        if key in ("sdk", "sysconfig") and not self.auto_sysconfig:
            self.errors.pop(key, None)
            return None
        err = f.validator(self.value(f)) if f.validator else None
        if err:
            self.errors[key] = err
        else:
            self.errors.pop(key, None)
        return err

    def validate_all(self) -> dict[str, str]:
        self.errors.clear()
        for f in self.fields:
            if f.key in ("sdk", "sysconfig") and not self.auto_sysconfig:
                continue
            if f.validator:
                err = f.validator(self.value(f))
                if err:
                    self.errors[f.key] = err
        return dict(self.errors)

    def to_config(self) -> core.ProjectConfig:
        self.validate_all()
        self.cfg.no_sysconfig = not self.auto_sysconfig
        self.cfg.no_build = not self.auto_build
        return self.cfg

    def summary_lines(self) -> list[str]:
        cfg = self.to_config()
        ref = cfg.m0bsp_ref or core.default_m0bsp_ref() or "HEAD"
        return [
            f"项目：{cfg.name}",
            f"目录：{cfg.target}",
            f"器件：{core.DEVICES[cfg.device]['chip']}（{core.DEVICES[cfg.device]['support']}）",
            f"调试串口：{cfg.dev['uart']['name']}（{cfg.dev['uart']['pins']}）",
            f"任务：仅 M0BSP cpu_monitor_task",
            f"M0BSP：{cfg.m0bsp_url} @ {ref}",
            f"TI SDK：{cfg.sdk or '(未找到)'}",
            f"SysConfig：{cfg.sysconfig or '(未找到)'}（{'自动' if self.auto_sysconfig else '跳过'}）",
            f"构建：{'自动' if self.auto_build else '跳过'}",
            f"模板：ti_car@{core.template_commit()}",
        ]


# ==============================================================================
# 校验器
# ==============================================================================


def valid_name(v: str) -> str | None:
    if not v:
        return "项目名不能为空"
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", v):
        return "必须是 C 标识符（字母/下划线开头）"
    return None


def valid_target(v: str) -> str | None:
    if not v.strip():
        return "目标目录不能为空"
    p = Path(v).expanduser()
    try:
        if p.exists():
            if p.is_file():
                return "目标路径是文件"
            if any(p.iterdir()):
                return "目标目录非空"
        if p.resolve() == core.TOOL_ROOT.resolve():
            return "不能是工具仓库本身"
    except OSError as exc:
        return f"路径不可用: {exc}"
    return None


def valid_url(v: str) -> str | None:
    if not v.strip():
        return "M0BSP URL 不能为空"
    if v.startswith("-"):
        return "URL 不能以 - 开头"
    return None


def valid_dir_if_set(v: str) -> str | None:
    if not v.strip():
        return None
    if not Path(core.normalize_input_path(v)).expanduser().is_dir():
        return "目录不存在"
    return None


def valid_sdk_if_set(v: str) -> str | None:
    if not v.strip():
        return None
    p = Path(core.normalize_input_path(v)).expanduser()
    if not p.is_dir():
        return "SDK 目录不存在"
    if not core._valid_sdk(core._resolve_sdk_dir(p)):
        return "不是有效 SDK（缺 source/ti/driverlib 或 .metadata/product.json）"
    return None


def valid_sysconfig_if_set(v: str) -> str | None:
    if not v.strip():
        return None
    p = Path(core.normalize_input_path(v)).expanduser()
    if not p.exists():
        return "SysConfig 目录不存在"
    p = core._resolve_sysconfig_dir(p)
    if core.sysconfig_cli_path(p) is None:
        return "不是有效 SysConfig（缺 sysconfig_cli.sh/.bat）"
    return None


def valid_file_if_set(v: str) -> str | None:
    if not v.strip():
        return None
    if not Path(core.normalize_input_path(v)).expanduser().is_file():
        return "文件不存在"
    return None
