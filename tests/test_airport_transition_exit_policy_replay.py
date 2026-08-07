from __future__ import annotations

import json
import gzip
from pathlib import Path

from work.replay_airport_transition_exit_policies import build_report


def event(key: str, *, token: str, max_c: float, quick_pnl: float | None) -> dict:
    station, local_date = key.split("|")
    lifecycle = None
    if quick_pnl is not None:
        lifecycle = {
            "quick_exit": {"status": "executable", "realized_pnl_usd": quick_pnl},
            "partial_25_percent": {
                "status": "executable",
                "net_proceeds_usd": 0.22,
                "shares_retained": 3.75,
            },
        }
    return {
        "icao": station,
        "local_date": local_date,
        "captured_at_utc": f"{local_date}T02:00:00+00:00",
        "decision_at_utc": f"{local_date}T02:01:00+00:00",
        "bucket_rule": "nearest_integer",
        "market_unit": "C",
        "weather": {
            "operational_running_daily_max_c": max_c,
            "official_history_running_daily_max_c": max_c,
        },
        "source_integrity": {"code": "SOURCE_ALIGNED"},
        "lifecycle_scenarios": lifecycle,
        "strategy_candidates": [{
            "token_id": token,
            "strategy": "POST_PEAK_UPPER_NO",
            "side": "NO",
            "bucket_label": "12",
            "economics": {
                "entry_status": "executable",
                "entry_fee_usd": 0.05,
                "fill": {"cost_usd": 1.0, "shares": 5.0, "fully_filled": True},
            },
            "monetary_shadow_contract": {
                "status": "ELIGIBLE",
                "contract_version": "airport_transition_money_contract_v7",
            },
        }],
    }


def write_journal(path: Path) -> None:
    rows = [
        {
            "record_id": "open",
            "events": [event("NZWN|2026-08-06", token="no12", max_c=11, quick_pnl=None)],
            "portfolio_actions": [{
                "action": "OPEN", "exposure_key": "NZWN|2026-08-06",
                "token_id": "no12", "strategy": "POST_PEAK_UPPER_NO",
            }],
        },
        {
            "record_id": "hold",
            "events": [event("NZWN|2026-08-06", token="no12", max_c=11, quick_pnl=-0.05)],
            "portfolio_actions": [{"action": "HOLD", "exposure_key": "NZWN|2026-08-06"}],
        },
        {
            "record_id": "adverse",
            "events": [event("NZWN|2026-08-06", token="no12", max_c=12, quick_pnl=-0.30)],
            "portfolio_actions": [{"action": "OBSERVE", "exposure_key": "NZWN|2026-08-06"}],
        },
    ]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def test_replay_scores_causal_exit_and_keeps_policy_gate_closed(tmp_path: Path) -> None:
    journal = tmp_path / "journal.jsonl"
    write_journal(journal)
    report = build_report(
        [journal],
        {"NZWN|2026-08-06": {
            "status": "PROVEN", "source_finalized": True,
            "official_daily_max_c": 12.0,
        }},
        required_days=3,
        required_official_closures=20,
    )
    episode = report["episodes"][0]
    assert report["status"] == "NO_EVIDENCE"
    assert report["summary"]["officially_scored"] == 1
    assert report["summary"]["primary_exposures"] == 1
    assert report["summary"]["promotion_ready"] is False
    assert episode["policies"]["hold_to_official"]["pnl_usd"] == -1.05
    assert episode["policies"]["first_executable_exit"]["pnl_usd"] == -0.05
    assert episode["policies"]["first_provisional_weather_adverse_exit"]["pnl_usd"] == -0.30
    assert episode["policies"]["stop_loss_10pct"]["pnl_usd"] == -0.30
    assert episode["policies"]["take_profit_10pct"]["status"] == "PROVEN"
    assert episode["policies"]["take_profit_10pct"]["pnl_usd"] == -1.05
    assert episode["policies"]["take_profit_10pct"]["fallback_to_official"] is True
    assert report["matched_official_policy_aggregates"]["take_profit_10pct"] == {
        "cases": 1,
        "complete_matched_cohort": True,
        "pnl_usd": -1.05,
        "wins": 0,
        "losses": 1,
    }
    assert report["safety"]["decision_influence"] is False
    assert report["safety"]["historical_results_cannot_promote_policy"] is True


