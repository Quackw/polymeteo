#!/usr/bin/env python3
"""
Build a research-oriented city-day dataset from Polymarket weather bucket history.

This is still market-centric, but closer to how we will reason about NO setups:
- where the winning bucket sat in the ladder
- which tail buckets lost
- whether the winner was central or edge-biased
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR

DEFAULT_INPUT_PATH = BASE_DIR / "data/weather_city_days.jsonl"
DEFAULT_OUTPUT_PATH = BASE_DIR / "data/weather_city_day_research.jsonl"
DEFAULT_REPORT_PATH = BASE_DIR / "docs/weather_market_research.md"

CITY_ALIASES = {
    "nyc": "New York City",
}


def normalize_city(city: str) -> str:
    key = city.strip().lower()
    return CITY_ALIASES.get(key, city.strip())


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def bucket_position_label(index: int, count: int) -> str:
    if count <= 0 or index < 0:
        return "unknown"
    if index == 0 or index == count - 1:
        return "edge"
    if index == 1 or index == count - 2:
        return "near_edge"
    midpoint = (count - 1) / 2
    if abs(index - midpoint) <= 0.5:
        return "center"
    return "inner"


def build_research_rows(city_days: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in city_days:
        bucket_labels = list(item.get("bucket_labels") or [])
        slugs = list(item.get("slugs") or [])
        winning_bucket = item.get("winning_bucket")
        winning_slug = item.get("winning_slug")
        bucket_count = int(item.get("bucket_count") or len(bucket_labels) or 0)

        try:
            winning_index = bucket_labels.index(winning_bucket) if winning_bucket in bucket_labels else -1
        except Exception:
            winning_index = -1

        previous_bucket = bucket_labels[winning_index - 1] if winning_index > 0 else None
        next_bucket = bucket_labels[winning_index + 1] if 0 <= winning_index < len(bucket_labels) - 1 else None
        previous_slug = slugs[winning_index - 1] if winning_index > 0 and winning_index - 1 < len(slugs) else None
        next_slug = slugs[winning_index + 1] if 0 <= winning_index < len(slugs) - 1 and winning_index + 1 < len(slugs) else None

        rows.append(
            {
                "city": normalize_city(str(item.get("city") or "")),
                "raw_city": item.get("city"),
                "contract_date": item.get("contract_date"),
                "contract_date_iso": item.get("contract_date_iso"),
                "bucket_count": bucket_count,
                "winning_bucket": winning_bucket,
                "winning_slug": winning_slug,
                "winning_index": winning_index,
                "winning_position": bucket_position_label(winning_index, bucket_count),
                "lower_tail_bucket": bucket_labels[0] if bucket_labels else None,
                "lower_tail_slug": slugs[0] if slugs else None,
                "upper_tail_bucket": bucket_labels[-1] if bucket_labels else None,
                "upper_tail_slug": slugs[-1] if slugs else None,
                "adjacent_lower_bucket": previous_bucket,
                "adjacent_lower_slug": previous_slug,
                "adjacent_upper_bucket": next_bucket,
                "adjacent_upper_slug": next_slug,
                "source_hints": list(item.get("source_hints") or []),
                "yes_count": int(item.get("yes_count") or 0),
                "no_count": int(item.get("no_count") or 0),
                "unknown_count": int(item.get("unknown_count") or 0),
                "bucket_labels": bucket_labels,
                "slugs": slugs,
            }
        )
    return rows


def write_jsonl(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def build_report(rows: list[dict[str, Any]], input_path: Path, output_path: Path) -> str:
    position_counts = Counter(row["winning_position"] for row in rows)
    city_counts = Counter(row["city"] for row in rows)
    bucket_counts = Counter(int(row["bucket_count"]) for row in rows)
    source_counts = Counter(
        source
        for row in rows
        for source in (row.get("source_hints") or ["unknown"])
    )

    edge_days = [row for row in rows if row["winning_position"] == "edge"]
    near_edge_days = [row for row in rows if row["winning_position"] == "near_edge"]
    center_days = [row for row in rows if row["winning_position"] == "center"]

    lines = [
        "# Weather Market Research Layer",
        "",
        f"- Input city-day dataset: `{input_path}`",
        f"- Output research dataset: `{output_path}`",
        f"- Total city-days: `{len(rows)}`",
        f"- Edge winners: `{len(edge_days)}`",
        f"- Near-edge winners: `{len(near_edge_days)}`",
        f"- Center winners: `{len(center_days)}`",
        "",
        "## Why This Layer Matters",
        "",
        "- This is the first dataset shaped for NO research, not just raw market history.",
        "- It tells us whether the winning bucket tends to sit at the edge of the ladder or closer to the middle.",
        "- For NO monetization, edge and near-edge winners are usually the most interesting because tail buckets are often where market overreaction lives.",
        "",
        "## Winner Position",
        "",
    ]

    for label, count in position_counts.most_common():
        lines.append(f"- `{label}`: `{count}`")

    lines.extend([
        "",
        "## Buckets Per Day",
        "",
    ])
    for bucket_count, count in sorted(bucket_counts.items()):
        lines.append(f"- `{bucket_count}` buckets: `{count}`")

    lines.extend([
        "",
        "## Sources",
        "",
    ])
    for source, count in source_counts.most_common():
        lines.append(f"- `{source}`: `{count}`")

    lines.extend([
        "",
        "## Top Cities",
        "",
    ])
    for city, count in city_counts.most_common(20):
        lines.append(f"- `{city}`: `{count}`")

    lines.extend([
        "",
        "## Sample Edge / Near-Edge Days",
        "",
    ])

    examples = edge_days[:10] + near_edge_days[:10]
    for row in examples[:20]:
        lines.append(
            f"- `{row['city']}` on `{row['contract_date']}`: "
            f"winner `{row['winning_bucket']}` | position `{row['winning_position']}` | "
            f"tails `{row['lower_tail_bucket']}` / `{row['upper_tail_bucket']}`"
        )

    lines.extend([
        "",
        "## What We Can Test Next",
        "",
        "- Whether our weather model is especially good at rejecting losing tail buckets.",
        "- Whether after-peak calm days push the winner toward the center or keep it away from upper tails.",
        "- Whether NO on upper-tail buckets works better than NO on lower-tail buckets in specific cities.",
    ])

    return "\n".join(lines) + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build research-friendly weather market city-day dataset.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_PATH, help="Path to weather_city_days.jsonl")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH, help="Path to research JSONL output")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH, help="Path to Markdown report output")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.input.exists():
        raise SystemExit(f"Input dataset not found: {args.input}")

    city_days = load_jsonl(args.input)
    rows = build_research_rows(city_days)
    write_jsonl(rows, args.output)
    report = build_report(rows, args.input, args.output)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(report, encoding="utf-8")

    print(f"city_days={len(city_days)}")
    print(f"research_rows={len(rows)}")
    print(f"output={args.output}")
    print(f"report={args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
