from __future__ import annotations

import json
from pathlib import Path

from scripts.live_pool_builder import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_live_pool_allows_clean_upper_no_base_tier(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    upgrade = tmp_path / "upgrade.json"
    registry = tmp_path / "registry.json"
    corridor = tmp_path / "corridor.json"
    write_json(
        passport,
        {
            "rows": [
                {
                    "icao": "KHOU",
                    "city": "Houston",
                    "rating": "B",
                    "readiness": "shadow_candidate",
                    "source_grade": "B",
                    "source_status": "ok",
                    "topology_status": "child_market_open",
                    "actual_bucket_scanned": True,
                    "hub_quote_rows": 44,
                    "hub_accepting_rows": 44,
                    "router_strategy": "post_peak_upper_NO",
                    "router_side": "NO",
                    "router_price": 0.16,
                    "router_bucket_c": 90,
                }
            ]
        },
    )
    write_json(upgrade, {"rows": [{"icao": "KHOU", "upgrade_action": "collect_closeout_then_review_for_A"}]})
    write_json(registry, {"rows": [{"strategy": "post_peak_upper_NO", "status": "shadow"}]})
    write_json(
        corridor,
        {
            "rows": [
                {
                    "icao": "KHOU",
                    "label": "post_peak_upper_NO",
                    "side": "NO",
                    "corridor_gate": "ready_manual_only",
                    "candidate_no_price": 0.16,
                    "token_bridge_status": "quote_tokens_present",
                    "quote_review_eligible": True,
                    "model_spread_c": 2.0,
                }
            ]
        },
    )

    payload = build_payload(
        passport_json=passport,
        upgrade_json=upgrade,
        strategy_registry_json=registry,
        upper_no_corridor_json=corridor,
    )

    assert payload["summary"]["auto_live_allowed"] == 1
    assert payload["summary"]["live_pool_icaos"] == ["KHOU"]
    row = payload["rows"][0]
    assert row["permission"] == "auto_live_allowed"
    assert row["live_tier"] == "base"
    assert row["max_orders_per_day"] == 2
    assert payload["real_polymarket_order_sent"] is False
    assert payload["live_flags_changed"] is False


def test_live_pool_gold_tier_requires_clean_city_and_spread(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    upgrade = tmp_path / "upgrade.json"
    registry = tmp_path / "registry.json"
    corridor = tmp_path / "corridor.json"
    write_json(
        passport,
        {
            "rows": [
                {
                    "icao": "KSEA",
                    "city": "Seattle",
                    "rating": "B",
                    "readiness": "shadow_candidate",
                    "source_grade": "B",
                    "source_status": "ok",
                    "topology_status": "child_market_open",
                    "actual_bucket_scanned": True,
                    "hub_quote_rows": 10,
                    "hub_accepting_rows": 10,
                    "router_strategy": "post_peak_upper_NO",
                    "router_side": "NO",
                    "router_price": 0.22,
                },
                {
                    "icao": "ZGSZ",
                    "city": "Shenzhen",
                    "rating": "D",
                    "readiness": "degraded_or_blocked",
                    "source_grade": "D",
                    "source_status": "critical",
                    "source_issues": "source_conflict",
                    "topology_status": "child_market_open",
                    "actual_bucket_scanned": True,
                    "hub_quote_rows": 10,
                    "hub_accepting_rows": 10,
                    "router_strategy": "post_peak_upper_NO",
                    "router_side": "NO",
                    "router_price": 0.22,
                },
            ]
        },
    )
    write_json(upgrade, {"rows": []})
    write_json(registry, {"rows": [{"strategy": "post_peak_upper_NO", "status": "shadow"}]})
    write_json(
        corridor,
        {
            "rows": [
                {
                    "icao": "KSEA",
                    "label": "post_peak_upper_NO",
                    "side": "NO",
                    "corridor_gate": "ready_manual_only",
                    "candidate_no_price": 0.22,
                    "token_bridge_status": "quote_tokens_present",
                    "quote_review_eligible": True,
                    "model_spread_c": 2.4,
                },
                {
                    "icao": "ZGSZ",
                    "label": "post_peak_upper_NO",
                    "side": "NO",
                    "corridor_gate": "ready_manual_only",
                    "candidate_no_price": 0.22,
                    "token_bridge_status": "quote_tokens_present",
                    "quote_review_eligible": True,
                    "model_spread_c": 2.4,
                },
            ]
        },
    )

    payload = build_payload(
        passport_json=passport,
        upgrade_json=upgrade,
        strategy_registry_json=registry,
        upper_no_corridor_json=corridor,
    )

    assert payload["summary"]["gold_tier_allowed"] == 1
    assert payload["summary"]["blocked"] == 1
    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["KSEA"]["permission"] == "gold_tier_allowed"
    assert by_icao["KSEA"]["max_orders_per_day"] == 1
    assert by_icao["ZGSZ"]["permission"] == "blocked"
    assert "source_not_clean" in by_icao["ZGSZ"]["blockers"]


def test_live_pool_keeps_yes_lag_shadow_until_exit_proof(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    upgrade = tmp_path / "upgrade.json"
    registry = tmp_path / "registry.json"
    corridor = tmp_path / "corridor.json"
    write_json(
        passport,
        {
            "rows": [
                {
                    "icao": "LFPB",
                    "city": "Paris",
                    "rating": "B",
                    "readiness": "shadow_candidate",
                    "source_grade": "B",
                    "source_status": "ok",
                    "topology_status": "child_market_open",
                    "actual_bucket_scanned": True,
                    "hub_quote_rows": 20,
                    "hub_accepting_rows": 20,
                    "router_strategy": "printed_bucket_market_lag",
                    "router_side": "YES",
                    "router_price": 0.03,
                }
            ]
        },
    )
    write_json(upgrade, {"rows": []})
    write_json(registry, {"rows": [{"strategy": "printed_bucket_market_lag", "status": "active_dispatcher"}]})
    write_json(corridor, {"rows": []})

    payload = build_payload(
        passport_json=passport,
        upgrade_json=upgrade,
        strategy_registry_json=registry,
        upper_no_corridor_json=corridor,
    )

    row = payload["rows"][0]
    assert row["permission"] == "shadow_only"
    assert "exit_rule_not_live_proven" in row["blockers"]
    assert payload["summary"]["shadow_only"] == 1


def test_live_pool_blocks_upper_no_missing_price_without_crashing(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    upgrade = tmp_path / "upgrade.json"
    registry = tmp_path / "registry.json"
    corridor = tmp_path / "corridor.json"
    write_json(
        passport,
        {
            "rows": [
                {
                    "icao": "KHOU",
                    "city": "Houston",
                    "rating": "B",
                    "readiness": "shadow_candidate",
                    "source_grade": "B",
                    "source_status": "ok",
                    "topology_status": "child_market_open",
                    "actual_bucket_scanned": True,
                    "hub_quote_rows": 20,
                    "hub_accepting_rows": 20,
                    "router_strategy": "post_peak_upper_NO",
                    "router_side": "NO",
                }
            ]
        },
    )
    write_json(upgrade, {"rows": []})
    write_json(registry, {"rows": [{"strategy": "post_peak_upper_NO", "status": "shadow"}]})
    write_json(
        corridor,
        {
            "rows": [
                {
                    "icao": "KHOU",
                    "label": "post_peak_upper_NO",
                    "side": "NO",
                    "corridor_gate": "ready_manual_only",
                    "token_bridge_status": "quote_tokens_present",
                    "quote_review_eligible": True,
                    "model_spread_c": 1.5,
                }
            ]
        },
    )

    payload = build_payload(
        passport_json=passport,
        upgrade_json=upgrade,
        strategy_registry_json=registry,
        upper_no_corridor_json=corridor,
    )

    row = payload["rows"][0]
    assert row["permission"] == "blocked"
    assert row["live_tier"] == "none"
    assert "missing_entry_price" in row["blockers"]


def test_live_pool_filters_to_active_market_cities(tmp_path: Path) -> None:
    passport = tmp_path / "passport.json"
    upgrade = tmp_path / "upgrade.json"
    registry = tmp_path / "registry.json"
    corridor = tmp_path / "corridor.json"
    source_backfill = tmp_path / "source_backfill.json"
    write_json(
        passport,
        {
            "rows": [
                {
                    "icao": "KBKF",
                    "city": "Denver",
                    "rating": "B",
                    "source_grade": "B",
                    "source_status": "ok",
                    "topology_status": "child_market_open",
                    "actual_bucket_scanned": True,
                    "hub_quote_rows": 10,
                    "hub_accepting_rows": 10,
                    "router_strategy": "none",
                },
                {
                    "icao": "KDEN",
                    "city": "Denver legacy",
                    "rating": "B",
                    "source_grade": "B",
                    "source_status": "ok",
                    "topology_status": "child_market_open",
                    "actual_bucket_scanned": True,
                    "hub_quote_rows": 10,
                    "hub_accepting_rows": 10,
                    "router_strategy": "none",
                },
            ]
        },
    )
    write_json(upgrade, {"rows": []})
    write_json(registry, {"rows": []})
    write_json(corridor, {"rows": []})
    write_json(source_backfill, {"rows": [{"icao": "KBKF", "polymarket_city": "Denver"}]})

    payload = build_payload(
        passport_json=passport,
        upgrade_json=upgrade,
        strategy_registry_json=registry,
        upper_no_corridor_json=corridor,
        source_backfill_json=source_backfill,
    )

    assert payload["summary"]["cities"] == 1
    assert payload["summary"]["active_market_cities"] == 1
    assert [row["icao"] for row in payload["rows"]] == ["KBKF"]
