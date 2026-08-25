#!/usr/bin/env python3
"""Daily read-only proof health for the paper/shadow chain.

This report is intentionally stricter than an availability dashboard: absent
proof is reported as ``NO_EVIDENCE`` and can never be rendered as success.
It reads already-produced artifacts and has no route to orders, risk, live
trading, or Telegram.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.build_city_station_day_health import (  # noqa: E402
    atomic_text as city_station_day_atomic_text,
    build as build_city_station_day_health,
    markdown as city_station_day_markdown,
)

TRACKED_BOOK_TRANSITION_GRACE_MINUTES = 6.0
STORAGE_WARNING_PERCENT = 80.0
STORAGE_CRITICAL_PERCENT = 92.0
JOURNAL_ARCHIVE_MAX_AGE_MINUTES = 36.0 * 60.0
EXECUTOR_RUNTIME_MAX_AGE_MINUTES = 15.0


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


def file_sha256(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def age_minutes(value: Any, now: datetime) -> float | None:
    try:
        observed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if observed.tzinfo is None:
        observed = observed.replace(tzinfo=timezone.utc)
    return max(0.0, (now - observed.astimezone(timezone.utc)).total_seconds() / 60.0)


def timestamp_not_future(value: Any, now: datetime) -> bool:
    try:
        observed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if observed.tzinfo is None:
        observed = observed.replace(tzinfo=timezone.utc)
    return observed.astimezone(timezone.utc) <= now.astimezone(timezone.utc)


def timestamp_in_future(value: Any, now: datetime) -> bool:
    try:
        observed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if observed.tzinfo is None:
        observed = observed.replace(tzinfo=timezone.utc)
    return observed.astimezone(timezone.utc) > now.astimezone(timezone.utc)


def finite_float(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def latest_screenshot18_replay(outputs: Path) -> tuple[Path | None, dict[str, Any]]:
    """Return the highest immutable replay version, never the newest mtime.

    Historical replay artifacts are intentionally retained.  Copying or
    restoring an older file can refresh its filesystem mtime, so mtime is not
    a safe authority for the causal evidence frontier.
    """

    version_pattern = re.compile(
        r"^screenshot18_causal_replay_v(?P<version>[0-9]+)(?:_[^.]+)?\.json$"
    )
    candidates: list[tuple[int, str, str, Path]] = []
    for path in outputs.glob("screenshot18_causal_replay_v*.json"):
        if not path.is_file():
            continue
        match = version_pattern.match(path.name)
        if match is None:
            continue
        payload = read_json(path)
        candidates.append((
            int(match.group("version")),
            str(payload.get("generated_at_utc") or ""),
            path.name,
            path,
        ))
    if not candidates:
        return None, {}
    _version, _generated_at, _name, path = max(candidates)
    return path, read_json(path)


def build(
    outputs: Path,
    *,
    now: datetime | None = None,
    disk_usage: Any | None = None,
    executor_root: Path | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    executor_root = executor_root or Path("/opt/polymeteo_executor")
    try:
        usage = disk_usage or shutil.disk_usage(outputs)
        disk_total = int(usage.total)
        disk_used = int(usage.used)
        disk_free = int(usage.free)
        disk_used_percent = (
            round(disk_used / disk_total * 100.0, 3) if disk_total else None
        )
    except OSError:
        disk_total = disk_used = disk_free = 0
        disk_used_percent = None
    board = read_json(outputs / "degree_transition_v10_shadow" / "latest.json")
    forward = read_json(outputs / "degree_transition_v10_forward" / "report.json")
    state = read_json(outputs / "degree_transition_v10_forward" / "state.json")
    atomic = read_json(outputs / "atomic_probability_passport" / "latest.json")
    temperature_books_status = read_json(
        outputs / "temperature_ladder_books" / "status.json"
    )
    v12 = read_json(outputs / "source_aligned_v12_shadow" / "latest.json")
    v12_journal_state = read_json(
        outputs / "source_aligned_v12_shadow" / "journal_state.json"
    )
    v11_state = read_json(outputs / "post_peak_upper_no_v11_forward" / "state.json")
    official_closeouts = read_json(outputs / "official_weather_closeouts" / "latest.json")
    operational_edge = read_json(
        outputs / "operational_edge_shadow_v1" / "latest.json"
    )
    operational_edge_age = age_minutes(
        operational_edge.get("generated_at_utc"), now
    )
    operational_edge_health = (
        operational_edge.get("health")
        if isinstance(operational_edge.get("health"), dict) else {}
    )
    operational_edge_input = (
        operational_edge.get("input_coverage")
        if isinstance(operational_edge.get("input_coverage"), dict) else {}
    )
    operational_edge_safe = bool(
        operational_edge.get("schema_version") == "operational_edge_shadow_report_v1"
        and operational_edge.get("status") == "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE"
        and operational_edge_health.get("state_integrity") == "PROVEN"
        and operational_edge_health.get("contract_active") is True
        and operational_edge_health.get("forward_only") is True
        and operational_edge_input.get("status") == "PROVEN"
        and operational_edge_input.get("divergence_state_present") is True
        and operational_edge_input.get("card_journal_present") is True
        and operational_edge_input.get("legacy_canary_fast_input_disabled") is True
        and operational_edge_input.get("fast_input_policy")
        == "PROOF_ELIGIBLE_SOURCE_DIVERGENCE_FAST_OPEN_EXACT_BOOK"
        and all(
            int(operational_edge_health.get(name) or 0) == 0
            for name in (
                "main_owner_mutations", "main_position_mutations",
                "main_pnl_mutations", "owner_blocked_shadow_mutations",
                "live_order_mutations", "telegram_mutations",
            )
        )
    )
    operational_edge_fresh = bool(
        operational_edge_age is not None and operational_edge_age <= 10.0
        and timestamp_not_future(operational_edge.get("generated_at_utc"), now)
    )
    source_divergence = read_json(
        outputs / "source_divergence_shadow_v1" / "latest.json"
    )
    source_divergence_age = age_minutes(
        source_divergence.get("generated_at_utc"), now
    )
    source_divergence_input = (
        source_divergence.get("input_coverage")
        if isinstance(source_divergence.get("input_coverage"), dict) else {}
    )
    source_divergence_safe = bool(
        source_divergence.get("schema_version") == "source_divergence_shadow_report_v1"
        and source_divergence.get("status") == "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE"
        and source_divergence.get("trading_mutations") == 0
        and source_divergence.get("main_strategy_influence") is False
        and source_divergence.get("shadow_economics_label") == "SHADOW ONLY"
        and source_divergence_input.get("status") == "PROVEN"
    )
    source_divergence_fresh = bool(
        source_divergence_age is not None and source_divergence_age <= 10.0
        and timestamp_not_future(source_divergence.get("generated_at_utc"), now)
    )
    source_lead = read_json(outputs / "source_lead_shadow_v1" / "latest.json")
    source_lead_age = age_minutes(source_lead.get("generated_at_utc"), now)
    source_lead_health = (
        source_lead.get("health") if isinstance(source_lead.get("health"), dict) else {}
    )
    source_lead_input = (
        source_lead.get("input_coverage")
        if isinstance(source_lead.get("input_coverage"), dict) else {}
    )
    source_lead_safe = bool(
        source_lead.get("schema_version") == "source_lead_shadow_report_v1"
        and source_lead.get("status") == "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE"
        and source_lead_health.get("state_integrity") == "PROVEN"
        and source_lead_health.get("forward_only") is True
        and int(source_lead_health.get("trading_mutations") or 0) == 0
        and int(source_lead_health.get("main_pnl_mutations") or 0) == 0
        and int(source_lead_health.get("live_order_mutations") or 0) == 0
        and source_lead.get("pnl_double_counted") == 0
        and source_lead_input.get("status") == "PROVEN"
    )
    source_lead_fresh = bool(
        source_lead_age is not None and source_lead_age <= 10.0
        and timestamp_not_future(source_lead.get("generated_at_utc"), now)
    )
    journal_archive = read_json(outputs / "JOURNAL_ARCHIVE_REPORT.json")
    journal_archive_age = age_minutes(journal_archive.get("generated_at_utc"), now)
    journal_archive_timestamp_causal = timestamp_not_future(
        journal_archive.get("generated_at_utc"), now
    )
    journal_archive_errors = int(journal_archive.get("error_count") or 0)
    journal_archive_retryable = int(journal_archive.get("retryable_count") or 0)
    journal_archive_retryable_bytes = int(
        journal_archive.get("retryable_bytes") or 0
    )
    journal_archive_apply = journal_archive.get("mode") == "apply"
    journal_archive_fresh = bool(
        journal_archive_age is not None
        and journal_archive_age <= JOURNAL_ARCHIVE_MAX_AGE_MINUTES
        and journal_archive_timestamp_causal
    )
    city_station_day = build_city_station_day_health(
        atomic,
        read_json(ROOT / "config" / "peak_timing_profiles.json"),
        official_closeouts,
        read_json(outputs / "peak_timing_shadow_v2" / "state.json"),
    )
    causal_comparison = read_json(
        outputs / "v11_v12_causal_comparison" / "latest.json"
    )
    v12_forward_score = read_json(
        outputs / "source_aligned_v12_forward_score" / "latest.json"
    )
    v12_replacement_observer = read_json(
        outputs / "v12_replacement_economics_observer" / "latest.json"
    )
    runtime_topology = read_json(outputs / "runtime_topology_audit" / "latest.json")
    runtime_code_identity = read_json(
        outputs / "runtime_code_identity" / "latest.json"
    )
    master = read_json(outputs / "project_paper_accounting" / "master.json")
    airport_transition = read_json(
        outputs / "airport_degree_transition_shadow_v1" / "latest.json"
    )
    airport_transition_health = read_json(
        outputs / "airport_degree_transition_shadow_v1" / "health.json"
    )
    airport_transition_state = read_json(
        outputs / "airport_degree_transition_shadow_v1" / "state.json"
    )
    airport_transition_index = read_json(
        outputs / "airport_degree_transition_shadow_v1" / "journal" / "index.json"
    )
    executor_sync = read_json(outputs / "executor_state_sync_status.json")
    executor_minute = read_json(executor_root / "runtime" / "polymeteo_minute_state.json")
    executor_sync_age = age_minutes(executor_sync.get("synced_at_utc"), now)
    executor_minute_age = age_minutes(executor_minute.get("generated_at"), now)
    executor_sync_causal = timestamp_not_future(executor_sync.get("synced_at_utc"), now)
    executor_minute_causal = timestamp_not_future(executor_minute.get("generated_at"), now)
    executor_minute_overall = str(executor_minute.get("overall_status") or "").lower()
    executor_issues = executor_minute.get("issues") if isinstance(executor_minute.get("issues"), dict) else {}
    executor_memory = (
        ((executor_minute.get("resources") or {}).get("memory") or {})
        if isinstance(executor_minute.get("resources"), dict)
        else {}
    )
    executor_runtime_broken = bool(
        executor_minute
        and (
            not executor_minute_causal
            or executor_minute_overall == "alert"
            or executor_issues.get("cycle_missing") is True
            or str(executor_memory.get("status") or "").lower() == "alert"
        )
    )
    executor_runtime_proven = bool(
        executor_sync.get("status") == "ok"
        and executor_sync_causal
        and executor_sync_age is not None
        and executor_sync_age <= EXECUTOR_RUNTIME_MAX_AGE_MINUTES
        and executor_minute_overall == "healthy"
        and executor_minute_causal
        and executor_minute_age is not None
        and executor_minute_age <= EXECUTOR_RUNTIME_MAX_AGE_MINUTES
        and executor_issues.get("cycle_missing") is False
        and str(executor_memory.get("status") or "").lower() not in {"alert", "degraded"}
    )
    airport_active_entry_audit = read_json(
        outputs / "airport_degree_transition_shadow_v1" / "active_entry_audit.json"
    )
    airport_current_contract_replay = read_json(
        outputs
        / "airport_degree_transition_shadow_v1"
        / "replays"
        / "latest.json"
    )
    screenshot18_replay_path, screenshot18_replay = latest_screenshot18_replay(
        outputs
    )
    screenshot18_rows = (
        screenshot18_replay.get("case_results")
        if isinstance(screenshot18_replay.get("case_results"), list)
        else []
    )
    screenshot18_case_count = int(screenshot18_replay.get("case_count") or 0)
    screenshot18_causal_proven = sum(
        isinstance(row, dict)
        and row.get("causal_replay_input_status") == "PROVEN"
        for row in screenshot18_rows
    )
    screenshot18_official_weather = sum(
        isinstance(row, dict)
        and row.get("official_weather_final_status") == "PROVEN"
        for row in screenshot18_rows
    )
    screenshot18_official_market = sum(
        isinstance(row, dict)
        and row.get("official_market_settlement_status") == "PROVEN"
        for row in screenshot18_rows
    )
    screenshot18_missing_input_counts: dict[str, int] = {}
    screenshot18_no_evidence_station_dates: list[dict[str, Any]] = []
    for row in screenshot18_rows:
        if not isinstance(row, dict):
            continue
        missing = [
            str(value) for value in row.get("missing_input_evidence") or []
            if str(value)
        ]
        for value in missing:
            screenshot18_missing_input_counts[value] = (
                screenshot18_missing_input_counts.get(value, 0) + 1
            )
        if row.get("causal_replay_input_status") != "PROVEN":
            screenshot18_no_evidence_station_dates.append({
                "station": row.get("icao") or row.get("station"),
                "local_date": row.get("local_date"),
                "missing_input_evidence": missing,
            })
    screenshot18_safety = (
        screenshot18_replay.get("safety")
        if isinstance(screenshot18_replay.get("safety"), dict)
        else {}
    )
    screenshot18_input_provenance = (
        screenshot18_replay.get("input_provenance")
        if isinstance(screenshot18_replay.get("input_provenance"), dict)
        else {}
    )
    screenshot18_export_manifest = (
        screenshot18_input_provenance.get("atomic_export_manifest")
        if isinstance(
            screenshot18_input_provenance.get("atomic_export_manifest"), dict
        )
        else {}
    )
    screenshot18_source_inputs_proven = (
        screenshot18_export_manifest.get("status") == "PROVEN"
        and screenshot18_export_manifest.get(
            "source_input_provenance_status"
        ) == "PROVEN"
    )
    screenshot18_integrity_broken = bool(screenshot18_replay) and (
        screenshot18_case_count != 18
        or len(screenshot18_rows) != 18
        or screenshot18_replay.get("negative_set_preserved") is not True
        or screenshot18_replay.get("winner_only_selection") is not False
        or screenshot18_safety != {
            "live_changed": False,
            "orders_sent": False,
            "paper_only": True,
            "risk_changed": False,
            "shadow_only": True,
            "telegram_sent": False,
        }
    )
    screenshot18_complete = bool(screenshot18_replay) and (
        not screenshot18_integrity_broken
        and screenshot18_causal_proven == 18
        and screenshot18_official_weather == 18
        and screenshot18_official_market == 18
        and screenshot18_source_inputs_proven
    )
    replacement_observer_summary = (
        v12_replacement_observer.get("summary")
        if isinstance(v12_replacement_observer.get("summary"), dict)
        else {}
    )
    replacement_observer_safety = (
        v12_replacement_observer.get("safety")
        if isinstance(v12_replacement_observer.get("safety"), dict)
        else {}
    )
    replacement_observer_broken = bool(v12_replacement_observer) and (
        v12_replacement_observer.get("status") == "BROKEN"
        or replacement_observer_safety != {
            "paper_only": True,
            "shadow_only": True,
            "decision_influence": False,
            "telegram_sent": False,
            "orders_sent": False,
            "live_changed": False,
            "risk_changed": False,
        }
    )
    replacement_observer_proven = (
        bool(v12_replacement_observer)
        and not replacement_observer_broken
        and v12_replacement_observer.get("evidence_status") == "PROVEN"
        and int(replacement_observer_summary.get("proven_replacements") or 0) > 0
    )
    airport_state_path = outputs / "airport_degree_transition_shadow_v1" / "state.json"
    airport_state_sha256 = file_sha256(airport_state_path)
    cases = board.get("cases") if isinstance(board.get("cases"), list) else []
    atomic_cases = sum(case.get("atomic_generation_status") == "complete" for case in cases if isinstance(case, dict))
    selections = [
        case.get("single_monetary_paper_selection")
        for case in cases
        if isinstance(case, dict) and isinstance(case.get("single_monetary_paper_selection"), dict)
    ]
    observation_only_selections = [
        selection for selection in selections
        if selection.get("selection_status")
        == "best_executable_shadow_observation"
    ]
    entry_decision_selections = [
        selection for selection in selections
        if selection not in observation_only_selections
    ]
    executable = sum(
        selection.get("entry_execution", {}).get("entry_execution_status") == "executable"
        for selection in entry_decision_selections
    )
    stale_or_missing = sum(
        selection.get("entry_execution", {}).get("entry_execution_status") == "unavailable"
        for selection in entry_decision_selections
    )
    missing_entry_proof = (
        len(entry_decision_selections) - executable - stale_or_missing
    )
    legacy_v10_positions = (
        state.get("positions") if isinstance(state.get("positions"), dict) else {}
    )
    airport_replacement_positions = {
        **(
            airport_transition_state.get("active_positions")
            if isinstance(airport_transition_state.get("active_positions"), dict)
            else {}
        ),
        **(
            airport_transition_state.get("closed_positions")
            if isinstance(airport_transition_state.get("closed_positions"), dict)
            else {}
        ),
    }
    replacement_seen = sum(
        len(position.get("replacement_history") or [])
        for position in airport_replacement_positions.values()
        if isinstance(position, dict)
    )
    missing_bid = sum(
        bool(position.get("missing_bid_observations"))
        for position in airport_replacement_positions.values()
        if isinstance(position, dict)
    )
    legacy_v10_replacement_positions = sum(
        bool(position.get("replacement_history"))
        for position in legacy_v10_positions.values()
        if isinstance(position, dict)
    )
    airport_entry_receipt_rows = [
        position.get("entry_execution_receipt") or {}
        for position in airport_replacement_positions.values()
        if isinstance(position, dict)
    ]
    airport_entry_receipt_invalid = 0
    airport_entry_receipt_proven = 0
    for receipt in airport_entry_receipt_rows:
        if not receipt:
            continue
        material = {k: v for k, v in receipt.items() if k != "receipt_sha256"}
        valid = bool(
            receipt.get("version")
            == "airport_transition_entry_execution_receipt_v1"
            and receipt.get("receipt_sha256") == hashlib.sha256(
                json.dumps(
                    material, ensure_ascii=False, sort_keys=True,
                    separators=(",", ":"),
                ).encode()
            ).hexdigest()
            and (receipt.get("quote") or {}).get("best_ask") is not None
            and (receipt.get("quote") or {}).get("ask_depth_usd") is not None
            and "best_bid" in (receipt.get("quote") or {})
            and "spread" in (receipt.get("quote") or {})
            and (receipt.get("fill") or {}).get("fully_filled") is True
            and (receipt.get("freshness") or {}).get("status") == "fresh"
            and receipt.get("entry_fee_usd") is not None
        )
        airport_entry_receipt_invalid += not valid
        airport_entry_receipt_proven += valid and receipt.get("status") == "PROVEN"
    gate = forward.get("evidence_gate") if isinstance(forward.get("evidence_gate"), dict) else {}
    closed = int(gate.get("eligible_officially_closed") or 0)
    independent_days = int(gate.get("independent_days") or 0)
    required_closed = int(gate.get("required_closed") or 20)
    required_days = int(gate.get("required_days") or 3)
    outcome_gate_counts_met = (
        closed >= required_closed and independent_days >= required_days
    )
    reported_outcome_gate_met = gate.get("met")
    outcome_gate_contract_broken = (
        isinstance(reported_outcome_gate_met, bool)
        and reported_outcome_gate_met != outcome_gate_counts_met
    )
    outcome_gate_proven = (
        outcome_gate_counts_met and not outcome_gate_contract_broken
    )
    safety = board.get("safety") if isinstance(board.get("safety"), dict) else {}
    v12_events = v12.get("events") if isinstance(v12.get("events"), list) else []
    v12_required_events = [
        event for event in v12_events
        if isinstance(event, dict) and event.get("source_status") != "future_event_pending"
    ]
    v12_future_events = len(v12_events) - len(v12_required_events)
    v12_four_way = sum(
        set((event.get("alternatives") or {}))
        == {"current_yes", "current_no", "higher_step_1_yes", "higher_step_2_yes"}
        for event in v12_required_events
    )
    v12_generation_linked = sum(
        bool(event.get("capture_generation_id"))
        for event in v12_required_events
    )
    v12_retained = sum(
        event.get("all_observations_retained") is True
        for event in v12_required_events
    )
    v12_replay_ready = int((v12.get("summary") or {}).get("replay_ready") or 0)
    v12_shadow_selections = int((v12.get("summary") or {}).get("shadow_selections") or 0)
    atomic_events = (
        atomic.get("events") if isinstance(atomic.get("events"), list) else []
    )
    atomic_tracked_quotes = [
        (event, quote)
        for event in atomic_events
        if isinstance(event, dict)
        for quote in event.get("retained_position_quotes") or []
        if isinstance(quote, dict)
        and quote.get("tracked_shadow_position") is True
    ]
    v12_tracked_quotes = [
        (event, quote)
        for event in v12_events
        if isinstance(event, dict)
        for quote in event.get("retained_position_quotes") or []
        if isinstance(quote, dict)
        and quote.get("tracked_shadow_position") is True
    ]
    tracked_targets = int(
        temperature_books_status.get("tracked_shadow_position_targets") or 0
    )
    tracked_books_ok = int(
        temperature_books_status.get("tracked_shadow_position_books_ok") or 0
    )
    tracked_books_missing = int(
        temperature_books_status.get("tracked_shadow_position_books_missing") or 0
    )
    tracked_generation = str(
        temperature_books_status.get("capture_generation_id") or ""
    )
    atomic_generation = str(atomic.get("capture_generation_id") or "")
    v12_generation = str(v12.get("capture_generation_id") or "")
    tracked_capture_time = (
        temperature_books_status.get("captured_at_utc")
        or temperature_books_status.get("generated_at_utc")
    )
    atomic_tracked_time = (
        atomic.get("generated_at_utc") or atomic.get("captured_at_utc")
    )
    v12_tracked_time = (
        v12.get("generated_at_utc") or v12.get("captured_at_utc")
    )
    tracked_capture_age = age_minutes(tracked_capture_time, now)
    atomic_tracked_age = age_minutes(atomic_tracked_time, now)
    v12_tracked_age = age_minutes(v12_tracked_time, now)
    tracked_book_timestamps_not_future = all(
        timestamp_not_future(value, now)
        for value in (
            tracked_capture_time, atomic_tracked_time, v12_tracked_time
        )
    )
    tracked_book_timestamp_future = any(
        timestamp_in_future(value, now)
        for value in (
            tracked_capture_time, atomic_tracked_time, v12_tracked_time
        )
    )

    def alternative_tokens(event: dict[str, Any]) -> set[str]:
        return {
            str((alternative.get("quote") or {}).get("token_id") or "")
            for alternative in (event.get("alternatives") or {}).values()
            if isinstance(alternative, dict)
        }

    def ladder_role_tokens(event: dict[str, Any]) -> set[str]:
        return {
            str(role.get("token_id") or "")
            for role in (event.get("ladder_roles") or {}).values()
            if isinstance(role, dict)
        }

    def tracked_quote_identity(
        event: dict[str, Any], quote: dict[str, Any]
    ) -> tuple[str, str, str, str]:
        return (
            str(event.get("station") or event.get("icao") or ""),
            str(event.get("local_date") or event.get("market_date") or ""),
            str(quote.get("token_id") or ""),
            str(quote.get("capture_generation_id") or ""),
        )

    atomic_tracked_identities = {
        tracked_quote_identity(event, quote)
        for event, quote in atomic_tracked_quotes
    }
    v12_tracked_identities = {
        tracked_quote_identity(event, quote)
        for event, quote in v12_tracked_quotes
    }

    tracked_quote_contract_violations = [
        {
            "station": event.get("station") or event.get("icao"),
            "local_date": event.get("local_date"),
            "token_id": quote.get("token_id"),
            "reason": "retained_quote_contract_mismatch",
        }
        for event, quote in atomic_tracked_quotes
        if (
            quote.get("decision_influence") is not False
            or not quote.get("capture_generation_id")
            or quote.get("capture_generation_id")
            != event.get("capture_generation_id")
            or (
                quote.get("market_roster_target") is False
                and str(quote.get("token_id") or "")
                in ladder_role_tokens(event)
            )
        )
    ]
    tracked_v12_contract_violations = [
        {
            "station": event.get("station"),
            "local_date": event.get("local_date"),
            "token_id": quote.get("token_id"),
            "reason": "v12_retained_quote_contract_mismatch",
        }
        for event, quote in v12_tracked_quotes
        if (
            quote.get("decision_influence") is not False
            or not quote.get("capture_generation_id")
            or quote.get("capture_generation_id")
            != event.get("capture_generation_id")
            or (
                quote.get("market_roster_target") is False
                and str(quote.get("token_id") or "")
                in alternative_tokens(event)
            )
        )
    ]
    tracked_book_continuity_raw_broken = bool(
        tracked_quote_contract_violations
        or tracked_v12_contract_violations
        or tracked_books_ok + tracked_books_missing != tracked_targets
        or (
            tracked_books_missing == 0
            and (
                len(atomic_tracked_quotes) != tracked_targets
                or len(v12_tracked_quotes) != tracked_targets
            )
        )
        or len(atomic_tracked_identities) != len(atomic_tracked_quotes)
        or len(v12_tracked_identities) != len(v12_tracked_quotes)
        or atomic_tracked_identities != v12_tracked_identities
        or tracked_book_timestamp_future
        or (
            tracked_targets > 0
            and tracked_books_missing == 0
            and not (
                tracked_generation
                and tracked_generation == atomic_generation == v12_generation
            )
        )
    )
    tracked_generation_ids = {
        tracked_generation, atomic_generation, v12_generation
    }
    tracked_book_transition_ages = (
        tracked_capture_age, atomic_tracked_age, v12_tracked_age
    )
    tracked_book_transition_pending = bool(
        tracked_book_continuity_raw_broken
        and "" not in tracked_generation_ids
        and len(tracked_generation_ids) > 1
        and not tracked_quote_contract_violations
        and not tracked_v12_contract_violations
        and len(atomic_tracked_identities) == len(atomic_tracked_quotes)
        and len(v12_tracked_identities) == len(v12_tracked_quotes)
        and all(age is not None for age in tracked_book_transition_ages)
        and tracked_book_timestamps_not_future
        and max(float(age) for age in tracked_book_transition_ages)
        <= TRACKED_BOOK_TRANSITION_GRACE_MINUTES
    )
    tracked_book_continuity_broken = bool(
        tracked_book_continuity_raw_broken
        and not tracked_book_transition_pending
    )
    tracked_book_continuity_proven = bool(
        tracked_targets > 0
        and not tracked_book_continuity_broken
        and not tracked_book_transition_pending
        and tracked_books_ok == tracked_targets
        and tracked_books_missing == 0
        and tracked_book_timestamps_not_future
    )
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
    airport_generation = str(airport_transition.get("capture_generation_id") or "")
    airport_state_generation = str(
        airport_transition_state.get("last_capture_generation_id") or ""
    )
    airport_generated_time = airport_transition.get("generated_at_utc")
    master_generated_time = master.get("generated_at_utc")
    airport_age = age_minutes(airport_generated_time, now)
    master_age = age_minutes(master_generated_time, now)
    input_snapshot_timestamps_not_future = all(
        timestamp_not_future(value, now)
        for value in (airport_generated_time, master_generated_time)
    )
    input_snapshot_timestamp_future = any(
        timestamp_in_future(value, now)
        for value in (airport_generated_time, master_generated_time)
    )
    master_airport_manifest = next(
        (
            row for row in master.get("source_manifests") or []
            if isinstance(row, dict)
            and row.get("model_version") == "airport_transition_shadow_v1"
        ),
        {},
    )
    master_airport_state_sha256 = str(master_airport_manifest.get("sha256") or "")
    airport_generation_aligned = bool(
        airport_generation and airport_generation == airport_state_generation
    )
    airport_master_snapshot_aligned = bool(
        airport_state_sha256
        and airport_state_sha256 == master_airport_state_sha256
    )
    current_input_ages = [age for age in (airport_age, master_age) if age is not None]
    input_snapshot_fresh = bool(
        len(current_input_ages) == 2 and max(current_input_ages) <= 15.0
    )
    input_snapshot_mismatch = bool(
        (airport_generation and airport_state_generation and not airport_generation_aligned)
        or (
            airport_state_sha256
            and master_airport_state_sha256
            and not airport_master_snapshot_aligned
        )
    )
    input_snapshot_transition_pending = bool(
        input_snapshot_mismatch
        and airport_age is not None
        and master_age is not None
        and input_snapshot_timestamps_not_future
        and max(airport_age, master_age)
        <= TRACKED_BOOK_TRANSITION_GRACE_MINUTES
    )
    input_snapshot_broken = bool(
        (input_snapshot_mismatch or input_snapshot_timestamp_future)
        and not input_snapshot_transition_pending
    )
    airport_health_invariants = {
        str(row.get("invariant")): str(row.get("status"))
        for row in airport_transition_health.get("invariants") or []
        if isinstance(row, dict)
    }
    airport_required_proven = {
        "one_monetary_action_per_station_date_generation",
        "stale_over_5m_not_executable",
        "nonfresh_quote_not_executable",
        "missing_bid_not_fabricated",
        "position_exit_quote_freshness",
        "active_position_current_weather_alignment",
    }
    airport_broken = sorted(
        name for name, status in airport_health_invariants.items()
        if status == "BROKEN"
    )
    airport_technical_ok = bool(
        airport_transition
        and airport_transition_health
        and not airport_broken
        and all(
            airport_health_invariants.get(name) == "PROVEN"
            for name in airport_required_proven
        )
    )
    airport_generation_records = (
        airport_transition_index.get("generation_records")
        if isinstance(airport_transition_index.get("generation_records"), dict)
        else {}
    )
    airport_journal_linked = bool(
        airport_generation
        and airport_generation in airport_generation_records
        and int(airport_transition_index.get("journal_rows") or 0) > 0
    )
    airport_active = (
        airport_transition_state.get("active_positions")
        if isinstance(airport_transition_state.get("active_positions"), dict)
        else {}
    )
    airport_closed = (
        airport_transition_state.get("closed_positions")
        if isinstance(airport_transition_state.get("closed_positions"), dict)
        else {}
    )
    master_airport = (
        ((master.get("summary") or {}).get("by_version") or {}).get(
            "airport_transition_shadow_v1"
        ) or {}
    )
    master_airport_rows = [
        row for row in master.get("rows") or []
        if isinstance(row, dict)
        and row.get("model_version") == "airport_transition_shadow_v1"
    ]
    master_airport_position_rows = [
        row for row in master_airport_rows
        if row.get("accounting_component") in {None, "position_current_leg"}
    ]
    master_airport_pnl = round(sum(
        float(row.get("pnl_after_costs_usd") or 0.0)
        for row in master_airport_rows if row.get("closed") is True
    ), 8)
    state_airport_pnl = round(
        float(airport_transition_state.get("realized_pnl_usd") or 0.0), 8
    )
    airport_master_linked = bool(
        airport_transition_state
        and len(master_airport_position_rows)
        == len(airport_active) + len(airport_closed)
        and sum(row.get("closed") is True for row in master_airport_position_rows)
        == len(airport_closed)
        and abs(master_airport_pnl - state_airport_pnl) <= 1e-8
    )
    airport_master_observed = bool(airport_transition_state and master_airport)
    airport_master_transition_pending = bool(
        airport_master_observed
        and not airport_master_linked
        and input_snapshot_transition_pending
    )
    airport_closed_valid = bool(
        airport_closed
        and all(
            row.get("official_result_confirmed") is True
            and row.get("final_value_per_share") in {0.0, 1.0}
            and row.get("position_pnl_after_costs_usd") is not None
            for row in airport_closed.values()
            if isinstance(row, dict)
        )
    )
    airport_official_losses: list[dict[str, Any]] = []
    airport_loss_class_counts: dict[str, int] = {}
    for exposure_key, position in airport_closed.items():
        if not isinstance(position, dict):
            continue
        pnl = finite_float(position.get("position_pnl_after_costs_usd"))
        if (
            position.get("official_result_confirmed") is not True
            or pnl is None
            or pnl >= 0.0
        ):
            continue
        strategy = str(position.get("strategy") or "")
        contract = (
            position.get("entry_monetary_shadow_contract")
            if isinstance(position.get("entry_monetary_shadow_contract"), dict)
            else {}
        )
        confirmation = (
            contract.get("settlement_source_candidate_confirmation")
            if isinstance(
                contract.get("settlement_source_candidate_confirmation"), dict
            )
            else {}
        )
        source_max = finite_float(confirmation.get("running_daily_max_c"))
        official_final = finite_float(position.get("official_weather_final_c"))
        if (
            strategy == "CONFIRMED_FACT_LAG_YES"
            and confirmation.get("official_history_confirm_status")
            == "current_day_summary_open"
            and source_max is not None
            and official_final is not None
            and source_max > official_final
        ):
            loss_class = "OPEN_DAY_RUNNING_MAX_REVISED_DOWN"
        elif (
            strategy == "POST_PEAK_UPPER_NO"
            and str(position.get("side") or "").upper() == "NO"
            and position.get("final_value_per_share") == 0.0
        ):
            loss_class = "POST_PEAK_CANDIDATE_LATER_REACHED"
        else:
            loss_class = "UNCLASSIFIED"
        airport_loss_class_counts[loss_class] = (
            airport_loss_class_counts.get(loss_class, 0) + 1
        )
        timing = (
            position.get("entry_timing_evidence")
            if isinstance(position.get("entry_timing_evidence"), dict)
            else {}
        )
        airport_official_losses.append({
            "exposure_key": str(exposure_key),
            "strategy": strategy or None,
            "side": position.get("side"),
            "bucket_label": position.get("bucket_label"),
            "entry_phase": timing.get("phase"),
            "entry_minutes_to_peak": timing.get("minutes_to_peak") or {},
            "entry_source_running_max_c": source_max,
            "official_final_c": official_final,
            "pnl_after_costs_usd": pnl,
            "loss_class": loss_class,
            "decision_influence": False,
        })
    airport_unclassified_losses = airport_loss_class_counts.get(
        "UNCLASSIFIED", 0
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
    closeout_no_evidence_rows = [
        row for row in closeout_passports.values()
        if isinstance(row, dict) and row.get("status") != "PROVEN"
    ]
    expected_closeout_pending_reasons = {
        "station_day_registered_closeout_not_due",
        "hko_final_not_published",
        "noaa_wrh_daily_max_preliminary_not_finalized",
    }
    closeout_expected_pending = sum(
        row.get("reason") in expected_closeout_pending_reasons
        for row in closeout_no_evidence_rows
    )
    closeout_observation_only_without_market = sum(
        row.get("reason")
        == "observation_only_station_day_without_market_contract"
        and not row.get("observed_event_slugs")
        and set(row.get("request_origins") or []) == {"observation_board"}
        for row in closeout_no_evidence_rows
    )
    closeout_unexpected_missing = (
        len(closeout_no_evidence_rows)
        - closeout_expected_pending
        - closeout_observation_only_without_market
    )
    closeout_board_summary = (
        official_closeouts.get("summary")
        if isinstance(official_closeouts.get("summary"), dict)
        else {}
    )
    proven_closeout_rows = [
        row for row in closeout_passports.values()
        if isinstance(row, dict)
        and row.get("status") == "PROVEN"
        and row.get("source_finalized") is True
        and row.get("official_daily_max_c") is not None
    ]
    freeze_valid_rows = [
        row for row in proven_closeout_rows
        if row.get("market_contract_freeze_policy")
        == "first_published_value_no_later_revisions"
        and row.get("market_contract_frozen_at_utc")
        and row.get("market_contract_frozen_official_daily_max_c") is not None
        and row.get("market_contract_freeze_evidence_basis")
        == "first_proven_provider_value_observed_by_collector"
        and row.get("market_contract_initial_publication_status")
        in {"PROVEN", "NO_EVIDENCE", "BROKEN"}
    ]
    freeze_invalid = len(proven_closeout_rows) - len(freeze_valid_rows)
    initial_publication_proven = sum(
        row.get("market_contract_initial_publication_status") == "PROVEN"
        for row in freeze_valid_rows
    )
    retained_revision_observations = sum(
        len(row.get("official_source_revision_observations") or [])
        for row in freeze_valid_rows
    )
    first_seen_rows = [
        row for row in freeze_valid_rows
        if row.get("collector_first_seen_final_transition_status") == "PROVEN"
    ]
    invalid_first_seen_rows = [
        row for row in first_seen_rows
        if not isinstance(row.get("collector_first_seen_final_transition"), dict)
        or row["collector_first_seen_final_transition"].get(
            "provider_exact_publication_time_proven"
        ) is not False
        or row["collector_first_seen_final_transition"].get(
            "polling_gap_minutes"
        ) is None
        or finite_float(
            row["collector_first_seen_final_transition"].get(
                "polling_gap_minutes"
            )
        ) is None
        or finite_float(
            row["collector_first_seen_final_transition"].get(
                "polling_gap_minutes"
            )
        ) > 30.0
    ]
    closeout_reconciliations = [
        row.get("market_settlement_reconciliation")
        for row in closeout_passports.values()
        if isinstance(row, dict)
        and row.get("control_case_ids")
        and isinstance(row.get("market_settlement_reconciliation"), dict)
    ]
    reconciliation_broken = sum(
        row.get("status") == "BROKEN" for row in closeout_reconciliations
    )
    reconciliation_proven = sum(
        row.get("status") == "PROVEN" for row in closeout_reconciliations
    )
    wu_identity_rows = [
        row for row in proven_closeout_rows
        if row.get("official_source_family")
        == "wu_web_history_station_observations"
    ]
    wu_identity_broken_rows = [
        row for row in wu_identity_rows
        if row.get("settlement_source_identity_status") == "BROKEN"
    ]
    wu_identity_proven = sum(
        row.get("settlement_source_identity_status") == "PROVEN"
        for row in wu_identity_rows
    )
    divergent_role_rows = [
        row for row in wu_identity_rows
        if str(row.get("station") or "").upper() == "ZGSZ"
    ]
    divergent_role_proven = sum(
        row.get("physical_settlement_role_separation_status") == "PROVEN"
        for row in divergent_role_rows
    )
    divergent_role_broken = [
        row for row in divergent_role_rows
        if row.get("physical_settlement_role_separation_status") == "BROKEN"
    ]
    causal_summary = (
        causal_comparison.get("summary")
        if isinstance(causal_comparison.get("summary"), dict)
        else {}
    )
    causal_comparable = int(causal_summary.get("causally_comparable") or 0)
    v12_forward = (
        v12_forward_score.get("forward")
        if isinstance(v12_forward_score.get("forward"), dict)
        else {}
    )
    v12_forward_summary = (
        v12_forward.get("summary")
        if isinstance(v12_forward.get("summary"), dict)
        else {}
    )
    v12_forward_status = str(v12_forward_score.get("status") or "NO_EVIDENCE")
    v12_forward_promotion = str(
        v12_forward_score.get("promotion_status") or "NO_EVIDENCE"
    )
    v12_forward_decision_evidence_complete = (
        v12_forward_summary.get("decision_evidence_complete") is True
    )
    v12_forward_integrity_proven = bool(
        v12_forward_score
        and v12_forward_status == "PROVEN"
        and v12_forward_score.get("negative_set_preserved") is True
        and v12_forward_score.get("winner_only_selection") is False
        and (v12_forward_score.get("safety") or {}).get("paper_only") is True
        and (v12_forward_score.get("safety") or {}).get("shadow_only") is True
        and (v12_forward_score.get("safety") or {}).get("orders_sent") is False
        and (v12_forward_score.get("safety") or {}).get("telegram_sent") is False
        and (v12_forward_score.get("safety") or {}).get("live_changed") is False
        and (v12_forward_score.get("safety") or {}).get("risk_changed") is False
        and (
            v12_forward_promotion != "PROVEN"
            or v12_forward_decision_evidence_complete
        )
    )
    topology_status = str(runtime_topology.get("status") or "NO_EVIDENCE")
    topology_summary = (
        runtime_topology.get("summary")
        if isinstance(runtime_topology.get("summary"), dict)
        else {}
    )
    runtime_code_identity_status = str(
        runtime_code_identity.get("status") or "NO_EVIDENCE"
    )
    city_summary = city_station_day.get("summary") or {}
    city_current_problem_rows = [
        row for row in city_station_day.get("events") or []
        if isinstance(row, dict)
        and (row.get("source_contract") or {}).get("event_phase") == "current_day"
        and row.get("status") != "PROVEN"
    ]
    city_current_broken = int(city_summary.get("current_day_broken") or 0)
    city_current_no_evidence = int(city_summary.get("current_day_no_evidence") or 0)
    city_current_events = int(city_summary.get("current_day_events") or 0)
    city_current_rollover_pending = sum(
        (row.get("source_contract") or {}).get("actual", {}).get(
            "source_day_rollover_pending"
        ) is True
        for row in city_current_problem_rows
    )
    city_current_only_rollover_pending = bool(city_current_problem_rows) and (
        city_current_rollover_pending == len(city_current_problem_rows)
    )
    city_current_source_rows = [
        row for row in city_station_day.get("events") or []
        if isinstance(row, dict)
        and (row.get("source_contract") or {}).get("event_phase")
        == "current_day"
    ]
    city_source_crosscheck_conflicts: list[dict[str, Any]] = []
    city_source_crosscheck_pending: list[dict[str, Any]] = []
    city_source_crosscheck_unverified: list[dict[str, Any]] = []
    city_source_crosscheck_confirmed = 0
    for row in city_current_source_rows:
        actual = (row.get("source_contract") or {}).get("actual") or {}
        source_status = str(actual.get("source_status") or "")
        if source_status.endswith("_conflict"):
            city_source_crosscheck_conflicts.append({
                "station": row.get("station"),
                "local_date": row.get("local_date"),
                "source_status": source_status,
                "operational_running_daily_max_c": actual.get(
                    "operational_running_daily_max_c"
                ),
                "official_history_running_daily_max_c": actual.get(
                    "official_history_running_daily_max_c"
                ),
                "decision_influence": False,
            })
        elif source_status.endswith("_pending"):
            city_source_crosscheck_pending.append({
                "station": row.get("station"),
                "local_date": row.get("local_date"),
                "source_status": source_status,
                "decision_influence": False,
            })
        elif source_status.endswith("_confirmed") or source_status == "final_published":
            city_source_crosscheck_confirmed += 1
        else:
            city_source_crosscheck_unverified.append({
                "station": row.get("station"),
                "local_date": row.get("local_date"),
                "source_status": source_status or "source_status_missing",
                "decision_influence": False,
            })
    current_replay_safety = (
        airport_current_contract_replay.get("safety")
        if isinstance(airport_current_contract_replay.get("safety"), dict)
        else {}
    )
    current_replay_provenance = (
        airport_current_contract_replay.get("input_provenance")
        if isinstance(
            airport_current_contract_replay.get("input_provenance"), dict
        )
        else {}
    )
    current_replay_final_state = (
        airport_current_contract_replay.get("final_shadow_state")
        if isinstance(
            airport_current_contract_replay.get("final_shadow_state"), dict
        )
        else {}
    )
    current_replay_health_counts = (
        airport_current_contract_replay.get("health_counts")
        if isinstance(airport_current_contract_replay.get("health_counts"), dict)
        else {}
    )
    current_replay_broken_invariants = (
        airport_current_contract_replay.get("broken_invariant_counts")
        if isinstance(
            airport_current_contract_replay.get("broken_invariant_counts"), dict
        )
        else {}
    )
    # Historical atomic inputs are intentionally retained even when their
    # station calibration provenance is incompatible.  That is a negative
    # observation, not a replay-engine failure, provided the monetary guard
    # rejects it.  Any other broken invariant remains a hard contradiction.
    allowed_negative_input_invariants = {
        "station_specific_calibration_compatibility",
    }
    current_replay_unexpected_broken_invariants = {
        str(name): int(count or 0)
        for name, count in current_replay_broken_invariants.items()
        if str(name) not in allowed_negative_input_invariants
        and int(count or 0) > 0
    }
    current_replay_broken_without_detail = bool(
        int(current_replay_health_counts.get("BROKEN") or 0) > 0
        and not current_replay_broken_invariants
    )
    current_replay_contract = str(
        current_replay_final_state.get("accounting_contract_version") or ""
    )
    expected_current_contract = str(
        airport_transition_state.get("accounting_contract_version") or ""
    )
    current_replay_safety_proven = bool(
        current_replay_safety.get("paper_only") is True
        and current_replay_safety.get("shadow_only") is True
        and current_replay_safety.get("orders_sent") is False
        and current_replay_safety.get("telegram_sent") is False
        and current_replay_safety.get("live_changed") is False
        and current_replay_safety.get("risk_changed") is False
    )
    current_replay_inputs_proven = bool(
        ((current_replay_provenance.get("atomic_snapshot_set") or {}).get("status"))
        == "PROVEN"
        and ((current_replay_provenance.get("timing") or {}).get("status"))
        == "PROVEN"
    )
    current_replay_broken = bool(
        airport_current_contract_replay
        and (
            current_replay_contract != expected_current_contract
            or not current_replay_safety_proven
            or current_replay_broken_without_detail
            or bool(current_replay_unexpected_broken_invariants)
            or airport_current_contract_replay.get("negative_set_preserved")
            is not True
            or airport_current_contract_replay.get("winner_only_selection")
            is not False
        )
    )
    current_replay_proven = bool(
        airport_current_contract_replay
        and not current_replay_broken
        and expected_current_contract
        and int(airport_current_contract_replay.get("snapshot_count") or 0) > 0
        and current_replay_inputs_proven
    )
    checks = [
        check(
            "executor_runtime_health",
            "BROKEN"
            if executor_runtime_broken
            else "PROVEN"
            if executor_runtime_proven
            else "NO_EVIDENCE",
            "executor_cycle_sources_and_memory_are_fresh"
            if executor_runtime_proven
            else "executor_reports_cycle_or_memory_alert"
            if executor_runtime_broken
            else "executor_runtime_or_sync_is_stale_degraded_or_missing",
            {
                "sync_status": executor_sync.get("status"),
                "sync_age_minutes": round(executor_sync_age, 3)
                if executor_sync_age is not None
                else None,
                "minute_overall_status": executor_minute.get("overall_status"),
                "minute_age_minutes": round(executor_minute_age, 3)
                if executor_minute_age is not None
                else None,
                "cycle_status": (executor_minute.get("cycle") or {}).get("cycle_status"),
                "cycle_running_age_seconds": (executor_minute.get("cycle") or {}).get(
                    "cycle_running_age_seconds"
                ),
                "cycle_missing": executor_issues.get("cycle_missing"),
                "memory_status": executor_memory.get("status"),
                "memory_current_bytes": executor_memory.get("current_bytes"),
                "memory_high_bytes": executor_memory.get("high_bytes"),
                "memory_swap_current_bytes": executor_memory.get("swap_current_bytes"),
                "memory_swap_max_bytes": executor_memory.get("swap_max_bytes"),
                "max_age_minutes": EXECUTOR_RUNTIME_MAX_AGE_MINUTES,
                "decision_influence": False,
            },
        ),
        check(
            "storage_capacity",
            "BROKEN" if disk_used_percent is not None
            and disk_used_percent >= STORAGE_CRITICAL_PERCENT else
            "NO_EVIDENCE" if disk_used_percent is None
            or disk_used_percent >= STORAGE_WARNING_PERCENT else "PROVEN",
            "output_filesystem_at_or_above_critical_capacity"
            if disk_used_percent is not None and disk_used_percent >= STORAGE_CRITICAL_PERCENT else
            "output_filesystem_capacity_warning"
            if disk_used_percent is not None and disk_used_percent >= STORAGE_WARNING_PERCENT else
            "output_filesystem_usage_below_warning_threshold"
            if disk_used_percent is not None else
            "output_filesystem_capacity_unavailable",
            {
                "total_bytes": disk_total or None,
                "used_bytes": disk_used or None,
                "free_bytes": disk_free or None,
                "used_percent": disk_used_percent,
                "warning_percent": STORAGE_WARNING_PERCENT,
                "critical_percent": STORAGE_CRITICAL_PERCENT,
                "decision_influence": False,
            },
        ),
        check(
            "journal_archive_freshness",
            "BROKEN"
            if journal_archive and (
                journal_archive_errors > 0 or not journal_archive_timestamp_causal
            )
            else "PROVEN"
            if journal_archive and journal_archive_apply and journal_archive_fresh
            and journal_archive_retryable == 0
            else "NO_EVIDENCE",
            "journal_archive_apply_cycle_fresh_and_verified"
            if journal_archive and journal_archive_apply and journal_archive_fresh
            and journal_archive_errors == 0
            and journal_archive_retryable == 0
            else "journal_archive_report_contains_errors"
            if journal_archive_errors > 0
            else "journal_archive_report_timestamp_is_in_future"
            if journal_archive and not journal_archive_timestamp_causal
            else "journal_archive_retry_required_for_open_or_changed_sources"
            if journal_archive_retryable > 0
            else "journal_archive_apply_cycle_stale_or_missing",
            {
                "report_present": bool(journal_archive),
                "mode": journal_archive.get("mode"),
                "generated_at_utc": journal_archive.get("generated_at_utc"),
                "age_minutes": round(journal_archive_age, 3)
                if journal_archive_age is not None else None,
                "max_age_minutes": JOURNAL_ARCHIVE_MAX_AGE_MINUTES,
                "error_count": journal_archive_errors,
                "retryable_count": journal_archive_retryable,
                "retryable_bytes": journal_archive_retryable_bytes,
                "archived_count": journal_archive.get("archived_count"),
                "deferred_count": journal_archive.get("deferred_count"),
                "saved_bytes": journal_archive.get("saved_bytes"),
                "decision_influence": False,
            },
        ),
        check(
            "health_input_snapshot",
            "BROKEN"
            if input_snapshot_broken
            else "PROVEN"
            if airport_generation_aligned
            and airport_master_snapshot_aligned
            and input_snapshot_fresh
            and input_snapshot_timestamps_not_future
            else "NO_EVIDENCE",
            "latest_generation_state_and_master_hash_are_current"
            if airport_generation_aligned and airport_master_snapshot_aligned and input_snapshot_fresh
            else "latest_generation_or_master_hash_transition_pending"
            if input_snapshot_transition_pending
            else "latest_generation_or_master_hash_contradicts"
            if input_snapshot_mismatch
            else "current_generation_or_master_snapshot_is_stale_or_missing",
            {
                "airport_board_generation": airport_generation or None,
                "airport_state_generation": airport_state_generation or None,
                "airport_board_age_minutes": round(airport_age, 3) if airport_age is not None else None,
                "master_age_minutes": round(master_age, 3) if master_age is not None else None,
                "maximum_allowed_age_minutes": 15.0,
                "transition_grace_minutes": (
                    TRACKED_BOOK_TRANSITION_GRACE_MINUTES
                ),
                "transition_pending": input_snapshot_transition_pending,
                "timestamps_not_future": input_snapshot_timestamps_not_future,
                "timestamp_future": input_snapshot_timestamp_future,
                "airport_state_sha256": airport_state_sha256,
                "master_manifest_state_sha256": master_airport_state_sha256 or None,
            },
        ),
        check(
            "runtime_topology_ownership",
            topology_status if topology_status in {"PROVEN", "NO_EVIDENCE", "BROKEN"} else "NO_EVIDENCE",
            "all_active_runtime_roles_and_write_owners_proven"
            if topology_status == "PROVEN"
            else "runtime_writer_conflict"
            if topology_status == "BROKEN"
            else "one_or_more_active_runtime_roles_or_entrypoints_not_proven",
            {
                "active_timers": int(topology_summary.get("active_timers") or 0),
                "money_capable_units": int(topology_summary.get("money_capable_units") or 0),
                "master_ledger_executor_units": int(topology_summary.get("master_ledger_executor_units") or 0),
                "isolated_counterfactual_executors": int(topology_summary.get("isolated_counterfactual_executors") or 0),
                "shared_write_targets": int(topology_summary.get("shared_write_targets") or 0),
                "external_side_effect_units": int(topology_summary.get("external_side_effect_units") or 0),
                "large_write_targets": int(topology_summary.get("large_write_targets") or 0),
                "high_memory_units": int(topology_summary.get("high_memory_units") or 0),
                "failed_last_run_units": int(topology_summary.get("failed_last_run_units") or 0),
                "monitor_alarm_units": int(topology_summary.get("monitor_alarm_units") or 0),
                "states": topology_summary.get("states") or {},
            },
        ),
        check(
            "runtime_code_identity",
            runtime_code_identity_status
            if runtime_code_identity_status in {
                "PROVEN", "NO_EVIDENCE", "BROKEN",
            }
            else "NO_EVIDENCE",
            "critical_runtime_files_and_installed_units_match_frozen_manifest"
            if runtime_code_identity_status == "PROVEN"
            else "runtime_source_or_installed_unit_hash_mismatch"
            if runtime_code_identity_status == "BROKEN"
            else "runtime_code_identity_manifest_or_audit_missing",
            {
                "manifest_id": runtime_code_identity.get("manifest_id"),
                "canonical_base_commit": runtime_code_identity.get(
                    "canonical_base_commit"
                ),
                "entries": int(runtime_code_identity.get("entry_count") or 0),
                "proven_entries": int(
                    runtime_code_identity.get("proven_entry_count") or 0
                ),
                "decision_influence": False,
            },
        ),
        check(
            "weather_to_book_generation",
            "PROVEN" if atomic_cases else "NO_EVIDENCE",
            "atomic_generation_complete" if atomic_cases else "no_complete_weather_and_four_book_generation",
            {"atomic_complete_cases": atomic_cases, "atomic_rows": atomic.get("summary", {}).get("complete_events")},
        ),
        check(
            "city_station_day_contracts",
            "BROKEN" if city_current_broken else
            "PROVEN" if city_current_events and not city_current_no_evidence else
            "NO_EVIDENCE",
            "station_date_source_peak_bucket_and_four_role_contracts_proven"
            if city_current_events and not city_current_broken and not city_current_no_evidence else
            "one_or_more_station_day_contracts_contradict"
            if city_current_broken else
            "station_day_sources_pending_first_local_observation_no_contradiction"
            if city_current_only_rollover_pending else
            "one_or_more_station_day_contracts_lack_evidence",
            {
                **city_summary,
                "expected_source_day_rollover_pending": city_current_rollover_pending,
                "problem_station_dates": [
                    {
                        "station": row.get("station"),
                        "local_date": row.get("local_date"),
                        "status": row.get("status"),
                        "source_status": (row.get("source_contract") or {}).get("status"),
                        "peak_status": (row.get("peak_timing") or {}).get("status"),
                        "probability_status": (row.get("probability_surface") or {}).get("status"),
                        "calibration_sample_size": (row.get("probability_surface") or {}).get("calibration_sample_size"),
                        "ladder_status": (row.get("ladder") or {}).get("status"),
                    }
                    for row in city_current_problem_rows
                ],
            },
        ),
        check(
            "current_day_operational_official_source_crosscheck",
            "NO_EVIDENCE"
            if (
                city_source_crosscheck_conflicts
                or city_source_crosscheck_pending
                or city_source_crosscheck_unverified
            )
            else "PROVEN"
            if city_current_source_rows
            else "NO_EVIDENCE",
            "operational_and_open_official_running_max_disagree_observation_retained"
            if city_source_crosscheck_conflicts
            else "official_current_day_crosscheck_not_yet_available"
            if city_source_crosscheck_pending
            else "current_day_source_has_no_operational_official_crosscheck"
            if city_source_crosscheck_unverified
            else "operational_and_available_official_running_max_agree"
            if city_current_source_rows
            else "no_current_station_day_source_rows",
            {
                "current_station_days": len(city_current_source_rows),
                "operational_official_confirmed": (
                    city_source_crosscheck_confirmed
                ),
                "official_crosscheck_pending": len(
                    city_source_crosscheck_pending
                ),
                "pending_station_dates": city_source_crosscheck_pending,
                "single_source_or_unverified": len(
                    city_source_crosscheck_unverified
                ),
                "operational_official_conflicts": len(
                    city_source_crosscheck_conflicts
                ),
                "conflict_station_dates": city_source_crosscheck_conflicts,
                "unverified_station_dates": city_source_crosscheck_unverified,
                "decision_influence": False,
                "observations_retained": True,
            },
        ),
        check(
            "v12_four_way_shadow",
            "PROVEN" if v12_required_events
            and v12_four_way == len(v12_required_events)
            and v12_retained == len(v12_required_events)
            and v12_generation_linked == len(v12_required_events)
            else "NO_EVIDENCE",
            "current_yes_no_plus1_plus2_retained_from_atomic_generation"
            if v12_required_events
            and v12_four_way == len(v12_required_events)
            and v12_retained == len(v12_required_events)
            and v12_generation_linked == len(v12_required_events)
            else "one_or_more_required_v12_events_not_generation_linked_or_complete",
            {
                "events": len(v12_events),
                "required_current_or_past_events": len(v12_required_events),
                "future_events_pending": v12_future_events,
                "four_way_events": v12_four_way,
                "generation_linked_events": v12_generation_linked,
                "all_observations_retained_events": v12_retained,
                "shadow_selections": v12_shadow_selections,
            },
        ),
        check(
            "v12_frozen_position_book_continuity",
            "BROKEN" if tracked_book_continuity_broken else
            "PROVEN" if tracked_book_continuity_proven else "NO_EVIDENCE",
            "tracked_frozen_tokens_have_exact_generation_books_without_role_contamination"
            if tracked_book_continuity_proven else
            "tracked_frozen_position_book_contract_broken"
            if tracked_book_continuity_broken else
            "tracked_frozen_position_book_generation_transition_pending"
            if tracked_book_transition_pending else
            "no_current_tracked_frozen_position_book_evidence",
            {
                "capture_generation_id": tracked_generation or None,
                "atomic_generation_id": atomic_generation or None,
                "v12_generation_id": v12_generation or None,
                "capture_age_minutes": tracked_capture_age,
                "atomic_age_minutes": atomic_tracked_age,
                "v12_age_minutes": v12_tracked_age,
                "transition_grace_minutes": (
                    TRACKED_BOOK_TRANSITION_GRACE_MINUTES
                ),
                "transition_pending": tracked_book_transition_pending,
                "timestamps_not_future": tracked_book_timestamps_not_future,
                "timestamp_future": tracked_book_timestamp_future,
                "tracked_targets": tracked_targets,
                "tracked_books_ok": tracked_books_ok,
                "tracked_books_missing": tracked_books_missing,
                "atomic_tracked_quotes": len(atomic_tracked_quotes),
                "v12_tracked_quotes": len(v12_tracked_quotes),
                "atomic_tracked_identities": sorted(atomic_tracked_identities),
                "v12_tracked_identities": sorted(v12_tracked_identities),
                "atomic_contract_violations": tracked_quote_contract_violations,
                "v12_contract_violations": tracked_v12_contract_violations,
                "decision_influence": False,
                "all_observations_retained": True,
            },
        ),
        check(
            "v12_forward_official_score",
            "BROKEN" if v12_forward_score and not v12_forward_integrity_proven else
            "PROVEN" if v12_forward_promotion == "PROVEN" else
            "NO_EVIDENCE",
            "forward_sample_complete_and_positive_after_entry_costs"
            if v12_forward_promotion == "PROVEN" else
            "forward_score_integrity_broken"
            if v12_forward_score and not v12_forward_integrity_proven else
            str(v12_forward_score.get("promotion_reason") or "forward_score_not_available"),
            {
                "epoch_id": (v12_forward_score.get("epoch") or {}).get("epoch_id"),
                "frozen_at_utc": (v12_forward_score.get("epoch") or {}).get("frozen_at_utc"),
                "first_selection_cases": int(v12_forward_summary.get("first_selection_cases") or 0),
                "officially_scored": int(v12_forward_summary.get("officially_scored") or 0),
                "pending_or_no_evidence": int(v12_forward_summary.get("pending_or_no_evidence") or 0),
                "wins": int(v12_forward_summary.get("wins") or 0),
                "losses": int(v12_forward_summary.get("losses") or 0),
                "pnl_after_entry_costs_usd": finite_float(v12_forward_summary.get("hold_pnl_after_entry_costs_usd")),
                "independent_local_dates": int(v12_forward_summary.get("independent_local_dates") or 0),
                "required_official_closures": int(v12_forward_summary.get("required_official_closures") or 20),
                "required_independent_local_dates": int(v12_forward_summary.get("required_independent_local_dates") or 3),
                "sample_complete": v12_forward_summary.get("sample_complete") is True,
                "decision_evidence_proven": int(
                    v12_forward_summary.get("decision_evidence_proven") or 0
                ),
                "decision_evidence_no_evidence": int(
                    v12_forward_summary.get("decision_evidence_no_evidence") or 0
                ),
                "decision_evidence_complete": (
                    v12_forward_decision_evidence_complete
                ),
                "scored_diagnostic_counts": (
                    v12_forward_summary.get("scored_diagnostic_counts") or {}
                ),
                "scored_diagnostic_outcomes": (
                    v12_forward_summary.get("scored_diagnostic_outcomes")
                    or {}
                ),
                "pnl_concentration": (
                    v12_forward_summary.get("pnl_concentration") or {}
                ),
                "four_way_counterfactual_outcomes": (
                    v12_forward_summary.get(
                        "four_way_counterfactual_outcomes"
                    ) or {}
                ),
                "profit_proven": v12_forward_summary.get("profit_proven") is True,
            },
        ),
        check(
            "v12_promotion_gate",
            "NO_EVIDENCE",
            "forward_proof_complete_paper_version_not_created"
            if v12_forward_promotion == "PROVEN"
            else "shadow_only_requires_replay_and_20_new_official_closures",
            {
                "causal_replay_ready_events": v12_replay_ready,
                "forward_officially_scored": int(v12_forward_summary.get("officially_scored") or 0),
                "forward_independent_local_dates": int(v12_forward_summary.get("independent_local_dates") or 0),
                "forward_pnl_after_entry_costs_usd": finite_float(v12_forward_summary.get("hold_pnl_after_entry_costs_usd")),
                "required_new_official_closures": int(v12_forward_summary.get("required_official_closures") or 20),
                "required_independent_local_dates": int(v12_forward_summary.get("required_independent_local_dates") or 3),
                "promotion_ready": v12_forward_promotion == "PROVEN",
                "paper_version_created": False,
            },
        ),
        check(
            "screenshot18_causal_replay",
            "BROKEN" if screenshot18_integrity_broken else
            "PROVEN" if screenshot18_complete else "NO_EVIDENCE",
            "control_replay_integrity_broken"
            if screenshot18_integrity_broken else
            "all_18_cases_causally_replayable_and_officially_aligned"
            if screenshot18_complete else
            "replay_completed_but_historical_causal_inputs_incomplete"
            if screenshot18_replay else
            "no_screenshot18_causal_replay_artifact",
            {
                "path": (
                    str(screenshot18_replay_path.relative_to(outputs))
                    if screenshot18_replay_path is not None else None
                ),
                "sha256": (
                    file_sha256(screenshot18_replay_path)
                    if screenshot18_replay_path is not None else None
                ),
                "cases": screenshot18_case_count,
                "causal_input_proven": screenshot18_causal_proven,
                "causal_input_no_evidence": max(
                    0, screenshot18_case_count - screenshot18_causal_proven
                ),
                "official_weather_proven": screenshot18_official_weather,
                "official_market_settlement_proven": screenshot18_official_market,
                "source_input_provenance_status": (
                    "PROVEN"
                    if screenshot18_source_inputs_proven else "NO_EVIDENCE"
                ),
                "atomic_export_manifest": screenshot18_export_manifest,
                "snapshots": int(screenshot18_replay.get("snapshot_count") or 0),
                "money_movements": int(
                    screenshot18_replay.get("money_movement_count") or 0
                ),
                "paper_pnl_status": (
                    "PROVEN"
                    if int(screenshot18_replay.get("officially_scored_cases") or 0)
                    else "NO_EVIDENCE"
                ),
                "missing_input_counts": screenshot18_missing_input_counts,
                "no_evidence_station_dates": (
                    screenshot18_no_evidence_station_dates
                ),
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
            "airport_transition_runtime_contract",
            "BROKEN" if airport_broken else "PROVEN" if airport_technical_ok else "NO_EVIDENCE",
            "decision_time_entry_replacement_exit_freshness_and_grouped_action_contract_proven"
            if airport_technical_ok else
            "airport_transition_runtime_invariant_broken"
            if airport_broken else
            "airport_transition_runtime_contract_not_observed",
            {
                "generation": airport_generation or None,
                "broken_invariants": airport_broken,
                "required_invariants": {
                    name: airport_health_invariants.get(name)
                    for name in sorted(airport_required_proven)
                },
            },
        ),
        check(
            "airport_transition_current_contract_replay",
            "BROKEN" if current_replay_broken else
            "PROVEN" if current_replay_proven else "NO_EVIDENCE",
            "current_money_contract_replayed_causally_with_frozen_inputs"
            if current_replay_proven else
            "current_money_contract_replay_contradicts_contract_or_safety"
            if current_replay_broken else
            "current_money_contract_has_no_persisted_causal_replay",
            {
                "runtime_contract": expected_current_contract or None,
                "replay_contract": current_replay_contract or None,
                "snapshots": int(
                    airport_current_contract_replay.get("snapshot_count") or 0
                ),
                "cases": int(
                    airport_current_contract_replay.get("case_count") or 0
                ),
                "money_movements": int(
                    airport_current_contract_replay.get("money_movement_count")
                    or 0
                ),
                "officially_scored": int(
                    airport_current_contract_replay.get("officially_scored_cases")
                    or 0
                ),
                "input_provenance_status": (
                    "PROVEN" if current_replay_inputs_proven else "NO_EVIDENCE"
                ),
                "safety_status": (
                    "PROVEN" if current_replay_safety_proven else "BROKEN"
                    if airport_current_contract_replay else "NO_EVIDENCE"
                ),
                "health_broken_generations": int(
                    current_replay_health_counts.get("BROKEN") or 0
                ),
                "retained_negative_input_broken_invariants": {
                    str(name): int(count or 0)
                    for name, count in current_replay_broken_invariants.items()
                    if str(name) in allowed_negative_input_invariants
                    and int(count or 0) > 0
                },
                "unexpected_broken_invariants": (
                    current_replay_unexpected_broken_invariants
                ),
                "paper_pnl_status": (
                    "PROVEN"
                    if int(
                        airport_current_contract_replay.get(
                            "officially_scored_cases"
                        )
                        or 0
                    ) > 0
                    else "NO_EVIDENCE"
                ),
                "pnl_after_costs_usd": (
                    airport_current_contract_replay.get("pnl_after_costs_usd")
                ),
            },
        ),
        check(
            "airport_transition_active_entry_quality",
            (
                "BROKEN"
                if airport_active_entry_audit.get("overall_status") == "BROKEN"
                else "PROVEN"
                if airport_active_entry_audit.get("overall_status") == "PROVEN"
                else "NO_EVIDENCE"
            ),
            (
                "one_or_more_active_entries_contradict_the_entry_contract"
                if airport_active_entry_audit.get("overall_status") == "BROKEN"
                else "all_active_entries_have_complete_execution_and_timing_evidence"
                if airport_active_entry_audit.get("overall_status") == "PROVEN"
                else "one_or_more_active_entries_lack_timing_or_execution_evidence"
            ),
            {
                "active_positions": int(
                    airport_active_entry_audit.get("active_positions") or 0
                ),
                "status_counts": airport_active_entry_audit.get("status_counts") or {},
                "problem_entries": [
                    {
                        "exposure_key": row.get("exposure_key"),
                        "status": row.get("status"),
                        "reasons": row.get("reasons") or [],
                        "entry_phase": row.get("entry_phase"),
                        "entry_minutes_to_peak": row.get("entry_minutes_to_peak") or {},
                    }
                    for row in airport_active_entry_audit.get("rows") or []
                    if isinstance(row, dict) and row.get("status") != "PROVEN"
                ],
                "decision_influence": False,
            },
        ),
        check(
            "airport_transition_indexed_journal",
            "PROVEN" if airport_journal_linked else "NO_EVIDENCE",
            "latest_generation_present_in_persistent_journal_index"
            if airport_journal_linked else
            "latest_airport_transition_generation_not_proven_in_journal_index",
            {
                "generation": airport_generation or None,
                "journal_rows": int(airport_transition_index.get("journal_rows") or 0),
                "indexed_generations": len(airport_generation_records),
            },
        ),
        check(
            "airport_transition_master_accounting",
            "PROVEN" if airport_master_linked else
            "NO_EVIDENCE" if airport_master_transition_pending else
            "BROKEN" if airport_master_observed else "NO_EVIDENCE",
            "active_and_closed_airport_transition_positions_match_master_ledger"
            if airport_master_linked else
            "airport_transition_master_accounting_generation_transition_pending"
            if airport_master_transition_pending else
            "airport_transition_state_and_master_ledger_diverge"
            if airport_master_observed else
            "airport_transition_state_not_proven_in_master_ledger",
            {
                "state_active": len(airport_active),
                "state_closed": len(airport_closed),
                "master_positions": int(master_airport.get("positions") or 0),
                "master_closed": int(master_airport.get("closed") or 0),
                "master_position_rows": len(master_airport_position_rows),
                "state_realized_pnl_usd": state_airport_pnl,
                "master_realized_pnl_usd": master_airport_pnl,
                "pnl_delta_usd": round(master_airport_pnl - state_airport_pnl, 8),
                "transition_grace_minutes": (
                    TRACKED_BOOK_TRANSITION_GRACE_MINUTES
                ),
                "transition_pending": airport_master_transition_pending,
            },
        ),
        check(
            "airport_transition_official_settlement_pnl",
            "PROVEN" if airport_closed_valid else "NO_EVIDENCE",
            "resolved_token_payout_and_pnl_after_costs_recorded"
            if airport_closed_valid else
            "no_officially_settled_airport_transition_position_yet",
            {"closed_positions": len(airport_closed)},
        ),
        check(
            "airport_transition_strategy_loss_attribution",
            "PROVEN" if airport_official_losses
            and not airport_unclassified_losses else
            "PROVEN" if airport_closed and not airport_official_losses else
            "NO_EVIDENCE",
            "all_official_losses_classified_without_changing_strategy"
            if airport_official_losses and not airport_unclassified_losses else
            "officially_closed_positions_contain_no_loss_to_classify"
            if airport_closed and not airport_official_losses else
            "one_or_more_official_losses_lack_causal_attribution"
            if airport_official_losses else
            "no_official_airport_transition_loss_to_classify",
            {
                "official_losses": len(airport_official_losses),
                "classified_losses": (
                    len(airport_official_losses) - airport_unclassified_losses
                ),
                "unclassified_losses": airport_unclassified_losses,
                "loss_class_counts": dict(sorted(
                    airport_loss_class_counts.items()
                )),
                "rows": sorted(
                    airport_official_losses,
                    key=lambda row: row["exposure_key"],
                ),
                "decision_influence": False,
                "formula_changed": False,
                "all_observations_retained": True,
            },
        ),
        check(
            "airport_transition_entry_execution_receipts",
            "BROKEN" if airport_entry_receipt_invalid else
            "PROVEN" if airport_entry_receipt_rows
            and airport_entry_receipt_proven == len(airport_entry_receipt_rows)
            else "NO_EVIDENCE",
            "one_or_more_position_entry_receipts_are_invalid"
            if airport_entry_receipt_invalid else
            "every_position_retains_fresh_ask_depth_spread_fill_and_fee_evidence"
            if airport_entry_receipt_rows
            and airport_entry_receipt_proven == len(airport_entry_receipt_rows)
            else "position_entry_execution_receipt_missing_or_unproven",
            {
                "positions": len(airport_entry_receipt_rows),
                "proven": airport_entry_receipt_proven,
                "invalid": airport_entry_receipt_invalid,
                "no_evidence": (
                    len(airport_entry_receipt_rows)
                    - airport_entry_receipt_proven
                    - airport_entry_receipt_invalid
                ),
            },
        ),
        check(
            "official_weather_closeout_passports",
            "PROVEN"
            if closeout_passports and closeout_proven == len(closeout_passports)
            else "NO_EVIDENCE",
            "all_requested_station_date_official_daily_maxima_finalized_and_archived"
            if closeout_passports and closeout_proven == len(closeout_passports)
            else "registered_closeouts_pending_or_observation_only_no_overdue_gap"
            if closeout_no_evidence_rows and closeout_unexpected_missing == 0
            else "one_or_more_station_date_official_weather_closeouts_lack_evidence"
            if closeout_proven
            else "no_finalized_station_date_official_weather_closeout",
            {
                "total_passports": len(closeout_passports),
                "requested_this_refresh": closeout_board_summary.get("requested"),
                "retained_unrequested": closeout_board_summary.get(
                    "retained_unrequested"
                ),
                "proven_total": closeout_proven,
                "no_evidence_total": len(closeout_no_evidence_rows),
                "expected_pending": closeout_expected_pending,
                "observation_only_without_market_contract": (
                    closeout_observation_only_without_market
                ),
                "unexpected_missing": closeout_unexpected_missing,
            },
        ),
        check(
            "official_weather_contract_freeze",
            "BROKEN" if freeze_invalid else
            "PROVEN" if freeze_valid_rows
            and initial_publication_proven == len(freeze_valid_rows)
            else "NO_EVIDENCE",
            "one_or_more_proven_finals_lack_immutable_contract_freeze"
            if freeze_invalid else
            "all_proven_finals_have_causal_initial_publication_freeze"
            if freeze_valid_rows
            and initial_publication_proven == len(freeze_valid_rows)
            else "contract_freeze_present_but_initial_publication_not_causally_proven"
            if freeze_valid_rows else
            "no_proven_official_final_available_for_contract_freeze",
            {
                "proven_finals": len(proven_closeout_rows),
                "freeze_valid": len(freeze_valid_rows),
                "freeze_invalid": freeze_invalid,
                "initial_publication_proven": initial_publication_proven,
                "initial_publication_no_evidence": (
                    len(freeze_valid_rows) - initial_publication_proven
                ),
                "retained_revision_observations": retained_revision_observations,
            },
        ),
        check(
            "official_weather_collector_first_seen_final",
            "BROKEN" if invalid_first_seen_rows else
            "PROVEN" if first_seen_rows else "NO_EVIDENCE",
            "collector_first_seen_transition_evidence_invalid"
            if invalid_first_seen_rows else
            "bounded_nonfinal_to_final_transition_observed"
            if first_seen_rows else
            "no_bounded_nonfinal_to_final_transition_observed_yet",
            {
                "bounded_transitions_proven": len(first_seen_rows),
                "invalid_transitions": len(invalid_first_seen_rows),
                "provider_exact_publication_time_proven": False,
                "decision_influence": False,
            },
        ),
        check(
            "official_weather_market_settlement_alignment",
            "BROKEN"
            if reconciliation_broken
            else "PROVEN"
            if closeout_reconciliations
            and reconciliation_proven == len(closeout_reconciliations)
            else "NO_EVIDENCE",
            "official_weather_bucket_differs_from_market_payout"
            if reconciliation_broken
            else "all_control_weather_buckets_match_official_market_payouts"
            if closeout_reconciliations
            and reconciliation_proven == len(closeout_reconciliations)
            else "one_or_more_control_cases_lack_weather_to_payout_reconciliation",
            {
                "controls": len(closeout_reconciliations),
                "proven": reconciliation_proven,
                "broken": reconciliation_broken,
                "no_evidence": (
                    len(closeout_reconciliations)
                    - reconciliation_proven
                    - reconciliation_broken
                ),
            },
        ),
        check(
            "official_weather_settlement_source_identity",
            "BROKEN" if wu_identity_broken_rows else
            "PROVEN" if wu_identity_rows
            and wu_identity_proven == len(wu_identity_rows)
            else "PROVEN" if proven_closeout_rows and not wu_identity_rows
            else "NO_EVIDENCE",
            "declared_settlement_url_resolves_to_non_airport_observation"
            if wu_identity_broken_rows else
            "all_wu_settlement_urls_match_their_station_identity"
            if wu_identity_rows and wu_identity_proven == len(wu_identity_rows)
            else "no_wu_settlement_identity_applicable_to_proven_closeouts"
            if proven_closeout_rows and not wu_identity_rows
            else "one_or_more_wu_settlement_url_identities_lack_evidence",
            {
                "assessed": len(wu_identity_rows),
                "proven": wu_identity_proven,
                "broken": len(wu_identity_broken_rows),
                "no_evidence": (
                    len(wu_identity_rows)
                    - wu_identity_proven
                    - len(wu_identity_broken_rows)
                ),
                "conflict_station_dates": sorted(
                    f"{row.get('station')}|{row.get('market_date')}"
                    for row in wu_identity_broken_rows
                ),
            },
        ),
        check(
            "official_weather_physical_settlement_role_separation",
            "BROKEN" if divergent_role_broken else
            "PROVEN" if divergent_role_rows
            and divergent_role_proven == len(divergent_role_rows)
            else "PROVEN" if not divergent_role_rows else "NO_EVIDENCE",
            "physical_airport_and_market_settlement_backend_collected_separately"
            if divergent_role_rows
            and divergent_role_proven == len(divergent_role_rows) else
            "no_declared_physical_settlement_divergence_in_proven_closeouts"
            if not divergent_role_rows else
            "one_or_more_divergent_station_roles_not_proven_separate",
            {
                "assessed": len(divergent_role_rows),
                "proven": divergent_role_proven,
                "broken": len(divergent_role_broken),
                "no_evidence": (
                    len(divergent_role_rows)
                    - divergent_role_proven
                    - len(divergent_role_broken)
                ),
                "stations": sorted({
                    str(row.get("station") or "").upper()
                    for row in divergent_role_rows
                }),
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
            {
                "selections": len(selections),
                "observation_only_selections": len(observation_only_selections),
                "entry_decision_selections": len(entry_decision_selections),
                "executable": executable,
                "unavailable_stale_or_missing": stale_or_missing,
                "missing_entry_execution_proof": missing_entry_proof,
            },
        ),
        check(
            "replacement_economics",
            "PROVEN" if replacement_seen else "NO_EVIDENCE",
            "real_bid_ask_depth_fee_replacement_recorded" if replacement_seen else "no_completed_replacement_with_real_bid_ask_depth_fee",
            {
                "contract_version": airport_transition_state.get(
                    "accounting_contract_version"
                ),
                "positions": len(airport_replacement_positions),
                "completed_replacements": replacement_seen,
                "missing_bid_positions": missing_bid,
                "legacy_v10_replacement_positions_excluded": (
                    legacy_v10_replacement_positions
                ),
            },
        ),
        check(
            "v12_counterfactual_replacement_economics",
            "BROKEN" if replacement_observer_broken else
            "PROVEN" if replacement_observer_proven else "NO_EVIDENCE",
            "observer_integrity_or_safety_contract_broken"
            if replacement_observer_broken else
            "fresh_real_bid_ask_depth_fee_transition_observed"
            if replacement_observer_proven else
            "waiting_for_forward_selection_transition_with_executable_exit_and_entry",
            {
                "epoch_id": v12_replacement_observer.get("epoch_id"),
                "source_records": int(
                    replacement_observer_summary.get("source_records") or 0
                ),
                "selected_events": int(
                    replacement_observer_summary.get("selected_events") or 0
                ),
                "selection_transitions": int(
                    replacement_observer_summary.get("selection_transitions") or 0
                ),
                "proven_full_exits": int(
                    replacement_observer_summary.get("proven_full_exits") or 0
                ),
                "proven_replacements": int(
                    replacement_observer_summary.get("proven_replacements") or 0
                ),
                "missing_bids": int(
                    replacement_observer_summary.get("missing_bids") or 0
                ),
                "stale_quotes": int(
                    replacement_observer_summary.get("stale_quotes") or 0
                ),
                "decision_influence": False,
            },
        ),
        check(
            "official_outcome_to_pnl",
            "BROKEN" if outcome_gate_contract_broken else
            "PROVEN" if outcome_gate_proven else "NO_EVIDENCE",
            "reported_evidence_gate_disagrees_with_counts"
            if outcome_gate_contract_broken else
            "official_outcome_pnl_sample_meets_closed_and_day_requirements"
            if outcome_gate_proven else
            "official_outcome_pnl_sample_below_closed_or_day_requirement",
            {
                "eligible_officially_closed": closed,
                "required_closed": required_closed,
                "independent_days": independent_days,
                "required_days": required_days,
                "reported_gate_met": reported_outcome_gate_met,
                "recomputed_gate_met": outcome_gate_counts_met,
            },
        ),
        check(
            "operational_edge_shadow_v1",
            "BROKEN" if operational_edge and not operational_edge_safe else
            "PROVEN" if operational_edge_safe and operational_edge_fresh else
            "NO_EVIDENCE",
            "forward_fast_control_shadow_safe_and_fresh"
            if operational_edge_safe and operational_edge_fresh else
            "operational_edge_shadow_safety_contract_broken"
            if operational_edge and not operational_edge_safe else
            "operational_edge_shadow_missing_or_stale",
            {
                "status": operational_edge.get("status"),
                "age_minutes": operational_edge_age,
                "station_days": int(operational_edge.get("station_days") or 0),
                "paired_cases": int(operational_edge.get("paired_cases") or 0),
                "fast_unconfirmed": int(operational_edge.get("fast_unconfirmed") or 0),
                "sample_status": operational_edge.get("sample_status"),
                "safe": operational_edge_safe,
                "input_coverage": operational_edge_input,
            },
        ),
        check(
            "source_divergence_shadow_v1",
            "BROKEN" if source_divergence and not source_divergence_safe else
            "PROVEN" if source_divergence_safe and source_divergence_fresh else
            "NO_EVIDENCE",
            "isolated_source_divergence_shadow_safe_and_fresh"
            if source_divergence_safe and source_divergence_fresh else
            "source_divergence_shadow_safety_contract_broken"
            if source_divergence and not source_divergence_safe else
            "source_divergence_shadow_missing_or_stale",
            {
                "status": source_divergence.get("status"),
                "age_minutes": source_divergence_age,
                "event_count": int(source_divergence.get("event_count") or 0),
                "independent_station_days": int(
                    source_divergence.get("independent_station_days") or 0
                ),
                "counts": source_divergence.get("counts") or {},
                "trading_mutations": source_divergence.get("trading_mutations"),
                "safe": source_divergence_safe,
                "input_coverage": source_divergence_input,
            },
        ),
        check(
            "source_lead_shadow_v1",
            "BROKEN" if source_lead and not source_lead_safe else
            "PROVEN" if source_lead_safe and source_lead_fresh else "NO_EVIDENCE",
            "official_x_to_leading_exact_next_shadow_safe_and_fresh"
            if source_lead_safe and source_lead_fresh else
            "source_lead_shadow_safety_contract_broken"
            if source_lead and not source_lead_safe else
            "source_lead_shadow_missing_or_stale",
            {
                "status": source_lead.get("status"),
                "age_minutes": source_lead_age,
                "station_days": int(source_lead.get("station_days") or 0),
                "signal_count": int(source_lead.get("signal_count") or 0),
                "paper_entries": int(source_lead.get("paper_entries") or 0),
                "overlap_with_normal": int(source_lead.get("overlap_with_normal") or 0),
                "pnl_double_counted": source_lead.get("pnl_double_counted"),
                "safe": source_lead_safe,
                "input_coverage": source_lead_input,
            },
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
        "input_snapshot": {
            "airport_board_generation": airport_generation or None,
            "airport_state_generation": airport_state_generation or None,
            "accounting_epoch_id": airport_transition_state.get("accounting_epoch_id"),
            "accounting_contract_version": airport_transition_state.get(
                "accounting_contract_version"
            ),
            "airport_state_sha256": airport_state_sha256,
            "master_manifest_state_sha256": master_airport_state_sha256 or None,
        },
        "checks": checks,
        "city_station_day_health": city_station_day,
        "policy": "read_only; missing evidence is never treated as success; all observations remain retained",
        "safety": {"paper_only": True, "telegram_sent": False, "orders_sent": False, "live_changed": False, "risk_changed": False},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--city-output", type=Path)
    parser.add_argument("--city-markdown", type=Path)
    parser.add_argument(
        "--executor-root", type=Path, default=Path("/opt/polymeteo_executor")
    )
    args = parser.parse_args()
    report = build(args.outputs, executor_root=args.executor_root)
    output = args.output or args.outputs / "PAPER_EVIDENCE_HEALTH.json"
    atomic_json(output, report)
    city_output = args.city_output or args.outputs / "city_station_day_health" / "latest.json"
    city_markdown = args.city_markdown or args.outputs / "city_station_day_health" / "latest.md"
    atomic_json(city_output, report["city_station_day_health"])
    city_station_day_atomic_text(
        city_markdown,
        city_station_day_markdown(report["city_station_day_health"]),
    )
    print(json.dumps({"overall_status": report["overall_status"], "checks": report["checks"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
