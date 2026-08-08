from __future__ import annotations

from copy import deepcopy
import gzip
import json
from pathlib import Path

from work.audit_wu_open_day_conflicts import build_payload


def conflict_row(
    *,
    station: str = "ZSQD",
    market_date: str = "2026-08-07",
    generation: str = "g1",
    captured: str = "2026-08-07T06:05:00Z",
    fast_observed: str = "2026-08-07T06:00:00Z",
    history_fetched: str = "2026-08-07T06:01:00Z",
    fast_max: float = 33.0,
    history_max: float = 36.0,
) -> dict:
    return {
        "icao": station,
        "local_date": market_date,
        "capture_generation_id": generation,
        "captured_at_utc": captured,
        "weather_facts": {
            "market_source_contract_v10": {
                "source_status": "operational_fast_available_history_conflict",
                "date_aligned": True,
                "market_station": station,
                "market_date": market_date,
                "market_temperature_unit": "C",
                "bucket_rule": "nearest_integer",
                "source_provenance": {
                    "wu_fast_current": {
                        "station": station,
                        "local_date": market_date,
                        "effective_running_daily_max_native": fast_max,
                        "observed_at_utc": fast_observed,
                        "collector_sha256": "fast-hash",
                    },
                    "wu_daily_history_confirm": {
                        "icao": station,
                        "target_local_date": market_date,
                        "source_summary_max_market_unit": history_max,
                        "fetched_at_utc": history_fetched,
                        "finalized": False,
                        "confirm_status": "current_day_summary_open",
                        "source_url": "https://example.test/history",
                    },
                },
            }
        },
    }


def write_jsonl(path: Path, rows: list[dict]) -> None:
    opener = gzip.open if path.suffix == ".gz" else path.open
    if path.suffix == ".gz":
        stream = opener(path, "wt", encoding="utf-8")
    else:
        stream = opener("w", encoding="utf-8")
    with stream:
        for row in rows:
            stream.write(json.dumps(row) + "\n")


def write_closeouts(path: Path, rows: list[dict]) -> None:
    passports = {
        f"{row['station']}|{row['market_date']}": row for row in rows
    }
    path.write_text(json.dumps({"passports": passports}), encoding="utf-8")


def final(station: str = "ZSQD", value: float = 36.0) -> dict:
    return {
        "station": station,
        "market_date": "2026-08-07",
        "status": "PROVEN",
        "source_finalized": True,
        "station_aligned": True,
        "date_aligned": True,
        "official_daily_max_market_unit": value,
        "official_daily_max_c": value,
        "official_source_unit": "C",
        "source_kind": "wu_daily_history",
        "collected_at_utc": "2026-08-08T01:00:00Z",
        "passport_sha256": "official-hash",
    }


def test_scores_unique_generations_and_deduplicates_market_rows(tmp_path: Path) -> None:
    archive = tmp_path / "books.jsonl.gz"
    first = conflict_row()
    second = conflict_row(
        generation="g2",
        captured="2026-08-07T07:05:00Z",
        fast_observed="2026-08-07T07:00:00Z",
        history_fetched="2026-08-07T07:01:00Z",
        fast_max=36.0,
        history_max=35.0,
    )
    write_jsonl(archive, [first, deepcopy(first), second])
    closeouts = tmp_path / "closeouts.json"
    write_closeouts(closeouts, [final(value=36.0)])

    payload = build_payload(
        archives=[archive], closeouts=closeouts,
        generated_at_utc="2026-08-08T10:00:00Z",
    )

    assert payload["summary"]["status"] == "PROVEN"
    assert payload["summary"]["accepted_unique_generations"] == 2
    assert payload["summary"]["candidate_jsonl_rows_decoded"] == 3
    assert payload["summary"]["duplicate_market_rows_deduplicated"] == 1
    day = payload["station_days"][0]
    assert day["first_conflict_outcome"] == "history_open_only_matches_final"
    assert day["last_conflict_outcome"] == "fast_only_matches_final"
    assert day["outcome_changed_between_first_and_last"] is True
    assert day["distinct_value_pair_count"] == 2
    score = payload["station_scorecard"][0]
    assert score["first_conflict_history_open_only_win_rate"] == 1.0
    assert score["last_conflict_fast_only_win_rate"] == 1.0
    assert payload["summary"]["station_days_with_changed_outcome"] == 1
    assert payload["auditor_code_sha256"] != "unavailable"
    assert payload["safety"]["decision_influence"] is False


