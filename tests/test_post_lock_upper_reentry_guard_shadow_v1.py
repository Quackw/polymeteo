from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import gzip
import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "work/build_post_lock_upper_reentry_guard_shadow_v1.py"
SPEC = importlib.util.spec_from_file_location("post_lock_guard", SCRIPT)
assert SPEC and SPEC.loader
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)

T0 = datetime(2026, 8, 14, 13, 0, tzinfo=timezone.utc)


def contract() -> tuple[dict, str]:
    value = json.loads((ROOT / "config/post_lock_upper_reentry_guard_shadow_v1.json").read_text())
    return value, module.digest(value)


def quote(bucket: int, token: str, *, bid: float, ask: float, generation: str, captured: datetime) -> dict:
    return {
        "side": "YES",
        "present": True,
        "fetch_status": "ok",
        "bucket_label": str(bucket),
        "bucket_market_unit": bucket,
        "bucket_interval_c": {"low": bucket - 0.5, "high": bucket + 0.5},
        "token_id": token,
        "best_bid": bid,
        "best_ask": ask,
        "bid_depth_usd": 20.0,
        "capture_generation_id": generation,
        "captured_at_utc": captured.isoformat(),
    }


def atomic(
    *, generation: str = "g0", captured: datetime = T0, reached_bid: float = 0.95,
    current_temp: float = 30.0, high_water_at: datetime | None = None,
) -> dict:
    high_water_at = high_water_at or captured - timedelta(minutes=60)
    return {
        "schema_version": module.ATOMIC_SCHEMA,
        "snapshot_status": "complete",
        "capture_generation_id": generation,
        "captured_at_utc": captured.isoformat(),
        "events": [{
            "icao": "TEST",
            "local_date": "2026-08-14",
            "event_slug": "test-event",
            "capture_generation_id": generation,
            "captured_at_utc": captured.isoformat(),
            "weather": {
                "current_temp_c": current_temp,
                "wu_intraday_settlement_station_observation": {
                    "station_day_high_water_evidence": {
                        "station_day_max_observed_at_utc": high_water_at.isoformat(),
                    }
                },
            },
            "market_ladder": [
                quote(30, "token30", bid=reached_bid, ask=0.97, generation=generation, captured=captured),
                quote(31, "token31", bid=0.02, ask=0.03, generation=generation, captured=captured),
            ],
        }],
        "safety": {
            "paper_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }


def position(*, generation: str, entered: datetime, group: str = "entry-1") -> dict:
    return {
        "entry_group_id": group,
        "status": "ACTIVE",
        "station": "TEST",
        "local_date": "2026-08-14",
        "event_slug": "test-event",
        "bucket_label": "31",
        "bucket_market_unit": 31,
        "bucket_interval_c": {"low": 30.5, "high": 31.5},
        "token_id": "token31",
        "entry_capture_generation_id": generation,
        "entry_at_utc": entered.isoformat(),
        "entry_average_ask": 0.03,
        "entry_total_cost_usd": 1.045,
        "shares": 33.33333333,
        "signal_family": "PERSISTENT_VALUE_TOP2",
        "source_authority_receipt": {
            "verdict": "GREEN",
            "authorized_max_c": 30.0,
            "capture_generation_id": generation,
            "new_positive_paper_entry_allowed": True,
            "source_conflict": False,
            "potential_stale_source_conflict": False,
        },
    }


def lab(*, generation: str = "g0", positions: list[dict] | None = None) -> dict:
    return {
        "schema_version": module.LAB_SCHEMA,
        "last_capture_generation_id": generation,
        "active_positions": {f"p-{index}": value for index, value in enumerate(positions or [])},
        "closed_positions": {},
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


def initialized() -> tuple[dict, dict, str]:
    cfg, cfg_hash = contract()
    state = module.initialize_state(lab(), atomic(), cfg_hash, reference=T0 + timedelta(seconds=1))
    return state, cfg, cfg_hash


def closeout(maximum: float) -> dict:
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
                "collected_at_utc": (T0 + timedelta(hours=4)).isoformat(),
                "passport_sha256": "passport",
            }
        }
    }


def test_initialize_baselines_existing_entries_and_seals_state() -> None:
    cfg, cfg_hash = contract()
    existing = position(generation="g0", entered=T0)
    state = module.initialize_state(lab(positions=[existing]), atomic(), cfg_hash, reference=T0 + timedelta(seconds=1))
    assert state["seen_entry_group_ids"] == ["entry-1"]
    assert state["decisions"] == {}
    assert module.validate_state(state, cfg_hash)["activation_boundary_utc"] == (T0 + timedelta(seconds=1)).isoformat()


