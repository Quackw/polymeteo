from __future__ import annotations

import json
from pathlib import Path

from scripts.city_passport_matrix import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_city_passport_matrix_joins_all_city_layers(tmp_path: Path) -> None:
    hub = tmp_path / "hub.json"
    backfill = tmp_path / "backfill.json"
    stabilization = tmp_path / "stabilization.json"
    source = tmp_path / "source.json"
    thermal = tmp_path / "thermal.json"
    router = tmp_path / "router.json"
    profile = tmp_path / "profile.json"
    unblock = tmp_path / "unblock.json"
    live_gap = tmp_path / "live_gap.json"

    write_json(
        hub,
        {
            "summary": {"status": "ok", "quote_rows": 4, "open_child_markets": 2},
            "rows": [
                {"icao": "EHAM", "city": "Amsterdam", "market_unit": "C", "accepting_orders": True, "min_tick": 0.001, "liquidity": 100},
                {"icao": "KSEA", "city": "Seattle", "market_unit": "F", "accepting_orders": True, "min_tick": 0.01, "liquidity": 50},
            ],
        },
    )
    write_json(
        stabilization,
        {
            "rows": [
                {"icao": "EHAM", "city": "Amsterdam", "status": "shadow", "actual_bucket": 21, "actual_bucket_scanned": True},
                {"icao": "KSEA", "city": "Seattle", "status": "degraded", "reasons": "source_conflict"},
            ]
        },
    )
    write_json(
        source,
        {
            "rows": [
                {"icao": "EHAM", "source_grade": "B", "status": "warning", "issues": "preview_blocked", "day_state": "STALLING"},
                {"icao": "KSEA", "source_grade": "C", "status": "warning", "issues": "source_conflict"},
            ]
        },
    )
    write_json(
        thermal,
        {
            "rows": [
                {
                    "icao": "EHAM",
                    "local_date": "2026-05-28",
                    "movement_status": "post_peak_or_stalling",
                    "opportunity_class": "post_peak_upper_NO_candidate",
                    "current_c": 21,
                    "peak_local": "16:10",
                    "warm60_c_h": 0.4,
                    "stall_h": 2.0,
                }
            ]
        },
    )
    write_json(
        router,
        {
            "rows": [
                {
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "permission": "shadow",
                    "phase": "post_peak_stall",
                    "selected_strategy": "post_peak_upper_NO",
                    "selected_side": "NO",
                    "selected_bucket_c": 23,
                    "selected_price": 0.06,
                    "corridor_decision": "pass_shadow_corridor",
                }
            ]
        },
    )
    write_json(
        profile,
        {"rows": [{"icao": "EHAM", "profile": "marine/coastal brake", "phase": "spent_or_plateau", "plateau_proof": "strong_plateau_proof"}]},
    )
    write_json(
        unblock,
        {
            "rows": [
                {"icao": "EHAM", "promotion_lane": "shadow_collecting", "next_action": "collect closeout"},
                {"icao": "KSEA", "promotion_lane": "source_degraded", "next_action": "fix source"},
            ]
        },
    )
    write_json(live_gap, {"rows": []})
    write_json(backfill, {"rows": []})

    payload = build_payload(
        stabilization_json=stabilization,
        source_json=source,
        source_backfill_json=backfill,
        thermal_json=thermal,
        router_json=router,
        profile_json=profile,
        unblock_json=unblock,
        live_gap_json=live_gap,
        hub_json=hub,
        generated_at_utc="2026-05-28T00:00:00+00:00",
    )

    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert payload["summary"]["cities"] == 2
    assert by_icao["EHAM"]["rating"] == "B"
    assert by_icao["EHAM"]["readiness"] == "shadow_candidate"
    assert by_icao["EHAM"]["router_strategy"] == "post_peak_upper_NO"
    assert by_icao["EHAM"]["hub_quote_rows"] == 1
    assert by_icao["KSEA"]["rating"] == "D"
    assert payload["real_polymarket_order_sent"] is False
    assert payload["live_flags_changed"] is False


def test_city_passport_matrix_keeps_hub_only_city_as_needs_data(tmp_path: Path) -> None:
    empty = tmp_path / "empty.json"
    hub = tmp_path / "hub.json"
    write_json(empty, {"rows": []})
    write_json(hub, {"summary": {"status": "ok", "quote_rows": 1}, "rows": [{"icao": "ZSPD", "city": "Shanghai"}]})

    payload = build_payload(
        stabilization_json=empty,
        source_json=empty,
        source_backfill_json=empty,
        thermal_json=empty,
        router_json=empty,
        profile_json=empty,
        unblock_json=empty,
        live_gap_json=empty,
        hub_json=hub,
    )

    row = payload["rows"][0]
    assert row["icao"] == "ZSPD"
    assert row["rating"] == "U"
    assert row["readiness"] == "needs_data"
    assert row["profile"] == "Asia settlement-airport"


def test_city_passport_matrix_uses_source_backfill_for_contract_grade(tmp_path: Path) -> None:
    empty = tmp_path / "empty.json"
    hub = tmp_path / "hub.json"
    source = tmp_path / "source.json"
    backfill = tmp_path / "backfill.json"
    write_json(empty, {"rows": []})
    write_json(hub, {"summary": {"status": "ok", "quote_rows": 1}, "rows": [{"icao": "KBKF", "city": "Denver"}]})
    write_json(source, {"rows": [{"icao": "KBKF", "source_grade": "unknown", "status": "critical"}]})
    write_json(backfill, {"rows": [{"icao": "KBKF", "source_grade": "B", "source_status": "contract_ok", "settlement_station": "KBKF"}]})

    payload = build_payload(
        stabilization_json=empty,
        source_json=source,
        source_backfill_json=backfill,
        thermal_json=empty,
        router_json=empty,
        profile_json=empty,
        unblock_json=empty,
        live_gap_json=empty,
        hub_json=hub,
    )

    row = payload["rows"][0]
    assert row["source_grade"] == "B"
    assert row["source_status"] == "contract_ok"
    assert row["settlement_station"] == "KBKF"


def test_city_passport_matrix_filters_to_active_market_cities(tmp_path: Path) -> None:
    empty = tmp_path / "empty.json"
    hub = tmp_path / "hub.json"
    backfill = tmp_path / "backfill.json"
    write_json(empty, {"rows": []})
    write_json(
        hub,
        {
            "summary": {"status": "ok", "quote_rows": 2},
            "rows": [
                {"icao": "KBKF", "city": "Denver"},
                {"icao": "KDEN", "city": "Denver legacy"},
            ],
        },
    )
    write_json(backfill, {"rows": [{"icao": "KBKF", "city": "Denver", "polymarket_city": "Denver"}]})

    payload = build_payload(
        stabilization_json=empty,
        source_json=empty,
        source_backfill_json=backfill,
        thermal_json=empty,
        router_json=empty,
        profile_json=empty,
        unblock_json=empty,
        live_gap_json=empty,
        hub_json=hub,
    )

    assert payload["summary"]["cities"] == 1
    assert payload["summary"]["active_market_cities"] == 1
    assert [row["icao"] for row in payload["rows"]] == ["KBKF"]
