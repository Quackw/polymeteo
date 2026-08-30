from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import work.check_source_first_seen_reached_trigger_v1 as trigger
from tests.test_event_source_authority_v1 import contract as source_contract


NOW = datetime(2026, 8, 23, 9, 0, tzinfo=timezone.utc)


def station_row(
    *,
    station: str = "LLBG",
    local_date: str = "2026-08-23",
    day_max: float = 32.0,
    current: float = 32.0,
    observed: str = "2026-08-23T08:50:00+00:00",
    first_seen: str = "2026-08-23T08:54:31+00:00",
    observation_id: str = "metar-32c",
) -> dict:
    return {
        "date": local_date,
        "day_max": day_max,
        "last_good_metar": {
            "icao": station,
            "temp_c": current,
            "obs_dt": observed,
        },
        "last_good_metar_observation_id": observation_id,
        "last_good_metar_first_seen_at": first_seen,
        "last_good_metar_first_seen_by_id": {observation_id: first_seen},
        "last_good_metar_first_seen_status": "PROVEN",
    }


def ladder(station: str = "LLBG", local_date: str = "2026-08-23", high=31.0):
    return {
        "aviation_max_by_case": {
            f"{station}|{local_date}": {
                "retained_station_day_high_water_c": high,
            }
        }
    }


def run(*, direct=None, guarded=None, ladder_state=None):
    direct = direct or station_row()
    guarded = guarded or direct.copy()
    return trigger.find_trigger_candidates(
        executor_state={"LLBG": direct},
        health_state={"LLBG": guarded},
        ladder_state=ladder_state or ladder(),
        now_utc=NOW,
    )


def test_new_proven_high_water_triggers_existing_causal_ladder() -> None:
    candidates, _ = run()
    assert len(candidates) == 1
    assert candidates[0]["station"] == "LLBG"
    assert candidates[0]["source_high_water_c"] == 32.0
    assert candidates[0]["canonical_ladder_high_water_c"] == 31.0
    assert candidates[0]["decision_influence"] is False


def test_summary_projection_is_bounded_and_keeps_trigger_identity() -> None:
    candidates, diagnostics = run()

    payload = trigger.summary_payload(
        checked_at_utc=NOW,
        candidates=candidates,
        diagnostics=diagnostics,
    )

    assert payload["trigger"] is True
    assert payload["candidate_count"] == 1
    assert payload["candidate_identities"][0]["station"] == "LLBG"
    assert "event_source_authority" not in json.dumps(payload)
    assert payload["safety"]["decision_influence"] is False


def test_same_or_lower_high_water_does_not_trigger() -> None:
    candidates, diagnostics = run(ladder_state=ladder(high=32.0))
    assert candidates == []
    assert any(
        row["reason"] == "canonical_ladder_already_current"
        for row in diagnostics
    )


def test_stale_non_owner_health_generation_does_not_block_exact_executor_source() -> None:
    guarded = station_row(observation_id="different-observation")
    candidates, _ = run(guarded=guarded)
    assert len(candidates) == 1


def test_executor_and_health_station_day_must_not_conflict() -> None:
    guarded = station_row(local_date="2026-08-22")
    candidates, diagnostics = run(guarded=guarded)
    assert candidates == []
    assert any(
        row["reason"] == "executor_health_local_date_mismatch"
        for row in diagnostics
    )


def test_old_high_water_on_cooler_latest_observation_does_not_trigger() -> None:
    candidates, diagnostics = run(direct=station_row(current=31.0))
    assert candidates == []
    assert diagnostics[0]["reason"] == "latest_observation_not_high_water"


def test_invalid_first_seen_clock_does_not_trigger() -> None:
    row = station_row(first_seen="2026-08-23T09:10:00+00:00")
    candidates, diagnostics = run(direct=row, guarded=row.copy())
    assert candidates == []
    assert any(
        row["reason"] == "source_first_seen_clock_invalid"
        for row in diagnostics
    )


