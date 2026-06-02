from __future__ import annotations

import json
from pathlib import Path

from scripts import printed_bucket_market_lag_v2_noise_filter_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def target_row(icao: str, **overrides: object) -> dict:
    row = {
        "icao": icao,
        "city": "Test City",
        "strategy": "printed_bucket_market_lag_v2",
        "side": "YES",
    }
    row.update(overrides)
    return row


def build(
    tmp_path: Path,
    *,
    survival_rows: list[dict],
    ladder_rows: list[dict] | None = None,
    pre_rows: list[dict] | None = None,
    action_rows: list[dict] | None = None,
    audit_rows: list[dict] | None = None,
) -> dict:
    survival = tmp_path / "survival.json"
    ladder = tmp_path / "ladder.json"
    pre = tmp_path / "pre.json"
    action = tmp_path / "action.json"
    audit = tmp_path / "audit.json"
    write_json(survival, {"rows": survival_rows})
    write_json(ladder, {"rows": ladder_rows or []})
    write_json(pre, {"rows": pre_rows or []})
    write_json(action, {"rows": action_rows or []})
    write_json(audit, {"rows": audit_rows or []})
    return board.build_payload(
        survival_json=survival,
        money_ladder_json=ladder,
        pre_helicopter_json=pre,
        money_action_json=action,
        printed_audit_json=audit,
        generated_at_utc="2026-06-02T00:00:00+00:00",
    )


def test_noise_filter_allows_current_forward_candidate(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        survival_rows=[
            target_row("RCSS", source_grade="B", resolved=2, helicopters=1, forward_clean=1, died=0, survival_rate=1.0, dead_rate=0.0),
        ],
        ladder_rows=[target_row("RCSS", ladder="manual_micro_ready")],
        pre_rows=[target_row("RCSS", verdict="pre_helicopter_rehearsal_candidate", priority="urgent", score=91)],
    )

    row = payload["rows"][0]
    assert row["noise_filter_status"] == "candidate_filter_allowlist"
    assert row["current_pre_signal"] is True
    assert payload["summary"]["allowlist_icaos"] == ["RCSS"]
    assert payload["summary"]["money_allowed_by_this_report"] is False


def test_noise_filter_tightens_dead_heavy_city(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        survival_rows=[
            target_row("EPWA", source_grade="B", resolved=5, helicopters=1, forward_clean=0, died=4, survival_rate=0.2, dead_rate=0.8),
        ],
    )

    row = payload["rows"][0]
    assert row["noise_filter_status"] == "tighten_or_deprioritize"
    assert "too_many_dead_signals" in row["noise_filter_blockers"]
    assert payload["summary"]["tighten_icaos"] == ["EPWA"]


def test_noise_filter_keeps_noisy_manual_ready_in_review(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        survival_rows=[
            target_row("ZUUU", source_grade="B", resolved=7, helicopters=4, forward_clean=0, died=3, survival_rate=0.5714, dead_rate=0.4286),
        ],
        ladder_rows=[target_row("ZUUU", ladder="manual_micro_ready")],
    )

    row = payload["rows"][0]
    assert row["noise_filter_status"] == "manual_review_with_noise"
    assert "missing_current_or_proven_forward_signal" in row["noise_filter_blockers"]
    assert payload["summary"]["manual_review_with_noise_icaos"] == ["ZUUU"]
