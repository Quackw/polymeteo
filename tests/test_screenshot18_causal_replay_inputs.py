from __future__ import annotations

import json
import hashlib
import os
from datetime import datetime, timezone
from types import SimpleNamespace

import work.export_screenshot18_causal_replay_inputs as exporter
from work.export_screenshot18_causal_replay_inputs import export, generation_decision_time


def _raw_opkc_payload():
    transaction = datetime(2026, 7, 30, 19, 1, 47, 150000, tzinfo=timezone.utc)
    observed = datetime(2026, 7, 30, 19, 0, tzinfo=timezone.utc)
    return {
        "metadata": {
            "location_id": "OPKC:9:PK",
            "status_code": 200,
            "transaction_id": f"{int(transaction.timestamp() * 1000)}:test",
            "units": "m",
        },
        "observations": [{
            "key": "OPKC",
            "obs_id": "OPKC",
            "temp": 30,
            "valid_time_gmt": int(observed.timestamp()),
        }],
    }


def _row(side, label, low, high, token):
    return {
        "icao": "KATL",
        "city": "Atlanta",
        "local_date": "2026-07-30",
        "event_slug": "atlanta-day",
        "capture_generation_id": "g1",
        "captured_at_utc": "2026-07-30T15:00:00Z",
        "side": side,
        "bucket_label": label,
        "bucket_c": float(label),
        "bucket_c_normalized": float(label),
        "bucket_interval_c": {"low": low, "high": high},
        "token_id": token,
        "fetch_status": "ok",
        "best_bid": 0.2,
        "best_ask": 0.3,
        "bid_depth_usd": 10.0,
        "ask_depth_usd": 10.0,
        "spread": 0.1,
        "fill_1usd": {"fully_filled": True, "avg_price": 0.3},
        "model_features": {
            "ifs": {"tmax_c": 31.0},
            "aifs": {"tmax_c": 31.5},
        },
        "weather_facts": {
            "observed_max_c": 30.0,
            "date_aligned": True,
            "fresh": True,
        },
    }


def test_export_builds_causal_atomic_without_settlement(tmp_path):
    book = tmp_path / "books.jsonl"
    rows = []
    for label, low, high in (("30", 29.5, 30.5), ("31", 30.5, 31.5), ("32", 31.5, 32.5)):
        rows.extend((
            _row("YES", label, low, high, "y" + label),
            _row("NO", label, low, high, "n" + label),
        ))
    book.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    wu = tmp_path / "wu.jsonl"
    wu.write_text(json.dumps({
        "station": "KATL",
        "market_date": "2026-07-30",
        "captured_at_utc": "2026-07-30T14:59:00Z",
        "observed_at_utc": "2026-07-30T14:58:00Z",
        "observed_local_date": "2026-07-30",
        "fetch_status": "ok",
        "effective_local_day_max_native": 86.0,
        "native_unit": "F",
    }) + "\n")
    out = tmp_path / "out"

    manifest = export(
        {"rows": [{
            "station": "KATL",
            "local_date": "2026-07-30",
            "causal_replay_readiness_status": "PROVEN",
        }]},
        [book],
        [wu],
        out,
        calibration_loader=lambda _station, _date: SimpleNamespace(
            sample_size=12, mean_error_c=0.0, std_error_c=1.0,
            method="all_time", anchor_models=("aifs", "ifs"),
        ),
    )

    assert manifest["counts"] == {"EXPORTED": 1, "NO_EVIDENCE": 0, "BROKEN": 0}
    assert manifest["case_counts"]["KATL|2026-07-30"] == {
        "EXPORTED": 1, "NO_EVIDENCE": 0, "BROKEN": 0,
    }
    assert manifest["case_no_evidence_reasons"] == {}
    assert manifest["schema_version"] == "screenshot18_causal_replay_inputs_v3"
    archive_provenance = manifest["input_provenance"]["archives"][0]
    assert archive_provenance["status"] == "PROVEN"
    assert archive_provenance["path"] == str(book.resolve())
    assert archive_provenance["sha256"] == hashlib.sha256(book.read_bytes()).hexdigest()
    assert manifest["input_provenance"]["readiness"] == {
        "status": "NO_EVIDENCE",
        "reason": "readiness_path_not_provided",
    }
    exported = [path for path in out.glob("*.json") if path.name != "manifest.json"]
    assert len(exported) == 1
    payload = json.loads(exported[0].read_text())
    assert payload["events"][0]["source_status"] == "complete"
    assert payload["events"][0]["weather"]["running_daily_max_c"] == 30.0
    assert payload["events"][0]["weather"]["official_final_c"] is None
    assert payload["historical_replay_provenance"]["official_settlement_joined"] is False
    assert payload["events"][0]["model"]["calibration_compatibility"]["status"] == "PROVEN"
    assert payload["historical_replay_provenance"]["calibration_model_compatibility"] == "PROVEN"


