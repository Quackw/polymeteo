import json
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Dict, Optional
from urllib.parse import urlparse

from project_config import (
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    TRADING_TELEGRAM_BOT_TOKEN,
    TRADING_TELEGRAM_CHAT_ID,
)
from project_paths import log_file, runtime_file


RUNTIME_LOG = log_file("runtime.log")
TELEGRAM_OUTBOUND_KILL_SWITCH = runtime_file("telegram_outbound_disabled")
PROJECT_ALERTS_KILL_SWITCH = runtime_file("alerts_disabled")
_log_state_lock = threading.Lock()
_network_state_lock = threading.Lock()
_last_log_by_key = {}
_network_health = {}
LOG_THROTTLE_SEC = 300
NETWORK_DEGRADED_CONSECUTIVE_FAILURES = 3
NETWORK_DEGRADED_WINDOW_SEC = 900
TELEGRAM_SUPPRESSED_ALERT_PATTERNS = (
    "Температура изменилась",
    "EDGE ALERT",
    "ТЕРМАЛЬНЫЙ ПРОБОЙ",
    "SOURCE DISAGREEMENT: WU vs METAR",
    "market edge скрыт",
)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return bool(default)
    normalized = str(raw).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return bool(default)


def telegram_outbound_enabled() -> bool:
    """Return false when Telegram chat output is intentionally muted."""
    if TELEGRAM_OUTBOUND_KILL_SWITCH.exists():
        return False
    muted = _env_bool("POLYMETEO_TELEGRAM_MUTE", False)
    return _env_bool("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", not muted)


def project_alerts_enabled() -> bool:
    """Return false when operator-facing alert pipelines are intentionally muted."""
    if PROJECT_ALERTS_KILL_SWITCH.exists():
        return False
    muted = _env_bool("POLYMETEO_ALERTS_MUTE", False)
    return _env_bool("POLYMETEO_ALERTS_ENABLED", not muted)


def log_event(source: str, message: str, detail: Optional[str] = None) -> None:
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    suffix = f" | {detail}" if detail else ""
    line = f"[{timestamp}] [{source}] {message}{suffix}\n"
    try:
        with open(RUNTIME_LOG, "a", encoding="utf-8") as fh:
            fh.write(line)
    except Exception:
        pass
    print(f"  [{source}] {message}{suffix}")


def log_event_throttled(
    source: str,
    message: str,
    throttle_key: Optional[str] = None,
    window_sec: int = LOG_THROTTLE_SEC,
) -> None:
    key = throttle_key or f"{source}:{message}"
    now_ts = time.time()
    with _log_state_lock:
        last_ts = _last_log_by_key.get(key, 0.0)
        if now_ts - last_ts < window_sec:
            return
        _last_log_by_key[key] = now_ts
    log_event(source, message)


def _classify_endpoint(url: str) -> str:
    host = (urlparse(url).netloc or "").lower()
    if "api.telegram.org" in host:
        return "telegram"
    if "gamma-api.polymarket.com" in host or host.endswith("polymarket.com"):
        return "polymarket"
    if "aviationweather.gov" in host:
        return "aviationweather"
    if "checkwx.com" in host:
        return "checkwx"
    if "open-meteo.com" in host:
        return "open-meteo"
    if "weather.com" in host:
        return "weather-com"
    if "noaa.gov" in host or "weather.gov" in host or "tgftp.nws.noaa.gov" in host:
        return "noaa"
    return host or "unknown"


def record_network_success(endpoint: str) -> None:
    now_ts = time.time()
    with _network_state_lock:
        item = _network_health.setdefault(endpoint, {})
        item["last_success_ts"] = now_ts
        item["consecutive_failures"] = 0
        item["last_ok_iso"] = datetime.now(timezone.utc).isoformat(timespec="seconds")


