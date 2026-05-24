from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_strategy_promotion_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def yes_row(strategy: str, icao: str, pnl: float = 1.0) -> dict:
    return {
        "strategy": strategy,
        "icao": icao,
        "city": icao,
        "exit_status": "target_hit" if pnl > 0 else "stop_hit",
        "is_closed": True,
        "paper_pnl_usd": pnl,
    }


def test_strategy_promotion_marks_strong_yes_ladder_eligible(tmp_path: Path) -> None:
    yes_exit = tmp_path / "yes_exit.json"
    pre_peak = tmp_path / "pre_peak.json"
    rows = [
        yes_row("yes_lp_ladder_hot_repricing", "EGLC", 1),
        yes_row("yes_lp_ladder_hot_repricing", "EHAM", 1),
        yes_row("yes_lp_ladder_hot_repricing", "LFPB", 1),
        yes_row("yes_lp_ladder_hot_repricing", "EDDM", 1),
        yes_row("yes_lp_ladder_hot_repricing", "EPWA", 1),
        yes_row("yes_lp_ladder_hot_repricing", "LEMD", 1),
        yes_row("yes_lp_ladder_hot_repricing", "LIMC", 1),
        yes_row("yes_lp_ladder_hot_repricing", "EFHK", -1),
    ]
    write_json(yes_exit, {"rows": rows})
    write_json(pre_peak, {"summary": {"promotion_verdict": "collect_more", "promotion_reason": "sample small"}})

    payload = build_payload(
        yes_lp_exit_json=yes_exit,
        pre_peak_promotion_json=pre_peak,
        generated_at_utc="2026-05-24T14:00:00+00:00",
    )

    by_class = {row["class"]: row for row in payload["rows"]}
    assert by_class["yes_ladder_hot"]["promotion_verdict"] == "eligible_for_operator_live_review"
    assert by_class["yes_ladder_hot"]["win_rate_closed"] == 0.875
    assert payload["summary"]["eligible_for_operator_live_review"] == 1


def test_strategy_promotion_blocks_missing_quote_heavy_sample(tmp_path: Path) -> None:
    yes_exit = tmp_path / "yes_exit.json"
    pre_peak = tmp_path / "pre_peak.json"
    rows = [
        {
            "strategy": "yes_lp_confirmed_bucket_repricing",
            "icao": f"E{i}",
            "exit_status": "pending_timeout_quote_missing",
            "is_closed": False,
        }
        for i in range(6)
    ]
    rows.extend(yes_row("yes_lp_confirmed_bucket_repricing", f"W{i}", 1) for i in range(4))
    write_json(yes_exit, {"rows": rows})
    write_json(pre_peak, {"summary": {"promotion_verdict": "collect_more"}})

    payload = build_payload(yes_lp_exit_json=yes_exit, pre_peak_promotion_json=pre_peak)

    by_class = {row["class"]: row for row in payload["rows"]}
    assert by_class["confirmed_bucket_lag"]["promotion_verdict"] == "collect_quote_coverage"
    assert "missing quote ratio too high" in by_class["confirmed_bucket_lag"]["promotion_reason"]


def test_strategy_promotion_carries_pre_peak_verdict(tmp_path: Path) -> None:
    yes_exit = tmp_path / "yes_exit.json"
    pre_peak = tmp_path / "pre_peak.json"
    write_json(yes_exit, {"rows": []})
    write_json(
        pre_peak,
        {
            "summary": {
                "rows": 8,
                "closed": 8,
                "wins": 7,
                "losses": 1,
                "pending": 0,
                "city_count": 6,
                "win_rate": 0.875,
                "promotion_verdict": "eligible_for_operator_live_review",
                "promotion_reason": "sample and win rate support a manual promotion discussion",
            }
        },
    )

    payload = build_payload(yes_lp_exit_json=yes_exit, pre_peak_promotion_json=pre_peak)

    by_class = {row["class"]: row for row in payload["rows"]}
    assert by_class["pre_peak_stall_upper_NO"]["promotion_verdict"] == "eligible_for_operator_live_review"
