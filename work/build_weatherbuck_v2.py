#!/usr/bin/env python3
"""WeatherBuck 2: paper-only comparison of a market-defined corridor.

The former single hotter-third-basket lane remains a legacy control.  New
research never calls it the default money choice: the market leader, its next
neighbour and the hotter third basket are saved as equal $1 paper lanes.  This
keeps every observation visible while measuring which basket actually wins.
"""

from __future__ import annotations

import argparse
import copy
import gc
import hashlib
import json
import math
import os
import sys
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from typing import Any

from build_weatherbuck2_city_passports import build as build_city_passports


OUT = Path("/opt/weather-hunt/new-chat/outputs")
SOURCE_FILENAME = "weatherbuck_market_first_state.json"
STATE_FILENAME = "weatherbuck_v2_state.json"
REPORT_FILENAME = "WEATHERBUCK_2.json"
JOURNAL_FILENAME = "weatherbuck_v2_journal.jsonl"
RUNTIME_OBSERVATION_ARCHIVE_DIR = "weatherbuck_v2_runtime_observation_archive"
SCHEMA_VERSION = "weatherbuck_v2_state_v1"
PAPER_STAKE_USD = 1.0
AVIATION_FILENAME = "aviation_weather_enrichment/latest.json"
DAY_STATE_FILENAME = "weather_day_state_full_shadow.json"
FIFTH_JOURNAL_FILENAME = "aviation_weather_enriched_v1/journal.jsonl"
PEAK_TIMING_FILENAME = "peak_timing_shadow_v2/state.json"
HKO_OFFICIAL_FILENAME = "hko_official_temperature_latest.json"
BOOK_DIRECTORIES = ("temperature_ladder_books", "us_temperature_ladder_books")
RUNTIME_STATE_MAPPING_FIELDS = frozenset({
    "cases", "dynamic_heating_cases", "observed_cases",
})
SOURCE_CASE_WORKING_KEYS = frozenset({
    "schema_version", "city", "station", "date", "opened_at_utc", "event_url",
    "market_corridor", "market_corridor_meta", "model_center_c", "model_spread_c",
    "latest_at_utc", "settlement_status", "settled_at_utc", "settlement_evidence",
    "settlement_truth_c", "settlement_token_prices",
})
SOURCE_LEG_WORKING_KEYS = frozenset({
    "rank", "bucket", "side", "condition_id", "token_id", "interval_low_c",
    "interval_high_c", "entry_avg_ask", "entry_bid", "entry_market_probability",
    "entry_model_probability", "entry_model_edge", "shares", "entry_taker_fee_usd",
    "entry_execution_passport", "entry_weather_snapshot", "entry_quote_at_utc",
    "status", "exit_reason", "latest_exit_execution", "peak_exit_execution",
    "latest_net_proceeds_usd",
})
BOOK_WORKING_KEYS = frozenset({
    "side", "outcome", "captured_at_utc", "icao", "station", "local_date",
    "token_id", "bucket_label", "bucket_c", "bucket_c_normalized",
    "bucket_interval_c", "market_unit", "asks_top", "bids_top", "best_bid",
    "best_ask", "spread", "bid_depth_usd", "ask_depth_usd",
})
# The operational calculation only uses changes over 30/60/90 minutes.  Keep
# two hours of five-minute derived snapshots in the runtime state.  This still
# covers the longest 90-minute calculation with a 30-minute safety margin. The raw
# weather and fifth-layer journals remain the durable observation archive, so
# this compacts duplicate cache data without hiding a signal or changing an
# entry rule.
WEATHER_TIMELINE_LIMIT = 24
# Rotation observations do not feed the 30/60/90-minute heating calculation;
# that calculation uses ``weather_timeline`` above.  Keep a small detailed
# tail plus lossless counters, while the canonical weather/book journals retain
# the raw observations.  This avoids multiplying three full book receipts by
# every watched case on each run.
ROTATION_OBSERVATION_LIMIT = 4
DYNAMIC_FEE_RATE = 0.05
DYNAMIC_BOOK_MAX_AGE_MINUTES = 7.5
EXIT_TARGETS = {
    "quick": 0.0,
    "profit_25": 0.25,
    "profit_75": 0.75,
}


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


class _StreamingJsonReader:
    """Small strict reader for one JSON value at a time."""

    def __init__(self, path: Path, *, chunk_size: int) -> None:
        self.path = path
        self.chunk_size = chunk_size
        self.handle = path.open("r", encoding="utf-8")
        self.buffer = ""
        self.position = 0
        self.eof = False
        self.decoder = json.JSONDecoder()

    def close(self) -> None:
        self.handle.close()

    def _compact(self) -> None:
        if self.position:
            self.buffer = self.buffer[self.position :]
            self.position = 0

    def _read_more(self) -> bool:
        self._compact()
        chunk = self.handle.read(self.chunk_size)
        if not chunk:
            self.eof = True
            return False
        self.buffer += chunk
        return True

    def skip_whitespace(self) -> None:
        while True:
            while self.position < len(self.buffer) and self.buffer[self.position].isspace():
                self.position += 1
            if self.position < len(self.buffer) or self.eof:
                return
            self._read_more()

    def peek(self) -> str | None:
        self.skip_whitespace()
        if self.position >= len(self.buffer):
            return None
        return self.buffer[self.position]

    def expect(self, token: str, *, context: str) -> None:
        if self.peek() != token:
            raise ValueError(f"expected {token!r} {context} in {self.path}")
        self.position += 1

    def value(self, *, context: str) -> Any:
        while True:
            self.skip_whitespace()
            try:
                value, end = self.decoder.raw_decode(self.buffer, self.position)
            except json.JSONDecodeError as exc:
                if self.eof or not self._read_more():
                    raise ValueError(f"invalid or truncated JSON {context} in {self.path}") from exc
                continue
            self.position = end
            return value

    def require_eof(self) -> None:
        self.skip_whitespace()
        if self.position < len(self.buffer):
            raise ValueError(f"trailing JSON data in {self.path}")
        if not self.eof:
            self._read_more()
            self.skip_whitespace()
        if self.position < len(self.buffer):
            raise ValueError(f"trailing JSON data in {self.path}")


def _iter_json_container_field(
    path: Path,
    field: str,
    *,
    mapping: bool,
    chunk_size: int = 64 * 1024,
):
    """Strictly stream one unique *top-level* JSON array/object field."""
    try:
        reader = _StreamingJsonReader(path, chunk_size=chunk_size)
    except OSError as exc:
        raise ValueError(f"unreadable JSON input {path}") from exc
    found = False
    try:
        reader.expect("{", context="at top level")
        first_top_level = True
        while True:
            token = reader.peek()
            if token == "}":
                reader.position += 1
                break
            if not first_top_level:
                reader.expect(",", context="between top-level fields")
                if reader.peek() == "}":
                    raise ValueError(f"trailing top-level comma in {path}")
            key = reader.value(context="top-level key")
            if not isinstance(key, str):
                raise ValueError(f"non-string top-level key in {path}")
            reader.expect(":", context=f"after top-level field {key!r}")
            if key != field:
                reader.value(context=f"for top-level field {key!r}")
                first_top_level = False
                continue
            if found:
                raise ValueError(f"duplicate top-level JSON field {field!r} in {path}")
            found = True
            opener, closer = ("{", "}") if mapping else ("[", "]")
            reader.expect(opener, context=f"for top-level field {field!r}")
            first_item = True
            while True:
                if reader.peek() == closer:
                    reader.position += 1
                    break
                if not first_item:
                    reader.expect(",", context=f"between items in {field!r}")
                    if reader.peek() == closer:
                        raise ValueError(f"trailing comma in top-level field {field!r} in {path}")
                if mapping:
                    item_key = reader.value(context=f"key in {field!r}")
                    if not isinstance(item_key, str):
                        raise ValueError(f"non-string key in {field!r} in {path}")
                    reader.expect(":", context=f"after key in {field!r}")
                    yield item_key, reader.value(context=f"value in {field!r}")
                else:
                    yield reader.value(context=f"item in {field!r}")
                first_item = False
            first_top_level = False
        if not found:
            raise ValueError(f"missing top-level JSON field {field!r} in {path}")
        reader.require_eof()
    finally:
        reader.close()


def iter_json_array_field(path: Path, field: str):
    yield from _iter_json_container_field(path, field, mapping=False)


def iter_json_mapping_field(path: Path, field: str):
    yield from _iter_json_container_field(path, field, mapping=True)


def _read_streaming_mapping(
    reader: _StreamingJsonReader,
    *,
    context: str,
) -> dict[str, Any]:
    """Decode one mapping entry at a time without retaining its source text."""
    reader.expect("{", context=context)
    result: dict[str, Any] = {}
    first_item = True
    while True:
        if reader.peek() == "}":
            reader.position += 1
            break
        if not first_item:
            reader.expect(",", context=f"between items in {context}")
            if reader.peek() == "}":
                raise ValueError(f"trailing comma in {context} in {reader.path}")
        item_key = reader.value(context=f"key in {context}")
        if not isinstance(item_key, str):
            raise ValueError(f"non-string key in {context} in {reader.path}")
        if item_key in result:
            raise ValueError(f"duplicate key {item_key!r} in {context} in {reader.path}")
        reader.expect(":", context=f"after key in {context}")
        result[item_key] = reader.value(context=f"value in {context}")
        first_item = False
    return result


def load_runtime_state_working_view(path: Path) -> dict[str, Any]:
    """Strictly stream the large prior state while preserving its exact shape.

    ``weatherbuck_v2_state.json`` is compact on disk but expands by hundreds of
    megabytes when ``Path.read_text`` and ``json.loads`` coexist with the final
    Python tree.  The three large top-level mappings are therefore decoded one
    member at a time.  This changes only the read path: the returned object is
    identical to a normal JSON decode and is compacted by the existing runtime
    policy before use.
    """
    if not path.exists():
        return {}
    try:
        reader = _StreamingJsonReader(path, chunk_size=64 * 1024)
    except OSError as exc:
        raise ValueError(f"unreadable WeatherBuck runtime state {path}") from exc
    result: dict[str, Any] = {}
    try:
        reader.expect("{", context="at runtime-state top level")
        first_top_level = True
        while True:
            if reader.peek() == "}":
                reader.position += 1
                break
            if not first_top_level:
                reader.expect(",", context="between runtime-state fields")
                if reader.peek() == "}":
                    raise ValueError(f"trailing top-level comma in {path}")
            key = reader.value(context="runtime-state top-level key")
            if not isinstance(key, str):
                raise ValueError(f"non-string runtime-state key in {path}")
            if key in result:
                raise ValueError(f"duplicate runtime-state field {key!r} in {path}")
            reader.expect(":", context=f"after runtime-state field {key!r}")
            if key in RUNTIME_STATE_MAPPING_FIELDS:
                result[key] = _read_streaming_mapping(
                    reader,
                    context=f"runtime-state field {key!r}",
                )
            else:
                result[key] = reader.value(
                    context=f"runtime-state field {key!r}"
                )
            first_top_level = False
        reader.require_eof()
    finally:
        reader.close()
    return result


def trace_memory(stage: str) -> None:
    """Emit opt-in Linux RSS/HWM diagnostics for memory-budget canaries."""
    if os.environ.get("WEATHERBUCK_MEMORY_TRACE") != "1":
        return
    try:
        values = {}
        for line in Path("/proc/self/status").read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition(":")
            if key in {"VmRSS", "VmHWM"}:
                values[key] = value.strip()
        print(
            json.dumps({"memory_stage": stage, **values}, sort_keys=True),
            file=sys.stderr,
            flush=True,
        )
    except OSError:
        return


def read_jsonl(
    path: Path,
    *,
    max_rows: int = 512,
    max_bytes: int = 8 * 1024 * 1024,
) -> list[dict[str, Any]]:
    """Read a bounded *byte* and row tail of a JSONL journal.

    Keeping only 512 rows was not enough by itself: the old version still
    walked and decoded every row in a growing fifth-layer journal before
    dropping the older ones.  That makes a five-minute paper calculation grow
    with archive size.  The weather index only needs the recent observations;
    case-level entry evidence is persisted in its own state.  Read the fresh
    tail directly and retain the same last-row semantics for callers.
    """
    if max_rows <= 0 or max_bytes <= 0:
        return []
    return read_jsonl_tail_bytes(path, max_bytes=max_bytes)[-max_rows:]


def read_jsonl_tail_bytes(path: Path, *, max_bytes: int = 8 * 1024 * 1024) -> list[dict[str, Any]]:
    """Read a bounded complete JSONL tail without scanning a large book archive."""
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            start = max(0, size - max_bytes)
            handle.seek(start)
            payload = handle.read()
    except OSError:
        return []
    if start:
        newline = payload.find(b"\n")
        payload = payload[newline + 1 :] if newline >= 0 else b""
    rows: list[dict[str, Any]] = []
    for raw in payload.splitlines():
        try:
            row = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    incoming = path.with_name(path.name + ".incoming")
    encoder = json.JSONEncoder(
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    )
    with incoming.open("w", encoding="utf-8") as handle:
        for chunk in encoder.iterencode(payload):
            handle.write(chunk)
        handle.write("\n")
    os.replace(incoming, path)


