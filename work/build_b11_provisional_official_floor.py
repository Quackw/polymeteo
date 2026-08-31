#!/usr/bin/env python3
"""Capture a timestamped provisional WU physical floor for quarantined cities."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
PM = Path("/opt/polymeteo_executor") if Path("/opt/polymeteo_executor").exists() else Path("/Users/mac/Projects/polymeteo")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(PM) not in sys.path:
    sys.path.insert(0, str(PM))


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def latest_book_rows(path: Path) -> list[dict[str, Any]]:
    """Return only the current atomic ladder generation.

    The append-only daily journal is intentionally not a fallback here.  It is
    several gigabytes per day and a historical row is not proof of a current
    executable book.  If the current atomic snapshot is missing or malformed,
    the B11 observer must retain the weather fact and report no current book.
    """
    payload = read_json(path)
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return []
    return [row for row in rows if isinstance(row, dict)]


def observation_local_date(observation: dict[str, Any], timezone_name: str) -> str:
    stamp = fnum(observation.get("valid_time_gmt"))
    if stamp is None:
        return ""
    return datetime.fromtimestamp(stamp, timezone.utc).astimezone(ZoneInfo(timezone_name)).date().isoformat()


def summarize_payload(
    payload: dict[str, Any],
    local_date: str,
    timezone_name: str,
    expected_obs_ids: Iterable[str] = (),
) -> dict[str, Any]:
    observations = [row for row in payload.get("observations", []) if isinstance(row, dict)]
    scoped = [row for row in observations if observation_local_date(row, timezone_name) in {"", local_date}]
    expected = {str(value).strip().upper() for value in expected_obs_ids if str(value).strip()}
    actual_ids = {str(row.get("obs_id") or "").strip().upper() for row in scoped if str(row.get("obs_id") or "").strip()}
    actual_names = sorted({str(row.get("obs_name") or "").strip() for row in scoped if str(row.get("obs_name") or "").strip()})
    identity = {
        "expected_obs_ids": sorted(expected),
        "actual_obs_ids": sorted(actual_ids),
        "actual_obs_names": actual_names,
    }
    if expected and (not actual_ids or not actual_ids.issubset(expected)):
        return {
            "status": "SOURCE_IDENTITY_MISMATCH",
            "provisional_official_max_c": None,
            "source_identity": identity,
        }
    values = [(fnum(row.get("temp")), row) for row in scoped]
    values = [(value, row) for value, row in values if value is not None]
    if not values:
        return {
            "status": str(payload.get("error") or "NO_DATA"),
            "provisional_official_max_c": None,
            "source_identity": identity,
        }
    maximum = max(value for value, _ in values)
    first = next(row for value, row in values if value == maximum)
    observed_at = fnum(first.get("valid_time_gmt"))
    return {
        "status": "OK",
        "provisional_official_max_c": maximum,
        "source_observation_at_utc": (
            datetime.fromtimestamp(observed_at, timezone.utc).replace(microsecond=0).isoformat()
            if observed_at is not None else None
        ),
        "observation_count": len(scoped),
        "source_station_name": first.get("obs_name"),
        "source_station_id": first.get("obs_id"),
        "source_identity": identity,
    }


def update_state(state: dict[str, Any], station: str, local_date: str, summary: dict[str, Any], seen_at: str) -> dict[str, Any]:
    key = f"{station}|{local_date}"
    previous = state.get(key) if isinstance(state.get(key), dict) else {}
    if summary.get("status") == "SOURCE_IDENTITY_MISMATCH":
        return {
            "station": station,
            "date": local_date,
            "provisional_official_max_c": None,
            "evidence_available_at_utc": None,
            "identity_checked_at_utc": seen_at,
            "source_identity": summary.get("source_identity"),
            "status": "source_identity_mismatch_quarantined",
        }
    maximum = fnum(summary.get("provisional_official_max_c"))
    previous_max = fnum(previous.get("provisional_official_max_c"))
    if maximum is None:
        return previous
    if previous_max is None or maximum > previous_max:
        return {
            "station": station,
            "date": local_date,
            "provisional_official_max_c": maximum,
            "evidence_available_at_utc": seen_at,
            "source_observation_at_utc": summary.get("source_observation_at_utc"),
            "source_station_name": summary.get("source_station_name"),
            "source_station_id": summary.get("source_station_id"),
            "source_identity": summary.get("source_identity"),
            "status": "provisional_not_final",
        }
    previous["last_confirmed_at_utc"] = seen_at
    return previous


def exact_yes_book(books: Iterable[dict[str, Any]], station: str, local_date: str, bucket: int) -> dict[str, Any] | None:
    matches = [
        row for row in books
        if str(row.get("icao") or row.get("station") or "").upper() == station
        and row.get("local_date") == local_date
        and row.get("side") == "YES"
        and fnum(row.get("bucket_c_normalized") or row.get("bucket_c")) == float(bucket)
        and row.get("token_id")
    ]
    if not matches:
        return None
    matches.sort(key=lambda row: str(row.get("captured_at_utc") or ""))
    return matches[-1]


def candidate_from_state(state_row: dict[str, Any], book: dict[str, Any] | None, city: str) -> dict[str, Any]:
    station = str(state_row.get("station") or "")
    local_date = str(state_row.get("date") or "")
    maximum = fnum(state_row.get("provisional_official_max_c"))
    bucket = int(round(maximum)) if maximum is not None else None
    key = f"{station}|{local_date}|B11_PROVISIONAL_OFFICIAL_FLOOR|{bucket}"
    row = {
        "schema_version": "b11_provisional_official_floor_v1",
        "signal_key": key,
        "station": station,
        "city": city,
        "date": local_date,
        "side": "YES",
        "bucket": bucket,
        "provisional_official_max_c": maximum,
        "final_settlement_max_c": None,
        "evidence_available_at_utc": state_row.get("evidence_available_at_utc"),
        "first_strategy_eligible_at_utc": state_row.get("evidence_available_at_utc"),
        "source_observation_at_utc": state_row.get("source_observation_at_utc"),
        "source": {
            "official_provider": "Wunderground",
            "evidence_type": "provisional_official_physical_floor",
            "settlement_permission": False,
            "station_name": state_row.get("source_station_name"),
            "station_id": state_row.get("source_station_id"),
            "identity": state_row.get("source_identity"),
        },
        "paper_only": True,
        "telegram_sent": False,
        "order_sent": False,
        "decision_permission": "may_nominate_B06_shadow_only",
        "status": "waiting_for_exact_bucket_book",
    }
    if book:
        row.update({
            "token_id": str(book.get("token_id")),
            "event_url": book.get("event_url"),
            "latest_book_at_utc": book.get("captured_at_utc"),
            "status": "shadow_candidate_ready",
        })
    return row


def fetch_wu(station: str, local_date: str) -> dict[str, Any]:
    from project_config import WU_HISTORY_API_KEY
    from core.project_runtime import fetch_text
    from work.wu_registry import WU_META, observation_url

    if not WU_HISTORY_API_KEY or station not in WU_META:
        return {"error": "WU configuration missing", "observations": []}
    meta = WU_META[station]
    compact = local_date.replace("-", "")
    url = (
        observation_url(meta, "historical")
        +
        f"?apiKey={WU_HISTORY_API_KEY}&units={meta['units']}&startDate={compact}&endDate={compact}"
    )
    raw = fetch_text(url, timeout=20, retries=1, retry_delay=1, source="B11ProvisionalFloor", log_failures=False)
    if not raw:
        return {"error": "empty response", "observations": []}
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        return {"error": f"JSONDecodeError: {exc}", "observations": []}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--config", type=Path, default=ROOT / "config" / "b11_provisional_official_floor.json")
    parser.add_argument("--payload", type=Path, help="Offline WU payload for one configured station")
    args = parser.parse_args()

    config = read_json(args.config)
    state_path = args.outputs / "b11_provisional_official_floor_state.json"
    state = read_json(state_path)
    seen_at = now_utc()
    rows = []
    book_snapshot_path = args.outputs / "temperature_ladder_books" / "latest.json"
    books = latest_book_rows(book_snapshot_path)

    for station, meta in config.get("stations", {}).items():
        if not meta.get("enabled"):
            continue
        timezone_name = str(meta.get("timezone") or "UTC")
        # The output and downstream book journal are keyed by the requested
        # market date.  Using the station's current local date here erased the
        # previous day's candidate after local midnight in eastern timezones.
        local_date = args.run_date
        payload = read_json(args.payload) if args.payload else fetch_wu(station, local_date)
        summary = summarize_payload(
            payload,
            local_date,
            timezone_name,
            meta.get("expected_obs_ids") or [station],
        )
        updated = update_state(state, station, local_date, summary, seen_at)
        if updated:
            state[f"{station}|{local_date}"] = updated
            maximum = fnum(updated.get("provisional_official_max_c"))
            if maximum is None:
                continue
            bucket = int(round(maximum)) if maximum is not None else -999
            # One current atomic generation is sufficient for a current book.
            # Never scan the multi-gigabyte append-only journal or revive an old
            # executable quote when the latest generation lacks this bucket.
            book = exact_yes_book(books, station, local_date, bucket)
            rows.append(candidate_from_state(updated, book, str(meta.get("city") or station)))

    atomic_json(state_path, state)
    report = {
        "summary": {
            "generated_at_utc": seen_at,
            "candidate_count": len(rows),
            "ready_count": sum(row.get("status") == "shadow_candidate_ready" for row in rows),
            "identity_quarantined_count": sum(
                row.get("status") == "source_identity_mismatch_quarantined"
                for row in state.values() if isinstance(row, dict) and row.get("date") == args.run_date
            ),
            "policy": "provisional WU floor may nominate B06 shadow; final settlement remains separate",
        },
        "rows": rows,
    }
    atomic_json(args.outputs / f"b11_provisional_official_floor_{args.run_date}.json", report)
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
