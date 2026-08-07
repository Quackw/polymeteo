from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

from work.audit_screenshot18_causal_replay_readiness import (
    archive_generation_groups, build, causal_model_join, causal_wu_join,
    compact_row, inspect_generation,
    load_model_histories, load_wu_snapshots, normalized_bucket_interval_c,
    peak_profile_provenance,
)


def _raw_wu_payload(
    *, station: str = "OPKC", location_station: str | None = None,
    transaction_at: str = "2026-07-30T19:01:47.150000+00:00",
    observed_at: str = "2026-07-30T19:00:00+00:00",
    temp_c: float = 30.0,
):
    transaction = datetime.fromisoformat(transaction_at).astimezone(timezone.utc)
    observed = datetime.fromisoformat(observed_at).astimezone(timezone.utc)
    location = location_station or station
    return {
        "metadata": {
            "location_id": f"{location}:9:PK",
            "status_code": 200,
            "transaction_id": f"{int(transaction.timestamp() * 1000)}:test",
            "units": "m",
        },
        "observations": [{
            "key": station,
            "obs_id": station,
            "temp": temp_c,
            "valid_time_gmt": int(observed.timestamp()),
        }],
    }


def _set_mtime(path: Path, value: str) -> None:
    epoch = datetime.fromisoformat(value).astimezone(timezone.utc).timestamp()
    os.utime(path, (epoch, epoch))


def quote(side: str, label: str, low, high, token: str, *, bid=0.2, ask=0.3):
    return {
        "icao": "TEST", "local_date": "2026-07-31", "city": "Test",
        "capture_generation_id": "g1", "captured_at_utc": "2026-07-31T10:00:00Z",
        "side": side, "bucket_label": label, "bucket_interval_c": {"low": low, "high": high},
        "token_id": token, "fetch_status": "ok", "best_bid": bid, "best_ask": ask,
        "fill_1usd": {"fully_filled": True, "avg_price": ask},
        "model_features": {
            "ifs": {"tmax_c": 31.0},
            "aifs": {"tmax_c": 31.4},
        },
        "weather_facts": {
            "date_aligned": True, "fresh": True, "observed_max_c": 30.2,
            "source_snapshot_utc": "2026-07-31T09:59:00Z",
            "market_source_contract_v10": {
                "date_aligned": True, "source_status": "operational_available",
                "market_reference_max_c": 30.2,
            },
        },
    }


def generation():
    rows = []
    for label, low, high in (("30", 29.5, 30.5), ("31", 30.5, 31.5), ("32", 31.5, 32.5)):
        rows.append(quote("YES", label, low, high, f"y{label}"))
        rows.append(quote("NO", label, low, high, f"n{label}"))
    return rows


def test_generation_requires_real_four_roles_and_exit_bids():
    result = inspect_generation(generation())
    assert result["four_roles"] is True
    assert result["three_entry_asks"] is True
    assert result["all_exit_bids"] is True
    assert result["explicit_source_contract"] is True


def test_legacy_native_intervals_are_normalized_without_changing_identity():
    fahrenheit = {
        "bucket_c": 68,
        "market_unit": "F",
        "bucket_interval_market_unit": {"low": 67.5, "high": 69.5, "unit": "F"},
    }
    celsius = {
        "bucket_c": 31,
        "bucket_label": "31",
        "market_unit": "C",
    }

    assert normalized_bucket_interval_c(fahrenheit) == {
        "low": (67.5 - 32.0) * 5.0 / 9.0,
        "high": (69.5 - 32.0) * 5.0 / 9.0,
    }
    assert normalized_bucket_interval_c(celsius) == {"low": 30.5, "high": 31.5}


