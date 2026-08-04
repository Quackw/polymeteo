#!/usr/bin/env python3
"""Build causal WU/market transition evidence incrementally.

Large ladder journals are append-only.  The collector stores a byte cursor and
compact quote state, so each cycle reads only new bytes.  Existing evidence is
imported on the first indexed run; raw observations remain in their journals.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
SCHEMA = "wu_transition_evidence_v2"
INDEX_SCHEMA = "wu_transition_evidence_index_v1"
DEFAULT_BOOTSTRAP_BYTES = 64 * 1024 * 1024


def number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def bucket_bounds(label: Any) -> tuple[float | None, float | None]:
    text = str(label or "").strip().replace("°F", "").replace("°C", "")
    match = re.fullmatch(
        r"\s*(-?\d+(?:\.\d+)?)\s*(?:-|–|—|to)\s*(-?\d+(?:\.\d+)?)\s*",
        text,
        flags=re.IGNORECASE,
    )
    if match:
        first, second = float(match.group(1)), float(match.group(2))
        return min(first, second), max(first, second)
    values = [float(item) for item in re.findall(r"-?\d+(?:\.\d+)?", text)]
    if not values:
        return None, None
    lowered = text.lower()
    if text.startswith(("≤", "<=", "<")) or "or below" in lowered:
        return None, values[0]
    if text.startswith(("≥", ">=", ">")) or "or higher" in lowered:
        return values[0], None
    return values[0], values[0]


def atomic_json(path: Path, payload: Any) -> None:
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


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def read_jsonl_tail(path: Path, max_bytes: int) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    with path.open("rb") as stream:
        size = path.stat().st_size
        if size > max_bytes:
            stream.seek(size - max_bytes)
            stream.readline()
        for raw in stream:
            try:
                value = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict):
                yield value


def load_events(paths: Iterable[Path]) -> list[dict[str, Any]]:
    events: dict[tuple[str, str, str, float], dict[str, Any]] = {}
    for path in paths:
        for row in read_jsonl_tail(path, 64 * 1024 * 1024) or ():
            maximum = number(row.get("effective_local_day_max_native"))
            if maximum is None:
                maximum = number(row.get("local_day_max_native"))
            at = parse_time(
                row.get("effective_local_day_max_first_seen_utc")
                or row.get("local_day_max_first_seen_utc")
                or row.get("captured_at_utc")
            )
            station = str(row.get("station") or "").upper()
            market_date = str(row.get("market_date") or row.get("observed_local_date") or "")
            if not station or not market_date or maximum is None or at is None:
                continue
            key = (station, market_date, at.isoformat(), maximum)
            events.setdefault(key, {
                **row,
                "station": station,
                "market_date": market_date,
                "maximum": maximum,
                "event_at": at,
                "maximum_source": row.get("effective_local_day_max_source") or "wu_fast_current",
                "source_observed_at_utc": (
                    row.get("effective_local_day_max_source_observed_at_utc")
                    or row.get("observed_at_utc")
                ),
            })
    earliest: dict[tuple[str, str, float], dict[str, Any]] = {}
    for event in events.values():
        key = (event["station"], event["market_date"], float(event["maximum"]))
        current = earliest.get(key)
        if current is None or event["event_at"] < current["event_at"]:
            earliest[key] = event
    return sorted(earliest.values(), key=lambda row: row["event_at"])


def market_key(station: str, market_date: str, bucket: float) -> str:
    return f"{station}|{market_date}|{bucket:g}"


def evidence_key(event: dict[str, Any]) -> str:
    return (
        f"{event['station']}|{event['market_date']}|WU_PRINT|"
        f"{float(event['maximum']):g}"
    )


def compact_quote(row: dict[str, Any], captured: datetime) -> dict[str, Any]:
    return {
        "captured_at_utc": captured.isoformat(),
        "token_id": row.get("token_id"),
        "best_ask": number(row.get("best_ask")),
        "best_bid": number(row.get("best_bid")),
        "book_hash": row.get("book_hash"),
    }


def blank_evidence(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "evidence_key": evidence_key(event),
        "station": event.get("station"),
        "city": event.get("city"),
        "market_date": event.get("market_date"),
        "bucket": float(event["maximum"]),
        "wu_source": event.get("maximum_source"),
        "wu_source_observed_at_utc": event.get("source_observed_at_utc"),
        "market_known_at_utc": event["event_at"].isoformat(),
        "last_quote_before_wu": None,
        "first_quote_after_wu": None,
        "first_causal_entry_ask": None,
        "pre_wu_quote_is_diagnostic_only": True,
        "uses_future_information": False,
    }


def process_book_paths(
    paths: list[Path],
    events: list[dict[str, Any]],
    index: dict[str, Any],
    *,
    bootstrap_bytes: int,
) -> int:
    by_market = {
        market_key(event["station"], event["market_date"], float(event["maximum"])): event
        for event in events
    }
    evidence = index.setdefault("evidence", {})
    latest = index.setdefault("latest_quotes", {})
    files = index.setdefault("files", {})
    bytes_scanned = 0
    for event in events:
        key = evidence_key(event)
        evidence.setdefault(key, blank_evidence(event))
        cached = latest.get(market_key(event["station"], event["market_date"], float(event["maximum"])))
        if cached and parse_time(cached.get("captured_at_utc")) < event["event_at"]:
            evidence[key]["last_quote_before_wu"] = cached

    for path in paths:
        if not path.exists():
            continue
        stat = path.stat()
        path_key = str(path.resolve())
        prior = files.get(path_key) if isinstance(files.get(path_key), dict) else {}
        same_file = prior.get("inode") == stat.st_ino and int(prior.get("offset") or 0) <= stat.st_size
        start = int(prior.get("offset") or 0) if same_file else max(0, stat.st_size - bootstrap_bytes)
        with path.open("rb") as stream:
            stream.seek(start)
            if start and not same_file:
                stream.readline()
            scan_start = stream.tell()
            for raw in stream:
                try:
                    row = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                if not isinstance(row, dict):
                    continue
                if str(row.get("side") or "").upper() != "YES" or row.get("fetch_status") != "ok":
                    continue
                lower, upper = bucket_bounds(row.get("bucket_label"))
                if lower is None or upper is None or lower != upper:
                    continue
                station = str(row.get("icao") or "").upper()
                market_date = str(row.get("local_date") or "")
                captured = parse_time(row.get("captured_at_utc"))
                if not station or not market_date or captured is None:
                    continue
                mkey = market_key(station, market_date, float(lower))
                compact = compact_quote(row, captured)
                old_latest = latest.get(mkey)
                if old_latest is None or (parse_time(old_latest.get("captured_at_utc")) or datetime.min.replace(tzinfo=timezone.utc)) < captured:
                    latest[mkey] = compact
                event = by_market.get(mkey)
                if event is None:
                    continue
                item = evidence[evidence_key(event)]
                if captured < event["event_at"]:
                    old = parse_time((item.get("last_quote_before_wu") or {}).get("captured_at_utc"))
                    if old is None or captured > old:
                        item["last_quote_before_wu"] = compact
                else:
                    old = parse_time((item.get("first_quote_after_wu") or {}).get("captured_at_utc"))
                    if old is None or captured < old:
                        item["first_quote_after_wu"] = compact
                        item["first_causal_entry_ask"] = compact.get("best_ask")
            end = stream.tell()
        bytes_scanned += max(0, end - scan_start)
        files[path_key] = {"inode": stat.st_ino, "offset": end, "size": stat.st_size}
    return bytes_scanned


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--output-name", default="WU_TRANSITION_EVIDENCE.json")
    parser.add_argument("--index-name", default="wu_transition_evidence_index.json")
    parser.add_argument("--bootstrap-bytes", type=int, default=DEFAULT_BOOTSTRAP_BYTES)
    parser.add_argument("--now")
    args = parser.parse_args()
    generated = parse_time(args.now) if args.now else datetime.now(timezone.utc).replace(microsecond=0)
    if generated is None:
        raise SystemExit("invalid --now")
    dates = [
        (generated - timedelta(days=offset)).date().isoformat()
        for offset in range(max(1, args.days))
    ]
    events = load_events(
        args.outputs / f"wu_fast_current_snapshots_{date}.jsonl" for date in dates
    )
    output_path = args.outputs / args.output_name
    index_path = args.outputs / args.index_name
    index = read_json(index_path)
    if index.get("schema_version") != INDEX_SCHEMA:
        index = {
            "schema_version": INDEX_SCHEMA,
            "files": {},
            "latest_quotes": {},
            "evidence": {},
        }
        for row in read_json(output_path).get("rows") or []:
            if isinstance(row, dict) and row.get("evidence_key"):
                index["evidence"][str(row["evidence_key"])] = row
    bytes_scanned = process_book_paths(
        [args.outputs / "temperature_ladder_books" / f"books_{date}.jsonl" for date in dates],
        events,
        index,
        bootstrap_bytes=max(1024, args.bootstrap_bytes),
    )
    current_keys = {evidence_key(event) for event in events}
    active_dates = set(dates)
    index["evidence"] = {
        key: value for key, value in index["evidence"].items()
        if key in current_keys
    }
    index["latest_quotes"] = {
        key: value for key, value in index["latest_quotes"].items()
        if any(f"|{date}|" in key for date in active_dates)
    }
    active_paths = {
        str((args.outputs / "temperature_ladder_books" / f"books_{date}.jsonl").resolve())
        for date in dates
    }
    index["files"] = {
        key: value for key, value in index["files"].items()
        if key in active_paths
    }
    rows = [index["evidence"][key] for key in sorted(current_keys) if key in index["evidence"]]
    report = {
        "schema_version": SCHEMA,
        "generated_at_utc": generated.isoformat(),
        "policy": (
            "Only quotes at/after market_known_at_utc are causal entries; "
            "pre-WU quotes are diagnostic and never booked as trades."
        ),
        "index_status": "incremental",
        "bytes_scanned_this_cycle": bytes_scanned,
        "rows": rows,
        "row_count": len(rows),
        "paper_only": True,
        "telegram_permission": False,
        "order_permission": False,
    }
    index["updated_at_utc"] = generated.isoformat()
    index["last_cycle_bytes_scanned"] = bytes_scanned
    atomic_json(output_path, report)
    atomic_json(index_path, index)
    print(json.dumps({"rows": len(rows), "bytes_scanned": bytes_scanned}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
