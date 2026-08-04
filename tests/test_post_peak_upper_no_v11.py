import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from core.post_peak_upper_no_v11 import build_v11_case_observation


ROOT = Path(__file__).resolve().parents[1]
BUILDER_PATH = ROOT / "work" / "build_post_peak_upper_no_v11_shadow.py"
ACCOUNTANT_PATH = ROOT / "work" / "account_post_peak_upper_no_v11_forward.py"
REPLAY_PATH = ROOT / "work" / "replay_post_peak_upper_no_v11.py"
SPEC = importlib.util.spec_from_file_location("v11_builder", BUILDER_PATH)
assert SPEC and SPEC.loader
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


def row(side: str, bucket: float, *, state: str, ask: float, bid: float | None = None) -> dict:
    token = f"{side}-{bucket}"
    asks = [{"price": ask, "size": 1000.0}]
    bids = [{"price": bid, "size": 1000.0}] if bid is not None else []
    return {
        "capture_generation_id": "generation-1",
        "captured_at_utc": "2026-08-03T20:00:00Z",
        "fetch_status": "ok",
        "icao": "KLAX",
        "city": "Los Angeles",
        "local_date": "2026-08-03",
        "side": side,
        "bucket_c": bucket,
        "token_id": token,
        "best_ask": ask,
        "best_bid": bid,
        "ask_depth_usd": ask * 1000.0,
        "bid_depth_usd": (bid or 0.0) * 1000.0,
        "asks_top": asks,
        "bids_top": bids,
        "spread": ask - bid if bid is not None else None,
        "fill_1usd": {"fully_filled": True, "avg_price": ask},
        "weather_facts": {
            "market_source_contract_v10": {
                "market_station": "KLAX",
                "physical_pass_station": "KLAX",
                "settlement_station": "KLAX",
                "bucket_rule": "native_fahrenheit_range",
                "date_aligned": True,
                "source_status": "current_day_summary_open",
                "market_running_daily_max_c": 22.8,
                "physical_bucket_state": {"state": state},
            }
        },
    }


def timing(**overrides) -> dict:
    value = {
        "schema_version": "peak_timing_advisory_v1",
        "station": "KLAX",
        "local_date": "2026-08-03",
        "as_of_utc": "2026-08-03T19:55:00Z",
        "source_cutoff_utc": "2026-08-03T19:54:00Z",
        "timezone_status": "known",
        "fallback_used": False,
        "weather_context_usable": True,
        "phase": "AFTER_EXPECTED_WINDOW",
        "watch_status": "POST_WINDOW_REVIEW",
        "fifth_layer_verdict": "COOLING_STARTED",
        "uncertainty_reasons": [],
        "timing_anomalies": [],
        "minutes_to_peak": {"p90": -35},
        "expected_peak_local": {"p50": "12:03"},
    }
    value.update(overrides)
    return value


def ladder(*, upper_no_bid: float | None = 0.01) -> list[dict]:
    return [
        row("YES", 73, state="inside_bucket", ask=0.98, bid=0.97),
        row("NO", 73, state="inside_bucket", ask=0.03, bid=0.02),
        row("YES", 74, state="below_bucket", ask=0.99, bid=0.98),
        row("NO", 74, state="below_bucket", ask=0.017, bid=upper_no_bid),
        row("YES", 76, state="below_bucket", ask=0.001, bid=None),
    ]


def test_weather_selects_upper_no_before_price_and_preserves_all_rows() -> None:
    result = build_v11_case_observation(
        ladder(), peak_timing=timing(), fee_rate=0.05
    )
    assert result["paper_candidate_status"] == "ready"
    assert result["single_monetary_paper_selection"]["comparison_role"] == "higher_step_1_no"
    assert result["single_monetary_paper_selection"]["bucket"] == 74
    assert result["alternatives"]["higher_step_2_yes"]["execution"]["best_ask"] == 0.001
    assert result["weather_degree_selection"]["price_selects_degree"] is False
    assert result["observations_preserved"] == 5
    assert result["missing_roles"] == []
    execution = result["alternatives"]["higher_step_1_no"]["execution"]
    assert execution["entry_execution_status"] == "executable"
    assert execution["two_sided_book_status"] == "executable"
    assert execution["settlement_win_pnl_after_entry_costs_usd"] is not None


def test_future_timing_is_retained_but_cannot_open_paper_position() -> None:
    result = build_v11_case_observation(
        ladder(),
        peak_timing=timing(as_of_utc="2026-08-03T20:05:00Z"),
    )
    assert result["observations_preserved"] == 5
    assert result["paper_candidate_status"] == "observation_only"
    assert result["single_monetary_paper_selection"] is None
    assert "peak_timing_future_leakage" in result["paper_candidate_reasons"]


