from __future__ import annotations

import json
from pathlib import Path

from scripts import blocked_winners_vs_allowed_losers_audit as audit


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def build(
    tmp_path: Path,
    *,
    evidence_rows: list[dict],
    money_rows: list[dict] | None = None,
    ladder_rows: list[dict] | None = None,
    city_rows: list[dict] | None = None,
    forward_rows: list[dict] | None = None,
) -> dict:
    evidence = tmp_path / "evidence.json"
    money = tmp_path / "money.json"
    ladder = tmp_path / "ladder.json"
    city = tmp_path / "city.json"
    forward = tmp_path / "forward.json"
    write_json(evidence, {"rows": evidence_rows})
    write_json(money, {"rows": money_rows or []})
    write_json(ladder, {"rows": ladder_rows or []})
    write_json(city, {"rows": city_rows or []})
    write_json(forward, {"rows": forward_rows or []})
    return audit.build_payload(
        evidence_json=evidence,
        execution_money_json=money,
        money_ladder_json=ladder,
        city_money_json=city,
        forward_monitor_json=forward,
        generated_at_utc="2026-06-03T00:00:00+00:00",
    )


def test_audit_marks_blocked_helicopter_as_blocked_winner(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        evidence_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 26,
                "outcome": "helicopter",
                "entry_price_used": 0.1,
                "move_from_entry_to_max": 0.9,
            }
        ],
        money_rows=[
            {
                "icao": "RJTT",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 26,
                "money_status": "blocked",
                "blockers": ["late_or_after_fact"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["audit_class"] == "blocked_winner"
    assert row["severity"] == 3
    assert payload["summary"]["blocked_winners"] == 1
    assert payload["money_allowed_by_this_report"] is False


def test_audit_marks_manual_review_died_as_high_risk_allowed_loser(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        evidence_rows=[
            {
                "icao": "EPWA",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 21,
                "outcome": "died",
                "entry_price_used": 0.12,
                "move_from_entry_to_max": 0.02,
            }
        ],
        money_rows=[
            {
                "icao": "EPWA",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 21,
                "money_status": "manual_micro_review",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["audit_class"] == "allowed_loser_high_risk"
    assert payload["summary"]["allowed_loser_high_risk"] == 1
    assert payload["summary"]["allowed_losers"] == 1


def test_city_repair_overrides_stale_manual_ready_ladder(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        evidence_rows=[
            {
                "icao": "KORD",
                "strategy": "printed_bucket_market_lag",
                "side": "YES",
                "bucket_c": 64,
                "outcome": "died",
            }
        ],
        money_rows=[
            {
                "icao": "KORD",
                "strategy": "printed_bucket_market_lag",
                "side": "YES",
                "bucket": 64,
                "money_status": "manual_micro_ready",
            }
        ],
        city_rows=[{"icao": "KORD", "money_status": "blocked_repair", "source_status": "contract_ok"}],
    )

    row = payload["rows"][0]
    assert row["raw_money_status"] == "manual_micro_ready"
    assert row["money_status"] == "blocked"
    assert row["audit_class"] == "blocked_loser_good_block"
    assert "city_money_status:blocked_repair" in row["blockers"]
    assert "city_source_status:contract_ok" not in row["blockers"]


def test_audit_marks_blocked_died_as_good_block(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        evidence_rows=[
            {
                "icao": "CYYZ",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 19,
                "outcome": "died",
            }
        ],
        money_rows=[
            {
                "icao": "CYYZ",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket": 19,
                "money_status": "blocked",
                "blockers": ["source_blocks_alignment"],
            }
        ],
    )

    row = payload["rows"][0]
    assert row["audit_class"] == "blocked_loser_good_block"
    assert payload["summary"]["blocked_losers_good_blocks"] == 1


def test_audit_marks_allowed_helicopter_as_allowed_winner(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        evidence_rows=[
            {
                "icao": "KLGA",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "bucket_c": 70,
                "outcome": "helicopter",
                "move_from_entry_to_max": 0.8,
            }
        ],
        money_rows=[
            {
                "icao": "KLGA",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "bucket": 70,
                "money_status": "paper_rehearsal",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["audit_class"] == "allowed_winner"
    assert payload["summary"]["allowed_winners"] == 1


def test_audit_marks_unjoined_evidence(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        evidence_rows=[
            {
                "icao": "RKPK",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": 22,
                "outcome": "helicopter",
            }
        ],
    )

    row = payload["rows"][0]
    assert row["audit_class"] == "unjoined_evidence"
    assert payload["summary"]["unjoined_evidence"] == 1
    assert row["real_orders_sent"] == 0
    assert row["live_flags_changed"] is False
