#!/usr/bin/env python3
"""Send deduplicated Telegram alerts for thermal-core near-deal cards.

Read-only: this script never places orders and never changes live flags.  It
only turns the existing near-deal watch report into operator notifications so
the bot is not silent when a setup is close but still blocked.
"""

from __future__ import annotations

from collections import Counter
from html import escape
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from core.project_runtime import project_alerts_enabled  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
INPUT_JSON = ANALYSIS_DIR / "thermal_core_near_deal_watch.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_near_deal_alerts.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_near_deal_alerts.md"
STATE_JSON = data_file("thermal_core_near_deal_alert_state.json")

DEFAULT_MAX_ALERTS_PER_RUN = 5
DEFAULT_MAX_DIGEST_CARDS = 8
DEFAULT_DIGEST_COOLDOWN_MINUTES = 45
DEFAULT_PRICE_BAND = 0.03
WATCH_PRICE_BAND = 0.10
ALERT_CARD_TYPES = {
    "post_peak_upper_NO_near_deal",
    "post_peak_upper_NO_readiness",
    "pre_peak_stall_upper_NO_watch",
    "yes_ladder_hot_watch",
    "printed_bucket_market_lag_watch",
    "yes_lp_paper_entry_watch",
}
URGENCY_RANK = {
    "now": 0,
    "urgent_fix": 1,
    "near_miss": 2,
    "watch": 3,
}

TelegramNotifier = Callable[[str], Mapping[str, Any]]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def bool_env(name: str, default: bool = True) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


def int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        parsed = int(raw)
    except ValueError:
        return default
    return max(0, parsed)


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def load_state(path: Path = STATE_JSON) -> Dict[str, Any]:
    payload = read_json(path, {})
    if not isinstance(payload, Mapping):
        return {"notified": {}}
    notified = payload.get("notified")
    if not isinstance(notified, Mapping):
        notified = {}
    state: Dict[str, Any] = {"notified": dict(notified)}
    if isinstance(payload.get("last_digest_at_utc"), str):
        state["last_digest_at_utc"] = payload["last_digest_at_utc"]
    return state


def save_state(state: Mapping[str, Any], path: Path = STATE_JSON) -> None:
    notified = state.get("notified") if isinstance(state.get("notified"), Mapping) else {}
    payload: Dict[str, Any] = {
        "updated_at_utc": now_utc(),
        "notified": dict(sorted(notified.items())),
    }
    if isinstance(state.get("last_digest_at_utc"), str):
        payload["last_digest_at_utc"] = state["last_digest_at_utc"]
    write_json(path, payload)


