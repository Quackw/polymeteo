#!/usr/bin/env python3
"""Parallel hardening board while strict/soft weather-brain rows await closeout.

Read-only. This report does not relax Telegram, does not enable live, does not
change risk limits, and does not place orders. It prepares the operator's next
decisions by joining:

- strict/soft closeout diagnostics,
- soft -> strict-review promotion rules,
- actionable P2 repairs,
- Telegram review blockers,
- evidence freshness, and
- historical/replay priors for current strict/soft rows.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CLOSEOUT_DIAGNOSTIC_JSON = ANALYSIS_DIR / "weather_brain_supported_closeout_diagnostic_board.json"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
P2_JSON = ANALYSIS_DIR / "weather_brain_p2_money_repair_worklist.json"
TG_BLOCKER_JSON = ANALYSIS_DIR / "weather_brain_telegram_blocker_board.json"
FRESHNESS_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_freshness_board.json"
SOFT_CONTROL_JSON = ANALYSIS_DIR / "weather_brain_soft_support_control_board.json"
MONEY_LANE_JSON = ANALYSIS_DIR / "strategy_money_lane_board.json"
HISTORICAL_PRIOR_JSON = ANALYSIS_DIR / "weather_brain_historical_station_prior.json"
HISTORICAL_COVERAGE_JSON = ANALYSIS_DIR / "weather_brain_historical_prior_coverage_audit.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_parallel_hardening_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_parallel_hardening_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_parallel_hardening_board.csv"

STRICT_LANE = "strict_supported"
SOFT_LANE = "soft_supported"
CLOSED_OUTCOMES = {"paper_win", "paper_loss"}
FALLBACK_MONEY_LANE_STRATEGIES = {"pre_peak_stall_upper_NO", "confirmed_bucket_lag"}
HARD_NO_PROMOTE_REASONS = {
    "shadow_only_strategy",
    "city_quarantine",
    "source_blocker",
    "active_p0",
    "active_p1",
    "missing_local_date",
    "date_mismatch",
    "missing_closeout",
    "missing_truth_bucket",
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


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def ratio(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def money_lane_strategies(payload: Mapping[str, Any]) -> set[str]:
    strategies = {
        str(item).strip()
        for item in (summary(payload).get("money_candidate_strategies") or [])
        if str(item).strip()
    }
    return strategies or set(FALLBACK_MONEY_LANE_STRATEGIES)


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def text_has_any(text: str, needles: Iterable[str]) -> bool:
    lowered = text.lower()
    return any(needle.lower() in lowered for needle in needles)


def hard_reason(row: Mapping[str, Any]) -> str:
    reason = str(row.get("pending_reason") or "")
    detail = str(row.get("pending_detail") or row.get("operational_policy_reason") or "")
    if reason in HARD_NO_PROMOTE_REASONS:
        return reason
    if text_has_any(detail, HARD_NO_PROMOTE_REASONS):
        return detail
    return ""


def closed_stats(closed_rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    wins = sum(1 for row in closed_rows if str(row.get("paper_outcome") or "") == "paper_win")
    losses = sum(1 for row in closed_rows if str(row.get("paper_outcome") or "") == "paper_loss")
    pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed_rows), 4)
    return {
        "closed_rows": len(closed_rows),
        "wins": wins,
        "losses": losses,
        "win_rate": ratio(wins, len(closed_rows)),
        "pnl_usd": pnl,
    }


def similar_rows(target: Mapping[str, Any], history: list[Mapping[str, Any]]) -> tuple[list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    target_icao = str(target.get("icao") or "").strip().upper()
    target_strategy = str(target.get("strategy") or "").strip()
    target_side = str(target.get("side") or "").strip()
    target_bucket = bucket_int(target.get("strategy_bucket"))
    exact: list[Mapping[str, Any]] = []
    family: list[Mapping[str, Any]] = []
    for row in history:
        if str(row.get("paper_outcome") or "") not in CLOSED_OUTCOMES:
            continue
        strategy = str(row.get("strategy") or "").strip()
        side = str(row.get("side") or "").strip()
        bucket = bucket_int(row.get("strategy_bucket"))
        if strategy != target_strategy or side != target_side:
            continue
        bucket_close = target_bucket is not None and bucket is not None and abs(bucket - target_bucket) <= 1
        if not bucket_close:
            continue
        family.append(row)
        if str(row.get("icao") or "").strip().upper() == target_icao:
            exact.append(row)
    return exact, family


def prior_verdict(stats: Mapping[str, Any], *, min_rows: int) -> str:
    closed = int(stats.get("closed_rows") or 0)
    win_rate = safe_float(stats.get("win_rate"), 0.0) or 0.0
    pnl = safe_float(stats.get("pnl_usd"), 0.0) or 0.0
    if closed <= 0:
        return "no_similar_closed_prior"
    if closed < min_rows:
        return "thin_prior_watch_only"
    if pnl > 0 and win_rate >= 0.55:
        return "historical_prior_supports_review"
    return "historical_prior_warns_or_neutral"


def build_replay_rows(
    diagnostic_rows: list[Mapping[str, Any]],
    paper_rows: list[Mapping[str, Any]],
    historical_prior_by_icao: Mapping[str, Mapping[str, Any]],
    historical_coverage_by_icao: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    current = [row for row in diagnostic_rows if row.get("lane") in {STRICT_LANE, SOFT_LANE}]
    out: list[dict[str, Any]] = []
    for row in current:
        icao = str(row.get("icao") or "").strip().upper()
        prior = historical_prior_by_icao.get(icao, {})
        coverage = historical_coverage_by_icao.get(icao, {})
        exact, family = similar_rows(row, paper_rows)
        exact_stats = closed_stats(exact)
        family_stats = closed_stats(family)
        verdict = prior_verdict(exact_stats, min_rows=3)
        if verdict in {"no_similar_closed_prior", "thin_prior_watch_only"}:
            verdict = prior_verdict(family_stats, min_rows=8)
        station_prior_verdict = str(prior.get("prior_verdict") or "missing_station_prior")
        station_coverage_status = str(coverage.get("coverage_status") or prior.get("source_scope") or "unknown")
        station_prior_context = (
            "station_prior_available"
            if station_prior_verdict != "missing_station_prior" and station_coverage_status != "unknown"
            else "station_prior_missing_or_unknown"
        )
        out.append(
            {
                "workstream": "historical_replay_prior",
                "icao": row.get("icao"),
                "lane": row.get("lane"),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": row.get("strategy_bucket"),
                "pending_reason": row.get("pending_reason"),
                "exact_icao_strategy_bucket": exact_stats,
                "family_strategy_bucket": family_stats,
                "prior_verdict": verdict,
                "station_prior_context": station_prior_context,
                "station_prior_verdict": station_prior_verdict,
                "station_source_scope": prior.get("source_scope"),
                "station_sample_n": prior.get("sample_n"),
                "station_primary_bucket_rate": prior.get("primary_bucket_rate"),
                "station_neighbor_bucket_rate": prior.get("neighbor_bucket_rate"),
                "station_directional_bias": prior.get("directional_bias"),
                "station_coverage_status": station_coverage_status,
                "decision": "use_as_context_only",
                "next_action": "wait for current closeout; use prior only to prepare post-closeout review",
                "read_only": True,
            }
        )
    return out


def soft_rule(row: Mapping[str, Any], money_strategies: set[str], replay_by_key: Mapping[tuple[str, str, str, str], Mapping[str, Any]]) -> dict[str, Any]:
    strategy = str(row.get("strategy") or "").strip()
    reason = str(row.get("pending_reason") or "")
    hard = hard_reason(row)
    key = (
        str(row.get("icao") or ""),
        str(row.get("strategy") or ""),
        str(row.get("side") or ""),
        str(row.get("strategy_bucket") or ""),
    )
    replay = replay_by_key.get(key, {})
    prior = str(replay.get("prior_verdict") or "no_similar_closed_prior")
    outcome = str(row.get("paper_outcome") or "")
    pnl = safe_float(row.get("paper_pnl_usd"), 0.0)

    if hard:
        decision = "keep_soft_or_blocked_shadow"
        next_action = f"do not promote until hard reason is gone: {hard}"
    elif strategy not in money_strategies:
        decision = "keep_soft_research_only"
        next_action = "strategy is not in strict money-lane policy"
    elif reason != "closed_scored":
        decision = "wait_for_closeout_before_promotion_review"
        next_action = "keep policy steady; evaluate only after settled truth"
    elif outcome == "paper_win" and (pnl or 0.0) > 0 and prior == "historical_prior_supports_review":
        decision = "strict_review_candidate_after_closeout"
        next_action = "review this soft class for strict-review, not direct strict promotion"
    elif outcome == "paper_win" and (pnl or 0.0) > 0:
        decision = "soft_positive_needs_more_prior"
        next_action = "collect more similar closes before strict-review"
    else:
        decision = "do_not_promote_after_closeout"
        next_action = "settled truth or historical prior is not strong enough"

    return {
        "workstream": "soft_to_strict_review_rule",
        "icao": row.get("icao"),
        "lane": row.get("lane"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "strategy_bucket": row.get("strategy_bucket"),
        "pending_reason": reason,
        "paper_outcome": row.get("paper_outcome"),
        "historical_prior": prior,
        "decision": decision,
        "next_action": next_action,
        "promotion_target": "strict_review_only",
        "read_only": True,
    }


def replay_key(row: Mapping[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row.get("icao") or ""),
        str(row.get("strategy") or ""),
        str(row.get("side") or ""),
        str(row.get("strategy_bucket") or ""),
    )


def p2_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        out.append(
            {
                "workstream": "p2_money_repair",
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "lead_gap": row.get("lead_gap"),
                "gaps": row.get("gaps"),
                "decision": "repair_before_promotion",
                "next_action": row.get("next_action"),
                "closure_criterion": row.get("closure_criterion"),
                "what_it_means_for_head": row.get("what_it_means_for_head"),
                "read_only": True,
            }
        )
    return out


def tg_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        if str(row.get("row_state") or "") == "telegram_ready":
            decision = "tg_ready_by_current_gate"
            next_action = "do not override; let strict Telegram watcher handle freshness"
        else:
            decision = "keep_review_or_blocked"
            next_action = row.get("primary_next_action")
        out.append(
            {
                "workstream": "telegram_review_blocker",
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "row_state": row.get("row_state"),
                "strategy": row.get("strategy"),
                "strategy_core_gate": row.get("strategy_core_gate"),
                "decision": decision,
                "next_action": next_action,
                "unblock_criterion": row.get("telegram_unblock_criterion"),
                "read_only": True,
            }
        )
    return out


def freshness_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    s = summary(payload)
    status = str(s.get("status") or "unknown")
    severity = str(s.get("severity") or "unknown")
    if status == "fresh" and severity == "OK":
        decision = "freshness_ok"
        next_action = "keep watchdog active"
    else:
        decision = "repair_freshness_before_closeout_judgment"
        next_action = str(s.get("next_action") or "rerun freshness/queue before trusting closeout boards")
    return [
        {
            "workstream": "evidence_freshness",
            "component": "weather_core_watch_evidence_queue",
            "status": status,
            "severity": severity,
            "queue_age_sec": s.get("queue_age_sec"),
            "decision": decision,
            "next_action": next_action,
            "read_only": True,
        }
    ]


def build_payload(
    *,
    closeout_diagnostic_json: Path = CLOSEOUT_DIAGNOSTIC_JSON,
    paper_json: Path = PAPER_JSON,
    p2_json: Path = P2_JSON,
    tg_blocker_json: Path = TG_BLOCKER_JSON,
    freshness_json: Path = FRESHNESS_JSON,
    soft_control_json: Path = SOFT_CONTROL_JSON,
    money_lane_json: Path = MONEY_LANE_JSON,
    historical_prior_json: Path = HISTORICAL_PRIOR_JSON,
    historical_coverage_json: Path = HISTORICAL_COVERAGE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    diagnostic_payload = read_json(closeout_diagnostic_json)
    diagnostic_rows = rows(diagnostic_payload)
    paper_rows = rows(read_json(paper_json))
    historical_prior_by_icao = by_icao(read_json(historical_prior_json))
    historical_coverage_by_icao = by_icao(read_json(historical_coverage_json))
    replay = build_replay_rows(diagnostic_rows, paper_rows, historical_prior_by_icao, historical_coverage_by_icao)
    replay_by_key = {replay_key(row): row for row in replay}
    money_strategies = money_lane_strategies(read_json(money_lane_json))

    soft_rules = [
        soft_rule(row, money_strategies, replay_by_key)
        for row in diagnostic_rows
        if row.get("lane") == SOFT_LANE
    ]
    p2 = p2_rows(read_json(p2_json))
    tg = tg_rows(read_json(tg_blocker_json))
    freshness = freshness_rows(read_json(freshness_json))

    all_rows = freshness + p2 + tg + soft_rules + replay
    by_workstream = Counter(str(row.get("workstream")) for row in all_rows)
    by_decision = Counter(str(row.get("decision")) for row in all_rows)
    soft_by_decision = Counter(str(row.get("decision")) for row in soft_rules)
    replay_by_prior = Counter(str(row.get("prior_verdict")) for row in replay)
    replay_by_station_prior = Counter(str(row.get("station_prior_verdict")) for row in replay)
    replay_by_station_context = Counter(str(row.get("station_prior_context")) for row in replay)
    p2_by_gap = Counter(str(row.get("lead_gap")) for row in p2 if row.get("lead_gap"))
    tg_by_state = Counter(str(row.get("row_state")) for row in tg if row.get("row_state"))
    diag_summary = summary(diagnostic_payload)
    soft_summary = summary(read_json(soft_control_json))
    freshness_summary = summary(read_json(freshness_json))

    immediate_actions: list[str] = []
    if str(freshness_summary.get("severity") or "") != "OK":
        immediate_actions.append(str(freshness_summary.get("next_action") or "repair evidence freshness"))
    if p2:
        immediate_actions.append(str(p2[0].get("next_action") or "repair top P2 blocker"))
    if tg:
        immediate_actions.append("keep Telegram strict; repair review blockers upstream")
    if soft_rules:
        immediate_actions.append("wait for soft closeout before any strict-review promotion")
    if replay and replay_by_prior.get("no_similar_closed_prior", 0):
        immediate_actions.append("backfill or replay similar historical cases for no-prior rows")

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_parallel_hardening_board",
        "read_only": True,
        "money_allowed_by_this_report": False,
        "telegram_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(all_rows),
            "by_workstream": dict(by_workstream),
            "by_decision": dict(by_decision),
            "strict_supported_rows": diag_summary.get("strict_supported_rows"),
            "soft_supported_rows": diag_summary.get("soft_supported_rows"),
            "strict_closed_rows": diag_summary.get("strict_closed_rows"),
            "soft_closed_rows": diag_summary.get("soft_closed_rows"),
            "soft_control_verdict": soft_summary.get("soft_support_verdict"),
            "soft_rules_by_decision": dict(soft_by_decision),
            "p2_rows": len(p2),
            "p2_by_gap": dict(p2_by_gap),
            "telegram_rows": len(tg),
            "telegram_by_state": dict(tg_by_state),
            "replay_rows": len(replay),
            "replay_by_prior": dict(replay_by_prior),
            "replay_by_station_prior": dict(replay_by_station_prior),
            "replay_by_station_context": dict(replay_by_station_context),
            "freshness_status": freshness_summary.get("status"),
            "freshness_severity": freshness_summary.get("severity"),
            "queue_age_sec": freshness_summary.get("queue_age_sec"),
            "immediate_next_actions": immediate_actions,
        },
        "rows": all_rows,
        "source_paths": {
            "closeout_diagnostic_json": str(closeout_diagnostic_json),
            "paper_json": str(paper_json),
            "p2_json": str(p2_json),
            "tg_blocker_json": str(tg_blocker_json),
            "freshness_json": str(freshness_json),
            "soft_control_json": str(soft_control_json),
            "money_lane_json": str(money_lane_json),
            "historical_prior_json": str(historical_prior_json),
            "historical_coverage_json": str(historical_coverage_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Weather Brain Parallel Hardening Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only hardening**. No Telegram sends, no live flags, no risk-limit changes, no orders.",
        "",
        f"- Strict supported: **{s.get('strict_supported_rows')}**, closed **{s.get('strict_closed_rows')}**",
        f"- Soft supported: **{s.get('soft_supported_rows')}**, closed **{s.get('soft_closed_rows')}**",
        f"- Soft verdict: **{s.get('soft_control_verdict')}**",
        f"- Freshness: **{s.get('freshness_status')} / {s.get('freshness_severity')}**, queue_age_sec `{s.get('queue_age_sec')}`",
        f"- P2 rows: **{s.get('p2_rows')}** `{s.get('p2_by_gap')}`",
        f"- Telegram states: `{s.get('telegram_by_state')}`",
        f"- Replay priors: `{s.get('replay_by_prior')}`",
        f"- Station priors: `{s.get('replay_by_station_prior')}`",
        f"- Immediate actions: `{s.get('immediate_next_actions')}`",
        "",
        "| Workstream | ICAO/Component | Decision | Next action | Extra |",
        "|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        name = row.get("icao") or row.get("component") or ""
        extra = row.get("lead_gap") or row.get("row_state") or row.get("prior_verdict") or row.get("status") or ""
        lines.append(
            "| {workstream} | `{name}` | `{decision}` | {next_action} | `{extra}` |".format(
                workstream=row.get("workstream"),
                name=name,
                decision=row.get("decision"),
                next_action=row.get("next_action"),
                extra=extra,
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "workstream",
    "icao",
    "component",
    "lane",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "decision",
    "next_action",
    "pending_reason",
    "lead_gap",
    "row_state",
    "status",
    "severity",
    "queue_age_sec",
    "prior_verdict",
    "station_prior_context",
    "station_prior_verdict",
    "station_source_scope",
    "station_sample_n",
    "station_coverage_status",
    "promotion_target",
]


def write_csv(path: Path, rows_out: list[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows_out:
            writer.writerow(dict(row))


def run_weather_brain_parallel_hardening_board(
    *,
    closeout_diagnostic_json: Path = CLOSEOUT_DIAGNOSTIC_JSON,
    paper_json: Path = PAPER_JSON,
    p2_json: Path = P2_JSON,
    tg_blocker_json: Path = TG_BLOCKER_JSON,
    freshness_json: Path = FRESHNESS_JSON,
    soft_control_json: Path = SOFT_CONTROL_JSON,
    money_lane_json: Path = MONEY_LANE_JSON,
    historical_prior_json: Path = HISTORICAL_PRIOR_JSON,
    historical_coverage_json: Path = HISTORICAL_COVERAGE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        closeout_diagnostic_json=closeout_diagnostic_json,
        paper_json=paper_json,
        p2_json=p2_json,
        tg_blocker_json=tg_blocker_json,
        freshness_json=freshness_json,
        soft_control_json=soft_control_json,
        money_lane_json=money_lane_json,
        historical_prior_json=historical_prior_json,
        historical_coverage_json=historical_coverage_json,
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> None:
    payload = run_weather_brain_parallel_hardening_board()
    print(f"weather_brain_parallel_hardening_board {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")


if __name__ == "__main__":
    main()