def test_missing_legacy_labels_match_yes_and_no_by_interval_identity():
    rows = []
    for bucket in (30, 31, 32):
        for side in ("YES", "NO"):
            row = quote(side, str(bucket), bucket - 0.5, bucket + 0.5, f"{side}{bucket}")
            row["bucket_label"] = None
            row["bucket_c"] = bucket
            row["bucket_interval_c"] = None
            row["market_unit"] = "C"
            rows.append(compact_row(row))

    result = inspect_generation(rows)

    assert result["four_roles"] is True
    assert result["three_entry_asks"] is True


def test_legacy_collector_batch_can_span_adjacent_book_seconds(tmp_path):
    raw = generation()
    for index, row in enumerate(raw):
        row.pop("capture_generation_id")
        row["event_slug"] = "test-day"
        row["captured_at_utc"] = (
            "2026-07-31T10:00:00Z" if index < 3
            else "2026-07-31T10:00:01Z"
        )
    archive = tmp_path / "books.jsonl"
    archive.write_text(
        "\n".join(__import__("json").dumps(row) for row in raw) + "\n"
    )

    groups = list(archive_generation_groups(archive, {("TEST", "2026-07-31")}))

    assert len(groups) == 1
    assert len(groups[0][1]) == 6
    assert inspect_generation([compact_row(row) for row in groups[0][1]])[
        "four_roles"
    ] is True


def test_missing_bid_stays_non_executable():
    rows = generation()
    rows[2]["best_bid"] = None
    result = inspect_generation(rows)
    assert result["four_roles"] is True
    assert result["all_exit_bids"] is False
    assert result["any_exit_bid"] is True


def test_legacy_weather_does_not_become_v12_source_proof():
    rows = generation()
    for row in rows:
        row["weather_facts"].pop("market_source_contract_v10")
    result = inspect_generation(rows)
    assert result["legacy_weather"] is True
    assert result["explicit_source_contract"] is False


def test_station_bound_legacy_weather_is_diagnostic_only():
    rows = generation()
    for row in rows:
        row["weather_facts"].pop("market_source_contract_v10")
        row["weather_facts"].update({
            "source": "NOAA txt",
            "observation_age_minutes": 4.0,
            "observed_max_observation_id": "TEST|2026-07-31|30.2|09:55",
            "verification_ready": True,
            "stale_flags": [],
        })
    result = inspect_generation(rows)
    assert result["legacy_operational_source"] is True
    assert result["explicit_source_contract"] is False


def test_legacy_operational_source_rejects_wrong_station_or_stale_age():
    rows = generation()
    for row in rows:
        row["weather_facts"].pop("market_source_contract_v10")
        row["weather_facts"].update({
            "source": "NOAA txt",
            "observation_age_minutes": 4.0,
            "observed_max_observation_id": "OTHER|2026-07-31|30.2|09:55",
            "verification_ready": True,
            "stale_flags": [],
        })
    assert inspect_generation(rows)["legacy_operational_source"] is False
    for row in rows:
        row["weather_facts"]["observed_max_observation_id"] = (
            "TEST|2026-07-31|30.2|09:55"
        )
        row["weather_facts"]["observation_age_minutes"] = 31.0
    assert inspect_generation(rows)["legacy_operational_source"] is False


def test_compaction_drops_large_unneeded_payloads():
    row = generation()[0]
    row["model_features"] = {"large": "x" * 10_000}
    row["weather_facts"]["aviation_context"] = {"large": "y" * 10_000}
    compact = compact_row(row)
    assert "model_features" not in compact
    assert "aviation_context" not in compact["weather_facts"]
    assert compact["token_id"] == row["token_id"]