def test_rejects_future_wrong_station_and_hko_evidence(tmp_path: Path) -> None:
    archive = tmp_path / "books.jsonl"
    future = conflict_row(fast_observed="2026-08-07T07:00:00Z")
    mismatch = conflict_row(generation="g2")
    mismatch["weather_facts"]["market_source_contract_v10"]["market_station"] = "ZBAA"
    hko = conflict_row(station="HKO", generation="g3")
    write_jsonl(archive, [future, mismatch, hko])
    closeouts = tmp_path / "closeouts.json"
    write_closeouts(closeouts, [final()])

    payload = build_payload(archives=[archive], closeouts=closeouts)

    assert payload["summary"]["status"] == "NO_EVIDENCE"
    assert payload["summary"]["accepted_unique_generations"] == 0
    assert payload["summary"]["rejection_counts"] == {
        "fast_observation_after_capture": 1,
        "contract_station_mismatch": 1,
        "hko_dedicated_contract_excluded": 1,
    }


def test_requires_later_final_and_marks_same_generation_contradiction(tmp_path: Path) -> None:
    archive = tmp_path / "books.jsonl"
    first = conflict_row()
    contradiction = conflict_row(fast_max=34.0)
    write_jsonl(archive, [first, contradiction])
    closeouts = tmp_path / "closeouts.json"
    pending = final()
    pending["status"] = "NO_EVIDENCE"
    pending["source_finalized"] = False
    write_closeouts(closeouts, [pending])

    payload = build_payload(archives=[archive], closeouts=closeouts)

    assert payload["summary"]["status"] == "BROKEN"
    assert payload["summary"]["broken_generation_count"] == 1
    assert payload["station_days"][0]["status"] == "NO_EVIDENCE"
    assert payload["station_days"][0]["last_conflict_outcome"] == "official_final_missing"


def test_accepts_lossless_legacy_celsius_history_value(tmp_path: Path) -> None:
    archive = tmp_path / "books.jsonl"
    row = conflict_row()
    history = row["weather_facts"]["market_source_contract_v10"]["source_provenance"][
        "wu_daily_history_confirm"
    ]
    history["source_summary_max_c"] = history.pop("source_summary_max_market_unit")
    write_jsonl(archive, [row])
    closeouts = tmp_path / "closeouts.json"
    write_closeouts(closeouts, [final(value=36.0)])

    payload = build_payload(archives=[archive], closeouts=closeouts)

    assert payload["summary"]["accepted_unique_generations"] == 1
    assert payload["station_days"][0]["last_conflict_outcome"] == (
        "history_open_only_matches_final"
    )


def test_rejects_two_degree_fahrenheit_without_frozen_interval_map(tmp_path: Path) -> None:
    archive = tmp_path / "books.jsonl"
    row = conflict_row()
    contract = row["weather_facts"]["market_source_contract_v10"]
    contract["market_temperature_unit"] = "F"
    write_jsonl(archive, [row])
    closeouts = tmp_path / "closeouts.json"
    write_closeouts(closeouts, [final()])

    payload = build_payload(archives=[archive], closeouts=closeouts)

    assert payload["summary"]["accepted_unique_generations"] == 0
    assert payload["summary"]["rejection_counts"] == {
        "non_celsius_bucket_contract_not_supported_v1": 1,
    }


def test_rejects_final_that_was_already_collected_before_conflict(tmp_path: Path) -> None:
    archive = tmp_path / "books.jsonl"
    write_jsonl(archive, [conflict_row()])
    closeouts = tmp_path / "closeouts.json"
    official = final()
    official["collected_at_utc"] = "2026-08-07T05:00:00Z"
    write_closeouts(closeouts, [official])

    payload = build_payload(archives=[archive], closeouts=closeouts)

    assert payload["summary"]["status"] == "BROKEN"
    assert payload["summary"]["broken_station_days"] == 1
    assert payload["station_days"][0]["last_conflict_outcome"] == (
        "official_final_not_later_than_conflict"
    )
