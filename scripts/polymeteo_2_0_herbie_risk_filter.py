#!/usr/bin/env python3
"""Shadow-only Herbie/correction risk filter for current market buckets.

This report is intentionally not a trade engine. It marks buckets where the
weather/model stack says "do not strengthen YES" and, when price allows, where
the more natural branch is NO/avoid. Polymarket prices are read only after the
weather/model context already exists.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


EDGE_SCOREBOARD_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_edge_scoreboard.json"
MODEL_COMPARE_JSON = (
    BASE_DIR
    / "reports"
    / "analysis"
    / "polymeteo_2_0_herbie_model_compare_gfs_vs_gefs6_fxx72_allcities.json"
)
BMA_WEIGHTS_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_bma_lite_weights.json"
STRATEGY_BRANCH_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_strategy_branch_report.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_risk_filter.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_risk_filter.md"

DANGER_FLAGS = {
    "against_strong_market_leader",
    "dead_exact_bucket",
    "far_above_market_leader",
    "far_above_observed_max",
    "source_conflict",
    "thin_tail_contract",
    "weak_calibration",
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
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def round_half_up(value: Any) -> Optional[int]:
    number = safe_float(value)
    if number is None:
        return None
    return int(math.floor(number + 0.5))


def pct(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    if abs(number) <= 1.0:
        number *= 100.0
    return f"{number:.1f}%"


def split_flags(value: Any) -> set[str]:
    return {item.strip() for item in str(value or "").split(";") if item.strip()}


def compare_index(rows: Sequence[Mapping[str, Any]]) -> Dict[Tuple[str, str], Mapping[str, Any]]:
    indexed: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if icao and local_date:
            indexed[(icao, local_date)] = row
    return indexed


def bma_city_index(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Mapping[str, Any]]:
    indexed: Dict[str, Mapping[str, Any]] = {}
    for row in rows:
        if str(row.get("window_type") or "") != "all_cycles":
            continue
        if str(row.get("regime") or "") != "all_regimes":
            continue
        city_id = str(row.get("city_id") or "").upper()
        if city_id:
            indexed[city_id] = row
    return indexed


def strategy_proof(payload: Mapping[str, Any]) -> Dict[str, Any]:
    branches = payload.get("branches") if isinstance(payload.get("branches"), list) else []
    by_name = {str(branch.get("name")): branch for branch in branches if isinstance(branch, dict)}
    no_branch = by_name.get("L_corrected_avoid_raw_bucket_no") or {}
    return {
        "corrected_avoid_raw_no_confirmed": no_branch.get("confirmed_settled"),
        "corrected_avoid_raw_no_win_rate": no_branch.get("confirmed_win_rate"),
        "corrected_avoid_raw_no_unique": no_branch.get("confirmed_unique_contracts"),
    }


def classify_risk(
    row: Mapping[str, Any],
    *,
    model_row: Optional[Mapping[str, Any]] = None,
    bma_row: Optional[Mapping[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    market_probability = safe_float(row.get("market_probability"))
    edge_pct = safe_float(row.get("edge_pct")) or 0.0
    if market_probability is None:
        return None
    if market_probability > 1.0:
        market_probability /= 100.0
    no_price = 1.0 - market_probability
    flags = split_flags(row.get("warning_flags"))
    danger_flags = sorted(flags & DANGER_FLAGS)
    edge_status = str(row.get("edge_status") or "")
    model_status = str((model_row or {}).get("disagreement_status") or "")
    bma_status = str((bma_row or {}).get("bma_status") or "")
    bias_gate_status = str((bma_row or {}).get("bias_gate_status") or "")

    score = 0
    reasons: List[str] = []
    if edge_status == "avoid_or_expensive":
        score += 20
        reasons.append("edge-status говорит avoid/expensive")
    if edge_pct <= -10.0:
        score += 40
        reasons.append(f"рынок переоценил YES на {abs(edge_pct):.1f}pp")
    elif edge_pct <= -5.0:
        score += 25
        reasons.append(f"рынок переоценил YES на {abs(edge_pct):.1f}pp")
    if market_probability >= 0.80 and edge_pct < 0:
        score += 20
        reasons.append(f"YES дорогой ({pct(market_probability)})")
    elif market_probability >= 0.50 and edge_pct < 0:
        score += 10
        reasons.append(f"YES выше 50% ({pct(market_probability)})")
    if danger_flags:
        score += min(25, 6 * len(danger_flags))
        reasons.append("есть риск-флаги: " + ", ".join(danger_flags[:3]))
    if model_status in {"hard_disagreement", "major_disagreement"}:
        score += 15
        reasons.append("GFS/GEFS конфликтуют")
    elif model_status == "soft_disagreement":
        score += 5
        reasons.append("GFS/GEFS расходятся на соседний бакет")
    if bma_status == "observe_only_bias_gate" or bias_gate_status == "observe_only":
        score += 10
        reasons.append("bias-gate не разрешил усиливать Herbie")
    elif bma_status == "reference_only":
        score += 5
        reasons.append("мало подтверждений для Herbie")

    if score < 25:
        return None

    if score >= 70:
        severity = "high"
    elif score >= 45:
        severity = "medium"
    else:
        severity = "low"

    if edge_pct <= -5.0 and 0.02 <= no_price <= 0.98 and market_probability >= 0.10:
        action = "NO_candidate_shadow"
        action_text = "смотреть NO/avoid"
    elif edge_pct <= -5.0 or danger_flags:
        action = "avoid_yes"
        action_text = "YES не усиливать"
    else:
        action = "watch_only"
        action_text = "только наблюдать"

    bucket = round_half_up(row.get("bucket_c"))
    return {
        "mode": "shadow_only",
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "bucket_c": bucket,
        "market_label": row.get("market_label"),
        "market_probability": round(market_probability, 4),
        "no_price": round(no_price, 4),
        "edge_pct": round(edge_pct, 2),
        "severity": severity,
        "risk_score": score,
        "action": action,
        "action_text": action_text,
        "short_reason": "; ".join(reasons[:3]) if reasons else "shadow-only риск",
        "warning_flags": sorted(flags),
        "danger_flags": danger_flags,
        "model_disagreement_status": model_status or None,
        "bma_status": bma_status or None,
        "bias_gate_status": bias_gate_status or None,
        "truth_finality": row.get("truth_finality"),
        "yes_resolved": row.get("yes_resolved"),
        "polymarket_url": row.get("polymarket_url"),
    }


def build_risk_rows(
    edge_rows: Sequence[Mapping[str, Any]],
    *,
    model_rows: Sequence[Mapping[str, Any]],
    bma_rows: Sequence[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    models = compare_index(model_rows)
    bma = bma_city_index(bma_rows)
    risks: List[Dict[str, Any]] = []
    for row in edge_rows:
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        risk = classify_risk(
            row,
            model_row=models.get((icao, local_date)),
            bma_row=bma.get(icao),
        )
        if risk:
            risks.append(risk)
    return sorted(
        risks,
        key=lambda item: (
            str(item.get("local_date") or ""),
            {"high": 0, "medium": 1, "low": 2}.get(str(item.get("severity")), 3),
            -float(item.get("risk_score") or 0),
            str(item.get("icao") or ""),
            float(item.get("bucket_c") or 0),
        ),
        reverse=False,
    )


def summarize(rows: Sequence[Mapping[str, Any]], proof: Mapping[str, Any]) -> Dict[str, Any]:
    by_severity = Counter(str(row.get("severity") or "") for row in rows)
    by_action = Counter(str(row.get("action") or "") for row in rows)
    by_date = Counter(str(row.get("local_date") or "") for row in rows)
    by_city: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        icao = str(row.get("icao") or "")
        item = by_city.setdefault(
            icao,
            {
                "icao": icao,
                "city": row.get("city") or icao,
                "risks": 0,
                "high": 0,
                "medium": 0,
                "no_candidates": 0,
            },
        )
        item["risks"] += 1
        if row.get("severity") == "high":
            item["high"] += 1
        if row.get("severity") == "medium":
            item["medium"] += 1
        if row.get("action") == "NO_candidate_shadow":
            item["no_candidates"] += 1
    return {
        "rows": len(rows),
        "by_severity": dict(by_severity),
        "by_action": dict(by_action),
        "by_date": dict(by_date),
        "by_city": sorted(by_city.values(), key=lambda item: (-item["high"], -item["no_candidates"], item["icao"])),
        "strategy_proof": dict(proof),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 Herbie Risk Filter",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This report does not change BUY/WAIT/NO.",
        "",
        "## Summary",
        "",
        f"- Risk rows: **{summary.get('rows')}**",
        f"- By severity: `{summary.get('by_severity')}`",
        f"- By action: `{summary.get('by_action')}`",
        f"- By date: `{summary.get('by_date')}`",
        "",
        "## Top Risk Rows",
        "",
        "| Date | City | Bucket | Action | Severity | YES | NO | Edge | Reason |",
        "|---|---|---:|---|---|---:|---:|---:|---|",
    ]
    rows = sorted(
        payload.get("rows") or [],
        key=lambda item: (
            {"high": 0, "medium": 1, "low": 2}.get(str(item.get("severity")), 3),
            -float(item.get("risk_score") or 0),
        ),
    )
    for row in rows[:80]:
        lines.append(
            f"| {row.get('local_date')} | {row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} | "
            f"{row.get('action')} | {row.get('severity')} | {pct(row.get('market_probability'))} | "
            f"{pct(row.get('no_price'))} | {row.get('edge_pct')}pp | {row.get('short_reason')} |"
        )
    lines.extend(
        [
            "",
            "## Reading",
            "",
            "- `NO_candidate_shadow` means the bucket is not a live order; it is a candidate for review.",
            "- `avoid_yes` means do not strengthen YES from Herbie/card confidence.",
            "- Market price is used only after the weather/model risk context exists.",
            "- The current strategic direction is to find money on either side: YES only with proof, NO when a bucket is overpriced or physically dying.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_herbie_risk_filter(
    *,
    edge_json: Path = EDGE_SCOREBOARD_JSON,
    model_compare_json: Path = MODEL_COMPARE_JSON,
    bma_weights_json: Path = BMA_WEIGHTS_JSON,
    strategy_json: Path = STRATEGY_BRANCH_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    edge_payload = read_json(edge_json, {})
    model_payload = read_json(model_compare_json, {})
    bma_payload = read_json(bma_weights_json, {})
    strategy_payload = read_json(strategy_json, {})
    edge_rows = edge_payload.get("rows") if isinstance(edge_payload.get("rows"), list) else []
    model_rows = model_payload.get("rows") if isinstance(model_payload.get("rows"), list) else []
    bma_rows = bma_payload.get("weights") if isinstance(bma_payload.get("weights"), list) else []
    proof = strategy_proof(strategy_payload if isinstance(strategy_payload, dict) else {})
    rows = build_risk_rows(edge_rows, model_rows=model_rows, bma_rows=bma_rows)
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "edge_scoreboard": str(edge_json),
            "model_compare": str(model_compare_json),
            "bma_weights": str(bma_weights_json),
            "strategy_branch_report": str(strategy_json),
        },
        "summary": summarize(rows, proof),
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_herbie_risk_filter()
    print(
        "herbie_risk_filter "
        f"rows={len(payload.get('rows') or [])} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
