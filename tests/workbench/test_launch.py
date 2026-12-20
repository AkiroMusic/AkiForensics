"""Launcher tests (Task 5): token generation, CLI dispatch, no server start."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


class LaunchTests(unittest.TestCase):
    def test_build_settings_generates_fresh_token(self):
        from akiforensics.workbench.launch import build_settings
        a = build_settings()
        b = build_settings()
        self.assertGreaterEqual(len(a.session_token.get_secret_value()), 32)
        self.assertNotEqual(a.session_token.get_secret_value(),
                            b.session_token.get_secret_value())
        self.assertEqual(a.host, "127.0.0.1")

    def test_openapi_export_is_generated_without_side_effects(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "openapi.json"
            env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "export_openapi.py"),
                 str(out)],
                capture_output=True, text=True, env=env, timeout=180)
            self.assertEqual(proc.returncode, 0, proc.stderr[-800:])
            text = out.read_text(encoding="utf-8")
            self.assertIn("/api/cases", text)


if __name__ == "__main__":
    unittest.main()