def record_network_failure(endpoint: str, error_text: str) -> None:
    now_ts = time.time()
    with _network_state_lock:
        item = _network_health.setdefault(endpoint, {})
        item["last_failure_ts"] = now_ts
        item["last_error"] = error_text
        item["last_error_iso"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        item["consecutive_failures"] = int(item.get("consecutive_failures") or 0) + 1


def get_network_health_snapshot() -> Dict[str, Dict]:
    with _network_state_lock:
        snapshot = {endpoint: dict(info) for endpoint, info in _network_health.items()}

    now_ts = time.time()
    degraded = []
    for endpoint, info in snapshot.items():
        consecutive_failures = int(info.get("consecutive_failures") or 0)
        last_failure_ts = info.get("last_failure_ts")
        if (
            consecutive_failures >= NETWORK_DEGRADED_CONSECUTIVE_FAILURES
            and last_failure_ts
            and now_ts - float(last_failure_ts) <= NETWORK_DEGRADED_WINDOW_SEC
        ):
            degraded.append(endpoint)

    return {
        "checked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "degraded": sorted(degraded),
        "ok": sorted(endpoint for endpoint in snapshot.keys() if endpoint not in degraded),
        "endpoints": snapshot,
    }


def fetch_text(
    url: str,
    timeout: int = 15,
    user_agent: str = "Polymeteo/1.0",
    accept: Optional[str] = None,
    extra_headers: Optional[Dict[str, str]] = None,
    retries: int = 0,
    retry_delay: int = 0,
    source: str = "HTTP",
    strip: bool = False,
    log_failures: bool = True,
) -> Optional[str]:
    endpoint = _classify_endpoint(url)
    headers = {"User-Agent": user_agent}
    if accept:
        headers["Accept"] = accept
    if "polymarket.com" in url:
        headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0 Safari/537.36"
                ),
                "Accept": accept or "application/json,text/plain,*/*",
                "Origin": "https://polymarket.com",
                "Referer": "https://polymarket.com/",
            }
        )
    if extra_headers:
        headers.update({str(k): str(v) for k, v in extra_headers.items() if k and v is not None})

    req = urllib.request.Request(url, headers=headers)
    last_err = None

    for attempt in range(retries + 1):
        try:
            text = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", errors="replace")
            record_network_success(endpoint)
            return text.strip() if strip else text
        except Exception as exc:
            last_err = exc
            if attempt < retries and retry_delay > 0:
                import time
                time.sleep(retry_delay)

    if last_err:
        record_network_failure(endpoint, str(last_err))
        if log_failures:
            log_event_throttled(
                source,
                f"fetch failed for {url[:90]}: {last_err}",
                throttle_key=f"{source}:{endpoint}:fetch_failed",
            )
    return None


def telegram_request(
    method: str,
    params: Dict,
    timeout: int = 12,
    source: str = "TG",
    suppress_conflict: bool = True,
) -> Dict:
    endpoint = "telegram"
    block_reason = telegram_message_block_reason(method, params, source=source)
    if block_reason:
        log_event_throttled(
            source,
            f"{method} suppressed: {block_reason}",
            throttle_key=f"{source}:{endpoint}:{method}:suppressed:{block_reason}",
            window_sec=3600,
        )
        return {"ok": False, "suppressed": True, "reason": block_reason}
    try:
        data = json.dumps(params).encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}",
            data=data,
            headers={"Content-Type": "application/json"},
        )
        payload = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
        if payload.get("ok"):
            record_network_success(endpoint)
        return payload
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        record_network_failure(endpoint, f"HTTP {exc.code}")
        if not (suppress_conflict and exc.code == 409):
            log_event_throttled(
                source,
                f"{method} HTTP {exc.code}: {body[:200]}",
                throttle_key=f"{source}:{endpoint}:{method}:http_{exc.code}",
            )
        return {"ok": False}
    except Exception as exc:
        lowered = str(exc).lower()
        record_network_failure(endpoint, str(exc))
        if "timed out" not in lowered and not (suppress_conflict and "409" in lowered):
            log_event_throttled(
                source,
                f"{method} failed: {exc}",
                throttle_key=f"{source}:{endpoint}:{method}:failed",
            )
        return {"ok": False}


