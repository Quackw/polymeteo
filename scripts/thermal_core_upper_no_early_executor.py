#!/usr/bin/env python3
"""Early shadow executor for cheap upper-bucket NO setups.

This catches Moscow/London/Shanghai-style upper-bucket NO lags before the
regular quote/corridor chain sees a fully repriced market.  It never places
real orders and never changes live flags.
"""

from __future__ import annotations

import csv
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
INPUT_JSON = ANALYSIS_DIR / "thermal_core_candidate_generator.json"
SOURCE_AUDIT_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_early_executor.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_upper_no_early_executor.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_upper_no_early_executor.csv"
STATE_JSON = data_file("thermal_core_upper_no_early_executor_state.json")
EARLY_ORDERS_JSONL = data_file("thermal_core_upper_no_early_orders.jsonl")

TARGET_LABELS = {"post_peak_upper_NO", "pre_peak_stall_upper_NO"}
MIN_PRICE = 0.01
MAX_ENTRY_NO = 0.35
PRIME_MIN_ENTRY_NO = 0.15
MAX_ACTUAL_TEMP_AGE_MIN = 30.0
PRICE_BAND_STEP = 0.025
DEFAULT_MAX_ALERTS_PER_RUN = 4
DEFAULT_STAKE_USD = 1.0
TARGET_EXIT_NO = 0.70
STOP_EXIT_NO = 0.08
TIMEOUT_MINUTES = 120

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
        return max(0, int(raw))
    except ValueError:
        return default


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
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


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    saved = [dict(row) for row in rows]
    if not saved:
        return []
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in saved:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return saved


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def source_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows") if isinstance(payload, Mapping) else None
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def audit_by_icao(payload: Mapping[str, Any]) -> Dict[str, Mapping[str, Any]]:
    output: Dict[str, Mapping[str, Any]] = {}
    for row in source_rows(payload):
        icao = str(row.get("icao") or "").upper()
        if icao:
            output[icao] = row
    return output


def price_for(row: Mapping[str, Any]) -> Optional[float]:
    return safe_float(row.get("candidate_side_price"), safe_float(row.get("candidate_no_price"), safe_float(row.get("price"))))


def price_band(price: Optional[float]) -> str:
    if price is None:
        return "na"
    return f"{round(math.floor(price / PRICE_BAND_STEP + 0.5) * PRICE_BAND_STEP, 3):.3f}"


def load_state(path: Path = STATE_JSON) -> Dict[str, Any]:
    payload = read_json(path, {})
    if not isinstance(payload, Mapping):
        return {"executed": {}, "notified": {}}
    return {
        "executed": dict(payload.get("executed") or {}),
        "notified": dict(payload.get("notified") or {}),
    }


def save_state(state: Mapping[str, Any], path: Path = STATE_JSON) -> None:
    write_json(
        path,
        {
            "updated_at_utc": now_utc(),
            "executed": dict(sorted((state.get("executed") or {}).items())),
            "notified": dict(sorted((state.get("notified") or {}).items())),
        },
    )


def signal_signature(row: Mapping[str, Any], price: Optional[float]) -> str:
    return "|".join(
        [
            str(row.get("local_date") or ""),
            str(row.get("icao") or "").upper(),
            str(row.get("thermal_core_label") or ""),
            str(row.get("side") or "").upper(),
            str(row.get("bucket_c") or ""),
            price_band(price),
        ]
    )


