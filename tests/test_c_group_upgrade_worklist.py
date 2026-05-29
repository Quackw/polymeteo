from __future__ import annotations

import json
from pathlib import Path

from scripts.c_group_upgrade_worklist import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_c_group_worklist_prioritizes_clean_upper_no_closeout(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    upgrade = tmp_path / "upgrade.json"
    pool = tmp_path / "pool.json"
    write_json(
        passport,
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "city": "Los Angeles",
                    "rating": "C",
                    "source_grade": "B",
                    "source_status": "ok",
                    "topology_status": "child_market_open",
                    "actual_bucket_scanned": True,
                    "hub_quote_rows": 20,
                    "hub_accepting_rows": 20,
                    "router_strategy": "post_peak_upper_NO",
                    "router_permission": "blocked",
                    "router_price": 0.07,
                    "plateau_proof": "strong_plateau_proof",
                    "thermal_phase": "spent_or_plateau",
                }
            ]
        },
    )
    write_json(
        upgrade,
        {
            "rows": [
                {
                    "icao": "KLAX",
                    "upgrade_action": "prioritize_for_upper_no_clean_closeout",
                    "upgrade_blockers": ["wait_for_corridor_or_shadow_pass"],
                }
            ]
        },
    )
    write_json(pool, {"rows": [{"icao": "KLAX", "permission": "shadow_only", "blockers": []}]})

    payload = build_payload(passport_json=passport, upgrade_json=upgrade, live_pool_json=pool)

    assert payload["summary"]["c_cities"] == 1
    assert payload["summary"]["by_upgrade_lane"] == {"closeout_proof": 1}
    assert payload["summary"]["top_closeout_candidates"] == ["KLAX"]
    row = payload["rows"][0]
    assert row["upgrade_lane"] == "closeout_proof"
    assert row["target_rating"] == "B"
    assert payload["real_polymarket_order_sent"] is False
    assert payload["live_flags_changed"] is False


def test_c_group_worklist_splits_source_quote_and_strategy_fit(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    upgrade = tmp_path / "upgrade.json"
    pool = tmp_path / "pool.json"
    write_json(
        passport,
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "rating": "C",
                    "source_grade": "C",
                    "source_status": "warning",
                    "source_issues": "source_conflict",
                    "router_strategy": "post_peak_upper_NO",
                },
                {
                    "icao": "KAUS",
                    "rating": "C",
                    "source_grade": "B",
                    "source_status": "ok",
                    "hub_quote_rows": 0,
                    "hub_accepting_rows": 0,
                    "router_strategy": "post_peak_upper_NO",
                },
                {
                    "icao": "KSEA",
                    "rating": "C",
                    "source_grade": "B",
                    "source_status": "ok",
                    "hub_quote_rows": 10,
                    "hub_accepting_rows": 10,
                    "router_strategy": "confirmed_bucket_lag",
                },
            ]
        },
    )
    write_json(upgrade, {"rows": []})
    write_json(pool, {"rows": [{"icao": "KAUS", "blockers": ["market_quotes_not_clean"]}]})

    payload = build_payload(passport_json=passport, upgrade_json=upgrade, live_pool_json=pool)
    by_icao = {row["icao"]: row for row in payload["rows"]}

    assert by_icao["ZGSZ"]["upgrade_lane"] == "source_repair"
    assert by_icao["KAUS"]["upgrade_lane"] == "quote_coverage"
    assert by_icao["KSEA"]["upgrade_lane"] == "strategy_fit"
    assert payload["summary"]["by_upgrade_lane"] == {
        "quote_coverage": 1,
        "source_repair": 1,
        "strategy_fit": 1,
    }
