from __future__ import annotations

import json
from pathlib import Path

from forecast.herbie_risk_filter import money_side_context_from_risk, risk_context_for
from scripts.polymeteo_2_0_herbie_risk_filter import classify_risk
from scripts.polymeteo_2_0_no_avoid_replay import enrich_rows, no_tradeability, profit_for_no, summarize


def test_classify_risk_marks_no_candidate_when_yes_is_overpriced() -> None:
    risk = classify_risk(
        {
            "icao": "LTFM",
            "city": "Istanbul",
            "local_date": "2026-05-10",
            "bucket_c": 24,
            "market_label": "24",
            "market_probability": 0.72,
            "edge_pct": -18.0,
            "edge_status": "avoid_or_expensive",
            "warning_flags": "thin_tail_contract",
        },
        model_row={"disagreement_status": "major_disagreement"},
        bma_row={"bma_status": "observe_only_bias_gate", "bias_gate_status": "observe_only"},
    )

    assert risk is not None
    assert risk["action"] == "NO_candidate_shadow"
    assert risk["severity"] == "high"
    assert "переоценил YES" in risk["short_reason"]


def test_risk_context_prefers_target_bucket(tmp_path: Path) -> None:
    risk_json = tmp_path / "risk.json"
    risk_json.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "LTFM",
                        "local_date": "2026-05-10",
                        "bucket_c": 23,
                        "severity": "high",
                        "risk_score": 90,
                        "action": "NO_candidate_shadow",
                        "action_text": "смотреть NO/avoid",
                    },
                    {
                        "icao": "LTFM",
                        "local_date": "2026-05-10",
                        "bucket_c": 24,
                        "severity": "medium",
                        "risk_score": 50,
                        "action": "avoid_yes",
                        "action_text": "YES не усиливать",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    risk = risk_context_for("ltfm", "2026-05-10", target_bucket=24, risk_json=risk_json)

    assert risk is not None
    assert risk["bucket_c"] == 24
    assert risk["action"] == "avoid_yes"


def test_risk_context_ignores_stale_market_probability(tmp_path: Path) -> None:
    risk_json = tmp_path / "risk.json"
    risk_json.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "icao": "LTFM",
                        "local_date": "2026-05-10",
                        "bucket_c": 23,
                        "market_probability": 0.001,
                        "severity": "low",
                        "risk_score": 40,
                        "action": "avoid_yes",
                        "action_text": "YES не усиливать",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    risk = risk_context_for(
        "ltfm",
        "2026-05-10",
        target_bucket=23,
        current_market_probability=0.29,
        risk_json=risk_json,
    )

    assert risk is None


def test_money_side_context_turns_no_candidate_into_no_hint() -> None:
    context = money_side_context_from_risk(
        {
            "available": True,
            "action": "NO_candidate_shadow",
            "bucket_c": 24,
            "severity": "high",
            "short_reason": "рынок переоценил YES",
        }
    )

    assert context is not None
    assert context["side"] == "NO"
    assert context["bucket_c"] == 24


def test_no_avoid_replay_separates_no_candidate_from_avoid() -> None:
    rows = enrich_rows(
        [
            {
                "icao": "LTFM",
                "local_date": "2026-05-10",
                "bucket_c": 24,
                "action": "NO_candidate_shadow",
                "no_price": 0.40,
                "edge_pct": -20.0,
                "truth_finality": "confirmed",
                "yes_resolved": False,
            },
            {
                "icao": "ZSPD",
                "local_date": "2026-05-10",
                "bucket_c": 30,
                "action": "avoid_yes",
                "no_price": 0.01,
                "edge_pct": -8.0,
                "truth_finality": "confirmed",
                "yes_resolved": False,
            },
        ]
    )
    summary = summarize(rows)

    assert no_tradeability(rows[0]) == "tradable_no_shadow"
    assert profit_for_no(0.40, True) == 150.0
    assert summary["no_branch"]["wins"] == 1
    assert summary["avoid_branch"]["saved_yes_losses"] == 1
