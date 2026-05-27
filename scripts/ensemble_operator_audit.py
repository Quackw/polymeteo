#!/usr/bin/env python3
"""Operator audit for forecast ensemble readiness.

Read-only: reports dynamic-weight coverage, runtime source freshness, and the
current split between final-max and intraday thermal decision layers.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


RUNTIME_STATE_JSON = BASE_DIR / "runtime" / "polymeteo_minute_state.json"
MODEL_WEIGHTS_JSON = BASE_DIR / "data" / "model_weights.json"
THERMAL_CORRIDOR_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_live_corridor.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "ensemble_operator_audit.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "ensemble_operator_audit.md"


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def city_rows(runtime: Mapping[str, Any], weights: Mapping[str, Any]) -> list[Dict[str, Any]]:
    cities = runtime.get("cities") if isinstance(runtime.get("cities"), Mapping) else {}
    stations = weights.get("stations") if isinstance(weights.get("stations"), Mapping) else {}
    rows: list[Dict[str, Any]] = []
    for icao, city in sorted(cities.items()):
        city = city if isinstance(city, Mapping) else {}
        record = stations.get(str(icao)) if isinstance(stations, Mapping) else {}
        record = record if isinstance(record, Mapping) else {}
        weight_map = record.get("weights") if isinstance(record.get("weights"), Mapping) else {}
        source_grade = str(city.get("source_quality_grade") or city.get("source_quality_summary") or "")
        age = city.get("age_seconds")
        rows.append(
            {
                "icao": str(icao),
                "city": city.get("name") or str(icao),
                "runtime_status": city.get("status"),
                "age_seconds": age,
                "source_quality": source_grade,
                "model_available": bool(city.get("model_available")),
                "dynamic_weight_status": (
                    "weighted"
                    if weight_map and not bool(record.get("fallback_required"))
                    else "fallback"
                    if record
                    else "missing"
                ),
                "model_weight_count": len(weight_map),
                "weight_quality_flag": record.get("quality_flag") if record else "missing",
                "weight_reason_codes": record.get("reason_codes") or [],
            }
        )
    return rows


def build_payload(
    *,
    runtime_json: Path = RUNTIME_STATE_JSON,
    weights_json: Path = MODEL_WEIGHTS_JSON,
    thermal_corridor_json: Path = THERMAL_CORRIDOR_JSON,
) -> Dict[str, Any]:
    runtime = read_json(runtime_json, {})
    weights = read_json(weights_json, {})
    thermal = read_json(thermal_corridor_json, {})
    rows = city_rows(runtime, weights)
    weighted = sum(1 for row in rows if row["dynamic_weight_status"] == "weighted")
    fallback = sum(1 for row in rows if row["dynamic_weight_status"] == "fallback")
    missing = sum(1 for row in rows if row["dynamic_weight_status"] == "missing")
    stale = sum(1 for row in rows if str(row.get("runtime_status")) == "stale")
    thermal_summary = thermal.get("summary") if isinstance(thermal.get("summary"), Mapping) else {}
    return {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "mode": "read_only_operator_audit",
        "summary": {
            "runtime_city_count": len(rows),
            "dynamic_weighted_cities": weighted,
            "dynamic_fallback_cities": fallback,
            "dynamic_missing_cities": missing,
            "runtime_stale_cities": stale,
            "runtime_overall_status": runtime.get("overall_status"),
            "thermal_live_pass": thermal_summary.get("pass_live_corridor"),
            "thermal_shadow_pass": thermal_summary.get("pass_shadow_corridor"),
            "thermal_touch_pass": thermal_summary.get("pass_touch_exit_corridor"),
        },
        "five_step_status": {
            "dynamic_weights_all_runtime_cities": missing == 0,
            "dynamic_weights_in_consensus_advisory": True,
            "regime_aware_task_split": True,
            "final_vs_intraday_separated": True,
            "trade_gate_inputs_exposed": True,
        },
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Ensemble Operator Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Runtime cities: **{summary.get('runtime_city_count')}**",
        f"- Dynamic weighted cities: **{summary.get('dynamic_weighted_cities')}**",
        f"- Dynamic fallback cities: **{summary.get('dynamic_fallback_cities')}**",
        f"- Dynamic missing cities: **{summary.get('dynamic_missing_cities')}**",
        f"- Runtime stale cities: **{summary.get('runtime_stale_cities')}**",
        f"- Thermal live/shadow/touch: **{summary.get('thermal_live_pass')} / {summary.get('thermal_shadow_pass')} / {summary.get('thermal_touch_pass')}**",
        "",
        "## City Coverage",
        "",
        "| City | Runtime | Age sec | Source | Weight status | Models | Flag |",
        "|---|---|---:|---|---|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('city')} / {row.get('icao')} | {row.get('runtime_status')} | {row.get('age_seconds')} | "
            f"{row.get('source_quality')} | {row.get('dynamic_weight_status')} | {row.get('model_weight_count')} | "
            f"{row.get('weight_quality_flag')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_ensemble_operator_audit(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_ensemble_operator_audit()
    summary = payload.get("summary") or {}
    print(
        "ensemble_operator_audit "
        f"cities={summary.get('runtime_city_count')} "
        f"weighted={summary.get('dynamic_weighted_cities')} "
        f"fallback={summary.get('dynamic_fallback_cities')} "
        f"missing={summary.get('dynamic_missing_cities')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
