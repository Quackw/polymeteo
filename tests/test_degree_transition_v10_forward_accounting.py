import argparse
import copy
import importlib.util
import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BUILDER_PATH = ROOT / "work" / "build_degree_transition_v10_shadow.py"
ACCOUNTANT_PATH = ROOT / "work" / "account_degree_transition_v10_forward.py"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BUILDER = load_module("v10_forward_test_builder", BUILDER_PATH)
ACCOUNTANT = load_module("v10_forward_accountant", ACCOUNTANT_PATH)


def row(*, bucket, side, state, bid, ask, probability, token, generation="g1"):
    return {
        "capture_generation_id": generation,
        "capture_schema_version": "temperature_ladder_books_v2",
        "captured_at_utc": "2026-08-02T10:00:00+00:00",
        "fetch_status": "ok",
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-08-02",
        "market_unit": "C",
        "bucket_c": bucket,
        "side": side,
        "token_id": token,
        "condition_id": f"condition-{bucket}",
        "market_slug": f"hko-{bucket}-{side.lower()}",
        "event_slug": "highest-temperature-in-hong-kong-on-august-2-2026",
        "event_url": "https://polymarket.test/hko-2026-08-02",
        "best_bid": bid,
        "best_ask": ask,
        "bid_depth_usd": 50.0,
        "ask_depth_usd": 50.0,
        "spread": ask - bid,
        "fill_1usd": {
            "fully_filled": True,
            "avg_price": ask,
            "cost_usd": 1.0,
        },
        "bids_top": [{"price": bid, "size": 100.0}],
        "asks_top": [{"price": ask, "size": 100.0}],
        "book_hash": f"book-{token}",
        "book_timestamp": "1785664800000",
        "model_features": {
            "exact_bucket_probability": {"probability": probability}
        },
        "weather_facts": {
            "market_source_contract_v10": {
                "schema_version": "weather_market_source_contract_v1",
                "market_station": "HKO",
                "physical_pass_station": "HKO",
                "settlement_station": "HKO",
                "nearby_aviation_reference": "VHHH",
                "bucket_rule": "one_decimal_floor",
                "source_status": "verified_live_provisional",
                "market_current_temp_c": 28.1,
                "market_running_daily_max_c": 28.9,
                "decision_influence": False,
                "aviation_context": {
                    "station": "VHHH",
                    "temp_c": 30.0,
                    "decision_influence": False,
                    "cannot_set_hko_maximum": True,
                },
                "physical_bucket_state": {"state": state},
            }
        },
    }


def make_board(*, generation="g1", market_date="2026-08-02"):
    rows = [
        row(bucket=28, side="YES", state="inside_bucket", bid=.54, ask=.56, probability=.70, token="yes28", generation=generation),
        row(bucket=28, side="NO", state="inside_bucket", bid=.42, ask=.44, probability=.70, token="no28", generation=generation),
        row(bucket=29, side="YES", state="below_bucket", bid=.18, ask=.20, probability=.25, token="yes29", generation=generation),
        row(bucket=30, side="YES", state="below_bucket", bid=.04, ask=.06, probability=.08, token="yes30", generation=generation),
    ]
    for item in rows:
        item["local_date"] = market_date
        item["event_slug"] = f"hko-{market_date}"
    return BUILDER.build_payload(
        {
            "schema_version": "temperature_ladder_books_v2",
            "capture_generation_id": generation,
            "evidence_builder_sha256": "e" * 64,
            "rows": rows,
        },
        stake_usd=1.0,
        fee_rate=.05,
    )


def args_for(tmp_path, board, settlement=None):
    board_path = tmp_path / "board.json"
    settlement_path = tmp_path / "settlement.json"
    board_path.write_text(json.dumps(board), encoding="utf-8")
    settlement_path.write_text(json.dumps(settlement or {}), encoding="utf-8")
    return argparse.Namespace(
        board=board_path,
        settlement_cache=settlement_path,
        state=tmp_path / "state.json",
        journal=tmp_path / "journal.jsonl",
        report=tmp_path / "report.json",
        required_closed=20,
        required_days=3,
        new_position_mode="open",
        quarantine_reason="test_replay_explicit_open",
    )


