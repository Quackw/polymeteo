from __future__ import annotations

import json
import hashlib
import os
from pathlib import Path

from work.observe_v12_replacement_economics import (
    frozen_first_selections,
    observe,
    quote_for_token,
    report,
    selected_snapshot,
)


def quote(token: str, *, captured: str, bid: float | None, ask: float) -> dict:
    return {
        "token_id": token,
        "captured_at_utc": captured,
        "best_bid": bid,
        "best_ask": ask,
        "bid_depth_usd": 20.0 if bid is not None else 0.0,
        "ask_depth_usd": 20.0,
        "bids_top": [] if bid is None else [{"price": bid, "size": 100.0}],
        "asks_top": [{"price": ask, "size": 100.0}],
        "spread": None if bid is None else ask - bid,
    }


def alternative(
    role: str, token: str, *, captured: str, bid: float | None, ask: float
) -> dict:
    return {
        "role": role,
        "side": "YES",
        "bucket_label": role,
        "weather_probability": 0.6,
        "quote": quote(token, captured=captured, bid=bid, ask=ask),
        "execution": {
            "shares": 5.0,
            "stake_usd": 1.0,
            "entry_fee_usd": 0.01,
            "average_executable_ask": 0.2,
        },
    }


def record(
    generated: str,
    *,
    selected_role: str,
    old_bid: float | None = 0.3,
    quote_time: str | None = None,
) -> dict:
    quote_time = quote_time or generated
    alternatives = {
        "current_yes": alternative(
            "current_yes", "old-token", captured=quote_time,
            bid=old_bid, ask=0.32,
        ),
        "higher_step_1_yes": alternative(
            "higher_step_1_yes", "new-token", captured=quote_time,
            bid=0.2, ask=0.25,
        ),
    }
    return {
        "board_generated_at_utc": generated,
        "selection_events": [{
            "icao": "TEST",
            "local_date": "2026-08-07",
            "capture_generation_id": generated,
            "alternatives": alternatives,
            "single_monetary_shadow_selection": {
                "role": selected_role,
                "side": "YES",
                "bucket_label": selected_role,
                "expected_settlement_pnl_usd": 0.1,
            },
        }],
    }


def write_records(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )


def config() -> dict:
    return {
        "epoch_id": "test-epoch",
        "frozen_at_utc": "2026-08-07T00:15:00Z",
        "stake_usd": 1.0,
        "fee_rate": 0.0005,
        "maximum_quote_age_seconds": 300.0,
        "transition_receipt_limit": 2000,
    }


