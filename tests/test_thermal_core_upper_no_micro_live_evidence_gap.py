from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_upper_no_micro_live_evidence_gap import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def row(order_key: str, price: float, pnl: float, status: str = "target_hit", closed: bool = True) -> dict:
    return {
        "strategy": "upper_bucket_NO_lag_early",
        "thermal_core_label": "post_peak_upper_NO",
        "icao": "KSEA",
        "city": "Seattle",
        "local_date": "2026-05-28",
        "side": "NO",
        "entry_price": price,
        "exit_status": status,
        "is_closed": closed,
        "paper_pnl_usd": pnl,
        "order_key": order_key,
        "timestamp_utc": "2026-05-28T20:00:00+00:00",
        "deadline_utc": "2026-05-28T22:00:00+00:00",
        "exit_timestamp_utc": "2026-05-28T20:30:00+00:00" if closed else None,
        "quote_found": True,
        "quote_sequence_count": 3,
        "quote_snapshot_age_min": 0.0,
    }


def test_evidence_gap_requires_eight_clean_strict_cap_closes(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    review_json = tmp_path / "review.json"
    rows = [row(f"clean-{idx}", 0.04, 1.0) for idx in range(6)]
    rows.append(row("pending", 0.05, 0.0, "pending", closed=False))
    rows.append(row("positive-stop", 0.03, 0.5, "stop_hit"))
    write_json(exit_json, {"rows": rows})
    write_json(review_json, {"review_verdict": "blocked_from_micro_live_review", "hard_blockers": []})

    payload = build_payload(
        exit_monitor_json=exit_json,
        review_package_json=review_json,
        generated_at_utc="2026-05-28T12:00:00+00:00",
    )

    assert payload["status"] == "needs_more_evidence_or_gate_repair"
    assert payload["gap_summary"]["clean_strict_cap_closed"] == 6
    assert payload["gap_summary"]["clean_strict_cap_wins"] == 6
    assert payload["gap_summary"]["needed_clean_closes"] == 2
    assert payload["gap_summary"]["clean_strict_cap_pending"] == 1
    assert payload["gap_summary"]["excluded_reason_counts"]["stop_hit_positive_pnl"] == 1


def test_evidence_gap_marks_ready_manual_only_when_clean_and_unblocked(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    review_json = tmp_path / "review.json"
    rows = [row(f"clean-{idx}", 0.04, 1.0) for idx in range(8)]
    write_json(exit_json, {"rows": rows})
    write_json(review_json, {"review_verdict": "ready_for_manual_micro_live_review_not_auto_live", "hard_blockers": []})

    payload = build_payload(exit_monitor_json=exit_json, review_package_json=review_json)

    assert payload["status"] == "ready_manual_only"
    assert payload["gap_summary"]["clean_strict_cap_closed"] == 8
    assert payload["real_money_enabled"] is False
    assert payload["real_polymarket_order_sent"] is False


def test_evidence_gap_keeps_gate_blockers_separate_from_evidence(tmp_path: Path) -> None:
    exit_json = tmp_path / "exit.json"
    review_json = tmp_path / "review.json"
    rows = [row(f"clean-{idx}", 0.04, 1.0) for idx in range(8)]
    write_json(exit_json, {"rows": rows})
    write_json(
        review_json,
        {
            "review_verdict": "blocked_from_micro_live_review",
            "hard_blockers": ["current_actionable_gate_blocked:KSEA:missing_model_spread"],
        },
    )

    payload = build_payload(exit_monitor_json=exit_json, review_package_json=review_json)

    assert payload["status"] == "needs_more_evidence_or_gate_repair"
    assert payload["gap_summary"]["needed_clean_closes"] == 0
    assert payload["gap_summary"]["non_evidence_blockers"] == [
        "current_actionable_gate_blocked:KSEA:missing_model_spread"
    ]
