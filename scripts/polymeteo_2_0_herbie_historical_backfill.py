#!/usr/bin/env python3
"""Incrementally backfill Herbie Tmax shadow rows for historical snapshot dates.

This script is intentionally conservative: it processes a limited number of
city-day batches per run and appends shadow-only rows. It is meant for overnight
work, where repeated small runs are safer than one large download burst.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.polymeteo_2_0_herbie_probe import DEFAULT_CACHE_DIR, DEFAULT_CITY_CODES, parse_csv_ints, parse_csv_strings  # noqa: E402
from scripts.polymeteo_2_0_herbie_tmax_shadow import (  # noqa: E402
    DEFAULT_JSONL_PATH,
    DEFAULT_MODEL_IDS,
    output_rows,
    run_tmax_shadow,
    write_csv,
    write_json,
    write_jsonl,
    write_markdown,
    DEFAULT_CSV_PATH,
    DEFAULT_JSON_PATH,
    DEFAULT_MD_PATH,
    parse_model_ids,
)


DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_STATE_PATH = BASE_DIR / "runtime" / "polymeteo2_herbie_historical_backfill_state.json"
DEFAULT_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_historical_backfill.md"
DEFAULT_RUN_JSONL = BASE_DIR / "data" / "polymeteo2_herbie_historical_backfill_runs.jsonl"
DEFAULT_CYCLE_HOURS = "0,6,12,18"
DEFAULT_MODEL_ID_GROUPS = f"{DEFAULT_MODEL_IDS};gfs_pgrb2_0p25"
DEFAULT_NETWORK_TIMEOUT_SECONDS = 5.0
DEFAULT_MIN_CYCLE_AGE_HOURS = 1.0


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_jsonl(path: Path) -> Iterable[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                rows.append(payload)
    return rows


def load_state(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def write_state(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def snapshot_dates(snapshot_dir: Path, *, start_date: Optional[str], end_date: Optional[str]) -> List[str]:
    dates = sorted(path.stem for path in snapshot_dir.glob("*.jsonl"))
    if start_date:
        dates = [date for date in dates if date >= start_date]
    if end_date:
        dates = [date for date in dates if date <= end_date]
    return dates


def covered_city_dates(jsonl_path: Path) -> Set[Tuple[str, str]]:
    covered: Set[Tuple[str, str]] = set()
    for row in read_jsonl(jsonl_path):
        if row.get("phase") != "ensemble_tmax_summary":
            continue
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if icao and local_date:
            covered.add((icao, local_date))
    return covered


def model_group_key(model_ids: Sequence[str]) -> str:
    return ",".join(str(value).strip() for value in model_ids if str(value).strip())


def hosts_for_model_ids(model_ids: Sequence[str]) -> List[str]:
    hosts: Set[str] = set()
    for model_id in model_ids:
        text = str(model_id or "").lower()
        if text.startswith("gefs"):
            hosts.add("noaa-gefs-pds.s3.amazonaws.com")
        elif text.startswith("gfs"):
            hosts.add("noaa-gfs-bdp-pds.s3.amazonaws.com")
        elif text.startswith("hrrr"):
            hosts.add("noaa-hrrr-bdp-pds.s3.amazonaws.com")
        elif text.startswith("rap"):
            hosts.add("noaa-rap-pds.s3.amazonaws.com")
    return sorted(hosts)


def network_preflight(
    hosts: Sequence[str],
    *,
    timeout_seconds: float = DEFAULT_NETWORK_TIMEOUT_SECONDS,
    resolver: Callable[..., object] = socket.getaddrinfo,
) -> Dict[str, Any]:
    unique_hosts = sorted({str(host).strip() for host in hosts if str(host).strip()})
    if not unique_hosts:
        return {"ok": True, "hosts": [], "errors": []}

    errors: List[str] = []
    previous_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(timeout_seconds)
    try:
        for host in unique_hosts:
            try:
                resolver(host, 443)
            except OSError as exc:
                errors.append(f"{host}: {type(exc).__name__}: {exc}")
    finally:
        socket.setdefaulttimeout(previous_timeout)

    return {"ok": not errors, "hosts": unique_hosts, "errors": errors}


def cycle_hour_from_utc(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).hour


def model_group_key_from_row(row: Mapping[str, Any]) -> str:
    model_id = str(row.get("model_id") or "").strip()
    if model_id.startswith("ensemble:"):
        return model_id.removeprefix("ensemble:")
    if model_id:
        return model_id
    model = str(row.get("model") or "").strip()
    product = str(row.get("product") or "").strip()
    return "_".join(part for part in (model, product) if part) or "*"


def covered_attempts(jsonl_path: Path) -> Set[Tuple[str, str, int, str]]:
    covered: Set[Tuple[str, str, int, str]] = set()
    for row in read_jsonl(jsonl_path):
        if row.get("phase") != "ensemble_tmax_summary":
            continue
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        cycle_hour = cycle_hour_from_utc(row.get("cycle_utc"))
        group_key = model_group_key_from_row(row)
        if icao and local_date and cycle_hour is not None:
            covered.add((icao, local_date, int(cycle_hour), group_key))
    return covered


def parse_model_id_groups(raw: str) -> List[List[str]]:
    groups: List[List[str]] = []
    for chunk in str(raw or "").split(";"):
        values = parse_model_ids(chunk)
        if values:
            groups.append(values)
    return groups or [parse_model_ids(DEFAULT_MODEL_IDS)]


def unavailable_attempts_from_state(state: Mapping[str, Any]) -> Set[Tuple[str, str, int, str]]:
    unavailable: Set[Tuple[str, str, int, str]] = set()
    rows = state.get("no_data_city_dates")
    if not isinstance(rows, list):
        return unavailable
    for row in rows:
        if not isinstance(row, dict):
            continue
        # Legacy rows did not distinguish true empty archives from DNS/network
        # failures. Do not let those stale markers suppress fresh retries.
        if not row.get("reason"):
            continue
        row_cycle_hour = row.get("cycle_hour")
        if row_cycle_hour is None:
            continue
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        group_key = str(row.get("model_group_key") or row.get("model_ids") or "*")
        if icao and local_date:
            unavailable.add((icao, local_date, int(row_cycle_hour), group_key))
    return unavailable


def unavailable_city_dates_from_state(state: Mapping[str, Any], *, cycle_hour: int) -> Set[Tuple[str, str]]:
    """Compatibility helper for older tests and reports."""
    return {
        (icao, local_date)
        for icao, local_date, row_cycle_hour, _group_key in unavailable_attempts_from_state(state)
        if int(row_cycle_hour) == int(cycle_hour)
    }


def record_no_data_city_dates(
    state: Dict[str, Any],
    *,
    date: str,
    cities: Sequence[str],
    cycle_hour: int,
    model_ids: Sequence[str],
    generated_at_utc: str,
) -> None:
    existing = state.get("no_data_city_dates")
    rows = existing if isinstance(existing, list) else []
    known = {
        (
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            int(row.get("cycle_hour")) if row.get("cycle_hour") is not None else -1,
            str(row.get("model_group_key") or row.get("model_ids") or "*"),
        )
        for row in rows
        if isinstance(row, dict)
    }
    group_key = model_group_key(model_ids)
    for icao in cities:
        key = (str(icao).upper(), date, int(cycle_hour), group_key)
        if key in known:
            continue
        rows.append(
            {
                "icao": key[0],
                "local_date": key[1],
                "cycle_hour": key[2],
                "model_group_key": key[3],
                "model_ids": list(model_ids),
                "reason": "metadata_no_match_or_empty_rows",
                "marked_at_utc": generated_at_utc,
            }
        )
    state["no_data_city_dates"] = rows[-500:]


def cycle_for_date(date_text: str, cycle_hour: int) -> datetime:
    date = datetime.fromisoformat(f"{date_text}T{cycle_hour:02d}:00:00+00:00")
    return date.astimezone(timezone.utc)


def cycle_is_available(date_text: str, cycle_hour: int, *, now_utc: Optional[datetime] = None, min_age_hours: float = 0.0) -> bool:
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    cutoff = now.astimezone(timezone.utc) - timedelta(hours=max(0.0, float(min_age_hours)))
    return cycle_for_date(date_text, cycle_hour) <= cutoff


def choose_batches(
    *,
    dates: Sequence[str],
    city_codes: Sequence[str],
    covered: Set[Tuple[str, str]],
    unavailable: Optional[Set[Tuple[str, str]]] = None,
    max_batches: int,
) -> List[Tuple[str, List[str]]]:
    unavailable = unavailable or set()
    batches: List[Tuple[str, List[str]]] = []
    for date in dates:
        missing = [icao for icao in city_codes if (icao, date) not in covered and (icao, date) not in unavailable]
        if not missing:
            continue
        batches.append((date, missing))
        if len(batches) >= max_batches:
            break
    return batches


def attempt_is_unavailable(
    unavailable_attempts: Set[Tuple[str, str, int, str]],
    *,
    icao: str,
    date: str,
    cycle_hour: int,
    model_ids: Sequence[str],
) -> bool:
    key = (str(icao).upper(), date, int(cycle_hour), model_group_key(model_ids))
    legacy_key = (str(icao).upper(), date, int(cycle_hour), "*")
    return key in unavailable_attempts or legacy_key in unavailable_attempts


def choose_attempt_batches(
    *,
    dates: Sequence[str],
    city_codes: Sequence[str],
    covered: Set[Tuple[str, str]],
    covered_attempt_keys: Optional[Set[Tuple[str, str, int, str]]] = None,
    unavailable_attempts: Set[Tuple[str, str, int, str]],
    cycle_hours: Sequence[int],
    model_id_groups: Sequence[Sequence[str]],
    max_batches: int,
    now_utc: Optional[datetime] = None,
    min_cycle_age_hours: float = 0.0,
) -> List[Dict[str, Any]]:
    batches: List[Dict[str, Any]] = []
    for date in dates:
        for cycle_hour in cycle_hours:
            if not cycle_is_available(date, int(cycle_hour), now_utc=now_utc, min_age_hours=min_cycle_age_hours):
                continue
            for model_ids in model_id_groups:
                group_key = model_group_key(model_ids)
                missing = [
                    icao
                    for icao in city_codes
                    if (
                        (
                            covered_attempt_keys is not None
                            and (str(icao).upper(), date, int(cycle_hour), group_key) not in covered_attempt_keys
                        )
                        or (covered_attempt_keys is None and (icao, date) not in covered)
                    )
                    and not attempt_is_unavailable(
                        unavailable_attempts,
                        icao=icao,
                        date=date,
                        cycle_hour=int(cycle_hour),
                        model_ids=model_ids,
                    )
                ]
                if not missing:
                    continue
                batches.append(
                    {
                        "date": date,
                        "cities": missing,
                        "cycle_hour": int(cycle_hour),
                        "model_ids": list(model_ids),
                        "model_group_key": group_key,
                    }
                )
                if len(batches) >= max_batches:
                    return batches
    return batches


def append_run(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")


def write_report(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Polymeteo 2.0 Herbie Historical Backfill",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: shadow-only. This backfill only appends Herbie analysis rows.",
        "",
        f"- Status: `{payload.get('status')}`",
        f"- Attempted batches: `{payload.get('attempted_batches')}`",
        f"- Completed batches: `{payload.get('completed_batches')}`",
        f"- Lead rows: `{payload.get('lead_rows')}`",
        f"- Ensemble rows: `{payload.get('ensemble_rows')}`",
        f"- Covered before: `{payload.get('covered_before')}`",
        f"- Covered after: `{payload.get('covered_after')}`",
        f"- Covered attempts before: `{payload.get('covered_attempts_before')}`",
        f"- Covered attempts after: `{payload.get('covered_attempts_after')}`",
        f"- Skipped known no-data city-dates: `{payload.get('skipped_no_data_before')}`",
        f"- Network preflight: `{payload.get('network_preflight_enabled')}`",
        f"- Min cycle age hours: `{payload.get('min_cycle_age_hours')}`",
        "",
        "## Batches",
        "",
    ]
    for item in payload.get("batches") or []:
        lines.append(
            f"- `{item.get('date')}` cycle `{item.get('cycle_utc')}` models `{','.join(item.get('model_ids') or [])}` "
            f"cities `{','.join(item.get('cities') or [])}`: "
            f"lead `{item.get('lead_rows')}`, ensemble `{item.get('ensemble_rows')}`, status `{item.get('status')}`"
        )
    if payload.get("errors"):
        lines.extend(["", "## Errors", ""])
        for error in payload.get("errors") or []:
            lines.append(f"- `{error}`")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def metadata_blocker_from_attempts(attempts: Iterable[Mapping[str, Any]]) -> str:
    rows = [row for row in attempts if isinstance(row, Mapping)]
    if not rows:
        return ""
    if not all(str(row.get("status") or "") == "metadata_error" for row in rows):
        return ""
    errors = [str(row.get("error") or "").strip() for row in rows if row.get("error")]
    return errors[0] if errors else "all metadata attempts failed"


def run_herbie_historical_backfill(
    *,
    snapshot_dir: Path = DEFAULT_SNAPSHOT_DIR,
    output_jsonl: Path = DEFAULT_JSONL_PATH,
    state_path: Path = DEFAULT_STATE_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    run_jsonl: Path = DEFAULT_RUN_JSONL,
    json_path: Path = DEFAULT_JSON_PATH,
    csv_path: Path = DEFAULT_CSV_PATH,
    markdown_path: Path = DEFAULT_MD_PATH,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    city_codes: Sequence[str],
    fxx_values: Sequence[int],
    model_ids: Sequence[str],
    cycle_hours: Optional[Sequence[int]] = None,
    model_id_groups: Optional[Sequence[Sequence[str]]] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    max_batches: int = 2,
    cycle_hour: int = 0,
    metadata_retries: int = 2,
    network_preflight_enabled: bool = True,
    network_timeout_seconds: float = DEFAULT_NETWORK_TIMEOUT_SECONDS,
    min_cycle_age_hours: float = DEFAULT_MIN_CYCLE_AGE_HOURS,
    dry_run: bool = False,
    newest_first: bool = True,
) -> Dict[str, Any]:
    dates = snapshot_dates(snapshot_dir, start_date=start_date, end_date=end_date)
    if newest_first:
        dates = list(reversed(dates))
    state = load_state(state_path)
    covered_before = covered_city_dates(output_jsonl)
    covered_attempts_before = covered_attempts(output_jsonl)
    cycle_hours = list(cycle_hours or [cycle_hour])
    model_id_groups = [list(group) for group in (model_id_groups or [list(model_ids)])]
    unavailable_attempts = unavailable_attempts_from_state(state)
    batches = choose_attempt_batches(
        dates=dates,
        city_codes=city_codes,
        covered=covered_before,
        covered_attempt_keys=covered_attempts_before,
        unavailable_attempts=unavailable_attempts,
        cycle_hours=cycle_hours,
        model_id_groups=model_id_groups,
        max_batches=max_batches,
        min_cycle_age_hours=min_cycle_age_hours,
    )
    payload: Dict[str, Any] = {
        "generated_at_utc": utc_now(),
        "mode": "shadow_only",
        "status": "dry_run" if dry_run else "ok",
        "snapshot_dates": len(dates),
        "attempted_batches": len(batches),
        "completed_batches": 0,
        "covered_before": len(covered_before),
        "covered_after": len(covered_before),
        "covered_attempts_before": len(covered_attempts_before),
        "covered_attempts_after": len(covered_attempts_before),
        "skipped_no_data_before": len(unavailable_attempts),
        "cycle_hours": list(cycle_hours),
        "model_id_groups": [list(group) for group in model_id_groups],
        "lead_rows": 0,
        "ensemble_rows": 0,
        "network_preflight_enabled": network_preflight_enabled,
        "min_cycle_age_hours": min_cycle_age_hours,
        "batches": [],
        "errors": [],
        "state_previous_run": state.get("last_run_at_utc"),
        "newest_first": newest_first,
    }
    if dry_run:
        for batch in batches:
            date = str(batch["date"])
            cycle_hour = int(batch["cycle_hour"])
            payload["batches"].append(
                {
                    "date": date,
                    "cycle_utc": cycle_for_date(date, cycle_hour).isoformat(),
                    "cycle_hour": cycle_hour,
                    "cities": list(batch["cities"]),
                    "model_ids": list(batch["model_ids"]),
                    "model_group_key": batch["model_group_key"],
                    "status": "planned",
                    "lead_rows": 0,
                    "ensemble_rows": 0,
                }
            )
        write_report(report_path, payload)
        append_run(run_jsonl, payload)
        return payload

    latest_payload: Optional[Mapping[str, Any]] = None
    for batch in batches:
        date = str(batch["date"])
        cities = list(batch["cities"])
        batch_cycle_hour = int(batch["cycle_hour"])
        batch_model_ids = list(batch["model_ids"])
        cycle = cycle_for_date(date, batch_cycle_hour)
        batch_row: Dict[str, Any] = {
            "date": date,
            "cycle_utc": cycle.isoformat(),
            "cycle_hour": batch_cycle_hour,
            "cities": list(cities),
            "model_ids": list(batch_model_ids),
            "model_group_key": batch["model_group_key"],
            "status": "started",
            "lead_rows": 0,
            "ensemble_rows": 0,
        }
        if network_preflight_enabled:
            check = network_preflight(hosts_for_model_ids(batch_model_ids), timeout_seconds=network_timeout_seconds)
            batch_row["network_hosts"] = check.get("hosts") or []
            if not check.get("ok"):
                error = "; ".join(str(item) for item in check.get("errors") or [])
                batch_row["status"] = "network_blocked"
                batch_row["error"] = error
                payload["errors"].append(f"{date} {batch_cycle_hour}Z {batch_row['model_group_key']}: network preflight failed: {error}")
                payload["batches"].append(batch_row)
                continue
        try:
            result = run_tmax_shadow(
                city_codes=cities,
                fxx_values=fxx_values,
                model_ids=batch_model_ids,
                cycle_lookback=1,
                cycle_delay_hours=0,
                cache_dir=cache_dir,
                metadata_retries=metadata_retries,
                cycle_utc=cycle,
            )
            rows = output_rows(result)
            if rows:
                write_jsonl(rows, output_jsonl)
            write_json(result, json_path)
            write_csv(rows, csv_path)
            write_markdown(result, markdown_path)
            latest_payload = result
            batch_row["status"] = "ok"
            batch_row["lead_rows"] = len(result.get("lead_rows") or [])
            batch_row["ensemble_rows"] = len(result.get("ensemble_tmax_summary") or [])
            if batch_row["lead_rows"] <= 0 or batch_row["ensemble_rows"] <= 0:
                blocker = metadata_blocker_from_attempts(result.get("attempts") or [])
                if blocker:
                    batch_row["status"] = "metadata_blocked"
                    batch_row["error"] = blocker
                    payload["errors"].append(f"{date} {batch_cycle_hour}Z {batch_row['model_group_key']}: {blocker}")
                else:
                    batch_row["status"] = "no_data"
                    record_no_data_city_dates(
                        state,
                        date=date,
                        cities=cities,
                        cycle_hour=batch_cycle_hour,
                        model_ids=batch_model_ids,
                        generated_at_utc=payload["generated_at_utc"],
                    )
            else:
                payload["completed_batches"] += 1
            payload["lead_rows"] += batch_row["lead_rows"]
            payload["ensemble_rows"] += batch_row["ensemble_rows"]
        except Exception as exc:  # noqa: BLE001 - report-only backfill must continue.
            batch_row["status"] = "error"
            batch_row["error"] = f"{type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else repr(exc)}"
            payload["errors"].append(batch_row["error"])
        payload["batches"].append(batch_row)

    covered_after = covered_city_dates(output_jsonl)
    covered_attempts_after = covered_attempts(output_jsonl)
    payload["covered_after"] = len(covered_after)
    payload["covered_attempts_after"] = len(covered_attempts_after)
    state.update(
        {
            "last_run_at_utc": payload["generated_at_utc"],
            "last_completed_batches": payload["completed_batches"],
            "last_lead_rows": payload["lead_rows"],
            "last_ensemble_rows": payload["ensemble_rows"],
            "covered_city_dates": len(covered_after),
            "covered_attempts": len(covered_attempts_after),
            "latest_cycle_utc": (latest_payload or {}).get("cycle_utc") if latest_payload else None,
        }
    )
    write_state(state_path, state)
    write_report(report_path, payload)
    append_run(run_jsonl, payload)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--output-jsonl", type=Path, default=DEFAULT_JSONL_PATH)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE_PATH)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--run-jsonl", type=Path, default=DEFAULT_RUN_JSONL)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--cities", default=DEFAULT_CITY_CODES)
    parser.add_argument("--fxx", default="0,3,6,9,12,15,18,21,24,27,30,33,36")
    parser.add_argument("--model-ids", default=DEFAULT_MODEL_IDS)
    parser.add_argument(
        "--cycle-hours",
        default=DEFAULT_CYCLE_HOURS,
        help="Comma-separated UTC cycle hours to try per date, e.g. 0,6,12,18.",
    )
    parser.add_argument(
        "--model-id-groups",
        default=DEFAULT_MODEL_ID_GROUPS,
        help="Semicolon-separated model-id groups for fallback, e.g. 'gefs_c00_atmos25;gfs_pgrb2_0p25'.",
    )
    parser.add_argument("--start-date", default=None)
    parser.add_argument("--end-date", default=None)
    parser.add_argument("--max-batches", type=int, default=2)
    parser.add_argument("--cycle-hour", type=int, default=0)
    parser.add_argument("--metadata-retries", type=int, default=2)
    parser.add_argument("--network-timeout-seconds", type=float, default=DEFAULT_NETWORK_TIMEOUT_SECONDS)
    parser.add_argument("--min-cycle-age-hours", type=float, default=DEFAULT_MIN_CYCLE_AGE_HOURS)
    parser.add_argument("--skip-network-preflight", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--oldest-first", action="store_true")
    args = parser.parse_args()
    result = run_herbie_historical_backfill(
        snapshot_dir=args.snapshot_dir,
        output_jsonl=args.output_jsonl,
        state_path=args.state,
        report_path=args.report,
        run_jsonl=args.run_jsonl,
        cache_dir=args.cache_dir,
        city_codes=parse_csv_strings(args.cities),
        fxx_values=parse_csv_ints(args.fxx),
        model_ids=parse_model_ids(args.model_ids),
        cycle_hours=parse_csv_ints(args.cycle_hours),
        model_id_groups=parse_model_id_groups(args.model_id_groups),
        start_date=args.start_date,
        end_date=args.end_date,
        max_batches=args.max_batches,
        cycle_hour=args.cycle_hour,
        metadata_retries=args.metadata_retries,
        network_preflight_enabled=not args.skip_network_preflight,
        network_timeout_seconds=args.network_timeout_seconds,
        min_cycle_age_hours=args.min_cycle_age_hours,
        dry_run=args.dry_run,
        newest_first=not args.oldest_first,
    )
    print(
        "herbie_historical_backfill "
        f"status={result.get('status')} batches={result.get('completed_batches')}/{result.get('attempted_batches')} "
        f"lead_rows={result.get('lead_rows')} ensemble_rows={result.get('ensemble_rows')} "
        f"report={args.report}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
