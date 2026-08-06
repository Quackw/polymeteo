#!/usr/bin/env python3
"""Score a frozen, forward-only v12 cohort without hindsight.

The first ever v12 selection for each station/date owns that key forever.
Keys first selected before the frozen epoch remain diagnostic backfill and can
never migrate into the forward promotion cohort.  The compact state keeps
byte offsets, so regular refreshes read only newly appended journal data.
"""

from __future__ import annotations

import argparse
import json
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

SCHEMA = "source_aligned_v12_forward_score_v1"
STATE_SCHEMA = "source_aligned_v12_forward_state_v1"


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
        results.append({**row, "score": score})
    scored = [row for row in results if (row.get("score") or {}).get("status") == "scored"]
    pending = [row for row in results if (row.get("score") or {}).get("status") != "scored"]
    days = sorted({str(row.get("market_date")) for row in scored})
    pnl = round(sum(float(row["score"]["hold_pnl_after_entry_costs_usd"]) for row in scored), 6)
    sample_complete = len(scored) >= required_closed and len(days) >= required_days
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
        "profit_proven": sample_complete and pnl > 0.0,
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
    backfill: list[dict[str, Any]] = []
    forward: list[dict[str, Any]] = []
    for key, row in (state.get("first_selections") or {}).items():
        if not isinstance(row, dict):
            errors.append(f"first_selection_invalid:{key}")
            continue
        selected_at = parse_time(row.get("selected_at_utc"))
        selection = (row.get("event") or {}).get("single_monetary_shadow_selection") or {}
        if selected_at is None:
            errors.append(f"first_selection_time_invalid:{key}")
            continue
        if frozen is not None and selected_at >= frozen:
            if str(selection.get("selection_formula") or "") != expected_formula:
                errors.append(f"selection_formula_mismatch:{key}")
            if str(row.get("atomic_probability_formula_version") or "") != expected_probability_formula:
                errors.append(f"probability_formula_mismatch:{key}")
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
        "backfill_diagnostic": {"summary": backfill_summary, "cases": backfill_rows},
        "forward": {"summary": forward_summary, "cases": forward_rows},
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
    report = build(config, state, read_json(args.official_weather_closeouts), errors=errors)
    atomic_json(args.state, state)
    atomic_json(args.output, report)
    print(json.dumps({"status": report["status"], "promotion_status": report["promotion_status"], "backfill": report["backfill_diagnostic"]["summary"], "forward": report["forward"]["summary"]}, ensure_ascii=False, sort_keys=True))
    return 1 if report["status"] == "BROKEN" else 0


if __name__ == "__main__":
    raise SystemExit(main())