def compact_runtime_state(
    state: dict[str, Any],
    *,
    archived_observations: list[dict[str, Any]] | None = None,
) -> dict[str, int]:
    """Compact duplicated runtime cache while preserving trade evidence.

    Full raw weather observations live in their source journals.  WeatherBuck
    only needs a recent detailed window to calculate 30/60/90-minute changes.
    Entry passports, executions, replacements and settlements are never
    removed here.
    """
    removed = Counter()
    for group_name in ("cases", "dynamic_heating_cases"):
        group = state.get(group_name)
        if not isinstance(group, dict):
            continue
        for source_key, target in group.items():
            if not isinstance(target, dict):
                continue
            # Once the source market is officially settled, no future weather
            # observation can change this paper case.  Keep the last diagnostic
            # row for inspection and preserve the full raw chronology in the
            # canonical weather journals, but do not carry a 24-row live cache
            # forever.  Entry, exit and settlement receipts remain untouched.
            terminal_status = str(target.get("status") or "").upper()
            timeline_limit = (
                1 if terminal_status in {
                    "SETTLED", "SETTLEMENT_EVIDENCE_PENDING",
                }
                else WEATHER_TIMELINE_LIMIT
            )
            for timeline_name in (
                "weather_timeline",
                "fifth_layer_management_timeline",
            ):
                timeline = target.get(timeline_name)
                if not isinstance(timeline, list):
                    continue
                if len(timeline) > timeline_limit:
                    removed[timeline_name] += len(timeline) - timeline_limit
                    del timeline[:-timeline_limit]
            weather_timeline = target.get("weather_timeline")
            if isinstance(weather_timeline, list) and weather_timeline:
                if weather_signature(weather_timeline[-1]) == weather_signature(
                    target.get("latest_weather_snapshot") or {}
                ):
                    target["latest_weather_snapshot"] = weather_timeline[-1]
            fifth_timeline = target.get("fifth_layer_management_timeline")
            if isinstance(fifth_timeline, list) and fifth_timeline:
                target["latest_fifth_layer_management"] = fifth_timeline[-1]
            lane = target.get("dynamic_rotation_lane")
            if not isinstance(lane, dict):
                continue
            observations = lane.get("observations")
            if (
                isinstance(observations, list)
                and len(observations) > ROTATION_OBSERVATION_LIMIT
            ):
                archived = observations[:-ROTATION_OBSERVATION_LIMIT]
                summary = lane.setdefault("observation_history_summary", {})
                summary["observations"] = int(summary.get("observations") or 0) + len(
                    archived
                )
                reason_counts = Counter(summary.get("reasons") or {})
                scenario_counts = Counter(summary.get("scenarios") or {})
                attempted = int(summary.get("rotation_attempted") or 0)
                executed = int(summary.get("rotation_executed") or 0)
                for observation in archived:
                    if not isinstance(observation, dict):
                        continue
                    if archived_observations is not None:
                        archived_observations.append({
                            "group": group_name,
                            "source_case_key": source_key,
                            "observation": observation,
                        })
                    reason_counts[str(observation.get("reason") or "none")] += 1
                    scenario_counts[str(observation.get("scenario") or "unknown")] += 1
                    attempted += observation.get("rotation_attempted") is True
                    executed += observation.get("rotation_executed") is True
                summary.update({
                    "reasons": dict(sorted(reason_counts.items())),
                    "scenarios": dict(sorted(scenario_counts.items())),
                    "rotation_attempted": attempted,
                    "rotation_executed": executed,
                    "raw_weather_and_books_preserved_in_source_journals": True,
                    "full_derived_observations_archived_by_content_hash": (
                        archived_observations is not None
                    ),
                })
                removed["dynamic_rotation_observations"] += len(archived)
                del observations[:-ROTATION_OBSERVATION_LIMIT]

    observed_cases = state.get("observed_cases")
    if isinstance(observed_cases, dict):
        for source_key, target in observed_cases.items():
            if not isinstance(target, dict):
                continue
            legs = target.pop("entry_legs", None)
            if isinstance(legs, list):
                target["entry_legs_receipt"] = [
                    {
                        key: leg.get(key)
                        for key in (
                            "rank", "bucket", "token_id", "interval_low_c",
                            "interval_high_c", "entry_avg_ask", "entry_best_bid",
                        )
                    }
                    for leg in legs if isinstance(leg, dict)
                ]
                target["entry_legs_source_reference"] = {
                    "source_filename": SOURCE_FILENAME,
                    "source_case_key": source_key,
                    "full_source_observation_preserved": True,
                }
                removed["observed_case_full_entry_legs"] += len(legs)
    state["runtime_compaction"] = {
        "detailed_history_limit": WEATHER_TIMELINE_LIMIT,
        "settled_case_history_limit": 1,
        "rotation_observation_detail_limit": ROTATION_OBSERVATION_LIMIT,
        "raw_observations_preserved_in_source_journals": True,
        "entry_or_settlement_evidence_removed": False,
    }
    return dict(removed)


def atomic_text(path: Path, payload: str) -> None:
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(payload, encoding="utf-8")
    os.replace(incoming, path)


