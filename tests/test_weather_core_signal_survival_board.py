from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_core_signal_survival_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_survival_board_promotes_repeated_surviving_watch_shape(tmp_path: Path) -> None:
    watch = tmp_path / "watch.json"
    pre = tmp_path / "pre.json"
    write_json(
        watch,
        {
            "rows": [
                {"icao": "RKSI", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "source_grade": "B", "outcome": "helicopter", "move_from_entry_to_max": 0.7, "entry_price_used": 0.12},
                {"icao": "RKSI", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "source_grade": "B", "outcome": "helicopter", "move_from_entry_to_max": 0.6, "entry_price_used": 0.16},
                {"icao": "RKSI", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "source_grade": "B", "outcome": "died", "move_from_entry_to_max": 0.05, "entry_price_used": 0.14},
            ]
        },
    )
    write_json(pre, {"rows": []})

    payload = build_payload(watch_queue_json=watch, pre_signal_json=pre, generated_at_utc="2026-06-02T00:00:00+00:00")

    assert payload["summary"]["promote_watch_shapes"] == ["RKSI:printed_bucket_market_lag_v2:YES"]
    assert payload["summary"]["promote_watch_shape_icaos"] == ["RKSI"]
    assert payload["rows"][0]["quality_action"] == "promote_watch_shape"
    assert payload["rows"][0]["survival_rate"] == 0.6667


def test_survival_board_tightens_dead_shape(tmp_path: Path) -> None:
    watch = tmp_path / "watch.json"
    pre = tmp_path / "pre.json"
    write_json(
        watch,
        {
            "rows": [
                {"icao": "EPWA", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "source_grade": "B", "outcome": "died"},
                {"icao": "EPWA", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "source_grade": "B", "outcome": "died"},
                {"icao": "EPWA", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "source_grade": "B", "outcome": "died"},
                {"icao": "EPWA", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "source_grade": "B", "outcome": "died"},
                {"icao": "EPWA", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "source_grade": "B", "outcome": "helicopter"},
            ]
        },
    )
    write_json(pre, {"rows": []})

    payload = build_payload(watch_queue_json=watch, pre_signal_json=pre, generated_at_utc="2026-06-02T00:00:00+00:00")

    assert payload["summary"]["tighten_shapes"] == ["EPWA:printed_bucket_market_lag_v2:YES"]
    assert payload["summary"]["tighten_shape_icaos"] == ["EPWA"]
    assert payload["rows"][0]["quality_action"] == "tighten_or_deprioritize_shape"


def test_survival_board_prioritizes_forward_clean_over_watch_stats(tmp_path: Path) -> None:
    watch = tmp_path / "watch.json"
    pre = tmp_path / "pre.json"
    write_json(
        watch,
        {
            "rows": [
                {"icao": "RCSS", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "source_grade": "B", "outcome": "died"},
            ]
        },
    )
    write_json(
        pre,
        {
            "rows": [
                {"icao": "RCSS", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "source_grade": "B", "outcome": "proven_pre_helicopter", "move_from_entry_to_max": 0.8, "entry_price_used": 0.11},
            ]
        },
    )

    payload = build_payload(watch_queue_json=watch, pre_signal_json=pre, generated_at_utc="2026-06-02T00:00:00+00:00")

    assert payload["summary"]["forward_quality_candidates"] == ["RCSS:printed_bucket_market_lag_v2:YES"]
    assert payload["summary"]["forward_quality_candidate_icaos"] == ["RCSS"]
    assert payload["rows"][0]["quality_action"] == "forward_quality_candidate"
    assert payload["rows"][0]["forward_clean"] == 1
