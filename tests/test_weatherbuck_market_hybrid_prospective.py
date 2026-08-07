from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "work"))

import build_weatherbuck_market_hybrid as hybrid


def _case(opened_at):
    return {
        "schema_version": "weatherbuck_market_hybrid_case_v1",
        "case_key": "TEST|2026-08-05",
        "station": "TEST",
        "date": "2026-08-05",
        "opened_at_utc": opened_at,
        "legs": [],
        "status": "OPEN",
    }


def _snapshot(captured_at="2026-08-05T04:00:00+00:00"):
    return [{
        "icao": "TEST",
        "local_date": "2026-08-05",
        "captured_at_utc": captured_at,
    }]


def test_control_observation_records_candidate_without_opening(monkeypatch):
    monkeypatch.setattr(hybrid.base, "reconstructed_snapshots", lambda rows: [_snapshot()])
    monkeypatch.setattr(hybrid, "choose", lambda snapshot: (_case("2026-08-05T04:00:00+00:00"), []))
    prior = {
        "schema_version": "weatherbuck_market_hybrid_state_v1",
        "research_started_at_utc": "2026-08-05T03:00:00+00:00",
        "cases": {},
    }

    state, opened, screen = hybrid.build(
        [], {"2026-08-05"}, prior, allow_new_cases=False
    )

    assert state["cases"] == {}
    assert opened == []
    assert screen["control_observation_candidate"] == 1


def test_historical_snapshot_cannot_become_prospective_case(monkeypatch):
    monkeypatch.setattr(hybrid.base, "reconstructed_snapshots", lambda rows: [_snapshot("2026-08-05T02:00:00+00:00")])
    monkeypatch.setattr(hybrid, "choose", lambda snapshot: (_case("2026-08-05T02:00:00+00:00"), []))
    prior = {
        "schema_version": "weatherbuck_market_hybrid_state_v1",
        "research_started_at_utc": "2026-08-05T03:00:00+00:00",
        "cases": {},
    }

    state, opened, screen = hybrid.build([], {"2026-08-05"}, prior)

    assert state["cases"] == {}
    assert opened == []
    assert screen["historical_snapshot_not_prospective"] == 1


def test_confirmed_closed_market_cannot_open(monkeypatch):
    monkeypatch.setattr(hybrid.base, "reconstructed_snapshots", lambda rows: [_snapshot()])
    monkeypatch.setattr(hybrid, "choose", lambda snapshot: (_case("2026-08-05T04:00:00+00:00"), []))
    prior = {
        "schema_version": "weatherbuck_market_hybrid_state_v1",
        "research_started_at_utc": datetime(2026, 8, 5, 3, tzinfo=timezone.utc).isoformat(),
        "cases": {},
    }

    state, opened, screen = hybrid.build(
        [],
        {"2026-08-05"},
        prior,
        closed_market_keys={"TEST|2026-08-05"},
    )

    assert state["cases"] == {}
    assert opened == []
    assert screen["official_market_already_closed"] == 1
