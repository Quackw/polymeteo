import os
from pathlib import Path
from typing import Optional


BASE_DIR = Path(__file__).resolve().parent


def _resolve_dir(env_name: str, default: Path) -> Path:
    override = os.getenv(env_name, "").strip()
    path = Path(override).expanduser() if override else default
    path.mkdir(parents=True, exist_ok=True)
    return path


DATA_DIR = _resolve_dir("POLYMETEO_DATA_DIR", BASE_DIR / "data")
DOCS_DIR = BASE_DIR / "docs"
LOGS_DIR = _resolve_dir("POLYMETEO_LOG_DIR", BASE_DIR / "logs")
RUNTIME_DIR = _resolve_dir("POLYMETEO_RUNTIME_DIR", BASE_DIR / "runtime")


for directory in (DOCS_DIR,):
    directory.mkdir(parents=True, exist_ok=True)


def data_file(name: str, legacy_name: Optional[str] = None) -> Path:
    """Prefer legacy root files if they already exist, otherwise use data/."""
    legacy_path = BASE_DIR / (legacy_name or name)
    modern_path = DATA_DIR / name
    if legacy_path.exists() and not modern_path.exists():
        return legacy_path
    return modern_path


def log_file(name: str) -> Path:
    return LOGS_DIR / name


def runtime_file(name: str) -> Path:
    return RUNTIME_DIR / name
