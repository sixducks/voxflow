import importlib.util
import tempfile
import unittest
import zipfile
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

import yaml

from voxflow.config import VoxFlowConfig


class SourceExportTests(unittest.TestCase):
    def test_archive_has_current_defaults_and_no_local_data(self):
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("export_source", root / "packaging/export_source.py")
        export = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(export)
        with tempfile.TemporaryDirectory() as tmp, patch("builtins.input"), patch("builtins.print"):
            export._OUT_ZIP = Path(tmp) / "test.zip"
            export.main()
            with zipfile.ZipFile(export._OUT_ZIP) as archive:
                names = archive.namelist()
                self.assertEqual(1, names.count("config.yaml"))
                self.assertEqual(asdict(VoxFlowConfig()), yaml.safe_load(archive.read("config.yaml")))
                self.assertIn("voxflow/text/app_rules.yaml", names)
                self.assertIn("voxflow/windows.py", names)
                self.assertIn("VoxFlow.bat", names)
                self.assertIn("VoxFlow_debug.bat", names)
                self.assertIn("setup/prepare.ps1", names)
                self.assertIn("setup/dependencies.py", names)
                for name in names:
                    self.assertFalse(name.startswith(("data/", "archive/", "prompts/", ".voxflow-runtime/", ".venv/")), name)
                    self.assertNotIn("__pycache__", name)
                    self.assertFalse(name.endswith(".log"), name)
