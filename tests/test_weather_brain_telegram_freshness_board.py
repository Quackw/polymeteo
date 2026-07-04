import json
from pathlib import Path

from scripts import weather_brain_telegram_freshness_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def build(tmp_path: Path, *, preflip=None, watcher=None, strict_watcher=None, gate=None, inventory=None) -> dict:
    preflip_p = tmp_path / "preflip.json"
    watcher_p = tmp_path / "watcher.json"
    strict_watcher_p = tmp_path / "strict_watcher.json"
    gate_p = tmp_path / "gate.json"
    inventory_p = tmp_path / "inventory.json"
    write_json(preflip_p, preflip or {})
    write_json(watcher_p, watcher or {})
    write_json(strict_watcher_p, strict_watcher or {})
    write_json(gate_p, gate or {})
    write_json(inventory_p, inventory or {})
    return board.build_payload(
        preflip_json=preflip_p,
        watcher_json=watcher_p,
        strict_watcher_json=strict_watcher_p,
        gate_audit_json=gate_p,
        inventory_json=inventory_p,
        generated_at_utc="2026-06-07T10:00:00+00:00",
    )


def test_freshness_board_stays_clean_when_chain_is_in_sync(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip={
            "generated_at_utc": "2026-06-07T09:50:00+00:00",
            "summary": {"telegram_alert_candidates": 1, "review_alert_candidates": 2},
        },
        watcher={
            "generated_at_utc": "2026-06-07T09:51:00+00:00",
            "summary": {"alert_candidates": 1, "alerts_selected": 1, "alerts_sent": 1},
        },
        strict_watcher={
            "generated_at_utc": "2026-06-07T09:51:30+00:00",
            "summary": {"alert_candidates": 0, "alerts_enabled": True, "alerts_selected": 0, "alerts_sent": 0},
        },
        gate={
            "generated_at_utc": "2026-06-07T09:52:00+00:00",
            "summary": {"telegram_candidates": 1, "review_candidates": 2},
        },
        inventory={
            "generated_at_utc": "2026-06-07T09:53:00+00:00",
            "summary": {"signal_system_status": "ready_with_signal"},
        },
    )

    assert payload["summary"]["active_p0"] == 0
    assert payload["summary"]["active_p1"] == 0
    assert payload["summary"]["telegram_alert_candidates"] == 1
    assert payload["summary"]["review_alert_candidates"] == 2
    assert payload["summary"]["watcher_alert_candidates"] == 1
    assert payload["summary"]["strict_watcher_alert_candidates"] == 0
    assert payload["summary"]["strict_watcher_alerts_enabled"] is True
    assert payload["summary"]["strict_watcher_alerts_selected"] == 0
    assert payload["summary"]["strict_watcher_alerts_sent"] == 0


def test_freshness_board_flags_stale_and_mismatch_chain(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip={
            "generated_at_utc": "2026-06-07T09:50:00+00:00",
            "summary": {"telegram_alert_candidates": 2, "review_alert_candidates": 1},
        },
        watcher={
            "generated_at_utc": "2026-06-07T09:45:00+00:00",
            "summary": {"alert_candidates": 1, "alerts_selected": 0, "alerts_sent": 0},
        },
        strict_watcher={
            "generated_at_utc": "2026-06-07T09:46:00+00:00",
            "summary": {"alert_candidates": 1, "alerts_enabled": True, "alerts_selected": 2, "alerts_sent": 1},
        },
        gate={
            "generated_at_utc": "2026-06-07T06:00:00+00:00",
            "summary": {"telegram_candidates": 2, "review_candidates": 0},
        },
        inventory={
            "generated_at_utc": "2026-06-07T09:54:00+00:00",
            "summary": {"signal_system_status": "blocked_missing_telegram_credentials"},
        },
    )

    codes = {issue["issue_code"] for issue in payload["issues"]}
    assert payload["summary"]["active_p0"] == 1
    assert payload["summary"]["active_p1"] >= 1
    assert "preflip_watcher_candidate_mismatch" in codes
    assert "review_candidate_mismatch" in codes
    assert "stale_artifact:gate_audit" in codes
    assert "inventory_blocked_with_candidates" in codes
    assert "strict_watcher_selected_exceeds_candidates" in codes
    assert "strict_watcher_sent_alerts" in codes