def classify_candidate(row: Mapping[str, Any], source_audit: Optional[Mapping[str, Any]] = None) -> tuple[str, list[str]]:
    blockers: list[str] = []
    label = str(row.get("thermal_core_label") or "")
    if label not in TARGET_LABELS:
        blockers.append("not_upper_no_lag_label")
    if str(row.get("side") or "").upper() != "NO":
        blockers.append("side_not_no")
    price = price_for(row)
    if price is None:
        blockers.append("missing_candidate_no_price")
    elif price < MIN_PRICE:
        blockers.append(f"price_below_tick:{price:.3f}<{MIN_PRICE:.3f}")
    elif price > MAX_ENTRY_NO:
        blockers.append(f"candidate_no_above_early_cap:{price:.3f}>{MAX_ENTRY_NO:.3f}")
    bucket = safe_float(row.get("bucket_c"))
    actual_bucket = safe_float(row.get("actual_market_bucket"))
    if bucket is None or actual_bucket is None:
        blockers.append("missing_bucket_or_actual_bucket")
    elif bucket <= actual_bucket:
        blockers.append(f"not_upper_bucket:{bucket:g}<={actual_bucket:g}")
    source_text = " ".join(
        str(row.get(key) or "").lower()
        for key in ("thermal_core_class", "thermal_core_source_risk", "thermal_core_city_passport_status")
    )
    if "source_conflict" in source_text or "source_divergence" in source_text:
        blockers.append("source_conflict")
    if "degraded_actual_bucket_required" in source_text or "city_passport_degraded" in source_text:
        blockers.append("city_passport_degraded")
    if str(row.get("thermal_core_fresh_for_live")).lower() in {"0", "false", "no"}:
        blockers.append("actual_temp_not_fresh")
    age = safe_float(row.get("thermal_core_actual_temp_age_min"))
    if age is not None and age > MAX_ACTUAL_TEMP_AGE_MIN:
        blockers.append(f"actual_temp_stale:{age:.1f}m>{MAX_ACTUAL_TEMP_AGE_MIN:.1f}m")
    points = safe_float(row.get("thermal_core_points"))
    if points is not None and points < 3:
        blockers.append(f"thermal_trace_too_short:{points:.0f}<3")
    audit = source_audit or {}
    issues = {item for item in str(audit.get("issues") or "").split("|") if item}
    hard_issues = {
        "source_conflict",
        "actual_bucket_missing",
        "actual_bucket_not_scanned",
        "obs_signal_stale_over_25m",
        "topology_fetch_failed",
    }
    for issue in sorted(issues & hard_issues):
        blockers.append(f"source_audit_{issue}")
    source_grade = str(audit.get("source_grade") or "").strip().upper()
    if source_grade in {"D", "F"}:
        blockers.append(f"source_audit_grade_{source_grade}")
    return ("actionable_shadow" if not blockers else "blocked", blockers)


def early_order_from_row(row: Mapping[str, Any], *, generated_at_utc: str) -> Dict[str, Any]:
    price = price_for(row) or 0.0
    stake = DEFAULT_STAKE_USD
    shares = round(stake / price, 4) if price > 0 else None
    return {
        "schema_version": 1,
        "timestamp_utc": generated_at_utc,
        "mode": "upper_bucket_no_lag_early_shadow_executor",
        "execution_logged_only": True,
        "paper_execution": True,
        "real_polymarket_order_sent": False,
        "would_place_live_if_enabled": False,
        "promotion_required_before_live": True,
        "hold_to_settlement_allowed": False,
        "entry_policy": "upper_bucket_no_lag_early_repricing",
        "exit_policy": "target_stop_timeout",
        "target_exit_no_price": TARGET_EXIT_NO,
        "stop_exit_no_price": STOP_EXIT_NO,
        "timeout_minutes": TIMEOUT_MINUTES,
        "stake_usd": stake,
        "simulated_shares": shares,
        "price": round(price, 6),
        "side": "NO",
        "bucket_c": safe_float(row.get("bucket_c")),
        "market_unit": row.get("market_unit") or row.get("bucket_unit"),
        "bucket_display": row.get("thermal_core_bucket_display") or row.get("candidate_contract_label") or row.get("bucket_c"),
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city") or row.get("icao"),
        "local_date": row.get("local_date"),
        "thermal_core_label": row.get("thermal_core_label"),
        "actual_market_bucket": row.get("actual_market_bucket"),
        "current_market_bucket": row.get("current_market_bucket"),
        "candidate_yes_price": row.get("candidate_yes_price"),
        "candidate_market_price_timestamp_utc": row.get("candidate_market_price_timestamp_utc"),
        "thermal_core_actual_temp_age_min": row.get("thermal_core_actual_temp_age_min"),
        "thermal_core_warm_rate_60m_c_h": row.get("thermal_core_warm_rate_60m_c_h"),
        "thermal_core_expected_remaining_gain_c": row.get("thermal_core_expected_remaining_gain_c"),
        "polymarket_url": row.get("polymarket_url"),
        "early_signal_signature": signal_signature(row, price),
        "source": "thermal_core_upper_no_early_executor",
    }


