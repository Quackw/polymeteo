#!/usr/bin/env python3
"""Read-only audit of native multi-degree reached transitions.

No historical artifact is edited. The output lists proof-exclusion candidates
only; it cannot apply exclusions or alter paper state.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import gzip
import json
import math
from pathlib import Path
import re
from typing import Any, Iterable
from zoneinfo import ZoneInfo


SCHEMA_VERSION = "transition_reached_multi_degree_archive_audit_v1"
NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?")


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def read_json(path: Path | None) -> dict[str, Any]:
    if path is None or not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def read_jsonl(paths: Iterable[Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        try:
            handle = path.open(encoding="utf-8", errors="replace")
        except OSError:
            continue
        with handle:
            for line in handle:
                try:
                    value = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(value, dict):
                    rows.append(value)
    return rows


def label_value(value: Any) -> float | None:
    match = NUMBER.search(str(value or "").replace("−", "-"))
    return number(match.group(0)) if match else None


def request_gap(request: dict[str, Any]) -> tuple[float, float, int] | None:
    previous = number(request.get("previous_max_native"))
    new = number(request.get("new_max_native"))
    if previous is None or new is None:
        return None
    delta = new - previous
    if (
        delta < 2
        or abs(previous - round(previous)) > 1e-9
        or abs(new - round(new)) > 1e-9
        or abs(delta - round(delta)) > 1e-9
    ):
        return None
    return previous, new, round(delta)


def observed_local_hour(request: dict[str, Any]) -> int | None:
    raw = request.get("observed_at_utc")
    timezone_name = request.get("station_timezone") or request.get("timezone")
    if not raw or not timezone_name:
        return None
    try:
        parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return parsed.astimezone(ZoneInfo(str(timezone_name))).hour
    except (ValueError, TypeError, KeyError):
        return None


def bundle_phases(root: Path | None, wanted: set[str]) -> dict[str, str]:
    phases: dict[str, str] = {}
    if root is None or not root.exists() or not wanted:
        return phases
    # Capture directories are keyed by immutable request_id. Read only wanted
    # bundles; do not decompress the complete archive for a sparse audit.
    for request_id in sorted(wanted):
        path = root / request_id / "evidence_bundle.json.gz"
        if not path.exists():
            continue
        try:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                bundle = json.load(handle)
        except (OSError, json.JSONDecodeError):
            continue
        bundle_request_id = str((bundle.get("request") or {}).get("request_id") or "")
        if bundle_request_id != request_id:
            continue
        phase = str((bundle.get("peak_timing_snapshot") or {}).get("phase") or "")
        phases[request_id] = phase or "NO_EVIDENCE"
    return phases


def audit(
    *,
    requests: list[dict[str, Any]],
    cards: list[dict[str, Any]],
    paper_state: dict[str, Any],
    exclusions: dict[str, Any],
    phases: dict[str, str],
) -> dict[str, Any]:
    unique_requests = {
        str(row.get("request_id") or ""): row
        for row in requests if row.get("request_id")
    }
    gap_rows: list[dict[str, Any]] = []
    delta_counts: Counter[str] = Counter()
    station_counts: Counter[str] = Counter()
    city_counts: Counter[str] = Counter()
    unit_counts: Counter[str] = Counter()
    local_hour_counts: Counter[str] = Counter()
    phase_counts: Counter[str] = Counter()
    for request_id, request in unique_requests.items():
        gap = request_gap(request)
        if gap is None:
            continue
        previous, new, delta = gap
        group = "+2" if delta == 2 else "+3" if delta == 3 else "+4+"
        station = str(request.get("station") or "").upper()
        city = str(request.get("city") or station or "UNKNOWN")
        unit = str(request.get("native_unit") or "UNKNOWN").upper()
        hour = observed_local_hour(request)
        phase = phases.get(request_id, "NO_EVIDENCE")
        delta_counts[group] += 1
        station_counts[station or "UNKNOWN"] += 1
        city_counts[city] += 1
        unit_counts[unit] += 1
        local_hour_counts[str(hour) if hour is not None else "NO_EVIDENCE"] += 1
        phase_counts[phase] += 1
        gap_rows.append({
            "request_id": request_id,
            "station": station,
            "city": city,
            "local_date": request.get("local_date"),
            "native_unit": unit,
            "previous_reached": previous,
            "new_reached": new,
            "delta": delta,
            "intermediate_levels": list(range(round(previous) + 1, round(new))),
            "naive_stale_target": previous + 1,
            "correct_exact_next_target": new + 1,
            "observed_local_hour": hour,
            "peak_phase": phase,
        })

    cards_by_id = {
        str(row.get("canary_card_id") or ""): row for row in cards
        if row.get("canary_card_id")
    }
    positions = paper_state.get("positions")
    positions = positions if isinstance(positions, dict) else {}
    excluded_ids = {
        str(row.get("position_id") or "") for row in exclusions.get("positions") or []
        if isinstance(row, dict) and row.get("position_id")
    }
    gap_by_request = {row["request_id"]: row for row in gap_rows}
    paper_gap_positions: list[dict[str, Any]] = []
    wrong_target_positions: list[dict[str, Any]] = []
    for position_id, position in positions.items():
        if not isinstance(position, dict):
            continue
        request_id = str(position.get("source_request_id") or "")
        gap = gap_by_request.get(request_id)
        if gap is None:
            continue
        card = cards_by_id.get(str(position.get("card_id") or ""), {})
        exact = (((card.get("stages") or {}).get("exact_next") or {}).get("evidence") or {})
        actual_target = number(exact.get("bucket_native_value"))
        if actual_target is None:
            actual_target = label_value(exact.get("bucket_label"))
        row = {
            "position_id": position_id,
            "request_id": request_id,
            "station": position.get("station"),
            "local_date": position.get("local_date"),
            "actual_target": actual_target,
            "correct_exact_next_target": gap["correct_exact_next_target"],
            "already_in_adjacency_exclusions": position_id in excluded_ids,
        }
        paper_gap_positions.append(row)
        if actual_target is None or abs(actual_target - gap["correct_exact_next_target"]) > 1e-9:
            wrong_target_positions.append(row)

    return {
        "schema_version": SCHEMA_VERSION,
        "status": "PROVEN",
        "request_count_unique": len(unique_requests),
        "multi_degree_request_count": len(gap_rows),
        "delta_counts": dict(sorted(delta_counts.items())),
        "station_counts": dict(station_counts.most_common()),
        "city_counts": dict(city_counts.most_common()),
        "unit_counts": dict(sorted(unit_counts.items())),
        "observed_local_hour_counts": dict(sorted(local_hour_counts.items())),
        "peak_phase_counts": dict(phase_counts.most_common()),
        "correct_target_differs_from_stale_previous_plus_one_count": len(gap_rows),
        "paper_positions_from_multi_degree_requests": paper_gap_positions,
        "wrong_target_paper_positions": wrong_target_positions,
        "wrong_target_paper_position_count": len(wrong_target_positions),
        "intersection_with_existing_adjacency_exclusions": sum(
            row["already_in_adjacency_exclusions"] for row in paper_gap_positions
        ),
        "proof_exclusion_candidates": [
            {
                **row,
                "reason_code": "REACHED_GAP_PROOF_EXCLUSION_CANDIDATE",
                "automatic_exclusion_applied": False,
            }
            for row in wrong_target_positions
            if not row["already_in_adjacency_exclusions"]
        ],
        "missed_opportunity_verdict": "NEEDS_EVIDENCE",
        "missed_opportunity_reason": (
            "request identity alone does not prove outcome or executable profit"
        ),
        "rows": gap_rows,
        "safety": {
            "history_rewritten": False,
            "proof_exclusions_applied": False,
            "paper_state_changed": False,
            "trading_mutations": 0,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--requests", type=Path, nargs="+", required=True)
    parser.add_argument("--cards", type=Path)
    parser.add_argument("--paper-state", type=Path)
    parser.add_argument("--exclusions", type=Path)
    parser.add_argument("--bundle-root", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    requests = read_jsonl(args.requests)
    wanted = {
        str(row.get("request_id") or "") for row in requests
        if row.get("request_id") and request_gap(row) is not None
    }
    report = audit(
        requests=requests,
        cards=read_jsonl([args.cards]) if args.cards else [],
        paper_state=read_json(args.paper_state),
        exclusions=read_json(args.exclusions),
        phases=bundle_phases(args.bundle_root, wanted),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        key: report[key] for key in (
            "status", "request_count_unique", "multi_degree_request_count",
            "delta_counts", "wrong_target_paper_position_count",
            "intersection_with_existing_adjacency_exclusions",
        )
    }, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
