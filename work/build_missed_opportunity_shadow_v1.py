#!/usr/bin/env python3
"""Causal research ledger for rejected or unselected paper candidates.

This module has no decision, order, risk, or Telegram delivery authority.  It
scores only an entry that was executable from the contemporaneous ask book and
only after an exact token settlement is published.  Mid/last prices are never
used as fills.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _jsonl(paths: Iterable[Path]) -> Iterable[dict[str, Any]]:
    for path in paths:
        with path.open(encoding="utf-8") as stream:
            for raw in stream:
                try:
                    row = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    yield row


def _append_jsonl(path: Path, row: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")


def _candidate_path_identity(row: Mapping[str, Any]) -> tuple[str, ...]:
    """One candidate path, independent of repeated decision snapshots."""
    return tuple(str(row.get(field) or "") for field in (
        "station",
        "market_date",
        "event_slug",
        "strategy",
        "token_id",
        "side",
        "bucket_label",
    ))


def _candidate_path_id(row: Mapping[str, Any]) -> str:
    return hashlib.sha256("|".join(_candidate_path_identity(row)).encode()).hexdigest()


def _material_evaluation_fingerprint(row: Mapping[str, Any]) -> str:
    """Hash decision-known facts, excluding clock/generation-only churn."""
    material = {
        "candidate_path": _candidate_path_identity(row),
        "was_selected": row.get("was_selected"),
        "reason_classes": row.get("reason_classes"),
        "raw_reasons": row.get("raw_reasons"),
        "known_at_decision": row.get("known_at_decision"),
        "exact_entry_executability": row.get("exact_entry_executability"),
        "official_token_outcome": row.get("official_token_outcome"),
        "token_payout": row.get("token_payout"),
        "research_pnl": row.get(
            "research_hold_to_settlement_pnl_after_entry_costs_usd"
        ),
        "classification": row.get("classification"),
    }
    encoded = json.dumps(
        material, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def retain_material_transitions(
    new_rows: Iterable[Mapping[str, Any]],
    *,
    existing_rows: Iterable[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], int]:
    """Keep only material state transitions in the derived ledger.

    The authoritative Airport journal remains append-only and complete.  This
    derived research ledger does not need another identical copy merely because
    a new capture generation was published.
    """
    latest_by_path: dict[str, str] = {}
    for existing in existing_rows:
        path_id = str(existing.get("candidate_path_id") or _candidate_path_id(existing))
        fingerprint = str(
            existing.get("evaluation_fingerprint")
            or _material_evaluation_fingerprint(existing)
        )
        latest_by_path[path_id] = fingerprint

    retained: list[dict[str, Any]] = []
    suppressed = 0
    for value in new_rows:
        row = dict(value)
        path_id = str(row.get("candidate_path_id") or _candidate_path_id(row))
        fingerprint = str(
            row.get("evaluation_fingerprint")
            or _material_evaluation_fingerprint(row)
        )
        row["candidate_path_id"] = path_id
        row["evaluation_fingerprint"] = fingerprint
        if latest_by_path.get(path_id) == fingerprint:
            suppressed += 1
            continue
        latest_by_path[path_id] = fingerprint
        retained.append(row)
    return retained, suppressed


def incremental_records(
    journal_paths: Iterable[Path],
    *,
    state: Mapping[str, Any],
    backfill: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Read appended complete lines only; default first run suppresses backlog."""
    offsets = dict(state.get("journal_offsets") or {})
    rows: list[dict[str, Any]] = []
    bootstrap: list[str] = []
    for path in sorted(journal_paths):
        key = str(path)
        size = path.stat().st_size
        if key not in offsets and not backfill:
            offsets[key] = size
            bootstrap.append(key)
            continue
        start = int(offsets.get(key) or 0)
        if start < 0 or start > size:
            start = 0 if backfill else size
        with path.open("rb") as stream:
            stream.seek(start)
            while True:
                line_start = stream.tell()
                raw = stream.readline()
                if not raw:
                    break
                if not raw.endswith(b"\n"):
                    stream.seek(line_start)
                    break
                try:
                    value = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if isinstance(value, dict):
                    rows.append(value)
            offsets[key] = stream.tell()
    return rows, {
        "schema_version": "missed_opportunity_incremental_state_v1",
        "updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "journal_offsets": offsets,
        "backlog_suppressed_paths": sorted(set(state.get("backlog_suppressed_paths") or []) | set(bootstrap)),
        "last_scan_records": len(rows),
    }