def test_build_preserves_no_evidence_for_missing_contract(monkeypatch, tmp_path):
    rows = generation()
    for row in rows:
        row["weather_facts"].pop("market_source_contract_v10")
    archive = tmp_path / "books.jsonl"
    archive.write_text("\n".join(__import__("json").dumps(row) for row in rows) + "\n")
    cases = {"cases": [{"station": "TEST", "local_date": "2026-07-31", "city": "Test"}]}
    peaks = {
        "generated_at_utc": "2026-07-28T00:00:00Z",
        "stations": {"TEST": {"sample_count": 3, "p10_local": "12:00", "p90_local": "16:00"}},
    }
    settlement = {"event": {"resolution_status": "resolved", "token_settlements": {"y30": 1.0}}}
    result = build(cases, [archive], peaks, settlement)
    row = result["rows"][0]
    assert row["four_role_generations"] == 1
    assert row["legacy_diagnostic_only"] is True
    assert row["causal_replay_readiness_status"] == "NO_EVIDENCE"
    assert "causal_station_source_at_decision_time" in row["missing_evidence"]


def test_build_exposes_separate_operational_diagnostic_lane(tmp_path):
    book_rows = generation()
    for row in book_rows:
        row["weather_facts"].pop("market_source_contract_v10")
        row["weather_facts"].update({
            "source": "NOAA txt",
            "observation_age_minutes": 4.0,
            "observed_max_observation_id": "TEST|2026-07-31|30.2|09:55",
            "verification_ready": True,
            "stale_flags": [],
        })
    archive = tmp_path / "books.jsonl"
    archive.write_text(
        "\n".join(__import__("json").dumps(row) for row in book_rows) + "\n"
    )
    result = build(
        {"cases": [{"station": "TEST", "local_date": "2026-07-31"}]},
        [archive],
        {
            "generated_at_utc": "2026-07-28T00:00:00Z",
            "stations": {"TEST": {"sample_count": 3}},
        },
        {
            "event": {
                "resolution_status": "resolved",
                "token_settlements": {"y30": 1.0},
            }
        },
        calibration_loader=lambda _station, _date: SimpleNamespace(
            sample_size=12, method="all_time", source_sha256="a" * 64,
            anchor_models=("ifs",),
        ),
    )["rows"][0]

    assert result["causal_replay_readiness_status"] == "NO_EVIDENCE"
    assert result["operational_diagnostic_replay_status"] == "PROVEN"
    assert result["operational_diagnostic_is_not_v12_proof"] is True
    assert result["legacy_operational_source_generations"] == 1


def test_wu_join_is_causal_and_date_aligned():
    values = [{
        "captured": __import__("datetime").datetime.fromisoformat("2026-07-31T09:59:00+00:00"),
        "observed": __import__("datetime").datetime.fromisoformat("2026-07-31T09:58:00+00:00"),
        "max_c": 30.0, "fetch_status": "ok", "observed_local_date": "2026-07-31",
    }]
    assert causal_wu_join(values, "2026-07-31T10:00:00Z", "2026-07-31") is not None
    assert causal_wu_join(values, "2026-07-31T09:57:00Z", "2026-07-31") is None
    assert causal_wu_join(values, "2026-07-31T10:00:00Z", "2026-07-30") is None


def test_model_history_join_requires_full_day_and_excludes_future(tmp_path):
    history = tmp_path / "ifs_history.jsonl"
    history.write_text("\n".join(__import__("json").dumps(row) for row in [
        {
            "icao": "TEST", "local_date": "2026-07-31", "model": "ifs",
            "generated_at_utc": "2026-07-31T09:00:00Z", "tmax_c": 31.0,
            "full_day_coverage": True, "coverage_status": "full_day",
        },
        {
            "icao": "TEST", "local_date": "2026-07-31", "model": "ifs",
            "generated_at_utc": "2026-07-31T09:30:00Z", "tmax_c": 99.0,
            "full_day_coverage": False, "coverage_status": "partial_day",
        },
        {
            "icao": "TEST", "local_date": "2026-07-31", "model": "ifs",
            "generated_at_utc": "2026-07-31T10:01:00Z", "tmax_c": 40.0,
            "full_day_coverage": True, "coverage_status": "full_day",
        },
    ]) + "\n")
    index = load_model_histories([history])

    assert causal_model_join(
        index[("TEST", "2026-07-31")], "2026-07-31T10:00:00Z"
    ) == {"ifs": 31.0}


