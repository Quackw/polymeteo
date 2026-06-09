import json
from pathlib import Path

from scripts import weather_brain_strategy_alignment_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def brain_row(**overrides: object) -> dict:
    row = {
        "icao": "KMIA",
        "city": "Miami",
        "brain_verdict": "brain_primary_bucket_focus",
        "primary_bucket": 82,
        "runner_up_buckets": [{"bucket": 83}, {"bucket": 81}],
        "confidence": 76,
        "bucket_risk": "focused_bucket_risk",
        "source_trust": "high_weather_trust",
        "city_profile": {
            "head_bias": "be_skeptical_of_upper_bucket_chase_without_clear_dry_breakout",
            "bucket_behavior": "upper_bucket_requires_clear_dry_breakout",
        },
        "city_profile_confidence": 78,
    }
    row.update(overrides)
    return row


def gap_row(**overrides: object) -> dict:
    row = {
        "icao": "KMIA",
        "priority": "P2",
        "brain_gaps": ["pending_truth"],
        "truth_audit_verdict": "pending_truth",
    }
    row.update(overrides)
    return row


def strategy_row(**overrides: object) -> dict:
    row = {
        "icao": "KMIA",
        "city": "Miami",
        "strategy": "printed_bucket_market_lag_v2",
        "side": "YES",
        "bucket": 82,
        "decision": "watch_only",
        "decision_score": 50,
    }
    row.update(overrides)
    return row


def build(tmp_path: Path, *, brain=None, gap=None, monitor=None, strategy=None, shortlist=None, generator=None) -> dict:
    brain_p = tmp_path / "brain.json"
    gap_p = tmp_path / "gap.json"
    monitor_p = tmp_path / "monitor.json"
    strategy_p = tmp_path / "strategy.json"
    focus_p = tmp_path / "focus.json"
    shortlist_p = tmp_path / "shortlist.json"
    pre_p = tmp_path / "pre.json"
    edge_p = tmp_path / "edge.json"
    generator_p = tmp_path / "generator.json"
    write_json(brain_p, {"rows": brain if brain is not None else [brain_row()]})
    write_json(gap_p, {"rows": gap if gap is not None else [gap_row()]})
    write_json(monitor_p, {"rows": monitor if monitor is not None else []})
    write_json(strategy_p, {"rows": strategy if strategy is not None else [strategy_row()]})
    write_json(focus_p, {"rows": []})
    write_json(shortlist_p, {"rows": shortlist if shortlist is not None else []})
    write_json(pre_p, {"rows": []})
    write_json(edge_p, {"rows": []})
    write_json(generator_p, {"rows": generator if generator is not None else []})
    return board.build_payload(
        brain_json=brain_p,
        gap_json=gap_p,
        monitor_json=monitor_p,
        strategy_decision_json=strategy_p,
        strategy_focus_json=focus_p,
        daily_shortlist_json=shortlist_p,
        pre_helicopter_json=pre_p,
        edge_radar_json=edge_p,
        thermal_core_generator_json=generator_p,
        generated_at_utc="2026-06-04T12:00:00+00:00",
    )


def test_strategy_bucket_aligns_with_weather_brain_primary(tmp_path: Path) -> None:
    payload = build(tmp_path)

    row = payload["rows"][0]
    assert row["weather_brain_gate"] == "weather_brain_primary_aligned"
    assert row["strategy_bucket_weather_supported"] is True
    assert payload["summary"]["supported_rows"] == 1


def test_alignment_infers_missing_local_date_from_weather_brain(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row(local_date="2026-06-08")],
        strategy=[strategy_row(local_date=None)],
    )

    row = payload["rows"][0]
    assert row["local_date"] == "2026-06-08"
    assert row["local_date_inferred_from"] == "weather_brain_decision_board"


def test_strategy_bucket_aligns_with_bucket_hold_primary(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[
            brain_row(
                brain_verdict="brain_bucket_hold_market_catchup",
                primary_bucket=82,
                source_trust="bucket_hold_watch",
                confidence=58,
            )
        ],
    )

    row = payload["rows"][0]
    assert row["weather_brain_gate"] == "weather_brain_bucket_hold_supported"
    assert row["strategy_bucket_weather_supported"] is True
    assert row["required_strategy_fix"] == ["strategy_can_read_bucket_hold_market_catchup"]