def hash_evidence(evidence: dict) -> dict:
    material = dict(evidence)
    material.pop("evidence_sha256", None)
    evidence["evidence_sha256"] = hashlib.sha256(
        json.dumps(
            material, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()
    return evidence


def test_transition_records_real_bid_ask_depth_spread_and_fees(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "journal"
    write_records(journal / "decisions_2026-08-07.jsonl", [
        record("2026-08-07T00:16:00Z", selected_role="current_yes"),
        record("2026-08-07T00:17:00Z", selected_role="higher_step_1_yes"),
    ])
    payload = report(observe(config=config(), journal_dir=journal, state={}))

    assert payload["status"] == "PROVEN"
    assert payload["evidence_status"] == "PROVEN"
    assert payload["summary"]["selection_transitions"] == 1
    assert payload["summary"]["proven_replacements"] == 1
    economics = payload["selection_transitions"][0]["replacement_economics"]
    assert economics["status"] == "PROVEN"
    assert economics["old_exit"]["best_bid"] == 0.3
    assert economics["old_exit"]["bid_depth_usd"] == 20.0
    assert economics["new_entry"]["best_ask"] == 0.25
    assert economics["new_entry"]["ask_depth_usd"] == 20.0
    assert economics["new_entry"]["entry_fee_usd"] > 0
    assert payload["safety"]["decision_influence"] is False


def test_replacement_uses_atomic_retained_quote_after_token_leaves_corridor(
    tmp_path: Path,
) -> None:
    first = record(
        "2026-08-07T00:16:00Z", selected_role="current_yes",
    )
    second = record(
        "2026-08-07T00:17:00Z", selected_role="higher_step_1_yes",
    )
    event = second["selection_events"][0]
    event["alternatives"].pop("current_yes")
    retained = quote(
        "old-token", captured="2026-08-07T00:17:00Z", bid=0.3, ask=0.32,
    )
    retained.update({
        "capture_generation_id": "2026-08-07T00:17:00Z",
        "tracked_shadow_position": True,
        "decision_influence": False,
    })
    event["retained_position_quotes"] = [retained]
    journal = tmp_path / "journal"
    write_records(journal / "decisions_2026-08-07.jsonl", [first, second])

    payload = report(observe(config=config(), journal_dir=journal, state={}))

    assert payload["summary"]["proven_replacements"] == 1
    economics = payload["selection_transitions"][0]["replacement_economics"]
    assert economics["status"] == "PROVEN"
    assert economics["old_exit"]["best_bid"] == 0.3


def test_retained_quote_requires_same_atomic_generation() -> None:
    event = {
        "capture_generation_id": "g-current",
        "alternatives": {},
        "retained_position_quotes": [{
            "token_id": "old-token",
            "capture_generation_id": "g-old",
            "decision_influence": False,
        }],
    }

    assert quote_for_token(event, "old-token") is None


def test_no_selection_position_observation_still_marks_frozen_exit(
    tmp_path: Path,
) -> None:
    first = record(
        "2026-08-07T00:16:00Z", selected_role="current_yes",
    )
    retained = quote(
        "old-token", captured="2026-08-07T00:17:00Z", bid=0.3, ask=0.32,
    )
    retained.update({
        "capture_generation_id": "g-observation",
        "tracked_shadow_position": True,
        "decision_influence": False,
    })
    observation = {
        "board_generated_at_utc": "2026-08-07T00:17:00Z",
        "selection_events": [],
        "position_observation_events": [{
            "icao": "TEST",
            "local_date": "2026-08-07",
            "capture_generation_id": "g-observation",
            "alternatives": {},
            "retained_position_quotes": [retained],
            "single_monetary_shadow_selection": None,
        }],
    }
    journal = tmp_path / "journal"
    write_records(journal / "decisions_2026-08-07.jsonl", [first, observation])

    frozen = selected_snapshot(
        first["selection_events"][0],
        selected_at_utc="2026-08-07T00:16:00Z",
    )
    assert frozen is not None
    payload = report(observe(
        config=config(),
        journal_dir=journal,
        state={},
        first_selections={"TEST|2026-08-07": frozen},
    ))

    mark = payload["latest_frozen_first_selection_exit_by_station_date"][
        "TEST|2026-08-07"
    ]
    assert mark["status"] == "PROVEN"
    assert mark["best_bid"] == 0.3
    assert payload["summary"]["proven_frozen_first_selection_replacements"] == 0


def test_missing_bid_is_retained_as_no_evidence(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    write_records(journal / "decisions_2026-08-07.jsonl", [
        record("2026-08-07T00:16:00Z", selected_role="current_yes"),
        record(
            "2026-08-07T00:17:00Z", selected_role="higher_step_1_yes",
            old_bid=None,
        ),
    ])
    payload = report(observe(config=config(), journal_dir=journal, state={}))
    assert payload["status"] == "NO_EVIDENCE"
    assert payload["integrity_status"] == "PROVEN"
    economics = payload["selection_transitions"][0]["replacement_economics"]
    assert economics["status"] == "NO_EVIDENCE"
    assert economics["reason"] == "old_exit_missing_bid"
    assert payload["summary"]["proven_replacements"] == 0
    assert payload["summary"]["missing_bids"] == 1


def test_stale_quote_over_five_minutes_is_not_executable(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    write_records(journal / "decisions_2026-08-07.jsonl", [
        record("2026-08-07T00:16:00Z", selected_role="current_yes"),
        record(
            "2026-08-07T00:23:00Z", selected_role="higher_step_1_yes",
            quote_time="2026-08-07T00:16:00Z",
        ),
    ])
    payload = report(observe(config=config(), journal_dir=journal, state={}))
    economics = payload["selection_transitions"][0]["replacement_economics"]
    assert economics["status"] == "NO_EVIDENCE"
    assert economics["reason"] == "old_exit_stale_quote"
    assert payload["summary"]["stale_quotes"] == 1


def test_prefreeze_rows_are_not_used_and_offsets_are_incremental(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "journal"
    path = journal / "decisions_2026-08-07.jsonl"
    write_records(path, [
        record("2026-08-07T00:14:00Z", selected_role="current_yes"),
        record("2026-08-07T00:16:00Z", selected_role="current_yes"),
    ])
    state = observe(config=config(), journal_dir=journal, state={})
    assert state["counts"]["source_records"] == 1
    assert state["counts"]["selected_events"] == 1
    state = observe(config=config(), journal_dir=journal, state=state)
    assert state["counts"]["source_records"] == 1
    assert state["counts"]["selected_events"] == 1


def test_malformed_source_row_is_broken(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    path = journal / "decisions_2026-08-07.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("{bad-json}\n", encoding="utf-8")
    payload = report(observe(config=config(), journal_dir=journal, state={}))
    assert payload["status"] == "BROKEN"
    assert payload["integrity_status"] == "BROKEN"
    assert payload["summary"]["integrity_errors"] == 1


def test_replaced_journal_inode_is_read_from_start(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    path = journal / "decisions_2026-08-07.jsonl"
    write_records(path, [
        record("2026-08-07T00:16:00Z", selected_role="current_yes"),
    ])
    state = observe(config=config(), journal_dir=journal, state={})
    replacement = path.with_suffix(".replacement")
    write_records(replacement, [
        record("2026-08-07T00:17:00Z", selected_role="higher_step_1_yes"),
    ])
    os.replace(replacement, path)
    state = observe(config=config(), journal_dir=journal, state=state)
    assert state["counts"]["source_records"] == 2
    assert state["counts"]["selection_transitions"] == 1


def test_transition_receipts_are_bounded_but_counts_are_cumulative(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "journal"
    rows = [
        record(
            f"2026-08-07T00:{minute:02d}:00Z",
            selected_role=(
                "current_yes" if minute % 2 == 0 else "higher_step_1_yes"
            ),
        )
        for minute in range(16, 20)
    ]
    write_records(journal / "decisions_2026-08-07.jsonl", rows)
    limited = {**config(), "transition_receipt_limit": 2}
    payload = report(observe(config=limited, journal_dir=journal, state={}))
    assert payload["summary"]["selection_transitions"] == 3
    assert len(payload["selection_transitions"]) == 2
    assert payload["transition_receipt_limit"] == 2


def test_v1_state_is_replayed_with_authoritative_selection_events(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "journal"
    write_records(journal / "decisions_2026-08-07.jsonl", [
        record("2026-08-07T00:16:00Z", selected_role="current_yes"),
    ])
    legacy = {
        "schema_version": "v12_replacement_economics_observer_state_v1",
        "offsets": {str((journal / "decisions_2026-08-07.jsonl").resolve()): 999999},
        "counts": {"source_records": 4, "selected_events": 0},
    }

    state = observe(config=config(), journal_dir=journal, state=legacy)

    assert state["schema_version"] == "v12_replacement_economics_observer_state_v3"
    assert state["counts"]["source_records"] == 1
    assert state["counts"]["selected_events"] == 1
    assert state["migrated_from"]["counts"]["source_records"] == 4


def test_frozen_first_entry_is_joined_to_later_conflict_and_real_exit(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "journal"
    write_records(journal / "decisions_2026-08-07.jsonl", [
        record("2026-08-07T00:17:00Z", selected_role="higher_step_1_yes"),
    ])
    forward = {
        "forward": {"cases": [{
            "station": "TEST",
            "market_date": "2026-08-07",
            "selected_at_utc": "2026-08-07T00:16:00Z",
            "capture_generation_id": "entry-generation",
            "event": {
                "single_monetary_shadow_selection": {
                    "role": "current_yes",
                    "side": "YES",
                    "bucket_label": "current_yes",
                    "weather_probability": 0.6,
                },
                "decision_evidence": hash_evidence({
                    "all_observations_retained": True,
                    "alternatives": {
                        "current_yes": alternative(
                            "current_yes", "old-token",
                            captured="2026-08-07T00:16:00Z",
                            bid=0.2, ask=0.25,
                        ),
                        "current_no": alternative(
                            "current_no", "no-token",
                            captured="2026-08-07T00:16:00Z",
                            bid=0.7, ask=0.75,
                        ),
                        "higher_step_1_yes": alternative(
                            "higher_step_1_yes", "new-token",
                            captured="2026-08-07T00:16:00Z",
                            bid=0.2, ask=0.25,
                        ),
                        "higher_step_2_yes": alternative(
                            "higher_step_2_yes", "plus2-token",
                            captured="2026-08-07T00:16:00Z",
                            bid=0.1, ask=0.15,
                        ),
                    },
                    "timing_passport": {
                        "minutes_to_peak": {"p10": 300},
                    },
                    "source_integrity": {
                        "status": "PROVEN",
                        "code": "SOURCE_ALIGNED",
                        "operational_running_daily_max_c": 30.0,
                    },
                }),
            },
        }]},
    }
    city_health = {
        "generated_at_utc": "2026-08-07T00:18:00Z",
        "events": [{
            "station": "TEST",
            "local_date": "2026-08-07",
            "source_contract": {
                "status": "NO_EVIDENCE",
                "reason": "station_day_source_conflict_observed",
                "source_conflicts": [
                    "operational_vs_official_running_max_conflict"
                ],
                "actual": {
                    "operational_running_daily_max_c": 31.0,
                    "official_history_running_daily_max_c": 30.0,
                    "running_max_delta_c": 1.0,
                },
            },
        }],
    }

    state = observe(
        config=config(),
        journal_dir=journal,
        state={
            "schema_version": "v12_replacement_economics_observer_state_v2",
        },
        first_selections=frozen_first_selections(forward),
        city_health=city_health,
    )
    payload = report(state, city_health)

    assert state["schema_version"] == "v12_replacement_economics_observer_state_v3"
    row = payload["post_selection_source_conflicts"][0]
    assert row["first_selection_preceded_current_conflict"] is True
    assert row["first_selection"]["minutes_to_p10"] == 300
    assert row["latest_frozen_entry_exit"]["status"] == "PROVEN"
    assert row["latest_frozen_entry_exit"]["best_bid"] == 0.3
    assert row["last_proven_frozen_entry_exit"]["best_bid"] == 0.3
    economics = row["latest_frozen_entry_replacement"][
        "replacement_economics"
    ]
    assert economics["status"] == "PROVEN"
    assert economics["new_entry"]["best_ask"] == 0.25
    assert row["last_proven_frozen_entry_replacement"][
        "replacement_economics"
    ]["status"] == "PROVEN"
    assert payload["post_selection_source_conflict_summary"] == {
        "cases": 1,
        "proven_frozen_exits": 1,
        "no_evidence_frozen_exits": 0,
        "proven_frozen_replacements": 1,
    }
    assert row["decision_influence"] is False
    assert len(payload["post_selection_source_conflict_receipts"]) == 1

    state = observe(
        config=config(), journal_dir=journal, state=state,
        first_selections=frozen_first_selections(forward),
        city_health={"generated_at_utc": "2026-08-07T00:19:00Z", "events": []},
    )
    resolved_report = report(state, {"events": []})
    assert resolved_report["post_selection_source_conflicts"] == []
    assert len(resolved_report["post_selection_source_conflict_receipts"]) == 1


def test_post_selection_conflict_keeps_missing_bid_as_no_evidence(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "journal"
    write_records(journal / "decisions_2026-08-07.jsonl", [
        record(
            "2026-08-07T00:17:00Z",
            selected_role="higher_step_1_yes",
            old_bid=None,
        ),
    ])
    first = {
        "TEST|2026-08-07": {
            "token_id": "old-token",
            "role": "current_yes",
            "side": "YES",
            "bucket_label": "current_yes",
            "shares": 5.0,
            "stake_usd": 1.0,
            "entry_fee_usd": 0.01,
            "entry_average_ask": 0.2,
            "selected_at_utc": "2026-08-07T00:16:00Z",
        },
    }
    state = observe(
        config=config(), journal_dir=journal, state={},
        first_selections=first,
    )
    city_health = {
        "generated_at_utc": "2026-08-07T00:18:00Z",
        "events": [{
            "station": "TEST",
            "local_date": "2026-08-07",
            "source_contract": {
                "source_conflicts": ["conflict"],
                "actual": {},
            },
        }],
    }
    row = report(state, city_health)["post_selection_source_conflicts"][0]
    assert row["latest_frozen_entry_exit"]["status"] == "NO_EVIDENCE"
    assert row["latest_frozen_entry_exit"]["reason"] == "missing_bid"
    assert row["latest_frozen_entry_replacement"][
        "replacement_economics"
    ]["status"] == "NO_EVIDENCE"


def test_pre_entry_quote_cannot_mark_frozen_exit(tmp_path: Path) -> None:
    journal = tmp_path / "journal"
    write_records(journal / "decisions_2026-08-07.jsonl", [
        record("2026-08-07T00:17:00Z", selected_role="higher_step_1_yes"),
    ])
    first = {
        "TEST|2026-08-07": {
            "token_id": "old-token",
            "role": "current_yes",
            "shares": 5.0,
            "stake_usd": 1.0,
            "entry_fee_usd": 0.01,
            "entry_average_ask": 0.2,
            "selected_at_utc": "2026-08-07T00:20:00Z",
        },
    }
    state = observe(
        config=config(), journal_dir=journal, state={},
        first_selections=first,
    )
    assert state["latest_frozen_first_selection_exit_by_station_date"] == {}
    assert state["counts"]["frozen_first_selection_exit_marks"] == 0


def test_changed_frozen_receipt_is_broken_and_original_is_retained(
    tmp_path: Path,
) -> None:
    original = {
        "token_id": "old-token",
        "role": "current_yes",
        "shares": 5.0,
        "stake_usd": 1.0,
        "entry_fee_usd": 0.01,
        "entry_average_ask": 0.2,
        "selected_at_utc": "2026-08-07T00:16:00Z",
    }
    state = observe(
        config=config(), journal_dir=tmp_path / "journal", state={},
        first_selections={"TEST|2026-08-07": original},
    )
    changed = {**original, "shares": 50.0, "stake_usd": 10.0}
    state = observe(
        config=config(), journal_dir=tmp_path / "journal", state=state,
        first_selections={"TEST|2026-08-07": changed},
    )
    assert state["integrity_status"] == "BROKEN"
    assert state["frozen_first_selection_by_station_date"][
        "TEST|2026-08-07"
    ]["shares"] == 5.0


def test_systemd_contract_is_bounded_and_has_no_external_side_effects() -> None:
    unit = (
        Path(__file__).resolve().parents[1]
        / "deploy/systemd/weather-source-aligned-v12-forward-score.service"
    ).read_text(encoding="utf-8")
    assert "MemoryMax=192M" in unit
    assert "CPUQuota=10%" in unit
    assert "PrivateNetwork=true" in unit
    assert "observe_v12_replacement_economics.py" in unit
    assert "--journal-dir" in unit
    assert "--forward-score" in unit
    assert "--city-health" in unit
    read_only = next(
        line for line in unit.splitlines() if line.startswith("ReadOnlyPaths=")
    )
    assert "source_aligned_v12_forward_score/latest.json" not in read_only
    assert "telegram" not in unit.lower()
