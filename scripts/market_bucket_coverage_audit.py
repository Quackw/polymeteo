#!/usr/bin/env python3
"""Audit Polymarket bucket coverage against evidence boards.

This board catches cases where a market bucket visibly moved or won on
Polymarket, but the weather-core evidence/forward boards did not track that
exact bucket. It is read-only: no orders, no live flags, no risk changes.
"""

from __future__ import annotations

import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
QUOTE_HISTORY_DIR = BASE_DIR / "data" / "polymarket_quote_history"
OUTPUT_JSON = ANALYSIS_DIR / "market_bucket_coverage_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "market_bucket_coverage_audit.md"

EVIDENCE_JSONS = [
    ANALYSIS_DIR / "weather_core_watch_evidence_queue.json",
    ANALYSIS_DIR / "forward_core_evidence_board.json",
]
RAW_EVENT_GLOBS = [
    BASE_DIR / "data" / "*" / "raw" / "polymarket_*_series_events.json",
]

CITY_ICAO_HINTS = {
    "shenzhen": "ZGSZ",
    "bao'an": "ZGSZ",
    "baoan": "ZGSZ",
    "jeddah": "OEJN",
    "ankara": "LTAC",
    "tel aviv": "LLBG",
    "tokyo": "RJTT",
}

HELICOPTER_PRICE = 0.80
HELICOPTER_MOVE = 0.35


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any) -> float | None:
    if value in (None, "", "—", "n/a"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def read_json(path: Path) -> Mapping[str, Any] | list[Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def iter_jsonl(path: Path) -> Iterable[Mapping[str, Any]]:
    if not path.exists():
        return
    try:
        handle = path.open("r", encoding="utf-8")
    except OSError:
        return
    with handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, Mapping):
                yield row


def rows_from_payload(payload: Mapping[str, Any] | list[Any]) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping):
        rows = payload.get("rows")
        return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []
    return [row for row in payload if isinstance(row, Mapping)] if isinstance(payload, list) else []


def parse_bucket_c(value: Any) -> float | None:
    direct = safe_float(value)
    if direct is not None:
        return direct
    text = str(value or "")
    match = re.search(r"(-?\d+(?:\.\d+)?)\s*°?\s*C", text, flags=re.IGNORECASE)
    if match:
        return safe_float(match.group(1))
    match = re.search(r"(-?\d+(?:\.\d+)?)", text)
    return safe_float(match.group(1)) if match else None


def yes_price(market: Mapping[str, Any]) -> float | None:
    outcomes = market.get("outcomes")
    prices = market.get("outcomePrices")
    if isinstance(outcomes, str):
        try:
            outcomes = json.loads(outcomes)
        except json.JSONDecodeError:
            outcomes = []
    if isinstance(prices, str):
        try:
            prices = json.loads(prices)
        except json.JSONDecodeError:
            prices = []
    outcomes = outcomes if isinstance(outcomes, list) else []
    prices = prices if isinstance(prices, list) else []
    normalized = [str(item).lower() for item in outcomes]
    if "yes" in normalized:
        idx = normalized.index("yes")
        return safe_float(prices[idx] if idx < len(prices) else None)
    return safe_float(prices[0] if prices else market.get("lastTradePrice"))


def event_local_date(event: Mapping[str, Any]) -> str:
    for key in ("eventDate", "endDateIso", "endDate", "startDate"):
        value = str(event.get(key) or "")
        if len(value) >= 10 and value[:4].isdigit():
            return value[:10]
    for market in event.get("markets") or []:
        if not isinstance(market, Mapping):
            continue
        for key in ("endDateIso", "endDate"):
            value = str(market.get(key) or "")
            if len(value) >= 10 and value[:4].isdigit():
                return value[:10]
    return ""


def infer_icao(event: Mapping[str, Any]) -> str:
    haystack = " ".join(
        str(event.get(key) or "")
        for key in ("slug", "title", "ticker", "description", "resolutionSource")
    ).lower()
    for city, icao in CITY_ICAO_HINTS.items():
        if city in haystack:
            return icao
    for market in event.get("markets") or []:
        if not isinstance(market, Mapping):
            continue
        haystack += " " + " ".join(str(market.get(key) or "") for key in ("question", "groupItemTitle", "slug")).lower()
    for city, icao in CITY_ICAO_HINTS.items():
        if city in haystack:
            return icao
    return ""


def evidence_bucket_keys(paths: Iterable[Path]) -> set[tuple[str, str, float]]:
    keys: set[tuple[str, str, float]] = set()
    for path in paths:
        for row in rows_from_payload(read_json(path)):
            icao = str(row.get("icao") or "").upper()
            local_date = str(row.get("local_date") or "")
            bucket = parse_bucket_c(row.get("bucket_c") if row.get("bucket_c") is not None else row.get("bucket"))
            if icao and local_date and bucket is not None:
                keys.add((icao, local_date, round(bucket, 6)))
    return keys


