from __future__ import annotations

from work.build_transition_forward_model_context_v1 import build


BOUNDARY = "2026-08-28T13:30:00Z"


def request(station: str, reached: int, *, captured: str = "2026-08-28T14:00:00Z") -> dict:
    contract_hash = "a" * 64
    return {
        "schema_version": "station_max_jump_atomic_request_v1",
        "request_id": f"{station}-{reached}",
        "transition_event_id": f"event-{station}-{reached}",
        "station": station,
        "local_date": "2026-08-28",
        "new_max_native": reached,
        "target_temperature": reached + 1,
        "observed_at_utc": captured,
        "source_first_seen_at_utc": captured,
        "captured_at_utc": captured,
        "event_source_contract_hash": contract_hash,
        "event_source_authority": {
            "status": "PROVEN", "provider": "NOAA_WRH", "station": station,
            "local_date": "2026-08-28", "market_unit": "C",
            "contract_hash": contract_hash,
        },
        "causal_temperature_sequence": [
            {"observed_at_utc": "2026-08-28T13:40:00Z", "temp_native": reached - 1},
            {"observed_at_utc": captured, "temp_native": reached},
        ],
    }


def closeout(station: str, maximum: int = 20) -> dict:
    return {"passports": {f"{station}|2026-08-28": {
        "market_date": "2026-08-28", "market_temperature_unit": "C",
        "date_aligned": True, "settlement_source_identity_status": "PROVEN",
        "official_daily_max_market_unit": maximum,
        "collected_at_utc": "2026-08-29T04:00:00Z",
        "passport_sha256": "b" * 64,
    }}}


def test_preboundary_and_incomplete_requests_never_create_profiles() -> None:
    old = request("UUWW", 17, captured="2026-08-28T13:29:59Z")
    incomplete = request("UUWW", 18)
    incomplete["event_source_authority"]["status"] = "NO_EVIDENCE"
    result = build([old, incomplete], closeout("UUWW"), boundary_utc=BOUNDARY)
    assert result["profiles"] == []
    assert result["summary"]["requests_rejected_as_preboundary_or_incomplete"] == 2
    assert result["safety"]["model_activation_allowed"] is False


def test_exact_requests_wait_for_official_closeout() -> None:
    result = build([request("UUWW", 17)], {}, boundary_utc=BOUNDARY)
    assert result["profiles"] == []
    assert result["pending_station_days"] == [{
        "station": "UUWW", "local_date": "2026-08-28",
        "transition_count": 1, "reason": "OFFICIAL_CLOSEOUT_NOT_PROVEN",
    }]


def test_closed_station_day_creates_one_deduplicated_forward_profile() -> None:
    first = request("UUWW", 17, captured="2026-08-28T14:00:00Z")
    duplicate = dict(first)
    second = request("UUWW", 18, captured="2026-08-28T16:30:00Z")
    result = build([first, duplicate, second], closeout("UUWW", 18), boundary_utc=BOUNDARY)
    assert len(result["profiles"]) == 1
    profile = result["profiles"][0]
    assert profile["transition_count"] == 2
    assert profile["plateau_terminal_count"] == 1
    assert profile["reheat_after_120m"] is True
    assert profile["maximum_reached_gap_minutes"] == 150.0
    assert len(profile["profile_sha256"]) == 64
    assert result["summary"]["model_activation_mutations"] == 0


def test_wrong_station_unit_or_contract_identity_fails_closed() -> None:
    wrong = request("UUWW", 17)
    wrong["event_source_authority"]["market_unit"] = "F"
    mismatch = request("LTFM", 25)
    mismatch["event_source_contract_hash"] = "c" * 64
    result = build([wrong, mismatch], closeout("UUWW"), boundary_utc=BOUNDARY)
    assert result["profiles"] == []
    assert result["summary"]["requests_rejected_as_preboundary_or_incomplete"] == 2
