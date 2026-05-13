import json
from pathlib import Path

from scripts.polymeteo_2_0_yes_ladder_candidates import run_yes_ladder_candidates


def write_source(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"rows": rows}, ensure_ascii=False), encoding="utf-8")


def test_yes_ladder_candidates_separates_breakout_from_watch(tmp_path: Path) -> None:
    source = tmp_path / "weatherbot_shadow.json"
    output_json = tmp_path / "yes.json"
    output_md = tmp_path / "yes.md"
    history = tmp_path / "history.jsonl"
    write_source(
        source,
        [
            {
                "v2_action": "YES_next_bucket_breakout",
                "side": "YES",
                "icao": "TEST",
                "city": "Test City",
                "local_date": "2026-05-13",
                "bucket_c": 22,
                "model_probability": 0.58,
                "market_probability": 0.18,
                "edge_pp": 40.0,
                "confidence": "medium",
                "flags": [],
                "truth_finality": "provisional",
                "day_state": "day_growing",
                "source_quality_grade": "B",
            },
            {
                "v2_action": "YES_value_watch",
                "side": "YES",
                "icao": "TEST",
                "city": "Test City",
                "local_date": "2026-05-13",
                "bucket_c": 25,
                "model_probability": 0.20,
                "market_probability": 0.001,
                "edge_pp": 19.9,
                "confidence": "medium",
                "flags": ["far_above_observed_max", "thin_tail_contract"],
                "truth_finality": "provisional",
                "day_state": "PEAK_LOCKED",
                "source_quality_grade": "C",
            },
        ],
    )

    payload = run_yes_ladder_candidates(
        source_json=source,
        output_json=output_json,
        output_md=output_md,
        history_jsonl=history,
        reference_date="2026-05-13",
    )

    assert payload["summary"]["rows"] == 2
    assert payload["summary"]["future_micro_candidates"] == 1
    assert payload["rows"][0]["operator_bucket"] == "YES_BREAKOUT_CLEAN"
    assert payload["rows"][0]["shadow_stake_usd"] == 2.0
    assert payload["rows"][1]["operator_bucket"] == "YES_BLOCKED"
    assert "value_watch_not_breakout" in payload["rows"][1]["blockers"]
    assert output_json.exists()
    assert output_md.exists()
    assert len(history.read_text(encoding="utf-8").splitlines()) == 2


def test_yes_ladder_candidates_blocks_source_conflict(tmp_path: Path) -> None:
    source = tmp_path / "weatherbot_shadow.json"
    output_json = tmp_path / "yes.json"
    output_md = tmp_path / "yes.md"
    history = tmp_path / "history.jsonl"
    write_source(
        source,
        [
            {
                "v2_action": "YES_ladder_hot",
                "side": "YES",
                "icao": "BAD",
                "city": "Conflict City",
                "local_date": "2026-05-13",
                "bucket_c": 18,
                "model_probability": 0.72,
                "market_probability": 0.33,
                "edge_pp": 39.0,
                "flags": ["source_conflict"],
                "truth_finality": "provisional",
                "source_quality_grade": "B",
            }
        ],
    )

    payload = run_yes_ladder_candidates(
        source_json=source,
        output_json=output_json,
        output_md=output_md,
        history_jsonl=history,
        append_to_history=False,
        reference_date="2026-05-13",
    )

    assert payload["summary"]["future_micro_candidates"] == 0
    assert payload["rows"][0]["operator_bucket"] == "YES_BLOCKED"
    assert "major_source_or_bucket_block" in payload["rows"][0]["blockers"]
    assert not history.exists()
