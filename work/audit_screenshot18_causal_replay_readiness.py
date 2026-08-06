#!/usr/bin/env python3
"""Audit whether the 18 screenshot cases can be replayed without hindsight.

The audit streams the original cold order-book archives.  It distinguishes
legacy weather fields captured beside a book from the later, explicit
station/source contract.  The former remains useful diagnostic evidence but
must never silently become source-aligned v12 evidence.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import gzip
import json
import math
from pathlib import Path
import sys
from typing import Any, Callable, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DEFAULT_CASES = ROOT / "config/screenshot_18_control_cases.json"
DEFAULT_PEAKS = ROOT / "config/peak_timing_profiles.json"

from core.market_source_passports import market_source_passport  # noqa: E402
from forecast.normal_bucket_probabilities import (  # noqa: E402
    load_normal_error_calibration,
)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def timestamp(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def peak_profile_provenance(
    peak: Mapping[str, Any],
    global_generated_at_utc: str,
    target_local_date: str,
) -> dict[str, Any]:
    """Return strict, station-level provenance for a causal peak profile.

    Older profile rows inherit the generation timestamp of the immutable
    profile bundle.  A station row added later must carry its own timestamp;
    that timestamp overrides the bundle timestamp so a retrospective repair
    cannot become pre-decision evidence by accident.
    """

    station_generated = str(peak.get("profile_generated_at_utc") or "")
    effective_generated = station_generated or str(global_generated_at_utc or "")
    source_end_local_date = str(peak.get("source_end_local_date") or "")
    generated_before_target = bool(
        effective_generated
        and target_local_date
        and effective_generated[:10] < target_local_date
    )
    source_ends_before_target = bool(
        not source_end_local_date or source_end_local_date < target_local_date
    )
    return {
        "effective_generated_at_utc": effective_generated or None,
        "generation_scope": "station" if station_generated else "bundle",
        "source_end_local_date": source_end_local_date or None,
        "generated_before_target": generated_before_target,
        "source_ends_before_target": source_ends_before_target,
        "causal": bool(generated_before_target and source_ends_before_target),
    }


def rows(path: Path) -> Iterable[dict[str, Any]]:
    opener = gzip.open if path.suffix == ".gz" else open
    try:
        handle = opener(path, "rt", encoding="utf-8", errors="replace")
    except OSError:
        return
    with handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                yield row


def interval(row: Mapping[str, Any]) -> tuple[float | None, float | None]:
    value = row.get("bucket_interval_c")
    if not isinstance(value, Mapping):
        value = ((row.get("model_features") or {}).get("bucket_interval_c") or {})
    return number(value.get("low")), number(value.get("high"))


def inside(value: float, bounds: tuple[float | None, float | None]) -> bool:
    low, high = bounds
    return (low is None or value >= low) and (high is None or value < high)


def generation_key(row: Mapping[str, Any]) -> str:
    weather = row.get("weather_facts") or {}
    return str(
        row.get("capture_generation_id")
        or weather.get("weather_snapshot_utc")
        or weather.get("source_snapshot_utc")
        or row.get("captured_at_utc")
        or ""
    )


def compact_row(row: Mapping[str, Any]) -> dict[str, Any]:
    """Retain only replay evidence, not repeated multi-kilobyte model payloads."""

    weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), Mapping) else {}
    contract = (
        weather.get("market_source_contract_v10")
        if isinstance(weather.get("market_source_contract_v10"), Mapping)
        else None
    )
    features = row.get("model_features") if isinstance(row.get("model_features"), Mapping) else {}
    model_values = []
    forecast_models = []
    for source, field in (
        ("ifs", "tmax_c"),
        ("aifs", "tmax_c"),
        ("herbie", "adjusted_tmax_c"),
    ):
        source_row = features.get(source) if isinstance(features.get(source), Mapping) else {}
        value = number(source_row.get(field))
        if value is not None:
            model_values.append(value)
            forecast_models.append(source)
    return {
        "icao": row.get("icao"),
        "local_date": row.get("local_date"),
        "side": row.get("side"),
        "bucket_label": row.get("bucket_label"),
        "bucket_interval_c": row.get("bucket_interval_c")
        or features.get("bucket_interval_c"),
        "token_id": row.get("token_id"),
        "fetch_status": row.get("fetch_status"),
        "best_bid": row.get("best_bid"),
        "best_ask": row.get("best_ask"),
        "fill_1usd": row.get("fill_1usd"),
        "captured_at_utc": row.get("captured_at_utc"),
        "model_values_c": model_values,
        "forecast_models": forecast_models,
        "weather_facts": {
            "date_aligned": weather.get("date_aligned"),
            "fresh": weather.get("fresh"),
            "observed_max_c": weather.get("observed_max_c"),
            "source_snapshot_utc": weather.get("source_snapshot_utc"),
            "source": weather.get("source"),
            "observation_utc": weather.get("observation_utc"),
            "observation_age_minutes": weather.get("observation_age_minutes"),
            "observed_max_observation_id": weather.get("observed_max_observation_id"),
            "observation_preference": weather.get("observation_preference"),
            "source_quality_grade": weather.get("source_quality_grade"),
            "verification_ready": weather.get("verification_ready"),
            "stale_flags": list(weather.get("stale_flags") or []),
            "current_temp_c": weather.get("current_temp_c"),
            "market_source_contract_v10": dict(contract) if contract is not None else None,
        },
    }


def legacy_operational_source_evidence(
    row: Mapping[str, Any],
    *,
    decision_at: Any | None = None,
    max_age_minutes: float = 30.0,
) -> dict[str, Any] | None:
    """Validate a station observation that was frozen beside a legacy book.

    This is intentionally weaker than the settlement-aligned WU contract.  It
    can support a separate diagnostic replay lane, but never v12 promotion.
    The observation identity must bind the value to the same station and
    station-day, and the captured age must still be fresh at the last book.
    """

    weather = row.get("weather_facts")
    if not isinstance(weather, Mapping):
        return None
    station = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or "")
    source = str(weather.get("source") or "").strip()
    observation_id = str(weather.get("observed_max_observation_id") or "")
    observed_max_c = number(weather.get("observed_max_c"))
    captured = timestamp(row.get("captured_at_utc"))
    source_snapshot = timestamp(weather.get("source_snapshot_utc"))
    decision = timestamp(decision_at) if decision_at is not None else captured
    age_at_capture = number(weather.get("observation_age_minutes"))
    stale_flags = {str(value) for value in weather.get("stale_flags") or []}
    forbidden_stale = {
        "source_missing", "row_missing", "date_mismatch", "fetch_failed",
        "stale_metar",
    }
    if not all((station, local_date, source, observation_id)):
        return None
    if weather.get("date_aligned") is not True or weather.get("fresh") is not True:
        return None
    if weather.get("verification_ready") is not True or observed_max_c is None:
        return None
    if not observation_id.startswith(f"{station}|{local_date}|"):
        return None
    if captured is None or source_snapshot is None or decision is None:
        return None
    if source_snapshot > captured or captured > decision:
        return None
    if age_at_capture is None or age_at_capture < 0.0:
        return None
    age_at_decision = age_at_capture + (decision - captured).total_seconds() / 60.0
    if age_at_decision > max_age_minutes or stale_flags & forbidden_stale:
        return None
    return {
        "station": station,
        "local_date": local_date,
        "source": source,
        "source_snapshot_utc": source_snapshot,
        "captured_at_utc": captured,
        "decision_at_utc": decision,
        "observation_age_minutes": age_at_decision,
        "observed_max_c": observed_max_c,
        "current_temp_c": number(weather.get("current_temp_c")),
        "observed_max_observation_id": observation_id,
        "observation_preference": weather.get("observation_preference"),
        "source_quality_grade": weather.get("source_quality_grade"),
        "strict_settlement_source_aligned": False,
        "diagnostic_only": True,
    }


def quote_present(row: Mapping[str, Any] | None) -> bool:
    return bool(row and row.get("token_id") and row.get("fetch_status") == "ok")


def ask_executable(row: Mapping[str, Any] | None) -> bool:
    if not quote_present(row):
        return False
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), Mapping) else {}
    return fill.get("fully_filled") is True and number(fill.get("avg_price")) is not None


def bid_executable(row: Mapping[str, Any] | None) -> bool:
    return bool(quote_present(row) and number(row.get("best_bid")) is not None)


def inspect_generation(group: list[dict[str, Any]]) -> dict[str, Any]:
    first = group[0]
    weather = first.get("weather_facts") or {}
    observed = number(weather.get("observed_max_c"))
    yes = [row for row in group if str(row.get("side") or "").upper() == "YES"]
    yes.sort(key=lambda row: (-math.inf if interval(row)[0] is None else interval(row)[0]))
    current_index = next(
        (index for index, row in enumerate(yes) if observed is not None and inside(observed, interval(row))),
        None,
    )
    current_yes = yes[current_index] if current_index is not None else None
    current_no = None
    if current_yes is not None:
        label = str(current_yes.get("bucket_label") or "")
        current_no = next(
            (row for row in group if str(row.get("side") or "").upper() == "NO" and str(row.get("bucket_label") or "") == label),
            None,
        )
    plus1 = yes[current_index + 1] if current_index is not None and current_index + 1 < len(yes) else None
    plus2 = yes[current_index + 2] if current_index is not None and current_index + 2 < len(yes) else None
    roles = (current_yes, current_no, plus1, plus2)
    contract = weather.get("market_source_contract_v10")
    explicit_source = bool(
        isinstance(contract, Mapping)
        and contract.get("date_aligned") is True
        and number(contract.get("market_reference_max_c")) is not None
        and str(contract.get("source_status") or "") not in {
            "source_missing", "row_missing", "date_mismatch", "fetch_failed"
        }
    )
    legacy_weather = bool(
        weather.get("date_aligned") is True
        and weather.get("fresh") is True
        and observed is not None
        and weather.get("source_snapshot_utc")
    )
    legacy_operational = legacy_operational_source_evidence(first) is not None
    return {
        "four_roles": all(quote_present(row) for row in roles),
        "three_entry_asks": all(ask_executable(row) for row in (current_yes, plus1, plus2)),
        "current_no_ask": ask_executable(current_no),
        "all_exit_bids": all(bid_executable(row) for row in (current_yes, plus1, plus2)),
        "any_exit_bid": any(bid_executable(row) for row in (current_yes, plus1, plus2)),
        "explicit_source_contract": explicit_source,
        "legacy_weather": legacy_weather,
        "legacy_operational_source": legacy_operational,
        "model_value_count": len(first.get("model_values_c") or []),
        "forecast_models": sorted({
            str(model).lower()
            for row in group
            for model in row.get("forecast_models") or []
            if str(model).strip()
        }),
        "observed_max_c": observed,
        "captured_at_utc": first.get("captured_at_utc"),
    }


def load_wu_snapshots(paths: list[Path]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    index: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for path in paths:
        for row in rows(path):
            station = str(row.get("station") or "").upper()
            # The snapshot job may still carry the previous market_date after
            # the station has crossed local midnight.  Replay evidence belongs
            # to the station day printed by the source observation, not to the
            # collector's requested market day.
            local_date = str(row.get("observed_local_date") or "")
            captured = timestamp(row.get("captured_at_utc"))
            observed = timestamp(row.get("observed_at_utc"))
            native_max = number(row.get("effective_local_day_max_native"))
            unit = str(row.get("native_unit") or row.get("market_unit") or "C").upper()
            if not station or not local_date or captured is None or observed is None or native_max is None:
                continue
            max_c = (native_max - 32.0) * 5.0 / 9.0 if unit == "F" else native_max
            current_c = number(row.get("temp_c"))
            if current_c is None:
                current_native = number(row.get("temp_native"))
                current_c = (
                    (current_native - 32.0) * 5.0 / 9.0
                    if current_native is not None and unit == "F"
                    else current_native
                )
            index[(station, local_date)].append({
                "captured": captured, "observed": observed, "max_c": max_c,
                "current_c": current_c,
                "fetch_status": row.get("fetch_status"),
                "observed_local_date": row.get("observed_local_date"),
                "requested_market_date": row.get("market_date"),
            })
    for values in index.values():
        values.sort(key=lambda row: row["captured"])
    return index


def causal_wu_join(
    values: list[dict[str, Any]], decision_at: Any, local_date: str,
    *, max_age_minutes: float = 30.0,
) -> dict[str, Any] | None:
    decision = timestamp(decision_at)
    if decision is None:
        return None
    candidates = [
        row for row in values
        if row["captured"] <= decision
        and row["observed"] <= decision
        and row.get("fetch_status") == "ok"
        and str(row.get("observed_local_date") or "") == local_date
        and 0.0 <= (decision - row["observed"]).total_seconds() <= max_age_minutes * 60.0
    ]
    return max(candidates, key=lambda row: row["captured"]) if candidates else None


def resolved_tokens(cache: Mapping[str, Any]) -> set[str]:
    resolved: set[str] = set()
    for event in cache.values() if isinstance(cache, Mapping) else []:
        if not isinstance(event, Mapping) or event.get("resolution_status") != "resolved":
            continue
        for token, value in (event.get("token_settlements") or {}).items():
            if number(value) in {0.0, 1.0}:
                resolved.add(str(token))
    return resolved


def build(
    cases_payload: Mapping[str, Any], archive_paths: list[Path], peaks: Mapping[str, Any],
    settlement_cache: Mapping[str, Any], wu_snapshots: list[Path] | None = None,
    *, calibration_loader: Callable[[str, str], Any] | None = None,
) -> dict[str, Any]:
    if calibration_loader is None:
        calibration_loader = lambda station, local_date: load_normal_error_calibration(
            station, target_local_date=local_date,
        )
    cases = [row for row in cases_payload.get("cases") or [] if isinstance(row, Mapping)]
    wanted = {(str(row.get("station") or "").upper(), str(row.get("local_date") or "")) for row in cases}
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    archive_rows = defaultdict(int)
    for path in archive_paths:
        for row in rows(path):
            key = (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""))
            if key not in wanted:
                continue
            raw_generation = generation_key(row)
            # The legacy global and US collectors can legitimately capture
            # different books against the same weather snapshot.  Their
            # weather timestamp is not a market capture generation ID and
            # must never merge rows across archive origins.
            if not raw_generation:
                continue
            generation = f"{path.resolve()}::{raw_generation}"
            grouped[(key[0], key[1], generation)].append(compact_row(row))
            archive_rows[key] += 1
    settled_tokens = resolved_tokens(settlement_cache)
    wu_index = load_wu_snapshots(wu_snapshots or [])
    case_tokens: dict[tuple[str, str], set[str]] = defaultdict(set)
    for (station, local_date, _generation), values in grouped.items():
        case_tokens[(station, local_date)].update(
            str(row.get("token_id")) for row in values if row.get("token_id")
        )
    peak_generated = str(peaks.get("generated_at_utc") or "")
    report_rows = []
    for case in cases:
        station = str(case.get("station") or "").upper()
        local_date = str(case.get("local_date") or "")
        key = (station, local_date)
        inspections = [
            inspect_generation(value)
            for group_key, value in grouped.items()
            if group_key[:2] == key and value
        ]
        peak = ((peaks.get("stations") or {}).get(station) or {})
        peak_provenance = peak_profile_provenance(
            peak, peak_generated, local_date,
        )
        peak_causal = bool(
            int(peak.get("sample_count") or 0) >= 3
            and peak_provenance["causal"]
        )
        four = sum(row["four_roles"] for row in inspections)
        source = sum(row["explicit_source_contract"] for row in inspections)
        legacy = sum(row["legacy_weather"] for row in inspections)
        passport = market_source_passport(station)
        settlement_source = str(passport.settlement_source or "")
        expects_wu = "weather underground" in settlement_source.lower()
        for inspection in inspections:
            inspection["causal_reconstructed_source"] = bool(
                expects_wu
                and causal_wu_join(
                    wu_index.get(key, []),
                    inspection.get("captured_at_utc"),
                    local_date,
                )
                is not None
            )
            inspection["same_generation_replay_input"] = bool(
                inspection["four_roles"]
                and inspection["three_entry_asks"]
                and (
                    inspection["explicit_source_contract"]
                    or inspection["causal_reconstructed_source"]
                )
                and inspection["model_value_count"] >= 2
            )
        reconstructed_source = sum(
            row["causal_reconstructed_source"] for row in inspections
        )
        legacy_operational_source = sum(
            row["legacy_operational_source"] for row in inspections
        )
        entry = sum(row["four_roles"] and row["three_entry_asks"] for row in inspections)
        bid_ready = sum(row["four_roles"] and row["all_exit_bids"] for row in inspections)
        settlement_proven = bool(case_tokens[key] & settled_tokens)
        calibration = calibration_loader(station, local_date)
        calibration_sample_size = int(
            getattr(calibration, "sample_size", 0) or 0
        )
        forecast_models = sorted({
            model
            for inspection in inspections
            for model in inspection.get("forecast_models") or []
        })
        calibration_anchor_models = sorted({
            str(model).lower()
            for model in getattr(calibration, "anchor_models", ()) or ()
            if str(model).strip()
        })
        calibration_model_overlap = sorted(
            set(forecast_models) & set(calibration_anchor_models)
        )
        calibration_ready = bool(
            calibration_sample_size > 0 and calibration_model_overlap
        )
        if calibration_ready:
            calibration_status = "PROVEN"
            calibration_failure_reason = None
        elif calibration_sample_size > 0 and calibration_anchor_models and forecast_models:
            calibration_status = "BROKEN"
            calibration_failure_reason = "forecast_calibration_model_mismatch"
        else:
            calibration_status = "NO_EVIDENCE"
            calibration_failure_reason = "calibration_model_provenance_missing"
        source_ready = bool(source or reconstructed_source)
        same_generation_ready = sum(
            row["same_generation_replay_input"] for row in inspections
        )
        operational_diagnostic_same_generation_ready = sum(
            row["four_roles"]
            and row["three_entry_asks"]
            and row["legacy_operational_source"]
            and row["model_value_count"] >= 2
            for row in inspections
        )
        model_ready = sum(row["model_value_count"] >= 2 for row in inspections)
        causal_ready = bool(
            same_generation_ready and peak_causal and settlement_proven
            and calibration_ready
        )
        operational_diagnostic_ready = bool(
            operational_diagnostic_same_generation_ready
            and peak_causal and settlement_proven and calibration_ready
        )
        missing = []
        if not inspections:
            missing.append("primary_book_generations")
        if not four:
            missing.append("four_role_generation")
        if not source_ready:
            missing.append("causal_station_source_at_decision_time")
        if not model_ready:
            missing.append("causal_model_values_at_decision_time")
        if not calibration_ready:
            missing.append(
                "causal_probability_calibration_model_mismatch"
                if calibration_status == "BROKEN"
                else "causal_probability_calibration_before_target_date"
            )
        if not same_generation_ready:
            missing.append("same_generation_weather_model_books")
        if not peak_causal:
            missing.append("causal_station_peak_profile")
        if not settlement_proven:
            missing.append("official_token_settlement")
        diagnostic_missing = []
        if not inspections:
            diagnostic_missing.append("primary_book_generations")
        if not four:
            diagnostic_missing.append("four_role_generation")
        if not legacy_operational_source:
            diagnostic_missing.append("captured_station_operational_source_at_decision_time")
        if not model_ready:
            diagnostic_missing.append("causal_model_values_at_decision_time")
        if not calibration_ready:
            diagnostic_missing.append(
                "causal_probability_calibration_model_mismatch"
                if calibration_status == "BROKEN"
                else "causal_probability_calibration_before_target_date"
            )
        if not operational_diagnostic_same_generation_ready:
            diagnostic_missing.append("same_generation_operational_weather_model_books")
        if not peak_causal:
            diagnostic_missing.append("causal_station_peak_profile")
        if not settlement_proven:
            diagnostic_missing.append("official_token_settlement")
        report_rows.append({
            "station": station,
            "local_date": local_date,
            "city": case.get("city"),
            "archive_rows": archive_rows[key],
            "generations": len(inspections),
            "four_role_generations": four,
            "entry_ask_ready_generations": entry,
            "all_exit_bid_ready_generations": bid_ready,
            "any_exit_bid_generations": sum(row["any_exit_bid"] for row in inspections),
            "legacy_weather_generations": legacy,
            "explicit_source_contract_generations": source,
            "reconstructed_source_contract_generations": reconstructed_source,
            "legacy_operational_source_generations": legacy_operational_source,
            "model_ready_generations": model_ready,
            "same_generation_replay_ready_generations": same_generation_ready,
            "operational_diagnostic_same_generation_ready_generations": (
                operational_diagnostic_same_generation_ready
            ),
            "money_contract_ready_generations": (
                same_generation_ready if calibration_ready else 0
            ),
            "causal_probability_calibration": {
                "status": calibration_status,
                "failure_reason": calibration_failure_reason,
                "sample_size": calibration_sample_size,
                "method": getattr(calibration, "method", None),
                "source_sha256": getattr(calibration, "source_sha256", None),
                "forecast_models": forecast_models,
                "anchor_models": calibration_anchor_models,
                "compatible_models": calibration_model_overlap,
                "target_local_date": local_date,
            },
            "expected_settlement_source": settlement_source or None,
            "peak_profile": {
                "status": "PROVEN" if peak_causal else "NO_EVIDENCE",
                "sample_count": int(peak.get("sample_count") or 0),
                "p10_local": peak.get("p10_local"),
                "median_peak_local": peak.get("median_peak_local"),
                "p90_local": peak.get("p90_local"),
                "profile_generated_at_utc": peak_provenance[
                    "effective_generated_at_utc"
                ],
                "profile_generation_scope": peak_provenance[
                    "generation_scope"
                ],
                "source_end_local_date": peak_provenance[
                    "source_end_local_date"
                ],
                "generated_before_target": peak_provenance[
                    "generated_before_target"
                ],
                "source_ends_before_target": peak_provenance[
                    "source_ends_before_target"
                ],
            },
            "official_token_settlement": "PROVEN" if settlement_proven else "NO_EVIDENCE",
            "causal_replay_readiness_status": "PROVEN" if causal_ready else "NO_EVIDENCE",
            "missing_evidence": missing,
            "operational_diagnostic_replay_status": (
                "PROVEN" if operational_diagnostic_ready else "NO_EVIDENCE"
            ),
            "operational_diagnostic_missing_evidence": diagnostic_missing,
            "operational_diagnostic_is_not_v12_proof": True,
            "legacy_diagnostic_only": bool(legacy and not source_ready),
        })
    counts = {status: sum(row["causal_replay_readiness_status"] == status for row in report_rows) for status in ("PROVEN", "NO_EVIDENCE", "BROKEN")}
    return {
        "schema_version": "screenshot18_causal_replay_readiness_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "case_count": len(report_rows),
        "status_counts": counts,
        "negative_set_preserved": True,
        "winner_only_selection": False,
        "rows": report_rows,
        "safety": {
            "paper_only": True, "shadow_only": True, "decision_influence": False,
            "orders_sent": False, "telegram_sent": False, "live_changed": False,
            "risk_changed": False,
        },
        "interpretation": {
            "legacy_weather_is_not_v12_source_proof": True,
            "missing_bid_is_not_fabricated": True,
            "settlement_used_after_decision_only": True,
            "money_contract_requires_causal_probability_calibration": True,
            "legacy_operational_diagnostic_is_not_source_aligned_v12_proof": True,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--archive", type=Path, action="append", required=True)
    parser.add_argument("--peak-profiles", type=Path, default=DEFAULT_PEAKS)
    parser.add_argument("--settlement-cache", type=Path, required=True)
    parser.add_argument("--wu-snapshot", type=Path, action="append", default=[])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    payload = build(
        read_json(args.cases), args.archive, read_json(args.peak_profiles),
        read_json(args.settlement_cache), args.wu_snapshot,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"cases": payload["case_count"], "statuses": payload["status_counts"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