def test_export_raw_opkc_uses_only_four_causal_generations(tmp_path):
    book = tmp_path / "books.jsonl"
    rows = []
    decision_times = (
        "2026-07-30T19:05:42Z",
        "2026-07-30T19:10:38Z",
        "2026-07-30T19:15:42Z",
        "2026-07-30T19:25:42Z",
        "2026-07-30T19:31:00Z",
    )
    for index, decision_at in enumerate(decision_times):
        for label, low, high in (
            ("30", 29.5, 30.5),
            ("31", 30.5, 31.5),
            ("32", 31.5, 32.5),
        ):
            for row in (
                _row("YES", label, low, high, f"y{label}"),
                _row("NO", label, low, high, f"n{label}"),
            ):
                row.update({
                    "icao": "OPKC",
                    "city": "Karachi",
                    "local_date": "2026-07-31",
                    "event_slug": "karachi-day",
                    "capture_generation_id": f"g{index}",
                    "captured_at_utc": decision_at,
                })
                rows.append(row)
    book.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    raw = tmp_path / "OPKC_2026-07-31.json"
    raw.write_text(json.dumps(_raw_opkc_payload()))
    raw_mtime = datetime(
        2026, 7, 30, 19, 2, 16, tzinfo=timezone.utc,
    ).timestamp()
    os.utime(raw, (raw_mtime, raw_mtime))
    out = tmp_path / "out"

    manifest = export(
        {"rows": [{
            "station": "OPKC",
            "local_date": "2026-07-31",
            "causal_replay_readiness_status": "PROVEN",
        }]},
        [book],
        [raw],
        out,
        calibration_loader=lambda _station, _date: SimpleNamespace(
            sample_size=12,
            mean_error_c=0.0,
            std_error_c=1.0,
            method="all_time",
            anchor_models=("aifs", "ifs"),
        ),
    )

    assert manifest["counts"] == {
        "EXPORTED": 4,
        "NO_EVIDENCE": 1,
        "BROKEN": 0,
    }
    assert manifest["case_no_evidence_reasons"]["OPKC|2026-07-31"] == {
        "causal_wu_source_missing": 1,
    }
    provenance = manifest["input_provenance"]["wu_snapshots"][0]
    expected_hash = hashlib.sha256(raw.read_bytes()).hexdigest()
    assert provenance["sha256"] == expected_hash
    assert provenance["source_format"] == (
        "weather_underground_station_day_raw_v1"
    )
    assert provenance["raw_station_day_adapter"] is True
    exported = [
        path for path in out.glob("*.json") if path.name != "manifest.json"
    ]
    assert len(exported) == 4
    payloads = [json.loads(path.read_text()) for path in exported]
    assert all(
        payload["events"][0]["weather"]["source"]
        == "weather_underground_station_day_causal_raw"
        for payload in payloads
    )
    assert all(
        payload["historical_replay_provenance"][
            "causal_weather_source_input_sha256"
        ] == expected_hash
        for payload in payloads
    )


def test_export_joins_only_causal_external_model_history(tmp_path):
    book = tmp_path / "books.jsonl"
    rows = []
    for label, low, high in (("30", 29.5, 30.5), ("31", 30.5, 31.5), ("32", 31.5, 32.5)):
        rows.extend((
            _row("YES", label, low, high, "y" + label),
            _row("NO", label, low, high, "n" + label),
        ))
    for row in rows:
        row["model_features"] = {}
    book.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    wu = tmp_path / "wu.jsonl"
    wu.write_text(json.dumps({
        "station": "KATL", "market_date": "2026-07-30",
        "captured_at_utc": "2026-07-30T14:59:00Z",
        "observed_at_utc": "2026-07-30T14:58:00Z",
        "observed_local_date": "2026-07-30", "fetch_status": "ok",
        "effective_local_day_max_native": 86.0, "native_unit": "F",
    }) + "\n")
    histories = []
    for model, value in (("ifs", 31.0), ("aifs", 31.5)):
        path = tmp_path / f"{model}_history.jsonl"
        path.write_text(json.dumps({
            "icao": "KATL", "local_date": "2026-07-30", "model": model,
            "generated_at_utc": "2026-07-30T14:00:00Z", "tmax_c": value,
            "full_day_coverage": True, "coverage_status": "full_day",
        }) + "\n")
        histories.append(path)

    manifest = export(
        {"rows": [{
            "station": "KATL", "local_date": "2026-07-30",
            "causal_replay_readiness_status": "PROVEN",
        }]},
        [book], [wu], tmp_path / "out", histories,
        calibration_loader=lambda _station, _date: SimpleNamespace(
            sample_size=12, mean_error_c=0.0, std_error_c=1.0,
            method="all_time", anchor_models=("aifs", "ifs"),
        ),
    )

    assert manifest["counts"] == {"EXPORTED": 1, "NO_EVIDENCE": 0, "BROKEN": 0}


