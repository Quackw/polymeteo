from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_runner_gap_threshold_audit as audit


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def truth_row(**overrides: object) -> dict:
    row = {
        "detected_at_utc": "2026-06-20T10:00:00+00:00",
        "snapshot_hour_utc": "2026-06-20T10:00:00+00:00",
        "icao": "KBKF",
        "city": "Denver",
        "local_date": "2026-06-20",
        "brain_verdict": "brain_uncertain",
        "bucket_risk": "broad_bucket_risk",
        "primary_bucket": 63,
        "truth_bucket": 91,
        "bucket_error": -28,
        "abs_bucket_error": 28,
        "audit_verdict": "wrong_bucket",
        "runner_up_buckets": [{"bucket": 64, "probability": 0.217}],
        "why_this_bucket": "primary=63; prob=25.3%; surface=surface_neighbor_blur; risk=surface_neighbor_blur,runner_gap:0.036",
    }
    row.update(overrides)
    return row


def build(tmp_path: Path, rows: list[dict]) -> dict:
    truth = tmp_path / "truth.json"
    write_json(truth, {"rows": rows})
    return audit.build_payload(truth_audit_json=truth, generated_at_utc="2026-06-20T16:00:00+00:00")


def test_runner_gap_threshold_audit_uses_probability_percent_scale(tmp_path: Path) -> None:
    low_gap_hits = [
        truth_row(
            icao=f"KLG{index}",
            city=f"Low Gap {index}",
            primary_bucket=70 + index,
            truth_bucket=70 + index,
            bucket_error=0,
            abs_bucket_error=0,
            audit_verdict="exact_hit",
            runner_up_buckets=[{"bucket": 71 + index, "probability": 0.20}],
            why_this_bucket="primary=70; prob=25.0%; surface=surface_neighbor_blur; risk=surface_neighbor_blur",
        )
        for index in range(6)
    ]
    payload = build(
        tmp_path,
        [
            truth_row(),
            truth_row(
                icao="KMIA",
                primary_bucket=90,
                truth_bucket=90,
                bucket_error=0,
                abs_bucket_error=0,
                audit_verdict="exact_hit",
                runner_up_buckets=[{"bucket": 91, "probability": 0.27}],
                why_this_bucket="primary=90; prob=38.1%; surface=surface_watchable",
            ),
            truth_row(
                icao="KHOU",
                primary_bucket=88,
                truth_bucket=90,
                bucket_error=-2,
                abs_bucket_error=2,
                audit_verdict="runner_up_hit",
                runner_up_buckets=[{"bucket": 90, "probability": 0.226}],
                why_this_bucket="primary=88; prob=22.6%; surface=surface_neighbor_blur; risk=surface_neighbor_blur",
            ),
            *low_gap_hits,
        ],
    )

    summary = payload["summary"]
    assert summary["claimed_latest_city_date_rows"] == 9
    assert summary["runner_gap_available_rows"] == 9
    under_008 = next(row for row in summary["threshold_rows"] if row["scope"] == "all" and row["threshold"] == 0.08)
    assert under_008["rows_below_threshold"] == 8
    assert under_008["miss_rows"] == 1
    assert under_008["hit_rows"] == 7
    assert summary["worst_low_gap_rows"][0]["icao"] == "KBKF"
    assert summary["worst_low_gap_rows"][0]["runner_gap"] == 0.036
    risk_slice = next(row for row in summary["low_gap_feature_slices"] if row["feature"] == "risk:surface_neighbor_blur")
    assert risk_slice["rows"] == 8
    assert risk_slice["miss_rows"] == 1
    assert risk_slice["hit_rows"] == 7


def test_runner_gap_threshold_audit_scores_low_gap_policy_experiment(tmp_path: Path) -> None:
    rows = [
        truth_row(
            icao="KERR",
            audit_verdict="wrong_bucket",
            runner_up_buckets=[{"bucket": 64, "probability": 0.21}],
            why_this_bucket=(
                "primary=63; prob=25.0%; role=neighbor_noise; support=surface_shape; "
                "weather=weather_context_watch; core=core_confidence_low"
            ),
        ),
        truth_row(
            icao="KHIT",
            primary_bucket=70,
            truth_bucket=70,
            bucket_error=0,
            abs_bucket_error=0,
            audit_verdict="exact_hit",
            runner_up_buckets=[{"bucket": 71, "probability": 0.20}],
            why_this_bucket="primary=70; prob=25.0%; role=neighbor_noise; support=surface_shape",
        ),
        truth_row(
            icao="KWEA",
            primary_bucket=72,
            truth_bucket=72,
            bucket_error=0,
            abs_bucket_error=0,
            audit_verdict="exact_hit",
            runner_up_buckets=[{"bucket": 73, "probability": 0.20}],
            why_this_bucket="primary=72; prob=25.0%; weather=weather_context_watch; core=core_confidence_low",
        ),
        truth_row(
            icao="KOFF",
            primary_bucket=80,
            truth_bucket=80,
            bucket_error=0,
            abs_bucket_error=0,
            audit_verdict="exact_hit",
            runner_up_buckets=[{"bucket": 81, "probability": 0.10}],
            why_this_bucket=(
                "primary=80; prob=25.0%; role=neighbor_noise; support=surface_shape; "
                "weather=weather_context_watch"
            ),
        ),
    ]
    payload = build(tmp_path, rows)

    experiments = {row["experiment"]: row for row in payload["summary"]["low_gap_policy_experiments"]}
    assert experiments["low_gap_baseline"]["rows"] == 3
    assert experiments["low_gap_baseline"]["miss_rows"] == 1
    assert experiments["low_gap_neighbor_shape_and_weak_context"]["rows"] == 1
    assert experiments["low_gap_neighbor_shape_and_weak_context"]["miss_rows"] == 1
    assert experiments["low_gap_neighbor_shape_and_weak_context"]["hit_rows"] == 0
    assert experiments["low_gap_neighbor_shape_and_weak_context"]["captured_low_gap_miss_share"] == 1.0
    assert experiments["low_gap_neighbor_shape_and_weak_context"]["hit_cost_share"] == 0.0


def test_runner_gap_threshold_audit_keeps_latest_city_date_row(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        [
            truth_row(detected_at_utc="2026-06-20T09:00:00+00:00", bucket_error=-28, abs_bucket_error=28),
            truth_row(
                detected_at_utc="2026-06-20T11:00:00+00:00",
                primary_bucket=91,
                truth_bucket=91,
                bucket_error=0,
                abs_bucket_error=0,
                audit_verdict="exact_hit",
                runner_up_buckets=[{"bucket": 90, "probability": 0.20}],
                why_this_bucket="primary=91; prob=58.6%; surface=surface_concentrated",
            ),
        ],
    )

    assert payload["summary"]["claimed_latest_city_date_rows"] == 1
    assert payload["summary"]["low_gap_010_rows"] == 0


def test_runner_gap_threshold_audit_is_read_only_and_trade_safe(tmp_path: Path) -> None:
    payload = build(tmp_path, [truth_row()])

    assert payload["read_only"] is True
    assert payload["market_inputs_used"] is False
    assert payload["strategy_inputs_used"] is False
    assert payload["core_forecast_logic_changed"] is False
    assert payload["trading_logic_changed"] is False
    assert payload["telegram_sent"] == 0
    assert payload["orders_sent"] == 0
    assert payload["live_flags_changed"] is False
    assert payload["risk_limits_changed"] is False
