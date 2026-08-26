#!/usr/bin/env python3
"""Audit source freshness, temperature movement, and market linkage per city.

Read-only. This script does not touch live flags and never places orders.
It exists to catch quiet mismatches: stale state files, transport-fresh but
signal-stale observations, missing actual-bucket scans, and topology gaps.
"""

from __future__ import annotations

import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import BASE_DIR  # noqa: E402
from core.project_thermal_core import infer_market_unit  # noqa: E402
from scripts.polymarket_weather_topology_watchdog import read_station_assignments  # noqa: E402
from scripts.source_brain_policy import (  # noqa: E402
    SETTLEMENT_ADAPTER_REGISTRY_JSON,
    SOURCE_CONFLICT_POLICY_JSON,
    SOURCE_REGISTRY_JSON,
    brain_gate_recommendation,
    effective_brain_grade,
    normalized_conflict_class,
    settlement_registry_entry,
    source_registry_entry,
)
from scripts.source_response_integrity_classification import (  # noqa: E402,F401
    clean_observed_support_divergence_advisory,
    classify_forecast_above_daymax,
    classify_grade_pressure,
    classify_source_conflict,
    grade_d_obs_support_advisory,
    late_context_clean_metar_wu_taf_nowcast_advisory,
    late_context_local_hotspot_advisory,
    late_context_metar_wu_support_advisory,
    late_context_pws_metar_support_advisory,
    late_context_wu_metar_support_advisory,
    late_context_wu_primary_support_advisory,
    metar_primary_wu_taf_missing_support_advisory,
    metar_wu_support_divergence_advisory,
    soft_wu_metar_divergence_advisory,
    stale_metar_wu_support_divergence_advisory,
    support_only_nowcast_conflict,
    supported_pws_nowcast_conflict_advisory,
    wu_primary_taf_missing_support_advisory,
    wu_primary_taf_support_advisory,
)
from scripts.source_response_integrity_freshness import (  # noqa: E402,F401
    OBS_STALE_WARNING_MIN,
    RUNTIME_STALE_WARNING_MIN,
    age_minutes,
    effective_metar_age_from_state,
    join_flags,
    latest_topology_by_icao,
    observation_and_market_fresh,
    row_status,
    safe_float,
    utc_now,
)
from scripts.source_response_integrity_io import read_csv, read_json, write_json  # noqa: E402,F401
from scripts.source_response_integrity_outputs import render_markdown, write_csv  # noqa: E402,F401
from scripts.source_response_preview_policy import preview_fallback_from_maturity  # noqa: E402,F401
from scripts.source_response_scan_state import actual_bucket_pending_intraday  # noqa: E402,F401

REPORT_DIR = BASE_DIR / "reports" / "analysis"
CANONICAL_DAY_STATE = BASE_DIR / "data" / "day_state.json"
LEGACY_DAY_STATE = BASE_DIR / "day_state.json"
RUNTIME_STATE = BASE_DIR / "runtime" / "polymeteo_minute_state.json"
SOURCE_THERMAL_CSV = REPORT_DIR / "source_thermal_movement_audit.csv"
TOPOLOGY_CSV = REPORT_DIR / "polymarket_weather_topology_watchdog.csv"
PREVIEW_CSV = REPORT_DIR / "preview_gate_log.csv"
MATURITY_CSV = REPORT_DIR / "city_maturity_report.csv"
SOURCE_CONFLICT_RESOLUTION_JSON = REPORT_DIR / "source_conflict_resolution_board.json"

OUT_JSON = REPORT_DIR / "source_response_integrity_audit.json"
OUT_CSV = REPORT_DIR / "source_response_integrity_audit.csv"
OUT_MD = REPORT_DIR / "source_response_integrity_audit.md"

CITY_QC_STALE_WARNING_MIN = 45
CITY_QC_STALE_CRITICAL_MIN = 90
OBS_STALE_CRITICAL_MIN = 45
NON_HARD_GATES = {"advisory_watch", "source_clear"}


def market_bucket_to_c(value: Any, unit: Any) -> float | None:
    bucket = safe_float(value)
    if bucket is None:
        return None
    if str(unit or "").strip().upper() == "F":
        return round((bucket - 32.0) * 5.0 / 9.0, 2)
    return bucket