def test_wu_index_uses_observed_station_day_across_market_rollover(tmp_path):
    wu = tmp_path / "wu.jsonl"
    wu.write_text(__import__("json").dumps({
        "station": "RJTT", "market_date": "2026-07-30",
        "captured_at_utc": "2026-07-30T15:04:45Z",
        "observed_at_utc": "2026-07-30T15:02:57Z",
        "observed_local_date": "2026-07-31", "fetch_status": "ok",
        "effective_local_day_max_native": 35.0, "native_unit": "C",
    }) + "\n")

    index = load_wu_snapshots([wu])

    assert ("RJTT", "2026-07-30") not in index
    assert len(index[("RJTT", "2026-07-31")]) == 1
    assert index[("RJTT", "2026-07-31")][0]["requested_market_date"] == "2026-07-30"
    assert causal_wu_join(
        index[("RJTT", "2026-07-31")],
        "2026-07-30T15:10:00Z",
        "2026-07-31",
    ) is not None


def test_wu_index_rejects_cross_day_inherited_history_max(tmp_path):
    wu = tmp_path / "wu.jsonl"
    wu.write_text(json.dumps({
        "station": "LEMD",
        "market_date": "2026-07-29",
        "captured_at_utc": "2026-07-29T22:08:34Z",
        "observed_at_utc": "2026-07-29T22:04:38Z",
        "observed_local_date": "2026-07-30",
        "fetch_status": "ok",
        "effective_local_day_max_native": 39.0,
        "effective_local_day_max_source": "wu_history",
        "effective_local_day_max_source_observed_at_utc": (
            "2026-07-29T15:00:00Z"
        ),
        "native_unit": "C",
    }) + "\n")

    # 15:00Z is 17:00 on July 29 in Madrid, so this 39 C maximum cannot
    # describe the station day that began after local midnight on July 30.
    assert load_wu_snapshots([wu]) == {}


def test_raw_opkc_station_day_is_causal_and_keeps_exact_provenance(tmp_path):
    raw = tmp_path / "OPKC_2026-07-31.json"
    raw.write_text(json.dumps(_raw_wu_payload()))
    _set_mtime(raw, "2026-07-30T19:02:16+00:00")

    index = load_wu_snapshots([raw])

    assert list(index) == [("OPKC", "2026-07-31")]
    snapshot = index[("OPKC", "2026-07-31")][0]
    assert snapshot["observed"] == datetime(
        2026, 7, 30, 19, 0, tzinfo=timezone.utc,
    )
    assert snapshot["captured"] == datetime(
        2026, 7, 30, 19, 2, 16, tzinfo=timezone.utc,
    )
    assert snapshot["max_c"] == 30.0
    assert snapshot["source_input_format"] == (
        "weather_underground_station_day_raw_v1"
    )
    assert snapshot["source_input_sha256"] == hashlib.sha256(
        raw.read_bytes()
    ).hexdigest()
    assert causal_wu_join(
        index[("OPKC", "2026-07-31")],
        "2026-07-30T19:25:42Z",
        "2026-07-31",
    ) is not None
    assert causal_wu_join(
        index[("OPKC", "2026-07-31")],
        "2026-07-30T19:30:01Z",
        "2026-07-31",
    ) is None


def test_raw_wu_wrong_station_or_late_file_cannot_become_evidence(tmp_path):
    wrong = tmp_path / "OPKC_2026-07-31.json"
    wrong.write_text(json.dumps(_raw_wu_payload(location_station="OPLA")))
    _set_mtime(wrong, "2026-07-30T19:02:16+00:00")
    assert load_wu_snapshots([wrong]) == {}

    late = tmp_path / "late" / "OPKC_2026-07-31.json"
    late.parent.mkdir()
    late.write_text(json.dumps(_raw_wu_payload()))
    _set_mtime(late, "2026-07-30T19:31:00+00:00")
    index = load_wu_snapshots([late])
    assert causal_wu_join(
        index[("OPKC", "2026-07-31")],
        "2026-07-30T19:25:42Z",
        "2026-07-31",
    ) is None


