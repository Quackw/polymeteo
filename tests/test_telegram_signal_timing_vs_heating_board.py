import json
from pathlib import Path

from scripts import telegram_signal_timing_vs_heating_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def preflip_row(**overrides: object) -> dict:
    row = {
        "icao": "LTFM",
        "city": "Istanbul",
        "local_date": "2026-06-05",
        "alert_signature": "2026-06-05|LTFM|22|23|pre_flip_strong",
        "alert_status": "pre_flip_strong",
        "entry_timing_state": "entry_window",
        "telegram_alert_candidate": True,
        "strategy_core_gate": "strategy_core_ready",
        "signal_state": {"status": "active"},
        "heating_path": "building",
        "temperature_phase": "late_morning",
        "primary_bucket": 22,
        "candidate_next_bucket": 23,
        "warm_rate_60m_c_h": 1.4,
        "distance_to_next_bucket": 0.8,
        "market_comparison": {
            "candidate_market_yes_price": 0.32,
            "candidate_recent_lift_move": 0.08,
            "candidate_quote_timestamp_utc": "2026-06-05T09:45:00+00:00",
        },
    }
    row.update(overrides)
    return row


def heating_row(**overrides: object) -> dict:
    row = {
        "icao": "LTFM",
        "city": "Istanbul",
        "local_date": "2026-06-05",
        "heating_path": "building",
        "early_signal_verdict": "early_watch",
        "temperature_phase": "late_morning",
        "day_state": "building",
        "hours_to_peak": 3.0,
        "warm_rate_60m_c_h": 1.4,
        "distance_to_next_bucket": 0.8,
    }
    row.update(overrides)
    return row


def temperature_row(**overrides: object) -> dict:
    row = {
        "icao": "LTFM",
        "city": "Istanbul",
        "local_date": "2026-06-05",
        "time_of_day_phase": "late_morning",
        "peak_local": "14:30",
        "timezone": "Europe/Istanbul",
        "hours_to_peak": 3.0,
        "temperature_phase": "late_morning",
        "day_state": "building",
    }
    row.update(overrides)
    return row


def build(tmp_path: Path, *, preflip=None, heating=None, temperature=None, watcher=None, state=None) -> dict:
    preflip_p = tmp_path / "preflip.json"
    heating_p = tmp_path / "heating.json"
    temperature_p = tmp_path / "temperature.json"
    watcher_p = tmp_path / "watcher.json"
    state_p = tmp_path / "state.json"
    write_json(preflip_p, {"rows": preflip or []})
    write_json(heating_p, {"rows": heating or []})
    write_json(temperature_p, {"rows": temperature or []})
    write_json(watcher_p, watcher or {"summary": {}})
    write_json(state_p, state or {"notified": {}})
    return board.build_payload(
        preflip_json=preflip_p,
        heating_json=heating_p,
        temperature_json=temperature_p,
        watcher_json=watcher_p,
        state_json=state_p,
        generated_at_utc="2026-06-06T10:00:00+00:00",
    )


def test_sent_card_can_be_aligned_with_entry_window(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[preflip_row()],
        heating=[heating_row()],
        temperature=[temperature_row()],
        watcher={"summary": {"alerts_sent": 1, "notified_signatures": 1}},
        state={"notified": {"2026-06-05|LTFM|22|23|pre_flip_strong": "2026-06-05T09:46:00+00:00"}},
    )

    row = payload["rows"][0]
    assert row["telegram_delivery_state"] == "sent"
    assert row["timing_alignment"] == "aligned"
    assert row["severity"] == "clean"
    assert row["next_repair"] == "no_timing_repair"
    assert payload["summary"]["sent_cards"] == 1
    assert payload["summary"]["sent_aligned"] == 1


def test_sent_inconsistent_entry_window_is_flagged_for_repair(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            preflip_row(
                alert_signature="2026-06-05|HKO|32|32|bucket_hold_strong",
                icao="HKO",
                city="Hong Kong",
                alert_status="pre_flip_strong",
                entry_timing_state="entry_window",
                strategy_core_gate="strategy_core_ready",
                telegram_alert_candidate=True,
                heating_path="peak_locked",
                temperature_phase="past_peak",
            )
        ],
        heating=[heating_row(icao="HKO", city="Hong Kong", heating_path="peak_locked", hours_to_peak=0.4)],
        temperature=[temperature_row(icao="HKO", city="Hong Kong", hours_to_peak=0.4)],
        state={"notified": {"2026-06-05|HKO|32|32|bucket_hold_strong": "2026-06-05T12:00:00+00:00"}},
    )

    row = payload["rows"][0]
    assert row["telegram_delivery_state"] == "sent"
    assert row["timing_alignment"] == "unknown"
    assert row["severity"] == "P1"
    assert row["next_repair"] == "restore_local_phase_context"
    assert payload["summary"]["sent_timing_problems"] == 1
    assert payload["summary"]["active_p1"] == 1


def test_historical_sent_blocked_late_hold_is_not_counted_as_live_problem(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[
            preflip_row(
                alert_signature="2026-06-05|KMIA|84|84|bucket_hold_strong",
                icao="KMIA",
                city="Miami",
                alert_status="bucket_hold_strong",
                entry_timing_state="late_hold",
                telegram_alert_candidate=False,
                strategy_core_gate="weather_only_watch",
                signal_state={"status": "cancelled"},
                heating_path="peak_locked",
                temperature_phase="afternoon_build",
            )
        ],
        heating=[heating_row(icao="KMIA", city="Miami", heating_path="peak_locked", hours_to_peak=1.0)],
        temperature=[temperature_row(icao="KMIA", city="Miami", hours_to_peak=1.0)],
        state={"notified": {"2026-06-05|KMIA|84|84|bucket_hold_strong": "2026-06-05T12:00:00+00:00"}},
    )

    row = payload["rows"][0]
    assert row["telegram_delivery_state"] == "sent_historical_blocked"
    assert row["timing_alignment"] == "historical_lesson"
    assert row["severity"] == "clean"
    assert row["next_repair"] == "already_blocked_by_current_logic"
    assert payload["summary"]["sent_cards"] == 0
    assert payload["summary"]["historical_sent_blocked_cards"] == 1
    assert payload["summary"]["sent_timing_problems"] == 0
    assert payload["summary"]["active_p1"] == 0


def test_candidate_ready_without_send_is_still_visible(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[preflip_row()],
        heating=[heating_row()],
        temperature=[temperature_row()],
    )

    row = payload["rows"][0]
    assert row["telegram_delivery_state"] == "candidate_ready"
    assert row["timing_alignment"] == "aligned"
    assert payload["summary"]["candidate_ready_cards"] == 1


def test_observe_only_rows_are_not_included(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        preflip=[preflip_row(alert_status="observe_only", telegram_alert_candidate=False, strategy_core_gate="observe_only")],
        heating=[heating_row()],
        temperature=[temperature_row()],
    )

    assert payload["rows"] == []
    assert payload["summary"]["rows"] == 0