def format_alert(row: Mapping[str, Any]) -> str:
    price = safe_float(row.get("price"))
    bucket = row.get("bucket_display") or row.get("bucket_c")
    band = "prime 0.15-0.35" if price is not None and price >= PRIME_MIN_ENTRY_NO else "deep misprice <0.15"
    lines = [
        "⚡️ <b>Upper bucket NO early</b>",
        f"NO {escape(str(row.get('city') or row.get('icao') or '?'))} <code>{escape(str(row.get('icao') or ''))}</code>",
        f"Бакет: <b>{escape(str(bucket))}</b> · дата: <b>{escape(str(row.get('local_date') or '?'))}</b>",
        f"Цена candidate NO: <b>{'n/a' if price is None else f'{price:.3f}'}</b> · band: <b>{escape(band)}</b>",
        f"Класс: <b>{escape(str(row.get('thermal_core_label') or '?'))}</b>",
        "Режим: shadow early executor, без live-ордера. Нужен exit proof перед micro-live.",
    ]
    url = str(row.get("polymarket_url") or "").strip()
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
        from core.project_runtime import send_telegram, send_trading_telegram  # noqa: WPS433

        if TRADING_TELEGRAM_BOT_TOKEN and TRADING_TELEGRAM_CHAT_ID:
            payload = send_trading_telegram(message, source="UpperNOEarlyTG")
        elif TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
            payload = send_telegram(message, source="UpperNOEarlyTG")
        else:
            return {"status": "skipped_missing_telegram_credentials", "ok": False}
    except Exception as exc:  # pragma: no cover
        return {"status": "error", "ok": False, "error_type": type(exc).__name__, "error": str(exc)}
    ok = bool(isinstance(payload, Mapping) and payload.get("ok"))
    return {"status": "sent" if ok else "failed", "ok": ok}


