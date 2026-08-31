from __future__ import annotations

import tempfile
import os
import subprocess
import sys
from pathlib import Path
from unittest import TestCase

from scripts.build_server_safe_package import build_bundle


class ServerSafePackageTests(TestCase):
    def test_bundle_excludes_research_and_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp) / "collector"
            summary = build_bundle(output_dir, tarball=None)

            self.assertGreater(summary["copied_files"], 10)
            self.assertTrue((output_dir / "polymeteo_unified.py").exists())
            self.assertTrue((output_dir / ".env.server-safe.example").exists())
            self.assertTrue((output_dir / "requirements/live-trading.txt").exists())
            self.assertTrue((output_dir / "requirements/polymeteo2.txt").exists())
            self.assertFalse((output_dir / "requirements-live-trading.txt").exists())
            self.assertFalse((output_dir / "requirements-polymeteo2.txt").exists())
            self.assertFalse((output_dir / ".env").exists())
            self.assertFalse((output_dir / "docs").exists())
            self.assertFalse((output_dir / "reports").exists())
            bundled_analysis = {
                path.relative_to(output_dir).as_posix()
                for path in (output_dir / "analysis").glob("*.py")
            }
            self.assertEqual(
                {
                    "analysis/project_performance.py",
                    "analysis/project_post_analysis.py",
                },
                bundled_analysis,
            )
            self.assertFalse((output_dir / "tests").exists())
            self.assertFalse((output_dir / ".git").exists())
            self.assertFalse((output_dir / "project_trading.py").exists())
            self.assertFalse((output_dir / "project_manual_trading_operator_console.py").exists())
            self.assertTrue((output_dir / "deploy/systemd/weather-paper-evidence-health.service").exists())
            self.assertFalse((output_dir / "ops/polymeteo/systemd").exists())
            root_markdown = sorted(path.name for path in output_dir.glob("*.md"))
            self.assertEqual(["SERVER_SAFE_MANIFEST.md"], root_markdown)

    def test_server_safe_env_enables_collector_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp) / "collector"
            build_bundle(output_dir, tarball=None)
            env_text = (output_dir / ".env.server-safe.example").read_text(encoding="utf-8")

        self.assertIn("POLYMETEO_SERVER_SAFE_MODE=1", env_text)
        self.assertIn("POLYMETEO_COLLECTOR_ONLY=1", env_text)
        self.assertIn("POLYMETEO_HIDE_CITY_LIST=1", env_text)
        self.assertIn("POLYMETEO_ENABLE_TELEGRAM_LISTENER=0", env_text)

    def test_server_safe_bundle_imports_without_trade_feed_stack(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp) / "collector"
            build_bundle(output_dir, tarball=None)
            env = os.environ.copy()
            env.update(
                {
                    "POLYMETEO_SERVER_SAFE_MODE": "1",
                    "POLYMETEO_COLLECTOR_ONLY": "1",
                    "POLYMETEO_DISABLE_STRATEGY_SURFACES": "1",
                    "POLYMETEO_HIDE_CITY_LIST": "1",
                    "POLYMETEO_ENABLE_TELEGRAM_LISTENER": "0",
                }
            )
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import polymeteo_unified as p; print(p.export_trade_feed().get('status'))",
                ],
                cwd=output_dir,
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=False,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("disabled", result.stdout)
