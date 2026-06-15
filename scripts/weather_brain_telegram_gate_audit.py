#!/usr/bin/env python3
"""Audit Telegram-facing weather brain gates for model/core contradictions.

Read-only quality board. It does not send Telegram messages, place orders,
change live flags, or change risk limits.
"""

from __future__ import annotations

import csv
import json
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
WATCHER_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_telegram_watcher.json"
BRAIN_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
CORE_CONFIDENCE_JSON = ANALYSIS_DIR / "core_confidence_board.json"
TEMPERATURE_JSON = ANALYSIS_DIR / "temperature_core_audit_board.json"
HEATING_JSON = ANALYSIS_DIR / "heating_path_quality_board.json"
PROBABILITY_JSON = ANALYSIS_DIR / "bucket_probability_core_board.json"
PROBABILITY_REPAIR_JSON = ANALYSIS_DIR / "weather_brain_probability_repair_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_telegram_gate_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_telegram_gate_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_telegram_gate_audit.csv"

ALERT_STATUSES = {"pre_flip_watch", "pre_flip_strong", "bucket_hold_watch", "bucket_hold_strong"}
LATE_OR_BLOCKED_CORE = {"core_blocked_late", "core_blocked_source", "core_confidence_low"}
LATE_BRAIN_VERDICTS = {"brain_late_context", "brain_pre_peak_runner_watch"}
WEATHER_ONLY_POSTURES = {"weather_context_only", "probability_missing"}
ALLOWED_TG_STRATEGY_GATES = {"strategy_core_ready"}
EARLY_UPPER_NO_BRIDGE_REASONS = (
    "aligned_upper_no_low_core_bridge:",
    "directional_upper_no_low_core_bridge:",
)
FRAGILE_EARLY_TG_WEATHER = {"fragile_heating_path_weather_risk", "weather_warns_against_bucket_chase"}
SOFT_UPPER_NO_PREFIX = "upper_no_soft_gate:"
REVIEW_ONLY_DUST_YES_MAX = 0.01
NON_MODEL_QUALITY_ENTRY_TIMING_STATES = {"late_hold", "too_late_entry"}
NON_MODEL_QUALITY_SIGNAL_REASONS = {"market_already_moved", "missing_primary_bucket"}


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
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def probability_bin(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return ""
    pct = max(0, min(99, int(parsed * 100)))
    lo = (pct // 10) * 10
    hi = lo + 9
    return f"{lo}-{hi}"


def signal_status(row: Mapping[str, Any]) -> str:
    state = row.get("signal_state") if isinstance(row.get("signal_state"), Mapping) else {}
    return str(state.get("status") or "")


def market_yes(row: Mapping[str, Any]) -> float | None:
    market = row.get("market_comparison") if isinstance(row.get("market_comparison"), Mapping) else {}
    return safe_float(market.get("candidate_market_yes_price"))


def model_quality_only(
    *,
    preflip: Mapping[str, Any],
    brain: Mapping[str, Any],
    issues: list[dict[str, Any]],
) -> bool:
    entry_timing_state = str(preflip.get("entry_timing_state") or "").strip()
    if entry_timing_state in NON_MODEL_QUALITY_ENTRY_TIMING_STATES:
        return False

    source_trust = str(brain.get("source_trust") or "").strip()
    if source_trust == "source_repair_required":
        return False

    signal_reasons = {
        str(item).strip()
        for item in ((preflip.get("signal_state") or {}).get("reasons") or [])
        if str(item).strip()
    }
    if signal_reasons & NON_MODEL_QUALITY_SIGNAL_REASONS:
        return False

    issue_codes = {
        str(item.get("issue_code") or "").strip()
        for item in issues
        if isinstance(item, Mapping) and str(item.get("issue_code") or "").strip()
    }
    if "telegram_allowed_after_fact_market_move" in issue_codes:
        return False

    return True


def candidate_core_probability(row: Mapping[str, Any], probability: Mapping[str, Any]) -> float | None:
    market = row.get("market_comparison") if isinstance(row.get("market_comparison"), Mapping) else {}
    for value in (
        market.get("candidate_core_probability"),
        row.get("candidate_core_probability"),
        probability.get("best_probability"),
        probability.get("candidate_probability"),
    ):
        parsed = safe_float(value)
        if parsed is not None:
            return parsed
    return None


def probability_repair_lookup(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    lookup: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        action = str(row.get("repair_action") or "")
        if action not in {
            "strong_overconfidence_repair",
            "medium_overconfidence_repair",
            "light_overconfidence_watch",
            "brier_shape_repair",
        }:
            continue
        segment = str(row.get("segment") or "")
        value = str(row.get("segment_value") or "")
        if segment and value:
            lookup[(segment, value)] = row
    return lookup


def strategy_core_reasons(row: Mapping[str, Any]) -> list[str]:
    value = row.get("strategy_core_reasons")
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [str(value)]


def early_upper_no_low_core_bridge_allowed(row: Mapping[str, Any], strategy_gate: str, core_confidence: str) -> bool:
    if strategy_gate != "strategy_core_ready" or core_confidence != "core_confidence_low":
        return False
    return any(
        reason.startswith(EARLY_UPPER_NO_BRIDGE_REASONS)
        for reason in strategy_core_reasons(row)
    )


def fragile_low_core_bridge_review_allowed(row: Mapping[str, Any], strategy_gate: str) -> bool:
    if strategy_gate != "strategy_core_ready":
        return False
    weather_trust = str(row.get("weather_trust_verdict") or "")
    return weather_trust in FRAGILE_EARLY_TG_WEATHER and any(
        reason.startswith(EARLY_UPPER_NO_BRIDGE_REASONS)
        for reason in strategy_core_reasons(row)
    )


def soft_upper_no_review_allowed(row: Mapping[str, Any], strategy_gate: str) -> bool:
    if strategy_gate != "strategy_core_ready":
        return False
    return any(
        reason.startswith(SOFT_UPPER_NO_PREFIX)
        for reason in strategy_core_reasons(row)
    )


def ultra_cheap_bridge_review_allowed(row: Mapping[str, Any], strategy_gate: str) -> bool:
    if strategy_gate != "strategy_core_ready":
        return False
    yes = market_yes(row)
    if yes is None or yes > REVIEW_ONLY_DUST_YES_MAX:
        return False
    return any(
        reason.startswith(EARLY_UPPER_NO_BRIDGE_REASONS)
        for reason in strategy_core_reasons(row)
    )


def core_market_unconfirmed_review_allowed(row: Mapping[str, Any], strategy_gate: str) -> bool:
    if strategy_gate != "strategy_core_ready":
        return False
    market = row.get("market_comparison") if isinstance(row.get("market_comparison"), Mapping) else {}
    return str(market.get("candidate_market_verdict") or "") == "core_market_edge_unconfirmed"


def collect_issues(
    *,
    preflip: Mapping[str, Any],
    watcher: Mapping[str, Any],
    brain: Mapping[str, Any],
    confidence: Mapping[str, Any],
    temperature: Mapping[str, Any],
    heating: Mapping[str, Any],
    probability: Mapping[str, Any],
    probability_repair: Mapping[tuple[str, str], Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    telegram_candidate = bool(preflip.get("telegram_alert_candidate"))
    review_candidate = bool(preflip.get("review_alert_candidate"))
    watcher_sent = bool(
        (watcher.get("telegram_notification") or {}).get("ok")
        if isinstance(watcher.get("telegram_notification"), Mapping)
        else False
    )
    alert_status = str(preflip.get("alert_status") or "")
    state = signal_status(preflip)
    core_confidence = str(brain.get("core_confidence") or confidence.get("core_confidence") or "")
    brain_verdict = str(preflip.get("brain_verdict") or brain.get("brain_verdict") or "")
    bucket_posture = str(probability.get("bucket_posture") or "")
    strategy_gate = str(preflip.get("strategy_core_gate") or "")
    entry_timing_state = str(preflip.get("entry_timing_state") or "")
    heat_path = str(preflip.get("heating_path") or heating.get("heating_path") or "")
    temp_phase = str(preflip.get("temperature_phase") or temperature.get("temperature_phase") or heating.get("temperature_phase") or "")
    sent_or_candidate = telegram_candidate or watcher_sent
    probability_repair = probability_repair or {}
    low_core_bridge_ok = early_upper_no_low_core_bridge_allowed(preflip, strategy_gate, core_confidence)
    fragile_bridge_review_ok = fragile_low_core_bridge_review_allowed(preflip, strategy_gate)
    soft_gate_review_ok = soft_upper_no_review_allowed(preflip, strategy_gate)
    ultra_cheap_bridge_review_ok = ultra_cheap_bridge_review_allowed(preflip, strategy_gate)
    core_market_unconfirmed_review_ok = core_market_unconfirmed_review_allowed(preflip, strategy_gate)

    def add(code: str, severity: str, detail: str, next_action: str) -> None:
        issues.append(
            {
                "issue_code": code,
                "severity": severity,
                "detail": detail,
                "next_action": next_action,
            }
        )

    if sent_or_candidate and alert_status not in ALERT_STATUSES:
        add(
            "telegram_allowed_non_alert_status",
            "P0",
            f"telegram candidate/sent while alert_status={alert_status or 'unknown'}",
            "block Telegram unless alert_status is an active alert status",
        )
    if sent_or_candidate and state != "active":
        add(
            "telegram_allowed_inactive_signal_state",
            "P0",
            f"telegram candidate/sent while signal_state={state or 'unknown'}",
            "require signal_state=active before Telegram selection",
        )
    if sent_or_candidate and core_confidence in LATE_OR_BLOCKED_CORE and not low_core_bridge_ok:
        add(
            "telegram_allowed_core_not_ready",
            "P0",
            f"telegram candidate/sent while core_confidence={core_confidence}",
            "hard-block Telegram when core confidence is late/source/low",
        )
    if sent_or_candidate and brain_verdict in LATE_BRAIN_VERDICTS:
        add(
            "telegram_allowed_late_brain_context",
            "P0",
            f"telegram candidate/sent while brain_verdict={brain_verdict}",
            "late context can be statistics/lesson only, not Telegram alert",
        )
    if sent_or_candidate and strategy_gate == "strategy_entry_window_watch":
        add(
            "telegram_allowed_review_only_gate",
            "P0",
            "telegram candidate/sent while strategy_core_gate=strategy_entry_window_watch",
            "keep entry-window watch as review-only until strategy_core_ready is reached",
        )
    elif sent_or_candidate and strategy_gate not in ALLOWED_TG_STRATEGY_GATES:
        add(
            "telegram_allowed_without_strategy_core_ready",
            "P0",
            f"telegram candidate/sent while strategy_core_gate={strategy_gate or 'unknown'}",
            "require strategy_core_ready before Telegram selection",
        )
    if (
        review_candidate
        and strategy_gate != "strategy_entry_window_watch"
        and not fragile_bridge_review_ok
        and not soft_gate_review_ok
        and not ultra_cheap_bridge_review_ok
        and not core_market_unconfirmed_review_ok
    ):
        add(
            "review_candidate_missing_review_gate",
            "P1",
            f"review candidate marked while strategy_core_gate={strategy_gate or 'unknown'}",
            "limit review candidate status to strategy_entry_window_watch rows only",
        )
    if sent_or_candidate and strategy_gate == "strategy_entry_window_watch" and entry_timing_state != "entry_window":
        add(
            "telegram_entry_window_watch_outside_entry_window",
            "P0",
            f"entry-window watch used while entry_timing_state={entry_timing_state or 'unknown'}",
            "allow entry-window watch only during a real entry window",
        )
    if sent_or_candidate and bucket_posture in WEATHER_ONLY_POSTURES:
        add(
            "telegram_allowed_weather_context_only_surface",
            "P1",
            f"telegram candidate/sent while bucket_posture={bucket_posture}",
            "keep weather-context-only rows as observe/statistics",
        )
    if sent_or_candidate and market_yes(preflip) is None:
        add(
            "telegram_allowed_missing_candidate_market_price",
            "P1",
            "telegram candidate/sent without candidate market yes price",
            "require candidate quote bridge before Telegram selection",
        )
    core_probability = candidate_core_probability(preflip, probability)
    probability_repair_candidates: list[Mapping[str, Any]] = []
    core_bin = probability_bin(core_probability)
    if core_bin and ("probability_bin", core_bin) in probability_repair:
        probability_repair_candidates.append(probability_repair[("probability_bin", core_bin)])
    if bucket_posture and ("bucket_posture", bucket_posture) in probability_repair:
        probability_repair_candidates.append(probability_repair[("bucket_posture", bucket_posture)])
    icao = str(preflip.get("icao") or probability.get("icao") or "").upper()
    if icao and ("icao", icao) in probability_repair:
        probability_repair_candidates.append(probability_repair[("icao", icao)])
    if sent_or_candidate and probability_repair_candidates:
        strongest = sorted(
            probability_repair_candidates,
            key=lambda row: {
                "strong_overconfidence_repair": 0,
                "medium_overconfidence_repair": 1,
                "light_overconfidence_watch": 2,
                "brier_shape_repair": 3,
            }.get(str(row.get("repair_action") or ""), 9),
        )[0]
        add(
            "telegram_probability_overconfidence_segment",
            "P1",
            (
                f"probability segment needs repair: segment={strongest.get('segment')} "
                f"value={strongest.get('segment_value')} action={strongest.get('repair_action')} "
                f"core_probability={core_probability} shadow_cap={strongest.get('shadow_probability_cap')}"
            ),
            "downgrade/suppress Telegram unless this row has independent fresh source/core/market confirmation",
        )
    yes = market_yes(preflip)
    recent_lift = safe_float(
        (preflip.get("market_comparison") or {}).get("candidate_recent_lift_move")
        if isinstance(preflip.get("market_comparison"), Mapping)
        else None
    )
    if sent_or_candidate and (yes is not None and yes >= 0.80 or recent_lift is not None and recent_lift >= 0.35):
        add(
            "telegram_allowed_after_fact_market_move",
            "P1",
            f"market already moved yes={yes} recent_lift={recent_lift}",
            "cancel Telegram and keep after-fact learning only",
        )
    if alert_status in {"bucket_hold_watch", "bucket_hold_strong"} and heat_path == "peak_locked" and temp_phase in {"morning_build", "pre_peak"}:
        add(
            "bucket_hold_possible_before_peak",
            "P1",
            f"bucket hold on phase={temp_phase}",
            "require hours-to-peak/phase block before Telegram",
        )
    return issues


def build_payload(
    *,
    preflip_json: Path = PREFLIP_JSON,
    watcher_json: Path = WATCHER_JSON,
    brain_json: Path = BRAIN_JSON,
    core_confidence_json: Path = CORE_CONFIDENCE_JSON,
    temperature_json: Path = TEMPERATURE_JSON,
    heating_json: Path = HEATING_JSON,
    probability_json: Path = PROBABILITY_JSON,
    probability_repair_json: Path = PROBABILITY_REPAIR_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    preflip_rows = by_icao(read_json(preflip_json))
    watcher_rows = by_icao(read_json(watcher_json))
    brain_rows = by_icao(read_json(brain_json))
    confidence_rows = by_icao(read_json(core_confidence_json))
    temperature_rows = by_icao(read_json(temperature_json))
    heating_rows = by_icao(read_json(heating_json))
    probability_rows = by_icao(read_json(probability_json))
    probability_repair = probability_repair_lookup(read_json(probability_repair_json))
    all_icaos = sorted(set(preflip_rows) | set(watcher_rows))

    out_rows: list[dict[str, Any]] = []
    for icao in all_icaos:
        preflip = preflip_rows.get(icao, {})
        watcher = watcher_rows.get(icao, {})
        brain = brain_rows.get(icao, {})
        confidence = confidence_rows.get(icao, {})
        temperature = temperature_rows.get(icao, {})
        heating = heating_rows.get(icao, {})
        probability = probability_rows.get(icao, {})
        issues = collect_issues(
            preflip=preflip,
            watcher=watcher,
            brain=brain,
            confidence=confidence,
            temperature=temperature,
            heating=heating,
            probability=probability,
            probability_repair=probability_repair,
        )
        severity = "clean"
        if any(item["severity"] == "P0" for item in issues):
            severity = "P0"
        elif any(item["severity"] == "P1" for item in issues):
            severity = "P1"
        state = signal_status(preflip)
        notification = watcher.get("telegram_notification") if isinstance(watcher.get("telegram_notification"), Mapping) else {}
        out_rows.append(
            {
                "icao": icao,
                "city": preflip.get("city") or brain.get("city") or temperature.get("city"),
                "local_date": preflip.get("local_date") or brain.get("local_date") or temperature.get("local_date"),
                "severity": severity,
                "issue_count": len(issues),
                "issues": issues,
                "telegram_alert_candidate": bool(preflip.get("telegram_alert_candidate")),
                "review_alert_candidate": bool(preflip.get("review_alert_candidate")),
                "telegram_sent": bool(notification.get("ok")),
                "telegram_status": notification.get("status"),
                "alert_status": preflip.get("alert_status"),
                "signal_state_status": state,
                "signal_state_reasons": (preflip.get("signal_state") or {}).get("reasons")
                if isinstance(preflip.get("signal_state"), Mapping)
                else None,
                "strategy_core_gate": preflip.get("strategy_core_gate"),
                "strategy_core_blockers": preflip.get("strategy_core_blockers"),
                "brain_verdict": preflip.get("brain_verdict") or brain.get("brain_verdict"),
                "core_confidence": brain.get("core_confidence") or confidence.get("core_confidence"),
                "bucket_posture": probability.get("bucket_posture"),
                "heating_path": preflip.get("heating_path") or heating.get("heating_path"),
                "temperature_phase": preflip.get("temperature_phase") or temperature.get("temperature_phase") or heating.get("temperature_phase"),
                "primary_bucket": preflip.get("primary_bucket") or brain.get("primary_bucket"),
                "candidate_bucket": preflip.get("candidate_next_bucket"),
                "market_yes": market_yes(preflip),
                "read_only": True,
                "model_quality_only": model_quality_only(
                    preflip=preflip,
                    brain=brain,
                    issues=issues,
                ),
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        )

    out_rows.sort(key=lambda row: ({"P0": 0, "P1": 1, "clean": 2}.get(str(row.get("severity")), 9), str(row.get("icao"))))
    issue_counter = Counter(
        issue["issue_code"]
        for row in out_rows
        for issue in row.get("issues") or []
    )
    severity_counter = Counter(str(row.get("severity")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_telegram_gate_audit",
        "read_only": True,
        "model_quality_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_severity": dict(severity_counter),
            "active_p0": sum(1 for row in out_rows if row.get("severity") == "P0"),
            "active_p1": sum(1 for row in out_rows if row.get("severity") == "P1"),
            "telegram_candidates": sum(1 for row in out_rows if row.get("telegram_alert_candidate")),
            "review_candidates": sum(1 for row in out_rows if row.get("review_alert_candidate")),
            "telegram_sent": sum(1 for row in out_rows if row.get("telegram_sent")),
            "by_issue": dict(issue_counter),
            "p0_icaos": [row["icao"] for row in out_rows if row.get("severity") == "P0"],
            "p1_icaos": [row["icao"] for row in out_rows if row.get("severity") == "P1"],
        },
        "rows": out_rows,
        "source_paths": {
            "preflip_json": str(preflip_json),
            "watcher_json": str(watcher_json),
            "brain_json": str(brain_json),
            "core_confidence_json": str(core_confidence_json),
            "temperature_json": str(temperature_json),
            "heating_json": str(heating_json),
            "probability_json": str(probability_json),
            "probability_repair_json": str(probability_repair_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Telegram Gate Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only weather-brain Telegram gate audit**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Active P0: **{summary.get('active_p0')}**",
        f"- Active P1: **{summary.get('active_p1')}**",
        f"- Review-only candidates: **{summary.get('review_candidates')}**",
        f"- By issue: `{summary.get('by_issue')}`",
        "",
        "| Severity | ICAO | City | Candidate | Sent | Status | State | Brain | Core | Issues |",
        "|---|---:|---|---:|---:|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        if row.get("severity") == "clean":
            continue
        issue_codes = ",".join(str(item.get("issue_code")) for item in row.get("issues") or [])
        lines.append(
            "| {severity} | `{icao}` | {city} | {candidate} | {sent} | {status} | {state} | {brain} | {core} | {issues} |".format(
                severity=row.get("severity"),
                icao=row.get("icao"),
                city=row.get("city"),
                candidate=row.get("telegram_alert_candidate"),
                sent=row.get("telegram_sent"),
                status=row.get("alert_status"),
                state=row.get("signal_state_status"),
                brain=row.get("brain_verdict"),
                core=row.get("core_confidence"),
                issues=issue_codes,
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "severity",
    "icao",
    "city",
    "local_date",
    "telegram_alert_candidate",
    "review_alert_candidate",
    "telegram_sent",
    "alert_status",
    "signal_state_status",
    "strategy_core_gate",
    "brain_verdict",
    "core_confidence",
    "bucket_posture",
    "heating_path",
    "temperature_phase",
    "primary_bucket",
    "candidate_bucket",
    "market_yes",
    "issue_count",
    "issue_codes",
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
                    **{field: row.get(field) for field in CSV_FIELDS if field != "issue_codes"},
                    "issue_codes": ";".join(str(item.get("issue_code")) for item in row.get("issues") or []),
                }
            )


def run_weather_brain_telegram_gate_audit() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_telegram_gate_audit()
    print(f"weather_brain_telegram_gate_audit {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
