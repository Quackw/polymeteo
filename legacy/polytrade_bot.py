#!/usr/bin/env python3
# ARCH_TAG: parked
# ARCH_ROLE: separate trade-focused Telegram surface; not part of the canonical live weather workflow.

import html
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional

from project_config import TRADING_TELEGRAM_BOT_TOKEN
from core.project_runtime import log_event, trading_telegram_request, send_trading_telegram
from trading.project_trade_feed import load_trade_feed, top_trade_candidates


POLL_INTERVAL = 3
SOURCE = "PolytradeBot"
CITY_ALIASES = {
    "msk": "UUWW",
    "moscow": "UUWW",
    "uuww": "UUWW",
    "tlv": "LLBG",
    "telaviv": "LLBG",
    "tel-aviv": "LLBG",
    "llbg": "LLBG",
    "ist": "LTFM",
    "istanbul": "LTFM",
    "ltfm": "LTFM",
    "ank": "LTAC",
    "ankara": "LTAC",
    "ltac": "LTAC",
}


def split_telegram_message(text: str, limit: int = 3900) -> List[str]:
    if len(text) <= limit:
        return [text]

    parts = []
    remaining = text
    while len(remaining) > limit:
        split_at = remaining.rfind("\n", 0, limit)
        if split_at <= 0:
            split_at = limit
        parts.append(remaining[:split_at])
        remaining = remaining[split_at:].lstrip()
    if remaining:
        parts.append(remaining)
    return parts


def send_reply(text: str, chat_id: str) -> None:
    for part in split_telegram_message(text):
        send_trading_telegram(part, chat_id=chat_id, source=SOURCE)


def _fmt_pct(value: Optional[float]) -> str:
    return "n/a" if value is None else f"{value * 100:+.1f}%"


def _fmt_temp(value: Optional[float]) -> str:
    return "n/a" if value is None else f"{value:.1f}°C"


def _freshness_label(generated_at_utc: Optional[str]) -> str:
    if not generated_at_utc:
        return "нет feed-файла"

    try:
        dt = datetime.strptime(generated_at_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return "непонятный timestamp"

    age = max(0, int((datetime.now(timezone.utc) - dt).total_seconds()))
    if age < 90:
        return f"свежий ({age}с)"
    if age < 3600:
        return f"слегка старый ({age // 60}м)"
    return f"устарел ({age // 3600}ч)"


def build_help_message() -> str:
    return (
        "<b>Polytrade Bot</b>\n\n"
        "/pm - лучшие сигналы прямо сейчас\n"
        "/status - жив ли feed и сколько там городов\n"
        "/city <code>tlv</code> - карточка одного города\n"
        "/help - эта шпаргалка\n\n"
        "Бот читает готовый trading-feed из weather-системы, а не пересчитывает погоду сам."
    )


def build_status_message(feed: Dict) -> str:
    generated = feed.get("generated_at_utc")
    candidates = top_trade_candidates(feed, limit=10)
    return (
        "<b>Polytrade Status</b>\n\n"
        f"Feed: {_freshness_label(generated)}\n"
        f"Generated: {html.escape(str(generated or 'n/a'))}\n"
        f"Cities: {int(feed.get('city_count') or 0)}\n"
        f"Active candidates: {len(candidates)}"
    )


def format_city_card(city: Dict) -> str:
    return (
        f"<b>{html.escape(city.get('name') or city.get('icao') or 'City')}</b>\n"
        f"ICAO: <code>{html.escape(city.get('icao') or 'n/a')}</code>\n"
        f"Decision: <b>{html.escape(city.get('decision') or 'NO_DATA')}</b>\n"
        f"Contract: <code>{html.escape(str(city.get('contract_label') or 'n/a'))}</code>\n"
        f"Edge: <b>{_fmt_pct(city.get('edge_pct'))}</b>\n"
        f"Our prob: { _fmt_pct(city.get('our_prob')) }\n"
        f"Market prob: { _fmt_pct(city.get('market_prob')) }\n"
        f"Predicted max: {_fmt_temp(city.get('predicted_max'))}\n"
        f"Current temp: {_fmt_temp(city.get('current_temp'))}\n"
        f"Day max: {_fmt_temp(city.get('day_max'))}\n"
        f"Confidence: {html.escape(str(city.get('confidence') or 'n/a'))}\n"
        f"Reason: {html.escape(city.get('decision_reason') or 'нет объяснения')}\n"
        f"Updated: {html.escape(str(city.get('updated_at_utc') or 'n/a'))}"
    )


def build_pm_message(feed: Dict) -> str:
    candidates = top_trade_candidates(feed, limit=5)
    if not candidates:
        return (
            "<b>Polytrade Signals</b>\n\n"
            "Сейчас нет сильных кандидатов в feed.\n"
            "Обычно это значит либо слабый edge, либо weather-feed еще не прогрелся."
        )

    lines = ["<b>Polytrade Signals</b>", ""]
    for city in candidates:
        lines.append(
            f"<b>{html.escape(city.get('name') or city.get('icao') or 'City')}</b> | "
            f"{html.escape(city.get('decision') or 'NO_DATA')} | "
            f"edge {_fmt_pct(city.get('edge_pct'))}"
        )
        lines.append(
            f"{html.escape(str(city.get('contract_label') or 'n/a'))} | "
            f"pred {_fmt_temp(city.get('predicted_max'))} | "
            f"conf {html.escape(str(city.get('confidence') or 'n/a'))}"
        )
        lines.append(html.escape(city.get("decision_reason") or "без объяснения"))
        lines.append("")
    return "\n".join(lines).strip()


def find_city(feed: Dict, query: str) -> Optional[Dict]:
    query = query.strip().lower()
    icao = CITY_ALIASES.get(query, query.upper())
    for city in feed.get("cities") or []:
        if (city.get("icao") or "").upper() == icao:
            return city
    return None


def handle_message(chat_id: str, text: str) -> None:
    text = (text or "").strip()
    feed = load_trade_feed()

    if not text or text.startswith("/help") or text == "/start":
        send_reply(build_help_message(), chat_id)
        return

    if text.startswith("/status"):
        send_reply(build_status_message(feed), chat_id)
        return

    if text.startswith("/pm"):
        send_reply(build_pm_message(feed), chat_id)
        return

    if text.startswith("/city"):
        parts = text.split(maxsplit=1)
        if len(parts) < 2:
            send_reply("Нужен код города, например <code>/city tlv</code>.", chat_id)
            return
        city = find_city(feed, parts[1])
        if not city:
            send_reply("Не нашёл город в trading-feed.", chat_id)
            return
        send_reply(format_city_card(city), chat_id)
        return

    send_reply("Не понял команду. Используй <code>/help</code>.", chat_id)


def poll_updates() -> None:
    if not TRADING_TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TRADING_TELEGRAM_BOT_TOKEN is not configured")

    offset = None
    log_event(SOURCE, "starting long-poll loop")
    while True:
        params = {"timeout": 25}
        if offset is not None:
            params["offset"] = offset

        response = trading_telegram_request("getUpdates", params, timeout=30, source=SOURCE)
        if not response.get("ok"):
            time.sleep(POLL_INTERVAL)
            continue

        for update in response.get("result", []):
            offset = int(update["update_id"]) + 1
            message = update.get("message") or {}
            chat = message.get("chat") or {}
            chat_id = str(chat.get("id") or "")
            text = message.get("text") or ""
            if not chat_id:
                continue
            handle_message(chat_id, text)


def main() -> None:
    print("Polytrade Bot starting...")
    poll_updates()


if __name__ == "__main__":
    main()
