import importlib.util
import json
import subprocess
import sys
from pathlib import Path

from core.source_aligned_v12_shadow import build_v12_event


ROOT = Path(__file__).resolve().parents[1]
BUILDER_PATH = ROOT / "work/build_source_aligned_v12_shadow.py"
SPEC = importlib.util.spec_from_file_location("v12_builder", BUILDER_PATH)
assert SPEC and SPEC.loader
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


def quote(label: str, side: str, ask: float, bid: float | None) -> dict:
    return {
        "status": "two_sided" if bid is not None else "ask_only",
        "present": True,
        "bucket_label": label,
        "bucket_market_unit": float(label),
        "side": side,
        "best_ask": ask,
        "best_bid": bid,
        "ask_depth_usd": 100.0,
        "bid_depth_usd": 100.0 if bid is not None else 0.0,
        "spread": ask - bid if bid is not None else None,
        "fetch_status": "ok",
        "fill_1usd": {"fully_filled": True, "avg_price": ask},
        "asks_top": [{"price": ask, "size": 1000.0}],
        "bids_top": ([{"price": bid, "size": 1000.0}] if bid is not None else []),
        "captured_at_utc": "2026-08-03T14:00:00+00:00",
        "capture_generation_id": "g-v12",
    }


def event(*, source_status: str = "complete", current_no_ask: float = 0.25) -> dict:
    return {
        "capture_generation_id": "g-v12",
        "icao": "EHAM",
        "city": "Amsterdam",
        "local_date": "2026-08-03",
        "event_slug": "amsterdam-aug-3",
        "source_status": source_status,
        "weather": {
            "running_daily_max_c": 31.0,
            "source": "wu_fast_station_day_high_water",
        },
        "probability_surface": {
            "status": "available",
            "total_probability_mass": 1.0,
            "conditioning_floor_c": 31.0,
            "rows": [
                {"bucket_label": "31", "probability": 0.8},
                {"bucket_label": "32", "probability": 0.15},
                {"bucket_label": "33", "probability": 0.05},
            ],
        },
        "ladder_roles": {
            "current_yes": quote("31", "YES", 0.5, 0.45),
            "current_no": quote("31", "NO", current_no_ask, 0.2),
            "higher_step_1_yes": quote("32", "YES", 0.1, 0.08),
            "higher_step_2_yes": quote("33", "YES", 0.05, None),
        },
    }


def timing(**overrides) -> dict:
    value = {
        "station": "EHAM",
        "local_date": "2026-08-03",
        "as_of_utc": "2026-08-03T13:58:00+00:00",
        "source_cutoff_utc": "2026-08-03T13:57:00+00:00",
        "phase": "INSIDE_EXPECTED_WINDOW",
        "watch_status": "ACTIVE_HEATING_REVIEW",
        "minutes_to_peak": {"p50": 65},
        "expected_peak_local": {"p50": "16:05"},
        "historical_peak_range_local": {"low": "14:30", "high": "17:30"},
        "fifth_layer_verdict": "HEATING_CONTINUES",
        "uncertainty_reasons": [],
    }
    value.update(overrides)
    return value


def test_v12_compares_all_four_roles_and_keeps_one_shadow_hypothesis() -> None:
    result = build_v12_event(event(), peak_timing=timing())

    assert set(result["alternatives"]) == {
        "current_yes", "current_no", "higher_step_1_yes", "higher_step_2_yes"
    }
    assert result["alternatives"]["current_no"]["weather_probability"] == 0.2
    assert result["single_monetary_shadow_selection"]["role"] == "current_yes"
    assert result["all_observations_retained"] is True
    assert result["decision_influence"] is False
    assert result["safety"]["orders_sent"] is False


def test_v12_retains_exit_quote_without_adding_a_fifth_alternative() -> None:
    source = event()
    retained = quote("30", "YES", 0.12, 0.1)
    retained.update({
        "token_id": "frozen-old-token",
        "tracked_shadow_position": True,
        "position_key": "EHAM|2026-08-03",
        "decision_influence": False,
    })
    source["retained_position_quotes"] = [retained]

    result = build_v12_event(source, peak_timing=timing())

    assert len(result["alternatives"]) == 4
    assert result["retained_position_quotes"] == [retained]
    assert result["single_monetary_shadow_selection"]["role"] == "current_yes"


def test_unselected_retained_quote_uses_separate_journal_field(tmp_path) -> None:
    source = event(source_status="source_missing")
    source["retained_position_quotes"] = [{
        "token_id": "frozen-old-token",
        "capture_generation_id": "g-v12",
        "best_bid": 0.1,
        "bids_top": [{"price": 0.1, "size": 10.0}],
        "decision_influence": False,
    }]
    built = build_v12_event(source, peak_timing=timing())
    assert built["single_monetary_shadow_selection"] is None
    board = {
        "capture_generation_id": "g-v12",
        "atomic_probability_formula_version": "frozen",
        "generated_at_utc": "2026-08-03T14:00:00+00:00",
        "events": [built],
        "safety": {"shadow_only": True},
    }

    result = BUILDER.append_decision_journal(
        board,
        journal_dir=tmp_path / "journal",
        state_path=tmp_path / "state.json",
    )
    record = json.loads(Path(result["path"]).read_text().splitlines()[0])

    assert record["schema_version"] == "source_aligned_v12_decision_journal_v2"
    assert record["selection_events"] == []
    assert len(record["position_observation_events"]) == 1
    assert record["position_observation_events"][0][
        "retained_position_quotes"
    ][0]["token_id"] == "frozen-old-token"


