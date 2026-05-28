from __future__ import annotations

import json
from pathlib import Path

from scripts.city_upgrade_path import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_city_upgrade_path_prioritizes_upper_no_evidence_candidate(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    gap = tmp_path / "gap.json"
    write_json(
        passport,
        {
            "rows": [
                {
                    "icao": "KSEA",
                    "city": "Seattle",
                    "rating": "C",
                    "readiness": "watch_shadow",
                    "source_grade": "B",
                    "source_status": "warning",
                    "hub_quote_rows": 44,
                    "hub_accepting_rows": 44,
                    "router_strategy": "post_peak_upper_NO",
                    "router_permission": "blocked",
                    "router_price": 0.06,
                    "thermal_phase": "spent_or_plateau",
                },
                {
                    "icao": "ZUUU",
                    "city": "Chengdu",
                    "rating": "D",
                    "source_grade": "C",
                    "source_status": "warning",
                    "source_issues": "source_conflict",
                    "router_strategy": "none",
                },
            ]
        },
    )
    write_json(gap, {"gap_summary": {"needed_clean_closes": 2}})

    payload = build_payload(passport_json=passport, evidence_gap_json=gap)

    assert payload["summary"]["nearest_upper_no_evidence_candidates"] == ["KSEA"]
    assert payload["rows"][0]["icao"] == "KSEA"
    assert payload["rows"][0]["upgrade_action"] == "prioritize_for_upper_no_clean_closeout"
    assert payload["rows"][0]["upper_no_clean_closes_needed"] == 2
    assert payload["real_polymarket_order_sent"] is False
    assert payload["live_flags_changed"] is False


def test_city_upgrade_path_explains_source_and_quote_repairs(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    gap = tmp_path / "gap.json"
    write_json(
        passport,
        {
            "rows": [
                {
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "rating": "D",
                    "source_status": "critical",
                    "source_grade": "C",
                    "source_issues": "source_conflict",
                    "hub_quote_rows": 0,
                    "router_strategy": "none",
                    "router_permission": "none",
                }
            ]
        },
    )
    write_json(gap, {"gap_summary": {"needed_clean_closes": 2}})

    payload = build_payload(passport_json=passport, evidence_gap_json=gap)
    row = payload["rows"][0]

    assert row["upgrade_action"] == "repair_source_before_strategy_promotion"
    assert "repair_source" in row["upgrade_blockers"]
    assert "restore_market_quotes" in row["upgrade_blockers"]
    assert row["next_rating"] == "C"
