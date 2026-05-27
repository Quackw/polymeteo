from __future__ import annotations

import json
from pathlib import Path

from scripts.post_peak_upper_no_next_case_check import build_payload, run_post_peak_upper_no_next_case_check


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def readiness_payload(*, closed: int = 7, wins: int = 7, losses: int = 0, allowed_rows: int = 0) -> dict:
    return {
        "mode": "post_peak_upper_NO_strict_readiness",
        "readiness_verdict": "blocked_from_manual_micro_live_review",
        "current_signal_status": "waiting_for_clean_current_signal",
        "hard_blockers": ["cap0.08_strict_fresh_closed_sample_too_small:7<8"],
        "summary": {
            "cap_0_08_strict_fresh_post_peak": {
                "closed": closed,
                "wins": wins,
                "losses_or_flat": losses,
                "pending": 0,
                "win_rate_closed": round(wins / closed, 4) if closed else None,
            }
        },
        "current_rows": [{} for _ in range(3)],
        "allowed_rows": [{} for _ in range(allowed_rows)],
    }


def test_next_case_check_reports_one_remaining_case(tmp_path: Path) -> None:
    readiness_json = tmp_path / "readiness.json"
    write_json(readiness_json, readiness_payload())

    payload = build_payload(readiness_json=readiness_json, generated_at_utc="2026-05-27T00:00:00+00:00")

    assert payload["remaining_clean_closed_cases"] == 1
    assert payload["next_action"] == "wait_for_clean_current_candidate"
    assert payload["current_cap0.08_strict_fresh"]["wins"] == 7
    assert payload["next_required_case"]["label"] == "post_peak_upper_NO"
    assert payload["next_required_case"]["entry_no_price_max"] == 0.08


def test_next_case_check_switches_to_review_package_when_sample_and_candidate_exist(tmp_path: Path) -> None:
    readiness_json = tmp_path / "readiness.json"
    payload = readiness_payload(closed=8, wins=8, losses=0, allowed_rows=1)
    payload["readiness_verdict"] = "ready_for_manual_micro_live_review_not_auto_live"
    payload["current_signal_status"] = "clean_current_candidate"
    payload["hard_blockers"] = []
    write_json(readiness_json, payload)

    result = build_payload(readiness_json=readiness_json)

    assert result["remaining_clean_closed_cases"] == 0
    assert result["has_clean_current_candidate"] is True
    assert result["next_action"] == "prepare_manual_micro_live_review_package"


def test_next_case_check_persists_json_and_md(tmp_path: Path) -> None:
    readiness_json = tmp_path / "readiness.json"
    output_json = tmp_path / "next.json"
    output_md = tmp_path / "next.md"
    write_json(readiness_json, readiness_payload())

    payload = run_post_peak_upper_no_next_case_check(
        readiness_json=readiness_json,
        output_json=output_json,
        output_md=output_md,
    )

    assert payload["mode"] == "post_peak_upper_NO_next_case_check"
    assert json.loads(output_json.read_text(encoding="utf-8"))["real_money_enabled"] is False
    assert "Required Next Case" in output_md.read_text(encoding="utf-8")