def test_default_quarantine_retains_generation_without_opening_position(tmp_path):
    board = make_board()
    args = args_for(tmp_path, board)
    args.new_position_mode = "observation_only"
    args.quarantine_reason = "confirmed_forward_failure"

    report = ACCOUNTANT.run(args)
    state = json.loads(args.state.read_text(encoding="utf-8"))
    events = [
        json.loads(line)
        for line in args.journal.read_text(encoding="utf-8").splitlines()
    ]

    assert state["active"] == {}
    assert state["closed"] == {}
    assert state["seen_capture_generation_ids"] == ["g1"]
    assert report["operational_control"] == {
        "new_position_mode": "observation_only",
        "new_positions_quarantined": True,
        "quarantine_reason": "confirmed_forward_failure",
        "effective_at_utc": state["operational_control"]["effective_at_utc"],
        "all_observations_retained": True,
        "existing_positions_continue_settlement": True,
    }
    assert events[-1]["case_observations"][0]["action"] == (
        "new_position_quarantined_observation_retained"
    )


def test_opens_one_station_date_position_with_complete_immutable_passport(tmp_path):
    board = make_board()
    args = args_for(tmp_path, board)

    report = ACCOUNTANT.run(args)
    state = json.loads(args.state.read_text(encoding="utf-8"))
    position = state["active"]["HKO|2026-08-02"]

    assert report["positions"] == {
        "total": 1,
        "active": 1,
        "officially_settled": 0,
        "complete_entry_passports": 1,
        "partial_entry_passports": 0,
        "eligible_officially_closed": 0,
    }
    assert position["settlement_station"] == "HKO"
    assert position["entry_passport"]["station_contract"][
        "nearby_aviation_reference"
    ] == "VHHH"
    assert position["entry_passport"]["station_contract"][
        "aviation_context"
    ]["decision_influence"] is False
    assert position["entry_passport_status"] == "complete"
    assert len(position["entry_passport_sha256"]) == 64
    assert set(position["comparison_tracks"]) == set(ACCOUNTANT.ROLES)
    assert position["entry_passport"]["selection_formula_changed"] is False
    assert report["formula_changed"] is False
    assert report["safety"]["orders_sent"] is False


def test_same_generation_is_idempotent_and_new_generation_keeps_first_position(tmp_path):
    first = make_board(generation="g1")
    args = args_for(tmp_path, first)
    ACCOUNTANT.run(args)
    state = json.loads(args.state.read_text(encoding="utf-8"))
    original_token = state["active"]["HKO|2026-08-02"]["token_id"]
    original_journal_lines = args.journal.read_text(encoding="utf-8").splitlines()

    ACCOUNTANT.run(args)
    assert args.journal.read_text(encoding="utf-8").splitlines() == original_journal_lines

    second = make_board(generation="g2")
    second["cases"][0]["single_monetary_paper_selection"] = {
        "comparison_role": "current_no",
        "token_id": "no28",
        "expected_pnl_after_entry_costs_usd": 99.0,
        "selection_status": "best_executable_shadow_observation",
    }
    args.board.write_text(json.dumps(second), encoding="utf-8")
    ACCOUNTANT.run(args)
    state = json.loads(args.state.read_text(encoding="utf-8"))

    assert state["active"]["HKO|2026-08-02"]["token_id"] == original_token
    assert state["seen_capture_generation_ids"] == ["g1", "g2"]
    events = [json.loads(line) for line in args.journal.read_text(encoding="utf-8").splitlines()]
    assert events[-1]["case_observations"][0]["action"] == "existing_station_date_position_retained"