def test_reheating_and_missing_exit_depth_remain_explicit_observations() -> None:
    result = build_v11_case_observation(
        ladder(upper_no_bid=None),
        peak_timing=timing(
            watch_status="REHEATING_EXTENSION",
            fifth_layer_verdict="HEATING_CONTINUES",
            uncertainty_reasons=["post_rain_reheating_possible"],
        ),
    )
    assert result["observations_preserved"] == 5
    assert result["paper_candidate_status"] == "observation_only"
    assert result["alternatives"]["higher_step_1_no"]["execution"]["two_sided_book_status"] == "entry_only"
    assert "reheating_still_possible" in result["paper_candidate_reasons"]
    assert "upper_no_exit_depth_not_observed" in result["paper_candidate_reasons"]


def test_hko_old_rollover_state_is_observed_but_not_selected() -> None:
    rows = ladder()
    for item in rows:
        item["icao"] = "HKO"
        item["city"] = "Hong Kong"
        contract = item["weather_facts"]["market_source_contract_v10"]
        contract.update(
            {
                "market_station": "HKO",
                "physical_pass_station": "HKO",
                "settlement_station": "HKO",
                "bucket_rule": "one_decimal_floor",
                "market_running_daily_max_c": 28.9,
                "hko_day_epoch": None,
            }
        )
    hko_timing = timing(station="HKO")
    result = build_v11_case_observation(rows, peak_timing=hko_timing)
    assert result["observations_preserved"] == 5
    assert result["single_monetary_paper_selection"] is None
    assert "hko_source_day_epoch_unconfirmed" in result["paper_candidate_reasons"]


def test_future_running_max_time_is_never_a_causal_paper_selection() -> None:
    rows = ladder()
    for item in rows:
        item["weather_facts"].update(
            {
                "capture_local_time": "2026-08-03T00:50:00-07:00",
                "observed_max_time_local": "11:00",
                "observed_max_c": 22.8,
            }
        )
    result = build_v11_case_observation(rows, peak_timing=timing())
    assert result["single_monetary_paper_selection"] is None
    assert "running_max_time_in_future" in result["paper_candidate_reasons"]
    assert result["source_assessment"]["weather_time_identity"]["observed_max_time_local"] == "11:00"


def test_builder_keeps_source_missing_case_and_runs_from_tmp(tmp_path: Path) -> None:
    rows = ladder()
    for item in rows:
        contract = item["weather_facts"]["market_source_contract_v10"]
        contract["source_status"] = "row_missing"
        contract["market_running_daily_max_c"] = None
    source = {
        "schema_version": "temperature_ladder_books_v2",
        "capture_generation_id": "generation-1",
        "evidence_builder_sha256": "a" * 64,
        "rows": rows,
    }
    timing_payload = {
        "schema_version": "peak_timing_shadow_state_v2",
        "generated_at_utc": "2026-08-03T19:55:00Z",
        "rows": [timing()],
    }
    source_path = tmp_path / "source.json"
    timing_path = tmp_path / "timing.json"
    output_path = tmp_path / "out" / "latest.json"
    source_path.write_text(json.dumps(source), encoding="utf-8")
    timing_path.write_text(json.dumps(timing_payload), encoding="utf-8")
    completed = subprocess.run(
        [
            sys.executable,
            str(BUILDER_PATH),
            "--input",
            str(source_path),
            "--timing",
            str(timing_path),
            "--output",
            str(output_path),
        ],
        cwd="/tmp",
        check=True,
        capture_output=True,
        text=True,
    )
    assert "observation_only_cases" in completed.stdout
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["summary"]["cases"] == 1
    assert payload["summary"]["observations_preserved"] == 5
    assert payload["cases"][0]["single_monetary_paper_selection"] is None
    assert "station_running_max_unavailable" in payload["cases"][0]["paper_candidate_reasons"]
    assert payload["safety"]["orders_sent"] is False


