import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from core.degree_transition_v10_shadow import (
    build_v10_case_observation,
    real_bid_exit_observation,
    replacement_observation,
)


BUILDER_PATH = (
    Path(__file__).resolve().parents[1]
    / "work"
    / "build_degree_transition_v10_shadow.py"
)
BUILDER_SPEC = importlib.util.spec_from_file_location("v10_builder", BUILDER_PATH)
BUILDER = importlib.util.module_from_spec(BUILDER_SPEC)
BUILDER_SPEC.loader.exec_module(BUILDER)


def row(*, bucket, side, state, bid, ask, probability, token):
    return {
        "capture_generation_id": "generation-1",
        "captured_at_utc": "2026-07-31T12:05:00+00:00",
        "book_timestamp": "2026-07-31T12:04:00+00:00",
        "fetch_status": "ok",
        "icao": "SAEZ",
        "city": "Buenos Aires",
        "local_date": "2026-07-31",
        "market_unit": "C",
        "bucket_c": bucket,
        "side": side,
        "token_id": token,
        "best_bid": bid,
        "best_ask": ask,
        "bid_depth_usd": 50.0,
        "ask_depth_usd": 50.0,
        "spread": ask - bid if ask is not None and bid is not None else None,
        "fill_1usd": {
            "fully_filled": True,
            "avg_price": ask,
            "cost_usd": 1.0,
        },
        "bids_top": [{"price": bid, "size": 100.0}],
        "asks_top": [{"price": ask, "size": 100.0}],
        "model_features": {
            "exact_bucket_probability": {"probability": probability}
        },
        "weather_facts": {
            "market_source_contract_v10": {
                "market_station": "SAEZ",
                "decision_influence": False,
                "physical_bucket_state": {"state": state},
            }
        },
    }


def test_v10_compares_four_roles_and_selects_only_one_monetary_observation():
    rows = [
        row(bucket=25, side="YES", state="inside_bucket", bid=.54, ask=.56, probability=.60, token="yes25"),
        row(bucket=25, side="NO", state="inside_bucket", bid=.42, ask=.44, probability=.60, token="no25"),
        row(bucket=26, side="YES", state="below_bucket", bid=.18, ask=.20, probability=.25, token="yes26"),
        row(bucket=27, side="YES", state="below_bucket", bid=.04, ask=.06, probability=.08, token="yes27"),
    ]

    result = build_v10_case_observation(rows, fee_rate=.01)

    assert result["atomic_generation_status"] == "complete"
    assert result["missing_roles"] == []
    assert result["observations_preserved"] == 4
    assert set(result["alternatives"]) == {
        "current_yes", "current_no", "higher_step_1_yes", "higher_step_2_yes"
    }
    assert result["single_monetary_paper_selection"] is not None
    assert result["single_monetary_paper_selection"]["comparison_role"] in result["alternatives"]
    assert sum(
        1 for alternative in result["alternatives"].values()
        if alternative.get("execution", {}).get("entry_execution_status") == "executable"
    ) == 4
    assert result["selection_changes_v9"] is False
    assert result["safety"]["orders_sent"] is False
    hypothesis = result["forward_hypotheses"]["market_favorite_one_share"]
    assert hypothesis["shares"] == 1.0
    assert hypothesis["stake_usd"] == .56
    assert hypothesis["hard_price_filter"] is False
    assert hypothesis["decision_influence"] is False
    assert result["alternatives"]["current_yes"]["execution"][
        "intent_type"
    ] == "repricing"
    assert result["alternatives"]["current_yes"]["market_identity"][
        "token_id"
    ] == "yes25"
    assert result["alternatives"]["current_yes"]["book_snapshot"][
        "bids_top"
    ] == [{"price": .54, "size": 100.0}]


def test_v10_keeps_unexecutable_alternative_without_blocking_other_observations():
    rows = [
        row(bucket=25, side="YES", state="inside_bucket", bid=.54, ask=.56, probability=.60, token="yes25"),
        row(bucket=25, side="NO", state="inside_bucket", bid=.42, ask=.44, probability=.60, token="no25"),
        row(bucket=26, side="YES", state="below_bucket", bid=.18, ask=.20, probability=.25, token="yes26"),
        row(bucket=27, side="YES", state="below_bucket", bid=.04, ask=.06, probability=.08, token="yes27"),
    ]
    rows[-1]["fill_1usd"] = {"fully_filled": False, "avg_price": None}

    result = build_v10_case_observation(rows)

    higher = result["alternatives"]["higher_step_2_yes"]
    assert higher["availability_status"] == "captured"
    assert higher["execution"]["entry_execution_status"] == "unavailable"
    assert higher["execution"]["entry_rejection"] == "stake_not_fully_executable"
    assert higher["execution"]["intent_type"] == "observation"
    assert result["observations_preserved"] == 4
    assert result["single_monetary_paper_selection"] is not None


def test_v10_does_not_choose_current_bucket_from_legacy_metar_field():
    rows = [
        row(bucket=21, side="YES", state="passed_above", bid=.01, ask=.02, probability=.05, token="yes21"),
        row(bucket=25, side="YES", state="inside_bucket", bid=.80, ask=.82, probability=.70, token="yes25"),
        row(bucket=25, side="NO", state="inside_bucket", bid=.16, ask=.18, probability=.70, token="no25"),
        row(bucket=26, side="YES", state="below_bucket", bid=.08, ask=.10, probability=.15, token="yes26"),
        row(bucket=27, side="YES", state="below_bucket", bid=.02, ask=.04, probability=.05, token="yes27"),
    ]
    for item in rows:
        item["weather_facts"]["observed_max_c"] = 21.0

    result = build_v10_case_observation(rows)

    assert result["alternatives"]["current_yes"]["bucket"] == 25
    assert result["alternatives"]["current_no"]["bucket"] == 25


