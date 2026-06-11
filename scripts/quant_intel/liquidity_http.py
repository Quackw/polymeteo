from __future__ import annotations

import asyncio
import json
import os
import subprocess
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, List, Mapping, Optional, Sequence, Tuple


class PolymarketHttpError(Exception):
    def __init__(self, status_code: int, message: str = ""):
        super().__init__(message or f"HTTP {status_code}")
        self.status_code = status_code


def safe_float(value: Any) -> Optional[float]:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def json_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []
    return []


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def target_date(value: Any) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    return datetime.strptime(str(value), "%Y-%m-%d").date()


def env_file_value(key: str, *, repo_root: Path, env_path: Optional[Path] = None) -> str:
    path = env_path or (repo_root / ".env")
    if not path.exists():
        return ""
    try:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            if name.strip() == key:
                return value.strip().strip('"').strip("'")
    except Exception:
        return ""
    return ""


def load_polymarket_proxy(*, repo_root: Path) -> str:
    proxy = str(os.environ.get("POLYMARKET_PROXY") or "").strip()
    if proxy:
        return proxy
    try:
        import project_config  # type: ignore

        proxy = str(getattr(project_config, "POLYMARKET_PROXY", "") or "").strip()
        if proxy:
            return proxy
    except Exception:
        pass
    return env_file_value("POLYMARKET_PROXY", repo_root=repo_root)


def curl_get_text(url: str, *, timeout: float = 8.0, proxy: Optional[str] = None) -> Tuple[int, Optional[str]]:
    try:
        cmd = [
            "curl",
            "-L",
            "-sS",
            "--max-time",
            str(max(1, int(timeout))),
            "-H",
            "User-Agent: PolymeteoQuantIntel/1.1",
            "-H",
            "Accept: application/json",
            "-w",
            "\n%{http_code}",
        ]
        if proxy:
            cmd.extend(["--proxy", proxy])
        cmd.append(url)
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=max(2.0, float(timeout) + 2.0),
            check=False,
        )
        output = result.stdout or ""
        if not output:
            return 0, None
        body, _, status_text = output.rpartition("\n")
        try:
            status = int(status_text.strip())
        except Exception:
            status = 200 if result.returncode == 0 else 0
            body = output
        return status, body or None
    except Exception:
        return 0, None


def blocking_get_text(url: str, *, timeout: float = 8.0, proxy: Optional[str] = None) -> Tuple[int, Optional[str]]:
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "PolymeteoQuantIntel/1.1",
            "Accept": "application/json",
        },
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 200) or 200)
            body = response.read().decode("utf-8", errors="replace")
            return status, body
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        return int(exc.code), body
    except Exception:
        return curl_get_text(url, timeout=timeout, proxy=proxy)


async def async_fetch_text_with_backoff(
    url: str,
    *,
    timeout: float = 8.0,
    proxy: Optional[str] = None,
    max_attempts: int = 4,
    fetcher: Optional[Callable[[str], Any]] = None,
) -> Tuple[Optional[str], int, Optional[str]]:
    delay = 2.0
    last_status = 0
    last_error = None
    for attempt in range(max(1, max_attempts)):
        if fetcher is not None:
            result = fetcher(url)
            if asyncio.iscoroutine(result):
                result = await result
            if isinstance(result, tuple):
                status, text = result[0], result[1] if len(result) > 1 else None
            else:
                status, text = (200 if result else 0), result
        else:
            status, text = await asyncio.to_thread(blocking_get_text, url, timeout=timeout, proxy=proxy)

        last_status = int(status or 0)
        if last_status == 200 and text:
            return str(text), last_status, None
        if last_status in {403, 429} and attempt < max_attempts - 1:
            last_error = f"http_{last_status}_backoff"
            await asyncio.sleep(delay)
            delay *= 2
            continue
        last_error = f"http_{last_status}" if last_status else "fetch_failed"
        break
    return None, last_status, last_error


def first_float(mapping: Mapping[str, Any], keys: Sequence[str]) -> Optional[float]:
    for key in keys:
        value = safe_float(mapping.get(key))
        if value is not None:
            return value
    return None


def parse_clob_book(raw: Optional[str]) -> Tuple[Optional[float], Optional[float]]:
    if not raw:
        return None, None
    try:
        data = json.loads(raw)
    except Exception:
        return None, None
    asks = data.get("asks") or (data.get("book") or {}).get("asks") or []
    if not isinstance(asks, list) or not asks:
        return None, None
    parsed = []
    for ask in asks:
        if not isinstance(ask, dict):
            continue
        price = safe_float(ask.get("price") or ask.get("p"))
        size = safe_float(ask.get("size") or ask.get("s"))
        if price is not None and size is not None:
            parsed.append((price, size))
    if not parsed:
        return None, None
    best_ask = min(price for price, _ in parsed)
    depth = sum(price * size for price, size in parsed)
    return best_ask, depth
