#!/usr/bin/env python3
"""Consume snapshot JSONL into the isolated flip paper contract."""
from __future__ import annotations

import argparse
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import os
import sys
from pathlib import Path
from typing import Any, Iterator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.flip_paper_contract import (
    archive_inactive_money_positions,
    archive_inactive_comparison_positions,
    compact_event_history,
    compact_active_comparison_positions,
    compact_historical_order_books,
    compact_money_positions,
    compact_position_history,
    demote_unprofitable_open_positions,
    compact_weather_facts,
    compact_state_weather,
    empty_state,
    number,
    observe_snapshot,
    reconcile_legacy_official_positions,
    report,
    settle_position_token,
    update_exit_comparisons,
)
from work.pair_settlement import token_settlements
from work.paper_weather_controls import degree_ceiling_scenario


OUT = ROOT / "outputs"
DEFAULT_BOOTSTRAP_BYTES = 8 * 1024 * 1024
DEFAULT_BOOK_DAYS = 2
DEFAULT_MAX_BOOK_ROWS_PER_FILE = 1200
DEFAULT_AVIATION_TAIL_BYTES = 2 * 1024 * 1024
MAX_CAUSAL_WEATHER_AGE_MINUTES = 35.0
HKO_OFFICIAL_FILENAME = "hko_official_temperature_latest.json"


