from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from scripts.weather_market_inertia_pre_signal_radar import (
    build_payload,
    build_targets,
    run_weather_market_inertia_pre_signal_radar,
)


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def core_row(**overrides: object) -> dict:
    row = {
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-07-08",
        "bucket": 32,
        "target": "probability_surface",
        "core_probability": 0.31,
        "market_yes_price": 0.982,
        "market_no_price": 0.018,
        "core_minus_yes_edge": -0.672,
        "market_verdict": "after_fact_price",
        "market_unit": "C",
        "probability_method": "herbie_probability_surface",
    }
    row.update(overrides)
    return row


def bucket_row(**overrides: object) -> dict:
    row = {
        "icao": "HKO",
        "city": "Hong Kong",
        "local_date": "2026-07-08",
        "best_bucket": 31,
        "bucket_posture": "bucket_hold_watch",
        "core_confidence": "core_bucket_hold_watch",
        "probability_method": "herbie_probability_surface",
    }
    row.update(overrides)
    return row


def test_pre_signal_radar_targets_upper_no_before_paper_signal(tmp_path: Path) -> None:
    core = tmp_path / "core_vs_market.json"
    bucket = tmp_path / "bucket_probability.json"
    write_json(core, {"rows": [core_row()]})
    write_json(bucket, {"rows": [bucket_row()]})

    async def fake_quote_fetcher(**_kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            status="ok",
            error=None,
            event_url="https://polymarket.com/event/test",
            yes_token_id="yes-1",
            no_token_id="no-1",
            yes_price=0.982,
            no_price=0.018,
            best_yes_ask=0.983,
            best_no_ask=0.0185,
            pool_size=11.0,
            no_pool_size=5.0,
        )

    payload = build_payload(
        core_vs_market_json=core,
        bucket_probability_json=bucket,
        generated_at_utc="2026-07-08T06:00:00+00:00",
        quote_fetcher=fake_quote_fetcher,
    )

    assert payload["summary"]["rows"] == 1
    assert payload["summary"]["candidate_forming_rows"] == 1
    assert payload["summary"]["cheap_no_before_signal_rows"] == 1
    assert payload["summary"]["rows_with_no_token"] == 1
    assert payload["summary"]["rows_with_no_depth"] == 1
    row = payload["rows"][0]
    assert row["seed_signal_status"] == "candidate_forming"
    assert row["seed_paper_permission"] == "not_requested_pre_signal"
    assert row["pre_signal_status"] == "cheap_no_before_signal"
    assert row["execution_proof_status"] == "complete_cheap_current_quote_proof"
    assert row["strategy"] == "pre_signal_upper_NO"
    assert row["weather_primary_bucket"] == 31
    assert row["strategy_bucket"] == 32


def test_pre_signal_radar_filters_non_upper_and_not_cheap_rows(tmp_path: Path) -> None:
    core_payload = {
        "rows": [
            core_row(bucket=31),
            core_row(icao="CYYZ", bucket=37, market_no_price=0.2, market_yes_price=0.8),
            core_row(icao="XXXX"),
        ]
    }
    bucket_payload = {
        "rows": [
            bucket_row(best_bucket=31),
            bucket_row(icao="CYYZ", best_bucket=36),
        ]
    }

    targets, diagnostics = build_targets(
        core_payload,
        bucket_payload,
        "2026-07-08T06:00:00+00:00",
    )

    assert targets == []
    assert diagnostics["pre_signal_target_reject_reasons"] == {
        "bucket_not_above_core_best": 1,
        "market_no_not_cheap_enough_for_pre_signal": 1,
        "unknown_city_slug": 1,
    }


def test_pre_signal_radar_uses_yes_price_when_no_price_missing(tmp_path: Path) -> None:
    core = tmp_path / "core_vs_market.json"
    bucket = tmp_path / "bucket_probability.json"
    write_json(core, {"rows": [core_row(market_no_price=None, market_yes_price=0.995)]})
    write_json(bucket, {"rows": [bucket_row()]})

    async def fake_quote_fetcher(**_kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            status="ok",
            error=None,
            no_token_id="no-1",
            best_no_ask=0.006,
            no_price=0.005,
            no_pool_size=9.0,
        )

    payload = build_payload(
        core_vs_market_json=core,
        bucket_probability_json=bucket,
        generated_at_utc="2026-07-08T06:00:00+00:00",
        quote_fetcher=fake_quote_fetcher,
    )

    assert payload["summary"]["targets"] == 1
    assert payload["rows"][0]["seed_no_price"] == 0.005
    assert payload["rows"][0]["entry_no_price"] == 0.006


def test_pre_signal_radar_writes_outputs(tmp_path: Path) -> None:
    core = tmp_path / "core_vs_market.json"
    bucket = tmp_path / "bucket_probability.json"
    output_json = tmp_path / "radar.json"
    output_md = tmp_path / "radar.md"
    output_csv = tmp_path / "radar.csv"
    output_jsonl = tmp_path / "radar.jsonl"
    write_json(core, {"rows": [core_row()]})
    write_json(bucket, {"rows": [bucket_row()]})

    async def fake_quote_fetcher(**_kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(
            status="ok",
            error=None,
            no_token_id="no-1",
            best_no_ask=0.018,
            no_price=0.018,
            no_pool_size=7.0,
        )

    payload = run_weather_market_inertia_pre_signal_radar(
        core_vs_market_json=core,
        bucket_probability_json=bucket,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
        output_jsonl=output_jsonl,
        generated_at_utc="2026-07-08T06:00:00+00:00",
        quote_fetcher=fake_quote_fetcher,
    )

    assert payload["summary"]["cheap_no_before_signal_rows"] == 1
    assert json.loads(output_json.read_text(encoding="utf-8"))["summary"]["rows"] == 1
    assert "Pre-Signal Radar" in output_md.read_text(encoding="utf-8")
    assert "pre_signal_status" in output_csv.read_text(encoding="utf-8")
    assert output_jsonl.read_text(encoding="utf-8").strip()