def test_official_exchange_resolution_closes_selected_and_all_four_tracks(tmp_path):
    board = make_board()
    args = args_for(tmp_path, board)
    ACCOUNTANT.run(args)
    state = json.loads(args.state.read_text(encoding="utf-8"))
    position = state["active"]["HKO|2026-08-02"]
    selected_token = position["token_id"]
    tokens = {
        track["token_id"]
        for track in position["comparison_tracks"].values()
    }
    settlements = {token: float(token == selected_token) for token in tokens}
    args.settlement_cache.write_text(
        json.dumps(
            {
                "hko-2026-08-02": {
                    "checked_at_utc": "2026-08-02T23:00:00+00:00",
                    "closed_time": "2026-08-02 22:59:00+00",
                    "resolution_status": "resolved",
                    "token_settlements": settlements,
                }
            }
        ),
        encoding="utf-8",
    )

    report = ACCOUNTANT.run(args)
    state = json.loads(args.state.read_text(encoding="utf-8"))
    closed = state["closed"]["HKO|2026-08-02"]
    expected = (
        float(position["shares"])
        - float(position["stake_usd"])
        - float(position["entry_fee_usd"])
    )

    assert state["active"] == {}
    assert closed["official_result_confirmed"] is True
    assert closed["settlement_evidence"]["confirmation_basis"] == "polymarket_resolved_closed"
    assert closed["selected_result"]["hold_pnl_after_entry_costs_usd"] == round(expected, 6)
    assert all(
        result["status"] == "officially_settled"
        for result in closed["comparison_results"].values()
    )
    assert report["positions"]["eligible_officially_closed"] == 1
    assert report["evidence_gate"]["independent_days"] == 1
    assert report["selected_portfolio"]["officially_settled"] == 1


def test_missing_role_is_preserved_without_blocking_paper_position(tmp_path):
    board = make_board()
    case = board["cases"][0]
    selected_role = case["single_monetary_paper_selection"]["comparison_role"]
    missing_role = next(role for role in ACCOUNTANT.ROLES if role != selected_role)
    case["alternatives"][missing_role] = {
        "comparison_role": missing_role,
        "availability_status": "missing_observation",
        "decision_influence": False,
    }
    case["missing_roles"] = [missing_role]
    args = args_for(tmp_path, board)

    report = ACCOUNTANT.run(args)
    state = json.loads(args.state.read_text(encoding="utf-8"))
    position = state["active"]["HKO|2026-08-02"]

    assert position["entry_passport_status"] == "partial"
    assert position["comparison_tracks"][missing_role][
        "availability_status"
    ] == "missing_observation"
    assert report["positions"]["active"] == 1
    assert report["positions"]["partial_entry_passports"] == 1
    assert report["evidence_gate"]["eligible_officially_closed"] == 0


def test_captured_but_unexecutable_alternative_keeps_complete_passport(tmp_path):
    board = make_board()
    case = board["cases"][0]
    selected_role = case["single_monetary_paper_selection"]["comparison_role"]
    other_role = next(role for role in ACCOUNTANT.ROLES if role != selected_role)
    case["alternatives"][other_role]["execution"][
        "entry_execution_status"
    ] = "unavailable"
    case["alternatives"][other_role]["execution"][
        "entry_rejection"
    ] = "stake_not_fully_executable"
    args = args_for(tmp_path, board)

    report = ACCOUNTANT.run(args)
    state = json.loads(args.state.read_text(encoding="utf-8"))
    position = state["active"]["HKO|2026-08-02"]

    assert position["entry_passport_status"] == "complete"
    assert position["comparison_tracks"][other_role][
        "entry_rejection"
    ] == "stake_not_fully_executable"
    assert report["positions"]["complete_entry_passports"] == 1
    assert report["positions"]["active"] == 1


def test_version_mismatch_is_observed_but_not_mixed_into_frozen_cohort(tmp_path):
    first = make_board(generation="g1")
    args = args_for(tmp_path, first)
    ACCOUNTANT.run(args)
    second = make_board(generation="g2", market_date="2026-08-03")
    second["version_manifest"]["selection_contract_code_sha256"] = "f" * 64
    second["version_bundle_sha256"] = "bad-version"
    second["version_manifest"]["version_bundle_sha256"] = "bad-version"
    args.board.write_text(json.dumps(second), encoding="utf-8")

    report = ACCOUNTANT.run(args)
    state = json.loads(args.state.read_text(encoding="utf-8"))

    assert "HKO|2026-08-03" not in state["active"]
    assert state["version_mismatch_generations"] == ["g2"]
    assert report["observations"]["capture_generations"] == 2
    assert report["observations"]["version_mismatch_generations"] == 1
    events = [json.loads(line) for line in args.journal.read_text(encoding="utf-8").splitlines()]
    assert events[-1]["case_observations"][0]["action"] == "version_mismatch_observed_not_mixed"