def parse_time(value: Any) -> datetime | None:
    """Parse an ISO timestamp locally without depending on contract internals."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def market_temperature(value_c: Any, market_unit: Any) -> float | None:
    value = number(value_c)
    if value is None:
        return None
    return round(value * 9.0 / 5.0 + 32.0, 3) if str(market_unit).upper() == "F" else value


def load_day_states(path: Path | None) -> dict[str, dict[str, Any]]:
    """Load the current fact-first daily state without importing its writer."""
    if path is None or not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return {
        str(station).upper(): row
        for station, row in payload.items()
        if isinstance(row, dict)
    }


def attach_causal_weather_facts(
    snapshot: dict[str, Any],
    day_states: dict[str, dict[str, Any]],
    hko_official: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Attach a daily weather fact only when it predates the book snapshot.

    A later weather refresh must never be used to explain an earlier price move.
    When no causal fact exists we preserve the market observation, but mark it
    observation-only rather than inventing a weather-backed flip.
    """
    merged = dict(snapshot)
    station = str(merged.get("station") or "").upper()
    captured = parse_time(merged.get("captured_at_utc"))
    existing = merged.get("weather_facts")
    existing_source_at = parse_time(
        (existing or {}).get("observation_utc")
        or (existing or {}).get("weather_snapshot_utc")
    ) if isinstance(existing, dict) else None
    existing_age = (
        round((captured - existing_source_at).total_seconds() / 60.0, 3)
        if captured is not None and existing_source_at is not None else None
    )
    existing_is_causal = bool(
        isinstance(existing, dict)
        and existing.get("date_aligned") is True
        and existing.get("fresh") is True
        and existing_age is not None
        and 0 <= existing_age <= MAX_CAUSAL_WEATHER_AGE_MINUTES
    )
    if existing_is_causal:
        if station != "HKO":
            return merged
        from work.hko_source_roles import apply_hko_official_weather

        unit = str(merged.get("market_unit") or "C").upper()
        facts = apply_hko_official_weather(
            existing,
            station=station,
            market_date=str(merged.get("market_date") or ""),
            official_payload=hko_official,
            reference_utc=merged.get("captured_at_utc"),
        )
        facts["current_temp_market_unit"] = market_temperature(
            facts.get("current_temp_c"), unit
        )
        facts["observed_max_market_unit"] = market_temperature(
            facts.get("observed_max_c"), unit
        )
        merged["weather_facts"] = facts
        merged["weather_linkage_status"] = facts.get(
            "hko_official_status", "hko_official_overlay"
        )
        return merged
    rejected_existing = None
    if isinstance(existing, dict) and not existing_is_causal:
        rejected_existing = {
            "weather_snapshot_utc": (
                existing_source_at.isoformat() if existing_source_at else None
            ),
            "observation_age_minutes": existing_age,
            "date_aligned": existing.get("date_aligned"),
            "fresh": existing.get("fresh"),
            "current_temp_c": number(existing.get("current_temp_c")),
            "observed_max_c": number(existing.get("observed_max_c")),
            "source": existing.get("source"),
            "decision_influence": False,
        }
    state = day_states.get(station)
    if not state or captured is None:
        merged["weather_linkage_status"] = "missing_daily_weather_state"
        if rejected_existing is not None:
            merged["weather_facts"] = {
                "captured_with_book": True,
                "date_aligned": False,
                "fresh": False,
                "causal_snapshot_status": "embedded_weather_not_causal",
                "decision_influence": False,
                "rejection_reasons": ["embedded_weather_timestamp_not_causal"],
                "rejected_observation": rejected_existing,
            }
        return merged

    source_at = parse_time(state.get("last_good_metar_at"))
    state_date = str(state.get("date") or "")
    market_date = str(merged.get("market_date") or "")
    last_metar = state.get("last_good_metar")
    last_metar = last_metar if isinstance(last_metar, dict) else {}
    source_qc = state.get("last_source_qc_info")
    source_qc = source_qc if isinstance(source_qc, dict) else {}
    day_info = state.get("last_day_state_info")
    day_info = day_info if isinstance(day_info, dict) else {}
    age_minutes = (
        round((captured - source_at).total_seconds() / 60.0, 3)
        if source_at is not None else None
    )
    date_aligned = bool(state_date and state_date == market_date)
    causal = bool(
        date_aligned
        and source_at is not None
        and age_minutes is not None
        and 0 <= age_minutes <= MAX_CAUSAL_WEATHER_AGE_MINUTES
    )
    unit = str(merged.get("market_unit") or "C").upper()
    observed_max_c = number(state.get("day_max"))
    observed_max_time_local = str(state.get("day_max_time_local") or "")
    observed_max_observation_id = (
        f"{station}|{market_date}|{observed_max_c:g}|{observed_max_time_local}"
        if station and market_date and observed_max_c is not None
        and observed_max_time_local
        else None
    )
    rejected_state_observation = {
        "weather_snapshot_utc": source_at.isoformat() if source_at else None,
        "observation_age_minutes": age_minutes,
        "source_state_date": state_date or None,
        "current_temp_c": number(last_metar.get("temp_c")),
        "observed_max_c": observed_max_c,
        "observed_max_time_local": observed_max_time_local or None,
        "source": last_metar.get("source"),
        "decision_influence": False,
    }
    rejection_reasons = []
    if not date_aligned:
        rejection_reasons.append("weather_date_not_aligned")
    if source_at is None:
        rejection_reasons.append("weather_timestamp_missing")
    elif age_minutes is not None and age_minutes < 0:
        rejection_reasons.append("future_weather_snapshot")
    elif age_minutes is None or age_minutes > MAX_CAUSAL_WEATHER_AGE_MINUTES:
        rejection_reasons.append("stale_weather_snapshot")
    facts = {
        "captured_with_book": True,
        "date_aligned": date_aligned,
        "fresh": causal,
        "causal_snapshot_status": "causal_fresh" if causal else (
            "future_weather_snapshot" if age_minutes is not None and age_minutes < 0
            else "stale_or_missing_weather_snapshot"
        ),
        "weather_snapshot_utc": source_at.isoformat() if source_at else None,
        "observation_age_minutes": age_minutes,
        "source_state_date": state_date or None,
        "decision_influence": causal,
        "rejection_reasons": rejection_reasons,
        "rejected_observation": (
            rejected_state_observation if not causal else rejected_existing
        ),
        "verification_ready": bool(source_qc.get("verification_ready_flag")),
        "current_temp_c": number(last_metar.get("temp_c")) if causal else None,
        "current_temp_market_unit": (
            market_temperature(last_metar.get("temp_c"), unit) if causal else None
        ),
        "observed_max_c": observed_max_c if causal else None,
        "observed_max_market_unit": (
            market_temperature(observed_max_c, unit) if causal else None
        ),
        "observed_max_time_local": observed_max_time_local or None if causal else None,
        "observed_max_observation_id": observed_max_observation_id if causal else None,
        "observed_max_semantic_key": (
            state.get("last_max_alert_semantic_key") if causal else None
        ),
        "remaining_gain_c": (
            number((day_info or {}).get("remaining_gain")) if causal else None
        ),
        "day_state": day_info.get("state") if causal else None,
        "temperature_phase": day_info.get("temperature_phase") if causal else None,
        "time_of_day_phase": day_info.get("time_of_day_phase") if causal else None,
        "cloud_cover_category": last_metar.get("cloud_cover_category") if causal else None,
        "dewpoint_c": number(last_metar.get("dewpoint_c")) if causal else None,
        "wind_speed_knots": number(last_metar.get("wind_kt")) if causal else None,
        "wind_gust_knots": number(last_metar.get("wind_gust")) if causal else None,
        "phenomena": (last_metar.get("phenomena") or []) if causal else [],
        "source": last_metar.get("source"),
        "source_quality_grade": source_qc.get("source_quality_grade"),
        "source_conflict_flags": source_qc.get("source_conflict_flags") or [],
        "source_consistency_score": number(source_qc.get("source_consistency_score")),
        "observation_trust_score": number(source_qc.get("observation_trust_score")),
    }
    if station == "HKO":
        from work.hko_source_roles import apply_hko_official_weather

        facts = apply_hko_official_weather(
            facts,
            station=station,
            market_date=market_date,
            official_payload=hko_official,
            reference_utc=merged.get("captured_at_utc"),
        )
        facts["current_temp_market_unit"] = market_temperature(
            facts.get("current_temp_c"), unit
        )
        facts["observed_max_market_unit"] = market_temperature(
            facts.get("observed_max_c"), unit
        )
    merged["weather_facts"] = facts
    merged["weather_linkage_status"] = facts["causal_snapshot_status"]
    return merged


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    # The contract state is large. Streaming avoids holding a second complete
    # 100+ MB serialized copy in RAM on the small observer VPS.
    with incoming.open("w", encoding="utf-8") as stream:
        json.dump(
            payload,
            stream,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        stream.write("\n")
    os.replace(incoming, path)


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def atomic_jsonl_batch(directory: Path, rows: list[dict[str, Any]]) -> str | None:
    """Persist one deterministic archive batch without duplicate appends."""
    if not rows:
        return None
    import hashlib

    directory.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    incoming = directory / ".batch.incoming"
    with incoming.open("wb") as stream:
        for row in rows:
            encoded = (
                json.dumps(
                    row,
                    ensure_ascii=False,
                    separators=(",", ":"),
                    sort_keys=True,
                )
                + "\n"
            ).encode("utf-8")
            stream.write(encoded)
            digest.update(encoded)
    batch_id = digest.hexdigest()[:20]
    destination = directory / f"batch_{batch_id}.jsonl"
    if destination.exists():
        incoming.unlink()
        return destination.name
    os.replace(incoming, destination)
    return destination.name


def learning_position_card(position: dict[str, Any]) -> dict[str, Any]:
    """Export only facts used by the city board, not full quote timelines."""
    entry = position.get("entry") if isinstance(position.get("entry"), dict) else {}
    book = entry.get("book_evidence") if isinstance(entry.get("book_evidence"), dict) else {}
    best_exit = None
    for sample in position.get("execution_timeline") or []:
        exit_data = sample.get("executable_exit") if isinstance(sample, dict) else None
        if not isinstance(exit_data, dict) or exit_data.get("executable") is not True:
            continue
        proceeds = number(exit_data.get("net_proceeds_usd"))
        if proceeds is not None:
            best_exit = proceeds if best_exit is None else max(best_exit, proceeds)
    return {
        "position_id": position.get("position_id"),
        "city": position.get("city"),
        "settlement_station": position.get("settlement_station"),
        "market_date": position.get("market_date"),
        "status": position.get("status"),
        "weather_facts": compact_weather_facts(position.get("weather_facts")),
        "entry": {
            "executable": entry.get("executable"),
            "book_evidence": {"best_bid": book.get("best_bid")},
        },
        "hold": deepcopy(position.get("hold") or {}),
        "best_visible_exit_net_proceeds_usd": best_exit,
    }


def merged_learning_positions(
    path: Path, positions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Keep compact learning history after closed cards leave hot state."""
    existing: list[dict[str, Any]] = []
    if path.exists():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, dict) and isinstance(payload.get("positions"), list):
                existing = [row for row in payload["positions"] if isinstance(row, dict)]
        except (OSError, json.JSONDecodeError):
            existing = []
    by_id = {
        str(row.get("position_id")): row
        for row in existing
        if row.get("position_id")
    }
    order = [
        str(row.get("position_id"))
        for row in existing
        if row.get("position_id")
    ]
    for position in positions:
        if not isinstance(position, dict):
            continue
        card = learning_position_card(position)
        position_id = str(card.get("position_id") or "")
        if not position_id:
            continue
        if position_id not in by_id:
            order.append(position_id)
        by_id[position_id] = card
    return [by_id[position_id] for position_id in order]


def read_jsonl(
    path: Path,
    offset: int | None,
    bootstrap_bytes: int = DEFAULT_BOOTSTRAP_BYTES,
    max_rows: int | None = None,
) -> tuple[list[dict[str, Any]], int]:
    rows: list[dict[str, Any]] = []
    size = path.stat().st_size
    known_cursor = offset is not None and 0 <= offset <= size
    start = int(offset) if known_cursor else max(0, size - max(0, bootstrap_bytes))
    with path.open("rb") as stream:
        stream.seek(start)
        # A bootstrap tail may begin in the middle of a JSON line. A stored
        # cursor always points at the beginning of the next unconsumed line.
        if start and not known_cursor:
            stream.readline()
        while True:
            line_start = stream.tell()
            raw = stream.readline()
            if not raw:
                return rows, line_start
            if not raw.endswith(b"\n"):
                return rows, line_start
            try:
                row = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(row, dict):
                rows.append(row)
                # A delayed cursor may otherwise load a full day of detailed
                # order books before grouping. Advance in bounded batches;
                # later real rows remain unread for the next timer run.
                if max_rows is not None and len(rows) >= max(1, max_rows):
                    return rows, stream.tell()


def discover_book_files(book_dirs: list[Path], book_days: int) -> list[Path]:
    paths: list[Path] = []
    for directory in book_dirs:
        if not directory.exists():
            continue
        candidates = sorted(directory.glob("books_*.jsonl"))
        paths.extend(candidates[-max(1, book_days):])
    return paths


def iter_snapshot_batches(
    state: dict[str, Any],
    *,
    source: Path | None,
    book_dirs: list[Path],
    book_days: int,
    bootstrap_bytes: int,
    max_book_rows_per_file: int,
    bootstrap_live: bool = False,
) -> Iterator[list[dict[str, Any]]]:
    """Yield bounded chronological batches without accumulating all books.

    Global and US book directories contain disjoint city sets. Each source
    file is append-only and chronological, so processing one bounded file
    batch at a time preserves per-market causality while releasing raw books
    before reading the next file.
    """
    if source is not None:
        cursor_key = str(source.resolve())
        cursors = state.setdefault("cursors", {})
        raw_cursor = cursors.get(cursor_key)
        cursor = int(raw_cursor) if raw_cursor is not None else None
        rows, new_cursor = read_jsonl(source, cursor, bootstrap_bytes)
        cursors[cursor_key] = new_cursor
        if rows:
            yield rows

    book_cursors = state.setdefault("book_cursors", {})
    for path in discover_book_files(book_dirs, book_days):
        cursor_key = str(path.resolve())
        raw_cursor = book_cursors.get(cursor_key)
        cursor = int(raw_cursor) if raw_cursor is not None else None
        rows, new_cursor = read_jsonl(
            path,
            cursor,
            bootstrap_bytes,
            max_rows=(None if bootstrap_live else max(1, max_book_rows_per_file)),
        )
        book_cursors[cursor_key] = new_cursor
        if bootstrap_live:
            # The initial tail exists only to seed the latest leader. No row
            # from before the prospective start may become a later position.
            book_cursors[cursor_key] = path.stat().st_size
        tail_bootstrap = (
            cursor is None
            and bootstrap_bytes > 0
            and path.stat().st_size > bootstrap_bytes
        )
        snapshots = group_book_rows(rows, drop_first_group=tail_bootstrap)
        del rows
        if snapshots:
            yield snapshots


def level_depth_shares(levels: Any) -> float | None:
    if not isinstance(levels, list):
        return None
    values = [
        number(level.get("size"))
        for level in levels
        if isinstance(level, dict) and number(level.get("size")) is not None
    ]
    return round(sum(values), 8) if values else 0.0


def normalized_levels(levels: Any) -> list[dict[str, float]]:
    result = []
    for level in levels if isinstance(levels, list) else []:
        if not isinstance(level, dict):
            continue
        price, size = number(level.get("price")), number(level.get("size"))
        if price is not None and size is not None and 0 < price <= 1 and size > 0:
            result.append({"price": price, "size": size})
    return result


def executable_probability(row: dict[str, Any]) -> tuple[float | None, str]:
    bid = number(row.get("best_bid"))
    ask = number(row.get("best_ask"))
    if bid is not None and ask is not None and 0 <= bid <= ask <= 1:
        return round((bid + ask) / 2.0, 8), "midpoint_of_executable_bid_ask"
    if ask is not None and 0 <= ask <= 1:
        return ask, "best_executable_ask_only"
    if bid is not None and 0 <= bid <= 1:
        return bid, "best_executable_bid_only"
    return None, "no_executable_quote"


def weather_reason(facts: dict[str, Any]) -> str:
    conflicts = facts.get("source_conflict_flags")
    if not isinstance(conflicts, list):
        conflicts = []
    parts = [
        f"state={facts.get('day_state') or 'unknown'}",
        f"phase={facts.get('temperature_phase') or 'unknown'}",
        f"current={facts.get('current_temp_market_unit')}",
        f"observed_max={facts.get('observed_max_market_unit')}",
        f"remaining_gain_c={facts.get('remaining_gain_c')}",
        f"clouds={facts.get('cloud_cover_category') or 'unknown'}",
        f"wind_kt={facts.get('wind_speed_knots')}",
        f"quality={facts.get('source_quality_grade') or 'unknown'}",
    ]
    if conflicts:
        parts.append("conflicts=" + ",".join(str(value) for value in conflicts))
    return "; ".join(parts)


def ladder_snapshot(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    yes_rows = [row for row in rows if str(row.get("side") or "").upper() == "YES"]
    if not yes_rows:
        return None
    anchor = yes_rows[0]
    facts = anchor.get("weather_facts")
    if not isinstance(facts, dict):
        facts = {}
    ladder = []
    for row in yes_rows:
        bucket = number(row.get("bucket_c"))
        probability, method = executable_probability(row)
        if bucket is None or probability is None:
            continue
        ladder.append({
            "bucket": bucket,
            "bucket_label": row.get("bucket_label"),
            "probability": probability,
            "probability_method": method,
            "best_bid": number(row.get("best_bid")),
            "best_ask": number(row.get("best_ask")),
            # Polymarket level sizes are shares. Do not mix them with the
            # separately supplied *_depth_usd fields.
            "bid_depth": level_depth_shares(row.get("bids_top")),
            "ask_depth": level_depth_shares(row.get("asks_top")),
            "bids": normalized_levels(row.get("bids_top")),
            "asks": normalized_levels(row.get("asks_top")),
            "depth_unit": "shares",
            "token_id": row.get("token_id"),
        })
    if not ladder:
        return None
    unit = str(anchor.get("market_unit") or "C").upper()
    expected_step = 2.0 if unit == "F" else 1.0
    buckets = sorted(
        bucket
        for bucket in (number(row.get("bucket")) for row in ladder)
        if bucket is not None
    )
    duplicate_buckets = sorted({
        bucket for bucket in buckets if buckets.count(bucket) > 1
    })
    missing_intervals = [
        {"after_bucket": left, "before_bucket": right}
        for left, right in zip(buckets, buckets[1:])
        if right - left > expected_step + 1e-9
    ]
    integrity_warnings = []
    if not str(anchor.get("icao") or "").strip():
        integrity_warnings.append("missing_settlement_station_metadata")
    if duplicate_buckets:
        integrity_warnings.append("duplicate_temperature_buckets")
    if missing_intervals:
        integrity_warnings.append("non_contiguous_temperature_ladder")
    observed_max = number(facts.get("observed_max_market_unit"))
    market_leader = max(ladder, key=lambda item: item["probability"])
    return {
        "captured_at_utc": anchor.get("captured_at_utc"),
        "city": anchor.get("city"),
        "station": anchor.get("icao"),
        "market_date": anchor.get("local_date"),
        "event_slug": anchor.get("event_slug"),
        "market_unit": anchor.get("market_unit"),
        "ladder_integrity": {
            "status": "complete" if not integrity_warnings else "warning",
            "expected_step": expected_step,
            "bucket_count": len(buckets),
            "duplicate_buckets": duplicate_buckets,
            "missing_intervals": missing_intervals,
            "warnings": integrity_warnings,
            "policy": "audit_only_never_hide_market_observation",
        },
        "weather_reason": weather_reason(facts),
        "weather_facts": facts,
        "management_signal": (
            anchor.get("management_signal")
            if isinstance(anchor.get("management_signal"), dict)
            else None
        ),
        "physical_confirmed": bool(
            observed_max is not None
            and observed_max >= market_leader["bucket"]
            and facts.get("date_aligned") is True
            and facts.get("fresh") is True
        ),
        "probability_contract": (
            "midpoint of executable YES bid/ask; if only one side exists, "
            "that executable side is retained and labelled explicitly"
        ),
        "depth_unit": "shares",
        "ladder": ladder,
    }


def group_book_rows(
    rows: list[dict[str, Any]],
    *,
    drop_first_group: bool = False,
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str, str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if not isinstance(row, dict) or str(row.get("side") or "").upper() != "YES":
            continue
        key = (
            str(row.get("city") or ""),
            str(row.get("local_date") or ""),
            str(row.get("event_slug") or row.get("condition_id") or ""),
            str(row.get("captured_at_utc") or ""),
            str(row.get("icao") or "__UNKNOWN_STATION__").upper(),
            str(row.get("market_unit") or "C").upper(),
        )
        if all(key):
            grouped[key].append(row)
    if drop_first_group and grouped:
        # A bootstrap tail starts at an arbitrary byte. Even after discarding
        # its first partial JSON line, the first captured_at group can still be
        # an incomplete ladder. Never let that group establish a leader.
        first_key = next(iter(grouped))
        grouped.pop(first_key, None)
    snapshots = [ladder_snapshot(group) for group in grouped.values()]
    valid = [snapshot for snapshot in snapshots if snapshot is not None]
    return sorted(
        valid,
        key=lambda snapshot: (
            str(snapshot.get("captured_at_utc") or ""),
            str(snapshot.get("city") or ""),
            str(snapshot.get("event_slug") or ""),
        ),
    )


def latest_aviation_decisions(
    path: Path | None,
    tail_bytes: int = DEFAULT_AVIATION_TAIL_BYTES,
) -> dict[tuple[str, str, str], list[dict[str, Any]]]:
    """Read fifth-layer decisions without letting future observations leak in.

    The observer journal is append-only.  A decision is selected later only
    when it belongs to the same city, station and market date and was recorded
    no later than the order-book capture.  It can protect the *paper hold
    comparison*; it never opens an order or changes the live strategy.
    """
    if path is None or not path.exists():
        return {}
    decisions: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    try:
        size = path.stat().st_size
        start = max(0, size - max(0, tail_bytes))
        with path.open("rb") as stream:
            stream.seek(start)
            if start:
                # The first tail fragment belongs to an older partial line.
                stream.readline()
            for raw_line in stream:
                try:
                    row = json.loads(raw_line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if not isinstance(row, dict):
                    continue
                decision = row.get("decision")
                if not isinstance(decision, dict):
                    continue
                key = (
                    str(row.get("city") or ""),
                    str(row.get("icao") or ""),
                    str(row.get("local_date") or ""),
                )
                recorded = parse_time(row.get("recorded_at_utc"))
                if not all(key) or recorded is None:
                    continue
                decisions.setdefault(key, []).append({
                    "recorded_at_utc": row.get("recorded_at_utc"),
                    "source": "fifth_layer",
                    "signal": decision.get("verdict"),
                    "reason": decision.get("paper_management_advisory"),
                    "confidence": decision.get("confidence"),
                    "diagnostic_flags": decision.get("diagnostic_flags") or [],
                    "hard_blocks": decision.get("hard_blocks") or [],
                })
    except OSError:
        return {}
    for rows in decisions.values():
        rows.sort(key=lambda row: parse_time(row.get("recorded_at_utc")) or datetime.min.replace(tzinfo=timezone.utc))
    return decisions


def attach_aviation_decision(
    snapshot: dict[str, Any],
    decisions: dict[tuple[str, str, str], list[dict[str, Any]]],
) -> dict[str, Any]:
    key = (
        str(snapshot.get("city") or ""),
        str(snapshot.get("station") or ""),
        str(snapshot.get("market_date") or ""),
    )
    captured = parse_time(snapshot.get("captured_at_utc"))
    if captured is None:
        return snapshot
    candidates = decisions.get(key) or []
    decision = next(
        (
            candidate for candidate in reversed(candidates)
            if (decided := parse_time(candidate.get("recorded_at_utc"))) is not None
            and decided <= captured
        ),
        None,
    )
    if decision is None:
        return snapshot
    merged = dict(snapshot)
    # The embedded signal has priority only if it already comes from the same
    # fifth layer.  A forecast warning must remain a warning, not a closure of
    # the independent paper hold lane.
    existing = merged.get("management_signal")
    if not isinstance(existing, dict) or str(existing.get("source") or "").lower() != "fifth_layer":
        merged["management_signal"] = decision
    return merged


def important_weather_book_event(
    state: dict[str, Any],
    snapshot: dict[str, Any],
) -> dict[str, Any] | None:
    """Persist all adjacent books whenever material weather evidence changes."""
    facts = (
        snapshot.get("weather_facts")
        if isinstance(snapshot.get("weather_facts"), dict)
        else {}
    )
    management = (
        snapshot.get("management_signal")
        if isinstance(snapshot.get("management_signal"), dict)
        else {}
    )
    signature = (
        facts.get("current_temp_market_unit"),
        facts.get("observed_max_market_unit"),
        facts.get("day_state"),
        facts.get("temperature_phase"),
        facts.get("cloud_cover_category"),
        tuple(facts.get("phenomena") or []),
        management.get("signal"),
    )
    market_key = "|".join(
        str(snapshot.get(key) or "")
        for key in ("city", "market_date", "event_slug")
    )
    if not market_key.strip("|"):
        return None
    signatures = state.setdefault("weather_book_event_signatures", {})
    encoded = json.dumps(signature, ensure_ascii=False, sort_keys=True)
    if signatures.get(market_key) == encoded:
        return None
    signatures[market_key] = encoded
    return {
        "schema_version": "important_weather_ladder_event_v1",
        "event_type": "important_weather_book_snapshot",
        "captured_at_utc": snapshot.get("captured_at_utc"),
        "city": snapshot.get("city"),
        "station": snapshot.get("station"),
        "market_date": snapshot.get("market_date"),
        "event_slug": snapshot.get("event_slug"),
        "weather_facts": deepcopy(facts),
        "fifth_layer_advisory": deepcopy(management),
        "adjacent_books": deepcopy(snapshot.get("ladder") or []),
        "degree_ceiling_scenario": degree_ceiling_scenario(snapshot),
        "paper_only": True,
        "live_order_allowed": False,
    }


def update_open_positions(state: dict[str, Any], snapshot: dict[str, Any]) -> None:
    rows = {
        number(row.get("bucket")): row
        for row in snapshot.get("ladder") or []
        if isinstance(row, dict) and number(row.get("bucket")) is not None
    }
    tracked_positions = [
        *(state.get("positions") or []),
        *(state.get("comparison_positions") or []),
    ]
    for position in tracked_positions:
        if position.get("status") != "open":
            continue
        if position.get("city") != snapshot.get("city"):
            continue
        if position.get("market_date") != snapshot.get("market_date"):
            continue
        row = rows.get(number(position.get("bucket")))
        if row is None:
            continue
        # Early prospective positions were created before settlement_station
        # was persisted.  Backfill it only from a later ladder capture for the
        # exact same city and market date (the two checks above), never from a
        # neighbouring airport or a forecast source.
        observation_station = str(snapshot.get("station") or "").strip()
        if not position.get("settlement_station") and observation_station:
            position["settlement_station"] = observation_station
            position["settlement_station_provenance"] = (
                "same_city_date_ladder_snapshot_backfill"
            )
            position["settlement_station_backfilled_at_utc"] = str(
                snapshot.get("captured_at_utc") or ""
            )
        settlement_station = str(position.get("settlement_station") or "").strip()
        if settlement_station:
            exit_lanes = position.setdefault("exit_lanes", {})
            physical_lane = exit_lanes.get("physical_confirmation")
            if not isinstance(physical_lane, dict):
                physical_lane = {
                    "name": "physical_confirmation",
                    "status": "open",
                    "requires_physical_confirmation": True,
                    "requires_real_executable_bid": True,
                    "legacy_lane_backfilled": True,
                }
                exit_lanes["physical_confirmation"] = physical_lane
            physical_lane["settlement_station"] = settlement_station
        weather_facts = (
            snapshot.get("weather_facts")
            if isinstance(snapshot.get("weather_facts"), dict)
            else {}
        )
        observed_max = number(weather_facts.get("observed_max_market_unit"))
        position_bucket = number(position.get("bucket"))
        settlement_station_match = bool(
            position.get("settlement_station")
            and snapshot.get("station") == position.get("settlement_station")
        )
        weather_date_aligned = weather_facts.get("date_aligned") is True
        weather_fresh = weather_facts.get("fresh") is True
        position_physically_confirmed = bool(
            observed_max is not None
            and position_bucket is not None
            and observed_max >= position_bucket
            and settlement_station_match
            and weather_date_aligned
            and weather_fresh
        )
        update_exit_comparisons(
            position,
            {
                "best_bid": row.get("best_bid"),
                "best_ask": row.get("best_ask"),
                "bid_depth": row.get("bid_depth"),
                "ask_depth": row.get("ask_depth"),
                "bids": row.get("bids"),
                "asks": row.get("asks"),
            },
            str(snapshot.get("captured_at_utc") or ""),
            fee_rate=number(snapshot.get("fee_rate")) or 0.0,
            physical_confirmation={
                "confirmed": position_physically_confirmed,
                "settlement_station": position.get("settlement_station"),
                "observation_station": snapshot.get("station"),
                "settlement_station_match": settlement_station_match,
                "weather_date_aligned": weather_date_aligned,
                "weather_fresh": weather_fresh,
                "rejection_reasons": [
                    reason
                    for reason, accepted in (
                        ("wrong_observation_station", settlement_station_match),
                        ("weather_date_misaligned", weather_date_aligned),
                        ("stale_weather_snapshot", weather_fresh),
                    )
                    if not accepted
                ],
                "source": "weather_facts_captured_with_book",
            },
            management_signal=(
                snapshot.get("management_signal")
                if isinstance(snapshot.get("management_signal"), dict)
                else None
            ),
            weather_facts=weather_facts,
        )


def apply_official_settlements(state: dict[str, Any], cache_path: Path | None) -> int:
    if cache_path is None or not cache_path.exists():
        return 0
    payouts = token_settlements(cache_path.parent)
    closed = 0
    tracked_positions = [
        *(state.get("positions") or []),
        *(state.get("comparison_positions") or []),
    ]
    for position in tracked_positions:
        if position.get("status") != "open":
            continue
        settlement = payouts.get(str(position.get("token_id") or ""))
        if settlement is None:
            continue
        payout, closed_at = settlement
        if payout not in {0.0, 1.0} or not closed_at:
            continue
        settle_position_token(state, position, payout, str(closed_at))
        closed += 1
    return closed


def run(
    outputs: Path,
    source: Path | None = None,
    book_dirs: list[Path] | None = None,
    bootstrap_bytes: int = DEFAULT_BOOTSTRAP_BYTES,
    book_days: int = DEFAULT_BOOK_DAYS,
    fee_rate: float = 0.05,
    settlement_cache: Path | None = None,
    aviation_journal: Path | None = None,
    aviation_tail_bytes: int = DEFAULT_AVIATION_TAIL_BYTES,
    day_state: Path | None = None,
    hko_official_path: Path | None = None,
    compact_runtime_report: bool = False,
    max_book_rows_per_file: int = DEFAULT_MAX_BOOK_ROWS_PER_FILE,
    closeout_only: bool = False,
) -> dict[str, Any]:
    state_path = outputs / "flip_paper_contract_state.json"
    new_prospective_state = not state_path.exists()
    if not new_prospective_state:
        state = json.loads(state_path.read_text(encoding="utf-8"))
        compacted_events = compact_event_history(state)
        compact_state_weather(state)
        legacy_official_positions_reconciled = reconcile_legacy_official_positions(state)
    else:
        state = empty_state()
        compacted_events = 0
        legacy_official_positions_reconciled = 0
    aviation_decisions = latest_aviation_decisions(
        aviation_journal,
        aviation_tail_bytes,
    )
    day_states = load_day_states(day_state)
    hko_official = {}
    if hko_official_path is not None and hko_official_path.exists():
        try:
            payload = json.loads(hko_official_path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                hko_official = payload
        except (OSError, json.JSONDecodeError):
            hko_official = {}
    snapshot_batches = iter_snapshot_batches(
        state,
        source=source,
        book_dirs=book_dirs or [],
        book_days=book_days,
        bootstrap_bytes=bootstrap_bytes,
        max_book_rows_per_file=max_book_rows_per_file,
        bootstrap_live=new_prospective_state and source is None and bool(book_dirs),
    )

    # A live observer must never convert its bootstrap history into paper
    # positions. The first run consumes old rows only to establish the latest
    # leader and move every cursor to EOF. Prepared --source replays keep their
    # historical behaviour for deterministic tests.
    if new_prospective_state and source is None and book_dirs:
        latest_by_market: dict[str, dict[str, Any]] = {}
        for batch in snapshot_batches:
            for snapshot in batch:
                city = str(snapshot.get("city") or "").strip()
                market_date = str(snapshot.get("market_date") or "").strip()
                if city and market_date:
                    latest_by_market[f"{city}|{market_date}"] = snapshot
        for key, snapshot in latest_by_market.items():
            ladder = [
                row
                for row in snapshot.get("ladder") or []
                if isinstance(row, dict)
                and number(row.get("bucket")) is not None
                and number(row.get("probability")) is not None
            ]
            if ladder:
                current = max(
                    ladder,
                    key=lambda row: (
                        number(row.get("probability")) or 0.0,
                        -(number(row.get("bucket")) or 0.0),
                    ),
                )
                state.setdefault("leaders", {})[key] = number(current.get("bucket"))
        state["prospective_started_at_utc"] = datetime.now(timezone.utc).isoformat()
        state["bootstrap_contract"] = {
            "mode": "leaders_and_cursors_only",
            "historical_events_recorded": False,
            "historical_positions_created": False,
            "seeded_markets": len(latest_by_market),
        }
        snapshot_batches = iter(())

    new_events: list[dict[str, Any]] = []
    # Keep only the latest material snapshot per market in memory. A delayed
    # cursor can contain thousands of historical rows; retaining every full
    # ladder until the end of the run can exhaust the small VPS.
    weather_book_events: dict[str, dict[str, Any]] = {}
    weather_event_cutoff = datetime.now(timezone.utc) - timedelta(minutes=6)
    for batch in snapshot_batches:
        batch.sort(key=lambda row: (
            str(row.get("captured_at_utc") or ""),
            str(row.get("city") or ""),
            str(row.get("event_slug") or ""),
        ))
        for snapshot in batch:
            snapshot = attach_causal_weather_facts(snapshot, day_states, hko_official)
            snapshot = attach_aviation_decision(snapshot, aviation_decisions)
            snapshot_time = parse_time(snapshot.get("captured_at_utc"))
            fresh_for_weather_event = bool(
                snapshot_time is not None and snapshot_time >= weather_event_cutoff
            )
            snapshot["fee_rate"] = max(0.0, fee_rate)
            snapshot["fee_rate_source"] = "configured_fallback_unverified"
            if not closeout_only:
                new_events.extend(observe_snapshot(state, snapshot))
            update_open_positions(state, snapshot)
            weather_event = (
                important_weather_book_event(state, snapshot)
                if fresh_for_weather_event
                else None
            )
            if weather_event is not None:
                event_key = "|".join(
                    str(weather_event.get(key) or "")
                    for key in ("city", "market_date", "event_slug")
                )
                weather_book_events[event_key] = weather_event
        del batch
    demoted_unprofitable = demote_unprofitable_open_positions(state)
    official_closed = apply_official_settlements(state, settlement_cache)
    learning_path = outputs / "FLIP_PAPER_LEARNING_POSITIONS.json"
    learning_cards = merged_learning_positions(
        learning_path,
        [
            position
            for position in state.get("positions") or []
            if isinstance(position, dict)
        ],
    )
    archived_money = archive_inactive_money_positions(state)
    money_archive_batch = atomic_jsonl_batch(
        outputs / "flip_paper_money_archive",
        archived_money,
    )
    archived_comparisons = archive_inactive_comparison_positions(state)
    comparison_archive_batch = atomic_jsonl_batch(
        outputs / "flip_paper_comparison_archive",
        archived_comparisons,
    )
    compacted_active_comparisons = compact_active_comparison_positions(state)
    compacted_money_positions = compact_money_positions(state)
    compacted_events += compact_event_history(state)
    compacted_position_snapshots = compact_position_history(state)
    compacted_book_levels = compact_historical_order_books(state)
    payload = report(state, include_records=not compact_runtime_report)
    payload["input_contract"] = {
        "probability": (
            "YES midpoint bid/ask; labelled one-sided executable quote "
            "when only bid or ask exists"
        ),
        "depth": "sum of visible order-book level sizes, in shares",
        "weather_reason": "copied from weather_facts captured with the same book",
        "book_directories": [str(path) for path in book_dirs or []],
        "fee_rate": max(0.0, fee_rate),
        "fee_rate_status": "configured fallback; verify against the exact market fee schedule",
        "settlement_cache": str(settlement_cache) if settlement_cache else None,
        "aviation_journal": str(aviation_journal) if aviation_journal else None,
        "aviation_journal_tail_bytes": max(0, aviation_tail_bytes),
        "day_state": str(day_state) if day_state else None,
        "hko_official": str(hko_official_path) if hko_official_path else None,
        "weather_linkage": (
            "daily weather state must be dated for the market and no later than "
            "the order-book snapshot; otherwise the flip remains observation-only"
        ),
        "officially_closed_this_run": official_closed,
        "closeout_only": closeout_only,
        "legacy_official_positions_reconciled_this_run": (
            legacy_official_positions_reconciled
        ),
        "unprofitable_positions_demoted_this_run": demoted_unprofitable,
        "money_positions_archived_this_run": len(archived_money),
        "money_archive_batch": money_archive_batch,
        "runtime_events_compacted_this_run": compacted_events,
        "position_book_snapshots_compacted_this_run": compacted_position_snapshots,
        "historical_order_book_levels_compacted_this_run": compacted_book_levels,
        "comparison_positions_archived_this_run": len(archived_comparisons),
        "comparison_archive_batch": comparison_archive_batch,
        "active_comparison_cards_compacted_this_run": compacted_active_comparisons,
        "money_position_cards_compacted_this_run": compacted_money_positions,
    }
    payload["important_weather_book_events_this_run"] = len(weather_book_events)
    # The full state includes every raw market event and is intentionally large.
    # Export the compact position subset while it is already in memory so
    # learning reports never need to reload the multi-hundred-megabyte state.
    learning_positions = {
        "schema_version": "flip_paper_learning_positions_v1",
        "generated_at_utc": payload.get("generated_at_utc"),
        "paper_only": True,
        "positions": learning_cards,
    }
    atomic_json(learning_path, learning_positions)
    atomic_json(state_path, state)
    atomic_json(outputs / "FLIP_PAPER_CONTRACT_REPORT.json", payload)
    append_jsonl(outputs / "flip_paper_journal.jsonl", new_events)
    append_jsonl(
        outputs / "important_weather_ladder_events.jsonl",
        list(weather_book_events.values()),
    )
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument(
        "--source",
        type=Path,
        help="optional prepared snapshot JSONL, retained for replay/tests",
    )
    parser.add_argument(
        "--book-dir",
        action="append",
        type=Path,
        default=[],
        help="repeat for temperature_ladder_books and us_temperature_ladder_books",
    )
    parser.add_argument("--book-days", type=int, default=DEFAULT_BOOK_DAYS)
    parser.add_argument(
        "--max-book-rows-per-file",
        type=int,
        default=DEFAULT_MAX_BOOK_ROWS_PER_FILE,
        help="bounded rows per file; remaining rows are handled next run",
    )
    parser.add_argument("--bootstrap-bytes", type=int, default=DEFAULT_BOOTSTRAP_BYTES)
    parser.add_argument(
        "--fee-rate",
        type=float,
        default=0.05,
        help="conservative paper fee fallback; verify against exact market schedule",
    )
    parser.add_argument(
        "--settlement-cache",
        type=Path,
        help="canonical pair_market_settlement_cache.json",
    )
    parser.add_argument(
        "--aviation-journal",
        type=Path,
        help="fifth-layer journal; used only for the paper hold comparison",
    )
    parser.add_argument(
        "--aviation-tail-bytes",
        type=int,
        default=DEFAULT_AVIATION_TAIL_BYTES,
        help="bounded recent fifth-layer journal window for low-load linking",
    )
    parser.add_argument(
        "--day-state",
        type=Path,
        help="current fact-first daily weather state; linked causally to each book snapshot",
    )
    parser.add_argument(
        "--hko-official",
        type=Path,
        help="official HKO temperature snapshot; VHHH remains context only",
    )
    parser.add_argument(
        "--closeout-only",
        action="store_true",
        help=(
            "advance cursors and update/settle existing paper positions without "
            "creating new flip events, entries, or replacements"
        ),
    )
    args = parser.parse_args()
    if args.source is None and not args.book_dir:
        parser.error("at least one --source or --book-dir is required")
    payload = run(
        args.outputs,
        args.source,
        args.book_dir,
        max(0, args.bootstrap_bytes),
        max(1, args.book_days),
        max(0.0, args.fee_rate),
        args.settlement_cache,
        args.aviation_journal,
        max(0, args.aviation_tail_bytes),
        args.day_state,
        args.hko_official
        or (args.outputs / HKO_OFFICIAL_FILENAME),
        True,
        max(1, args.max_book_rows_per_file),
        args.closeout_only,
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
