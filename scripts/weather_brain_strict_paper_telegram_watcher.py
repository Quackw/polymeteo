#!/usr/bin/env python3
"""Telegram watcher for strict paper operator-watch signals.

This sends only paper-only operator-watch alerts from
weather_brain_strict_paper_signal_board. It never places orders, changes live
flags, or changes risk limits.
"""

from __future__ import annotations

from html import escape
import json
import math
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from core.project_runtime import project_alerts_enabled, telegram_outbound_enabled  # noqa: E402
from scripts.weather_brain_pre_flip_telegram_watcher import (  # noqa: E402
    broadcast_chat_ids,
    mask_chat_id,
    telegram_credential_status,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
INPUT_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_telegram_watcher.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_strict_paper_telegram_watcher.md"
STATE_JSON = data_file("weather_brain_strict_paper_telegram_state.json")

DEFAULT_MAX_ALERTS_PER_RUN = 5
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


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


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
    notified = payload.get("notified") if isinstance(payload, Mapping) else {}
    return {"notified": dict(notified) if isinstance(notified, Mapping) else {}}


def save_state(state: Mapping[str, Any], path: Path = STATE_JSON) -> None:
    write_json(
        path,
        {
            "updated_at_utc": now_utc(),
            "notified": dict(sorted((state.get("notified") or {}).items())),
        },
    )


def alert_signature(row: Mapping[str, Any]) -> str:
    return str(row.get("signal_signature") or "|".join(
        [
            str(row.get("local_date") or ""),
            str(row.get("icao") or "").upper(),
            str(row.get("strategy") or ""),
            str(row.get("side") or ""),
            str(row.get("strategy_bucket") or ""),
            str(row.get("entry_price") or ""),
        ]
    ))


def should_alert(row: Mapping[str, Any]) -> bool:
    if row.get("strict_paper_signal_candidate") is not True:
        return False
    if str(row.get("telegram_policy") or "") != "operator_watch_only":
        return False
    if row.get("paper_only") is False:
        return False
    if row.get("real_orders_sent") not in (None, 0):
        return False
    if row.get("live_flags_changed") is True or row.get("risk_limits_changed") is True:
        return False
    return True


def selected_alerts(cards: list[Mapping[str, Any]], *, state: Mapping[str, Any], max_alerts: int) -> list[Mapping[str, Any]]:
    notified = state.get("notified") if isinstance(state.get("notified"), Mapping) else {}
    candidates = [
        row for row in cards
        if should_alert(row) and alert_signature(row) not in notified
    ]
    candidates.sort(key=lambda row: (str(row.get("local_date") or ""), str(row.get("icao") or ""), str(row.get("strategy") or "")))
    return candidates[:max_alerts]


def fmt_price(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    return f"{parsed:.4f}".rstrip("0").rstrip(".")


def format_message(row: Mapping[str, Any]) -> str:
    city = str(row.get("city") or row.get("icao") or "Unknown")
    icao = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or "")
    strategy = str(row.get("strategy") or "")
    side = str(row.get("side") or "")
    bucket = str(row.get("strategy_bucket") or "")
    price = fmt_price(row.get("entry_price"))
    gate = str(row.get("weather_brain_gate") or "")
    reason = "strict paper supported, money-lane strategy, real market price"
    if gate:
        reason += f", {gate}"
    lines = [
        "🧠 <b>Strict paper watch signal</b>",
        "",
        f"Город: <b>{escape(city)}</b>",
        f"ICAO: <code>{escape(icao)}</code>",
        f"Дата: <b>{escape(local_date)}</b>",
        "",
        f"Стратегия: <code>{escape(strategy)}</code>",
        f"Side: <b>{escape(side)}</b>",
        f"Bucket: <b>{escape(bucket)}</b>",
        f"Entry price: <b>{escape(price)}</b>",
        "",
        "Статус: <b>paper-only / operator review</b>",
        "Live: <b>OFF</b>",
        "Orders: <b>0</b>",
        f"Причина: {escape(reason)}",
        "",
        "Это не live-сделка и не приказ на вход. Это watch-сигнал для наблюдения и последующего closeout.",
    ]
    return "\n".join(lines)


def send_notification(message: str, telegram_notifier: Optional[TelegramNotifier] = None) -> Dict[str, Any]:
    if telegram_notifier is not None:
        payload = telegram_notifier(message)
        ok = bool(isinstance(payload, Mapping) and payload.get("ok"))
        return {"status": "sent" if ok else "failed", "ok": ok, "payload": dict(payload)}
    try:
        from project_config import (  # noqa: WPS433
            TELEGRAM_BOT_TOKEN,
            TELEGRAM_CHAT_ID,
            TRADING_TELEGRAM_BOT_TOKEN,
            TRADING_TELEGRAM_CHAT_ID,
        )
        from core.project_runtime import send_telegram, send_trading_telegram  # noqa: WPS433

        if TRADING_TELEGRAM_BOT_TOKEN and TRADING_TELEGRAM_CHAT_ID:
            payload = send_trading_telegram(message, source="WeatherBrainStrictPaperTG")
            primary_chat_id = str(TRADING_TELEGRAM_CHAT_ID)
            primary_route = "trading"
        elif TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
            payload = send_telegram(message, source="WeatherBrainStrictPaperTG")
            primary_chat_id = str(TELEGRAM_CHAT_ID)
            primary_route = "default"
        else:
            return {"status": "skipped_missing_telegram_credentials", "ok": False}
        extra_results = []
        fanout_chat_ids = broadcast_chat_ids(primary_chat_id=primary_chat_id)
        can_fanout_default = bool(TELEGRAM_BOT_TOKEN)
        for chat_id in fanout_chat_ids:
            if not can_fanout_default:
                extra_results.append(
                    {
                        "chat_id_masked": mask_chat_id(chat_id),
                        "ok": False,
                        "status": "skipped_missing_default_bot_token",
                    }
                )
                continue
            extra_payload = send_telegram(message, chat_id=chat_id, source="WeatherBrainStrictPaperTGExtra")
            extra_results.append(
                {
                    "chat_id_masked": mask_chat_id(chat_id),
                    "ok": bool(isinstance(extra_payload, Mapping) and extra_payload.get("ok")),
                    "status": "sent" if isinstance(extra_payload, Mapping) and extra_payload.get("ok") else "failed",
                }
            )
    except Exception as exc:  # pragma: no cover - alert loop must not break.
        return {"status": "error", "ok": False, "error_type": type(exc).__name__, "error": str(exc)}
    primary_ok = bool(isinstance(payload, Mapping) and payload.get("ok"))
    extra_ok = all(item.get("ok") for item in extra_results) if extra_results else True
    return {
        "status": "sent" if primary_ok and extra_ok else "partial_or_failed" if primary_ok else "failed",
        "ok": primary_ok,
        "all_targets_ok": primary_ok and extra_ok,
        "primary_ok": primary_ok,
        "primary_route": primary_route,
        "extra_results": extra_results,
        "fanout_targets": len(extra_results),
    }


def delivery_accepted(notification: Mapping[str, Any]) -> bool:
    return bool(notification.get("ok") or notification.get("primary_ok"))


def build_payload(
    *,
    input_json: Path = INPUT_JSON,
    state_json: Path = STATE_JSON,
    generated_at_utc: Optional[str] = None,
    alerts_enabled: Optional[bool] = None,
    max_alerts: int = DEFAULT_MAX_ALERTS_PER_RUN,
    telegram_notifier: Optional[TelegramNotifier] = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    source = read_json(input_json, {})
    state = load_state(state_json)
    cards = rows(source)
    alert_gate_enabled = True if telegram_notifier is not None else project_alerts_enabled()
    outbound_enabled = True if telegram_notifier is not None else telegram_outbound_enabled()
    enabled = (
        alert_gate_enabled
        and outbound_enabled
        and bool_env("POLYMETEO_STRICT_PAPER_TG_ALERTS_ENABLED", False)
        if alerts_enabled is None
        else alerts_enabled
    )
    max_per_run = int_env("POLYMETEO_STRICT_PAPER_TG_MAX_ALERTS_PER_RUN", max_alerts)
    selected = selected_alerts(cards, state=state, max_alerts=max_per_run if enabled else 0)
    credential_status = telegram_credential_status(telegram_notifier=telegram_notifier)
    notified = dict(state.get("notified") or {})
    sent_rows: list[dict[str, Any]] = []
    sent = 0
    failed = 0
    for card in selected:
        message = format_message(card)
        notification = send_notification(message, telegram_notifier=telegram_notifier) if enabled else {"status": "disabled", "ok": False}
        row = dict(card)
        row["telegram_notification"] = notification
        row["telegram_message_preview"] = message[:800]
        sent_rows.append(row)
        if delivery_accepted(notification):
            sent += 1
        elif notification.get("status") not in {"disabled"}:
            failed += 1
        if delivery_accepted(notification) or telegram_notifier is not None:
            notified[alert_signature(card)] = generated
    if selected:
        save_state({"notified": notified}, state_json)
    by_strategy = Counter(str(row.get("strategy") or "") for row in cards if should_alert(row))
    summary = {
        "cards_seen": len(cards),
        "alert_candidates": sum(1 for row in cards if should_alert(row)),
        "by_candidate_strategy": dict(by_strategy),
        "alerts_enabled": enabled,
        "project_alerts_gate_enabled": alert_gate_enabled,
        "telegram_outbound_enabled": outbound_enabled,
        "max_alerts_per_run": max_per_run,
        "alerts_selected": len(selected),
        "alerts_sent": sent,
        "alerts_failed": failed,
        "selected": len(selected),
        "sent": sent,
        "failed": failed,
        "notified_signatures": len(notified),
        "telegram_ready": bool(credential_status.get("ready")),
        "telegram_route": credential_status.get("preferred_route"),
        "route": credential_status.get("preferred_route"),
        "outbound_enabled": outbound_enabled,
        "telegram_missing_credentials": credential_status.get("missing") or [],
        "telegram_extra_chat_ids": credential_status.get("extra_chat_ids") or [],
        "telegram_started_chat_ids": credential_status.get("started_chat_ids") or [],
        "telegram_policy": "strict_paper_operator_watch_only",
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "generated_at": generated,
        "mode": "weather_brain_strict_paper_telegram_watcher",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "selected": len(selected),
        "sent": sent,
        "failed": failed,
        "notified_signatures": len(notified),
        "route_mode": credential_status.get("preferred_route"),
        "outbound_enabled": outbound_enabled,
        "summary": summary,
        "telegram_credential_status": credential_status,
        "rows": sent_rows,
        "source_paths": {
            "input_json": str(input_json),
            "state_json": str(state_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Strict Paper Telegram Watcher",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **paper-only operator-watch Telegram watcher**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Candidates: **{summary.get('alert_candidates')}**",
        f"- Selected/sent/failed: **{summary.get('alerts_selected')} / {summary.get('alerts_sent')} / {summary.get('alerts_failed')}**",
        f"- Alerts enabled: **{summary.get('alerts_enabled')}**",
        f"- Telegram policy: **{summary.get('telegram_policy')}**",
        "",
        "| Notify | ICAO | Strategy | Side | Bucket | Price |",
        "|---|---:|---|---:|---:|---:|",
    ]
    rows_out = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    if not rows_out:
        lines.append("| - | - | - | - | - | - |")
    for row in rows_out:
        note = row.get("telegram_notification") if isinstance(row.get("telegram_notification"), Mapping) else {}
        lines.append(
            f"| {note.get('status')} | `{row.get('icao')}` | {row.get('strategy')} | "
            f"{row.get('side')} | {row.get('strategy_bucket')} | {row.get('entry_price')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(payload: Mapping[str, Any], *, output_json: Path = OUTPUT_JSON, output_md: Path = OUTPUT_MD) -> None:
    write_json(output_json, payload)
    output_md.write_text(render_markdown(payload), encoding="utf-8")


def run_weather_brain_strict_paper_telegram_watcher(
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
    payload = run_weather_brain_strict_paper_telegram_watcher()
    summary = payload.get("summary") or {}
    print(
        "weather_brain_strict_paper_telegram_watcher "
        f"selected={summary.get('alerts_selected')} "
        f"sent={summary.get('alerts_sent')} "
        f"failed={summary.get('alerts_failed')} "
        f"enabled={summary.get('alerts_enabled')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
