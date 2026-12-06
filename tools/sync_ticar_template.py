#!/usr/bin/env python3
"""Refresh the minimal ticar-derived template from the REMOTE ti_car repo.

This is a developer tool. It never reads a local ti_car checkout.
It clones https://github.com/Rh-i/ti_car.git into a temp dir and copies only
the whitelisted "vendor" assets into templates/new_project/vendor/.

Usage:
    python3 tools/sync_ticar_template.py --check
    python3 tools/sync_ticar_template.py --write
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

TOOL_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_ROOT = TOOL_ROOT / "templates" / "new_project"
VENDOR = TEMPLATE_ROOT / "vendor"
SOURCE = TEMPLATE_ROOT / "SOURCE.json"

DEFAULT_URL = "https://github.com/Rh-i/ti_car.git"
DEFAULT_REF = "main"

# ticar path -> template-relative path under vendor/
FILES = {
    "CMakePresets.json": "CMakePresets.json",
    ".clang-format": ".clang-format",
    ".clangd": ".clangd",
    ".vscode/tasks.json": ".vscode/tasks.json",
    ".vscode/settings.json": ".vscode/settings.json",
    "user/board/sysmem.c": "user/board/sysmem.c",
}

DIRS = {
    "middlewares/FreeRTOS": "middlewares/FreeRTOS",
    "tool": "tool",
}

EXCLUDE_SUFFIXES = {".svd", ".log"}
EXCLUDE_NAMES = {".git", "build", "__pycache__", ".venv", "example", ".agents"}


def _run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    env = None
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        text=True,
        capture_output=True,
        env=env,
    )
    if proc.returncode != 0:
        raise SystemExit(f"command failed: {' '.join(cmd)}\n{proc.stderr.strip()}")
    return proc


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _ignore(dirname: str, names: list[str]) -> set[str]:
    out: set[str] = set()
    for n in names:
        p = Path(dirname) / n
        if n in EXCLUDE_NAMES or p.suffix.lower() in EXCLUDE_SUFFIXES:
            out.add(n)
    return out


def _copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def _copy_dir(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=_ignore)


def _vendor_files(root: Path) -> list[Path]:
    out: list[Path] = []
    for rel in FILES:
        p = root / rel
        if p.is_file():
            out.append(p)
    for rel in DIRS:
        p = root / rel
        if p.is_dir():
            for f in p.rglob("*"):
                if f.is_file() and not _ignore(str(f.parent), [f.name]):
                    out.append(f)
    return sorted(out)


def _expected_hashes(root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for src in _vendor_files(root):
        rel = src.relative_to(root).as_posix()
        # Map ticar path to vendor path.
        vend = rel
        if rel.startswith("middlewares/FreeRTOS/"):
            pass
        elif rel.startswith("tool/"):
            pass
        elif rel == "user/board/sysmem.c":
            pass
        result[vend] = _sha256(src)
    return result


def _current_hashes() -> dict[str, str]:
    result: dict[str, str] = {}
    if not VENDOR.is_dir():
        return result
    for f in sorted(VENDOR.rglob("*")):
        if f.is_file():
            result[f.relative_to(VENDOR).as_posix()] = _sha256(f)
    return result


def _clone(url: str, ref: str, dest: Path) -> str:
    _run(["git", "clone", "--depth", "1", "--branch", ref, "--single-branch",
          "--no-tags", "--", url, str(dest)])
    return _run(["git", "rev-parse", "HEAD"], cwd=dest).stdout.strip()


def _m0bsp_commit(root: Path) -> str:
    out = _run(["git", "ls-tree", "HEAD", "middlewares/M0BSP"], cwd=root).stdout.strip()
    # format: 160000 commit <sha>\tmiddlewares/M0BSP
    parts = out.split()
    return parts[2] if len(parts) >= 3 else ""


def _write_source(commit: str, m0bsp: str, hashes: dict[str, str], url: str, ref: str) -> None:
    data = {
        "source_url": url,
        "source_ref": ref,
        "source_commit": commit,
        "extracted_at": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "m0bsp_url": "https://github.com/Rh-i/M0BSP.git",
        "m0bsp_commit": m0bsp,
        "vendored": sorted(hashes),
        "vendored_sha256": hashes,
        "curated": [
            "scaffold/CMakeLists.txt.in",
            "scaffold/CMakePresets.json.in",
            "scaffold/mspm0_base.cmake.in",
            "scaffold/README.md.in",
            "scaffold/.gitignore.in",
            "scaffold/.vscode/launch.json.in",
            "scaffold/sysconfig/3519.syscfg.in",
            "scaffold/sysconfig/3507.syscfg.in",
            "scaffold/user/board/board_cfg.hpp.in",
            "scaffold/user/board/board_cfg.cpp.in",
            "scaffold/user/board/board_irq.hpp.in",
            "scaffold/user/board/board_irq.cpp.in",
            "scaffold/user/board/FreeRTOSConfig.h.in",
            "scaffold/user/module/module_cfg.hpp.in",
            "scaffold/user/module/module_cfg.cpp.in",
            "scaffold/user/app/main.cpp.in",
            "scaffold/user/app/app_task.hpp.in",
            "scaffold/user/app/app_task.cpp.in",
            "scaffold/user/app/task/app_tasks.hpp.in",
            "scaffold/user/docs/README.md.in",
            "scaffold/user/docs/SysConfig配置说明.md.in",
            "scaffold/tool/SysConfig_open_and_generate.bat.in",
        ],
        "excluded": [
            "tool/MSPM0G351X.svd",
            "middlewares/M0BSP",
            "sysconfig/MSPM0G3519_CAR.syscfg + generated outputs",
            "user/app/task/{heartbeat_task,input_task,oled_task,boot_tune}.cpp",
            "user/module/input.*",
        ],
        "notes": "SVD 未纳入；3507 只做编译验证；vendor/ 只由本脚本覆盖",
    }
    SOURCE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="从远程 ti_car 刷新最小模板 vendor/")
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--ref", default=DEFAULT_REF)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="只比对，不写模板")
    g.add_argument("--write", action="store_true", help="写入 vendor/ 与 SOURCE.json")
    a = ap.parse_args(argv)

    if not a.check and not a.write:
        a.check = True

    with tempfile.TemporaryDirectory(prefix="ticar-template-") as td:
        root = Path(td) / "ti_car"
        commit = _clone(a.url, a.ref, root)
        m0bsp = _m0bsp_commit(root)
        expected = _expected_hashes(root)
        current = _current_hashes()

        print(f"source : {a.url}")
        print(f"ref    : {a.ref}")
        print(f"commit : {commit}")
        print(f"m0bsp  : {m0bsp or '(not found)'}")
        print(f"files  : {len(expected)} expected, {len(current)} in vendor/")

        if a.check:
            missing = sorted(set(expected) - set(current))
            extra = sorted(set(current) - set(expected))
            changed = sorted(k for k in set(expected) & set(current) if expected[k] != current[k])
            source_drift: list[str] = []
            try:
                src = json.loads(SOURCE.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                src = {}
            if src.get("source_commit") != commit:
                source_drift.append(f"source_commit: {src.get('source_commit')} != {commit}")
            if src.get("m0bsp_commit") != m0bsp:
                source_drift.append(f"m0bsp_commit: {src.get('m0bsp_commit')} != {m0bsp}")
            for rel in src.get("curated", []):
                if not (TEMPLATE_ROOT / rel).is_file():
                    source_drift.append(f"curated missing: {rel}")
            if missing or extra or changed or source_drift:
                print("DRIFT:")
                for k in missing[:20]:
                    print(f"  missing: {k}")
                for k in extra[:20]:
                    print(f"  extra  : {k}")
                for k in changed[:20]:
                    print(f"  changed: {k}")
                for k in source_drift[:20]:
                    print(f"  source : {k}")
                return 1
            print("OK: vendor/ and SOURCE.json match the remote ticar commit")
            return 0

        VENDOR.mkdir(parents=True, exist_ok=True)
        for rel, dst_rel in FILES.items():
            src = root / rel
            if src.is_file():
                _copy_file(src, VENDOR / dst_rel)
            else:
                print(f"WARN: missing {rel}")
        for rel, dst_rel in DIRS.items():
            src = root / rel
            if src.is_dir():
                _copy_dir(src, VENDOR / dst_rel)
            else:
                print(f"WARN: missing {rel}")

        actual = _current_hashes()
        _write_source(commit, m0bsp, actual, a.url, a.ref)
        print(f"wrote {len(actual)} files to {VENDOR}")
        print(f"wrote {SOURCE}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
