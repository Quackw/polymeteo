#!/usr/bin/env python3
"""Timing audit for weather-brain signals.

This board answers a weather-model QA question: did the head see the bucket at
the right time, too early, too late, or only after the market had already moved?
It is read-only and never sends Telegram, places orders, changes live flags, or
changes risk limits.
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

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PREFLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
GATE_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_telegram_gate_audit.json"
BACKTEST_JSON = ANALYSIS_DIR / "weather_brain_backtest_v0.json"
PROBABILITY_JSON = ANALYSIS_DIR / "bucket_probability_core_board.json"
HEATING_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
TEMPERATURE_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_signal_timing_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_signal_timing_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_signal_timing_audit.csv"

ALERT_STATUSES = {"pre_flip_watch", "pre_flip_strong", "bucket_hold_watch", "bucket_hold_strong"}
BUCKET_HOLD_WAITING_STATUS = "bucket_hold_waiting_near_peak"
LATE_CORE = {"core_blocked_late", "core_blocked_source", "core_confidence_low"}
AFTER_FACT_YES = 0.80
AFTER_FACT_LIFT = 0.35
HIGH_PRICE_WATCH = 0.55
LIVE_PRICE_LO = 0.08
LIVE_PRICE_HI = 0.50
ACTIVE_HEATING_PATHS = {"preheat", "building", "accelerating"}
HARD_WEATHER_BRAKES = {
    "weather_warns_against_bucket_chase",
    "fragile_heating_path_weather_risk",
    "insufficient_weather_variables",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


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


def safe_float(value: Any) -> float | None:
    if value in (None, "", "—", "n/a"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def signal_state(row: Mapping[str, Any]) -> Mapping[str, Any]:
    value = row.get("signal_state")
    return value if isinstance(value, Mapping) else {}


def market(row: Mapping[str, Any]) -> Mapping[str, Any]:
    value = row.get("market_comparison")
    return value if isinstance(value, Mapping) else {}


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def issue_codes(row: Mapping[str, Any]) -> list[str]:
    return [str(item.get("issue_code")) for item in row.get("issues") or [] if isinstance(item, Mapping)]


def classify_timing(
    *,
    preflip: Mapping[str, Any],
    gate: Mapping[str, Any],
    probability: Mapping[str, Any],
    heating: Mapping[str, Any],
    temperature: Mapping[str, Any],
) -> tuple[str, str, list[str], str]:
    """Return timing_class, severity, reasons, next_action."""
    status = str(preflip.get("alert_status") or "")
    telegram_candidate = bool(preflip.get("telegram_alert_candidate"))
    state = str(signal_state(preflip).get("status") or gate.get("signal_state_status") or "")
    state_reasons = listify(signal_state(preflip).get("reasons"))
    blockers = listify(preflip.get("blockers"))
    gate_issues = issue_codes(gate)
    core_confidence = str(gate.get("core_confidence") or probability.get("core_confidence") or "")
    brain_verdict = str(gate.get("brain_verdict") or preflip.get("brain_verdict") or "")
    bucket_posture = str(gate.get("bucket_posture") or probability.get("bucket_posture") or "")
    temp_phase = str(
        preflip.get("temperature_phase")
        or temperature.get("temperature_phase")
        or heating.get("temperature_phase")
        or ""
    )
    heating_path = str(preflip.get("heating_path") or heating.get("heating_path") or probability.get("heating_path") or "")
    hours_to_peak = safe_float(preflip.get("hours_to_peak") or temperature.get("hours_to_peak") or heating.get("hours_to_peak"))
    yes = safe_float(market(preflip).get("candidate_market_yes_price") or gate.get("market_yes"))
    lift = safe_float(market(preflip).get("candidate_recent_lift_move"))
    weather_trust = str(
        preflip.get("weather_trust_verdict")
        or gate.get("weather_trust_verdict")
        or probability.get("weather_trust_verdict")
        or ""
    )
    candidate_runner_probability = safe_float(preflip.get("candidate_runner_probability"))
    candidate_bucket = safe_float(preflip.get("candidate_next_bucket"))
    primary_bucket = safe_float(preflip.get("primary_bucket"))
    active_heating = heating_path in ACTIVE_HEATING_PATHS
    pre_peak_window = temp_phase in {"morning_build", "late_morning", "afternoon_build", "pre_peak"} and (
        hours_to_peak is None or hours_to_peak > 0.75
    )
    runner_or_neighbor_visible = (
        candidate_runner_probability is not None
        and candidate_runner_probability >= 0.18
        and candidate_bucket is not None
        and primary_bucket is not None
        and int(round(candidate_bucket)) != int(round(primary_bucket))
    )
    hard_weather_brake = weather_trust in HARD_WEATHER_BRAKES
    reasons: list[str] = []

    def result(timing: str, severity: str, next_action: str) -> tuple[str, str, list[str], str]:
        return timing, severity, reasons[:6], next_action

    if yes is not None and yes >= AFTER_FACT_YES:
        reasons.append(f"market_yes_after_fact:{yes:.3f}")
        return result("after_fact", "P1" if not telegram_candidate else "P0", "keep as lesson/statistics; do not alert after market moved")
    if lift is not None and lift >= AFTER_FACT_LIFT:
        reasons.append(f"recent_lift_after_fact:{lift:.3f}")
        return result("after_fact", "P1" if not telegram_candidate else "P0", "capture earlier pre-move evidence; current move is learning only")
    waiting_reasons = [
        item
        for item in blockers + state_reasons
        if item.startswith("bucket_hold_too_early_before_peak:")
        or item.startswith("bucket_hold_waiting_near_peak:")
    ]
    explicit_waiting_near_peak = any(item.startswith("bucket_hold_waiting_near_peak:") for item in waiting_reasons)
    if status == BUCKET_HOLD_WAITING_STATUS or explicit_waiting_near_peak:
        reasons.extend(waiting_reasons or [f"alert_status:{BUCKET_HOLD_WAITING_STATUS}"])
        return result("bucket_hold_waiting_near_peak", "clean", "waiting-state active; keep out of Telegram until near-peak confirmation passes")
    if waiting_reasons:
        reasons.extend(waiting_reasons or [f"alert_status:{BUCKET_HOLD_WAITING_STATUS}"])
        return result("too_early", "P1" if not telegram_candidate else "P0", "require peak-phase confirmation before bucket-hold alerts")
    if status in {"bucket_hold_watch", "bucket_hold_strong"} and temp_phase in {"morning_build", "pre_peak"} and (hours_to_peak is None or hours_to_peak > 0.75):
        reasons.append(f"bucket_hold_before_peak:{hours_to_peak}")
        return result("too_early", "P1" if not telegram_candidate else "P0", "block hold alerts until peak is near/locked")
    if brain_verdict == "brain_pre_peak_runner_watch":
        reasons.append("brain_pre_peak_runner_watch")
        return result("pre_peak_runner_watch", "clean", "watch-only timing state; keep out of Telegram until focus/near-peak confirmation")
    if (
        core_confidence == "core_confidence_low"
        and brain_verdict in {"brain_uncertain", "brain_weather_watch", ""}
        and active_heating
        and pre_peak_window
        and runner_or_neighbor_visible
        and not hard_weather_brake
    ):
        reasons.append(f"pre_peak_runner_visible:{int(round(candidate_bucket or 0))}")
        reasons.append(f"runner_probability:{candidate_runner_probability:.3f}")
        reasons.append(f"heating_path:{heating_path}")
        return result("pre_peak_runner_watch", "clean", "watch-only timing state; core is weak, so collect replay/paper evidence before any signal")
    if core_confidence == "core_confidence_low" and hard_weather_brake and not telegram_candidate:
        reasons.append(f"weather_brake_context:{weather_trust}")
        reasons.append("core_confidence_low")
        return result("weather_context_only", "clean", "weather brake blocks early watch; keep as context instead of late-context P1")
    if core_confidence in LATE_CORE or brain_verdict == "brain_late_context":
        reasons.append(f"core_or_brain_late:{core_confidence or brain_verdict}")
        return result("late_context", "P1" if not telegram_candidate else "P0", "late context should remain observe/lesson, not alert")
    if gate_issues:
        reasons.extend(gate_issues[:3])
        return result("gate_contradiction", "P0", "fix Telegram gate contradiction before trusting signal timing")
    if status not in ALERT_STATUSES:
        reasons.append(f"alert_status:{status or 'unknown'}")
        if state == "cancelled":
            return result("blocked_correctly", "clean", "keep blocked; no timing repair needed")
        return result("observe_only", "clean", "no active signal to time")
    if state != "active":
        reasons.append(f"signal_state:{state or 'unknown'}")
        return result("blocked_correctly", "clean", "keep cancelled/weakened signals out of Telegram")
    if bucket_posture in {"weather_context_only", "probability_missing"}:
        reasons.append(f"bucket_posture:{bucket_posture}")
        return result("weather_context_only", "P1" if telegram_candidate else "clean", "collect more head evidence before alerting")
    if yes is None:
        reasons.append("missing_market_yes")
        return result("quote_missing", "P1" if telegram_candidate else "clean", "restore quote bridge before timing classification")
    if yes >= HIGH_PRICE_WATCH:
        reasons.append(f"market_price_high:{yes:.3f}")
        return result("late_price_watch", "P1" if telegram_candidate else "clean", "prefer earlier alert before price exceeds watch band")
    if LIVE_PRICE_LO <= yes <= LIVE_PRICE_HI and telegram_candidate:
        reasons.append(f"live_window_price:{yes:.3f}")
        reasons.append(f"heating_path:{heating_path or 'unknown'}")
        return result("live_window", "clean", "valid timing sample; wait for truth/backtest scoring")
    if yes < LIVE_PRICE_LO and telegram_candidate:
        reasons.append(f"cheap_early_price:{yes:.3f}")
        return result("early_value_watch", "clean", "valid cheap-watch sample; require continued model support")
    reasons.append(f"market_yes:{yes:.3f}")
    return result("watch_window", "clean", "watch timing; no repair until truth or price move")


def timing_repair_fields(row: Mapping[str, Any]) -> dict[str, Any]:
    timing = str(row.get("timing_class") or "")
    reasons = listify(row.get("timing_reasons"))
    heating_path = str(row.get("heating_path") or "unknown")
    temperature_phase = str(row.get("temperature_phase") or "unknown")
    hours_to_peak = safe_float(row.get("hours_to_peak"))
    market_yes = safe_float(row.get("market_yes"))
    recent_lift = safe_float(row.get("recent_lift"))

    if timing == "after_fact":
        if market_yes is not None and market_yes >= AFTER_FACT_YES:
            late_reason = "market_already_repriced"
        elif recent_lift is not None and recent_lift >= AFTER_FACT_LIFT:
            late_reason = "recent_move_already_happened"
        else:
            late_reason = "after_fact_confirmation_only"
        expected = "pre_move_bucket_watch_from_heating_path_and_neighbor_surface"
        repair = "add_pre_move_timing_watch_before_after_fact"
    elif timing == "late_context":
        late_reason = "head_only_had_context_after_peak_or_core_late"
        expected = "pre_peak_runner_or_neighbor_watch_before_peak_lock"
        repair = "add_pre_peak_timing_watch_for_late_context"
    elif timing == "too_early":
        late_reason = "bucket_hold_before_peak_confirmation"
        expected = "wait_for_peak_near_or_peak_locked_confirmation"
        repair = "tighten_bucket_hold_peak_timing_gate"
    else:
        late_reason = "no_timing_repair_needed"
        expected = ""
        repair = "no_timing_repair"

    return {
        "timing_repair_action": repair,
        "late_detection_reason": late_reason,
        "expected_early_signal": expected,
        "timing_learning_candidate": timing in {"after_fact", "late_context", "too_early"},
        "timing_learning_context": {
            "heating_path": heating_path,
            "temperature_phase": temperature_phase,
            "hours_to_peak": hours_to_peak,
            "market_yes": market_yes,
            "recent_lift": recent_lift,
            "reasons": reasons,
        },
    }


def build_payload(
    *,
    preflip_json: Path = PREFLIP_JSON,
    gate_audit_json: Path = GATE_AUDIT_JSON,
    backtest_json: Path = BACKTEST_JSON,
    probability_json: Path = PROBABILITY_JSON,
    heating_json: Path = HEATING_JSON,
    temperature_json: Path = TEMPERATURE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    preflip_rows = by_icao(read_json(preflip_json))
    gate_rows = by_icao(read_json(gate_audit_json))
    probability_rows = by_icao(read_json(probability_json))
    heating_rows = by_icao(read_json(heating_json))
    temperature_rows = by_icao(read_json(temperature_json))
    backtest_summary = read_json(backtest_json).get("summary") if isinstance(read_json(backtest_json).get("summary"), Mapping) else {}
    out_rows: list[dict[str, Any]] = []
    for icao in sorted(set(preflip_rows) | set(gate_rows)):
        preflip = preflip_rows.get(icao, {})
        gate = gate_rows.get(icao, {})
        probability = probability_rows.get(icao, {})
        heating = heating_rows.get(icao, {})
        temperature = temperature_rows.get(icao, {})
        timing_class, severity, reasons, next_action = classify_timing(
            preflip=preflip,
            gate=gate,
            probability=probability,
            heating=heating,
            temperature=temperature,
        )
        out_row = {
                "icao": icao,
                "city": preflip.get("city") or gate.get("city") or probability.get("city"),
                "local_date": preflip.get("local_date") or gate.get("local_date") or probability.get("local_date"),
                "severity": severity,
                "timing_class": timing_class,
                "timing_reasons": reasons,
                "next_action": next_action,
                "telegram_alert_candidate": bool(preflip.get("telegram_alert_candidate") or gate.get("telegram_alert_candidate")),
                "alert_status": preflip.get("alert_status") or gate.get("alert_status"),
                "signal_state_status": signal_state(preflip).get("status") or gate.get("signal_state_status"),
                "brain_verdict": preflip.get("brain_verdict") or gate.get("brain_verdict"),
                "core_confidence": gate.get("core_confidence") or probability.get("core_confidence"),
                "bucket_posture": gate.get("bucket_posture") or probability.get("bucket_posture"),
                "heating_path": preflip.get("heating_path") or heating.get("heating_path") or probability.get("heating_path"),
                "temperature_phase": preflip.get("temperature_phase") or temperature.get("temperature_phase") or heating.get("temperature_phase"),
                "hours_to_peak": preflip.get("hours_to_peak") or temperature.get("hours_to_peak") or heating.get("hours_to_peak"),
                "candidate_bucket": preflip.get("candidate_next_bucket"),
                "primary_bucket": preflip.get("primary_bucket"),
                "market_yes": safe_float(market(preflip).get("candidate_market_yes_price") or gate.get("market_yes")),
                "recent_lift": safe_float(market(preflip).get("candidate_recent_lift_move")),
                "gate_issue_codes": issue_codes(gate),
                "read_only": True,
                "model_quality_only": True,
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        out_row.update(timing_repair_fields(out_row))
        out_rows.append(out_row)
    out_rows.sort(key=lambda row: ({"P0": 0, "P1": 1, "clean": 2}.get(str(row.get("severity")), 9), str(row.get("icao"))))
    by_severity = Counter(str(row.get("severity")) for row in out_rows)
    by_timing = Counter(str(row.get("timing_class")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_signal_timing_audit",
        "read_only": True,
        "model_quality_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_severity": dict(by_severity),
            "by_timing_class": dict(by_timing),
            "active_p0": by_severity.get("P0", 0),
            "active_p1": by_severity.get("P1", 0),
            "telegram_candidates": sum(1 for row in out_rows if row.get("telegram_alert_candidate")),
            "live_window_icaos": [row["icao"] for row in out_rows if row.get("timing_class") == "live_window"],
            "after_fact_icaos": [row["icao"] for row in out_rows if row.get("timing_class") == "after_fact"],
            "too_early_icaos": [row["icao"] for row in out_rows if row.get("timing_class") == "too_early"],
            "late_context_icaos": [row["icao"] for row in out_rows if row.get("timing_class") == "late_context"],
            "backtest_status": backtest_summary.get("quality_status"),
            "backtest_scored_rows": backtest_summary.get("scored_rows"),
            "backtest_pending_truth_rows": backtest_summary.get("pending_truth_rows"),
        },
        "rows": out_rows,
        "source_paths": {
            "preflip_json": str(preflip_json),
            "gate_audit_json": str(gate_audit_json),
            "backtest_json": str(backtest_json),
            "probability_json": str(probability_json),
            "heating_json": str(heating_json),
            "temperature_json": str(temperature_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Signal Timing Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **weather-brain timing QA**. No Telegram sends, no orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Active P0: **{summary.get('active_p0')}**",
        f"- Active P1: **{summary.get('active_p1')}**",
        f"- Timing classes: `{summary.get('by_timing_class')}`",
        f"- Backtest: `{summary.get('backtest_status')}`, scored `{summary.get('backtest_scored_rows')}`, pending `{summary.get('backtest_pending_truth_rows')}`",
        "",
        "| Severity | Timing | ICAO | City | Candidate | State | Brain | Core | Price | Next action |",
        "|---|---|---:|---|---:|---|---|---|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping) or row.get("severity") == "clean":
            continue
        lines.append(
            "| {sev} | {timing} | `{icao}` | {city} | {candidate} | {state} | {brain} | {core} | {price} | {action} |".format(
                sev=row.get("severity"),
                timing=row.get("timing_class"),
                icao=row.get("icao"),
                city=row.get("city"),
                candidate=row.get("telegram_alert_candidate"),
                state=row.get("signal_state_status"),
                brain=row.get("brain_verdict"),
                core=row.get("core_confidence"),
                price=row.get("market_yes"),
                action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "severity",
    "timing_class",
    "icao",
    "city",
    "local_date",
    "telegram_alert_candidate",
    "alert_status",
    "signal_state_status",
    "brain_verdict",
    "core_confidence",
    "bucket_posture",
    "heating_path",
    "temperature_phase",
    "hours_to_peak",
    "primary_bucket",
    "candidate_bucket",
    "market_yes",
    "recent_lift",
    "next_action",
    "timing_repair_action",
    "late_detection_reason",
    "expected_early_signal",
    "timing_learning_candidate",
    "timing_reasons",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            writer.writerow(
                {
                    **{field: row.get(field) for field in CSV_FIELDS if field != "timing_reasons"},
                    "timing_reasons": ";".join(str(item) for item in row.get("timing_reasons") or []),
                }
            )


def run_weather_brain_signal_timing_audit() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_signal_timing_audit()
    print(f"weather_brain_signal_timing_audit {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
