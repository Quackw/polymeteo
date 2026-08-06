import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "build_station_model_calibration_v2.py"
SPEC = importlib.util.spec_from_file_location("station_model_calibration_v2", SCRIPT)
assert SPEC and SPEC.loader
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


def model_row(model, generated, *, value=30.0, local_date="2026-07-12", station="KATL"):
    return {
        "icao": station,
        "local_date": local_date,
        "model": model,
        "tmax_c": value,
        "generated_at_utc": generated,
        "cycle_utc": generated,
        "tz": "America/New_York",
        "full_day_coverage": True,
        "coverage_status": "full_day",
    }


def test_causal_selection_uses_latest_row_strictly_before_local_midnight():
    # New York midnight is 04:00 UTC in July.
    rows = [
        model_row("ifs", "2026-07-12T03:00:00Z", value=31.0),
        model_row("ifs", "2026-07-12T04:00:00Z", value=99.0),
        model_row("ifs", "2026-07-11T20:00:00Z", value=29.0),
        model_row("aifs", "2026-07-12T03:30:00Z", value=32.0),
    ]

    selected = builder.select_causal_model_rows(rows)

    assert selected[("KATL", "2026-07-12")]["ifs"]["tmax_c"] == 31.0
    assert selected[("KATL", "2026-07-12")]["aifs"]["tmax_c"] == 32.0


def test_group_wu_truth_converts_fahrenheit_and_keeps_station_day():
    payload = {
        "observations": [
            {
                "valid_time_gmt": int(datetime(2026, 7, 12, 5, tzinfo=timezone.utc).timestamp()),
                "temp": 86.0,
                "obs_id": "KATL",
                "obs_name": "Atlanta",
            },
            {
                "valid_time_gmt": int(datetime(2026, 7, 12, 22, tzinfo=timezone.utc).timestamp()),
                "temp": 90.0,
                "obs_id": "KATL",
                "obs_name": "Atlanta",
            },
        ]
    }

    truth, status = builder.group_wu_truth(
        "KATL", payload, market_unit="F", start_date="2026-07-12", end_date="2026-07-12"
    )

    assert status["status"] == "PROVEN"
    assert round(truth["2026-07-12"]["value_c"], 3) == 32.222
    assert truth["2026-07-12"]["observation_count"] == 2


def test_join_requires_both_models_and_computes_one_error_per_station_day():
    selected = builder.select_causal_model_rows([
        model_row("ifs", "2026-07-11T12:00:00Z", value=30.0),
        model_row("aifs", "2026-07-11T12:01:00Z", value=32.0),
        model_row("ifs", "2026-07-12T12:00:00Z", value=33.0, local_date="2026-07-13"),
    ])
    truth = {
        "2026-07-12": {
            "value_c": 33.0,
            "source_payload_sha256": "a" * 64,
            "observation_ids": ["KATL"],
            "observation_names": ["Atlanta"],
            "observation_count": 24,
        },
        "2026-07-13": {
            "value_c": 34.0,
            "source_payload_sha256": "b" * 64,
            "observation_ids": ["KATL"],
            "observation_names": ["Atlanta"],
            "observation_count": 24,
        },
    }

    rows, counts = builder.build_station_rows("KATL", selected, truth)

    assert len(rows) == 1
    assert rows[0]["anchor_tmax_c"] == 31.0
    assert rows[0]["forecast_error_c"] == 2.0
    assert rows[0]["anchor_models"] == "aifs|ifs"
    assert counts["insufficient_models"] == 1


def test_shenzhen_settlement_backend_identity_is_training_truth():
    zgsz_payload = {
        "observations": [{
            "valid_time_gmt": int(datetime(2026, 7, 12, 8, tzinfo=timezone.utc).timestamp()),
            "temp": 32.0,
            "obs_id": "45035",
            "obs_name": "Lau Fau Shan",
        }]
    }
    truth, status = builder.group_wu_truth(
        "ZGSZ", zgsz_payload, market_unit="C", start_date="2026-07-12", end_date="2026-07-12"
    )
    assert status["status"] == "PROVEN"
    assert truth["2026-07-12"]["value_c"] == 32.0
    assert truth["2026-07-12"]["observation_ids"] == ["45035"]


def test_shenzhen_physical_airport_identity_does_not_replace_settlement_truth():
    zgsz_payload = {
        "observations": [{
            "valid_time_gmt": int(datetime(
                2026, 7, 12, 8, tzinfo=timezone.utc
            ).timestamp()),
            "temp": 31.0,
            "obs_id": "ZGSZ",
            "obs_name": "Shenzhen/Bao'An",
        }]
    }

    truth, status = builder.group_wu_truth(
        "ZGSZ",
        zgsz_payload,
        market_unit="C",
        start_date="2026-07-12",
        end_date="2026-07-12",
    )

    assert truth == {}
    assert status["rejected_days"] == {
        "2026-07-12": "settlement_observation_identity_unproven"
    }