def test_runner_bucket_requires_neighbor_watch(tmp_path: Path) -> None:
    payload = build(tmp_path, strategy=[strategy_row(bucket=83)])

    row = payload["rows"][0]
    assert row["weather_brain_gate"] == "weather_brain_runner_supported"
    assert row["required_strategy_fix"] == ["strategy_must_keep_neighbor_watch"]


def test_runner_bucket_does_not_promote_when_brain_is_uncertain(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row(brain_verdict="brain_uncertain")],
        strategy=[strategy_row(bucket=83)],
    )

    row = payload["rows"][0]
    assert row["weather_brain_gate"] == "runner_visible_but_brain_uncertain"
    assert row["strategy_bucket_weather_supported"] is False


def test_upper_yes_chase_blocks_on_humid_city_profile(tmp_path: Path) -> None:
    payload = build(tmp_path, strategy=[strategy_row(bucket=84)])

    row = payload["rows"][0]
    assert row["weather_brain_gate"] == "blocked_by_city_profile_upper_chase_caution"
    assert row["strategy_bucket_weather_supported"] is False


def test_active_weather_brain_repair_blocks_strategy_bucket(tmp_path: Path) -> None:
    payload = build(tmp_path, gap=[gap_row(priority="P1", brain_gaps=["truth_miss:neighbor_miss"])])

    row = payload["rows"][0]
    assert row["weather_brain_gate"] == "blocked_by_weather_brain_repair"
    assert row["alignment_score"] == 5


def test_no_bucket_strategy_row_stays_context_only(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        strategy=[],
        shortlist=[
            {
                "icao": "KMIA",
                "city": "Miami",
                "side": "WAIT",
                "bucket_c": None,
                "city_status": "wait",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["weather_brain_gate"] == "strategy_without_bucket"
    assert row["required_strategy_fix"] == ["require_strategy_bucket_before_bucket_decision"]


def test_paris_lfpg_strategy_uses_lfpb_weather_brain_alias(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row(icao="LFPB", city="Paris", primary_bucket=22)],
        gap=[gap_row(icao="LFPB")],
        strategy=[],
        shortlist=[
            {
                "icao": "LFPG",
                "city": "Paris",
                "side": "WAIT",
                "bucket_c": None,
                "city_status": "wait",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["icao"] == "LFPG"
    assert row["weather_brain_icao"] == "LFPB"
    assert row["weather_brain_icao_alias_used"] is True
    assert row["weather_brain_gate"] == "strategy_without_bucket"
    assert row["brain_primary_bucket"] == 22


def test_thermal_core_generator_uses_real_strategy_label(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        strategy=[],
        generator=[
            {
                "icao": "KMIA",
                "city": "Miami",
                "strategy": "thermal_core_candidate_generator",
                "thermal_core_label": "pre_peak_stall_upper_NO",
                "side": "NO",
                "bucket_c": 83,
                "price": 0.36,
            }
        ],
    )

    row = payload["rows"][0]
    assert row["source_board"] == "thermal_core_candidate_generator"
    assert row["strategy"] == "pre_peak_stall_upper_NO"
    assert row["strategy_bucket"] == 83
    assert row["weather_brain_gate"] == "weather_brain_runner_supported"


def test_alignment_inferrs_pre_peak_upper_no_bucket_from_next_threshold_runner(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        brain=[brain_row(icao="SBGR", city="Sao Paulo", primary_bucket=24, runner_up_buckets=[{"bucket": 23}, {"bucket": 25, "roles": ["next_threshold"], "support": ["heating_path_threshold"]}])],
        gap=[gap_row(icao="SBGR")],
        strategy=[
            {
                "icao": "SBGR",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "decision": "watch_only",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["strategy_bucket"] == 25
    assert row["bucket_inferred_from"] == "weather_brain_next_threshold_runner"
    assert row["weather_brain_gate"] == "weather_brain_runner_supported"
