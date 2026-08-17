#!/usr/bin/env python3
"""Read-only structural health check for atomic temperature-ladder captures."""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


REQUIRED_ROLES = (
    "current_yes",
    "current_no",
    "higher_step_1_yes",
    "higher_step_2_yes",
)
EXPECTED_SAFETY = {
    "paper_only": True,
    "live_enabled": False,
    "orders_sent": False,
    "telegram_sent": False,
    "risk_changed": False,
}


def compact_verification_row(row: dict[str, Any]) -> dict[str, Any]:
    """Retain only fields used by the bounded structural verifier."""

    weather = row.get("weather_facts")
    weather = weather if isinstance(weather, dict) else {}
    contract = weather.get("market_source_contract_v10")
    contract = contract if isinstance(contract, dict) else {}
    wu_fast = weather.get("wu_fast_current")
    wu_fast = wu_fast if isinstance(wu_fast, dict) else {}
    return {
        key: row.get(key)
        for key in (
            "icao",
            "local_date",
            "side",
            "token_id",
            "bucket_c",
            "bucket_interval_market_unit",
            "capture_generation_id",
            "evidence_builder_sha256",
            "fetch_status",
            "best_bid",
            "best_ask",
            "bid_depth_usd",
            "ask_depth_usd",
            "spread",
            "fill_1usd",
            "execution_cost_observation",
            "active_paper_position",
            "active_position_key",
        )
    } | {
        "weather_facts": {
            "capture_generation_id": weather.get("capture_generation_id"),
            "observed_max_market_unit": weather.get(
                "observed_max_market_unit"
            ),
            "source_status": weather.get("source_status"),
            "observation_time_status": weather.get("observation_time_status"),
            "market_source_contract_v10": {
                "source_roles": contract.get("source_roles")
            },
            "wu_fast_current": {
                "source_status": wu_fast.get("source_status"),
                "capture_generation_id": wu_fast.get(
                    "capture_generation_id"
                ),
            },
        },
        "evidence_status": {
            "decision_influence": (
                row.get("evidence_status") or {}
            ).get("decision_influence")
            if isinstance(row.get("evidence_status"), dict)
            else None
        },
    }


def load_compact_snapshot(path: Path) -> dict[str, Any]:
    """Decode a large snapshot row-by-row without materialising book depth."""

    marker = re.compile(r'"rows"\s*:\s*\[')
    decoder = json.JSONDecoder()
    with path.open("r", encoding="utf-8") as stream:
        prefix = ""
        remainder = ""
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                raise json.JSONDecodeError("rows array missing", prefix, len(prefix))
            prefix += chunk
            match = marker.search(prefix)
            if match:
                remainder = prefix[match.end():]
                header = json.loads(prefix[:match.start()] + '"rows":[]}')
                break
        rows: list[dict[str, Any]] = []
        buffer = remainder
        array_done = False
        while not array_done:
            buffer = buffer.lstrip()
            if buffer.startswith(","):
                buffer = buffer[1:].lstrip()
            if buffer.startswith("]"):
                array_done = True
                break
            try:
                value, offset = decoder.raw_decode(buffer)
            except json.JSONDecodeError:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    raise
                buffer += chunk
                continue
            if isinstance(value, dict):
                rows.append(compact_verification_row(value))
            else:
                rows.append(value)
            buffer = buffer[offset:]
    header["rows"] = rows
    return header


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def contains(row: dict[str, Any], observed: float) -> bool:
    interval = row.get("bucket_interval_market_unit")
    if not isinstance(interval, dict):
        return False
    low, high = fnum(interval.get("low")), fnum(interval.get("high"))
    return (low is None or observed >= low) and (high is None or observed < high)


