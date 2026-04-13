import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Dict, Optional

from project_config import (
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    TRADING_TELEGRAM_BOT_TOKEN,
    TRADING_TELEGRAM_CHAT_ID,
)
from project_paths import log_file


RUNTIME_LOG = log_file("runtime.log")


def log_event(source: str, message: str) -> None:
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    line = f"[{timestamp}] [{source}] {message}\n"
    try:
        with open(RUNTIME_LOG, "a", encoding="utf-8") as fh:
            fh.write(line)
    except Exception:
        pass
    print(f"  [{source}] {message}")


def fetch_text(
    url: str,
    timeout: int = 15,
    user_agent: str = "Polymeteo/1.0",
    accept: Optional[str] = None,
    retries: int = 0,
    retry_delay: int = 0,
    source: str = "HTTP",
    strip: bool = False,
) -> Optional[str]:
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

    req = urllib.request.Request(url, headers=headers)
    last_err = None

    for attempt in range(retries + 1):
        try:
            text = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", errors="replace")
            return text.strip() if strip else text
        except Exception as exc:
            last_err = exc
            if attempt < retries and retry_delay > 0:
                import time
                time.sleep(retry_delay)

    if last_err:
        log_event(source, f"fetch failed for {url[:90]}: {last_err}")
    return None


def telegram_request(
    method: str,
    params: Dict,
    timeout: int = 12,
    source: str = "TG",
    suppress_conflict: bool = True,
) -> Dict:
    try:
        data = json.dumps(params).encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}",
            data=data,
            headers={"Content-Type": "application/json"},
        )
        return json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        if not (suppress_conflict and exc.code == 409):
            log_event(source, f"{method} HTTP {exc.code}: {body[:200]}")
        return {"ok": False}
    except Exception as exc:
        lowered = str(exc).lower()
        if "timed out" not in lowered and not (suppress_conflict and "409" in lowered):
            log_event(source, f"{method} failed: {exc}")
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

    try:
        data = json.dumps(params).encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/{method}",
            data=data,
            headers={"Content-Type": "application/json"},
        )
        return json.loads(urllib.request.urlopen(req, timeout=timeout).read())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        if not (suppress_conflict and exc.code == 409):
            log_event(source, f"{method} HTTP {exc.code}: {body[:200]}")
        return {"ok": False}
    except Exception as exc:
        lowered = str(exc).lower()
        if "timed out" not in lowered and not (suppress_conflict and "409" in lowered):
            log_event(source, f"{method} failed: {exc}")
        return {"ok": False}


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
