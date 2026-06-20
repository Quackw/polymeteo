from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_core_quality_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def truth_row(**overrides: object) -> dict:
    row = {
        "snapshot_key": "2026-06-18T07:00:00+00:00|KSFO|2026-06-18|70",
        "detected_at_utc": "2026-06-18T07:00:00+00:00",
        "snapshot_hour_utc": "2026-06-18T07:00:00+00:00",
        "icao": "KSFO",
        "city": "San Francisco",
        "local_date": "2026-06-18",
        "brain_verdict": "brain_uncertain",
        "heating_path": "preheat",
        "source_trust": "medium_weather_trust",
        "primary_bucket": 70,
        "truth_bucket": 72,
        "bucket_error": -2,
        "abs_bucket_error": 2,
        "audit_verdict": "wrong_bucket",
        "why_this_bucket": (
            "primary=70; prob=35.6%; surface=surface_neighbor_blur; path=preheat; "
            "weather=weather_warns_against_bucket_chase; core=core_confidence_low; "
            "role=forecast_target; support=model_tmax; city_bucket=neighbor_blur_needs_weather_separator; "
            "risk=surface_neighbor_blur,runner_gap:0.040"
        ),
    }
    row.update(overrides)
    return row


def build(tmp_path: Path, truth_rows: list[dict]) -> dict:
    truth = tmp_path / "weather_brain_truth_audit.json"
    write_json(truth, {"rows": truth_rows})
    return board.build_payload(
        truth_audit_json=truth,
        generated_at_utc="2026-06-19T08:00:00+00:00",
    )


def test_core_quality_uses_latest_city_date_row(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            truth_row(detected_at_utc="2026-06-18T06:00:00+00:00", primary_bucket=69, truth_bucket=72, bucket_error=-3),
            truth_row(detected_at_utc="2026-06-18T07:00:00+00:00", primary_bucket=72, truth_bucket=72, bucket_error=0, audit_verdict="exact_hit"),
            truth_row(
                icao="KSEA",
                snapshot_key="2026-06-18T07:00:00+00:00|KSEA|2026-06-18|82",
                primary_bucket=82,
                truth_bucket=82,
                bucket_error=0,
                audit_verdict="exact_hit",
            ),
            truth_row(
                icao="KLAX",
                snapshot_key="2026-06-19T07:00:00+00:00|KLAX|2026-06-19|75",
                local_date="2026-06-19",
                primary_bucket=75,
                truth_bucket=None,
                bucket_error=None,
                abs_bucket_error=None,
                audit_verdict="pending_truth",
            ),
        ],
    )

    summary = payload["summary"]
    assert summary["latest_city_date_rows"] == 3
    assert summary["resolved_latest_city_date_rows"] == 2
    assert summary["pending_latest_city_date_rows"] == 1
    assert summary["overall"]["exact_rate"] == 1.0
    assert summary["overall_quality"] == "small_sample_watch"


def test_core_quality_flags_uncertain_regime_repair_review(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            truth_row(icao="KBKF", local_date="2026-06-14", primary_bucket=59, truth_bucket=70, bucket_error=-11),
            truth_row(icao="KHOU", local_date="2026-06-14", primary_bucket=81, truth_bucket=90, bucket_error=-9),
            truth_row(icao="KMIA", local_date="2026-06-14", primary_bucket=84, truth_bucket=93, bucket_error=-9),
            truth_row(icao="KSFO", local_date="2026-06-16", primary_bucket=63, truth_bucket=72, bucket_error=-9),
            truth_row(
                icao="NZWN",
                local_date="2026-06-18",
                brain_verdict="brain_bucket_hold_market_catchup",
                primary_bucket=14,
                truth_bucket=14,
                bucket_error=0,
                audit_verdict="exact_hit",
            ),
        ],
    )

    repair = payload["summary"]["top_repair_segments"]
    assert any(row["segment"] == "brain_verdict" and row["brain_verdict"] == "brain_uncertain" for row in repair)
    uncertain = next(row for row in payload["rows"] if row["segment"] == "brain_verdict" and row["brain_verdict"] == "brain_uncertain")
    assert uncertain["quality"] == "core_repair_review"
    assert uncertain["max_abs_error"] == 11
    assert payload["summary"]["worst_rows"][0]["icao"] == "KBKF"


def test_core_quality_drills_into_uncertain_repair_reasons(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            truth_row(icao="KHOU", local_date="2026-06-14", primary_bucket=81, truth_bucket=90, bucket_error=-9),
            truth_row(icao="KHOU", local_date="2026-06-15", primary_bucket=88, truth_bucket=90, bucket_error=-2),
            truth_row(icao="KHOU", local_date="2026-06-16", primary_bucket=89, truth_bucket=90, bucket_error=-1),
            truth_row(
                icao="KMIA",
                local_date="2026-06-14",
                primary_bucket=93,
                truth_bucket=93,
                bucket_error=0,
                audit_verdict="exact_hit",
                why_this_bucket="primary=93; weather=weather_context_watch; core=core_confidence_medium",
            ),
        ],
    )

    profiles = payload["summary"]["uncertain_repair_profiles"]
    khou = next(row for row in profiles if row["icao"] == "KHOU")
    assert khou["quality"] == "core_repair_review"
    assert khou["underforecast_rows"] == 3
    assert khou["top_reasons"]["weather"]["weather_warns_against_bucket_chase"] == 3
    assert khou["top_reasons"]["surface"]["surface_neighbor_blur"] == 3
    assert khou["next_action"] == "keep_uncertain_blocked_until_weather_separator"
    assert khou["trading_logic_changed"] is False
    frontier = payload["summary"]["uncertain_separator_frontier"]
    weather_separator = next(
        row for row in frontier if row["next_action"] == "keep_uncertain_blocked_until_weather_separator"
    )
    assert weather_separator["city_count"] == 1
    assert weather_separator["rows"] == 3
    assert weather_separator["max_abs_error"] == 9
    assert weather_separator["cities"][0]["icao"] == "KHOU"
    assert weather_separator["top_reasons"]["surface"]["surface_neighbor_blur"] == 3
    assert weather_separator["top_reasons"]["risk"]["runner_gap:0.040"] == 3
    assert weather_separator["worst_rows"][0]["icao"] == "KHOU"
    assert weather_separator["worst_rows"][0]["bucket_error"] == -9
    assert weather_separator["trading_logic_changed"] is False


def test_core_quality_board_is_read_only_and_trade_safe(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            truth_row(primary_bucket=70, truth_bucket=70, bucket_error=0, audit_verdict="exact_hit"),
            truth_row(icao="KSEA", primary_bucket=82, truth_bucket=82, bucket_error=0, audit_verdict="exact_hit"),
            truth_row(icao="KLAX", primary_bucket=75, truth_bucket=75, bucket_error=0, audit_verdict="exact_hit"),
        ],
    )

    assert payload["read_only"] is True
    assert payload["market_inputs_used"] is False
    assert payload["strategy_inputs_used"] is False
    assert payload["core_forecast_logic_changed"] is False
    assert payload["trading_logic_changed"] is False
    assert payload["telegram_sent"] == 0
    assert payload["orders_sent"] == 0
    assert payload["live_flags_changed"] is False
    assert payload["risk_limits_changed"] is False
