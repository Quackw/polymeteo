#!/usr/bin/env python3
from __future__ import annotations

"""Sync runtime intraday snapshots into closeout shadow journals.

Closeout journals are seeded from settled markets, while live evidence is
written by ``polymeteo_unified.py`` into ``data/backtest_snapshots``.  This
bridge keeps the readiness counters connected to that runtime evidence without
changing alert or execution permissions.
"""

import argparse
import csv
import importlib
import inspect
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Optional, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR


SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
SYNC_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "shadow_forward_snapshot_sync.md"

MISSING_FORWARD = "missing_forward_runtime_snapshot"
SETTLED_BACKFILL = "settled_market_backfill"


@dataclass(frozen=True)
class JournalBinding:
    label: str
    station: str
    city: str
    module_name: str
    aliases: tuple[str, ...] = ()


JOURNALS: tuple[JournalBinding, ...] = (
    JournalBinding("atlanta", "KATL", "Atlanta", "scripts.update_atlanta_shadow_journal"),
    JournalBinding("austin", "KAUS", "Austin", "scripts.update_austin_shadow_journal"),
    JournalBinding("busan", "RKPK", "Busan", "scripts.update_busan_shadow_journal"),
    JournalBinding("chengdu", "ZUUU", "Chengdu", "scripts.update_chengdu_shadow_journal"),
    JournalBinding("chicago", "KORD", "Chicago", "scripts.update_chicago_shadow_journal"),
    JournalBinding("dallas", "KDAL", "Dallas", "scripts.update_dallas_shadow_journal"),
    JournalBinding("hong_kong", "HKO", "Hong Kong", "scripts.update_hong_kong_shadow_journal", ("HKA", "VHHH")),
    JournalBinding("houston", "KHOU", "Houston", "scripts.update_houston_shadow_journal"),
    JournalBinding("los_angeles", "KLAX", "Los Angeles", "scripts.update_los_angeles_shadow_journal"),
    JournalBinding("milan", "LIMC", "Milan", "scripts.update_milan_shadow_journal"),
    JournalBinding("miami", "KMIA", "Miami", "scripts.update_miami_shadow_journal"),
    JournalBinding("nyc", "KLGA", "New York City", "scripts.update_nyc_shadow_journal"),
    JournalBinding("seattle", "KSEA", "Seattle", "scripts.update_seattle_shadow_journal"),
    JournalBinding("seoul", "RKSI", "Seoul", "scripts.update_seoul_shadow_journal"),
    JournalBinding("shenzhen", "ZGSZ", "Shenzhen", "scripts.update_shenzhen_shadow_journal"),
    JournalBinding("taipei", "RCSS", "Taipei", "scripts.build_taipei_onboarding_pack"),
    JournalBinding("wellington", "NZWN", "Wellington", "scripts.update_wellington_shadow_journal"),
)


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                rows.append(payload)
    return rows


