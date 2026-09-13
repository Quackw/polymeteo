"""Stream a bounded server174 software/config recovery archive to stdout."""

import fnmatch
import gzip
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path


ROOTS = (
    Path("/opt/polymeteo_executor"),
    Path("/opt/polymeteo_releases/20260903_early_capture_cadence_v1"),
    Path("/srv/weather-compute/app"),
)
ALLOWED_SUFFIXES = {
    ".py", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf",
    ".service", ".timer", ".socket", ".path", ".sh",
}
ALLOWED_NAMES = {
    "requirements.txt", "requirements.lock", "poetry.lock", "Pipfile",
    "Pipfile.lock", "pyproject.toml",
}
EXCLUDED_PARTS = {
    ".git", ".venv", "venv", "__pycache__", "node_modules", "data", "outputs",
    "output", "archive", "archives", "backup", "backups", "cache", "caches",
    "log", "logs", "state", "tmp",
}
SECRET_PATTERNS = (
    ".env", ".env.*", "*secret*", "*token*", "*credential*", "*apikey*", "*api_key*",
)
MAX_FILE_BYTES = 16 * 1024 * 1024


def excluded(path: Path) -> bool:
    lowered = [part.lower() for part in path.parts]
    if any(part in EXCLUDED_PARTS for part in lowered):
        return True
    name = path.name.lower()
    return any(fnmatch.fnmatch(name, pattern) for pattern in SECRET_PATTERNS)


def eligible(path: Path) -> bool:
    return path.name in ALLOWED_NAMES or path.suffix.lower() in ALLOWED_SUFFIXES


def candidates():
    seen = set()
    for root in ROOTS:
        if not root.is_dir():
            continue
        for current, directories, files in os.walk(root, followlinks=False):
            current_path = Path(current)
            depth = len(current_path.relative_to(root).parts)
            directories[:] = [
                name for name in directories
                if depth < 5 and not excluded(current_path / name)
            ]
            for name in files:
                path = current_path / name
                if excluded(path) or not eligible(path) or path.is_symlink():
                    continue
                resolved = path.resolve()
                if resolved in seen or not resolved.is_file():
                    continue
                seen.add(resolved)
                yield resolved
    for base in (Path("/etc/systemd/system"), Path("/lib/systemd/system")):
        if not base.is_dir():
            continue
        for pattern in ("polymeteo*", "weather-compute*", "weather-journal*", "weather-storm*"):
            for path in base.glob(pattern):
                if path.is_file() and not path.is_symlink() and path.resolve() not in seen:
                    seen.add(path.resolve())
                    yield path.resolve()
            for path in base.glob(pattern + ".d/*.conf"):
                if path.is_file() and not path.is_symlink() and path.resolve() not in seen:
                    seen.add(path.resolve())
                    yield path.resolve()


def package_inventory():
    command = [sys.executable, "-m", "pip", "list", "--format=json", "--disable-pip-version-check"]
    result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    if result.returncode:
        return {"status": "UNAVAILABLE", "python": sys.version, "packages": []}
    packages = json.loads(result.stdout)
    packages.sort(key=lambda item: item.get("name", "").lower())
    return {"status": "CAPTURED", "python": sys.version, "packages": packages}


def add_bytes(archive, name, content, mode=0o600):
    info = tarfile.TarInfo(name)
    info.size = len(content)
    info.mode = mode
    info.mtime = 0
    archive.addfile(info, io.BytesIO(content))


manifest = {"version": 1, "host_role": "server174", "files": {}, "skipped": []}
with gzip.GzipFile(fileobj=sys.stdout.buffer, mode="wb", compresslevel=3, mtime=0) as compressed:
    with tarfile.open(fileobj=compressed, mode="w|") as archive:
        for path in sorted(candidates(), key=str):
            try:
                before = path.stat()
                if before.st_size > MAX_FILE_BYTES:
                    manifest["skipped"].append({"path": str(path), "reason": "SIZE_LIMIT"})
                    continue
                content = path.read_bytes()
                after = path.stat()
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    manifest["skipped"].append({"path": str(path), "reason": "CHANGED_DURING_READ"})
                    continue
                archive_name = path.as_posix().lstrip("/")
                add_bytes(archive, archive_name, content, before.st_mode & 0o777)
                manifest["files"][str(path)] = {
                    "sha256": hashlib.sha256(content).hexdigest(),
                    "size": len(content),
                    "mode": before.st_mode & 0o777,
                }
            except (OSError, PermissionError) as error:
                manifest["skipped"].append({"path": str(path), "reason": type(error).__name__})
        package_bytes = json.dumps(package_inventory(), sort_keys=True, indent=2).encode()
        add_bytes(archive, "RECOVERY/system-python-packages.json", package_bytes)
        manifest["virtual_files"] = {
            "RECOVERY/system-python-packages.json": {
                "sha256": hashlib.sha256(package_bytes).hexdigest(), "size": len(package_bytes)
            }
        }
        manifest_bytes = json.dumps(manifest, sort_keys=True, indent=2).encode()
        add_bytes(archive, "RECOVERY/manifest.json", manifest_bytes)
