#!/usr/bin/env python3
"""Attribute paper/simulation PnL to practical money patterns.

This is a read-only operator board. It joins the broad thermal-core paper
closeout, the bucket-flip exit monitor, and the filter audit so we can see:

- which strategy/city/side/source shapes make or lose paper money;
- whether profitable shapes are blocked by current filters;
- whether losing shapes still leak into allowed/review lanes;
- which current manual candidates deserve a future $1 package only after a
  clean forward signal appears.

It never enables live trading, changes limits, or places orders.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PAPER_CLOSEOUT_JSON = ANALYSIS_DIR / "thermal_core_paper_order_closeout.json"
BUCKET_FLIP_EXIT_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_exit_monitor.json"
BUCKET_FLIP_SCOREBOARD_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_strategy_scoreboard.json"
FILTER_AUDIT_JSON = ANALYSIS_DIR / "blocked_winners_vs_allowed_losers_audit.json"
EXECUTION_MONEY_JSON = ANALYSIS_DIR / "execution_money_readiness_board.json"
STAKE_READINESS_JSON = ANALYSIS_DIR / "current_stake_readiness_board.json"
CITY_MONEY_JSON = ANALYSIS_DIR / "city_money_readiness_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "paper_pnl_attribution_board.json"
OUTPUT_MD = ANALYSIS_DIR / "paper_pnl_attribution_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "paper_pnl_attribution_board.csv"


WIN_STATUSES = {"win", "target_hit"}
LOSS_STATUSES = {"loss", "stop_hit", "timeout"}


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


def rows(payload: Mapping[str, Any], key: str = "rows") -> list[Mapping[str, Any]]:
    value = payload.get(key)
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def bucket_key(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "missing"
    return str(int(round(parsed))) if abs(parsed - round(parsed)) < 1e-6 else str(round(parsed, 4))


def strategy_from_paper(row: Mapping[str, Any]) -> str:
    strategy = str(row.get("strategy") or "")
    if strategy:
        return strategy
    code = str(row.get("strategy_code") or "")
    if code.startswith("THERMAL_CORE_"):
        return code.removeprefix("THERMAL_CORE_")
    return str(row.get("label") or "unknown")


def normalize_source_grade(value: Any) -> str:
    text = str(value or "").strip()
    return text if text else "unknown"


def paper_closeout_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row in rows(payload):
        pnl = safe_float(row.get("paper_pnl_usd"))
        status = str(row.get("status") or "")
        if pnl is None or status not in {"win", "loss"}:
            continue
        output.append(
            {
                "source_board": "thermal_core_paper_order_closeout",
                "icao": str(row.get("icao") or row.get("source_icao") or "").upper(),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "strategy": strategy_from_paper(row),
                "strategy_family": str(row.get("label") or strategy_from_paper(row)),
                "side": str(row.get("side") or "").upper(),
                "bucket": bucket_key(row.get("bucket_c")),
                "source_grade": normalize_source_grade(row.get("source_grade")),
                "entry_price": safe_float(row.get("price")),
                "exit_price": None,
                "pnl": pnl,
                "stake": safe_float(row.get("paper_stake_usd"), 1.0),
                "status": status,
                "outcome": row.get("outcome"),
                "resolution_basis": row.get("resolution_basis"),
                "timestamp_utc": row.get("timestamp_utc"),
            }
        )
    return output


def bucket_flip_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row in rows(payload):
        if not row.get("is_closed"):
            continue
        pnl = safe_float(row.get("paper_pnl_usd"))
        if pnl is None:
            continue
        status = "win" if pnl > 0 else "loss"
        output.append(
            {
                "source_board": "thermal_core_bucket_flip_exit_monitor",
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "strategy": str(row.get("strategy") or "bucket_flip_unknown"),
                "strategy_family": str(row.get("strategy_family") or row.get("promotion_class") or row.get("strategy") or "bucket_flip_unknown"),
                "side": str(row.get("side") or "").upper(),
                "bucket": bucket_key(row.get("bucket_c")),
                "source_grade": normalize_source_grade(row.get("source_grade")),
                "entry_price": safe_float(row.get("entry_price")),
                "exit_price": safe_float(row.get("exit_price")),
                "pnl": pnl,
                "stake": safe_float(row.get("stake_usd"), 1.0),
                "status": status,
                "outcome": row.get("exit_status"),
                "resolution_basis": row.get("exit_reason"),
                "timestamp_utc": row.get("timestamp_utc"),
            }
        )
    return output


def group_key(row: Mapping[str, Any], group_by: Sequence[str]) -> tuple[str, ...]:
    return tuple(str(row.get(field) or "unknown") for field in group_by)


def summarize_group(name: str, group_type: str, values: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    closed = len(values)
    wins = [row for row in values if row.get("status") == "win"]
    losses = closed - len(wins)
    pnl = round(sum(safe_float(row.get("pnl"), 0.0) or 0.0 for row in values), 4)
    stakes = [safe_float(row.get("stake")) for row in values]
    entries = [safe_float(row.get("entry_price")) for row in values]
    stakes = [value for value in stakes if value is not None]
    entries = [value for value in entries if value is not None]
    win_rate = round(len(wins) / closed, 4) if closed else None
    avg_stake = round(sum(stakes) / len(stakes), 4) if stakes else None
    roi = round(pnl / sum(stakes), 4) if stakes and sum(stakes) else None
    if closed >= 5 and pnl > 0 and (win_rate or 0) >= 0.5:
        verdict = "profitable_candidate"
    elif closed >= 5 and pnl < 0:
        verdict = "toxic_or_needs_filter"
    elif closed < 5:
        verdict = "needs_more_samples"
    else:
        verdict = "mixed_learning"
    return {
        "group_type": group_type,
        "name": name,
        "closed": closed,
        "wins": len(wins),
        "losses": losses,
        "win_rate": win_rate,
        "paper_pnl_usd": pnl,
        "roi_on_stake": roi,
        "avg_stake_usd": avg_stake,
        "avg_entry_price": round(sum(entries) / len(entries), 4) if entries else None,
        "verdict": verdict,
    }


def grouped(rows_: Sequence[Mapping[str, Any]], group_by: Sequence[str], group_type: str) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, ...], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows_:
        buckets[group_key(row, group_by)].append(row)
    out = [summarize_group(" / ".join(key), group_type, values) for key, values in buckets.items()]
    out.sort(key=lambda row: (-(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0), -safe_int(row.get("closed")), str(row.get("name"))))
    return out


def index_by_icao(rows_: Sequence[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    out: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows_:
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao].append(row)
    return out


def top_from_groups(groups: Sequence[Mapping[str, Any]], verdict: str, limit: int = 10) -> list[dict[str, Any]]:
    selected = [row for row in groups if row.get("verdict") == verdict]
    selected.sort(
        key=lambda row: (
            -(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0)
            if verdict == "profitable_candidate"
            else safe_float(row.get("paper_pnl_usd"), 0.0)
            or 0.0,
            -safe_int(row.get("closed")),
        )
    )
    return [dict(row) for row in selected[:limit]]


def current_candidate_rows(
    *,
    city_payload: Mapping[str, Any],
    stake_payload: Mapping[str, Any],
    execution_payload: Mapping[str, Any],
    attribution_rows: Sequence[Mapping[str, Any]],
    filter_payload: Mapping[str, Any],
) -> list[dict[str, Any]]:
    perf_by_icao = index_by_icao(attribution_rows)
    filter_summary = filter_payload.get("summary") if isinstance(filter_payload.get("summary"), Mapping) else {}
    filter_blockers = filter_summary.get("top_blockers") if isinstance(filter_summary.get("top_blockers"), Mapping) else {}
    stake_by_icao = {str(row.get("icao") or "").upper(): row for row in rows(stake_payload)}
    exec_by_icao = {str(row.get("icao") or "").upper(): row for row in rows(execution_payload)}
    output: list[dict[str, Any]] = []
    for city in rows(city_payload):
        if str(city.get("operational_status") or "") != "manual_review_candidate":
            continue
        icao = str(city.get("icao") or "").upper()
        perf = perf_by_icao.get(icao, [])
        closed = len(perf)
        pnl = round(sum(safe_float(row.get("pnl"), 0.0) or 0.0 for row in perf), 4)
        wins = sum(1 for row in perf if row.get("status") == "win")
        stake = stake_by_icao.get(icao, {})
        execution = exec_by_icao.get(icao, {})
        blockers = listify(city.get("blockers")) + listify(stake.get("blockers")) + listify(execution.get("blockers"))
        readiness = str(stake.get("readiness_status") or "")
        money_status = str(execution.get("money_status") or city.get("money_status") or "")
        if readiness == "stake_ready_review" and money_status == "manual_micro_ready":
            package_status = "candidate_now_review_only"
        elif any("after_fact" in blocker for blocker in blockers) or readiness == "too_late_after_fact":
            package_status = "history_good_but_late_now"
        elif any("missing_current" in blocker or "forward" in blocker for blocker in blockers):
            package_status = "wait_current_forward_clean"
        else:
            package_status = "manual_history_review"
        output.append(
            {
                "icao": icao,
                "city": city.get("city"),
                "strategy": city.get("money_strategy"),
                "side": city.get("money_side"),
                "bucket": city.get("money_bucket"),
                "city_score": city.get("money_score"),
                "city_money_status": city.get("money_status"),
                "stake_readiness": readiness or None,
                "execution_money_status": execution.get("money_status"),
                "closed_samples": closed,
                "wins": wins,
                "win_rate": round(wins / closed, 4) if closed else None,
                "paper_pnl_usd": pnl,
                "package_status": package_status,
                "blockers": list(dict.fromkeys(blockers))[:12],
                "global_filter_top_blockers": dict(list(filter_blockers.items())[:5]),
            }
        )
    output.sort(
        key=lambda row: (
            {"candidate_now_review_only": 0, "wait_current_forward_clean": 1, "history_good_but_late_now": 2}.get(
                str(row.get("package_status")), 9
            ),
            -(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0),
            -safe_int(row.get("city_score")),
        )
    )
    return output


def build_payload(
    *,
    paper_closeout_json: Path = PAPER_CLOSEOUT_JSON,
    bucket_flip_exit_json: Path = BUCKET_FLIP_EXIT_JSON,
    bucket_flip_scoreboard_json: Path = BUCKET_FLIP_SCOREBOARD_JSON,
    filter_audit_json: Path = FILTER_AUDIT_JSON,
    execution_money_json: Path = EXECUTION_MONEY_JSON,
    stake_readiness_json: Path = STAKE_READINESS_JSON,
    city_money_json: Path = CITY_MONEY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    paper_payload = read_json(paper_closeout_json)
    bucket_payload = read_json(bucket_flip_exit_json)
    bucket_scoreboard = read_json(bucket_flip_scoreboard_json)
    filter_payload = read_json(filter_audit_json)
    execution_payload = read_json(execution_money_json)
    stake_payload = read_json(stake_readiness_json)
    city_payload = read_json(city_money_json)

    attribution = paper_closeout_rows(paper_payload) + bucket_flip_rows(bucket_payload)
    strategy_groups = grouped(attribution, ["strategy"], "strategy")
    strategy_side_groups = grouped(attribution, ["strategy", "side"], "strategy_side")
    city_groups = grouped(attribution, ["icao"], "city")
    city_strategy_groups = grouped(attribution, ["icao", "strategy"], "city_strategy")
    source_groups = grouped(attribution, ["source_grade"], "source_grade")
    candidates = current_candidate_rows(
        city_payload=city_payload,
        stake_payload=stake_payload,
        execution_payload=execution_payload,
        attribution_rows=attribution,
        filter_payload=filter_payload,
    )
    closed = len(attribution)
    pnl = round(sum(safe_float(row.get("pnl"), 0.0) or 0.0 for row in attribution), 4)
    wins = sum(1 for row in attribution if row.get("status") == "win")
    bucket_summary = bucket_scoreboard.get("summary") if isinstance(bucket_scoreboard.get("summary"), Mapping) else {}
    filter_summary = filter_payload.get("summary") if isinstance(filter_payload.get("summary"), Mapping) else {}
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "read_only_paper_pnl_attribution",
        "read_only": True,
        "money_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "closed_rows": closed,
            "wins": wins,
            "losses": closed - wins,
            "win_rate": round(wins / closed, 4) if closed else None,
            "paper_pnl_usd": pnl,
            "profitable_strategy_groups": len([row for row in strategy_groups if row.get("verdict") == "profitable_candidate"]),
            "toxic_strategy_groups": len([row for row in strategy_groups if row.get("verdict") == "toxic_or_needs_filter"]),
            "bucket_flip_closed": bucket_summary.get("closed"),
            "bucket_flip_pnl_usd": bucket_summary.get("paper_pnl_usd"),
            "blocked_winners": filter_summary.get("blocked_winners"),
            "allowed_losers": filter_summary.get("allowed_losers"),
            "manual_review_candidates": len(candidates),
            "candidate_now_review_only": sum(1 for row in candidates if row.get("package_status") == "candidate_now_review_only"),
            "wait_current_forward_clean": sum(1 for row in candidates if row.get("package_status") == "wait_current_forward_clean"),
            "history_good_but_late_now": sum(1 for row in candidates if row.get("package_status") == "history_good_but_late_now"),
            "money_allowed_by_this_report": False,
            "real_orders_sent": 0,
            "live_flags_changed": False,
        },
        "top_profitable_strategies": top_from_groups(strategy_groups, "profitable_candidate"),
        "top_toxic_strategies": top_from_groups(strategy_groups, "toxic_or_needs_filter"),
        "strategy_groups": strategy_groups,
        "strategy_side_groups": strategy_side_groups,
        "city_groups": city_groups,
        "city_strategy_groups": city_strategy_groups,
        "source_groups": source_groups,
        "manual_candidate_rows": candidates,
        "rows": attribution,
        "source_paths": {
            "paper_closeout": str(paper_closeout_json),
            "bucket_flip_exit": str(bucket_flip_exit_json),
            "bucket_flip_scoreboard": str(bucket_flip_scoreboard_json),
            "filter_audit": str(filter_audit_json),
            "execution_money": str(execution_money_json),
            "stake_readiness": str(stake_readiness_json),
            "city_money": str(city_money_json),
        },
    }


def write_csv(path: Path, rows_: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "source_board",
        "icao",
        "city",
        "local_date",
        "strategy",
        "strategy_family",
        "side",
        "bucket",
        "source_grade",
        "entry_price",
        "exit_price",
        "pnl",
        "stake",
        "status",
        "outcome",
        "resolution_basis",
        "timestamp_utc",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows_:
            writer.writerow(dict(row))


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Paper PnL Attribution Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only simulation attribution**. No live flags, no risk-limit changes, no orders.",
        "",
        "## Summary",
        "",
        f"- Closed rows: **{summary.get('closed_rows')}**",
        f"- Win rate: **{'n/a' if summary.get('win_rate') is None else round(float(summary.get('win_rate')) * 100, 1)}%**",
        f"- Paper PnL: **{summary.get('paper_pnl_usd')}**",
        f"- Bucket-flip closed / PnL: **{summary.get('bucket_flip_closed')} / {summary.get('bucket_flip_pnl_usd')}**",
        f"- Blocked winners / allowed losers: **{summary.get('blocked_winners')} / {summary.get('allowed_losers')}**",
        f"- Manual review candidates: **{summary.get('manual_review_candidates')}**",
        f"- Candidate now / wait forward / late history: **{summary.get('candidate_now_review_only')} / {summary.get('wait_current_forward_clean')} / {summary.get('history_good_but_late_now')}**",
        "",
        "## Profitable Strategy Groups",
        "",
        "| Strategy | Closed | W/L | Win rate | PnL | ROI | Avg entry | Verdict |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in (payload.get("top_profitable_strategies") or [])[:12]:
        lines.append(
            f"| {row.get('name')} | {row.get('closed')} | {row.get('wins')}/{row.get('losses')} | "
            f"{'n/a' if row.get('win_rate') is None else round(float(row.get('win_rate')) * 100, 1)}% | "
            f"{row.get('paper_pnl_usd')} | {row.get('roi_on_stake')} | {row.get('avg_entry_price')} | {row.get('verdict')} |"
        )
    lines.extend(["", "## Toxic / Filter-Repair Strategy Groups", ""])
    lines.extend(["| Strategy | Closed | W/L | Win rate | PnL | ROI | Avg entry | Verdict |", "|---|---:|---:|---:|---:|---:|---:|---|"])
    for row in (payload.get("top_toxic_strategies") or [])[:12]:
        lines.append(
            f"| {row.get('name')} | {row.get('closed')} | {row.get('wins')}/{row.get('losses')} | "
            f"{'n/a' if row.get('win_rate') is None else round(float(row.get('win_rate')) * 100, 1)}% | "
            f"{row.get('paper_pnl_usd')} | {row.get('roi_on_stake')} | {row.get('avg_entry_price')} | {row.get('verdict')} |"
        )
    lines.extend(["", "## Manual Candidate Reality Check", ""])
    lines.extend(["| Status | ICAO | Strategy | Side | Bucket | Samples | W/L | PnL | Blockers |", "|---|---:|---|---:|---:|---:|---:|---:|---|"])
    for row in (payload.get("manual_candidate_rows") or [])[:12]:
        blockers = ", ".join(str(item) for item in (row.get("blockers") or [])[:5])
        lines.append(
            f"| {row.get('package_status')} | `{row.get('icao')}` | {row.get('strategy')} | {row.get('side')} | "
            f"{row.get('bucket')} | {row.get('closed_samples')} | {row.get('wins')}/{(row.get('closed_samples') or 0) - (row.get('wins') or 0)} | "
            f"{row.get('paper_pnl_usd')} | {blockers or '—'} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_paper_pnl_attribution_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> None:
    payload = run_paper_pnl_attribution_board()
    summary = payload["summary"]
    print(
        "paper_pnl_attribution_board "
        f"closed={summary['closed_rows']} pnl={summary['paper_pnl_usd']} "
        f"profitable={summary['profitable_strategy_groups']} toxic={summary['toxic_strategy_groups']} "
        f"manual_candidates={summary['manual_review_candidates']} wait_forward={summary['wait_current_forward_clean']}"
    )


if __name__ == "__main__":
    main()
