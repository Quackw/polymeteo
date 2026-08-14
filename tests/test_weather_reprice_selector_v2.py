from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path

import pytest

import work.build_weather_reprice_selector_v2 as module


BASE = datetime(2026, 8, 12, 7, 0, tzinfo=timezone.utc)
POLICIES = sorted(module.REQUIRED_POLICIES)


def contract() -> dict:
    return json.loads(
        (module.ROOT / "config/weather_reprice_selector_v2.json").read_text()
    )


def position(
    group: str,
    *,
    policy: str = "HOLD_OFFICIAL",
    family: str = "MODEL_REVISION",
    station: str = "RPLL",
    local_date: str = "2026-08-12",
    token: str | None = None,
    entry_at: str = "2026-08-12T07:05:00+00:00",
    probability: float = 0.5,
    ask: float = 0.1,
) -> dict:
    shares = 1.0 / ask
    return {
        "schema_version": "weather_reprice_paper_position_v1",
        "position_id": f"{group}-{policy}",
        "entry_group_id": group,
        "signal_family": family,
        "exit_policy": policy,
        "station": station,
        "local_date": local_date,
        "event_slug": f"{station.lower()}-{local_date}",
        "token_id": token or f"token-{group}",
        "side": "YES",
        "bucket_label": "31",
        "entry_at_utc": entry_at,
        "entry_capture_generation_id": f"generation-{group}",
        "entry_average_ask": ask,
        "entry_total_cost_usd": 1.05,
        "shares": shares,
        "weather_probability": probability,
        "status": "ACTIVE",
        "paper_only": True,
        "decision_influence": False,
    }


def group(group_id: str, **kwargs) -> list[dict]:
    return [position(group_id, policy=policy, **kwargs) for policy in POLICIES]


def settled_history(
    index: int,
    *,
    family: str = "MODEL_REVISION",
    probability: float = 0.5,
    won: bool = True,
    closed_at: str = "2026-08-11T20:00:00+00:00",
    token: str | None = None,
) -> dict:
    row = position(
        f"history-{index}",
        policy="HOLD_OFFICIAL",
        family=family,
        local_date="2026-08-11",
        token=token or f"history-token-{index}",
        entry_at="2026-08-11T10:00:00+00:00",
        probability=probability,
    )
    row.update({
        "status": "CLOSED_OFFICIAL",
        "official_settlement": {
            "status": "PROVEN",
            "closed_at_utc": closed_at,
            "hold_pnl_after_entry_costs_usd": 8.95 if won else -1.05,
        },
    })
    return row


def lab(*, active: list[dict] | None = None, closed: list[dict] | None = None) -> dict:
    return {
        "schema_version": module.LAB_STATE_SCHEMA,
        "active_positions": {
            row["position_id"]: row for row in (active or [])
        },
        "closed_positions": {
            row["position_id"]: row for row in (closed or [])
        },
    }


def initialized_empty() -> dict:
    return module.initialize_state(lab(), contract(), reference=BASE)


def test_initialize_seeds_existing_groups_without_backfill() -> None:
    old = group("old", entry_at="2026-08-12T06:59:00+00:00")
    state = module.initialize_state(lab(active=old), contract(), reference=BASE)

    assert state["processed_entry_group_ids"] == ["old"]
    assert state["selected_exposures"] == {}
    assert state["activation_boundary_utc"] == BASE.isoformat()


def test_training_uses_only_unique_official_tokens_closed_before_entry() -> None:
    before = settled_history(1, token="same-token")
    duplicate = settled_history(2, token="same-token")
    future = settled_history(3, closed_at="2026-08-12T07:06:00+00:00")

    rows = module.training_rows_as_of(
        [before, duplicate, future],
        entry_at=datetime(2026, 8, 12, 7, 5, tzinfo=timezone.utc),
        candidate_local_date="2026-08-12",
    )

    assert len(rows) == 1
    assert rows[0]["token_id"] == "same-token"


def test_same_day_close_never_trains_later_candidate() -> None:
    same_day = settled_history(
        1, closed_at="2026-08-12T06:00:00+00:00",
    )
    same_day["local_date"] = "2026-08-12"

    rows = module.training_rows_as_of(
        [same_day],
        entry_at=datetime(2026, 8, 12, 7, 5, tzinfo=timezone.utc),
        candidate_local_date="2026-08-12",
    )

    assert rows == []


def test_core_requires_past_bin_and_family_reliability() -> None:
    history = [settled_history(index) for index in range(8)]
    candidate = group("new", probability=0.5, ask=0.1)
    next_state, report = module.process_cycle(
        lab(active=candidate, closed=history), initialized_empty(), contract(),
        reference=datetime(2026, 8, 12, 7, 6, tzinfo=timezone.utc),
    )

    assert report["summary"]["selected_core"] == 1
    selected = next(iter(next_state["selected_exposures"].values()))
    assert selected["selector_lane"] == "CORE"
    assert selected["calibration"]["history_unique_token_count"] == 8
    assert selected["core_conservative_expected_pnl_usd"] > 0.05


