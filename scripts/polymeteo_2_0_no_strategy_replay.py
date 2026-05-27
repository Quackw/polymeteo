#!/usr/bin/env python3
"""Risk=100 replay for closed shadow NO candidates."""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.strategy_row_normalization import normalize_icao, normalize_local_date, round_half_up  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402


CLOSEOUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_closeout.json"
T_WINDOW_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_t_window_scoreboard.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_strategy_replay.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_strategy_replay.md"
RISK_UNIT = 100.0
T_WINDOW_PRIORITY = {
    "T_minus_6h": 0,
    "T_minus_12h": 1,
    "T_minus_18h": 2,
    "T_minus_30h": 3,
    "cycle_06z": 4,
    "cycle_00z": 5,
    "long_range": 6,
    "post_peak": 7,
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


def pct(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    if abs(parsed) <= 1:
        parsed *= 100
    return f"{parsed:.1f}%"


def money(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    return f"${parsed:,.2f}"


def t_window_index(rows: Sequence[Mapping[str, Any]]) -> Dict[Tuple[str, str], Mapping[str, Any]]:
    grouped: Dict[Tuple[str, str], List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        key = (normalize_icao(row), normalize_local_date(row))
        if key[0] and key[1]:
            grouped[key].append(row)
    indexed: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    for key, values in grouped.items():
        values = sorted(
            values,
            key=lambda row: (
                T_WINDOW_PRIORITY.get(str(row.get("window_type")), 99),
                0 if str(row.get("model_group") or "").startswith("ensemble:") else 1,
                str(row.get("cycle_utc") or ""),
            ),
        )
        indexed[key] = values[0]
    return indexed


def no_profit(entry_no_price: Any, outcome: str, *, risk_unit: float = RISK_UNIT) -> Optional[float]:
    price = safe_float(entry_no_price)
    if price is None or price <= 0.0 or price >= 1.0:
        return None
    if outcome == "NO_win_real":
        return round((risk_unit / price) - risk_unit, 2)
    if outcome == "NO_lose":
        return -risk_unit
    if outcome == "NO_neutral":
        return 0.0
    return None


def replay_rows(
    closeout_rows: Sequence[Mapping[str, Any]],
    *,
    t_windows: Mapping[Tuple[str, str], Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for row in closeout_rows:
        if str(row.get("action") or "") != "NO_candidate_shadow":
            continue
        if row.get("closeout_available") is not True:
            continue
        t_context = t_windows.get((normalize_icao(row), normalize_local_date(row))) or {}
        forecast_tmax = safe_float(t_context.get("forecast_tmax_c"))
        forecast_bucket = round_half_up(t_context.get("raw_top_bucket_c"))
        if forecast_bucket is None:
            forecast_bucket = round_half_up(forecast_tmax)
        fact_max = safe_float(row.get("weather_fact_max_c"))
        fact_bucket = round_half_up(row.get("weather_fact_bucket_c"))
        if fact_bucket is None:
            fact_bucket = round_half_up(fact_max)
        herbie_tmax_error = (
            round(forecast_tmax - fact_max, 3) if forecast_tmax is not None and fact_max is not None else None
        )
        herbie_bucket_error = (
            forecast_bucket - fact_bucket if forecast_bucket is not None and fact_bucket is not None else None
        )
        if not t_context:
            context_status = "missing_t_window_context"
        elif "confirmed" in str(t_context.get("truth_finality") or "").lower():
            context_status = "confirmed_t_window"
        elif row.get("closeout_available") is True:
            context_status = "context_attached_with_closeout_fact"
        else:
            context_status = "context_pending"
        entry_no = safe_float(row.get("no_price"))
        outcome = str(row.get("no_outcome") or "")
        pnl = no_profit(entry_no, outcome)
        rows.append(
            {
                "mode": "shadow_only",
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "bucket_c": row.get("bucket_c"),
                "entry_yes_price": row.get("market_probability"),
                "entry_no_price": entry_no,
                "entry_source": "risk_filter_snapshot",
                "liquidity_model": "unknown_liquidity_price_snapshot_only",
                "risk_unit": RISK_UNIT,
                "settlement_yes": row.get("settlement_yes"),
                "no_outcome": outcome,
                "pnl_per_100": pnl,
                "window_type": t_context.get("window_type"),
                "regime": t_context.get("regime"),
                "herbie_context_status": context_status,
                "herbie_context_truth_finality": t_context.get("truth_finality"),
                "herbie_model_group": t_context.get("model_group"),
                "herbie_cycle_utc": t_context.get("cycle_utc"),
                "herbie_forecast_tmax_c": forecast_tmax,
                "herbie_forecast_bucket_c": forecast_bucket,
                "herbie_tmax_error_c": herbie_tmax_error,
                "herbie_bucket_error": herbie_bucket_error,
                "weather_fact_max_c": row.get("weather_fact_max_c"),
                "short_reason": row.get("short_reason"),
                "polymarket_url": row.get("polymarket_url"),
            }
        )
    return rows


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    pnl_values = [safe_float(row.get("pnl_per_100")) or 0.0 for row in rows if safe_float(row.get("pnl_per_100")) is not None]
    by_outcome = Counter(str(row.get("no_outcome") or "") for row in rows)
    by_city: Dict[str, Dict[str, Any]] = {}
    by_window: Dict[str, Dict[str, Any]] = {}
    by_regime: Dict[str, Dict[str, Any]] = {}
    by_window_regime: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def add_bucket(container: Dict[Any, Dict[str, Any]], key: Any, row: Mapping[str, Any]) -> None:
        pnl = safe_float(row.get("pnl_per_100")) or 0.0
        item = container.setdefault(
            key,
            {
                "key": key,
                "signals": 0,
                "pnl": 0.0,
                "wins": 0,
                "losses": 0,
                "neutral": 0,
                "avg_herbie_bucket_error": 0.0,
                "_herbie_bucket_error_count": 0,
            },
        )
        item["signals"] += 1
        item["pnl"] += pnl
        if row.get("no_outcome") == "NO_win_real":
            item["wins"] += 1
        elif row.get("no_outcome") == "NO_lose":
            item["losses"] += 1
        else:
            item["neutral"] += 1
        bucket_error = safe_float(row.get("herbie_bucket_error"))
        if bucket_error is not None:
            item["avg_herbie_bucket_error"] += bucket_error
            item["_herbie_bucket_error_count"] += 1

    for row in rows:
        icao = str(row.get("icao") or "")
        item = by_city.setdefault(
            icao,
            {"icao": icao, "city": row.get("city") or icao, "signals": 0, "pnl": 0.0, "wins": 0, "losses": 0},
        )
        item["signals"] += 1
        item["pnl"] += safe_float(row.get("pnl_per_100")) or 0.0
        if row.get("no_outcome") == "NO_win_real":
            item["wins"] += 1
        if row.get("no_outcome") == "NO_lose":
            item["losses"] += 1
        window = str(row.get("window_type") or "unknown")
        regime = str(row.get("regime") or "unknown")
        add_bucket(by_window, window, row)
        add_bucket(by_regime, regime, row)
        add_bucket(by_window_regime, (window, regime), row)
    for item in by_city.values():
        item["pnl"] = round(item["pnl"], 2)

    def finalize_buckets(values: Sequence[Dict[str, Any]], *, split_tuple_key: bool = False) -> List[Dict[str, Any]]:
        output: List[Dict[str, Any]] = []
        for raw in values:
            item = dict(raw)
            count = int(item.pop("_herbie_bucket_error_count", 0) or 0)
            item["pnl"] = round(safe_float(item.get("pnl")) or 0.0, 2)
            item["win_rate"] = round(float(item["wins"]) / float(item["signals"]), 3) if item.get("signals") else None
            item["avg_pnl_per_signal"] = (
                round(float(item["pnl"]) / float(item["signals"]), 2) if item.get("signals") else None
            )
            item["avg_herbie_bucket_error"] = (
                round(float(item["avg_herbie_bucket_error"]) / float(count), 3) if count else None
            )
            if split_tuple_key:
                key = item.pop("key")
                item["window_type"], item["regime"] = key
            else:
                item["name"] = item.pop("key")
            output.append(item)
        return sorted(
            output,
            key=lambda item: (
                -float(item.get("pnl") or 0.0),
                -int(item.get("signals") or 0),
                str(item.get("window_type") or item.get("name") or ""),
                str(item.get("regime") or ""),
            ),
        )

    return {
        "signals": len(rows),
        "risk_unit": RISK_UNIT,
        "total_pnl_per_100": round(sum(pnl_values), 2),
        "avg_pnl_per_signal": round(sum(pnl_values) / len(pnl_values), 2) if pnl_values else None,
        "by_outcome": dict(by_outcome),
        "by_city": sorted(by_city.values(), key=lambda item: (-float(item["pnl"]), str(item["icao"]))),
        "by_window": finalize_buckets(list(by_window.values())),
        "by_regime": finalize_buckets(list(by_regime.values())),
        "by_window_regime": finalize_buckets(list(by_window_regime.values()), split_tuple_key=True),
    }


def build_quality_summary(
    *,
    closeout_rows: Sequence[Mapping[str, Any]],
    t_window_rows: Sequence[Mapping[str, Any]],
    replay_rows_: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    no_candidates = [row for row in closeout_rows if str(row.get("action") or "") == "NO_candidate_shadow"]
    closed_no_candidates = [row for row in no_candidates if row.get("closeout_available") is True]
    return {
        "closeout_rows_read": len(closeout_rows),
        "no_candidate_rows_read": len(no_candidates),
        "closed_no_candidate_rows": len(closed_no_candidates),
        "t_window_rows_read": len(t_window_rows),
        "replay_rows": len(replay_rows_),
        "rows_without_t_window": sum(1 for row in replay_rows_ if not row.get("window_type")),
        "rows_with_context_from_pending_t_window": sum(
            1 for row in replay_rows_ if row.get("herbie_context_status") == "context_attached_with_closeout_fact"
        ),
        "rows_without_pnl": sum(1 for row in replay_rows_ if safe_float(row.get("pnl_per_100")) is None),
        "skipped_not_no_candidate": len(closeout_rows) - len(no_candidates),
        "skipped_no_closeout": len(no_candidates) - len(closed_no_candidates),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 NO Strategy Replay",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. Uses risk=100 and snapshot price. Liquidity is not assumed unless available.",
        "",
        "## Summary",
        "",
        f"- Closed NO signals: **{summary.get('signals')}**",
        f"- Total PnL per risk=100: **{money(summary.get('total_pnl_per_100'))}**",
        f"- Avg PnL per signal: **{money(summary.get('avg_pnl_per_signal'))}**",
        f"- Outcomes: `{summary.get('by_outcome')}`",
        "",
        "## Data Quality",
        "",
    ]
    quality = summary.get("quality") if isinstance(summary.get("quality"), Mapping) else {}
    if quality:
        lines.extend(
            [
                f"- Closeout rows read: **{quality.get('closeout_rows_read')}**",
                f"- NO candidate rows read/closed: **{quality.get('no_candidate_rows_read')} / {quality.get('closed_no_candidate_rows')}**",
                f"- Skipped non-NO rows: **{quality.get('skipped_not_no_candidate')}**",
                f"- Skipped missing closeout: **{quality.get('skipped_no_closeout')}**",
                f"- T-window rows read: **{quality.get('t_window_rows_read')}**",
                f"- Replay rows without T-window: **{quality.get('rows_without_t_window')}**",
                f"- Context attached from pending T-window + closeout fact: **{quality.get('rows_with_context_from_pending_t_window')}**",
                f"- Replay rows without PnL: **{quality.get('rows_without_pnl')}**",
                "",
            ]
        )
    lines.extend(
        [
            "## Window / Regime",
            "",
            "| Window | Regime | Signals | Wins | Losses | PnL | Avg PnL | Avg Herbie bucket error |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in summary.get("by_window_regime") or []:
        lines.append(
            f"| {row.get('window_type')} | {row.get('regime')} | {row.get('signals')} | "
            f"{row.get('wins')} | {row.get('losses')} | {money(row.get('pnl'))} | "
            f"{money(row.get('avg_pnl_per_signal'))} | {row.get('avg_herbie_bucket_error')} |"
        )
    lines.extend(
        [
            "",
        "## Trades",
        "",
        "| Date | City | Bucket | NO entry | Outcome | PnL | Window | Regime |",
        "|---|---|---:|---:|---|---:|---|---|",
        ]
    )
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('local_date')} | {row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} | "
            f"{pct(row.get('entry_no_price'))} | {row.get('no_outcome')} | {money(row.get('pnl_per_100'))} | "
            f"{row.get('window_type') or 'n/a'} | {row.get('regime') or 'n/a'} |"
        )
    lines.extend(
        [
            "",
            "## Caveats",
            "",
            "- Entry price is the available shadow snapshot price, not guaranteed executable fill.",
            "- Liquidity is marked unknown unless order book/trade depth exists.",
            "- This is closer to reality than fantasy PnL, but still not a live execution backtest.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_no_strategy_replay(
    *,
    closeout_json: Path = CLOSEOUT_JSON,
    t_window_json: Path = T_WINDOW_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    closeout_payload = read_json(closeout_json, {})
    t_payload = read_json(t_window_json, {})
    closeout_rows = closeout_payload.get("rows") if isinstance(closeout_payload.get("rows"), list) else []
    t_rows = t_payload.get("rows") if isinstance(t_payload.get("rows"), list) else []
    rows = replay_rows(closeout_rows, t_windows=t_window_index(t_rows))
    summary = summarize(rows)
    summary["quality"] = build_quality_summary(
        closeout_rows=closeout_rows,
        t_window_rows=t_rows,
        replay_rows_=rows,
    )
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {"no_avoid_closeout": str(closeout_json), "t_window_scoreboard": str(t_window_json)},
        "summary": summary,
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_no_strategy_replay()
    summary = payload.get("summary") or {}
    print(
        "no_strategy_replay "
        f"signals={summary.get('signals')} "
        f"pnl={summary.get('total_pnl_per_100')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