def test_export_operational_diagnostic_is_separate_from_strict_v12(tmp_path):
    book = tmp_path / "books.jsonl"
    rows = []
    for label, low, high in (("30", 29.5, 30.5), ("31", 30.5, 31.5), ("32", 31.5, 32.5)):
        rows.extend((
            _row("YES", label, low, high, "y" + label),
            _row("NO", label, low, high, "n" + label),
        ))
    for row in rows:
        row["weather_facts"].update({
            "source": "NOAA txt",
            "source_snapshot_utc": "2026-07-30T14:59:00Z",
            "observation_age_minutes": 4.0,
            "observed_max_observation_id": "KATL|2026-07-30|30|10:55",
            "verification_ready": True,
            "stale_flags": [],
            "current_temp_c": 29.0,
        })
    book.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    readiness = {"rows": [{
        "station": "KATL",
        "local_date": "2026-07-30",
        "causal_replay_readiness_status": "NO_EVIDENCE",
        "operational_diagnostic_replay_status": "PROVEN",
    }]}
    calibration = lambda _station, _date: SimpleNamespace(
        sample_size=12, mean_error_c=0.0, std_error_c=1.0,
        method="all_time", anchor_models=("aifs", "ifs"),
    )

    strict = export(
        readiness, [book], [], tmp_path / "strict",
        calibration_loader=calibration,
    )
    diagnostic = export(
        readiness, [book], [], tmp_path / "diagnostic",
        calibration_loader=calibration,
        include_operational_diagnostic=True,
    )

    assert strict["counts"]["EXPORTED"] == 0
    assert diagnostic["counts"] == {
        "EXPORTED": 1, "NO_EVIDENCE": 0, "BROKEN": 0,
    }
    assert strict["case_counts"] == {}
    assert diagnostic["case_counts"]["KATL|2026-07-30"]["EXPORTED"] == 1
    exported = [
        path for path in (tmp_path / "diagnostic").glob("*.json")
        if path.name != "manifest.json"
    ]
    payload = json.loads(exported[0].read_text())
    provenance = payload["historical_replay_provenance"]
    assert provenance["replay_source_mode"] == "legacy_operational_diagnostic"
    assert provenance["strict_settlement_source_aligned"] is False
    assert provenance["diagnostic_only"] is True
    contract = payload["events"][0]["weather"]
    assert contract["source"] == "legacy_operational_station_source"


