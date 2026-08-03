#!/usr/bin/env python3
"""Daily per-city movement profile from atomic temperature ladder books.

Observation-only. The profile describes executable quote movement and leader
changes; it does not select trades, alter risk, send Telegram, or place orders.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

try:
    from project_paths import BASE_DIR
except ModuleNotFoundError:  # thin server snapshot
    BASE_DIR = REPO_ROOT


DEFAULT_INPUT = BASE_DIR / "outputs" / "temperature_ladder_books" / "books_2026-08-03.jsonl"
DEFAULT_OUTPUT = BASE_DIR / "reports" / "analysis" / "city_market_movement_profile.json"


def quote_mark(row: Mapping[str, Any]) -> float | None:
    bid, ask = row.get("best_bid"), row.get("best_ask")
    try:
        if bid is not None and ask is not None:
            return (float(bid) + float(ask)) / 2.0
        if bid is not None:
            return float(bid)
        if ask is not None:
            return float(ask)
    except (TypeError, ValueError):
        return None
    return None


def comparable_two_sided_mark(row: Mapping[str, Any]) -> float | None:
    """Return a comparable mark only when both executable sides exist."""

    try:
        bid = float(row["best_bid"])
        ask = float(row["best_ask"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (0.0 <= bid <= ask <= 1.0):
        return None
    return (bid + ask) / 2.0


def iter_rows(path: Path) -> Iterable[Mapping[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, Mapping):
                yield row


def movement_class(*, snapshots: int, leader_switches: int, max_bucket_move: float) -> str:
    if snapshots < 24:
        return "insufficient_intraday_coverage"
    if max_bucket_move >= 0.60 and leader_switches >= 5:
        return "high_reversal_day"
    if max_bucket_move >= 0.60:
        return "large_directional_repricing"
    if leader_switches >= 5:
        return "frequent_leader_flip"
    if max_bucket_move < 0.25 and leader_switches <= 1:
        return "quiet_day"
    return "mixed_movement_day"


def build_profile(rows: Iterable[Mapping[str, Any]], *, local_date: str) -> dict[str, Any]:
    stats: dict[str, dict[str, Any]] = {}
    generations: Counter[str] = Counter()
    switches: Counter[str] = Counter()
    previous_top: dict[str, str] = {}
    current_generation: str | None = None
    generation_rows: dict[str, list[tuple[str, float]]] = {}

    def flush() -> None:
        for icao, values in generation_rows.items():
            if not values:
                continue
            top = max(values, key=lambda item: item[1])[0]
            generations[icao] += 1
            if icao in previous_top and previous_top[icao] != top:
                switches[icao] += 1
            previous_top[icao] = top

    for row in rows:
        if str(row.get("side") or "").upper() != "YES" or str(row.get("local_date") or "") != local_date:
            continue
        generation = str(row.get("capture_generation_id") or "")
        if current_generation is None:
            current_generation = generation
        if generation != current_generation:
            flush()
            generation_rows = {}
            current_generation = generation
        icao = str(row.get("icao") or "").upper()
        raw_mark = quote_mark(row)
        mark = comparable_two_sided_mark(row)
        if not icao or mark is None:
            if icao and raw_mark is not None:
                item = stats.setdefault(
                    icao,
                    {
                        "icao": icao,
                        "city": row.get("city") or icao,
                        "points": 0,
                        "one_sided_points": 0,
                        "bucket_ranges": {},
                    },
                )
                item["one_sided_points"] += 1
            continue
        bucket = str(row.get("bucket_label") or row.get("bucket_c") or "")
        generation_rows.setdefault(icao, []).append((bucket, mark))
        item = stats.setdefault(
            icao,
            {
                "icao": icao,
                "city": row.get("city") or icao,
                "points": 0,
                "one_sided_points": 0,
                "bucket_ranges": {},
            },
        )
        item["points"] += 1
        band = item["bucket_ranges"].setdefault(bucket, [1.0, 0.0])
        band[0] = min(band[0], mark)
        band[1] = max(band[1], mark)
    flush()

    output = []
    for icao, item in sorted(stats.items()):
        moves = [high - low for low, high in item["bucket_ranges"].values()]
        maximum = round(max(moves, default=0.0), 6)
        snapshots = generations[icao]
        leader_switches = switches[icao]
        output.append({
            "icao": icao,
            "city": item["city"],
            "local_date": local_date,
            "snapshot_count": snapshots,
            "quote_point_count": item["points"],
            "one_sided_quote_point_count": item.get("one_sided_points", 0),
            "leader_bucket_switches": leader_switches,
            "max_single_bucket_mark_move": maximum,
            "movement_class": movement_class(
                snapshots=snapshots,
                leader_switches=leader_switches,
                max_bucket_move=maximum,
            ),
            "measurement_note": "movement uses two-sided bid/ask midpoint only; one-sided quotes are retained separately and cannot create a leader switch",
            "decision_influence": False,
        })
    return {
        "schema_version": "city_market_movement_profile_v1",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "local_date": local_date,
        "observation_only": True,
        "summary": {
            "cities": len(output),
            "by_movement_class": dict(Counter(row["movement_class"] for row in output)),
        },
        "rows": output,
    }


def historical_character(days: int, reversal_days: int, quiet_days: int, directional_days: int) -> str:
    """Describe repeated behaviour without promoting a one-day label."""

    if days < 3:
        return "insufficient_multiday_coverage"
    if reversal_days / days >= 0.5:
        return "repeated_reversal_prone"
    if quiet_days / days >= 0.6:
        return "repeated_quiet"
    if directional_days / days >= 0.5:
        return "repeated_directional_repricing"
    return "mixed_multiday_character"


def build_historical_profile(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    retained = [row for row in rows if isinstance(row, Mapping)]
    dates = sorted(
        {
            str(row.get("local_date") or "")
            for row in retained
            if str(row.get("local_date") or "")
        }
    )
    daily_rows: list[dict[str, Any]] = []
    for local_date in dates:
        daily_rows.extend(build_profile(retained, local_date=local_date)["rows"])

    by_city: dict[str, list[Mapping[str, Any]]] = {}
    for row in daily_rows:
        by_city.setdefault(str(row.get("icao") or ""), []).append(row)

    city_rows = []
    for icao, city_days in sorted(by_city.items()):
        covered = [
            row
            for row in city_days
            if row.get("movement_class") != "insufficient_intraday_coverage"
        ]
        counts = Counter(str(row.get("movement_class") or "") for row in covered)
        reversal_days = counts["high_reversal_day"] + counts["frequent_leader_flip"]
        quiet_days = counts["quiet_day"]
        directional_days = counts["large_directional_repricing"]
        city_rows.append(
            {
                "icao": icao,
                "city": city_days[-1].get("city") or icao,
                "dates_seen": sorted(str(row.get("local_date")) for row in city_days),
                "days_seen": len(city_days),
                "days_with_sufficient_intraday_coverage": len(covered),
                "by_movement_class": dict(counts),
                "reversal_or_flip_days": reversal_days,
                "directional_repricing_days": directional_days,
                "quiet_days": quiet_days,
                "historical_character": historical_character(
                    len(covered), reversal_days, quiet_days, directional_days
                ),
                "coverage_note": "character requires at least three sufficiently sampled dates",
                "decision_influence": False,
            }
        )
    return {
        "schema_version": "city_market_movement_history_v1",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "observation_only": True,
        "dates": dates,
        "summary": {
            "dates": len(dates),
            "cities": len(city_rows),
            "by_historical_character": dict(
                Counter(row["historical_character"] for row in city_rows)
            ),
        },
        "rows": city_rows,
        "daily_rows": daily_rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--date")
    parser.add_argument("--history", action="store_true")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    if not args.history and not args.date:
        parser.error("--date is required unless --history is used")
    payload = (
        build_historical_profile(iter_rows(args.input))
        if args.history
        else build_profile(iter_rows(args.input), local_date=args.date)
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
