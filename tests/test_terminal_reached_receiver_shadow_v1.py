from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import importlib.util
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "work/build_terminal_reached_receiver_shadow_v1.py"
SPEC = importlib.util.spec_from_file_location("terminal_reached", SCRIPT)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)

T0 = datetime(2026, 8, 14, 13, 0, tzinfo=timezone.utc)


def reached(*, observed: datetime, verdict: str = "COOLING_STARTED", status: str = "PROVEN") -> dict:
    reasons = [] if status == "PROVEN" else ["execution_not_proven"]
    return {
        "family": "REACHED_BUCKET_RECEIVER",
        "status": status,
        "reasons": reasons,
        "station": "TEST",
        "local_date": "2026-08-14",
        "event_slug": "highest-temperature-in-test-on-august-14-2026",
        "observed_at_utc": observed.isoformat(),
        "capture_generation_id": "g1",
        "observation_id": "reached-1",
        "phase": "EXPECTED_PEAK_WINDOW",
        "fifth_layer_verdict": verdict,
        "candidate": {
            "bucket_label": "31",
            "bucket_market_unit": 31,
            "bucket_interval_c": {"low": 30.5, "high": 31.5},
            "weather_probability": 0.4,
        },
        "execution_receipt": {
            "receipt_status": "PROVEN",
            "reasons": [],
            "token_id": "token31",
            "requested_shares": 10.0,
            "average_ask": 0.1,
            "entry_fee_usd": 0.045,
            "entry_total_cost_usd": 1.045,
            "expected_official_hold_pnl_usd": 2.955,
        },
        "source_authority_receipt": {
            "audit_verdict": "GREEN",
            "authorized_max_c": 31.0,
            "source_conflict": False,
            "potential_stale_source_conflict": False,
        },
    }


def upper(*, observed: datetime) -> dict:
    return {
        "family": "CONDITIONAL_OVERSHOOT",
        "status": "NO_EVIDENCE",
        "reasons": ["causal_heating_not_proven"],
        "station": "TEST",
        "local_date": "2026-08-14",
        "observed_at_utc": observed.isoformat(),
        "capture_generation_id": "g1",
        "candidate": {"bucket_label": "32", "bucket_interval_c": {"low": 31.5, "high": 32.5}},
        "execution_receipt": {"receipt_status": "PROVEN", "average_ask": 0.01},
    }