def test_missing_bid_is_honest_entry_only_not_fabricated() -> None:
    result = build_v12_event(event(), peak_timing=timing())
    plus_two = result["alternatives"]["higher_step_2_yes"]

    assert plus_two["quote"]["best_bid"] is None
    assert plus_two["execution"]["two_sided_book_status"] == "entry_only"
    assert plus_two["execution"]["immediate_exit_pnl_usd"] is None


def test_incomplete_source_preserves_comparison_without_selection() -> None:
    result = build_v12_event(event(source_status="source_missing"), peak_timing=timing())

    assert len(result["alternatives"]) == 4
    assert result["single_monetary_shadow_selection"] is None
    assert "source_evidence_incomplete" in result["promotion_gate"]["reasons"]


def test_incomplete_source_retains_atomic_generation_without_quote_ids() -> None:
    source = event(source_status="source_missing")
    for quote_row in source["ladder_roles"].values():
        quote_row.pop("capture_generation_id")

    result = build_v12_event(source, peak_timing=timing())

    assert result["capture_generation_id"] == "g-v12"
    assert result["all_observations_retained"] is True
    assert result["single_monetary_shadow_selection"] is None


def test_conflicting_same_station_maxima_keep_all_roles_without_selection() -> None:
    source = event()
    source["weather"].update({
        "official_history_running_daily_max_c": 33.0,
        "operational_running_daily_max_c": 32.0,
        "aviation_context": {"running_daily_max_c": 32.0},
    })

    result = build_v12_event(source, peak_timing=timing())

    assert len(result["alternatives"]) == 4
    assert result["source_integrity"]["code"] == "SETTLEMENT_SOURCE_CONFLICT"
    assert result["single_monetary_shadow_selection"] is None
    assert "settlement_source_conflict" in result["promotion_gate"]["reasons"]


def test_later_timing_computation_is_visible_while_source_cutoff_controls_causality() -> None:
    result = build_v12_event(
        event(), peak_timing=timing(as_of_utc="2026-08-03T14:05:00+00:00")
    )

    assert result["timing_passport"]["status"] == "causal_available"
    assert "timing_computed_after_capture" in result["timing_passport"]["processing_warnings"]
    assert "timing_future_leakage" not in result["promotion_gate"]["reasons"]
    assert len(result["alternatives"]) == 4


def test_future_weather_cutoff_blocks_promotion_but_keeps_observations() -> None:
    result = build_v12_event(
        event(), peak_timing=timing(source_cutoff_utc="2026-08-03T14:05:00+00:00")
    )

    assert result["timing_passport"]["status"] == "incomplete"
    assert "weather_future_leakage" in result["promotion_gate"]["reasons"]
    assert len(result["alternatives"]) == 4


def test_cheap_current_no_is_only_hypothesis_until_timing_calibration() -> None:
    result = build_v12_event(event(current_no_ask=0.01), peak_timing=timing())

    assert result["single_monetary_shadow_selection"]["role"] == "current_no"
    assert result["promotion_gate"]["status"] == "not_ready"
    assert "current_no_timing_conditioning_not_calibrated" in result["promotion_gate"]["reasons"]
    assert result["alternatives"]["current_no"]["evidence_warnings"]


def test_builder_runs_from_tmp_and_writes_shadow_only_board(tmp_path: Path) -> None:
    atomic_path = tmp_path / "atomic.json"
    timing_path = tmp_path / "timing.json"
    output_path = tmp_path / "out/latest.json"
    journal_dir = tmp_path / "out/journal"
    journal_state = tmp_path / "out/journal_state.json"
    atomic_path.write_text(json.dumps({
        "capture_generation_id": "g-v12",
        "probability_formula_version": "market_interval_normal_calibrated_v1",
        "events": [event()],
    }), encoding="utf-8")
    timing_path.write_text(json.dumps({"rows": [timing()]}), encoding="utf-8")

    completed = subprocess.run(
        [
            sys.executable, str(BUILDER_PATH),
            "--atomic", str(atomic_path),
            "--timing", str(timing_path),
            "--output", str(output_path),
            "--journal-dir", str(journal_dir),
            "--journal-state", str(journal_state),
        ],
        cwd="/tmp",
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(output_path.read_text(encoding="utf-8"))

    assert "shadow_selections" in completed.stdout
    assert payload["summary"]["events"] == 1
    assert payload["safety"]["shadow_only"] is True
    assert payload["safety"]["orders_sent"] is False
    assert payload["journal"]["status"] == "appended"
    journal_files = list(journal_dir.glob("decisions_*.jsonl"))
    assert len(journal_files) == 1
    records = [json.loads(line) for line in journal_files[0].read_text().splitlines()]
    assert len(records) == 1
    assert len(records[0]["selection_events"]) == 1
    assert set(records[0]["selection_events"][0]["alternatives"]) == {
        "current_yes", "current_no", "higher_step_1_yes", "higher_step_2_yes"
    }
    assert len(records[0]["event_receipts"]) == 1

    subprocess.run(
        [
            sys.executable, str(BUILDER_PATH),
            "--atomic", str(atomic_path),
            "--timing", str(timing_path),
            "--output", str(output_path),
            "--journal-dir", str(journal_dir),
            "--journal-state", str(journal_state),
        ],
        cwd="/tmp",
        check=True,
        capture_output=True,
        text=True,
    )
    records = [json.loads(line) for line in journal_files[0].read_text().splitlines()]
    assert len(records) == 1
    assert json.loads(output_path.read_text())["journal"]["status"] == "already_recorded"
