import importlib.util
import subprocess
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, call, patch

import yaml

from voxflow import config


script = Path(__file__).resolve().parents[1] / "setup" / "dependencies.py"
spec = importlib.util.spec_from_file_location("bootstrap", script)
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.packages = self.folder / "site-packages"
        self.packages.mkdir()
        self.config = self.folder / "config.yaml"
        self.ready = self.folder / "ready"
        self.requirements = self.folder / "requirements.txt"
        self.requirements.write_text("numpy\n", encoding="utf8")
        stack.enter_context(patch.object(config, "CONFIG_PATH", self.config))
        stack.enter_context(patch.object(bootstrap.sysconfig, "get_path", return_value=str(self.packages)))
        stack.enter_context(patch.object(bootstrap.sys, "path", list(bootstrap.sys.path)))
        stack.enter_context(patch("builtins.print"))
        self.installed = {"pip"}
        stack.enter_context(patch.object(bootstrap.importlib.util, "find_spec", side_effect=self.installed.__contains__))
        self.install = Mock()
        self.wheels = Mock()
        self.device = Mock(return_value="cpu")
        self.detect = Mock(return_value="cu126")
        self.run = Mock()
        stack.enter_context(patch.multiple(
            bootstrap, READY=self.ready, REQUIREMENTS=self.requirements, install=self.install,
            install_torch=self.wheels, torch_device=self.device, detect_wheel=self.detect,
            python=self.run,
        ))

    def test_driver_and_architecture(self):
        for driver, capability, wheel in (
            (12060, 86, "cu126"), (13000, 120, "cu128"),
            (12060, 120, "cpu"), (12040, 86, "cpu"), (13000, 61, "cpu")
        ):
            with self.subTest(driver=driver, capability=capability):
                self.assertEqual(bootstrap.select_wheel(driver, capability), wheel)

    def test_gpu_download_failure_uses_cpu_and_records_device(self):
        self.wheels.side_effect = [subprocess.CalledProcessError(1, "pip"), None]
        bootstrap.prepare(False)
        self.assertEqual([call("cu126"), call("cpu")], self.wheels.call_args_list)
        self.assertEqual("cpu", yaml.safe_load(self.config.read_text(encoding="utf8"))["device"])
        self.assertTrue(bootstrap.ready())

    def test_gpu_runtime_failure_uses_cpu(self):
        self.device.side_effect = [None, "cpu"]
        bootstrap.prepare(False)
        self.assertEqual([call("cu126"), call("cpu")], self.wheels.call_args_list)
        self.assertTrue(bootstrap.ready())

    def test_ready_launch_skips_install_and_detects_environment_changes(self):
        bootstrap.prepare(True)
        bootstrap.prepare(True)
        self.wheels.assert_called_once_with("cpu")
        self.install.assert_called_once()
        self.detect.assert_not_called()
        (self.packages / "__pycache__").mkdir()
        self.assertTrue(bootstrap.ready())
        (self.packages / "example").mkdir()
        self.assertFalse(bootstrap.ready())
        self.ready.write_text(bootstrap.environment_key(), encoding="ascii")
        self.requirements.write_text("numpy\nnewpkg\n", encoding="utf8")
        self.assertFalse(bootstrap.ready())

    def test_existing_environment_keeps_user_config_and_torch(self):
        self.installed.update(("torch", "torchaudio"))
        original = "hotkey: ctrl+caps_lock\ndevice: cuda\n"
        self.config.write_text(original, encoding="utf8")
        bootstrap.prepare(False)
        self.wheels.assert_not_called()
        self.detect.assert_not_called()
        self.assertEqual(original, self.config.read_text(encoding="utf8"))

    def test_failed_install_does_not_mark_environment_ready(self):
        self.install.side_effect = [subprocess.CalledProcessError(1, "pip"), None]
        with self.assertRaises(subprocess.CalledProcessError):
            bootstrap.prepare(True)
        self.assertFalse(self.ready.exists())
        self.assertFalse(self.config.exists())
        self.installed.update(("torch", "torchaudio"))
        bootstrap.prepare(True)
        self.wheels.assert_called_once_with("cpu")
        self.assertTrue(bootstrap.ready())

    def test_refuses_install_outside_project_venv(self):
        with patch.object(bootstrap, "VENV", self.folder / "wrong"):
            self.assertNotEqual(bootstrap.main(), 0)
        self.install.assert_not_called()
        self.wheels.assert_not_called()
