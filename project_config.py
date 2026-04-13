import os
from pathlib import Path

from project_paths import BASE_DIR


ENV_FILE = BASE_DIR / ".env"


def load_dotenv(env_file: Path = ENV_FILE) -> None:
    if not env_file.exists():
        return

    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        os.environ.setdefault(key, value)


def get_env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


load_dotenv()


TELEGRAM_BOT_TOKEN = get_env("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = get_env("TELEGRAM_CHAT_ID")
TRADING_TELEGRAM_BOT_TOKEN = get_env("TRADING_TELEGRAM_BOT_TOKEN")
TRADING_TELEGRAM_CHAT_ID = get_env("TRADING_TELEGRAM_CHAT_ID")
WU_API_KEY = get_env("WU_API_KEY")
