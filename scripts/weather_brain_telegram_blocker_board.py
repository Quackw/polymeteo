#!/usr/bin/env python3
"""Explain why weather-brain review/pre-flip rows are not Telegram-ready.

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

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PREFLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
GATE_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_telegram_gate_audit.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.csv"

ACTIVE_PREFLIP_STATUSES = {"pre_flip_watch", "pre_flip_strong"}
MONEY_LANE_TG_STRATEGIES = {"pre_peak_stall_upper_NO", "confirmed_bucket_lag"}
FRAGILE_WEATHER = {"fragile_heating_path_weather_risk", "weather_warns_against_bucket_chase"}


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


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def market(preflip: Mapping[str, Any]) -> Mapping[str, Any]:
    value = preflip.get("market_comparison")
    return value if isinstance(value, Mapping) else {}


def signal_state(preflip: Mapping[str, Any]) -> Mapping[str, Any]:
    value = preflip.get("signal_state")
    return value if isinstance(value, Mapping) else {}


def strategy_name(preflip: Mapping[str, Any]) -> str:
    alignment = preflip.get("strategy_alignment")
    if isinstance(alignment, Mapping):
        return str(alignment.get("strategy") or "")
    return ""


def has_low_core_bridge(preflip: Mapping[str, Any]) -> bool:
    reasons = [str(item) for item in preflip.get("strategy_core_reasons") or []]
    return any(
        reason.startswith(("aligned_upper_no_low_core_bridge:", "directional_upper_no_low_core_bridge:"))
        for reason in reasons
    )


def blocker_row(code: str, detail: str, next_action: str) -> dict[str, str]:
    return {"blocker": code, "detail": detail, "next_action": next_action}


UNBLOCK_CRITERION_BY_BLOCKER = {
    "not_active_pre_flip_shape": "alert_status becomes pre_flip_watch/pre_flip_strong",
    "signal_state_not_active": "signal_state becomes active",
    "not_in_entry_window": "entry_timing_state becomes entry_window",
    "strategy_core_not_ready": "strategy_core_gate becomes strategy_core_ready",
    "strategy_not_money_lane": "strategy is promoted into money-lane policy",
    "core_market_not_confirming_strategy": "core_vs_market confirms strategy direction",
    "core_probability_too_low": "candidate core probability clears Telegram threshold",
    "review_only_low_core_bridge": "review bridge either graduates on stronger probability/weather or stays review-only",
    "core_market_edge_unconfirmed": "core-market edge becomes confirmed instead of review-only",
    "fragile_weather_context": "weather trust is no longer fragile or row stays review-only",
    "missing_candidate_price": "candidate market price is present and fresh",
    "market_already_moved": "fresh entry appears before market reprices",
    "gate_audit:telegram_probability_overconfidence_segment": "probability segment clears repair board or row has independent fresh confirmation",
}


def unblock_criterion(blockers: list[Mapping[str, str]]) -> str:
    criteria: list[str] = []
    for blocker in blockers:
        code = str(blocker.get("blocker") or "")
        if code in UNBLOCK_CRITERION_BY_BLOCKER:
            criteria.append(UNBLOCK_CRITERION_BY_BLOCKER[code])
        elif code.startswith("gate_audit:"):
            criteria.append("Telegram gate audit has zero safety issues")
    return "; ".join(dict.fromkeys(criteria)) if criteria else "candidate already satisfies Telegram blocker checks"


def telegram_blockers(preflip: Mapping[str, Any], gate: Mapping[str, Any]) -> list[dict[str, str]]:
    blockers: list[dict[str, str]] = []
    alert_status = str(preflip.get("alert_status") or "")
    state = str(signal_state(preflip).get("status") or "")
    strategy_gate = str(preflip.get("strategy_core_gate") or "")
    entry_timing = str(preflip.get("entry_timing_state") or "")
    strategy = strategy_name(preflip)
    m = market(preflip)
    yes = safe_float(m.get("candidate_market_yes_price"))
    recent_lift = safe_float(m.get("candidate_recent_lift_move"))
    market_verdict = str(m.get("candidate_market_verdict") or "")
    market_status = str(m.get("market_compare_status") or "")
    weather_trust = str(preflip.get("weather_trust_verdict") or "")
    review_only = bool(preflip.get("review_alert_candidate")) and not bool(preflip.get("telegram_alert_candidate"))
    low_core_bridge = has_low_core_bridge(preflip)
    core_blockers = [str(item) for item in preflip.get("strategy_core_blockers") or []]
    gate_issues = [
        str(issue.get("issue_code"))
        for issue in gate.get("issues") or []
        if isinstance(issue, Mapping) and issue.get("issue_code")
    ]

    if alert_status not in ACTIVE_PREFLIP_STATUSES:
        blockers.append(
            blocker_row(
                "not_active_pre_flip_shape",
                f"alert_status={alert_status or 'unknown'}",
                "keep as observe/bucket-hold learning; TG money lane only wants fresh pre-flip rows",
            )
        )
    if state != "active":
        blockers.append(
            blocker_row(
                "signal_state_not_active",
                f"signal_state={state or 'unknown'}",
                "wait for model/core/market state to become active again",
            )
        )
    if entry_timing != "entry_window":
        blockers.append(
            blocker_row(
                "not_in_entry_window",
                f"entry_timing_state={entry_timing or 'unknown'}",
                "wait for a real entry window, not too-early or late-context",
            )
        )
    if strategy_gate != "strategy_core_ready":
        blockers.append(
            blocker_row(
                "strategy_core_not_ready",
                f"strategy_core_gate={strategy_gate or 'unknown'}",
                "repair upstream strategy/core confirmation before Telegram",
            )
        )
    if strategy_gate == "strategy_core_ready" and strategy and strategy not in MONEY_LANE_TG_STRATEGIES:
        blockers.append(
            blocker_row(
                "strategy_not_money_lane",
                f"strategy={strategy}",
                "keep in paper/review until this strategy is promoted into money lane",
            )
        )
    if "core_market_not_confirming_strategy" in core_blockers:
        blockers.append(
            blocker_row(
                "core_market_not_confirming_strategy",
                "strategy/core alignment lacks market confirmation",
                "improve core_vs_market confirmation or keep review-only",
            )
        )
    if review_only and low_core_bridge:
        blockers.append(
            blocker_row(
                "review_only_low_core_bridge",
                f"review_bridge core_probability={m.get('candidate_core_probability')} yes={yes} market_status={market_status or 'unknown'}",
                "keep as review-only bridge until probability/weather improve; do not treat as strict TG-ready edge",
            )
        )
    elif market_verdict == "core_probability_too_low" or "core_probability_too_low" in core_blockers:
        blockers.append(
            blocker_row(
                "core_probability_too_low",
                f"core_probability={m.get('candidate_core_probability')} yes={yes}",
                "raise core probability quality before TG; do not bridge thin probability blindly",
            )
        )
    if market_verdict == "core_market_edge_unconfirmed":
        blockers.append(
            blocker_row(
                "core_market_edge_unconfirmed",
                f"core_probability={m.get('candidate_core_probability')} yes={yes}",
                "keep review-only until core_vs_market confirms the edge",
            )
        )
    if weather_trust in FRAGILE_WEATHER:
        blockers.append(
            blocker_row(
                "fragile_weather_context",
                f"weather_trust_verdict={weather_trust}",
                "keep fragile heating/weather rows in review until truth/evidence confirms them",
            )
        )
    if yes is None:
        blockers.append(
            blocker_row(
                "missing_candidate_price",
                "candidate_market_yes_price missing",
                "repair quote bridge before Telegram candidate selection",
            )
        )
    elif yes >= 0.80 or (recent_lift is not None and recent_lift >= 0.35) or market_status == "market_already_prices_candidate_high":
        blockers.append(
            blocker_row(
                "market_already_moved",
                f"yes={yes} recent_lift={recent_lift}",
                "cancel TG; keep as after-fact learning only",
            )
        )
    for issue in gate_issues:
        if issue.startswith("telegram_allowed_") or issue.startswith("telegram_probability_"):
            blockers.append(
                blocker_row(
                    f"gate_audit:{issue}",
                    "gate audit found a safety issue",
                    "fix Telegram gate invariant before any send",
                )
            )
    return blockers


def row_state(preflip: Mapping[str, Any], blockers: list[Mapping[str, str]]) -> str:
    if preflip.get("telegram_alert_candidate"):
        return "telegram_ready"
    if preflip.get("review_alert_candidate"):
        return "review_only"
    if str(preflip.get("alert_status") or "") in ACTIVE_PREFLIP_STATUSES:
        return "blocked_pre_flip"
    if blockers:
        return "observe_blocked"
    return "observe"


def build_payload(
    *,
    preflip_json: Path = PREFLIP_JSON,
    gate_audit_json: Path = GATE_AUDIT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    preflip_payload = read_json(preflip_json)
    gate_by_icao = by_icao(read_json(gate_audit_json))
    out_rows: list[dict[str, Any]] = []
    for preflip in rows(preflip_payload):
        icao = str(preflip.get("icao") or "").strip().upper()
        if not icao:
            continue
        blockers = telegram_blockers(preflip, gate_by_icao.get(icao, {}))
        state = row_state(preflip, blockers)
        if state == "observe":
            continue
        m = market(preflip)
        out_rows.append(
            {
                "icao": icao,
                "city": preflip.get("city"),
                "local_date": preflip.get("local_date"),
                "row_state": state,
                "telegram_alert_candidate": bool(preflip.get("telegram_alert_candidate")),
                "review_alert_candidate": bool(preflip.get("review_alert_candidate")),
                "alert_status": preflip.get("alert_status"),
                "alert_score": preflip.get("alert_score"),
                "entry_timing_state": preflip.get("entry_timing_state"),
                "strategy_core_gate": preflip.get("strategy_core_gate"),
                "strategy": strategy_name(preflip),
                "candidate_bucket": preflip.get("candidate_next_bucket"),
                "candidate_core_probability": m.get("candidate_core_probability"),
                "candidate_market_yes_price": m.get("candidate_market_yes_price"),
                "candidate_market_verdict": m.get("candidate_market_verdict"),
                "candidate_recent_lift_move": m.get("candidate_recent_lift_move"),
                "weather_trust_verdict": preflip.get("weather_trust_verdict"),
                "blocker_count": len(blockers),
                "blockers": blockers,
                "primary_next_action": blockers[0]["next_action"] if blockers else "candidate can stay in TG path",
                "telegram_unblock_criterion": unblock_criterion(blockers),
                "read_only": True,
                "model_quality_only": True,
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        )

    state_order = {"telegram_ready": 0, "review_only": 1, "blocked_pre_flip": 2, "observe_blocked": 3}
    out_rows.sort(
        key=lambda row: (
            state_order.get(str(row.get("row_state")), 9),
            -int(row.get("alert_score") or 0),
            str(row.get("icao")),
        )
    )
    by_state = Counter(str(row.get("row_state")) for row in out_rows)
    by_blocker = Counter(
        str(blocker.get("blocker"))
        for row in out_rows
        for blocker in row.get("blockers") or []
    )
    review_rows = [row for row in out_rows if row.get("row_state") == "review_only"]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_telegram_blocker_board",
        "read_only": True,
        "model_quality_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "telegram_ready_rows": by_state.get("telegram_ready", 0),
            "review_only_rows": by_state.get("review_only", 0),
            "blocked_pre_flip_rows": by_state.get("blocked_pre_flip", 0),
            "by_row_state": dict(by_state),
            "by_blocker": dict(by_blocker),
            "review_icaos": [str(row.get("icao")) for row in review_rows],
            "top_next_action": review_rows[0].get("primary_next_action") if review_rows else "wait for a true TG-ready row",
        },
        "rows": out_rows,
        "source_paths": {
            "preflip_json": str(preflip_json),
            "gate_audit_json": str(gate_audit_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Telegram Blocker Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. Explains Telegram blockers; does not send alerts.",
        "",
        f"- Telegram-ready rows: **{summary.get('telegram_ready_rows')}**",
        f"- Review-only rows: **{summary.get('review_only_rows')}**",
        f"- Blocked pre-flip rows: **{summary.get('blocked_pre_flip_rows')}**",
        f"- Review ICAO: `{summary.get('review_icaos')}`",
        f"- By blocker: `{summary.get('by_blocker')}`",
        "",
        "| State | ICAO | Status | Score | Gate | Strategy | Yes | Core p | Main blocker | Next action | Unblock criterion |",
        "|---|---:|---|---:|---|---|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = row.get("blockers") if isinstance(row.get("blockers"), list) else []
        main = blockers[0].get("blocker") if blockers and isinstance(blockers[0], Mapping) else ""
        lines.append(
            "| {state} | `{icao}` | {status} | {score} | {gate} | {strategy} | {yes} | {core} | {main} | {next_action} | {criterion} |".format(
                state=row.get("row_state"),
                icao=row.get("icao"),
                status=row.get("alert_status"),
                score=row.get("alert_score"),
                gate=row.get("strategy_core_gate"),
                strategy=row.get("strategy"),
                yes=row.get("candidate_market_yes_price"),
                core=row.get("candidate_core_probability"),
                main=main,
                next_action=row.get("primary_next_action"),
                criterion=row.get("telegram_unblock_criterion"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "row_state",
    "icao",
    "city",
    "local_date",
    "alert_status",
    "alert_score",
    "entry_timing_state",
    "strategy_core_gate",
    "strategy",
    "candidate_bucket",
    "candidate_core_probability",
    "candidate_market_yes_price",
    "candidate_market_verdict",
    "candidate_recent_lift_move",
    "weather_trust_verdict",
    "blocker_count",
    "primary_next_action",
    "telegram_unblock_criterion",
]


def write_csv(path: Path, rows_out: list[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows_out:
            writer.writerow(dict(row))


def run_weather_brain_telegram_blocker_board(
    *,
    preflip_json: Path = PREFLIP_JSON,
    gate_audit_json: Path = GATE_AUDIT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(preflip_json=preflip_json, gate_audit_json=gate_audit_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> None:
    payload = run_weather_brain_telegram_blocker_board()
    print(f"weather_brain_telegram_blocker_board {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")


if __name__ == "__main__":
    main()
