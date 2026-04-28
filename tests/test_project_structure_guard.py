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


class ProjectStructureGuardTests(unittest.TestCase):
    def test_structure_guard_assets_exist(self):
        expected = [
            BASE_DIR / "docs/PROJECT_STRUCTURE_MAP.md",
            BASE_DIR / "docs/PROJECT_HOUSEKEEPING_TZ.md",
            BASE_DIR / "scripts/project_structure_guard.py",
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


if __name__ == "__main__":
    unittest.main()