def test_post_lock_cooled_exact_next_entry_is_counterfactually_quarantined() -> None:
    state, cfg, cfg_hash = initialized()
    at = T0 + timedelta(hours=2)
    entry = position(generation="g1", entered=at)
    state, report, events = module.process_cycle(
        lab(generation="g1", positions=[entry]),
        atomic(generation="g1", captured=at, current_temp=29.0, high_water_at=at - timedelta(minutes=60)),
        {}, state, cfg, cfg_hash, reference=at + timedelta(seconds=2),
    )
    decision = state["decisions"]["entry-1"]
    assert decision["classification"] == "WOULD_QUARANTINE_POST_LOCK_UPPER_REENTRY"
    assert decision["reached_lock"]["best_bid"] == 0.95
    assert report["summary"]["would_quarantine"] == 1
    assert report["summary"]["counterfactual_original_entry_capital_usd"] == pytest.approx(1.045)
    assert events[0]["event"] == "post_lock_upper_reentry_would_quarantine"
    assert report["safety"] == module.SAFETY


@pytest.mark.parametrize(
    "snapshot,reason",
    [
        ({"current_temp": 30.0}, "cooling_not_proven"),
        ({"reached_bid": 0.70}, "reached_bucket_not_market_locked"),
        ({"high_water_minutes": 10}, "high_water_too_recent"),
    ],
)
def test_early_or_unlocked_next_degree_entry_remains_unblocked(snapshot: dict, reason: str) -> None:
    state, cfg, cfg_hash = initialized()
    at = T0 + timedelta(hours=2)
    snap = atomic(
        generation="g1",
        captured=at,
        current_temp=snapshot.get("current_temp", 29.0),
        reached_bid=snapshot.get("reached_bid", 0.95),
        high_water_at=at - timedelta(minutes=snapshot.get("high_water_minutes", 60)),
    )
    state, report, events = module.process_cycle(
        lab(generation="g1", positions=[position(generation="g1", entered=at)]),
        snap, {}, state, cfg, cfg_hash, reference=at + timedelta(seconds=2),
    )
    assert state["decisions"] == {}
    assert report["last_generation_diagnostics"]["classification_counts"] == {reason: 1}
    assert events == []


def test_partial_refresh_waits_without_consuming_entry_group() -> None:
    state, cfg, cfg_hash = initialized()
    at = T0 + timedelta(minutes=1)
    state, report, events = module.process_cycle(
        lab(generation="g0", positions=[position(generation="g1", entered=at)]),
        atomic(generation="g1", captured=at), {}, state, cfg, cfg_hash,
        reference=at + timedelta(seconds=2),
    )
    assert state["seen_entry_group_ids"] == []
    assert report["last_generation_diagnostics"]["status"] == "WAITING_FOR_ALIGNED_GENERATION"
    assert events == []


def test_slow_lab_uses_exact_immutable_atomic_archive_generation(tmp_path: Path) -> None:
    archived = atomic(generation="g1", captured=T0 + timedelta(minutes=1))
    path = tmp_path / "g1.json.gz"
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        json.dump(archived, stream)
    selected = module.select_atomic_for_lab(
        lab(generation="g1"),
        atomic(generation="g2", captured=T0 + timedelta(minutes=2)),
        tmp_path,
    )
    assert selected["capture_generation_id"] == "g1"
    assert selected["events"][0]["market_ladder"][0]["capture_generation_id"] == "g1"


@pytest.mark.parametrize("maximum,expected_delta", [(30.0, 1.045), (31.0, -32.28833333)])
def test_official_closeout_scores_guard_against_original_hold(maximum: float, expected_delta: float) -> None:
    state, cfg, cfg_hash = initialized()
    at = T0 + timedelta(hours=2)
    state, _, _ = module.process_cycle(
        lab(generation="g1", positions=[position(generation="g1", entered=at)]),
        atomic(generation="g1", captured=at, current_temp=29.0), {}, state, cfg, cfg_hash,
        reference=at + timedelta(seconds=2),
    )
    state, report, events = module.process_cycle(
        lab(generation="g1", positions=[position(generation="g1", entered=at)]),
        atomic(generation="g1", captured=T0 + timedelta(hours=4), current_temp=28.0),
        closeout(maximum), state, cfg, cfg_hash, reference=T0 + timedelta(hours=4, seconds=1),
    )
    decision = state["decisions"]["entry-1"]
    assert decision["status"] == "CLOSED_OFFICIAL"
    assert decision["official_counterfactual"]["guard_delta_vs_original_hold_usd"] == pytest.approx(expected_delta)
    assert report["summary"]["official_closed"] == 1
    assert events[0]["event"] == "post_lock_guard_official_resolution"


def test_state_bitflip_and_contract_change_fail_closed() -> None:
    state, cfg, cfg_hash = initialized()
    broken = deepcopy(state)
    broken["activation_boundary_utc"] = (T0 - timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match="integrity"):
        module.validate_state(broken, cfg_hash)
    changed = deepcopy(cfg)
    changed["guard"]["minimum_reached_bucket_best_bid"] = 0.5
    with pytest.raises(ValueError, match="frozen contract"):
        module.validate_state(state, module.digest(changed))
