#!/usr/bin/env python3
"""new_project_tool 的终端界面：curses 表单 + 行式 fallback。

字段/校验在 tui_model.py；CJK 宽度在 tui_text.py。
"""

from __future__ import annotations

import locale
import os
import sys
from pathlib import Path

import new_project as core
import tui_model as model
import tui_text as text


# ==============================================================================
# 公共
# ==============================================================================


def _preflight(cfg: core.ProjectConfig) -> list[core.Diagnostic]:
    cfg.check = False  # TUI 内预检不联网；生成时再走完整流程
    return core.preflight(cfg)


def _short_diag(d: core.Diagnostic) -> str:
    icon = {"error": "❌", "warning": "⚠", "info": "ℹ"}.get(d.severity, "•")
    return f"{icon} {d.message}"


def _has_errors(diags: list[core.Diagnostic]) -> bool:
    return any(d.severity == "error" for d in diags)


class PlainReporter(core.Reporter):
    def __init__(self, verbose: bool = False):
        self.verbose = verbose

    def phase(self, name: str) -> None:
        print(f"▶ {name}")

    def info(self, message: str) -> None:
        print(f"  {message}")

    def warn(self, message: str) -> None:
        print(f"  ⚠ {message}")

    def error(self, message: str) -> None:
        print(f"  ❌ {message}")

    def output(self, line: str) -> None:
        if self.verbose and line.strip():
            print(f"    {line}")


# ==============================================================================
# curses
# ==============================================================================


class CursesReporter(core.Reporter):
    def __init__(self, stdscr) -> None:
        self.stdscr = stdscr
        self.lines: list[str] = []

    def phase(self, name: str) -> None:
        self.lines.append(f"▶ {name}")
        self._draw()

    def info(self, message: str) -> None:
        self.lines.append(f"  {message}")
        self._draw()

    def warn(self, message: str) -> None:
        self.lines.append(f"⚠ {message}")
        self._draw()

    def error(self, message: str) -> None:
        self.lines.append(f"❌ {message}")
        self._draw()

    def output(self, line: str) -> None:
        if line.strip():
            self.lines.append(f"    {line}")
            del self.lines[:-200]
            self._draw()

    def _draw(self) -> None:
        h, w = self.stdscr.getmaxyx()
        self.stdscr.erase()
        _put(self.stdscr, 0, 0, "生成中…", _attr("title"), w)
        _put(self.stdscr, 1, 0, "模板来自本仓库 templates/；M0BSP 通过 git submodule 拉取", _attr("dim"), w)
        body = self.lines[-(h - 5):] if h > 5 else self.lines[-1:]
        y = 3
        for line in body:
            _put(self.stdscr, y, 1, line, _attr("normal"), w)
            y += 1
            if y >= h - 2:
                break
        _put(self.stdscr, h - 1, 0, "请稍候…（生成完成后显示结果）", _attr("dim"), w)
        self.stdscr.refresh()


_ATTRS: dict[str, int] = {}


def _init_colors() -> None:
    if os.environ.get("NO_COLOR"):
        return
    try:
        import curses
        if not curses.has_colors():
            return
        curses.start_color()
        try:
            curses.use_default_colors()
        except Exception:
            pass
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        curses.init_pair(2, curses.COLOR_GREEN, -1)
        curses.init_pair(3, curses.COLOR_RED, -1)
        curses.init_pair(4, curses.COLOR_YELLOW, -1)
        import curses as c
        _ATTRS.update({
            "title": c.color_pair(1) | c.A_BOLD,
            "section": c.color_pair(2) | c.A_BOLD,
            "ok": c.color_pair(2),
            "error": c.color_pair(3),
            "warn": c.color_pair(4),
            "selected": c.A_REVERSE | c.A_BOLD,
            "dim": c.A_DIM,
            "normal": c.A_NORMAL,
        })
    except Exception:
        _ATTRS.clear()


def _attr(name: str) -> int:
    import curses
    fallback = {
        "title": curses.A_BOLD,
        "section": curses.A_BOLD,
        "ok": curses.A_NORMAL,
        "error": curses.A_BOLD,
        "warn": curses.A_BOLD,
        "selected": curses.A_REVERSE | curses.A_BOLD,
        "dim": curses.A_DIM,
        "normal": curses.A_NORMAL,
    }
    return _ATTRS.get(name, fallback.get(name, curses.A_NORMAL))


