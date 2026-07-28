"""Cross-process Open-Meteo cache and rate-limit coordination.

The cache is intentionally transport-only.  It never changes weather values or
trading decisions.  Callers remain responsible for source-age checks.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Mapping


class OpenMeteoCooldownError(OSError):
    """Raised when another process has already observed a provider cooldown."""

    def __init__(self, message: str, metadata: dict[str, Any]) -> None:
        super().__init__(message)
        self.open_meteo_metadata = metadata


def _atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o2775)
    except PermissionError:
        pass
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=path.parent,
        delete=False,
    ) as handle:
        json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
        handle.write("\n")
        temporary = Path(handle.name)
    os.chmod(temporary, 0o664)
    os.replace(temporary, path)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _retry_after_seconds(error: urllib.error.HTTPError) -> float | None:
    value = error.headers.get("Retry-After") if error.headers else None
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return None


def _cache_entry(
    path: Path,
    *,
    url: str,
) -> tuple[Any | None, float | None]:
    entry = _read_json(path)
    if entry.get("url") != url or "payload" not in entry:
        return None, None
    try:
        fetched_at = float(entry["fetched_at_epoch"])
    except (KeyError, TypeError, ValueError):
        return None, None
    return entry["payload"], fetched_at


def fetch_json(
    url: str,
    *,
    cache_dir: Path,
    timeout: float,
    headers: Mapping[str, str] | None = None,
    ttl_seconds: float = 900.0,
    stale_if_error_seconds: float = 3600.0,
    min_interval_seconds: float = 3.0,
    cooldown_base_seconds: float = 120.0,
    cooldown_max_seconds: float = 3600.0,
    opener: Callable[..., Any] = urllib.request.urlopen,
    now_fn: Callable[[], float] = time.time,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[Any, dict[str, Any]]:
    """Fetch JSON while coordinating cache, pacing, and 429 cooldown on disk."""

    cache_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(cache_dir, 0o2775)
    except PermissionError:
        pass
    key = hashlib.sha256(url.encode("utf-8")).hexdigest()
    response_path = cache_dir / "responses" / f"{key}.json"
    state_path = cache_dir / "state.json"
    lock_path = cache_dir / "request.lock"
    lock_path.touch(exist_ok=True)
    try:
        os.chmod(lock_path, 0o664)
    except PermissionError:
        pass

    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        now = float(now_fn())
        cached, fetched_at = _cache_entry(response_path, url=url)
        age_seconds = None if fetched_at is None else max(0.0, now - fetched_at)
        if cached is not None and age_seconds is not None and age_seconds <= ttl_seconds:
            return cached, {
                "cache_status": "fresh_hit",
                "cache_key": key,
                "age_seconds": round(age_seconds, 3),
                "network_requested": False,
                "stale": False,
            }

        state = _read_json(state_path)
        try:
            cooldown_until = float(state.get("cooldown_until_epoch") or 0)
        except (TypeError, ValueError):
            cooldown_until = 0.0
        if cooldown_until > now:
            remaining = cooldown_until - now
            if (
                cached is not None
                and age_seconds is not None
                and age_seconds <= stale_if_error_seconds
            ):
                return cached, {
                    "cache_status": "stale_hit_during_cooldown",
                    "cache_key": key,
                    "age_seconds": round(age_seconds, 3),
                    "network_requested": False,
                    "stale": True,
                    "cooldown_remaining_seconds": round(remaining, 3),
                }
            metadata = {
                "cache_status": "cooldown_blocked",
                "cache_key": key,
                "age_seconds": (
                    round(age_seconds, 3) if age_seconds is not None else None
                ),
                "network_requested": False,
                "stale": False,
                "cooldown_remaining_seconds": round(remaining, 3),
            }
            raise OpenMeteoCooldownError(
                f"shared Open-Meteo cooldown active for {remaining:.1f}s",
                metadata,
            )

        try:
            last_request = float(state.get("last_request_epoch") or 0)
        except (TypeError, ValueError):
            last_request = 0.0
        wait_seconds = min_interval_seconds - max(0.0, now - last_request)
        if wait_seconds > 0:
            sleep_fn(wait_seconds)
            now = float(now_fn())

        state["last_request_epoch"] = now
        _atomic_json(state_path, state)
        request = urllib.request.Request(
            url,
            headers=dict(headers or {"User-Agent": "polymeteo-open-meteo-cache/1.0"}),
        )
        try:
            with opener(request, timeout=timeout) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as exc:
            retryable = exc.code == 429 or 500 <= exc.code < 600
            if not retryable:
                raise
            failures = int(state.get("consecutive_failures") or 0) + 1
            suggested = _retry_after_seconds(exc)
            exponential = cooldown_base_seconds * (2 ** min(failures - 1, 8))
            cooldown = min(
                cooldown_max_seconds,
                max(suggested or 0.0, exponential),
            )
            state.update(
                {
                    "consecutive_failures": failures,
                    "cooldown_until_epoch": now + cooldown,
                    "last_error": f"HTTP {exc.code}",
                    "last_error_epoch": now,
                }
            )
            _atomic_json(state_path, state)
            if (
                cached is not None
                and age_seconds is not None
                and age_seconds <= stale_if_error_seconds
            ):
                return cached, {
                    "cache_status": "stale_hit_after_http_error",
                    "cache_key": key,
                    "age_seconds": round(age_seconds, 3),
                    "network_requested": True,
                    "stale": True,
                    "http_status": exc.code,
                    "cooldown_seconds": round(cooldown, 3),
                }
            exc.open_meteo_metadata = {
                "cache_status": "http_error",
                "cache_key": key,
                "age_seconds": (
                    round(age_seconds, 3) if age_seconds is not None else None
                ),
                "network_requested": True,
                "stale": False,
                "http_status": exc.code,
                "cooldown_seconds": round(cooldown, 3),
            }
            raise
        except (OSError, TimeoutError) as exc:
            failures = int(state.get("consecutive_failures") or 0) + 1
            cooldown = min(
                cooldown_max_seconds,
                cooldown_base_seconds * (2 ** min(failures - 1, 8)),
            )
            state.update(
                {
                    "consecutive_failures": failures,
                    "cooldown_until_epoch": now + cooldown,
                    "last_error": "transport_error",
                    "last_error_epoch": now,
                }
            )
            _atomic_json(state_path, state)
            if (
                cached is not None
                and age_seconds is not None
                and age_seconds <= stale_if_error_seconds
            ):
                return cached, {
                    "cache_status": "stale_hit_after_transport_error",
                    "cache_key": key,
                    "age_seconds": round(age_seconds, 3),
                    "network_requested": True,
                    "stale": True,
                    "cooldown_seconds": round(cooldown, 3),
                }
            exc.open_meteo_metadata = {
                "cache_status": "transport_error",
                "cache_key": key,
                "age_seconds": (
                    round(age_seconds, 3) if age_seconds is not None else None
                ),
                "network_requested": True,
                "stale": False,
                "cooldown_seconds": round(cooldown, 3),
            }
            raise

        completed = float(now_fn())
        _atomic_json(
            response_path,
            {
                "url": url,
                "fetched_at_epoch": completed,
                "payload": payload,
            },
        )
        state.update(
            {
                "consecutive_failures": 0,
                "cooldown_until_epoch": 0,
                "last_success_epoch": completed,
                "last_error": None,
            }
        )
        _atomic_json(state_path, state)
        return payload, {
            "cache_status": "network_refresh",
            "cache_key": key,
            "age_seconds": 0.0,
            "network_requested": True,
            "stale": False,
        }
