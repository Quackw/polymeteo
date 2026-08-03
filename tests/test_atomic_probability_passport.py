from datetime import datetime, timezone
from types import SimpleNamespace

from core.atomic_probability_passport import build_atomic_probability_passport


NOW = datetime(2026, 8, 3, 14, 0, tzinfo=timezone.utc)


def calibration(*_args):
    return SimpleNamespace(mean_error_c=0.0, std_error_c=0.5, sample_size=20, method="station")


def row(label, bucket, side, low, high, *, generation="g1", station="HKO", observed=28.9):
    return {
        "capture_generation_id": generation,
        "captured_at_utc": "2026-08-03T13:55:00+00:00",
        "icao": station,
        "city": station,
        "local_date": "2026-08-03",
        "event_slug": f"event-{station}",
        "market_unit": "C",
        "bucket_label": label,
        "bucket_c": bucket,
        "bucket_c_normalized": float(bucket),
        "bucket_interval_c": {"low": low, "high": high},
        "side": side,
        "best_bid": 0.2 if side == "YES" else 0.7,
        "best_ask": 0.3 if side == "YES" else 0.8,
        "bid_depth_usd": 10,
        "ask_depth_usd": 12,
        "spread": 0.1,
        "fetch_status": "ok",
        "model_features": {
            "ifs": {"tmax_c": 28.8},
            "aifs": {"tmax_c": 28.9},
            "herbie": {"adjusted_tmax_c": 29.0},
        },
        "weather_facts": {
            "observed_max_c": observed,
            "date_aligned": True,
            "fresh": True,
            "bucket_rule": "one_decimal_floor" if station == "HKO" else None,
            "market_station": station,
            "settlement_station": station,
        },
    }


def payload(*, generation="g1", row_generation="g1", captured="2026-08-03T13:55:00+00:00"):
    rows = []
    intervals = [("≤27", 27, None, 28.0), ("28", 28, 28.0, 29.0), ("29", 29, 29.0, 30.0), ("≥30", 30, 30.0, None)]
    for label, bucket, low, high in intervals:
        rows.append(row(label, bucket, "YES", low, high, generation=row_generation))
        rows.append(row(label, bucket, "NO", low, high, generation=row_generation))
    return {
        "schema_version": "temperature_ladder_books_latest_v2",
        "captured_at_utc": captured,
        "capture_generation_id": generation,
        "rows": rows,
    }


def test_hko_surface_and_four_roles_share_generation() -> None:
    result = build_atomic_probability_passport(payload(), calibration_loader=calibration, reference_utc=NOW)
    event = result["events"][0]
    assert result["snapshot_status"] == "complete"
    assert result["probability_formula_version"] == "market_interval_normal_calibrated_v1"
    assert event["source_status"] == "complete"
    assert event["ladder_roles"]["current_yes"]["bucket_label"] == "28"
    assert event["ladder_roles"]["current_no"]["bucket_label"] == "28"
    assert event["ladder_roles"]["higher_step_1_yes"]["bucket_label"] == "29"
    assert event["ladder_roles"]["higher_step_2_yes"]["bucket_label"] == "≥30"
    assert abs(event["probability_surface"]["total_probability_mass"] - 1.0) < 1e-6
    assert event["decision_influence"] is False


def test_generation_mismatch_is_preserved_not_silently_green() -> None:
    result = build_atomic_probability_passport(
        payload(row_generation="wrong"), calibration_loader=calibration, reference_utc=NOW
    )
    assert result["snapshot_status"] == "source_missing"
    assert result["row_generation_mismatches"] == 8
    assert "row_generation_mismatch" in result["source_missing"]
    assert len(result["events"]) == 1


def test_stale_future_and_missing_quotes_remain_observations() -> None:
    stale = payload(captured="2026-08-03T12:00:00+00:00")
    stale["rows"][0]["weather_facts"]["fresh"] = False
    stale["rows"] = [r for r in stale["rows"] if not (r["bucket_label"] == "29" and r["side"] == "YES")]
    result = build_atomic_probability_passport(stale, calibration_loader=calibration, reference_utc=NOW)
    assert "snapshot_freshness" in result["source_missing"]
    event = result["events"][0]
    assert event["source_status"] == "source_missing"
    assert "weather_freshness" in event["source_missing"]
    assert event["all_observations_retained"] is True


def test_missing_model_values_does_not_drop_event() -> None:
    source = payload()
    for item in source["rows"]:
        item["model_features"] = {}
    result = build_atomic_probability_passport(source, calibration_loader=calibration, reference_utc=NOW)
    assert len(result["events"]) == 1
    assert result["events"][0]["probability_surface"]["status"] == "source_missing"
    assert "model_values" in result["events"][0]["source_missing"]


def test_top_bucket_missing_hotter_steps_is_structural_not_source_failure() -> None:
    source = payload()
    for item in source["rows"]:
        item["weather_facts"]["observed_max_c"] = 30.5
    result = build_atomic_probability_passport(source, calibration_loader=calibration, reference_utc=NOW)
    event = result["events"][0]
    assert event["source_status"] == "complete"
    assert event["ladder_roles"]["higher_step_1_yes"]["status"] == "market_bucket_not_listed"
    assert event["ladder_roles"]["higher_step_2_yes"]["status"] == "market_bucket_not_listed"
    assert event["market_unavailable_roles"] == ["higher_step_1_yes", "higher_step_2_yes"]
