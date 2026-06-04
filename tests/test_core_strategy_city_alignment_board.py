from __future__ import annotations

import json
from pathlib import Path

from scripts import core_strategy_city_alignment_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    core_rows: list[dict] | None = None,
    decision_rows: list[dict] | None = None,
    pre_rows: list[dict] | None = None,
    forward_rows: list[dict] | None = None,
) -> dict:
    core = tmp_path / "core.json"
    decisions = tmp_path / "decisions.json"
    focus = tmp_path / "focus.json"
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    write_json(core, {"rows": core_rows or []})
    write_json(decisions, {"rows": decision_rows or []})
    write_json(focus, {"summary": {"lane_status": {}}})
    write_json(pre, {"rows": pre_rows or []})
    write_json(forward, {"rows": forward_rows or []})
    return board.build_payload(
        core_vs_market_json=core,
        strategy_decision_json=decisions,
        strategy_focus_json=focus,
        pre_helicopter_json=pre,
        forward_monitor_json=forward,
        generated_at_utc="2026-06-02T00:00:00+00:00",
    )


def test_printed_yes_aligns_when_core_has_bucket_edge(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        core_rows=[
            {
                "icao": "RCSS",
                "bucket": 31,
                "core_probability": 0.56,
                "market_verdict": "core_market_edge_watch",
                "core_confidence": "core_confidence_high",
            }
        ],
        decision_rows=[
            {
                "icao": "RCSS",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 31,
                "decision": "paper_rehearsal",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["alignment"] == "core_strategy_aligned"
    assert row["core_probability"] == 0.56


def test_pre_peak_no_aligns_when_upper_yes_is_rich_or_low_probability(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        core_rows=[
            {
                "icao": "NZWN",
                "bucket": 19,
                "core_probability": 0.18,
                "market_verdict": "market_richer_than_core",
                "heating_path": "stalling",
            }
        ],
        decision_rows=[
            {
                "icao": "NZWN",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "bucket": 19,
                "decision": "paper_rehearsal",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["alignment"] == "core_strategy_aligned"
    assert "upper NO" in row["alignment_reason"]


def test_alignment_marks_strategy_without_core_context(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        decision_rows=[
            {
                "icao": "KMIA",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 34,
                "decision": "watch_only",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["alignment"] == "strategy_without_core"
    assert payload["summary"]["strategy_without_core"] == 1


def test_alignment_does_not_join_bucketless_strategy_to_city_core(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        core_rows=[
            {
                "icao": "KLAX",
                "bucket": 68,
                "core_probability": 0.2,
                "market_verdict": "market_richer_than_core",
            }
        ],
        decision_rows=[
            {
                "icao": "KLAX",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "decision": "paper_rehearsal",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["alignment"] == "strategy_without_bucket_core_link"
    assert row["core_bucket"] is None


def test_alignment_infers_bucketless_strategy_from_current_pre_signal(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        core_rows=[
            {
                "icao": "WSSS",
                "bucket": 33,
                "core_probability": 0.44,
                "market_verdict": "core_market_edge_watch",
            }
        ],
        decision_rows=[
            {
                "icao": "WSSS",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "decision": "lesson_only",
            }
        ],
        pre_rows=[
            {
                "icao": "WSSS",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 33,
                "score": 90,
                "current_price": 0.22,
                "source_report": "weather_core_pre_helicopter_detector",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["bucket"] == 33
    assert row["bucket_inferred_from"] == "weather_core_pre_helicopter_detector"
    assert row["alignment"] == "core_strategy_aligned"


def test_alignment_keeps_money_closed(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        core_rows=[{"icao": "RCSS", "bucket": 31, "market_verdict": "core_market_edge_strong_watch"}],
        decision_rows=[
            {
                "icao": "RCSS",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 31,
                "decision": "manual_micro_candidate",
            }
        ],
    )

    assert payload["money_allowed_by_this_report"] is False
    assert payload["rows"][0]["real_orders_sent"] == 0
