from __future__ import annotations

import json
from pathlib import Path

from scripts import tempxline_protective_overlay_board as overlay
from scripts import weather_brain_parallel_hardening_board as hardening


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_expensive_yes_is_veto_only_and_never_permission(tmp_path: Path) -> None:
    strict = tmp_path / "strict.json"
    write_json(
        strict,
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "city": "Los Angeles / LAX",
                    "local_date": "2026-06-18",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "strategy_bucket": 70,
                    "entry_price_effective": 0.91,
                    "city_timing_status": "entry_window",
                    "strict_paper_signal_candidate": True,
                }
            ]
        },
    )

    payload = overlay.build_payload(strict_signal_json=strict, generated_at_utc="2026-06-18T10:00:00+00:00")

    row = payload["rows"][0]
    assert row["decision"] == "veto_bad_yes"
    assert "expensive_yes_price" in row["protective_reasons"]
    assert row["telegram_allowed_by_this_report"] is False
    assert row["money_allowed_by_this_report"] is False
    assert row["real_orders_sent"] == 0
    assert payload["summary"]["veto_rows"] == 1


def test_market_lag_city_becomes_watch_context_not_trade_permission(tmp_path: Path) -> None:
    strict = tmp_path / "strict.json"
    write_json(
        strict,
        {
            "rows": [
                {
                    "icao": "RPLL",
                    "city": "Manila",
                    "local_date": "2026-06-18",
                    "strategy": "pre_peak_stall_upper_NO",
                    "side": "NO",
                    "strategy_bucket": 37,
                    "entry_price_effective": 0.08,
                    "city_timing_status": "entry_window",
                }
            ]
        },
    )

    payload = overlay.build_payload(strict_signal_json=strict, generated_at_utc="2026-06-18T10:00:00+00:00")

    row = payload["rows"][0]
    assert row["decision"] == "priority_watch_only"
    assert row["market_lag_watch_class"] == "market_often_lags"
    assert "market_lag_watch:market_often_lags" in row["protective_reasons"]
    assert row["money_allowed_by_this_report"] is False
    assert payload["summary"]["market_lag_watch_icaos"] == ["RPLL"]


def test_parallel_hardening_includes_overlay_without_loosening_gates(tmp_path: Path) -> None:
    strict = tmp_path / "strict.json"
    write_json(
        strict,
        {
            "summary": {"strict_flow_repair_worklist": []},
            "rows": [
                {
                    "icao": "CYYZ",
                    "city": "Toronto",
                    "local_date": "2026-06-18",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "strategy_bucket": 20,
                    "entry_price_effective": 0.6,
                    "city_timing_status": "preheat_wait",
                }
            ],
        },
    )
    freshness = tmp_path / "freshness.json"
    write_json(freshness, {"summary": {"status": "fresh", "severity": "OK", "queue_age_sec": 1}, "rows": []})
    empty = tmp_path / "empty.json"
    write_json(empty, {"summary": {}, "rows": []})
    money = tmp_path / "money.json"
    write_json(money, {"summary": {"money_candidate_strategies": []}, "rows": []})

    payload = hardening.build_payload(
        closeout_diagnostic_json=empty,
        paper_json=empty,
        p2_json=empty,
        tg_blocker_json=empty,
        strict_signal_json=strict,
        freshness_json=freshness,
        soft_control_json=empty,
        money_lane_json=money,
        quality_json=empty,
        source_quality_execution_json=empty,
        historical_prior_json=empty,
        historical_coverage_json=empty,
        generated_at_utc="2026-06-18T10:00:00+00:00",
    )

    assert payload["money_allowed_by_this_report"] is False
    assert payload["orders_sent"] == 0
    assert payload["live_flags_changed"] is False
    assert payload["risk_limits_changed"] is False
    assert payload["summary"]["tempxline_protective_flagged_rows"] == 1
    assert payload["summary"]["tempxline_protective_by_decision"] == {"observe_bad_yes": 1}
    assert any(
        row.get("workstream") == "tempxline_protective_overlay"
        and row.get("decision") == "observe_bad_yes"
        for row in payload["rows"]
    )
