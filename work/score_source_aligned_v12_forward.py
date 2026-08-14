#!/usr/bin/env python3
"""Score a frozen, forward-only v12 cohort without hindsight.

The first ever v12 selection for each station/date owns that key forever.
Keys first selected before the frozen epoch remain diagnostic backfill and can
never migrate into the forward promotion cohort.  The compact state keeps
byte offsets, so regular refreshes read only newly appended journal data.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.compare_v11_v12_causal import (  # noqa: E402
    SAFETY,
    atomic_json,
    parse_time,
    read_json,
    score_v12,
)

SCHEMA = "source_aligned_v12_forward_score_v5"
STATE_SCHEMA = "source_aligned_v12_forward_state_v1"
ROLE_ORDER = (
    "current_yes",
    "current_no",
    "higher_step_1_yes",
    "higher_step_2_yes",
)


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def pnl_concentration_evidence(
    scored: list[dict[str, Any]],
) -> dict[str, Any]:
    """Describe whether positive paper PnL depends on one lucky case.

    This is observation-only evidence.  It does not alter the frozen
    selection, settlement score, or promotion gate.
    """

    rows: list[tuple[float, str, str]] = []
    for row in scored:
        result = row.get("score") if isinstance(row.get("score"), dict) else {}
        value = _num(result.get("hold_pnl_after_entry_costs_usd"))
        if value is None:
            continue
        rows.append((
            value,
            str(row.get("station") or ""),
            str(row.get("market_date") or ""),
        ))
    if not rows:
        return {
            "status": "NO_EVIDENCE",
            "reason": "no_officially_scored_cases",
            "scored_cases": 0,
            "decision_influence": False,
        }

    total = round(sum(value for value, _station, _date in rows), 6)
    best_value, best_station, best_date = max(rows)
    without_best = round(total - best_value, 6)
    positive_gross = sum(
        value for value, _station, _date in rows if value > 0.0
    )
    best_share = (
        round(best_value / positive_gross, 6)
        if best_value > 0.0 and positive_gross > 0.0 else None
    )
    if total <= 0.0:
        status = "NONPOSITIVE_TOTAL"
        reason = "total_pnl_not_positive"
    elif without_best <= 0.0:
        status = "SINGLE_CASE_DOMINATED"
        reason = "positive_total_disappears_when_best_case_removed"
    else:
        status = "POSITIVE_WITHOUT_BEST_CASE"
        reason = "positive_total_survives_best_case_removal"
    return {
        "status": status,
        "reason": reason,
        "scored_cases": len(rows),
        "total_pnl_after_entry_costs_usd": total,
        "best_case": {
            "station": best_station,
            "market_date": best_date,
            "pnl_after_entry_costs_usd": round(best_value, 6),
        },
        "pnl_excluding_best_case_usd": without_best,
        "best_case_share_of_positive_gross_pnl": best_share,
        "decision_influence": False,
        "all_cases_retained": True,
    }


def score_four_way_counterfactuals(
    event: dict[str, Any] | None,
    weather_passport: dict[str, Any] | None,
) -> dict[str, Any]:
    """Score every frozen role against one later official outcome.

    Each alternative comes from the same decision-time capture generation.
    The official outcome is used only for after-the-fact scoring and can never
    feed back into the frozen monetary selection.
    """

    decision_evidence = (
        event.get("decision_evidence")
        if isinstance(event, dict)
        and isinstance(event.get("decision_evidence"), dict)
        else {}
    )
    expected_evidence_hash = str(
        decision_evidence.get("evidence_sha256") or ""
    )
    evidence_material = dict(decision_evidence)
    evidence_material.pop("evidence_sha256", None)
    actual_evidence_hash = hashlib.sha256(
        canonical_json(evidence_material).encode("utf-8")
    ).hexdigest()
    if (
        not expected_evidence_hash
        or expected_evidence_hash != actual_evidence_hash
    ):
        return {
            "schema_version": "source_aligned_v12_four_way_score_v1",
            "scores": {
                role: {
                    "status": "NO_EVIDENCE",
                    "reason": "decision_evidence_integrity_invalid",
                }
                for role in ROLE_ORDER
            },
            "same_generation_required": True,
            "decision_influence": False,
            "all_alternatives_retained": False,
        }
    alternatives = (
        decision_evidence.get("alternatives")
        if isinstance(decision_evidence.get("alternatives"), dict)
        else (
            event.get("alternatives")
            if isinstance(event, dict)
            and isinstance(event.get("alternatives"), dict)
            else {}
        )
    )
    expected_generation = str(
        decision_evidence.get("capture_generation_id") or ""
    )
    scores: dict[str, dict[str, Any]] = {}
    for role in ROLE_ORDER:
        alternative = alternatives.get(role)
        if not isinstance(alternative, dict):
            scores[role] = {
                "status": "NO_EVIDENCE",
                "reason": "decision_time_alternative_missing",
            }
            continue
        quote = (
            alternative.get("quote")
            if isinstance(alternative.get("quote"), dict) else {}
        )
        quote_generation = str(quote.get("capture_generation_id") or "")
        if not expected_generation:
            scores[role] = {
                "status": "NO_EVIDENCE",
                "reason": "decision_time_generation_missing",
            }
            continue
        if quote_generation != expected_generation:
            scores[role] = {
                "status": "NO_EVIDENCE",
                "reason": "alternative_generation_mismatch",
                "expected_capture_generation_id": expected_generation,
                "quote_capture_generation_id": quote_generation or None,
            }
            continue
        counterfactual_event = {
            "single_monetary_shadow_selection": {
                "role": role,
                "side": alternative.get("side"),
                "bucket_label": alternative.get("bucket_label"),
                "decision_influence": False,
            },
            "alternatives": {role: alternative},
        }
        scores[role] = score_v12(
            counterfactual_event, weather_passport,
        )
    return {
        "schema_version": "source_aligned_v12_four_way_score_v1",
        "scores": scores,
        "same_generation_required": True,
        "decision_influence": False,
        "all_alternatives_retained": True,
    }


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def compact_alternative(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    quote = value.get("quote") if isinstance(value.get("quote"), dict) else {}
    execution = (
        value.get("execution")
        if isinstance(value.get("execution"), dict) else {}
    )
    return {
        "role": value.get("role"),
        "side": value.get("side"),
        "bucket_label": value.get("bucket_label"),
        "bucket_market_unit": value.get("bucket_market_unit"),
        "weather_probability": value.get("weather_probability"),
        "expected_settlement_pnl_usd": value.get(
            "expected_settlement_pnl_usd"
        ),
        "evidence_warnings": value.get("evidence_warnings") or [],
        "quote": {
            key: quote.get(key)
            for key in (
                "token_id",
                "event_slug",
                "market_slug",
                "capture_generation_id",
                "captured_at_utc",
                "book_timestamp",
                "book_hash",
                "status",
                "fetch_status",
                "best_ask",
                "best_bid",
                "ask_depth_usd",
                "bid_depth_usd",
                "spread",
                "fill_1usd",
                "bucket_interval_c",
            )
        },
        "execution": {
            key: execution.get(key)
            for key in (
                "entry_execution_status",
                "entry_rejection",
                "average_executable_ask",
                "best_ask",
                "best_bid",
                "ask_depth_usd",
                "bid_depth_usd",
                "spread",
                "entry_fee_usd",
                "shares",
                "stake_usd",
                "two_sided_book_status",
                "immediate_bid_exit",
                "immediate_exit_pnl_usd",
            )
        },
        "decision_influence": False,
    }


def compact_decision_evidence(event: dict[str, Any]) -> dict[str, Any]:
    alternatives = event.get("alternatives") or {}
    evidence = {
        "schema_version": "source_aligned_v12_decision_evidence_v1",
        "station": str(event.get("icao") or "").upper(),
        "local_date": str(event.get("local_date") or ""),
        "event_slug": event.get("event_slug"),
        "capture_generation_id": event.get("capture_generation_id"),
        "source_status": event.get("source_status"),
        "source_integrity": event.get("source_integrity"),
        "weather": event.get("weather"),
        "probability_surface": event.get("probability_surface"),
        "timing_passport": event.get("timing_passport"),
        "promotion_gate": event.get("promotion_gate"),
        "alternatives": {
            role: compact_alternative(value)
            for role, value in alternatives.items()
        },
        "all_observations_retained": (
            event.get("all_observations_retained") is True
        ),
        "decision_influence": False,
    }
    evidence["evidence_sha256"] = hashlib.sha256(
        canonical_json(evidence).encode("utf-8")
    ).hexdigest()
    return evidence


def advise_sequential(fd: int) -> None:
    function = getattr(os, "posix_fadvise", None)
    advice = getattr(os, "POSIX_FADV_SEQUENTIAL", None)
    if function is None or advice is None:
        return
    try:
        function(fd, 0, 0, advice)
    except OSError:
        pass


def discard_read_cache(fd: int, offset: int, length: int) -> None:
    """Release journal pages already copied into the parsed line buffer."""

    function = getattr(os, "posix_fadvise", None)
    advice = getattr(os, "POSIX_FADV_DONTNEED", None)
    if function is None or advice is None or length <= 0:
        return
    try:
        function(fd, offset, length, advice)
    except OSError:
        pass


def compact_selection(record: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
    selection = event.get("single_monetary_shadow_selection") or {}
    role = selection.get("role")
    alternatives = event.get("alternatives") or {}
    return {
        "station": str(event.get("icao") or "").upper(),
        "market_date": str(event.get("local_date") or ""),
        "event_slug": event.get("event_slug"),
        "selected_at_utc": record.get("board_generated_at_utc"),
        "capture_generation_id": record.get("capture_generation_id"),
        "atomic_probability_formula_version": record.get(
            "atomic_probability_formula_version"
        ),
        "event": {
            "single_monetary_shadow_selection": selection,
            "alternatives": {role: alternatives.get(role)} if role else {},
            "decision_evidence": compact_decision_evidence(event),
        },
    }


def initial_state(config: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA,
        "epoch_id": config.get("epoch_id"),
        "frozen_at_utc": config.get("frozen_at_utc"),
        "file_offsets": {},
        "file_identities": {},
        "first_selections": {},
    }


def ingest(
    journal_dir: Path,
    state: dict[str, Any],
) -> list[str]:
    errors: list[str] = []
    persistent_errors = set(state.get("integrity_errors") or [])
    offsets = state.setdefault("file_offsets", {})
    identities = state.setdefault("file_identities", {})
    first = state.setdefault("first_selections", {})
    for path in sorted(journal_dir.glob("decisions_*.jsonl")):
        path_key = path.name
        offset = int(offsets.get(path_key) or 0)
        try:
            stat = path.stat()
            size = stat.st_size
        except OSError:
            errors.append(f"journal_stat_failed:{path_key}")
            continue
        identity = f"{stat.st_dev}:{stat.st_ino}"
        prior_identity = identities.get(path_key)
        if prior_identity is not None and prior_identity != identity:
            error = f"journal_replaced:{path_key}"
            errors.append(error)
            persistent_errors.add(error)
            continue
        identities[path_key] = identity
        if size < offset:
            error = f"journal_truncated:{path_key}"
            errors.append(error)
            persistent_errors.add(error)
            continue
        try:
            with path.open("rb") as stream:
                advise_sequential(stream.fileno())
                stream.seek(offset)
                while True:
                    line_offset = stream.tell()
                    line = stream.readline()
                    if not line:
                        break
                    if not line.endswith(b"\n"):
                        # Do not consume a writer's incomplete final record.
                        stream.seek(-len(line), 1)
                        break
                    discard_read_cache(stream.fileno(), line_offset, len(line))
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        error = f"journal_json_invalid:{path_key}:{stream.tell()}"
                        errors.append(error)
                        persistent_errors.add(error)
                        continue
                    if not isinstance(record, dict):
                        continue
                    for event in record.get("selection_events") or []:
                        if not isinstance(event, dict):
                            continue
                        station = str(event.get("icao") or "").upper()
                        market_date = str(event.get("local_date") or "")
                        if not station or not market_date:
                            error = "selection_missing_station_or_date"
                            errors.append(error)
                            persistent_errors.add(error)
                            continue
                        key = f"{station}|{market_date}"
                        if key not in first:
                            first[key] = compact_selection(record, event)
                offsets[path_key] = stream.tell()
        except OSError:
            errors.append(f"journal_read_failed:{path_key}")
    state["updated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    state["integrity_errors"] = sorted(persistent_errors)
    return sorted(set(errors) | persistent_errors)


def decision_evidence_valid(row: dict[str, Any]) -> bool:
    event = row.get("event") if isinstance(row.get("event"), dict) else {}
    evidence = (
        event.get("decision_evidence")
        if isinstance(event.get("decision_evidence"), dict) else None
    )
    if evidence is None:
        return False
    required_roles = {
        "current_yes",
        "current_no",
        "higher_step_1_yes",
        "higher_step_2_yes",
    }
    alternatives = evidence.get("alternatives")
    if (
        evidence.get("all_observations_retained") is not True
        or not isinstance(evidence.get("weather"), dict)
        or not isinstance(evidence.get("timing_passport"), dict)
        or not isinstance(alternatives, dict)
        or not required_roles.issubset(alternatives)
        or any(not isinstance(alternatives.get(role), dict) for role in required_roles)
    ):
        return False
    expected = str(evidence.get("evidence_sha256") or "")
    material = dict(evidence)
    material.pop("evidence_sha256", None)
    actual = hashlib.sha256(
        canonical_json(material).encode("utf-8")
    ).hexdigest()
    return bool(expected) and expected == actual


def selected_decision_diagnostics(
    row: dict[str, Any],
    scored: dict[str, Any],
) -> dict[str, Any]:
    """Explain a frozen selection without changing or filtering it."""

    event = row.get("event") if isinstance(row.get("event"), dict) else {}
    selection = (
        event.get("single_monetary_shadow_selection")
        if isinstance(event.get("single_monetary_shadow_selection"), dict)
        else {}
    )
    evidence = (
        event.get("decision_evidence")
        if isinstance(event.get("decision_evidence"), dict) else {}
    )
    timing = (
        evidence.get("timing_passport")
        if isinstance(evidence.get("timing_passport"), dict) else {}
    )
    minutes = (
        timing.get("minutes_to_peak")
        if isinstance(timing.get("minutes_to_peak"), dict) else {}
    )
    role = str(selection.get("role") or "")
    alternatives = (
        evidence.get("alternatives")
        if isinstance(evidence.get("alternatives"), dict) else {}
    )
    alternative = (
        alternatives.get(role)
        if isinstance(alternatives.get(role), dict) else {}
    )
    execution = (
        alternative.get("execution")
        if isinstance(alternative.get("execution"), dict) else {}
    )
    quote = (
        alternative.get("quote")
        if isinstance(alternative.get("quote"), dict) else {}
    )
    gate = (
        evidence.get("promotion_gate")
        if isinstance(evidence.get("promotion_gate"), dict) else {}
    )
    weather = (
        evidence.get("weather")
        if isinstance(evidence.get("weather"), dict) else {}
    )
    probability = _num(alternative.get("weather_probability"))
    average_ask = _num(execution.get("average_executable_ask"))
    if average_ask is None:
        average_ask = _num(quote.get("best_ask"))
    best_bid = _num(execution.get("best_bid"))
    if best_bid is None:
        best_bid = _num(quote.get("best_bid"))
    bid_depth = _num(execution.get("bid_depth_usd"))
    if bid_depth is None:
        bid_depth = _num(quote.get("bid_depth_usd"))
    p10 = _num(minutes.get("p10"))
    operational_max = _num(
        weather.get("hko_running_daily_max_c")
        if str(row.get("station") or "").upper() == "HKO"
        else weather.get("operational_running_daily_max_c")
    )
    if operational_max is None:
        operational_max = _num(weather.get("running_daily_max_c"))
    official_final = _num(scored.get("official_daily_max_c"))
    tags: list[str] = []
    if timing.get("phase") == "BEFORE_EXPECTED_WINDOW":
        tags.append("selection_before_expected_peak_window")
    if p10 is not None and p10 > 120.0:
        tags.append("selection_more_than_120m_before_p10")
    if probability is not None and probability < 0.10:
        tags.append("selected_weather_probability_below_10pct")
    if average_ask is not None and average_ask >= 0.95:
        tags.append("entry_ask_at_or_above_95c")
    if best_bid is None or not bid_depth or bid_depth <= 0.0:
        tags.append("entry_exit_bid_not_executable")
    if (
        average_ask is not None and average_ask <= 0.05
        and probability is not None and probability < 0.10
    ):
        tags.append("cheap_low_probability_selection")
    if gate.get("status") != "replay_ready":
        tags.append("promotion_gate_not_ready_at_selection")
    if (
        operational_max is not None and official_final is not None
        and operational_max - official_final >= 0.5
    ):
        tags.append("operational_max_above_official_final_0_5c")
    return {
        "schema_version": "source_aligned_v12_selection_diagnostics_v1",
        "tags": sorted(set(tags)),
        "timing_phase": timing.get("phase"),
        "minutes_to_p10": p10,
        "weather_probability": probability,
        "average_executable_ask": average_ask,
        "best_bid": best_bid,
        "bid_depth_usd": bid_depth,
        "spread": _num(execution.get("spread")),
        "two_sided_book_status": execution.get("two_sided_book_status"),
        "promotion_status": gate.get("status"),
        "promotion_reasons": gate.get("reasons") or [],
        "operational_running_daily_max_c": operational_max,
        "official_daily_max_c": official_final,
        "decision_influence": False,
        "all_observations_retained": True,
    }


def selection_identity(selection: Any) -> tuple[str, str, str, str]:
    row = selection if isinstance(selection, dict) else {}
    return (
        str(row.get("role") or ""),
        str(row.get("side") or ""),
        str(row.get("bucket_label") or ""),
        str(row.get("selection_formula") or ""),
    )


def backfill_decision_evidence(
    journal_dir: Path,
    state: dict[str, Any],
    *,
    eligible_after_utc: Any,
) -> list[str]:
    """Attach the frozen weather/time/four-book passport to legacy rows.

    The forward state historically kept only the selected alternative.  This
    one-time streaming join reads only the UTC journal files that contain a
    missing first selection, requires the exact capture generation and board
    time, and never changes the selection itself or the append-only journal.
    """

    frozen = parse_time(eligible_after_utc)
    targets_by_file: dict[Path, dict[str, dict[str, Any]]] = {}
    for key, row in (state.get("first_selections") or {}).items():
        if not isinstance(row, dict) or decision_evidence_valid(row):
            continue
        selected_at = parse_time(row.get("selected_at_utc"))
        if selected_at is None or (frozen is not None and selected_at < frozen):
            continue
        path = journal_dir / f"decisions_{selected_at.date().isoformat()}.jsonl"
        targets_by_file.setdefault(path, {})[str(key)] = row

    target_material = [
        (
            key,
            str(row.get("capture_generation_id") or ""),
            str(row.get("selected_at_utc") or ""),
        )
        for rows in targets_by_file.values()
        for key, row in rows.items()
    ]
    if not target_material:
        return []
    signature = hashlib.sha256(
        canonical_json(sorted(target_material)).encode("utf-8")
    ).hexdigest()
    prior = state.get("decision_evidence_backfill")
    if (
        target_material
        and isinstance(prior, dict)
        and prior.get("target_signature") == signature
        and prior.get("completed") is True
    ):
        return []

    errors: list[str] = []
    proven: set[str] = set()
    scanned_files: list[str] = []
    rows_scanned = 0
    for path, targets in sorted(
        targets_by_file.items(), key=lambda item: str(item[0])
    ):
        if not path.exists():
            continue
        scanned_files.append(str(path))
        with path.open("rb") as stream:
            advise_sequential(stream.fileno())
            while targets:
                offset = stream.tell()
                line = stream.readline()
                if not line:
                    break
                if not line.endswith(b"\n"):
                    break
                discard_read_cache(stream.fileno(), offset, len(line))
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    errors.append(
                        f"decision_evidence_journal_json_invalid:{path.name}:"
                        f"{stream.tell()}"
                    )
                    continue
                rows_scanned += 1
                record_generation = str(
                    record.get("capture_generation_id") or ""
                )
                record_time = parse_time(record.get("board_generated_at_utc"))
                for event in record.get("selection_events") or []:
                    if not isinstance(event, dict):
                        continue
                    key = (
                        f"{str(event.get('icao') or '').upper()}|"
                        f"{str(event.get('local_date') or '')}"
                    )
                    target = targets.get(key)
                    if target is None:
                        continue
                    if record_generation != str(
                        target.get("capture_generation_id") or ""
                    ):
                        continue
                    target_time = parse_time(target.get("selected_at_utc"))
                    if record_time is None or target_time != record_time:
                        continue
                    stored_selection = (
                        (target.get("event") or {}).get(
                            "single_monetary_shadow_selection"
                        )
                    )
                    journal_selection = event.get(
                        "single_monetary_shadow_selection"
                    )
                    if selection_identity(stored_selection) != selection_identity(
                        journal_selection
                    ):
                        errors.append(
                            f"decision_evidence_selection_mismatch:{key}"
                        )
                        continue
                    target.setdefault("event", {})[
                        "decision_evidence"
                    ] = compact_decision_evidence(event)
                    proven.add(key)
                    targets.pop(key, None)

    no_evidence = sorted(
        key
        for rows in targets_by_file.values()
        for key in rows
        if key not in proven
    )
    state["decision_evidence_backfill"] = {
        "schema_version": "source_aligned_v12_decision_evidence_backfill_v1",
        "attempted_at_utc": datetime.now(timezone.utc).isoformat(
            timespec="seconds"
        ),
        "target_signature": signature,
        "target_station_dates": sorted(key for key, *_ in target_material),
        "proven_station_dates": sorted(proven),
        "no_evidence_station_dates": no_evidence,
        "scanned_files": scanned_files,
        "rows_scanned": rows_scanned,
        "journal_mutated": False,
        "completed": True,
    }
    return sorted(set(errors))


def cohort_summary(
    rows: list[dict[str, Any]],
    weather: dict[str, Any],
    *,
    required_closed: int,
    required_days: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    results: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda item: (item["selected_at_utc"], item["station"], item["market_date"])):
        key = f"{row['station']}|{row['market_date']}"
        score = score_v12(row.get("event"), weather.get(key))
        results.append({
            **row,
            "score": score,
            "four_way_counterfactual_score": score_four_way_counterfactuals(
                row.get("event"), weather.get(key),
            ),
            "selected_decision_diagnostics": selected_decision_diagnostics(
                row, score,
            ),
        })
    scored = [row for row in results if (row.get("score") or {}).get("status") == "scored"]
    pending = [row for row in results if (row.get("score") or {}).get("status") != "scored"]
    days = sorted({str(row.get("market_date")) for row in scored})
    pnl = round(sum(float(row["score"]["hold_pnl_after_entry_costs_usd"]) for row in scored), 6)
    pnl_concentration = pnl_concentration_evidence(scored)
    sample_complete = len(scored) >= required_closed and len(days) >= required_days
    evidence_proven = sum(decision_evidence_valid(row) for row in results)
    decision_evidence_complete = evidence_proven == len(results)
    diagnostic_counts: Counter[str] = Counter()
    diagnostic_outcomes: dict[str, dict[str, Any]] = {}
    for row in scored:
        result = row.get("score") or {}
        for tag in (
            (row.get("selected_decision_diagnostics") or {}).get("tags")
            or []
        ):
            diagnostic_counts[str(tag)] += 1
            outcome = diagnostic_outcomes.setdefault(str(tag), {
                "cases": 0,
                "wins": 0,
                "losses": 0,
                "hold_pnl_after_entry_costs_usd": 0.0,
            })
            outcome["cases"] += 1
            outcome["wins"] += int(result.get("won") is True)
            outcome["losses"] += int(result.get("won") is False)
            outcome["hold_pnl_after_entry_costs_usd"] += float(
                result.get("hold_pnl_after_entry_costs_usd") or 0.0
            )
    for outcome in diagnostic_outcomes.values():
        outcome["hold_pnl_after_entry_costs_usd"] = round(
            float(outcome["hold_pnl_after_entry_costs_usd"]), 6
        )
    four_way_outcomes: dict[str, dict[str, Any]] = {}
    for role in ROLE_ORDER:
        role_scores = [
            (((row.get("four_way_counterfactual_score") or {}).get("scores") or {}).get(role) or {})
            for row in scored
        ]
        role_scored = [
            result for result in role_scores
            if result.get("status") == "scored"
        ]
        four_way_outcomes[role] = {
            "official_outcome_cases": len(scored),
            "scored": len(role_scored),
            "no_evidence": len(role_scores) - len(role_scored),
            "wins": sum(result.get("won") is True for result in role_scored),
            "losses": sum(
                result.get("won") is False for result in role_scored
            ),
            "hold_pnl_after_entry_costs_usd": round(sum(
                float(result.get("hold_pnl_after_entry_costs_usd") or 0.0)
                for result in role_scored
            ), 6),
            "decision_influence": False,
        }
    return {
        "first_selection_cases": len(results),
        "officially_scored": len(scored),
        "pending_or_no_evidence": len(pending),
        "wins": sum(row["score"].get("won") is True for row in scored),
        "losses": sum(row["score"].get("won") is False for row in scored),
        "hold_pnl_after_entry_costs_usd": pnl,
        "independent_local_dates": len(days),
        "scored_local_dates": days,
        "required_official_closures": required_closed,
        "required_independent_local_dates": required_days,
        "sample_complete": sample_complete,
        "decision_evidence_proven": evidence_proven,
        "decision_evidence_no_evidence": len(results) - evidence_proven,
        "decision_evidence_complete": decision_evidence_complete,
        "scored_diagnostic_counts": dict(sorted(diagnostic_counts.items())),
        "scored_diagnostic_outcomes": dict(sorted(
            diagnostic_outcomes.items()
        )),
        "pnl_concentration": pnl_concentration,
        "four_way_counterfactual_outcomes": four_way_outcomes,
        "profit_proven": (
            sample_complete and decision_evidence_complete and pnl > 0.0
        ),
    }, results


def build(
    config: dict[str, Any],
    state: dict[str, Any],
    closeouts: dict[str, Any],
    *,
    errors: list[str] | None = None,
) -> dict[str, Any]:
    errors = list(errors or [])
    frozen = parse_time(config.get("frozen_at_utc"))
    if frozen is None:
        errors.append("frozen_at_utc_invalid")
    if state.get("epoch_id") != config.get("epoch_id"):
        errors.append("state_epoch_id_mismatch")
    if state.get("frozen_at_utc") != config.get("frozen_at_utc"):
        errors.append("state_frozen_at_mismatch")
    expected_formula = str(config.get("selection_formula") or "")
    expected_probability_formula = str(
        config.get("atomic_probability_formula_version") or ""
    )
    formula_epoch_quarantine: list[dict[str, Any]] = []
    backfill: list[dict[str, Any]] = []
    forward: list[dict[str, Any]] = []
    for key, row in (state.get("first_selections") or {}).items():
        if not isinstance(row, dict):
            errors.append(f"first_selection_invalid:{key}")
            continue
        selected_at = parse_time(row.get("selected_at_utc"))
        row_event = (
            row.get("event")
            if isinstance(row.get("event"), dict)
            else {}
        )
        if not row_event:
            errors.append(f"first_selection_event_invalid:{key}")
        selection = row_event.get("single_monetary_shadow_selection") or {}
        if selected_at is None:
            errors.append(f"first_selection_time_invalid:{key}")
            continue
        if frozen is not None and selected_at >= frozen:
            row_probability_formula = str(
                row.get("atomic_probability_formula_version") or ""
            )
            # v12 is a frozen v1 experiment.  Successor probability repairs
            # start a different forward epoch and must never be mixed
            # into this score.  Retain the first selection visibly, but keep
            # it outside both the v12 cohort and integrity failures.  Unknown
            # formula drift remains BROKEN below.
            if (
                expected_probability_formula
                == "market_interval_normal_calibrated_v1"
                and row_probability_formula in {
                    "market_interval_run_aligned_normal_v2",
                    "market_interval_exact_run_calibrated_normal_v3",
                }
            ):
                formula_epoch_quarantine.append({
                    "key": key,
                    "selected_at_utc": row.get("selected_at_utc"),
                    "expected_probability_formula": expected_probability_formula,
                    "observed_probability_formula": row_probability_formula,
                    "reason": "successor_probability_formula_requires_new_forward_epoch",
                    "decision_influence": False,
                })
                continue
            if str(selection.get("selection_formula") or "") != expected_formula:
                errors.append(f"selection_formula_mismatch:{key}")
            if row_probability_formula != expected_probability_formula:
                errors.append(f"probability_formula_mismatch:{key}")
            if (
                row_event.get("decision_evidence") is not None
                and not decision_evidence_valid(row)
            ):
                errors.append(f"decision_evidence_hash_mismatch:{key}")
            forward.append(row)
        else:
            backfill.append(row)
    weather = closeouts.get("passports") if isinstance(closeouts.get("passports"), dict) else {}
    required_closed = int(config.get("required_official_closures") or 20)
    required_days = int(config.get("required_independent_local_dates") or 3)
    backfill_summary, backfill_rows = cohort_summary(
        backfill, weather, required_closed=required_closed, required_days=required_days
    )
    forward_summary, forward_rows = cohort_summary(
        forward, weather, required_closed=required_closed, required_days=required_days
    )
    if errors:
        promotion_status = "BROKEN"
        promotion_reason = "forward_epoch_or_journal_integrity_broken"
    elif forward_summary["profit_proven"]:
        promotion_status = "PROVEN"
        promotion_reason = "forward_sample_complete_and_positive_after_entry_costs"
    elif (
        forward_summary["sample_complete"]
        and not forward_summary["decision_evidence_complete"]
    ):
        promotion_status = "NO_EVIDENCE"
        promotion_reason = "forward_decision_evidence_incomplete"
    elif forward_summary["sample_complete"]:
        promotion_status = "NO_EVIDENCE"
        promotion_reason = "forward_sample_complete_but_profit_not_proven"
    else:
        promotion_status = "NO_EVIDENCE"
        promotion_reason = "waiting_for_forward_official_closures_and_dates"
    return {
        "schema_version": SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "epoch": config,
        "status": "BROKEN" if errors else "PROVEN",
        "integrity_errors": sorted(set(errors)),
        "promotion_status": promotion_status,
        "promotion_reason": promotion_reason,
        "formula_epoch_quarantine": {
            "count": len(formula_epoch_quarantine),
            "rows": formula_epoch_quarantine,
            "decision_influence": False,
        },
        "backfill_diagnostic": {"summary": backfill_summary, "cases": backfill_rows},
        "forward": {"summary": forward_summary, "cases": forward_rows},
        "decision_evidence_backfill": state.get(
            "decision_evidence_backfill"
        ),
        "negative_set_preserved": True,
        "winner_only_selection": False,
        "policy": (
            "first ever selection per station/date; pre-freeze keys remain backfill "
            "forever; missing official evidence is retained and never scored"
        ),
        "safety": {**SAFETY, "shadow_only": True},
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=ROOT / "config/source_aligned_v12_forward_epoch.json")
    parser.add_argument("--journal-dir", type=Path, default=ROOT / "outputs/source_aligned_v12_shadow/journal")
    parser.add_argument("--official-weather-closeouts", type=Path, default=ROOT / "outputs/official_weather_closeouts/latest.json")
    parser.add_argument("--state", type=Path, default=ROOT / "outputs/source_aligned_v12_forward_score/state.json")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/source_aligned_v12_forward_score/latest.json")
    args = parser.parse_args()
    config = read_json(args.config)
    state = read_json(args.state) if args.state.exists() else initial_state(config)
    errors = ingest(args.journal_dir, state)
    errors.extend(
        backfill_decision_evidence(
            args.journal_dir,
            state,
            eligible_after_utc=config.get("frozen_at_utc"),
        )
    )
    report = build(config, state, read_json(args.official_weather_closeouts), errors=errors)
    atomic_json(args.state, state)
    atomic_json(args.output, report)
    print(json.dumps({"status": report["status"], "promotion_status": report["promotion_status"], "backfill": report["backfill_diagnostic"]["summary"], "forward": report["forward"]["summary"]}, ensure_ascii=False, sort_keys=True))
    return 1 if report["status"] == "BROKEN" else 0


if __name__ == "__main__":
    raise SystemExit(main())
