from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_paper_trade_simulator as sim


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def alignment_row(**overrides: object) -> dict:
    row = {
        "icao": "KMIA",
        "city": "Miami",
        "local_date": "2026-06-04",
        "strategy": "printed_bucket_market_lag_v2",
        "source_board": "strategy_decision_board",
        "side": "YES",
        "strategy_bucket": 82,
        "strategy_price": 0.25,
        "weather_brain_gate": "weather_brain_primary_aligned",
        "brain_verdict": "brain_primary_bucket_focus",
        "brain_primary_bucket": 82,
        "brain_runner_buckets": [83, 81],
        "gap_priority": "P2",
    }
    row.update(overrides)
    return row


def truth_row(**overrides: object) -> dict:
    row = {
        "icao": "KMIA",
        "local_date": "2026-06-04",
        "truth_bucket": 82,
        "audit_verdict": "exact_hit",
        "detected_at_utc": "2026-06-05T00:00:00+00:00",
    }
    row.update(overrides)
    return row


def preflip_row(**overrides: object) -> dict:
    row = {
        "icao": "KMIA",
        "local_date": "2026-06-04",
        "primary_bucket": 82,
        "candidate_next_bucket": 82,
        "alert_status": "bucket_hold_strong",
        "entry_timing_state": "late_hold",
        "telegram_alert_candidate": True,
        "signal_state": {"status": "active", "reasons": ["model_strategy_core_agree"]},
    }
    row.update(overrides)
    return row


def decision_row(**overrides: object) -> dict:
    row = {
        "icao": "KMIA",
        "city": "Miami",
        "local_date": "2026-06-04",
        "brain_verdict": "brain_primary_bucket_focus",
        "source_trust": "high_weather_trust",
        "generated_at_utc": "2026-06-04T12:00:00+00:00",
    }
    row.update(overrides)
    return row


def build(
    tmp_path: Path,
    *,
    alignment_rows: list[dict],
    truth_rows: list[dict],
    preflip_rows: list[dict] | None = None,
    decision_rows: list[dict] | None = None,
    telegram_blocker_rows: list[dict] | None = None,
    source_drilldown_rows: list[dict] | None = None,
    source_clearance_rows: list[dict] | None = None,
    city_timing_rows: list[dict] | None = None,
) -> dict:
    alignment = tmp_path / "alignment.json"
    truth = tmp_path / "truth.json"
    preflip = tmp_path / "preflip.json"
    decision = tmp_path / "decision.json"
    telegram_blocker = tmp_path / "telegram_blocker.json"
    source_drilldown = tmp_path / "source_drilldown.json"
    source_clearance = tmp_path / "source_clearance.json"
    city_timing = tmp_path / "city_timing.json"
    write_json(alignment, {"rows": alignment_rows})
    write_json(truth, {"rows": truth_rows})
    write_json(preflip, {"rows": preflip_rows or []})
    write_json(decision, {"rows": decision_rows or []})
    write_json(telegram_blocker, {"rows": telegram_blocker_rows or []})
    write_json(source_drilldown, {"rows": source_drilldown_rows or []})
    write_json(source_clearance, {"rows": source_clearance_rows or []})
    write_json(city_timing, {"rows": city_timing_rows or []})
    return sim.build_payload(
        alignment_json=alignment,
        truth_json=truth,
        preflip_json=preflip,
        decision_json=decision,
        telegram_blocker_json=telegram_blocker,
        source_drilldown_json=source_drilldown,
        source_clearance_json=source_clearance,
        city_timing_json=city_timing,
        generated_at_utc="2026-06-04T12:00:00+00:00",
    )