def test_null_obs_dt_uses_canonical_metar_clock_before_first_seen() -> None:
    row = station_row(
        station="UUWW",
        observed="",
        first_seen="2026-08-29T07:35:04+00:00",
        observation_id="uuww-290730z-17c",
        local_date="2026-08-29",
        day_max=17.0,
        current=17.0,
    )
    row["last_good_metar"].update({
        "obs_dt": None,
        "raw": "UUWW 290730Z 21003MPS CAVOK 17/12 Q1026 NOSIG",
        "time_utc": "07:30Z",
    })
    candidates, diagnostics = trigger.find_trigger_candidates(
        executor_state={"UUWW": row},
        health_state={"UUWW": dict(row)},
        ladder_state=ladder(
            station="UUWW", local_date="2026-08-29", high=16.0,
        ),
        now_utc=datetime(2026, 8, 29, 7, 36, tzinfo=timezone.utc),
        source_contract=source_contract(
            station="UUWW", local_date="2026-08-29",
        ),
    )

    assert diagnostics == []
    assert len(candidates) == 1
    assert candidates[0]["source_observed_at_utc"] == (
        "2026-08-29T07:30:00+00:00"
    )


def test_adjacent_station_day_is_not_used_as_fallback() -> None:
    candidates, diagnostics = run(
        ladder_state=ladder(local_date="2026-08-22", high=31.0)
    )
    assert candidates == []
    assert any(
        row["reason"] == "canonical_ladder_high_water_missing"
        for row in diagnostics
    )


def test_dynamic_event_contract_includes_nzwn_not_legacy_static_list() -> None:
    direct = station_row(
        station="NZWN", local_date="2026-08-27",
        observed="2026-08-27T08:30:00+00:00",
        first_seen="2026-08-27T08:35:10+00:00",
    )
    candidates, diagnostics = trigger.find_trigger_candidates(
        executor_state={"NZWN": direct},
        health_state={"NZWN": dict(direct)},
        ladder_state=ladder(station="NZWN", local_date="2026-08-27", high=31.0),
        now_utc=datetime(2026, 8, 27, 9, 0, tzinfo=timezone.utc),
        source_contract=source_contract(station="NZWN", local_date="2026-08-27"),
    )
    assert len(candidates) == 1
    assert diagnostics == []
    assert candidates[0]["event_source_authority"]["provider"] == "NOAA_WRH"


def test_dynamic_fahrenheit_event_before_trigger_boundary_is_diagnostic() -> None:
    direct = station_row(
        station="KATL", local_date="2026-08-27",
        observed="2026-08-27T08:30:00+00:00",
        first_seen="2026-08-27T08:35:10+00:00",
    )
    candidates, diagnostics = trigger.find_trigger_candidates(
        executor_state={"KATL": direct},
        health_state={"KATL": dict(direct)},
        ladder_state=ladder(station="KATL", local_date="2026-08-27", high=31.0),
        now_utc=datetime(2026, 8, 27, 9, 0, tzinfo=timezone.utc),
        source_contract=source_contract(
            station="KATL", local_date="2026-08-27", unit="F",
        ),
    )
    assert candidates == []
    assert diagnostics[0]["reason"] == "fahrenheit_trigger_preboundary_source_event"


def test_dynamic_fahrenheit_event_after_trigger_boundary_schedules_ladder() -> None:
    direct = station_row(
        station="KATL", local_date="2026-08-28", day_max=30.0, current=30.0,
        observed="2026-08-28T16:40:00+00:00",
        first_seen="2026-08-28T16:46:00+00:00",
        observation_id="katl-30c-forward",
    )
    candidates, diagnostics = trigger.find_trigger_candidates(
        executor_state={"KATL": direct},
        health_state={"KATL": dict(direct)},
        ladder_state=ladder(
            station="KATL", local_date="2026-08-28", high=29.0,
        ),
        now_utc=datetime(2026, 8, 28, 16, 47, tzinfo=timezone.utc),
        source_contract=source_contract(
            station="KATL", local_date="2026-08-28", unit="F",
        ),
    )
    assert diagnostics == []
    assert len(candidates) == 1
    assert candidates[0]["station"] == "KATL"
    assert candidates[0]["fahrenheit_trigger_boundary_id"] == (
        "FAHRENHEIT_SOURCE_FIRST_TRIGGER_V1_20260828T164500Z"
    )


