import importlib
import os
import tempfile
import unittest
from pathlib import Path


class ProjectConfigEnvOverrideTests(unittest.TestCase):
    def test_polymeteo_env_file_override_is_used(self):
        import project_config

        original_env_file = os.environ.get("POLYMETEO_ENV_FILE")
        original_chat_id = os.environ.get("TELEGRAM_CHAT_ID")

        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = Path(tmpdir) / "custom.env"
            env_path.write_text("TELEGRAM_CHAT_ID=stage-chat-123\n", encoding="utf-8")

            try:
                os.environ.pop("TELEGRAM_CHAT_ID", None)
                os.environ["POLYMETEO_ENV_FILE"] = str(env_path)
                reloaded = importlib.reload(project_config)
                self.assertEqual(reloaded.ENV_FILE, env_path)
                self.assertEqual(reloaded.TELEGRAM_CHAT_ID, "stage-chat-123")
            finally:
                if original_env_file is None:
                    os.environ.pop("POLYMETEO_ENV_FILE", None)
                else:
                    os.environ["POLYMETEO_ENV_FILE"] = original_env_file

                if original_chat_id is None:
                    os.environ.pop("TELEGRAM_CHAT_ID", None)
                else:
                    os.environ["TELEGRAM_CHAT_ID"] = original_chat_id

                importlib.reload(project_config)


if __name__ == "__main__":
    unittest.main()