def test_hko_uses_absolute_daily_max_from_daily_extract():
    payloads = {
        "202607": {
            "stn": {"data": [{"month": 7, "dayData": [[11, 27.1, 31.8], [12, 27.0, 32.4]]}]}
        },
        "202608": {
            "stn": {"data": [{"month": 8, "dayData": [[1, 27.4, 33.1], [2, 27.2, None]]}]}
        },
    }

    def opener(request, **_kwargs):
        month = "202607" if "202607" in request.full_url else "202608"
        return FakeResponse(payloads[month])

    truth, status = builder.fetch_hko_range(
        start_date="2026-07-11", end_date="2026-08-02", opener=opener
    )

    assert status["status"] == "PROVEN"
    assert truth["2026-07-11"]["value_c"] == 31.8
    assert truth["2026-08-01"]["value_c"] == 33.1
    assert "2026-08-02" not in truth
    assert truth["2026-08-01"]["official_source_family"] == (
        "hko_daily_extract_absolute_daily_max"
    )


def resolved_event(label="31°C", *, yes_price="1", no_price="0"):
    return [{
        "id": "event-1",
        "closed": True,
        "markets": [{
            "id": "market-1",
            "conditionId": "condition-1",
            "closed": True,
            "closedTime": "2026-07-12T21:45:41Z",
            "umaResolutionStatus": "resolved",
            "groupItemTitle": label,
            "outcomePrices": json.dumps([yes_price, no_price]),
        }],
    }]


def test_polymarket_exact_resolved_outcome_is_prior_day_calibration_truth():
    def opener(request, **_kwargs):
        assert "highest-temperature-in-istanbul-on-july-12-2026" in request.full_url
        return FakeResponse(resolved_event("31°C"))

    truth, status = builder.fetch_polymarket_resolved_range(
        "LTFM", start_date="2026-07-12", end_date="2026-07-12", opener=opener
    )

    assert status["status"] == "PROVEN"
    assert status["intraday_weather_source"] is False
    assert status["open_event_finalizer"] is False
    assert truth["2026-07-12"]["value_c"] == 31.0
    assert truth["2026-07-12"]["official_source_family"] == (
        "polymarket_resolved_exact_degree_outcome"
    )
    assert truth["2026-07-12"]["official_available_at_utc"] == (
        "2026-07-12T21:45:41+00:00"
    )


def test_polymarket_tail_winner_is_not_fabricated_as_exact_temperature():
    truth, status = builder.fetch_polymarket_resolved_range(
        "UUWW",
        start_date="2026-07-12",
        end_date="2026-07-12",
        opener=lambda *_args, **_kwargs: FakeResponse(
            resolved_event("22°C or higher")
        ),
    )

    assert truth == {}
    assert status["status"] == "NO_EVIDENCE"
    assert status["rejected_days"] == {
        "2026-07-12": "resolved_winner_is_tail_not_exact_degree"
    }


def test_shenzhen_market_final_does_not_hide_declared_source_identity_conflict():
    truth, status = builder.fetch_polymarket_resolved_range(
        "ZGSZ",
        start_date="2026-07-12",
        end_date="2026-07-12",
        opener=lambda *_args, **_kwargs: FakeResponse(resolved_event("34°C")),
    )

    assert truth["2026-07-12"]["value_c"] == 34.0
    assert status["status"] == "PROVEN"
    assert status["declared_settlement_source_identity_status"] == "BROKEN"
    assert "lau_fau_shan" in status["declared_settlement_source_identity_reason"]


def test_polymarket_resolved_outcome_requires_one_closed_resolved_yes_market():
    unresolved = resolved_event("31°C", yes_price="0.75", no_price="0.25")
    truth, status = builder.fetch_polymarket_resolved_range(
        "LTFM",
        start_date="2026-07-12",
        end_date="2026-07-12",
        opener=lambda *_args, **_kwargs: FakeResponse(unresolved),
    )

    assert truth == {}
    assert status["rejected_days"] == {
        "2026-07-12": "single_exact_resolved_winner_not_proven"
    }


def test_fetch_failure_is_no_evidence_and_redacts_key():
    def opener(*_args, **_kwargs):
        raise OSError("offline")

    truth, status = builder.fetch_wu_range(
        "KATL",
        start_date="2026-07-12",
        end_date="2026-07-12",
        api_key="secret-test-key",
        opener=opener,
    )

    assert truth == {}
    assert status["status"] == "NO_EVIDENCE"
    assert "secret-test-key" not in status["source_url"]
    assert "%3Credacted%3E" in status["source_url"]
