from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

from work import build_terminal_reached_receiver_shadow_v2 as mod


ROOT = Path(__file__).resolve().parents[1]


def _architecture(generation: str, when: datetime, *, phase: str = "AFTER_EXPECTED_WINDOW", verdict: str = "COOLING_STARTED") -> dict:
    return {
        "schema_version": mod.ARCHITECTURE_SCHEMA,
        "capture_generation_id": generation,
        "generated_at_utc": when.isoformat(),
        "observations": [
            {
                "family": "REACHED_BUCKET_RECEIVER",
                "station": "EHAM",
                "local_date": "2026-08-15",
                "event_slug": "highest-temperature-in-amsterdam-on-august-15-2026",
                "capture_generation_id": generation,
                "observed_at_utc": when.isoformat(),
                "phase": phase,
                "fifth_layer_verdict": verdict,
                "status": "PROVEN",
                "reasons": [],
                "observation_id": f"obs-{generation}",
                "candidate": {
                    "bucket_label": "25",
                    "bucket_market_unit": 25,
                    "bucket_interval_c": {"low": 24.5, "high": 25.5},
                    "weather_probability": 0.4,
                },
                "execution_receipt": {
                    "receipt_status": "PROVEN",
                    "reasons": [],
                    "token_id": "token-25",
                    "requested_shares": 10.0,
                    "entry_total_cost_usd": 1.04,
                    "entry_fee_usd": 0.04,
                    "average_ask": 0.1,
                    "expected_official_hold_pnl_usd": 2.96,
                },
                "source_authority_receipt": {
                    "audit_verdict": "GREEN",
                    "source_conflict": False,
                    "potential_stale_source_conflict": False,
                    "authorized_max_c": 25.0,
                },
            }
        ],
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }


def _atomic(generation: str, when: datetime, *, current: float = 24.0, first_seen_minutes: float = 60.0, advanced: bool = False) -> dict:
    return {
        "schema_version": mod.ATOMIC_SCHEMA,
        "snapshot_status": "complete",
        "capture_generation_id": generation,
        "captured_at_utc": when.isoformat(),
        "events": [
            {
                "capture_generation_id": generation,
                "icao": "EHAM",
                "local_date": "2026-08-15",
                "event_slug": "highest-temperature-in-amsterdam-on-august-15-2026",
                "weather": {
                    "aviation_context": {
                        "current_temp_c": current,
                        "observation_utc": (when - timedelta(minutes=5)).isoformat(),
                    },
                    "wu_intraday_settlement_station_observation": {
                        "status": "PROVEN",
                        "rejection_reasons": [],
                        "capture_generation_id": generation,
                        "settlement_source_identity_status": "PROVEN",
                        "all_observations_retained": True,
                        "station": "EHAM",
                        "local_date": "2026-08-15",
                        "native_unit": "C",
                        "station_day_max_native": 25.0,
                        "station_day_max_first_seen_at_utc": (
                            when - timedelta(minutes=first_seen_minutes)
                        ).isoformat(),
                        "station_day_max_advanced": advanced,
                        "station_day_high_water_evidence": {
                            "station": "EHAM",
                            "local_date": "2026-08-15",
                            "native_unit": "C",
                        },
                    },
                },
            }
        ],
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }


def _contract() -> tuple[dict, str]:
    return mod.load_contract(ROOT / "config/terminal_reached_receiver_shadow_v2.json")


def test_contract_is_shadow_only_and_cross_strategy_non_additive():
    contract, _ = _contract()
    assert contract["safety"] == mod.SAFETY
    assert contract["entry"]["required_phase"] == "AFTER_EXPECTED_WINDOW"
    assert contract["entry"]["required_fifth_layer_verdict"] == "COOLING_STARTED"
    assert contract["reporting"]["official_hold_only"] is True
    assert "weather_reprice_strategy_lab_cycle4" in contract["reporting"]["not_additive_with"]


def test_initialization_baselines_existing_generation_without_backfill():
    contract, sha = _contract()
    now = datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc)
    state = mod.initialize_state(_architecture("g0", now), _atomic("g0", now), contract, sha, reference=now)
    assert state["positions"] == {}
    assert state["baseline_capture_generation_id"] == "g0"
    assert state["last_generation_diagnostics"]["status"] == "BASELINED_NO_BACKFILL"
    assert state["safety"] == mod.SAFETY


