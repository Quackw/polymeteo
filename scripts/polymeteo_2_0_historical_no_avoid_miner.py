#!/usr/bin/env python3
"""Mine synthetic historical NO/avoid candidates from old snapshots.

This is a shadow-only backfill layer. It reconstructs candidate opportunities
from historical market/weather snapshots and confirmed closeout facts, but does
not append to the live NO/avoid ledger and does not affect live BUY/WAIT/NO.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.strategy_row_normalization import normalize_icao, normalize_local_date, round_half_up  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from scripts.polymeteo_2_0_edge_shadow import parse_market_label  # noqa: E402
from scripts.polymeteo_2_0_no_avoid_closeout import closeout_index, is_closeout_final  # noqa: E402
from scripts.polymeteo_2_0_no_strategy_replay import no_profit, safe_float, t_window_index  # noqa: E402


SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
SOURCE_CLOSEOUT_JSONL = BASE_DIR / "data" / "source_closeout_audit.jsonl"
T_WINDOW_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_t_window_scoreboard.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_no_avoid_miner.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_no_avoid_miner.md"

MIN_MARKET_PROBABILITY = 0.08
NO_MARKET_PROBABILITY = 0.20
HIGH_MARKET_PROBABILITY = 0.35
MAX_ROWS_IN_JSON = 3000
SYNTHETIC_NO_PRICE_FLOOR = 0.05

LOCKED_DAY_STATES = {
    "AFTERNOON_BUILD",
    "CLOSEOUT",
    "FADING",
    "PAST_PEAK",
    "PEAK_LOCKED",
    "POST_PEAK",
    "STALLING",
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


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def normalize_probability(value: Any) -> Optional[float]:
    number = safe_float(value)
    if number is None:
        return None
    if abs(number) > 1.0:
        number /= 100.0
    return max(0.0, min(1.0, number))


def _dict(row: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    value = row.get(key)
    return value if isinstance(value, Mapping) else {}


def market(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return _dict(row, "market")


def observed(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return _dict(row, "observed")


def signals(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return _dict(row, "signals")


def weather_core(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return _dict(row, "weather_core")


def snapshot_paths(snapshot_dir: Path, *, start_date: Optional[str], end_date: Optional[str]) -> List[Path]:
    paths = sorted(snapshot_dir.glob("*.jsonl"))
    if start_date:
        paths = [path for path in paths if path.stem >= start_date]
    if end_date:
        paths = [path for path in paths if path.stem <= end_date]
    return paths


def round_bucket(value: Any) -> Optional[int]:
    return round_half_up(value)


def first_float(*values: Any) -> Optional[float]:
    for value in values:
        parsed = safe_float(value)
        if parsed is not None:
            return parsed
    return None


def core_center_bucket(row: Mapping[str, Any]) -> Optional[int]:
    core = weather_core(row)
    return round_bucket(
        first_float(
            core.get("corrected_forecast_bucket"),
            core.get("forecast_bucket"),
            core.get("scenario_center_bucket"),
            core.get("corrected_forecast_max_c"),
            core.get("forecast_max_c"),
            core.get("scenario_center_c"),
        )
    )


def core_center_temp(row: Mapping[str, Any]) -> Optional[float]:
    core = weather_core(row)
    return first_float(
        core.get("corrected_forecast_max_c"),
        core.get("forecast_max_c"),
        core.get("scenario_center_c"),
        core.get("model_avg_c"),
    )


def day_state(row: Mapping[str, Any]) -> str:
    return str(signals(row).get("day_state") or weather_core(row).get("day_state") or "").upper()


def boundary_risk(row: Mapping[str, Any]) -> str:
    return str(signals(row).get("boundary_risk_status") or weather_core(row).get("boundary_risk_status") or "").lower()


def anti_upper_guard(row: Mapping[str, Any]) -> bool:
    return bool(signals(row).get("anti_upper_neighbor_guard_active"))


def contract_yes_resolved(*, day_max_c: float, operator: str, bucket_c: float) -> bool:
    if operator == "gte":
        return float(day_max_c) >= float(bucket_c)
    if operator == "lte":
        return float(day_max_c) <= float(bucket_c)
    return round_half_up(day_max_c) == round_half_up(bucket_c)


def candidate_reasons(
    row: Mapping[str, Any],
    *,
    operator: str,
    bucket_c: int,
) -> Tuple[List[str], float]:
    reasons: List[str] = []
    score = 0.0
    center_bucket = core_center_bucket(row)
    center_temp = core_center_temp(row)
    day_max_bucket = round_bucket(observed(row).get("day_max"))
    state = day_state(row)
    risk = boundary_risk(row)

    if center_bucket is not None:
        if operator in {"exact", "gte"} and bucket_c - center_bucket >= 1:
            gap = bucket_c - center_bucket
            reasons.append(f"bucket_above_weather_core_by_{gap}")
            score += 2.0 + min(gap, 4) * 0.75
        elif operator == "exact" and center_bucket - bucket_c >= 2 and day_max_bucket is not None and day_max_bucket > bucket_c:
            reasons.append("contract_below_already_printed_bucket")
            score += 3.0

    if center_temp is not None and operator in {"exact", "gte"} and bucket_c - center_temp >= 0.75:
        reasons.append("bucket_above_core_temperature")
        score += 1.0

    if day_max_bucket is not None and operator in {"exact", "gte"} and bucket_c - day_max_bucket >= 1:
        if state in LOCKED_DAY_STATES:
            reasons.append(f"upper_bucket_after_{state.lower()}")
            score += 2.5
        elif risk in {"high", "medium"}:
            reasons.append(f"upper_bucket_with_{risk}_boundary_risk")
            score += 1.5

    if anti_upper_guard(row):
        reasons.append("anti_upper_neighbor_guard_active")
        score += 2.0

    divergence = str(
        observed(row).get("temperature_source_divergence_status")
        or weather_core(row).get("source_agreement", {}).get("divergence_status")
        or ""
    ).lower()
    if divergence and divergence not in {"aligned", "usable"}:
        reasons.append(f"source_divergence_{divergence}")
        score += 0.75

    return reasons, score


def mine_snapshot_candidates(
    snapshot: Mapping[str, Any],
    *,
    closeout: Mapping[str, Any],
    min_market_probability: float = MIN_MARKET_PROBABILITY,
    no_market_probability: float = NO_MARKET_PROBABILITY,
) -> List[Dict[str, Any]]:
    if not closeout or not is_closeout_final(closeout):
        return []
    day_max = safe_float(closeout.get("day_max"))
    if day_max is None:
        return []
    odds = market(snapshot).get("odds")
    if not isinstance(odds, Mapping):
        return []

    rows: List[Dict[str, Any]] = []
    icao = normalize_icao(snapshot)
    local_date = normalize_local_date(snapshot)
    city = snapshot.get("city") or icao
    for label, raw_probability in odds.items():
        market_probability = normalize_probability(raw_probability)
        if market_probability is None or market_probability < min_market_probability:
            continue
        parsed = parse_market_label(str(label))
        if parsed is None:
            continue
        operator, bucket_value = parsed
        bucket = round_bucket(bucket_value)
        if bucket is None:
            continue
        reasons, weather_gap_score = candidate_reasons(snapshot, operator=operator, bucket_c=bucket)
        if not reasons:
            continue
        settlement_yes = contract_yes_resolved(day_max_c=day_max, operator=operator, bucket_c=bucket)
        action = "NO_candidate_shadow" if market_probability >= no_market_probability and weather_gap_score >= 2.5 else "avoid_yes"
        no_price = round(max(0.0, min(1.0, 1.0 - market_probability)), 4)
        no_outcome = None
        avoid_effect = None
        pnl = None
        raw_pnl = None
        effective_no_price = None
        if action == "NO_candidate_shadow":
            no_outcome = "NO_lose" if settlement_yes else "NO_win_real"
            raw_pnl = no_profit(no_price, no_outcome)
            effective_no_price = round(max(no_price, SYNTHETIC_NO_PRICE_FLOOR), 4)
            pnl = no_profit(effective_no_price, no_outcome)
        else:
            avoid_effect = "wrong" if settlement_yes else "saved"

        rows.append(
            {
                "mode": "shadow_only",
                "synthetic_backfill": True,
                "candidate_source": "historical_no_avoid_miner",
                "entry_price_source": "historical_snapshot_mid",
                "liquidity_model": "unknown_liquidity_synthetic_backfill",
                "timestamp_utc": snapshot.get("timestamp_utc"),
                "local_time": snapshot.get("local_time"),
                "icao": icao,
                "city": city,
                "local_date": local_date,
                "market_label": str(label),
                "operator": operator,
                "bucket_c": bucket,
                "action": action,
                "market_probability": round(market_probability, 4),
                "no_price": no_price,
                "effective_no_price": effective_no_price,
                "synthetic_no_price_floor": SYNTHETIC_NO_PRICE_FLOOR if action == "NO_candidate_shadow" else None,
                "synthetic_opportunity_score": round(weather_gap_score + market_probability, 3),
                "synthetic_reason_codes": reasons,
                "short_reason": "; ".join(reasons[:3]),
                "settlement_yes": settlement_yes,
                "weather_fact_max_c": day_max,
                "weather_fact_bucket_c": round_bucket(day_max),
                "no_outcome": no_outcome,
                "avoid_effect": avoid_effect,
                "raw_pnl_per_100": raw_pnl,
                "pnl_per_100": pnl,
                "weather_core_center_bucket_c": core_center_bucket(snapshot),
                "weather_core_center_tmax_c": core_center_temp(snapshot),
                "observed_day_max_c": safe_float(observed(snapshot).get("day_max")),
                "snapshot_day_state": day_state(snapshot),
                "snapshot_boundary_risk": boundary_risk(snapshot),
                "anti_upper_neighbor_guard_active": anti_upper_guard(snapshot),
                "polymarket_url": market(snapshot).get("polymarket_url"),
            }
        )
    return rows


def candidate_key(row: Mapping[str, Any]) -> Tuple[str, str, str, str]:
    return (
        str(row.get("icao") or ""),
        str(row.get("local_date") or ""),
        str(row.get("operator") or ""),
        str(row.get("bucket_c") or ""),
    )


def select_best_candidates(rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str, str, str], List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[candidate_key(row)].append(row)

    selected: List[Dict[str, Any]] = []
    for key, values in grouped.items():
        ordered = sorted(
            values,
            key=lambda row: (
                1 if row.get("action") == "NO_candidate_shadow" else 0,
                safe_float(row.get("synthetic_opportunity_score")) or 0.0,
                safe_float(row.get("market_probability")) or 0.0,
                str(row.get("timestamp_utc") or ""),
            ),
            reverse=True,
        )
        first_seen = min(str(row.get("timestamp_utc") or "") for row in values if row.get("timestamp_utc"))
        last_seen = max(str(row.get("timestamp_utc") or "") for row in values if row.get("timestamp_utc"))
        item = dict(ordered[0])
        item["candidate_key"] = "|".join(key)
        item["first_seen_at_utc"] = first_seen
        item["last_seen_at_utc"] = last_seen
        item["seen_count"] = len(values)
        selected.append(item)
    return sorted(
        selected,
        key=lambda row: (
            str(row.get("local_date") or ""),
            str(row.get("icao") or ""),
            str(row.get("action") or ""),
            float(row.get("bucket_c") or 0),
        ),
    )


def attach_t_window_context(
    rows: Sequence[Mapping[str, Any]],
    *,
    t_windows: Mapping[Tuple[str, str], Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    output: List[Dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        context = t_windows.get((normalize_icao(row), normalize_local_date(row))) or {}
        forecast_tmax = safe_float(context.get("forecast_tmax_c"))
        forecast_bucket = round_bucket(context.get("raw_top_bucket_c"))
        if forecast_bucket is None:
            forecast_bucket = round_bucket(forecast_tmax)
        fact_max = safe_float(row.get("weather_fact_max_c"))
        fact_bucket = round_bucket(row.get("weather_fact_bucket_c"))
        item.update(
            {
                "window_type": context.get("window_type"),
                "regime": context.get("regime"),
                "herbie_context_status": (
                    "missing_t_window_context"
                    if not context
                    else "confirmed_t_window"
                    if "confirmed" in str(context.get("truth_finality") or "").lower()
                    else "context_attached_with_closeout_fact"
                ),
                "herbie_context_truth_finality": context.get("truth_finality"),
                "herbie_model_group": context.get("model_group"),
                "herbie_cycle_utc": context.get("cycle_utc"),
                "herbie_forecast_tmax_c": forecast_tmax,
                "herbie_forecast_bucket_c": forecast_bucket,
                "herbie_tmax_error_c": (
                    round(forecast_tmax - fact_max, 3) if forecast_tmax is not None and fact_max is not None else None
                ),
                "herbie_bucket_error": (
                    forecast_bucket - fact_bucket
                    if forecast_bucket is not None and fact_bucket is not None
                    else None
                ),
            }
        )
        output.append(item)
    return output


def outcome_class(row: Mapping[str, Any]) -> str:
    if row.get("action") == "NO_candidate_shadow":
        return "beneficial" if row.get("no_outcome") == "NO_win_real" else "harmful"
    if row.get("action") == "avoid_yes":
        return "beneficial" if row.get("avoid_effect") == "saved" else "harmful"
    return "ignored"


def _aggregate(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    total = len(rows)
    beneficial = sum(1 for row in rows if outcome_class(row) == "beneficial")
    harmful = sum(1 for row in rows if outcome_class(row) == "harmful")
    no_rows = [row for row in rows if row.get("action") == "NO_candidate_shadow"]
    pnl = round(sum(safe_float(row.get("pnl_per_100")) or 0.0 for row in no_rows), 2)
    return {
        "signals": total,
        "beneficial": beneficial,
        "harmful": harmful,
        "beneficial_rate": round(beneficial / total, 3) if total else None,
        "no_signals": len(no_rows),
        "avoid_signals": total - len(no_rows),
        "no_pnl_per_100": pnl,
    }


def summarize(rows: Sequence[Mapping[str, Any]], *, raw_rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    by_action = Counter(str(row.get("action") or "") for row in rows)
    by_no = Counter(str(row.get("no_outcome") or "") for row in rows if row.get("no_outcome"))
    by_avoid = Counter(str(row.get("avoid_effect") or "") for row in rows if row.get("avoid_effect"))
    by_date = Counter(str(row.get("local_date") or "") for row in rows)
    by_city_groups: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    by_window_regime_groups: Dict[Tuple[str, str], List[Mapping[str, Any]]] = defaultdict(list)
    by_city_window_regime_groups: Dict[Tuple[str, str, str], List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        icao = str(row.get("icao") or "")
        window = str(row.get("window_type") or "unknown")
        regime = str(row.get("regime") or "unknown")
        by_city_groups[icao].append(row)
        by_window_regime_groups[(window, regime)].append(row)
        by_city_window_regime_groups[(icao, window, regime)].append(row)

    def with_key(base: Dict[str, Any], **extra: Any) -> Dict[str, Any]:
        item = dict(base)
        item.update(extra)
        return item

    by_city = [
        with_key(_aggregate(group), icao=icao, city=group[0].get("city") or icao)
        for icao, group in by_city_groups.items()
    ]
    by_window_regime = [
        with_key(_aggregate(group), window_type=window, regime=regime, cities_count=len({row.get("icao") for row in group}))
        for (window, regime), group in by_window_regime_groups.items()
    ]
    by_city_window_regime = [
        with_key(_aggregate(group), icao=icao, city=group[0].get("city") or icao, window_type=window, regime=regime)
        for (icao, window, regime), group in by_city_window_regime_groups.items()
    ]
    sorter = lambda item: (
        -int(item.get("beneficial") or 0),
        int(item.get("harmful") or 0),
        -int(item.get("signals") or 0),
        str(item.get("window_type") or ""),
        str(item.get("regime") or ""),
        str(item.get("icao") or ""),
    )
    return {
        "raw_candidate_snapshots": len(raw_rows),
        "synthetic_contracts": len(rows),
        "by_action": dict(by_action),
        "by_no_outcome": dict(by_no),
        "by_avoid_effect": dict(by_avoid),
        "by_date": dict(sorted(by_date.items())),
        "overall": _aggregate(rows),
        "rows_without_t_window": sum(1 for row in rows if not row.get("window_type")),
        "rows_with_context_from_pending_t_window": sum(
            1 for row in rows if row.get("herbie_context_status") == "context_attached_with_closeout_fact"
        ),
        "by_city": sorted(by_city, key=sorter),
        "by_window_regime": sorted(by_window_regime, key=sorter),
        "by_city_window_regime": sorted(by_city_window_regime, key=sorter),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    overall = summary.get("overall") if isinstance(summary.get("overall"), Mapping) else {}
    lines = [
        "# Polymeteo 2.0 Historical NO/Avoid Miner",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only synthetic backfill**. This report does not write into the live candidate ledger and does not change trading.",
        "",
        "## Summary",
        "",
        f"- Raw candidate snapshots: **{summary.get('raw_candidate_snapshots')}**",
        f"- Synthetic unique contracts: **{summary.get('synthetic_contracts')}**",
        f"- By action: `{summary.get('by_action')}`",
        f"- NO outcomes: `{summary.get('by_no_outcome')}`",
        f"- avoid effects: `{summary.get('by_avoid_effect')}`",
        f"- Overall beneficial/harmful: **{overall.get('beneficial')} / {overall.get('harmful')}** "
        f"(rate `{overall.get('beneficial_rate')}`)",
        f"- Synthetic NO PnL risk=100: **${float(overall.get('no_pnl_per_100') or 0.0):,.2f}**",
        f"- Synthetic NO price floor for PnL: **{SYNTHETIC_NO_PRICE_FLOOR:.0%}**",
        f"- Rows without T-window: **{summary.get('rows_without_t_window')}**",
        "",
        "## Repeating Window / Regime",
        "",
        "| Window | Regime | Cities | Signals | Beneficial | Harmful | Rate | NO PnL |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summary.get("by_window_regime") or []:
        lines.append(
            f"| {row.get('window_type')} | {row.get('regime')} | {row.get('cities_count')} | "
            f"{row.get('signals')} | {row.get('beneficial')} | {row.get('harmful')} | "
            f"{row.get('beneficial_rate')} | ${float(row.get('no_pnl_per_100') or 0.0):,.2f} |"
        )
    lines.extend(
        [
            "",
            "## City / Window / Regime",
            "",
            "| City | Window | Regime | Signals | Beneficial | Harmful | NO PnL |",
            "|---|---|---|---:|---:|---:|---:|",
        ]
    )
    for row in (summary.get("by_city_window_regime") or [])[:40]:
        lines.append(
            f"| {row.get('city')} / {row.get('icao')} | {row.get('window_type')} | {row.get('regime')} | "
            f"{row.get('signals')} | {row.get('beneficial')} | {row.get('harmful')} | "
            f"${float(row.get('no_pnl_per_100') or 0.0):,.2f} |"
        )
    lines.extend(
        [
            "",
            "## Caveats",
            "",
            "- These rows are reconstructed from historical snapshots, not live-clicked signals.",
            "- Entry price is snapshot midpoint/implied probability; liquidity is unknown, and NO PnL uses a conservative price floor.",
            "- Use this to find repeatable regimes and candidate strategy branches, not as executable PnL proof.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_historical_no_avoid_miner(
    *,
    snapshot_dir: Path = SNAPSHOT_DIR,
    source_closeout_jsonl: Path = SOURCE_CLOSEOUT_JSONL,
    t_window_json: Path = T_WINDOW_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    max_rows_in_json: int = MAX_ROWS_IN_JSON,
) -> Dict[str, Any]:
    closeouts = closeout_index(read_jsonl(source_closeout_jsonl))
    t_payload = read_json(t_window_json, {})
    t_rows = t_payload.get("rows") if isinstance(t_payload.get("rows"), list) else []
    t_windows = t_window_index(t_rows)
    raw_rows: List[Dict[str, Any]] = []
    paths = snapshot_paths(snapshot_dir, start_date=start_date, end_date=end_date)
    for path in paths:
        for snapshot in read_jsonl(path):
            key = (normalize_icao(snapshot), normalize_local_date(snapshot))
            closeout = closeouts.get(key)
            if not closeout or not is_closeout_final(closeout):
                continue
            raw_rows.extend(mine_snapshot_candidates(snapshot, closeout=closeout))

    selected = attach_t_window_context(select_best_candidates(raw_rows), t_windows=t_windows)
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "snapshot_dir": str(snapshot_dir),
            "snapshot_files": len(paths),
            "source_closeout_audit": str(source_closeout_jsonl),
            "t_window_scoreboard": str(t_window_json),
            "start_date": start_date,
            "end_date": end_date,
        },
        "summary": summarize(selected, raw_rows=raw_rows),
        "rows": selected[:max_rows_in_json],
        "raw_rows_retained": min(len(selected), max_rows_in_json),
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=SNAPSHOT_DIR)
    parser.add_argument("--source-closeout-jsonl", type=Path, default=SOURCE_CLOSEOUT_JSONL)
    parser.add_argument("--t-window-json", type=Path, default=T_WINDOW_JSON)
    parser.add_argument("--json", type=Path, default=OUTPUT_JSON)
    parser.add_argument("--md", type=Path, default=OUTPUT_MD)
    parser.add_argument("--start-date", default=None)
    parser.add_argument("--end-date", default=None)
    args = parser.parse_args()
    payload = run_historical_no_avoid_miner(
        snapshot_dir=args.snapshot_dir,
        source_closeout_jsonl=args.source_closeout_jsonl,
        t_window_json=args.t_window_json,
        output_json=args.json,
        output_md=args.md,
        start_date=args.start_date,
        end_date=args.end_date,
    )
    summary = payload.get("summary") or {}
    print(
        "historical_no_avoid_miner "
        f"raw={summary.get('raw_candidate_snapshots')} "
        f"contracts={summary.get('synthetic_contracts')} "
        f"report={args.md}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
