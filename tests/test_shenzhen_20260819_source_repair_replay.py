from datetime import datetime, timezone

from work import build_causal_candidate_journal as candidate_module
from work import capture_temperature_ladder_books as ladder_module
from work import capture_wu_intraday_station_observations as collector_module


UTC = timezone.utc


def raw_observation(observed_at: str, temperature):
    return {
        "valid_time_gmt": int(
            datetime.fromisoformat(observed_at.replace("Z", "+00:00")).timestamp()
        ),
        "temp": temperature,
        "obs_id": "45035",
        "key": "45035",
        "obs_name": "Lau Fau Shan",
    }


def test_shenzhen19_row_quarantine_promotes_35_and_blocks_model_below_no():
    fetched_at = datetime(2026, 8, 19, 7, 55, 10, tzinfo=UTC)
    current, _observations = collector_module.normalize_payload(
        "ZGSZ",
        "2026-08-19",
        "C",
        {"observations": [
            raw_observation("2026-08-19T05:00:00Z", 35),
            raw_observation("2026-08-19T06:00:00Z", None),
            raw_observation("2026-08-19T07:00:00Z", 35),
        ]},
        fetched_at=fetched_at,
        public_url="https://example.invalid/redacted-zgsz-history",
        max_observation_age_seconds=5400,
    )
    promoted = collector_module.merge_high_water(
        {}, current, fetched_at=fetched_at,
    )
    promoted.update({
        "collector_code_identity_status": "PROVEN",
        "collector_sha256": "c" * 64,
    })

    proof = ladder_module.wu_intraday_settlement_snapshot(
        "ZGSZ",
        "2026-08-19",
        "C",
        {("ZGSZ", "2026-08-19"): promoted},
        "2026-08-19T08:00:00+00:00",
    )

    assert promoted["payload_quality_status"] == "PROVEN_WITH_ROW_QUARANTINE"
    assert promoted["station_day_max_native"] == 35
    assert proof["status"] == "PROVEN"
    assert proof["station_day_max_native"] == 35
    assert proof["row_rejection_reasons"] == ["observation_temperature_missing"]

    no35 = {
        "side": "NO",
        "bucket_label": "35",
        "fetch_status": "ok",
        "best_bid": 0.11,
        "fill_1usd": {"avg_price": 0.14, "fully_filled": True},
        "model_features": {
            "captured_with_book": True,
            "bucket_interval_c": {"low": 34.5, "high": 35.5},
            "herbie": {"relation": "supports", "adjusted_tmax_c": 34.0},
            "ifs": {"relation": "supports", "tmax_c": 33.548},
            "aifs": {"relation": "supports", "tmax_c": 33.003},
        },
        "weather_facts": {
            "market_source_contract_v10": {
                "wu_intraday_settlement_station_observation": proof,
            },
        },
    }
    qualified, _price, _votes, blockers = candidate_module.qualify(no35)

    assert qualified is False
    assert blockers == ["reached_bucket_conflicts_with_model_below_no"]
