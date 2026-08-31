from copy import deepcopy

from core.transition_outcome_labels_v2 import label_from_official_closeout


def row() -> dict:
    return {
        "schema_version": "transition_trading_v2_dataset_row_v1",
        "dataset_row_id": "row-1", "station": "ZGGG", "market_date": "2026-08-12",
        "market_units": "C", "decision_at_utc": "2026-08-12T02:00:00+00:00",
        "exact_next": {"bucket_bounds": {"low": 36.5, "high": 37.5}},
        "feature_snapshot": {"forecast_tmax": {"value": 37}},
        "status": "FROZEN_PENDING_LABEL",
    }


def passport(final_max=39.0) -> dict:
    return {
        "station": "ZGGG", "market_date": "2026-08-12", "status": "PROVEN",
        "date_aligned": True, "settlement_source_identity_status": "PROVEN",
        "market_temperature_unit": "C", "official_daily_max_market_unit": final_max,
        "official_daily_max_c": final_max,
        "collected_at_utc": "2026-08-13T03:00:00+00:00", "passport_sha256": "proof",
        "reason": "official_station_date_daily_max_finalized",
    }


def test_final_max_above_exact_next_is_next_reached_without_snapshot_mutation() -> None:
    frozen = row(); before = deepcopy(frozen["feature_snapshot"])
    result = label_from_official_closeout(frozen, passport(39))
    assert result.status == "LABELLED"
    assert result.row["target_next_reached"] is True
    assert result.row["feature_snapshot"] == before
    assert result.row["label_evidence"]["feature_snapshot_mutated"] is False


def test_final_max_below_next_is_negative_label() -> None:
    result = label_from_official_closeout(row(), passport(36))
    assert result.row["target_next_reached"] is False


def test_unproven_identity_and_predecision_label_are_rejected() -> None:
    bad = passport(); bad["settlement_source_identity_status"] = "NO_EVIDENCE"
    assert label_from_official_closeout(row(), bad).reason_code == "LABEL_SETTLEMENT_IDENTITY_NOT_PROVEN"
    early = passport(); early["collected_at_utc"] = "2026-08-12T01:00:00+00:00"
    assert label_from_official_closeout(row(), early).reason_code == "CAUSAL_LABEL_NOT_AFTER_DECISION"


def test_fahrenheit_market_compares_celsius_closeout_to_celsius_interval() -> None:
    frozen = row()
    frozen["market_units"] = "F"
    frozen["exact_next"]["bucket_bounds"] = {"low": 34.17, "high": 35.28}
    proof = passport()
    proof.update({
        "market_temperature_unit": "F",
        "official_daily_max_market_unit": 92.0,
        "official_daily_max_c": 33.333,
    })
    result = label_from_official_closeout(frozen, proof)
    assert result.row["target_next_reached"] is False