def test_accountant_code_version_mismatch_is_observed_not_mixed(tmp_path, monkeypatch):
    first = make_board(generation="g1")
    args = args_for(tmp_path, first)
    ACCOUNTANT.run(args)
    second = make_board(generation="g2", market_date="2026-08-03")
    args.board.write_text(json.dumps(second), encoding="utf-8")
    original_file_sha256 = ACCOUNTANT.file_sha256

    def changed_accountant_hash(path):
        if path.resolve() == ACCOUNTANT_PATH.resolve():
            return "f" * 64
        return original_file_sha256(path)

    monkeypatch.setattr(ACCOUNTANT, "file_sha256", changed_accountant_hash)
    report = ACCOUNTANT.run(args)
    state = json.loads(args.state.read_text(encoding="utf-8"))

    assert "HKO|2026-08-03" not in state["active"]
    assert state["version_mismatch_generations"] == ["g2"]
    assert report["observations"]["version_mismatch_generations"] == 1
    events = [json.loads(line) for line in args.journal.read_text(encoding="utf-8").splitlines()]
    assert events[-1]["board_version_match"] is True
    assert events[-1]["accounting_version_match"] is False
    assert events[-1]["frozen_version_match"] is False


def test_explicit_official_settlement_is_accepted_without_exchange_close_time():
    index = ACCOUNTANT.settlement_index(
        {
            "hko-2026-08-02": {
                "resolution_status": "resolved",
                "official_result_confirmed": True,
                "local_day_finished": True,
                "checked_at_utc": "2026-08-02T23:00:00+00:00",
                "token_settlements": {"yes28": 1.0},
            }
        }
    )

    assert index["yes28"]["final_value_per_share"] == 1.0
    assert index["yes28"]["evidence"]["confirmation_basis"] == "official_source_and_exchange"


def test_evidence_gate_requires_twenty_complete_closes_across_three_days():
    board = make_board()
    state = ACCOUNTANT.new_state(board)
    template = ACCOUNTANT.build_position(
        board["cases"][0], board, state["frozen_version_manifest"]
    )
    assert template is not None
    closed = {}
    for index in range(20):
        position = copy.deepcopy(template)
        market_date = f"2026-08-{2 + index % 3:02d}"
        key = f"HKO-{index}|{market_date}"
        position.update(
            {
                "position_key": key,
                "market_date": market_date,
                "status": "officially_settled",
                "official_result_confirmed": True,
                "selected_result": {
                    "status": "officially_settled",
                    "hold_pnl_after_entry_costs_usd": 0.1,
                },
                "comparison_results": {
                    role: {
                        "status": "officially_settled",
                        "hold_pnl_after_entry_costs_usd": 0.05,
                    }
                    for role in ACCOUNTANT.ROLES
                },
            }
        )
        closed[key] = position
    state["closed"] = closed

    report = ACCOUNTANT.build_report(state, required_closed=20, required_days=3)

    assert report["evidence_gate"]["met"] is True
    assert report["evidence_gate"]["eligible_officially_closed"] == 20
    assert report["evidence_gate"]["independent_days"] == 3
    assert report["selected_portfolio"]["hold_pnl_after_entry_costs_usd"] == 2.0
    assert report["comparison_portfolios"]["roles"]["current_no"][
        "hold_pnl_after_entry_costs_usd"
    ] == 1.0


def test_accountant_starts_from_tmp(tmp_path):
    result = subprocess.run(
        [sys.executable, str(ACCOUNTANT_PATH), "--help"],
        cwd=tmp_path,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "--settlement-cache" in result.stdout
