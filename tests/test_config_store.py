#!/usr/bin/env python3
"""TUI 配置持久化测试。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import config_store  # noqa: E402


class ConfigStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="tui-cfg-")
        self.path = Path(self.tmp.name) / "config.json"
        self.env = mock.patch.dict(os.environ, {
            config_store.ENV_OVERRIDE: str(self.path),
            "XDG_CONFIG_HOME": self.tmp.name,
        })
        self.env.start()

    def tearDown(self) -> None:
        self.env.stop()
        self.tmp.cleanup()

    def test_round_trip(self) -> None:
        data = {"name": "demo", "sdk": "/tmp/sdk", "auto_build": False}
        config_store.save(data)
        loaded = config_store.load()
        self.assertEqual(loaded["name"], "demo")
        self.assertEqual(loaded["sdk"], "/tmp/sdk")
        self.assertFalse(loaded["auto_build"])
        self.assertTrue(self.path.is_file())

    def test_missing(self) -> None:
        self.assertEqual(config_store.load(), {})

    def test_corrupt(self) -> None:
        self.path.write_text("{not json", encoding="utf-8")
        self.assertEqual(config_store.load(), {})
        self.assertTrue(Path(str(self.path) + ".bak").is_file())

    def test_wrong_version(self) -> None:
        self.path.write_text(json.dumps({"version": 999, "name": "x"}), encoding="utf-8")
        self.assertEqual(config_store.load(), {})

    def test_path_override(self) -> None:
        self.assertEqual(config_store.config_path(), self.path)


if __name__ == "__main__":
    unittest.main()
