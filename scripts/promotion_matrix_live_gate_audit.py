#!/usr/bin/env python3
"""Promotion matrix plus live gate audit for Polymeteo strategies.

Read-only: this script does not place orders, does not edit live flags, and
does not touch the kill switch. It turns the current evidence pile into two
operator views:

* which strategy classes are live/filter/shadow/reject candidates;
* what the current daily shortlist would do at the final live gate.
"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from trading.project_auto_paper_executor import DAILY_SHORTLIST_JSON, read_json, shortlist_rows, write_json  # noqa: E402
from trading.project_auto_trading_bot import (  # noqa: E402
    AUTO_BOT_LEDGER_JSONL,
    AutoBotConfig,
    cap_order,
    good_trade_detector,
    live_order_blockers,
    load_auto_bot_config,
)
from project_paths import BASE_DIR  # noqa: E402
from trading.project_trade_tickets import safe_float  # noqa: E402
from scripts.edge_radar_historical_strategy_lab import OUTPUT_JSON as EDGE_RADAR_LAB_JSON  # noqa: E402
from scripts.edge_radar_historical_strategy_lab import read_json as read_json_any  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
STRATEGY_SCOREBOARD_JSON = ANALYSIS_DIR / "polymeteo_2_0_strategy_scoreboard.json"
EDGE_RADAR_CLOSEOUT_JSON = ANALYSIS_DIR / "edge_radar_closeout_monitor.json"
OUTPUT_JSON = ANALYSIS_DIR / "promotion_matrix_live_gate_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "promotion_matrix_live_gate_audit.md"

GLOBAL_LIVE_BLOCK_PREFIXES = (
    "POLYMETEO_LIVE_TRADING_ENABLED",
    "POLYMETEO_LIVE_TRADING_CONFIRM",
    "kill_switch_exists:",
    "runtime_",
    "live_readiness:",
    "daily_order_limit:",
    "daily_budget:",
    "total_budget:",
    "consecutive_real_live_losses:",
)


GoodTradeFn = Callable[[Mapping[str, Any]], Mapping[str, Any]]
BlockersFn = Callable[[Mapping[str, Any], AutoBotConfig], Sequence[str]]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def rows_from(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, dict)]
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    return []


def load_runtime_env() -> Mapping[str, str]:
    """Load non-secret config values the same way the live loop does.

    The returned mapping is only used to construct AutoBotConfig. We never write
    the raw values to reports.
    """
    try:
        from scripts.polymeteo_autonomous_status import DEFAULT_ENV_FILE, parse_env_file
    except Exception:
        return dict(os.environ)
    env = dict(parse_env_file(DEFAULT_ENV_FILE))
    env.update(os.environ)
    return env


def strategy_status(card: Mapping[str, Any]) -> tuple[str, str, str, list[str]]:
    code = str(card.get("code") or "")
    readiness = str(card.get("readiness") or "")
    side = str(card.get("side") or "")
    closed = int(card.get("closed") or 0)
    win_rate = safe_float(card.get("win_rate"))
    avg_pnl = safe_float(card.get("avg_sanity_pnl_per_closed"))
    pending = int(card.get("pending") or 0)
    blockers: list[str] = []

    if code == "avoid_bad_yes":
        if readiness == "filter_live_ready" and closed >= 50 and (win_rate or 0.0) >= 0.65:
            return (
                "filter_live_ready",
                "filter_only_no_purchase",
                "Use as a veto against bad YES; never as an automatic NO buy by itself.",
                blockers,
            )
        blockers.append("avoid_filter_sample_or_rate_not_ready")
        return ("filter_collect_more", "filter_shadow", "Keep collecting avoided/missed labels.", blockers)

    if code == "NO_upper_neighbor_overpriced":
        if closed >= 25 and (win_rate or 0.0) >= 0.68 and (avg_pnl is None or avg_pnl > 0):
            return (
                "live_micro_candidate",
                "controlled_no_live_allowed",
                "Allowed only through good_trade_detector, price/edge/runtime/budget gates.",
                blockers,
            )
        if closed < 25:
            blockers.append(f"closed_sample_too_small:{closed}<25")
        if win_rate is None or win_rate < 0.68:
            blockers.append(f"win_rate_too_low:{win_rate}")
        if avg_pnl is not None and avg_pnl <= 0:
            blockers.append(f"avg_pnl_not_positive:{avg_pnl}")
        return ("shadow_priority", "no_live_yet", "Keep as shadow/paper until evidence floor is met.", blockers)

    if code in {"cheap_tail_NO", "boundary_rounding_trap", "post_peak_decay_NO"}:
        if closed >= 25 and (win_rate or 0.0) >= 0.65:
            return (
                "promotion_review_candidate",
                "manual_review_before_live",
                "Strong enough for operator review, not automatic live.",
                blockers,
            )
        if closed >= 5 and (win_rate or 0.0) >= 0.70:
            return (
                "shadow_priority",
                "shadow_priority_only",
                "Good pocket, but sample is still too small for live.",
                blockers,
            )
        if pending:
            blockers.append(f"pending_closeout:{pending}")
        if closed < 5:
            blockers.append(f"closed_sample_too_small:{closed}<5")
        elif win_rate is None or win_rate < 0.60:
            blockers.append(f"weak_or_noisy_win_rate:{win_rate}")
        return ("shadow_watchlist", "shadow_only", "Collect more bucket closeouts before promotion.", blockers)

    if code in {"YES_LR_breakout", "YES_touched_bucket"} or side == "YES":
        blockers.append("yes_strategy_not_live_approved")
        return ("shadow_only", "yes_live_forbidden", "YES remains shadow until breakout closeouts prove repeatability.", blockers)

    if code == "convert_neg_risk":
        blockers.append("requires_token_balances_and_dry_run_convert_math")
        return ("dry_run_only", "no_live", "Do not use convert live until portfolio math is verified.", blockers)

    blockers.append("unknown_or_unscored_strategy")
    return ("collect_more", "no_live", "Keep collecting evidence.", blockers)


def matrix_from_sources(
    *,
    edge_lab_payload: Mapping[str, Any],
    edge_closeout_payload: Mapping[str, Any],
) -> list[dict[str, Any]]:
    cards = [
        dict(row)
        for row in edge_lab_payload.get("strategy_cards", [])
        if isinstance(row, Mapping)
    ]
    matrix: list[dict[str, Any]] = []
    for card in cards:
        promotion_status, live_policy, next_action, blockers = strategy_status(card)
        top_cities = []
        for city in card.get("top_cities") or []:
            if not isinstance(city, Mapping):
                continue
            top_cities.append(
                {
                    "icao": city.get("icao"),
                    "city": city.get("city"),
                    "closed": city.get("closed"),
                    "wins": city.get("wins"),
                    "losses": city.get("losses"),
                    "win_rate": city.get("win_rate"),
                }
            )
        matrix.append(
            {
                "strategy": card.get("code"),
                "source": card.get("source"),
                "side": card.get("side"),
                "signals": card.get("signals"),
                "closed": card.get("closed"),
                "wins": card.get("wins"),
                "losses": card.get("losses"),
                "pending": card.get("pending"),
                "win_rate": card.get("win_rate"),
                "avg_sanity_pnl_per_closed": card.get("avg_sanity_pnl_per_closed"),
                "readiness": card.get("readiness"),
                "promotion_status": promotion_status,
                "live_policy": live_policy,
                "blockers": blockers,
                "next_action": next_action,
                "top_cities": top_cities[:8],
                "note": card.get("note"),
            }
        )

    closeout_groups = [
        row
        for row in edge_closeout_payload.get("groups", [])
        if isinstance(row, Mapping)
    ]
    if closeout_groups:
        matrix.append(
            {
                "strategy": "EDGE_RADAR_current_watchlist",
                "source": "edge_radar_closeout_monitor",
                "side": "WAIT/shadow_NO",
                "signals": edge_closeout_payload.get("summary", {}).get("observed_firehose_rows"),
                "closed": sum(int(row.get("closed") or 0) for row in closeout_groups),
                "wins": sum(int(row.get("wins") or 0) for row in closeout_groups),
                "losses": sum(int(row.get("losses") or 0) for row in closeout_groups),
                "pending": sum(int(row.get("pending") or 0) for row in closeout_groups),
                "win_rate": None,
                "avg_sanity_pnl_per_closed": None,
                "readiness": "pending_closeout",
                "promotion_status": "shadow_watchlist",
                "live_policy": "no_live_bucket_watch_only",
                "blockers": ["current_bucket_closeouts_pending"],
                "next_action": "Wait for settlement, then promote only groups that close above threshold.",
                "top_cities": edge_closeout_payload.get("city_groups", [])[:8],
                "note": "Current EDGE RADAR bucket watchlist; intentionally WAIT-only.",
            }
        )
    matrix.sort(
        key=lambda row: (
            {
                "live_micro_candidate": 0,
                "filter_live_ready": 1,
                "promotion_review_candidate": 2,
                "shadow_priority": 3,
                "shadow_watchlist": 4,
                "shadow_only": 5,
                "dry_run_only": 6,
                "collect_more": 7,
            }.get(str(row.get("promotion_status")), 9),
            -(safe_float(row.get("closed")) or 0.0),
            -(safe_float(row.get("win_rate")) or 0.0),
        )
    )
    return matrix


def is_global_blocker(blocker: str) -> bool:
    return any(blocker.startswith(prefix) for prefix in GLOBAL_LIVE_BLOCK_PREFIXES)


def compact_blockers(blockers: Sequence[Any], *, limit: int = 8) -> list[str]:
    return [str(item) for item in blockers if str(item or "").strip()][:limit]


def audit_shortlist_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    config: AutoBotConfig,
    ledger_rows: Sequence[Mapping[str, Any]] = (),
    shortlist_generated_at_utc: Any = None,
    good_trade_fn: GoodTradeFn = good_trade_detector,
    blockers_fn: Optional[BlockersFn] = None,
) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []

    def default_blockers(order: Mapping[str, Any], cfg: AutoBotConfig) -> Sequence[str]:
        return live_order_blockers(
            order,
            config=cfg,
            ledger_rows=ledger_rows,
            shortlist_generated_at_utc=shortlist_generated_at_utc,
            require_executor_ready=True,
        )

    gate_blockers = blockers_fn or default_blockers
    for source in rows:
        side = str(source.get("side") or "").strip().upper()
        base = {
            "icao": source.get("icao"),
            "city": source.get("city"),
            "local_date": source.get("local_date"),
            "bucket_c": source.get("bucket_c"),
            "side": side,
            "source": source.get("source"),
            "operator_action": source.get("operator_action") or source.get("desk_action"),
            "strategy_code": source.get("strategy_code"),
            "rule_match": source.get("rule_match"),
            "confidence": source.get("confidence"),
            "priority": source.get("priority"),
            "trust_level": source.get("trust_level"),
            "edge_pct": source.get("edge_pct"),
            "no_price": source.get("no_price"),
            "yes_probability": source.get("yes_probability"),
            "entry_command": source.get("entry_command"),
            "edge_radar_watchlist": source.get("edge_radar_watchlist"),
        }
        if side not in {"YES", "NO"}:
            output.append(
                {
                    **base,
                    "quality_gate_status": "not_applicable",
                    "live_gate_status": "not_order_side",
                    "blockers": [f"side_not_order:{side or 'missing'}"],
                    "quality_blockers": [],
                    "global_blockers": [],
                    "local_blockers": [f"side_not_order:{side or 'missing'}"],
                    "would_send_real_order": False,
                }
            )
            continue
        order = cap_order(source, replace(config, mode="live"))
        quality = dict(good_trade_fn(order))
        blockers = compact_blockers(gate_blockers(order, config), limit=20)
        output.append(
            {
                **base,
                "stake_usd": order.get("stake_usd"),
                "stake_tier": order.get("stake_tier"),
                "quality_gate_status": quality.get("status"),
                "quality_branch": quality.get("branch"),
                "quality_trade_class": quality.get("operator_trade_class"),
                "quality_blockers": compact_blockers(quality.get("blockers") or []),
                "quality_warnings": compact_blockers(quality.get("warnings") or []),
                "live_gate_status": "pass" if not blockers else "block",
                "blockers": blockers,
                "global_blockers": [item for item in blockers if is_global_blocker(item)],
                "local_blockers": [item for item in blockers if not is_global_blocker(item)],
                "would_send_real_order": not blockers,
            }
        )
    return output


def is_no_upper_neighbor_candidate(row: Mapping[str, Any]) -> bool:
    if str(row.get("side") or "").upper() != "NO":
        return False
    if row.get("quality_branch") == "no_tail_overpriced":
        return True
    if row.get("quality_trade_class") == "NO_upper_neighbor_overpriced":
        return True
    text = " ".join(
        str(row.get(key) or "").lower()
        for key in ("operator_action", "strategy_code", "rule_match", "source")
    )
    return "upper_neighbor" in text or "upper-neighbor" in text or "tail" in text


def live_candidate_status(row: Mapping[str, Any]) -> str:
    if not is_no_upper_neighbor_candidate(row):
        return "not_live_class"
    if row.get("quality_gate_status") != "pass":
        return "quality_blocked"
    if row.get("live_gate_status") != "pass":
        if row.get("global_blockers"):
            return "quality_pass_global_blocked"
        return "quality_pass_live_blocked"
    return "ready_to_send"


def build_live_candidate_queue(audit_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    queue: list[dict[str, Any]] = []
    for row in audit_rows:
        side = str(row.get("side") or "").upper()
        if side not in {"YES", "NO"}:
            continue
        status = live_candidate_status(row)
        if status == "not_live_class":
            continue
        blockers = list(row.get("blockers") or [])
        quality_blockers = list(row.get("quality_blockers") or [])
        queue.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "bucket_c": row.get("bucket_c"),
                "side": side,
                "status": status,
                "would_send_real_order": row.get("would_send_real_order"),
                "quality_gate_status": row.get("quality_gate_status"),
                "live_gate_status": row.get("live_gate_status"),
                "quality_trade_class": row.get("quality_trade_class"),
                "quality_branch": row.get("quality_branch"),
                "stake_usd": row.get("stake_usd"),
                "stake_tier": row.get("stake_tier"),
                "price": row.get("no_price") if side == "NO" else row.get("yes_probability"),
                "edge_pct": row.get("edge_pct"),
                "confidence": row.get("confidence"),
                "priority": row.get("priority"),
                "trust_level": row.get("trust_level"),
                "operator_action": row.get("operator_action"),
                "quality_blockers": quality_blockers,
                "live_blockers": blockers,
                "global_blockers": list(row.get("global_blockers") or []),
                "local_blockers": list(row.get("local_blockers") or []),
                "primary_reason": (
                    quality_blockers[0]
                    if quality_blockers
                    else blockers[0]
                    if blockers
                    else "ready"
                ),
            }
        )
    queue.sort(
        key=lambda row: (
            {
                "ready_to_send": 0,
                "quality_pass_live_blocked": 1,
                "quality_pass_global_blocked": 2,
                "quality_blocked": 3,
            }.get(str(row.get("status")), 9),
            -(safe_float(row.get("edge_pct")) or 0.0 if (safe_float(row.get("edge_pct")) or 0.0) > 0 else abs(safe_float(row.get("edge_pct")) or 0.0)),
        )
    )
    return queue


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                rows.append(obj)
    return rows


def summarize_matrix(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {
        "strategies": len(rows),
        "by_promotion_status": dict(Counter(str(row.get("promotion_status") or "unknown") for row in rows)),
        "by_live_policy": dict(Counter(str(row.get("live_policy") or "unknown") for row in rows)),
        "live_micro_candidates": [
            row.get("strategy")
            for row in rows
            if row.get("promotion_status") == "live_micro_candidate"
        ],
        "filter_live_ready": [
            row.get("strategy")
            for row in rows
            if row.get("promotion_status") == "filter_live_ready"
        ],
    }


def summarize_audit(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    blocker_counts: Counter[str] = Counter()
    quality_blocker_counts: Counter[str] = Counter()
    for row in rows:
        blocker_counts.update(row.get("blockers") or [])
        quality_blocker_counts.update(row.get("quality_blockers") or [])
    return {
        "rows": len(rows),
        "by_side": dict(Counter(str(row.get("side") or "unknown") for row in rows)),
        "by_live_gate_status": dict(Counter(str(row.get("live_gate_status") or "unknown") for row in rows)),
        "by_quality_gate_status": dict(Counter(str(row.get("quality_gate_status") or "unknown") for row in rows)),
        "would_send_real_order": sum(1 for row in rows if row.get("would_send_real_order")),
        "quality_pass": sum(1 for row in rows if row.get("quality_gate_status") == "pass"),
        "top_blockers": dict(blocker_counts.most_common(12)),
        "top_quality_blockers": dict(quality_blocker_counts.most_common(12)),
    }


def summarize_candidate_queue(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {
        "rows": len(rows),
        "by_status": dict(Counter(str(row.get("status") or "unknown") for row in rows)),
        "ready_to_send": sum(1 for row in rows if row.get("status") == "ready_to_send"),
        "quality_pass": sum(1 for row in rows if row.get("quality_gate_status") == "pass"),
        "top_reasons": dict(Counter(str(row.get("primary_reason") or "unknown") for row in rows).most_common(12)),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    matrix_summary = payload.get("matrix_summary") or {}
    audit_summary = payload.get("live_gate_audit_summary") or {}
    queue_summary = payload.get("live_candidate_queue_summary") or {}
    lines = [
        "# Promotion Matrix + Live Gate Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        f"Mode: `{payload.get('mode')}`",
        "",
        "Read-only: no orders, no live flag edits, no kill-switch edits.",
        "",
        "## Executive Summary",
        "",
        f"- Strategies scored: **{matrix_summary.get('strategies')}**",
        f"- Promotion status: `{matrix_summary.get('by_promotion_status')}`",
        f"- Current shortlist rows audited: **{audit_summary.get('rows')}**",
        f"- NO upper candidate queue: **{queue_summary.get('rows')}**",
        f"- NO upper ready to send: **{queue_summary.get('ready_to_send')}**",
        f"- Quality gate pass now: **{audit_summary.get('quality_pass')}**",
        f"- Would send real order with current gates: **{audit_summary.get('would_send_real_order')}**",
        f"- Live gate statuses: `{audit_summary.get('by_live_gate_status')}`",
        "",
        "## Promotion Matrix",
        "",
        "| Strategy | Status | Live policy | Side | Signals | Closed | W/L | Win rate | Next action |",
        "|---|---|---|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("promotion_matrix") or []:
        wr = row.get("win_rate")
        wr_text = "n/a" if wr is None else f"{float(wr) * 100:.1f}%"
        lines.append(
            "| {strategy} | `{status}` | `{policy}` | {side} | {signals} | {closed} | {wins}/{losses} | {wr} | {next_action} |".format(
                strategy=str(row.get("strategy") or "").replace("|", "/"),
                status=row.get("promotion_status"),
                policy=row.get("live_policy"),
                side=str(row.get("side") or "").replace("|", "/"),
                signals=row.get("signals"),
                closed=row.get("closed"),
                wins=row.get("wins"),
                losses=row.get("losses"),
                wr=wr_text,
                next_action=str(row.get("next_action") or "").replace("|", "/"),
            )
        )
    lines.extend(
        [
            "",
            "## Live Candidate Queue",
            "",
            "Only buy-side `NO_upper_neighbor_overpriced` candidates appear here. WAIT/EDGE RADAR bucket-watch rows are excluded.",
            "",
            "| ICAO | Bucket | Status | Quality | Live gate | Price | Edge | Stake | Reason |",
            "|---|---:|---|---|---|---:|---:|---:|---|",
        ]
    )
    queue_rows = payload.get("live_candidate_queue") or []
    if not queue_rows:
        lines.append("| n/a |  | `empty` |  |  |  |  |  | no NO_upper_neighbor_overpriced candidate in current shortlist |")
    for row in queue_rows[:20]:
        lines.append(
            "| {icao} | {bucket} | `{status}` | `{quality}` | `{live}` | {price} | {edge} | {stake} | {reason} |".format(
                icao=row.get("icao"),
                bucket=row.get("bucket_c") if row.get("bucket_c") is not None else "",
                status=row.get("status"),
                quality=row.get("quality_gate_status"),
                live=row.get("live_gate_status"),
                price=row.get("price") if row.get("price") is not None else "",
                edge=row.get("edge_pct") if row.get("edge_pct") is not None else "",
                stake=row.get("stake_usd") if row.get("stake_usd") is not None else "",
                reason=str(row.get("primary_reason") or "").replace("|", "/"),
            )
        )
    lines.extend(
        [
            "",
            "## Live Gate Audit",
            "",
            "| ICAO | Side | Bucket | Quality | Live gate | Action | Main blockers |",
            "|---|---|---:|---|---|---|---|",
        ]
    )
    for row in (payload.get("live_gate_audit") or [])[:40]:
        blockers = ", ".join((row.get("blockers") or [])[:4])
        lines.append(
            "| {icao} | {side} | {bucket} | `{quality}` | `{live}` | {action} | {blockers} |".format(
                icao=row.get("icao"),
                side=row.get("side"),
                bucket=row.get("bucket_c") if row.get("bucket_c") is not None else "",
                quality=row.get("quality_gate_status"),
                live=row.get("live_gate_status"),
                action=str(row.get("operator_action") or "").replace("|", "/"),
                blockers=blockers.replace("|", "/"),
            )
        )
    lines.extend(
        [
            "",
            "## Blockers",
            "",
            f"- Live blockers: `{audit_summary.get('top_blockers')}`",
            f"- Quality blockers: `{audit_summary.get('top_quality_blockers')}`",
            "",
            "## Operator Read",
            "",
            "- `NO_upper_neighbor_overpriced` is the only buy-side class currently promoted near live.",
            "- `avoid_bad_yes` is useful, but only as a veto/filter; it must not authorize a NO purchase alone.",
            "- EDGE RADAR pockets are now measurable, but current bucket rows are waiting for closeout.",
            "- YES LR remains shadow until it has enough closed breakout wins.",
            "",
        ]
    )
    return "\n".join(lines)


def build_payload(
    *,
    edge_lab_json: Path = EDGE_RADAR_LAB_JSON,
    edge_closeout_json: Path = EDGE_RADAR_CLOSEOUT_JSON,
    daily_shortlist_json: Path = DAILY_SHORTLIST_JSON,
    auto_bot_ledger_jsonl: Path = AUTO_BOT_LEDGER_JSONL,
    config: Optional[AutoBotConfig] = None,
) -> dict[str, Any]:
    edge_lab = read_json_any(edge_lab_json, {})
    edge_closeout = read_json_any(edge_closeout_json, {})
    shortlist_payload = read_json(daily_shortlist_json, {})
    rows = shortlist_rows(shortlist_payload if isinstance(shortlist_payload, Mapping) else {})
    cfg = config or load_auto_bot_config(load_runtime_env())
    audit_config = replace(cfg, mode="live")
    matrix = matrix_from_sources(
        edge_lab_payload=edge_lab if isinstance(edge_lab, Mapping) else {},
        edge_closeout_payload=edge_closeout if isinstance(edge_closeout, Mapping) else {},
    )
    audit = audit_shortlist_rows(
        rows,
        config=audit_config,
        ledger_rows=read_jsonl(auto_bot_ledger_jsonl),
        shortlist_generated_at_utc=(
            shortlist_payload.get("generated_at_utc")
            if isinstance(shortlist_payload, Mapping)
            else None
        ),
    )
    candidate_queue = build_live_candidate_queue(audit)
    return {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "mode": "analysis_only_no_live_changes",
        "source_paths": {
            "strategy_scoreboard": str(STRATEGY_SCOREBOARD_JSON),
            "edge_radar_historical_strategy_lab": str(edge_lab_json),
            "edge_radar_closeout_monitor": str(edge_closeout_json),
            "daily_shortlist": str(daily_shortlist_json),
            "auto_bot_ledger": str(auto_bot_ledger_jsonl),
        },
        "config_snapshot": {
            "mode": audit_config.mode,
            "enabled": audit_config.enabled,
            "allowed_sides": list(audit_config.allowed_sides),
            "live_max_orders_per_day": audit_config.live_max_orders_per_day,
            "live_daily_budget_usd": audit_config.live_daily_budget_usd,
            "live_base_stake_usd": audit_config.live_base_stake_usd,
            "live_max_stake_usd": audit_config.live_max_stake_usd,
            "live_min_order_size_shares": audit_config.live_min_order_size_shares,
            "live_require_high_priority": audit_config.live_require_high_priority,
            "live_allow_research_micro_probe": audit_config.live_allow_research_micro_probe,
        },
        "matrix_summary": summarize_matrix(matrix),
        "promotion_matrix": matrix,
        "live_gate_audit_summary": summarize_audit(audit),
        "live_candidate_queue_summary": summarize_candidate_queue(candidate_queue),
        "live_candidate_queue": candidate_queue,
        "live_gate_audit": audit,
    }


def run_promotion_matrix_live_gate_audit(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    **kwargs: Any,
) -> dict[str, Any]:
    payload = build_payload(**kwargs)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_promotion_matrix_live_gate_audit()
    print(
        "promotion_matrix_live_gate_audit "
        f"strategies={payload['matrix_summary']['strategies']} "
        f"shortlist_rows={payload['live_gate_audit_summary']['rows']} "
        f"candidate_queue={payload['live_candidate_queue_summary']['rows']} "
        f"quality_pass={payload['live_gate_audit_summary']['quality_pass']} "
        f"would_send={payload['live_gate_audit_summary']['would_send_real_order']} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
