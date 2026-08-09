#!/usr/bin/env python3
"""Capture one-city atomic books immediately after a station-day max jump.

This is an evidence-only paper/shadow contour.  A request from the fast WU
observer is merely a trigger: this worker independently rebuilds the exact
station/date weather passport and market ladder, then verifies a same-
generation four-role atomic snapshot.  It never selects a strategy, opens a
position, sends Telegram, changes risk, or places an order.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sys
from typing import Any, Callable
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.atomic_probability_passport import build_atomic_probability_passport
from forecast.normal_bucket_probabilities import load_normal_error_calibration
from work.capture_temperature_ladder_books import capture as capture_ladder
from work.wu_registry import WU_META


SCHEMA_VERSION = "station_max_jump_atomic_v1"
REQUEST_SCHEMA_VERSION = "station_max_jump_atomic_request_v1"
MAX_REQUESTS_PER_RUN = 4
REQUIRED_ROLES = (
    "current_yes", "current_no", "higher_step_1_yes", "higher_step_2_yes",
)
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def append_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def atomic_gzip_json(path: Path, payload: Any) -> None:
    """Persist complete replay evidence compactly before pruning temp files."""

    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    with incoming.open("wb") as raw:
        with gzip.GzipFile(
            filename="", mode="wb", fileobj=raw, compresslevel=6, mtime=0,
        ) as compressed:
            compressed.write(
                json.dumps(
                    payload, ensure_ascii=False, sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8") + b"\n"
            )
        raw.flush()
        os.fsync(raw.fileno())
    os.replace(incoming, path)


def read_state(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def request_errors(request: dict[str, Any], reference: datetime) -> list[str]:
    errors: list[str] = []
    station = str(request.get("station") or "").upper()
    local_date = str(request.get("local_date") or "")
    previous_max = _number(request.get("previous_max_native"))
    new_max = _number(request.get("new_max_native"))
    observed = _time(request.get("observed_at_utc"))
    captured = _time(request.get("captured_at_utc"))
    if request.get("schema_version") != REQUEST_SCHEMA_VERSION:
        errors.append("request_schema_mismatch")
    if station not in WU_META or station == "HKO":
        errors.append("station_not_supported")
    if not local_date:
        errors.append("local_date_missing")
    else:
        try:
            datetime.fromisoformat(local_date)
        except ValueError:
            errors.append("local_date_invalid")
    if previous_max is None or new_max is None or new_max <= previous_max:
        errors.append("station_max_did_not_advance")
    expected_unit = (
        "F" if station in WU_META and WU_META[station]["units"] == "e" else "C"
    )
    if str(request.get("native_unit") or "") != expected_unit:
        errors.append("native_unit_mismatch")
    if str(request.get("market_unit") or "") != expected_unit:
        errors.append("market_unit_mismatch")
    if observed is None or captured is None:
        errors.append("causal_clock_missing")
    else:
        if observed > captured:
            errors.append("observation_after_trigger_capture")
        if captured > reference:
            errors.append("trigger_capture_in_future")
        if station in WU_META and (
            observed.astimezone(ZoneInfo(WU_META[station]["timezone"]))
            .date().isoformat() != local_date
        ):
            errors.append("observation_local_date_mismatch")
    if request.get("decision_influence") is not False:
        errors.append("trigger_decision_influence_not_false")
    if request.get("paper_only") is not True:
        errors.append("trigger_not_paper_only")
    request_id = str(request.get("request_id") or "")
    if len(request_id) != 64:
        errors.append("request_id_invalid")
    else:
        identity = {
            "station": station,
            "local_date": local_date,
            "previous_max_native": previous_max,
            "new_max_native": new_max,
            "observed_at_utc": str(request.get("observed_at_utc") or ""),
            "captured_at_utc": str(request.get("captured_at_utc") or ""),
        }
        expected_id = hashlib.sha256(
            json.dumps(identity, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        if request_id != expected_id:
            errors.append("request_identity_hash_mismatch")
    return sorted(set(errors))


def read_request_tail(
    path: Path, offset: int, limit: int,
) -> tuple[list[dict[str, Any]], int, list[dict[str, Any]]]:
    """Read only complete JSONL records and never skip a partial EOF line."""

    if not path.exists():
        return [], offset, []
    size = path.stat().st_size
    if offset < 0 or offset > size:
        offset = 0
    rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    cursor = offset
    with path.open("rb") as handle:
        handle.seek(offset)
        while len(rows) + len(failures) < max(0, limit):
            start = handle.tell()
            raw = handle.readline()
            if not raw or not raw.endswith(b"\n"):
                cursor = start
                break
            cursor = handle.tell()
            try:
                value = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                failures.append({
                    "status": "BROKEN",
                    "reason": "request_json_invalid",
                    "journal_offset": start,
                    "safety": dict(SAFETY),
                })
                continue
            if not isinstance(value, dict):
                failures.append({
                    "status": "BROKEN",
                    "reason": "request_not_object",
                    "journal_offset": start,
                    "safety": dict(SAFETY),
                })
                continue
            rows.append(value)
    return rows, cursor, failures


def build_atomic(source: dict[str, Any], reference: datetime) -> dict[str, Any]:
    return build_atomic_probability_passport(
        source,
        calibration_loader=lambda station, local_date: load_normal_error_calibration(
            station, target_local_date=local_date,
        ),
        reference_utc=reference,
        max_snapshot_age_minutes=20.0,
    )


def validate_atomic(
    atomic: dict[str, Any], request: dict[str, Any],
) -> tuple[str, list[str], dict[str, Any] | None]:
    station = str(request.get("station") or "").upper()
    local_date = str(request.get("local_date") or "")
    events = [
        row for row in atomic.get("events") or []
        if isinstance(row, dict)
        and str(row.get("icao") or "").upper() == station
        and str(row.get("local_date") or "") == local_date
    ]
    reasons: list[str] = []
    if len(events) != 1:
        reasons.append("exact_station_date_event_missing_or_duplicate")
        return "BROKEN", reasons, events[0] if events else None
    event = events[0]
    if event.get("source_status") != "complete":
        reasons.append("atomic_event_source_incomplete")
    generation = str(event.get("capture_generation_id") or "")
    if not generation or generation != str(atomic.get("capture_generation_id") or ""):
        reasons.append("atomic_generation_mismatch")
    trigger_capture = _time(request.get("captured_at_utc"))
    event_capture = _time(event.get("captured_at_utc"))
    if event_capture is None:
        reasons.append("atomic_capture_time_missing")
    elif trigger_capture is not None and event_capture < trigger_capture:
        reasons.append("atomic_capture_precedes_station_max_trigger")
    weather = event.get("weather") if isinstance(event.get("weather"), dict) else {}
    running_c = _number(weather.get("running_daily_max_c"))
    new_native = _number(request.get("new_max_native"))
    new_c = (
        (new_native - 32.0) * 5.0 / 9.0
        if new_native is not None and request.get("native_unit") == "F"
        else new_native
    )
    if running_c is None or new_c is None or running_c + 1e-6 < new_c:
        reasons.append("atomic_weather_does_not_include_trigger_max")
    roles = event.get("ladder_roles") if isinstance(event.get("ladder_roles"), dict) else {}
    for role in REQUIRED_ROLES:
        quote = roles.get(role) if isinstance(roles.get(role), dict) else {}
        if quote.get("present") is not True:
            reasons.append(f"required_role_missing:{role}")
        elif str(quote.get("capture_generation_id") or "") != generation:
            reasons.append(f"required_role_generation_mismatch:{role}")
    status = "PROVEN" if not reasons else "NO_EVIDENCE"
    return status, sorted(set(reasons)), event


def process_request(
    request: dict[str, Any],
    *,
    cache: Path,
    output_dir: Path,
    reference: datetime,
    workers: int,
    timeout: float,
    ladder_capture: Callable[..., dict[str, Any]] = capture_ladder,
    atomic_builder: Callable[[dict[str, Any], datetime], dict[str, Any]] = build_atomic,
) -> dict[str, Any]:
    errors = request_errors(request, reference)
    request_id = str(request.get("request_id") or "missing")
    station = str(request.get("station") or "").upper()
    local_date = str(request.get("local_date") or "")
    if errors:
        return {
            "schema_version": SCHEMA_VERSION,
            "request_id": request_id,
            "station": station,
            "local_date": local_date,
            "status": "BROKEN",
            "reasons": errors,
            "processed_at_utc": reference.isoformat(),
            "safety": dict(SAFETY),
        }
    capture_dir = output_dir / "captures" / request_id
    books_dir = capture_dir / "books"
    try:
        ladder_summary = ladder_capture(
            cache,
            books_dir,
            workers,
            timeout,
            {local_date},
            {station},
            None,
            None,
        )
        source = json.loads((books_dir / "latest.json").read_text(encoding="utf-8"))
        atomic = atomic_builder(source, reference)
        atomic["event_trigger"] = {
            "schema_version": REQUEST_SCHEMA_VERSION,
            "request_id": request_id,
            "station": station,
            "local_date": local_date,
            "observed_at_utc": request.get("observed_at_utc"),
            "captured_at_utc": request.get("captured_at_utc"),
            "previous_max_native": request.get("previous_max_native"),
            "new_max_native": request.get("new_max_native"),
            "decision_influence": False,
        }
        atomic_json(capture_dir / "atomic.json", atomic)
        status, reasons, event = validate_atomic(atomic, request)
        bundle_path = capture_dir / "evidence_bundle.json.gz"
        atomic_gzip_json(bundle_path, {
            "schema_version": "station_max_jump_atomic_evidence_bundle_v1",
            "request": request,
            "ladder_summary": ladder_summary,
            "ladder_latest": source,
            "atomic_probability_passport": atomic,
            "validation": {"status": status, "reasons": reasons},
            "safety": dict(SAFETY),
        })
        # The gzip bundle contains every causal input and output needed for
        # replay.  Remove only the duplicate uncompressed working tree after
        # the bundle is durably replaced; failures retain the temp evidence.
        shutil.rmtree(books_dir)
        (capture_dir / "atomic.json").unlink()
    except Exception as exc:  # fail closed and retain an auditable result
        return {
            "schema_version": SCHEMA_VERSION,
            "request_id": request_id,
            "station": station,
            "local_date": local_date,
            "status": "BROKEN",
            "reasons": [f"capture_failed:{type(exc).__name__}"],
            "processed_at_utc": reference.isoformat(),
            "safety": dict(SAFETY),
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "request_id": request_id,
        "station": station,
        "local_date": local_date,
        "status": status,
        "reasons": reasons,
        "trigger": {
            "previous_max_native": request.get("previous_max_native"),
            "new_max_native": request.get("new_max_native"),
            "observed_at_utc": request.get("observed_at_utc"),
            "captured_at_utc": request.get("captured_at_utc"),
        },
        "capture_generation_id": (
            event.get("capture_generation_id") if isinstance(event, dict) else None
        ),
        "atomic_source_status": (
            event.get("source_status") if isinstance(event, dict) else None
        ),
        "required_roles": list(REQUIRED_ROLES),
        "ladder_summary": ladder_summary,
        "artifact": str(bundle_path),
        "artifact_compression": "gzip",
        "processed_at_utc": reference.isoformat(),
        "safety": dict(SAFETY),
    }


def run_cycle(
    *,
    requests: Path,
    state_path: Path,
    output_dir: Path,
    cache: Path,
    limit: int = MAX_REQUESTS_PER_RUN,
    workers: int = 8,
    timeout: float = 8.0,
    reference: datetime | None = None,
    ladder_capture: Callable[..., dict[str, Any]] = capture_ladder,
    atomic_builder: Callable[[dict[str, Any], datetime], dict[str, Any]] = build_atomic,
) -> dict[str, Any]:
    now = reference or utc_now()
    previous = read_state(state_path)
    offset = int(previous.get("request_journal_offset") or 0)
    processed_ids = {
        str(value) for value in previous.get("processed_request_ids") or [] if value
    }
    rows, next_offset, failures = read_request_tail(
        requests, offset, min(max(0, limit), MAX_REQUESTS_PER_RUN),
    )
    results = list(failures)
    for request in rows:
        request_id = str(request.get("request_id") or "")
        if request_id in processed_ids:
            results.append({
                "schema_version": SCHEMA_VERSION,
                "request_id": request_id,
                "status": "DUPLICATE_SUPPRESSED",
                "reasons": ["request_already_processed"],
                "processed_at_utc": now.isoformat(),
                "safety": dict(SAFETY),
            })
            continue
        result = process_request(
            request,
            cache=cache,
            output_dir=output_dir,
            reference=now,
            workers=workers,
            timeout=timeout,
            ladder_capture=ladder_capture,
            atomic_builder=atomic_builder,
        )
        results.append(result)
        processed_ids.add(request_id)
    state = {
        "schema_version": "station_max_jump_atomic_state_v1",
        "updated_at_utc": now.isoformat(),
        "request_journal": str(requests),
        "request_journal_offset": next_offset,
        "processed_request_ids": sorted(processed_ids)[-5000:],
        "last_results": results,
        "status_counts": {
            status: sum(row.get("status") == status for row in results)
            for status in ("PROVEN", "NO_EVIDENCE", "BROKEN", "DUPLICATE_SUPPRESSED")
        },
        "safety": dict(SAFETY),
    }
    atomic_json(state_path, state)
    atomic_json(output_dir / "latest.json", state)
    append_jsonl(output_dir / "results.jsonl", results)
    return state


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--requests", type=Path,
        default=ROOT / "outputs" / "station_max_jump_atomic_v1" / "requests.jsonl",
    )
    parser.add_argument(
        "--state", type=Path,
        default=ROOT / "outputs" / "station_max_jump_atomic_v1" / "state.json",
    )
    parser.add_argument(
        "--output-dir", type=Path,
        default=ROOT / "outputs" / "station_max_jump_atomic_v1",
    )
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=MAX_REQUESTS_PER_RUN)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--timeout", type=float, default=8.0)
    args = parser.parse_args()
    result = run_cycle(
        requests=args.requests,
        state_path=args.state,
        output_dir=args.output_dir,
        cache=args.cache,
        limit=args.limit,
        workers=args.workers,
        timeout=args.timeout,
    )
    print(json.dumps({
        "status_counts": result["status_counts"],
        "request_journal_offset": result["request_journal_offset"],
        "decision_influence": False,
    }, sort_keys=True))
    return 1 if result["status_counts"]["BROKEN"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
