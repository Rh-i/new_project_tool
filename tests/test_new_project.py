#!/usr/bin/env python3
"""new_project_tool 的离线自测：不跑 SysConfig/构建，不依赖本地 ti_car。"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "new_project.py"
MANIFEST = ROOT / "layout_manifest.json"
sys.path.insert(0, str(ROOT))
import new_project  # noqa: E402


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.com", *args],
                   cwd=str(cwd), check=True, capture_output=True, text=True)


def make_m0bsp_fixture(base: Path) -> str:
    repo = base / "m0bsp_fixture"
    repo.mkdir()
    (repo / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.22)\n"
        "add_library(m0bsp OBJECT probe.cpp)\n"
        "target_include_directories(m0bsp PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})\n",
        encoding="utf-8",
    )
    (repo / "probe.cpp").write_text("int m0bsp_probe() { return 0; }\n", encoding="utf-8")
    _git("init", "-b", "main", cwd=repo)
    _git("add", ".", cwd=repo)
    _git("commit", "-m", "fixture", cwd=repo)
    return repo.as_uri()


class OfflineGenerateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if shutil.which("git") is None:
            raise unittest.SkipTest("git missing")
        cls.tmp = tempfile.TemporaryDirectory(prefix="new-project-test-")
        cls.base = Path(cls.tmp.name)
        cls.m0bsp = make_m0bsp_fixture(cls.base)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def run_script(self, *args: str) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env["TI_CAR_ROOT"] = str(self.base / "does-not-exist")
        return subprocess.run([sys.executable, str(SCRIPT), *args],
                              cwd=str(ROOT), text=True, capture_output=True, env=env)

    def common(self) -> list[str]:
        return ["--m0bsp-url", self.m0bsp, "--m0bsp-ref", "HEAD",
                "--no-sysconfig", "--no-build"]

    def test_dry_run_does_not_write(self) -> None:
        target = self.base / "dry"
        p = self.run_script(str(target), "--name", "dry_car", "--device", "3519",
                            "--dry-run", *self.common())
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse(target.exists())

    def test_invalid_name(self) -> None:
        target = self.base / "bad"
        p = self.run_script(str(target), "--name", "bad-name", "--device", "3519",
                            *self.common())
        self.assertNotEqual(p.returncode, 0)
        self.assertFalse(target.exists())

    def test_non_empty_target(self) -> None:
        target = self.base / "nonempty"
        target.mkdir()
        (target / "keep.txt").write_text("x", encoding="utf-8")
        p = self.run_script(str(target), "--name", "x", "--device", "3519", *self.common())
        self.assertNotEqual(p.returncode, 0)

    def _assert_layout(self, target: Path, name: str, base_cmake: str) -> None:
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        for rel in data["dirs"]:
            self.assertTrue((target / rel).is_dir(), f"missing dir {rel}")
        for rel in data["required_files"]:
            rel = rel.replace("<project>", name).replace("<base_cmake>", base_cmake)
            self.assertTrue((target / rel).is_file(), f"missing file {rel}")
        for rel in data["forbidden_files"]:
            self.assertFalse((target / rel).exists(), f"forbidden file {rel}")
        self.assertTrue((target / ".gitmodules").is_file())
        self.assertIn("M0BSP", (target / ".gitmodules").read_text(encoding="utf-8"))
        self.assertIn("cpu_monitor_task", (target / "user/app/app_task.cpp").read_text(encoding="utf-8"))
        self.assertNotIn("heartbeat_task", (target / "user/app/app_task.cpp").read_text(encoding="utf-8"))
        imports = {
            line.split('"')[1]
            for line in (target / "sysconfig" / f"{name}.syscfg").read_text(encoding="utf-8").splitlines()
            if "scripting.addModule" in line
        }
        self.assertEqual(imports, {"/ti/driverlib/Board", "/ti/driverlib/SYSCTL", "/ti/driverlib/UART"})
        self.assertFalse((target / "user/board/board_config.h").exists())
        self.assertFalse((target / "user/module/input.cpp").exists())
        self.assertTrue(os.access(target / "tool/JLink_flash.sh", os.X_OK))
        self.assertTrue(os.access(target / "tool/openocd-server", os.X_OK))
        presets = json.loads((target / "CMakePresets.json").read_text(encoding="utf-8"))
        base = next(p for p in presets["configurePresets"] if p.get("name") == "base")
        self.assertIn("MSPM0_SDK_PATH", base["cacheVariables"])
        tasks = (target / ".vscode/tasks.json").read_text(encoding="utf-8")
        self.assertIn("SysConfig_open_and_generate.bat", tasks)
        bat = (target / "tool/SysConfig_open_and_generate.bat").read_text(encoding="utf-8")
        self.assertIn("TI_SYSCONFIG_DIR", bat)
        self.assertIn("MSPM0_SDK_ROOT", bat)
        self.assertNotIn("{{", bat)

    def test_generate_3519(self) -> None:
        target = self.base / "car3519"
        p = self.run_script(str(target), "--name", "car3519", "--device", "3519", *self.common())
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self._assert_layout(target, "car3519", "mspm0g351x_base.cmake")
        self.assertIn("UART_7", (target / "sysconfig/car3519.syscfg").read_text(encoding="utf-8"))
        self.assertNotIn("MSPM0G3507", (target / "CMakeLists.txt").read_text(encoding="utf-8"))

    def test_generate_3507(self) -> None:
        target = self.base / "car3507"
        p = self.run_script(str(target), "--name", "car3507", "--device", "3507", *self.common())
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self._assert_layout(target, "car3507", "mspm0g350x_base.cmake")
        self.assertIn("UART_3", (target / "sysconfig/car3507.syscfg").read_text(encoding="utf-8"))
        self.assertIn("startup_mspm0g350x_gcc.c",
                      (target / "mspm0g350x_base.cmake").read_text(encoding="utf-8"))
        self.assertNotIn("MSPM0G3519", (target / "CMakeLists.txt").read_text(encoding="utf-8"))

    def test_check_without_target(self) -> None:
        p = self.run_script("--check", "--no-sysconfig", "--no-build",
                            "--m0bsp-url", self.m0bsp)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    @unittest.skipUnless(shutil.which("clang-format"), "clang-format missing")
    def test_generated_cpp_format(self) -> None:
        target = self.base / "fmt"
        p = self.run_script(str(target), "--name", "fmt", "--device", "3519", *self.common())
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        for f in sorted((target / "user").rglob("*")):
            if f.suffix not in (".cpp", ".hpp", ".h"):
                continue
            fmt = subprocess.run(
                ["clang-format", "--dry-run", "--Werror", "--style=file", str(f)],
                cwd=str(target), text=True, capture_output=True,
            )
            self.assertEqual(fmt.returncode, 0, f"{f}\n{fmt.stderr}")

    def test_template_source(self) -> None:
        src = json.loads((ROOT / "templates/new_project/SOURCE.json").read_text(encoding="utf-8"))
        self.assertEqual(src["source_url"], "https://github.com/Rh-i/ti_car.git")
        self.assertTrue(src["source_commit"].startswith("8dbee34"))
        self.assertTrue(src["m0bsp_commit"].startswith("f053a68"))
        self.assertTrue((ROOT / "templates/new_project/vendor/middlewares/FreeRTOS/tasks.c").is_file())
        self.assertFalse((ROOT / "templates/new_project/vendor/tool/MSPM0G351X.svd").exists())

    def test_scaffold_presets_only_add_sdk_path(self) -> None:
        vendor = json.loads(
            (ROOT / "templates/new_project/vendor/CMakePresets.json").read_text(encoding="utf-8"))
        raw = (ROOT / "templates/new_project/scaffold/CMakePresets.json.in").read_text(encoding="utf-8")
        scaffold = json.loads(raw.replace("{{SDK_PATH_JSON}}", '""'))
        for p in scaffold["configurePresets"]:
            if p.get("name") == "base":
                p["cacheVariables"].pop("MSPM0_SDK_PATH", None)
        self.assertEqual(scaffold, vendor)


class NoLocalCopyTest(unittest.TestCase):
    def test_source_has_no_local_ti_car(self) -> None:
        text = (ROOT / "new_project.py").read_text(encoding="utf-8")
        for token in ("resolve_ti_car", "find_freertos", "find_tool",
                      "setup_m0bsp_copy", "TI_CAR_ROOT", "--ti-car",
                      "--m0bsp-mode", "--freertos-source", "--tool-source"):
            self.assertNotIn(token, text, token)


if __name__ == "__main__":
    unittest.main()
