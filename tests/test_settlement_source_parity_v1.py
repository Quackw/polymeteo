from __future__ import annotations

from analysis.settlement_source_parity_v1 import build_parity_board, build_parity_row


def operational(station: str = "EPWA", day: str = "2026-08-22") -> dict:
    return {
        "station": station,
        "local_date": day,
        "status": "PROVEN",
        "all_observations_retained": True,
        "native_unit": "C",
        "latest_observation_at_utc": "2026-08-22T18:00:00+00:00",
        "last_successful_source_payload_sha256": "operational-hash",
        "normalized_observations": [
            {
                "station": station,
                "local_date": day,
                "native_unit": "C",
                "temp_native": 22.0,
                "observed_at_utc": "2026-08-22T08:00:00+00:00",
            },
            {
                "station": station,
                "local_date": day,
                "native_unit": "C",
                "temp_native": 23.0,
                "observed_at_utc": "2026-08-22T12:00:00+00:00",
            },
        ],
    }


def finalized(
    station: str = "EPWA", day: str = "2026-08-22", maximum: float = 23.0
) -> dict:
    return {
        "station": station,
        "market_date": day,
        "status": "PROVEN",
        "source_finalized": True,
        "settlement_source_identity_status": "PROVEN",
        "market_temperature_unit": "C",
        "official_daily_max_market_unit": maximum,
        "market_contract_frozen_at_utc": "2026-08-23T00:08:00+00:00",
        "passport_sha256": "final-hash",
    }


def row(op=None, final=None):
    return build_parity_row(
        station="EPWA",
        local_date="2026-08-22",
        operational=operational() if op is None else op,
        finalized=finalized() if final is None else final,
        evaluated_at_utc="2026-08-23T01:00:00+00:00",
    )


def test_exact_operational_and_finalized_max_proves_match_without_authority() -> None:
    result = row()
    assert result["status"] == "PROVEN_MATCH"
    assert result["operational_max"] == result["finalized_max"] == 23.0
    assert result["gate_clearance_candidate"] is True
    assert result["automatic_gate_change"] is False
    assert result["decision_influence"] is False
    assert result["publication_lag_days_local"] == 1


def test_real_difference_is_visible_mismatch() -> None:
    result = row(final=finalized(maximum=24.0))
    assert result["status"] == "PROVEN_MISMATCH"
    assert result["parity_match"] is False
    assert "operational_max_differs_from_finalized_max" in result["reasons"]


def test_not_finalized_stays_waiting() -> None:
    pending = finalized()
    pending.update(status="NO_EVIDENCE", source_finalized=False)
    result = row(final=pending)
    assert result["status"] == "WAITING_FINALIZED"
    assert result["parity_proven"] is False


def test_other_station_is_never_accepted() -> None:
    result = row(op=operational(station="EDDM"))
    assert result["status"] == "INVALID"
    assert "operational_station_mismatch" in result["reasons"]


def test_other_date_is_never_accepted() -> None:
    result = row(final=finalized(day="2026-08-21"))
    assert result["status"] == "INVALID"
    assert "finalized_local_date_mismatch" in result["reasons"]


def test_unit_mismatch_is_never_accepted() -> None:
    final = finalized()
    final["market_temperature_unit"] = "F"
    result = row(final=final)
    assert result["status"] == "INVALID"
    assert "operational_finalized_unit_mismatch" in result["reasons"]


def test_missing_operational_history_is_data_gap_not_mismatch() -> None:
    result = row(op={})
    assert result["status"] == "NO_OPERATIONAL_EVIDENCE"
    assert result["parity_match"] is None


def test_board_keeps_all_statuses_and_zero_automatic_changes() -> None:
    op = operational()
    final = finalized()
    board = build_parity_board(
        operational_state={"station_days": {"EPWA|2026-08-22": op}},
        finalized_board={"passports": {"EPWA|2026-08-22": final}},
        evaluated_at_utc="2026-08-23T01:00:00+00:00",
        target_date="2026-08-22",
    )
    assert board["summary"] == {
        "rows": 1,
        "status_counts": {"PROVEN_MATCH": 1},
        "proven": 1,
        "matches": 1,
        "mismatches": 0,
        "waiting": 0,
        "no_operational_evidence": 0,
        "automatic_gate_changes": 0,
    }
    assert board["safety"]["decision_influence"] is False