def test_no_bid_never_becomes_executable_exit(tmp_path: Path) -> None:
    journal = tmp_path / "journal.jsonl"
    row = {
        "record_id": "open",
        "events": [event("NZWN|2026-08-06", token="no12", max_c=11, quick_pnl=None)],
        "portfolio_actions": [{
            "action": "OPEN", "exposure_key": "NZWN|2026-08-06",
            "token_id": "no12",
        }],
    }
    journal.write_text(json.dumps(row) + "\n", encoding="utf-8")
    report = build_report(
        [journal], {}, required_days=1, required_official_closures=1
    )
    policies = report["episodes"][0]["policies"]
    assert policies["first_executable_exit"]["status"] == "NO_EVIDENCE"
    assert policies["hold_to_official"]["status"] == "NO_EVIDENCE"


def test_reopen_does_not_double_count_primary_station_date(tmp_path: Path) -> None:
    journal = tmp_path / "journal.jsonl"
    first = {
        "record_id": "first",
        "events": [event("NZWN|2026-08-06", token="one", max_c=11, quick_pnl=None)],
        "portfolio_actions": [{
            "action": "OPEN", "exposure_key": "NZWN|2026-08-06", "token_id": "one",
        }],
    }
    second_event = event("NZWN|2026-08-06", token="two", max_c=11, quick_pnl=None)
    second = {
        "record_id": "second",
        "events": [second_event],
        "portfolio_actions": [{
            "action": "OPEN", "exposure_key": "NZWN|2026-08-06", "token_id": "two",
        }],
    }
    journal.write_text(json.dumps(first) + "\n" + json.dumps(second) + "\n")
    report = build_report(
        [journal], {}, required_days=1, required_official_closures=1
    )
    assert report["summary"]["episodes"] == 2
    assert report["summary"]["primary_exposures"] == 1
    assert sum(row["included_in_primary_cohort"] for row in report["episodes"]) == 1


def test_official_fahrenheit_unit_prevents_celsius_label_false_win(tmp_path: Path) -> None:
    journal = tmp_path / "journal.jsonl"
    us_event = event("KATL|2026-08-06", token="no88", max_c=31.1, quick_pnl=None)
    us_event["market_unit"] = None
    us_event["bucket_rule"] = None
    us_event["strategy_candidates"][0]["bucket_label"] = "88"
    row = {
        "record_id": "us-open",
        "events": [us_event],
        "portfolio_actions": [{
            "action": "OPEN", "exposure_key": "KATL|2026-08-06", "token_id": "no88",
        }],
    }
    journal.write_text(json.dumps(row) + "\n")
    report = build_report(
        [journal],
        {"KATL|2026-08-06": {
            "status": "PROVEN", "source_finalized": True,
            "official_daily_max_c": 31.1111111111,
            "market_temperature_unit": "F", "bucket_rule": "nearest_integer",
        }},
        required_days=1,
        required_official_closures=1,
    )
    hold = report["episodes"][0]["policies"]["hold_to_official"]
    assert hold["official_win"] is False
    assert hold["pnl_usd"] == -1.05


def test_gzip_journal_is_read_and_unscored_date_does_not_satisfy_gate(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "journal.jsonl"
    write_journal(journal)
    compressed = tmp_path / "journal.jsonl.gz"
    with gzip.open(compressed, "wt", encoding="utf-8") as stream:
        stream.write(journal.read_text(encoding="utf-8"))
    report = build_report(
        [compressed], {}, required_days=1, required_official_closures=1
    )
    assert report["summary"]["episodes"] == 1
    assert report["summary"]["officially_scored"] == 0
    assert report["summary"]["independent_dates"] == 0
    assert report["summary"]["historical_sample_gate_met"] is False
