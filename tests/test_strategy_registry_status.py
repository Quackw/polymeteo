from __future__ import annotations

import json
from pathlib import Path

from scripts.strategy_registry_status import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_strategy_registry_shows_active_shadow_and_research(tmp_path: Path) -> None:
    router = tmp_path / "router.json"
    promotion = tmp_path / "promotion.json"
    pattern = tmp_path / "pattern.json"
    bucket_sim = tmp_path / "bucket_sim.json"
    bucket_exit = tmp_path / "bucket_exit.json"
    helicopter_gate = tmp_path / "helicopter_gate.json"
    pre_peak = tmp_path / "pre_peak.json"
    yes_exit = tmp_path / "yes_exit.json"
    printed_exit = tmp_path / "printed_exit.json"
    upper_gap = tmp_path / "upper_gap.json"
    upgrade = tmp_path / "upgrade.json"

    write_json(
        router,
        {
            "summary": {"cities": 2},
            "rows": [
                {"selected_strategy": "post_peak_upper_NO", "permission": "shadow"},
                {"selected_strategy": "printed_bucket_market_lag", "permission": "blocked"},
            ],
        },
    )
    write_json(
        promotion,
        {
            "rows": [
                {"class": "printed_bucket_market_lag", "promotion_verdict": "collect_more", "promotion_reason": "sample small"}
            ]
        },
    )
    write_json(pattern, {"rows": [{"pattern": "pre_peak_stall_upper_NO", "status": "active_collect_exits"}]})
    write_json(bucket_sim, {"summary": {"total_plans": 2}})
    write_json(
        bucket_exit,
        {
            "summary": {
                "performance_by_strategy": {
                    "bucket_flip_upper_NO": {"wins": 1, "losses_or_flat": 3, "paper_pnl_usd": -1.0}
                }
            }
        },
    )
    write_json(pre_peak, {"summary": {"promotion_verdict": "collect_more", "promotion_reason": "closed sample too small"}})
    write_json(helicopter_gate, {"summary": {}})
    write_json(yes_exit, {"summary": {}})
    write_json(printed_exit, {"summary": {}})
    write_json(upper_gap, {"gap_summary": {"needed_clean_closes": 2, "non_evidence_blockers": []}})
    write_json(upgrade, {"summary": {}})

    payload = build_payload(
        router_json=router,
        promotion_json=promotion,
        pattern_json=pattern,
        bucket_flip_sim_json=bucket_sim,
        bucket_flip_exit_json=bucket_exit,
        helicopter_promotion_gate_json=helicopter_gate,
        pre_peak_json=pre_peak,
        yes_lp_exit_json=yes_exit,
        printed_early_exit_json=printed_exit,
        upper_no_gap_json=upper_gap,
        city_upgrade_json=upgrade,
    )

    by_strategy = {row["strategy"]: row for row in payload["rows"]}
    assert by_strategy["post_peak_upper_NO"]["status"] == "active_dispatcher"
    assert by_strategy["printed_bucket_market_lag"]["status"] == "shadow"
    assert by_strategy["pre_peak_stall_upper_NO"]["status"] == "paper"
    assert by_strategy["bucket_flip_upper_NO"]["status"] == "research"
    assert by_strategy["neighbor_bucket_flip"]["status"] == "research"
    assert payload["real_polymarket_order_sent"] is False
    assert payload["live_flags_changed"] is False


def test_strategy_registry_marks_upper_no_live_ready_when_gap_closed(tmp_path: Path) -> None:
    empty = tmp_path / "empty.json"
    upper_gap = tmp_path / "upper_gap.json"
    write_json(empty, {"rows": [], "summary": {}})
    write_json(upper_gap, {"gap_summary": {"needed_clean_closes": 0, "non_evidence_blockers": []}})

    payload = build_payload(
        router_json=empty,
        promotion_json=empty,
        pattern_json=empty,
        bucket_flip_sim_json=empty,
        bucket_flip_exit_json=empty,
        helicopter_promotion_gate_json=empty,
        pre_peak_json=empty,
        yes_lp_exit_json=empty,
        printed_early_exit_json=empty,
        upper_no_gap_json=upper_gap,
        city_upgrade_json=empty,
    )

    by_strategy = {row["strategy"]: row for row in payload["rows"]}
    assert by_strategy["post_peak_upper_NO"]["status"] == "live_ready"
    assert by_strategy["post_peak_upper_NO"]["next_action"] == "prepare manual $1 review package; do not enable auto-live"


def test_strategy_registry_marks_helicopter_gate_as_paper_live_rehearsal(tmp_path: Path) -> None:
    empty = tmp_path / "empty.json"
    gate = tmp_path / "helicopter_gate.json"
    write_json(empty, {"rows": [], "summary": {}})
    write_json(
        gate,
        {
            "summary": {
                "ready_by_strategy": {
                    "printed_bucket_market_lag_v2": 8,
                    "yes_ladder_hot": 2,
                }
            }
        },
    )

    payload = build_payload(
        router_json=empty,
        promotion_json=empty,
        pattern_json=empty,
        bucket_flip_sim_json=empty,
        bucket_flip_exit_json=empty,
        helicopter_promotion_gate_json=gate,
        pre_peak_json=empty,
        yes_lp_exit_json=empty,
        printed_early_exit_json=empty,
        upper_no_gap_json=empty,
        city_upgrade_json=empty,
    )

    by_strategy = {row["strategy"]: row for row in payload["rows"]}
    assert by_strategy["printed_bucket_market_lag_v2"]["status"] == "paper_live_rehearsal"
    assert by_strategy["printed_bucket_market_lag_v2"]["paper_live_rehearsal_pairs"] == 8
    assert by_strategy["yes_ladder_hot"]["status"] == "paper_live_rehearsal"
    assert payload["summary"]["paper_live_rehearsal"] == 2
    assert payload["summary"]["paper_live_rehearsal_pairs"] == 10
