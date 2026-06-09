#!/usr/bin/env python3
"""Shadow integration pass for external weather-bot ideas.

This script does not trade. It reads the current Polymeteo edge scoreboard and
replays three concepts in shadow mode:

* calibrated bucket edge > threshold,
* fractional Kelly sizing with tight caps,
* NO/avoid tail detection for overpriced buckets.
* touched-bucket and next-bucket YES ladder detection when weather breaks upward
  before market catches up.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from forecast.no_avoid_engine_v2 import classify_no_avoid_v2  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from trading.kelly_sizer import kelly_sizer  # noqa: E402
from trading.ladder_sizer import LadderLeg, build_ladder  # noqa: E402


EDGE_SCOREBOARD_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_edge_scoreboard.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_weatherbot_integration_shadow.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_weatherbot_integration_shadow.md"
LADDER_PARAMS = {
    "min_edge": 0.08,
    "max_legs": 5,
    "bankroll_usd": 1_000,
    "kelly_fraction": 0.25,
    "max_bankroll_fraction": 0.03,
    "min_stake_usd": 1,
}
LOWER_BUCKET_DEAD_FLAGS = {
    "contract_below_observed_max",
    "lte_breached_by_observed_max",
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


def _rows_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, dict)]
    return []


def _contract_key(row: Mapping[str, Any]) -> tuple[str, str]:
    return (str(row.get("icao") or ""), str(row.get("local_date") or ""))


def _bucket_key(value: Any) -> int | None:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def _market_price(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed > 1.0 and parsed <= 100.0:
        parsed /= 100.0
    if parsed < 0.0 or parsed > 1.0:
        return None
    return parsed


def _row_flags(row: Mapping[str, Any]) -> set[str]:
    raw = row.get("warning_flags") or row.get("risk_flags") or row.get("flags") or []
    if isinstance(raw, str):
        return {part.strip() for part in raw.replace(";", ",").split(",") if part.strip()}
    if isinstance(raw, Iterable) and not isinstance(raw, (bytes, dict)):
        return {str(part).strip() for part in raw if str(part).strip()}
    return set()


def group_by_contract(rows: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get("icao") and row.get("local_date"):
            groups[_contract_key(row)].append(dict(row))
    return groups


def ladder_inputs(rows: Iterable[Mapping[str, Any]]) -> tuple[dict[int, float], dict[int, float]]:
    bucket_probs: dict[int, float] = {}
    market_prices: dict[int, float] = {}
    for row in rows:
        bucket = _bucket_key(row.get("bucket_c"))
        model_prob = _market_price(row.get("weather_probability"))
        market_prob = _market_price(row.get("market_probability"))
        if bucket is None:
            continue
        if model_prob is not None:
            bucket_probs[bucket] = model_prob
        if market_prob is not None:
            market_prices[bucket] = market_prob
    return bucket_probs, market_prices


def leg_to_dict(leg: LadderLeg) -> dict[str, Any]:
    return {
        "bucket_c": leg.bucket_c,
        "side": leg.side,
        "model_probability": leg.model_probability,
        "market_price": leg.market_price,
        "edge_pp": round(leg.edge * 100.0, 2),
        "stake_usd": leg.stake_usd,
        "kelly_fraction": leg.kelly_fraction,
        "label": leg.label,
    }


def yes_breakout_leg_to_dict(decision: Any) -> dict[str, Any]:
    size = kelly_sizer(
        decision.model_probability,
        decision.market_probability,
        params=LADDER_PARAMS,
    )
    label = "next_bucket_breakout" if decision.action == "YES_next_bucket_breakout" else "hot_breakout"
    return {
        "bucket_c": decision.bucket_c,
        "side": "YES",
        "model_probability": decision.model_probability,
        "market_price": decision.market_probability,
        "edge_pp": decision.edge_pp,
        "stake_usd": size.stake_usd,
        "kelly_fraction": size.capped_fraction,
        "label": label,
        "sizing_status": size.status,
    }


def build_shadow_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_contract = group_by_contract(rows)
    output_rows: list[dict[str, Any]] = []
    for (icao, local_date), contract_rows in sorted(by_contract.items()):
        bucket_probs, market_prices = ladder_inputs(contract_rows)
        ladder = build_ladder(
            bucket_probs,
            market_prices,
            params=LADDER_PARAMS,
        )
        city = str(contract_rows[0].get("city") or icao)
        for row in contract_rows:
            decision = classify_no_avoid_v2(row)
            if decision.action == "watch_only" and not any(leg.bucket_c == _bucket_key(row.get("bucket_c")) for leg in ladder.legs):
                continue
            row_legs = [leg_to_dict(leg) for leg in ladder.legs if leg.bucket_c == _bucket_key(row.get("bucket_c"))]
            if _row_flags(row) & LOWER_BUCKET_DEAD_FLAGS:
                row_legs = [leg for leg in row_legs if leg.get("side") != "YES"]
            if decision.reason in {
                "bucket_already_touched_blocks_tail_no",
                "bucket_already_touched_but_yes_price_not_tradable",
            }:
                row_legs = []
            if decision.action in {"YES_ladder_hot", "YES_next_bucket_breakout"}:
                row_legs = [yes_breakout_leg_to_dict(decision)]
            if decision.action == "watch_only" and not row_legs:
                continue
            output_rows.append(
                {
                    "mode": "shadow_only",
                    "icao": icao,
                    "city": city,
                    "local_date": local_date,
                    "bucket_c": _bucket_key(row.get("bucket_c")),
                    "market_label": row.get("market_label"),
                    "truth_finality": row.get("truth_finality"),
                    "day_state": row.get("day_state"),
                    "source_quality_grade": row.get("source_quality_grade"),
                    "observed_max_c": row.get("observed_max_c"),
                    "forecast_tmax_c": row.get("forecast_tmax_c"),
                    "mean_true_tmax_c": row.get("mean_true_tmax_c"),
                    "model_probability": decision.model_probability,
                    "market_probability": decision.market_probability,
                    "v2_action": decision.action,
                    "side": decision.side,
                    "edge_pp": decision.edge_pp,
                    "confidence": decision.confidence,
                    "reason": decision.reason,
                    "flags": list(decision.flags),
                    "ladder_shape": ladder.distribution_shape,
                    "ladder_status": ladder.status,
                    "ladder_legs": row_legs,
                    "polymarket_url": row.get("polymarket_url"),
                }
            )
    return output_rows


def summarize(rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    action_counts = Counter(str(row.get("v2_action")) for row in rows)
    side_counts = Counter(str(row.get("side")) for row in rows)
    city_actions: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        city_actions[str(row.get("city") or row.get("icao"))][str(row.get("v2_action"))] += 1
    top_cities = [
        {"city": city, "actions": dict(counter)}
        for city, counter in sorted(city_actions.items(), key=lambda item: sum(item[1].values()), reverse=True)[:10]
    ]
    return {
        "shadow_rows": len(rows),
        "action_counts": dict(action_counts),
        "side_counts": dict(side_counts),
        "top_cities": top_cities,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary", {})
    rows = payload.get("rows", [])
    lines = [
        "# Polymeteo 2.0 Weatherbot Ideas Shadow Integration",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "This is shadow-only: no live orders, no live decision-strength changes.",
        "",
        "## Summary",
        "",
        f"- Shadow rows: **{summary.get('shadow_rows', 0)}**",
        f"- Actions: `{summary.get('action_counts', {})}`",
        f"- Sides: `{summary.get('side_counts', {})}`",
        "",
        "## Top Rows",
        "",
        "| City | Date | Bucket | Action | Side | Edge | Reason |",
        "|---|---:|---:|---|---|---:|---|",
    ]
    for row in rows[:30]:
        edge = row.get("edge_pp")
        edge_text = "n/a" if edge is None else f"{float(edge):.1f}pp"
        lines.append(
            f"| {row.get('city')} | {row.get('local_date')} | {row.get('bucket_c')} | "
            f"{row.get('v2_action')} | {row.get('side')} | {edge_text} | {row.get('reason')} |"
        )
    return "\n".join(lines) + "\n"


def build_payload(*, source_path: Path = EDGE_SCOREBOARD_JSON) -> dict[str, Any]:
    source_payload = read_json(source_path, {})
    source_rows = _rows_from_payload(source_payload)
    rows = build_shadow_rows(source_rows)
    return {
        "schema_version": "1.0",
        "mode": "shadow_only",
        "generated_at_utc": now_utc(),
        "source_path": str(source_path),
        "summary": summarize(rows),
        "rows": rows,
    }


def run_weatherbot_integration(*, source_path: Path = EDGE_SCOREBOARD_JSON) -> dict[str, Any]:
    payload = build_payload(source_path=source_path)
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_weatherbot_integration()
    print(
        "weatherbot_integration "
        f"rows={payload['summary']['shadow_rows']} "
        f"json={OUTPUT_JSON} md={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