def architecture(*rows: dict, generation: str = "g1", generated: datetime = T0) -> dict:
    return {
        "schema_version": module.ARCHITECTURE_SCHEMA,
        "generated_at_utc": generated.isoformat(),
        "capture_generation_id": generation,
        "observations": list(rows),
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


def initialized() -> dict:
    return module.initialize_state(architecture(generation="g0"), reference=T0)


def closeout(*, maximum: float) -> dict:
    return {
        "passports": {
            "TEST|2026-08-14": {
                "status": "PROVEN",
                "source_finalized": True,
                "station_aligned": True,
                "date_aligned": True,
                "station": "TEST",
                "market_date": "2026-08-14",
                "official_daily_max_c": maximum,
                "collected_at_utc": (T0 + timedelta(minutes=10)).isoformat(),
                "passport_sha256": "closeout",
            }
        }
    }


def test_initialize_excludes_current_generation_and_seals_state() -> None:
    state = module.initialize_state(architecture(reached(observed=T0)), reference=T0)
    assert state["positions"] == {}
    assert state["baseline_capture_generation_id"] == "g1"
    assert module.validate_state(state)["activation_boundary_utc"] == T0.isoformat()


def test_non_heating_reached_entry_is_frozen_and_upper_is_diagnostic_only() -> None:
    observed = T0 + timedelta(minutes=1)
    state, report, events = module.process_cycle(
        architecture(reached(observed=observed), upper(observed=observed), generated=observed),
        {}, initialized(), reference=observed + timedelta(seconds=1),
    )
    position = state["positions"]["TEST|2026-08-14"]
    assert position["bucket_label"] == "31"
    assert position["suppressed_upper_diagnostic"]["candidate"]["bucket_label"] == "32"
    assert position["suppressed_upper_diagnostic"]["classification"] == "SUPPRESSED_FROM_CORE_CONVEX_DIAGNOSTIC_ONLY"
    assert report["lines"]["TERMINAL_REACHED_CORE"]["entries"] == 1
    assert report["lines"]["SUPPRESSED_UPPER_DIAGNOSTIC"]["core_entries"] == 0
    assert events[0]["event"] == "paper_entry_frozen"
    assert report["safety"] == module.SAFETY


def test_heating_continues_cannot_open_reached_or_upper_core() -> None:
    observed = T0 + timedelta(minutes=1)
    state, report, events = module.process_cycle(
        architecture(reached(observed=observed, verdict="HEATING_CONTINUES"), upper(observed=observed), generated=observed),
        {}, initialized(), reference=observed + timedelta(seconds=1),
    )
    assert state["positions"] == {}
    assert report["lines"]["TERMINAL_REACHED_CORE"]["entries"] == 0
    assert report["last_generation_diagnostics"]["rejection_counts"] == {"heating_continues": 1}
    assert report["last_generation_diagnostics"]["recent_rejections"][0]["station"] == "TEST"
    assert events == []


def test_unproven_execution_fails_closed() -> None:
    observed = T0 + timedelta(minutes=1)
    state, _, _ = module.process_cycle(
        architecture(reached(observed=observed, status="NO_EVIDENCE"), generated=observed),
        {}, initialized(), reference=observed + timedelta(seconds=1),
    )
    assert state["positions"] == {}


@pytest.mark.parametrize("maximum,expected", [(31.0, 8.955), (32.0, -1.045)])
def test_official_settlement_resolves_winner_and_overshoot_loss(maximum: float, expected: float) -> None:
    observed = T0 + timedelta(minutes=1)
    state, _, _ = module.process_cycle(
        architecture(reached(observed=observed), upper(observed=observed), generated=observed),
        {}, initialized(), reference=observed + timedelta(seconds=1),
    )
    resolved, report, events = module.process_cycle(
        architecture(generation="g1", generated=observed), closeout(maximum=maximum), state,
        reference=T0 + timedelta(minutes=11),
    )
    position = resolved["positions"]["TEST|2026-08-14"]
    assert position["status"] == "CLOSED_OFFICIAL"
    assert position["official_settlement"]["pnl_after_entry_costs_usd"] == pytest.approx(expected)
    assert report["lines"]["TERMINAL_REACHED_CORE"]["official_closed"] == 1
    assert events[0]["event"] == "official_resolution"


def test_one_entry_per_station_day_and_state_bitflip_fails_closed() -> None:
    observed = T0 + timedelta(minutes=1)
    state, _, _ = module.process_cycle(
        architecture(reached(observed=observed), generated=observed), {}, initialized(),
        reference=observed + timedelta(seconds=1),
    )
    duplicate = reached(observed=observed + timedelta(minutes=1))
    duplicate["capture_generation_id"] = "g2"
    duplicate["observation_id"] = "reached-2"
    state2, report, events = module.process_cycle(
        architecture(duplicate, generation="g2", generated=observed + timedelta(minutes=1)),
        {}, state, reference=observed + timedelta(minutes=1, seconds=1),
    )
    assert len(state2["positions"]) == 1
    assert report["lines"]["TERMINAL_REACHED_CORE"]["entries"] == 1
    assert events == []
    broken = deepcopy(state2)
    broken["activation_boundary_utc"] = (T0 - timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match="integrity"):
        module.validate_state(broken)


def test_closeout_only_preserves_positions_and_retires_new_entries() -> None:
    observed = T0 + timedelta(minutes=1)
    state, report, events = module.process_cycle(
        architecture(reached(observed=observed), generated=observed), {}, initialized(),
        reference=observed + timedelta(seconds=1), new_entries_allowed=False,
    )
    assert state["positions"] == {}
    assert state["entry_mode"] == "CLOSEOUT_ONLY_CYCLE6_FOCUS"
    assert report["entry_mode"] == "CLOSEOUT_ONLY_CYCLE6_FOCUS"
    assert report["last_generation_diagnostics"]["rejection_counts"] == {"entry_cutoff_closeout_only": 1}
    assert events == []
