import json
from pathlib import Path

from scripts import weather_brain_model_statistics_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(tmp_path: Path, *, generated_at: str = "2026-06-04T12:00:00+00:00") -> dict:
    brain = tmp_path / "brain.json"
    profile = tmp_path / "profile.json"
    gap = tmp_path / "gap.json"
    truth = tmp_path / "truth.json"
    monitor = tmp_path / "monitor.json"
    strategy = tmp_path / "strategy.json"
    replay = tmp_path / "replay.json"
    stats = tmp_path / "stats.jsonl"
    write_json(
        brain,
        {
            "generated_at_utc": "2026-06-04T12:00:01+00:00",
            "summary": {
                "rows": 2,
                "by_brain_verdict": {"brain_uncertain": 1, "brain_primary_bucket_focus": 1},
                "by_bucket_risk": {"broad_bucket_risk": 1, "focused_bucket_risk": 1},
                "primary_focus": [{"icao": "KMIA"}],
            },
        },
    )
    write_json(
        profile,
        {
            "generated_at_utc": "2026-06-04T12:00:02+00:00",
            "summary": {
                "rows": 2,
                "by_moisture_profile": {"humid": 1, "dry": 1},
                "by_water_proximity": {"coastal_or_marine": 1, "inland": 1},
                "by_head_bias": {"be_skeptical_of_upper_bucket_chase_without_clear_dry_breakout": 1},
            },
        },
    )
    write_json(
        gap,
        {
            "generated_at_utc": "2026-06-04T12:00:03+00:00",
            "summary": {"by_priority": {"P2": 2}, "p0_icaos": [], "p1_icaos": []},
        },
    )
    write_json(
        truth,
        {
            "generated_at_utc": "2026-06-04T12:00:04+00:00",
            "summary": {
                "scored_snapshots": 10,
                "claimed_scored_snapshots": 4,
                "usable_hit_rate": 0.75,
                "quality": "brain_truth_good",
                "by_audit_verdict": {"exact_hit": 3, "runner_up_hit": 1},
            },
        },
    )
    write_json(
        monitor,
        {
            "generated_at_utc": "2026-06-04T12:00:05+00:00",
            "summary": {
                "automation_verdict": "observe_until_truth",
                "newly_settled_icaos": [],
                "active_p0_icaos": [],
                "active_p1_icaos": [],
            },
        },
    )
    write_json(
        strategy,
        {
            "generated_at_utc": "2026-06-04T12:00:06+00:00",
            "summary": {
                "rows": 5,
                "supported_rows": 2,
                "by_weather_brain_gate": {"weather_brain_primary_aligned": 1, "strategy_without_bucket": 3},
            },
        },
    )
    write_json(
        replay,
        {
            "generated_at_utc": "2026-06-04T12:00:07+00:00",
            "summary": {
                "series": 5,
                "active_p1": 2,
                "by_replay_status": {"saw_focus_before_settle": 0, "after_fact_learning": 1, "missing_primary_trace": 1},
                "by_head_visibility_answer": {"saw_focus_before_settle": 2, "explained_after_move": 1, "never_saw_primary": 1, "saw_bucket_without_focus": 1},
                "saw_focus_early_icaos": ["KMIA", "KORD"],
                "explained_after_move_icaos": ["WMKK"],
            },
        },
    )
    return board.build_payload(
        stats_jsonl=stats,
        brain_json=brain,
        profile_json=profile,
        gap_json=gap,
        truth_json=truth,
        monitor_json=monitor,
        strategy_alignment_json=strategy,
        intraday_replay_json=replay,
        generated_at_utc=generated_at,
    )


def test_statistics_board_appends_and_aggregates_snapshot(tmp_path: Path) -> None:
    payload = build(tmp_path)

    summary = payload["summary"]
    assert summary["new_snapshots_appended"] == 1
    assert summary["snapshots"] == 1
    assert summary["latest_gap_p0_count"] == 0
    assert summary["latest_gap_p1_count"] == 0
    assert summary["latest_truth_usable_hit_rate"] == 0.75
    assert summary["latest_strategy_supported_rows"] == 2
    assert summary["latest_replay_rows"] == 5
    assert summary["latest_replay_active_p1_count"] == 2
    assert summary["latest_replay_saw_focus_early_count"] == 2
    assert summary["latest_replay_explained_after_move_count"] == 1
    assert summary["by_brain_verdict_total"]["brain_primary_bucket_focus"] == 1
    assert summary["by_strategy_gate_total"]["strategy_without_bucket"] == 3
    assert summary["by_replay_head_visibility_total"]["explained_after_move"] == 1


def test_statistics_board_dedupes_same_model_snapshot(tmp_path: Path) -> None:
    first = build(tmp_path)
    second = build(tmp_path, generated_at="2026-06-04T12:05:00+00:00")

    assert first["summary"]["new_snapshots_appended"] == 1
    assert second["summary"]["new_snapshots_appended"] == 0
    assert second["summary"]["snapshots"] == 1


def test_statistics_board_aggregates_unique_source_snapshots(tmp_path: Path) -> None:
    payload = build(tmp_path)
    stats_path = Path(payload["source_paths"]["stats_jsonl"])
    first_line = stats_path.read_text(encoding="utf-8").strip()
    duplicate = json.loads(first_line)
    duplicate["generated_at_utc"] = "2026-06-04T12:09:00+00:00"
    stats_path.write_text(first_line + "\n" + json.dumps(duplicate) + "\n", encoding="utf-8")

    rebuilt = board.build_payload(stats_jsonl=stats_path, append_current=False)

    assert rebuilt["summary"]["snapshots"] == 1
    assert rebuilt["summary"]["by_strategy_gate_total"]["strategy_without_bucket"] == 3
    assert rebuilt["summary"]["by_replay_head_visibility_total"]["saw_focus_before_settle"] == 2
