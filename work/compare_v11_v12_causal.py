#!/usr/bin/env python3
"""Compare frozen v11 and source-aligned v12 only on causal same-event evidence."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from collections.abc import Iterable, Iterator
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SAFETY = {
    "paper_only": True,
    "decision_influence": False,
    "telegram_sent": False,
    "orders_sent": False,
    "live_changed": False,
    "risk_changed": False,
}
BOARD_TIME_PATTERN = re.compile(rb'"board_generated_at_utc"\s*:\s*"([^"]+)"')


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def parse_time(value: Any) -> datetime | None:
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def journal_records(
    directory: Path,
    *,
    latest_cutoff: datetime | None = None,
    required_station_dates: set[tuple[str, str]] | None = None,
) -> Iterator[dict[str, Any]]:
    """Yield journal rows without retaining the multi-hundred-MB archive.

    A v12 JSONL row contains the complete board.  Keeping every parsed row in
    a list made the small v11 comparison grow with the entire archive and hit
    the service memory limit.  The causal comparison only needs one compact
    best match per v11 station-day.
    """
    for path in sorted(directory.glob("decisions_*.jsonl")):
        try:
            stream = path.open("rb")
        except OSError:
            continue
        with stream:
            for line in stream:
                if latest_cutoff is not None:
                    match = BOARD_TIME_PATTERN.search(line)
                    generated = parse_time(
                        match.group(1).decode("utf-8", errors="replace")
                        if match else None
                    )
                    if generated is None or generated > latest_cutoff:
                        continue
                if required_station_dates and not any(
                    station.encode("utf-8") in line
                    and market_date.encode("utf-8") in line
                    for station, market_date in required_station_dates
                ):
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    yield row


def station_date(position: dict[str, Any]) -> tuple[str, str]:
    contract = ((position.get("entry_passport") or {}).get("station_contract") or {})
    station = str(
        position.get("settlement_station")
        or contract.get("settlement_station")
        or position.get("icao")
        or ""
    ).upper()
    return station, str(position.get("market_date") or "")


def journal_prefilter(v11_state: dict[str, Any]) -> tuple[datetime | None, set[tuple[str, str]]]:
    cutoffs: list[datetime] = []
    station_dates: set[tuple[str, str]] = set()
    for lifecycle in ("closed", "active"):
        collection = v11_state.get(lifecycle)
        if not isinstance(collection, dict):
            continue
        for position in collection.values():
            if not isinstance(position, dict):
                continue
            cutoff = parse_time(position.get("opened_at_utc"))
            station, market_date = station_date(position)
            if cutoff is not None:
                cutoffs.append(cutoff)
            if station and market_date:
                station_dates.add((station, market_date))
    return (max(cutoffs) if cutoffs else None), station_dates


def record_event(
    record: dict[str, Any], station: str, market_date: str
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    receipt = next(
        (
            row
            for row in record.get("event_receipts") or []
            if isinstance(row, dict)
            and str(row.get("icao") or "").upper() == station
            and str(row.get("local_date") or "") == market_date
        ),
        None,
    )
    selected = next(
        (
            row
            for row in record.get("selection_events") or []
            if isinstance(row, dict)
            and str(row.get("icao") or "").upper() == station
            and str(row.get("local_date") or "") == market_date
        ),
        None,
    )
    return receipt, selected


def compact_record_match(
    record: dict[str, Any],
    receipt: dict[str, Any],
    selected: dict[str, Any] | None,
) -> dict[str, Any]:
    selection = (selected or {}).get("single_monetary_shadow_selection") or {}
    role = selection.get("role")
    alternatives = (selected or {}).get("alternatives") or {}
    return {
        "board_generated_at_utc": record.get("board_generated_at_utc"),
        "capture_generation_id": record.get("capture_generation_id"),
        "receipt_selected": receipt.get("selected"),
        "event": {
            "single_monetary_shadow_selection": selection,
            "alternatives": {role: alternatives.get(role)} if role else {},
        }
        if selected is not None
        else None,
    }


def causal_matches(
    records: Iterable[dict[str, Any]],
    targets: dict[str, tuple[str, str, datetime]],
) -> dict[str, dict[str, Any]]:
    """Find latest causal matches in one streaming pass over the journal."""
    best: dict[str, tuple[datetime, dict[str, Any]]] = {}
    for record in records:
        generated = parse_time(record.get("board_generated_at_utc"))
        if generated is None:
            continue
        for target_id, (station, market_date, cutoff) in targets.items():
            if generated > cutoff:
                continue
            prior = best.get(target_id)
            if prior is not None and prior[0] >= generated:
                continue
            receipt, selected = record_event(record, station, market_date)
            if receipt is not None:
                best[target_id] = (
                    generated,
                    compact_record_match(record, receipt, selected),
                )
    return {key: value[1] for key, value in best.items()}


def c_to_market(value_c: float, unit: str) -> float:
    return value_c * 9.0 / 5.0 + 32.0 if unit.upper() == "F" else value_c


def winning_bucket(value_c: float, passport: dict[str, Any]) -> int:
    value = c_to_market(value_c, str(passport.get("market_temperature_unit") or "C"))
    if passport.get("bucket_rule") == "one_decimal_floor":
        return math.floor(value)
    return math.floor(value + 0.5)


def score_v12(
    event: dict[str, Any] | None,
    weather_passport: dict[str, Any] | None,
) -> dict[str, Any]:
    if not isinstance(event, dict):
        return {"status": "not_selected"}
    selection = event.get("single_monetary_shadow_selection")
    if not isinstance(selection, dict):
        return {"status": "not_selected"}
    if not isinstance(weather_passport, dict) or weather_passport.get("status") != "PROVEN":
        return {"status": "NO_EVIDENCE", "reason": "official_weather_closeout_missing"}
    value_c = weather_passport.get("official_daily_max_c")
    try:
        value_c = float(value_c)
    except (TypeError, ValueError):
        return {"status": "NO_EVIDENCE", "reason": "official_weather_max_not_numeric"}
    alternative = (event.get("alternatives") or {}).get(selection.get("role")) or {}
    quote = alternative.get("quote") if isinstance(alternative, dict) else {}
    interval = quote.get("bucket_interval_c") if isinstance(quote, dict) else None
    inside_interval: bool | None = None
    if isinstance(interval, dict):
        low = interval.get("low")
        high = interval.get("high")
        try:
            low_value = float(low) if low is not None else None
            high_value = float(high) if high is not None else None
        except (TypeError, ValueError):
            return {"status": "NO_EVIDENCE", "reason": "selected_bucket_interval_invalid"}
        if low_value is None and high_value is None:
            return {"status": "NO_EVIDENCE", "reason": "selected_bucket_interval_empty"}
        inside_interval = (
            (low_value is None or value_c >= low_value)
            and (high_value is None or value_c < high_value)
        )
    if inside_interval is None:
        try:
            selected_bucket = int(float(selection.get("bucket_label")))
        except (TypeError, ValueError):
            return {
                "status": "NO_EVIDENCE",
                "reason": "non_numeric_bucket_without_interval",
            }
        inside_interval = winning_bucket(value_c, weather_passport) == selected_bucket
    actual_bucket = winning_bucket(value_c, weather_passport)
    side = str(selection.get("side") or "").upper()
    if side not in {"YES", "NO"}:
        return {"status": "NO_EVIDENCE", "reason": "selected_side_invalid"}
    won = inside_interval if side == "YES" else not inside_interval
    execution = alternative.get("execution") if isinstance(alternative, dict) else {}
    if not isinstance(execution, dict) or execution.get("entry_execution_status") != "executable":
        return {"status": "NO_EVIDENCE", "reason": "v12_execution_not_proven"}
    shares = float(execution.get("shares") or 0.0)
    stake = float(execution.get("stake_usd") or 0.0)
    fee = float(execution.get("entry_fee_usd") or 0.0)
    pnl = shares * (1.0 if won else 0.0) - stake - fee
    return {
        "status": "scored",
        "won": won,
        "actual_bucket": actual_bucket,
        "selected_bucket_label": selection.get("bucket_label"),
        "official_value_inside_selected_interval": inside_interval,
        "official_daily_max_c": value_c,
        "hold_pnl_after_entry_costs_usd": round(pnl, 6),
    }


def build(
    v11_state: dict[str, Any],
    records: Iterable[dict[str, Any]],
    closeouts: dict[str, Any],
) -> dict[str, Any]:
    weather = closeouts.get("passports") if isinstance(closeouts.get("passports"), dict) else {}
    source_positions: list[tuple[str, str, dict[str, Any]]] = []
    targets: dict[str, tuple[str, str, datetime]] = {}
    for lifecycle in ("closed", "active"):
        collection = v11_state.get(lifecycle)
        if not isinstance(collection, dict):
            continue
        for key, position in collection.items():
            if not isinstance(position, dict):
                continue
            target_id = f"{lifecycle}:{key}"
            source_positions.append((target_id, str(key), position))
            station, market_date = station_date(position)
            cutoff = parse_time(position.get("opened_at_utc"))
            if station and market_date and cutoff is not None:
                targets[target_id] = (station, market_date, cutoff)
    matches = causal_matches(records, targets)
    positions: list[dict[str, Any]] = []
    for target_id, key, position in source_positions:
            station, market_date = station_date(position)
            cutoff = parse_time(position.get("opened_at_utc"))
            row = {
                "position_key": key,
                "station": station,
                "market_date": market_date,
                "v11_opened_at_utc": position.get("opened_at_utc"),
                "v11_role": position.get("selected_role"),
                "v11_bucket": position.get("bucket"),
                "v11_status": position.get("status"),
            }
            if cutoff is None:
                positions.append(
                    {
                        **row,
                        "comparison_status": "NO_EVIDENCE",
                        "reason": "v11_entry_time_missing",
                    }
                )
                continue
            match = matches.get(target_id)
            if match is None:
                positions.append(
                    {
                        **row,
                        "comparison_status": "NO_EVIDENCE",
                        "reason": "no_v12_record_at_or_before_v11_entry",
                    }
                )
                continue
            event = match.get("event")
            selection = (event or {}).get("single_monetary_shadow_selection") or {}
            score = score_v12(event, weather.get(str(key)))
            positions.append(
                {
                    **row,
                    "comparison_status": "PROVEN",
                    "reason": "same_station_date_v12_record_known_by_v11_entry_time",
                    "v12_board_generated_at_utc": match.get("board_generated_at_utc"),
                    "v12_capture_generation_id": match.get("capture_generation_id"),
                    "v12_selected": match.get("receipt_selected"),
                    "v12_role": selection.get("role"),
                    "v12_bucket": selection.get("bucket_label"),
                    "selection_agreement": (
                        str(position.get("selected_role")) == str(selection.get("role"))
                        and str(position.get("bucket")) == str(selection.get("bucket_label"))
                    )
                    if selection
                    else False,
                    "v12_score": score,
                }
            )
    proven = [row for row in positions if row["comparison_status"] == "PROVEN"]
    scored = [
        row["v12_score"]
        for row in proven
        if (row.get("v12_score") or {}).get("status") == "scored"
    ]
    return {
        "schema_version": "v11_v12_causal_comparison_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": {
            "v11_positions": len(positions),
            "causally_comparable": len(proven),
            "no_evidence": len(positions) - len(proven),
            "selection_agreements": sum(row.get("selection_agreement") is True for row in proven),
            "v12_scored": len(scored),
            "v12_hold_pnl_after_entry_costs_usd": round(
                sum(float(row["hold_pnl_after_entry_costs_usd"]) for row in scored), 6
            ),
        },
        "positions": positions,
        "causal_policy": (
            "v12 board must exist for same station/date at or before v11 opened_at; "
            "later boards are never used to claim a comparison"
        ),
        "safety": SAFETY,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--v11-state",
        type=Path,
        default=ROOT / "outputs/post_peak_upper_no_v11_forward/state.json",
    )
    parser.add_argument(
        "--v12-journal-dir",
        type=Path,
        default=ROOT / "outputs/source_aligned_v12_shadow/journal",
    )
    parser.add_argument(
        "--official-weather-closeouts",
        type=Path,
        default=ROOT / "outputs/official_weather_closeouts/latest.json",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "outputs/v11_v12_causal_comparison/latest.json",
    )
    args = parser.parse_args()
    v11_state = read_json(args.v11_state)
    latest_cutoff, station_dates = journal_prefilter(v11_state)
    report = build(
        v11_state,
        journal_records(
            args.v12_journal_dir,
            latest_cutoff=latest_cutoff,
            required_station_dates=station_dates,
        ),
        read_json(args.official_weather_closeouts),
    )
    atomic_json(args.output, report)
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