def test_build_accepts_only_causal_expected_wu_source(tmp_path):
    book_rows = generation()
    for row in book_rows:
        row["icao"] = "KATL"
        row["weather_facts"].pop("market_source_contract_v10")
    archive = tmp_path / "books.jsonl"
    archive.write_text("\n".join(__import__("json").dumps(row) for row in book_rows) + "\n")
    wu = tmp_path / "wu.jsonl"
    wu.write_text(__import__("json").dumps({
        "station": "KATL", "market_date": "2026-07-31",
        "captured_at_utc": "2026-07-31T09:59:00Z",
        "observed_at_utc": "2026-07-31T09:58:00Z",
        "observed_local_date": "2026-07-31", "fetch_status": "ok",
        "effective_local_day_max_native": 86.0, "native_unit": "F",
    }) + "\n")
    peaks = {
        "generated_at_utc": "2026-07-28T00:00:00Z",
        "stations": {"KATL": {"sample_count": 3}},
    }
    settlement = {"event": {"resolution_status": "resolved", "token_settlements": {"y30": 1.0}}}
    result = build(
        {"cases": [{"station": "KATL", "local_date": "2026-07-31"}]},
        [archive], peaks, settlement, [wu],
        calibration_loader=lambda _station, _date: SimpleNamespace(
            sample_size=12, method="all_time", source_sha256="a" * 64,
            anchor_models=("ifs",),
        ),
    )
    row = result["rows"][0]
    assert row["reconstructed_source_contract_generations"] == 1
    assert row["causal_replay_readiness_status"] == "PROVEN"
    assert row["money_contract_ready_generations"] == 1
    assert row["causal_probability_calibration"]["status"] == "PROVEN"
    assert row["causal_probability_calibration"]["compatible_models"] == ["ifs"]

    for book_row in book_rows:
        book_row["icao"] = "HKO"
    archive.write_text("\n".join(__import__("json").dumps(row) for row in book_rows) + "\n")
    hko = build(
        {"cases": [{"station": "HKO", "local_date": "2026-07-31"}]},
        [archive], {**peaks, "stations": {"HKO": {"sample_count": 3}}},
        settlement, [wu],
    )["rows"][0]
    assert hko["reconstructed_source_contract_generations"] == 0
    assert hko["causal_replay_readiness_status"] == "NO_EVIDENCE"


