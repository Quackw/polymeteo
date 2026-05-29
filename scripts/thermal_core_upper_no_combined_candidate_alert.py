#!/usr/bin/env python3
"""Watch for a current combined Upper NO strict manual micro-live candidate.

Read-only. This script never places orders and never changes live flags. It
only raises an operator alert when the combined strict-fresh layer is already
approved for manual review and a current candidate passes the strict entry cap.
"""

from __future__ import annotations

from html import escape
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
COMBINED_AUDIT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_combined_live_candidate_audit.json"
EARLY_EXECUTOR_JSON = ANALYSIS_DIR / "thermal_core_upper_no_early_executor.json"
QUOTE_ENRICHER_JSON = ANALYSIS_DIR / "thermal_core_quote_enricher.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_combined_candidate_alert.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_upper_no_combined_candidate_alert.md"
STATE_JSON = data_file("thermal_core_upper_no_combined_candidate_alert_state.json")

ALLOWED_LABELS = {"post_peak_upper_NO", "pre_peak_stall_upper_NO"}
STRICT_CAP = 0.08
MIN_TICK = 0.01
MAX_SOURCE_TEMP_AGE_MIN = 30.0
MAX_ARTIFACT_AGE_MIN = 180.0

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


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def rows(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, Mapping)]
    return []


def source_artifact_age_min(source_generated_at: Any, generated_at: str) -> Optional[float]:
    source_dt = parse_utc(source_generated_at)
    generated_dt = parse_utc(generated_at)
    if source_dt is None or generated_dt is None:
        return None
    return round((generated_dt - source_dt).total_seconds() / 60.0, 3)


def candidate_label(row: Mapping[str, Any]) -> str:
    return str(row.get("thermal_core_label") or row.get("label") or "")


def candidate_price(row: Mapping[str, Any]) -> Optional[float]:
    for key in ("candidate_no_price", "candidate_side_price", "no_price", "price"):
        parsed = safe_float(row.get(key))
        if parsed is not None:
            return parsed
    return None


def blocker_reasons(
    row: Mapping[str, Any],
    *,
    combined_ready: bool,
    artifact_age_min: Optional[float],
) -> list[str]:
    blockers: list[str] = []
    label = candidate_label(row)
    price = candidate_price(row)
    if not combined_ready:
        blockers.append("combined_strict_layer_not_ready")
    if label not in ALLOWED_LABELS:
        blockers.append(f"label_not_allowed:{label or 'missing'}")
    if str(row.get("side") or "").upper() != "NO":
        blockers.append("side_not_no")
    if price is None:
        blockers.append("missing_no_price")
    elif price < MIN_TICK:
        blockers.append(f"price_below_tick:{price:.3f}<{MIN_TICK:.3f}")
    elif price > STRICT_CAP:
        blockers.append(f"price_above_strict_cap:{price:.3f}>{STRICT_CAP:.3f}")
    source_age = safe_float(row.get("thermal_core_actual_temp_age_min"))
    if source_age is None:
        blockers.append("missing_source_age")
    elif source_age > MAX_SOURCE_TEMP_AGE_MIN:
        blockers.append(f"source_stale:{source_age:.1f}m>{MAX_SOURCE_TEMP_AGE_MIN:.1f}m")
    if artifact_age_min is None:
        blockers.append("missing_early_executor_generated_at")
    elif artifact_age_min > MAX_ARTIFACT_AGE_MIN:
        blockers.append(f"artifact_stale:{artifact_age_min:.1f}m>{MAX_ARTIFACT_AGE_MIN:.1f}m")
    if row.get("no_auto_execution") is not True:
        blockers.append("missing_no_auto_execution_guard")
    return blockers


def candidate_signature(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("local_date") or ""),
            str(row.get("icao") or "").upper(),
            candidate_label(row),
            "NO",
            str(row.get("bucket_c") or ""),
            f"{candidate_price(row) or 0.0:.3f}",
        ]
    )


def candidate_key(row: Mapping[str, Any]) -> tuple[str, str, str, str, str]:
    bucket = safe_float(row.get("bucket_c"))
    bucket_key = "" if bucket is None else f"{bucket:g}"
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("local_date") or ""),
        candidate_label(row),
        "NO",
        bucket_key,
    )