def _reason_classes(reasons: Iterable[Any], economics: Mapping[str, Any]) -> list[str]:
    text = " ".join(str(reason or "").lower() for reason in reasons)
    classes: set[str] = set()
    if "stale" in text or "fresh" in text or economics.get("entry_rejection") in {"stale", "quote_stale"}:
        classes.add("stale_book")
    if any(word in text for word in ("source", "passport", "weather")):
        classes.add("source_or_passport_incomplete")
    if "missing_bid" in text or economics.get("exit_status") == "missing_bid":
        classes.add("missing_bid")
    if any(word in text for word in ("conflict", "broken", "mismatch")):
        classes.add("integrity_conflict")
    if any(word in text for word in ("late", "after_peak", "post_peak")):
        classes.add("late_observation_or_timing")
    if any(word in text for word in ("limit", "budget", "cap")):
        classes.add("limit_or_budget")
    if economics.get("entry_status") != "executable":
        classes.add("entry_not_executable")
    expected = _number(economics.get("expected_settlement_pnl_usd"))
    if expected is None or expected <= 0:
        classes.add("insufficient_expected_edge")
    return sorted(classes or {"not_selected_by_frozen_formula"})


def _settlement(cache: Mapping[str, Any], slug: str, token: str) -> tuple[str, float | None]:
    event = cache.get(slug)
    if not isinstance(event, Mapping):
        return "NO_EVIDENCE", None
    if event.get("resolution_status") != "resolved":
        return "NO_EVIDENCE", None
    settlements = event.get("token_settlements")
    if not isinstance(settlements, Mapping) or token not in settlements:
        return "NO_EVIDENCE", None
    payout = _number(settlements.get(token))
    if payout not in {0.0, 1.0}:
        return "BROKEN", None
    return "PROVEN", payout