def test_export_default_calibration_loader_uses_historical_cutoff(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(
        exporter,
        "load_normal_error_calibration",
        lambda station, *, target_local_date: calls.append(
            (station, target_local_date)
        ) or None,
    )

    result = exporter.causal_calibration("KATL", "2026-07-30")

    assert result is None
    assert calls == [("KATL", "2026-07-30")]


def test_export_keeps_independent_collector_generations_separate(tmp_path):
    book = tmp_path / "books.jsonl"
    rows = []
    for label, low, high in (("30", 29.5, 30.5), ("31", 30.5, 31.5), ("32", 31.5, 32.5)):
        rows.extend((
            _row("YES", label, low, high, "y" + label),
            _row("NO", label, low, high, "n" + label),
        ))
    book.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    duplicate = tmp_path / "duplicate.jsonl"
    duplicate.write_text(book.read_text())
    wu = tmp_path / "wu.jsonl"
    wu.write_text(json.dumps({
        "station": "KATL", "market_date": "2026-07-30",
        "captured_at_utc": "2026-07-30T14:59:00Z",
        "observed_at_utc": "2026-07-30T14:58:00Z",
        "observed_local_date": "2026-07-30", "fetch_status": "ok",
        "effective_local_day_max_native": 86.0, "native_unit": "F",
    }) + "\n")

    manifest = export(
        {"rows": [{
            "station": "KATL", "local_date": "2026-07-30",
            "causal_replay_readiness_status": "PROVEN",
        }]},
        [book, duplicate], [wu], tmp_path / "out",
        calibration_loader=lambda _station, _date: SimpleNamespace(
            sample_size=12, mean_error_c=0.0, std_error_c=1.0,
            method="all_time", anchor_models=("aifs", "ifs"),
        ),
    )

    assert manifest["counts"] == {"EXPORTED": 2, "NO_EVIDENCE": 0, "BROKEN": 0}
    assert manifest["duplicate_generations_deduplicated"] == 0


def test_export_refuses_uncalibrated_generation(tmp_path):
    book = tmp_path / "books.jsonl"
    rows = []
    for label, low, high in (("30", 29.5, 30.5), ("31", 30.5, 31.5), ("32", 31.5, 32.5)):
        rows.extend((
            _row("YES", label, low, high, "y" + label),
            _row("NO", label, low, high, "n" + label),
        ))
    book.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    wu = tmp_path / "wu.jsonl"
    wu.write_text(json.dumps({
        "station": "KATL", "market_date": "2026-07-30",
        "captured_at_utc": "2026-07-30T14:59:00Z",
        "observed_at_utc": "2026-07-30T14:58:00Z",
        "observed_local_date": "2026-07-30", "fetch_status": "ok",
        "effective_local_day_max_native": 86.0, "native_unit": "F",
    }) + "\n")

    manifest = export(
        {"rows": [{
            "station": "KATL", "local_date": "2026-07-30",
            "causal_replay_readiness_status": "PROVEN",
        }]},
        [book], [wu], tmp_path / "out",
        calibration_loader=lambda _station, _date: None,
    )

    assert manifest["counts"] == {"EXPORTED": 0, "NO_EVIDENCE": 1, "BROKEN": 0}
    assert manifest["no_evidence_reasons"] == {
        "causal_probability_calibration_missing": 1,
    }


def test_export_refuses_calibration_without_model_provenance(tmp_path):
    book = tmp_path / "books.jsonl"
    rows = []
    for label, low, high in (("30", 29.5, 30.5), ("31", 30.5, 31.5), ("32", 31.5, 32.5)):
        rows.extend((
            _row("YES", label, low, high, "y" + label),
            _row("NO", label, low, high, "n" + label),
        ))
    book.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    wu = tmp_path / "wu.jsonl"
    wu.write_text(json.dumps({
        "station": "KATL", "market_date": "2026-07-30",
        "captured_at_utc": "2026-07-30T14:59:00Z",
        "observed_at_utc": "2026-07-30T14:58:00Z",
        "observed_local_date": "2026-07-30", "fetch_status": "ok",
        "effective_local_day_max_native": 86.0, "native_unit": "F",
    }) + "\n")

    manifest = export(
        {"rows": [{
            "station": "KATL", "local_date": "2026-07-30",
            "causal_replay_readiness_status": "PROVEN",
        }]},
        [book], [wu], tmp_path / "out",
        calibration_loader=lambda _station, _date: SimpleNamespace(
            sample_size=12, mean_error_c=0.0, std_error_c=1.0,
            method="all_time", anchor_models=(),
        ),
    )

    assert manifest["counts"] == {"EXPORTED": 0, "NO_EVIDENCE": 1, "BROKEN": 0}
    assert manifest["no_evidence_reasons"] == {
        "causal_probability_calibration_anchor_models_missing": 1,
    }

    mismatch = export(
        {"rows": [{
            "station": "KATL", "local_date": "2026-07-30",
            "causal_replay_readiness_status": "PROVEN",
        }]},
        [book], [wu], tmp_path / "mismatch",
        calibration_loader=lambda _station, _date: SimpleNamespace(
            sample_size=12, mean_error_c=0.0, std_error_c=1.0,
            method="all_time", anchor_models=("gfs_seamless",),
        ),
    )

    assert mismatch["counts"] == {"EXPORTED": 0, "NO_EVIDENCE": 0, "BROKEN": 1}
    assert mismatch["no_evidence_reasons"] == {
        "causal_probability_calibration_model_mismatch": 1,
    }


def test_generation_decision_time_waits_for_last_exchange_book():
    group = [
        {
            "captured_at_utc": "2026-07-30T15:00:00Z",
            "book_timestamp": "1785423600528",
        },
        {
            "captured_at_utc": "2026-07-30T15:00:00Z",
            "book_timestamp": "1785423600123",
        },
    ]

    assert generation_decision_time(group, "2026-07-30T15:00:00Z") == datetime(
        2026, 7, 30, 15, 0, 0, 528000, tzinfo=timezone.utc
    )
