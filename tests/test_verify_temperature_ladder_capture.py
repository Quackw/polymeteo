import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path


PATH = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "verify_temperature_ladder_capture.py"
)
SPEC = importlib.util.spec_from_file_location("verify_ladder_capture", PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def market_row(side, token, bucket, low, high, generation="generation-a"):
    return {
        "icao": "CYYZ",
        "local_date": "2026-08-01",
        "market_unit": "C",
        "side": side,
        "token_id": token,
        "bucket_c": bucket,
        "bucket_interval_market_unit": {"low": low, "high": high, "unit": "C"},
        "capture_generation_id": generation,
        "evidence_builder_sha256": "a" * 64,
        "captured_at_utc": "2026-08-01T07:00:00+00:00",
        "fetch_status": "ok",
        "best_bid": 0.1,
        "best_ask": 0.2,
        "bid_depth_usd": 10.0,
        "ask_depth_usd": 20.0,
        "spread": 0.1,
        "fill_1usd": {"fully_filled": True, "cost_usd": 1.0},
        "execution_cost_observation": {
            "fee_status": "applied_by_versioned_paper_contract"
        },
        "weather_facts": {
            "capture_generation_id": generation,
            "observed_max_market_unit": 30.0,
            "source_status": "available",
            "observation_time_status": "available",
        },
        "evidence_status": {"decision_influence": False},
    }


def snapshot(tmp_path, generation="generation-a"):
    rows = [
        market_row("YES", "yes30", 30, 29.5, 30.5, generation),
        market_row("NO", "no30", 30, 29.5, 30.5, generation),
        market_row("YES", "yes31", 31, 30.5, 31.5, generation),
        market_row("YES", "yes32", 32, 31.5, 32.5, generation),
    ]
    path = tmp_path / f"{generation}.json"
    path.write_text(
        json.dumps(
            {
                "schema_version": "temperature_ladder_books_latest_v2",
                "captured_at_utc": "2026-08-01T07:00:00+00:00",
                "capture_generation_id": generation,
                "evidence_builder_sha256": "a" * 64,
                "row_count": len(rows),
                "safety": MODULE.EXPECTED_SAFETY,
                "rows": rows,
            }
        ),
        encoding="utf-8",
    )
    return path


def test_verifier_proves_all_four_roles_and_cost_evidence(tmp_path):
    path = snapshot(tmp_path)

    result = MODULE.inspect_snapshot(
        path,
        now=datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
        max_age_minutes=10,
    )

    assert result["status"] == "PASS"
    assert result["role_counts"] == {
        "current_no:captured": 1,
        "current_yes:captured": 1,
        "higher_step_1_yes:captured": 1,
        "higher_step_2_yes:captured": 1,
    }
    roles = result["role_observations"]["CYYZ|2026-08-01"]
    assert all(roles[role]["execution_status"] == "executable" for role in MODULE.REQUIRED_ROLES)
    assert all(
        roles[role]["fee_status"] == "applied_by_versioned_paper_contract"
        for role in MODULE.REQUIRED_ROLES
    )


def test_two_distinct_canary_generations_are_required(tmp_path, monkeypatch):
    first = snapshot(tmp_path, "generation-a")
    second = snapshot(tmp_path, "generation-b")
    monkeypatch.setattr(MODULE, "datetime", type("FixedDateTime", (datetime,), {
        "now": classmethod(lambda cls, tz=None: datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc))
    }))

    result = MODULE.verify(
        [first, second],
        max_age_minutes=10,
        require_distinct_generations=2,
    )

    assert result["status"] == "PASS"
    assert result["distinct_generations"] == 2