def build_rows(
    records: Iterable[Mapping[str, Any]],
    *,
    settlement_cache: Mapping[str, Any],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for record in records:
        for event in record.get("events") or []:
            if not isinstance(event, Mapping):
                continue
            selected = event.get("single_monetary_shadow_selection")
            selected = selected if isinstance(selected, Mapping) else {}
            selected_identity = (str(selected.get("strategy") or ""), str(selected.get("token_id") or ""))
            for strategy, observation in (event.get("strategy_observations") or {}).items():
                if not isinstance(observation, Mapping):
                    continue
                candidate = observation.get("candidate")
                if not isinstance(candidate, Mapping):
                    continue
                identity = (str(candidate.get("strategy") or strategy), str(candidate.get("token_id") or ""))
                contract = candidate.get("monetary_shadow_contract")
                contract = contract if isinstance(contract, Mapping) else {}
                economics = candidate.get("economics")
                economics = economics if isinstance(economics, Mapping) else {}
                was_selected = identity == selected_identity and bool(identity[1])
                contract_eligible = contract.get("status") == "ELIGIBLE"
                entry_executable = economics.get("entry_status") == "executable"
                expected = _number(economics.get("expected_settlement_pnl_usd"))
                # A fully accepted selected candidate is not a missed candidate.
                if was_selected and contract_eligible and entry_executable and expected is not None and expected > 0:
                    continue

                decision_at = str(event.get("decision_at_utc") or event.get("captured_at_utc") or "")
                miss_material = "|".join((
                    str(event.get("icao") or ""), str(event.get("local_date") or ""),
                    decision_at, identity[0], identity[1], str(event.get("capture_generation_id") or ""),
                ))
                miss_id = hashlib.sha256(miss_material.encode()).hexdigest()
                if miss_id in seen:
                    continue
                seen.add(miss_id)

                raw_reasons = [
                    *(observation.get("reasons") or []),
                    *(contract.get("reasons") or []),
                ]
                if not was_selected:
                    raw_reasons.append("not_selected_by_frozen_formula")
                if economics.get("entry_rejection"):
                    raw_reasons.append(str(economics.get("entry_rejection")))
                reason_classes = _reason_classes(raw_reasons, economics)

                fill = economics.get("fill") if isinstance(economics.get("fill"), Mapping) else {}
                shares = _number(economics.get("shares"))
                principal = _number(economics.get("allocated_stake_usd"))
                entry_fee = _number(economics.get("entry_fee_usd"))
                exact_entry_proven = bool(
                    entry_executable
                    and fill.get("fully_filled") is True
                    and shares is not None and shares > 0
                    and principal is not None and principal > 0
                    and entry_fee is not None and entry_fee >= 0
                )
                slug = str(event.get("event_slug") or "")
                token = identity[1]
                settlement_status, payout = _settlement(settlement_cache, slug, token)
                research_pnl = (
                    payout * shares - principal - entry_fee
                    if exact_entry_proven and settlement_status == "PROVEN" and payout is not None
                    else None
                )
                if not exact_entry_proven:
                    classification = "CORRECTLY_SKIPPED_NO_EXECUTABLE_PROOF"
                elif settlement_status != "PROVEN":
                    classification = "UNRESOLVED_NO_OFFICIAL_TOKEN_OUTCOME"
                elif research_pnl is not None and research_pnl > 0:
                    classification = "POTENTIALLY_MISSED_RESEARCH"
                else:
                    classification = "CORRECTLY_SKIPPED_AFTER_OUTCOME"

                row = {
                    "miss_id": miss_id,
                    "station": event.get("icao"),
                    "market_date": event.get("local_date"),
                    "decision_at_utc": decision_at or None,
                    "capture_generation_id": event.get("capture_generation_id"),
                    "event_slug": slug or None,
                    "strategy": identity[0],
                    "token_id": token or None,
                    "side": candidate.get("side"),
                    "bucket_label": candidate.get("bucket_label"),
                    "was_selected": was_selected,
                    "reason_classes": reason_classes,
                    "raw_reasons": sorted(set(str(reason) for reason in raw_reasons if reason)),
                    "known_at_decision": {
                        "observer_status": observation.get("status"),
                        "contract_status": contract.get("status") or "NO_EVIDENCE",
                        "entry_status": economics.get("entry_status"),
                        "entry_rejection": economics.get("entry_rejection"),
                        "weather_probability": candidate.get("probability"),
                        "expected_settlement_pnl_usd": expected,
                        "average_executable_ask": fill.get("average_ask"),
                        "shares": shares,
                        "principal_usd": principal,
                        "entry_fee_usd": entry_fee,
                        "exit_status": economics.get("exit_status"),
                    },
                    "exact_entry_executability": "PROVEN" if exact_entry_proven else "NO_EVIDENCE",
                    "official_token_outcome": settlement_status,
                    "token_payout": payout,
                    "research_hold_to_settlement_pnl_after_entry_costs_usd": (
                        round(research_pnl, 8) if research_pnl is not None else None
                    ),
                    "classification": classification,
                    "classification_is_post_outcome_research_only": True,
                    "decision_error_claimed": False,
                    "decision_influence": False,
                    "paper_only": True,
                    "orders_sent": False,
                    "risk_changed": False,
                    "telegram_trade_action": False,
                }
                row["candidate_path_id"] = _candidate_path_id(row)
                row["evaluation_fingerprint"] = _material_evaluation_fingerprint(row)
                rows.append(row)
    return rows


def daily_report(
    rows: list[Mapping[str, Any]],
    *,
    report_date: str | None = None,
    settlement_cache: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    selected = [
        row for row in rows
        if not report_date or str(row.get("decision_at_utc") or "")[:10] == report_date
    ]
    reason_counts = Counter(
        reason for row in selected for reason in (row.get("reason_classes") or [])
    )
    class_counts = Counter(str(row.get("classification") or "UNKNOWN") for row in selected)
    executable = [row for row in selected if row.get("exact_entry_executability") == "PROVEN"]

    def decision_snapshot_identity(row: Mapping[str, Any]) -> tuple[str, ...]:
        return tuple(str(row.get(field) or "") for field in (
            "station",
            "market_date",
            "decision_at_utc",
            "capture_generation_id",
        ))

    rows_by_candidate_path: dict[tuple[str, ...], list[Mapping[str, Any]]] = {}
    for row in selected:
        rows_by_candidate_path.setdefault(_candidate_path_identity(row), []).append(row)
    unique_candidate_paths = set(rows_by_candidate_path)
    unique_station_dates = {
        (str(row.get("station") or ""), str(row.get("market_date") or ""))
        for row in selected
    }
    unique_decision_snapshots = {decision_snapshot_identity(row) for row in selected}
    executable_candidate_paths = {_candidate_path_identity(row) for row in executable}

    candidate_reason_sets: dict[tuple[str, ...], set[str]] = {}
    for row in selected:
        candidate_reason_sets.setdefault(_candidate_path_identity(row), set()).update(
            str(reason) for reason in (row.get("reason_classes") or []) if reason
        )
    unique_candidate_reason_counts = Counter(
        reason for reasons in candidate_reason_sets.values() for reason in reasons
    )
    first_executable_by_path: dict[tuple[str, ...], Mapping[str, Any]] = {}
    for row in sorted(executable, key=lambda item: str(item.get("decision_at_utc") or "")):
        first_executable_by_path.setdefault(_candidate_path_identity(row), row)

    scored: list[tuple[Mapping[str, Any], float]] = []
    current_class_counts: Counter[str] = Counter()
    for path, rows_for_path in rows_by_candidate_path.items():
        first_executable = first_executable_by_path.get(path)
        representative = first_executable or min(
            rows_for_path, key=lambda item: str(item.get("decision_at_utc") or "")
        )
        settlement_status = str(representative.get("official_token_outcome") or "NO_EVIDENCE")
        payout = _number(representative.get("token_payout"))
        if settlement_cache is not None:
            settlement_status, payout = _settlement(
                settlement_cache,
                str(representative.get("event_slug") or ""),
                str(representative.get("token_id") or ""),
            )
        if first_executable is None:
            current_class_counts["CORRECTLY_SKIPPED_NO_EXECUTABLE_PROOF"] += 1
            continue
        known = first_executable.get("known_at_decision")
        known = known if isinstance(known, Mapping) else {}
        shares = _number(known.get("shares"))
        principal = _number(known.get("principal_usd"))
        entry_fee = _number(known.get("entry_fee_usd"))
        if settlement_status != "PROVEN" or payout is None:
            current_class_counts["UNRESOLVED_NO_OFFICIAL_TOKEN_OUTCOME"] += 1
            continue
        if shares is None or principal is None or entry_fee is None:
            current_class_counts["CORRECTLY_SKIPPED_NO_EXECUTABLE_PROOF"] += 1
            continue
        research_pnl = payout * shares - principal - entry_fee
        scored.append((first_executable, research_pnl))
        current_class_counts[
            "POTENTIALLY_MISSED_RESEARCH"
            if research_pnl > 0 else "CORRECTLY_SKIPPED_AFTER_OUTCOME"
        ] += 1
    pnl = sum(value for _row, value in scored)
    top_reason, top_count = (
        unique_candidate_reason_counts.most_common(1)[0]
        if unique_candidate_reason_counts else (None, 0)
    )
    unique_candidate_count = len(unique_candidate_paths)
    insight_eligible = bool(
        unique_candidate_count >= 5
        and top_count >= 3
        and top_count / unique_candidate_count >= 0.30
    )
    return {
        "schema_version": "missed_opportunity_daily_report_v3",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "report_date_utc": report_date,
        "candidate_evaluation_rows": len(selected),
        "missed_candidate_evaluations": len(selected),
        "unique_candidate_paths": unique_candidate_count,
        "unique_station_dates": len(unique_station_dates),
        "unique_decision_snapshots": len(unique_decision_snapshots),
        "classification_counts": dict(sorted(class_counts.items())),
        "reason_counts": dict(reason_counts.most_common()),
        "unique_candidate_reason_counts": dict(unique_candidate_reason_counts.most_common()),
        "unique_candidate_current_classification_counts": dict(
            sorted(current_class_counts.items())
        ),
        "provably_executable_evaluations": len(executable),
        "provably_executable_at_decision": len(executable),
        "provably_executable_share": round(len(executable) / len(selected), 6) if selected else 0.0,
        "provably_executable_unique_candidate_paths": len(executable_candidate_paths),
        "provably_executable_unique_candidate_share": (
            round(len(executable_candidate_paths) / unique_candidate_count, 6)
            if unique_candidate_count else 0.0
        ),
        "officially_scored_executable": len(scored),
        "officially_scored_unique_candidate_paths": len(scored),
        "hypothetical_hold_to_settlement_pnl_after_entry_costs_usd": round(pnl, 8),
        "pnl_is_research_only": True,
        "top_repeating_reason": {"reason": top_reason, "count": top_count},
        "counting_contract": {
            "candidate_evaluation_rows": "every causal decision-time evaluation retained in the ledger",
            "unique_candidate_paths": "station/date/event/strategy/token/side/bucket, independent of repeated evaluation time",
            "unique_decision_snapshots": "station/date/decision timestamp/capture generation",
            "research_pnl": "first provably executable observation per unique candidate path, scored once after exact token settlement",
            "not_a_trade_count": True,
        },
        "telegram_daily_insight": {
            "eligible": insight_eligible,
            "aggregate_only": True,
            "individual_missed_cards_allowed": False,
            "delivery_authority": False,
        },
        "decision_influence": False,
        "live_changed": False,
        "orders_sent": False,
        "risk_changed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--journal-dir", type=Path, required=True)
    parser.add_argument("--settlement-cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--report-date")
    parser.add_argument("--backfill", action="store_true")
    args = parser.parse_args()
    cache = json.loads(args.settlement_cache.read_text(encoding="utf-8"))
    state = json.loads(args.state.read_text(encoding="utf-8")) if args.state.exists() else {}
    records, next_state = incremental_records(
        sorted(args.journal_dir.glob("airport_degree_transition_*.jsonl")),
        state=state,
        backfill=args.backfill,
    )
    candidate_evaluation_rows = build_rows(
        records,
        settlement_cache=cache,
    )
    existing_ledger_rows = list(_jsonl([args.ledger])) if args.ledger.exists() else []
    rows, suppressed_unchanged = retain_material_transitions(
        candidate_evaluation_rows,
        existing_rows=existing_ledger_rows,
    )
    for row in rows:
        _append_jsonl(args.ledger, row)
    ledger_rows = [*existing_ledger_rows, *rows]
    report_date = args.report_date or datetime.now(timezone.utc).date().isoformat()
    payload = {
        "schema_version": "missed_opportunity_shadow_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "new_rows": len(rows),
        "new_candidate_evaluation_rows": len(candidate_evaluation_rows),
        "new_material_transition_rows": len(rows),
        "suppressed_unchanged_evaluations": suppressed_unchanged,
        "daily_report": daily_report(
            ledger_rows,
            report_date=report_date,
            settlement_cache=cache,
        ),
        "incremental_state": {
            "last_scan_records": next_state["last_scan_records"],
            "backlog_suppressed": bool(next_state["backlog_suppressed_paths"]),
        },
        "decision_influence": False,
        "safety": {
            "paper_only": True,
            "shadow_only": True,
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }
    args.state.parent.mkdir(parents=True, exist_ok=True)
    args.state.write_text(json.dumps(next_state, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"new_rows": len(rows), "daily_report": payload["daily_report"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
