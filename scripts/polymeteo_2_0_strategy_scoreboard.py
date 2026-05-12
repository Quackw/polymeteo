#!/usr/bin/env python3
"""Unified shadow scoreboard for Polymeteo 2.0 strategy branches.

The goal is deliberately practical: compare the four money-facing branches in
one place without changing live trading:

* next-bucket YES breakouts,
* already-touched YES ladders,
* overpriced-tail NO,
* anti-bad-YES avoid filters.

All PnL is shadow-only. We keep raw PnL for traceability and also report a
sanity-capped PnL so one near-zero fantasy price cannot dominate the readout.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.strategy_row_normalization import normalize_bucket_c, normalize_icao, normalize_local_date  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402


WEATHERBOT_CLOSEOUT_JSON = (
    BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_weatherbot_integration_closeout.json"
)
NO_STRATEGY_REPLAY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_strategy_replay.json"
NO_AVOID_CLOSEOUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_closeout.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_strategy_scoreboard.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_strategy_scoreboard.md"

RISK_UNIT = 100.0
SANITY_MAX_WIN_PER_100 = 900.0
LOW_PRICE_WARNING = 0.03

BRANCH_LABELS = {
    "yes_next_bucket_breakout": "YES next-bucket breakout",
    "yes_touched_bucket": "YES touched-bucket ladder",
    "no_tail_overpriced": "NO overpriced tail",
    "avoid_bad_yes": "Avoid bad YES",
}
BRANCH_ORDER = {
    "yes_next_bucket_breakout": 0,
    "yes_touched_bucket": 1,
    "no_tail_overpriced": 2,
    "avoid_bad_yes": 3,
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def rows_from(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, dict)]
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    return []


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def probability(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    if parsed > 1.0 and parsed <= 100.0:
        parsed /= 100.0
    if parsed < 0.0 or parsed > 1.0:
        return None
    return parsed


def money(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    return f"{parsed:,.2f}"


def pct(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    if abs(parsed) <= 1:
        parsed *= 100
    return f"{parsed:.1f}%"


def yes_pnl_per_100(yes_price: Any, yes_won: Any) -> Optional[float]:
    price = probability(yes_price)
    if price is None or price <= 0.0 or price >= 1.0:
        return None
    if yes_won is True:
        return round((RISK_UNIT / price) - RISK_UNIT, 2)
    if yes_won is False:
        return -RISK_UNIT
    return None


def sanity_pnl(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return round(max(-RISK_UNIT, min(SANITY_MAX_WIN_PER_100, parsed)), 2)


def status_from_result(result: Any) -> str:
    text = str(result or "")
    if text in {"YES_win", "NO_win_real", "avoid_saved"}:
        return "win"
    if text in {"YES_lose", "NO_lose", "avoid_wrong"}:
        return "loss"
    if text in {"NO_neutral", "neutral", "closed_watch"}:
        return "neutral"
    return "pending"


def branch_from_weatherbot_action(action: Any) -> Optional[str]:
    action_text = str(action or "")
    if action_text == "YES_next_bucket_breakout":
        return "yes_next_bucket_breakout"
    if action_text == "YES_ladder_hot":
        return "yes_touched_bucket"
    if action_text == "NO_candidate_tail":
        return "no_tail_overpriced"
    if action_text == "avoid_yes_v2":
        return "avoid_bad_yes"
    return None


def normalized_signal_key(row: Mapping[str, Any]) -> tuple[str, str, str, str]:
    bucket = normalize_bucket_c(row)
    return (
        str(row.get("branch") or ""),
        normalize_icao(row),
        normalize_local_date(row),
        str(bucket if bucket is not None else row.get("bucket_c") or ""),
    )


def normalize_weatherbot_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row in rows:
        branch = branch_from_weatherbot_action(row.get("v2_action"))
        if branch is None:
            continue
        raw_pnl = row.get("pnl_per_100")
        if branch == "avoid_bad_yes":
            raw_pnl = row.get("avoided_loss_or_missed_profit_per_100")
        entry_price = row.get("market_probability")
        result = row.get("closeout_result")
        output.append(
            {
                "source": "weatherbot_integration",
                "branch": branch,
                "branch_label": BRANCH_LABELS[branch],
                "icao": normalize_icao(row),
                "city": row.get("city") or normalize_icao(row),
                "local_date": normalize_local_date(row),
                "bucket_c": normalize_bucket_c(row),
                "side": row.get("side"),
                "action": row.get("v2_action"),
                "status": status_from_result(result),
                "result": result,
                "entry_yes_price": entry_price,
                "raw_pnl_per_100": safe_float(raw_pnl),
                "sanity_pnl_per_100": sanity_pnl(raw_pnl),
                "edge_pp": safe_float(row.get("edge_pp")),
                "reason": row.get("reason"),
                "weather_fact_max_c": row.get("weather_fact_max_c"),
                "polymarket_url": row.get("polymarket_url"),
                "is_closed": row.get("settlement_yes") is not None,
                "price_warning": (probability(entry_price) or 1.0) < LOW_PRICE_WARNING,
            }
        )
    return output


def normalize_no_replay_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row in rows:
        outcome = str(row.get("no_outcome") or "")
        output.append(
            {
                "source": "legacy_no_strategy_replay",
                "branch": "no_tail_overpriced",
                "branch_label": BRANCH_LABELS["no_tail_overpriced"],
                "icao": normalize_icao(row),
                "city": row.get("city") or normalize_icao(row),
                "local_date": normalize_local_date(row),
                "bucket_c": normalize_bucket_c(row),
                "side": "NO",
                "action": "NO_candidate_shadow",
                "status": status_from_result(outcome),
                "result": outcome,
                "entry_yes_price": row.get("entry_yes_price"),
                "entry_no_price": row.get("entry_no_price"),
                "raw_pnl_per_100": safe_float(row.get("pnl_per_100")),
                "sanity_pnl_per_100": sanity_pnl(row.get("pnl_per_100")),
                "window_type": row.get("window_type"),
                "regime": row.get("regime"),
                "reason": row.get("short_reason"),
                "weather_fact_max_c": row.get("weather_fact_max_c"),
                "polymarket_url": row.get("polymarket_url"),
                "is_closed": outcome in {"NO_win_real", "NO_lose", "NO_neutral"},
                "price_warning": (probability(row.get("entry_no_price")) or 1.0) < LOW_PRICE_WARNING,
            }
        )
    return output


def normalize_legacy_avoid_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row in rows:
        if str(row.get("action") or "") != "avoid_yes":
            continue
        effect = str(row.get("avoid_effect") or "")
        yes_pnl = yes_pnl_per_100(row.get("market_probability"), row.get("settlement_yes"))
        avoid_value = round(-yes_pnl, 2) if yes_pnl is not None else None
        output.append(
            {
                "source": "legacy_avoid_yes_closeout",
                "branch": "avoid_bad_yes",
                "branch_label": BRANCH_LABELS["avoid_bad_yes"],
                "icao": normalize_icao(row),
                "city": row.get("city") or normalize_icao(row),
                "local_date": normalize_local_date(row),
                "bucket_c": normalize_bucket_c(row),
                "side": "AVOID",
                "action": "avoid_yes",
                "status": status_from_result("avoid_" + effect if effect in {"saved", "wrong"} else effect),
                "result": effect or "pending",
                "entry_yes_price": row.get("market_probability"),
                "raw_pnl_per_100": avoid_value,
                "sanity_pnl_per_100": sanity_pnl(avoid_value),
                "edge_pp": safe_float(row.get("edge_pct")),
                "reason": row.get("short_reason"),
                "weather_fact_max_c": row.get("weather_fact_max_c"),
                "polymarket_url": row.get("polymarket_url"),
                "is_closed": effect in {"saved", "wrong", "neutral"},
                "price_warning": (probability(row.get("market_probability")) or 1.0) < LOW_PRICE_WARNING,
            }
        )
    return output


def dedupe_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    priority = {
        "weatherbot_integration": 0,
        "legacy_no_strategy_replay": 1,
        "legacy_avoid_yes_closeout": 2,
    }
    grouped: dict[tuple[str, str, str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[normalized_signal_key(row)].append(row)
    output: list[dict[str, Any]] = []
    for values in grouped.values():
        selected = sorted(
            values,
            key=lambda row: (
                0 if row.get("is_closed") else 1,
                0 if safe_float(row.get("sanity_pnl_per_100")) is not None else 1,
                priority.get(str(row.get("source") or ""), 99),
            ),
        )[0]
        output.append(dict(selected))
    return sorted(
        output,
        key=lambda row: (
            BRANCH_ORDER.get(str(row.get("branch") or ""), 99),
            str(row.get("local_date") or ""),
            str(row.get("icao") or ""),
            str(row.get("bucket_c") or ""),
        ),
    )


def summarize_branch(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    signals = len(rows)
    closed = [row for row in rows if row.get("is_closed")]
    wins = [row for row in closed if row.get("status") == "win"]
    losses = [row for row in closed if row.get("status") == "loss"]
    neutral = [row for row in closed if row.get("status") == "neutral"]
    pending = [row for row in rows if not row.get("is_closed")]
    raw_pnl_values = [safe_float(row.get("raw_pnl_per_100")) for row in closed]
    sanity_pnl_values = [safe_float(row.get("sanity_pnl_per_100")) for row in closed]
    raw_pnl = sum(value for value in raw_pnl_values if value is not None)
    sanity_total = sum(value for value in sanity_pnl_values if value is not None)
    decided = len(wins) + len(losses)
    avg_entry_values = [
        probability(row.get("entry_yes_price") if row.get("branch") != "no_tail_overpriced" else row.get("entry_no_price"))
        for row in rows
    ]
    avg_entry_values = [value for value in avg_entry_values if value is not None]
    return {
        "signals": signals,
        "closed": len(closed),
        "pending": len(pending),
        "wins": len(wins),
        "losses": len(losses),
        "neutral": len(neutral),
        "win_rate": round(len(wins) / decided, 4) if decided else None,
        "raw_pnl_per_100_total": round(raw_pnl, 2),
        "sanity_pnl_per_100_total": round(sanity_total, 2),
        "avg_sanity_pnl_per_closed": round(sanity_total / len(closed), 2) if closed else None,
        "avg_entry_price": round(sum(avg_entry_values) / len(avg_entry_values), 4) if avg_entry_values else None,
        "price_warnings": sum(1 for row in rows if row.get("price_warning")),
        "sources": dict(Counter(str(row.get("source") or "") for row in rows)),
    }


def branch_verdict(summary: Mapping[str, Any]) -> str:
    closed = int(summary.get("closed") or 0)
    win_rate = safe_float(summary.get("win_rate"))
    pnl = safe_float(summary.get("sanity_pnl_per_100_total")) or 0.0
    if closed < 10:
        return "collect_more"
    if win_rate is not None and win_rate >= 0.62 and pnl > 0:
        return "promising_shadow"
    if pnl < 0 or (win_rate is not None and win_rate < 0.48):
        return "danger_or_needs_filter"
    return "watch"


def city_breakdown(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[(str(row.get("icao") or ""), str(row.get("city") or row.get("icao") or ""))].append(row)
    output: list[dict[str, Any]] = []
    for (icao, city), values in grouped.items():
        summary = summarize_branch(values)
        output.append(
            {
                "icao": icao,
                "city": city,
                "signals": summary["signals"],
                "closed": summary["closed"],
                "wins": summary["wins"],
                "losses": summary["losses"],
                "win_rate": summary["win_rate"],
                "sanity_pnl_per_100_total": summary["sanity_pnl_per_100_total"],
            }
        )
    return sorted(output, key=lambda item: (-float(item["sanity_pnl_per_100_total"]), -int(item["closed"]), item["icao"]))[:12]


def build_scoreboard_rows(
    *,
    weatherbot_rows: Sequence[Mapping[str, Any]],
    no_replay_rows_: Sequence[Mapping[str, Any]],
    no_avoid_rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[Mapping[str, Any]] = []
    rows.extend(normalize_weatherbot_rows(weatherbot_rows))
    rows.extend(normalize_no_replay_rows(no_replay_rows_))
    rows.extend(normalize_legacy_avoid_rows(no_avoid_rows))
    return dedupe_rows(rows)


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_branch: dict[str, dict[str, Any]] = {}
    for branch in BRANCH_LABELS:
        branch_rows = [row for row in rows if row.get("branch") == branch]
        summary = summarize_branch(branch_rows)
        summary["branch"] = branch
        summary["label"] = BRANCH_LABELS[branch]
        summary["verdict"] = branch_verdict(summary)
        summary["top_cities"] = city_breakdown(branch_rows)
        by_branch[branch] = summary
    return {
        "rows": len(rows),
        "closed": sum(1 for row in rows if row.get("is_closed")),
        "pending": sum(1 for row in rows if not row.get("is_closed")),
        "risk_unit": RISK_UNIT,
        "sanity_max_win_per_100": SANITY_MAX_WIN_PER_100,
        "branch_order": list(BRANCH_LABELS.keys()),
        "by_branch": by_branch,
        "status": "ok",
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    by_branch = summary.get("by_branch") if isinstance(summary.get("by_branch"), Mapping) else {}
    lines = [
        "# Polymeteo 2.0 Strategy Scoreboard",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This compares strategy branches and does not place trades.",
        "",
        "## Branches",
        "",
        "| Branch | Signals | Closed | W/L/N | Win rate | PnL sanity | Avg/closed | Verdict |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for branch in summary.get("branch_order") or []:
        row = by_branch.get(branch) or {}
        lines.append(
            f"| {row.get('label')} | {row.get('signals')} | {row.get('closed')} | "
            f"{row.get('wins')}/{row.get('losses')}/{row.get('neutral')} | {pct(row.get('win_rate'))} | "
            f"{money(row.get('sanity_pnl_per_100_total'))} | {money(row.get('avg_sanity_pnl_per_closed'))} | "
            f"{row.get('verdict')} |"
        )
    lines.extend(
        [
            "",
            "## Notes",
            "",
            f"- PnL is capped at **{SANITY_MAX_WIN_PER_100:.0f} per 100 risk** for scoreboard sanity.",
            "- Raw PnL is preserved in JSON rows for audit, but should not drive decisions alone.",
            "- `collect_more` means the branch exists but needs more closed signals before live consideration.",
            "",
            "## Recent Rows",
            "",
            "| Date | City | Bucket | Branch | Status | Result | PnL sanity | Reason |",
            "|---|---|---:|---|---|---|---:|---|",
        ]
    )
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    for row in rows[-40:]:
        reason = str(row.get("reason") or "")
        if len(reason) > 80:
            reason = reason[:77] + "..."
        lines.append(
            f"| {row.get('local_date')} | {row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} | "
            f"{row.get('branch')} | {row.get('status')} | {row.get('result')} | "
            f"{money(row.get('sanity_pnl_per_100'))} | {reason} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_strategy_scoreboard(
    *,
    weatherbot_closeout_json: Path = WEATHERBOT_CLOSEOUT_JSON,
    no_strategy_replay_json: Path = NO_STRATEGY_REPLAY_JSON,
    no_avoid_closeout_json: Path = NO_AVOID_CLOSEOUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    weatherbot_payload = read_json(weatherbot_closeout_json, {})
    no_replay_payload = read_json(no_strategy_replay_json, {})
    no_avoid_payload = read_json(no_avoid_closeout_json, {})
    rows = build_scoreboard_rows(
        weatherbot_rows=rows_from(weatherbot_payload),
        no_replay_rows_=rows_from(no_replay_payload),
        no_avoid_rows=rows_from(no_avoid_payload),
    )
    payload: dict[str, Any] = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "weatherbot_closeout": str(weatherbot_closeout_json),
            "no_strategy_replay": str(no_strategy_replay_json),
            "no_avoid_closeout": str(no_avoid_closeout_json),
        },
        "summary": summarize(rows),
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_strategy_scoreboard()
    summary = payload.get("summary") or {}
    print(
        "strategy_scoreboard "
        f"rows={summary.get('rows')} closed={summary.get('closed')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