def _put(win, y: int, x: int, s: str, attr: int, width: int) -> None:
    import curses
    if y < 0 or x < 0:
        return
    try:
        h, w = win.getmaxyx()
        if y >= h or x >= w:
            return
        s = text.truncate(s, max(0, w - x))
        if s:
            win.addstr(y, x, s, attr)
    except curses.error:
        pass


def _diag_lines(diags: list[core.Diagnostic]) -> list[str]:
    return [_short_diag(d) for d in diags]


def _draw_form(stdscr, form: model.FormModel) -> None:
    import curses
    h, w = stdscr.getmaxyx()
    stdscr.erase()
    if h < 20 or w < 60:
        _put(stdscr, 0, 0, "终端太小：至少 60x20", _attr("error"), w)
        _put(stdscr, 1, 0, "按 q 退出，或放大窗口", _attr("dim"), w)
        stdscr.refresh()
        return

    _put(stdscr, 0, 0, "new_project_tool — 最小 MSPM0 工程生成器", _attr("title"), w)
    _put(stdscr, 1, 0, f"模板 ti_car@{core.template_commit()}  ·  M0BSP git submodule  ·  无本地 ti_car 依赖",
         _attr("dim"), w)

    rows: list[tuple[str, object]] = []
    for section in form.sections():
        rows.append(("section", section))
        for f in form.fields:
            if f.section == section:
                rows.append(("field", f))

    selected_row = 0
    for i, (kind, obj) in enumerate(rows):
        if kind == "field" and obj is form.fields[form.focus]:
            selected_row = i
            break
    view_h = h - 6
    if selected_row < form.scroll:
        form.scroll = selected_row
    elif selected_row >= form.scroll + view_h:
        form.scroll = selected_row - view_h + 1
    form.scroll = max(0, min(form.scroll, max(0, len(rows) - view_h)))

    label_w = min(22, max(14, w // 3))
    y = 2
    for kind, obj in rows[form.scroll:form.scroll + view_h]:
        if kind == "section":
            _put(stdscr, y, 1, f"─ {obj} ─", _attr("section"), w)
        else:
            f = obj
            selected = f is form.fields[form.focus]
            marker = "▶" if selected else " "
            label = text.pad(f.label, label_w)
            value = form.value(f)
            if f.kind == model.BOOL:
                value = "● 开" if value == "on" else "○ 关"
            elif f.kind == model.CHOICE:
                value = f"< {value} >"
            elif f.kind == model.ACTION:
                value = ""
            err = form.errors.get(f.key)
            line = f"{marker} {label} {value}"
            attr = _attr("selected") if selected else (_attr("error") if err else _attr("normal"))
            _put(stdscr, y, 1, line, attr, w)
            if err and not selected:
                _put(stdscr, y, min(w - 2, 2 + label_w + 1), "!", _attr("error"), w)
        y += 1

    f = form.fields[form.focus]
    detail = form.errors.get(f.key) or f.help or ""
    if f.kind in (model.TEXT, model.PATH) and form.value(f):
        detail = f"{detail}  |  {form.value(f)}" if detail else form.value(f)
    _put(stdscr, h - 3, 0, detail, _attr("error") if form.errors.get(f.key) else _attr("dim"), w)
    if form.note:
        _put(stdscr, h - 2, 0, form.note, _attr("warn"), w)
    _put(stdscr, h - 1, 0,
         "↑↓/j k 移动  Tab 下一个  Enter 编辑/执行  Space 切换  c 预检  g 生成  ? 帮助  q 退出",
         _attr("dim"), w)
    stdscr.refresh()


def _edit(stdscr, form: model.FormModel, f: model.Field) -> None:
    import curses
    h, w = stdscr.getmaxyx()
    buf = form.value(f)
    pos = len(buf)
    view = 0
    curses.curs_set(1)
    try:
        while True:
            prompt = f"{f.label}: "
            avail = max(10, w - len(prompt) - 2)
            if pos < view:
                view = pos
            while text.display_width(buf[view:pos]) > avail - 1:
                view += 1
            shown = text.truncate(buf[view:], avail)
            stdscr.move(h - 2, 0)
            stdscr.clrtoeol()
            _put(stdscr, h - 2, 0, prompt + shown, _attr("normal"), w)
            col = len(prompt) + text.display_width(buf[view:pos])
            stdscr.move(h - 2, min(w - 2, col))
            stdscr.refresh()

            try:
                ch = stdscr.get_wch()
            except curses.error:
                continue
            if ch in ("\n", "\r") or ch == curses.KEY_ENTER:
                form.set_text(f.key, buf)
                return
            if ch == "\x1b":
                return
            if ch in ("\x7f", "\b") or ch == curses.KEY_BACKSPACE:
                if pos > 0:
                    buf = buf[:pos - 1] + buf[pos:]
                    pos -= 1
            elif ch == curses.KEY_DC:
                if pos < len(buf):
                    buf = buf[:pos] + buf[pos + 1:]
            elif ch == curses.KEY_LEFT:
                pos = max(0, pos - 1)
            elif ch == curses.KEY_RIGHT:
                pos = min(len(buf), pos + 1)
            elif ch == curses.KEY_HOME:
                pos = 0
            elif ch == curses.KEY_END:
                pos = len(buf)
            elif ch == "\x15":  # Ctrl-U
                buf = buf[pos:]
                pos = 0
            elif ch == "\x17":  # Ctrl-W
                j = pos
                while j > 0 and buf[j - 1].isspace():
                    j -= 1
                while j > 0 and not buf[j - 1].isspace():
                    j -= 1
                buf = buf[:j] + buf[pos:]
                pos = j
            elif isinstance(ch, str) and ch.isprintable():
                buf = buf[:pos] + ch + buf[pos:]
                pos += len(ch)
    finally:
        curses.curs_set(0)


def _draw_diags(stdscr, title: str, diags: list[core.Diagnostic]) -> None:
    import curses
    h, w = stdscr.getmaxyx()
    stdscr.erase()
    _put(stdscr, 0, 0, title, _attr("title"), w)
    y = 2
    for d in diags:
        attr = _attr("error") if d.severity == "error" else _attr("warn") if d.severity == "warning" else _attr("normal")
        _put(stdscr, y, 1, _short_diag(d), attr, w)
        y += 1
        if y >= h - 2:
            break
    if not diags:
        _put(stdscr, 2, 1, "✅ 没有发现问题", _attr("ok"), w)
    _put(stdscr, h - 1, 0, "Enter 返回", _attr("dim"), w)
    stdscr.refresh()
    while True:
        ch = stdscr.get_wch()
        if ch in ("\n", "\r", "\x1b") or ch == curses.KEY_ENTER:
            return


def _confirm(stdscr, form: model.FormModel, diags: list[core.Diagnostic]) -> bool:
    import curses
    h, w = stdscr.getmaxyx()
    stdscr.erase()
    _put(stdscr, 0, 0, "确认生成", _attr("title"), w)
    y = 2
    for line in form.summary_lines():
        _put(stdscr, y, 1, line, _attr("normal"), w)
        y += 1
    for d in diags:
        if d.severity == "warning":
            _put(stdscr, y, 1, _short_diag(d), _attr("warn"), w)
            y += 1
    _put(stdscr, h - 1, 0, "Enter 开始生成    Esc 返回修改", _attr("dim"), w)
    stdscr.refresh()
    while True:
        ch = stdscr.get_wch()
        if ch in ("\n", "\r") or ch == curses.KEY_ENTER:
            return True
        if ch == "\x1b":
            return False


def _show_result(stdscr, ok: bool, lines: list[str], footer: str) -> bool:
    """返回 True 表示回到表单，False 表示退出。"""
    import curses
    h, w = stdscr.getmaxyx()
    stdscr.erase()
    _put(stdscr, 0, 0, "✅ 生成完成" if ok else "❌ 生成失败",
         _attr("ok") if ok else _attr("error"), w)
    y = 2
    for line in lines:
        _put(stdscr, y, 1, line, _attr("normal"), w)
        y += 1
        if y >= h - 2:
            break
    _put(stdscr, h - 1, 0, footer, _attr("dim"), w)
    stdscr.refresh()
    while True:
        ch = stdscr.get_wch()
        if ch == "q":
            return False
        if ch in ("\n", "\r", "\x1b") or ch == curses.KEY_ENTER:
            return True


def _run_generation(stdscr, form: model.FormModel, cfg: core.ProjectConfig) -> bool:
    rep = CursesReporter(stdscr)
    try:
        res = core.generate(cfg, rep)
        lines = [
            f"目录：{res.target}",
            f"器件：{core.DEVICES[res.device]['chip']}",
            f"模板：ti_car@{res.template_commit}",
            "任务：仅 M0BSP cpu_monitor_task",
            f"构建：{'通过' if res.built else '未执行/跳过'}",
            "",
            "下一步：",
            f"  cd {res.target}",
            f"  cmake --preset {cfg.preset} && cmake --build --preset {cfg.preset}",
        ]
        return _show_result(stdscr, True, lines, "Enter 返回表单    q 退出")
    except core.GenerationError as exc:
        lines = [f"步骤：{exc.step}", f"错误：{exc.message}"]
        if exc.log_path:
            lines.append(f"日志：{exc.log_path}")
        if exc.details:
            lines.append("")
            lines.extend(exc.details.strip().splitlines()[-12:])
        return _show_result(stdscr, False, lines, "Enter 返回表单    q 退出")
    except Exception as exc:  # noqa: BLE001
        return _show_result(stdscr, False, [f"未预期错误：{exc}"], "Enter 返回表单    q 退出")


def _curses_main(stdscr, form: model.FormModel) -> int:
    import curses
    curses.curs_set(0)
    stdscr.keypad(True)
    _init_colors()
    while True:
        try:
            _draw_form(stdscr, form)
            ch = stdscr.get_wch()
        except curses.error:
            continue
        except KeyboardInterrupt:
            return 0

        if ch == curses.KEY_RESIZE:
            continue
        if ch in (curses.KEY_UP, "k"):
            form.move(-1)
        elif ch in (curses.KEY_DOWN, "j"):
            form.move(1)
        elif ch == curses.KEY_NPAGE:
            form.move(5)
        elif ch == curses.KEY_PPAGE:
            form.move(-5)
        elif ch == curses.KEY_HOME:
            form.focus = 0
        elif ch == curses.KEY_END:
            form.focus = len(form.fields) - 1
        elif ch == "\t":
            form.move(1)
        elif ch == curses.KEY_BTAB:
            form.move(-1)
        elif ch == " ":
            form.toggle()
        elif ch in ("\n", "\r") or ch == curses.KEY_ENTER:
            f = form.fields[form.focus]
            if f.kind in (model.TEXT, model.PATH):
                _edit(stdscr, form, f)
            elif f.kind in (model.BOOL, model.CHOICE):
                form.toggle()
            elif f.kind == model.ACTION:
                if f.key == "check":
                    form.note = ""
                    if form.validate_all():
                        form.note = "请先修正标红字段"
                        continue
                    _draw_diags(stdscr, "预检结果", _preflight(form.to_config()))
                elif f.key == "generate":
                    form.note = ""
                    if form.validate_all():
                        form.note = "请先修正标红字段"
                        continue
                    cfg = form.to_config()
                    diags = _preflight(cfg)
                    if _has_errors(diags):
                        _draw_diags(stdscr, "预检失败，无法生成", diags)
                        continue
                    if not _confirm(stdscr, form, diags):
                        continue
                    if not _run_generation(stdscr, form, cfg):
                        return 0
                elif f.key == "quit":
                    return 0
        elif ch == "g":
            form.note = ""
            if form.validate_all():
                form.note = "请先修正标红字段"
                continue
            cfg = form.to_config()
            diags = _preflight(cfg)
            if _has_errors(diags):
                _draw_diags(stdscr, "预检失败，无法生成", diags)
                continue
            if not _confirm(stdscr, form, diags):
                continue
            if not _run_generation(stdscr, form, cfg):
                return 0
        elif ch == "c":
            form.note = ""
            if form.validate_all():
                form.note = "请先修正标红字段"
                continue
            _draw_diags(stdscr, "预检结果", _preflight(form.to_config()))
        elif ch == "?":
            _draw_diags(stdscr, "按键说明", [
                core.Diagnostic("info", "keys", "↑↓/j k：移动；Tab：下一个；Enter：编辑/执行"),
                core.Diagnostic("info", "keys", "Space：切换；c：预检；g：生成；q：退出"),
                core.Diagnostic("info", "keys", "Esc：取消编辑/返回；resize：自动重绘"),
            ])
        elif ch == "q":
            return 0


# ==============================================================================
# 行式 fallback
# ==============================================================================


def _run_plain(form: model.FormModel) -> int:
    while True:
        print("\n=== new_project_tool ===")
        print(f"模板: ti_car@{core.template_commit()}（本仓库模板，无本地 ti_car 依赖）")
        numbered: list[model.Field] = []
        for section in form.sections():
            print(f"\n[{section}]")
            for f in form.fields:
                if f.section != section:
                    continue
                numbered.append(f)
                idx = len(numbered)
                val = form.value(f)
                if f.kind == model.BOOL:
                    val = "开" if val == "on" else "关"
                if f.kind == model.ACTION:
                    print(f" {idx:2}) {f.label}")
                else:
                    print(f" {idx:2}) {f.label:<20} {val}")
        print(" c) 预检    g) 生成    q) 退出")
        try:
            choice = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            return 0
        if choice in ("q", "quit"):
            return 0
        if choice == "c":
            if form.validate_all():
                for k, v in form.errors.items():
                    print(f"  ❌ {k}: {v}")
                continue
            for d in _preflight(form.to_config()):
                print("  " + _short_diag(d))
            continue
        if choice == "g":
            if form.validate_all():
                for k, v in form.errors.items():
                    print(f"  ❌ {k}: {v}")
                continue
            cfg = form.to_config()
            diags = _preflight(cfg)
            if _has_errors(diags):
                for d in diags:
                    print("  " + _short_diag(d))
                continue
            print("\n--- 确认 ---")
            for line in form.summary_lines():
                print("  " + line)
            for d in diags:
                if d.severity == "warning":
                    print("  " + _short_diag(d))
            try:
                if input("生成？[y/N] ").strip().lower() not in ("y", "yes"):
                    continue
            except (EOFError, KeyboardInterrupt):
                return 0
            try:
                res = core.generate(cfg, PlainReporter(cfg.verbose))
            except core.GenerationError as exc:
                print(f"❌ {exc.step}: {exc.message}")
                if exc.log_path:
                    print(f"日志: {exc.log_path}")
                if exc.details:
                    print("\n".join(exc.details.strip().splitlines()[-12:]))
                continue
            print(f"\n✅ 完成：{res.target}")
            print(f"   cd {res.target} && cmake --preset {cfg.preset} && cmake --build --preset {cfg.preset}")
            continue
        if not choice.isdigit():
            continue
        n = int(choice) - 1
        if n < 0 or n >= len(numbered):
            continue
        f = numbered[n]
        if f.kind in (model.TEXT, model.PATH):
            try:
                s = input(f"{f.label} [{form.value(f)}]: ").strip()
            except (EOFError, KeyboardInterrupt):
                return 0
            if s:
                form.set_text(f.key, s)
        elif f.kind in (model.BOOL, model.CHOICE):
            form.focus = form.fields.index(f)
            form.toggle()
        elif f.kind == model.ACTION:
            if f.key == "quit":
                return 0
            if f.key == "check":
                if form.validate_all():
                    for k, v in form.errors.items():
                        print(f"  ❌ {k}: {v}")
                    continue
                for d in _preflight(form.to_config()):
                    print("  " + _short_diag(d))
            elif f.key == "generate":
                print("  请使用 g 生成（带确认）")


def run_tui(cfg: core.ProjectConfig | None = None, plain: bool = False) -> int:
    form = model.FormModel(cfg)
    if plain:
        return _run_plain(form)
    if not (sys.stdin.isatty() and sys.stdout.isatty()) or os.environ.get("TERM") == "dumb":
        print("非交互终端，使用行式菜单。")
        return _run_plain(form)
    try:
        locale.setlocale(locale.LC_ALL, "")
        import curses  # noqa: F401
    except Exception as exc:  # noqa: BLE001
        print(f"curses 不可用（{exc}），使用行式菜单。")
        return _run_plain(form)
    try:
        return int(curses.wrapper(_curses_main, form) or 0)
    except KeyboardInterrupt:
        return 0
    except Exception as exc:  # noqa: BLE001
        # curses 初始化/绘制失败才回退；生成错误已在 UI 内处理。
        print(f"curses 界面异常（{exc}），使用行式菜单。")
        return _run_plain(form)


if __name__ == "__main__":
    raise SystemExit(run_tui())
