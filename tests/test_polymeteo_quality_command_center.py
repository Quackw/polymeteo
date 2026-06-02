from __future__ import annotations

import json
from pathlib import Path

from scripts import polymeteo_quality_command_center as qcc


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_quality_command_center_builds_four_layer_tasks(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.json"
    pre = tmp_path / "pre.json"
    forward = tmp_path / "forward.json"
    registry = tmp_path / "registry.json"
    promotion = tmp_path / "promotion.json"
    money = tmp_path / "money.json"
    city = tmp_path / "city.json"

    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "city": "Cape Town",
                    "repair_status": "still_blocked",
                    "repair_lane": "weak_runtime_source_repair",
                    "priority": "P1",
                    "sample_blockers": ["runtime_grade_not_AB"],
                }
            ]
        },
    )
    write_json(pre, {"rows": [{"icao": "RKSI", "strategy": "printed_bucket_market_lag_v2", "side": "YES", "bucket_c": 27, "score": 85, "verdict": "pre_helicopter_watch"}]})
    write_json(forward, {"rows": []})
    write_json(registry, {"rows": [{"family": "yes_lag", "status": "paper_live_rehearsal"}]})
    write_json(promotion, {"rows": [{"class": "printed_bucket_market_lag_v2", "promotion_verdict": "collect_quote_coverage", "closed": 3}]})
    write_json(
        money,
        {
            "rows": [
                {
                    "action": "manual_package_review",
                    "icao": "NZWN",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket": 20,
                    "score": 100,
                    "entry_reference": 0.105,
                    "paper_pnl_usd": 15.0,
                }
            ]
        },
    )
    write_json(city, {"rows": [{"icao": "NZWN", "money_status": "manual_micro_ready"}]})

    monkeypatch.setattr(qcc, "SOURCE_PROGRESS_JSON", source)
    monkeypatch.setattr(qcc, "PRE_HELICOPTER_JSON", pre)
    monkeypatch.setattr(qcc, "FORWARD_JSON", forward)
    monkeypatch.setattr(qcc, "STRATEGY_REGISTRY_JSON", registry)
    monkeypatch.setattr(qcc, "STRATEGY_PROMOTION_JSON", promotion)
    monkeypatch.setattr(qcc, "MONEY_ACTION_JSON", money)
    monkeypatch.setattr(qcc, "CITY_MONEY_JSON", city)

    payload = qcc.build_payload(generated_at_utc="2026-06-02T00:00:00+00:00")

    assert payload["summary"]["source_still_blocked"] == 1
    assert payload["summary"]["pre_helicopter_watch"] == 1
    assert payload["summary"]["strategy_paper_live_rehearsal"] == 1
    assert payload["summary"]["money_manual_package_review"] == 1
    assert {row["layer"] for row in payload["quality_tasks"]} == {"source", "signal", "strategy", "money"}
    assert payload["money_quality"]["top_money_pairs"][0]["icao"] == "NZWN"