def quote_rows_by_key(payload: Any) -> dict[tuple[str, str, str, str, str], Mapping[str, Any]]:
    lookup: dict[tuple[str, str, str, str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        if candidate_label(row) not in ALLOWED_LABELS:
            continue
        if str(row.get("side") or "").upper() != "NO":
            continue
        key = candidate_key(row)
        if all(key):
            lookup[key] = row
    return lookup


def merge_fresh_quote(candidate: Mapping[str, Any], quote_row: Mapping[str, Any] | None) -> Dict[str, Any]:
    row = dict(candidate)
    if not quote_row:
        row["urgent_quote_status"] = "missing_fresh_quote_enrichment"
        return row
    original_price = candidate_price(row)
    fresh_price = candidate_price(
        {
            "candidate_no_price": quote_row.get("fresh_price"),
            "candidate_side_price": quote_row.get("fresh_no_price"),
            "no_price": quote_row.get("no_price"),
            "price": quote_row.get("price"),
        }
    )
    row["urgent_quote_status"] = quote_row.get("quote_status") or "ok"
    row["urgent_original_no_price"] = original_price
    row["urgent_fresh_no_price"] = fresh_price
    row["urgent_quote_updated_at_utc"] = quote_row.get("quote_updated_at_utc")
    row["candidate_no_price"] = fresh_price if fresh_price is not None else original_price
    row["candidate_side_price"] = fresh_price if fresh_price is not None else original_price
    row["fresh_no_price"] = fresh_price
    row["fresh_yes_price"] = quote_row.get("fresh_yes_price")
    row["no_token_id"] = quote_row.get("no_token_id") or row.get("no_token_id")
    row["yes_token_id"] = quote_row.get("yes_token_id") or row.get("yes_token_id")
    row["token_bridge_status"] = quote_row.get("token_bridge_status") or row.get("token_bridge_status")
    if original_price is not None and fresh_price is not None and fresh_price > STRICT_CAP:
        row["urgent_repriced_before_alert"] = f"{original_price:.3f}->{fresh_price:.3f}"
    return row


def normalize_candidate(row: Mapping[str, Any], *, blockers: Sequence[str]) -> Dict[str, Any]:
    price = candidate_price(row)
    return {
        "alert_signature": candidate_signature(row),
        "alert_type": "upper_NO_strict_fresh_combined_urgent_candidate",
        "manual_review_only": True,
        "real_money_order_sent": False,
        "city": row.get("city") or row.get("icao"),
        "icao": str(row.get("icao") or "").upper(),
        "local_date": row.get("local_date"),
        "label": candidate_label(row),
        "side": "NO",
        "bucket_c": row.get("bucket_c"),
        "price": price,
        "polymarket_url": row.get("polymarket_url"),
        "source_age_min": safe_float(row.get("thermal_core_actual_temp_age_min")),
        "source_timestamp_utc": row.get("source_timestamp_utc") or row.get("thermal_core_latest_utc"),
        "reason": row.get("reason") or row.get("thermal_core_reason"),
        "urgent_quote_status": row.get("urgent_quote_status"),
        "urgent_original_no_price": row.get("urgent_original_no_price"),
        "urgent_fresh_no_price": row.get("urgent_fresh_no_price"),
        "urgent_quote_updated_at_utc": row.get("urgent_quote_updated_at_utc"),
        "urgent_repriced_before_alert": row.get("urgent_repriced_before_alert"),
        "no_token_id": row.get("no_token_id"),
        "token_bridge_status": row.get("token_bridge_status"),
        "blockers": list(blockers),
        "passes_combined_strict_candidate_gate": not blockers,
    }


def load_state(path: Path) -> Dict[str, Any]:
    payload = read_json(path, {})
    notified = payload.get("notified") if isinstance(payload, Mapping) else {}
    return {"notified": dict(notified) if isinstance(notified, Mapping) else {}}


def save_state(path: Path, notified: Mapping[str, Any], generated_at: str) -> None:
    write_json(path, {"updated_at_utc": generated_at, "notified": dict(sorted(notified.items()))})


def format_message(candidate: Mapping[str, Any], *, combined_wins: Any, combined_losses: Any) -> str:
    price = safe_float(candidate.get("price"))
    city = str(candidate.get("city") or candidate.get("icao") or "?")
    icao = str(candidate.get("icao") or "").upper()
    reason = str(candidate.get("reason") or "combined strict candidate").strip()
    url = str(candidate.get("polymarket_url") or "").strip()
    lines = [
        "⚡ <b>Upper NO strict: URGENT micro-live кандидат</b>",
        "Окно может закрыться за минуты. Авто-торговля включается только через live-corridor.",
        f"NO {escape(city)} {escape(icao)} · bucket {escape(str(candidate.get('bucket_c')))} · {escape(str(candidate.get('local_date')))}",
        f"Label: <code>{escape(str(candidate.get('label')))}</code>",
        f"Цена NO: <b>{'n/a' if price is None else f'{price:.3f}'}</b> · cap: <b>{STRICT_CAP:.3f}</b>",
        f"Evidence: <b>{escape(str(combined_wins))}/{escape(str(combined_losses))}</b> combined strict fresh",
        "Лимит пилота: $1, max 1 open, решение только вручную.",
        f"Почему: {escape(reason[:260])}",
    ]
    if url:
        lines.append(escape(url))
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
        from project_runtime import send_telegram, send_trading_telegram  # noqa: WPS433

        if TRADING_TELEGRAM_BOT_TOKEN and TRADING_TELEGRAM_CHAT_ID:
            payload = send_trading_telegram(message, source="UpperNOCombinedTG")
        elif TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
            payload = send_telegram(message, source="UpperNOCombinedTG")
        else:
            return {"status": "skipped_missing_telegram_credentials", "ok": False}
    except Exception as exc:  # pragma: no cover - alerts must not break scans.
        return {"status": "error", "ok": False, "error_type": type(exc).__name__, "error": str(exc)}
    ok = bool(isinstance(payload, Mapping) and payload.get("ok"))
    return {"status": "sent" if ok else "failed", "ok": ok}


def build_payload(
    *,
    combined_audit_json: Path = COMBINED_AUDIT_JSON,
    early_executor_json: Path = EARLY_EXECUTOR_JSON,
    quote_enricher_json: Path = QUOTE_ENRICHER_JSON,
    state_json: Path = STATE_JSON,
    generated_at_utc: Optional[str] = None,
    alerts_enabled: Optional[bool] = None,
    telegram_notifier: Optional[TelegramNotifier] = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    combined = read_json(combined_audit_json, {})
    early = read_json(early_executor_json, {})
    quote_lookup = quote_rows_by_key(read_json(quote_enricher_json, {}))
    combined_summary = combined.get("combined_strict_summary") if isinstance(combined.get("combined_strict_summary"), Mapping) else {}
    combined_ready = combined.get("manual_micro_live_ready") is True
    artifact_age = source_artifact_age_min(early.get("generated_at_utc"), generated)
    candidates: list[Dict[str, Any]] = []
    for row in rows(early):
        if candidate_label(row) not in ALLOWED_LABELS:
            continue
        current_row = merge_fresh_quote(row, quote_lookup.get(candidate_key(row)))
        blockers = blocker_reasons(current_row, combined_ready=combined_ready, artifact_age_min=artifact_age)
        quote_status = str(current_row.get("urgent_quote_status") or "")
        if quote_status == "missing_fresh_quote_enrichment":
            blockers.append("missing_fresh_quote_enrichment")
        elif quote_status not in {"ok", "live", "fresh"}:
            blockers.append(f"fresh_quote_not_ok:{quote_status or 'missing'}")
        if current_row.get("urgent_repriced_before_alert"):
            blockers.append(f"repriced_before_urgent_alert:{current_row['urgent_repriced_before_alert']}")
        candidates.append(normalize_candidate(current_row, blockers=blockers))
    actionable = [row for row in candidates if row.get("passes_combined_strict_candidate_gate") is True]
    actionable.sort(key=lambda row: (safe_float(row.get("price"), 999.0) or 999.0, str(row.get("icao") or "")))
    selected = actionable[:1]
    enabled = bool_env("POLYMETEO_UPPER_NO_COMBINED_TG_ALERTS_ENABLED", False) if alerts_enabled is None else alerts_enabled
    state = load_state(state_json)
    notified = dict(state.get("notified") or {})
    sent_rows: list[Dict[str, Any]] = []
    alerts_sent = 0
    alerts_failed = 0
    for candidate in selected:
        signature = str(candidate.get("alert_signature") or "")
        row = dict(candidate)
        if signature in notified:
            row["telegram_notification"] = {"status": "already_notified", "ok": False}
            row["telegram_message_preview"] = ""
        else:
            message = format_message(
                candidate,
                combined_wins=combined_summary.get("wins"),
                combined_losses=combined_summary.get("losses_or_flat"),
            )
            notification = send_notification(message, telegram_notifier=telegram_notifier) if enabled else {"status": "disabled", "ok": False}
            row["telegram_notification"] = notification
            row["telegram_message_preview"] = message[:600]
            if notification.get("ok"):
                alerts_sent += 1
                notified[signature] = generated
            elif telegram_notifier is not None:
                notified[signature] = generated
            elif notification.get("status") not in {"disabled"}:
                alerts_failed += 1
        sent_rows.append(row)
    if selected:
        save_state(state_json, notified, generated)
    summary = {
        "combined_ready": combined_ready,
        "combined_wins": combined_summary.get("wins"),
        "combined_losses_or_flat": combined_summary.get("losses_or_flat"),
        "early_executor_artifact_age_min": artifact_age,
        "candidates_seen": len(candidates),
        "actionable_candidates": len(actionable),
        "alerts_enabled": enabled,
        "alerts_selected": len(selected),
        "alerts_sent": alerts_sent,
        "alerts_failed": alerts_failed,
        "notified_signatures": len(notified),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_upper_no_combined_candidate_alert",
        "read_only": True,
        "real_money_order_sent": False,
        "micro_live_enabled": False,
        "operator_approval_required": True,
        "source_paths": {
            "combined_audit_json": str(combined_audit_json),
            "early_executor_json": str(early_executor_json),
            "quote_enricher_json": str(quote_enricher_json),
            "state_json": str(state_json),
        },
        "policy": {
            "allowed_labels": sorted(ALLOWED_LABELS),
            "entry_no_price_min": MIN_TICK,
            "entry_no_price_max": STRICT_CAP,
            "max_source_temp_age_min": MAX_SOURCE_TEMP_AGE_MIN,
            "max_artifact_age_min": MAX_ARTIFACT_AGE_MIN,
            "stake_usd": 1.0,
            "manual_review_only": True,
        },
        "summary": summary,
        "selected_rows": sent_rows,
        "candidate_rows": candidates,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Combined Upper NO Candidate Alert",
        "",
        "Read-only watcher. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Combined ready: **{summary.get('combined_ready')}**",
        f"- Evidence wins/loss-flat: **{summary.get('combined_wins')} / {summary.get('combined_losses_or_flat')}**",
        f"- Early executor artifact age min: **{summary.get('early_executor_artifact_age_min')}**",
        f"- Candidates/actionable/selected: **{summary.get('candidates_seen')} / {summary.get('actionable_candidates')} / {summary.get('alerts_selected')}**",
        f"- Telegram sent/failed: **{summary.get('alerts_sent')} / {summary.get('alerts_failed')}**",
        "",
        "## Selected",
        "",
        "| status | city | label | side | bucket | price | blockers |",
        "|---|---|---|---|---:|---:|---|",
    ]
    selected = payload.get("selected_rows") if isinstance(payload.get("selected_rows"), list) else []
    if not selected:
        lines.append("| - | - | - | - | - | - | No current clean strict candidate |")
    for row in selected:
        note = row.get("telegram_notification") if isinstance(row.get("telegram_notification"), Mapping) else {}
        blockers = row.get("blockers") if isinstance(row.get("blockers"), list) else []
        lines.append(
            f"| {note.get('status')} | {row.get('city')}/{row.get('icao')} | {row.get('label')} | "
            f"{row.get('side')} | {row.get('bucket_c')} | {row.get('price')} | {', '.join(map(str, blockers)) or '-'} |"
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


def run_thermal_core_upper_no_combined_candidate_alert(
    *,
    combined_audit_json: Path = COMBINED_AUDIT_JSON,
    early_executor_json: Path = EARLY_EXECUTOR_JSON,
    quote_enricher_json: Path = QUOTE_ENRICHER_JSON,
    state_json: Path = STATE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    telegram_notifier: Optional[TelegramNotifier] = None,
) -> Dict[str, Any]:
    payload = build_payload(
        combined_audit_json=combined_audit_json,
        early_executor_json=early_executor_json,
        quote_enricher_json=quote_enricher_json,
        state_json=state_json,
        telegram_notifier=telegram_notifier,
    )
    persist_payload(payload, output_json=output_json, output_md=output_md)
    return payload


def main() -> int:
    payload = run_thermal_core_upper_no_combined_candidate_alert()
    summary = payload["summary"]
    print(
        "thermal_core_upper_no_combined_candidate_alert "
        f"actionable={summary.get('actionable_candidates')} "
        f"selected={summary.get('alerts_selected')} "
        f"sent={summary.get('alerts_sent')} "
        f"failed={summary.get('alerts_failed')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
