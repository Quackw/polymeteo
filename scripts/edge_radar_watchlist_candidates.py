#!/usr/bin/env python3
"""Build concrete EDGE RADAR shadow-watchlist bucket candidates.

This is a learning-only bridge. It converts regime-level watchlist pockets into
current bucket/date observations so closeout monitoring can learn from them.
It never emits a YES/NO executable row; candidates are WAIT-only by design.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.time_oracle import TimeOracle  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from scripts.edge_radar_historical_strategy_lab import (  # noqa: E402
    edge_to_pp,
    iter_jsonl,
    probability,
    read_json,
    safe_float,
)
from scripts.edge_radar_regime_miner import (  # noqa: E402
    boundary_band,
    confidence_band,
    edge_band,
    market_prob_band,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
DRY_RUN_FEATURE_LOG = BASE_DIR / "data" / "dry_run_feature_log.jsonl"
EDGE_RADAR_REGIME_JSON = ANALYSIS_DIR / "edge_radar_regime_miner.json"
OUTPUT_JSON = ANALYSIS_DIR / "edge_radar_watchlist_candidates.json"
OUTPUT_MD = ANALYSIS_DIR / "edge_radar_watchlist_candidates.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def current_market_local_date(icao: str, *, current: Optional[datetime] = None) -> Optional[str]:
    code = str(icao or "").strip().upper()
    if not code:
        return None
    try:
        return TimeOracle.get_local_time(code, now_utc=current or datetime.now(timezone.utc)).date().isoformat()
    except Exception:
        return None


def parse_bucket(row: Mapping[str, Any]) -> Optional[float]:
    for key in ("strike_c", "bucket_c", "contract_label"):
        parsed = safe_float(row.get(key))
        if parsed is not None:
            return float(int(parsed)) if parsed == int(parsed) else round(parsed, 3)
    return None


def label_from_regime(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("strategy") or ""),
            str(row.get("scope") or ""),
            str(row.get("edge_band") or ""),
            str(row.get("market_prob_band") or ""),
            str(row.get("boundary_band") or ""),
            str(row.get("confidence_band") or ""),
        ]
    )


def watchlist_regimes(payload: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    output: dict[str, list[Mapping[str, Any]]] = {}
    for row in payload.get("regime_rows") or []:
        if not isinstance(row, Mapping):
            continue
        if row.get("recommendation") != "shadow_watchlist":
            continue
        icao = str(row.get("icao") or "").upper()
        if not icao or icao == "ALL":
            continue
        output.setdefault(icao, []).append(row)
    return output


def regime_matches(row: Mapping[str, Any], regime: Mapping[str, Any]) -> bool:
    row_edge_band = edge_band(edge_to_pp(row.get("edge_pct")))
    row_market_band = market_prob_band(probability(row.get("market_prob")))
    row_boundary_band = boundary_band(safe_float(row.get("boundary_margin_c")))
    row_confidence_band = confidence_band(row.get("confidence"))
    checks = [
        ("edge_band", row_edge_band, "all_edges"),
        ("market_prob_band", row_market_band, "all_markets"),
        ("boundary_band", row_boundary_band, "all_boundaries"),
        ("confidence_band", row_confidence_band, "all_confidence"),
    ]
    return all(str(regime.get(key) or fallback) in {fallback, value} for key, value, fallback in checks)


def build_candidates(
    *,
    feature_rows: Iterable[Mapping[str, Any]],
    regime_payload: Mapping[str, Any],
    current_only: bool = True,
    current: Optional[datetime] = None,
) -> list[dict[str, Any]]:
    regimes_by_icao = watchlist_regimes(regime_payload)
    latest_by_contract: dict[tuple[str, str, float], dict[str, Any]] = {}
    current = current or datetime.now(timezone.utc)

    for row in feature_rows:
        icao = str(row.get("icao") or "").upper()
        regimes = regimes_by_icao.get(icao) or []
        if not regimes:
            continue
        local_date = str(row.get("target_local_date") or row.get("local_date") or "").strip()
        if current_only and local_date != current_market_local_date(icao, current=current):
            continue
        bucket = parse_bucket(row)
        if bucket is None or not local_date:
            continue
        matches = [regime for regime in regimes if regime_matches(row, regime)]
        if not matches:
            continue
        key = (icao, local_date, bucket)
        previous = latest_by_contract.get(key)
        row_ts = str(row.get("timestamp_utc") or row.get("generated_at_utc") or "")
        prev_ts = str((previous or {}).get("source_timestamp_utc") or "")
        labels = [label_from_regime(regime) for regime in matches[:8]]
        if previous is not None and row_ts < prev_ts:
            merged = sorted(set(previous.get("edge_radar_labels") or []) | set(labels))
            previous["edge_radar_labels"] = merged[:8]
            continue
        market_prob = probability(row.get("market_prob"))
        edge_pp = edge_to_pp(row.get("edge_pct"))
        candidate = {
            "icao": icao,
            "city": row.get("city") or icao,
            "local_date": local_date,
            "bucket_c": bucket,
            "side": "WAIT",
            "shadow_closeout_side": "NO",
            "operator_action": "EDGE RADAR bucket watch",
            "confidence": "medium",
            "priority": "edge_radar_watchlist",
            "priority_score": abs(edge_pp or 0.0),
            "rule_match": "EDGE_RADAR_shadow_watchlist",
            "rule_beneficial_rate": None,
            "yes_probability": market_prob,
            "no_price": round(1.0 - market_prob, 6) if market_prob is not None else None,
            "edge_pct": round(edge_pp, 4) if edge_pp is not None else None,
            "city_status": "edge_radar_shadow_watchlist",
            "trust_level": "shadow",
            "strategy": "EDGE RADAR watchlist",
            "strategy_code": "EDGE_RADAR_WATCHLIST",
            "edge_radar_watchlist": True,
            "edge_radar_recommendation": "shadow_watchlist",
            "edge_radar_labels": labels,
            "edge_radar_best_win_rate": max([safe_float(regime.get("win_rate")) or 0.0 for regime in matches], default=0.0),
            "edge_radar_best_closed": max([int(regime.get("closed") or 0) for regime in matches], default=0),
            "boundary_bucket": row.get("boundary_bucket"),
            "boundary_margin_c": row.get("boundary_margin_c"),
            "market_prob_band": market_prob_band(market_prob),
            "edge_band": edge_band(edge_pp),
            "source_timestamp_utc": row_ts,
            "source": "edge_radar_watchlist_candidates",
            "no_auto_execution": True,
            "reason": (
                "EDGE RADAR shadow bucket: "
                f"{len(labels)} matched watchlist label(s), "
                f"edge={round(edge_pp, 1) if edge_pp is not None else 'n/a'}pp, "
                f"market={round(market_prob * 100, 1) if market_prob is not None else 'n/a'}%"
            ),
            "polymarket_url": row.get("polymarket_url"),
            "entry_command": None,
        }
        if previous is not None:
            labels = sorted(set(previous.get("edge_radar_labels") or []) | set(labels))
            candidate["edge_radar_labels"] = labels[:8]
        latest_by_contract[key] = candidate
    return sorted(
        latest_by_contract.values(),
        key=lambda item: (
            str(item.get("icao") or ""),
            str(item.get("local_date") or ""),
            float(item.get("bucket_c") or -999),
        ),
    )


def render_markdown(payload: Mapping[str, Any]) -> str:
    lines = [
        "# EDGE RADAR Watchlist Candidates",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        f"Mode: `{payload.get('mode')}`",
        "",
        f"- Rows: **{payload.get('summary', {}).get('rows')}**",
        f"- By city: `{payload.get('summary', {}).get('by_city')}`",
        "",
        "| City | Bucket | Date | Edge | YES | Labels |",
        "|---|---:|---|---:|---:|---:|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} | {row.get('local_date')} | "
            f"{row.get('edge_pct')} | {row.get('yes_probability')} | {len(row.get('edge_radar_labels') or [])} |"
        )
    lines.append("")
    return "\n".join(lines)


def build_payload(
    *,
    feature_rows: Iterable[Mapping[str, Any]],
    regime_payload: Mapping[str, Any],
    generated_at_utc: Optional[str] = None,
    current_only: bool = True,
) -> dict[str, Any]:
    rows = build_candidates(
        feature_rows=feature_rows,
        regime_payload=regime_payload,
        current_only=current_only,
    )
    by_city: dict[str, int] = {}
    for row in rows:
        by_city[str(row.get("icao") or "")] = by_city.get(str(row.get("icao") or ""), 0) + 1
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "analysis_only_no_live_changes",
        "source_paths": {
            "dry_run_feature_log": str(DRY_RUN_FEATURE_LOG),
            "edge_radar_regime_miner": str(EDGE_RADAR_REGIME_JSON),
        },
        "summary": {
            "rows": len(rows),
            "by_city": by_city,
        },
        "rows": rows,
    }


def run_edge_radar_watchlist_candidates(
    *,
    dry_run_feature_log: Path = DRY_RUN_FEATURE_LOG,
    edge_radar_regime_json: Path = EDGE_RADAR_REGIME_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    regime_payload = read_json(edge_radar_regime_json, {})
    payload = build_payload(
        feature_rows=iter_jsonl(dry_run_feature_log),
        regime_payload=regime_payload if isinstance(regime_payload, Mapping) else {},
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_edge_radar_watchlist_candidates()
    summary = payload.get("summary") or {}
    print(
        "edge_radar_watchlist_candidates "
        f"rows={summary.get('rows')} "
        f"by_city={summary.get('by_city')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