def test_forward_accountant_opens_one_paper_position_and_settles_it(tmp_path: Path) -> None:
    source = {
        "schema_version": "temperature_ladder_books_v2",
        "capture_generation_id": "generation-accounting",
        "evidence_builder_sha256": "b" * 64,
        "rows": [
            {**item, "capture_generation_id": "generation-accounting"}
            for item in ladder()
        ],
    }
    timing_payload = {
        "schema_version": "peak_timing_shadow_state_v2",
        "generated_at_utc": "2026-08-03T19:55:00Z",
        "rows": [timing()],
    }
    board = builder.build_payload(source, timing_payload, stake_usd=1.0, fee_rate=0.05)
    board_path = tmp_path / "board.json"
    cache_path = tmp_path / "settlement.json"
    state_path = tmp_path / "state.json"
    journal_path = tmp_path / "journal.jsonl"
    report_path = tmp_path / "report.json"
    closeout_path = tmp_path / "official_weather_closeouts.json"
    board_path.write_text(json.dumps(board), encoding="utf-8")
    cache_path.write_text("{}", encoding="utf-8")
    closeout_path.write_text("{}", encoding="utf-8")
    command = [
        sys.executable,
        str(ACCOUNTANT_PATH),
        "--board",
        str(board_path),
        "--settlement-cache",
        str(cache_path),
        "--official-weather-closeouts",
        str(closeout_path),
        "--state",
        str(state_path),
        "--journal",
        str(journal_path),
        "--report",
        str(report_path),
        "--new-position-mode",
        "open",
    ]
    subprocess.run(command, cwd="/tmp", check=True, capture_output=True, text=True)
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert list(state["active"]) == ["KLAX|2026-08-03"]
    position = state["active"]["KLAX|2026-08-03"]
    assert position["selected_role"] == "higher_step_1_no"
    assert position["entry_passport_status"] == "complete"
    assert position["entry_passport"]["selection_policy"]["market_probability_used"] is False
    assert position["safety"]["orders_sent"] is False

    cache_path.write_text(
        json.dumps(
            {
                "event": {
                    "resolution_status": "resolved",
                    "official_result_confirmed": True,
                    "local_day_finished": True,
                    "checked_at_utc": "2026-08-04T06:00:00Z",
                    "token_settlements": {"NO-74": 1.0},
                }
            }
        ),
        encoding="utf-8",
    )
    closeout_path.write_text(
        json.dumps(
            {
                "schema_version": "official_weather_closeout_board_v1",
                "collector_code_sha256": "c" * 64,
                "generated_at_utc": "2026-08-04T06:01:00Z",
                "passports": {
                    "KLAX|2026-08-03": {
                        "schema_version": "official_weather_closeout_passport_v1",
                        "station": "KLAX",
                        "market_date": "2026-08-03",
                        "status": "PROVEN",
                        "reason": "official_station_date_daily_max_finalized",
                        "official_daily_max_c": 22.8,
                        "source_finalized": True,
                        "date_aligned": True,
                        "station_aligned": True,
                        "passport_sha256": "d" * 64,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    subprocess.run(command, cwd="/tmp", check=True, capture_output=True, text=True)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["positions"]["eligible_officially_closed"] == 1
    assert report["positions"]["official_weather_result_confirmed"] == 1
    assert report["selected_portfolio"]["wins"] == 1
    assert report["selected_portfolio"]["hold_pnl_after_entry_costs_usd"] > 0
    assert report["selected_portfolio"]["pnl_without_largest_winner_usd"] == 0
    assert report["market_probability_used"] is False
    assert report["safety"]["telegram_sent"] is False


def test_causal_replay_uses_only_timing_known_before_capture(tmp_path: Path) -> None:
    books = tmp_path / "books.jsonl"
    timing_journal = tmp_path / "timing.jsonl"
    settlement = tmp_path / "settlement.json"
    output = tmp_path / "replay.json"
    rows = ladder()
    books.write_text("".join(json.dumps(item) + "\n" for item in rows), encoding="utf-8")
    timing_journal.write_text(
        "\n".join(
            [
                json.dumps(timing(as_of_utc="2026-08-03T19:55:00Z")),
                json.dumps(timing(as_of_utc="2026-08-03T20:05:00Z", source_cutoff_utc="2026-08-03T20:04:00Z")),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    settlement.write_text(
        json.dumps(
            {
                "event": {
                    "resolution_status": "resolved",
                    "official_result_confirmed": True,
                    "local_day_finished": True,
                    "token_settlements": {"NO-74": 1.0},
                }
            }
        ),
        encoding="utf-8",
    )
    subprocess.run(
        [
            sys.executable,
            str(REPLAY_PATH),
            "--book",
            str(books),
            "--timing-journal",
            str(timing_journal),
            "--settlement-cache",
            str(settlement),
            "--output",
            str(output),
        ],
        cwd="/tmp",
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["summary"]["selected_positions"] == 1
    assert payload["summary"]["wins"] == 1
    assert payload["closed_positions"][0]["timing_as_of_utc"] == "2026-08-03T19:55:00Z"
    assert payload["causal_contract"]["settlement_used_only_for_scoring"] is True
    assert payload["safety"]["orders_sent"] is False