def raw_event_market_rows(raw_event_globs: Iterable[Path]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for pattern in raw_event_globs:
        for path in sorted(pattern.parent.glob(pattern.name)):
            payload = read_json(path)
            events = payload if isinstance(payload, list) else []
            for event in events:
                if not isinstance(event, Mapping):
                    continue
                icao = infer_icao(event)
                local_date = event_local_date(event)
                if not icao or not local_date:
                    continue
                for market in event.get("markets") or []:
                    if not isinstance(market, Mapping):
                        continue
                    label = str(market.get("groupItemTitle") or market.get("question") or market.get("slug") or "")
                    bucket = parse_bucket_c(label)
                    price = yes_price(market)
                    if bucket is None or price is None:
                        continue
                    out.append(
                        {
                            "source": str(path),
                            "icao": icao,
                            "local_date": local_date,
                            "bucket_c": bucket,
                            "side": "YES",
                            "market_label": label,
                            "current_yes_price": price,
                            "event_slug": event.get("slug"),
                        }
                    )
    return out


def quote_motion_rows(quote_history_dir: Path) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str, float], list[float]] = {}
    for path in sorted(quote_history_dir.glob("*.jsonl")):
        for row in iter_jsonl(path):
            bucket = parse_bucket_c(row.get("bucket_c") if row.get("bucket_c") is not None else row.get("bucket"))
            price = safe_float(row.get("price") if row.get("price") is not None else row.get("yes_price"))
            key = (
                str(row.get("icao") or "").upper(),
                str(row.get("local_date") or path.stem),
                str(row.get("side") or "YES").upper(),
                round(bucket, 6) if bucket is not None else -999.0,
            )
            if not key[0] or not key[1] or key[3] == -999.0 or price is None:
                continue
            grouped.setdefault(key, []).append(price)
    out: list[dict[str, Any]] = []
    for (icao, local_date, side, bucket), prices in grouped.items():
        if len(prices) < 2:
            continue
        min_price = min(prices)
        max_price = max(prices)
        move = max_price - min_price
        if move >= HELICOPTER_MOVE:
            out.append(
                {
                    "source": "quote_history",
                    "icao": icao,
                    "local_date": local_date,
                    "bucket_c": bucket,
                    "side": side,
                    "min_price": min_price,
                    "max_price": max_price,
                    "move": move,
                    "quote_points": len(prices),
                }
            )
    return out


def build_payload(
    *,
    evidence_jsons: Iterable[Path] = EVIDENCE_JSONS,
    raw_event_globs: Iterable[Path] = RAW_EVENT_GLOBS,
    quote_history_dir: Path = QUOTE_HISTORY_DIR,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    evidence_keys = evidence_bucket_keys(evidence_jsons)
    raw_rows = raw_event_market_rows(raw_event_globs)
    quote_rows = quote_motion_rows(quote_history_dir)
    rows: list[dict[str, Any]] = []

    for row in raw_rows:
        price = safe_float(row.get("current_yes_price"))
        if price is None or price < 0.80:
            continue
        key = (str(row["icao"]).upper(), str(row["local_date"]), round(float(row["bucket_c"]), 6))
        if key not in evidence_keys:
            rows.append(
                {
                    **row,
                    "coverage_status": "missing_winning_bucket",
                    "reason": "Polymarket bucket is >=80% but no matching bucket exists in evidence/forward boards",
                }
            )

    for row in quote_rows:
        key = (str(row["icao"]).upper(), str(row["local_date"]), round(float(row["bucket_c"]), 6))
        if key not in evidence_keys:
            rows.append(
                {
                    **row,
                    "coverage_status": "missing_quote_helicopter",
                    "reason": "Quote history shows a large bucket move but evidence/forward boards did not track the bucket",
                }
            )

    rows.sort(
        key=lambda row: (
            str(row.get("coverage_status") or ""),
            str(row.get("icao") or ""),
            str(row.get("local_date") or ""),
            safe_float(row.get("bucket_c")) or -999,
        )
    )
    by_status = Counter(str(row.get("coverage_status")) for row in rows)
    by_icao = Counter(str(row.get("icao")) for row in rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "market_bucket_coverage_audit",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "missing_bucket_rows": len(rows),
            "by_status": dict(by_status),
            "by_icao": dict(by_icao),
            "evidence_bucket_keys": len(evidence_keys),
            "raw_market_rows_scanned": len(raw_rows),
            "quote_motion_rows_scanned": len(quote_rows),
        },
        "rows": rows,
        "thresholds": {
            "winner_price_floor": 0.80,
            "helicopter_price": HELICOPTER_PRICE,
            "helicopter_move": HELICOPTER_MOVE,
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Market Bucket Coverage Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only**. This catches market buckets that moved or won without exact evidence coverage.",
        "",
        "## Summary",
        "",
        f"- Missing bucket rows: **{s.get('missing_bucket_rows')}**",
        f"- By status: `{s.get('by_status')}`",
        f"- By ICAO: `{s.get('by_icao')}`",
        "",
        "## Missing Buckets",
        "",
    ]
    rows = payload.get("rows")
    if isinstance(rows, list) and rows:
        for row in rows[:30]:
            price = row.get("current_yes_price")
            move = row.get("move")
            detail = f"price `{price}`" if price is not None else f"move `{move}` max `{row.get('max_price')}`"
            lines.append(
                "- "
                f"{row.get('coverage_status')} · {row.get('icao')} {row.get('local_date')} "
                f"{row.get('side')} {row.get('bucket_c')}C · {detail} · {row.get('reason')}"
            )
    else:
        lines.append("- No missing market bucket coverage found.")
    return "\n".join(lines) + "\n"


def run_market_bucket_coverage_audit(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    **kwargs: Any,
) -> dict[str, Any]:
    payload = build_payload(**kwargs)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> None:
    payload = run_market_bucket_coverage_audit()
    s = payload["summary"]
    print(
        "market_bucket_coverage_audit "
        f"missing={s['missing_bucket_rows']} "
        f"by_status={s['by_status']}"
    )


if __name__ == "__main__":
    main()
