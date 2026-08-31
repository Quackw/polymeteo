from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
from typing import Callable, Sequence

from project_config import (
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    TRADING_TELEGRAM_BOT_TOKEN,
    TRADING_TELEGRAM_CHAT_ID,
)
from core.project_runtime import project_alerts_enabled, telegram_outbound_enabled


def telegram_credentials(args: argparse.Namespace) -> tuple[str, str]:
    token = (
        args.token
        or os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        or os.getenv("TELEGRAM_ADMIN_BOT_TOKEN", "").strip()
        or os.getenv("ADMIN_TELEGRAM_BOT_TOKEN", "").strip()
        or TRADING_TELEGRAM_BOT_TOKEN
        or TELEGRAM_BOT_TOKEN
    )
    chat_id = (
        args.chat_id
        or os.getenv("ADMIN_CHAT_ID", "").strip()
        or os.getenv("TELEGRAM_ADMIN_ID", "").strip()
        or os.getenv("ADMIN_TELEGRAM_CHAT_ID", "").strip()
        or TRADING_TELEGRAM_CHAT_ID
        or TELEGRAM_CHAT_ID
    )
    return str(token or ""), str(chat_id or "")


def send_telegram(
    message: str,
    *,
    token: str,
    chat_id: str,
    dry_run: bool,
    legacy_spam_patterns: Sequence[str],
    log_manual_silent: Callable[[str], None],
) -> bool:
    if dry_run:
        print("[DRY-RUN] Telegram alert:")
        print(message)
        return True
    if not telegram_outbound_enabled():
        log_manual_silent("telegram_suppressed outbound_disabled")
        return False
    if not project_alerts_enabled():
        log_manual_silent("telegram_suppressed alerts_disabled")
        return False
    if any(pattern in str(message or "") for pattern in legacy_spam_patterns):
        log_manual_silent("telegram_suppressed legacy_alert_spam")
        return False
    if not token or not chat_id:
        print("[ERROR] Telegram credentials missing: set TELEGRAM_BOT_TOKEN and ADMIN_CHAT_ID, or pass --token/--chat-id.")
        return False

    payload = json.dumps({"chat_id": chat_id, "text": message}).encode("utf-8")
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        response = json.loads(urllib.request.urlopen(request, timeout=12).read())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        print(f"[ERROR] Telegram HTTP {exc.code}: {body[:200]}")
        return False
    except Exception as exc:
        print(f"[ERROR] Telegram send failed: {exc}")
        return False
    ok = bool(response.get("ok"))
    if not ok:
        print(f"[ERROR] Telegram response not ok: {response}")
    return ok
