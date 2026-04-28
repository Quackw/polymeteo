import importlib
import os
import tempfile
import unittest
from pathlib import Path


class ProjectPathsOverrideTests(unittest.TestCase):
    def test_data_runtime_and_log_dirs_can_be_overridden(self):
        import project_paths

        original_env = {
            key: os.environ.get(key)
            for key in (
                "POLYMETEO_DATA_DIR",
                "POLYMETEO_RUNTIME_DIR",
                "POLYMETEO_LOG_DIR",
            )
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            data_dir = tmp / "data-root"
            runtime_dir = tmp / "runtime-root"
            log_dir = tmp / "log-root"

            try:
                os.environ["POLYMETEO_DATA_DIR"] = str(data_dir)
                os.environ["POLYMETEO_RUNTIME_DIR"] = str(runtime_dir)
                os.environ["POLYMETEO_LOG_DIR"] = str(log_dir)
                reloaded = importlib.reload(project_paths)

                self.assertEqual(reloaded.DATA_DIR, data_dir)
                self.assertEqual(reloaded.RUNTIME_DIR, runtime_dir)
                self.assertEqual(reloaded.LOGS_DIR, log_dir)
                self.assertTrue(data_dir.exists())
                self.assertTrue(runtime_dir.exists())
                self.assertTrue(log_dir.exists())
            finally:
                for key, value in original_env.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
                importlib.reload(project_paths)


if __name__ == "__main__":
    unittest.main()
