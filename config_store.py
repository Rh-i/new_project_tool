"""TUI 用户配置的本地持久化（JSON 文本，跨平台）。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

VERSION = 1
ENV_OVERRIDE = "NEW_PROJECT_TOOL_CONFIG"


def config_path() -> Path:
    env = os.environ.get(ENV_OVERRIDE)
    if env:
        return Path(env).expanduser()
    if os.name == "nt":
        base = os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Roaming"
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        base = os.environ.get("XDG_CONFIG_HOME")
        root = Path(base) if base else Path.home() / ".config"
    return root / "new_project_tool" / "config.json"


def load(path: Path | None = None) -> dict:
    p = path or config_path()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        try:
            p.replace(p.with_suffix(p.suffix + ".bak"))
        except OSError:
            pass
        return {}
    if not isinstance(data, dict):
        return {}
    if data.get("version") != VERSION:
        return {}
    return data


def save(data: dict, path: Path | None = None) -> Path:
    p = path or config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(data)
    payload["version"] = VERSION
    fd, tmp_name = tempfile.mkstemp(prefix=".config-", suffix=".json", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp_name, p)
    finally:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
    return p
