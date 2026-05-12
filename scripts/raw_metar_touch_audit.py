#!/usr/bin/env python3
from __future__ import annotations

"""Audit cases where raw METAR touched a higher bucket before WU confirmed it."""

import argparse
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "raw_metar_touch_audit.md"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "raw_metar_touch_audit_latest.json"


FINALISH_STATUSES = {
    "market_confirmed",
    "settlement_finalized",
    "settlement_confirmed",
    "finalized",
    "confirmed",
}


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def _round(value: Any, digits: int = 1) -> Optional[float]:
    number = _safe_float(value)
    return round(number, digits) if number is not None else None


def _fmt_temp(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return "n/a"
    if abs(number - round(number)) < 0.01:
        return f"{int(round(number))}C"
    return f"{number:.1f}C"


def _fmt_pct(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return "n/a"
    return f"{number * 100:.1f}%"


def _snapshot_paths(snapshot_dir: Path, *, dates: Sequence[str] = ()) -> List[Path]:
    if dates:
        return [snapshot_dir / f"{date}.jsonl" for date in dates]
    return sorted(snapshot_dir.glob("*.jsonl"))


def _iter_jsonl(path: Path) -> Iterable[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def _truth_bucket(snapshot: Mapping[str, Any]) -> Optional[float]:
    observed = snapshot.get("observed") if isinstance(snapshot.get("observed"), dict) else {}
    weather_core = snapshot.get("weather_core") if isinstance(snapshot.get("weather_core"), dict) else {}
    truth = weather_core.get("truth") if isinstance(weather_core.get("truth"), dict) else {}
    for value in (
        truth.get("bucket"),
        observed.get("temperature_truth_bucket"),
        observed.get("market_reference_bucket"),
    ):
        number = _safe_float(value)
        if number is not None:
            return number
    return None


def _truth_status(snapshot: Mapping[str, Any]) -> str:
    observed = snapshot.get("observed") if isinstance(snapshot.get("observed"), dict) else {}
    weather_core = snapshot.get("weather_core") if isinstance(snapshot.get("weather_core"), dict) else {}
    truth = weather_core.get("truth") if isinstance(weather_core.get("truth"), dict) else {}
    return str(
        truth.get("status")
        or observed.get("temperature_truth_contract_status")
        or observed.get("temperature_truth_status")
        or observed.get("market_reference_status")
        or ""
    )


def _is_finalish(status: str) -> bool:
    text = str(status or "").lower()
    return any(token in text for token in FINALISH_STATUSES)


def _latest_snapshot_key(snapshot: Mapping[str, Any]) -> str:
    return str(snapshot.get("timestamp_utc") or snapshot.get("timestamp_iso_utc") or "")


def _event_key(snapshot: Mapping[str, Any], touch: Mapping[str, Any]) -> Tuple[str, str, float, float]:
    return (
        str(snapshot.get("icao") or "").upper(),
        str(snapshot.get("local_date") or ""),
        float(_safe_float(touch.get("raw_bucket")) or -999.0),
        float(_safe_float(touch.get("reference_bucket")) or -999.0),
    )


def build_raw_metar_touch_audit(paths: Sequence[Path]) -> Dict[str, Any]:
    events: Dict[Tuple[str, str, float, float], Dict[str, Any]] = {}
    latest_by_city_day: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for path in paths:
        for snapshot in _iter_jsonl(path):
            icao = str(snapshot.get("icao") or "").upper()
            local_date = str(snapshot.get("local_date") or "")
            if icao and local_date:
                latest_key = (icao, local_date)
                previous = latest_by_city_day.get(latest_key)
                if previous is None or _latest_snapshot_key(snapshot) >= _latest_snapshot_key(previous):
                    latest_by_city_day[latest_key] = snapshot

            touch = snapshot.get("raw_metar_touch") if isinstance(snapshot.get("raw_metar_touch"), dict) else {}
            if not touch.get("active"):
                continue

            key = _event_key(snapshot, touch)
            event = events.setdefault(
                key,
                {
                    "icao": key[0],
                    "city": snapshot.get("city"),
                    "local_date": key[1],
                    "raw_bucket": key[2],
                    "reference_bucket_first": key[3],
                    "first_seen_utc": snapshot.get("timestamp_utc"),
                    "first_seen_local": snapshot.get("local_time"),
                    "last_seen_utc": snapshot.get("timestamp_utc"),
                    "last_seen_local": snapshot.get("local_time"),
                    "touch_count": 0,
                    "max_raw_temp_c": None,
                    "max_market_leader_probability": None,
                    "severities": set(),
                },
            )
            event["touch_count"] += 1
            event["last_seen_utc"] = snapshot.get("timestamp_utc")
            event["last_seen_local"] = snapshot.get("local_time")
            raw_temp = _safe_float(touch.get("raw_temp_c"))
            if raw_temp is not None:
                event["max_raw_temp_c"] = max(event["max_raw_temp_c"] or raw_temp, raw_temp)
            prob = _safe_float(touch.get("market_leader_probability"))
            if prob is not None:
                event["max_market_leader_probability"] = max(event["max_market_leader_probability"] or prob, prob)
            severity = str(touch.get("severity") or "").strip()
            if severity:
                event["severities"].add(severity)

    rows: List[Dict[str, Any]] = []
    for key, event in events.items():
        latest = latest_by_city_day.get((event["icao"], event["local_date"]), {})
        final_bucket = _truth_bucket(latest)
        status = _truth_status(latest)
        finalish = _is_finalish(status)
        raw_bucket = _safe_float(event.get("raw_bucket"))
        if raw_bucket is None or final_bucket is None:
            outcome = "pending"
        elif final_bucket >= raw_bucket:
            outcome = "confirmed" if finalish else "pending_confirmed_so_far"
        elif finalish:
            outcome = "false_alarm"
        else:
            outcome = "pending_false_so_far"
        row = dict(event)
        row["severities"] = sorted(event["severities"])
        row["final_bucket"] = final_bucket
        row["final_status"] = status
        row["outcome"] = outcome
        rows.append(row)

    rows.sort(key=lambda item: (str(item.get("local_date") or ""), str(item.get("icao") or ""), float(item.get("raw_bucket") or -999)))
    counts: Dict[str, int] = {}
    for row in rows:
        counts[str(row.get("outcome") or "unknown")] = counts.get(str(row.get("outcome") or "unknown"), 0) + 1

    resolved = [row for row in rows if row.get("outcome") in {"confirmed", "false_alarm"}]
    confirmed = [row for row in resolved if row.get("outcome") == "confirmed"]
    hit_rate = (len(confirmed) / len(resolved)) if resolved else None
    return {
        "generated_at_utc": datetime.now(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "snapshot_count": sum(1 for path in paths for _ in _iter_jsonl(path)),
        "event_count": len(rows),
        "resolved_count": len(resolved),
        "confirmed_count": len(confirmed),
        "false_alarm_count": len(resolved) - len(confirmed),
        "resolved_hit_rate": hit_rate,
        "outcome_counts": counts,
        "events": rows,
    }


def render_report(payload: Mapping[str, Any]) -> str:
    lines = [
        "# Raw METAR Touch Audit",
        "",
        "Проверяем ситуации, когда сырой METAR уже задел верхний бакет, а WU/settlement ещё держал нижний.",
        "",
        f"- Events: `{payload.get('event_count')}`",
        f"- Resolved: `{payload.get('resolved_count')}`",
        f"- Confirmed: `{payload.get('confirmed_count')}`",
        f"- False alarms: `{payload.get('false_alarm_count')}`",
        f"- Resolved hit rate: `{_fmt_pct(payload.get('resolved_hit_rate'))}`",
        "",
        "## Events",
        "",
        "| Date | City | Raw touch | WU/ref first | Final | Outcome | First | Last | Market max |",
        "|---|---:|---:|---:|---:|---|---:|---:|---:|",
    ]
    for row in list(payload.get("events") or [])[-50:]:
        lines.append(
            "| "
            f"{row.get('local_date')} | "
            f"{row.get('icao')} | "
            f"{_fmt_temp(row.get('raw_bucket'))} | "
            f"{_fmt_temp(row.get('reference_bucket_first'))} | "
            f"{_fmt_temp(row.get('final_bucket'))} | "
            f"{row.get('outcome')} | "
            f"{row.get('first_seen_local') or ''} | "
            f"{row.get('last_seen_local') or ''} | "
            f"{_fmt_pct(row.get('max_market_leader_probability'))} |"
        )
    return "\n".join(lines) + "\n"


def run_raw_metar_touch_audit(
    *,
    snapshot_dir: Path = DEFAULT_SNAPSHOT_DIR,
    report_path: Path = DEFAULT_REPORT_PATH,
    json_path: Path = DEFAULT_JSON_PATH,
    dates: Sequence[str] = (),
) -> Dict[str, Any]:
    paths = _snapshot_paths(snapshot_dir, dates=dates)
    payload = build_raw_metar_touch_audit(paths)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_report(payload), encoding="utf-8")
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return {
        "event_count": payload.get("event_count"),
        "resolved_count": payload.get("resolved_count"),
        "confirmed_count": payload.get("confirmed_count"),
        "false_alarm_count": payload.get("false_alarm_count"),
        "resolved_hit_rate": payload.get("resolved_hit_rate"),
        "report_path": str(report_path),
        "json_path": str(json_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--date", action="append", default=[], help="Limit to YYYY-MM-DD snapshot file; repeatable")
    args = parser.parse_args()
    result = run_raw_metar_touch_audit(
        snapshot_dir=args.snapshot_dir,
        report_path=args.report,
        json_path=args.json,
        dates=args.date,
    )
    print(
        "raw_metar_touch_audit "
        f"events={result['event_count']} resolved={result['resolved_count']} "
        f"confirmed={result['confirmed_count']} false={result['false_alarm_count']} "
        f"report={result['report_path']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