def test_final_source_marks_settlement_intent_without_changing_safety():
    item = row(
        bucket=25,
        side="YES",
        state="inside_bucket",
        bid=.98,
        ask=.99,
        probability=.99,
        token="yes25",
    )
    item["weather_facts"]["market_source_contract_v10"][
        "market_final_daily_max_c"
    ] = 25.0

    from core.degree_transition_v10_shadow import execution_observation

    result = execution_observation(item)

    assert result["intent_type"] == "settlement"
    assert result["decision_influence"] is False


def test_v10_builder_writes_atomic_board_and_preserves_all_rows(tmp_path):
    rows = [
        row(bucket=25, side="YES", state="inside_bucket", bid=.54, ask=.56, probability=.60, token="yes25"),
        row(bucket=25, side="NO", state="inside_bucket", bid=.42, ask=.44, probability=.60, token="no25"),
        row(bucket=26, side="YES", state="below_bucket", bid=.18, ask=.20, probability=.25, token="yes26"),
        row(bucket=27, side="YES", state="below_bucket", bid=.04, ask=.06, probability=.08, token="yes27"),
    ]
    payload = BUILDER.build_payload(
        {
            "schema_version": "temperature_ladder_books_latest_v2",
            "capture_generation_id": "generation-1",
            "evidence_builder_sha256": "e" * 64,
            "rows": rows,
        },
        stake_usd=1.0,
        fee_rate=.01,
    )
    path = tmp_path / "board.json"
    BUILDER.atomic_json(path, payload)
    written = json.loads(path.read_text(encoding="utf-8"))

    assert written["summary"]["cases"] == 1
    assert written["summary"]["cases_with_one_monetary_selection"] == 1
    assert written["summary"]["observations_preserved"] == 4
    assert written["summary"]["market_favorite_one_share_hypotheses"] == 1
    assert len(written["version_bundle_sha256"]) == 64
    assert written["version_manifest"]["selection_formula_changed"] is False
    assert written["version_manifest"]["source_evidence_builder_sha256"] == "e" * 64
    assert written["decision_influence"] is False
    assert not list(tmp_path.glob(".board.json.*"))


def test_v10_builder_starts_from_tmp(tmp_path):
    result = subprocess.run(
        [sys.executable, str(BUILDER_PATH), "--help"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "--input" in result.stdout


def test_real_bid_exit_walks_depth_and_rejects_unfillable_sale():
    position = {"entry_price": .20, "stake_usd": 1.0, "side": "YES"}
    book = row(bucket=26, side="YES", state="inside_bucket", bid=.30, ask=.32, probability=.5, token="yes26")
    book["bids_top"] = [
        {"price": .30, "size": 2.0},
        {"price": .28, "size": 2.0},
    ]

    full = real_bid_exit_observation(position, book, fraction=1.0, fee_rate=.01)
    partial = real_bid_exit_observation(position, book, fraction=.25, fee_rate=.01)

    assert full["exit_status"] == "insufficient_bid_depth"
    assert full["realizable_pnl_usd"] is None
    assert partial["exit_status"] == "executable"
    assert partial["intent_type"] == "repricing"
    assert partial["fill"]["average_bid"] == .30
    assert partial["realizable_pnl_usd"] > 0


def test_replacement_uses_real_exit_bid_new_ask_depth_and_both_fees():
    active = row(bucket=25, side="YES", state="passed_above", bid=.08, ask=.10, probability=.05, token="yes25")
    challenger = row(bucket=26, side="YES", state="inside_bucket", bid=.60, ask=.62, probability=.70, token="yes26")
    position = {
        "token_id": "yes25",
        "entry_price": .20,
        "stake_usd": 1.0,
        "side": "YES",
    }

    result = replacement_observation(
        position, active, challenger, fee_rate=.01
    )

    assert result["replacement_status"] == "executable"
    assert result["intent_type"] == "replacement"
    assert result["active_exit"]["fill"]["average_bid"] == .08
    assert result["challenger_entry"]["average_ask"] == .62
    assert result["exit_fee_usd"] > 0
    assert result["challenger_entry_fee_usd"] > 0
    assert result["expected_value_improvement_usd"] is not None
    assert result["all_observations_retained"] is True


def test_stale_quote_is_retained_but_never_marked_executable():
    from core.degree_transition_v10_shadow import execution_observation

    item = row(
        bucket=25, side="YES", state="inside_bucket", bid=.54, ask=.56,
        probability=.60, token="yes25",
    )
    item["book_timestamp"] = "2026-07-31T11:59:59+00:00"
    result = execution_observation(item, reference_utc=item["captured_at_utc"])
    assert result["entry_execution_status"] == "unavailable"
    assert result["entry_rejection"] == "stale_quote"
    assert result["quote_freshness"]["age_seconds"] > 300


def test_missing_bid_is_honest_exit_status_not_synthetic_fill():
    item = row(
        bucket=25, side="YES", state="inside_bucket", bid=None, ask=.56,
        probability=.60, token="yes25",
    )
    position = {"entry_price": .20, "stake_usd": 1.0, "side": "YES"}
    result = real_bid_exit_observation(
        position, item, reference_utc=item["captured_at_utc"]
    )
    assert result["exit_status"] == "unavailable"
    assert result["reason"] == "missing_bid"
    assert result["exit_bid_status"] == "missing_bid"