def test_future_settlements_cannot_authorize_current_candidate() -> None:
    future_history = [
        settled_history(index, closed_at="2026-08-12T07:06:00+00:00")
        for index in range(8)
    ]
    candidate = group("new", probability=0.5, ask=0.1)
    _, report = module.process_cycle(
        lab(active=candidate, closed=future_history), initialized_empty(), contract(),
        reference=datetime(2026, 8, 12, 7, 7, tzinfo=timezone.utc),
    )

    assert report["summary"]["selected_unique_token_exposures"] == 0
    evaluation = report["recent_evaluations"][0]
    assert "calibration_bin_sample_too_small" in evaluation["reasons"]
    assert "calibration_family_sample_too_small" in evaluation["reasons"]


def test_quarantined_early_family_can_only_enter_bounded_tail_flip() -> None:
    history = [
        settled_history(
            index, family="EARLY_RUN_MATCHED", probability=0.2,
            won=index == 0,
        )
        for index in range(8)
    ]
    candidate = group(
        "tail", family="EARLY_RUN_MATCHED", probability=0.2, ask=0.01,
    )
    next_state, report = module.process_cycle(
        lab(active=candidate, closed=history), initialized_empty(), contract(),
        reference=datetime(2026, 8, 12, 7, 6, tzinfo=timezone.utc),
    )

    assert report["summary"]["selected_core"] == 0
    assert report["summary"]["selected_tail_flip"] == 1
    selected = next(iter(next_state["selected_exposures"].values()))
    assert selected["selector_lane"] == "TAIL_FLIP"


def test_tail_flip_rejects_expensive_or_low_probability_candidate() -> None:
    history = [
        settled_history(
            index, family="EARLY_RUN_MATCHED", probability=0.2,
            won=index == 0,
        )
        for index in range(8)
    ]
    expensive = group(
        "expensive", family="EARLY_RUN_MATCHED", probability=0.2, ask=0.03,
    )
    _, report = module.process_cycle(
        lab(active=expensive, closed=history), initialized_empty(), contract(),
        reference=datetime(2026, 8, 12, 7, 6, tzinfo=timezone.utc),
    )

    evaluation = report["recent_evaluations"][0]
    assert evaluation["selection_status"] == "OBSERVATION_ONLY"
    assert "signal_family_quarantined_from_core" in evaluation["reasons"]
    assert "tail_entry_average_ask_above_cap" in evaluation["reasons"]


def test_same_station_date_token_is_selected_only_once_across_families() -> None:
    model_history = [settled_history(index) for index in range(8)]
    peak_history = [
        settled_history(index + 100, family="PEAK_TRANSITION")
        for index in range(8)
    ]
    first = group(
        "first", family="MODEL_REVISION", token="shared-token",
        entry_at="2026-08-12T07:05:00+00:00",
    )
    second = group(
        "second", family="PEAK_TRANSITION", token="shared-token",
        entry_at="2026-08-12T07:05:30+00:00",
    )
    next_state, report = module.process_cycle(
        lab(active=first + second, closed=model_history + peak_history),
        initialized_empty(), contract(),
        reference=datetime(2026, 8, 12, 7, 6, tzinfo=timezone.utc),
    )

    assert report["summary"]["selected_unique_token_exposures"] == 1
    assert len(next_state["selected_exposures"]) == 1
    duplicate = [
        row for row in report["recent_evaluations"]
        if row["entry_group_id"] == "second"
    ][0]
    assert "duplicate_token_exposure" in duplicate["reasons"]


def test_contract_and_state_safety_fail_closed(tmp_path: Path) -> None:
    value = contract()
    value["safety"]["decision_influence"] = True
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(ValueError, match="safety"):
        module.read_contract(path)

    state = initialized_empty()
    state["contract_sha256"] = "different"
    with pytest.raises(ValueError, match="contract changed"):
        module.validate_state(state, contract())


def test_selected_policy_status_tracks_v1_without_mutating_it() -> None:
    history = [settled_history(index) for index in range(8)]
    candidate = group("new")
    source = lab(active=candidate, closed=history)
    frozen = deepcopy(source)
    next_state, _ = module.process_cycle(
        source, initialized_empty(), contract(),
        reference=datetime(2026, 8, 12, 7, 6, tzinfo=timezone.utc),
    )

    selected = next(iter(next_state["selected_exposures"].values()))
    assert set(selected["policy_status"]) == module.REQUIRED_POLICIES
    assert all(row["status"] == "ACTIVE" for row in selected["policy_status"].values())
    assert source == frozen
