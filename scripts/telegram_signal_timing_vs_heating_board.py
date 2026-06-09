#!/usr/bin/env python3
"""Timing-vs-heating audit for Telegram weather-brain cards.

This board connects Telegram card timing to the local heating/day-phase context:
was the signal sent while the city was still in a valid entry window, too early,
or already late/spent?

Read-only: no Telegram sends, no orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PREFLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
HEATING_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
TEMPERATURE_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
WATCHER_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_telegram_watcher.json"
STATE_JSON = data_file("weather_brain_pre_flip_telegram_state.json")

OUTPUT_JSON = ANALYSIS_DIR / "telegram_signal_timing_vs_heating_board.json"
OUTPUT_MD = ANALYSIS_DIR / "telegram_signal_timing_vs_heating_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "telegram_signal_timing_vs_heating_board.csv"

ALERT_STATUSES = {"pre_flip_watch", "pre_flip_strong", "bucket_hold_watch", "bucket_hold_strong"}
ENTRY_PATHS = {"building", "accelerating"}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return {} if default is None else default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {} if default is None else default
    if default is None:
        return payload if isinstance(payload, Mapping) else {}
    return payload if isinstance(payload, type(default)) else default


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def market(row: Mapping[str, Any]) -> Mapping[str, Any]:
    value = row.get("market_comparison")
    return value if isinstance(value, Mapping) else {}


def state_notified(payload: Mapping[str, Any]) -> dict[str, str]:
    notified = payload.get("notified")
    return {str(k): str(v) for k, v in notified.items()} if isinstance(notified, Mapping) else {}


def should_alert(row: Mapping[str, Any]) -> bool:
    if str(row.get("alert_status") or "") not in ALERT_STATUSES:
        return False
    if str(row.get("entry_timing_state") or "") != "entry_window":
        return False
    if str(row.get("strategy_core_gate") or "") != "strategy_core_ready":
        return False
    if row.get("telegram_alert_candidate") is False:
        return False
    if row.get("orders_sent") not in (None, 0):
        return False
    if row.get("live_flags_changed") is True or row.get("risk_limits_changed") is True:
        return False
    return True


def delivery_state(row: Mapping[str, Any], notified: Mapping[str, str]) -> tuple[str, str | None]:
    signature = str(row.get("alert_signature") or "")
    notified_at = str(notified.get(signature) or "") or None
    if notified_at:
        if should_alert(row):
            return "sent", notified_at
        return "sent_historical_blocked", notified_at
    if should_alert(row):
        return "candidate_ready", None
    if str(row.get("alert_status") or "") in ALERT_STATUSES:
        return "candidate_blocked", None
    return "observe_only", None


def timing_alignment(
    *,
    delivery: str,
    entry_timing_state: str,
    heating_path: str,
) -> tuple[str, str, str]:
    if delivery == "sent_historical_blocked":
        return "historical_lesson", "clean", "historical send is already blocked by current timing logic"
    if entry_timing_state == "entry_window" and heating_path in ENTRY_PATHS:
        return "aligned", "clean", "valid entry-window timing"
    if entry_timing_state == "too_early_preheat":
        return "too_early", "P1" if delivery in {"sent", "candidate_ready"} else "clean", "signal arrived before real heating path"
    if entry_timing_state == "late_hold":
        return "too_late", "P1" if delivery in {"sent", "candidate_ready"} else "clean", "bucket-hold signal arrived after the useful pre-flip window"
    if entry_timing_state in {"too_late_entry", "too_late_context", "timing_not_active"}:
        return "too_late", "P1" if delivery in {"sent", "candidate_ready"} else "clean", "signal arrived when the day was already too late or not active"
    if entry_timing_state == "watch_only":
        return "watch_only", "clean", "watch-only timing; not a true entry sample"
    return "unknown", "P1" if delivery == "sent" else "clean", "timing context missing or inconsistent"


def next_repair(entry_timing_state: str, alignment: str) -> str:
    if alignment == "historical_lesson":
        return "already_blocked_by_current_logic"
    if alignment == "aligned":
        return "no_timing_repair"
    if entry_timing_state == "too_early_preheat":
        return "tighten_preheat_entry_gate"
    if entry_timing_state == "late_hold":
        return "tighten_bucket_hold_late_gate"
    if entry_timing_state == "too_late_entry":
        return "fire_pre_flip_earlier_from_heating_path"
    if entry_timing_state in {"too_late_context", "timing_not_active"}:
        return "block_late_context_telegram_signal"
    if entry_timing_state == "watch_only":
        return "keep_watch_only_until_entry_window"
    return "restore_local_phase_context"


def include_row(row: Mapping[str, Any], notified: Mapping[str, str]) -> bool:
    return str(row.get("alert_status") or "") in ALERT_STATUSES or str(row.get("alert_signature") or "") in notified


def build_payload(
    *,
    preflip_json: Path = PREFLIP_JSON,
    heating_json: Path = HEATING_JSON,
    temperature_json: Path = TEMPERATURE_JSON,
    watcher_json: Path = WATCHER_JSON,
    state_json: Path = STATE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    preflip_payload = read_json(preflip_json)
    heating_map = by_icao(read_json(heating_json))
    temperature_map = by_icao(read_json(temperature_json))
    watcher_summary = read_json(watcher_json).get("summary") if isinstance(read_json(watcher_json).get("summary"), Mapping) else {}
    notified = state_notified(read_json(state_json))

    out_rows: list[dict[str, Any]] = []
    for row in rows(preflip_payload):
        if not include_row(row, notified):
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        heat = heating_map.get(icao, {})
        temp = temperature_map.get(icao, {})
        delivery, notified_at = delivery_state(row, notified)
        timing_state = str(row.get("entry_timing_state") or "")
        heating_path = str(row.get("heating_path") or heat.get("heating_path") or "")
        alignment, severity, explanation = timing_alignment(
            delivery=delivery,
            entry_timing_state=timing_state,
            heating_path=heating_path,
        )
        out_rows.append(
            {
                "icao": icao,
                "city": row.get("city") or heat.get("city") or temp.get("city"),
                "local_date": row.get("local_date") or heat.get("local_date") or temp.get("local_date"),
                "alert_signature": row.get("alert_signature"),
                "alert_status": row.get("alert_status"),
                "telegram_delivery_state": delivery,
                "telegram_notified_at_utc": notified_at,
                "telegram_alert_candidate": bool(row.get("telegram_alert_candidate")),
                "timing_alignment": alignment,
                "severity": severity,
                "entry_timing_state": timing_state or None,
                "timing_explanation": explanation,
                "next_repair": next_repair(timing_state, alignment),
                "strategy_core_gate": row.get("strategy_core_gate"),
                "signal_state_status": (row.get("signal_state") or {}).get("status") if isinstance(row.get("signal_state"), Mapping) else None,
                "heating_path": heating_path or None,
                "early_signal_verdict": heat.get("early_signal_verdict"),
                "temperature_phase": row.get("temperature_phase") or heat.get("temperature_phase") or temp.get("temperature_phase"),
                "time_of_day_phase": temp.get("time_of_day_phase"),
                "day_state": heat.get("day_state") or temp.get("day_state"),
                "hours_to_peak": row.get("hours_to_peak") or heat.get("hours_to_peak") or temp.get("hours_to_peak"),
                "peak_local": temp.get("peak_local"),
                "timezone": temp.get("timezone"),
                "warm_rate_60m_c_h": row.get("warm_rate_60m_c_h") or heat.get("warm_rate_60m_c_h") or temp.get("warm_rate_60m_c_h"),
                "distance_to_next_bucket": row.get("distance_to_next_bucket") or heat.get("distance_to_next_bucket") or temp.get("distance_to_next_bucket"),
                "primary_bucket": row.get("primary_bucket"),
                "candidate_next_bucket": row.get("candidate_next_bucket"),
                "market_yes": safe_float(market(row).get("candidate_market_yes_price")),
                "recent_lift": safe_float(market(row).get("candidate_recent_lift_move")),
                "candidate_quote_timestamp_utc": market(row).get("candidate_quote_timestamp_utc"),
                "read_only": True,
                "model_quality_only": True,
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        )

    severity_rank = {"P0": 0, "P1": 1, "clean": 2}
    delivery_rank = {"sent": 0, "candidate_ready": 1, "sent_historical_blocked": 2, "candidate_blocked": 3, "observe_only": 4}
    out_rows.sort(
        key=lambda row: (
            severity_rank.get(str(row.get("severity")), 9),
            delivery_rank.get(str(row.get("telegram_delivery_state")), 9),
            str(row.get("icao")),
        )
    )

    by_delivery = Counter(str(row.get("telegram_delivery_state")) for row in out_rows)
    by_alignment = Counter(str(row.get("timing_alignment")) for row in out_rows)
    sent_rows = [row for row in out_rows if row.get("telegram_delivery_state") == "sent"]
    historical_sent_rows = [row for row in out_rows if row.get("telegram_delivery_state") == "sent_historical_blocked"]
    sent_aligned = [row for row in sent_rows if row.get("timing_alignment") == "aligned"]
    sent_problem = [row for row in sent_rows if row.get("timing_alignment") in {"too_early", "too_late", "unknown"}]

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "telegram_signal_timing_vs_heating_board",
        "read_only": True,
        "model_quality_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_delivery_state": dict(by_delivery),
            "by_timing_alignment": dict(by_alignment),
            "sent_cards": len(sent_rows),
            "historical_sent_blocked_cards": len(historical_sent_rows),
            "sent_aligned": len(sent_aligned),
            "sent_timing_problems": len(sent_problem),
            "candidate_ready_cards": by_delivery.get("candidate_ready", 0),
            "candidate_blocked_cards": by_delivery.get("candidate_blocked", 0),
            "active_p1": sum(1 for row in out_rows if row.get("severity") == "P1"),
            "problem_icaos": [row["icao"] for row in out_rows if row.get("severity") == "P1"][:20],
            "watcher_alerts_selected": watcher_summary.get("alerts_selected"),
            "watcher_alerts_sent": watcher_summary.get("alerts_sent"),
            "watcher_notified_signatures": watcher_summary.get("notified_signatures"),
        },
        "rows": out_rows,
        "source_paths": {
            "preflip_json": str(preflip_json),
            "heating_json": str(heating_json),
            "temperature_json": str(temperature_json),
            "watcher_json": str(watcher_json),
            "state_json": str(state_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Telegram Signal Timing vs Heating Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **Telegram card timing QA against local heating/day phase**. No Telegram sends, no orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Sent cards: **{summary.get('sent_cards')}**",
        f"- Sent aligned: **{summary.get('sent_aligned')}**",
        f"- Sent timing problems: **{summary.get('sent_timing_problems')}**",
        f"- Delivery states: `{summary.get('by_delivery_state')}`",
        f"- Timing alignment: `{summary.get('by_timing_alignment')}`",
        "",
        "| Severity | Delivery | Timing | ICAO | Alert | Heat | Phase | Hrs to peak | Price | Repair |",
        "|---|---|---|---:|---|---|---|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {sev} | {delivery} | {timing} | `{icao}` | {alert} | {heat} | {phase} | {hours} | {price} | {repair} |".format(
                sev=row.get("severity"),
                delivery=row.get("telegram_delivery_state"),
                timing=row.get("timing_alignment"),
                icao=row.get("icao"),
                alert=row.get("alert_status"),
                heat=row.get("heating_path"),
                phase=row.get("temperature_phase") or row.get("time_of_day_phase"),
                hours=row.get("hours_to_peak"),
                price=row.get("market_yes"),
                repair=row.get("next_repair"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "severity",
    "telegram_delivery_state",
    "timing_alignment",
    "icao",
    "city",
    "local_date",
    "alert_signature",
    "alert_status",
    "telegram_notified_at_utc",
    "telegram_alert_candidate",
    "entry_timing_state",
    "timing_explanation",
    "next_repair",
    "strategy_core_gate",
    "signal_state_status",
    "heating_path",
    "early_signal_verdict",
    "temperature_phase",
    "time_of_day_phase",
    "day_state",
    "hours_to_peak",
    "peak_local",
    "timezone",
    "warm_rate_60m_c_h",
    "distance_to_next_bucket",
    "primary_bucket",
    "candidate_next_bucket",
    "market_yes",
    "recent_lift",
    "candidate_quote_timestamp_utc",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_telegram_signal_timing_vs_heating_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_telegram_signal_timing_vs_heating_board()
    print(f"telegram_signal_timing_vs_heating_board {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
