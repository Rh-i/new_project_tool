#!/usr/bin/env python3
"""TI SDK / SysConfig 自动检测测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import new_project as core  # noqa: E402


def make_sdk(root: Path, version: str) -> Path:
    p = root / f"mspm0_sdk_{version}"
    (p / "source" / "ti" / "driverlib").mkdir(parents=True)
    (p / ".metadata").mkdir(parents=True)
    (p / ".metadata" / "product.json").write_text("{}", encoding="utf-8")
    return p


def make_sysconfig(root: Path, version: str) -> Path:
    p = root / f"sysconfig_{version}"
    p.mkdir(parents=True)
    (p / "sysconfig_cli.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    return p


class DetectTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="detect-")
        self.home = Path(self.tmp.name)
        self.ti = self.home / "ti"
        self.ti.mkdir()
        self.env = mock.patch.dict(os.environ, {"HOME": str(self.home)}, clear=True)
        self.env.start()
        self.cfg = core.ProjectConfig(target=self.home / "proj", name="proj")

    def tearDown(self) -> None:
        self.env.stop()
        self.tmp.cleanup()

    def test_detect_highest_sdk(self) -> None:
        make_sdk(self.ti, "2_10_00_04")
        top = make_sdk(self.ti, "2_11_00_00")
        det = core.detect_sdk(self.cfg)
        self.assertTrue(det.valid)
        self.assertEqual(det.path, top)
        self.assertEqual(det.source, "常见目录")

    def test_detect_sysconfig(self) -> None:
        make_sysconfig(self.ti, "1.27.0")
        det = core.detect_sysconfig(self.cfg)
        self.assertTrue(det.valid)
        self.assertEqual(det.path, self.ti / "sysconfig_1.27.0")

    def test_explicit_parent_resolves_child(self) -> None:
        make_sdk(self.ti, "2_10_00_04")
        self.cfg.sdk = str(self.ti)
        det = core.detect_sdk(self.cfg)
        self.assertTrue(det.valid)
        self.assertEqual(det.path.name, "mspm0_sdk_2_10_00_04")

    def test_sysconfig_cli_file_resolves_parent(self) -> None:
        p = make_sysconfig(self.ti, "1.27.0") / "sysconfig_cli.sh"
        self.cfg.sysconfig = str(p)
        det = core.detect_sysconfig(self.cfg)
        self.assertTrue(det.valid)
        self.assertEqual(det.path, p.parent)

    def test_invalid_explicit(self) -> None:
        self.cfg.sdk = str(self.home / "nope")
        det = core.detect_sdk(self.cfg)
        self.assertFalse(det.valid)
        self.assertEqual(det.source, "手动")


if __name__ == "__main__":
    unittest.main()
