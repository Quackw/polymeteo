from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_telegram_blocker_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    preflip_rows: list[dict],
    gate_rows: list[dict] | None = None,
    source_reliability_rows: list[dict] | None = None,
) -> dict:
    preflip = tmp_path / "preflip.json"
    gate = tmp_path / "gate.json"
    source_reliability = tmp_path / "source_reliability.json"
    write_json(preflip, {"rows": preflip_rows})
    write_json(gate, {"rows": gate_rows or []})
    write_json(source_reliability, {"rows": source_reliability_rows or []})
    return board.build_payload(
        preflip_json=preflip,
        gate_audit_json=gate,
        source_reliability_json=source_reliability,
        generated_at_utc="2026-06-08T05:00:00+00:00",
    )


def preflip_row(**overrides: object) -> dict:
    row = {
        "icao": "OPKC",
        "city": "Karachi",
        "local_date": "2026-06-08",
        "alert_status": "pre_flip_strong",
        "alert_score": 94,
        "telegram_alert_candidate": False,
        "review_alert_candidate": True,
        "entry_timing_state": "entry_window",
        "signal_state": {"status": "active"},
        "strategy_core_gate": "strategy_entry_window_watch",
        "strategy_alignment": {"strategy": "pre_peak_stall_upper_NO"},
        "candidate_next_bucket": 38,
        "market_comparison": {
            "candidate_core_probability": 0.23,
            "candidate_market_yes_price": 0.05,
            "candidate_market_verdict": "core_probability_too_low",
            "candidate_recent_lift_move": 0.005,
        },
        "strategy_core_blockers": ["core_probability_too_low"],
        "weather_trust_verdict": "weather_context_watch",
    }
    row.update(overrides)
    return row
