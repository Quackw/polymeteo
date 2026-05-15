import os
from pathlib import Path

from project_paths import BASE_DIR


def resolve_env_file() -> Path:
    override = os.getenv("POLYMETEO_ENV_FILE", "").strip()
    if not override:
        return BASE_DIR / ".env"
    return Path(override).expanduser()


ENV_FILE = resolve_env_file()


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


def get_optional_secret(name: str, default: str = "") -> str:
    value = get_env(name, default).strip()
    normalized = value.lower()
    if normalized in {"", "none", "null", "changeme", "change-me"}:
        return ""
    if normalized.startswith("your-") or normalized.startswith("replace-"):
        return ""
    return value


def get_env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return bool(default)
    normalized = str(raw).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return bool(default)


def get_env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None:
        return float(default)
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return float(default)


load_dotenv()


TELEGRAM_BOT_TOKEN = get_env("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = get_env("TELEGRAM_CHAT_ID")
TRADING_TELEGRAM_BOT_TOKEN = get_env("TRADING_TELEGRAM_BOT_TOKEN")
TRADING_TELEGRAM_CHAT_ID = get_env("TRADING_TELEGRAM_CHAT_ID")
WU_API_KEY = get_env("WU_API_KEY")
WU_HISTORY_API_KEY = get_env("WU_HISTORY_API_KEY", WU_API_KEY)
CHECKWX_API_KEY = get_optional_secret("CHECKWX_API_KEY")
PWS_ENABLED = get_env_bool("POLYMETEO_PWS_ENABLED", True)
TELEGRAM_LISTENER_ENABLED = get_env_bool("POLYMETEO_ENABLE_TELEGRAM_LISTENER", True)
DRY_RUN_SIGNAL_AUDIT_ENABLED = get_env_bool("POLYMETEO_DRY_RUN_SIGNAL_AUDIT_ENABLED", True)
DRY_RUN_LEDGER_ENABLED = get_env_bool("POLYMETEO_DRY_RUN_LEDGER_ENABLED", True)
DRY_RUN_LEDGER_RECORD_BLOCKED_PREVIEW = get_env_bool("POLYMETEO_DRY_RUN_LEDGER_RECORD_BLOCKED_PREVIEW", True)
DRY_RUN_SIGNAL_AUDIT_MIN_ABS_EDGE = get_env_float("POLYMETEO_DRY_RUN_SIGNAL_AUDIT_MIN_ABS_EDGE", 0.10)
DRY_RUN_LEDGER_MIN_ABS_EDGE = get_env_float("POLYMETEO_DRY_RUN_LEDGER_MIN_ABS_EDGE", 0.05)
DRY_RUN_FEATURE_LOG_ENABLED = get_env_bool("POLYMETEO_DRY_RUN_FEATURE_LOG_ENABLED", True)
DRY_RUN_FEATURE_LOG_MIN_ABS_EDGE = get_env_float("POLYMETEO_DRY_RUN_FEATURE_LOG_MIN_ABS_EDGE", 0.0)
DRY_RUN_OPERATOR_REPORT_ENABLED = get_env_bool("POLYMETEO_DRY_RUN_OPERATOR_REPORT_ENABLED", True)
SERVER_SAFE_MODE = get_env_bool("POLYMETEO_SERVER_SAFE_MODE", False)
SERVER_SAFE_HIDE_CITY_LIST = get_env_bool("POLYMETEO_HIDE_CITY_LIST", SERVER_SAFE_MODE)
SERVER_SAFE_COLLECTOR_ONLY = get_env_bool("POLYMETEO_COLLECTOR_ONLY", SERVER_SAFE_MODE)
SERVER_SAFE_DISABLE_STRATEGY_SURFACES = get_env_bool("POLYMETEO_DISABLE_STRATEGY_SURFACES", SERVER_SAFE_MODE)
