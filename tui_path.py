"""路径规范化、补全与目录浏览模型（不依赖 curses）。"""

from __future__ import annotations

import os
from pathlib import Path


def normalize_path(text: str) -> str:
    s = (text or "").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        s = s[1:-1]
    s = os.path.expandvars(os.path.expanduser(s))
    return s


def _candidate_text(p: Path) -> str:
    s = str(p)
    if p.is_dir() and not s.endswith(("/", "\\")):
        s += "/"
    return s


def _search_parts(text: str) -> tuple[Path, str]:
    s = normalize_path(text)
    if not s:
        return Path.cwd(), ""
    p = Path(s)
    if s.endswith(("/", "\\")) or p.is_dir():
        return p, ""
    return p.parent if str(p.parent) else Path.cwd(), p.name


def complete_path(text: str, want_dir: bool = True,
                  extra: list[Path] | None = None) -> list[str]:
    search, prefix = _search_parts(text)
    out: dict[str, bool] = {}

    if not search.is_dir() and extra:
        for p in extra:
            name = p.name
            if (name.lower().startswith(prefix.lower()) if os.name == "nt"
                    else name.startswith(prefix)):
                out[_candidate_text(p)] = p.is_dir()
    else:
        try:
            entries = list(search.iterdir())
        except OSError:
            entries = []
        for p in entries:
            if p.name.startswith(".") and not prefix.startswith("."):
                continue
            if want_dir and not p.is_dir():
                continue
            if not prefix or (p.name.lower().startswith(prefix.lower()) if os.name == "nt"
                              else p.name.startswith(prefix)):
                out[_candidate_text(p)] = p.is_dir()

    for p in extra or []:
        name = p.name
        if prefix and not (name.lower().startswith(prefix.lower()) if os.name == "nt"
                           else name.startswith(prefix)):
            continue
        out[_candidate_text(p)] = p.is_dir()

    def key(s: str) -> tuple[int, str]:
        return (0 if out[s] else 1, s.lower() if os.name == "nt" else s)

    return sorted(out, key=key)[:50]


def common_prefix(candidates: list[str]) -> str:
    if not candidates:
        return ""
    if len(candidates) == 1:
        return candidates[0]
    prefix = os.path.commonprefix(candidates)
    # 不把路径截断在半截名字里；保留到最后一个分隔符
    if prefix and not prefix.endswith(("/", "\\")):
        cut = max(prefix.rfind("/"), prefix.rfind("\\"))
        if cut >= 0:
            prefix = prefix[:cut + 1]
    return prefix


class DirectoryBrowser:
    """简单目录浏览器模型：TUI 只负责画，这里负责导航。"""

    def __init__(self, start: Path, want_file: bool = False) -> None:
        p = Path(normalize_path(str(start))).expanduser()
        if p.is_file():
            p = p.parent
        self.path = p if p.is_dir() else Path.cwd()
        self.want_file = want_file
        self.entries: list[Path] = []
        self.index = 0
        self.refresh()

    def refresh(self) -> None:
        items: list[Path] = []
        try:
            items = sorted(self.path.iterdir(),
                           key=lambda x: (not x.is_dir(), x.name.lower()))
        except OSError:
            items = []
        self.entries = [p for p in items
                        if not p.name.startswith(".") and (p.is_dir() or self.want_file)]
        self.index = min(self.index, max(0, len(self.entries) - 1))

    def move(self, delta: int) -> None:
        if self.entries:
            self.index = (self.index + delta) % len(self.entries)

    def current(self) -> Path:
        return self.entries[self.index] if self.entries else self.path

    def enter(self) -> Path | None:
        p = self.current()
        if p.is_dir():
            self.path = p
            self.index = 0
            self.refresh()
            return None
        return p

    def select(self) -> Path:
        p = self.current()
        return p if (p.is_dir() or self.want_file) else self.path

    def parent(self) -> None:
        self.path = self.path.parent
        self.index = 0
        self.refresh()