def write_jsonl(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def safe_float(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value)
    if isinstance(value, (list, tuple, dict, set)):
        return bool(value)
    return True


def iter_snapshot_rows(snapshot_dir: Path = SNAPSHOT_DIR) -> Iterable[Dict[str, Any]]:
    for path in sorted(snapshot_dir.glob("*.jsonl")):
        yield from read_jsonl(path)


def timestamp_key(row: Mapping[str, Any]) -> str:
    return str(row.get("timestamp_utc") or row.get("timestamp_iso_utc") or "")


def build_station_day_runtime_index(
    *,
    snapshot_dir: Path = SNAPSHOT_DIR,
    stations: Sequence[str],
) -> Dict[tuple[str, str], Dict[str, Any]]:
    wanted = {station.upper() for station in stations}
    index: Dict[tuple[str, str], Dict[str, Any]] = {}
    for row in iter_snapshot_rows(snapshot_dir):
        station = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if station not in wanted or not local_date:
            continue
        key = (station, local_date)
        current = index.get(key)
        if current is None:
            index[key] = {"latest": row, "snapshot_count": 1}
            continue
        current["snapshot_count"] = int(current.get("snapshot_count") or 0) + 1
        if timestamp_key(row) >= timestamp_key(current.get("latest") or {}):
            current["latest"] = row
    return index


def runtime_statuses(snapshot: Mapping[str, Any]) -> Dict[str, str]:
    forecast = snapshot.get("forecast") if isinstance(snapshot.get("forecast"), Mapping) else {}
    observed = snapshot.get("observed") if isinstance(snapshot.get("observed"), Mapping) else {}
    metar = snapshot.get("metar") if isinstance(snapshot.get("metar"), Mapping) else {}
    market = snapshot.get("market") if isinstance(snapshot.get("market"), Mapping) else {}

    forecast_present = any(has_value(forecast.get(key)) for key in ("final_max", "raw_forecast", "model_ref", "outcome"))
    live_present = any(has_value(observed.get(key)) for key in ("day_max", "market_reference_max", "temperature_truth_max")) or has_value(metar.get("temp"))
    odds = market.get("odds")
    market_present = isinstance(odds, Mapping) and bool(odds)
    market_url_present = has_value(market.get("polymarket_url"))

    if forecast_present:
        forecast_status = "captured_runtime_forecast_snapshot"
    else:
        forecast_status = MISSING_FORWARD

    if live_present:
        live_status = "captured_runtime_live_snapshot"
    else:
        live_status = MISSING_FORWARD

    if market_present:
        market_status = "captured_runtime_market_snapshot"
    elif market_url_present:
        market_status = "captured_runtime_market_without_odds"
    else:
        market_status = "missing_forward_market_snapshot"

    return {
        "forecast_snapshot_status": forecast_status,
        "live_snapshot_status": live_status,
        "market_snapshot_status": market_status,
    }


def runtime_note(snapshot: Mapping[str, Any], *, count: int) -> str:
    forecast = snapshot.get("forecast") if isinstance(snapshot.get("forecast"), Mapping) else {}
    observed = snapshot.get("observed") if isinstance(snapshot.get("observed"), Mapping) else {}
    market = snapshot.get("market") if isinstance(snapshot.get("market"), Mapping) else {}
    return (
        "forward_runtime:"
        f" count={count}"
        f" last_utc={timestamp_key(snapshot)}"
        f" forecast={forecast.get('final_max')}"
        f" observed_max={observed.get('day_max')}"
        f" market_odds={len(market.get('odds') or {}) if isinstance(market.get('odds'), Mapping) else 0}"
    )


def merge_runtime_into_row(row: MutableMapping[str, Any], snapshot_info: Mapping[str, Any]) -> bool:
    latest = snapshot_info.get("latest") if isinstance(snapshot_info.get("latest"), Mapping) else {}
    statuses = runtime_statuses(latest)
    changed = False
    for field, value in statuses.items():
        if value and row.get(field) != value:
            row[field] = value
            changed = True
    note = runtime_note(latest, count=int(snapshot_info.get("snapshot_count") or 0))
    previous_note = str(row.get("operator_notes") or "")
    if not previous_note or previous_note.startswith("forward_runtime:"):
        row["operator_notes"] = note
        changed = True
    row["journal_phase"] = "forward_runtime_snapshot" if not row.get("market_winning_bucket") else row.get("journal_phase", "backfilled_closeout_seed")
    return changed


def build_runtime_only_row(
    *,
    local_date: str,
    city: str,
    station: str,
    fields: Sequence[str],
    settlement_source: str,
    snapshot_info: Mapping[str, Any],
    updated_at_utc: str,
) -> Dict[str, Any]:
    row = {field: "" for field in fields}
    row.update(
        {
            "local_date": local_date,
            "city": city,
            "station": station,
            "journal_phase": "forward_runtime_snapshot",
            "trade_permission": "shadow_only",
            "settlement_source": settlement_source,
            "closeout_status": "pending_closeout",
            "manual_review_status": "not_reviewed",
            "updated_at_utc": updated_at_utc,
        }
    )
    merge_runtime_into_row(row, snapshot_info)
    return row


def apply_runtime_forward_snapshots_to_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    station: str,
    city: str,
    fields: Sequence[str],
    settlement_source: str,
    aliases: Sequence[str] = (),
    snapshot_dir: Path = SNAPSHOT_DIR,
    include_runtime_only_days: bool = True,
    now_utc: Optional[datetime] = None,
) -> tuple[List[Dict[str, Any]], Dict[str, Any]]:
    stations = tuple(dict.fromkeys([station.upper(), *(alias.upper() for alias in aliases)]))
    runtime_index = build_station_day_runtime_index(snapshot_dir=snapshot_dir, stations=stations)
    rows_by_date = {str(row.get("local_date") or ""): dict(row) for row in rows if row.get("local_date")}
    changed_dates: List[str] = []
    added_dates: List[str] = []
    updated_at_utc = (now_utc or datetime.now(timezone.utc)).isoformat(timespec="seconds")

    for runtime_station, local_date in sorted(runtime_index):
        snapshot_info = runtime_index[(runtime_station, local_date)]
        row = rows_by_date.get(local_date)
        if row is None:
            if not include_runtime_only_days:
                continue
            row = build_runtime_only_row(
                local_date=local_date,
                city=city,
                station=station,
                fields=fields,
                settlement_source=settlement_source,
                snapshot_info=snapshot_info,
                updated_at_utc=updated_at_utc,
            )
            rows_by_date[local_date] = row
            added_dates.append(local_date)
            changed_dates.append(local_date)
            continue
        if merge_runtime_into_row(row, snapshot_info):
            row["updated_at_utc"] = updated_at_utc
            changed_dates.append(local_date)

    synced_rows = [rows_by_date[local_date] for local_date in sorted(rows_by_date)]
    forward_rows = [
        row
        for row in synced_rows
        if str(row.get("forecast_snapshot_status") or "") not in {"", MISSING_FORWARD}
    ]
    summary = {
        "station": station,
        "runtime_station_aliases": ",".join(stations),
        "rows": len(synced_rows),
        "runtime_station_days": len(runtime_index),
        "forward_snapshot_entries": len(forward_rows),
        "changed_dates": sorted(set(changed_dates)),
        "added_dates": sorted(set(added_dates)),
    }
    return synced_rows, summary


