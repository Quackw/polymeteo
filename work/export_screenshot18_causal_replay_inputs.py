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
    ask_executable,
    causal_wu_join,
    compact_row,
    inspect_generation,
    load_wu_snapshots,
    number,
    rows,
    timestamp,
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
    return {
        "schema_version": "market_source_contract_v10",
        "source_status": "operational_available",
        "date_aligned": True,
        "market_station": station,
        "physical_pass_station": station,
        "settlement_station": station,
        "market_reference_source": "weather_underground_station_day_causal_snapshot",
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
        "decision_influence": False,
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
    output_dir: Path,
    calibration_loader: Callable[[str, str], Any],
) -> dict[str, Any]:
    station, local_date, original_generation, event_slug = key
    inspection = inspect_generation([compact_row(row) for row in group])
    decision_at = generation_decision_time(
        group, inspection.get("captured_at_utc")
    )
    wu = causal_wu_join(
        wu_index.get((station, local_date), []),
        inspection.get("captured_at_utc"),
        local_date,
    )
    if decision_at is None:
        return {"status": "NO_EVIDENCE", "reason": "capture_time_missing"}
    if not inspection["four_roles"] or not inspection["three_entry_asks"]:
        return {"status": "NO_EVIDENCE", "reason": "four_role_entry_books_missing"}
    if wu is None:
        return {"status": "NO_EVIDENCE", "reason": "causal_wu_source_missing"}
    if not group or _model_count(group[0]) < 2:
        return {"status": "NO_EVIDENCE", "reason": "causal_model_values_missing"}
    calibration = calibration_loader(station, local_date)
    if calibration is None or int(getattr(calibration, "sample_size", 0) or 0) <= 0:
        return {
            "status": "NO_EVIDENCE",
            "reason": "causal_probability_calibration_missing",
        }

    generation = _generation_identity(key)
    contract = _source_contract(station, local_date, decision_at, wu)
    prepared = []
    for original in group:
        row = dict(original)
        weather = dict(row.get("weather_facts") or {})
        weather.update({
            "market_source_contract_v10": contract,
            "date_aligned": True,
            "fresh": True,
            "observed_max_c": wu["max_c"],
            "source_snapshot_utc": wu["observed"].isoformat(),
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
        "causal_weather_observed_at_utc": wu["observed"].isoformat(),
        "causal_weather_captured_at_utc": wu["captured"].isoformat(),
        "official_settlement_joined": False,
        "official_final_joined": False,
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
    *,
    calibration_loader: Callable[[str, str], Any] | None = None,
) -> dict[str, Any]:
    if calibration_loader is None:
        calibration_loader = causal_calibration
    allowed = {
        (str(row.get("station") or "").upper(), str(row.get("local_date") or ""))
        for row in readiness.get("rows") or []
        if isinstance(row, Mapping)
        and row.get("causal_replay_readiness_status") == "PROVEN"
    }
    wu_index = load_wu_snapshots(wu_paths)
    output_dir.mkdir(parents=True, exist_ok=True)
    current_key: tuple[str, str, str, str] | None = None
    current_group: list[dict[str, Any]] = []
    seen: dict[tuple[str, str, str, str], str] = {}
    counts = {"EXPORTED": 0, "NO_EVIDENCE": 0, "BROKEN": 0}
    reasons: dict[str, int] = {}
    duplicate_generations_deduplicated = 0
    broken_examples: list[str] = []

    def flush() -> None:
        nonlocal current_key, current_group, duplicate_generations_deduplicated
        if current_key is None or not current_group:
            return
        digest = _group_digest(current_group)
        if current_key in seen:
            if seen[current_key] == digest:
                duplicate_generations_deduplicated += 1
            else:
                counts["BROKEN"] += 1
                reasons["conflicting_duplicate_generation"] = (
                    reasons.get("conflicting_duplicate_generation", 0) + 1
                )
                if len(broken_examples) < 10:
                    broken_examples.append("|".join(current_key))
        else:
            seen[current_key] = digest
            result = _flush_generation(
                current_key,
                current_group,
                wu_index=wu_index,
                output_dir=output_dir,
                calibration_loader=calibration_loader,
            )
            status = str(result["status"])
            counts[status] += 1
            if status != "EXPORTED":
                reason = str(result.get("reason") or "unknown")
                reasons[reason] = reasons.get(reason, 0) + 1
        current_key, current_group = None, []

    for path in archive_paths:
        for row in rows(path):
            station = str(row.get("icao") or "").upper()
            local_date = str(row.get("local_date") or "")
            if (station, local_date) not in allowed:
                continue
            weather = row.get("weather_facts") or {}
            raw_generation = str(
                row.get("capture_generation_id")
                or weather.get("weather_snapshot_utc")
                or weather.get("source_snapshot_utc")
                or row.get("captured_at_utc")
                or ""
            )
            if not raw_generation:
                continue
            original_generation = f"{path.resolve()}::{raw_generation}"
            event_slug = str(row.get("event_slug") or "")
            key = (station, local_date, original_generation, event_slug)
            if current_key is not None and key != current_key:
                flush()
            current_key = key
            current_group.append(row)
        flush()

    manifest = {
        "schema_version": "screenshot18_causal_replay_inputs_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "allowed_cases": sorted("|".join(key) for key in allowed),
        "counts": counts,
        "no_evidence_reasons": dict(sorted(reasons.items())),
        "duplicate_generations_deduplicated": duplicate_generations_deduplicated,
        "broken_examples": broken_examples,
        "negative_set_preserved": True,
        "settlement_used_at_decision_time": False,
        "official_final_used_at_decision_time": False,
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
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    result = export(
        read_json(args.readiness),
        args.archive,
        args.wu_snapshot,
        args.output_dir,
    )
    print(json.dumps(result["counts"], sort_keys=True))
    return 1 if result["counts"]["BROKEN"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