def role_statuses(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    yes_rows = sorted(
        (row for row in rows if str(row.get("side") or "").upper() == "YES"),
        key=lambda row: fnum(row.get("bucket_c")) or -9999,
    )
    weather = rows[0].get("weather_facts") if rows else {}
    observed = fnum(
        (weather or {}).get("observed_max_market_unit")
        if isinstance(weather, dict)
        else None
    )
    current_yes = (
        next((row for row in yes_rows if contains(row, observed)), None)
        if observed is not None
        else None
    )
    current_no = None
    higher: list[dict[str, Any]] = []
    if current_yes is not None:
        bucket = fnum(current_yes.get("bucket_c"))
        current_no = next(
            (
                row
                for row in rows
                if str(row.get("side") or "").upper() == "NO"
                and fnum(row.get("bucket_c")) == bucket
            ),
            None,
        )
        higher = [
            row
            for row in yes_rows
            if fnum(row.get("bucket_c")) is not None
            and bucket is not None
            and fnum(row.get("bucket_c")) > bucket
        ][:2]

    mapping = {
        "current_yes": current_yes,
        "current_no": current_no,
        "higher_step_1_yes": higher[0] if len(higher) > 0 else None,
        "higher_step_2_yes": higher[1] if len(higher) > 1 else None,
    }
    result = {}
    for role, row in mapping.items():
        if row is None:
            result[role] = {
                "availability_status": "unavailable",
                "reason": (
                    "weather_anchor_unavailable"
                    if observed is None
                    else "missing_market_role"
                ),
            }
            continue
        fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
        result[role] = {
            "availability_status": "captured",
            "execution_status": (
                "executable" if fill.get("fully_filled") is True else "unavailable"
            ),
            "token_id": row.get("token_id"),
            "best_bid": row.get("best_bid"),
            "best_ask": row.get("best_ask"),
            "bid_depth_usd": row.get("bid_depth_usd"),
            "ask_depth_usd": row.get("ask_depth_usd"),
            "spread": row.get("spread"),
            "gross_book_cost_usd": fill.get("cost_usd"),
            "fee_status": (row.get("execution_cost_observation") or {}).get(
                "fee_status"
            ),
        }
    return result


def inspect_snapshot(
    path: Path,
    *,
    now: datetime | None = None,
    max_age_minutes: float,
    include_role_observations: bool = True,
    allow_concurrent_rotation: bool = False,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        if include_role_observations:
            # Avoid holding both a multi-megabyte text copy and the decoded
            # object graph at once.
            with path.open("r", encoding="utf-8") as stream:
                payload = json.load(stream)
        else:
            payload = load_compact_snapshot(path)
    except (OSError, json.JSONDecodeError) as exc:
        return {"path": str(path), "status": "FAIL", "errors": [f"unreadable:{exc}"], "warnings": []}
    if not isinstance(payload, dict):
        return {"path": str(path), "status": "FAIL", "errors": ["root_not_object"], "warnings": []}
    # Direct callers evaluate after reading.  The two-snapshot health pass
    # supplies one shared start clock so its intentionally slow 5%-CPU read
    # time cannot make the second snapshot stale merely by inspecting it.
    evaluated_at = now or datetime.now(timezone.utc)
    rows = payload.get("rows")
    if not isinstance(rows, list):
        rows = []
        errors.append("rows_missing")
    generation_id = str(payload.get("capture_generation_id") or "")
    builder_sha = str(payload.get("evidence_builder_sha256") or "")
    captured = parse_time(payload.get("captured_at_utc"))
    if payload.get("schema_version") != "temperature_ladder_books_latest_v2":
        errors.append("snapshot_schema_not_v2")
    if not generation_id:
        errors.append("generation_id_missing")
    if len(builder_sha) != 64:
        errors.append("evidence_builder_sha256_invalid")
    if payload.get("row_count") != len(rows):
        errors.append("row_count_mismatch")
    if payload.get("safety") != EXPECTED_SAFETY:
        errors.append("safety_contract_mismatch")
    if captured is None:
        errors.append("captured_at_invalid")
        age_minutes = None
    else:
        age_minutes = (
            evaluated_at - captured.astimezone(timezone.utc)
        ).total_seconds() / 60
        if age_minutes < -1 and allow_concurrent_rotation:
            # A producer may atomically replace the second snapshot after the
            # shared verification clock.  ``verify`` checks this timestamp
            # again against the real completion clock before accepting it.
            age_minutes = 0.0
        elif age_minutes < -1 or age_minutes > max_age_minutes:
            errors.append("snapshot_stale")

    row_generation_counts = Counter(str(row.get("capture_generation_id") or "") for row in rows if isinstance(row, dict))
    row_builder_counts = Counter(str(row.get("evidence_builder_sha256") or "") for row in rows if isinstance(row, dict))
    if set(row_generation_counts) != {generation_id}:
        errors.append("mixed_or_missing_row_generation")
    if set(row_builder_counts) != {builder_sha}:
        errors.append("mixed_or_missing_builder_identity")
    active_exit_fetch_errors = sum(
        row.get("fetch_status") == "error"
        and row.get("active_paper_position") is True
        for row in rows
        if isinstance(row, dict)
    )
    fetch_errors = sum(
        row.get("fetch_status") == "error"
        and row.get("active_paper_position") is not True
        for row in rows
        if isinstance(row, dict)
    )
    elapsed_markets = sum(
        row.get("fetch_status") == "market_day_elapsed"
        for row in rows
        if isinstance(row, dict)
    )
    if fetch_errors:
        errors.append(f"book_fetch_errors:{fetch_errors}")
    if active_exit_fetch_errors:
        warnings.append(
            f"active_position_exit_book_unavailable:{active_exit_fetch_errors}"
        )
    if elapsed_markets:
        warnings.append(f"market_day_elapsed:{elapsed_markets}")
    malformed = 0
    weather_missing = 0
    observation_time_missing = 0
    wu_fast_missing = 0
    wu_fast_generation_mismatch = 0
    for row in rows:
        if not isinstance(row, dict):
            malformed += 1
            continue
        evidence = row.get("evidence_status")
        weather = row.get("weather_facts")
        if not isinstance(evidence, dict) or evidence.get("decision_influence") is not False:
            malformed += 1
        if not isinstance(weather, dict) or weather.get("capture_generation_id") != generation_id:
            malformed += 1
        if isinstance(weather, dict) and weather.get("source_status") not in {
            "available",
            "official_fallback_available",
        }:
            weather_missing += 1
        if isinstance(weather, dict) and weather.get("observation_time_status") != "available":
            observation_time_missing += 1
        if isinstance(weather, dict):
            contract = weather.get("market_source_contract_v10")
            roles = contract.get("source_roles") if isinstance(contract, dict) else {}
            wu_settled = (
                isinstance(roles, dict)
                and roles.get("official_settlement")
                == "weather_underground_daily_history_summary"
            )
            if wu_settled:
                wu_fast = weather.get("wu_fast_current")
                if not isinstance(wu_fast, dict) or not wu_fast.get("source_status"):
                    wu_fast_missing += 1
                elif wu_fast.get("capture_generation_id") != generation_id:
                    wu_fast_generation_mismatch += 1
    if malformed:
        errors.append(f"malformed_rows:{malformed}")
    if weather_missing:
        warnings.append(f"weather_source_not_available:{weather_missing}")
    if observation_time_missing:
        warnings.append(f"observation_time_not_available:{observation_time_missing}")
    if wu_fast_missing:
        warnings.append(f"wu_fast_current_no_evidence:{wu_fast_missing}")
    if wu_fast_generation_mismatch:
        errors.append(
            f"wu_fast_current_generation_mismatch:{wu_fast_generation_mismatch}"
        )

    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if isinstance(row, dict):
            groups[(str(row.get("icao") or ""), str(row.get("local_date") or ""))].append(row)
    role_counts = Counter()
    role_observations: dict[str, Any] = {}
    for key, group in groups.items():
        roles = role_statuses(group)
        if include_role_observations:
            role_observations["|".join(key)] = roles
        for role in REQUIRED_ROLES:
            role_counts[f"{role}:{roles[role]['availability_status']}"] += 1
            if roles[role].get("reason") == "missing_market_role":
                warnings.append(f"market_role_unavailable:{'|'.join(key)}:{role}")
    return {
        "path": str(path),
        "status": "PASS" if not errors else "FAIL",
        "schema_version": payload.get("schema_version"),
        "capture_generation_id": generation_id,
        "evidence_builder_sha256": builder_sha,
        "captured_at_utc": payload.get("captured_at_utc"),
        "age_minutes": round(age_minutes, 3) if age_minutes is not None else None,
        "rows": len(rows),
        "fetch_ok": sum(row.get("fetch_status") == "ok" for row in rows if isinstance(row, dict)),
        "fetch_errors": fetch_errors,
        "active_position_exit_fetch_errors": active_exit_fetch_errors,
        "market_day_elapsed": elapsed_markets,
        "weather_source_not_available": weather_missing,
        "observation_time_not_available": observation_time_missing,
        "role_counts": dict(sorted(role_counts.items())),
        "role_observations": role_observations,
        "errors": errors,
        "warnings": sorted(set(warnings)),
        "safety": EXPECTED_SAFETY,
    }


def verify(
    paths: list[Path],
    *,
    max_age_minutes: float,
    require_distinct_generations: int,
    include_role_observations: bool = True,
) -> dict[str, Any]:
    verification_started_at = datetime.now(timezone.utc)
    snapshots = [
        inspect_snapshot(
            path,
            now=verification_started_at,
            max_age_minutes=max_age_minutes,
            include_role_observations=include_role_observations,
            allow_concurrent_rotation=True,
        )
        for path in paths
    ]
    generated_at = datetime.now(timezone.utc)
    latest_credible_capture = generated_at + timedelta(minutes=1)
    for snapshot in snapshots:
        captured = parse_time(snapshot.get("captured_at_utc"))
        if captured is not None and captured > latest_credible_capture:
            snapshot.setdefault("errors", []).append("snapshot_timestamp_from_future")
            snapshot["status"] = "FAIL"
    generations = {item.get("capture_generation_id") for item in snapshots if item.get("capture_generation_id")}
    errors = []
    if len(generations) < require_distinct_generations:
        errors.append(
            f"distinct_generations:{len(generations)}<{require_distinct_generations}"
        )
    if any(item.get("status") != "PASS" for item in snapshots):
        errors.append("snapshot_validation_failed")
    return {
        "schema_version": "temperature_ladder_capture_verification_v1",
        "generated_at_utc": generated_at.replace(microsecond=0).isoformat(),
        "verification_started_at_utc": verification_started_at.replace(
            microsecond=0
        ).isoformat(),
        "status": "PASS" if not errors else "FAIL",
        "snapshots_checked": len(snapshots),
        "distinct_generations": len(generations),
        "required_distinct_generations": require_distinct_generations,
        "errors": errors,
        "snapshots": snapshots,
        "safety": EXPECTED_SAFETY,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", nargs="+", type=Path)
    parser.add_argument("--max-age-minutes", type=float, default=10.0)
    parser.add_argument("--require-distinct-generations", type=int, default=1)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument(
        "--summary-only",
        action="store_true",
        help="omit per station role copies while retaining counts and failures",
    )
    args = parser.parse_args()
    report = verify(
        args.snapshot,
        max_age_minutes=args.max_age_minutes,
        require_distinct_generations=max(1, args.require_distinct_generations),
        include_role_observations=not args.summary_only,
    )
    if args.output:
        atomic_json(args.output, report)
    printed = report
    if args.quiet:
        printed = {
            "schema_version": report["schema_version"],
            "generated_at_utc": report["generated_at_utc"],
            "status": report["status"],
            "snapshots_checked": report["snapshots_checked"],
            "distinct_generations": report["distinct_generations"],
            "errors": report["errors"],
            "safety": report["safety"],
        }
    print(json.dumps(printed, ensure_ascii=False, sort_keys=True))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
