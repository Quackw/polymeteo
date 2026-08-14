import json
from pathlib import Path

from scripts import telegram_alert_inventory_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_inventory_marks_fresh_candidate_blocked_by_outbound(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(board, "ANALYSIS_DIR", tmp_path)
    monkeypatch.setattr(
        board, "ACTIVE_AUTO_TELEGRAM_SURFACES", {"weather_brain_pre_flip_telegram"}
    )
    monkeypatch.setattr(
        board,
        "SURFACES",
        (
            board.Surface(
                name="weather_brain_pre_flip_telegram",
                category="telegram_watcher",
                artifact="weather_brain_pre_flip_telegram_watcher.json",
                candidate_key="alert_candidates",
                selected_key="alerts_selected",
                sent_key="alerts_sent",
                failed_key="alerts_failed",
                enabled_key="alerts_enabled",
            ),
        ),
    )
    monkeypatch.setattr(
        board,
        "telegram_gate_status",
        lambda: {
            "project_alerts_enabled": True,
            "telegram_outbound_enabled": False,
            "telegram_listener_enabled": False,
            "telegram_ready": False,
            "telegram_route": None,
            "missing_credentials": ["TELEGRAM_BOT_TOKEN"],
        },
    )
    write_json(
        tmp_path / "weather_brain_pre_flip_telegram_watcher.json",
        {
            "generated_at_utc": "2026-06-04T12:00:00+00:00",
            "summary": {
                "alert_candidates": 1,
                "alerts_enabled": False,
                "alerts_selected": 0,
                "alerts_sent": 0,
                "alerts_failed": 0,
                "telegram_outbound_enabled": False,
                "telegram_ready": False,
            },
        },
    )

    payload = board.build_payload(generated_at_utc="2026-06-04T12:05:00+00:00")
    row = payload["rows"][0]

    assert row["freshness"] == "fresh"
    assert row["candidates"] == 1
    assert row["effective_enabled"] is False
    assert row["blocked_reason"] == "global_telegram_outbound_disabled"
    assert payload["summary"]["candidates"] == 1
    assert payload["summary"]["fresh_candidates"] == 1
    assert payload["summary"]["fresh_sent"] == 0
    assert payload["summary"]["signal_system_status"] == "blocked_missing_telegram_credentials"
    assert payload["summary"]["new_signal_candidates"] == 1
    assert payload["summary"]["new_signal_raw_candidates"] == 1
    assert payload["summary"]["new_signal_deduped"] == 0


def test_inventory_reports_ready_no_signal_for_new_signal_surface(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(board, "ANALYSIS_DIR", tmp_path)
    monkeypatch.setattr(
        board, "ACTIVE_AUTO_TELEGRAM_SURFACES", {"weather_brain_pre_flip_telegram"}
    )
    monkeypatch.setattr(
        board,
        "SURFACES",
        (
            board.Surface(
                name="weather_brain_pre_flip_telegram",
                category="telegram_watcher",
                artifact="weather_brain_pre_flip_telegram_watcher.json",
                candidate_key="alert_candidates",
                selected_key="alerts_selected",
                sent_key="alerts_sent",
                failed_key="alerts_failed",
                enabled_key="alerts_enabled",
            ),
        ),
    )
    monkeypatch.setattr(
        board,
        "telegram_gate_status",
        lambda: {
            "project_alerts_enabled": True,
            "telegram_outbound_enabled": True,
            "telegram_listener_enabled": False,
            "telegram_ready": True,
            "telegram_route": "default",
            "missing_credentials": [],
        },
    )
    write_json(
        tmp_path / "weather_brain_pre_flip_telegram_watcher.json",
        {
            "generated_at_utc": "2026-06-04T12:00:00+00:00",
            "summary": {
                "alert_candidates": 0,
                "alerts_enabled": True,
                "alerts_selected": 0,
                "alerts_sent": 0,
                "alerts_failed": 0,
            },
        },
    )

    payload = board.build_payload(generated_at_utc="2026-06-04T12:05:00+00:00")

    assert payload["summary"]["signal_system_status"] == "ready_no_signal"
    assert payload["summary"]["active_auto_surfaces"] == ["weather_brain_pre_flip_telegram"]
    assert payload["summary"]["new_signal_candidates"] == 0
    assert payload["summary"]["new_signal_raw_candidates"] == 0
    assert payload["summary"]["new_signal_deduped"] == 0


def test_inventory_marks_deduped_signal_as_already_sent(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(board, "ANALYSIS_DIR", tmp_path)
    monkeypatch.setattr(
        board, "ACTIVE_AUTO_TELEGRAM_SURFACES", {"weather_brain_pre_flip_telegram"}
    )
    monkeypatch.setattr(
        board,
        "SURFACES",
        (
            board.Surface(
                name="weather_brain_pre_flip_telegram",
                category="telegram_watcher",
                artifact="weather_brain_pre_flip_telegram_watcher.json",
                candidate_key="alert_candidates",
                selected_key="alerts_selected",
                sent_key="alerts_sent",
                failed_key="alerts_failed",
                enabled_key="alerts_enabled",
            ),
        ),
    )
    monkeypatch.setattr(
        board,
        "telegram_gate_status",
        lambda: {
            "project_alerts_enabled": True,
            "telegram_outbound_enabled": True,
            "telegram_listener_enabled": False,
            "telegram_ready": True,
            "telegram_route": "default",
            "missing_credentials": [],
        },
    )

    input_json = tmp_path / "weather_brain_pre_flip_alert_board.json"
    state_json = tmp_path / "weather_brain_pre_flip_telegram_state.json"
    write_json(
        input_json,
        {
            "rows": [
                {
                    "local_date": "2026-06-06",
                    "icao": "HKO",
                    "primary_bucket": 32,
                    "candidate_next_bucket": 32,
                    "alert_status": "bucket_hold_strong",
                    "strategy_core_gate": "strategy_core_ready",
                    "telegram_alert_candidate": True,
                    "orders_sent": 0,
                    "live_flags_changed": False,
                    "risk_limits_changed": False,
                }
            ]
        },
    )
    write_json(
        state_json,
        {
            "notified": {
                "2026-06-06|HKO|32|32|bucket_hold_strong": "2026-06-06T04:11:53+00:00"
            }
        },
    )
    write_json(
        tmp_path / "weather_brain_pre_flip_telegram_watcher.json",
        {
            "generated_at_utc": "2026-06-06T04:15:00+00:00",
            "summary": {
                "alert_candidates": 1,
                "alerts_enabled": True,
                "alerts_selected": 0,
                "alerts_sent": 0,
                "alerts_failed": 0,
            },
            "source_paths": {
                "input_json": str(input_json),
                "state_json": str(state_json),
            },
        },
    )

    payload = board.build_payload(generated_at_utc="2026-06-06T04:20:00+00:00")
    row = payload["rows"][0]

    assert row["candidates"] == 1
    assert row["new_candidates"] == 0
    assert row["deduped_candidates"] == 1
    assert row["blocked_reason"] == "candidates_already_sent_deduped"
    assert payload["summary"]["signal_system_status"] == "signal_already_sent_deduped"
    assert payload["summary"]["new_signal_raw_candidates"] == 1
    assert payload["summary"]["new_signal_candidates"] == 0
    assert payload["summary"]["new_signal_deduped"] == 1


def test_default_inventory_has_one_primary_writer_and_local_deadmen(monkeypatch) -> None:
    monkeypatch.setattr(
        board,
        "telegram_gate_status",
        lambda: {
            "project_alerts_enabled": True,
            "telegram_outbound_enabled": True,
            "unified_tg_enabled": False,
            "telegram_listener_enabled": False,
            "telegram_ready": True,
            "telegram_route": "default",
            "missing_credentials": [],
        },
    )

    payload = board.build_payload(generated_at_utc="2026-08-09T19:30:00+00:00")
    rows = {row["surface"]: row for row in payload["rows"]}

    assert payload["summary"]["active_auto_surfaces"] == [
        "paper_model_signal_publisher"
    ]
    assert rows["paper_model_signal_publisher"]["effective_enabled"] is True
    assert rows["deadman_68_local_only"]["effective_enabled"] is False
    assert rows["deadman_174_local_only"]["effective_enabled"] is False
    assert rows["deadman_68_local_only"]["blocked_reason"] == "local_only_no_telegram"
    assert rows["deadman_174_local_only"]["blocked_reason"] == "local_only_no_telegram"
    assert rows["weather_brain_pre_flip_telegram"]["effective_enabled"] is False
    assert rows["weather_brain_strict_paper_telegram"]["effective_enabled"] is False


def test_inventory_marks_stale_artifact(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(board, "ANALYSIS_DIR", tmp_path)
    monkeypatch.setattr(
        board,
        "SURFACES",
        (
            board.Surface(
                name="near_deal_digest",
                category="telegram_watcher",
                artifact="thermal_core_near_deal_alerts.json",
                candidate_key="alert_candidates",
                selected_key="alerts_selected",
                sent_key="alerts_sent",
                failed_key="alerts_failed",
                enabled_key="alerts_enabled",
            ),
        ),
    )
    monkeypatch.setattr(
        board,
        "telegram_gate_status",
        lambda: {
            "project_alerts_enabled": True,
            "telegram_outbound_enabled": True,
            "telegram_listener_enabled": True,
            "telegram_ready": True,
            "telegram_route": "default",
            "missing_credentials": [],
        },
    )
    write_json(
        tmp_path / "thermal_core_near_deal_alerts.json",
        {
            "generated_at_utc": "2026-06-04T08:00:00+00:00",
            "summary": {
                "alert_candidates": 5,
                "alerts_enabled": True,
                "alerts_selected": 2,
                "alerts_sent": 1,
                "alerts_failed": 0,
            },
        },
    )

    payload = board.build_payload(generated_at_utc="2026-06-04T12:00:00+00:00")
    row = payload["rows"][0]

    assert row["freshness"] == "stale"
    assert row["blocked_reason"] == "artifact_stale"
    assert payload["summary"]["stale"] == 1
    assert payload["summary"]["stale_sent"] == 1


def test_inventory_marks_missing_artifact(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(board, "ANALYSIS_DIR", tmp_path)
    monkeypatch.setattr(
        board,
        "SURFACES",
        (
            board.Surface(
                name="missing_alert",
                category="telegram_watcher",
                artifact="missing.json",
                candidate_key="alert_candidates",
            ),
        ),
    )
    monkeypatch.setattr(
        board,
        "telegram_gate_status",
        lambda: {
            "project_alerts_enabled": True,
            "telegram_outbound_enabled": True,
            "telegram_listener_enabled": True,
            "telegram_ready": True,
            "telegram_route": "default",
            "missing_credentials": [],
        },
    )

    payload = board.build_payload(generated_at_utc="2026-06-04T12:00:00+00:00")
    row = payload["rows"][0]

    assert row["freshness"] == "missing"
    assert row["blocked_reason"] == "artifact_missing"
    assert payload["summary"]["missing"] == 1
