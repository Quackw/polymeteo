#!/usr/bin/env python3
"""Manual micro-live entry journal for Polymeteo.

This module only records trades that the operator already made manually. It
never talks to Polymarket and never executes orders.
"""

from __future__ import annotations

import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from project_paths import data_file


MICRO_LIVE_ENTRIES_JSONL = data_file("micro_live_entries.jsonl")
SCHEMA_VERSION = 1


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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


def _clean_numeric_token(value: Any) -> Tuple[str, bool, bool]:
    text = str(value or "").strip().lower().replace(",", ".")
    is_percent = text.endswith("%")
    is_cents = text.endswith(("c", "¢"))
    text = text.replace("$", "").replace("usd", "").replace("usdc", "")
    text = text.replace("°", "").replace("c", "").replace("%", "").replace("¢", "")
    text = re.sub(r"[^0-9.+-]", "", text)
    return text, is_percent, is_cents


def parse_bucket(value: Any) -> Optional[float]:
    text, _, _ = _clean_numeric_token(value)
    parsed = safe_float(text)
    if parsed is None:
        return None
    return float(parsed)


def parse_price(value: Any) -> Optional[float]:
    text, is_percent, is_cents = _clean_numeric_token(value)
    parsed = safe_float(text)
    if parsed is None:
        return None
    if is_percent or is_cents or parsed > 1.0:
        parsed /= 100.0
    if not (0.0 < parsed < 1.0):
        return None
    return float(parsed)


def parse_stake(value: Any) -> Optional[float]:
    text, _, _ = _clean_numeric_token(value)
    parsed = safe_float(text)
    if parsed is None or parsed <= 0:
        return None
    return float(parsed)


def normalize_side(value: Any) -> Optional[str]:
    text = str(value or "").strip().upper()
    aliases = {
        "Y": "YES",
        "YES": "YES",
        "BUY": "YES",
        "ДА": "YES",
        "N": "NO",
        "NO": "NO",
        "НЕТ": "NO",
        "SHORT": "NO",
    }
    return aliases.get(text)


def parse_micro_entry_text(text: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Parse `/entry <city> <bucket> <YES|NO> <price> [stake] [YYYY-MM-DD]`."""
    parts = str(text or "").strip().split()
    if not parts or parts[0].lower() != "/entry":
        return None, "Команда должна начинаться с /entry."
    if len(parts) < 5:
        return None, format_micro_entry_help()

    city_token = parts[1].strip()
    bucket = parse_bucket(parts[2])
    side = normalize_side(parts[3])
    price = parse_price(parts[4])
    stake = parse_stake(parts[5]) if len(parts) >= 6 else 1.0
    local_date = None
    extra_tokens: Sequence[str] = []
    if len(parts) >= 7:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", parts[6]):
            local_date = parts[6]
            extra_tokens = parts[7:]
        else:
            extra_tokens = parts[6:]

    if not city_token:
        return None, "Не понял город. Пример: /entry ZSPD 19 NO 0.94 2"
    if bucket is None:
        return None, "Не понял температуру бакета. Пример: 19 или 19°C."
    if side is None:
        return None, "Сторона должна быть YES или NO."
    if price is None:
        return None, "Цена должна быть между 0 и 1, например 0.94, 94% или 94c."
    if stake is None:
        return None, "Размер должен быть больше нуля, например 2."

    return (
        {
            "city_token": city_token,
            "bucket_c": bucket,
            "side": side,
            "price": round(price, 6),
            "stake_usd": round(stake, 4),
            "local_date": local_date,
            "extra_tokens": list(extra_tokens),
        },
        None,
    )


def entry_key(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("timestamp_utc") or ""),
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("bucket_c") or ""),
            str(row.get("side") or "").upper(),
            str(row.get("price") or ""),
        ]
    )


def append_micro_entry(row: Mapping[str, Any], *, path: Path = MICRO_LIVE_ENTRIES_JSONL) -> Dict[str, Any]:
    payload = dict(row)
    payload.setdefault("timestamp_utc", now_utc())
    payload.setdefault("schema_version", SCHEMA_VERSION)
    payload.setdefault("mode", "manual_micro_live")
    payload.setdefault("source", "telegram_entry_command")
    payload.setdefault("execution_logged_only", True)
    payload.setdefault("no_auto_execution", True)
    payload.setdefault("entry_key", entry_key(payload))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
    return payload


def format_bucket(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "?"
    if abs(parsed - round(parsed)) < 1e-9:
        return str(int(round(parsed)))
    return f"{parsed:.1f}"


def format_micro_entry_confirmation(row: Mapping[str, Any]) -> str:
    city = row.get("city") or row.get("icao") or "?"
    return (
        "✅ Micro entry записан\n"
        f"{city} {format_bucket(row.get('bucket_c'))}°C {row.get('side')} "
        f"@ {float(row.get('price') or 0.0):.3f}, ${float(row.get('stake_usd') or 0.0):.2f}\n"
        "Это журнал твоей ручной сделки, не автоторговля."
    )


def format_micro_entry_help() -> str:
    return (
        "Формат: /entry <город> <бакет> <YES|NO> <цена> [размер] [дата]\n"
        "Пример: /entry ZSPD 19 NO 0.94 2\n"
        "Можно: /entry shanghai 19 YES 94c 2 2026-05-08"
    )
