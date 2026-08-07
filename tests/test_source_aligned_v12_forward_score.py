import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "work/score_source_aligned_v12_forward.py"
SPEC = importlib.util.spec_from_file_location("v12_forward_score", SCRIPT)
assert SPEC and SPEC.loader
score = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(score)


def config():
    return {
        "epoch_id": "epoch-1",
        "frozen_at_utc": "2026-08-06T12:00:00Z",
        "selection_formula": "normalized_source_weather_then_executable_economics",
        "atomic_probability_formula_version": "market_interval_normal_calibrated_v1",
        "required_official_closures": 2,
        "required_independent_local_dates": 2,
    }


def record(station, market_date, generated, *, label="31", side="YES"):
    role = "current_yes"
    return {
        "board_generated_at_utc": generated,
        "capture_generation_id": f"gen-{station}-{market_date}",
        "atomic_probability_formula_version": "market_interval_normal_calibrated_v1",
        "selection_events": [{
            "icao": station,
            "local_date": market_date,
            "event_slug": f"event-{station}-{market_date}",
            "single_monetary_shadow_selection": {
                "role": role,
                "bucket_label": label,
                "side": side,
                "selection_formula": "normalized_source_weather_then_executable_economics",
            },
            "alternatives": {
                role: {
                    "quote": {"bucket_interval_c": {"low": 30.5, "high": 31.5}},
                    "execution": {
                        "entry_execution_status": "executable",
                        "shares": 2.0,
                        "stake_usd": 1.0,
                        "entry_fee_usd": 0.02,
                    },
                }
            },
        }],
    }


def closeouts(*keys):
    return {
        "passports": {
            key: {
                "status": "PROVEN",
                "official_daily_max_c": 31.0,
                "bucket_rule": "nearest_integer",
                "market_temperature_unit": "C",
            }
            for key in keys
        }
    }


def write_journal(path: Path, *rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def test_pre_freeze_key_never_migrates_into_forward_cohort(tmp_path: Path):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    write_journal(
        journal,
        record("CYYZ", "2026-08-06", "2026-08-06T11:00:00Z"),
        record("CYYZ", "2026-08-06", "2026-08-06T13:00:00Z"),
        record("LIMC", "2026-08-06", "2026-08-06T13:01:00Z"),
    )
    state = score.initial_state(config())
    assert score.ingest(journal.parent, state) == []
    report = score.build(config(), state, closeouts("CYYZ|2026-08-06", "LIMC|2026-08-06"))
    assert report["backfill_diagnostic"]["summary"]["first_selection_cases"] == 1
    assert report["forward"]["summary"]["first_selection_cases"] == 1
    assert report["forward"]["cases"][0]["station"] == "LIMC"


def test_forward_score_requires_closed_cases_and_independent_dates(tmp_path: Path):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    write_journal(
        journal,
        record("LIMC", "2026-08-06", "2026-08-06T13:01:00Z"),
        record("EDDM", "2026-08-07", "2026-08-06T13:02:00Z"),
    )
    state = score.initial_state(config())
    score.ingest(journal.parent, state)
    report = score.build(config(), state, closeouts("LIMC|2026-08-06", "EDDM|2026-08-07"))
    summary = report["forward"]["summary"]
    assert summary["officially_scored"] == 2
    assert summary["independent_local_dates"] == 2
    assert summary["wins"] == 2
    assert summary["hold_pnl_after_entry_costs_usd"] == 1.96
    assert summary["sample_complete"] is True
    assert summary["profit_proven"] is True
    assert report["promotion_status"] == "PROVEN"


def test_missing_official_closeout_is_retained_as_no_evidence(tmp_path: Path):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    write_journal(journal, record("LIMC", "2026-08-06", "2026-08-06T13:01:00Z"))
    state = score.initial_state(config())
    score.ingest(journal.parent, state)
    report = score.build(config(), state, {"passports": {}})
    assert report["forward"]["summary"]["officially_scored"] == 0
    assert report["forward"]["summary"]["pending_or_no_evidence"] == 1
    assert report["forward"]["cases"][0]["score"]["status"] == "NO_EVIDENCE"
    assert report["negative_set_preserved"] is True
    assert report["winner_only_selection"] is False


def test_incremental_offsets_do_not_duplicate_first_selection(tmp_path: Path):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    write_journal(journal, record("LIMC", "2026-08-06", "2026-08-06T13:01:00Z"))
    state = score.initial_state(config())
    score.ingest(journal.parent, state)
    first_offset = state["file_offsets"][journal.name]
    with journal.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record("LIMC", "2026-08-06", "2026-08-06T13:02:00Z")) + "\n")
    score.ingest(journal.parent, state)
    assert state["file_offsets"][journal.name] > first_offset
    assert len(state["first_selections"]) == 1
    assert state["first_selections"]["LIMC|2026-08-06"]["selected_at_utc"] == "2026-08-06T13:01:00Z"


def test_forward_formula_mismatch_is_broken(tmp_path: Path):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    row = record("LIMC", "2026-08-06", "2026-08-06T13:01:00Z")
    row["selection_events"][0]["single_monetary_shadow_selection"]["selection_formula"] = "changed"
    write_journal(journal, row)
    state = score.initial_state(config())
    score.ingest(journal.parent, state)
    report = score.build(config(), state, closeouts("LIMC|2026-08-06"))
    assert report["status"] == "BROKEN"
    assert report["promotion_status"] == "BROKEN"


def test_invalid_journal_line_remains_broken_after_offset_advances(tmp_path: Path):
    journal = tmp_path / "journal/decisions_2026-08-06.jsonl"
    journal.parent.mkdir(parents=True)
    journal.write_text("{invalid}\n", encoding="utf-8")
    state = score.initial_state(config())
    first_errors = score.ingest(journal.parent, state)
    second_errors = score.ingest(journal.parent, state)
    assert first_errors
    assert second_errors == first_errors
    report = score.build(config(), state, {}, errors=second_errors)
    assert report["status"] == "BROKEN"


def test_systemd_unit_is_shadow_only_and_resource_bounded():
    service = (ROOT / "deploy/systemd/weather-source-aligned-v12-forward-score.service").read_text()
    timer = (ROOT / "deploy/systemd/weather-source-aligned-v12-forward-score.timer").read_text()
    assert "PrivateNetwork=true" in service
    assert "MemoryMax=192M" in service
    assert "CPUQuota=10%" in service
    assert "source_aligned_v12_forward_epoch.json" in service
    assert "observe_v12_replacement_economics.py" in service
    assert "v12_replacement_economics_observer_epoch.json" in service
    assert service.count("ExecStart=") == 2
    assert "orders" not in service.lower()
    assert "telegram" not in service.lower()
    assert "OnCalendar=" in timer
