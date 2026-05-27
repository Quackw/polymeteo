from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_yes_lp_subtype_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows) + "\n",
        encoding="utf-8",
    )


def exit_row(strategy: str, icao: str, pnl: float, return_pct: float = 30.0, **kwargs) -> dict:
    row = {
        "plan_key": f"{strategy}|{icao}|{len(icao)}",
        "base_plan_key": f"{strategy}|{icao}",
        "strategy": strategy,
        "icao": icao,
        "city": icao,
        "local_date": "2026-05-24",
        "exit_status": "target_hit" if pnl > 0 else "stop_hit",
        "is_closed": True,
        "entry_price": 0.2,
        "paper_pnl_usd": pnl,
        "paper_return_pct": return_pct if pnl > 0 else -55.0,
    }
    row.update(kwargs)
    return row


def test_yes_lp_subtype_audit_marks_negative_large_sample_dead(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    simulator_json = tmp_path / "sim.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    rows = [
        exit_row("yes_lp_ladder_hot_repricing", f"E{i:02d}", -1.0, -55.0)
        for i in range(18)
    ]
    rows.extend(
        exit_row("yes_lp_ladder_hot_repricing", f"W{i:02d}", 1.0, 30.0)
        for i in range(4)
    )
    write_json(exit_json, {"rows": rows})
    write_json(simulator_json, {"summary": {"cross_lane_duplicates": 0}})
    write_jsonl(plans_jsonl, [{"plan_key": row["plan_key"], "base_plan_key": row["base_plan_key"], "strategy": row["strategy"]} for row in rows])

    payload = build_payload(exit_json=exit_json, simulator_json=simulator_json, plans_jsonl=plans_jsonl)

    row = payload["rows"][0]
    assert row["strategy"] == "yes_lp_ladder_hot_repricing"
    assert row["subtype_verdict"] == "dead_keep_shadow"
    assert row["closed"] == 22
    assert row["wins"] == 4
    assert row["paper_pnl_usd"] == -14.0
    assert payload["summary"]["dead_keep_shadow"] == 1


def test_yes_lp_subtype_audit_finds_candidate_shadow_review(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    simulator_json = tmp_path / "sim.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    rows = [
        exit_row("yes_lp_printed_bucket_market_lag_repricing", f"C{i:02d}", 1.0, 42.0)
        for i in range(16)
    ]
    rows.extend(
        exit_row("yes_lp_printed_bucket_market_lag_repricing", f"L{i:02d}", -1.0, -55.0)
        for i in range(5)
    )
    write_json(exit_json, {"rows": rows})
    write_json(simulator_json, {"summary": {"cross_lane_duplicates": 2}})
    write_jsonl(plans_jsonl, [{"plan_key": row["plan_key"], "base_plan_key": row["base_plan_key"], "strategy": row["strategy"]} for row in rows])

    payload = build_payload(exit_json=exit_json, simulator_json=simulator_json, plans_jsonl=plans_jsonl)

    row = payload["rows"][0]
    assert row["class"] == "printed_bucket_market_lag"
    assert row["subtype_verdict"] == "candidate_shadow_review"
    assert row["win_rate_closed"] == 0.7619
    assert payload["summary"]["candidate_shadow_review"] == 1
    assert payload["summary"]["duplicate_health"]["current_cross_lane_duplicates"] == 2


