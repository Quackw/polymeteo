#!/usr/bin/env python3
"""Export source-aligned historical atomic passports without hindsight.

Only generations already marked PROVEN by the screenshot-18 readiness audit
are considered.  The exporter streams the cold books, joins the latest WU
station-day observation that existed at the capture time, and builds the same
atomic probability passport used by the current shadow runtime.  Settlement
and official final data are deliberately absent from every exported decision
snapshot and are joined only by the replay scorer after all decisions.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any, Callable, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.atomic_probability_passport import build_atomic_probability_passport  # noqa: E402
from forecast.normal_bucket_probabilities import load_normal_error_calibration  # noqa: E402
from work.audit_screenshot18_causal_replay_readiness import (  # noqa: E402
    RAW_WU_STATION_DAY_FORMAT,
    archive_generation_groups,
    ask_executable,
    causal_model_join,
    causal_wu_join,
    compact_row,
    inspect_generation,
    legacy_operational_source_evidence,
    load_model_histories,
    load_wu_snapshots,
    normalized_bucket_interval_c,
    number,
    rows,
    timestamp,
    wu_input_format,
)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def _file_provenance(path: Path) -> dict[str, Any]:
    """Return a reproducible identity for one causal input file.

    A path and mtime alone are not enough: cold archives can be replaced or
    regenerated under the same name.  Hashing is intentionally performed by
    the exporter so every replay manifest identifies the exact bytes used.
    """

    resolved = path.expanduser().resolve()
    try:
        stat = resolved.stat()
    except OSError as exc:
        return {
            "path": str(resolved),
            "status": "NO_EVIDENCE",
            "reason": f"input_unreadable:{exc.__class__.__name__}",
        }
    digest = hashlib.sha256()
    try:
        with resolved.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        return {
            "path": str(resolved),
            "size_bytes": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "status": "NO_EVIDENCE",
            "reason": f"input_hash_failed:{exc.__class__.__name__}",
        }
    return {
        "path": str(resolved),
        "size_bytes": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "sha256": digest.hexdigest(),
        "status": "PROVEN",
    }


def _wu_file_provenance(path: Path) -> dict[str, Any]:
    provenance = _file_provenance(path)
    provenance["source_format"] = wu_input_format(path)
    provenance["raw_station_day_adapter"] = (
        provenance["source_format"] == RAW_WU_STATION_DAY_FORMAT
    )
    return provenance


def causal_calibration(station: str, local_date: str) -> Any:
    return load_normal_error_calibration(
        station,
        target_local_date=local_date,
    )


def _model_count(row: Mapping[str, Any]) -> int:
    features = row.get("model_features") if isinstance(row.get("model_features"), Mapping) else {}
    return sum(
        number((features.get(source) or {}).get(field)) is not None
        for source, field in (
            ("ifs", "tmax_c"),
            ("aifs", "tmax_c"),
            ("herbie", "adjusted_tmax_c"),
        )
    )


def _source_contract(
    station: str,
    local_date: str,
    decision_at: datetime,
    wu: Mapping[str, Any],
) -> dict[str, Any]:
    observed = wu["observed"]
    fetched = wu["captured"]
    observation_age = max(0.0, (decision_at - observed).total_seconds() / 60.0)
    fetch_age = max(0.0, (decision_at - fetched).total_seconds() / 60.0)
    source_input_format = wu.get("source_input_format")
    return {
        "schema_version": "market_source_contract_v10",
        "source_status": "operational_available",
        "date_aligned": True,
        "market_station": station,
        "physical_pass_station": station,
        "settlement_station": station,
        "market_reference_source": (
            "weather_underground_station_day_causal_raw"
            if source_input_format == RAW_WU_STATION_DAY_FORMAT
            else "weather_underground_station_day_causal_snapshot"
        ),
        "market_reference_max_c": wu["max_c"],
        "operational_running_daily_max_c": wu["max_c"],
        "market_current_temp_c": wu.get("current_c"),
        "market_final_daily_max_c": None,
        "source_local_date": local_date,
        "source_observed_at_utc": observed.isoformat(),
        "source_fetched_at_utc": fetched.isoformat(),
        "observation_age_minutes": round(observation_age, 6),
        "source_age_minutes": round(observation_age, 6),
        "fetch_age_minutes": round(fetch_age, 6),
        "bucket_rule": "one_decimal_floor" if station == "HKO" else "market_intervals",
        "source_input_format": source_input_format,
        "source_input_path": wu.get("source_input_path"),
        "source_input_sha256": wu.get("source_input_sha256"),
        "source_transaction_at_utc": wu.get("source_transaction_at_utc"),
        "source_file_mtime_utc": wu.get("source_file_mtime_utc"),
        "decision_influence": False,
    }


def _legacy_operational_source_contract(
    station: str,
    local_date: str,
    evidence: Mapping[str, Any],
) -> dict[str, Any]:
    """Build a diagnostic-only contract from weather frozen with the books."""

    source_snapshot = evidence["source_snapshot_utc"]
    return {
        "schema_version": "market_source_contract_v10",
        "source_status": "legacy_operational_diagnostic_only",
        "date_aligned": True,
        "market_station": station,
        "physical_pass_station": station,
        "settlement_station": station,
        "market_reference_source": "legacy_operational_station_source",
        "market_reference_max_c": evidence["observed_max_c"],
        "operational_running_daily_max_c": evidence["observed_max_c"],
        "market_current_temp_c": evidence.get("current_temp_c"),
        "market_final_daily_max_c": None,
        "source_local_date": local_date,
        "source_observed_at_utc": None,
        "source_fetched_at_utc": source_snapshot.isoformat(),
        "observation_age_minutes": round(
            float(evidence["observation_age_minutes"]), 6
        ),
        "source_age_minutes": round(
            float(evidence["observation_age_minutes"]), 6
        ),
        "fetch_age_minutes": round(
            max(
                0.0,
                (
                    evidence["decision_at_utc"] - source_snapshot
                ).total_seconds() / 60.0,
            ),
            6,
        ),
        "bucket_rule": "one_decimal_floor" if station == "HKO" else "market_intervals",
        "legacy_operational_source": evidence.get("source"),
        "legacy_observed_max_observation_id": evidence.get(
            "observed_max_observation_id"
        ),
        "legacy_observation_time_status": "captured_age_only",
        "strict_settlement_source_aligned": False,
        "diagnostic_only": True,
        "decision_influence": False,
    }


def _diagnostic_operational_weather_context(
    row: Mapping[str, Any],
) -> dict[str, Any]:
    """Retain the causal weather fields needed by the existing physics core.

    The legacy book archive did not contain a fifth-layer decision journal,
    but it did freeze a station observation beside every book.  Keeping this
    compact subset lets a separate diagnostic replay evaluate that observation
    with the canonical aviation-weather function.  It is provenance only and
    never changes the atomic source contract or strict v12 evidence.
    """

    weather = (
        row.get("weather_facts")
        if isinstance(row.get("weather_facts"), Mapping)
        else {}
    )
    fields = (
        "observation_utc", "weather_snapshot_utc", "source_snapshot_utc",
        "observation_age_minutes", "observation_cadence_minutes",
        "local_time", "day_state", "time_of_day_phase", "temperature_phase",
        "closeout_mode", "current_temp_c", "observed_max_c", "remaining_gain_c",
        "trend_15m_c", "trend_30m_c", "trend_60m_c",
        "cloud_cover_category", "cloud_cover_pct", "low_cloud_pct",
        "sun_shortwave_wm2", "clear_sky_shortwave_wm2",
        "cloud_cover_change_30m_pct", "shortwave_change_30m_wm2",
        "humidity_pct", "dewpoint_c", "wind_speed_knots", "wind_gust_knots",
        "wind_direction_deg", "precip_mm_h", "cape_jkg", "lifted_index",
        "t850_c", "t925_c", "phenomena", "recent_precipitation_60m",
        "sea_breeze_arrived", "cold_advection", "minutes_to_window_end",
        "source_conflict_flags", "verification_ready", "date_aligned", "fresh",
    )
    return {
        "icao": str(row.get("icao") or "").upper(),
        "local_date": str(row.get("local_date") or ""),
        **{field: weather.get(field) for field in fields},
    }


def _generation_identity(key: tuple[str, str, str, str]) -> str:
    return "historical-" + hashlib.sha256("|".join(key).encode("utf-8")).hexdigest()[:24]


def _group_digest(group: list[dict[str, Any]]) -> str:
    material = [compact_row(row) for row in group]
    return hashlib.sha256(
        json.dumps(
            material,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def _quote_time(value: Any) -> datetime | None:
    """Parse exchange epoch timestamps without pretending they predate capture."""

    if value is None:
        return None
    text = str(value).strip()
    try:
        numeric = float(text)
    except ValueError:
        return timestamp(text)
    if numeric > 10_000_000_000:
        numeric /= 1000.0
    try:
        return datetime.fromtimestamp(numeric, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def generation_decision_time(
    group: list[dict[str, Any]], fallback: Any,
) -> datetime | None:
    """A generation is actionable only after its last constituent book exists."""

    moments = [timestamp(fallback)]
    for row in group:
        moments.extend((
            timestamp(row.get("captured_at_utc")),
            _quote_time(row.get("book_timestamp")),
        ))
    available = [moment for moment in moments if moment is not None]
    return max(available) if available else None


def _flush_generation(
    key: tuple[str, str, str, str],
    group: list[dict[str, Any]],
    *,
    wu_index: Mapping[tuple[str, str], list[dict[str, Any]]],
    model_index: Mapping[tuple[str, str], list[dict[str, Any]]],
    output_dir: Path,
    calibration_loader: Callable[[str, str], Any],
    source_mode: str,
) -> dict[str, Any]:
    station, local_date, original_generation, event_slug = key
    compact = [compact_row(row) for row in group]
    inspection = inspect_generation(compact)
    decision_at = generation_decision_time(
        group, inspection.get("captured_at_utc")
    )
    wu = None
    legacy_operational = None
    if source_mode == "strict_settlement_aligned":
        wu = causal_wu_join(
            wu_index.get((station, local_date), []),
            decision_at,
            local_date,
        )
    elif source_mode == "legacy_operational_diagnostic":
        legacy_operational = legacy_operational_source_evidence(
            group[0], decision_at=decision_at,
        )
    if decision_at is None:
        return {"status": "NO_EVIDENCE", "reason": "capture_time_missing"}
    models = causal_model_join(
        model_index.get((station, local_date), []), decision_at,
    )
    observed_for_roles = (
        wu.get("max_c") if wu is not None
        else legacy_operational.get("observed_max_c")
        if legacy_operational is not None
        else None
    )
    inspection = inspect_generation(
        compact,
        observed_max_c=observed_for_roles,
        external_models=models,
    )
    if not inspection["four_roles"] or not inspection["three_entry_asks"]:
        return {"status": "NO_EVIDENCE", "reason": "four_role_entry_books_missing"}
    if source_mode == "strict_settlement_aligned" and wu is None:
        return {"status": "NO_EVIDENCE", "reason": "causal_wu_source_missing"}
    if source_mode == "legacy_operational_diagnostic" and legacy_operational is None:
        return {
            "status": "NO_EVIDENCE",
            "reason": "captured_station_operational_source_missing",
        }
    if source_mode not in {
        "strict_settlement_aligned", "legacy_operational_diagnostic",
    }:
        return {"status": "BROKEN", "reason": "unknown_replay_source_mode"}
    if not group or (len(models) < 2 and _model_count(group[0]) < 2):
        return {"status": "NO_EVIDENCE", "reason": "causal_model_values_missing"}
    calibration = calibration_loader(station, local_date)
    if calibration is None or int(getattr(calibration, "sample_size", 0) or 0) <= 0:
        return {
            "status": "NO_EVIDENCE",
            "reason": "causal_probability_calibration_missing",
        }
    forecast_models = {
        str(model).lower()
        for model in inspection.get("forecast_models") or []
        if str(model).strip()
    }
    calibration_anchor_models = {
        str(model).lower()
        for model in getattr(calibration, "anchor_models", ()) or ()
        if str(model).strip()
    }
    if not calibration_anchor_models:
        return {
            "status": "NO_EVIDENCE",
            "reason": "causal_probability_calibration_anchor_models_missing",
        }
    if forecast_models.isdisjoint(calibration_anchor_models):
        return {
            "status": "BROKEN",
            "reason": "causal_probability_calibration_model_mismatch",
        }

    generation = _generation_identity(key)
    assert wu is not None or legacy_operational is not None
    contract = (
        _source_contract(station, local_date, decision_at, wu)
        if wu is not None
        else _legacy_operational_source_contract(
            station, local_date, legacy_operational
        )
    )
    observed_max_c = (
        wu["max_c"] if wu is not None
        else legacy_operational["observed_max_c"]
    )
    source_snapshot_utc = (
        wu["observed"].isoformat() if wu is not None
        else legacy_operational["source_snapshot_utc"].isoformat()
    )
    prepared = []
    for original in group:
        row = dict(original)
        row["bucket_interval_c"] = normalized_bucket_interval_c(row)
        row["bucket_label"] = row.get("bucket_label") or (
            str(row.get("bucket_c")) if row.get("bucket_c") is not None else None
        )
        features = dict(row.get("model_features") or {})
        for model, value in models.items():
            features[model] = {"tmax_c": value}
        row["model_features"] = features
        weather = dict(row.get("weather_facts") or {})
        weather.update({
            "market_source_contract_v10": contract,
            "date_aligned": True,
            "fresh": True,
            "observed_max_c": observed_max_c,
            "source_snapshot_utc": source_snapshot_utc,
        })
        row.update({
            "icao": station,
            "local_date": local_date,
            "event_slug": event_slug,
            "capture_generation_id": generation,
            "captured_at_utc": decision_at.isoformat(),
            "weather_facts": weather,
        })
        prepared.append(row)
    source = {
        "schema_version": "temperature_ladder_books_latest_v2",
        "capture_generation_id": generation,
        "captured_at_utc": decision_at.isoformat(),
        "row_count": len(prepared),
        "rows": prepared,
        "safety": {
            "paper_only": True,
            "live_enabled": False,
            "orders_sent": False,
            "telegram_sent": False,
            "risk_changed": False,
        },
    }
    atomic = build_atomic_probability_passport(
        source,
        calibration_loader=lambda _station, _date: calibration,
        reference_utc=decision_at,
        max_snapshot_age_minutes=20.0,
    )
    matching = [
        event for event in atomic.get("events") or []
        if event.get("icao") == station and event.get("local_date") == local_date
    ]
    if not matching or any(event.get("source_status") != "complete" for event in matching):
        return {
            "status": "NO_EVIDENCE",
            "reason": "atomic_passport_not_complete",
            "source_missing": [event.get("source_missing") for event in matching],
        }
    atomic["events"] = matching
    atomic["event_count"] = len(matching)
    atomic["historical_replay_provenance"] = {
        "station": station,
        "local_date": local_date,
        "original_generation_key": original_generation,
        "decision_at_after_last_book_utc": decision_at.isoformat(),
        "replay_source_mode": source_mode,
        "strict_settlement_source_aligned": (
            source_mode == "strict_settlement_aligned"
        ),
        "diagnostic_only": source_mode != "strict_settlement_aligned",
        "diagnostic_operational_weather_context": (
            _diagnostic_operational_weather_context(group[0])
            if source_mode == "legacy_operational_diagnostic"
            else None
        ),
        "causal_weather_observed_at_utc": (
            wu["observed"].isoformat() if wu is not None else None
        ),
        "causal_weather_captured_at_utc": (
            wu["captured"].isoformat() if wu is not None
            else legacy_operational["source_snapshot_utc"].isoformat()
        ),
        "causal_weather_source_input_format": (
            wu.get("source_input_format") if wu is not None else None
        ),
        "causal_weather_source_input_path": (
            wu.get("source_input_path") if wu is not None else None
        ),
        "causal_weather_source_input_sha256": (
            wu.get("source_input_sha256") if wu is not None else None
        ),
        "causal_weather_source_transaction_at_utc": (
            wu.get("source_transaction_at_utc") if wu is not None else None
        ),
        "causal_weather_source_file_mtime_utc": (
            wu.get("source_file_mtime_utc") if wu is not None else None
        ),
        "official_settlement_joined": False,
        "official_final_joined": False,
        "forecast_models": sorted(forecast_models),
        "calibration_anchor_models": sorted(calibration_anchor_models),
        "calibration_model_compatibility": "PROVEN",
        "decision_influence": False,
    }
    filename = (
        decision_at.strftime("%Y%m%dT%H%M%SZ")
        + f"_{station}_{generation[-12:]}.json"
    )
    atomic_json(output_dir / filename, atomic)
    return {"status": "EXPORTED", "path": filename}


def export(
    readiness: Mapping[str, Any],
    archive_paths: Iterable[Path],
    wu_paths: list[Path],
    output_dir: Path,
    model_paths: list[Path] | None = None,
    *,
    calibration_loader: Callable[[str, str], Any] | None = None,
    include_operational_diagnostic: bool = False,
    readiness_path: Path | None = None,
) -> dict[str, Any]:
    if calibration_loader is None:
        calibration_loader = causal_calibration
    archive_paths = list(archive_paths)
    wu_paths = list(wu_paths)
    model_paths = list(model_paths or [])
    allowed: dict[tuple[str, str], str] = {}
    for row in readiness.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        key = (
            str(row.get("station") or "").upper(),
            str(row.get("local_date") or ""),
        )
        if not all(key):
            continue
        if row.get("causal_replay_readiness_status") == "PROVEN":
            allowed[key] = "strict_settlement_aligned"
        elif (
            include_operational_diagnostic
            and row.get("operational_diagnostic_replay_status") == "PROVEN"
        ):
            allowed[key] = "legacy_operational_diagnostic"
    wu_index = load_wu_snapshots(wu_paths)
    model_index = load_model_histories(model_paths)
    output_dir.mkdir(parents=True, exist_ok=True)
    counts = {"EXPORTED": 0, "NO_EVIDENCE": 0, "BROKEN": 0}
    reasons: dict[str, int] = {}
    case_counts: dict[str, dict[str, int]] = defaultdict(
        lambda: {"EXPORTED": 0, "NO_EVIDENCE": 0, "BROKEN": 0}
    )
    case_reasons: dict[str, dict[str, int]] = defaultdict(dict)
    duplicate_generations_deduplicated = 0
    broken_examples: list[str] = []

    for path in archive_paths:
        for original_generation, group in archive_generation_groups(
            path, set(allowed),
        ):
            if not group:
                continue
            station = str(group[0].get("icao") or "").upper()
            local_date = str(group[0].get("local_date") or "")
            if (station, local_date) not in allowed:
                continue
            event_slug = str(group[0].get("event_slug") or "")
            key = (station, local_date, original_generation, event_slug)
            case_id = f"{station}|{local_date}"
            result = _flush_generation(
                key,
                group,
                wu_index=wu_index,
                model_index=model_index,
                output_dir=output_dir,
                calibration_loader=calibration_loader,
                source_mode=allowed[(station, local_date)],
            )
            status = str(result["status"])
            counts[status] += 1
            case_counts[case_id][status] += 1
            if status != "EXPORTED":
                reason = str(result.get("reason") or "unknown")
                reasons[reason] = reasons.get(reason, 0) + 1
                case_reasons[case_id][reason] = (
                    case_reasons[case_id].get(reason, 0) + 1
                )

    manifest = {
        "schema_version": "screenshot18_causal_replay_inputs_v3",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "input_provenance": {
            "readiness": (
                _file_provenance(readiness_path)
                if readiness_path is not None
                else {
                    "status": "NO_EVIDENCE",
                    "reason": "readiness_path_not_provided",
                }
            ),
            "archives": [_file_provenance(path) for path in archive_paths],
            "wu_snapshots": [_wu_file_provenance(path) for path in wu_paths],
            "model_histories": [_file_provenance(path) for path in model_paths],
        },
        "allowed_cases": sorted(
            [
                {"case": "|".join(key), "source_mode": mode}
                for key, mode in allowed.items()
            ],
            key=lambda row: row["case"],
        ),
        "counts": counts,
        "case_counts": {
            case_id: values for case_id, values in sorted(case_counts.items())
        },
        "case_no_evidence_reasons": {
            case_id: dict(sorted(values.items()))
            for case_id, values in sorted(case_reasons.items())
        },
        "no_evidence_reasons": dict(sorted(reasons.items())),
        "duplicate_generations_deduplicated": duplicate_generations_deduplicated,
        "broken_examples": broken_examples,
        "negative_set_preserved": True,
        "settlement_used_at_decision_time": False,
        "official_final_used_at_decision_time": False,
        "includes_operational_diagnostic": include_operational_diagnostic,
        "operational_diagnostic_is_not_v12_proof": True,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }
    atomic_json(output_dir / "manifest.json", manifest)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--readiness", type=Path, required=True)
    parser.add_argument("--archive", type=Path, action="append", required=True)
    parser.add_argument("--wu-snapshot", type=Path, action="append", required=True)
    parser.add_argument("--model-history", type=Path, action="append", default=[])
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--include-operational-diagnostic", action="store_true")
    args = parser.parse_args()
    result = export(
        read_json(args.readiness),
        args.archive,
        args.wu_snapshot,
        args.output_dir,
        args.model_history,
        include_operational_diagnostic=args.include_operational_diagnostic,
        readiness_path=args.readiness,
    )
    print(json.dumps(result["counts"], sort_keys=True))
    return 1 if result["counts"]["BROKEN"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
