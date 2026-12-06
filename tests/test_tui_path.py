#!/usr/bin/env python3
"""路径规范化、补全、目录浏览模型测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tui_path as tp  # noqa: E402


class PathTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="tui-path-")
        self.base = Path(self.tmp.name)
        (self.base / "alpha").mkdir()
        (self.base / "中文 目录").mkdir()
        (self.base / "alpha" / "file.txt").write_text("x", encoding="utf-8")
        (self.base / "disk.svd").write_text("x", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_normalize_quotes_and_vars(self) -> None:
        os.environ["TUI_PATH_TEST"] = str(self.base)
        try:
            self.assertEqual(tp.normalize_path(f'"$TUI_PATH_TEST/alpha"'), str(self.base / "alpha"))
        finally:
            os.environ.pop("TUI_PATH_TEST", None)
        self.assertEqual(tp.normalize_path("'~/x'"), str(Path.home() / "x"))

    def test_complete_dirs(self) -> None:
        out = tp.complete_path(str(self.base / "a"), want_dir=True)
        self.assertTrue(any(p.endswith("alpha/") for p in out))
        self.assertFalse(any(p.endswith("file.txt") for p in out))

    def test_complete_files(self) -> None:
        out = tp.complete_path(str(self.base / "d"), want_dir=False)
        self.assertTrue(any(p.endswith("disk.svd") for p in out))

    def test_common_prefix(self) -> None:
        a = str(self.base / "alpha")
        b = str(self.base / "alto")
        self.assertTrue(tp.common_prefix([a, b]).endswith(os.sep))

    def test_browser(self) -> None:
        b = tp.DirectoryBrowser(self.base, want_file=True)
        self.assertTrue(b.entries)
        b.move(1)
        self.assertIsNotNone(b.current())
        b.parent()


if __name__ == "__main__":
    unittest.main()
