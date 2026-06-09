from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_soft_support_control_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def paper_row(
    *,
    icao: str = "CYYZ",
    strategy: str = "pre_peak_stall_upper_NO",
    permission: str = "paper_sim_weather_supported_soft",
    outcome: str = "paper_pending_truth",
    pnl: float | None = None,
    soft_reason: str = "watch_only_uncertain_gate:runner_visible_but_brain_uncertain",
) -> dict:
    return {
        "icao": icao,
        "strategy": strategy,
        "paper_permission": permission,
        "paper_outcome": outcome,
        "paper_pnl_usd": pnl,
        "paper_soft_reason": soft_reason,
    }


def build(tmp_path: Path, *, paper_rows: list[dict], source_summary: dict | None = None, source_rows: list[dict] | None = None) -> dict:
    paper = tmp_path / "paper.json"
    source = tmp_path / "source.json"
    write_json(paper, {"summary": {}, "rows": paper_rows})
    write_json(source, {"summary": source_summary or {}, "rows": source_rows or []})
    return board.build_payload(
        paper_json=paper,
        source_drilldown_json=source,
        generated_at_utc="2026-06-07T12:00:00+00:00",
    )


def test_soft_support_waits_for_more_closes(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(outcome="paper_pending_truth"),
            paper_row(icao="KBKF", outcome="paper_pending_truth"),
        ],
    )

    summary = payload["summary"]
    assert summary["stage"] == "collecting_soft_support_closes"
    assert summary["soft_support_verdict"] == "wait_more_soft_support_closes"
    assert summary["soft_supported_rows_raw"] == 2
    assert summary["soft_supported_rows"] == 2
    assert summary["source_quarantined_soft_rows"] == 0
    assert summary["source_quarantined_soft_icaos"] == []
    assert summary["soft_supported_closed_rows"] == 0
    assert summary["soft_closed_rows"] == 0
    assert summary["soft_pending_truth_rows"] == 2
    assert summary["soft_pnl_usd"] == 0
    assert summary["rows_to_10"] == 10
    assert summary["rows_to_25"] == 25
    assert summary["rows_to_40"] == 40
    assert summary["promotion_not_tg_live"] is True
    assert summary["by_soft_class_decision"] == {"collect_more_before_class_judgment": 1}
    assert summary["soft_class_next_unlocks"] == [
        {
            "soft_class": "watch_only_uncertain_gate:runner_visible_but_brain_uncertain",
            "closed_rows": 0,
            "rows_to_10": 10,
            "rows_to_25": 25,
            "rows_to_40": 40,
            "decision": "collect_more_before_class_judgment",
            "promotion_target": "strict_review_only",
            "promotion_not_tg_live": True,
        }
    ]


def test_soft_support_validation_window_can_look_promising(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="CYYZ", outcome="paper_win", pnl=1.0) for _ in range(4)]
    rows += [paper_row(icao="KBKF", outcome="paper_win", pnl=1.0) for _ in range(3)]
    rows += [paper_row(icao="KDEN", outcome="paper_win", pnl=1.0) for _ in range(1)]
    rows += [paper_row(icao="KSEA", outcome="paper_loss", pnl=-1.0) for _ in range(2)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "soft_validation_window"
    assert summary["soft_support_verdict"] == "soft_lane_promising"
    assert summary["soft_supported_closed_rows"] == 10
    assert summary["soft_closed_rows"] == 10
    assert summary["soft_supported_pnl_usd"] == 6.0
    assert summary["soft_pnl_usd"] == 6.0
    assert summary["soft_supported_win_rate"] == 0.8
    assert summary["soft_win_rate"] == 0.8
    assert summary["rows_to_10"] == 0
    assert summary["rows_to_25"] == 15
    assert summary["rows_to_40"] == 30


def test_soft_support_edge_window_can_fail_on_city_concentration(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="CYYZ", outcome="paper_win", pnl=1.0) for _ in range(20)]
    rows += [paper_row(icao="KBKF", outcome="paper_win", pnl=1.0) for _ in range(3)]
    rows += [paper_row(icao="KDEN", outcome="paper_loss", pnl=-1.0) for _ in range(2)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "soft_edge_window"
    assert summary["soft_support_verdict"] == "soft_lane_edge_weak"
    assert summary["soft_supported_closed_rows"] == 25
    assert summary["top_icao"] == "CYYZ"
    assert summary["top_icao_share"] == 0.8
    assert summary["rows_to_10"] == 0
    assert summary["rows_to_25"] == 0
    assert summary["rows_to_40"] == 15


def test_soft_support_edge_window_can_pass_but_still_waits_for_40(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="CYYZ", outcome="paper_win", pnl=1.0) for _ in range(10)]
    rows += [paper_row(icao="KBKF", outcome="paper_win", pnl=1.0) for _ in range(7)]
    rows += [paper_row(icao="KDEN", outcome="paper_win", pnl=1.0) for _ in range(5)]
    rows += [paper_row(icao="KSEA", outcome="paper_loss", pnl=-1.0) for _ in range(3)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "soft_edge_window"
    assert summary["soft_support_verdict"] == "soft_lane_edge_pass_so_far"
    assert summary["soft_supported_closed_rows"] == 25
    assert summary["promotion_target"] == "strict_review_only"
    assert summary["promotion_not_tg_live"] is True
    assert summary["rows_to_40"] == 15
    assert "40-row strict-review gate" in summary["next_action"]


def test_soft_support_promotion_window_can_become_strict_review_candidate_only(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="CYYZ", outcome="paper_win", pnl=1.0) for _ in range(20)]
    rows += [paper_row(icao="KBKF", outcome="paper_win", pnl=1.0) for _ in range(10)]
    rows += [paper_row(icao="KDEN", outcome="paper_win", pnl=1.0) for _ in range(5)]
    rows += [paper_row(icao="KSEA", outcome="paper_loss", pnl=-1.0) for _ in range(5)]

    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "soft_promotion_window"
    assert summary["soft_support_verdict"] == "soft_lane_candidate_for_strict_review"
    assert summary["soft_supported_closed_rows"] == 40
    assert summary["top_icao_share"] == 0.5
    assert summary["promotion_target"] == "strict_review_only"
    assert summary["promotion_not_tg_live"] is True
    assert summary["rows_to_10"] == 0
    assert summary["rows_to_25"] == 0
    assert summary["rows_to_40"] == 0
    assert payload["soft_classes"][0]["decision"] == "strict_review_candidate_only"
    assert payload["soft_classes"][0]["promotion_target"] == "strict_review_only"
    assert payload["soft_classes"][0]["promotion_not_tg_live"] is True


def test_soft_support_quarantines_source_blocked_soft_rows(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(icao="CYYZ", outcome="paper_pending_truth"),
            paper_row(icao="EFHK", outcome="paper_win", pnl=2.4),
        ],
        source_summary={"hard_source_repair_icaos": ["CYYZ"]},
        source_rows=[
            {
                "icao": "CYYZ",
                "source_hard_repair_required": True,
                "source_alert_scope": "active_lane_source_blocker",
            }
        ],
    )

    summary = payload["summary"]
    assert summary["soft_supported_rows_raw"] == 2
    assert summary["soft_supported_rows"] == 1
    assert summary["source_quarantined_soft_rows"] == 1
    assert summary["source_quarantined_soft_icaos"] == ["CYYZ"]
    assert summary["soft_supported_closed_rows"] == 1
    assert summary["soft_supported_pending_truth_rows"] == 0
    assert summary["rows_to_10"] == 9
    assert payload["source_paths"]["source_drilldown_json"].endswith("source.json")