def test_yes_lp_subtype_audit_reports_duplicate_plan_health(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    simulator_json = tmp_path / "sim.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    rows = [exit_row("yes_lp_confirmed_bucket_repricing", f"E{i:02d}", 1.0, 25.0) for i in range(3)]
    write_json(exit_json, {"rows": rows})
    write_json(simulator_json, {"summary": {}})
    write_jsonl(
        plans_jsonl,
        [
            {"plan_key": "dup", "base_plan_key": "base", "strategy": "yes_lp_confirmed_bucket_repricing"},
            {"plan_key": "dup", "base_plan_key": "base", "strategy": "yes_lp_confirmed_bucket_repricing"},
            {"plan_key": "unique", "base_plan_key": "base", "strategy": "yes_lp_confirmed_bucket_repricing"},
        ],
    )

    payload = build_payload(exit_json=exit_json, simulator_json=simulator_json, plans_jsonl=plans_jsonl)

    health = payload["summary"]["duplicate_health"]
    assert health["plan_key_duplicate_rows"] == 1
    assert health["plan_key_max_group"] == 2
    assert health["base_plan_key_duplicate_rows"] == 2
    assert payload["rows"][0]["duplicate_plan_key_rows"] == 2


def test_yes_lp_subtype_audit_surfaces_confirmed_lag_positive_city_filter(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    simulator_json = tmp_path / "sim.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    rows = [
        exit_row("yes_lp_confirmed_bucket_repricing", "EHAM", 1.0, 45.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "LLBG", 1.0, 40.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "LFPB", 1.0, 35.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "NZWN", -1.0, -55.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "LTFM", -1.0, -55.0),
    ]
    write_json(exit_json, {"rows": rows})
    write_json(simulator_json, {"summary": {}})
    write_jsonl(plans_jsonl, [{"plan_key": row["plan_key"], "base_plan_key": row["base_plan_key"], "strategy": row["strategy"]} for row in rows])

    payload = build_payload(exit_json=exit_json, simulator_json=simulator_json, plans_jsonl=plans_jsonl)

    assert payload["summary"]["v2_candidate_filters"] == 1
    candidate = payload["v2_filters"][0]
    assert candidate["filter_name"] == "confirmed_lag_positive_city_whitelist"
    assert candidate["city_whitelist"] == ["EHAM", "LFPB", "LLBG"]
    assert candidate["closed"] == 3
    assert candidate["wins"] == 3
    assert candidate["losses_or_flat"] == 0
    assert candidate["v2_filter_verdict"] == "positive_tiny_v2_shadow_filter"
    lanes = {row["lane"]: row for row in payload["confirmed_lag_validation_lanes"]}
    assert lanes["v2_forward_paper"]["counts_toward_core_strategy_pnl"] is True
    assert lanes["v2_forward_paper"]["cities"] == ["EHAM", "LFPB", "LLBG"]
    assert lanes["v2_forward_paper"]["paper_pnl_usd"] == 3.0
    assert lanes["source_repair_watch"]["counts_toward_core_strategy_pnl"] is False
    assert lanes["source_repair_watch"]["cities"] == ["LTFM", "NZWN"]
    assert lanes["source_repair_watch"]["paper_pnl_usd"] == -2.0
    assert payload["summary"]["confirmed_lag_core_strategy_lane"] == "v2_forward_paper"
    assert payload["summary"]["confirmed_lag_core_strategy_pnl_usd"] == 3.0
    assert payload["summary"]["confirmed_lag_source_repair_watch_pnl_usd"] == -2.0


def test_yes_lp_subtype_audit_classifies_confirmed_lag_city_tiers(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    simulator_json = tmp_path / "sim.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    rows = [
        exit_row("yes_lp_confirmed_bucket_repricing", "EHAM", 1.0, 45.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "LTFM", 1.0, 30.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "LTFM", 1.0, 30.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "LTFM", -1.0, -55.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "RJTT", -1.0, -55.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "RJTT", -1.0, -55.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "RJTT", -1.0, -55.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "TEST", 1.0, 30.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "TEST", 1.0, 30.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "TEST", 1.0, 30.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "TEST", 1.0, 30.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "TEST", 1.0, 30.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "TEST", 1.0, 30.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "TEST", -1.0, -55.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "TEST", -1.0, -55.0),
    ]
    write_json(exit_json, {"rows": rows})
    write_json(simulator_json, {"summary": {}})
    write_jsonl(plans_jsonl, [{"plan_key": row["plan_key"], "base_plan_key": row["base_plan_key"], "strategy": row["strategy"]} for row in rows])

    payload = build_payload(exit_json=exit_json, simulator_json=simulator_json, plans_jsonl=plans_jsonl)
    tiers = {row["icao"]: row for row in payload["confirmed_lag_city_tiers"]}

    assert tiers["EHAM"]["city_tier"] == "v2_whitelist"
    assert tiers["EHAM"]["v2_paper_allowed"] is True
    assert tiers["EHAM"]["station_settlement_status"] == "v2_allowed_low_sample"
    assert tiers["LTFM"]["city_tier"] == "source_repair_watch"
    assert tiers["LTFM"]["v2_paper_allowed"] is False
    assert tiers["LTFM"]["station_settlement_status"] == "source_repair_watch"
    assert "NOAA time-series closeout" in tiers["LTFM"]["re_admission_requirement"]
    assert tiers["RJTT"]["city_tier"] == "hard_exclude"
    assert tiers["RJTT"]["station_settlement_status"] == "hard_exclude_source_finality"
    assert tiers["TEST"]["city_tier"] == "source_repair_watch"
    assert tiers["TEST"]["station_settlement_status"] == "source_repair_watch"
    assert payload["summary"]["confirmed_lag_v2_paper_cities"] == ["EHAM"]
    assert "LTFM" in payload["summary"]["confirmed_lag_source_repair_cities"]
    assert "RJTT" in payload["summary"]["confirmed_lag_hard_excluded_cities"]
    assert payload["summary"]["confirmed_lag_station_settlement_status_counts"]["source_repair_watch"] == 2


def test_yes_lp_subtype_audit_marks_london_settlement_mismatch(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    simulator_json = tmp_path / "sim.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    rows = [
        exit_row("yes_lp_confirmed_bucket_repricing", "EGLC", -1.0, -55.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "EGLC", -1.0, -55.0),
        exit_row("yes_lp_confirmed_bucket_repricing", "EGLC", -1.0, -55.0),
    ]
    write_json(exit_json, {"rows": rows})
    write_json(simulator_json, {"summary": {}})
    write_jsonl(plans_jsonl, [{"plan_key": row["plan_key"], "base_plan_key": row["base_plan_key"], "strategy": row["strategy"]} for row in rows])

    payload = build_payload(exit_json=exit_json, simulator_json=simulator_json, plans_jsonl=plans_jsonl)
    tiers = {row["icao"]: row for row in payload["confirmed_lag_city_tiers"]}

    assert tiers["EGLC"]["city_tier"] == "hard_exclude"
    assert tiers["EGLC"]["station_settlement_status"] == "hard_exclude_settlement_mismatch"
    assert "resolve WU/EGLC closeout mismatch" in tiers["EGLC"]["re_admission_requirement"]


def test_yes_lp_subtype_audit_promotes_good_band_to_research_candidate(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    simulator_json = tmp_path / "sim.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    rows = [
        exit_row("yes_lp_ladder_hot_repricing", f"W{i:02d}", 1.0, 80.0, entry_price=0.48)
        for i in range(9)
    ]
    rows.extend(
        exit_row("yes_lp_ladder_hot_repricing", f"L{i:02d}", -1.0, -55.0, entry_price=0.48)
        for i in range(3)
    )
    write_json(exit_json, {"rows": rows})
    write_json(simulator_json, {"summary": {}})
    write_jsonl(plans_jsonl, [{"plan_key": row["plan_key"], "base_plan_key": row["base_plan_key"], "strategy": row["strategy"]} for row in rows])

    payload = build_payload(exit_json=exit_json, simulator_json=simulator_json, plans_jsonl=plans_jsonl)

    assert payload["rows"][0]["subtype_verdict"] == "collect_more"
    assert payload["summary"]["research_candidate_bands"] == 1
    candidate = payload["research_candidate_bands"][0]
    assert candidate["strategy"] == "yes_lp_ladder_hot_repricing"
    assert candidate["entry_price_band"] == 0.45
    assert candidate["band_verdict"] == "research_candidate_band"


def test_yes_lp_subtype_audit_marks_bad_large_band_to_kill(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    simulator_json = tmp_path / "sim.json"
    plans_jsonl = tmp_path / "plans.jsonl"
    rows = [
        exit_row("yes_lp_printed_bucket_market_lag_repricing", f"E{i:02d}", -1.0, -55.0, entry_price=0.04)
        for i in range(21)
    ]
    write_json(exit_json, {"rows": rows})
    write_json(simulator_json, {"summary": {}})
    write_jsonl(plans_jsonl, [{"plan_key": row["plan_key"], "base_plan_key": row["base_plan_key"], "strategy": row["strategy"]} for row in rows])

    payload = build_payload(exit_json=exit_json, simulator_json=simulator_json, plans_jsonl=plans_jsonl)

    assert payload["summary"]["kill_bands"] == 1
    kill = payload["kill_bands"][0]
    assert kill["strategy"] == "yes_lp_printed_bucket_market_lag_repricing"
    assert kill["entry_price_band"] == 0.0
    assert kill["band_verdict"] == "kill_band"