def active_polymarket_icaos() -> set[str]:
    assignments = read_station_assignments().get("STATIONS")
    if not isinstance(assignments, Mapping):
        return set()
    return {
        str(icao or "").upper()
        for icao, cfg in assignments.items()
        if isinstance(cfg, Mapping) and cfg.get("polymarket_city")
    }


def classify_row(row: dict[str, Any]) -> tuple[str, list[str]]:
    issues: list[tuple[str, str]] = []

    if not row.get("canonical_present"):
        issues.append(("critical", "missing_canonical_day_state"))
    if row.get("legacy_state_conflict"):
        issues.append(("warning", "legacy_root_day_state_is_stale_or_divergent"))
    if (row.get("runtime_age_min") or 0) >= RUNTIME_STALE_WARNING_MIN:
        issues.append(("critical", "runtime_snapshot_stale"))
    if row.get("city_qc_age_min") is None:
        issues.append(("critical", "missing_city_qc_cycle"))
    elif row["city_qc_age_min"] >= CITY_QC_STALE_CRITICAL_MIN:
        issues.append(("critical", "city_qc_stale_over_90m"))
    elif row["city_qc_age_min"] >= CITY_QC_STALE_WARNING_MIN:
        if observation_and_market_fresh(row):
            issues.append(("warning", "city_qc_stale_advisory_obs_fresh"))
        else:
            issues.append(("warning", "city_qc_stale_over_45m"))

    if row.get("fastest_obs_age_min") is None:
        issues.append(("warning", "missing_obs_age"))
    elif row["fastest_obs_age_min"] >= OBS_STALE_CRITICAL_MIN:
        issues.append(("critical", "obs_signal_stale_over_45m"))
    elif row["fastest_obs_age_min"] >= OBS_STALE_WARNING_MIN:
        issues.append(("warning", "obs_signal_stale_over_25m"))
    if row.get("metar_age_source") == "last_good_metar":
        issues.append(("warning", "qc_metar_age_stale_vs_last_good_metar"))

    quote_scan_coverage_present = bool(str(row.get("scanned_strikes") or "").strip())
    actual_bucket_scanned = row.get("actual_bucket_scanned") is not False
    flag_set = {item for item in str(row.get("source_flags") or "").split("|") if item}
    if row.get("source_grade") in {"D", "F"}:
        # A weak source grade with fresh runtime and complete quote coverage is
        # a live-trading block, not necessarily a broken system. Keep it visible
        # without drowning out true transport/linkage failures such as stale
        # observations or an unscanned actual bucket.
        if row.get("source_grade") == "D" and actual_bucket_pending_intraday(row):
            issues.append(("warning", "weak_source_grade_D_intraday_pending"))
        elif grade_d_obs_support_advisory(row, flag_set):
            issues.append(("warning", "weak_source_grade_D_obs_support_advisory"))
        elif (
            row.get("source_grade") == "D"
            and quote_scan_coverage_present
            and actual_bucket_scanned
            and (row.get("fastest_obs_age_min") is None or row["fastest_obs_age_min"] < OBS_STALE_CRITICAL_MIN)
        ):
            issues.append(("warning", "weak_source_grade_D_live_block"))
        else:
            issues.append(("critical", f"weak_source_grade_{row.get('source_grade')}"))
    elif row.get("source_grade") == "C":
        if classify_grade_pressure(row, flag_set) == "advisory":
            issues.append(("warning", "medium_source_grade_C_advisory"))
        else:
            issues.append(("warning", "medium_source_grade_C"))

    source_conflict_class = classify_source_conflict(row, flag_set)
    if source_conflict_class == "hard":
        issues.append(("warning", "source_conflict"))
    elif source_conflict_class == "taf_advisory":
        issues.append(("warning", "taf_conflict_advisory"))
    elif source_conflict_class == "late_advisory":
        issues.append(("warning", "late_context_conflict_advisory"))
    elif source_conflict_class == "advisory":
        issues.append(("warning", "nowcast_conflict_advisory"))
    if classify_forecast_above_daymax(row, flag_set) == "post_peak_edge":
        issues.append(("warning", "forecast_above_daymax_post_peak_edge"))
    if "closeout_mode" in flag_set:
        issues.append(("warning", "closeout_mode_active"))

    if row.get("topology_status") in {"", None, "missing"} and not quote_scan_coverage_present:
        issues.append(("critical", "missing_market_topology"))
    if int(row.get("open_child_market_count") or 0) == 0 and not quote_scan_coverage_present:
        issues.append(("warning", "no_open_child_markets"))

    if row.get("actual_bucket") in (None, "") and row.get("thermal_opportunity") == "no_actual_bucket":
        if actual_bucket_pending_intraday(row):
            issues.append(("warning", "actual_bucket_pending_intraday"))
        else:
            issues.append(("critical", "actual_bucket_missing"))
    elif row.get("actual_bucket_scanned") is False:
        issues.append(("critical", "actual_bucket_not_scanned"))

    if row.get("preview_verdict") == "needs_review":
        issues.append(("warning", "preview_needs_review"))
    elif row.get("preview_verdict") == "block_preview":
        issues.append(("warning", "preview_blocked"))

    severity = Counter(level for level, _ in issues)
    return row_status(severity), [name for _, name in issues]


