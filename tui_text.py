"""终端显示宽度工具：CJK/全角字符按 2 列计算。"""

from __future__ import annotations

import unicodedata


def char_width(ch: str) -> int:
    if not ch:
        return 0
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def display_width(text: str) -> int:
    return sum(char_width(ch) for ch in text)


def truncate(text: str, width: int, ellipsis: str = "…") -> str:
    if width <= 0:
        return ""
    if display_width(text) <= width:
        return text
    limit = width - display_width(ellipsis)
    if limit <= 0:
        return ellipsis[:width]
    out: list[str] = []
    used = 0
    for ch in text:
        w = char_width(ch)
        if used + w > limit:
            break
        out.append(ch)
        used += w
    return "".join(out) + ellipsis


def pad(text: str, width: int) -> str:
    text = truncate(text, width)
    return text + " " * max(0, width - display_width(text))


def edit_layout(prompt: str, buf: str, pos: int, width: int) -> tuple[int, str, int]:
    """单行编辑器的显示布局。

    返回 (view, shown, cursor_col)。prompt/buf 的列宽按终端显示宽度计算，
    避免 CJK 标签把光标推到错误位置。
    """
    prompt_w = display_width(prompt)
    avail = max(1, width - prompt_w - 1)
    pos = max(0, min(pos, len(buf)))
    view = 0
    while view < pos and display_width(buf[view:pos]) > avail:
        view += 1
    shown = truncate(buf[view:], avail)
    col = prompt_w + display_width(buf[view:pos])
    col = max(0, min(width - 1, col))
    return view, shown, col
