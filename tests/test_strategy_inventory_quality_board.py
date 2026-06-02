from __future__ import annotations

import json
from pathlib import Path

from scripts import strategy_inventory_quality_board as siqb


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_strategy_inventory_promotes_forward_manual_candidate(tmp_path: Path) -> None:
    registry = tmp_path / "registry.json"
    watch = tmp_path / "watch.json"
    pre = tmp_path / "pre.json"
    survival = tmp_path / "survival.json"
    ladder = tmp_path / "ladder.json"
    action = tmp_path / "action.json"
    bridge = tmp_path / "bridge.json"
    quality = tmp_path / "quality.json"
    empty = tmp_path / "empty.json"
    write_json(
        registry,
        {"rows": [{"strategy": "printed_bucket_market_lag_v2", "status": "paper", "promotion_verdict": "collect_forward"}]},
    )
    write_json(watch, {"rows": [{"strategy": "printed_bucket_market_lag_v2", "outcome": "helicopter"}]})
    write_json(pre, {"rows": [{"strategy": "printed_bucket_market_lag_v2", "outcome": "proven_pre_helicopter"}]})
    write_json(survival, {"rows": [{"strategy": "printed_bucket_market_lag_v2", "quality_action": "forward_quality_candidate", "quality_score": 91, "icao": "KMIA"}]})
    write_json(ladder, {"rows": [{"strategy": "printed_bucket_market_lag_v2", "ladder": "manual_micro_ready"}]})
    write_json(action, {"rows": [{"strategy": "printed_bucket_market_lag_v2", "action": "manual_package_review"}]})
    write_json(bridge, {"rows": [{"strategy": "printed_bucket_market_lag_v2", "fresh_missing_quote_rows": 0, "legacy_missing_quote_rows": 0}]})
    write_json(quality, {"rows": []})
    write_json(empty, {"rows": []})

    payload = siqb.build_payload(
        registry_json=registry,
        watch_queue_json=watch,
        promotion_matrix_json=empty,
        pre_signal_json=pre,
        survival_json=survival,
        money_ladder_json=ladder,
        money_action_json=action,
        quote_bridge_json=bridge,
        strategy_quality_json=quality,
        printed_v2_json=empty,
    )

    row = next(row for row in payload["rows"] if row["strategy"] == "printed_bucket_market_lag_v2")
    assert row["strategy_quality_status"] == "manual_micro_candidate"
    assert row["proven_pre_helicopter"] == 1
    assert row["manual_micro_ready"] == 1
    assert payload["summary"]["money_allowed_by_this_report"] is False


def test_strategy_inventory_keeps_quote_gap_as_blocker(tmp_path: Path) -> None:
    registry = tmp_path / "registry.json"
    bridge = tmp_path / "bridge.json"
    empty = tmp_path / "empty.json"
    for path in [empty]:
        write_json(path, {"rows": []})
    write_json(registry, {"rows": [{"strategy": "yes_ladder_hot", "status": "research"}]})
    write_json(
        bridge,
        {
            "rows": [
                {
                    "strategy": "yes_ladder_hot",
                    "fresh_missing_quote_rows": 2,
                    "legacy_missing_quote_rows": 5,
                    "closed": 0,
                    "pending": 3,
                }
            ]
        },
    )

    payload = siqb.build_payload(
        registry_json=registry,
        watch_queue_json=empty,
        promotion_matrix_json=empty,
        pre_signal_json=empty,
        survival_json=empty,
        money_ladder_json=empty,
        money_action_json=empty,
        quote_bridge_json=bridge,
        strategy_quality_json=empty,
        printed_v2_json=empty,
    )

    row = next(row for row in payload["rows"] if row["strategy"] == "yes_ladder_hot")
    assert row["strategy_quality_status"] == "support_or_research"
    assert "fresh_quote_capture_gap" in row["blockers"]
    assert "legacy_quote_backfill_or_quarantine" in row["blockers"]
