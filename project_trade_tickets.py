"""Compatibility wrapper for safe Telegram trade-ticket helpers."""

from __future__ import annotations

import math
import re
import sys
from typing import Any, Dict, Optional


try:
    from trading import project_trade_tickets as _impl
except ModuleNotFoundError:
    SERVER_SAFE_COLLECTOR_ONLY = True

    DEFAULT_PAPER_STAKE_USD = 1.0
    MAX_PAPER_STAKE_USD = 5.0

    def safe_float(value: Any) -> Optional[float]:
        if value in (None, "", "—"):
            return None
        try:
            parsed = float(str(value).replace(",", "."))
        except (TypeError, ValueError):
            return None
        if not math.isfinite(parsed):
            return None
        return parsed

    def normalize_side(value: Any) -> Optional[str]:
        text = str(value or "").strip().upper()
        if text in {"YES", "Y", "BUY", "ДА"}:
            return "YES"
        if text in {"NO", "N", "НЕТ", "SHORT"}:
            return "NO"
        return None

    def format_bucket_token(value: Any) -> Optional[str]:
        parsed = safe_float(value)
        if parsed is None:
            return None
        if abs(parsed - round(parsed)) < 1e-9:
            return str(int(round(parsed)))
        return f"{parsed:.1f}".rstrip("0").rstrip(".")

    def format_bucket_label(value: Any) -> str:
        token = format_bucket_token(value)
        return f"{token}°C" if token is not None else "T?"

    def build_micro_bucket_candidates(current_bucket_c: Any, *, upper_count: int = 2) -> list[float]:
        parsed = safe_float(current_bucket_c)
        if parsed is None:
            return []
        try:
            count = max(0, int(upper_count))
        except (TypeError, ValueError):
            count = 2
        base = float(math.floor(parsed + 0.5))
        return [base + float(offset) for offset in range(count + 1)]

    def date_to_token(local_date: Any) -> Optional[str]:
        text = str(local_date or "").strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return text.replace("-", "")
        if re.fullmatch(r"\d{8}", text):
            return text
        return None

    def date_from_token(token: Any) -> Optional[str]:
        text = str(token or "").strip()
        if not re.fullmatch(r"\d{8}", text):
            return None
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"

    def clamp_stake_usd(value: Any, *, max_stake_usd: float = MAX_PAPER_STAKE_USD) -> Optional[float]:
        parsed = safe_float(value)
        if parsed is None or parsed <= 0:
            return None
        return round(min(parsed, max_stake_usd), 2)

    def build_ticket_callback_data(icao: Any, side: Any, bucket_c: Any, local_date: Any) -> Optional[str]:
        side_norm = normalize_side(side)
        bucket = format_bucket_token(bucket_c)
        date_token = date_to_token(local_date)
        code = str(icao or "").strip().upper()
        if not code or side_norm is None or bucket is None or date_token is None:
            return None
        return f"ptkt_{code}_{side_norm.lower()}_{bucket}_{date_token}"

    def build_menu_callback_data(icao: Any, bucket_c: Any, local_date: Any) -> Optional[str]:
        bucket = format_bucket_token(bucket_c)
        date_token = date_to_token(local_date)
        code = str(icao or "").strip().upper()
        if not code or bucket is None or date_token is None:
            return None
        return f"ptmenu_{code}_{bucket}_{date_token}"

    def build_execute_callback_data(
        icao: Any,
        side: Any,
        bucket_c: Any,
        local_date: Any,
        *,
        stake_usd: Any = DEFAULT_PAPER_STAKE_USD,
    ) -> Optional[str]:
        side_norm = normalize_side(side)
        bucket = format_bucket_token(bucket_c)
        date_token = date_to_token(local_date)
        stake = clamp_stake_usd(stake_usd)
        code = str(icao or "").strip().upper()
        if not code or side_norm is None or bucket is None or date_token is None or stake is None:
            return None
        stake_token = format_bucket_token(stake)
        return f"pexec_{code}_{side_norm.lower()}_{bucket}_{date_token}_{stake_token}"

    def parse_trade_ticket_callback(data: Any) -> Optional[Dict[str, Any]]:
        text = str(data or "").strip()
        if text == "ptcancel":
            return {"kind": "cancel"}
        menu = re.fullmatch(r"ptmenu_([A-Z0-9]{4})_(-?\d+(?:\.\d+)?)_(\d{8})", text)
        if menu:
            icao, bucket, date_token = menu.groups()
            return {
                "kind": "menu",
                "icao": icao,
                "bucket_c": float(bucket),
                "local_date": date_from_token(date_token),
                "stake_usd": DEFAULT_PAPER_STAKE_USD,
            }
        ticket = re.fullmatch(r"ptkt_([A-Z0-9]{4})_(yes|no)_(-?\d+(?:\.\d+)?)_(\d{8})", text)
        if ticket:
            icao, side, bucket, date_token = ticket.groups()
            return {
                "kind": "ticket",
                "icao": icao,
                "side": side.upper(),
                "bucket_c": float(bucket),
                "local_date": date_from_token(date_token),
                "stake_usd": DEFAULT_PAPER_STAKE_USD,
            }
        execute = re.fullmatch(
            r"pexec_([A-Z0-9]{4})_(yes|no)_(-?\d+(?:\.\d+)?)_(\d{8})_(\d+(?:\.\d+)?)",
            text,
        )
        if execute:
            icao, side, bucket, date_token, stake = execute.groups()
            return {
                "kind": "execute",
                "icao": icao,
                "side": side.upper(),
                "bucket_c": float(bucket),
                "local_date": date_from_token(date_token),
                "stake_usd": clamp_stake_usd(stake),
            }
        return None

    def build_paper_ticket_text(
        *,
        city: Any,
        icao: Any,
        side: Any,
        bucket_c: Any,
        local_date: Any,
        price: Any,
        stake_usd: Any = DEFAULT_PAPER_STAKE_USD,
    ) -> str:
        side_norm = normalize_side(side) or str(side or "?").upper()
        parsed_price = safe_float(price)
        price_text = f"{parsed_price * 100:.1f}¢" if parsed_price is not None else "цена неизвестна"
        stake = clamp_stake_usd(stake_usd) or DEFAULT_PAPER_STAKE_USD
        return (
            "🧪 Paper trade ticket\n"
            f"{city or icao} / {str(icao or '').upper()} · {format_bucket_label(bucket_c)} · {side_norm}\n"
            f"Дата: {local_date} · цена сейчас: {price_text} · размер: ${stake:.2f}\n"
            "Это тест исполнения: реальный ордер в Polymarket НЕ отправляется."
        )

    __all__ = [
        "SERVER_SAFE_COLLECTOR_ONLY",
        "DEFAULT_PAPER_STAKE_USD",
        "MAX_PAPER_STAKE_USD",
        "safe_float",
        "normalize_side",
        "format_bucket_token",
        "format_bucket_label",
        "build_micro_bucket_candidates",
        "date_to_token",
        "date_from_token",
        "clamp_stake_usd",
        "build_ticket_callback_data",
        "build_menu_callback_data",
        "build_execute_callback_data",
        "parse_trade_ticket_callback",
        "build_paper_ticket_text",
    ]
else:
    sys.modules[__name__] = _impl
