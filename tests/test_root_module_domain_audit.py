import subprocess
import unittest

from project_paths import BASE_DIR


class RootModuleDomainAuditTests(unittest.TestCase):
    def test_root_module_domain_audit_script_exists(self):
        path = BASE_DIR / "scripts/root_module_domain_audit.py"
        self.assertTrue(path.exists())
        self.assertIn("Root Module Domain Audit", path.read_text(encoding="utf-8"))

    def test_root_module_migration_plan_exists(self):
        path = BASE_DIR / "docs/ROOT_MODULE_MIGRATION_PLAN.md"
        self.assertTrue(path.exists())
        text = path.read_text(encoding="utf-8")
        self.assertIn("Status: completed on 2026-08-26", text)
        self.assertIn("canonical domain import", text)

    def test_audit_generates_reports(self):
        result = subprocess.run(
            ["python3", "scripts/root_module_domain_audit.py"],
            cwd=BASE_DIR,
            text=True,
            capture_output=True,
            check=True,
        )
        self.assertIn("modules=", result.stdout)
        self.assertTrue((BASE_DIR / "reports/analysis/root_module_domain_audit.md").exists())
        self.assertTrue((BASE_DIR / "reports/analysis/root_module_domain_audit.csv").exists())


if __name__ == "__main__":
    unittest.main()
