#!/usr/bin/env python3
"""Persist first-seen official daily maxima and later provider revisions.

This observer is evidence-only.  It consumes WU payloads already downloaded by
the project, so it adds no API load and grants no settlement or trade permission.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"
NAME = re.compile(r"(?P<station>[A-Z0-9]{4})[_-](?P<date>\d{4}-?\d{2}-?\d{2})$")


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return None


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def payload_max(payload: Any) -> tuple[float | None, str | None, list[str]]:
    rows = payload.get("observations") if isinstance(payload, dict) else None
    values: list[tuple[float, dict[str, Any]]] = []
    identities: set[str] = set()
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        value = fnum(row.get("temp"))
        if value is not None:
            values.append((value, row))
        identity = str(row.get("obs_id") or row.get("stationID") or "").strip()
        if identity:
            identities.add(identity)
    if not values:
        return None, None, sorted(identities)
    maximum = max(value for value, _ in values)
    first = next(row for value, row in values if value == maximum)
    stamp = fnum(first.get("valid_time_gmt"))
    observed_at = datetime.fromtimestamp(stamp, timezone.utc).replace(microsecond=0).isoformat() if stamp is not None else None
    return maximum, observed_at, sorted(identities)


def revision_event(previous: dict[str, Any] | None, evidence: dict[str, Any], seen_at: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
    maximum = fnum(evidence.get("maximum_native"))
    if maximum is None:
        return previous or {}, None
    old = fnum((previous or {}).get("maximum_native"))
    if old is not None and abs(old - maximum) < 1e-9:
        row = dict(previous or {})
        row["last_confirmed_at_utc"] = seen_at
        return row, None
    initial = old is None
    event = {
        "schema_version": "official_max_revision_event_v1",
        "provider": evidence.get("provider"),
        "station": evidence.get("station"),
        "date": evidence.get("date"),
        "unit": evidence.get("unit") or "provider_native",
        "previous_maximum_native": old,
        "maximum_native": maximum,
        "provider_observation_at_utc": evidence.get("provider_observation_at_utc"),
        "observed_by_system_at_utc": seen_at,
        "event": "first_observed_baseline" if initial else ("maximum_increased" if maximum > old else "maximum_revised_down"),
        "causal_strategy_eligible": not initial,
        "decision_influence": False,
        "settlement_permission": False,
        "source_file": evidence.get("source_file"),
        "source_identity": evidence.get("source_identity") or [],
    }
    state = dict(event)
    state["first_observed_by_journal_at_utc"] = (previous or {}).get("first_observed_by_journal_at_utc") or seen_at
    state["last_changed_at_utc"] = seen_at
    return state, event


def discover_wu_payloads(
    outputs: Path, scan_cache: dict[str, Any] | None = None, stats: dict[str, int] | None = None
) -> Iterable[dict[str, Any]]:
    # The project may retain several snapshots of the same provider-day in
    # different capture folders.  Replaying all of them would manufacture
    # revisions on every run.  Only the newest saved payload is current input;
    # real changes are detected against the persistent state below.
    latest: dict[tuple[str, str], Path] = {}
    for path in sorted(outputs.glob("peak_shift_wu_raw_*/*.json")):
        match = NAME.search(path.stem.upper())
        if not match:
            continue
        raw_date = match.group("date")
        date = raw_date if "-" in raw_date else f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:]}"
        key = (match.group("station"), date)
        previous = latest.get(key)
        if previous is None or path.stat().st_mtime_ns > previous.stat().st_mtime_ns:
            latest[key] = path
    cache = scan_cache if isinstance(scan_cache, dict) else {}
    counters = stats if isinstance(stats, dict) else {}
    for (station, date), path in sorted(latest.items()):
        stat = path.stat()
        cache_key = str(path)
        cached = cache.get(cache_key) if isinstance(cache.get(cache_key), dict) else {}
        evidence = cached.get("evidence") if isinstance(cached.get("evidence"), dict) else None
        if cached.get("mtime_ns") == stat.st_mtime_ns and cached.get("size") == stat.st_size and evidence:
            counters["cache_hits"] = counters.get("cache_hits", 0) + 1
            yield evidence
            continue
        counters["cache_misses"] = counters.get("cache_misses", 0) + 1
        maximum, observed_at, identities = payload_max(read_json(path))
        if maximum is not None:
            evidence = {
                "provider": "Wunderground",
                "station": station,
                "date": date,
                "maximum_native": maximum,
                "provider_observation_at_utc": observed_at,
                "source_identity": identities,
                "source_file": str(path),
            }
            cache[cache_key] = {"mtime_ns": stat.st_mtime_ns, "size": stat.st_size, "evidence": evidence}
            yield evidence


def append_events(path: Path, events: list[dict[str, Any]]) -> None:
    if not events:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for event in events:
            handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUTPUTS)
    args = parser.parse_args()
    state_path = args.outputs / "official_max_revision_state.json"
    scan_cache_path = args.outputs / "official_max_revision_scan_cache.json"
    journal_path = args.outputs / "official_max_revision_journal.jsonl"
    state = read_json(state_path)
    state = state if isinstance(state, dict) else {}
    scan_cache = read_json(scan_cache_path)
    scan_cache = scan_cache if isinstance(scan_cache, dict) else {}
    scan_stats: dict[str, int] = {}
    seen_at = now_utc()
    events = []
    scanned = 0
    for evidence in discover_wu_payloads(args.outputs, scan_cache, scan_stats):
        scanned += 1
        key = "|".join(str(evidence.get(name) or "") for name in ("provider", "station", "date"))
        updated, event = revision_event(state.get(key) if isinstance(state.get(key), dict) else None, evidence, seen_at)
        state[key] = updated
        if event:
            events.append(event)
    append_events(journal_path, events)
    atomic_json(state_path, state)
    atomic_json(scan_cache_path, scan_cache)
    summary = {
        "schema_version": "official_max_revision_summary_v1",
        "generated_at_utc": seen_at,
        "payloads_scanned": scanned,
        "payload_cache_hits": scan_stats.get("cache_hits", 0),
        "payload_cache_misses": scan_stats.get("cache_misses", 0),
        "tracked_provider_days": len(state),
        "new_revision_events": len(events),
        "downward_revisions": sum(row["event"] == "maximum_revised_down" for row in events),
        "decision_influence": False,
    }
    atomic_json(args.outputs / "official_max_revision_summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
