import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "work" / "compare_v11_v12_causal.py"
SPEC = importlib.util.spec_from_file_location("compare_v11_v12", SCRIPT)
assert SPEC and SPEC.loader
compare = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(compare)


def v11(opened="2026-08-03T15:00:00Z"):
    return {
        "closed": {
            "LIMC|2026-08-03": {
                "settlement_station": "LIMC",
                "market_date": "2026-08-03",
                "opened_at_utc": opened,
                "selected_role": "higher_step_1_no",
                "bucket": 37,
                "status": "officially_settled",
            }
        }
    }


def record(generated):
    event = {
        "icao": "LIMC",
        "local_date": "2026-08-03",
        "single_monetary_shadow_selection": {
            "role": "current_yes",
            "bucket_label": "36",
            "side": "YES",
        },
        "alternatives": {
            "current_yes": {
                "execution": {
                    "entry_execution_status": "executable",
                    "shares": 2.0,
                    "stake_usd": 1.0,
                    "entry_fee_usd": 0.02,
                }
            }
        },
    }
    return {
        "board_generated_at_utc": generated,
        "capture_generation_id": "generation-1",
        "event_receipts": [
            {
                "icao": "LIMC",
                "local_date": "2026-08-03",
                "selected": True,
            }
        ],
        "selection_events": [event],
    }


def closeout():
    return {
        "passports": {
            "LIMC|2026-08-03": {
                "status": "PROVEN",
                "official_daily_max_c": 36.0,
                "bucket_rule": "nearest_integer",
                "market_temperature_unit": "C",
            }
        }
    }


def test_future_v12_board_is_never_used_as_causal_evidence():
    report = compare.build(v11(), [record("2026-08-03T15:01:00Z")], closeout())
    row = report["positions"][0]
    assert row["comparison_status"] == "NO_EVIDENCE"
    assert row["reason"] == "no_v12_record_at_or_before_v11_entry"
    assert report["summary"]["causally_comparable"] == 0


def test_same_event_pre_entry_v12_board_is_compared_and_scored():
    report = compare.build(v11(), [record("2026-08-03T14:59:00Z")], closeout())
    row = report["positions"][0]
    assert row["comparison_status"] == "PROVEN"
    assert row["v12_role"] == "current_yes"
    assert row["selection_agreement"] is False
    assert row["v12_score"]["won"] is True
    assert row["v12_score"]["hold_pnl_after_entry_costs_usd"] == 0.98


def test_tail_bucket_is_scored_from_celsius_interval_not_label_text():
    event = record("2026-08-03T14:59:00Z")["selection_events"][0]
    event["single_monetary_shadow_selection"].update({
        "bucket_label": "≤35",
        "side": "YES",
    })
    event["alternatives"]["current_yes"]["quote"] = {
        "bucket_interval_c": {"low": None, "high": 35.5},
    }
    passport = closeout()["passports"]["LIMC|2026-08-03"]
    passport["official_daily_max_c"] = 35.4
    score = compare.score_v12(event, passport)
    assert score["status"] == "scored"
    assert score["won"] is True
    assert score["official_value_inside_selected_interval"] is True


def test_upper_tail_no_wins_when_official_value_is_below_interval():
    event = record("2026-08-03T14:59:00Z")["selection_events"][0]
    event["single_monetary_shadow_selection"].update({
        "bucket_label": "≥37",
        "side": "NO",
    })
    event["alternatives"]["current_yes"]["quote"] = {
        "bucket_interval_c": {"low": 36.5, "high": None},
    }
    passport = closeout()["passports"]["LIMC|2026-08-03"]
    score = compare.score_v12(event, passport)
    assert score["status"] == "scored"
    assert score["won"] is True
    assert score["official_value_inside_selected_interval"] is False


def test_journal_is_streamed_and_only_compact_match_is_retained(tmp_path: Path, monkeypatch):
    journal = tmp_path / "journal"
    journal.mkdir()
    path = journal / "decisions_2026-08-03.jsonl"
    irrelevant = record("2026-08-03T14:58:00Z")
    irrelevant["large_unused_board"] = "x" * 1_000_000
    path.write_text(json.dumps(irrelevant) + "\n" + json.dumps(record("2026-08-03T14:59:00Z")) + "\n")

    original = Path.read_text
    def reject_bulk_journal_read(self, *args, **kwargs):
        if self == path:
            raise AssertionError("journal must be streamed, not read_text() into memory")
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", reject_bulk_journal_read)

    report = compare.build(v11(), compare.journal_records(journal), closeout())
    assert report["summary"]["causally_comparable"] == 1
    assert "large_unused_board" not in report["positions"][0]


def test_each_position_uses_its_own_cutoff_for_same_station_day():
    state = v11("2026-08-03T15:00:00Z")
    state["active"] = {
        "duplicate-research-leg": {
            **state["closed"]["LIMC|2026-08-03"],
            "opened_at_utc": "2026-08-03T14:58:30Z",
        }
    }
    report = compare.build(
        state,
        [record("2026-08-03T14:58:00Z"), record("2026-08-03T14:59:00Z")],
        closeout(),
    )
    by_key = {row["position_key"]: row for row in report["positions"]}
    assert by_key["LIMC|2026-08-03"]["v12_board_generated_at_utc"] == (
        "2026-08-03T14:59:00Z"
    )
    assert by_key["duplicate-research-leg"]["v12_board_generated_at_utc"] == (
        "2026-08-03T14:58:00Z"
    )


def test_future_rows_are_rejected_before_expensive_json_parse(tmp_path: Path, monkeypatch):
    journal = tmp_path / "journal"
    journal.mkdir()
    path = journal / "decisions_2026-08-05.jsonl"
    future = record("2026-08-05T14:59:00Z")
    future["large_unused_board"] = "x" * 1_000_000
    causal = record("2026-08-03T14:59:00Z")
    path.write_bytes(json.dumps(future).encode() + b"\n" + json.dumps(causal).encode() + b"\n")

    calls = 0
    original = compare.json.loads
    def counted_loads(value, *args, **kwargs):
        nonlocal calls
        calls += 1
        return original(value, *args, **kwargs)
    monkeypatch.setattr(compare.json, "loads", counted_loads)

    rows = list(compare.journal_records(
        journal,
        latest_cutoff=compare.parse_time("2026-08-03T15:00:00Z"),
        required_station_dates={("LIMC", "2026-08-03")},
    ))
    assert len(rows) == 1
    assert calls == 1