def test_shared_start_clock_avoids_read_time_staleness_during_concurrent_rotation(
    tmp_path, monkeypatch
):
    first = snapshot(tmp_path, "generation-a")
    second = snapshot(tmp_path, "generation-b")
    second_payload = json.loads(second.read_text(encoding="utf-8"))
    second_payload["captured_at_utc"] = "2026-08-01T07:03:00+00:00"
    second.write_text(json.dumps(second_payload), encoding="utf-8")

    clock = iter(
        (
            datetime(2026, 8, 1, 7, 1, tzinfo=timezone.utc),
            datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
        )
    )
    monkeypatch.setattr(
        MODULE,
        "datetime",
        type(
            "AdvancingDateTime",
            (datetime,),
            {"now": classmethod(lambda cls, tz=None: next(clock))},
        ),
    )

    result = MODULE.verify(
        [first, second],
        max_age_minutes=10,
        require_distinct_generations=2,
    )

    assert result["status"] == "PASS"
    assert [item["age_minutes"] for item in result["snapshots"]] == [1.0, 0.0]
    assert result["verification_started_at_utc"] == "2026-08-01T07:01:00+00:00"
    assert result["generated_at_utc"] == "2026-08-01T07:05:00+00:00"


def test_concurrent_rotation_cannot_hide_a_clock_corrupt_future_snapshot(
    tmp_path, monkeypatch
):
    path = snapshot(tmp_path, "generation-a")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["captured_at_utc"] = "2026-08-01T07:20:00+00:00"
    path.write_text(json.dumps(payload), encoding="utf-8")
    clock = iter((
        datetime(2026, 8, 1, 7, 1, tzinfo=timezone.utc),
        datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
    ))
    monkeypatch.setattr(
        MODULE,
        "datetime",
        type(
            "AdvancingDateTime",
            (datetime,),
            {"now": classmethod(lambda cls, tz=None: next(clock))},
        ),
    )

    result = MODULE.verify(
        [path], max_age_minutes=10, require_distinct_generations=1
    )

    assert result["status"] == "FAIL"
    assert "snapshot_timestamp_from_future" in result["snapshots"][0]["errors"]