def render_module_report(module: Any, summary: Mapping[str, Any]) -> None:
    report_path = getattr(module, "JOURNAL_REPORT_PATH", None)
    summarize = getattr(module, "summarize_journal", None)
    render = getattr(module, "render_report", None)
    if not callable(render):
        render = getattr(module, "render_journal_report", None)
    if not report_path or not callable(summarize) or not callable(render):
        return
    rows = read_jsonl(getattr(module, "JOURNAL_JSONL_PATH"))
    journal_summary = summarize(rows)
    signature = inspect.signature(render)
    if not signature.parameters:
        text = render(journal_summary)
    elif "dates_fetched" in signature.parameters:
        text = render(journal_summary, dates_fetched=[])
    elif "dates_updated" in signature.parameters:
        text = render(journal_summary, dates_updated=[])
    else:
        text = render(journal_summary)
    Path(report_path).write_text(text, encoding="utf-8")


def sync_binding(binding: JournalBinding, *, snapshot_dir: Path = SNAPSHOT_DIR) -> Dict[str, Any]:
    module = importlib.import_module(binding.module_name)
    fields = tuple(getattr(module, "JOURNAL_FIELDS"))
    jsonl_path = Path(getattr(module, "JOURNAL_JSONL_PATH"))
    csv_path = Path(getattr(module, "JOURNAL_CSV_PATH"))
    settlement_source = str(getattr(module, "SETTLEMENT_SOURCE", "PENDING_CLOSEOUT"))
    rows, summary = apply_runtime_forward_snapshots_to_rows(
        read_jsonl(jsonl_path),
        station=binding.station,
        city=binding.city,
        fields=fields,
        settlement_source=settlement_source,
        aliases=binding.aliases,
        snapshot_dir=snapshot_dir,
    )
    write_jsonl(jsonl_path, rows)
    write_csv(csv_path, rows, fields)
    render_module_report(module, summary)
    return {
        "label": binding.label,
        "jsonl": str(jsonl_path),
        "csv": str(csv_path),
        **summary,
    }


def render_sync_report(summaries: Sequence[Mapping[str, Any]]) -> str:
    lines = [
        "# Shadow Forward Snapshot Sync",
        "",
        f"- Generated: `{datetime.now(timezone.utc).isoformat(timespec='seconds')}`.",
        "- Scope: local evidence only; no alerts, execution, or trade permissions changed.",
        "",
        "| City | Station | Runtime station-days | Forward entries | Added dates | Changed dates |",
        "| --- | --- | ---: | ---: | --- | --- |",
    ]
    for item in summaries:
        lines.append(
            "| {label} | `{station}` | {runtime_station_days} | {forward_snapshot_entries} | {added} | {changed} |".format(
                label=item.get("label", ""),
                station=item.get("station", ""),
                runtime_station_days=item.get("runtime_station_days", 0),
                forward_snapshot_entries=item.get("forward_snapshot_entries", 0),
                added=", ".join(item.get("added_dates") or []) or "-",
                changed=", ".join(item.get("changed_dates") or []) or "-",
            )
        )
    lines.extend(
        [
            "",
            "Decision:",
            "",
            "- These rows only prove that the local runtime captured forecast/live/market snapshots.",
            "- Closeout alignment and manual review gates still decide whether a city can move beyond shadow.",
            "",
        ]
    )
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sync runtime snapshots into shadow city journals.")
    parser.add_argument("--city", choices=[binding.label for binding in JOURNALS], action="append", help="Limit sync to one city; repeat for several.")
    parser.add_argument("--snapshot-dir", type=Path, default=SNAPSHOT_DIR)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    wanted = set(args.city or [])
    bindings = [binding for binding in JOURNALS if not wanted or binding.label in wanted]
    summaries = [sync_binding(binding, snapshot_dir=args.snapshot_dir) for binding in bindings]
    SYNC_REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    SYNC_REPORT_PATH.write_text(render_sync_report(summaries), encoding="utf-8")
    for summary in summaries:
        print(
            "synced {label}: station_days={runtime_station_days} forward={forward_snapshot_entries} added={added}".format(
                label=summary["label"],
                runtime_station_days=summary["runtime_station_days"],
                forward_snapshot_entries=summary["forward_snapshot_entries"],
                added=len(summary["added_dates"]),
            )
        )
    print(f"report: {SYNC_REPORT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