def resolution_rows_by_icao(path: Path) -> dict[str, Mapping[str, Any]]:
    payload = read_json(path, {})
    value = payload.get("rows")
    if not isinstance(value, list):
        return {}
    out: dict[str, Mapping[str, Any]] = {}
    for row in value:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao] = row
    return out


def build_payload(
    now: datetime | None = None,
    *,
    source_registry_json: Path = SOURCE_REGISTRY_JSON,
    source_policy_json: Path = SOURCE_CONFLICT_POLICY_JSON,
    settlement_adapter_json: Path = SETTLEMENT_ADAPTER_REGISTRY_JSON,
    source_conflict_resolution_json: Path | None = None,
) -> dict[str, Any]:
    now = now or utc_now()
    canonical = read_json(CANONICAL_DAY_STATE, {})
    legacy = read_json(LEGACY_DAY_STATE, {})
    runtime = read_json(RUNTIME_STATE, {})
    thermal_rows = {str(row.get("icao") or "").upper(): row for row in read_csv(SOURCE_THERMAL_CSV)}
    preview_rows = {str(row.get("icao") or "").upper(): row for row in read_csv(PREVIEW_CSV)}
    maturity_rows = {str(row.get("icao") or "").upper(): row for row in read_csv(MATURITY_CSV)}
    source_resolution_rows = resolution_rows_by_icao(source_conflict_resolution_json) if source_conflict_resolution_json else {}
    local_date = None
    for station in canonical.values():
        if isinstance(station, Mapping) and station.get("date"):
            local_date = str(station.get("date"))
            break
    topology_rows = latest_topology_by_icao(read_csv(TOPOLOGY_CSV), local_date)

    runtime_generated_at = runtime.get("generated_at")
    runtime_age = age_minutes(runtime_generated_at, now=now)
    runtime_cycle = runtime.get("cycle") if isinstance(runtime.get("cycle"), Mapping) else {}

    rows: list[dict[str, Any]] = []
    active_icaos = active_polymarket_icaos()
    all_icaos = sorted(
        {
            *[str(key).upper() for key in canonical.keys()],
            *[str(key).upper() for key in thermal_rows.keys()],
            *[str(key).upper() for key in topology_rows.keys()],
            *[str(key).upper() for key in preview_rows.keys()],
        }
    )
    if active_icaos:
        all_icaos = [icao for icao in all_icaos if icao in active_icaos]

    for icao in all_icaos:
        state = canonical.get(icao) if isinstance(canonical, Mapping) else {}
        state = state if isinstance(state, Mapping) else {}
        legacy_state = legacy.get(icao) if isinstance(legacy, Mapping) else {}
        legacy_state = legacy_state if isinstance(legacy_state, Mapping) else {}
        qc = state.get("last_source_qc_info") if isinstance(state.get("last_source_qc_info"), Mapping) else {}
        day_info = state.get("last_day_state_info") if isinstance(state.get("last_day_state_info"), Mapping) else {}
        thermal = thermal_rows.get(icao, {})
        topology = topology_rows.get(icao, {})
        preview = dict(preview_rows.get(icao, {}))
        preview_text = " ".join(
            [
                str(preview.get("blocking_gates") or ""),
                str(preview.get("blocking_reason") or ""),
            ]
        ).lower()
        if (
            "policy_missing" in preview_text
            or "nightly policy rows are missing" in preview_text
            or "base_config_error" in preview_text
            or "base/config/data contract" in preview_text
            or "forward_collection_required" in preview_text
            or "forward snapshot" in preview_text
        ):
            maturity_preview = preview_fallback_from_maturity(maturity_rows.get(icao, {}))
            if maturity_preview:
                preview.update(maturity_preview)
        scanned_strikes_text = str(thermal.get("scanned_strikes") or "")
        quote_scan_count = len([item for item in scanned_strikes_text.split("|") if item])
        topology_status_raw = str(topology.get("topology_status") or "missing")
        open_child_market_count_raw = int(topology.get("open_child_market_count") or 0)
        if quote_scan_count and topology_status_raw in {"missing", "vanished_or_404", "fetch_failed"}:
            topology_status = "quote_rows_present"
            open_child_market_count = quote_scan_count
        else:
            topology_status = topology_status_raw
            open_child_market_count = open_child_market_count_raw

        metar_age, qc_metar_age, metar_age_source = effective_metar_age_from_state(qc, state, now=now)
        wu_age = safe_float(qc.get("wu_age_min")) if qc.get("wu_present") else None
        pws_age = safe_float(qc.get("pws_age_min")) if qc.get("pws_present") else None
        reliability = state.get("last_source_reliability_info") if isinstance(
            state.get("last_source_reliability_info"), Mapping
        ) else {}
        obs_candidates = [value for value in (metar_age, wu_age, pws_age) if value is not None]
        fastest_obs_age = min(obs_candidates) if obs_candidates else None
        fastest_obs_source = ""
        if fastest_obs_age is not None:
            if wu_age == fastest_obs_age:
                fastest_obs_source = "wu"
            elif pws_age == fastest_obs_age:
                fastest_obs_source = "pws"
            else:
                fastest_obs_source = "metar"

        legacy_conflict = False
        if legacy_state:
            legacy_conflict = (
                str(legacy_state.get("date") or "") != str(state.get("date") or "")
                or safe_float(legacy_state.get("day_max")) != safe_float(state.get("day_max"))
            )

        registry = source_registry_entry(icao, source_registry_json)
        settlement = settlement_registry_entry(icao, settlement_adapter_json)
        actual_bucket = thermal.get("actual_bucket")
        actual_bucket_unit = str(
            thermal.get("market_unit")
            or thermal.get("bucket_unit")
            or topology.get("unit")
            or infer_market_unit(icao, actual_bucket)
            or ""
        ).upper()

        row: dict[str, Any] = {
            "icao": icao,
            "city": thermal.get("city") or preview.get("city") or topology.get("city") or icao,
            "canonical_present": bool(state),
            "canonical_date": state.get("date"),
            "legacy_date": legacy_state.get("date"),
            "legacy_state_conflict": legacy_conflict,
            "runtime_generated_at": runtime_generated_at,
            "runtime_age_min": runtime_age,
            "runtime_cycle_status": runtime_cycle.get("cycle_status"),
            "runtime_updated_this_cycle": icao in set(runtime_cycle.get("updated_cities") or []),
            "city_qc_cycle_utc": qc.get("cycle_utc"),
            "city_qc_age_min": age_minutes(qc.get("cycle_utc"), now=now),
            "source_grade": qc.get("source_quality_grade") or thermal.get("source_grade"),
            "source_flags": join_flags(qc.get("source_conflict_flags"), qc.get("stale_flags"), thermal.get("source_flags")),
            "metar_age_min": metar_age,
            "qc_metar_age_min": qc_metar_age,
            "metar_age_source": metar_age_source,
            "wu_age_min": wu_age,
            "pws_age_min": pws_age,
            "metar_observation_key": qc.get("metar_observation_key"),
            "wu_observation_key": qc.get("wu_observation_key"),
            "pws_observation_key": qc.get("pws_observation_key"),
            "wu_metar_delta_c": safe_float(qc.get("wu_metar_delta")),
            "pws_metar_delta_c": safe_float(qc.get("pws_metar_delta")),
            "source_consistency_score": safe_float(qc.get("source_consistency_score")),
            "observation_trust_score": safe_float(qc.get("observation_trust_score")),
            "pws_support_rate": safe_float(reliability.get("pws_support_rate")),
            "pws_metar_divergence_rate": safe_float(reliability.get("pws_metar_divergence_rate")),
            "nearby_support_rate": safe_float(reliability.get("nearby_support_rate")),
            "source_reliability_score": safe_float(reliability.get("reliability_score")),
            "source_reliability_sample_size": reliability.get("sample_size"),
            "fastest_obs_source": fastest_obs_source,
            "fastest_obs_age_min": fastest_obs_age,
            "day_max_c": safe_float(state.get("day_max")) if state else safe_float(thermal.get("day_max_c")),
            "day_max_time_local": state.get("day_max_time_local") or thermal.get("peak_local"),
            "day_state": day_info.get("state") or thermal.get("day_state"),
            "temperature_phase": day_info.get("temperature_phase") or thermal.get("temperature_phase"),
            "trading_bias": day_info.get("trading_bias") or thermal.get("trading_bias"),
            "thermal_movement": thermal.get("movement_status"),
            "warm60_c_h": safe_float(thermal.get("warm60_c_h")),
            "stall_h": safe_float(thermal.get("stall_h")),
            "actual_bucket": actual_bucket,
            "actual_bucket_unit": actual_bucket_unit or None,
            "actual_bucket_c": market_bucket_to_c(actual_bucket, actual_bucket_unit),
            "scanned_strikes": scanned_strikes_text,
            "actual_bucket_scanned": str(thermal.get("actual_bucket_scanned") or "").lower() == "true"
            if thermal
            else None,
            "thermal_opportunity": thermal.get("opportunity_class"),
            "thermal_issues": thermal.get("issues"),
            "thermal_next_action": thermal.get("next_action"),
            "topology_status": topology_status,
            "open_child_market_count": open_child_market_count,
            "event_closed": topology.get("event_closed"),
            "unit": topology.get("unit"),
            "preview_verdict": preview.get("preview_verdict"),
            "preview_action_candidate": preview.get("action_candidate"),
            "preview_blocking_gates": preview.get("blocking_gates"),
            "preview_blocking_reason": preview.get("blocking_reason"),
            "source_role": registry.get("source_role"),
            "primary_observed_source": registry.get("primary_observed_source"),
            "backup_observed_sources": registry.get("backup_observed_sources") or [],
            "settlement_reference_source": registry.get("settlement_reference_source"),
            "settlement_station_hint": registry.get("settlement_station_hint"),
            "bucket_rounding_mode": registry.get("bucket_rounding_mode"),
            "expected_peak_window_local": registry.get("expected_peak_window_local"),
            "known_failure_modes": registry.get("known_failure_modes") or [],
            "brain_truth_domain": registry.get("brain_truth_domain"),
            "settlement_detached": bool(registry.get("settlement_detached", True)),
            "settlement_rounding_rule": settlement.get("rounding_rule"),
            "settlement_day_window": settlement.get("official_day_window"),
            "settlement_note": settlement.get("settlement_note"),
        }
        status, issues = classify_row(row)
        conflict_class = normalized_conflict_class(issues)
        gate_grade = effective_brain_grade(
            raw_source_grade=row.get("source_grade"),
            issues=issues,
            policy_json=source_policy_json,
        )
        gate, confidence_cap, gate_reason = brain_gate_recommendation(
            effective_grade=gate_grade,
            conflict_class=conflict_class,
            issues=issues,
            policy_json=source_policy_json,
        )
        resolution_row = source_resolution_rows.get(icao, {})
        resolution_gate = str(resolution_row.get("brain_gate_recommendation") or "")
        resolution_grade = str(resolution_row.get("effective_brain_grade") or "").upper()
        resolution_conflict = str(resolution_row.get("conflict_class") or "")
        resolution_reason = str(resolution_row.get("brain_gate_reason") or "")
        resolution_cap = resolution_row.get("brain_gate_confidence_cap")
        resolution_confidence_cap = int(resolution_cap) if isinstance(resolution_cap, (int, float)) else None
        if gate == "source_repair_required" and resolution_gate in NON_HARD_GATES:
            if resolution_conflict:
                conflict_class = resolution_conflict
            if resolution_grade in {"A", "B", "C", "D", "F"}:
                gate_grade = resolution_grade
            gate = resolution_gate
            confidence_cap = resolution_confidence_cap if resolution_confidence_cap is not None else confidence_cap
            gate_reason = resolution_reason or gate_reason
        row["status"] = status
        row["issues"] = "|".join(issues)
        row["source_conflict_class"] = conflict_class
        row["effective_brain_grade"] = gate_grade
        row["brain_gate_recommendation"] = gate
        row["brain_gate_confidence_cap"] = confidence_cap
        row["brain_gate_reason"] = gate_reason
        if "actual_bucket_pending_intraday" in issues:
            row["next_action"] = "wait for first usable intraday day_max/actual bucket; keep no-trade"
        elif "actual_bucket_missing" in issues:
            row["next_action"] = "restore actual bucket/temperature trace before any trade decision"
        elif "actual_bucket_not_scanned" in issues:
            row["next_action"] = "scan actual bucket plus nearest upper/lower before any trade decision"
        elif "runtime_snapshot_stale" in issues:
            row["next_action"] = "restart or repair main runtime loop; keep live disabled"
        elif "weak_source_grade_D" in issues or "weak_source_grade_F" in issues:
            row["next_action"] = "block live; resolve source quality/conflict first"
        elif "source_conflict" in issues:
            row["next_action"] = "keep live blocked until source/nowcast conflict clears"
        elif "forecast_above_daymax_post_peak_edge" in issues:
            row["next_action"] = "treat forecast-above-daymax as post-peak edge candidate; require corridor price/source gates"
        elif "closeout_mode_active" in issues and len(issues) == 1:
            row["next_action"] = "closeout mode only; keep collecting settlement/exit evidence"
        elif issues:
            row["next_action"] = "review source and scan coverage before promotion"
        else:
            row["next_action"] = "ok"
        rows.append(row)

    status_counts = Counter(row["status"] for row in rows)
    gate_counts = Counter(str(row.get("brain_gate_recommendation") or "") for row in rows)
    conflict_counts = Counter(str(row.get("source_conflict_class") or "") for row in rows)
    issue_counts: Counter[str] = Counter()
    for row in rows:
        for issue in str(row.get("issues") or "").split("|"):
            if issue:
                issue_counts[issue] += 1

    return {
        "generated_at_utc": now.isoformat(),
        "mode": "source_response_integrity_audit_read_only",
        "source_paths": {
            "canonical_day_state": str(CANONICAL_DAY_STATE),
            "legacy_day_state": str(LEGACY_DAY_STATE),
            "runtime_state": str(RUNTIME_STATE),
            "source_thermal": str(SOURCE_THERMAL_CSV),
            "topology": str(TOPOLOGY_CSV),
            "preview": str(PREVIEW_CSV),
            "maturity": str(MATURITY_CSV),
            "source_registry_json": str(source_registry_json),
            "source_policy_json": str(source_policy_json),
            "settlement_adapter_json": str(settlement_adapter_json),
        },
        "summary": {
            "cities": len(rows),
            "active_polymarket_cities": len(active_icaos),
            "status_counts": dict(status_counts),
            "issue_counts": dict(issue_counts),
            "runtime_age_min": runtime_age,
            "runtime_cycle_status": runtime_cycle.get("cycle_status"),
            "legacy_state_conflicts": sum(1 for row in rows if row.get("legacy_state_conflict")),
            "actual_bucket_not_scanned": issue_counts.get("actual_bucket_not_scanned", 0),
            "weak_source_rows": issue_counts.get("weak_source_grade_D", 0) + issue_counts.get("weak_source_grade_F", 0),
            "brain_gate_counts": dict(gate_counts),
            "source_conflict_class_counts": dict(conflict_counts),
        },
        "rows": rows,
        "brain_truth_principle": "temperature_equals_heating_equals_time_of_day",
    }


def run_source_response_integrity_audit(
    *,
    output_json: Path = OUT_JSON,
    output_csv: Path = OUT_CSV,
    output_md: Path = OUT_MD,
) -> dict[str, Any]:
    payload = build_payload(source_conflict_resolution_json=SOURCE_CONFLICT_RESOLUTION_JSON)
    write_json(output_json, payload)
    write_csv(output_csv, payload["rows"])
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_source_response_integrity_audit()
    summary = payload["summary"]
    print(
        "source_response_integrity_audit "
        f"cities={summary['cities']} "
        f"status_counts={summary['status_counts']} "
        f"actual_bucket_not_scanned={summary['actual_bucket_not_scanned']} "
        f"report={OUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