def parse_utc(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def price_band(value: Any, *, step: float = DEFAULT_PRICE_BAND) -> str:
    parsed = safe_float(value)
    if parsed is None or step <= 0:
        return "na"
    return f"{round(math.floor(parsed / step + 0.5) * step, 3):.3f}"


def alert_signature(card: Mapping[str, Any]) -> str:
    urgency = str(card.get("urgency") or "")
    step = DEFAULT_PRICE_BAND if urgency in {"now", "near_miss"} else WATCH_PRICE_BAND
    parts = [
        str(card.get("local_date") or ""),
        str(card.get("icao") or "").upper(),
        str(card.get("card_type") or ""),
        urgency,
        str(card.get("side") or "").upper(),
        str(card.get("bucket_c") or ""),
        str(card.get("missing") or ""),
        price_band(card.get("price"), step=step),
    ]
    return "|".join(parts)


def alert_sort_key(card: Mapping[str, Any]) -> tuple[int, int, str, str]:
    card_type = str(card.get("card_type") or "")
    type_rank = {
        "post_peak_upper_NO_readiness": 0,
        "post_peak_upper_NO_near_deal": 1,
        "pre_peak_stall_upper_NO_watch": 2,
        "printed_bucket_market_lag_watch": 3,
        "yes_ladder_hot_watch": 4,
        "yes_lp_paper_entry_watch": 5,
    }.get(card_type, 9)
    return (
        URGENCY_RANK.get(str(card.get("urgency") or ""), 9),
        type_rank,
        str(card.get("city") or ""),
        str(card.get("bucket_c") or ""),
    )


def should_alert(card: Mapping[str, Any]) -> bool:
    return str(card.get("card_type") or "") in ALERT_CARD_TYPES


def selected_alerts(
    cards: Sequence[Mapping[str, Any]],
    *,
    state: Mapping[str, Any],
    max_alerts: int,
) -> list[Dict[str, Any]]:
    if max_alerts <= 0:
        return []
    notified = state.get("notified") if isinstance(state.get("notified"), Mapping) else {}
    candidates = [dict(card) for card in cards if should_alert(card)]
    candidates.sort(key=alert_sort_key)
    selected: list[Dict[str, Any]] = []
    for card in candidates:
        signature = alert_signature(card)
        if signature in notified:
            continue
        item = dict(card)
        item["alert_signature"] = signature
        selected.append(item)
        if len(selected) >= max_alerts:
            break
    return selected


def format_card_message(card: Mapping[str, Any]) -> str:
    side = str(card.get("side") or "?").upper()
    city = str(card.get("city") or card.get("icao") or "?")
    icao = str(card.get("icao") or "").upper()
    local_date = str(card.get("local_date") or "?")
    bucket = card.get("bucket_c")
    price = safe_float(card.get("price"))
    score = safe_float(card.get("score"))
    missing = str(card.get("missing") or "operator review")
    urgency = str(card.get("urgency") or "watch")
    message = str(card.get("message") or "").strip()
    url = str(card.get("polymarket_url") or "").strip()

    lines = [
        "👀 <b>Почти сделка</b>",
        f"Статус: <b>{escape(urgency)}</b> · тип: <code>{escape(str(card.get('card_type') or 'near_deal'))}</code>",
        f"{escape(side)} {escape(city)} {escape(icao)} · {escape(str(bucket))} · {escape(local_date)}",
        f"Цена: <b>{'n/a' if price is None else f'{price:.3f}'}</b>"
        + (f" · score: <b>{score:.1f}</b>" if score is not None else ""),
        f"Не хватает: <b>{escape(missing[:180])}</b>",
    ]
    if message:
        lines.append(f"Почему: {escape(message[:220])}")
    if url:
        lines.append(escape(url))
    return "\n".join(lines)


def format_digest_message(cards: Sequence[Mapping[str, Any]], *, total_candidates: int, max_cards: int) -> str:
    type_counts = Counter(str(card.get("card_type") or "unknown") for card in cards)
    urgency_counts = Counter(str(card.get("urgency") or "watch") for card in cards)
    missing_counts = Counter(str(card.get("missing") or "operator review") for card in cards)
    shown = list(cards[:max_cards])
    hidden = max(0, len(cards) - len(shown))

    lines = [
        "👀 <b>Почти сделка: digest</b>",
        f"Новых карточек: <b>{len(cards)}</b> из {total_candidates} кандидатов.",
        "Urgency: " + escape(", ".join(f"{key}={value}" for key, value in sorted(urgency_counts.items()))),
        "Types: " + escape(", ".join(f"{key}={value}" for key, value in sorted(type_counts.items()))),
    ]
    if missing_counts:
        top_missing = ", ".join(f"{key}={value}" for key, value in missing_counts.most_common(4))
        lines.append("Главные блокеры: " + escape(top_missing[:320]))
    lines.append("")
    for card in shown:
        side = str(card.get("side") or "?").upper()
        city = str(card.get("city") or card.get("icao") or "?")
        icao = str(card.get("icao") or "").upper()
        price = safe_float(card.get("price"))
        score = safe_float(card.get("score"))
        price_text = "n/a" if price is None else f"{price:.3f}"
        score_text = "" if score is None else f" score={score:.1f}"
        lines.append(
            "• "
            f"{escape(side)} {escape(city)} {escape(icao)} "
            f"{escape(str(card.get('bucket_c')))} "
            f"p=<b>{price_text}</b>{score_text} · "
            f"{escape(str(card.get('missing') or 'operator review')[:130])}"
        )
    if hidden:
        lines.append(f"… ещё {hidden} карточек в отчёте.")
    lines.append("Live не менялся: это только read-only контроль почти-сделок.")
    return "\n".join(lines)


def digest_send_allowed(
    *,
    selected: Sequence[Mapping[str, Any]],
    state: Mapping[str, Any],
    generated_at_utc: str,
    cooldown_minutes: int,
) -> tuple[bool, str]:
    if not selected:
        return False, "no_selected_cards"
    if any(str(card.get("urgency") or "") == "now" for card in selected):
        return True, "now_override"
    if cooldown_minutes <= 0:
        return True, "cooldown_disabled"
    last_digest = parse_utc(state.get("last_digest_at_utc"))
    generated = parse_utc(generated_at_utc)
    if last_digest is None or generated is None:
        return True, "no_previous_digest"
    elapsed_minutes = (generated - last_digest).total_seconds() / 60
    if elapsed_minutes >= cooldown_minutes:
        return True, "cooldown_elapsed"
    return False, f"cooldown_active_{elapsed_minutes:.1f}m_lt_{cooldown_minutes}m"


def send_notification(message: str, telegram_notifier: Optional[TelegramNotifier] = None) -> Dict[str, Any]:
    if telegram_notifier is not None:
        payload = telegram_notifier(message)
        ok = bool(isinstance(payload, Mapping) and payload.get("ok"))
        return {"status": "sent" if ok else "failed", "ok": ok, "payload": dict(payload)}
    try:
        from project_config import (  # noqa: WPS433 - keep import/test side effects contained.
            TELEGRAM_BOT_TOKEN,
            TELEGRAM_CHAT_ID,
            TRADING_TELEGRAM_BOT_TOKEN,
            TRADING_TELEGRAM_CHAT_ID,
        )
        from core.project_runtime import send_telegram, send_trading_telegram  # noqa: WPS433

        if TRADING_TELEGRAM_BOT_TOKEN and TRADING_TELEGRAM_CHAT_ID:
            payload = send_trading_telegram(message, source="NearDealTG")
        elif TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
            payload = send_telegram(message, source="NearDealTG")
        else:
            return {"status": "skipped_missing_telegram_credentials", "ok": False}
    except Exception as exc:  # pragma: no cover - notification must not break loop.
        return {"status": "error", "ok": False, "error_type": type(exc).__name__, "error": str(exc)}
    ok = bool(isinstance(payload, Mapping) and payload.get("ok"))
    return {"status": "sent" if ok else "failed", "ok": ok}


def build_payload(
    *,
    input_json: Path = INPUT_JSON,
    state_json: Path = STATE_JSON,
    generated_at_utc: Optional[str] = None,
    max_alerts: int = DEFAULT_MAX_ALERTS_PER_RUN,
    alerts_enabled: Optional[bool] = None,
    telegram_notifier: Optional[TelegramNotifier] = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    source = read_json(input_json, {})
    state = load_state(state_json)
    cards = rows(source)
    alert_gate_enabled = True if telegram_notifier is not None else project_alerts_enabled()
    enabled = (
        alert_gate_enabled
        and bool_env("POLYMETEO_NEAR_DEAL_ALERTS_ENABLED", True)
        if alerts_enabled is None
        else alerts_enabled
    )
    max_per_run = int_env("POLYMETEO_NEAR_DEAL_MAX_ALERTS_PER_RUN", max_alerts)
    digest_enabled = bool_env("POLYMETEO_NEAR_DEAL_DIGEST_ENABLED", True)
    max_digest_cards = int_env("POLYMETEO_NEAR_DEAL_MAX_DIGEST_CARDS", DEFAULT_MAX_DIGEST_CARDS)
    digest_cooldown_minutes = int_env("POLYMETEO_NEAR_DEAL_DIGEST_COOLDOWN_MINUTES", DEFAULT_DIGEST_COOLDOWN_MINUTES)
    selected = selected_alerts(cards, state=state, max_alerts=max_per_run if enabled else 0)
    notified = dict(state.get("notified") or {})
    last_digest_at_utc = state.get("last_digest_at_utc") if isinstance(state.get("last_digest_at_utc"), str) else None
    sent_rows: list[Dict[str, Any]] = []
    telegram_messages_sent = 0
    telegram_messages_failed = 0
    suppression_reason = ""
    if digest_enabled:
        can_send_digest, suppression_reason = digest_send_allowed(
            selected=selected,
            state=state,
            generated_at_utc=generated,
            cooldown_minutes=digest_cooldown_minutes,
        )
        if selected and can_send_digest:
            message = format_digest_message(selected, total_candidates=sum(1 for card in cards if should_alert(card)), max_cards=max_digest_cards)
            notification = send_notification(message, telegram_notifier=telegram_notifier) if enabled else {"status": "disabled", "ok": False}
            if notification.get("ok"):
                telegram_messages_sent = 1
            elif notification.get("status") not in {"disabled"}:
                telegram_messages_failed = 1
            for card in selected:
                row = dict(card)
                row["telegram_notification"] = notification
                row["telegram_message_preview"] = message[:500]
                sent_rows.append(row)
            if notification.get("ok") or telegram_notifier is not None:
                for card in selected:
                    notified[str(card.get("alert_signature") or alert_signature(card))] = generated
                last_digest_at_utc = generated
                save_state({"notified": notified, "last_digest_at_utc": last_digest_at_utc}, state_json)
        elif selected:
            for card in selected:
                row = dict(card)
                row["telegram_notification"] = {"status": "suppressed_digest_cooldown", "ok": False, "reason": suppression_reason}
                row["telegram_message_preview"] = ""
                sent_rows.append(row)
    else:
        for card in selected:
            message = format_card_message(card)
            notification = send_notification(message, telegram_notifier=telegram_notifier) if enabled else {"status": "disabled", "ok": False}
            row = dict(card)
            row["telegram_notification"] = notification
            row["telegram_message_preview"] = message[:500]
            sent_rows.append(row)
            if notification.get("ok"):
                telegram_messages_sent += 1
            elif notification.get("status") not in {"disabled"}:
                telegram_messages_failed += 1
            if notification.get("ok") or telegram_notifier is not None:
                notified[str(card.get("alert_signature") or alert_signature(card))] = generated
        if selected:
            save_state({"notified": notified, "last_digest_at_utc": last_digest_at_utc}, state_json)
    summary = {
        "cards_seen": len(cards),
        "alert_candidates": sum(1 for card in cards if should_alert(card)),
        "alerts_enabled": enabled,
        "digest_enabled": digest_enabled,
        "digest_cooldown_minutes": digest_cooldown_minutes,
        "digest_suppression_reason": suppression_reason,
        "max_alerts_per_run": max_per_run,
        "max_digest_cards": max_digest_cards,
        "alerts_selected": len(selected),
        "alerts_sent": telegram_messages_sent,
        "alerts_failed": telegram_messages_failed,
        "notified_signatures": len(notified),
        "last_digest_at_utc": last_digest_at_utc,
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_near_deal_alert_watcher",
        "read_only": True,
        "source_paths": {
            "thermal_core_near_deal_watch": str(input_json),
            "state_json": str(state_json),
        },
        "summary": summary,
        "rows": sent_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Near-Deal Alert Watcher",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only alert watcher**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Cards seen: **{summary.get('cards_seen')}**",
        f"- Alert candidates: **{summary.get('alert_candidates')}**",
        f"- Selected/sent/failed: **{summary.get('alerts_selected')} / {summary.get('alerts_sent')} / {summary.get('alerts_failed')}**",
        f"- Alerts enabled: **{summary.get('alerts_enabled')}**",
        "",
        "| Status | Type | City | Side | Bucket | Missing |",
        "|---|---|---|---|---:|---|",
    ]
    rows_out = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    if not rows_out:
        lines.append("| - | - | - | - | - | No new near-deal alerts |")
    for row in rows_out:
        note = row.get("telegram_notification") if isinstance(row.get("telegram_notification"), Mapping) else {}
        lines.append(
            f"| {note.get('status')} | {row.get('card_type')} | {row.get('city')}/{row.get('icao')} | "
            f"{row.get('side')} | {row.get('bucket_c')} | {row.get('missing')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(
    payload: Mapping[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> None:
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")


def run_thermal_core_near_deal_alert_watcher(
    *,
    input_json: Path = INPUT_JSON,
    state_json: Path = STATE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    telegram_notifier: Optional[TelegramNotifier] = None,
) -> Dict[str, Any]:
    payload = build_payload(input_json=input_json, state_json=state_json, telegram_notifier=telegram_notifier)
    persist_payload(payload, output_json=output_json, output_md=output_md)
    return payload


def main() -> int:
    payload = run_thermal_core_near_deal_alert_watcher()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_near_deal_alert_watcher "
        f"selected={summary.get('alerts_selected')} "
        f"sent={summary.get('alerts_sent')} "
        f"failed={summary.get('alerts_failed')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
