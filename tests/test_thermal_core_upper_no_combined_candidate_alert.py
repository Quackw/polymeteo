from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_upper_no_combined_candidate_alert import build_payload, run_thermal_core_upper_no_combined_candidate_alert


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def combined_payload(ready: bool = True) -> dict:
    return {
        "manual_micro_live_ready": ready,
        "combined_strict_summary": {"wins": 8, "losses_or_flat": 0},
    }


def candidate(**kwargs) -> dict:
    row = {
        "city": "Paris",
        "icao": "LFPB",
        "local_date": "2026-05-27",
        "thermal_core_label": "post_peak_upper_NO",
        "side": "NO",
        "bucket_c": 31,
        "candidate_no_price": 0.07,
        "thermal_core_actual_temp_age_min": 7.0,
        "no_auto_execution": True,
        "reason": "strict combined candidate",
        "polymarket_url": "https://polymarket.com/event/paris",
    }
    row.update(kwargs)
    return row


def test_sends_manual_candidate_when_combined_ready_and_current(tmp_path: Path) -> None:
    combined = tmp_path / "combined.json"
    early = tmp_path / "early.json"
    state = tmp_path / "state.json"
    sent: list[str] = []
    write_json(combined, combined_payload())
    write_json(early, {"generated_at_utc": "2026-05-27T12:00:00+00:00", "rows": [candidate()]})

    payload = build_payload(
        combined_audit_json=combined,
        early_executor_json=early,
        state_json=state,
        generated_at_utc="2026-05-27T12:05:00+00:00",
        telegram_notifier=lambda message: sent.append(message) or {"ok": True},
    )

    assert payload["summary"]["actionable_candidates"] == 1
    assert payload["summary"]["alerts_sent"] == 1
    assert payload["real_money_order_sent"] is False
    assert payload["micro_live_enabled"] is False
    assert "ручной micro-live кандидат" in sent[0]
    assert "Авто-торговля не включалась" in sent[0]


def test_does_not_alert_when_candidate_artifact_is_stale(tmp_path: Path) -> None:
    combined = tmp_path / "combined.json"
    early = tmp_path / "early.json"
    state = tmp_path / "state.json"
    write_json(combined, combined_payload())
    write_json(early, {"generated_at_utc": "2026-05-27T08:00:00+00:00", "rows": [candidate()]})

    payload = build_payload(
        combined_audit_json=combined,
        early_executor_json=early,
        state_json=state,
        generated_at_utc="2026-05-27T12:00:00+00:00",
        telegram_notifier=lambda message: {"ok": True},
    )

    assert payload["summary"]["actionable_candidates"] == 0
    assert payload["summary"]["alerts_sent"] == 0
    assert "artifact_stale" in payload["candidate_rows"][0]["blockers"][0]


def test_does_not_alert_below_tick_or_above_cap(tmp_path: Path) -> None:
    combined = tmp_path / "combined.json"
    early = tmp_path / "early.json"
    state = tmp_path / "state.json"
    write_json(combined, combined_payload())
    write_json(
        early,
        {
            "generated_at_utc": "2026-05-27T12:00:00+00:00",
            "rows": [candidate(candidate_no_price=0.001), candidate(icao="LEMD", candidate_no_price=0.081)],
        },
    )

    payload = build_payload(
        combined_audit_json=combined,
        early_executor_json=early,
        state_json=state,
        generated_at_utc="2026-05-27T12:05:00+00:00",
        telegram_notifier=lambda message: {"ok": True},
    )

    assert payload["summary"]["actionable_candidates"] == 0
    blockers = [blocker for row in payload["candidate_rows"] for blocker in row["blockers"]]
    assert any(blocker.startswith("price_below_tick") for blocker in blockers)
    assert any(blocker.startswith("price_above_strict_cap") for blocker in blockers)


def test_deduplicates_already_notified_candidate(tmp_path: Path) -> None:
    combined = tmp_path / "combined.json"
    early = tmp_path / "early.json"
    state = tmp_path / "state.json"
    sent: list[str] = []
    write_json(combined, combined_payload())
    write_json(early, {"generated_at_utc": "2026-05-27T12:00:00+00:00", "rows": [candidate()]})

    build_payload(
        combined_audit_json=combined,
        early_executor_json=early,
        state_json=state,
        generated_at_utc="2026-05-27T12:05:00+00:00",
        telegram_notifier=lambda message: sent.append(message) or {"ok": True},
    )
    second = build_payload(
        combined_audit_json=combined,
        early_executor_json=early,
        state_json=state,
        generated_at_utc="2026-05-27T12:10:00+00:00",
        telegram_notifier=lambda message: sent.append(message) or {"ok": True},
    )

    assert second["summary"]["alerts_sent"] == 0
    assert second["selected_rows"][0]["telegram_notification"]["status"] == "already_notified"
    assert len(sent) == 1


def test_persists_report_outputs(tmp_path: Path) -> None:
    combined = tmp_path / "combined.json"
    early = tmp_path / "early.json"
    state = tmp_path / "state.json"
    output_json = tmp_path / "alert.json"
    output_md = tmp_path / "alert.md"
    write_json(combined, combined_payload())
    write_json(early, {"generated_at_utc": "2026-05-27T12:00:00+00:00", "rows": [candidate()]})

    payload = run_thermal_core_upper_no_combined_candidate_alert(
        combined_audit_json=combined,
        early_executor_json=early,
        state_json=state,
        output_json=output_json,
        output_md=output_md,
        telegram_notifier=lambda message: {"ok": True},
    )

    assert payload["mode"] == "thermal_core_upper_no_combined_candidate_alert"
    assert json.loads(output_json.read_text(encoding="utf-8"))["read_only"] is True
    assert "Combined Upper NO Candidate Alert" in output_md.read_text(encoding="utf-8")
