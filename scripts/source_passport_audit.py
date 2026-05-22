#!/usr/bin/env python3
from __future__ import annotations

"""Write a source-passport coverage report for runtime cities.

Read-only. This audit does not fetch weather, send cards, change live flags, or
place orders. It answers: for each runtime city, what actual source, model
stack, expansion stack, and commercial sanity layer should the ensemble expect?
"""

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from forecast.ensemble_registry import expected_active_models, missing_expected_models  # noqa: E402
from forecast.source_passports import source_passport_for_station  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402


RUNTIME_STATE_PATH = BASE_DIR / "runtime" / "polymeteo_minute_state.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "source_passport_audit.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "source_passport_audit.md"


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def runtime_city_rows(runtime_state: Mapping[str, Any]) -> List[Dict[str, Any]]:
    cities = runtime_state.get("cities") if isinstance(runtime_state.get("cities"), Mapping) else {}
    rows: List[Dict[str, Any]] = []
    for icao, city_payload in sorted(cities.items()):
        if not isinstance(city_payload, Mapping):
            city_payload = {}
        station = str(icao or "").strip().upper()
        passport = source_passport_for_station(station)
        observed_model_maxes = city_payload.get("model_maxes") if isinstance(city_payload.get("model_maxes"), Mapping) else {}
        observed_models = sorted(str(model) for model in observed_model_maxes if model)
        expected = expected_active_models(station)
        missing = missing_expected_models(station, observed_models) if observed_models else []
        model_visibility = "runtime_model_maxes_visible" if observed_models else "runtime_state_does_not_carry_model_maxes"
        rows.append(
            {
                "icao": station,
                "city": city_payload.get("city") or city_payload.get("name") or station,
                "region": passport.region,
                "passport_status": passport.status,
                "actual_sources": passport.actual_sources,
                "required_forecast_models": expected,
                "observed_models": observed_models,
                "model_visibility": model_visibility,
                "missing_required_models": missing,
                "open_meteo_expansion_models": passport.open_meteo_expansion_models,
                "commercial_sanity_sources": passport.commercial_sanity_sources,
                "intraday_priority_models": passport.intraday_priority_models,
                "final_max_priority_models": passport.final_max_priority_models,
                "notes": passport.notes,
            }
        )
    return rows


def build_source_passport_audit(runtime_state_path: Path = RUNTIME_STATE_PATH) -> Dict[str, Any]:
    runtime_state = _read_json(runtime_state_path, {})
    rows = runtime_city_rows(runtime_state if isinstance(runtime_state, Mapping) else {})
    region_counts = Counter(str(row.get("region") or "unknown") for row in rows)
    missing_required_count = sum(1 for row in rows if row.get("missing_required_models"))
    not_visible_count = sum(1 for row in rows if row.get("model_visibility") == "runtime_state_does_not_carry_model_maxes")
    commercial_ready_count = sum(1 for row in rows if row.get("commercial_sanity_sources"))
    return {
        "schema_version": 1,
        "mode": "source_passport_audit_read_only",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "runtime_state_path": str(runtime_state_path),
        "city_count": len(rows),
        "region_counts": dict(sorted(region_counts.items())),
        "missing_required_model_city_count": missing_required_count,
        "runtime_model_maxes_not_visible_city_count": not_visible_count,
        "commercial_sanity_city_count": commercial_ready_count,
        "rows": rows,
    }


def write_outputs(payload: Mapping[str, Any], json_path: Path = OUTPUT_JSON, md_path: Path = OUTPUT_MD) -> Dict[str, str]:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    lines = [
        "# Source Passport Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. No live flags, orders, cards, or fetchers are changed.",
        "",
        "## Summary",
        "",
        f"- Runtime cities: **{payload.get('city_count')}**",
        f"- Cities missing required active models in current snapshot: **{payload.get('missing_required_model_city_count')}**",
        f"- Cities where runtime state does not carry model maxes: **{payload.get('runtime_model_maxes_not_visible_city_count')}**",
        f"- Cities with commercial sanity contract: **{payload.get('commercial_sanity_city_count')}**",
        f"- Region counts: `{payload.get('region_counts')}`",
        "",
        "## City Passports",
        "",
        "| City | ICAO | Region | Status | Model visibility | Required | Missing | Expansion | Commercial sanity |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            "| {city} | `{icao}` | {region} | {status} | {visibility} | {required} | {missing} | {expansion} | {commercial} |".format(
                city=row.get("city") or row.get("icao"),
                icao=row.get("icao"),
                region=row.get("region"),
                status=row.get("passport_status"),
                visibility=row.get("model_visibility"),
                required=", ".join(row.get("required_forecast_models") or []),
                missing=", ".join(row.get("missing_required_models") or []) or "-",
                expansion=", ".join(row.get("open_meteo_expansion_models") or []),
                commercial=", ".join(row.get("commercial_sanity_sources") or []),
            )
        )
    lines.extend(
        [
            "",
            "## Operator Meaning",
            "",
            "- Actual source stays first: station freshness and settlement path must pass before any trade.",
            "- Open-Meteo expansion is the next model-growth lane, not an automatic live trigger.",
            "- Commercial blends are sanity checks; they should confirm or challenge the core ensemble, not become settlement truth.",
            "- Regime weights decide which family matters more intraday: fast warming, post-peak, clouds, sea breeze, or convective risk.",
        ]
    )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"json": str(json_path), "markdown": str(md_path)}


def run_source_passport_audit() -> Dict[str, Any]:
    payload = build_source_passport_audit()
    outputs = write_outputs(payload)
    return {**payload, "outputs": outputs}


if __name__ == "__main__":
    result = run_source_passport_audit()
    print(
        "source_passport_audit "
        f"cities={result.get('city_count')} "
        f"missing_required={result.get('missing_required_model_city_count')} "
        f"report={result.get('outputs', {}).get('markdown')}"
    )
