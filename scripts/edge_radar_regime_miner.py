#!/usr/bin/env python3
"""Mine city/regime pockets inside EDGE RADAR strategies.

The broad cheap-tail and boundary strategies are too noisy to promote as a
whole. This miner deduplicates historical rows by contract and splits them into
regimes so we can find pockets worth shadow-priority review.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.edge_radar_historical_strategy_lab import (  # noqa: E402
    closeout_key,
    closeout_map_from_no_avoid,
    edge_to_pp,
    iter_jsonl,
    probability,
    read_json,
    safe_float,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
DRY_RUN_FEATURE_LOG = BASE_DIR / "data" / "dry_run_feature_log.jsonl"
NO_AVOID_CLOSEOUT_JSON = ANALYSIS_DIR / "polymeteo_2_0_no_avoid_closeout.json"
OUTPUT_JSON = ANALYSIS_DIR / "edge_radar_regime_miner.json"
OUTPUT_MD = ANALYSIS_DIR / "edge_radar_regime_miner.md"
OUTPUT_CSV = ANALYSIS_DIR / "edge_radar_regime_miner.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def edge_band(edge_pp: Optional[float]) -> str:
    if edge_pp is None:
        return "edge_unknown"
    if edge_pp <= -80:
        return "edge_le_-80pp"
    if edge_pp <= -60:
        return "edge_-80_to_-60pp"
    if edge_pp <= -40:
        return "edge_-60_to_-40pp"
    if edge_pp <= -20:
        return "edge_-40_to_-20pp"
    return "edge_gt_-20pp"


def market_prob_band(market_prob: Optional[float]) -> str:
    if market_prob is None:
        return "market_unknown"
    if market_prob >= 0.95:
        return "market_95_100"
    if market_prob >= 0.85:
        return "market_85_95"
    if market_prob >= 0.70:
        return "market_70_85"
    if market_prob >= 0.55:
        return "market_55_70"
    return "market_lt_55"


def boundary_band(boundary_margin_c: Optional[float]) -> str:
    if boundary_margin_c is None:
        return "boundary_unknown"
    margin = abs(boundary_margin_c)
    if margin <= 0.25:
        return "boundary_abs_le_0.25c"
    if margin <= 0.60:
        return "boundary_abs_0.25_0.60c"
    if margin <= 1.00:
        return "boundary_abs_0.60_1.00c"
    return "boundary_abs_gt_1.00c"


def confidence_band(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        text = str(value or "").lower()
        if "high" in text:
            return "confidence_high"
        if "medium" in text:
            return "confidence_medium"
        if "low" in text:
            return "confidence_low"
        return "confidence_unknown"
    if parsed >= 70:
        return "confidence_high"
    if parsed >= 50:
        return "confidence_medium"
    return "confidence_low"


def is_cheap_tail_no(row: Mapping[str, Any]) -> bool:
    edge_pp = edge_to_pp(row.get("edge_pct"))
    market_prob = probability(row.get("market_prob"))
    return bool(edge_pp is not None and edge_pp <= -40.0 and market_prob is not None and 0.45 <= market_prob <= 0.99)


def is_boundary_rounding_trap(row: Mapping[str, Any]) -> bool:
    edge_pp = edge_to_pp(row.get("edge_pct"))
    margin = safe_float(row.get("boundary_margin_c"))
    bucket = str(row.get("boundary_bucket") or "").lower()
    return bool(
        edge_pp is not None
        and edge_pp <= -20.0
        and margin is not None
        and abs(margin) <= 0.60
        and "boundary" in bucket
    )


def recommendation(*, strategy: str, closed: int, unique: int, win_rate: Optional[float]) -> str:
    if closed >= 25 and win_rate is not None and win_rate >= 0.65:
        return "promotion_review_candidate"
    if closed >= 8 and win_rate is not None and win_rate >= 0.70:
        return "shadow_priority"
    if closed >= 5 and win_rate is not None and win_rate >= 0.75:
        return "shadow_watchlist"
    if closed >= 8 and win_rate is not None and win_rate <= 0.45:
        return "reject_or_tighten"
    if unique >= 20 and closed < 8:
        return "needs_closeout"
    if closed > 0:
        return "collect_more"
    return "unproven"


def outcome_from_closeout(
    contract_key: Optional[tuple[str, str, float]],
    closeouts: Mapping[tuple[str, str, float], Mapping[str, Any]],
) -> str:
    if contract_key is None:
        return "missing_key"
    closeout = closeouts.get(contract_key)
    if not closeout:
        return "unjoined"
    return str(closeout.get("outcome") or "unjoined")


def regime_keys_for_row(row: Mapping[str, Any], strategy: str) -> list[tuple[Any, ...]]:
    icao = str(row.get("icao") or "").upper() or "UNKNOWN"
    city = str(row.get("city") or icao)
    edge = edge_band(edge_to_pp(row.get("edge_pct")))
    market = market_prob_band(probability(row.get("market_prob")))
    boundary = boundary_band(safe_float(row.get("boundary_margin_c")))
    confidence = confidence_band(row.get("confidence"))
    return [
        (strategy, "city", icao, city, "all_edges", "all_markets", "all_boundaries", "all_confidence"),
        (strategy, "city_edge_market", icao, city, edge, market, "all_boundaries", "all_confidence"),
        (strategy, "city_boundary_market", icao, city, "all_edges", market, boundary, "all_confidence"),
        (strategy, "global_edge_market", "ALL", "ALL", edge, market, "all_boundaries", "all_confidence"),
        (strategy, "city_confidence_edge", icao, city, edge, "all_markets", "all_boundaries", confidence),
    ]


def mine_regimes(
    rows: Iterable[Mapping[str, Any]],
    closeouts: Mapping[tuple[str, str, float], Mapping[str, Any]],
) -> dict[str, Any]:
    raw_rows = 0
    strategy_raw = Counter()
    regimes: dict[tuple[Any, ...], dict[str, Any]] = {}
    contracts_by_regime: dict[tuple[Any, ...], dict[tuple[str, str, float], str]] = defaultdict(dict)

    for row in rows:
        raw_rows += 1
        strategies: list[str] = []
        if is_cheap_tail_no(row):
            strategies.append("cheap_tail_NO")
        if is_boundary_rounding_trap(row):
            strategies.append("boundary_rounding_trap")
        if not strategies:
            continue
        contract_key = closeout_key(row)
        outcome = outcome_from_closeout(contract_key, closeouts)
        for strategy in strategies:
            strategy_raw[strategy] += 1
            for regime_key in regime_keys_for_row(row, strategy):
                meta = regimes.setdefault(
                    regime_key,
                    {
                        "strategy": regime_key[0],
                        "scope": regime_key[1],
                        "icao": regime_key[2],
                        "city": regime_key[3],
                        "edge_band": regime_key[4],
                        "market_prob_band": regime_key[5],
                        "boundary_band": regime_key[6],
                        "confidence_band": regime_key[7],
                        "raw_rows": 0,
                    },
                )
                meta["raw_rows"] += 1
                if contract_key is not None:
                    contracts_by_regime[regime_key].setdefault(contract_key, outcome)

    output_rows: list[dict[str, Any]] = []
    by_recommendation = Counter()
    for regime_key, meta in regimes.items():
        outcomes = Counter(contracts_by_regime.get(regime_key, {}).values())
        wins = outcomes.get("NO_win_real", 0)
        losses = outcomes.get("NO_lose", 0)
        closed = wins + losses
        unique = len(contracts_by_regime.get(regime_key, {}))
        win_rate = round(wins / closed, 4) if closed else None
        action = recommendation(
            strategy=str(meta["strategy"]),
            closed=closed,
            unique=unique,
            win_rate=win_rate,
        )
        by_recommendation[action] += 1
        output_rows.append(
            {
                **meta,
                "unique_contracts": unique,
                "closed": closed,
                "wins": wins,
                "losses": losses,
                "pending_or_unjoined": unique - closed,
                "win_rate": win_rate,
                "recommendation": action,
                "by_outcome": dict(outcomes.most_common()),
            }
        )

    output_rows.sort(
        key=lambda row: (
            {
                "promotion_review_candidate": 0,
                "shadow_priority": 1,
                "shadow_watchlist": 2,
                "needs_closeout": 3,
                "collect_more": 4,
                "reject_or_tighten": 5,
                "unproven": 6,
            }.get(str(row["recommendation"]), 9),
            -(row["closed"] or 0),
            -(row["win_rate"] or 0.0),
            -(row["unique_contracts"] or 0),
        )
    )
    return {
        "raw_rows_scanned": raw_rows,
        "strategy_raw_rows": dict(strategy_raw),
        "regime_rows": output_rows,
        "summary": {
            "regimes": len(output_rows),
            "by_recommendation": dict(by_recommendation.most_common()),
            "promotion_review_candidates": sum(1 for row in output_rows if row["recommendation"] == "promotion_review_candidate"),
            "shadow_priority": sum(1 for row in output_rows if row["recommendation"] == "shadow_priority"),
            "shadow_watchlist": sum(1 for row in output_rows if row["recommendation"] == "shadow_watchlist"),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# EDGE RADAR Regime Miner",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        f"Mode: `{payload.get('mode')}`",
        "",
        "## Summary",
        "",
        f"- Raw rows scanned: **{payload.get('raw_rows_scanned')}**",
        f"- Regimes: **{summary.get('regimes')}**",
        f"- Promotion review candidates: **{summary.get('promotion_review_candidates')}**",
        f"- Shadow priority regimes: **{summary.get('shadow_priority')}**",
        f"- Shadow watchlist regimes: **{summary.get('shadow_watchlist')}**",
        f"- By recommendation: `{summary.get('by_recommendation')}`",
        "",
        "## Top Regimes",
        "",
        "| Rec | Strategy | Scope | City | Edge | Market | Boundary | Conf | Unique | Closed | W/L | Win rate |",
        "|---|---|---|---|---|---|---|---|---:|---:|---:|---:|",
    ]
    for row in (payload.get("regime_rows") or [])[:40]:
        wr = row.get("win_rate")
        wr_text = "n/a" if wr is None else f"{wr * 100:.1f}%"
        lines.append(
            "| {rec} | {strategy} | {scope} | {city} / {icao} | {edge} | {market} | {boundary} | {conf} | {unique} | {closed} | {wins}/{losses} | {wr} |".format(
                rec=row.get("recommendation"),
                strategy=row.get("strategy"),
                scope=row.get("scope"),
                city=row.get("city"),
                icao=row.get("icao"),
                edge=row.get("edge_band"),
                market=row.get("market_prob_band"),
                boundary=row.get("boundary_band"),
                conf=row.get("confidence_band"),
                unique=row.get("unique_contracts"),
                closed=row.get("closed"),
                wins=row.get("wins"),
                losses=row.get("losses"),
                wr=wr_text,
            )
        )
    lines.append("")
    return "\n".join(lines)


def write_csv(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    fieldnames = [
        "recommendation",
        "strategy",
        "scope",
        "icao",
        "city",
        "edge_band",
        "market_prob_band",
        "boundary_band",
        "confidence_band",
        "raw_rows",
        "unique_contracts",
        "closed",
        "wins",
        "losses",
        "pending_or_unjoined",
        "win_rate",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})


def build_payload() -> dict[str, Any]:
    no_avoid = read_json(NO_AVOID_CLOSEOUT_JSON, {})
    closeouts = closeout_map_from_no_avoid(no_avoid if isinstance(no_avoid, Mapping) else {})
    mined = mine_regimes(iter_jsonl(DRY_RUN_FEATURE_LOG), closeouts)
    return {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "mode": "analysis_only_no_live_changes",
        "source_paths": {
            "dry_run_feature_log": str(DRY_RUN_FEATURE_LOG),
            "no_avoid_closeout": str(NO_AVOID_CLOSEOUT_JSON),
        },
        **mined,
        "next_actions": [
            "Review promotion_review_candidate rows manually before any live policy change.",
            "Feed shadow_priority regimes into shadow firehose labels.",
            "Reject or tighten weak broad classes instead of widening live.",
        ],
    }


def main() -> int:
    payload = build_payload()
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(OUTPUT_CSV, payload.get("regime_rows") or [])
    print(f"wrote {OUTPUT_JSON}")
    print(f"wrote {OUTPUT_MD}")
    print(f"wrote {OUTPUT_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
