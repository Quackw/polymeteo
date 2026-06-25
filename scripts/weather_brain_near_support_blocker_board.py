#!/usr/bin/env python3
"""Read-only board for paper rows that nearly reach supported status.

This board explains why the current paper chain has zero supported rows. It
reads existing weather-brain paper and strict boards only. It does not send
Telegram messages, place orders, change risk, toggle live flags, or change any
paper permission.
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
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
STRICT_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
GO_NO_GO_JSON = ANALYSIS_DIR / "weather_brain_go_no_go_control_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_near_support_blocker_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_near_support_blocker_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_near_support_blocker_board.csv"

STRICT_SUPPORTED_PERMISSIONS = {"paper_sim_weather_supported"}
SOFT_SUPPORTED_PERMISSIONS = {"paper_sim_weather_supported_soft"}
TRIAL_SUPPORTED_PERMISSIONS = {"paper_trial_weather_supported"}
OBSERVATION_PERMISSIONS = {"paper_observation_candidate"}
SUPPORTED_PERMISSIONS = STRICT_SUPPORTED_PERMISSIONS | SOFT_SUPPORTED_PERMISSIONS
MONEY_LANE_FALLBACK = {"pre_peak_stall_upper_NO", "confirmed_bucket_lag", "printed_bucket_market_lag_v2"}

CSV_FIELDS = [
    "rank",
    "near_support_score",
    "near_support_band",
    "primary_blocker",
    "next_action",
    "icao",
    "city",
    "local_date",
    "strategy",
    "side",
    "paper_permission",
    "paper_outcome",
    "effective_flow_blocker_class",
    "diagnostic_blocker_class",
    "diagnostic_blocker_reason_group",
    "control_primary_blocker_class",
    "post_timing_primary_blocker_class",
    "telegram_row_state",
    "entry_price",
    "strategy_bucket",
    "brain_primary_bucket",
    "preflip_bucket_link_status",
    "preflip_signal_status",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def money_lane_strategies(paper_summary: Mapping[str, Any]) -> set[str]:
    value = paper_summary.get("money_lane_strategies")
    if isinstance(value, list):
        parsed = {str(item) for item in value if str(item)}
        if parsed:
            return parsed
    return set(MONEY_LANE_FALLBACK)


def is_supported(row: Mapping[str, Any]) -> bool:
    return str(row.get("paper_permission") or "") in SUPPORTED_PERMISSIONS


def is_trial_supported(row: Mapping[str, Any]) -> bool:
    return str(row.get("paper_permission") or "") in TRIAL_SUPPORTED_PERMISSIONS


def is_observation_candidate(row: Mapping[str, Any]) -> bool:
    return str(row.get("paper_permission") or "") in OBSERVATION_PERMISSIONS


def top_values(rows_: list[Mapping[str, Any]], key: str, *, limit: int = 10) -> dict[str, int]:
    return dict(Counter(str(row.get(key) or "missing") for row in rows_).most_common(limit))


def first_present(mapping: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in mapping:
            return mapping.get(key)
    return None


def safe_levers(
    *,
    paper_summary: Mapping[str, Any],
    near_rows: list[Mapping[str, Any]],
    money_lane_current_rows: list[Mapping[str, Any]],
) -> list[str]:
    levers: list[str] = []
    current_icaos = sorted({str(row.get("icao") or "") for row in money_lane_current_rows if row.get("icao")})
    if current_icaos:
        levers.append(
            "paper_only_wait_for_entry_window:"
            + ",".join(current_icaos)
            + " - keep live/TG closed; re-check when preheat becomes entry window"
        )

    nearest_blockers = Counter(str(row.get("primary_blocker") or "") for row in near_rows)
    if nearest_blockers.get("timing_preheat_wait") or nearest_blockers.get("timing_or_signal_state"):
        levers.append(
            "paper_only_timing_observer - refresh board during local entry windows before changing any gate"
        )

    reason_counts = paper_summary.get("by_diagnostic_blocker_reason_group")
    if isinstance(reason_counts, Mapping) and int(reason_counts.get("watch_only_brain_uncertain") or 0) > 0:
        levers.append(
            "brain_uncertain_drilldown - repair weather-brain certainty upstream; do not promote uncertain rows"
        )

    if isinstance(reason_counts, Mapping) and int(reason_counts.get("strategy_bucket_not_primary_or_runner") or 0) > 0:
        levers.append(
            "bucket_alignment_drilldown - require primary/runner alignment before supported paper"
        )

    return levers or [
        "no_safe_paper_lever_found - keep waiting; the board found no narrow paper-only opening"
    ]


def primary_blocker(row: Mapping[str, Any]) -> tuple[str, str]:
    permission = str(row.get("paper_permission") or "")
    effective = str(row.get("effective_flow_blocker_class") or "")
    reason = str(row.get("diagnostic_blocker_reason_group") or "")
    control = str(row.get("control_primary_blocker_class") or "")
    post = str(row.get("post_timing_primary_blocker_class") or "")

    if not row.get("strategy_bucket"):
        return "missing_strategy_bucket", "keep blocked until strategy bucket is present"
    if permission == "paper_blocked_after_fact_market_moved":
        return "after_fact_market_moved", "do not chase; wait for a fresh entry window"
    if permission == "paper_watch_only_brain_uncertain":
        return "brain_uncertain_watch_only", "keep watch-only until weather brain leaves uncertain mode"
    if permission == "paper_blocked_by_weather_brain":
        if "strategy_bucket_not_primary_or_runner" in reason:
            return "strategy_bucket_not_primary_or_runner", "require primary or runner bucket alignment"
        return "weather_brain_not_confirming", "require weather brain confirmation before support"
    if permission == "paper_blocked_by_signal_state":
        if control:
            return control, "wait for the right signal and local entry window"
        if post:
            return post, "keep post-window review-only until the next valid window"
        if effective == "timing":
            return "timing_or_signal_state", "wait for a valid entry window and active signal"
        return "signal_state_not_supported", "wait for signal state to become paper-eligible"
    if effective:
        return effective, "repair or wait for this blocker before support"
    return "unknown_blocker", "inspect row before changing gates"


def score_row(row: Mapping[str, Any], money_lanes: set[str]) -> int:
    permission = str(row.get("paper_permission") or "")
    effective = str(row.get("effective_flow_blocker_class") or "")
    control = str(row.get("control_primary_blocker_class") or "")
    post = str(row.get("post_timing_primary_blocker_class") or "")
    reason = str(row.get("diagnostic_blocker_reason_group") or "")
    strategy = str(row.get("strategy") or "")

    score = 0
    if strategy not in money_lanes:
        score += 2
    if not row.get("strategy_bucket"):
        score += 6

    score += {
        "paper_blocked_by_signal_state": 1,
        "paper_blocked_by_weather_brain": 4,
        "paper_watch_only_brain_uncertain": 5,
        "paper_blocked_after_fact_market_moved": 6,
    }.get(permission, 7)

    score += {
        "timing": 1,
        "brain": 4,
        "historical_local_date": 6,
        "non_actionable_repair_focus_decision": 4,
        "non_actionable_research_strategy": 5,
        "non_actionable_strategy_without_bucket": 6,
    }.get(effective, 2 if effective else 1)

    if control == "timing_preheat_wait":
        score += 0
    elif control == "timing_watch_only_wait":
        score += 1
    elif control == "timing_after_fact_or_late_context":
        score += 4
    elif control:
        score += 2

    if post:
        score += 2
    if "core_market_not_confirming" in reason:
        score += 1
    if "watch_only_brain_uncertain" in reason:
        score += 3
    if str(row.get("paper_outcome") or "") not in {"paper_pending_truth", ""}:
        score += 2
    return score


def band(score: int) -> str:
    if score <= 4:
        return "near"
    if score <= 8:
        return "medium"
    return "far"


def compact_row(row: Mapping[str, Any], *, rank: int, score: int) -> dict[str, Any]:
    blocker, next_action = primary_blocker(row)
    out = {
        "rank": rank,
        "near_support_score": score,
        "near_support_band": band(score),
        "primary_blocker": blocker,
        "next_action": next_action,
    }
    for key in CSV_FIELDS:
        if key in out:
            continue
        value = row.get(key)
        if value not in (None, "", [], {}):
            out[key] = value
    return out


def build_payload() -> dict[str, Any]:
    paper = read_json(PAPER_JSON)
    strict = read_json(STRICT_JSON)
    go_no_go = read_json(GO_NO_GO_JSON)
    paper_summary = summary(paper)
    strict_summary = summary(strict)
    go_summary = summary(go_no_go)
    money_lanes = money_lane_strategies(paper_summary)

    paper_rows = rows(paper)
    true_supported_rows = [row for row in paper_rows if is_supported(row)]
    trial_supported_rows = [row for row in paper_rows if is_trial_supported(row)]
    observation_rows = [row for row in paper_rows if is_observation_candidate(row)]
    blocked_rows = [
        row
        for row in paper_rows
        if not is_supported(row) and not is_trial_supported(row) and not is_observation_candidate(row)
    ]
    scored = sorted(
        ((score_row(row, money_lanes), row) for row in blocked_rows),
        key=lambda item: (
            item[0],
            str(item[1].get("icao") or ""),
            str(item[1].get("strategy") or ""),
        ),
    )
    near_rows = [compact_row(row, rank=idx + 1, score=score) for idx, (score, row) in enumerate(scored[:25])]
    money_lane_current_rows = [
        item for item in paper_summary.get("paper_money_lane_current_timing_details") or [] if isinstance(item, Mapping)
    ]

    all_nearest_counts = Counter(
        primary_blocker(row)[0]
        for score, row in scored
        if score <= 4
    )
    displayed_counts = Counter(str(row.get("primary_blocker") or "") for row in near_rows)
    band_counts = Counter(str(row.get("near_support_band") or "") for row in near_rows)

    summary_payload = {
        "paper_rows": paper_summary.get("rows"),
        "supported_rows_all": len(true_supported_rows),
        "strict_supported_rows": first_present(paper_summary, "paper_supported_rows", "strict_supported_rows"),
        "soft_supported_rows": first_present(paper_summary, "paper_soft_supported_rows", "soft_supported_rows"),
        "trial_supported_rows": len(trial_supported_rows),
        "trial_supported_rows_excluded_from_support": len(trial_supported_rows),
        "observation_candidate_rows": len(observation_rows),
        "observation_candidate_rows_excluded_from_support": len(observation_rows),
        "blocked_rows": len(blocked_rows),
        "near_rows": sum(1 for score, _row in scored if score <= 4),
        "medium_rows": sum(1 for score, _row in scored if 4 < score <= 8),
        "far_rows": sum(1 for score, _row in scored if score > 8),
        "top_nearest_primary_blockers": dict(all_nearest_counts.most_common(10)),
        "top_displayed_primary_blockers": dict(displayed_counts.most_common(10)),
        "top_near_support_bands": dict(band_counts.most_common()),
        "top_near_support_icaos": top_values(near_rows, "icao"),
        "top_near_support_cities": top_values(near_rows, "city"),
        "money_lane_current_actionable_rows": paper_summary.get("paper_money_lane_current_actionable_blocked_rows"),
        "money_lane_current_timing_icaos": [
            str(row.get("icao")) for row in money_lane_current_rows if row.get("icao")
        ],
        "money_lane_current_timing_details": money_lane_current_rows,
        "by_permission": paper_summary.get("by_permission"),
        "by_diagnostic_blocker_class": paper_summary.get("by_diagnostic_blocker_class"),
        "by_diagnostic_blocker_reason_group": paper_summary.get("by_diagnostic_blocker_reason_group"),
        "by_money_lane_current_actionable_blocker_class": paper_summary.get(
            "by_money_lane_current_actionable_blocker_class"
        ),
        "by_money_lane_current_actionable_reason_group": paper_summary.get(
            "by_money_lane_current_actionable_reason_group"
        ),
        "strict_paper_signal_candidates": strict_summary.get("strict_paper_signal_candidates"),
        "telegram_auto_send_allowed_by_this_board": strict_summary.get("telegram_auto_send_allowed_by_this_board"),
        "go_no_go_stage": go_summary.get("go_no_go_stage") or go_summary.get("stage"),
        "go_no_go_verdict": go_summary.get("go_no_go_verdict") or go_summary.get("automation_verdict"),
        "safe_paper_only_levers": safe_levers(
            paper_summary=paper_summary,
            near_rows=near_rows,
            money_lane_current_rows=money_lane_current_rows,
        ),
        "next_action": (
            "inspect the nearest blocked rows; do not weaken gates or tune risk until a near row shows one concrete repair"
        ),
    }
    return {
        "generated_at_utc": now_utc(),
        "mode": "weather_brain_near_support_blocker_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "telegram_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "trading_logic_changed": False,
        "source_paths": {
            "paper": str(PAPER_JSON),
            "strict": str(STRICT_JSON),
            "go_no_go": str(GO_NO_GO_JSON),
        },
        "summary": summary_payload,
        "rows": near_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Weather Brain Near-Support Blocker Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: no Telegram sends, no orders, no live flags, no risk changes.",
        "",
        f"- Paper rows: **{s.get('paper_rows')}**",
        f"- True supported rows: **{s.get('supported_rows_all')}**",
        f"- Strict / soft / trial: **{s.get('strict_supported_rows')} / {s.get('soft_supported_rows')} / {s.get('trial_supported_rows')}**",
        f"- Trial rows excluded from true support: **{s.get('trial_supported_rows_excluded_from_support')}**",
        f"- Observation rows excluded from true support: **{s.get('observation_candidate_rows_excluded_from_support')}**",
        f"- Blocked rows: **{s.get('blocked_rows')}**",
        f"- Near / medium / far: **{s.get('near_rows')} / {s.get('medium_rows')} / {s.get('far_rows')}**",
        f"- Top primary blockers in near rows: `{s.get('top_nearest_primary_blockers')}`",
        f"- Top near-support ICAOs: `{s.get('top_near_support_icaos')}`",
        f"- Money-lane current timing ICAOs: `{s.get('money_lane_current_timing_icaos')}`",
        f"- Top primary blockers in displayed rows: `{s.get('top_displayed_primary_blockers')}`",
        f"- Permissions: `{s.get('by_permission')}`",
        f"- Diagnostic blocker classes: `{s.get('by_diagnostic_blocker_class')}`",
        f"- Money-lane current actionable blockers: `{s.get('by_money_lane_current_actionable_blocker_class')}`",
        f"- Strict candidates: **{s.get('strict_paper_signal_candidates')}**",
        f"- Go/no-go: **{s.get('go_no_go_verdict')}**",
        f"- Safe paper-only levers: `{s.get('safe_paper_only_levers')}`",
        f"- Next action: {s.get('next_action')}",
        "",
        "| Rank | Band | Blocker | ICAO | Strategy | Permission | Flow | Action |",
        "|---:|---|---|---:|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {rank} | {band} | {blocker} | `{icao}` | {strategy} | {permission} | {flow} | {action} |".format(
                rank=row.get("rank"),
                band=row.get("near_support_band"),
                blocker=row.get("primary_blocker"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                permission=row.get("paper_permission"),
                flow=row.get("effective_flow_blocker_class"),
                action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def main() -> int:
    payload = build_payload()
    write_outputs(payload)
    s = payload["summary"]
    print(
        "weather_brain_near_support_blocker_board "
        f"rows={s['paper_rows']} true_supported={s['supported_rows_all']} "
        f"trial_excluded={s['trial_supported_rows_excluded_from_support']} "
        f"near={s['near_rows']} medium={s['medium_rows']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
