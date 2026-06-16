#!/usr/bin/env python3
"""Runtime source repair worklist for weak/advisory cities.

The settlement/source passport can be clean while the live runtime fact stream
is still noisy: stale observations, weak runtime source grade, advisory nowcast
conflict, or closeout-only evidence. This read-only report isolates those
runtime tails and states the exact exit criteria for making a city good enough
for money review.

It never enables live trading, changes limits, or sends orders.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.source_runtime_repair_worklist_support import (  # noqa: E402
    build_payload as build_payload_support,
    render_markdown,
    write_csv,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
SOURCE_RESPONSE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
SOURCE_PASSPORT_JSON = ANALYSIS_DIR / "source_passport_backfill.json"
CITY_PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
HARD_SOURCE_JSON = ANALYSIS_DIR / "thermal_core_hard_source_drilldown.json"
P0_JSON = ANALYSIS_DIR / "p0_source_settlement_repair_drilldown.json"
CLEARANCE_JSON = ANALYSIS_DIR / "source_runtime_repair_clearance_review.json"
WEATHER_BRAIN_ACTIVE_DRILLDOWN_JSON = ANALYSIS_DIR / "weather_brain_active_p0_drilldown_board.json"
WEATHER_BRAIN_GAP_REPAIR_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
SOURCE_CONFLICT_RESOLUTION_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
WEATHER_BRAIN_SOURCE_RELIABILITY_JSON = ANALYSIS_DIR / "weather_brain_source_reliability_drilldown_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "source_runtime_repair_worklist.json"
OUTPUT_MD = ANALYSIS_DIR / "source_runtime_repair_worklist.md"
OUTPUT_CSV = ANALYSIS_DIR / "source_runtime_repair_worklist.csv"

WATCH_ICAOS = {"KBKF", "SBGR", "OPKC", "FACT", "OEJN", "KMIA", "RPLL", "SAEZ", "VILK"}
GOOD_OBS_MAX_MIN = 20.0
GOOD_QC_MAX_MIN = 45.0


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _resolve_source_reliability_path(
    *,
    source_response_json: Path,
    source_passport_json: Path,
    city_passport_json: Path,
    hard_source_json: Path,
    p0_json: Path,
    clearance_json: Path,
    brain_drilldown_json: Path,
    brain_gap_json: Path,
    source_conflict_resolution_json: Path,
    weather_brain_source_reliability_json: Path,
) -> Path:
    custom_fixture_run = any(
        path != default
        for path, default in (
            (source_response_json, SOURCE_RESPONSE_JSON),
            (source_passport_json, SOURCE_PASSPORT_JSON),
            (city_passport_json, CITY_PASSPORT_JSON),
            (hard_source_json, HARD_SOURCE_JSON),
            (p0_json, P0_JSON),
            (clearance_json, CLEARANCE_JSON),
            (brain_drilldown_json, WEATHER_BRAIN_ACTIVE_DRILLDOWN_JSON),
            (brain_gap_json, WEATHER_BRAIN_GAP_REPAIR_JSON),
            (source_conflict_resolution_json, SOURCE_CONFLICT_RESOLUTION_JSON),
        )
    )
    if custom_fixture_run and weather_brain_source_reliability_json == WEATHER_BRAIN_SOURCE_RELIABILITY_JSON:
        return source_response_json.parent / "__missing_weather_brain_source_reliability__.json"
    return weather_brain_source_reliability_json


def build_payload(
    *,
    source_response_json: Path = SOURCE_RESPONSE_JSON,
    source_passport_json: Path = SOURCE_PASSPORT_JSON,
    city_passport_json: Path = CITY_PASSPORT_JSON,
    hard_source_json: Path = HARD_SOURCE_JSON,
    p0_json: Path = P0_JSON,
    clearance_json: Path = CLEARANCE_JSON,
    brain_drilldown_json: Path = WEATHER_BRAIN_ACTIVE_DRILLDOWN_JSON,
    brain_gap_json: Path = WEATHER_BRAIN_GAP_REPAIR_JSON,
    source_conflict_resolution_json: Path = SOURCE_CONFLICT_RESOLUTION_JSON,
    weather_brain_source_reliability_json: Path = WEATHER_BRAIN_SOURCE_RELIABILITY_JSON,
    watch_icaos: set[str] | None = None,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    requested_watch_icaos = WATCH_ICAOS if watch_icaos is None else set(watch_icaos)
    resolved_source_reliability_json = _resolve_source_reliability_path(
        source_response_json=source_response_json,
        source_passport_json=source_passport_json,
        city_passport_json=city_passport_json,
        hard_source_json=hard_source_json,
        p0_json=p0_json,
        clearance_json=clearance_json,
        brain_drilldown_json=brain_drilldown_json,
        brain_gap_json=brain_gap_json,
        source_conflict_resolution_json=source_conflict_resolution_json,
        weather_brain_source_reliability_json=weather_brain_source_reliability_json,
    )
    return build_payload_support(
        source_response_json=source_response_json,
        source_passport_json=source_passport_json,
        city_passport_json=city_passport_json,
        hard_source_json=hard_source_json,
        p0_json=p0_json,
        clearance_json=clearance_json,
        brain_drilldown_json=brain_drilldown_json,
        brain_gap_json=brain_gap_json,
        source_conflict_resolution_json=source_conflict_resolution_json,
        weather_brain_source_reliability_json=resolved_source_reliability_json,
        watch_icaos=requested_watch_icaos,
        generated_at_utc=generated_at_utc or "",
        now_utc_fn=now_utc,
        good_obs_max_min=GOOD_OBS_MAX_MIN,
        good_qc_max_min=GOOD_QC_MAX_MIN,
    )


def run_source_runtime_repair_worklist(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> int:
    payload = run_source_runtime_repair_worklist()
    summary = payload["summary"] if isinstance(payload.get("summary"), Mapping) else {}
    print(
        "source_runtime_repair_worklist "
        f"rows={summary['rows']} lanes={summary['by_repair_lane']} money_blocked={summary['money_blocked_until_repaired']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
