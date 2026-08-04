#!/usr/bin/env python3
"""Daily read-only proof health for the paper/shadow chain.

This report is intentionally stricter than an availability dashboard: absent
proof is reported as ``NO_EVIDENCE`` and can never be rendered as success.
It reads already-produced artifacts and has no route to orders, risk, live
trading, or Telegram.
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def check(name: str, state: str, reason: str, evidence: dict[str, Any]) -> dict[str, Any]:
    return {"invariant": name, "state": state, "reason": reason, "evidence": evidence}


def build(outputs: Path, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    board = read_json(outputs / "degree_transition_v10_shadow" / "latest.json")
    forward = read_json(outputs / "degree_transition_v10_forward" / "report.json")
    state = read_json(outputs / "degree_transition_v10_forward" / "state.json")
    atomic = read_json(outputs / "atomic_probability_passport" / "latest.json")
    v12 = read_json(outputs / "source_aligned_v12_shadow" / "latest.json")
    v12_journal_state = read_json(
        outputs / "source_aligned_v12_shadow" / "journal_state.json"
    )
    v11_state = read_json(outputs / "post_peak_upper_no_v11_forward" / "state.json")
    official_closeouts = read_json(outputs / "official_weather_closeouts" / "latest.json")
    causal_comparison = read_json(
        outputs / "v11_v12_causal_comparison" / "latest.json"
    )
    master = read_json(outputs / "project_paper_accounting" / "master.json")
    cases = board.get("cases") if isinstance(board.get("cases"), list) else []
    atomic_cases = sum(case.get("atomic_generation_status") == "complete" for case in cases if isinstance(case, dict))
    selections = [
        case.get("single_monetary_paper_selection")
        for case in cases
        if isinstance(case, dict) and isinstance(case.get("single_monetary_paper_selection"), dict)
    ]
    executable = sum(
        selection.get("entry_execution", {}).get("entry_execution_status") == "executable"
        for selection in selections
    )
    stale_or_missing = sum(
        selection.get("entry_execution", {}).get("entry_execution_status") == "unavailable"
        for selection in selections
    )
    missing_entry_proof = len(selections) - executable - stale_or_missing
    positions = state.get("positions") if isinstance(state.get("positions"), dict) else {}
    replacement_seen = sum(
        bool(position.get("replacement_history"))
        for position in positions.values() if isinstance(position, dict)
    )
    missing_bid = sum(
        bool(position.get("missing_bid_observations"))
        for position in positions.values() if isinstance(position, dict)
    )
    gate = forward.get("evidence_gate") if isinstance(forward.get("evidence_gate"), dict) else {}
    closed = int(gate.get("eligible_officially_closed") or 0)
    safety = board.get("safety") if isinstance(board.get("safety"), dict) else {}
    v12_events = v12.get("events") if isinstance(v12.get("events"), list) else []
    v12_four_way = sum(
        set((event.get("alternatives") or {}))
        == {"current_yes", "current_no", "higher_step_1_yes", "higher_step_2_yes"}
        for event in v12_events if isinstance(event, dict)
    )
    v12_generation_linked = sum(
        bool(event.get("capture_generation_id"))
        for event in v12_events if isinstance(event, dict)
    )
    v12_retained = sum(
        event.get("all_observations_retained") is True
        for event in v12_events if isinstance(event, dict)
    )
    v12_replay_ready = int((v12.get("summary") or {}).get("replay_ready") or 0)
    v12_shadow_selections = int((v12.get("summary") or {}).get("shadow_selections") or 0)
    v12_journal = v12.get("journal") if isinstance(v12.get("journal"), dict) else {}
    journal_record_id = str(v12_journal.get("record_id") or "")
    journal_state_record_id = str(v12_journal_state.get("last_record_id") or "")
    journal_path = Path(str(v12_journal_state.get("last_journal_path") or ""))
    journal_file_present = bool(
        journal_path.is_file() and journal_path.stat().st_size > 0
    ) if str(journal_path) not in {"", "."} else False
    journal_linked = bool(
        journal_record_id
        and journal_record_id == journal_state_record_id
        and int(v12_journal_state.get("records") or 0) > 0
        and journal_file_present
    )
    v11_expected_positions = sum(
        len(value)
        for key, value in v11_state.items()
        if key in {"closed", "active"} and isinstance(value, dict)
    )
    master_v11 = (
        ((master.get("summary") or {}).get("by_version") or {}).get("v11") or {}
    )
    master_v11_positions = int(master_v11.get("positions") or 0)
    v11_manifest_present = any(
        isinstance(row, dict) and row.get("model_version") == "v11"
        for row in master.get("source_manifests") or []
    )
    v11_state_weather_confirmed = sum(
        isinstance(row, dict)
        and row.get("official_weather_result_confirmed") is True
        for row in (v11_state.get("closed") or {}).values()
    )
    master_v11_rows = [
        row
        for row in master.get("rows") or []
        if isinstance(row, dict) and row.get("model_version") == "v11"
    ]
    master_v11_weather_confirmed = sum(
        ((row.get("evidence") or {}).get("official_weather_result_confirmed")) is True
        for row in master_v11_rows
    )
    v11_master_linked = bool(
        v11_manifest_present
        and master_v11_positions == v11_expected_positions
        and master_v11_weather_confirmed == v11_state_weather_confirmed
    )
    closeout_passports = (
        official_closeouts.get("passports")
        if isinstance(official_closeouts.get("passports"), dict)
        else {}
    )
    closeout_proven = sum(
        isinstance(row, dict)
        and row.get("status") == "PROVEN"
        and row.get("source_finalized") is True
        and row.get("date_aligned") is True
        and row.get("station_aligned") is True
        and row.get("official_daily_max_c") is not None
        for row in closeout_passports.values()
    )
    causal_summary = (
        causal_comparison.get("summary")
        if isinstance(causal_comparison.get("summary"), dict)
        else {}
    )
    causal_comparable = int(causal_summary.get("causally_comparable") or 0)
    checks = [
        check(
            "weather_to_book_generation",
            "PROVEN" if atomic_cases else "NO_EVIDENCE",
            "atomic_generation_complete" if atomic_cases else "no_complete_weather_and_four_book_generation",
            {"atomic_complete_cases": atomic_cases, "atomic_rows": atomic.get("summary", {}).get("complete_events")},
        ),
        check(
            "v12_four_way_shadow",
            "PROVEN" if v12_events and v12_four_way == len(v12_events) and v12_retained == len(v12_events) and v12_generation_linked else "NO_EVIDENCE",
            "current_yes_no_plus1_plus2_retained_from_atomic_generation" if v12_generation_linked else "no_generation_linked_v12_four_way_shadow_evidence",
            {
                "events": len(v12_events),
                "four_way_events": v12_four_way,
                "generation_linked_events": v12_generation_linked,
                "all_observations_retained_events": v12_retained,
                "shadow_selections": v12_shadow_selections,
            },
        ),
        check(
            "v12_promotion_gate",
            "NO_EVIDENCE",
            "shadow_only_requires_replay_and_20_new_official_closures",
            {
                "causal_replay_ready_events": v12_replay_ready,
                "required_new_official_closures": 20,
                "paper_version_created": False,
            },
        ),
        check(
            "v12_decision_journal",
            "PROVEN" if journal_linked else "NO_EVIDENCE",
            "latest_v12_decision_content_addressed_in_append_only_journal"
            if journal_linked
            else "latest_v12_decision_not_proven_in_journal",
            {
                "latest_record_id": journal_record_id or None,
                "state_record_id": journal_state_record_id or None,
                "journal_records": int(v12_journal_state.get("records") or 0),
                "journal_file_present": journal_file_present,
            },
        ),
        check(
            "v11_master_accounting",
            "PROVEN" if v11_master_linked else "NO_EVIDENCE",
            "v11_state_positions_match_versioned_master_ledger"
            if v11_master_linked
            else "v11_state_not_proven_in_master_ledger",
            {
                "v11_state_positions": v11_expected_positions,
                "master_v11_positions": master_v11_positions,
                "v11_source_manifest_present": v11_manifest_present,
                "v11_state_weather_confirmed": v11_state_weather_confirmed,
                "master_v11_weather_confirmed": master_v11_weather_confirmed,
            },
        ),
        check(
            "official_weather_closeout_passports",
            "PROVEN" if closeout_proven else "NO_EVIDENCE",
            "station_date_official_daily_max_finalized_and_archived"
            if closeout_proven
            else "no_finalized_station_date_official_weather_closeout",
            {
                "requested": len(closeout_passports),
                "proven": closeout_proven,
                "no_evidence": len(closeout_passports) - closeout_proven,
            },
        ),
        check(
            "v11_v12_causal_comparison",
            "PROVEN" if causal_comparable else "NO_EVIDENCE",
            "same_station_date_v12_evidence_existed_before_v11_entry"
            if causal_comparable
            else "no_same_event_v12_record_known_at_or_before_v11_entry",
            {
                "v11_positions": int(causal_summary.get("v11_positions") or 0),
                "causally_comparable": causal_comparable,
                "no_evidence": int(causal_summary.get("no_evidence") or 0),
                "v12_scored": int(causal_summary.get("v12_scored") or 0),
            },
        ),
        check(
            "book_to_entry",
            "PROVEN" if executable else "NO_EVIDENCE",
            "fresh_executable_entry_present" if executable else "no_fresh_executable_entry; observations retained",
            {"selections": len(selections), "executable": executable, "unavailable_stale_or_missing": stale_or_missing, "missing_entry_execution_proof": missing_entry_proof},
        ),
        check(
            "replacement_economics",
            "PROVEN" if replacement_seen else "NO_EVIDENCE",
            "real_bid_ask_depth_fee_replacement_recorded" if replacement_seen else "no_completed_replacement_with_real_bid_ask_depth_fee",
            {"positions": len(positions), "completed_replacements": replacement_seen, "missing_bid_positions": missing_bid},
        ),
        check(
            "official_outcome_to_pnl",
            "PROVEN" if closed else "NO_EVIDENCE",
            "officially_closed_position_has_accounting" if closed else "no_new_officially_closed_v10_position",
            {"eligible_officially_closed": closed, "required_closed": gate.get("required_closed"), "independent_days": gate.get("independent_days")},
        ),
        check(
            "safety_boundary",
            "PROVEN" if safety == {"paper_only": True, "telegram_sent": False, "orders_sent": False, "live_changed": False, "risk_changed": False} else "BROKEN",
            "paper_shadow_only" if safety == {"paper_only": True, "telegram_sent": False, "orders_sent": False, "live_changed": False, "risk_changed": False} else "missing_or_changed_paper_safety_declaration",
            safety,
        ),
        check(
            "change_gate",
            "PROVEN" if forward.get("formula_changed") is False and forward.get("decision_influence") is False else "BROKEN",
            "formula_frozen_and_forward_observation_only" if forward else "missing_forward_change_gate_proof",
            {"formula_changed": forward.get("formula_changed"), "decision_influence": forward.get("decision_influence"), "mode": (forward.get("operational_control") or {}).get("new_position_mode")},
        ),
    ]
    states = [row["state"] for row in checks]
    overall = "BROKEN" if "BROKEN" in states else "NEEDS_EVIDENCE" if "NO_EVIDENCE" in states else "PROVEN"
    return {
        "schema_version": "paper_evidence_health_v1",
        "generated_at_utc": now.astimezone(timezone.utc).isoformat(),
        "overall_status": overall,
        "checks": checks,
        "policy": "read_only; missing evidence is never treated as success; all observations remain retained",
        "safety": {"paper_only": True, "telegram_sent": False, "orders_sent": False, "live_changed": False, "risk_changed": False},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = build(args.outputs)
    output = args.output or args.outputs / "PAPER_EVIDENCE_HEALTH.json"
    atomic_json(output, report)
    print(json.dumps({"overall_status": report["overall_status"], "checks": report["checks"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
