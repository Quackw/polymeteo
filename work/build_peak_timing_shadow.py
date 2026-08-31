#!/usr/bin/env python3
"""Build the paper-only peak-timing journal.

Input is the append-only fifth-layer weather journal.  Output is deliberately
separate from trading, Telegram, risk, and order artifacts.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.peak_timing_advisory import (  # noqa: E402
    build_peak_timing_advisory,
    detect_first_sustained_repricing,
)
from core.official_peak_profile import (  # noqa: E402
    build_forward_peak_index,
    forward_peak_for_station,
)


STATE_SCHEMA = "peak_timing_shadow_state_v2"
DEFAULT_FIFTH_JOURNAL = ROOT / "outputs/aviation_weather_enriched_v1/journal.jsonl"
DEFAULT_PROFILES = ROOT / "config/peak_timing_profiles.json"
DEFAULT_OUTPUT_DIR = ROOT / "outputs/peak_timing_shadow_v2"
DEFAULT_PAPER_CANDIDATES = ROOT / "outputs/next_degree_selector_shadow.json"
DEFAULT_LADDER_LATEST = ROOT / "outputs/temperature_ladder_books/weather_latest.json"
DEFAULT_OFFICIAL_CLOSEOUTS = ROOT / "outputs/official_weather_closeouts/latest.json"
DEFAULT_MARKET_BOOK_DIRS = (
    ROOT / "outputs/temperature_ladder_books",
    ROOT / "outputs/us_temperature_ladder_books",
)
MARKET_BOOTSTRAP_BYTES = 16 * 1024 * 1024
# The first sustained movement is frozen separately.  Keeping 48 full quote
# dictionaries for nearly two thousand tokens inflated the JSON cache to 53 MB
# and its Python object graph beyond the 192 MB service limit.  Detection uses
# six baseline points plus two confirmation points, so eight recent quotes are
# the exact causal working set.  Frozen historical movements and the evidence
# journal remain intact.
MARKET_QUOTES_PER_TOKEN = 8


def parse_time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def read_latest_weather_rows(
    path: Path,
    *,
    not_after: datetime | None = None,
) -> dict[tuple[str, str], dict[str, Any]]:
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    try:
        handle = path.open(encoding="utf-8")
    except FileNotFoundError:
        return latest
    with handle:
        for line in handle:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            station = str(row.get("icao") or "").upper()
            local_date = str(row.get("local_date") or "")
            recorded = parse_time(row.get("recorded_at_utc"))
            if not station or not local_date or recorded is None:
                continue
            if not_after is not None and recorded > not_after:
                continue
            key = (station, local_date)
            previous = latest.get(key)
            if previous is None or recorded > parse_time(
                previous.get("recorded_at_utc")
            ):
                latest[key] = row
    return latest


def same_cache_file(previous_path: Any, path: Path) -> bool:
    """Recognise release aliases only when both name the same existing file."""
    if not isinstance(previous_path, str) or not previous_path:
        return False
    try:
        return Path(previous_path).samefile(path)
    except (OSError, ValueError):
        return False


def cached_book_cursor(cached_files: dict[str, Any], path: Path) -> dict[str, Any]:
    candidates = [
        value for name, value in cached_files.items()
        if isinstance(value, dict) and same_cache_file(name, path)
    ]
    # Conflicting aliases must never choose a later offset and skip evidence.
    if not candidates or any(value != candidates[0] for value in candidates[1:]):
        return {}
    return candidates[0]


def read_latest_weather_rows_incremental(
    path: Path,
    *,
    cache_path: Path,
    not_after: datetime,
) -> tuple[dict[tuple[str, str], dict[str, Any]], dict[str, Any]]:
    cache = read_json(cache_path)
    try:
        stat = path.stat()
    except FileNotFoundError:
        return {}, {"status": "source_missing", "new_rows": 0, "offset": 0}
    same_source = (
        same_cache_file(cache.get("source_path"), path)
        and cache.get("source_inode") == stat.st_ino
        and isinstance(cache.get("offset"), int)
        and 0 <= int(cache.get("offset")) <= stat.st_size
    )
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    pending: list[dict[str, Any]] = []
    offset = int(cache.get("offset") or 0) if same_source else 0
    if same_source:
        for row in cache.get("latest_rows") or []:
            if not isinstance(row, dict):
                continue
            station = str(row.get("icao") or "").upper()
            local_date = str(row.get("local_date") or "")
            if station and local_date:
                latest[(station, local_date)] = row
        pending = [
            row for row in (cache.get("pending_rows") or []) if isinstance(row, dict)
        ]

    accepted_new = 0

    def accept(row: dict[str, Any]) -> None:
        nonlocal accepted_new
        station = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        recorded = parse_time(row.get("recorded_at_utc"))
        if not station or not local_date or recorded is None:
            return
        if recorded > not_after:
            pending.append(row)
            return
        key = (station, local_date)
        previous = latest.get(key)
        previous_time = parse_time(previous.get("recorded_at_utc")) if previous else None
        if previous_time is None or recorded > previous_time:
            latest[key] = row
        accepted_new += 1

    previously_pending = pending
    pending = []
    for row in previously_pending:
        accept(row)

    new_lines = 0
    with path.open("rb") as handle:
        handle.seek(offset)
        while True:
            line_start = handle.tell()
            line = handle.readline()
            if not line:
                offset = handle.tell()
                break
            if not line.endswith(b"\n"):
                offset = line_start
                break
            offset = handle.tell()
            new_lines += 1
            try:
                row = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(row, dict):
                accept(row)

    cache_needs_write = (
        not same_source
        or cache.get("source_path") != str(path.resolve())
        or cache.get("schema_version") != "peak_timing_source_cache_v2"
        or new_lines > 0
        or accepted_new > 0
        or pending != previously_pending
    )
    if cache_needs_write:
        atomic_write_json(
            cache_path,
            {
                "schema_version": "peak_timing_source_cache_v2",
                "source_path": str(path.resolve()),
                "source_inode": stat.st_ino,
                "source_size": stat.st_size,
                "offset": offset,
                "updated_at_utc": not_after.astimezone(timezone.utc).isoformat(),
                "latest_rows": list(latest.values()),
                "pending_rows": pending,
            },
            compact=True,
        )
    return latest, {
        "status": "incremental" if same_source else "full_initial_scan",
        "new_lines": new_lines,
        "accepted_new_rows": accepted_new,
        "pending_future_rows": len(pending),
        "offset": offset,
        "source_size": stat.st_size,
        "cache_write": "updated" if cache_needs_write else "unchanged",
    }


def supplement_weather_rows_from_ladder(
    weather_rows: dict[tuple[str, str], dict[str, Any]],
    ladder_latest: Path | None,
    *,
    not_after: datetime,
) -> int:
    """Retain timing observations when the physics layer has no verdict.

    Fifth-layer rows remain authoritative.  The atomic ladder only supplies a
    non-decision placeholder for otherwise missing station/date cases.
    """

    if ladder_latest is None:
        return 0
    if not ladder_latest.exists() and ladder_latest.name == "weather_latest.json":
        ladder_latest = ladder_latest.with_name("latest.json")
    payload = read_json(ladder_latest)
    source_rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    added = 0
    for row in source_rows:
        if not isinstance(row, dict):
            continue
        station = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        key = (station, local_date)
        if not station or not local_date or key in weather_rows:
            continue
        captured = parse_time(row.get("captured_at_utc") or payload.get("captured_at_utc"))
        if captured is None or captured > not_after:
            continue
        facts = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
        contract = (
            facts.get("market_source_contract_v10")
            if isinstance(facts.get("market_source_contract_v10"), dict)
            else {}
        )
        date_aligned = facts.get("date_aligned") is True or contract.get("date_aligned") is True
        current = (
            facts.get("hko_current_temp_c")
            if station == "HKO"
            else facts.get("current_temp_c")
        )
        maximum = (
            facts.get("hko_running_daily_max_c")
            if station == "HKO"
            else facts.get("observed_max_c")
        )
        cutoff = parse_time(
            facts.get("observation_utc")
            or contract.get("source_observed_at_utc")
            or captured
        )
        snapshot = {
            "city": row.get("city") or station,
            "current_temp_c": current if date_aligned else None,
            "observed_max_c": maximum if date_aligned else None,
            "source_cutoff_utc": cutoff.isoformat() if cutoff else captured.isoformat(),
            "temperature_phase": facts.get("temperature_phase") if date_aligned else None,
            "remaining_gain_c": facts.get("remaining_gain_c") if date_aligned else None,
            "cloud_change_signal": facts.get("cloud_change_signal") if date_aligned else None,
            "precip_mm_h": facts.get("precip_mm_h") if date_aligned else None,
            "recent_precipitation_60m": facts.get("recent_precipitation_60m") if date_aligned else None,
            "sea_breeze_arrived": facts.get("sea_breeze_arrived") if date_aligned else None,
            "cold_advection": facts.get("cold_advection") if date_aligned else None,
            "timing_source": "atomic_ladder_fallback",
            "decision_influence": False,
        }
        weather_rows[key] = {
            "schema_version": "peak_timing_ladder_fallback_v1",
            "recorded_at_utc": captured.isoformat(),
            "source_cutoff_utc": snapshot["source_cutoff_utc"],
            "city": row.get("city") or station,
            "icao": station,
            "local_date": local_date,
            "weather_snapshot": snapshot,
            "decision": {},
            "source_status": "physics_verdict_missing_ladder_observation_retained",
            "paper_only": True,
            "decision_influence": False,
        }
        added += 1
    return added


def number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def read_paper_candidates(
    path: Path,
    *,
    not_after: datetime,
) -> tuple[dict[tuple[str, str], list[dict[str, Any]]], dict[str, Any]]:
    """Read causal paper entries without importing their trading decisions."""

    payload = read_json(path)
    source_rows = payload.get("scored_rows")
    if not isinstance(source_rows, list):
        source_rows = []
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    rejected_future = 0
    rejected_invalid = 0
    for source in source_rows:
        if not isinstance(source, dict):
            rejected_invalid += 1
            continue
        station = str(source.get("station") or "").upper()
        local_date = str(source.get("date") or source.get("local_date") or "")
        token = str(source.get("token_id") or "")
        opened = parse_time(source.get("opened_at_utc"))
        weather_event = parse_time(
            source.get("wu_event_at_utc")
            or source.get("weather_event_at_utc")
        )
        target_bucket = number(source.get("target_bucket"))
        observed_max = number(source.get("observed_max_c"))
        if (
            not station
            or not local_date
            or not token
            or opened is None
            or target_bucket is None
        ):
            rejected_invalid += 1
            continue
        if opened > not_after or (weather_event is not None and weather_event > not_after):
            rejected_future += 1
            continue
        compact = {
            "candidate_key": source.get("candidate_key"),
            "station": station,
            "local_date": local_date,
            "token_id": token,
            "side": str(source.get("side") or "YES").upper(),
            "target_bucket": target_bucket,
            "observed_max_at_event": observed_max,
            "role_at_event": (
                "NEXT"
                if observed_max is not None
                and abs(target_bucket - observed_max - 1.0) < 1e-9
                else "CURRENT"
                if observed_max is not None
                and abs(target_bucket - observed_max) < 1e-9
                else "OTHER"
            ),
            "weather_event_at_utc": (
                weather_event.isoformat() if weather_event is not None else None
            ),
            "opened_at_utc": opened.isoformat(),
            "entry_best_bid": number(source.get("entry_best_bid")),
            "entry_best_ask": number(source.get("entry_best_ask")),
            "entry_book_hash": source.get("entry_book_hash"),
            "entry_fill": (
                dict(source.get("entry_fill"))
                if isinstance(source.get("entry_fill"), dict)
                else None
            ),
            "entry_taker_fee_usd": number(source.get("entry_taker_fee_usd")),
            "selector_score": number(source.get("selector_score")),
            "selector_band": source.get("selector_band"),
            "source_status": source.get("status"),
            "paper_only": True,
            "advisory_only": True,
            "decision_influence": False,
        }
        grouped.setdefault((station, local_date), []).append(compact)
    for rows in grouped.values():
        rows.sort(
            key=lambda item: (
                str(item.get("opened_at_utc") or ""),
                str(item.get("candidate_key") or ""),
            )
        )
    return grouped, {
        "status": "loaded" if payload else "source_missing",
        "source_path": str(path),
        "source_generated_at_utc": payload.get("generated_at_utc"),
        "rows_loaded": sum(len(rows) for rows in grouped.values()),
        "future_rows_rejected": rejected_future,
        "invalid_rows_rejected": rejected_invalid,
    }


def discover_recent_book_files(
    directories: tuple[Path, ...],
    *,
    days_per_directory: int = 2,
) -> list[Path]:
    result: list[Path] = []
    for directory in directories:
        if directory.exists():
            result.extend(
                sorted(directory.glob("books_*.jsonl"))[-days_per_directory:]
            )
    return sorted(set(result))


def compact_market_quote(row: dict[str, Any]) -> dict[str, Any] | None:
    station = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or "")
    token = str(row.get("token_id") or "")
    captured = parse_time(row.get("captured_at_utc"))
    bid = number(row.get("best_bid"))
    ask = number(row.get("best_ask"))
    if (
        str(row.get("side") or "").upper() != "YES"
        or str(row.get("fetch_status") or "ok").lower() != "ok"
        or not station
        or not local_date
        or not token
        or captured is None
        or bid is None
        or ask is None
        or not (0 <= bid <= ask <= 1)
    ):
        return None
    return {
        "icao": station,
        "local_date": local_date,
        "token_id": token,
        "event_slug": row.get("event_slug"),
        "bucket_label": row.get("bucket_label"),
        "bucket_c": row.get("bucket_c"),
        "market_unit": str(row.get("market_unit") or "C").upper(),
        "captured_at_utc": captured.isoformat(),
        "yes_mid": round((bid + ask) / 2.0, 8),
        "best_bid": bid,
        "best_ask": ask,
        "bid_depth_usd": number(row.get("bid_depth_usd")),
        "ask_depth_usd": number(row.get("ask_depth_usd")),
        "book_hash": row.get("book_hash"),
    }


def read_market_quotes_incremental(
    directories: tuple[Path, ...],
    *,
    cache_path: Path,
    not_after: datetime,
    bootstrap_bytes: int = MARKET_BOOTSTRAP_BYTES,
) -> tuple[
    dict[tuple[str, str], list[dict[str, Any]]],
    dict[str, dict[str, Any]],
    dict[str, Any],
]:
    """Read only new book rows and retain a small causal quote history."""

    cache = read_json(cache_path)
    cached_files = (
        cache.get("files") if isinstance(cache.get("files"), dict) else {}
    )
    cache_schema_current = (
        cache.get("schema_version") == "peak_timing_market_cache_v2"
    )
    raw_frozen_first = (
        cache.get("first_sustained_repricing_by_token")
        if isinstance(cache.get("first_sustained_repricing_by_token"), dict)
        else {}
    )
    pending_quotes = [
        row for row in (cache.get("pending_quotes") or []) if isinstance(row, dict)
    ]
    by_token: dict[str, list[dict[str, Any]]] = {}
    oldest_kept_date = (not_after.date() - timedelta(days=2)).isoformat()
    newest_kept_date = (not_after.date() + timedelta(days=1)).isoformat()
    frozen_first = {
        key: {
            **value,
            "history_scope": value.get("history_scope") or "legacy_unknown_scope",
        }
        for key, value in raw_frozen_first.items()
        if isinstance(key, str)
        and isinstance(value, dict)
        and len(key.split("|", 2)) == 3
        and oldest_kept_date <= key.split("|", 2)[1] <= newest_kept_date
    }
    cached_token_count = len(cache.get("quotes_by_token") or {})
    for key, rows in (cache.get("quotes_by_token") or {}).items():
        parts = key.split("|", 2) if isinstance(key, str) else []
        if (
            len(parts) == 3
            and oldest_kept_date <= parts[1] <= newest_kept_date
            and isinstance(rows, list)
        ):
            by_token[key] = [row for row in rows if isinstance(row, dict)]

    # A schema migration may inherit quote history which predates the frozen
    # movement index.  Evaluate that history once.  Normal incremental cycles
    # evaluate only tokens receiving a new quote inside ``retain_quote``.
    migration_tokens_evaluated = 0
    if not cache_schema_current:
        for token_key, quotes in by_token.items():
            if token_key in frozen_first:
                continue
            migration_tokens_evaluated += 1
            detection = detect_first_sustained_repricing(quotes)
            if detection.get("status") != "detected":
                continue
            latest = quotes[-1] if quotes else {}
            frozen_first[token_key] = {
                **detection,
                "token_id": token_key.split("|", 2)[2],
                "bucket_label": latest.get("bucket_label"),
                "bucket_c": latest.get("bucket_c"),
                "history_scope": (
                    "bounded_bootstrap_recent_tail"
                    if any(
                        quote.get("history_scope")
                        == "bounded_bootstrap_recent_tail"
                        for quote in quotes
                    )
                    else "complete_file_from_start"
                ),
                "frozen_at_utc": not_after.astimezone(timezone.utc).isoformat(),
            }

    for token_key, quotes in tuple(by_token.items()):
        by_token[token_key] = quotes[-MARKET_QUOTES_PER_TOKEN:]

    still_pending: list[dict[str, Any]] = []

    def retain_quote(quote: dict[str, Any]) -> bool:
        captured = parse_time(quote.get("captured_at_utc"))
        if captured is None:
            return False
        if captured > not_after:
            still_pending.append(quote)
            return False
        token_key = "|".join(
            (
                str(quote["icao"]),
                str(quote["local_date"]),
                str(quote["token_id"]),
            )
        )
        rows = by_token.setdefault(token_key, [])
        rows.append(quote)
        rows.sort(key=lambda item: str(item.get("captured_at_utc") or ""))
        deduplicated = {
            str(item.get("captured_at_utc") or ""): item for item in rows
        }
        ordered = list(deduplicated.values())
        # Freeze the movement before pruning the old baseline.  Otherwise a
        # long post-move sequence can leave only high quotes and erase the
        # causal repricing evidence from the bounded cache.
        if token_key not in frozen_first:
            detection = detect_first_sustained_repricing(ordered)
            if detection.get("status") == "detected":
                frozen_first[token_key] = {
                    **detection,
                    "token_id": str(quote.get("token_id") or ""),
                    "bucket_label": quote.get("bucket_label"),
                    "bucket_c": quote.get("bucket_c"),
                    "history_scope": quote.get("history_scope") or "incremental",
                    "frozen_at_utc": not_after.astimezone(timezone.utc).isoformat(),
                }
        by_token[token_key] = ordered[-MARKET_QUOTES_PER_TOKEN:]
        return True

    for pending in pending_quotes:
        retain_quote(pending)

    file_state: dict[str, dict[str, Any]] = {}
    new_lines = 0
    accepted = 0
    bootstrap_files = 0
    paths = discover_recent_book_files(directories)
    for path in paths:
        stat = path.stat()
        previous = cached_book_cursor(cached_files, path)
        cursor_valid = (
            previous.get("inode") == stat.st_ino
            and isinstance(previous.get("offset"), int)
            and 0 <= int(previous.get("offset")) <= stat.st_size
        )
        start = (
            int(previous.get("offset"))
            if cursor_valid
            else max(0, stat.st_size - bootstrap_bytes)
        )
        if not cursor_valid:
            bootstrap_files += 1
        with path.open("rb") as handle:
            handle.seek(start)
            if start and not cursor_valid:
                handle.readline()
            while True:
                line_start = handle.tell()
                raw = handle.readline()
                if not raw:
                    offset = line_start
                    break
                if not raw.endswith(b"\n"):
                    offset = line_start
                    break
                new_lines += 1
                try:
                    source = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                quote = compact_market_quote(source) if isinstance(source, dict) else None
                captured = parse_time(
                    quote.get("captured_at_utc") if quote else None
                )
                if quote is None or captured is None:
                    continue
                quote["history_scope"] = (
                    "complete_file_from_start"
                    if start == 0
                    else "bounded_bootstrap_recent_tail"
                )
                if retain_quote(quote):
                    accepted += 1
        file_state[str(path.resolve())] = {
            "inode": stat.st_ino,
            "offset": offset,
            "size": stat.st_size,
        }

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for token_key, quotes in by_token.items():
        station, local_date, token = token_key.split("|", 2)
        grouped.setdefault((station, local_date), []).extend(quotes)

    cache_needs_write = (
        not cache_schema_current
        or new_lines > 0
        or accepted > 0
        or still_pending != pending_quotes
        or file_state != cached_files
        or len(by_token) != cached_token_count
    )
    if cache_needs_write:
        atomic_write_json(
            cache_path,
            {
                "schema_version": "peak_timing_market_cache_v2",
                "updated_at_utc": not_after.astimezone(timezone.utc).isoformat(),
                "files": file_state,
                "quotes_by_token": by_token,
                "pending_quotes": still_pending,
                "first_sustained_repricing_by_token": frozen_first,
            },
            compact=True,
        )
    return grouped, frozen_first, {
        "status": (
            "incremental"
            if paths and bootstrap_files == 0
            else "bounded_bootstrap"
            if paths
            else "source_missing"
        ),
        "files": len(paths),
        "bootstrap_files": bootstrap_files,
        "new_lines": new_lines,
        "accepted_quotes": accepted,
        "tokens_retained": len(by_token),
        "pending_future_quotes": len(still_pending),
        "frozen_first_movements": len(frozen_first),
        "migration_tokens_evaluated": migration_tokens_evaluated,
        "cache_write": "updated" if cache_needs_write else "unchanged",
    }


def attach_market_evidence(
    rows: list[dict[str, Any]],
    quotes_by_city: dict[tuple[str, str], list[dict[str, Any]]],
    frozen_first: dict[str, dict[str, Any]],
) -> None:
    for row in rows:
        key = (str(row.get("station") or ""), str(row.get("local_date") or ""))
        quotes = quotes_by_city.get(key, [])
        tokens: dict[str, list[dict[str, Any]]] = {}
        for quote in quotes:
            tokens.setdefault(str(quote.get("token_id") or ""), []).append(quote)
        detections: list[dict[str, Any]] = []
        latest_at: datetime | None = None
        for token, token_quotes in tokens.items():
            if token_quotes:
                last = max(
                    token_quotes,
                    key=lambda item: str(item.get("captured_at_utc") or ""),
                )
                captured = parse_time(last.get("captured_at_utc"))
                if captured is not None and (latest_at is None or captured > latest_at):
                    latest_at = captured
            detection = frozen_first.get("|".join((key[0], key[1], token)))
            if isinstance(detection, dict):
                detections.append(detection)
        first = (
            min(
                detections,
                key=lambda item: str(item.get("first_sustained_at_utc") or ""),
            )
            if detections
            else None
        )
        window_relation = "unknown"
        move_local = None
        if first is not None:
            move = parse_time(first.get("first_sustained_at_utc"))
            target = parse_date(row.get("local_date"))
            window = (
                row.get("watch_window_local")
                if isinstance(row.get("watch_window_local"), dict)
                else {}
            )
            try:
                zone = ZoneInfo(str(row.get("timezone") or ""))
            except Exception:
                zone = None
            if move is not None and target is not None and zone is not None:
                local_move = move.astimezone(zone)
                move_local = local_move.isoformat()
                start_minutes = clock_minutes(window.get("intensive_start"))
                end_minutes = clock_minutes(window.get("intensive_end"))
                current_minutes = local_move.hour * 60 + local_move.minute
                if local_move.date() < target or (
                    local_move.date() == target
                    and start_minutes is not None
                    and current_minutes < start_minutes
                ):
                    window_relation = "before_intensive_window"
                elif local_move.date() > target or (
                    local_move.date() == target
                    and end_minutes is not None
                    and current_minutes > end_minutes
                ):
                    window_relation = "after_intensive_window"
                else:
                    window_relation = "inside_intensive_window"
        row["market_evidence"] = {
            "status": (
                "sustained_repricing_detected"
                if first is not None
                else "collecting"
                if quotes
                else "no_market_quotes"
            ),
            "tokens_observed": len(tokens),
            "quotes_retained": len(quotes),
            "latest_quote_at_utc": latest_at.isoformat() if latest_at else None,
            "first_sustained_repricing": first,
            "first_sustained_repricing_local": move_local,
            "movement_label": (
                "first_sustained_repricing_from_observation_start"
                if first is not None
                and first.get("history_scope") != "complete_file_from_start"
                else "first_sustained_repricing_in_complete_file"
                if first is not None
                else None
            ),
            "absolute_first_known": bool(
                first is not None
                and first.get("history_scope") == "complete_file_from_start"
            ),
            "observation_scope": (
                first.get("history_scope") if first is not None else None
            ),
            "move_vs_intensive_window": window_relation,
            "meaning": (
                "first repeatable move after observation began; older movement "
                "may exist outside the retained bootstrap history"
                if first is not None
                and first.get("history_scope") != "complete_file_from_start"
                else "first repeatable move in the complete retained file with "
                "executable bid/ask, depth and hashed books; not a trade command"
            ),
        }


def time_vs_window(
    value: Any,
    *,
    row: dict[str, Any],
) -> tuple[str, str | None]:
    at = parse_time(value)
    target = parse_date(row.get("local_date"))
    window = (
        row.get("watch_window_local")
        if isinstance(row.get("watch_window_local"), dict)
        else {}
    )
    try:
        zone = ZoneInfo(str(row.get("timezone") or ""))
    except Exception:
        return "unknown", None
    if at is None or target is None:
        return "unknown", None
    local = at.astimezone(zone)
    minute = local.hour * 60 + local.minute
    start = clock_minutes(window.get("intensive_start"))
    end = clock_minutes(window.get("intensive_end"))
    review_end = clock_minutes(window.get("review_end"))
    if local.date() < target or (
        local.date() == target and start is not None and minute < start
    ):
        relation = "before_intensive_window"
    elif local.date() > target or (
        local.date() == target and review_end is not None and minute > review_end
    ):
        relation = "after_review_window"
    elif end is not None and minute > end:
        relation = "post_window_review"
    else:
        relation = "inside_intensive_window"
    return relation, local.isoformat()


def minutes_between(later: Any, earlier: Any) -> int | None:
    left = parse_time(later)
    right = parse_time(earlier)
    if left is None or right is None:
        return None
    return int(round((left - right).total_seconds() / 60.0))


def current_and_next_market_buckets(
    reference_c: float,
    quotes: list[dict[str, Any]],
) -> list[tuple[str, float, str]]:
    """Return current/+1/+2 market steps, respecting native °F ladders."""

    units = {
        str(quote.get("market_unit") or "C").upper()
        for quote in quotes
        if number(quote.get("bucket_c")) is not None
    }
    unit = "F" if "F" in units else "C"
    available = sorted(
        {
            float(quote["bucket_c"])
            for quote in quotes
            if number(quote.get("bucket_c")) is not None
            and str(quote.get("market_unit") or "C").upper() == unit
        }
    )
    native_reference = (
        reference_c * 9.0 / 5.0 + 32.0 if unit == "F" else reference_c
    )
    if available:
        current = min(available, key=lambda value: (abs(value - native_reference), value))
        index = available.index(current)
        targets = available[index : index + 3]
        while len(targets) < 3:
            step = 2.0 if unit == "F" else 1.0
            targets.append(targets[-1] + step)
    else:
        step = 2.0 if unit == "F" else 1.0
        current = round(native_reference)
        targets = [current, current + step, current + 2 * step]
    return list(zip(("CURRENT", "PLUS_1", "PLUS_2"), targets, (unit,) * 3))


def attach_candidate_timing(
    rows: list[dict[str, Any]],
    candidates_by_city: dict[tuple[str, str], list[dict[str, Any]]],
    quotes_by_city: dict[tuple[str, str], list[dict[str, Any]]],
    frozen_first: dict[str, dict[str, Any]],
) -> None:
    """Bind weather time, paper entry and the matching bucket movement."""

    for row in rows:
        key = (str(row.get("station") or ""), str(row.get("local_date") or ""))
        candidates = candidates_by_city.get(key, [])
        quotes = quotes_by_city.get(key, [])
        latest_by_token: dict[str, dict[str, Any]] = {}
        for quote in quotes:
            token = str(quote.get("token_id") or "")
            previous = latest_by_token.get(token)
            if previous is None or str(quote.get("captured_at_utc") or "") > str(
                previous.get("captured_at_utc") or ""
            ):
                latest_by_token[token] = quote

        chains: list[dict[str, Any]] = []
        for candidate in candidates:
            token = str(candidate.get("token_id") or "")
            movement = frozen_first.get("|".join((key[0], key[1], token)))
            movement_at = (
                movement.get("first_sustained_at_utc")
                if isinstance(movement, dict)
                else None
            )
            event_at = candidate.get("weather_event_at_utc")
            entry_at = candidate.get("opened_at_utc")
            event_relation, event_local = time_vs_window(event_at, row=row)
            entry_relation, entry_local = time_vs_window(entry_at, row=row)
            move_relation, move_local = time_vs_window(movement_at, row=row)
            latest_quote = latest_by_token.get(token)
            chains.append(
                {
                    **candidate,
                    "weather_event_local": event_local,
                    "weather_event_vs_window": event_relation,
                    "entry_local": entry_local,
                    "entry_vs_window": entry_relation,
                    "matching_bucket_first_sustained_repricing": movement,
                    "matching_bucket_move_local": move_local,
                    "matching_bucket_move_vs_window": move_relation,
                    "weather_event_to_entry_minutes": minutes_between(
                        entry_at, event_at
                    ),
                    "entry_to_matching_bucket_move_minutes": minutes_between(
                        movement_at, entry_at
                    ),
                    "weather_event_to_matching_bucket_move_minutes": minutes_between(
                        movement_at, event_at
                    ),
                    "latest_matching_bucket_quote": latest_quote,
                }
            )

        reference = number(row.get("observed_max_c"))
        if reference is None:
            reference = number(row.get("current_temp_c"))
        ladder: list[dict[str, Any]] = []
        if reference is not None:
            for role, target, unit in current_and_next_market_buckets(
                reference, quotes
            ):
                matching_candidates = [
                    chain
                    for chain in chains
                    if number(chain.get("target_bucket")) is not None
                    and abs(float(chain["target_bucket"]) - target) < 1e-9
                ]
                matching_quotes = [
                    quote
                    for quote in quotes
                    if number(quote.get("bucket_c")) is not None
                    and abs(float(quote["bucket_c"]) - target) < 1e-9
                ]
                token_ids = sorted(
                    {
                        str(item.get("token_id") or "")
                        for item in matching_candidates + matching_quotes
                        if item.get("token_id")
                    }
                )
                ladder.append(
                    {
                        "role": role,
                        "bucket": target,
                        "market_unit": unit,
                        "candidate_keys": [
                            item.get("candidate_key") for item in matching_candidates
                        ],
                        "token_ids": token_ids,
                        "quotes_retained": len(matching_quotes),
                        "movements": [
                            frozen_first.get("|".join((key[0], key[1], token)))
                            for token in token_ids
                            if isinstance(
                                frozen_first.get(
                                    "|".join((key[0], key[1], token))
                                ),
                                dict,
                            )
                        ],
                        "paper_only": True,
                        "advisory_only": True,
                    }
                )
        row["paper_candidate_timing_chains"] = chains
        row["paper_candidate_timing_status"] = (
            "linked" if chains else "no_paper_candidate_yet"
        )
        row["current_plus_1_plus_2_timing"] = {
            "reference_bucket": reference,
            "rows": ladder,
            "meaning": (
                "Current, +1 and +2 buckets are observed independently. "
                "This is a timing comparison, not an entry filter."
            ),
            "paper_only": True,
            "advisory_only": True,
            "decision_influence": False,
        }


def clock_minutes(value: Any) -> int | None:
    try:
        hour, minute = str(value or "").split(":", 1)
        parsed = int(hour) * 60 + int(minute[:2])
    except (TypeError, ValueError):
        return None
    return parsed if 0 <= parsed < 24 * 60 else None


def physical_context(
    row: dict[str, Any],
    *,
    now: datetime,
    fresh_age_minutes: float = 30.0,
    max_usable_age_minutes: float = 75.0,
) -> dict[str, Any]:
    snapshot = (
        row.get("weather_snapshot")
        if isinstance(row.get("weather_snapshot"), dict)
        else {}
    )
    decision = row.get("decision") if isinstance(row.get("decision"), dict) else {}
    keys = (
        "satellite_cloud_change_signal",
        "cloud_change_signal",
        "precip_mm_h",
        "recent_precipitation_60m",
        "sea_breeze_arrived",
        "cold_advection",
        "current_temp_c",
        "observed_max_c",
        "temperature_change_30m_c",
        "temperature_change_60m_c",
        "shortwave_wm2",
        "shortwave_change_30m_wm2",
        "radar_precip_nearby",
        "satellite_precip_mm_h",
    )
    observed_at = parse_time(
        row.get("source_cutoff_utc")
        or snapshot.get("source_cutoff_utc")
        or row.get("recorded_at_utc")
    )
    age_minutes = (
        max(0.0, (now - observed_at).total_seconds() / 60.0)
        if observed_at is not None
        else None
    )
    fresh = age_minutes is not None and age_minutes <= fresh_age_minutes
    usable = age_minutes is not None and age_minutes <= max_usable_age_minutes
    result = {key: snapshot.get(key) if usable else None for key in keys}
    result["fifth_layer_verdict"] = decision.get("verdict") if usable else None
    result["weather_context_age_minutes"] = (
        round(age_minutes, 3) if age_minutes is not None else None
    )
    result["weather_context_fresh"] = fresh
    result["weather_context_usable"] = usable
    result["weather_context_freshness"] = (
        "fresh" if fresh else "hourly_station_usable" if usable else "stale"
    )
    return result


def parse_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value or ""))
    except ValueError:
        return None


def shift_clock(value: Any, minutes: int) -> str | None:
    text = str(value or "")
    try:
        hour_text, minute_text = text.split(":", 1)
        total = int(hour_text) * 60 + int(minute_text[:2]) + minutes
    except (TypeError, ValueError):
        return None
    total = max(0, min(24 * 60 - 1, total))
    return f"{total // 60:02d}:{total % 60:02d}"


def is_active_monitoring_date(
    local_date: str,
    timezone_name: str,
    *,
    now: datetime,
) -> bool:
    target = parse_date(local_date)
    if target is None:
        return False
    try:
        local_today = now.astimezone(ZoneInfo(timezone_name)).date()
    except Exception:
        local_today = now.astimezone(timezone.utc).date()
    return local_today <= target <= local_today + timedelta(days=1)


def baseline_city_passport(
    *,
    station: str,
    city: str,
    timezone_name: str | None,
    profile: dict[str, Any],
) -> dict[str, Any]:
    """Create a safe baseline passport until a deep city review exists."""

    basis = str(profile.get("profile_basis") or "regional_prior")
    return {
        "passport_version": 1,
        "passport_scope": "generated_baseline",
        "city": city,
        "timezone": timezone_name,
        "settlement_station": station,
        "timing_basis": basis,
        "evidence": {
            "official_peak_days": int(profile.get("sample_count") or 0),
            "source": "peak_timing_profiles",
        },
        "baseline_watch_window_local": {
            "p10": profile.get("p10_local"),
            "center": (
                profile.get("p50_local")
                or profile.get("median_peak_local")
            ),
            "p90": profile.get("p90_local"),
        },
        "weather_scenarios_to_record": [
            "early_heating",
            "late_heating",
            "post_rain_reheating",
            "cloud_or_precipitation_cooling",
            "sea_breeze_or_cold_advection",
        ],
        "market_patterns_to_compare": [
            "current_bucket_holds",
            "next_bucket_wins",
            "neighbor_bucket_temporary_flip",
            "winner_recovers_after_deep_price_drop",
        ],
        "operator_note": (
            "Baseline passport generated from past official timing only; "
            "it remains wide until a dedicated city review is completed."
        ),
    }


def profile_with_provenance(
    profile: dict[str, Any],
    *,
    global_source_end: Any,
    global_generated_at: Any,
    profiles_declared_clean: bool,
    city_passport: dict[str, Any],
) -> dict[str, Any]:
    """Attach causal provenance without erasing station-specific cutoffs."""

    return {
        **profile,
        "city_passport": city_passport,
        "source_end_local_date": (
            profile.get("source_end_local_date") or global_source_end
        ),
        "profile_generated_at_utc": (
            profile.get("profile_generated_at_utc") or global_generated_at
        ),
        "official_clean": bool(
            profile
            and profiles_declared_clean
            and profile.get("official_clean", True) is True
        ),
    }


def build_rows(
    weather_rows: dict[tuple[str, str], dict[str, Any]],
    profiles_payload: dict[str, Any],
    *,
    now: datetime,
    official_closeouts: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    profiles = (
        profiles_payload.get("stations")
        if isinstance(profiles_payload.get("stations"), dict)
        else {}
    )
    regions = (
        profiles_payload.get("regions")
        if isinstance(profiles_payload.get("regions"), dict)
        else {}
    )
    station_regions = (
        profiles_payload.get("station_regions")
        if isinstance(profiles_payload.get("station_regions"), dict)
        else {}
    )
    city_passports = (
        profiles_payload.get("city_passports")
        if isinstance(profiles_payload.get("city_passports"), dict)
        else {}
    )
    source_window = (
        profiles_payload.get("source_window")
        if isinstance(profiles_payload.get("source_window"), dict)
        else {}
    )
    source_end = source_window.get("end_local_date")
    profiles_clean = profiles_payload.get("profiles_are_official_clean") is True
    profiles_generated_at = profiles_payload.get("generated_at_utc")
    result: list[dict[str, Any]] = []
    official_peak_index = build_forward_peak_index(official_closeouts or {})
    for (station, local_date), weather_row in sorted(weather_rows.items()):
        recorded = parse_time(weather_row.get("recorded_at_utc"))
        if recorded is None or recorded > now:
            continue
        snapshot = (
            weather_row.get("weather_snapshot")
            if isinstance(weather_row.get("weather_snapshot"), dict)
            else {}
        )
        cutoff = parse_time(
            weather_row.get("source_cutoff_utc")
            or snapshot.get("source_cutoff_utc")
        )
        if cutoff is not None and cutoff > recorded:
            continue
        official_profile = forward_peak_for_station(
            official_closeouts or {},
            station,
            local_date=local_date,
            captured_at_utc=recorded,
            prepared_index=official_peak_index,
        )
        profile = profiles.get(station) if isinstance(profiles.get(station), dict) else {}
        if official_profile.get("status") == "PROVEN":
            profile = {
                **official_profile,
                "profile_basis": "city_history",
            }
        elif profile:
            profile = {**profile, "profile_basis": "city_history"}
        else:
            region_name = str(station_regions.get(station) or "")
            region = (
                regions.get(region_name)
                if isinstance(regions.get(region_name), dict)
                else {}
            )
            if region:
                profile = {
                    "sample_count": 1,
                    "median_peak_local": region.get("median_peak_local"),
                    "p10_local": shift_clock(region.get("p25_local"), -60),
                    "p90_local": shift_clock(region.get("p75_local"), 60),
                    "profile_basis": "regional_prior",
                    "profile_region": region_name,
                }
        city = str(weather_row.get("city") or snapshot.get("city") or "")
        explicit_passport = (
            city_passports.get(station)
            if isinstance(city_passports.get(station), dict)
            else None
        )
        passport = explicit_passport or baseline_city_passport(
            station=station,
            city=city,
            timezone_name=None,
            profile=profile,
        )
        profile = profile_with_provenance(
            profile,
            global_source_end=source_end,
            global_generated_at=profiles_generated_at,
            profiles_declared_clean=(
                profiles_clean
                or profile.get("profile_source")
                == "official_weather_closeouts_station_specific"
            ),
            city_passport=passport,
        )
        context = physical_context(weather_row, now=now)
        try:
            advisory = build_peak_timing_advisory(
                icao=station,
                settlement_station=station,
                city=city,
                local_date=local_date,
                as_of_utc=now,
                source_cutoff_utc=cutoff or recorded,
                historical_profile=profile,
                physical_context=context,
            )
        except ValueError:
            continue
        if not is_active_monitoring_date(
            local_date,
            str(advisory.get("timezone") or "UTC"),
            now=now,
        ):
            continue
        advisory["weather_recorded_at_utc"] = weather_row.get("recorded_at_utc")
        advisory["weather_source_cutoff_utc"] = (
            weather_row.get("source_cutoff_utc")
            or snapshot.get("source_cutoff_utc")
        )
        advisory["fifth_layer_verdict"] = context.get("fifth_layer_verdict")
        advisory["current_temp_c"] = context.get("current_temp_c")
        advisory["observed_max_c"] = context.get("observed_max_c")
        advisory["weather_context_age_minutes"] = context.get(
            "weather_context_age_minutes"
        )
        advisory["weather_context_fresh"] = context.get("weather_context_fresh")
        advisory["weather_context_usable"] = context.get("weather_context_usable")
        advisory["weather_context_freshness"] = context.get(
            "weather_context_freshness"
        )
        if (
            isinstance(advisory.get("city_passport"), dict)
            and advisory["city_passport"].get("passport_scope")
            == "generated_baseline"
            and not advisory["city_passport"].get("timezone")
        ):
            advisory["city_passport"]["timezone"] = advisory.get("timezone")
        result.append(advisory)
    return result


def atomic_write_json(
    path: Path,
    payload: dict[str, Any],
    *,
    compact: bool = False,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=None if compact else 2,
            separators=(",", ":") if compact else None,
        )
        + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def append_changed_rows(
    path: Path,
    rows: list[dict[str, Any]],
    *,
    signature_state_path: Path,
) -> int:
    state = read_json(signature_state_path)
    previous = (
        state.get("signatures")
        if isinstance(state.get("signatures"), dict)
        else {}
    )
    appended = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            key = f"{row.get('station') or ''}|{row.get('local_date') or ''}"
            signature = (
                row.get("weather_recorded_at_utc"),
                row.get("phase"),
                row.get("watch_status"),
                json.dumps(row.get("expected_peak_local"), sort_keys=True),
                json.dumps(row.get("watch_window_local"), sort_keys=True),
                json.dumps(row.get("market_evidence"), sort_keys=True),
                json.dumps(
                    row.get("paper_candidate_timing_chains"), sort_keys=True
                ),
                json.dumps(
                    row.get("current_plus_1_plus_2_timing"), sort_keys=True
                ),
                json.dumps(row.get("timing_anomalies"), sort_keys=True),
                json.dumps(row.get("city_passport"), sort_keys=True),
                tuple(row.get("uncertainty_reasons") or ()),
            )
            signature_text = json.dumps(signature, ensure_ascii=False, sort_keys=True)
            if previous.get(key) == signature_text:
                continue
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            previous[key] = signature_text
            appended += 1
    if appended or state.get("schema_version") != "peak_timing_signature_state_v2":
        atomic_write_json(
            signature_state_path,
            {
                "schema_version": "peak_timing_signature_state_v2",
                "signatures": previous,
            },
            compact=True,
        )
    return appended


def render_report(state: dict[str, Any]) -> str:
    rows = list(state.get("rows") or [])
    counts: dict[str, int] = {}
    for row in rows:
        status = str(row.get("watch_status") or "UNKNOWN")
        counts[status] = counts.get(status, 0) + 1
    lines = [
        "# Слой времени: окно температурного пика",
        "",
        f"- Сформировано: `{state.get('generated_at_utc')}`",
        f"- Городов: `{len(rows)}`",
        f"- Приоритетных окон: `{state.get('priority_count', 0)}`",
        f"- Режимы наблюдения: `{json.dumps(counts, ensure_ascii=False, sort_keys=True)}`",
        "- Режим: только наблюдение; входы, выходы, Telegram, risk и orders не меняются.",
        "",
        "| Станция | Город | Наблюдавшийся диапазон | Дежурное окно | Паспорт | Режим | Аномалии | История |",
        "|---|---|---:|---:|---|---|---|---:|",
    ]
    for row in rows:
        watch = row.get("watch_window_local") or {}
        observed = row.get("historical_peak_range_local") or {}
        anomalies = row.get("timing_anomalies") or []
        passport = row.get("city_passport") or {}
        lines.append(
            "| {station} | {city} | {observed_start}–{observed_end} | {start}–{end} | {passport} | {status} | {anomalies} | {n} |".format(
                station=row.get("station") or "-",
                city=row.get("city") or "-",
                observed_start=observed.get("earliest") or "-",
                observed_end=observed.get("latest") or "-",
                start=watch.get("intensive_start") or "-",
                end=watch.get("intensive_end") or "-",
                passport=passport.get("timing_basis") or "-",
                status=row.get("watch_status") or "-",
                anomalies=", ".join(
                    str(item.get("code") or "") for item in anomalies
                ) or "-",
                n=row.get("sample_count") or 0,
            )
        )
    return "\n".join(lines) + "\n"


def run(
    *,
    fifth_journal: Path,
    profiles: Path,
    output_dir: Path,
    now: datetime,
    market_book_dirs: tuple[Path, ...] = (),
    paper_candidates: Path | None = None,
    ladder_latest: Path | None = None,
    official_closeouts: Path | None = None,
) -> dict[str, Any]:
    weather_rows, source_read = read_latest_weather_rows_incremental(
        fifth_journal,
        cache_path=output_dir / "source_cache.json",
        not_after=now,
    )
    ladder_fallback_rows = supplement_weather_rows_from_ladder(
        weather_rows,
        ladder_latest,
        not_after=now,
    )
    profiles_payload = read_json(profiles)
    official_closeouts_payload = (
        read_json(official_closeouts) if official_closeouts is not None else {}
    )
    rows = build_rows(
        weather_rows,
        profiles_payload,
        now=now,
        official_closeouts=official_closeouts_payload,
    )
    if market_book_dirs:
        market_quotes, frozen_first, market_read = read_market_quotes_incremental(
            market_book_dirs,
            cache_path=output_dir / "market_cache.json",
            not_after=now,
        )
    else:
        market_quotes, frozen_first, market_read = {}, {}, {"status": "not_configured"}
    attach_market_evidence(rows, market_quotes, frozen_first)
    if paper_candidates is not None:
        candidates_by_city, candidate_read = read_paper_candidates(
            paper_candidates,
            not_after=now,
        )
    else:
        candidates_by_city, candidate_read = {}, {"status": "not_configured"}
    attach_candidate_timing(
        rows,
        candidates_by_city,
        market_quotes,
        frozen_first,
    )
    priority_rows = [
        row for row in rows if bool(row.get("observation_priority"))
    ]
    state = {
        "schema_version": STATE_SCHEMA,
        "generated_at_utc": now.astimezone(timezone.utc).isoformat(),
        "mode": "shadow_only",
        "source_fifth_journal": str(fifth_journal),
        "source_profiles": str(profiles),
        "source_official_closeouts": (
            str(official_closeouts) if official_closeouts is not None else None
        ),
        "source_paper_candidates": (
            str(paper_candidates) if paper_candidates is not None else None
        ),
        "source_read": source_read,
        "market_read": market_read,
        "candidate_read": candidate_read,
        "data_quality": {
            "profiles_loaded": bool(profiles_payload),
            "profiles_declared_clean": (
                profiles_payload.get("profiles_are_official_clean") is True
            ),
            "city_history_rows": sum(
                1 for row in rows if row.get("profile_basis") == "city_history"
            ),
            "official_forward_profile_rows": sum(
                1
                for row in rows
                if row.get("profile_source")
                == "official_weather_closeouts_station_specific"
            ),
            "regional_prior_rows": sum(
                1 for row in rows if row.get("profile_basis") == "regional_prior"
            ),
            "city_passport_rows": sum(
                1 for row in rows if isinstance(row.get("city_passport"), dict)
            ),
            "deep_city_passport_rows": sum(
                1
                for row in rows
                if isinstance(row.get("city_passport"), dict)
                and row["city_passport"].get("passport_scope")
                == "deep_city_review"
            ),
            "baseline_city_passport_rows": sum(
                1
                for row in rows
                if isinstance(row.get("city_passport"), dict)
                and row["city_passport"].get("passport_scope")
                == "generated_baseline"
            ),
            "paper_candidate_linked_rows": sum(
                1
                for row in rows
                if row.get("paper_candidate_timing_status") == "linked"
            ),
            "fallback_rows": sum(1 for row in rows if row.get("fallback_used")),
            "timezone_unknown_rows": sum(
                1 for row in rows if row.get("timezone_status") == "unknown"
            ),
            "stale_weather_rows": sum(
                1 for row in rows if row.get("weather_context_usable") is False
            ),
            "hourly_station_usable_rows": sum(
                1
                for row in rows
                if row.get("weather_context_freshness")
                == "hourly_station_usable"
            ),
            "ladder_fallback_rows": ladder_fallback_rows,
        },
        "safety": {
            "paper_only": True,
            "advisory_only": True,
            "non_blocking": True,
            "decision_influence": False,
            "close_permission": False,
            "orders_allowed": False,
            "telegram_allowed": False,
            "risk_change_allowed": False,
        },
        "rows": rows,
        "priority_rows": priority_rows,
        "priority_count": len(priority_rows),
    }
    atomic_write_json(output_dir / "state.json", state)
    appended = append_changed_rows(
        output_dir / "journal.jsonl",
        rows,
        signature_state_path=output_dir / "signature_state.json",
    )
    report_path = output_dir / "report.md"
    temporary_report = report_path.with_suffix(f".md.{os.getpid()}.tmp")
    temporary_report.write_text(render_report(state), encoding="utf-8")
    os.replace(temporary_report, report_path)
    return {**state, "appended_rows": appended}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fifth-journal", type=Path, default=DEFAULT_FIFTH_JOURNAL)
    parser.add_argument("--profiles", type=Path, default=DEFAULT_PROFILES)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument(
        "--paper-candidates",
        type=Path,
        default=DEFAULT_PAPER_CANDIDATES,
    )
    parser.add_argument(
        "--market-book-dir",
        action="append",
        type=Path,
        dest="market_book_dirs",
        help="append-only temperature book directory; may be repeated",
    )
    parser.add_argument("--now")
    parser.add_argument("--ladder-latest", type=Path, default=DEFAULT_LADDER_LATEST)
    parser.add_argument(
        "--official-closeouts",
        type=Path,
        default=DEFAULT_OFFICIAL_CLOSEOUTS,
    )
    args = parser.parse_args()
    now = parse_time(args.now) if args.now else datetime.now(timezone.utc)
    if now is None:
        parser.error("--now must be an ISO timestamp")
    state = run(
        fifth_journal=args.fifth_journal,
        profiles=args.profiles,
        output_dir=args.output_dir,
        now=now,
        market_book_dirs=tuple(args.market_book_dirs or DEFAULT_MARKET_BOOK_DIRS),
        paper_candidates=args.paper_candidates,
        ladder_latest=args.ladder_latest,
        official_closeouts=args.official_closeouts,
    )
    print(
        json.dumps(
            {
                "rows": len(state["rows"]),
                "appended_rows": state["appended_rows"],
                "output_dir": str(args.output_dir),
                "mode": state["mode"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
