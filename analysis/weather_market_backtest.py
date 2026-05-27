#!/usr/bin/env python3
"""
Extract and summarize weather markets from the Polymarket SQLite backfill.

This is intentionally market-centric:
- it tells us what weather markets existed and how they resolved
- it does NOT yet inject our airport / live-weather model edge

That makes it a good first-stage historical layer for later NO-focused research.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR

DEFAULT_LOCAL_DB_PATH = BASE_DIR / "external/poly-market-backtesting/data/polymarket.sqlite"
DEFAULT_DB_PATH = DEFAULT_LOCAL_DB_PATH
DEFAULT_OUTPUT_PATH = BASE_DIR / "docs/weather_market_backtest.md"
DEFAULT_CITY_DAY_OUTPUT_PATH = BASE_DIR / "data/weather_city_days.jsonl"
POLYMARKET_BACKTEST_DB_ENV = "POLYMARKET_BACKTEST_DB"


TEMP_QUESTION_RE = re.compile(
    r"Will the highest temperature in (?P<city>.+?) be (?P<bucket>.+?) on (?P<date>.+?)\?",
    re.IGNORECASE,
)
GLOBAL_TEMP_RE = re.compile(
    r"Will global temperature increase by (?P<bucket>.+?) in (?P<period>.+?)\?",
    re.IGNORECASE,
)


def default_db_path() -> Path:
    override = os.getenv(POLYMARKET_BACKTEST_DB_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    return DEFAULT_LOCAL_DB_PATH


@dataclass
class MarketRecord:
    market_id: str
    slug: str
    closed_time: str
    question: str
    description: str
    tag_slugs: list[str]
    tag_labels: list[str]
    resolution: Optional[str]
    market_type: str
    city: Optional[str] = None
    contract_date: Optional[str] = None
    contract_date_iso: Optional[str] = None
    bucket_label: Optional[str] = None
    source_hint: Optional[str] = None


@dataclass
class CityDayRecord:
    city: str
    contract_date: str
    contract_date_iso: Optional[str]
    bucket_count: int
    winning_bucket: Optional[str]
    winning_slug: Optional[str]
    yes_count: int
    no_count: int
    unknown_count: int
    source_hints: list[str]
    bucket_labels: list[str]
    slugs: list[str]


def parse_outcome_prices(raw: object) -> Optional[list[float]]:
    if raw is None:
        return None
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except Exception:
            return None
        if not isinstance(parsed, list):
            return None
        raw = parsed
    if not isinstance(raw, list):
        return None

    prices = []
    for item in raw:
        try:
            prices.append(float(item))
        except Exception:
            return None
    return prices


def classify_resolution(payload: dict) -> Optional[str]:
    outcomes = payload.get("outcomes")
    if isinstance(outcomes, str):
        try:
            outcomes = json.loads(outcomes)
        except Exception:
            return None
    if not isinstance(outcomes, list) or [str(x) for x in outcomes] != ["Yes", "No"]:
        return None

    prices = parse_outcome_prices(payload.get("outcomePrices"))
    if not prices or len(prices) != 2:
        return None

    yes_price, no_price = prices
    if yes_price == no_price:
        return None
    return "yes" if yes_price > no_price else "no"


def get_tags(payload: dict) -> tuple[list[str], list[str]]:
    raw_tags = payload.get("tags") or []
    tag_slugs: list[str] = []
    tag_labels: list[str] = []
    for tag in raw_tags:
        if isinstance(tag, dict):
            slug = str(tag.get("slug", "") or "").strip().lower()
            label = str(tag.get("label", "") or "").strip().lower()
            if slug:
                tag_slugs.append(slug)
            if label:
                tag_labels.append(label)
        else:
            text = str(tag).strip().lower()
            if text:
                tag_labels.append(text)
    return tag_slugs, tag_labels


def infer_source_hint(description: str) -> Optional[str]:
    desc = description.lower()
    if "wunderground" in desc:
        return "wunderground"
    if "airport station" in desc:
        return "airport_station"
    if "national hurricane center" in desc:
        return "nhc"
    if "noaa" in desc:
        return "noaa"
    return None


def classify_weather_market(payload: dict, slug: str, closed_time: str) -> Optional[MarketRecord]:
    question = str(payload.get("question", "") or "").strip()
    description = str(payload.get("description", "") or "").strip()
    tag_slugs, tag_labels = get_tags(payload)
    hay = " ".join([slug or "", question, description, " ".join(tag_slugs), " ".join(tag_labels)]).lower()
    resolution = classify_resolution(payload)
    source_hint = infer_source_hint(description)
    market_id = str(payload.get("id", "") or "")
    end_date = str(payload.get("endDate", "") or "").strip()
    contract_date_iso = end_date[:10] if len(end_date) >= 10 else None

    temp_match = TEMP_QUESTION_RE.search(question)
    if temp_match:
        return MarketRecord(
            market_id=market_id,
            slug=slug,
            closed_time=closed_time,
            question=question,
            description=description,
            tag_slugs=tag_slugs,
            tag_labels=tag_labels,
            resolution=resolution,
            market_type="highest_temp_bucket",
            city=temp_match.group("city").strip(),
            contract_date=temp_match.group("date").strip(),
            contract_date_iso=contract_date_iso,
            bucket_label=temp_match.group("bucket").strip(),
            source_hint=source_hint,
        )

    global_temp_match = GLOBAL_TEMP_RE.search(question)
    if global_temp_match:
        return MarketRecord(
            market_id=market_id,
            slug=slug,
            closed_time=closed_time,
            question=question,
            description=description,
            tag_slugs=tag_slugs,
            tag_labels=tag_labels,
            resolution=resolution,
            market_type="global_temp_bucket",
            city="global",
            contract_date=global_temp_match.group("period").strip(),
            contract_date_iso=contract_date_iso,
            bucket_label=global_temp_match.group("bucket").strip(),
            source_hint=source_hint,
        )

    if "hurricane" in hay or "storm" in hay or "cyclone" in hay:
        return MarketRecord(
            market_id=market_id,
            slug=slug,
            closed_time=closed_time,
            question=question,
            description=description,
            tag_slugs=tag_slugs,
            tag_labels=tag_labels,
            resolution=resolution,
            market_type="storm_hurricane",
            source_hint=source_hint,
        )

    if "snow" in hay:
        return MarketRecord(
            market_id=market_id,
            slug=slug,
            closed_time=closed_time,
            question=question,
            description=description,
            tag_slugs=tag_slugs,
            tag_labels=tag_labels,
            resolution=resolution,
            market_type="snow",
            source_hint=source_hint,
        )

    if "rainfall" in hay or "rain" in hay:
        return MarketRecord(
            market_id=market_id,
            slug=slug,
            closed_time=closed_time,
            question=question,
            description=description,
            tag_slugs=tag_slugs,
            tag_labels=tag_labels,
            resolution=resolution,
            market_type="rain",
            source_hint=source_hint,
        )

    if "weather" in tag_slugs or "weather" in tag_labels:
        return MarketRecord(
            market_id=market_id,
            slug=slug,
            closed_time=closed_time,
            question=question,
            description=description,
            tag_slugs=tag_slugs,
            tag_labels=tag_labels,
            resolution=resolution,
            market_type="other_weather",
            source_hint=source_hint,
        )

    return None


def iterate_weather_markets(db_path: Path) -> list[MarketRecord]:
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.cursor()
        rows = cur.execute(
            "SELECT id, slug, closed_time, payload_json FROM markets ORDER BY page_no ASC, id ASC"
        ).fetchall()
        weather_records: list[MarketRecord] = []
        for market_id, slug, closed_time, payload_json in rows:
            try:
                payload = json.loads(payload_json)
            except Exception:
                continue
            if "id" not in payload and market_id:
                payload["id"] = market_id
            record = classify_weather_market(payload, slug or "", closed_time or "")
            if record is not None:
                weather_records.append(record)
        return weather_records
    finally:
        conn.close()


def build_city_day_records(records: list[MarketRecord]) -> list[CityDayRecord]:
    day_groups: dict[tuple[str, str], list[MarketRecord]] = defaultdict(list)
    for record in records:
        if record.market_type == "highest_temp_bucket" and record.city and record.contract_date:
            day_groups[(record.city, record.contract_date)].append(record)

    city_days: list[CityDayRecord] = []
    for (city, contract_date), group in sorted(day_groups.items(), key=lambda item: (item[0][0].lower(), item[0][1].lower())):
        yes_markets = [item for item in group if item.resolution == "yes"]
        winning_market = yes_markets[0] if yes_markets else None
        source_hints = sorted({item.source_hint for item in group if item.source_hint})
        city_days.append(
            CityDayRecord(
                city=city,
                contract_date=contract_date,
                contract_date_iso=winning_market.contract_date_iso if winning_market else None,
                bucket_count=len(group),
                winning_bucket=winning_market.bucket_label if winning_market else None,
                winning_slug=winning_market.slug if winning_market else None,
                yes_count=len(yes_markets),
                no_count=sum(1 for item in group if item.resolution == "no"),
                unknown_count=sum(1 for item in group if item.resolution not in ("yes", "no")),
                source_hints=source_hints,
                bucket_labels=[item.bucket_label or "" for item in group],
                slugs=[item.slug for item in group],
            )
        )
    return city_days


def write_city_day_dataset(records: list[CityDayRecord], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        for record in records:
            row = {
                "city": record.city,
                "contract_date": record.contract_date,
                "contract_date_iso": record.contract_date_iso,
                "bucket_count": record.bucket_count,
                "winning_bucket": record.winning_bucket,
                "winning_slug": record.winning_slug,
                "yes_count": record.yes_count,
                "no_count": record.no_count,
                "unknown_count": record.unknown_count,
                "source_hints": record.source_hints,
                "bucket_labels": record.bucket_labels,
                "slugs": record.slugs,
            }
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def build_report(records: list[MarketRecord], city_days: list[CityDayRecord], db_path: Path, dataset_path: Path) -> str:
    type_counts = Counter(record.market_type for record in records)
    resolution_counts = Counter(record.resolution or "unknown" for record in records)
    source_counts = Counter(record.source_hint or "unknown" for record in records)

    city_counts = Counter(
        record.city for record in records if record.market_type == "highest_temp_bucket" and record.city
    )
    group_bucket_sizes = Counter(item.bucket_count for item in city_days)
    top_groups = city_days[:20]
    clean_yes_groups = sum(1 for item in city_days if item.yes_count == 1 and item.unknown_count == 0)
    malformed_groups = sum(1 for item in city_days if item.yes_count != 1 or item.unknown_count != 0)

    lines = [
        "# Weather Market Backtest Snapshot",
        "",
        f"- DB: `{db_path}`",
        f"- City-day dataset: `{dataset_path}`",
        f"- Weather markets found: `{len(records)}`",
        f"- Highest-temperature bucket markets: `{type_counts.get('highest_temp_bucket', 0)}`",
        f"- Distinct city-days in highest-temperature markets: `{len(city_days)}`",
        f"- Clean city-days with exactly 1 YES winner: `{clean_yes_groups}`",
        f"- City-days with malformed / incomplete resolution: `{malformed_groups}`",
        "",
        "## Resolution Mix",
        "",
        f"- YES: `{resolution_counts.get('yes', 0)}`",
        f"- NO: `{resolution_counts.get('no', 0)}`",
        f"- Unknown/skipped: `{resolution_counts.get('unknown', 0)}`",
        "",
        "## Market Types",
        "",
    ]

    for market_type, count in type_counts.most_common():
        lines.append(f"- `{market_type}`: `{count}`")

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
        "## Buckets Per City-Day",
        "",
    ])
    for bucket_count, group_count in sorted(group_bucket_sizes.items()):
        lines.append(f"- `{bucket_count}` buckets: `{group_count}` city-days")

    lines.extend([
        "",
        "## Sample City-Day Groups",
        "",
    ])
    for item in top_groups:
        lines.append(
            f"- `{item.city}` on `{item.contract_date}`: `{item.bucket_count}` buckets | "
            f"YES `{item.yes_count}` | NO `{item.no_count}` | winner `{item.winning_bucket or 'unknown'}`"
        )

    lines.extend([
        "",
        "## Why This Helps",
        "",
        "- This is market history, not airport-weather history.",
        "- It tells us how Polymarket structured and resolved weather markets in the past.",
        "- We now also have a city-day dataset, which is the right level to later join with our airport-weather model.",
        "- For NO-monetization, this is useful only after we join it with our own weather model and entry logic.",
        "- Raw NO dominance in bucket markets is expected because each city-day usually has one winning bucket and many losing buckets.",
    ])

    return "\n".join(lines) + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract weather-focused backtest summary from a Polymarket SQLite backfill.")
    parser.add_argument(
        "--db",
        type=Path,
        default=default_db_path(),
        help=f"Path to polymarket.sqlite; defaults to ${POLYMARKET_BACKTEST_DB_ENV} or local external workspace",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH, help="Path to Markdown summary output")
    parser.add_argument("--city-day-output", type=Path, default=DEFAULT_CITY_DAY_OUTPUT_PATH, help="Path to JSONL city-day dataset output")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.db.exists():
        raise SystemExit(f"SQLite DB not found: {args.db}")

    records = iterate_weather_markets(args.db)
    city_days = build_city_day_records(records)
    write_city_day_dataset(city_days, args.city_day_output)
    report = build_report(records, city_days, args.db, args.city_day_output)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8")
    print(f"weather_markets={len(records)}")
    print(f"city_days={len(city_days)}")
    print(f"city_day_dataset={args.city_day_output}")
    print(f"report={args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