def telegram_request_with_token(
    token: str,
    method: str,
    params: Dict,
    timeout: int = 12,
    source: str = "TG",
    suppress_conflict: bool = True,
) -> Dict:
    if not token:
        log_event(source, f"{method} skipped: missing bot token")
        return {"ok": False}

    endpoint = "telegram"
    block_reason = telegram_message_block_reason(method, params, source=source)
    if block_reason:
        log_event_throttled(
            source,
            f"{method} suppressed: {block_reason}",
            throttle_key=f"{source}:{endpoint}:{method}:suppressed:{block_reason}",
            window_sec=3600,
        )
        return {"ok": False, "suppressed": True, "reason": block_reason}
    try:
        data = json.dumps(params).encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/{method}",
            data=data,
            headers={"Content-Type": "application/json"},
        )
        payload = json.loads(urllib.request.urlopen(req, timeout=timeout).read())
        if payload.get("ok"):
            record_network_success(endpoint)
        return payload
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        record_network_failure(endpoint, f"HTTP {exc.code}")
        if not (suppress_conflict and exc.code == 409):
            log_event_throttled(
                source,
                f"{method} HTTP {exc.code}: {body[:200]}",
                throttle_key=f"{source}:{endpoint}:{method}:http_{exc.code}",
            )
        return {"ok": False}
    except Exception as exc:
        lowered = str(exc).lower()
        record_network_failure(endpoint, str(exc))
        if "timed out" not in lowered and not (suppress_conflict and "409" in lowered):
            log_event_throttled(
                source,
                f"{method} failed: {exc}",
                throttle_key=f"{source}:{endpoint}:{method}:failed",
            )
        return {"ok": False}


def telegram_message_block_reason(
    method: str,
    params: Optional[Dict],
    *,
    source: str = "TG",
) -> Optional[str]:
    """Hard stop for legacy push-alert spam before it reaches Telegram."""
    method_name = str(method or "")
    if not telegram_outbound_enabled() and method_name != "getUpdates":
        return "telegram_outbound_disabled"
    if (
        str(source or "") == "UnifiedTG"
        and method_name != "getUpdates"
        and not _env_bool("POLYMETEO_UNIFIED_TG_ENABLED", False)
    ):
        return "unified_tg_disabled"
    if method_name != "sendMessage":
        return None
    if not isinstance(params, dict):
        return None
    text = str(params.get("text") or "")
    if not text:
        return None
    for pattern in TELEGRAM_SUPPRESSED_ALERT_PATTERNS:
        if pattern in text:
            return f"legacy_alert:{pattern}"
    return None


def send_telegram(
    message: str,
    chat_id: Optional[str] = None,
    parse_mode: str = "HTML",
    source: str = "TG",
) -> Dict:
    return telegram_request(
        "sendMessage",
        {"chat_id": chat_id or TELEGRAM_CHAT_ID, "text": message, "parse_mode": parse_mode},
        source=source,
    )


def send_telegram_with_token(
    token: str,
    message: str,
    chat_id: Optional[str] = None,
    parse_mode: str = "HTML",
    source: str = "TG",
) -> Dict:
    return telegram_request_with_token(
        token,
        "sendMessage",
        {"chat_id": chat_id, "text": message, "parse_mode": parse_mode},
        source=source,
    )


def trading_telegram_request(
    method: str,
    params: Dict,
    timeout: int = 12,
    source: str = "TradeTG",
    suppress_conflict: bool = True,
) -> Dict:
    return telegram_request_with_token(
        TRADING_TELEGRAM_BOT_TOKEN,
        method,
        params,
        timeout=timeout,
        source=source,
        suppress_conflict=suppress_conflict,
    )


def send_trading_telegram(
    message: str,
    chat_id: Optional[str] = None,
    parse_mode: str = "HTML",
    source: str = "TradeTG",
) -> Dict:
    return send_telegram_with_token(
        TRADING_TELEGRAM_BOT_TOKEN,
        message,
        chat_id=chat_id or TRADING_TELEGRAM_CHAT_ID,
        parse_mode=parse_mode,
        source=source,
    )
