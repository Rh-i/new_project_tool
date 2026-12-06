#!/usr/bin/env python3
"""CJK 终端宽度测试。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tui_text as text  # noqa: E402


class TextWidthTest(unittest.TestCase):
    def test_cjk_width(self) -> None:
        self.assertEqual(text.display_width("abc"), 3)
        self.assertEqual(text.display_width("项目"), 4)
        self.assertEqual(text.display_width("a项b"), 4)

    def test_truncate_keeps_width(self) -> None:
        for s in ("abcdef", "项目名称", "a项目b名称"):
            for width in (1, 2, 3, 4, 5, 8):
                out = text.truncate(s, width)
                self.assertLessEqual(text.display_width(out), width)

    def test_pad(self) -> None:
        self.assertEqual(text.display_width(text.pad("项目", 10)), 10)

    def test_edit_layout_cjk_prompt(self) -> None:
        prompt = "目标目录: "
        buf = "/home/user/文档/very/long/path/with/中文/and/more"
        for width in (24, 40, 80, 120):
            for pos in (0, len(buf) // 2, len(buf)):
                view, shown, col = text.edit_layout(prompt, buf, pos, width)
                self.assertLessEqual(col, width - 1)
                self.assertEqual(
                    col,
                    min(width - 1, text.display_width(prompt) + text.display_width(buf[view:pos])),
                )
                self.assertLessEqual(
                    text.display_width(prompt) + text.display_width(shown), width - 1)

    def test_edit_layout_no_wide_split(self) -> None:
        _, shown, col = text.edit_layout("路径: ", "项目名称很长", 6, 12)
        self.assertLessEqual(text.display_width("路径: ") + text.display_width(shown), 11)
        self.assertLessEqual(col, 11)


if __name__ == "__main__":
    unittest.main()