def test_missing_role_is_saved_as_warning_not_a_scan_filter(tmp_path):
    path = snapshot(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["rows"] = [row for row in payload["rows"] if row["token_id"] != "yes32"]
    payload["row_count"] = len(payload["rows"])
    path.write_text(json.dumps(payload), encoding="utf-8")

    result = MODULE.inspect_snapshot(
        path,
        now=datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
        max_age_minutes=10,
    )

    assert result["status"] == "PASS"
    assert any("higher_step_2_yes" in warning for warning in result["warnings"])
    assert result["role_observations"]["CYYZ|2026-08-01"]["higher_step_2_yes"] == {
        "availability_status": "unavailable",
        "reason": "missing_market_role",
    }


def test_fetch_error_fails_health_check_without_becoming_a_market_filter(tmp_path):
    path = snapshot(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["rows"][0]["fetch_status"] = "error"
    path.write_text(json.dumps(payload), encoding="utf-8")

    result = MODULE.inspect_snapshot(
        path,
        now=datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
        max_age_minutes=10,
    )

    assert result["status"] == "FAIL"
    assert "book_fetch_errors:1" in result["errors"]
    assert result["safety"]["orders_sent"] is False


def test_active_exit_fetch_error_is_explicit_warning_not_capture_failure(
    tmp_path,
):
    path = snapshot(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["rows"][0]["fetch_status"] = "error"
    payload["rows"][0]["active_paper_position"] = True
    payload["rows"][0]["active_position_key"] = "CYYZ|2026-08-01"
    path.write_text(json.dumps(payload), encoding="utf-8")

    result = MODULE.inspect_snapshot(
        path,
        now=datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
        max_age_minutes=10,
    )

    assert result["status"] == "PASS"
    assert result["fetch_errors"] == 0
    assert result["active_position_exit_fetch_errors"] == 1
    assert "active_position_exit_book_unavailable:1" in result["warnings"]
    assert result["safety"]["orders_sent"] is False


def test_elapsed_station_day_is_warning_and_observation_is_retained(tmp_path):
    path = snapshot(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    for row in payload["rows"]:
        row["fetch_status"] = "market_day_elapsed"
        row["market_availability_reason"] = "station_local_date_has_advanced"
    path.write_text(json.dumps(payload), encoding="utf-8")

    result = MODULE.inspect_snapshot(
        path,
        now=datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
        max_age_minutes=10,
    )

    assert result["status"] == "PASS"
    assert result["fetch_errors"] == 0
    assert result["market_day_elapsed"] == 4
    assert "market_day_elapsed:4" in result["warnings"]


def test_summary_only_keeps_role_counts_without_duplicate_role_payload(tmp_path):
    path = snapshot(tmp_path)

    result = MODULE.inspect_snapshot(
        path,
        now=datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
        max_age_minutes=10,
        include_role_observations=False,
    )

    assert result["status"] == "PASS"
    assert result["role_counts"]["current_yes:captured"] == 1
    assert result["role_observations"] == {}


def test_snapshot_is_streamed_without_a_second_full_text_copy(tmp_path, monkeypatch):
    path = snapshot(tmp_path)
    monkeypatch.setattr(
        Path,
        "read_text",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("inspect_snapshot must use json.load on the file stream")
        ),
    )

    result = MODULE.inspect_snapshot(
        path,
        now=datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
        max_age_minutes=10,
        include_role_observations=False,
    )

    assert result["status"] == "PASS"


def test_compact_loader_drops_depth_arrays_but_preserves_invariants(tmp_path):
    path = snapshot(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["rows"][0]["asks_top"] = [
        {"price": 0.1, "size": 1.0, "unused": "x" * 1000}
    ]
    payload["rows"][0]["model_features"] = {"unused": "y" * 1000}
    path.write_text(json.dumps(payload), encoding="utf-8")

    compact = MODULE.load_compact_snapshot(path)

    assert compact["row_count"] == 4
    assert len(compact["rows"]) == 4
    assert "asks_top" not in compact["rows"][0]
    assert "model_features" not in compact["rows"][0]
    assert compact["rows"][0]["capture_generation_id"] == "generation-a"


def test_official_fallback_counts_as_available_weather_source(tmp_path):
    path = snapshot(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    for row in payload["rows"]:
        row["weather_facts"]["source_status"] = "official_fallback_available"
    path.write_text(json.dumps(payload), encoding="utf-8")

    result = MODULE.inspect_snapshot(
        path,
        now=datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
        max_age_minutes=10,
    )

    assert result["status"] == "PASS"
    assert result["weather_source_not_available"] == 0


def test_wu_settlement_contract_reports_missing_fast_current_evidence(tmp_path):
    path = snapshot(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    for row in payload["rows"]:
        row["weather_facts"]["market_source_contract_v10"] = {
            "source_roles": {
                "official_settlement": "weather_underground_daily_history_summary"
            }
        }
    path.write_text(json.dumps(payload), encoding="utf-8")

    result = MODULE.inspect_snapshot(
        path,
        now=datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
        max_age_minutes=10,
    )

    assert result["status"] == "PASS"
    assert "wu_fast_current_no_evidence:4" in result["warnings"]


def test_wu_fast_current_must_share_book_generation(tmp_path):
    path = snapshot(tmp_path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    for row in payload["rows"]:
        row["weather_facts"]["market_source_contract_v10"] = {
            "source_roles": {
                "official_settlement": "weather_underground_daily_history_summary"
            }
        }
        row["weather_facts"]["wu_fast_current"] = {
            "source_status": "available",
            "capture_generation_id": "different-generation",
        }
    path.write_text(json.dumps(payload), encoding="utf-8")

    result = MODULE.inspect_snapshot(
        path,
        now=datetime(2026, 8, 1, 7, 5, tzinfo=timezone.utc),
        max_age_minutes=10,
    )

    assert result["status"] == "FAIL"
    assert "wu_fast_current_generation_mismatch:4" in result["errors"]
