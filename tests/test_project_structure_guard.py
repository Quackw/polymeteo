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
ROOT_PY_RUNTIME_CONTRACTS = BASE_DIR / "config/root_python_runtime_contracts.txt"
ROOT_PY_COMPATIBILITY_WRAPPERS = BASE_DIR / "config/root_python_compatibility_wrappers.txt"


class ProjectStructureGuardTests(unittest.TestCase):
    def test_structure_guard_assets_exist(self):
        expected = [
            BASE_DIR / "docs/PROJECT_STRUCTURE_MAP.md",
            BASE_DIR / "docs/PROJECT_HOUSEKEEPING_TZ.md",
            BASE_DIR / "scripts/project_structure_guard.py",
            ROOT_PY_RUNTIME_CONTRACTS,
            ROOT_PY_COMPATIBILITY_WRAPPERS,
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

    def test_root_python_policy_manifests_cover_current_root_modules(self):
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
        runtime_contracts = {
            line.strip()
            for line in ROOT_PY_RUNTIME_CONTRACTS.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        compatibility_wrappers = {
            line.strip()
            for line in ROOT_PY_COMPATIBILITY_WRAPPERS.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        allowlist = runtime_contracts | compatibility_wrappers
        self.assertEqual(set(), root_modules - allowlist)
        self.assertEqual(set(), runtime_contracts & compatibility_wrappers)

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
        self.assertIn("root_python_runtime_contract_entries", payload)
        self.assertIn("root_python_compatibility_wrapper_entries", payload)
        self.assertIn("by_tracked_layer", payload)
        self.assertIn("ignored_root_artifacts_by_class", payload)
        self.assertIn("ignored_root_artifacts", payload)
        self.assertIn(
            "generated_runtime_state",
            payload["ignored_root_artifacts_by_class"],
        )


if __name__ == "__main__":
    unittest.main()