def test_immutable_receipt_bypasses_full_executor_snapshot() -> None:
    identity = {
        "station": "UUWW",
        "local_date": "2026-08-29",
        "previous_max_c": 16.0,
        "new_max_c": 17.0,
        "source_observation_id": "uuww-290730z-17c",
        "source_first_seen_at_utc": "2026-08-29T07:35:04+00:00",
        "source_persisted_at_utc": "2026-08-29T07:35:05+00:00",
    }
    receipt = {
        "schema_version": "source_high_water_receipt_v1",
        "receipt_id": hashlib.sha256(
            json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        **identity,
        "source_first_seen_status": "PROVEN",
        "source_observation": {
            "icao": "UUWW",
            "raw": "UUWW 290730Z 21003MPS CAVOK 17/12 Q1026 NOSIG",
        },
    }

    candidates, diagnostics = trigger.find_receipt_trigger_candidate(
        receipt=receipt,
        ladder_state={},
        now_utc=datetime(2026, 8, 29, 7, 36, tzinfo=timezone.utc),
        source_contract=source_contract(
            station="UUWW", local_date="2026-08-29",
        ),
    )

    assert diagnostics == []
    assert len(candidates) == 1
    assert candidates[0]["source_observed_at_utc"] == "2026-08-29T07:30:00+00:00"
    assert candidates[0]["canonical_ladder_high_water_c"] == 16.0
    assert candidates[0]["high_water_baseline_authority"] == (
        "immutable_source_receipt_previous_max"
    )


def test_receipt_prefers_raw_metar_clock_over_future_rounded_obs_dt() -> None:
    identity = {
        "station": "EDDM",
        "local_date": "2026-08-30",
        "previous_max_c": 18.0,
        "new_max_c": 20.0,
        "source_observation_id": "eddm-300750z-20c",
        "source_first_seen_at_utc": "2026-08-30T07:53:28+00:00",
        "source_persisted_at_utc": "2026-08-30T07:53:28+00:00",
    }
    receipt = {
        "schema_version": "source_high_water_receipt_v1",
        "receipt_id": hashlib.sha256(
            json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        **identity,
        "source_first_seen_status": "PROVEN",
        "source_observation": {
            "icao": "EDDM",
            "obs_dt": "2026-08-30T08:00:00+00:00",
            "raw": "EDDM 300750Z AUTO 17007KT CAVOK 20/16 Q1018",
        },
    }

    candidates, diagnostics = trigger.find_receipt_trigger_candidate(
        receipt=receipt,
        ladder_state={},
        now_utc=datetime(2026, 8, 30, 7, 54, tzinfo=timezone.utc),
        source_contract=source_contract(
            station="EDDM", local_date="2026-08-30",
        ),
    )

    assert diagnostics == []
    assert len(candidates) == 1
    assert candidates[0]["source_observed_at_utc"] == (
        "2026-08-30T07:50:00+00:00"
    )


def test_receipt_identity_change_fails_closed() -> None:
    candidates, diagnostics = trigger.find_receipt_trigger_candidate(
        receipt={
            "schema_version": "source_high_water_receipt_v1",
            "receipt_id": "0" * 64,
            "station": "UUWW", "local_date": "2026-08-29",
            "previous_max_c": 16.0, "new_max_c": 17.0,
            "source_observation_id": "changed",
            "source_first_seen_at_utc": "2026-08-29T07:35:04+00:00",
            "source_persisted_at_utc": "2026-08-29T07:35:05+00:00",
            "source_first_seen_status": "PROVEN",
            "source_observation": {
                "icao": "UUWW", "raw": "UUWW 290730Z 17/12 Q1026",
            },
        },
        ladder_state=ladder(
            station="UUWW", local_date="2026-08-29", high=16.0,
        ),
        now_utc=datetime(2026, 8, 29, 7, 36, tzinfo=timezone.utc),
        source_contract=source_contract(
            station="UUWW", local_date="2026-08-29",
        ),
    )

    assert candidates == []
    assert diagnostics[0]["reason"] == "source_receipt_identity_hash_mismatch"


def test_same_source_observation_is_claimed_only_once() -> None:
    candidates, _ = run()
    first, duplicates, state = trigger.claim_new_candidates(
        candidates, claim_state={}, claimed_at_utc=NOW,
    )
    assert len(first) == 1
    assert duplicates == []
    saved = next(iter(state["claims"].values()))
    assert saved["source_high_water_c"] == 32.0
    assert saved["canonical_ladder_high_water_c"] == 31.0
    assert saved["source_observed_at_utc"] == "2026-08-23T08:50:00+00:00"
    assert state["schema_version"].endswith("_v2")
    second, duplicates, unchanged = trigger.claim_new_candidates(
        candidates, claim_state=state, claimed_at_utc=NOW,
    )
    assert second == []
    assert duplicates[0]["reason"] == "source_observation_already_claimed"
    assert unchanged["claims"] == state["claims"]


def test_exact_pending_claim_can_reschedule_until_ladder_catches_up() -> None:
    candidates, _ = run()
    _, _, state = trigger.claim_new_candidates(
        candidates, claim_state={}, claimed_at_utc=NOW,
    )

    retried, diagnostics, unchanged = trigger.claim_new_candidates(
        candidates,
        claim_state=state,
        claimed_at_utc=NOW,
        retry_claimed_pending=True,
    )

    assert len(retried) == 1
    assert retried[0]["reason"] == "pending_exact_claim_retry"
    assert diagnostics[0]["reason"] == "source_observation_already_claimed"
    assert unchanged["claims"] == state["claims"]


def test_transported_receipt_duplicate_is_idempotent_not_retriggered() -> None:
    candidates, _ = run()
    _, _, state = trigger.claim_new_candidates(
        candidates, claim_state={}, claimed_at_utc=NOW,
    )

    retried, diagnostics, unchanged = trigger.claim_new_candidates(
        candidates,
        claim_state=state,
        claimed_at_utc=NOW,
        retry_claimed_pending=False,
    )

    assert retried == []
    assert diagnostics[0]["reason"] == "source_observation_already_claimed"
    assert unchanged["claims"] == state["claims"]


def test_changed_pending_claim_is_not_rescheduled() -> None:
    candidates, _ = run()
    _, _, state = trigger.claim_new_candidates(
        candidates, claim_state={}, claimed_at_utc=NOW,
    )
    changed = [dict(candidates[0], source_high_water_c=33.0)]

    retried, diagnostics, _ = trigger.claim_new_candidates(
        changed,
        claim_state=state,
        claimed_at_utc=NOW,
        retry_claimed_pending=True,
    )

    assert retried == []
    assert diagnostics[0]["reason"] == "source_observation_claim_identity_changed"


def test_systemd_contract_uses_canonical_bridge_without_event_driven_full_ladder() -> None:
    root = Path(__file__).resolve().parents[1]
    service = (
        root
        / "deploy/systemd/weather-source-first-seen-reached-trigger-v1.service"
    ).read_text()
    drop_in = (
        root
        / "deploy/systemd/weather-executor-state-pull.service.d"
        / "60-source-first-seen-reached-trigger.conf"
    ).read_text()
    follow_up = (
        root
        / "deploy/systemd/weather-temperature-ladder-books.service.d"
        / "85-source-first-seen-follow-up.conf"
    ).read_text()
    deferred_service = (
        root
        / "deploy/systemd/weather-source-first-seen-follow-up-v1.service"
    ).read_text()
    assert "OnSuccess=weather-source-first-seen-reached-trigger-v1.service" in drop_in
    assert "OnSuccess=weather-source-first-seen-follow-up-v1.service" in follow_up
    assert "After=weather-temperature-ladder-books.service" in deferred_service
    assert "ExecStartPre=/usr/bin/sleep 1" in deferred_service
    assert (
        "systemctl --no-block start "
        "weather-source-first-seen-reached-trigger-v1.service"
    ) in deferred_service
    assert "ExecCondition=" in service
    assert "--claim-state /var/lib/weather-source-first-seen-reached-trigger-v1/state.json" in service
    assert "--summary-only" in service
    assert "StateDirectory=weather-source-first-seen-reached-trigger-v1" in service
    assert "check_source_first_seen_reached_trigger_v1.py" in service
    assert "settlement_source_identity_runtime_v1/latest.json" in service
    assert "systemctl --no-block start weather-temperature-ladder-books.service" not in service
    assert (
        "systemctl start weather-station-max-jump-source-bridge-v1.service"
        in service
    )
    assert "systemctl start weather-temperature-ladder-books.service" not in service
    assert "CPUQuota=50%" in service
    assert "CPUWeight=1000" in service
    assert "Nice=0" in service
    assert "transition" not in service.lower()
    assert "telegram" not in service.lower()
    assert "order" not in service.lower()
    assert "station_max_jump" not in follow_up
    assert "transition" not in follow_up.lower()
    assert "telegram" not in follow_up.lower()
    assert "order" not in follow_up.lower()
    assert "station_max_jump" not in deferred_service
    assert "transition" not in deferred_service.lower()
    assert "telegram" not in deferred_service.lower()
    assert "order" not in deferred_service.lower()
