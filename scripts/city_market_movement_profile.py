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
        mark = quote_mark(row)
        if not icao or mark is None:
            continue
        bucket = str(row.get("bucket_label") or row.get("bucket_c") or "")
        generation_rows.setdefault(icao, []).append((bucket, mark))
        item = stats.setdefault(icao, {"icao": icao, "city": row.get("city") or icao, "points": 0, "bucket_ranges": {}})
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
            "leader_bucket_switches": leader_switches,
            "max_single_bucket_mark_move": maximum,
            "movement_class": movement_class(
                snapshots=snapshots,
                leader_switches=leader_switches,
                max_bucket_move=maximum,
            ),
            "measurement_note": "book mark uses midpoint, bid-only bid, or ask-only ask; not Polymarket chart last trade",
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--date", required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    payload = build_profile(iter_rows(args.input), local_date=args.date)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
