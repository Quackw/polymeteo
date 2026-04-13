from pathlib import Path
from typing import Optional


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DOCS_DIR = BASE_DIR / "docs"
LOGS_DIR = BASE_DIR / "logs"
RUNTIME_DIR = BASE_DIR / "runtime"


for directory in (DATA_DIR, DOCS_DIR, LOGS_DIR, RUNTIME_DIR):
    directory.mkdir(exist_ok=True)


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
