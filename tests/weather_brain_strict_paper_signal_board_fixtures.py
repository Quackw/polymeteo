from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_strict_paper_signal_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def paper_row(**overrides: object) -> dict:
    row = {
        "paper_permission": "paper_sim_weather_supported",
        "paper_outcome": "paper_pending_truth",
        "paper_win": None,
        "paper_pnl_usd": None,
        "diagnostic_blocker_class": "passed",
        "strategy": "confirmed_bucket_lag",
        "weather_brain_gate": "weather_brain_primary_aligned",
        "entry_price": 0.17,
        "entry_price_raw": 0.17,
        "entry_price_defaulted": False,
        "icao": "NZWN",
        "city": "Wellington",
        "local_date": "2026-06-08",
        "side": "YES",
        "strategy_bucket": 16,
        "paper_timing_label": "entry_window",
        "diagnostic_blocker_subclass": "passed",
        "diagnostic_blocker_reason_group": "passed",
    }
    row.update(overrides)
    return row


def preflip_row(**overrides: object) -> dict:
    row = {
        "icao": "NZWN",
        "local_date": "2026-06-08",
        "candidate_next_bucket": 16,
        "entry_timing_state": "entry_window",
        "market_comparison": {
            "candidate_market_yes_price": 0.17,
            "candidate_market_no_price": 0.83,
            "market_compare_status": "market_watching_candidate",
        },
    }
    row.update(overrides)
    return row


def build(
    tmp_path: Path,
    rows: list[dict],
    source_rows: list[dict] | None = None,
    preflip_rows: list[dict] | None = None,
    decision_rows: list[dict] | None = None,
    city_timing_rows: list[dict] | None = None,
    city_timing_summary: dict | None = None,
    telegram_blocker_rows: list[dict] | None = None,
    source_reliability_rows: list[dict] | None = None,
) -> dict:
    paper = tmp_path / "paper.json"
    source = tmp_path / "source.json"
    preflip = tmp_path / "preflip.json"
    decision = tmp_path / "decision.json"
    city_timing = tmp_path / "city_timing.json"
    telegram_blocker = tmp_path / "telegram_blocker.json"
    source_reliability = tmp_path / "source_reliability.json"
    write_json(paper, {"rows": rows})
    if source_rows is not None:
        write_json(source, {"rows": source_rows})
    write_json(preflip, {"rows": preflip_rows or []})
    if decision_rows is not None:
        write_json(decision, {"rows": decision_rows})
    if city_timing_rows is not None or city_timing_summary is not None:
        write_json(city_timing, {"rows": city_timing_rows or [], "summary": city_timing_summary or {}})
    write_json(telegram_blocker, {"rows": telegram_blocker_rows or []})
    write_json(source_reliability, {"rows": source_reliability_rows or []})
    return board.build_payload(
        paper_json=paper,
        source_conflict_json=source,
        pre_flip_json=preflip,
        decision_json=decision,
        city_timing_json=city_timing,
        telegram_blocker_json=telegram_blocker,
        source_reliability_json=source_reliability,
        generated_at_utc="2026-06-08T12:00:00+00:00",
    )
