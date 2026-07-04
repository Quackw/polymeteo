#!/usr/bin/env python3
"""Diagnostic closeout board for strict and soft weather-brain paper rows.

This board is read-only. It explains why supported paper rows are still
pending truth, separating strict money-lane support from soft exploratory
support. It does not place orders, change live flags, or change risk limits.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
TRUTH_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
CLOSEOUT_JSON = ANALYSIS_DIR / "thermal_core_paper_order_closeout.json"
SETTLEMENT_JSON = ANALYSIS_DIR / "polymarket_settlement_source_audit.json"
MONEY_LANE_JSON = ANALYSIS_DIR / "strategy_money_lane_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_supported_closeout_diagnostic_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_supported_closeout_diagnostic_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_supported_closeout_diagnostic_board.csv"

STRICT_PERMISSION = "paper_sim_weather_supported"
SOFT_PERMISSION = "paper_sim_weather_supported_soft"
SUPPORTED_PERMISSIONS = {STRICT_PERMISSION, SOFT_PERMISSION}
CLOSED_OUTCOMES = {"paper_win", "paper_loss"}
CLOSED_CLOSEOUT_STATUSES = {"win", "loss"}
FALLBACK_MONEY_LANE_STRATEGIES = {"pre_peak_stall_upper_NO", "confirmed_bucket_lag"}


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


def parse_date(value: Any) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def row_key(row: Mapping[str, Any]) -> tuple[str, str]:
    return (str(row.get("icao") or row.get("source_icao") or "").strip().upper(), str(row.get("local_date") or "").strip())


def latest_by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao, local_date = row_key(row)
        if not icao or not local_date:
            continue
        key = (icao, local_date)
        ts = str(row.get("detected_at_utc") or row.get("snapshot_hour_utc") or row.get("timestamp_utc") or "")
        old_ts = str((out.get(key) or {}).get("detected_at_utc") or (out.get(key) or {}).get("snapshot_hour_utc") or (out.get(key) or {}).get("timestamp_utc") or "")
        if key not in out or ts >= old_ts:
            out[key] = row
    return out


def closeout_indexes(payload: Mapping[str, Any]) -> tuple[dict[tuple[str, str], Mapping[str, Any]], dict[str, list[Mapping[str, Any]]]]:
    by_date: dict[tuple[str, str], Mapping[str, Any]] = {}
    by_icao: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows(payload):
        icao, local_date = row_key(row)
        if not icao:
            continue
        by_icao.setdefault(icao, []).append(row)
        if not local_date:
            continue
        key = (icao, local_date)
        ts = str(row.get("timestamp_utc") or "")
        old_ts = str((by_date.get(key) or {}).get("timestamp_utc") or "")
        if key not in by_date or ts >= old_ts:
            by_date[key] = row
    return by_date, by_icao


def settlement_lookup(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    return latest_by_icao_date(payload)


def money_lane_strategies(payload: Mapping[str, Any]) -> set[str]:
    configured = {
        str(item).strip()
        for item in (summary(payload).get("money_candidate_strategies") or [])
        if str(item).strip()
    }
    return configured or set(FALLBACK_MONEY_LANE_STRATEGIES)


def lane_for(row: Mapping[str, Any]) -> str:
    permission = str(row.get("paper_permission") or "")
    base = str(row.get("base_paper_permission") or "")
    if permission == STRICT_PERMISSION:
        return "strict_supported"
    if permission == SOFT_PERMISSION:
        return "soft_supported"
    if base == STRICT_PERMISSION:
        return "strict_policy_blocked"
    if base == SOFT_PERMISSION:
        return "soft_policy_blocked"
    return "not_supported"


def should_include(row: Mapping[str, Any]) -> bool:
    return lane_for(row) != "not_supported"


def closeout_bucket(row: Mapping[str, Any]) -> int | None:
    return bucket_int(row.get("actual_market_bucket") or row.get("actual_bucket") or row.get("truth_bucket"))


def closed_performance(rows_in: list[Mapping[str, Any]]) -> dict[str, Any]:
    closed = [row for row in rows_in if row.get("pending_reason") == "closed_scored"]
    wins = sum(1 for row in closed if row.get("paper_win") is True)
    losses = sum(1 for row in closed if row.get("paper_win") is False)
    pnl = sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed)
    return {
        "closed_rows": len(closed),
        "wins": wins,
        "losses": losses,
        "win_rate": round(wins / len(closed), 4) if closed else None,
        "pnl_usd": round(pnl, 4),
    }


def closed_performance_by(rows_in: list[Mapping[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows_in:
        if row.get("pending_reason") != "closed_scored":
            continue
        group = str(row.get(key) or "unknown")
        grouped.setdefault(group, []).append(row)
    return {group: closed_performance(group_rows) for group, group_rows in sorted(grouped.items())}


def supported_scope(row: Mapping[str, Any], strategies: set[str]) -> tuple[str, str]:
    strategy = str(row.get("strategy") or "").strip()
    if strategy in strategies:
        return "money_lane", "money_lane_strategy"
    return "research_only", "strategy_not_in_money_lane"


def classify_reason(
    paper: Mapping[str, Any],
    *,
    truth: Mapping[str, Any],
    closeout: Mapping[str, Any],
    closeout_by_icao: Mapping[str, list[Mapping[str, Any]]],
    today: date,
) -> tuple[str, str]:
    permission = str(paper.get("paper_permission") or "")
    base = str(paper.get("base_paper_permission") or "")
    outcome = str(paper.get("paper_outcome") or "")
    icao = str(paper.get("icao") or "").strip().upper()
    local_date = str(paper.get("local_date") or "").strip()
    truth_bucket = bucket_int(truth.get("truth_bucket"))
    closeout_truth_bucket = closeout_bucket(closeout)
    closeout_status = str(closeout.get("status") or "")
    closeout_basis = str(closeout.get("resolution_basis") or "")
    policy_reason = str(paper.get("operational_policy_reason") or "")
    price_trust_status = str(paper.get("price_trust_status") or "")
    price_untrusted_reason = str(paper.get("price_untrusted_reason") or "")

    if permission not in SUPPORTED_PERMISSIONS and base in SUPPORTED_PERMISSIONS:
        if policy_reason:
            return "blocked_by_policy", policy_reason
        return "blocked_by_policy", f"paper_permission={permission or 'unknown'}"
    if not local_date:
        return "missing_local_date", "paper row has no local_date, so truth cannot be joined"
    if bucket_int(paper.get("strategy_bucket")) is None:
        return "missing_strategy_bucket", "paper row has no strategy bucket"
    if outcome in CLOSED_OUTCOMES:
        return "closed_scored", f"outcome={outcome}"
    if outcome == "paper_untrusted_price" or price_trust_status == "untrusted":
        return "untrusted_price_not_scored", price_untrusted_reason or "untrusted paper entry price"
    if truth_bucket is not None and str(truth.get("audit_verdict") or "") != "pending_truth":
        return "ready_to_score", "truth audit has a usable truth bucket but paper row is still pending"
    if closeout_truth_bucket is not None and closeout_status in CLOSED_CLOSEOUT_STATUSES:
        return "ready_to_score", "thermal closeout has a closed bucket but paper row is still pending"
    if closeout:
        if closeout_status == "pending_closeout" and closeout_basis == "open_or_current_day":
            return "open_day", "thermal closeout says open_or_current_day"
        if closeout_status == "pending_closeout":
            return "missing_truth_bucket", f"closeout pending: {closeout_basis or 'unknown_basis'}"
        return "missing_truth_bucket", f"closeout status={closeout_status or 'unknown'} bucket missing"
    if parse_date(local_date) is not None and parse_date(local_date) >= today:
        return "open_day", "local_date is today or future for this board run"
    if closeout_by_icao.get(icao):
        dates = sorted({str(row.get("local_date") or "") for row in closeout_by_icao.get(icao, []) if row.get("local_date")})
        return "date_mismatch", f"no closeout for {local_date}; closeout has dates={dates[-5:]}"
    return "missing_closeout", "no thermal closeout row for this ICAO/local_date"


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    truth_json: Path = TRUTH_JSON,
    closeout_json: Path = CLOSEOUT_JSON,
    settlement_json: Path = SETTLEMENT_JSON,
    money_lane_json: Path = MONEY_LANE_JSON,
    generated_at_utc: str | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    run_today = today or datetime.now(timezone.utc).date()
    paper_payload = read_json(paper_json)
    truth_by_date = latest_by_icao_date(read_json(truth_json))
    closeout_by_date, closeout_by_icao = closeout_indexes(read_json(closeout_json))
    settlement_by_date = settlement_lookup(read_json(settlement_json))
    money_strategies = money_lane_strategies(read_json(money_lane_json))

    out_rows: list[dict[str, Any]] = []
    for paper in rows(paper_payload):
        if not should_include(paper):
            continue
        scope, scope_reason = supported_scope(paper, money_strategies)
        icao = str(paper.get("icao") or "").strip().upper()
        local_date = str(paper.get("local_date") or "").strip()
        key = (icao, local_date)
        truth = truth_by_date.get(key, {})
        closeout = closeout_by_date.get(key, {})
        settlement = settlement_by_date.get(key, {})
        reason, detail = classify_reason(
            paper,
            truth=truth,
            closeout=closeout,
            closeout_by_icao=closeout_by_icao,
            today=run_today,
        )
        out_rows.append(
            {
                "lane": lane_for(paper),
                "money_lane_scope": scope,
                "money_lane_scope_reason": scope_reason,
                "pending_reason": reason,
                "pending_detail": detail,
                "icao": icao,
                "city": paper.get("city"),
                "local_date": local_date or None,
                "strategy": paper.get("strategy"),
                "source_board": paper.get("source_board"),
                "side": paper.get("side"),
                "strategy_bucket": paper.get("strategy_bucket"),
                "paper_permission": paper.get("paper_permission"),
                "base_paper_permission": paper.get("base_paper_permission"),
                "operational_policy_reason": paper.get("operational_policy_reason"),
                "paper_outcome": paper.get("paper_outcome"),
                "paper_win": paper.get("paper_win"),
                "paper_pnl_usd": paper.get("paper_pnl_usd"),
                "truth_audit_verdict": truth.get("audit_verdict") or paper.get("truth_audit_verdict"),
                "truth_bucket": truth.get("truth_bucket") if truth else paper.get("truth_bucket"),
                "truth_source": truth.get("truth_source"),
                "closeout_status": closeout.get("status"),
                "closeout_outcome": closeout.get("outcome"),
                "closeout_bucket": closeout_bucket(closeout),
                "closeout_basis": closeout.get("resolution_basis"),
                "settlement_match_status": settlement.get("source_match_status"),
                "settlement_event_closed": settlement.get("event_closed"),
                "weather_brain_gate": paper.get("weather_brain_gate"),
                "preflip_signal_status": paper.get("preflip_signal_status"),
                "read_only": True,
                "paper_only": True,
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        )

    lane_order = {
        "strict_supported": 0,
        "soft_supported": 1,
        "strict_policy_blocked": 2,
        "soft_policy_blocked": 3,
    }
    reason_order = {
        "ready_to_score": 0,
        "untrusted_price_not_scored": 1,
        "missing_local_date": 2,
        "date_mismatch": 3,
        "missing_closeout": 4,
        "missing_truth_bucket": 5,
        "open_day": 6,
        "blocked_by_policy": 7,
        "closed_scored": 8,
    }
    out_rows.sort(
        key=lambda row: (
            lane_order.get(str(row.get("lane")), 9),
            reason_order.get(str(row.get("pending_reason")), 9),
            str(row.get("icao")),
            str(row.get("strategy")),
            str(row.get("strategy_bucket")),
        )
    )
    by_lane = Counter(str(row.get("lane")) for row in out_rows)
    by_reason = Counter(str(row.get("pending_reason")) for row in out_rows)
    by_lane_reason = Counter(f"{row.get('lane')}:{row.get('pending_reason')}" for row in out_rows)
    strict = [row for row in out_rows if row.get("lane") == "strict_supported"]
    soft = [row for row in out_rows if row.get("lane") == "soft_supported"]
    money_lane_supported = [row for row in strict + soft if row.get("money_lane_scope") == "money_lane"]
    research_supported = [row for row in strict + soft if row.get("money_lane_scope") != "money_lane"]
    strict_closed_rows = sum(1 for row in strict if row.get("pending_reason") == "closed_scored")
    soft_closed_rows = sum(1 for row in soft if row.get("pending_reason") == "closed_scored")
    strict_pending_rows = sum(1 for row in strict if row.get("pending_reason") != "closed_scored")
    soft_pending_rows = sum(1 for row in soft if row.get("pending_reason") != "closed_scored")
    strict_performance = closed_performance(strict)
    soft_performance = closed_performance(soft)
    all_supported = strict + soft
    all_supported_performance = closed_performance(all_supported)
    money_lane_performance = closed_performance(money_lane_supported)
    research_performance = closed_performance(research_supported)
    ready = [row for row in out_rows if row.get("pending_reason") == "ready_to_score"]
    untrusted_price = [row for row in out_rows if row.get("pending_reason") == "untrusted_price_not_scored"]
    missing_join = [
        row
        for row in out_rows
        if row.get("pending_reason") in {"missing_local_date", "date_mismatch", "missing_closeout", "missing_truth_bucket"}
    ]
    summary = {
        "rows": len(out_rows),
        "strict_supported_rows": len(strict),
        "soft_supported_rows": len(soft),
        "strict_closed_rows": strict_closed_rows,
        "soft_closed_rows": soft_closed_rows,
        "supported_closed_rows": strict_closed_rows,
        "all_supported_closed_rows": strict_closed_rows + soft_closed_rows,
        "money_lane_supported_rows": len(money_lane_supported),
        "money_lane_supported_closed_rows": money_lane_performance["closed_rows"],
        "money_lane_supported_wins": money_lane_performance["wins"],
        "money_lane_supported_losses": money_lane_performance["losses"],
        "money_lane_supported_win_rate": money_lane_performance["win_rate"],
        "money_lane_supported_pnl_usd": money_lane_performance["pnl_usd"],
        "research_supported_rows": len(research_supported),
        "research_supported_closed_rows": research_performance["closed_rows"],
        "research_supported_wins": research_performance["wins"],
        "research_supported_losses": research_performance["losses"],
        "research_supported_win_rate": research_performance["win_rate"],
        "research_supported_pnl_usd": research_performance["pnl_usd"],
        "money_lane_strategies": sorted(money_strategies),
        "strict_wins": strict_performance["wins"],
        "strict_losses": strict_performance["losses"],
        "strict_win_rate": strict_performance["win_rate"],
        "strict_pnl_usd": strict_performance["pnl_usd"],
        "soft_wins": soft_performance["wins"],
        "soft_losses": soft_performance["losses"],
        "soft_win_rate": soft_performance["win_rate"],
        "soft_pnl_usd": soft_performance["pnl_usd"],
        "all_supported_wins": all_supported_performance["wins"],
        "all_supported_losses": all_supported_performance["losses"],
        "all_supported_win_rate": all_supported_performance["win_rate"],
        "all_supported_pnl_usd": all_supported_performance["pnl_usd"],
        "strict_pending_rows": strict_pending_rows,
        "soft_pending_rows": soft_pending_rows,
        "supported_pending_rows": strict_pending_rows,
        "all_supported_pending_rows": strict_pending_rows + soft_pending_rows,
        "ready_to_score_rows": len(ready),
        "untrusted_price_not_scored_rows": len(untrusted_price),
        "join_repair_rows": len(missing_join),
        "by_lane": dict(by_lane),
        "by_pending_reason": dict(by_reason),
        "by_lane_pending_reason": dict(by_lane_reason),
        "strict_pending_reasons": dict(Counter(str(row.get("pending_reason")) for row in strict if row.get("pending_reason") != "closed_scored")),
        "soft_pending_reasons": dict(Counter(str(row.get("pending_reason")) for row in soft if row.get("pending_reason") != "closed_scored")),
        "closed_performance_by_lane": {
            "strict_supported": strict_performance,
            "soft_supported": soft_performance,
            "all_supported": all_supported_performance,
            "money_lane_supported": money_lane_performance,
            "research_supported": research_performance,
        },
        "soft_closed_performance_by_gate": closed_performance_by(soft, "weather_brain_gate"),
        "soft_closed_performance_by_strategy": closed_performance_by(soft, "strategy"),
        "soft_closed_details": [
            {
                key: row.get(key)
                for key in [
                    "icao",
                    "city",
                    "local_date",
                    "strategy",
                    "side",
                    "strategy_bucket",
                    "paper_outcome",
                    "paper_win",
                    "paper_pnl_usd",
                    "truth_bucket",
                    "closeout_bucket",
                    "weather_brain_gate",
                    "preflip_signal_status",
                    "money_lane_scope",
                    "money_lane_scope_reason",
                ]
            }
            for row in soft
            if row.get("pending_reason") == "closed_scored"
        ],
        "top_ready_to_score": [
            {key: row.get(key) for key in ["lane", "icao", "local_date", "strategy", "side", "strategy_bucket", "pending_detail"]}
            for row in ready[:10]
        ],
        "top_untrusted_price_not_scored": [
            {
                key: row.get(key)
                for key in [
                    "lane",
                    "icao",
                    "local_date",
                    "strategy",
                    "side",
                    "strategy_bucket",
                    "paper_outcome",
                    "pending_detail",
                ]
            }
            for row in untrusted_price[:10]
        ],
        "top_join_repairs": [
            {key: row.get(key) for key in ["lane", "icao", "local_date", "strategy", "pending_reason", "pending_detail"]}
            for row in missing_join[:12]
        ],
        "next_action": next_action(
            ready=ready,
            untrusted_price=untrusted_price,
            missing_join=missing_join,
            strict=strict,
            soft=soft,
        ),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_brain_supported_closeout_diagnostic_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "strict_supported_rows": summary.get("strict_supported_rows"),
        "soft_supported_rows": summary.get("soft_supported_rows"),
        "strict_closed_rows": summary.get("strict_closed_rows"),
        "soft_closed_rows": summary.get("soft_closed_rows"),
        "supported_closed_rows": summary.get("supported_closed_rows"),
        "all_supported_closed_rows": summary.get("all_supported_closed_rows"),
        "money_lane_supported_closed_rows": summary.get("money_lane_supported_closed_rows"),
        "research_supported_closed_rows": summary.get("research_supported_closed_rows"),
        "strict_pnl_usd": summary.get("strict_pnl_usd"),
        "money_lane_supported_pnl_usd": summary.get("money_lane_supported_pnl_usd"),
        "research_supported_pnl_usd": summary.get("research_supported_pnl_usd"),
        "strict_win_rate": summary.get("strict_win_rate"),
        "all_supported_pnl_usd": summary.get("all_supported_pnl_usd"),
        "all_supported_win_rate": summary.get("all_supported_win_rate"),
        "pending_reason_counts": summary.get("by_pending_reason"),
        "summary": summary,
        "rows": out_rows,
        "source_paths": {
            "paper_json": str(paper_json),
            "truth_json": str(truth_json),
            "closeout_json": str(closeout_json),
            "settlement_json": str(settlement_json),
            "money_lane_json": str(money_lane_json),
        },
    }


def next_action(
    *,
    ready: list[Mapping[str, Any]],
    untrusted_price: list[Mapping[str, Any]],
    missing_join: list[Mapping[str, Any]],
    strict: list[Mapping[str, Any]],
    soft: list[Mapping[str, Any]],
) -> str:
    if ready:
        return "rerun truth/paper simulator join; closeout truth is available but paper rows still pending"
    if untrusted_price:
        return "do not score untrusted entry prices; require trusted paper entry price before counting supported PnL"
    if missing_join:
        return "repair closeout/truth join for supported rows before evaluating edge"
    if any(row.get("pending_reason") == "open_day" for row in strict):
        return "wait for current-day closeout, then rerun truth and paper simulator"
    if strict or soft:
        return "no join repair needed; keep collecting supported closeout"
    return "no supported rows to diagnose"


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Supported Closeout Diagnostic Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only paper closeout diagnostics**. Strict supported and soft-supported lanes are separated.",
        "",
        f"- Strict supported rows: **{s.get('strict_supported_rows')}**",
        f"- Soft-supported rows: **{s.get('soft_supported_rows')}**",
        f"- Strict closed rows: **{s.get('strict_closed_rows')}**",
        f"- Soft closed rows: **{s.get('soft_closed_rows')}**",
        f"- Money-lane supported closed rows/PnL: **{s.get('money_lane_supported_closed_rows')} / {s.get('money_lane_supported_pnl_usd')}**",
        f"- Research supported closed rows/PnL: **{s.get('research_supported_closed_rows')} / {s.get('research_supported_pnl_usd')}**",
        f"- Strict win-rate/PnL: **{s.get('strict_win_rate')} / {s.get('strict_pnl_usd')}**",
        f"- Soft win-rate/PnL: **{s.get('soft_win_rate')} / {s.get('soft_pnl_usd')}**",
        f"- Soft closed by gate: `{s.get('soft_closed_performance_by_gate')}`",
        f"- Ready-to-score rows: **{s.get('ready_to_score_rows')}**",
        f"- Untrusted price not scored rows: **{s.get('untrusted_price_not_scored_rows')}**",
        f"- Join repair rows: **{s.get('join_repair_rows')}**",
        f"- By pending reason: `{s.get('by_pending_reason')}`",
        f"- Next action: **{s.get('next_action')}**",
        "",
        "| Lane | Scope | Reason | ICAO | Date | Strategy | Side | Bucket | Permission | Outcome | Truth | Closeout | Detail |",
        "|---|---|---|---:|---:|---|---:|---:|---|---|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {lane} | {scope} | {reason} | `{icao}` | {date} | {strategy} | {side} | {bucket} | {perm} | {outcome} | {truth} | {closeout} | {detail} |".format(
                lane=row.get("lane"),
                scope=row.get("money_lane_scope"),
                reason=row.get("pending_reason"),
                icao=row.get("icao"),
                date=row.get("local_date"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("strategy_bucket"),
                perm=row.get("paper_permission"),
                outcome=row.get("paper_outcome"),
                truth=row.get("truth_bucket"),
                closeout=row.get("closeout_status"),
                detail=row.get("pending_detail"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "lane",
    "money_lane_scope",
    "money_lane_scope_reason",
    "pending_reason",
    "pending_detail",
    "icao",
    "city",
    "local_date",
    "strategy",
    "source_board",
    "side",
    "strategy_bucket",
    "paper_permission",
    "base_paper_permission",
    "operational_policy_reason",
    "paper_outcome",
    "paper_win",
    "paper_pnl_usd",
    "truth_audit_verdict",
    "truth_bucket",
    "truth_source",
    "closeout_status",
    "closeout_outcome",
    "closeout_bucket",
    "closeout_basis",
    "settlement_match_status",
    "settlement_event_closed",
    "weather_brain_gate",
    "preflip_signal_status",
]


def write_csv(path: Path, rows_out: list[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows_out:
            writer.writerow(dict(row))


def run_weather_brain_supported_closeout_diagnostic_board(
    *,
    paper_json: Path = PAPER_JSON,
    truth_json: Path = TRUTH_JSON,
    closeout_json: Path = CLOSEOUT_JSON,
    settlement_json: Path = SETTLEMENT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        paper_json=paper_json,
        truth_json=truth_json,
        closeout_json=closeout_json,
        settlement_json=settlement_json,
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> None:
    payload = run_weather_brain_supported_closeout_diagnostic_board()
    print(f"weather_brain_supported_closeout_diagnostic_board {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")


if __name__ == "__main__":
    main()
