import json
import subprocess
import unittest
from pathlib import Path

from project_paths import BASE_DIR


TRACKED_JUNK_SUFFIXES = {".pyc", ".pyo", ".rtf", ".jpg", ".jpeg", ".png"}
TRACKED_JUNK_NAMES = {
    ".DS_Store",
    "bot.log",
    "bot_restart.log",
    "night_runner.log",
    "polymeteo.log",
    "day_state.json",
    "forecast_history.json",
}
ROOT_PY_ALLOWLIST = BASE_DIR / "config/root_python_allowlist.txt"


class ProjectStructureGuardTests(unittest.TestCase):
    def test_structure_guard_assets_exist(self):
        expected = [
            BASE_DIR / "docs/PROJECT_STRUCTURE_MAP.md",
            BASE_DIR / "docs/PROJECT_HOUSEKEEPING_TZ.md",
            BASE_DIR / "scripts/project_structure_guard.py",
            ROOT_PY_ALLOWLIST,
        ]
        for path in expected:
            self.assertTrue(path.exists(), path)

    def test_no_tracked_junk_candidates(self):
        result = subprocess.run(
            ["git", "ls-files"],
            cwd=BASE_DIR,
            check=True,
            text=True,
            capture_output=True,
        )
        tracked = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        offenders = []
        for rel_path in tracked:
            path = Path(rel_path)
            if path.name in TRACKED_JUNK_NAMES:
                offenders.append(rel_path)
            elif path.suffix.lower() in TRACKED_JUNK_SUFFIXES:
                offenders.append(rel_path)
            elif "__pycache__" in path.parts:
                offenders.append(rel_path)
        self.assertEqual([], offenders)

    def test_local_artifacts_is_ignored(self):
        gitignore = (BASE_DIR / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("local_artifacts/", gitignore)

    def test_root_python_allowlist_covers_current_root_modules(self):
        result = subprocess.run(
            ["git", "ls-files", "*.py"],
            cwd=BASE_DIR,
            check=True,
            text=True,
            capture_output=True,
        )
        root_modules = {
            line.strip()
            for line in result.stdout.splitlines()
            if line.strip() and "/" not in line.strip()
        }
        allowlist = {
            line.strip()
            for line in ROOT_PY_ALLOWLIST.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        self.assertEqual(set(), root_modules - allowlist)

    def test_structure_guard_script_passes(self):
        subprocess.run(
            ["python3", "scripts/project_structure_guard.py"],
            cwd=BASE_DIR,
            check=True,
            text=True,
            capture_output=True,
        )

    def test_structure_guard_writes_machine_readable_summary(self):
        subprocess.run(
            ["python3", "scripts/project_structure_guard.py"],
            cwd=BASE_DIR,
            check=True,
            text=True,
            capture_output=True,
        )
        report = BASE_DIR / "reports" / "analysis" / "project_structure_guard.json"
        payload = json.loads(report.read_text(encoding="utf-8"))

        self.assertTrue(payload["pass"])
        self.assertEqual([], payload["tracked_junk"])
        self.assertEqual([], payload["unexpected_root_python"])
        self.assertIn("by_tracked_layer", payload)


if __name__ == "__main__":
    unittest.main()