def test_screenshot18_raw_opkc_recovery_raises_strict_count_to_six(tmp_path):
    cases = json.loads(
        (Path(__file__).resolve().parents[1]
         / "config/screenshot_18_control_cases.json").read_text()
    )
    book_rows = []
    settled = {}
    for case in cases["cases"]:
        station = case["station"]
        local_date = case["local_date"]
        decision_at = (
            "2026-07-30T19:10:38Z"
            if station == "OPKC"
            else f"{local_date}T10:00:00Z"
        )
        for row in generation():
            row["icao"] = station
            row["city"] = case["city"]
            row["local_date"] = local_date
            row["event_slug"] = f"{station.lower()}-{local_date}"
            row["capture_generation_id"] = f"g-{station}-{local_date}"
            row["captured_at_utc"] = decision_at
            row["token_id"] = (
                f"{station}-{local_date}-{row['side']}-{row['bucket_label']}"
            )
            row["weather_facts"].pop("market_source_contract_v10")
            settled[row["token_id"]] = 1.0
            book_rows.append(row)
    archive = tmp_path / "books.jsonl"
    archive.write_text("\n".join(json.dumps(row) for row in book_rows) + "\n")

    normalized_stations = {
        ("KATL", "2026-07-30"),
        ("KLAX", "2026-07-30"),
        ("KSFO", "2026-07-30"),
        ("LIMC", "2026-07-31"),
        ("RJTT", "2026-07-31"),
    }
    normalized = tmp_path / "wu.jsonl"
    normalized.write_text("\n".join(json.dumps({
        "station": station,
        "market_date": local_date,
        "captured_at_utc": f"{local_date}T09:59:00Z",
        "observed_at_utc": f"{local_date}T09:58:00Z",
        "observed_local_date": local_date,
        "fetch_status": "ok",
        "effective_local_day_max_native": 30.0,
        "native_unit": "C",
    }) for station, local_date in sorted(normalized_stations)) + "\n")
    raw = tmp_path / "OPKC_2026-07-31.json"
    raw.write_text(json.dumps(_raw_wu_payload()))
    _set_mtime(raw, "2026-07-30T19:02:16+00:00")
    peaks = {
        "generated_at_utc": "2026-07-28T00:00:00Z",
        "stations": {
            case["station"]: {"sample_count": 3}
            for case in cases["cases"]
        },
    }
    settlement = {
        "event": {
            "resolution_status": "resolved",
            "token_settlements": settled,
        },
    }

    result = build(
        cases,
        [archive],
        peaks,
        settlement,
        [normalized, raw],
        calibration_loader=lambda _station, _date: SimpleNamespace(
            sample_size=12,
            method="all_time",
            source_sha256="a" * 64,
            anchor_models=("ifs",),
        ),
    )

    assert result["status_counts"] == {
        "PROVEN": 6,
        "NO_EVIDENCE": 12,
        "BROKEN": 0,
    }
    opkc = next(row for row in result["rows"] if row["station"] == "OPKC")
    assert opkc["causal_replay_readiness_status"] == "PROVEN"
    assert opkc["reconstructed_source_contract_generations"] == 1
    assert opkc["same_generation_replay_ready_generations"] == 1

    raw.write_text(json.dumps(_raw_wu_payload(location_station="OPLA")))
    _set_mtime(raw, "2026-07-30T19:02:16+00:00")
    wrong_source = build(
        cases,
        [archive],
        peaks,
        settlement,
        [normalized, raw],
        calibration_loader=lambda _station, _date: SimpleNamespace(
            sample_size=12,
            method="all_time",
            source_sha256="a" * 64,
            anchor_models=("ifs",),
        ),
    )
    assert wrong_source["status_counts"]["PROVEN"] == 5
    assert next(
        row for row in wrong_source["rows"] if row["station"] == "OPKC"
    )["causal_replay_readiness_status"] == "NO_EVIDENCE"

    raw.write_text(json.dumps(_raw_wu_payload()))
    _set_mtime(raw, "2026-07-30T19:31:00+00:00")
    late_source = build(
        cases,
        [archive],
        peaks,
        settlement,
        [normalized, raw],
        calibration_loader=lambda _station, _date: SimpleNamespace(
            sample_size=12,
            method="all_time",
            source_sha256="a" * 64,
            anchor_models=("ifs",),
        ),
    )
    assert late_source["status_counts"]["PROVEN"] == 5
    assert next(
        row for row in late_source["rows"] if row["station"] == "OPKC"
    )["causal_replay_readiness_status"] == "NO_EVIDENCE"


def test_station_peak_generation_overrides_older_bundle_timestamp():
    provenance = peak_profile_provenance(
        {
            "sample_count": 10,
            "profile_generated_at_utc": "2026-08-05T13:48:20Z",
            "source_end_local_date": "2026-07-30",
        },
        "2026-07-28T00:00:00Z",
        "2026-07-31",
    )

    assert provenance["generation_scope"] == "station"
    assert provenance["generated_before_target"] is False
    assert provenance["source_ends_before_target"] is True
    assert provenance["causal"] is False


def test_station_peak_source_must_end_before_target_date():
    provenance = peak_profile_provenance(
        {
            "sample_count": 10,
            "profile_generated_at_utc": "2026-07-29T13:48:20Z",
            "source_end_local_date": "2026-07-31",
        },
        "2026-07-28T00:00:00Z",
        "2026-07-31",
    )

    assert provenance["generated_before_target"] is True
    assert provenance["source_ends_before_target"] is False
    assert provenance["causal"] is False