def build_payload(
    *,
    input_json: Path = INPUT_JSON,
    source_audit_json: Path = SOURCE_AUDIT_JSON,
    state_json: Path = STATE_JSON,
    generated_at_utc: Optional[str] = None,
    max_alerts: int = DEFAULT_MAX_ALERTS_PER_RUN,
    alerts_enabled: Optional[bool] = None,
    telegram_notifier: Optional[TelegramNotifier] = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    alert_gate_enabled = True if telegram_notifier is not None else project_alerts_enabled()
    enabled = (
        alert_gate_enabled
        and bool_env("POLYMETEO_UPPER_NO_EARLY_ALERTS_ENABLED", True)
        if alerts_enabled is None
        else alerts_enabled
    )
    max_per_run = int_env("POLYMETEO_UPPER_NO_EARLY_MAX_ALERTS_PER_RUN", max_alerts)
    if not enabled:
        max_per_run = 0
    payload = read_json(input_json, {})
    audit_payload = read_json(source_audit_json, {})
    audits = audit_by_icao(audit_payload if isinstance(audit_payload, Mapping) else {})
    state = load_state(state_json)
    executed = dict(state.get("executed") or {})
    notified = dict(state.get("notified") or {})

    candidates: list[Dict[str, Any]] = []
    early_orders: list[Dict[str, Any]] = []
    for source in source_rows(payload if isinstance(payload, Mapping) else {}):
        if str(source.get("thermal_core_label") or "") not in TARGET_LABELS:
            continue
        row = dict(source)
        price = price_for(row)
        audit = audits.get(str(row.get("icao") or "").upper()) or {}
        verdict, blockers = classify_candidate(row, audit)
        signature = signal_signature(row, price)
        row.update(
            {
                "early_executor_decision": verdict,
                "early_executor_blockers": blockers,
                "early_signal_signature": signature,
                "candidate_side_price": price,
                "price_band": price_band(price),
                "source_audit_status": audit.get("status"),
                "source_audit_grade": audit.get("source_grade"),
                "source_audit_issues": audit.get("issues"),
            }
        )
        candidates.append(row)
        if verdict != "actionable_shadow" or signature in executed:
            continue
        order = early_order_from_row(row, generated_at_utc=generated)
        early_orders.append(order)
        executed[signature] = generated

    alert_rows: list[Dict[str, Any]] = []
    actionable = [row for row in candidates if row.get("early_executor_decision") == "actionable_shadow"]
    actionable.sort(key=lambda row: (safe_float(row.get("candidate_side_price"), 1.0) or 1.0, str(row.get("city") or "")))
    for row in actionable:
        signature = str(row.get("early_signal_signature") or "")
        if len(alert_rows) >= max_per_run or signature in notified:
            continue
        message = format_alert(row)
        notification = send_notification(message, telegram_notifier=telegram_notifier) if enabled else {"status": "disabled", "ok": False}
        item = dict(row)
        item["telegram_notification"] = notification
        item["telegram_message_preview"] = message[:500]
        alert_rows.append(item)
        if notification.get("ok") or telegram_notifier is not None:
            notified[signature] = generated

    if early_orders or alert_rows:
        save_state({"executed": executed, "notified": notified}, state_json)

    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_upper_no_early_executor",
        "read_only": True,
        "real_polymarket_order_sent": False,
        "source_paths": {
            "thermal_core_candidate_generator": str(input_json),
            "source_response_integrity_audit": str(source_audit_json),
            "state_json": str(state_json),
            "early_orders_jsonl": str(EARLY_ORDERS_JSONL),
        },
        "policy": {
            "target_labels": sorted(TARGET_LABELS),
            "min_price": MIN_PRICE,
            "max_entry_no": MAX_ENTRY_NO,
            "prime_min_entry_no": PRIME_MIN_ENTRY_NO,
            "target_exit_no_price": TARGET_EXIT_NO,
            "stop_exit_no_price": STOP_EXIT_NO,
            "timeout_minutes": TIMEOUT_MINUTES,
            "max_actual_temp_age_min": MAX_ACTUAL_TEMP_AGE_MIN,
            "orders_placed": False,
            "live_flags_changed": False,
        },
        "summary": {
            "candidates_seen": len(candidates),
            "actionable_shadow": sum(1 for row in candidates if row.get("early_executor_decision") == "actionable_shadow"),
            "blocked": sum(1 for row in candidates if row.get("early_executor_decision") != "actionable_shadow"),
            "early_orders_new": len(early_orders),
            "alerts_selected": len(alert_rows),
            "alerts_sent": sum(1 for row in alert_rows if isinstance(row.get("telegram_notification"), Mapping) and row["telegram_notification"].get("ok")),
            "alerts_enabled": enabled,
            "state_executed_signatures": len(executed),
        },
        "rows": candidates,
        "early_orders": early_orders,
        "alert_rows": alert_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Upper-Bucket NO Early Executor",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow early executor**. No real orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Candidates seen: **{summary.get('candidates_seen')}**",
        f"- Actionable shadow: **{summary.get('actionable_shadow')}**",
        f"- New early shadow orders: **{summary.get('early_orders_new')}**",
        f"- Alerts selected/sent: **{summary.get('alerts_selected')} / {summary.get('alerts_sent')}**",
        "",
        "| Decision | Label | City | Bucket | NO price | Blockers |",
        "|---|---|---|---:|---:|---|",
    ]
    rows_out = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    if not rows_out:
        lines.append("| - | - | - | - | - | No upper-NO candidates |")
    for row in rows_out[:60]:
        blockers = ", ".join(str(item) for item in (row.get("early_executor_blockers") or [])) or "-"
        lines.append(
            f"| {row.get('early_executor_decision')} | {row.get('thermal_core_label')} | {row.get('city')}/{row.get('icao')} | "
            f"{row.get('thermal_core_bucket_display') or row.get('bucket_c')} | {row.get('candidate_side_price')} | {blockers} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(
    payload: Mapping[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    early_orders_jsonl: Path = EARLY_ORDERS_JSONL,
) -> None:
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    rows_out = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    write_csv(
        output_csv,
        rows_out,
        [
            "early_executor_decision",
            "thermal_core_label",
            "icao",
            "city",
            "local_date",
            "side",
            "bucket_c",
            "thermal_core_bucket_display",
            "candidate_side_price",
            "price_band",
            "early_executor_blockers",
            "source_audit_status",
            "source_audit_grade",
            "source_audit_issues",
            "polymarket_url",
        ],
    )
    append_jsonl(early_orders_jsonl, payload.get("early_orders") if isinstance(payload.get("early_orders"), list) else [])


def run_thermal_core_upper_no_early_executor(
    *,
    input_json: Path = INPUT_JSON,
    source_audit_json: Path = SOURCE_AUDIT_JSON,
    state_json: Path = STATE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    early_orders_jsonl: Path = EARLY_ORDERS_JSONL,
    telegram_notifier: Optional[TelegramNotifier] = None,
) -> Dict[str, Any]:
    payload = build_payload(
        input_json=input_json,
        source_audit_json=source_audit_json,
        state_json=state_json,
        telegram_notifier=telegram_notifier,
    )
    persist_payload(
        payload,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        early_orders_jsonl=early_orders_jsonl,
    )
    return payload


def main() -> int:
    payload = run_thermal_core_upper_no_early_executor()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_upper_no_early_executor "
        f"candidates={summary.get('candidates_seen')} "
        f"actionable={summary.get('actionable_shadow')} "
        f"new_orders={summary.get('early_orders_new')} "
        f"alerts={summary.get('alerts_selected')}/{summary.get('alerts_sent')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
