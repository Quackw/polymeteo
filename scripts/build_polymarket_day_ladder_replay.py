#!/usr/bin/env python3
"""Build a read-only replay of temperature-ladder moves from captured books."""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Iterable, Iterator


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
MIN_MOVE = 0.10
CHEAP_CEILING = 0.25
OFFICIAL_OUTCOME_STATUSES = {
    "market_confirmed",
    "official_settled",
    "resolved",
    "settled",
}
INCREMENTAL_INDEX_SCHEMA = "polymarket_day_ladder_incremental_index_v1"
CACHE_DROP_CHUNK_BYTES = 32 * 1024 * 1024


def fnum(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", errors="replace", newline="") as handle:
        return list(csv.DictReader(handle))


def _drop_file_cache(fd: int, offset: int, length: int) -> None:
    """Release already-consumed file pages when the platform supports it."""

    advise = getattr(os, "posix_fadvise", None)
    dontneed = getattr(os, "POSIX_FADV_DONTNEED", None)
    if advise is None or dontneed is None or length <= 0:
        return
    try:
        advise(fd, offset, length, dontneed)
    except OSError:
        # Cache release is an optimisation, never a reason to lose evidence.
        return


def iter_jsonl_range(
    path: Path,
    *,
    start_offset: int = 0,
    stop_offset: int | None = None,
) -> Iterator[tuple[dict[str, Any] | None, int]]:
    """Yield complete JSONL rows and their next byte cursor.

    The cursor never advances over an incomplete final line. Consumed file
    pages are discarded in bounded chunks so multi-GiB evidence journals do
    not fill the service cgroup with page cache.
    """

    if not path.exists():
        return
    size = path.stat().st_size
    limit = min(size, stop_offset) if stop_offset is not None else size
    cursor = min(max(start_offset, 0), limit)
    dropped_through = cursor
    with path.open("rb", buffering=1024 * 1024) as handle:
        handle.seek(cursor)
        while cursor < limit:
            row_start = handle.tell()
            line = handle.readline()
            row_end = handle.tell()
            if not line or row_end > limit or not line.endswith(b"\n"):
                handle.seek(row_start)
                break
            cursor = row_end
            try:
                value = json.loads(line)
            except (UnicodeDecodeError, json.JSONDecodeError):
                value = None
            yield value if isinstance(value, dict) else None, cursor
            if cursor - dropped_through >= CACHE_DROP_CHUNK_BYTES:
                _drop_file_cache(
                    handle.fileno(), dropped_through, cursor - dropped_through
                )
                dropped_through = cursor
        _drop_file_cache(handle.fileno(), dropped_through, cursor - dropped_through)


def read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    if not path.exists():
        return
    for value, _cursor in iter_jsonl_range(path):
        if value is not None:
            yield value


def load_official_token_settlements(path: Path) -> dict[str, float]:
    """Flatten resolved token outcomes for post-decision scoring only."""

    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    settlements: dict[str, float] = {}
    for event in payload.values() if isinstance(payload, dict) else []:
        if not isinstance(event, dict) or event.get("resolution_status") != "resolved":
            continue
        token_rows = event.get("token_settlements")
        if not isinstance(token_rows, dict):
            continue
        for token_id, value in token_rows.items():
            parsed = fnum(value)
            if parsed in {0.0, 1.0}:
                settlements[str(token_id)] = parsed
    return settlements


def read_ladder_for_market_date(
    out_dir: Path,
    date: str,
    *,
    book_dirs: Iterable[str] = (
        "temperature_ladder_books",
        "us_temperature_ladder_books",
    ),
    stations: set[str] | None = None,
) -> Iterator[dict[str, Any]]:
    market_date = datetime.fromisoformat(date).date()
    wanted = {station.upper() for station in stations or set()}
    for directory in book_dirs:
        # A station's local market day can extend into the following UTC date
        # (Americas) or begin on the preceding UTC date (Asia-Pacific).  Read
        # the full three-file envelope, then retain only rows whose immutable
        # local_date matches the requested market day.
        for capture_date in (
            market_date - timedelta(days=1),
            market_date,
            market_date + timedelta(days=1),
        ):
            path = out_dir / directory / f"books_{capture_date.isoformat()}.jsonl"
            if not path.exists():
                continue
            snapshot_size = path.stat().st_size
            for row, _cursor in iter_jsonl_range(
                path, stop_offset=snapshot_size
            ):
                if row is None:
                    continue
                station = str(row.get("icao") or "").upper()
                if wanted and station not in wanted:
                    continue
                if str(row.get("local_date")) == date:
                    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
                    yield {key: row.get(key) for key in ("captured_at_utc", "icao", "city", "local_date", "side", "bucket_label", "bucket_c", "token_id", "best_ask", "best_bid", "ask_depth_usd", "event_url")} | {"fill_1usd": {"fully_filled": fill.get("fully_filled"), "avg_price": fill.get("avg_price")}}


def normalize_bucket(value: Any) -> str:
    return str(value or "").strip().replace("°C", "").replace("°F", "")


def observation_from_execution(row: dict[str, Any]) -> dict[str, Any] | None:
    token = str(row.get("token_id") or "").strip()
    timestamp = str(row.get("generated_at_utc") or "").strip()
    ask = fnum(row.get("best_ask"))
    if not token or not timestamp or ask is None:
        return None
    result = {
        "timestamp": timestamp,
        "station": str(row.get("station") or "").upper(),
        "city": row.get("city") or "",
        "date": row.get("date") or "",
        "side": str(row.get("side") or "").upper(),
        "bucket": normalize_bucket(row.get("bucket")),
        "token_id": token,
        "ask": ask,
        "bid": None,
        "can_fill_1usd": str(row.get("can_fill_1usd") or "").lower() == "yes",
        "depth_usd": fnum(row.get("book_depth_usd")),
        "event_url": row.get("event_url") or "",
        "source": "execution_snapshot",
    }
    return result


def observation_from_bottom(row: dict[str, Any]) -> dict[str, Any] | None:
    token = str(row.get("token_id") or "").strip()
    timestamp = str(row.get("captured_at_utc") or "").strip()
    ask = fnum(row.get("avg_1")) or fnum(row.get("price"))
    if not token or not timestamp or ask is None:
        return None
    return {
        "timestamp": timestamp,
        "station": str(row.get("station") or "").upper(),
        "city": row.get("city") or "",
        "date": row.get("date") or "",
        "side": str(row.get("side") or "").upper(),
        "bucket": normalize_bucket(row.get("bucket")),
        "token_id": token,
        "ask": ask,
        "bid": None,
        "can_fill_1usd": bool(row.get("fill_1")),
        "depth_usd": None,
        "event_url": row.get("event_url") or "",
        "source": "bottom_entry_journal",
    }


def observation_from_ladder(row: dict[str, Any]) -> dict[str, Any] | None:
    token = str(row.get("token_id") or "").strip()
    timestamp = str(row.get("captured_at_utc") or "").strip()
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    ask = fnum(fill.get("avg_price")) or fnum(row.get("best_ask"))
    if not token or not timestamp or ask is None:
        return None
    side = str(row.get("side") or "").upper()
    return {"timestamp": timestamp, "station": str(row.get("icao") or "").upper(), "city": row.get("city") or "", "date": row.get("local_date") or "", "side": f"BUY {side}", "bucket": normalize_bucket(row.get("bucket_label") or row.get("bucket_c")), "token_id": token, "ask": ask, "bid": fnum(row.get("best_bid")), "can_fill_1usd": bool(fill.get("fully_filled")), "depth_usd": fnum(row.get("ask_depth_usd")), "event_url": row.get("event_url") or "", "source": "temperature_ladder_books"}


def outcome_index(rows: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    index: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        key = (str(row.get("station") or "").upper(), str(row.get("date") or ""))
        current = index.setdefault(key, {
            "latest_observed_bucket": "",
            "official_final_bucket": "",
            "latest_observed_max_c": None,
            "statuses": [],
            "truth_status": "open_or_provisional",
        })
        bucket = normalize_bucket(row.get("latest_bucket"))
        if bucket:
            current["latest_observed_bucket"] = bucket
        maximum = fnum(row.get("latest_observed_max_c"))
        if maximum is not None:
            current["latest_observed_max_c"] = maximum
        status = str(row.get("outcome_status") or "").strip().lower()
        if status:
            current["statuses"].append(status)
        settlement_source = str(row.get("settlement_source") or "").strip()
        if bucket and (
            status in OFFICIAL_OUTCOME_STATUSES
            or (settlement_source and status not in {"provisional_win", "provisional_loss"})
        ):
            current["official_final_bucket"] = bucket
            current["truth_status"] = "official"
    return index


def classify(
    points: list[dict[str, Any]],
    final_bucket: str,
    *,
    latest_observed_bucket: str = "",
    truth_status: str = "open_or_provisional",
) -> dict[str, Any]:
    points = sorted(points, key=lambda row: row["timestamp"])
    executable = [row for row in points if row["can_fill_1usd"]]
    proof = executable or points
    first, last = proof[0], proof[-1]
    entry = first["ask"]
    latest = last["ask"]
    peak = max(row["ask"] for row in proof)
    move = peak - entry
    side = first["side"]
    bucket = first["bucket"]
    winner = bool(final_bucket and bucket == final_bucket and "YES" in side)
    false_middle = bool(final_bucket and bucket != final_bucket and "YES" in side and peak >= 0.40 and latest <= peak - MIN_MOVE)
    upper_early = bool("YES" in side and entry <= CHEAP_CEILING and move >= MIN_MOVE and (winner or not final_bucket))
    if upper_early:
        pattern = "UPPER_BUCKET_EARLY"
    elif false_middle:
        pattern = "FALSE_MIDDLE"
    elif entry >= 0.90:
        pattern = "TOO_LATE"
    elif move >= MIN_MOVE:
        pattern = "OBSERVED_MOVE"
    else:
        pattern = "NO_MATERIAL_MOVE"
    result = {
        "station": first["station"], "city": first["city"], "date": first["date"],
        "side": side, "bucket": bucket, "token_id": first["token_id"],
        "first_seen_utc": first["timestamp"], "last_seen_utc": last["timestamp"],
        "first_ask": round(entry, 6), "latest_ask": round(latest, 6), "peak_ask": round(peak, 6),
        "max_move": round(move, 6), "observations": len(points),
        "executable_observations": len(executable), "fill_proven": bool(executable),
        "proof_quality": "executable_ask_series" if len(executable) >= 2 else ("single_executable_ask" if executable else "indicative_quotes_only"),
        "final_bucket": final_bucket,
        "latest_observed_bucket": latest_observed_bucket,
        "outcome_truth_status": truth_status,
        "pattern": pattern,
        "paper_return_at_peak_pct": round((peak / entry - 1) * 100, 2) if entry > 0 and len(executable) >= 2 else None,
        "event_url": first["event_url"],
    }
    return result


def update_summary(
    summary: dict[str, Any] | None,
    point: dict[str, Any],
) -> dict[str, Any]:
    if summary is None:
        return {
            "first": point,
            "last": point,
            "peak_ask": point["ask"],
            "count": 1,
        }
    summary["count"] += 1
    if point["timestamp"] < summary["first"]["timestamp"]:
        summary["first"] = point
    if point["timestamp"] > summary["last"]["timestamp"]:
        summary["last"] = point
    summary["peak_ask"] = max(summary["peak_ask"], point["ask"])
    return summary


def _source_paths(
    out_dir: Path,
    date: str,
    book_dirs: Iterable[str],
) -> list[Path]:
    market_date = datetime.fromisoformat(date).date()
    return [
        out_dir / directory / f"books_{capture_date.isoformat()}.jsonl"
        for directory in book_dirs
        for capture_date in (
            market_date - timedelta(days=1),
            market_date,
            market_date + timedelta(days=1),
        )
        if (out_dir / directory / f"books_{capture_date.isoformat()}.jsonl").exists()
    ]


def _group_key(station: str, date: str, token_id: str) -> str:
    return json.dumps([station, date, token_id], separators=(",", ":"))


def _decode_group_key(value: str) -> tuple[str, str, str]:
    station, date, token_id = json.loads(value)
    return str(station), str(date), str(token_id)


def _empty_incremental_index(
    date: str,
    book_dirs: tuple[str, ...],
    stations: set[str],
    *,
    rebuild_reason: str,
) -> dict[str, Any]:
    return {
        "schema_version": INCREMENTAL_INDEX_SCHEMA,
        "date": date,
        "book_dirs": list(book_dirs),
        "stations": sorted(stations),
        "files": {},
        "groups": {},
        "last_fingerprints": {},
        "observation_count": 0,
        "rebuild_reason": rebuild_reason,
    }


def _load_incremental_index(
    state_path: Path,
    date: str,
    book_dirs: tuple[str, ...],
    stations: set[str],
) -> dict[str, Any]:
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _empty_incremental_index(
            date, book_dirs, stations, rebuild_reason="state_missing_or_invalid"
        )
    contract_matches = (
        isinstance(state, dict)
        and state.get("schema_version") == INCREMENTAL_INDEX_SCHEMA
        and state.get("date") == date
        and tuple(state.get("book_dirs") or ()) == book_dirs
        and set(state.get("stations") or ()) == stations
    )
    if not contract_matches:
        return _empty_incremental_index(
            date, book_dirs, stations, rebuild_reason="state_contract_changed"
        )
    for path_text, cursor in (state.get("files") or {}).items():
        path = Path(path_text)
        try:
            stat = path.stat()
        except OSError:
            return _empty_incremental_index(
                date, book_dirs, stations, rebuild_reason="indexed_source_missing"
            )
        if (
            not isinstance(cursor, dict)
            or cursor.get("device") != stat.st_dev
            or cursor.get("inode") != stat.st_ino
            or stat.st_size < int(cursor.get("offset") or 0)
        ):
            return _empty_incremental_index(
                date,
                book_dirs,
                stations,
                rebuild_reason="source_identity_or_size_changed",
            )
    return state


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    with incoming.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(incoming, path)


def update_incremental_ladder_index(
    out_dir: Path,
    date: str,
    state_path: Path,
    *,
    book_dirs: Iterable[str] = ("temperature_ladder_books",),
    stations: set[str] | None = None,
) -> tuple[dict[tuple[str, str, str], dict[str, Any]], int, dict[str, Any]]:
    """Advance a compact replay index without rereading old book evidence."""

    directories = tuple(book_dirs)
    wanted = {station.upper() for station in stations or set()}
    state = _load_incremental_index(state_path, date, directories, wanted)
    rebuild_reason = state.get("rebuild_reason")
    files = state.setdefault("files", {})
    resumed_from_cursor = any(
        isinstance(value, dict) and int(value.get("offset") or 0) > 0
        for value in files.values()
    )
    groups = state.setdefault("groups", {})
    last_fingerprints = state.setdefault("last_fingerprints", {})
    rows_scanned = 0
    rows_retained = 0
    bytes_scanned = 0

    for path in _source_paths(out_dir, date, directories):
        stat_before = path.stat()
        path_key = str(path.resolve())
        previous = files.get(path_key) if isinstance(files.get(path_key), dict) else {}
        offset = int(previous.get("offset") or 0)
        next_offset = offset
        for row, cursor in iter_jsonl_range(
            path, start_offset=offset, stop_offset=stat_before.st_size
        ):
            next_offset = cursor
            rows_scanned += 1
            if row is None:
                continue
            item = observation_from_ladder(row)
            if not item or item["date"] != date:
                continue
            station = str(item.get("station") or "").upper()
            if wanted and station not in wanted:
                continue
            fingerprint = (
                item["timestamp"], item["token_id"], item["ask"], item["source"]
            )
            fingerprint_key = f"{item['token_id']}\u0000{item['source']}"
            if tuple(last_fingerprints.get(fingerprint_key) or ()) == fingerprint:
                continue
            last_fingerprints[fingerprint_key] = list(fingerprint)
            key = _group_key(station, item["date"], item["token_id"])
            summaries = groups.setdefault(key, {"all": None, "executable": None})
            summaries["all"] = update_summary(summaries.get("all"), item)
            if item["can_fill_1usd"]:
                summaries["executable"] = update_summary(
                    summaries.get("executable"), item
                )
            rows_retained += 1
        bytes_scanned += max(next_offset - offset, 0)
        files[path_key] = {
            "device": stat_before.st_dev,
            "inode": stat_before.st_ino,
            "offset": next_offset,
            "snapshot_size": stat_before.st_size,
        }

    state["observation_count"] = int(state.get("observation_count") or 0) + rows_retained
    state["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    state["last_cycle"] = {
        "bytes_scanned": bytes_scanned,
        "rows_scanned": rows_scanned,
        "rows_retained": rows_retained,
        "scan_mode": (
            "incremental_cursor" if resumed_from_cursor else "initial_index_build"
        ),
        "rebuild_reason": rebuild_reason,
    }
    state["rebuild_reason"] = None
    _atomic_write_json(state_path, state)
    decoded = {
        _decode_group_key(key): value
        for key, value in groups.items()
        if isinstance(value, dict)
    }
    health = {
        "schema_version": INCREMENTAL_INDEX_SCHEMA,
        "state_path": str(state_path),
        "groups": len(decoded),
        "observation_count": state["observation_count"],
        **state["last_cycle"],
    }
    return decoded, state["observation_count"], health


def classify_summaries(
    summaries: dict[str, Any],
    final_bucket: str,
    *,
    latest_observed_bucket: str = "",
    truth_status: str = "open_or_provisional",
    official_final_value: float | None = None,
) -> dict[str, Any]:
    proof = summaries.get("executable") or summaries["all"]
    first, last = proof["first"], proof["last"]
    entry, latest, peak = first["ask"], last["ask"], proof["peak_ask"]
    move = peak - entry
    side, bucket = first["side"], first["bucket"]
    winner = bool(final_bucket and bucket == final_bucket and "YES" in side)
    false_middle = bool(
        final_bucket
        and bucket != final_bucket
        and "YES" in side
        and peak >= 0.40
        and latest <= peak - MIN_MOVE
    )
    upper_early = bool(
        "YES" in side
        and entry <= CHEAP_CEILING
        and move >= MIN_MOVE
        and (winner or not final_bucket)
    )
    if upper_early:
        pattern = "UPPER_BUCKET_EARLY"
    elif false_middle:
        pattern = "FALSE_MIDDLE"
    elif entry >= 0.90:
        pattern = "TOO_LATE"
    elif move >= MIN_MOVE:
        pattern = "OBSERVED_MOVE"
    else:
        pattern = "NO_MATERIAL_MOVE"
    executable_count = (summaries.get("executable") or {}).get("count", 0)
    result = {
        "station": first["station"], "city": first["city"], "date": first["date"],
        "side": side, "bucket": bucket, "token_id": first["token_id"],
        "first_seen_utc": first["timestamp"], "last_seen_utc": last["timestamp"],
        "first_ask": round(entry, 6), "latest_ask": round(latest, 6),
        "peak_ask": round(peak, 6), "max_move": round(move, 6),
        "observations": summaries["all"]["count"],
        "executable_observations": executable_count,
        "fill_proven": executable_count > 0,
        "proof_quality": (
            "executable_ask_series" if executable_count >= 2
            else "single_executable_ask" if executable_count
            else "indicative_quotes_only"
        ),
        "final_bucket": final_bucket,
        "latest_observed_bucket": latest_observed_bucket,
        "outcome_truth_status": truth_status,
        "pattern": pattern,
        "paper_return_at_peak_pct": (
            round((peak / entry - 1) * 100, 2)
            if entry > 0 and executable_count >= 2 else None
        ),
        "event_url": first["event_url"],
    }
    if official_final_value is not None:
        result["official_final_value_per_share"] = official_final_value
    return result


def build(date: str, execution: Iterable[dict[str, Any]], bottom: Iterable[dict[str, Any]], outcomes: list[dict[str, Any]], ladder: Iterable[dict[str, Any]] | None = None, *, stations: set[str] | None = None, official_token_settlements: dict[str, float] | None = None, ladder_summaries: dict[tuple[str, str, str], dict[str, Any]] | None = None, ladder_observation_count: int = 0) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {
        key: {
            "all": value.get("all"),
            "executable": value.get("executable"),
        }
        for key, value in (ladder_summaries or {}).items()
    }
    # Exact duplicates are normally adjacent inside each capture source. Keep
    # only the last fingerprint per token/source instead of retaining hundreds
    # of thousands of fingerprints for multi-GiB book files.
    last_fingerprint: dict[tuple[str, str], tuple[Any, ...]] = {}
    observation_count = ladder_observation_count

    def add(item: dict[str, Any] | None) -> None:
        nonlocal observation_count
        if not item or item["date"] != date:
            return
        if stations and str(item.get("station") or "").upper() not in stations:
            return
        fingerprint = (
            item["timestamp"], item["token_id"], item["ask"], item["source"]
        )
        fingerprint_key = (item["token_id"], item["source"])
        if last_fingerprint.get(fingerprint_key) == fingerprint:
            return
        last_fingerprint[fingerprint_key] = fingerprint
        key = (item["station"], item["date"], item["token_id"])
        summaries = grouped.setdefault(key, {"all": None, "executable": None})
        summaries["all"] = update_summary(summaries["all"], item)
        if item["can_fill_1usd"]:
            summaries["executable"] = update_summary(
                summaries["executable"], item
            )
        observation_count += 1

    for row in execution:
        add(observation_from_execution(row))
    for row in bottom:
        add(observation_from_bottom(row))
    if ladder_summaries is None:
        for row in ladder or []:
            add(observation_from_ladder(row))
    # The actual traded token is the identity. Synthetic bucket labels never create extra trades.
    outcomes_by_city = outcome_index(outcomes)
    official_token_settlements = official_token_settlements or {}
    official_winning_buckets: dict[tuple[str, str], str] = {}
    for key, summaries in grouped.items():
        first = summaries["all"]["first"]
        if (
            official_token_settlements.get(key[2]) == 1.0
            and "YES" in str(first.get("side") or "").upper()
        ):
            official_winning_buckets[(key[0], key[1])] = str(first["bucket"])
    rows = []
    for key, summaries in grouped.items():
        outcome = outcomes_by_city.get((key[0], key[1]), {})
        official_value = official_token_settlements.get(key[2])
        cache_official = official_value in {0.0, 1.0}
        rows.append(classify_summaries(
            summaries,
            official_winning_buckets.get((key[0], key[1]))
            or outcome.get("official_final_bucket", ""),
            latest_observed_bucket=outcome.get("latest_observed_bucket", ""),
            truth_status=(
                "official_token_settlement"
                if cache_official
                else outcome.get("truth_status", "open_or_provisional")
            ),
            official_final_value=official_value if cache_official else None,
        ))
    rows.sort(key=lambda row: (row["pattern"] not in {"UPPER_BUCKET_EARLY", "FALSE_MIDDLE"}, -row["max_move"], row["station"], row["bucket"]))
    cities = sorted({row["station"] for row in rows})
    summary = {
        "schema_version": "polymarket_day_ladder_replay_v1", "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "date": date, "policy": "read-only paper replay; token-id dedup; no live decisions",
        "cities": len(cities), "tokens": len(rows), "observations": observation_count,
        "upper_bucket_early": sum(row["pattern"] == "UPPER_BUCKET_EARLY" for row in rows),
        "false_middle": sum(row["pattern"] == "FALSE_MIDDLE" for row in rows),
        "observed_moves": sum(row["pattern"] == "OBSERVED_MOVE" for row in rows),
        "full_executable_series": sum(row["proof_quality"] == "executable_ask_series" for row in rows),
        "limitations": [
            "Captured books are sampled, not Polymarket's complete tick history.",
            "PnL is reported only when at least two executable $1 ask observations exist.",
            "Provisional weather buckets are never treated as official market settlement.",
        ]
    }
    return rows, summary


def write_reports(
    date: str,
    rows: list[dict[str, Any]],
    summary: dict[str, Any],
    out_dir: Path,
    *,
    report_suffix: str = "",
) -> None:
    safe_suffix = re.sub(r"[^a-zA-Z0-9_-]+", "-", report_suffix).strip("-_")
    suffix = f"_{safe_suffix}" if safe_suffix else ""
    stem = out_dir / f"polymarket_day_ladder_replay_{date}{suffix}"
    # Token settlement is intentionally sparse: resolved rows carry
    # ``official_final_value_per_share`` while still-open rows do not.  CSV
    # columns must therefore be the stable union of every row, not merely the
    # first row's schema.
    fields: list[str] = []
    seen_fields: set[str] = set()
    for row in rows:
        for field in row:
            if field not in seen_fields:
                seen_fields.add(field)
                fields.append(field)
    if not fields:
        fields = ["station", "city", "date", "pattern"]
    with stem.with_suffix(".csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader(); writer.writerows(rows)
    stem.with_suffix(".json").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    lines = ["# Polymarket Temperature Ladder Replay", "", f"- date: `{date}`", f"- cities: `{summary['cities']}`", f"- unique tokens: `{summary['tokens']}`", f"- captured observations: `{summary['observations']}`", f"- upper-bucket early cases: `{summary['upper_bucket_early']}`", f"- false-middle cases: `{summary['false_middle']}`", f"- full executable series: `{summary['full_executable_series']}`", "", "| City | Pattern | Side | Bucket | First ask | Peak ask | Move | Final | Proof | Paper peak return |", "|---|---|---|---:|---:|---:|---:|---:|---|---:|"]
    for row in rows:
        ret = "" if row["paper_return_at_peak_pct"] is None else f"{row['paper_return_at_peak_pct']}%"
        lines.append(f"| {row['city']} | `{row['pattern']}` | {row['side']} | {row['bucket']} | {row['first_ask']:.4f} | {row['peak_ask']:.4f} | {row['max_move']:.4f} | {row['final_bucket']} | `{row['proof_quality']}` | {ret} |")
    lines += ["", "PnL is intentionally blank unless both entry and later price were captured as executable $1 asks. The report never multiplies one token through synthetic bucket aliases."]
    stem.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--station", action="append", dest="stations")
    parser.add_argument("--book-dir", action="append", dest="book_dirs")
    parser.add_argument("--report-suffix", default="")
    parser.add_argument(
        "--incremental-state",
        type=Path,
        default=None,
        help="persistent compact cursor/index for recurring runtime cycles",
    )
    parser.add_argument(
        "--settlement-cache",
        type=Path,
        default=None,
        help="resolved token outcomes used only after the replayed quote path",
    )
    args = parser.parse_args()
    stations = {value.upper() for value in args.stations or []}
    book_dirs = tuple(
        args.book_dirs
        or ("temperature_ladder_books", "us_temperature_ladder_books")
    )
    ladder_summaries = None
    ladder_observation_count = 0
    incremental_health = None
    ladder_rows = None
    if args.incremental_state is not None:
        (
            ladder_summaries,
            ladder_observation_count,
            incremental_health,
        ) = update_incremental_ladder_index(
            args.outputs,
            args.date,
            args.incremental_state,
            book_dirs=book_dirs,
            stations=stations,
        )
    else:
        ladder_rows = read_ladder_for_market_date(
            args.outputs,
            args.date,
            book_dirs=book_dirs,
            stations=stations,
        )
    rows, summary = build(
        args.date,
        read_csv(args.outputs / f"weather_execution_snapshot_{args.date}.csv"),
        read_jsonl(args.outputs / "weather_bottom_entry_journal.jsonl"),
        read_csv(args.outputs / f"weather_case_outcome_tracker_{args.date}.csv"),
        ladder_rows,
        stations=stations,
        official_token_settlements=load_official_token_settlements(
            args.settlement_cache
            or args.outputs / "pair_market_settlement_cache.json"
        ),
        ladder_summaries=ladder_summaries,
        ladder_observation_count=ladder_observation_count,
    )
    if incremental_health is not None:
        summary["incremental_index"] = incremental_health
    write_reports(
        args.date,
        rows,
        summary,
        args.outputs,
        report_suffix=args.report_suffix,
    )
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