def test_build_does_not_call_uncalibrated_replay_money_ready(tmp_path):
    book_rows = generation()
    archive = tmp_path / "books.jsonl"
    archive.write_text(
        "\n".join(__import__("json").dumps(row) for row in book_rows) + "\n"
    )
    peaks = {
        "generated_at_utc": "2026-07-28T00:00:00Z",
        "stations": {"TEST": {"sample_count": 3}},
    }
    settlement = {
        "event": {
            "resolution_status": "resolved",
            "token_settlements": {"y30": 1.0},
        }
    }

    row = build(
        {"cases": [{"station": "TEST", "local_date": "2026-07-31"}]},
        [archive], peaks, settlement,
        calibration_loader=lambda _station, _date: None,
    )["rows"][0]

    assert row["same_generation_replay_ready_generations"] == 1
    assert row["money_contract_ready_generations"] == 0
    assert row["causal_replay_readiness_status"] == "NO_EVIDENCE"
    assert "causal_probability_calibration_before_target_date" in row["missing_evidence"]


def test_build_rejects_calibration_from_different_forecast_model(tmp_path):
    archive = tmp_path / "books.jsonl"
    archive.write_text(
        "\n".join(__import__("json").dumps(row) for row in generation()) + "\n"
    )
    row = build(
        {"cases": [{"station": "TEST", "local_date": "2026-07-31"}]},
        [archive],
        {
            "generated_at_utc": "2026-07-28T00:00:00Z",
            "stations": {"TEST": {"sample_count": 3}},
        },
        {
            "event": {
                "resolution_status": "resolved",
                "token_settlements": {"y30": 1.0},
            }
        },
        calibration_loader=lambda _station, _date: SimpleNamespace(
            sample_size=62,
            method="rolling_60d",
            source_sha256="b" * 64,
            anchor_models=("gfs_seamless",),
        ),
    )["rows"][0]

    assert row["causal_probability_calibration"]["status"] == "BROKEN"
    assert row["causal_probability_calibration"]["forecast_models"] == ["aifs", "ifs"]
    assert row["causal_probability_calibration"]["anchor_models"] == ["gfs_seamless"]
    assert row["causal_probability_calibration"]["compatible_models"] == []
    assert row["money_contract_ready_generations"] == 0
    assert row["causal_replay_readiness_status"] == "NO_EVIDENCE"
    assert "causal_probability_calibration_model_mismatch" in row["missing_evidence"]


def test_build_does_not_combine_model_and_source_from_different_generations(tmp_path):
    first = generation()
    for row in first:
        row["weather_facts"].pop("market_source_contract_v10")
    second = generation()
    for row in second:
        row["capture_generation_id"] = "g2"
        row["captured_at_utc"] = "2026-07-31T10:05:00Z"
        row["model_features"] = {}
    archive = tmp_path / "books.jsonl"
    archive.write_text(
        "\n".join(__import__("json").dumps(row) for row in first + second) + "\n"
    )
    peaks = {
        "generated_at_utc": "2026-07-28T00:00:00Z",
        "stations": {"TEST": {"sample_count": 3}},
    }
    settlement = {
        "event": {
            "resolution_status": "resolved",
            "token_settlements": {"y30": 1.0},
        }
    }

    result = build(
        {"cases": [{"station": "TEST", "local_date": "2026-07-31"}]},
        [archive],
        peaks,
        settlement,
    )["rows"][0]

    assert result["four_role_generations"] == 2
    assert result["explicit_source_contract_generations"] == 1
    assert result["model_ready_generations"] == 1
    assert result["same_generation_replay_ready_generations"] == 0
    assert result["causal_replay_readiness_status"] == "NO_EVIDENCE"
    assert "same_generation_weather_model_books" in result["missing_evidence"]
