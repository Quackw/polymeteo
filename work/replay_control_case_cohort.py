#!/usr/bin/env python3
"""Audit a fixed control-case cohort from retained paper/shadow journals.

The report is deliberately conservative: repeated shadow selections are not
treated as separate trades, screenshot outcomes are not treated as official
settlements, and PnL stays NO_EVIDENCE until an official token closeout is
joined.  The tool is read-only with respect to runtime state.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
ROLE_ORDER = ("current_yes", "current_no", "higher_step_1_yes", "higher_step_2_yes")
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def jsonl(path: Path) -> Iterable[dict[str, Any]]:
    try:
        stream = path.open(encoding="utf-8")
    except OSError:
        return
    with stream:
        for line in stream:
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                yield value


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def sha256_file(path: Path) -> str | None:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def source_integrity(event: dict[str, Any]) -> dict[str, Any]:
    existing = event.get("source_integrity")
    if isinstance(existing, dict) and existing.get("code"):
        return existing
    # Import lazily so the replay remains usable from /tmp with ROOT on PYTHONPATH.
    from core.airport_degree_transition_shadow_v1 import source_integrity_observation

    return source_integrity_observation(event)


def quote_capture(event: dict[str, Any]) -> datetime | None:
    for row in (event.get("alternatives") or {}).values():
        quote = row.get("quote") if isinstance(row, dict) else {}
        parsed = parse_time((quote or {}).get("captured_at_utc"))
        if parsed is not None:
            return parsed
    return None


def four_book_observation(event: dict[str, Any], board_time: datetime | None) -> dict[str, Any]:
    alternatives = event.get("alternatives") if isinstance(event.get("alternatives"), dict) else {}
    missing_roles: list[str] = []
    missing_bid_roles: list[str] = []
    generation_ids: set[str] = set()
    ages: list[float] = []
    for role in ROLE_ORDER:
        row = alternatives.get(role) if isinstance(alternatives.get(role), dict) else {}
        quote = row.get("quote") if isinstance(row.get("quote"), dict) else {}
        if quote.get("present") is not True:
            missing_roles.append(role)
            continue
        generation = str(quote.get("capture_generation_id") or "")
        if generation:
            generation_ids.add(generation)
        if quote.get("best_bid") is None:
            missing_bid_roles.append(role)
        captured = parse_time(quote.get("captured_at_utc"))
        if captured is not None and board_time is not None:
            ages.append(max(0.0, (board_time - captured).total_seconds()))
    max_age = max(ages) if ages else None
    complete = not missing_roles and len(generation_ids) == 1
    fresh = complete and max_age is not None and max_age <= 300.0
    return {
        "status": "PROVEN" if complete and fresh else "NO_EVIDENCE",
        "complete_four_roles": complete,
        "same_generation": complete,
        "fresh_at_decision": fresh,
        "max_age_seconds": round(max_age, 3) if max_age is not None else None,
        "missing_roles": missing_roles,
        "missing_bid_roles": missing_bid_roles,
        "capture_generation_ids": sorted(generation_ids),
    }


def settlement_for_case(closeouts: dict[str, Any], station: str, local_date: str) -> dict[str, Any]:
    matched = []
    for key, row in (closeouts.get("passports") or {}).items():
        if not isinstance(row, dict):
            continue
        row_station = str(
            row.get("settlement_station") or row.get("market_station") or row.get("icao") or ""
        ).upper()
        row_date = str(row.get("market_date") or row.get("local_date") or "")
        if row_station == station and row_date == local_date:
            matched.append({"position_key": key, **row})
    if not matched:
        return {
            "status": "NO_EVIDENCE",
            "reason": "official token settlement and weather closeout are not joined for this case",
        }
    proven = [row for row in matched if row.get("status") == "PROVEN"]
    return {
        "status": "PROVEN" if proven else "NO_EVIDENCE",
        "matched_passports": matched,
    }


def v11_positions(state: dict[str, Any], station: str, local_date: str) -> list[dict[str, Any]]:
    result = []
    for lifecycle in ("active", "closed"):
        for key, row in (state.get(lifecycle) or {}).items():
            if not isinstance(row, dict):
                continue
            contract = ((row.get("entry_passport") or {}).get("station_contract") or {})
            row_station = str(
                row.get("settlement_station") or row.get("icao") or contract.get("settlement_station") or ""
            ).upper()
            row_date = str(row.get("market_date") or "")
            if row_station == station and row_date == local_date:
                result.append({"position_key": key, "lifecycle": lifecycle, **row})
    return result


def case_report(
    case: dict[str, Any],
    v12_records: list[dict[str, Any]],
    transition_records: list[dict[str, Any]],
    closeouts: dict[str, Any],
    v11_state: dict[str, Any],
) -> dict[str, Any]:
    station = str(case["station"]).upper()
    local_date = str(case["local_date"])
    key = (station, local_date)
    v12_events: list[tuple[datetime | None, dict[str, Any]]] = []
    receipt_count = 0
    for record in v12_records:
        board_time = parse_time(record.get("board_generated_at_utc"))
        receipt_count += sum(
            str(row.get("icao") or "").upper() == station
            and str(row.get("local_date") or "") == local_date
            for row in record.get("event_receipts") or []
            if isinstance(row, dict)
        )
        for event in record.get("selection_events") or []:
            if not isinstance(event, dict):
                continue
            if (str(event.get("icao") or "").upper(), str(event.get("local_date") or "")) == key:
                v12_events.append((board_time, event))

    integrity_counts: Counter[str] = Counter()
    old_selection_counts: Counter[str] = Counter()
    repaired_selection_counts: Counter[str] = Counter()
    book_counts: Counter[str] = Counter()
    missing_bid_counts: Counter[str] = Counter()
    replacement_ready_snapshots = 0
    first_capture = None
    last_capture = None
    for board_time, event in v12_events:
        integrity = source_integrity(event)
        integrity_counts[str(integrity.get("code") or "UNKNOWN")] += 1
        books = four_book_observation(event, board_time)
        book_counts[books["status"]] += 1
        missing_bid_counts.update(books["missing_bid_roles"])
        if books["status"] == "PROVEN" and not books["missing_bid_roles"]:
            replacement_ready_snapshots += 1
        selected = event.get("single_monetary_shadow_selection")
        if isinstance(selected, dict):
            role = str(selected.get("role") or "UNKNOWN")
            old_selection_counts[role] += 1
            if integrity.get("status") == "PROVEN" and books["status"] == "PROVEN":
                repaired_selection_counts[role] += 1
        captured = quote_capture(event)
        if captured is not None:
            first_capture = captured if first_capture is None else min(first_capture, captured)
            last_capture = captured if last_capture is None else max(last_capture, captured)

    transition_events = []
    observed_strategies: Counter[str] = Counter()
    selected_strategies: Counter[str] = Counter()
    repaired_selected_strategies: Counter[str] = Counter()
    for record in transition_records:
        for event in record.get("events") or []:
            if not isinstance(event, dict):
                continue
            if (str(event.get("icao") or "").upper(), str(event.get("local_date") or "")) != key:
                continue
            transition_events.append(event)
            for name, row in (event.get("strategy_observations") or {}).items():
                if isinstance(row, dict) and row.get("status") == "OBSERVED":
                    observed_strategies[name] += 1
            selected = event.get("single_monetary_shadow_selection")
            if isinstance(selected, dict):
                name = str(selected.get("strategy") or "UNKNOWN")
                selected_strategies[name] += 1
                if source_integrity(event).get("status") == "PROVEN":
                    repaired_selected_strategies[name] += 1

    settlement = settlement_for_case(closeouts, station, local_date)
    positions = v11_positions(v11_state, station, local_date)
    causal_capture_status = (
        "PROVEN"
        if book_counts["PROVEN"] > 0 and integrity_counts["SOURCE_ALIGNED"] > 0
        else "NO_EVIDENCE"
    )
    pnl_status = "PROVEN" if positions and settlement["status"] == "PROVEN" else "NO_EVIDENCE"
    return {
        "case_id": str(case.get("case_id") or f"{station}|{local_date}"),
        "city": case.get("city"),
        "station": station,
        "local_date": local_date,
        "control_case_document": case.get("control_case_document"),
        "v12": {
            "receipt_count": receipt_count,
            "selection_event_count": len(v12_events),
            "first_capture_utc": first_capture.isoformat() if first_capture else None,
            "last_capture_utc": last_capture.isoformat() if last_capture else None,
            "source_integrity_counts": dict(sorted(integrity_counts.items())),
            "old_selection_counts": dict(sorted(old_selection_counts.items())),
            "source_and_book_gate_selection_counts": dict(sorted(repaired_selection_counts.items())),
            "complete_fresh_four_book_snapshots": book_counts["PROVEN"],
            "incomplete_or_stale_four_book_snapshots": book_counts["NO_EVIDENCE"],
            "all_four_bids_available_for_replacement_snapshots": replacement_ready_snapshots,
            "missing_bid_counts": dict(sorted(missing_bid_counts.items())),
        },
        "airport_degree_transition_shadow": {
            "event_count": len(transition_events),
            "observed_strategy_counts": dict(sorted(observed_strategies.items())),
            "selected_strategy_counts": dict(sorted(selected_strategies.items())),
            "source_integrity_repaired_selected_strategy_counts": dict(
                sorted(repaired_selected_strategies.items())
            ),
        },
        "frozen_v11": {
            "position_count": len(positions),
            "positions": positions,
        },
        "official_closeout": settlement,
        "causal_capture_status": causal_capture_status,
        "paper_pnl_status": pnl_status,
        "classification": (
            "NO_EVIDENCE"
            if pnl_status != "PROVEN"
            else "PROVEN"
        ),
        "reason": (
            "no official joined settlement and single-position paper lifecycle"
            if pnl_status != "PROVEN"
            else "official closeout joined to a recorded paper position"
        ),
        "all_observations_retained": True,
    }


def build(
    manifest: dict[str, Any],
    v12_records: list[dict[str, Any]],
    transition_records: list[dict[str, Any]],
    closeouts: dict[str, Any],
    v11_state: dict[str, Any],
) -> dict[str, Any]:
    cases = [
        case_report(case, v12_records, transition_records, closeouts, v11_state)
        for case in manifest.get("cases") or []
        if isinstance(case, dict)
    ]
    return {
        "schema_version": "control_case_cohort_causal_replay_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cohort": manifest.get("cohort"),
        "case_count": len(cases),
        "summary": {
            "proven_pnl_cases": sum(row["paper_pnl_status"] == "PROVEN" for row in cases),
            "no_evidence_pnl_cases": sum(row["paper_pnl_status"] != "PROVEN" for row in cases),
            "cases_with_fresh_four_book_capture": sum(
                row["v12"]["complete_fresh_four_book_snapshots"] > 0 for row in cases
            ),
            "frozen_v11_positions": sum(row["frozen_v11"]["position_count"] for row in cases),
            "old_v12_selection_observations": sum(
                sum(row["v12"]["old_selection_counts"].values()) for row in cases
            ),
            "source_and_book_gate_selection_observations": sum(
                sum(row["v12"]["source_and_book_gate_selection_counts"].values()) for row in cases
            ),
            "replacement_fully_proven_snapshots": sum(
                row["v12"]["all_four_bids_available_for_replacement_snapshots"] for row in cases
            ),
            "source_conflict_observations": sum(
                row["v12"]["source_integrity_counts"].get("SETTLEMENT_SOURCE_CONFLICT", 0)
                for row in cases
            ),
        },
        "cases": cases,
        "acceptance": {
            "status": "NO_EVIDENCE" if any(row["paper_pnl_status"] != "PROVEN" for row in cases) else "PROVEN",
            "reason": "every case requires official closeout plus one recorded monetary lifecycle",
            "winner_only_selection": False,
            "negative_and_missing_evidence_preserved": True,
        },
        "safety": SAFETY,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--v12-journal", type=Path, required=True)
    parser.add_argument("--transition-journal", type=Path, required=True)
    parser.add_argument("--official-closeouts", type=Path, required=True)
    parser.add_argument("--v11-state", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = build(
        read_json(args.manifest),
        list(jsonl(args.v12_journal)),
        list(jsonl(args.transition_journal)),
        read_json(args.official_closeouts),
        read_json(args.v11_state),
    )
    report["inputs"] = {
        "manifest": {"path": str(args.manifest), "sha256": sha256_file(args.manifest)},
        "v12_journal": {"path": str(args.v12_journal), "sha256": sha256_file(args.v12_journal)},
        "transition_journal": {
            "path": str(args.transition_journal),
            "sha256": sha256_file(args.transition_journal),
        },
        "official_closeouts": {
            "path": str(args.official_closeouts),
            "sha256": sha256_file(args.official_closeouts),
        },
        "v11_state": {"path": str(args.v11_state), "sha256": sha256_file(args.v11_state)},
    }
    atomic_json(args.output, report)
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
