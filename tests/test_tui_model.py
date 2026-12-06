#!/usr/bin/env python3
"""TUI 纯模型测试：不依赖终端。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import tui_model as model  # noqa: E402


class FormModelTest(unittest.TestCase):
    def test_fields_and_config(self) -> None:
        m = model.FormModel()
        self.assertIn("name", [f.key for f in m.fields])
        self.assertIn("m0bsp_url", [f.key for f in m.fields])
        cfg = m.to_config()
        self.assertFalse(cfg.no_sysconfig)
        self.assertFalse(cfg.no_build)
        self.assertEqual(cfg.device, "3519")

    def test_invalid_name(self) -> None:
        m = model.FormModel()
        m.set_text("name", "bad-name")
        self.assertIn("name", m.validate_all())

    def test_target_non_empty(self) -> None:
        m = model.FormModel()
        m.set_text("target", str(ROOT))
        self.assertIn("target", m.validate_all())

    def test_sysconfig_off_disables_build(self) -> None:
        m = model.FormModel()
        f = m.by_key("auto_sysconfig")
        f.set(m, "off")
        self.assertFalse(m.auto_sysconfig)
        self.assertFalse(m.auto_build)

    def test_device_cycle_and_summary(self) -> None:
        m = model.FormModel()
        m.focus = [f.key for f in m.fields].index("device")
        m.cycle(1)
        self.assertEqual(m.cfg.device, "3507")
        text = "\n".join(m.summary_lines())
        self.assertIn("MSPM0G3507", text)
        self.assertIn("仅编译验证", text)

    def test_m0bsp_ref_default_in_summary(self) -> None:
        m = model.FormModel()
        text = "\n".join(m.summary_lines())
        self.assertIn("M0BSP", text)
        self.assertIn("@", text)

    def test_saved_preferences(self) -> None:
        m = model.FormModel(saved={
            "name": "saved",
            "target": "/tmp/saved_project",
            "device": "3507",
            "auto_sysconfig": False,
            "auto_build": True,
            "sdk": "/definitely/not/an/sdk",
            "sysconfig": "/definitely/not/sysconfig",
        })
        self.assertEqual(m.cfg.name, "saved")
        self.assertEqual(m.cfg.device, "3507")
        self.assertFalse(m.auto_sysconfig)
        self.assertFalse(m.auto_build)
        self.assertNotEqual(m.cfg.sdk, "/definitely/not/an/sdk")
        self.assertEqual(m.save_data()["name"], "saved")


if __name__ == "__main__":
    unittest.main()