def test_strict_terminality_requires_phase_verdict_age_and_measured_cooling():
    contract, _ = _contract()
    now = datetime(2026, 8, 15, 13, 0, tzinfo=timezone.utc)
    row = _architecture("g1", now)["observations"][0]
    event = _atomic("g1", now)["events"][0]
    candidate, reason = mod._eligible_position(
        row, event, contract, boundary=now - timedelta(hours=1), captured=now,
    )
    assert reason == "eligible"
    assert candidate["terminality_evidence"]["measured_cooling_from_authorized_high_c"] == 1.0

    wrong_phase = deepcopy(row)
    wrong_phase["phase"] = "EXPECTED_PEAK_WINDOW"
    assert mod._eligible_position(wrong_phase, event, contract, boundary=now - timedelta(hours=1), captured=now)[1] == "terminal_phase_not_proven"

    wrong_verdict = deepcopy(row)
    wrong_verdict["fifth_layer_verdict"] = "HEATING_LIMITED"
    assert mod._eligible_position(wrong_verdict, event, contract, boundary=now - timedelta(hours=1), captured=now)[1] == "terminal_cooling_verdict_not_proven"

    young = _atomic("g1", now, first_seen_minutes=10)["events"][0]
    assert mod._eligible_position(row, young, contract, boundary=now - timedelta(hours=1), captured=now)[1] == "settlement_high_water_too_young"

    warm = _atomic("g1", now, current=24.5)["events"][0]
    assert mod._eligible_position(row, warm, contract, boundary=now - timedelta(hours=1), captured=now)[1] == "measured_cooling_below_floor"

    advanced = _atomic("g1", now, advanced=True)["events"][0]
    assert mod._eligible_position(row, advanced, contract, boundary=now - timedelta(hours=1), captured=now)[1] == "settlement_high_water_just_advanced_or_unknown"

    unproven = _atomic("g1", now)["events"][0]
    unproven["weather"]["wu_intraday_settlement_station_observation"]["status"] = "NO_EVIDENCE"
    assert mod._eligible_position(row, unproven, contract, boundary=now - timedelta(hours=1), captured=now)[1] == "settlement_high_water_not_proven"

    wrong_generation = _atomic("g1", now)["events"][0]
    wrong_generation["weather"]["wu_intraday_settlement_station_observation"]["capture_generation_id"] = "g0"
    assert mod._eligible_position(row, wrong_generation, contract, boundary=now - timedelta(hours=1), captured=now)[1] == "settlement_high_water_generation_mismatch"


def test_process_cycle_opens_one_station_day_and_resolves_only_officially():
    contract, sha = _contract()
    boundary = datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc)
    state = mod.initialize_state(
        _architecture("g0", boundary), _atomic("g0", boundary), contract, sha, reference=boundary,
    )
    observed = boundary + timedelta(minutes=40)
    state, report, events = mod.process_cycle(
        _architecture("g1", observed), _atomic("g1", observed), {}, state, contract, sha,
        reference=observed,
    )
    assert report["summary"]["entries"] == 1
    assert report["summary"]["official_pending"] == 1
    assert [row["event"] for row in events] == ["strict_terminal_paper_entry_frozen"]

    close_time = observed + timedelta(days=1)
    closeouts = {
        "passports": {
            "EHAM|2026-08-15": {
                "status": "PROVEN",
                "source_finalized": True,
                "station_aligned": True,
                "date_aligned": True,
                "station": "EHAM",
                "market_date": "2026-08-15",
                "official_daily_max_c": 25.0,
                "collected_at_utc": close_time.isoformat(),
                "passport_sha256": "official-proof",
            }
        }
    }
    state, report, events = mod.process_cycle(
        _architecture("g1", observed), _atomic("g1", observed), closeouts, state, contract, sha,
        reference=close_time,
    )
    assert report["summary"]["official_closed"] == 1
    assert report["summary"]["wins"] == 1
    assert report["summary"]["official_pnl_usd"] == 8.96
    assert [row["event"] for row in events] == ["official_resolution"]


def test_generation_mismatch_is_wait_state_not_weakened_identity():
    contract, _ = _contract()
    now = datetime(2026, 8, 15, 12, 0, tzinfo=timezone.utc)
    try:
        mod.validate_inputs(_architecture("g1", now), _atomic("g2", now), contract, reference=now, fresh=True)
    except mod.GenerationAlignmentPending:
        pass
    else:
        raise AssertionError("generation mismatch must wait")