def archive_runtime_observations(
    outputs: Path,
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    """Persist pruned derived observations as one idempotent content batch."""
    if not records:
        return {"status": "nothing_to_archive", "records": 0, "batch_id": None}
    lines = [
        json.dumps(record, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        for record in records
    ]
    payload = "\n".join(lines) + "\n"
    batch_id = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    archive_dir = outputs / RUNTIME_OBSERVATION_ARCHIVE_DIR
    archive_dir.mkdir(parents=True, exist_ok=True)
    path = archive_dir / f"batch_{batch_id}.jsonl"
    status = "already_archived" if path.exists() else "archived"
    if not path.exists():
        atomic_text(path, payload)
    return {
        "status": status,
        "records": len(records),
        "batch_id": batch_id,
        "path": str(path),
        "bytes": path.stat().st_size,
    }


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def compact_source_leg(leg: dict[str, Any]) -> dict[str, Any]:
    """Project a market-first leg to the exact WeatherBuck consumer contract."""
    projected = {
        key: copy.deepcopy(leg.get(key))
        for key in SOURCE_LEG_WORKING_KEYS
        if key in leg
    }
    return projected


def compact_source_case(source_case: dict[str, Any]) -> dict[str, Any]:
    """Return a bounded case view while keeping all consumed receipts exact."""
    projected = {
        key: copy.deepcopy(source_case.get(key))
        for key in SOURCE_CASE_WORKING_KEYS
        if key in source_case
    }
    projected["legs"] = [
        compact_source_leg(leg)
        for leg in source_case.get("legs") or []
        if isinstance(leg, dict)
    ]
    leader_no = source_case.get("leader_no_control_leg")
    projected["leader_no_control_leg"] = (
        compact_source_leg(leader_no) if isinstance(leader_no, dict) else None
    )
    no_controls = source_case.get("no_control_legs_by_yes_token")
    projected["no_control_legs_by_yes_token"] = {
        str(token): compact_source_leg(leg)
        for token, leg in (no_controls or {}).items()
        if isinstance(leg, dict)
    }
    return projected


def load_source_working_view(path: Path) -> dict[str, Any]:
    """Stream and project source cases, rejecting duplicate case identities."""
    cases: dict[str, Any] = {}
    for source_key, source_case in iter_json_mapping_field(path, "cases"):
        if source_key in cases:
            raise ValueError(f"duplicate WeatherBuck source case {source_key!r}")
        if not isinstance(source_case, dict):
            raise ValueError(f"invalid WeatherBuck source case {source_key!r}")
        cases[source_key] = compact_source_case(source_case)
    return {
        "cases": cases,
        "working_view": {
            "schema_version": "weatherbuck_source_working_view_v1",
            "source_filename": SOURCE_FILENAME,
            "full_source_observations_preserved": True,
        },
    }


def leg_center(leg: dict[str, Any]) -> float | None:
    low = fnum(leg.get("interval_low_c"))
    high = fnum(leg.get("interval_high_c"))
    if low is not None and high is not None:
        return (low + high) / 2.0
    if low is not None:
        return low
    if high is not None:
        return high
    return None


def book_center_c(book: dict[str, Any]) -> float | None:
    """Return the physical Celsius centre carried by a ladder-book row."""
    interval = book.get("bucket_interval_c")
    if isinstance(interval, dict):
        low = fnum(interval.get("low"))
        high = fnum(interval.get("high"))
        if low is not None and high is not None:
            return (low + high) / 2.0
        if low is not None:
            return low
        if high is not None:
            return high
    normalized = fnum(book.get("bucket_c_normalized"))
    if normalized is not None:
        return normalized
    value = fnum(book.get("bucket_c"))
    if value is None:
        return None
    return (value - 32.0) * 5.0 / 9.0 if str(book.get("market_unit") or "C").upper() == "F" else value


def ranked_leg(case: dict[str, Any], rank: int) -> dict[str, Any] | None:
    for leg in case.get("legs", []):
        if int(fnum(leg.get("rank")) or 0) == rank:
            return leg
    return None


def classify_case(case: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    first = ranked_leg(case, 1)
    third = ranked_leg(case, 3)
    if first is None:
        return None, "missing_rank_1"
    if third is None:
        return None, "missing_rank_3"
    first_center = leg_center(first)
    third_center = leg_center(third)
    if first_center is None or third_center is None:
        return None, "open_ended_or_unknown_temperature_band"
    if third_center <= first_center:
        return None, "rank_3_not_hotter_than_rank_1"
    return third, "selected_hotter_rank_3"


def entry_total_cost(leg: dict[str, Any]) -> float:
    return PAPER_STAKE_USD + float(fnum(leg.get("entry_taker_fee_usd")) or 0.0)


def hold_result(source_case: dict[str, Any], leg: dict[str, Any]) -> float | None:
    if source_case.get("settlement_status") != "SETTLED":
        return None
    settlements = source_case.get("settlement_token_prices")
    if not isinstance(settlements, dict):
        return None
    settlement = fnum(settlements.get(str(leg.get("token_id"))))
    shares = fnum(leg.get("shares"))
    if settlement is None or shares is None:
        return None
    return shares * settlement - entry_total_cost(leg)


def price_band(price: float | None) -> str:
    if price is None:
        return "unknown"
    if price < 0.10:
        return "below_10c"
    if price < 0.20:
        return "10_to_20c"
    if price < 0.30:
        return "20_to_30c"
    return "30c_or_higher"


def control_baskets(source_case: dict[str, Any], selected_token: str) -> list[dict[str, Any]]:
    controls: list[dict[str, Any]] = []
    for leg in sorted(source_case.get("legs", []), key=lambda item: int(fnum(item.get("rank")) or 0)):
        controls.append({
            "rank": int(fnum(leg.get("rank")) or 0),
            "bucket": leg.get("bucket"),
            "token_id": str(leg.get("token_id") or ""),
            "temperature_center_c": leg_center(leg),
            "entry_avg_ask": fnum(leg.get("entry_avg_ask")),
            "entry_bid": fnum(leg.get("entry_bid")),
            "entry_market_probability": fnum(leg.get("entry_market_probability")),
            "entry_model_probability": fnum(leg.get("entry_model_probability")),
            "entry_model_edge": fnum(leg.get("entry_model_edge")),
            "shares": fnum(leg.get("shares")),
            "entry_taker_fee_usd": fnum(leg.get("entry_taker_fee_usd")),
            "entry_total_cost_usd": entry_total_cost(leg),
            "selected_by_weatherbuck_2": str(leg.get("token_id") or "") == selected_token,
        })
    return controls


def scaled_portfolio_leg(
    leg: dict[str, Any],
    stake_usd: float,
    *,
    role: str,
    complement_of_token_id: str | None = None,
) -> dict[str, Any]:
    scale = stake_usd / PAPER_STAKE_USD
    passport = copy.deepcopy(leg.get("entry_execution_passport") or {})
    shares = float(fnum(leg.get("shares")) or 0.0) * scale
    fee = float(fnum(leg.get("entry_taker_fee_usd")) or 0.0) * scale
    passport["requested_shares"] = shares
    passport["portfolio_stake_usd"] = stake_usd
    return {
        "role": role,
        "side": str(leg.get("side") or "YES").upper(),
        "rank": int(fnum(leg.get("rank")) or 0),
        "bucket": leg.get("bucket"),
        "condition_id": leg.get("condition_id"),
        "token_id": str(leg.get("token_id") or ""),
        "complement_of_token_id": complement_of_token_id,
        "temperature_center_c": leg_center(leg),
        "stake_usd": round(stake_usd, 8),
        "shares": round(shares, 8),
        "entry_avg_ask": fnum(leg.get("entry_avg_ask")),
        "entry_taker_fee_usd": round(fee, 8),
        "entry_total_cost_usd": round(stake_usd + fee, 8),
        "entry_execution_passport": passport,
        "entry_execution_proven": passport.get("fully_filled") is True,
    }


def make_portfolio(name: str, policy_ru: str, legs: list[dict[str, Any]]) -> dict[str, Any]:
    if not legs or any(not leg.get("entry_execution_proven") for leg in legs):
        return {
            "name": name,
            "policy_ru": policy_ru,
            "status": "ENTRY_UNAVAILABLE",
            "legs": legs,
            "paper_only": True,
        }
    return {
        "name": name,
        "policy_ru": policy_ru,
        "status": "OFFICIAL_PENDING",
        "paper_cash_usd": round(sum(float(leg["stake_usd"]) for leg in legs), 8),
        "entry_total_cost_usd": round(
            sum(float(leg["entry_total_cost_usd"]) for leg in legs),
            8,
        ),
        "legs": legs,
        "paper_only": True,
    }


def station_bias_context(
    source_cases: dict[str, Any],
    source_case: dict[str, Any],
) -> dict[str, Any]:
    station = str(source_case.get("station") or "")
    date = str(source_case.get("date") or "")
    errors: list[float] = []
    for candidate in source_cases.values():
        if str(candidate.get("station") or "") != station:
            continue
        if str(candidate.get("date") or "") >= date:
            continue
        if candidate.get("settlement_status") != "SETTLED":
            continue
        truth = fnum(candidate.get("settlement_truth_c"))
        center = fnum(candidate.get("model_center_c"))
        if truth is not None and center is not None:
            errors.append(truth - center)
    bias = float(median(errors)) if errors else 0.0
    return {
        "station": station,
        "strictly_prior_official_cases": len(errors),
        "median_model_error_c": round(bias, 6),
        "fallback_without_history": not errors,
        "cutoff_rule": "only official cases with market date before this case",
    }


def observed_current_ladder_portfolios(
    source_case: dict[str, Any],
    weather_snapshot: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Paper comparisons for the observed basket, its two warmer neighbours,
    and the NO complement of the observed basket.

    This is intentionally a measurement lane, not an entry gate.  A weather
    observation that is absent, outside the three captured baskets, or lacks
    a real NO book produces an explicit unavailable comparison instead of
    silently suppressing the underlying signal.
    """
    legs = sorted(
        (
            leg for leg in source_case.get("legs", [])
            if isinstance(leg, dict) and leg_center(leg) is not None
        ),
        key=lambda leg: float(leg_center(leg)),
    )
    observed = fnum(weather_snapshot.get("observed_max_c"))
    if observed is None:
        observed = fnum(weather_snapshot.get("current_temp_c"))
    anchor: dict[str, Any] = {
        "reference_temperature_c": observed,
        "reference_kind": (
            "observed_max_c" if fnum(weather_snapshot.get("observed_max_c")) is not None
            else "current_temp_c" if observed is not None else "missing"
        ),
        "mapping": "nearest_available_market_bucket_then_two_warmer_buckets",
        "entry_filter": False,
    }
    selected: list[dict[str, Any]] = []
    if observed is not None and legs:
        current_index = min(
            range(len(legs)),
            key=lambda index: abs(float(leg_center(legs[index])) - observed),
        )
        selected = legs[current_index : current_index + 3]
    roles = ("CURRENT", "PLUS_1", "PLUS_2")
    portfolios: dict[str, dict[str, Any]] = {}
    for index, role in enumerate(roles):
        leg = selected[index] if index < len(selected) else None
        portfolio = make_portfolio(
            f"observed_{role.lower()}_yes_exact",
            {
                "CURRENT": "Наблюдаемая текущая корзина на $1; контроль без запрета входов.",
                "PLUS_1": "Следующая более тёплая корзина на $1; контроль ошибки на один шаг.",
                "PLUS_2": "Вторая более тёплая корзина на $1; контроль позднего прогрева.",
            }[role],
            [scaled_portfolio_leg(leg, 1.0, role=role)] if leg is not None else [],
        )
        portfolio["observed_ladder_anchor"] = copy.deepcopy(anchor)
        portfolios[portfolio["name"]] = portfolio

    current_leg = selected[0] if selected else None
    no_by_yes = source_case.get("no_control_legs_by_yes_token")
    no_leg = (
        no_by_yes.get(str(current_leg.get("token_id") or ""))
        if isinstance(no_by_yes, dict) and current_leg is not None
        else None
    )
    # Older source records only preserved the leader complement.  It remains
    # valid when the observed basket is that same leader, but never otherwise.
    leader = ranked_leg(source_case, 1)
    if (
        no_leg is None
        and current_leg is not None
        and leader is not None
        and str(current_leg.get("token_id") or "") == str(leader.get("token_id") or "")
        and isinstance(source_case.get("leader_no_control_leg"), dict)
    ):
        no_leg = source_case["leader_no_control_leg"]
    current_no = make_portfolio(
        "observed_current_no_exact",
        "NO по наблюдаемой текущей корзине на $1; только при сохранённом исполнимом стакане.",
        (
            [
                scaled_portfolio_leg(
                    no_leg,
                    1.0,
                    role="CURRENT_NO",
                    complement_of_token_id=str(current_leg.get("token_id") or ""),
                )
            ]
            if isinstance(no_leg, dict) and current_leg is not None
            else []
        ),
    )
    current_no["observed_ladder_anchor"] = copy.deepcopy(anchor)
    portfolios[current_no["name"]] = current_no
    return portfolios


def entry_portfolios(
    source_case: dict[str, Any],
    selected: dict[str, Any],
    bias: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    legs = [leg for leg in source_case.get("legs", []) if isinstance(leg, dict)]
    selected_center = leg_center(selected)
    neighbours = [
        leg
        for leg in legs
        if str(leg.get("token_id") or "") != str(selected.get("token_id") or "")
        and leg_center(leg) is not None
    ]
    neighbour = (
        min(neighbours, key=lambda leg: abs(float(leg_center(leg)) - float(selected_center)))
        if neighbours and selected_center is not None
        else None
    )
    leader = ranked_leg(source_case, 1)
    second = ranked_leg(source_case, 2)
    leader_no = (
        source_case.get("leader_no_control_leg")
        if isinstance(source_case.get("leader_no_control_leg"), dict)
        else None
    )
    corrected_center = (
        float(fnum(source_case.get("model_center_c")) or 0.0)
        + float(fnum(bias.get("median_model_error_c")) or 0.0)
    )
    bias_leg = (
        min(
            (leg for leg in legs if leg_center(leg) is not None),
            key=lambda leg: abs(float(leg_center(leg)) - corrected_center),
        )
        if any(leg_center(leg) is not None for leg in legs)
        else None
    )
    model_center = fnum(source_case.get("model_center_c"))
    model_leg = (
        min(
            (leg for leg in legs if leg_center(leg) is not None),
            key=lambda leg: abs(float(leg_center(leg)) - float(model_center)),
        )
        if model_center is not None
        and any(leg_center(leg) is not None for leg in legs)
        else None
    )
    model_leg_center = leg_center(model_leg) if model_leg is not None else None
    lower_neighbour = (
        max(
            (
                leg
                for leg in legs
                if leg_center(leg) is not None
                and model_leg_center is not None
                and float(leg_center(leg)) < float(model_leg_center)
            ),
            key=lambda leg: float(leg_center(leg)),
            default=None,
        )
        if model_leg_center is not None
        else None
    )
    upper_neighbour = (
        min(
            (
                leg
                for leg in legs
                if leg_center(leg) is not None
                and model_leg_center is not None
                and float(leg_center(leg)) > float(model_leg_center)
            ),
            key=lambda leg: float(leg_center(leg)),
            default=None,
        )
        if model_leg_center is not None
        else None
    )

    exact = make_portfolio(
        "exact_hotter_rank_3",
        "Одна точная более горячая корзина на $1.",
        [scaled_portfolio_leg(selected, 1.0, role="hotter_exact")],
    )
    rank_1_exact = make_portfolio(
        "market_rank_1_exact",
        "Текущая первая рыночная корзина на $1; параллельная проверка, не приказ.",
        [scaled_portfolio_leg(leader, 1.0, role="market_rank_1")]
        if leader is not None
        else [],
    )
    rank_2_exact = make_portfolio(
        "market_rank_2_exact",
        "Вторая рыночная корзина на $1; параллельная проверка, не приказ.",
        [scaled_portfolio_leg(second, 1.0, role="market_rank_2")]
        if second is not None
        else [],
    )
    rank_3_exact = make_portfolio(
        "market_rank_3_exact",
        "Более горячая третья корзина на $1; параллельная проверка, не приказ.",
        [scaled_portfolio_leg(selected, 1.0, role="market_rank_3")],
    )
    adjacent = make_portfolio(
        "adjacent_split",
        "Две ближайшие соседние корзины по $0.50 для защиты от ошибки на один градус.",
        (
            [
                scaled_portfolio_leg(selected, 0.5, role="hotter_half"),
                scaled_portfolio_leg(neighbour, 0.5, role="adjacent_half"),
            ]
            if neighbour is not None
            else []
        ),
    )
    paired_legs = [scaled_portfolio_leg(selected, 0.5, role="hotter_yes_half")]
    if leader_no is not None and leader is not None:
        paired_legs.append(
            scaled_portfolio_leg(
                leader_no,
                0.5,
                role="leader_no_half",
                complement_of_token_id=str(leader.get("token_id") or ""),
            )
        )
    paired = make_portfolio(
        "leader_no_plus_hotter_yes",
        "Половина против текущего лидера и половина за более горячую корзину.",
        paired_legs if len(paired_legs) == 2 else [],
    )
    corrected = make_portfolio(
        "prior_bias_corrected_exact",
        "Одна точная корзина после поправки модели только по более ранним официальным исходам.",
        (
            [scaled_portfolio_leg(bias_leg, 1.0, role="prior_bias_corrected")]
            if bias_leg is not None
            else []
        ),
    )
    corrected["bias_context"] = copy.deepcopy(bias)
    corrected["corrected_model_center_c"] = round(corrected_center, 6)
    model_exact = make_portfolio(
        "model_most_probable_exact",
        "Точная наиболее вероятная корзина по центру модели на $1.",
        (
            [scaled_portfolio_leg(model_leg, 1.0, role="model_most_probable")]
            if model_leg is not None
            else []
        ),
    )
    cheap_upper = make_portfolio(
        "cheap_upper_exact",
        "Отдельная дешёвая верхняя корзина на $1.",
        [scaled_portfolio_leg(selected, 1.0, role="cheap_upper")],
    )
    lower_exact = make_portfolio(
        "lower_adjacent_exact",
        "Нижняя соседняя корзина относительно наиболее вероятной на $1.",
        (
            [scaled_portfolio_leg(lower_neighbour, 1.0, role="lower_adjacent")]
            if lower_neighbour is not None
            else []
        ),
    )
    upper_exact = make_portfolio(
        "upper_adjacent_exact",
        "Верхняя соседняя корзина относительно наиболее вероятной на $1.",
        (
            [scaled_portfolio_leg(upper_neighbour, 1.0, role="upper_adjacent")]
            if upper_neighbour is not None
            else []
        ),
    )
    portfolios = {
        rank_1_exact["name"]: rank_1_exact,
        rank_2_exact["name"]: rank_2_exact,
        rank_3_exact["name"]: rank_3_exact,
        exact["name"]: exact,
        adjacent["name"]: adjacent,
        paired["name"]: paired,
        corrected["name"]: corrected,
        model_exact["name"]: model_exact,
        cheap_upper["name"]: cheap_upper,
        lower_exact["name"]: lower_exact,
        upper_exact["name"]: upper_exact,
    }
    entry_weather = (
        selected.get("entry_weather_snapshot")
        if isinstance(selected.get("entry_weather_snapshot"), dict)
        else {}
    )
    portfolios.update(observed_current_ladder_portfolios(source_case, entry_weather))
    return portfolios


def settle_entry_portfolios(target: dict[str, Any]) -> None:
    settlements = (
        target.get("settlement_token_prices")
        if isinstance(target.get("settlement_token_prices"), dict)
        else {}
    )
    for portfolio in (target.get("entry_portfolios") or {}).values():
        if portfolio.get("status") == "ENTRY_UNAVAILABLE":
            continue
        payout = 0.0
        complete = True
        for leg in portfolio.get("legs", []):
            complement = str(leg.get("complement_of_token_id") or "")
            if complement:
                yes_settlement = fnum(settlements.get(complement))
                settlement = None if yes_settlement is None else 1.0 - yes_settlement
            else:
                settlement = fnum(settlements.get(str(leg.get("token_id") or "")))
            shares = fnum(leg.get("shares"))
            if settlement is None or shares is None:
                complete = False
                break
            leg["settlement_price"] = settlement
            payout += shares * settlement
        if not complete:
            portfolio["status"] = "SETTLEMENT_MISSING"
            continue
        pnl = payout - float(portfolio.get("entry_total_cost_usd") or 0.0)
        portfolio.update({
            "status": "SETTLED",
            "official_payout_usd": round(payout, 8),
            "hold_pnl_after_costs_usd": round(pnl, 8),
            "settled_at_utc": target.get("settled_at_utc"),
        })


def weather_label(snapshot: dict[str, Any]) -> str:
    if not snapshot or snapshot.get("date_aligned") is not True:
        return "not_date_aligned"
    state = str(snapshot.get("day_state") or "").upper()
    remaining = fnum(snapshot.get("remaining_gain_c"))
    if state in {"ACCELERATING", "BUILDING"} and (remaining is None or remaining >= 0.5):
        return "heating_supported"
    if state in {"PEAK_LOCKED", "COOLING"}:
        return "heating_opposed"
    if remaining is not None and remaining >= 0.5:
        return "heating_possible"
    return "uncertain"


def entry_evidence_mode(snapshot: dict[str, Any]) -> str:
    """Label evidence without suppressing an observation or paper lane.

    A forecast made before the market's local date has no physical weather for
    that date yet.  It must not be mixed with an intraday aviation/synoptic
    decision when we analyse results.
    """
    if (
        snapshot.get("date_aligned") is True
        and snapshot.get("fresh") is not False
        and fnum(snapshot.get("current_temp_c")) is not None
    ):
        return "INTRADAY_SYNOPTIC"
    return "FORECAST_OR_WEATHER_MISSING"


def current_weather_snapshot(
    aviation: dict[str, Any],
    day_state: dict[str, Any],
    station: str,
    market_date: str,
    *,
    captured_at_utc: str,
    hko_official: dict[str, Any] | None = None,
) -> dict[str, Any]:
    aviation_rows = aviation.get("rows") if isinstance(aviation.get("rows"), dict) else {}
    aviation_row = aviation_rows.get(station) if isinstance(aviation_rows.get(station), dict) else {}
    fields = aviation_row.get("fields") if isinstance(aviation_row.get("fields"), dict) else {}
    city_state = day_state.get(station) if isinstance(day_state.get(station), dict) else {}
    info = (
        city_state.get("last_day_state_info")
        if isinstance(city_state.get("last_day_state_info"), dict)
        else {}
    )
    qc = (
        city_state.get("last_source_qc_info")
        if isinstance(city_state.get("last_source_qc_info"), dict)
        else {}
    )
    last_metar = (
        city_state.get("last_good_metar")
        if isinstance(city_state.get("last_good_metar"), dict)
        else {}
    )
    date_aligned = str(city_state.get("date") or "") == market_date
    snapshot = {
        "captured_at_utc": captured_at_utc,
        "market_date": market_date,
        "station": station,
        "date_aligned": date_aligned,
        "day_state": info.get("state"),
        "temperature_phase": info.get("temperature_phase"),
        "hours_to_peak": fnum(info.get("hours_to_peak")),
        "remaining_gain_c": fnum(info.get("remaining_gain")),
        "current_temp_c": fnum(fields.get("current_temp_c"))
        if fields.get("current_temp_c") is not None
        else fnum(last_metar.get("temp_c")),
        "observed_max_c": fnum(city_state.get("day_max")),
        "cloud_cover_category": fields.get("cloud_cover_category")
        or last_metar.get("cloud_cover_category"),
        "cloud_cover_pct": fnum(fields.get("cloud_cover_pct")),
        "low_cloud_pct": fnum(fields.get("low_cloud_pct")),
        "shortwave_wm2": fnum(fields.get("shortwave_wm2")),
        "humidity_pct": fnum(fields.get("humidity_pct")),
        "dew_point_c": fnum(fields.get("dew_point_c")),
        "wind_speed_kt": fnum(fields.get("wind_speed_kt"))
        if fields.get("wind_speed_kt") is not None
        else fnum(last_metar.get("wind_kt")),
        "wind_gust_kt": fnum(fields.get("wind_gust_kt")),
        "precip_mm_h": fnum(fields.get("precip_mm_h")),
        "cape_jkg": fnum(fields.get("cape_jkg")),
        "t850_c": fnum(fields.get("t850_c")),
        "aviation_quality_grade": aviation_row.get("quality_grade"),
        "aviation_quality_reasons": copy.deepcopy(aviation_row.get("quality_reasons") or []),
        "source_quality_grade": qc.get("source_quality_grade"),
        "source_conflict_flags": copy.deepcopy(qc.get("source_conflict_flags") or []),
        "stale_flags": copy.deepcopy(qc.get("stale_flags") or []),
        "observation_age_minutes": fnum(fields.get("observation_age_minutes")),
        "physics_age_minutes": fnum(fields.get("physics_age_minutes")),
        "source_cutoff_utc": aviation_row.get("source_cutoff_utc"),
    }
    if station.upper() == "HKO":
        # Hong Kong is not an airport-METAR settlement contract.  HKO
        # Regional Weather is the only operational temperature/max source;
        # VHHH remains useful aviation context but must never leak into the
        # market bucket, physical pass or a paper replacement decision.
        official = hko_official if isinstance(hko_official, dict) else {}
        official_date = str(official.get("date") or "")
        live_status = str(official.get("live_source_status") or "live_source_missing")
        official_aligned = official_date == market_date
        official_fresh = bool(
            official_aligned
            and live_status == "live_provisional_available"
            and fnum(official.get("hko_current_temp_c")) is not None
        )
        hko_current = fnum(official.get("hko_current_temp_c"))
        hko_running_max = fnum(official.get("hko_running_daily_max_c"))
        vhhh_current = fnum(official.get("vhhh_current_temp_c"))
        vhhh_running_max = fnum(official.get("vhhh_running_daily_max_c"))
        snapshot.update({
            "date_aligned": official_aligned,
            "fresh": official_fresh,
            "current_temp_c": hko_current if official_fresh else None,
            "observed_max_c": hko_running_max if official_aligned else None,
            "hko_current_temp_c": hko_current,
            "hko_running_daily_max_c": hko_running_max,
            "hko_final_daily_max_c": fnum(official.get("hko_final_daily_max_c")),
            "vhhh_current_temp_c": vhhh_current,
            "vhhh_running_daily_max_c": vhhh_running_max,
            "hko_vhhh_delta_c": fnum(official.get("hko_vhhh_delta_c")),
            "market_station": "HKO",
            "physical_pass_station": "HKO",
            "settlement_station": "HKO",
            "nearby_aviation_reference": "VHHH",
            "bucket_rule": "one_decimal_floor",
            "weather_decision_source": "HKO Regional Weather",
            "live_source_status": live_status,
            "final_source_status": official.get("final_source_status"),
            "source_missing": (
                not bool(official) or live_status == "live_source_missing"
            ),
            "observation_age_minutes": fnum(official.get("age_minutes")),
            "source_cutoff_utc": official.get("observed_at_utc"),
            "source_roles": {
                "HKO": "temperature_max_and_settlement",
                "VHHH": "aviation_context_only_no_decision_influence",
            },
            "vhhh_decision_influence": False,
        })
    snapshot["heating_diagnostic"] = weather_label(snapshot)
    snapshot["non_blocking"] = True
    return snapshot


def weather_signature(snapshot: dict[str, Any]) -> tuple[Any, ...]:
    return (
        snapshot.get("date_aligned"),
        snapshot.get("day_state"),
        snapshot.get("current_temp_c"),
        snapshot.get("observed_max_c"),
        snapshot.get("remaining_gain_c"),
        snapshot.get("cloud_cover_category"),
        snapshot.get("shortwave_wm2"),
        snapshot.get("heating_diagnostic"),
        tuple(snapshot.get("source_conflict_flags") or []),
    )


def peak_timing_index(payload: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    result: dict[tuple[str, str], dict[str, Any]] = {}
    for row in payload.get("rows", []):
        if not isinstance(row, dict):
            continue
        station = str(row.get("station") or "").upper()
        market_date = str(row.get("local_date") or "")
        if station and market_date:
            result[(station, market_date)] = row
    return result


def _temperature_before(
    timeline: list[dict[str, Any]],
    cutoff: datetime,
) -> tuple[float | None, datetime | None]:
    selected_temp: float | None = None
    selected_at: datetime | None = None
    for row in timeline:
        captured = parse_time(row.get("captured_at_utc"))
        temp = fnum(row.get("current_temp_c"))
        if captured is None or temp is None or captured > cutoff:
            continue
        if selected_at is None or captured > selected_at:
            selected_temp = temp
            selected_at = captured
    return selected_temp, selected_at


def _clouds_allow_heating(snapshot: dict[str, Any]) -> bool:
    category = str(snapshot.get("cloud_cover_category") or "").upper()
    cloud_pct = fnum(snapshot.get("cloud_cover_pct"))
    return (
        category in {"CLR", "SKC", "CAVOK", "FEW", "CLEAR"}
        or (cloud_pct is not None and cloud_pct <= 30.0)
    )


def dynamic_heating_diagnostic(
    timeline: list[dict[str, Any]],
    peak_timing: dict[str, Any] | None,
) -> dict[str, Any]:
    """Measure fast heating without changing or filtering the original entry."""
    latest = timeline[-1] if timeline else {}
    latest_at = parse_time(latest.get("captured_at_utc"))
    latest_temp = fnum(latest.get("current_temp_c"))
    rates: dict[str, float | None] = {}
    observations: dict[str, Any] = {}
    for minutes in (30, 60, 90):
        older_temp = older_at = None
        if latest_at is not None:
            older_temp, older_at = _temperature_before(
                timeline,
                latest_at - timedelta(minutes=minutes),
            )
        elapsed = (
            (latest_at - older_at).total_seconds() / 3600.0
            if latest_at is not None and older_at is not None
            else None
        )
        rate = (
            (latest_temp - older_temp) / elapsed
            if latest_temp is not None
            and older_temp is not None
            and elapsed is not None
            and elapsed > 0
            else None
        )
        rates[f"rate_{minutes}m_c_per_hour"] = round(rate, 4) if rate is not None else None
        observations[f"temperature_{minutes}m_ago_c"] = older_temp
        observations[f"temperature_{minutes}m_reference_at_utc"] = (
            older_at.isoformat() if older_at is not None else None
        )

    def previous_value(key: str, minutes: int = 30) -> float | None:
        if latest_at is None:
            return None
        for row in reversed(timeline[:-1]):
            captured = parse_time(row.get("captured_at_utc"))
            value = fnum(row.get(key))
            if captured is None or value is None:
                continue
            if captured <= latest_at - timedelta(minutes=minutes):
                return value
        return None

    precip = fnum(latest.get("precip_mm_h"))
    no_rain = precip is None or precip <= 0.1
    clear = _clouds_allow_heating(latest)
    rate_60 = rates["rate_60m_c_per_hour"]
    rate_30 = rates["rate_30m_c_per_hour"]
    rapid_clear_heating = bool(
        latest.get("date_aligned") is True
        and clear
        and no_rain
        and rate_60 is not None
        and rate_60 >= 2.0
    )
    timing = peak_timing if isinstance(peak_timing, dict) else {}
    minutes_to_peak = (
        timing.get("minutes_to_peak")
        if isinstance(timing.get("minutes_to_peak"), dict)
        else {}
    )
    p50 = fnum(minutes_to_peak.get("p50"))
    p90 = fnum(minutes_to_peak.get("p90"))
    hours_remaining = (
        max(0.0, p90 / 60.0)
        if p90 is not None
        else max(0.0, fnum(latest.get("hours_to_peak")) or 0.0)
    )
    projected_extra = (
        min(2.0, max(0.0, float(rate_60) * hours_remaining))
        if rate_60 is not None
        else 0.0
    )
    cloud_now = fnum(latest.get("cloud_cover_pct"))
    cloud_before = previous_value("cloud_cover_pct")
    cloud_drop = (
        cloud_now - cloud_before
        if cloud_now is not None and cloud_before is not None
        else None
    )
    radiation_change = fnum(latest.get("shortwave_change_30m_wm2"))
    prior_precip = previous_value("precip_mm_h")
    phenomena = " ".join(
        str(value or "")
        for value in (
            latest.get("phenomena"),
            latest.get("weather_code"),
            latest.get("present_weather"),
        )
    ).upper()
    storm_text = any(token in phenomena for token in ("TS", "SHRA", "RA", "CB", "TCU"))
    scenarios: list[dict[str, Any]] = [{
        "name": "RESIDUAL_HEATING",
        "evidence": {
            "rate_30m_c_per_hour": rate_30,
            "rate_60m_c_per_hour": rate_60,
            "minutes_to_peak_p50": p50,
            "minutes_to_peak_p90": p90,
            "current_temp_c": latest_temp,
            "observed_max_c": fnum(latest.get("observed_max_c")),
        },
    }]
    clearing = bool(
        clear
        and rate_30 is not None
        and rate_30 >= 0.5
        and (
            cloud_drop is not None and cloud_drop <= -20.0
            or radiation_change is not None and radiation_change >= 40.0
            or bool(latest.get("post_cloud_clearing_reheat"))
        )
    )
    cooling = bool(
        (not no_rain or storm_text or bool(latest.get("convective_outflow")))
        and rate_30 is not None
        and rate_30 <= -0.5
    )
    post_rain_reheat = bool(
        prior_precip is not None
        and prior_precip > 0.1
        and no_rain
        and rate_30 is not None
        and rate_30 >= 0.5
        and (clear or (radiation_change is not None and radiation_change >= 20.0))
    )
    marine_breeze = bool(
        latest.get("sea_breeze_candidate")
        or latest.get("lake_breeze_candidate")
        or latest.get("coastal_marine_heating_cap")
    )
    if clearing:
        scenarios.append({
            "name": "CLOUD_CLEARING",
            "evidence": {
                "cloud_change_30m_pct": cloud_drop,
                "shortwave_change_30m_wm2": radiation_change,
                "rate_30m_c_per_hour": rate_30,
            },
        })
    if cooling:
        scenarios.append({
            "name": "COOLING_OUTFLOW_OR_RAIN",
            "evidence": {
                "precip_mm_h": precip,
                "phenomena": phenomena,
                "rate_30m_c_per_hour": rate_30,
            },
        })
    if post_rain_reheat:
        scenarios.append({
            "name": "POST_RAIN_REHEAT",
            "evidence": {
                "prior_precip_mm_h": prior_precip,
                "shortwave_change_30m_wm2": radiation_change,
                "rate_30m_c_per_hour": rate_30,
            },
        })
    if marine_breeze:
        scenarios.append({
            "name": "MARINE_BREEZE",
            "evidence": {
                "sea_breeze_candidate": latest.get("sea_breeze_candidate"),
                "lake_breeze_candidate": latest.get("lake_breeze_candidate"),
                "coastal_marine_heating_cap": latest.get("coastal_marine_heating_cap"),
            },
        })
    shadow_reassessment = (
        "REVIEW_CURRENT_AND_HIGHER_BASKETS"
        if clearing or post_rain_reheat
        else "REVIEW_LOWER_BASKET"
        if cooling or marine_breeze
        else "WATCH_WITHOUT_REPLACEMENT_VIEW"
    )
    return {
        "captured_at_utc": latest.get("captured_at_utc"),
        "rates": rates,
        "references": observations,
        "clear_or_low_cloud": clear,
        "no_active_rain": no_rain,
        "rapid_clear_heating": rapid_clear_heating,
        "scenario": (
            "CLEAR_NO_RAIN_MAX_RISING_AT_LEAST_2C_PER_HOUR"
            if rapid_clear_heating
            else "NO_RAPID_CLEAR_HEATING_CONFIRMATION"
        ),
        "minutes_to_peak_p50": p50,
        "minutes_to_peak_p90": p90,
        "hours_remaining_conservative": round(hours_remaining, 4),
        "projected_additional_heating_c_capped": round(projected_extra, 4),
        "residual_heating_shadow": {
            "p50_additional_heating_c": (
                None if rate_60 is None or p50 is None
                else round(min(2.0, max(0.0, float(rate_60) * p50 / 60.0)), 4)
            ),
            "p90_additional_heating_c": round(projected_extra, 4),
            "method": "observed_60m_rate_x_remaining_time_capped_at_2c",
            "not_calibrated_for_live_trading": True,
        },
        "intraday_scenarios": scenarios,
        "shadow_reassessment": shadow_reassessment,
        "advisory_only": True,
        "non_blocking": True,
        "entry_filter": False,
        "live_order_allowed": False,
    }


def compact_book_row(row: dict[str, Any]) -> dict[str, Any]:
    """Keep only identity, bucket, probability and executable book evidence."""
    projected = {
        key: copy.deepcopy(row.get(key))
        for key in BOOK_WORKING_KEYS
        if key in row
    }
    exact_probability = (
        (row.get("model_features") or {}).get("exact_bucket_probability")
        if isinstance(row.get("model_features"), dict)
        else None
    )
    projected["model_features"] = {
        "exact_bucket_probability": copy.deepcopy(exact_probability)
    }
    return projected


def merge_latest_book_index(
    result: dict[tuple[str, str, str], dict[str, Any]],
    rows,
    *,
    cutoff: datetime,
) -> None:
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("side") or row.get("outcome") or "YES").upper() != "YES":
            continue
        captured = parse_time(row.get("captured_at_utc"))
        if captured is None or captured > cutoff:
            continue
        key = (
            str(row.get("icao") or row.get("station") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("token_id") or ""),
        )
        if not all(key):
            continue
        previous = result.get(key)
        if previous is None or str(row.get("captured_at_utc") or "") > str(
            previous.get("captured_at_utc") or ""
        ):
            result[key] = compact_book_row(row)


def latest_book_index(
    rows: list[dict[str, Any]],
    *,
    cutoff: datetime,
) -> dict[tuple[str, str, str], dict[str, Any]]:
    result: dict[tuple[str, str, str], dict[str, Any]] = {}
    merge_latest_book_index(result, rows, cutoff=cutoff)
    return result


def load_compact_book_index(
    outputs: Path,
    *,
    cutoff: datetime,
) -> dict[tuple[str, str, str], dict[str, Any]]:
    """Stream each latest book generation and discard full weather payloads."""
    result: dict[tuple[str, str, str], dict[str, Any]] = {}
    for directory in BOOK_DIRECTORIES:
        latest_path = outputs / directory / "latest.json"
        if latest_path.exists():
            merge_latest_book_index(
                result,
                iter_json_array_field(latest_path, "rows"),
                cutoff=cutoff,
            )
            gc.collect()
            continue
        book_paths = sorted((outputs / directory).glob("books_*.jsonl"))[-2:]
        for book_path in book_paths:
            merge_latest_book_index(
                result,
                read_jsonl_tail_bytes(book_path),
                cutoff=cutoff,
            )
            gc.collect()
    return result


def _sequential_sell(levels: Any, shares: float) -> dict[str, Any]:
    requested = max(0.0, shares)
    remaining = requested
    gross = 0.0
    used: list[dict[str, float]] = []
    for level in sorted(
        (item for item in levels if isinstance(item, dict)),
        key=lambda item: fnum(item.get("price")) or -1.0,
        reverse=True,
    ):
        price = fnum(level.get("price"))
        size = fnum(level.get("size"))
        if price is None or size is None or price <= 0 or size <= 0:
            continue
        filled = min(size, remaining)
        gross += filled * price
        remaining -= filled
        used.append({"price": price, "shares": round(filled, 8)})
        if remaining <= 1e-9:
            break
    fee = gross * DYNAMIC_FEE_RATE
    result = {
        "executable": remaining <= 1e-9 and requested > 0.0,
        "partial_fill": remaining > 1e-9 and gross > 0.0,
        "requested_shares": round(requested, 8),
        "filled_shares": round(requested - remaining, 8),
        "unfilled_shares": round(max(0.0, remaining), 8),
        "gross_proceeds_usd": round(gross, 8),
        "fee_usd": round(fee, 8),
        "net_proceeds_usd": round(gross - fee, 8),
        "levels_used": used,
    }
    if not result["executable"]:
        result["reason"] = "insufficient_visible_bid_depth"
    return result


def _sequential_buy(levels: Any, available_cash: float) -> dict[str, Any]:
    available_cash = max(0.0, available_cash)
    trade_cash = available_cash / (1.0 + DYNAMIC_FEE_RATE)
    remaining = trade_cash
    shares = 0.0
    used: list[dict[str, float]] = []
    for level in sorted(
        (item for item in levels if isinstance(item, dict)),
        key=lambda item: fnum(item.get("price")) or 2.0,
    ):
        price = fnum(level.get("price"))
        size = fnum(level.get("size"))
        if price is None or size is None or price <= 0 or size <= 0:
            continue
        filled = min(size, remaining / price)
        shares += filled
        remaining -= filled * price
        used.append({"price": price, "shares": round(filled, 8)})
        if remaining <= 1e-9:
            break
    spent = trade_cash - remaining
    fee = spent * DYNAMIC_FEE_RATE
    result = {
        "executable": remaining <= 1e-9 and shares > 0,
        "partial_fill": remaining > 1e-9 and shares > 0,
        "shares": round(shares, 8),
        "average_ask": round(spent / shares, 8) if shares > 0 else None,
        "cash_spent_usd": round(spent, 8),
        "fee_usd": round(fee, 8),
        "total_cost_usd": round(spent + fee, 8),
        "available_cash_usd": round(available_cash, 8),
        "unspent_cash_usd": round(remaining * (1.0 + DYNAMIC_FEE_RATE), 8),
        "levels_used": used,
    }
    if not result["executable"]:
        result["reason"] = "insufficient_visible_ask_depth"
    return result


def _book_fresh(book: dict[str, Any], now: datetime) -> bool:
    captured = parse_time(book.get("captured_at_utc"))
    return bool(
        captured is not None
        and 0 <= (now - captured).total_seconds() / 60.0 <= DYNAMIC_BOOK_MAX_AGE_MINUTES
    )


def fifth_layer_index(
    rows: list[dict[str, Any]],
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    index: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        station = str(row.get("icao") or "").upper()
        market_date = str(row.get("local_date") or "")
        recorded_at = parse_time(row.get("recorded_at_utc"))
        snapshot = (
            row.get("weather_snapshot")
            if isinstance(row.get("weather_snapshot"), dict)
            else {}
        )
        source_cutoff = parse_time(
            row.get("source_cutoff_utc")
            or snapshot.get("source_cutoff_utc")
        )
        if not station or not market_date or recorded_at is None:
            continue
        # Nested weather evidence is read-only here.  A shallow envelope is
        # enough for the two parsed timestamps and avoids duplicating the
        # bounded journal tail in memory.
        normalized = dict(row)
        normalized["_recorded_at"] = recorded_at
        normalized["_source_cutoff"] = source_cutoff
        index[(station, market_date)].append(normalized)
    for values in index.values():
        values.sort(key=lambda row: row["_recorded_at"])
    return index


def latest_fifth_layer_before(
    index: dict[tuple[str, str], list[dict[str, Any]]],
    station: str,
    market_date: str,
    cutoff: datetime,
) -> dict[str, Any] | None:
    selected: dict[str, Any] | None = None
    for row in index.get((station.upper(), market_date), []):
        if row["_recorded_at"] > cutoff:
            break
        source_cutoff = row.get("_source_cutoff")
        if source_cutoff is not None and source_cutoff > cutoff:
            continue
        selected = row
    return selected


def fifth_layer_management_observation(
    row: dict[str, Any] | None,
) -> dict[str, Any]:
    if not row:
        return {
            "status": "missing_before_cutoff",
            "advisory_only": True,
            "close_permission": False,
            "decision_influence": False,
        }
    decision = row.get("decision") if isinstance(row.get("decision"), dict) else {}
    snapshot = (
        row.get("weather_snapshot")
        if isinstance(row.get("weather_snapshot"), dict)
        else {}
    )
    advisory = str(decision.get("paper_management_advisory") or "")
    if not advisory:
        advisory = (
            "protect_hold_lane"
            if str(decision.get("verdict") or "") == "HEATING_CONTINUES"
            else "no_hold_override"
        )
    return {
        "status": "available",
        "recorded_at_utc": row.get("recorded_at_utc"),
        "source_cutoff_utc": row.get("source_cutoff_utc")
        or snapshot.get("source_cutoff_utc"),
        "verdict": decision.get("verdict"),
        "recommended_gate": decision.get("recommended_gate"),
        "paper_management_advisory": advisory,
        "diagnostic_flags": copy.deepcopy(
            decision.get("diagnostic_flags") or []
        ),
        "observed_scenarios": copy.deepcopy(
            decision.get("observed_scenarios") or []
        ),
        "weather_facts_used": {
            key: snapshot.get(key)
            for key in (
                "current_temp_c",
                "observed_max_c",
                "remaining_gain_c",
                "trend_15m_c",
                "trend_30m_c",
                "trend_60m_c",
                "shortwave_wm2",
                "shortwave_change_30m_wm2",
                "cloud_category",
                "precip_mm_h",
                "phenomena",
            )
        },
        "advisory_only": True,
        "close_permission": False,
        "decision_influence": False,
    }


def append_fifth_layer_management(
    target: dict[str, Any],
    observation: dict[str, Any],
) -> None:
    target["latest_fifth_layer_management"] = observation
    timeline = target.setdefault("fifth_layer_management_timeline", [])
    signature = (
        observation.get("recorded_at_utc"),
        observation.get("verdict"),
        observation.get("paper_management_advisory"),
    )
    previous = None
    if timeline:
        last = timeline[-1]
        previous = (
            last.get("recorded_at_utc"),
            last.get("verdict"),
            last.get("paper_management_advisory"),
        )
    if signature != previous:
        timeline.append(observation)
        if len(timeline) > WEATHER_TIMELINE_LIMIT:
            del timeline[:-WEATHER_TIMELINE_LIMIT]


def append_weather_snapshot(target: dict[str, Any], snapshot: dict[str, Any]) -> None:
    target["latest_weather_snapshot"] = snapshot
    timeline = target.setdefault("weather_timeline", [])
    if not timeline or weather_signature(timeline[-1]) != weather_signature(snapshot):
        timeline.append(snapshot)
        if len(timeline) > WEATHER_TIMELINE_LIMIT:
            del timeline[:-WEATHER_TIMELINE_LIMIT]


def dynamic_book_view(book: dict[str, Any]) -> dict[str, Any]:
    """Keep only the executable evidence used by the dynamic $1 check.

    The canonical ladder snapshot remains the immutable full book archive.  A
    WeatherBuck 2 pass only needs enough asks to price its fixed $1 buy plus
    the top-level bid/ask/depth diagnostics.  Carrying every raw level into a
    candidate for every open case multiplied the runtime memory footprint.
    """
    required_cash = PAPER_STAKE_USD * (1.0 + DYNAMIC_FEE_RATE)
    asks: list[dict[str, float]] = []
    remaining = required_cash / (1.0 + DYNAMIC_FEE_RATE)
    for level in sorted(
        (row for row in book.get("asks_top") or [] if isinstance(row, dict)),
        key=lambda row: fnum(row.get("price")) or 2.0,
    ):
        price, size = fnum(level.get("price")), fnum(level.get("size"))
        if price is None or size is None or price <= 0 or size <= 0:
            continue
        used = min(size, remaining / price)
        asks.append({"price": price, "size": used})
        remaining -= used * price
        if remaining <= 1e-9:
            break
    return {
        key: book.get(key)
        for key in (
            "captured_at_utc",
            "best_bid",
            "best_ask",
            "spread",
            "bid_depth_usd",
            "ask_depth_usd",
        )
    } | {"asks_top": asks}


def exit_lanes() -> dict[str, dict[str, Any]]:
    lanes = {
        name: {
            "name": name,
            "status": "OPEN",
            "target_return": target,
            "requires_real_executable_bid": True,
        }
        for name, target in EXIT_TARGETS.items()
    }
    lanes["hold"] = {
        "name": "hold",
        "status": "OFFICIAL_PENDING",
        "official_settlement_only": True,
    }
    return lanes


def _dynamic_ladder_candidates(
    source_case: dict[str, Any],
    books: dict[tuple[str, str, str], dict[str, Any]],
) -> list[dict[str, Any]]:
    """Use every current YES ladder book, with frozen entry fallback only.

    Entry legs are immutable execution evidence, but they are not necessarily
    the live current/+1/+2 topology.  Fresh book rows are therefore allowed to
    replace the frozen topology while matching entry fields remain available
    as probability fallbacks.  Frozen legs are used only before the complete
    current-book generation exists.
    """
    station = str(source_case.get("station") or "").upper()
    market_date = str(source_case.get("date") or "")
    entry_candidates: dict[str, dict[str, Any]] = {}
    for leg in source_case.get("legs", []):
        if not isinstance(leg, dict) or leg_center(leg) is None:
            continue
        token = str(leg.get("token_id") or "")
        if token:
            entry_candidates[token] = copy.deepcopy(leg)
    book_candidates: dict[str, dict[str, Any]] = {}
    for (book_station, book_date, token), book in books.items():
        if book_station != station or book_date != market_date:
            continue
        if str(book.get("side") or book.get("outcome") or "YES").upper() != "YES":
            continue
        center = book_center_c(book)
        if not token or center is None:
            continue
        # Keep immutable entry evidence by reference until it is copied into a
        # newly opened case.  The dynamic view below is deliberately compact.
        candidate = dict(entry_candidates.get(token, {}))
        candidate.update({
            "token_id": token,
            "bucket": book.get("bucket_label") or book.get("bucket_c"),
            "interval_low_c": (
                (book.get("bucket_interval_c") or {}).get("low")
                if isinstance(book.get("bucket_interval_c"), dict)
                else center
            ),
            "interval_high_c": (
                (book.get("bucket_interval_c") or {}).get("high")
                if isinstance(book.get("bucket_interval_c"), dict)
                else center
            ),
            "market_unit": str(book.get("market_unit") or "C").upper(),
            "latest_book": dynamic_book_view(book),
        })
        probability = fnum(
            ((book.get("model_features") or {}).get("exact_bucket_probability") or {}).get(
                "probability"
            )
        )
        if probability is not None:
            candidate["latest_model_probability"] = probability
        book_candidates[token] = candidate
    candidates = book_candidates or entry_candidates
    return sorted(
        candidates.values(),
        key=lambda candidate: float(leg_center(candidate) or -999.0),
    )


def _dynamic_book_evidence(
    book: dict[str, Any],
    *,
    now: datetime,
) -> dict[str, Any]:
    captured = parse_time(book.get("captured_at_utc"))
    age_minutes = (
        (now - captured).total_seconds() / 60.0 if captured is not None else None
    )
    ask = fnum(book.get("best_ask"))
    bid = fnum(book.get("best_bid"))
    spread = fnum(book.get("spread"))
    if spread is None and ask is not None and bid is not None:
        spread = ask - bid
    buy = _sequential_buy(
        book.get("asks_top") or [],
        PAPER_STAKE_USD * (1.0 + DYNAMIC_FEE_RATE),
    )
    return {
        "captured_at_utc": book.get("captured_at_utc"),
        "age_minutes": round(age_minutes, 6) if age_minutes is not None else None,
        "fresh": _book_fresh(book, now),
        "best_bid": bid,
        "best_ask": ask,
        "spread": round(spread, 8) if spread is not None else None,
        "bid_depth_usd": fnum(book.get("bid_depth_usd")),
        "ask_depth_usd": fnum(book.get("ask_depth_usd")),
        "paper_buy_1usd": buy,
    }


def dynamic_ladder(
    source_case: dict[str, Any],
    diagnostic: dict[str, Any],
    weather: dict[str, Any],
    books: dict[tuple[str, str, str], dict[str, Any]] | None = None,
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    legs = _dynamic_ladder_candidates(source_case, books or {})
    if not legs:
        return []
    reference = fnum(weather.get("observed_max_c"))
    if reference is None:
        reference = fnum(weather.get("current_temp_c"))
    if reference is None:
        return []
    ordered = sorted(legs, key=lambda leg: float(leg_center(leg)))
    current_index = min(
        range(len(ordered)),
        key=lambda index: abs(float(leg_center(ordered[index])) - reference),
    )
    selected = ordered[current_index : current_index + 3]
    projected = max(
        reference,
        float(fnum(weather.get("current_temp_c")) or reference)
        + float(diagnostic.get("projected_additional_heating_c_capped") or 0.0),
    )
    physical_raw = [
        math.exp(-0.5 * ((float(leg_center(leg)) - projected) / 0.7) ** 2)
        for leg in selected
    ]
    physical_total = sum(physical_raw) or 1.0
    baseline_raw = [
        max(
            0.0,
            float(
                fnum(leg.get("latest_model_probability"))
                if fnum(leg.get("latest_model_probability")) is not None
                else fnum(leg.get("entry_model_probability")) or 0.0
            ),
        )
        for leg in selected
    ]
    baseline_total = sum(baseline_raw) or 1.0
    result: list[dict[str, Any]] = []
    for index, leg in enumerate(selected):
        baseline = baseline_raw[index] / baseline_total
        physical = physical_raw[index] / physical_total
        adjusted = 0.5 * baseline + 0.5 * physical
        book = leg.get("latest_book") if isinstance(leg.get("latest_book"), dict) else {}
        result.append({
            "role": ("CURRENT", "PLUS_1", "PLUS_2")[index],
            "bucket": leg.get("bucket"),
            "temperature_center_c": leg_center(leg),
            "token_id": str(leg.get("token_id") or ""),
            "baseline_probability_within_three": round(baseline, 6),
            "physical_probability_proxy": round(physical, 6),
            "adjusted_probability_shadow": round(adjusted, 6),
            "book_evidence": _dynamic_book_evidence(book, now=now) if book else {
                "captured_at_utc": None,
                "fresh": False,
                "paper_buy_1usd": {
                    "executable": False,
                    "reason": "book_missing",
                },
            },
            "probability_method": (
                "equal_blend_of_entry_model_distribution_and_live_heating_projection"
            ),
            "not_calibrated_for_live_trading": True,
            "observation_preserved": True,
            "entry_filter": False,
        })
    for index in range(len(result), 3):
        result.append({
            "role": ("CURRENT", "PLUS_1", "PLUS_2")[index],
            "available": False,
            "reason": "market_bucket_or_book_missing",
            "book_evidence": {
                "captured_at_utc": None,
                "fresh": False,
                "paper_buy_1usd": {
                    "executable": False,
                    "reason": "book_missing",
                },
            },
            "observation_preserved": True,
            "entry_filter": False,
        })
    return result


def initialize_dynamic_rotation_lane(selected: dict[str, Any], total_cost: float) -> dict[str, Any]:
    return {
        "status": "OPEN",
        "policy": (
            "paper-only weather replacement using current/+1/+2, real bid/ask, "
            "visible depth and 5% paper fee"
        ),
        "initial_total_cost_usd": round(total_cost, 8),
        "active_position": {
            "token_id": str(selected.get("token_id") or ""),
            "bucket": selected.get("bucket"),
            "temperature_center_c": leg_center(selected),
            "shares": fnum(selected.get("shares")),
            "opened_at_utc": selected.get("entry_quote_at_utc"),
            "average_ask": fnum(selected.get("entry_avg_ask")),
            "source": "original_weatherbuck_2_entry",
        },
        "replacements": [],
        "observations": [],
        "settlement_pnl_after_costs_usd": None,
        "paper_only": True,
        "advisory_only": True,
        "live_order_allowed": False,
        "entry_filter": False,
    }


def initialize_dynamic_watch_lane() -> dict[str, Any]:
    """Wait for a physical heating event before opening a separate paper lane."""
    return {
        "status": "WATCHING",
        "policy": (
            "paper-only current/+1/+2 entry and replacement using rapid heating, "
            "real bid/ask, visible depth and 5% paper fee"
        ),
        "initial_total_cost_usd": None,
        "active_position": None,
        "replacements": [],
        "observations": [],
        "settlement_pnl_after_costs_usd": None,
        "paper_only": True,
        "advisory_only": True,
        "live_order_allowed": False,
        "entry_filter": False,
    }


def dynamic_watch_case(
    source_key: str,
    source_case: dict[str, Any],
    weather: dict[str, Any],
) -> dict[str, Any]:
    target = {
        "schema_version": "weatherbuck_dynamic_heating_case_v1",
        "case_key": source_key,
        "source_case_key": source_key,
        "city": source_case.get("city"),
        "station": source_case.get("station"),
        "date": source_case.get("date"),
        "opened_at_utc": source_case.get("opened_at_utc"),
        "event_url": source_case.get("event_url"),
        "status": "WATCHING",
        "dynamic_rotation_lane": initialize_dynamic_watch_lane(),
        "paper_only": True,
        "advisory_only": True,
        "live_order_allowed": False,
        "entry_filter": False,
    }
    append_weather_snapshot(target, weather)
    return target


def settle_dynamic_watch(
    target: dict[str, Any], source_case: dict[str, Any]
) -> bool:
    """Close a dynamic watch when its source market is officially settled.

    A watch without an active paper position has no payout to calculate, but
    it is still terminal.  Previously those cases stayed ``WATCHING`` forever
    and accumulated weather caches for already closed markets.  An active
    paper position still requires its exact official token payout; missing
    payout evidence remains explicitly pending rather than being guessed.
    """
    if source_case.get("settlement_status") != "SETTLED":
        return False
    lane = target.get("dynamic_rotation_lane")
    if not isinstance(lane, dict):
        lane = initialize_dynamic_watch_lane()
        target["dynamic_rotation_lane"] = lane
    target["settlement_status"] = "SETTLED"
    target["settled_at_utc"] = source_case.get("settled_at_utc")
    active = lane.get("active_position") if isinstance(
        lane.get("active_position"), dict
    ) else None
    if not active:
        lane["status"] = "SETTLED_NO_ACTIVE_POSITION"
        lane["settled_at_utc"] = source_case.get("settled_at_utc")
        target["status"] = "SETTLED"
        return True
    settlements = source_case.get("settlement_token_prices") or {}
    settlement = fnum(settlements.get(str(active.get("token_id") or "")))
    shares = fnum(active.get("shares"))
    if settlement is None or shares is None:
        lane["status"] = "SETTLEMENT_EVIDENCE_PENDING"
        target["status"] = "SETTLEMENT_EVIDENCE_PENDING"
        return True
    payout = settlement * shares
    lane["status"] = "SETTLED"
    lane["official_payout_usd"] = round(payout, 8)
    lane["settlement_pnl_after_costs_usd"] = round(
        payout - float(lane.get("initial_total_cost_usd") or 0.0), 8
    )
    lane["settled_at_utc"] = source_case.get("settled_at_utc")
    target["status"] = "SETTLED"
    return True


def update_dynamic_rotation_lane(
    target: dict[str, Any],
    source_case: dict[str, Any],
    books: dict[tuple[str, str, str], dict[str, Any]],
    peak_timing: dict[str, Any] | None,
    *,
    now: datetime,
) -> None:
    if settle_dynamic_watch(target, source_case):
        return
    timeline = (
        target.get("weather_timeline")
        if isinstance(target.get("weather_timeline"), list)
        else []
    )
    diagnostic = dynamic_heating_diagnostic(timeline, peak_timing)
    latest_weather = timeline[-1] if timeline else {}
    ladder = dynamic_ladder(
        source_case,
        diagnostic,
        latest_weather,
        books,
        now=now,
    )
    diagnostic["current_plus_1_plus_2"] = ladder
    target["latest_dynamic_heating"] = diagnostic
    lane = target.get("dynamic_rotation_lane")
    if not isinstance(lane, dict):
        lane = initialize_dynamic_rotation_lane(
            target.get("selected_leg") or {},
            float(target.get("entry_total_cost_usd") or 0.0),
        )
        target["dynamic_rotation_lane"] = lane
    observation = {
        "captured_at_utc": diagnostic.get("captured_at_utc"),
        "scenario": diagnostic.get("scenario"),
        "rates": copy.deepcopy(diagnostic.get("rates") or {}),
        "hours_remaining_conservative": diagnostic.get(
            "hours_remaining_conservative"
        ),
        "ladder": ladder,
        "three_book_contract": {
            "roles": [row.get("role") for row in ladder],
            "books_present": sum(
                bool((row.get("book_evidence") or {}).get("captured_at_utc"))
                for row in ladder
            ),
            "books_fresh": sum(
                (row.get("book_evidence") or {}).get("fresh") is True
                for row in ladder
            ),
            "paper_buys_executable": sum(
                ((row.get("book_evidence") or {}).get("paper_buy_1usd") or {}).get(
                    "executable"
                )
                is True
                for row in ladder
            ),
            "all_observations_preserved": all(
                row.get("observation_preserved") is True for row in ladder
            ),
            "entry_filter": False,
        },
        "rotation_attempted": False,
        "rotation_executed": False,
    }
    active = (
        lane.get("active_position")
        if isinstance(lane.get("active_position"), dict)
        else {}
    )
    candidates = [
        row
        for row in ladder
        if fnum(row.get("temperature_center_c")) is not None
        and row.get("token_id")
        and (
            not active
            or (
                fnum(active.get("temperature_center_c")) is not None
                and float(row["temperature_center_c"])
                > float(active["temperature_center_c"])
            )
        )
    ]
    candidate = (
        max(candidates, key=lambda row: float(row.get("adjusted_probability_shadow") or 0.0))
        if candidates else None
    )
    if (
        lane.get("status") in {"WATCHING", "OPEN"}
        and diagnostic.get("rapid_clear_heating") is True
        and float(diagnostic.get("hours_remaining_conservative") or 0.0) > 0.0
        and candidate is not None
    ):
        observation["rotation_attempted"] = True
        station = str(target.get("station") or "").upper()
        market_date = str(target.get("date") or "")
        new_token = str(candidate.get("token_id") or "")
        new_book = books.get((station, market_date, new_token), {})
        observation["new_book_at_utc"] = new_book.get("captured_at_utc")
        if not active:
            if not _book_fresh(new_book, now):
                observation["reason"] = "fresh_entry_book_missing"
            else:
                bought = _sequential_buy(
                    new_book.get("asks_top") or [],
                    PAPER_STAKE_USD * (1.0 + DYNAMIC_FEE_RATE),
                )
                observation["new_entry"] = bought
                if bought.get("executable"):
                    lane["status"] = "OPEN"
                    lane["initial_total_cost_usd"] = bought.get("total_cost_usd")
                    lane["active_position"] = {
                        "token_id": new_token,
                        "bucket": candidate.get("bucket"),
                        "temperature_center_c": candidate.get(
                            "temperature_center_c"
                        ),
                        "shares": bought.get("shares"),
                        "opened_at_utc": now.replace(microsecond=0).isoformat(),
                        "average_ask": bought.get("average_ask"),
                        "source": "dynamic_clear_heating_initial_entry",
                    }
                    observation["rotation_executed"] = True
                    observation["reason"] = (
                        "dynamic_weather_entry_executed_with_real_ask"
                    )
                else:
                    observation["reason"] = (
                        bought.get("reason")
                        or "dynamic_weather_entry_not_executable"
                    )
        else:
            old_token = str(active.get("token_id") or "")
            old_book = books.get((station, market_date, old_token), {})
            observation["old_book_at_utc"] = old_book.get("captured_at_utc")
            if not _book_fresh(old_book, now) or not _book_fresh(new_book, now):
                observation["reason"] = "fresh_two_sided_books_missing"
            else:
                sold = _sequential_sell(
                    old_book.get("bids_top") or [],
                    float(fnum(active.get("shares")) or 0.0),
                )
                bought = (
                    _sequential_buy(
                        new_book.get("asks_top") or [],
                        float(sold.get("net_proceeds_usd") or 0.0),
                    )
                    if sold.get("executable")
                    else {"executable": False, "reason": "old_exit_not_executable"}
                )
                observation["old_exit"] = sold
                observation["new_entry"] = bought
                old_bid = fnum(old_book.get("best_bid"))
                old_ask = fnum(old_book.get("best_ask"))
                new_bid = fnum(new_book.get("best_bid"))
                new_ask = fnum(new_book.get("best_ask"))
                old_spread = fnum(old_book.get("spread"))
                if old_spread is None and old_bid is not None and old_ask is not None:
                    old_spread = old_ask - old_bid
                new_spread = fnum(new_book.get("spread"))
                if new_spread is None and new_bid is not None and new_ask is not None:
                    new_spread = new_ask - new_bid
                entry_basis = (
                    float(fnum(active.get("shares")) or 0.0)
                    * float(fnum(active.get("average_ask")) or 0.0)
                )
                observation["replacement_economics"] = {
                    "old_best_bid": old_bid,
                    "old_best_ask": old_ask,
                    "old_spread": round(old_spread, 8) if old_spread is not None else None,
                    "new_best_bid": new_bid,
                    "new_best_ask": new_ask,
                    "new_spread": round(new_spread, 8) if new_spread is not None else None,
                    "old_position_entry_basis_usd": round(entry_basis, 8),
                    "old_exit_gross_usd": sold.get("gross_proceeds_usd"),
                    "old_exit_fee_usd": sold.get("fee_usd"),
                    "old_exit_net_usd": sold.get("net_proceeds_usd"),
                    "new_entry_cash_spent_usd": bought.get("cash_spent_usd"),
                    "new_entry_fee_usd": bought.get("fee_usd"),
                    "new_entry_total_cost_usd": bought.get("total_cost_usd"),
                    "total_switch_fees_usd": round(
                        float(fnum(sold.get("fee_usd")) or 0.0)
                        + float(fnum(bought.get("fee_usd")) or 0.0),
                        8,
                    ),
                    "realized_old_position_pnl_after_exit_fee_usd": round(
                        float(fnum(sold.get("net_proceeds_usd")) or 0.0)
                        - entry_basis,
                        8,
                    ),
                    "uses_real_bid_ask": old_bid is not None and new_ask is not None,
                    "uses_visible_depth": bool(
                        sold.get("levels_used") and bought.get("levels_used")
                    ),
                    "entry_filter": False,
                }
                if sold.get("executable") and bought.get("executable"):
                    replacement = {
                        "at_utc": now.replace(microsecond=0).isoformat(),
                        "from_token_id": old_token,
                        "from_bucket": active.get("bucket"),
                        "to_token_id": new_token,
                        "to_bucket": candidate.get("bucket"),
                        "weather_diagnostic": copy.deepcopy(diagnostic),
                        "old_exit": sold,
                        "new_entry": bought,
                        "replacement_economics": copy.deepcopy(
                            observation["replacement_economics"]
                        ),
                    }
                    lane.setdefault("replacements", []).append(replacement)
                    lane["active_position"] = {
                        "token_id": new_token,
                        "bucket": candidate.get("bucket"),
                        "temperature_center_c": candidate.get(
                            "temperature_center_c"
                        ),
                        "shares": bought.get("shares"),
                        "opened_at_utc": now.replace(microsecond=0).isoformat(),
                        "average_ask": bought.get("average_ask"),
                        "source": "dynamic_clear_heating_rotation",
                    }
                    observation["rotation_executed"] = True
                    observation["reason"] = (
                        "weather_rotation_executed_with_real_books"
                    )
                else:
                    observation["reason"] = (
                        sold.get("reason")
                        or bought.get("reason")
                        or "rotation_not_executable"
                    )
    signature = (
        observation.get("captured_at_utc"),
        observation.get("scenario"),
        observation.get("rotation_attempted"),
        observation.get("reason"),
    )
    previous = lane.get("observations", [])[-1] if lane.get("observations") else {}
    previous_signature = (
        previous.get("captured_at_utc"),
        previous.get("scenario"),
        previous.get("rotation_attempted"),
        previous.get("reason"),
    )
    if signature != previous_signature:
        lane.setdefault("observations", []).append(observation)
        if len(lane["observations"]) > WEATHER_TIMELINE_LIMIT:
            del lane["observations"][:-WEATHER_TIMELINE_LIMIT]

def prospective_case(
    source_key: str,
    source_case: dict[str, Any],
    leg: dict[str, Any],
    weather: dict[str, Any],
    bias: dict[str, Any],
    fifth_management: dict[str, Any] | None = None,
) -> dict[str, Any]:
    selected = copy.deepcopy(leg)
    selected["source_rank"] = 3
    selected["relation_to_market_leader"] = "hotter"
    selected["entry_price_band"] = price_band(fnum(selected.get("entry_avg_ask")))
    entry_weather = copy.deepcopy(selected.get("entry_weather_snapshot") or {})
    entry_weather["heating_diagnostic"] = weather_label(entry_weather)
    entry_weather["non_blocking"] = True
    evidence_mode = entry_evidence_mode(entry_weather)
    target = {
        "schema_version": "weatherbuck_v2_case_v1",
        "case_key": source_key,
        "source_case_key": source_key,
        "source_schema_version": source_case.get("schema_version"),
        "city": source_case.get("city"),
        "station": source_case.get("station"),
        "date": source_case.get("date"),
        "opened_at_utc": source_case.get("opened_at_utc"),
        "event_url": source_case.get("event_url"),
        "market_corridor": source_case.get("market_corridor"),
        "market_corridor_meta": source_case.get("market_corridor_meta"),
        "model_center_c": source_case.get("model_center_c"),
        "model_spread_c": source_case.get("model_spread_c"),
        "paper_stake_usd": PAPER_STAKE_USD,
        "entry_total_cost_usd": entry_total_cost(selected),
        "entry_execution_passport": copy.deepcopy(
            selected.get("entry_execution_passport") or {}
        ),
        "entry_weather_snapshot": entry_weather,
        "entry_weather_diagnostic": entry_weather.get("heating_diagnostic"),
        "entry_evidence_mode": evidence_mode,
        "control_baskets": control_baskets(source_case, str(selected.get("token_id") or "")),
        "entry_portfolios": entry_portfolios(source_case, selected, bias),
        # Compatibility only: the old selected third basket remains present
        # for legacy controls.  It is no longer the default research decision.
        "selected_leg": selected,
        "basket_decision_policy": {
            "mode": "THREE_EQUAL_PAPER_LANES",
            "default_money_basket": None,
            "lanes": ["market_rank_1_exact", "market_rank_2_exact", "market_rank_3_exact"],
            "entry_filter": False,
            "meaning_ru": "Первая, вторая и более горячая третья корзины сравниваются на равных; одиночного денежного выбора нет.",
        },
        "exit_lanes": exit_lanes(),
        "dynamic_rotation_lane": initialize_dynamic_rotation_lane(
            selected,
            entry_total_cost(selected),
        ),
        "primary_exit_policy": "HOLD_TO_OFFICIAL_SETTLEMENT",
        "status": "OPEN",
        "paper_only": True,
        "live_order_allowed": False,
        "telegram_sent": False,
    }
    append_weather_snapshot(target, weather)
    append_fifth_layer_management(
        target,
        fifth_management or fifth_layer_management_observation(None),
    )
    return target


def close_lane(
    lane: dict[str, Any],
    execution: dict[str, Any],
    *,
    cost: float,
    reason: str,
) -> None:
    proceeds = fnum(execution.get("net_proceeds_usd"))
    if proceeds is None:
        return
    pnl = proceeds - cost
    lane.update({
        "status": "EXITED",
        "exit_reason": reason,
        "exit_at_utc": execution.get("captured_at_utc"),
        "exit_execution": copy.deepcopy(execution),
        "pnl_after_costs_usd": round(pnl, 8),
        "return_after_costs": round(pnl / cost, 8) if cost else None,
    })


def update_exit_lanes(target: dict[str, Any], source_leg: dict[str, Any]) -> None:
    lanes = target.get("exit_lanes") if isinstance(target.get("exit_lanes"), dict) else {}
    cost = float(target.get("entry_total_cost_usd") or 0.0)
    opened_at = parse_time(target.get("opened_at_utc"))
    latest = (
        source_leg.get("latest_exit_execution")
        if isinstance(source_leg.get("latest_exit_execution"), dict)
        else {}
    )
    peak = (
        source_leg.get("peak_exit_execution")
        if isinstance(source_leg.get("peak_exit_execution"), dict)
        else {}
    )

    quick = lanes.get("quick")
    latest_at = parse_time(latest.get("captured_at_utc"))
    if (
        isinstance(quick, dict)
        and quick.get("status") == "OPEN"
        and latest
        and latest_at is not None
        and (opened_at is None or latest_at > opened_at)
    ):
        close_lane(quick, latest, cost=cost, reason="first_later_executable_bid")

    for name in ("profit_25", "profit_75"):
        lane = lanes.get(name)
        if not isinstance(lane, dict) or lane.get("status") != "OPEN":
            continue
        target_return = float(lane.get("target_return") or 0.0)
        qualifying: list[dict[str, Any]] = []
        for execution in (peak, latest):
            proceeds = fnum(execution.get("net_proceeds_usd"))
            if proceeds is not None and cost and (proceeds - cost) / cost >= target_return:
                qualifying.append(execution)
        if qualifying:
            selected = min(
                qualifying,
                key=lambda execution: str(execution.get("captured_at_utc") or ""),
            )
            close_lane(
                lane,
                selected,
                cost=cost,
                reason=f"real_executable_return_reached_{int(target_return * 100)}pct",
            )


def update_case(
    target: dict[str, Any],
    source_case: dict[str, Any],
    weather: dict[str, Any],
    fifth_management: dict[str, Any] | None = None,
    *,
    books: dict[tuple[str, str, str], dict[str, Any]] | None = None,
    peak_timing: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> None:
    source_leg = ranked_leg(source_case, 3)
    if source_leg is None:
        target["source_sync_status"] = "rank_3_missing_after_open"
        return
    target["source_sync_status"] = "synced"
    target["source_leg_status"] = source_leg.get("status")
    target["source_dynamic_exit_reason"] = source_leg.get("exit_reason")
    target["latest_source_at_utc"] = source_case.get("latest_at_utc")
    target["settlement_status"] = source_case.get("settlement_status")
    target["settled_at_utc"] = source_case.get("settled_at_utc")
    target["settlement_evidence"] = source_case.get("settlement_evidence")
    target["settlement_truth_c"] = source_case.get("settlement_truth_c")
    target["settlement_token_prices"] = copy.deepcopy(
        source_case.get("settlement_token_prices") or {}
    )
    append_weather_snapshot(target, weather)
    append_fifth_layer_management(
        target,
        fifth_management or fifth_layer_management_observation(None),
    )
    update_dynamic_rotation_lane(
        target,
        source_case,
        books or {},
        peak_timing,
        now=(now or datetime.now(timezone.utc)).astimezone(timezone.utc),
    )
    update_exit_lanes(target, source_leg)

    result = hold_result(source_case, target["selected_leg"])
    if result is not None:
        target["status"] = "SETTLED"
        target["hold_settlement_pnl_usd"] = round(result, 8)
        target["latest_mark_pnl_usd"] = round(result, 8)
        target["latest_mark_reason"] = "official_settlement"
        settle_entry_portfolios(target)
        lanes = target.get("exit_lanes") if isinstance(target.get("exit_lanes"), dict) else {}
        hold = lanes.get("hold")
        if isinstance(hold, dict):
            hold.update({
                "status": "SETTLED",
                "pnl_after_costs_usd": round(result, 8),
                "settled_at_utc": source_case.get("settled_at_utc"),
                "settlement_evidence": source_case.get("settlement_evidence"),
            })
        for name in ("quick", "profit_25", "profit_75"):
            lane = lanes.get(name)
            if isinstance(lane, dict) and lane.get("status") == "OPEN":
                lane.update({
                    "status": "SETTLED_FALLBACK",
                    "pnl_after_costs_usd": round(result, 8),
                    "exit_reason": "target_not_reached_fallback_to_official_settlement",
                    "settled_at_utc": source_case.get("settled_at_utc"),
                })
        return

    latest_net = fnum(source_leg.get("latest_net_proceeds_usd"))
    if source_leg.get("status") == "OPEN" and latest_net is not None:
        target["latest_mark_pnl_usd"] = round(latest_net - float(target["entry_total_cost_usd"]), 8)
        target["latest_mark_reason"] = "current_executable_bid_from_source_leg"
    else:
        target["latest_mark_pnl_usd"] = None
        target["latest_mark_reason"] = "source_dynamic_exit_ignored_by_hold_policy"


def pnl_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {
            "cases": 0,
            "pnl_after_costs_usd": 0.0,
            "pnl_without_largest_winner_usd": 0.0,
            "wins": 0,
            "losses": 0,
        }
    largest = max(values)
    return {
        "cases": len(values),
        "pnl_after_costs_usd": round(sum(values), 6),
        "pnl_without_largest_winner_usd": round(sum(values) - largest, 6),
        "largest_winner_usd": round(largest, 6),
        "wins": sum(value > 0 for value in values),
        "losses": sum(value < 0 for value in values),
    }


def historical_reference(source_cases: dict[str, Any]) -> dict[str, Any]:
    groups: dict[str, list[float]] = defaultdict(list)
    by_date: dict[str, list[float]] = defaultdict(list)
    observations = Counter()
    for case in source_cases.values():
        leg, reason = classify_case(case)
        observations[reason] += 1
        if leg is None:
            continue
        result = hold_result(case, leg)
        if result is None:
            continue
        groups["hotter_rank_3_all"].append(result)
        groups[price_band(fnum(leg.get("entry_avg_ask")))].append(result)
        by_date[str(case.get("date") or "unknown")].append(result)

    return {
        "evidence_class": "historical_reference_only_not_prospective",
        "groups": {name: pnl_stats(values) for name, values in sorted(groups.items())},
        "by_date": {date: pnl_stats(values) for date, values in sorted(by_date.items())},
        "source_observations": dict(observations),
    }


def build(
    source: dict[str, Any],
    prior: dict[str, Any],
    *,
    aviation: dict[str, Any] | None = None,
    day_state: dict[str, Any] | None = None,
    fifth_rows: list[dict[str, Any]] | None = None,
    peak_timing: dict[str, Any] | None = None,
    book_rows: list[dict[str, Any]] | None = None,
    book_index: dict[tuple[str, str, str], dict[str, Any]] | None = None,
    hko_official: dict[str, Any] | None = None,
    now: datetime | None = None,
    allow_new_entries: bool = True,
) -> tuple[dict[str, Any], list[dict[str, Any]], Counter]:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    aviation = aviation or {}
    day_state = day_state or {}
    fifth_index = fifth_layer_index(fifth_rows or [])
    timing_index = peak_timing_index(peak_timing or {})
    books = book_index if book_index is not None else latest_book_index(book_rows or [], cutoff=now)
    source_cases = source.get("cases") if isinstance(source.get("cases"), dict) else {}
    if prior.get("schema_version") == SCHEMA_VERSION:
        cases = prior.get("cases") if isinstance(prior.get("cases"), dict) else {}
        dynamic_cases = (
            prior.get("dynamic_heating_cases")
            if isinstance(prior.get("dynamic_heating_cases"), dict)
            else {}
        )
        observed_cases = (
            prior.get("observed_cases")
            if isinstance(prior.get("observed_cases"), dict)
            else {}
        )
        started_at = str(prior.get("research_started_at_utc"))
        dynamic_started_at = str(
            prior.get("dynamic_heating_started_at_utc")
            or now.replace(microsecond=0).isoformat()
        )
    else:
        cases = {}
        dynamic_cases = {}
        observed_cases = {}
        started_at = now.replace(microsecond=0).isoformat()
        dynamic_started_at = started_at
    cutoff = parse_time(started_at) or now
    dynamic_cutoff = parse_time(dynamic_started_at) or now
    opened: list[dict[str, Any]] = []
    observations = Counter()

    for source_key, source_case in source_cases.items():
        opened_at = parse_time(source_case.get("opened_at_utc"))
        weather = current_weather_snapshot(
            aviation,
            day_state,
            str(source_case.get("station") or ""),
            str(source_case.get("date") or ""),
            captured_at_utc=now.replace(microsecond=0).isoformat(),
            hko_official=hko_official,
        )
        entry_fifth = fifth_layer_management_observation(
            latest_fifth_layer_before(
                fifth_index,
                str(source_case.get("station") or ""),
                str(source_case.get("date") or ""),
                opened_at or now,
            )
        )
        current_fifth = fifth_layer_management_observation(
            latest_fifth_layer_before(
                fifth_index,
                str(source_case.get("station") or ""),
                str(source_case.get("date") or ""),
                now,
            )
        )
        timing = timing_index.get(
            (
                str(source_case.get("station") or "").upper(),
                str(source_case.get("date") or ""),
            )
        )
        if (
            source_key not in dynamic_cases
            and opened_at is not None
            and opened_at >= dynamic_cutoff
            and allow_new_entries
        ):
            dynamic_cases[source_key] = dynamic_watch_case(
                source_key,
                source_case,
                weather,
            )
        if source_key in dynamic_cases:
            if source_case.get("settlement_status") != "SETTLED":
                append_weather_snapshot(dynamic_cases[source_key], weather)
            update_dynamic_rotation_lane(
                dynamic_cases[source_key],
                source_case,
                books,
                timing,
                now=now,
            )
        if source_key not in cases:
            if not allow_new_entries:
                observations["closeout_only_new_entry_blocked"] += 1
                continue
            if opened_at is None or opened_at < cutoff:
                observations["before_prospective_start"] += 1
                continue
            leg, reason = classify_case(source_case)
            observations[reason] += 1
            observed_cases[source_key] = {
                "source_key": source_key,
                "city": source_case.get("city"),
                "station": source_case.get("station"),
                "date": source_case.get("date"),
                "opened_at_utc": source_case.get("opened_at_utc"),
                "classification": reason,
                "selected_for_money_paper": leg is not None,
                "weather_snapshot": weather,
                "market_corridor": copy.deepcopy(
                    source_case.get("market_corridor") or []
                ),
                "entry_legs": copy.deepcopy(source_case.get("legs") or []),
            }
            if leg is None:
                continue
            bias = station_bias_context(source_cases, source_case)
            cases[source_key] = prospective_case(
                source_key,
                source_case,
                leg,
                weather,
                bias,
                entry_fifth,
            )
            opened.append(copy.deepcopy(cases[source_key]))
        # Старые случаи тоже получают новую схему сравнения. Это не меняет
        # ни входы, ни наблюдения: добавляет только три равных бумажных
        # дорожки для честного последующего сравнения корзин.
        cases[source_key].setdefault(
            "basket_decision_policy",
            {
                "mode": "THREE_EQUAL_PAPER_LANES",
                "default_money_basket": None,
                "lanes": [
                    "market_rank_1_exact",
                    "market_rank_2_exact",
                    "market_rank_3_exact",
                ],
                "entry_filter": False,
                "meaning_ru": (
                    "Первая, вторая и более горячая третья корзины "
                    "сравниваются на равных; одиночного денежного выбора нет."
                ),
            },
        )
        existing_entry_weather = cases[source_key].get("entry_weather_snapshot")
        if isinstance(existing_entry_weather, dict):
            cases[source_key].setdefault(
                "entry_evidence_mode",
                entry_evidence_mode(existing_entry_weather),
            )
        expected_portfolios = {
            "market_rank_1_exact",
            "market_rank_2_exact",
            "market_rank_3_exact",
            "exact_hotter_rank_3",
            "adjacent_split",
            "leader_no_plus_hotter_yes",
            "prior_bias_corrected_exact",
            "model_most_probable_exact",
            "cheap_upper_exact",
            "lower_adjacent_exact",
            "upper_adjacent_exact",
            "observed_current_yes_exact",
            "observed_plus_1_yes_exact",
            "observed_plus_2_yes_exact",
            "observed_current_no_exact",
        }
        existing_portfolios = cases[source_key].get("entry_portfolios")
        if not isinstance(existing_portfolios, dict) or not expected_portfolios.issubset(
            existing_portfolios
        ):
            selected = cases[source_key].get("selected_leg")
            if isinstance(selected, dict):
                cases[source_key]["entry_portfolios"] = entry_portfolios(
                    source_case,
                    selected,
                    station_bias_context(source_cases, source_case),
                )
        update_case(
            cases[source_key],
            source_case,
            weather,
            current_fifth,
            books=books,
            peak_timing=timing,
            now=now,
        )

    state = {
        "schema_version": SCHEMA_VERSION,
        "research_started_at_utc": started_at,
        "dynamic_heating_started_at_utc": dynamic_started_at,
        "updated_at_utc": now.replace(microsecond=0).isoformat(),
        "source_filename": SOURCE_FILENAME,
        "aviation_filename": AVIATION_FILENAME,
        "day_state_filename": DAY_STATE_FILENAME,
        "fifth_journal_filename": FIFTH_JOURNAL_FILENAME,
        "cases": cases,
        "dynamic_heating_cases": dynamic_cases,
        "observed_cases": observed_cases,
    }
    return state, opened, observations


def lane_pnl(case: dict[str, Any], lane_name: str) -> float | None:
    lanes = case.get("exit_lanes") if isinstance(case.get("exit_lanes"), dict) else {}
    lane = lanes.get(lane_name) if isinstance(lanes.get(lane_name), dict) else {}
    return fnum(lane.get("pnl_after_costs_usd"))


def grouped_hold_results(closed: list[dict[str, Any]]) -> dict[str, Any]:
    by_price: dict[str, list[float]] = defaultdict(list)
    by_weather: dict[str, list[float]] = defaultdict(list)
    by_evidence_mode: dict[str, list[float]] = defaultdict(list)
    by_city: dict[str, list[float]] = defaultdict(list)
    for case in closed:
        pnl = lane_pnl(case, "hold")
        if pnl is None:
            continue
        selected = case.get("selected_leg") if isinstance(case.get("selected_leg"), dict) else {}
        by_price[price_band(fnum(selected.get("entry_avg_ask")))].append(pnl)
        by_weather[str(case.get("entry_weather_diagnostic") or "unknown")].append(pnl)
        by_evidence_mode[
            str(case.get("entry_evidence_mode") or "FORECAST_OR_WEATHER_MISSING")
        ].append(pnl)
        by_city[str(case.get("city") or "unknown")].append(pnl)
    return {
        "by_entry_price": {key: pnl_stats(values) for key, values in sorted(by_price.items())},
        "by_entry_weather": {key: pnl_stats(values) for key, values in sorted(by_weather.items())},
        "by_entry_evidence_mode": {
            key: pnl_stats(values)
            for key, values in sorted(by_evidence_mode.items())
        },
        "by_city": {key: pnl_stats(values) for key, values in sorted(by_city.items())},
    }


def control_results(closed: list[dict[str, Any]]) -> dict[str, Any]:
    by_rank: dict[str, list[float]] = defaultdict(list)
    for case in closed:
        settlements = (
            case.get("settlement_token_prices")
            if isinstance(case.get("settlement_token_prices"), dict)
            else {}
        )
        for control in case.get("control_baskets", []):
            token = str(control.get("token_id") or "")
            settlement = fnum(settlements.get(token))
            shares = fnum(control.get("shares"))
            cost = fnum(control.get("entry_total_cost_usd"))
            if settlement is None or shares is None or cost is None:
                continue
            by_rank[f"rank_{int(fnum(control.get('rank')) or 0)}"].append(
                shares * settlement - cost
            )
    return {key: pnl_stats(values) for key, values in sorted(by_rank.items())}


def portfolio_results(closed: list[dict[str, Any]]) -> dict[str, Any]:
    by_portfolio: dict[str, list[float]] = defaultdict(list)
    unavailable = Counter()
    for case in closed:
        for name, portfolio in (case.get("entry_portfolios") or {}).items():
            value = fnum(portfolio.get("hold_pnl_after_costs_usd"))
            if value is None:
                unavailable[name] += 1
            else:
                by_portfolio[name].append(value)
    names = (
        "market_rank_1_exact",
        "market_rank_2_exact",
        "market_rank_3_exact",
        "exact_hotter_rank_3",
        "adjacent_split",
        "leader_no_plus_hotter_yes",
        "prior_bias_corrected_exact",
        "model_most_probable_exact",
        "cheap_upper_exact",
        "lower_adjacent_exact",
        "upper_adjacent_exact",
        "observed_current_yes_exact",
        "observed_plus_1_yes_exact",
        "observed_plus_2_yes_exact",
        "observed_current_no_exact",
    )
    return {
        name: {
            **pnl_stats(by_portfolio.get(name, [])),
            "unavailable_or_unsettled": unavailable.get(name, 0),
        }
        for name in names
    }


def dynamic_rotation_results(cases: list[dict[str, Any]]) -> dict[str, Any]:
    settled: list[float] = []
    replacements = 0
    attempted = 0
    for case in cases:
        lane = (
            case.get("dynamic_rotation_lane")
            if isinstance(case.get("dynamic_rotation_lane"), dict)
            else {}
        )
        replacements += len(lane.get("replacements") or [])
        history = (
            lane.get("observation_history_summary")
            if isinstance(lane.get("observation_history_summary"), dict)
            else {}
        )
        attempted += int(history.get("rotation_attempted") or 0)
        attempted += sum(
            observation.get("rotation_attempted") is True
            for observation in lane.get("observations") or []
            if isinstance(observation, dict)
        )
        value = fnum(lane.get("settlement_pnl_after_costs_usd"))
        if value is not None:
            settled.append(value)
    return {
        **pnl_stats(settled),
        "replacement_attempts": attempted,
        "completed_replacements": replacements,
        "paper_only": True,
        "entry_filter": False,
    }


def report(
    state: dict[str, Any],
    source_or_historical: dict[str, Any],
    opened: list[dict[str, Any]],
    observations: Counter,
) -> dict[str, Any]:
    historical = (
        source_or_historical
        if "groups" in source_or_historical and "cases" not in source_or_historical
        else historical_reference(
            source_or_historical.get("cases")
            if isinstance(source_or_historical.get("cases"), dict)
            else {}
        )
    )
    cases = list(state.get("cases", {}).values())
    dynamic_cases = list((state.get("dynamic_heating_cases") or {}).values())
    observed_cases = list((state.get("observed_cases") or {}).values())
    closed = [case for case in cases if case.get("status") == "SETTLED"]
    open_cases = [case for case in cases if case.get("status") != "SETTLED"]
    closed_pnl = [float(case.get("hold_settlement_pnl_usd") or 0.0) for case in closed]
    open_marks = [
        float(case["latest_mark_pnl_usd"])
        for case in open_cases
        if fnum(case.get("latest_mark_pnl_usd")) is not None
    ]
    lane_results_official = {
        lane: pnl_stats(
            [
                value
                for case in closed
                if (value := lane_pnl(case, lane)) is not None
            ]
        )
        for lane in ("quick", "profit_25", "profit_75", "hold")
    }
    lane_results_realized = {
        lane: pnl_stats(
            [
                value
                for case in cases
                if (value := lane_pnl(case, lane)) is not None
            ]
        )
        for lane in ("quick", "profit_25", "profit_75", "hold")
    }
    execution_proven = sum(
        bool((case.get("entry_execution_passport") or {}).get("fully_filled"))
        for case in cases
    )
    entry_evidence_counts = Counter(
        str(case.get("entry_evidence_mode") or "FORECAST_OR_WEATHER_MISSING")
        for case in cases
    )
    portfolio_comparison = portfolio_results(closed)
    three_equal_names = (
        "market_rank_1_exact",
        "market_rank_2_exact",
        "market_rank_3_exact",
    )
    return {
        "schema_version": "weatherbuck_v2_report_v1",
        "generated_at_utc": state["updated_at_utc"],
        "paper_only": True,
        "live_permission": False,
        "telegram_permission": False,
        "order_permission": False,
        "policy_ru": (
            "Три равные бумажные корзины по $1 на город: первая рыночная, "
            "соседняя вторая и более горячая третья. Старая третья корзина "
            "сохранена только как контроль, а не как денежный выбор."
        ),
        "basket_decision_policy": {
            "mode": "THREE_EQUAL_PAPER_LANES",
            "default_money_basket": None,
            "lanes": list(three_equal_names),
            "entry_filter": False,
            "legacy_control": "exact_hotter_rank_3",
        },
        "summary": {
            "prospective_cases": len(cases),
            "observed_city_cases": len(observed_cases),
            "opened_this_run": len(opened),
            "officially_closed": len(closed),
            "open": len(open_cases),
            "wins": sum(value > 0 for value in closed_pnl),
            "losses": sum(value < 0 for value in closed_pnl),
            "pnl_after_costs_usd": round(sum(closed_pnl), 6),
            "pnl_without_largest_winner_usd": (
                round(sum(closed_pnl) - max(closed_pnl), 6) if closed_pnl else 0.0
            ),
            "open_executable_mark_pnl_usd": round(sum(open_marks), 6),
            "open_with_current_mark": len(open_marks),
            "entry_execution_proven": execution_proven,
            "entry_execution_missing": len(cases) - execution_proven,
            "entry_evidence_modes": dict(sorted(entry_evidence_counts.items())),
            "observations_this_run": dict(observations),
        },
        "exit_comparison_officially_closed_cases": lane_results_official,
        "exit_lanes_realized_so_far": lane_results_realized,
        "hold_result_breakdown": grouped_hold_results(closed),
        "control_basket_comparison": control_results(closed),
        "three_equal_basket_comparison": {
            name: portfolio_comparison[name] for name in three_equal_names
        },
        "entry_portfolio_comparison": portfolio_comparison,
        "dynamic_weather_rotation_comparison": {
            "attached_to_standard_weatherbuck_2": dynamic_rotation_results(cases),
            "independent_rapid_heating_lane": dynamic_rotation_results(
                dynamic_cases
            ),
            "independent_cases": len(dynamic_cases),
            "meaning": (
                "The independent lane observes new source cases without changing "
                "the standard WeatherBuck 2 entry rule."
            ),
        },
        "historical_reference": historical,
        "cases": sorted(cases, key=lambda case: (str(case.get("date")), str(case.get("city")))),
        "observation_census": sorted(
            observed_cases,
            key=lambda case: (str(case.get("date")), str(case.get("city"))),
        ),
    }


def write(out: Path, state: dict[str, Any], payload: dict[str, Any], opened: list[dict[str, Any]]) -> None:
    atomic_json(out / STATE_FILENAME, state)
    atomic_json(out / REPORT_FILENAME, payload)
    if opened:
        with (out / JOURNAL_FILENAME).open("a", encoding="utf-8") as handle:
            for case in opened:
                handle.write(json.dumps(case, ensure_ascii=False, sort_keys=True) + "\n")
    summary = payload["summary"]
    historical = payload["historical_reference"]["groups"].get("hotter_rank_3_all", {})
    exits = payload["exit_comparison_officially_closed_cases"]
    portfolios = payload["entry_portfolio_comparison"]
    lines = [
        "# WeatherBuck 2: верхний край",
        "",
        "Отдельное бумажное исследование. Исходный WeatherBuck не изменён.",
        "",
        "## Новая независимая выборка",
        "",
        f"- случаев: `{summary['prospective_cases']}`",
        f"- официально закрыто: `{summary['officially_closed']}`",
        f"- побед / поражений: `{summary['wins']} / {summary['losses']}`",
        f"- результат после расходов: `${summary['pnl_after_costs_usd']}`",
        f"- без крупнейшего победителя: `${summary['pnl_without_largest_winner_usd']}`",
        f"- вход подтверждён стаканом: `{summary['entry_execution_proven']}`",
        "",
        "## Четыре параллельных способа входа",
        "",
        "| Способ | Закрыто | Результат | Без крупнейшего победителя |",
        "|---|---:|---:|---:|",
        *[
            (
                f"| {name} | {values['cases']} | ${values['pnl_after_costs_usd']} | "
                f"${values['pnl_without_largest_winner_usd']} |"
            )
            for name, values in portfolios.items()
        ],
        "",
        "## Сравнение выходов на официально закрытых случаях",
        "",
        "| Выход | Случаи | Результат | Без крупнейшего победителя |",
        "|---|---:|---:|---:|",
        (
            f"| Быстрый | {exits['quick']['cases']} | "
            f"${exits['quick']['pnl_after_costs_usd']} | "
            f"${exits['quick']['pnl_without_largest_winner_usd']} |"
        ),
        (
            f"| +25% | {exits['profit_25']['cases']} | "
            f"${exits['profit_25']['pnl_after_costs_usd']} | "
            f"${exits['profit_25']['pnl_without_largest_winner_usd']} |"
        ),
        (
            f"| +75% | {exits['profit_75']['cases']} | "
            f"${exits['profit_75']['pnl_after_costs_usd']} | "
            f"${exits['profit_75']['pnl_without_largest_winner_usd']} |"
        ),
        (
            f"| Удержание | {exits['hold']['cases']} | "
            f"${exits['hold']['pnl_after_costs_usd']} | "
            f"${exits['hold']['pnl_without_largest_winner_usd']} |"
        ),
        "",
        "## Историческая справка — не смешивается с новой выборкой",
        "",
        f"- случаев: `{historical.get('cases', 0)}`",
        f"- результат после расходов: `${historical.get('pnl_after_costs_usd', 0)}`",
        f"- без крупнейшего победителя: `${historical.get('pnl_without_largest_winner_usd', 0)}`",
        "",
        f"- правило: {payload['policy_ru']}",
        "- безопасность: только бумага; рабочие сделки, Telegram, риск и заявки не используются.",
        "",
    ]
    atomic_text(out / "WEATHERBUCK_2.md", "\n".join(lines))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument(
        "--closeout-only",
        action="store_true",
        help="update and settle existing paper cases without opening new ones",
    )
    args = parser.parse_args()
    run_at = datetime.now(timezone.utc)
    # The latest book files repeat a large weather passport on every token.
    # Stream them first, at the lowest RSS, and retain only the executable
    # fields consumed by this observer.
    books = load_compact_book_index(args.outputs, cutoff=run_at)
    trace_memory("compact_books_loaded")
    # The market-first source is also streamed one case at a time.  Full source
    # receipts remain immutable in SOURCE_FILENAME; the working view carries
    # every field consumed by WeatherBuck and a compact entry-weather receipt.
    source = load_source_working_view(args.outputs / SOURCE_FILENAME)
    trace_memory("source_working_view_loaded")
    # Historical results are a compact reference, not an input to the live
    # pass.  Build it before state mutation so the original 17 MB source tree
    # can be released before report serialization.
    historical = historical_reference(
        source.get("cases") if isinstance(source.get("cases"), dict) else {}
    )
    trace_memory("historical_built")
    prior = load_runtime_state_working_view(args.outputs / STATE_FILENAME)
    trace_memory("prior_loaded")
    # Release old duplicate cache rows before loading the other weather and
    # order-book inputs.  This is what keeps the service below its fixed memory
    # budget without increasing the limit.
    archived_runtime_observations: list[dict[str, Any]] = []
    compact_runtime_state(
        prior,
        archived_observations=archived_runtime_observations,
    )
    # Release objects removed by compaction before loading the book snapshots.
    # The service has a fixed 500 MB cgroup budget, so delaying collection until
    # after all inputs are loaded can transiently exceed the budget even though
    # the compact state itself is much smaller.
    gc.collect()
    trace_memory("prior_compacted")
    aviation = read_json(args.outputs / AVIATION_FILENAME)
    day_state = read_json(args.outputs / DAY_STATE_FILENAME)
    fifth_rows = read_jsonl(args.outputs / FIFTH_JOURNAL_FILENAME)
    peak_timing = read_json(args.outputs / PEAK_TIMING_FILENAME)
    hko_official = read_json(args.outputs / HKO_OFFICIAL_FILENAME)
    trace_memory("all_inputs_loaded")
    state, opened, observations = build(
        source,
        prior,
        aviation=aviation,
        day_state=day_state,
        fifth_rows=fifth_rows,
        peak_timing=peak_timing,
        book_index=books,
        hko_official=hko_official,
        now=run_at,
        allow_new_entries=not args.closeout_only,
    )
    trace_memory("state_built")
    # Each input may contain many full book levels or weather rows.  The
    # durable evidence is now in ``state`` and canonical journals; retaining
    # all inputs while encoding both state and report caused avoidable peaks on
    # the 1 GB observer.  This is cache release, not evidence deletion.
    del source, prior, aviation, day_state, fifth_rows, peak_timing, books
    gc.collect()
    trace_memory("inputs_released")
    compact_runtime_state(
        state,
        archived_observations=archived_runtime_observations,
    )
    archive_result = archive_runtime_observations(
        args.outputs,
        archived_runtime_observations,
    )
    state.setdefault("runtime_compaction", {})["latest_archive_batch"] = archive_result
    payload = report(state, historical, opened, observations)
    trace_memory("report_built")
    write(args.outputs, state, payload, opened)
    trace_memory("canonical_outputs_written")
    # The city-passport join only consumes the durable report payload.  Drop
    # the much larger mutable state graph and build-only collections before
    # loading the early-value report; otherwise those independent decoded JSON
    # trees overlap and push the fixed 500 MB paper observer to its cgroup cap.
    del state, historical, opened, observations, archived_runtime_observations
    gc.collect()
    trace_memory("post_write_state_released")
    # Learning passports consume reports already produced by the paper system.
    # They are intentionally written after the canonical state and cannot feed
    # an entry, exit, Telegram alert, live order, risk, or orders path.
    city_passports = build_city_passports(
        read_json(args.outputs / "WEATHERBUCK_EARLY_VALUE.json"),
        payload,
    )
    trace_memory("city_passports_built")
    atomic_json(args.outputs / "WEATHERBUCK2_CITY_PASSPORTS.json", city_passports)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
