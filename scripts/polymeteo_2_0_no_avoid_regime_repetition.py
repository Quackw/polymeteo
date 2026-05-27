#!/usr/bin/env python3
"""NO/avoid closeout by T-window and regime.

This shadow-only report answers whether useful NO/avoid outcomes repeat in the
same timing/regime contexts across cities. It does not change live trading,
cards, sizing, or BUY/WAIT/NO strength.
"""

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
from scripts.polymeteo_2_0_no_strategy_replay import no_profit, safe_float, t_window_index  # noqa: E402


CLOSEOUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_closeout.json"
T_WINDOW_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_t_window_scoreboard.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_regime_repetition.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_regime_repetition.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def money(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    return f"${number:,.2f}"


def outcome_class(row: Mapping[str, Any]) -> str:
    action = str(row.get("action") or "")
    if action == "NO_candidate_shadow":
        outcome = str(row.get("no_outcome") or "")
        if outcome == "NO_win_real":
            return "beneficial"
        if outcome == "NO_lose":
            return "harmful"
        if outcome == "NO_neutral":
            return "neutral"
        return "pending"
    if action == "avoid_yes":
        effect = str(row.get("avoid_effect") or "")
        if effect == "saved":
            return "beneficial"
        if effect == "wrong":
            return "harmful"
        if effect == "neutral":
            return "neutral"
        return "pending"
    return "ignored"


def build_rows(
    closeout_rows: Sequence[Mapping[str, Any]],
    *,
    t_windows: Mapping[Tuple[str, str], Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for row in closeout_rows:
        action = str(row.get("action") or "")
        if action not in {"NO_candidate_shadow", "avoid_yes"}:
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
        bucket_error = (
            forecast_bucket - fact_bucket if forecast_bucket is not None and fact_bucket is not None else None
        )
        tmax_error = round(forecast_tmax - fact_max, 3) if forecast_tmax is not None and fact_max is not None else None
        if not t_context:
            context_status = "missing_t_window_context"
        elif "confirmed" in str(t_context.get("truth_finality") or "").lower():
            context_status = "confirmed_t_window"
        else:
            context_status = "context_attached_with_closeout_fact"

        no_pnl = None
        if action == "NO_candidate_shadow":
            no_pnl = no_profit(row.get("no_price"), str(row.get("no_outcome") or ""))

        rows.append(
            {
                "mode": "shadow_only",
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "bucket_c": row.get("bucket_c"),
                "action": action,
                "outcome_class": outcome_class(row),
                "no_outcome": row.get("no_outcome"),
                "avoid_effect": row.get("avoid_effect"),
                "entry_yes_price": row.get("market_probability"),
                "entry_no_price": row.get("no_price"),
                "no_pnl_per_100": no_pnl,
                "settlement_yes": row.get("settlement_yes"),
                "weather_fact_max_c": fact_max,
                "weather_fact_bucket_c": fact_bucket,
                "window_type": t_context.get("window_type"),
                "regime": t_context.get("regime"),
                "herbie_context_status": context_status,
                "herbie_context_truth_finality": t_context.get("truth_finality"),
                "herbie_model_group": t_context.get("model_group"),
                "herbie_cycle_utc": t_context.get("cycle_utc"),
                "herbie_forecast_tmax_c": forecast_tmax,
                "herbie_forecast_bucket_c": forecast_bucket,
                "herbie_tmax_error_c": tmax_error,
                "herbie_bucket_error": bucket_error,
                "short_reason": row.get("short_reason"),
                "polymarket_url": row.get("polymarket_url"),
            }
        )
    return rows


def _group_summary(rows: Sequence[Mapping[str, Any]], *, include_cities: bool = False) -> Dict[str, Any]:
    total = len(rows)
    beneficial = sum(1 for row in rows if row.get("outcome_class") == "beneficial")
    harmful = sum(1 for row in rows if row.get("outcome_class") == "harmful")
    neutral = sum(1 for row in rows if row.get("outcome_class") == "neutral")
    no_rows = [row for row in rows if row.get("action") == "NO_candidate_shadow"]
    avoid_rows = [row for row in rows if row.get("action") == "avoid_yes"]
    pnl = round(sum(safe_float(row.get("no_pnl_per_100")) or 0.0 for row in no_rows), 2)
    bucket_errors = [safe_float(row.get("herbie_bucket_error")) for row in rows]
    bucket_errors = [value for value in bucket_errors if value is not None]
    item: Dict[str, Any] = {
        "signals": total,
        "beneficial": beneficial,
        "harmful": harmful,
        "neutral": neutral,
        "beneficial_rate": round(beneficial / total, 3) if total else None,
        "harmful_rate": round(harmful / total, 3) if total else None,
        "no_signals": len(no_rows),
        "avoid_signals": len(avoid_rows),
        "no_pnl_per_100": pnl,
        "avg_herbie_bucket_error": round(sum(bucket_errors) / len(bucket_errors), 3) if bucket_errors else None,
    }
    if include_cities:
        by_city: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            icao = str(row.get("icao") or "")
            city = str(row.get("city") or icao)
            city_item = by_city.setdefault(
                icao,
                {"icao": icao, "city": city, "signals": 0, "beneficial": 0, "harmful": 0, "neutral": 0},
            )
            city_item["signals"] += 1
            if row.get("outcome_class") == "beneficial":
                city_item["beneficial"] += 1
            elif row.get("outcome_class") == "harmful":
                city_item["harmful"] += 1
            elif row.get("outcome_class") == "neutral":
                city_item["neutral"] += 1
        item["cities_count"] = len(by_city)
        item["cities"] = sorted(
            by_city.values(),
            key=lambda city: (-int(city["beneficial"]), int(city["harmful"]), str(city["icao"])),
        )
    return item


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    by_action = Counter(str(row.get("action") or "") for row in rows)
    by_outcome = Counter(str(row.get("outcome_class") or "") for row in rows)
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

    by_city = []
    for icao, group_rows in by_city_groups.items():
        item = _group_summary(group_rows)
        item["icao"] = icao
        item["city"] = group_rows[0].get("city") or icao
        by_city.append(item)

    by_window_regime = []
    for (window, regime), group_rows in by_window_regime_groups.items():
        item = _group_summary(group_rows, include_cities=True)
        item["window_type"] = window
        item["regime"] = regime
        by_window_regime.append(item)

    by_city_window_regime = []
    for (icao, window, regime), group_rows in by_city_window_regime_groups.items():
        item = _group_summary(group_rows)
        item["icao"] = icao
        item["city"] = group_rows[0].get("city") or icao
        item["window_type"] = window
        item["regime"] = regime
        by_city_window_regime.append(item)

    sorter = lambda item: (
        -int(item.get("beneficial") or 0),
        int(item.get("harmful") or 0),
        -int(item.get("signals") or 0),
        str(item.get("window_type") or ""),
        str(item.get("regime") or ""),
        str(item.get("icao") or ""),
    )
    return {
        "rows": len(rows),
        "by_action": dict(by_action),
        "by_outcome_class": dict(by_outcome),
        "by_date": dict(sorted(by_date.items())),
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
    lines = [
        "# Polymeteo 2.0 NO/Avoid Regime Repetition",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This report studies timing/regime repetition; it does not change trading.",
        "",
        "## Summary",
        "",
        f"- Closed rows with context: **{summary.get('rows')}**",
        f"- By action: `{summary.get('by_action')}`",
        f"- By outcome: `{summary.get('by_outcome_class')}`",
        f"- By date: `{summary.get('by_date')}`",
        f"- Rows without T-window: **{summary.get('rows_without_t_window')}**",
        f"- Pending T-window context attached through closeout fact: **{summary.get('rows_with_context_from_pending_t_window')}**",
        "",
        "## Repeating Window / Regime",
        "",
        "| Window | Regime | Cities | Signals | Beneficial | Harmful | Neutral | Beneficial rate | NO PnL | Avg Herbie bucket error |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summary.get("by_window_regime") or []:
        lines.append(
            f"| {row.get('window_type')} | {row.get('regime')} | {row.get('cities_count')} | "
            f"{row.get('signals')} | {row.get('beneficial')} | {row.get('harmful')} | {row.get('neutral')} | "
            f"{row.get('beneficial_rate')} | {money(row.get('no_pnl_per_100'))} | {row.get('avg_herbie_bucket_error')} |"
        )
    lines.extend(
        [
            "",
            "## City / Window / Regime",
            "",
            "| City | Window | Regime | Signals | Beneficial | Harmful | Neutral | NO PnL |",
            "|---|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for row in (summary.get("by_city_window_regime") or [])[:30]:
        lines.append(
            f"| {row.get('city')} / {row.get('icao')} | {row.get('window_type')} | {row.get('regime')} | "
            f"{row.get('signals')} | {row.get('beneficial')} | {row.get('harmful')} | {row.get('neutral')} | "
            f"{money(row.get('no_pnl_per_100'))} |"
        )
    lines.extend(
        [
            "",
            "## Caveats",
            "",
            "- `beneficial` means NO won for NO candidates or avoid_yes saved a bad YES.",
            "- Avoid rows do not have executable NO PnL here; NO PnL is shown only for NO candidates.",
            "- Rows use closeout facts; current-day/provisional rows remain excluded.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_no_avoid_regime_repetition(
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
    rows = build_rows(closeout_rows, t_windows=t_window_index(t_rows))
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "no_avoid_closeout": str(closeout_json),
            "t_window_scoreboard": str(t_window_json),
        },
        "summary": summarize(rows),
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_no_avoid_regime_repetition()
    summary = payload.get("summary") or {}
    print(
        "no_avoid_regime_repetition "
        f"rows={summary.get('rows')} "
        f"without_t_window={summary.get('rows_without_t_window')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
