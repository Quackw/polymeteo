#!/usr/bin/env python3
"""Incremental, paper-only fifth-layer aviation weather observer."""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

try:
    from core.aviation_weather_decision import AviationWeatherSnapshot, evaluate_aviation_weather
except ModuleNotFoundError:
    from aviation_weather_decision import AviationWeatherSnapshot, evaluate_aviation_weather


SCHEMA = "aviation_weather_shadow_v1"
SAFETY = {
    "shadow_only": True,
    "paper_only": True,
    "orders_sent": False,
    "telegram_sent": False,
    "risk_limits_changed": False,
    "live_flags_changed": False,
}


def _load(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _parse_time(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _with_observed_trend(
    snapshot: AviationWeatherSnapshot,
    history: dict[str, dict[str, Any]],
) -> AviationWeatherSnapshot:
    key = f"{snapshot.icao}|{snapshot.local_date}"
    previous = history.get(key) or {}
    current_time = _parse_time(snapshot.observed_at_utc)
    previous_time = _parse_time(str(previous.get("observed_at_utc") or ""))
    previous_temp = previous.get("current_temp_c")
    updates: dict[str, float] = {}
    if (
        current_time is not None
        and previous_time is not None
        and snapshot.current_temp_c is not None
        and previous_temp is not None
    ):
        elapsed = (current_time - previous_time).total_seconds() / 60.0
        change = snapshot.current_temp_c - float(previous_temp)
        if 5 <= elapsed <= 90:
            updates["observation_cadence_minutes"] = elapsed
        if 5 <= elapsed <= 22:
            updates["trend_15m_c"] = change
        if 15 <= elapsed <= 45:
            updates["trend_30m_c"] = change
        if 35 <= elapsed <= 90:
            updates["trend_60m_c"] = change
        if 15 <= elapsed <= 45:
            previous_cloud = previous.get("cloud_cover_pct")
            previous_shortwave = previous.get("shortwave_wm2")
            if snapshot.cloud_cover_pct is not None and previous_cloud is not None:
                updates["cloud_cover_change_30m_pct"] = (
                    snapshot.cloud_cover_pct - float(previous_cloud)
                )
            if snapshot.shortwave_wm2 is not None and previous_shortwave is not None:
                updates["shortwave_change_30m_wm2"] = (
                    snapshot.shortwave_wm2 - float(previous_shortwave)
                )
    if current_time is not None and snapshot.current_temp_c is not None:
        if previous_time is None or current_time > previous_time:
            history[key] = {
                "observed_at_utc": snapshot.observed_at_utc,
                "current_temp_c": snapshot.current_temp_c,
                "cloud_cover_pct": snapshot.cloud_cover_pct,
                "shortwave_wm2": snapshot.shortwave_wm2,
            }
    return replace(snapshot, **updates) if updates else snapshot


def merge_cutoff_safe_enrichment(
    row: dict[str, Any],
    enrichment: dict[str, Any],
) -> dict[str, Any]:
    if not enrichment:
        return row
    enrichment_cutoff = _parse_time(str(enrichment.get("source_cutoff_utc") or ""))
    book_cutoff = _parse_time(str(row.get("captured_at_utc") or ""))
    if not enrichment_cutoff or not book_cutoff or enrichment_cutoff > book_cutoff:
        return row
    merged = dict(row)
    model = dict(merged.get("model_features") or {})
    model["aviation_weather"] = dict(enrichment.get("fields") or {})
    merged["model_features"] = model
    return merged


def run(args: argparse.Namespace) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    state = _load(args.state, {
        "schema_version": SCHEMA,
        "cursors": {},
        "seen": [],
        "verdict_counts": {},
        "observation_history": {},
        "initialized_at_eof": None,
        "safety": SAFETY,
    })
    seen = set(state.get("seen") or ())
    verdict_counts = Counter(state.get("verdict_counts") or {})
    history = dict(state.get("observation_history") or {})
    journal_rows: list[dict[str, Any]] = []
    enrichment_payload = _load(getattr(args, "enrichment", Path("")), {})
    enrichment_rows = enrichment_payload.get("rows") or {}

    for book in args.books:
        book = Path(book)
        offset = int((state.get("cursors") or {}).get(str(book), 0))
        if not book.exists():
            continue
        if args.initialize_at_eof and not state.get("initialized_at_eof"):
            offset = book.stat().st_size
        if offset > book.stat().st_size:
            offset = 0
        committed_offset = offset
        with book.open("rb") as stream:
            stream.seek(offset)
            while True:
                raw_line = stream.readline()
                if not raw_line:
                    break
                if not raw_line.endswith(b"\n"):
                    break
                committed_offset = stream.tell()
                try:
                    row = json.loads(raw_line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                facts = row.get("weather_facts") or {}
                if row.get("side") != "YES" or not facts.get("date_aligned"):
                    continue
                observation_key = (
                    facts.get("observation_utc")
                    or facts.get("weather_snapshot_utc")
                    or row.get("captured_at_utc")
                )
                key = "|".join(str(value or "") for value in (
                    row.get("icao"), row.get("local_date"), observation_key,
                ))
                if key in seen:
                    continue
                seen.add(key)
                enrichment = enrichment_rows.get(str(row.get("icao") or "")) or {}
                row = merge_cutoff_safe_enrichment(row, enrichment)
                snapshot = AviationWeatherSnapshot.from_mapping(row)
                snapshot = _with_observed_trend(snapshot, history)
                decision = evaluate_aviation_weather(snapshot, max_source_age_minutes=args.max_source_age_minutes)
                verdict_counts[decision.verdict] += 1
                journal_rows.append({
                    "schema_version": SCHEMA,
                    "recorded_at_utc": now,
                    "city": snapshot.city,
                    "icao": snapshot.icao,
                    "local_date": snapshot.local_date,
                    "source_cutoff_utc": snapshot.source_cutoff_utc,
                    "weather_snapshot": snapshot.__dict__,
                    "decision": decision.to_dict(),
                    "safety": SAFETY,
                })
            state.setdefault("cursors", {})[str(book)] = committed_offset

    if args.initialize_at_eof and not state.get("initialized_at_eof"):
        state["initialized_at_eof"] = now
    if journal_rows:
        args.journal.parent.mkdir(parents=True, exist_ok=True)
        with args.journal.open("a", encoding="utf-8") as stream:
            for row in journal_rows:
                stream.write(json.dumps(row, ensure_ascii=False, default=list) + "\n")
    state["seen"] = list(seen)[-50000:]
    state["verdict_counts"] = dict(verdict_counts)
    state["observation_history"] = history
    state["updated_at_utc"] = now
    state["safety"] = SAFETY
    _write_json(args.state, state)
    report = {
        "schema_version": SCHEMA,
        "generated_at_utc": now,
        "prospective_started_at_utc": state.get("initialized_at_eof"),
        "new_decisions": len(journal_rows),
        "total_decisions": sum(verdict_counts.values()),
        "verdict_counts": dict(verdict_counts),
        "variable_coverage": {
            group: sum(group in row["decision"]["available_variable_groups"] for row in journal_rows)
            for group in (
                "temperature_trajectory", "temperature_trend", "surface_energy",
                "moisture", "convection_precipitation", "mixing_advection", "remaining_gain",
            )
        },
        "decision": "collect_prospective_evidence",
        "safety": SAFETY,
    }
    _write_json(args.report, report)
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--book-dir", action="append", default=[])
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--initialize-at-eof", action="store_true")
    parser.add_argument("--max-source-age-minutes", type=float, default=20.0)
    parser.add_argument("--enrichment", type=Path)
    parsed = parser.parse_args()
    parsed.books = []
    for directory in parsed.book_dir:
        parsed.books.extend(sorted(Path(directory).glob("books_*.jsonl")))
    return parsed


if __name__ == "__main__":
    print(json.dumps(run(parse_args()), ensure_ascii=False, indent=2, sort_keys=True))
