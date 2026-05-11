#!/usr/bin/env python3
"""Replay historical city-days by joining snapshots, Herbie surfaces, and lessons.

This is a shadow-only analysis layer. It does not change live cards, signals, or
trading decisions. The goal is to reconstruct what the bot saw during the day,
compare that path with Herbie bucket probabilities and final/provisional truth,
and expose where the model was useful or misleading.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, DefaultDict, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.polymeteo_2_0_edge_scoreboard import round_half_up, safe_float, truth_for_snapshot  # noqa: E402


DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_HERBIE_PROB_JSONL = BASE_DIR / "data" / "polymeteo2_herbie_bucket_probabilities.jsonl"
DEFAULT_CASEBOOK_JSON = BASE_DIR / "reports" / "analysis" / "operator_lesson_casebook.json"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_replay_latest.json"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_replay_latest.csv"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_replay_latest.md"
DEFAULT_RUNS_JSONL = BASE_DIR / "data" / "polymeteo2_historical_replay_runs.jsonl"


def generated_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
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


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def fmt_temp(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    if abs(number - round(number)) < 0.01:
        return f"{int(round(number))}C"
    return f"{number:.1f}C"


def fmt_pct(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    if abs(number) <= 1.0:
        number *= 100.0
    return f"{number:.0f}%"


def normalize_probability(value: Any) -> Optional[float]:
    number = safe_float(value)
    if number is None:
        return None
    if abs(number) > 1.0:
        number /= 100.0
    return max(0.0, min(1.0, number))


def observed(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("observed") if isinstance(row.get("observed"), dict) else {}


def metar(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("metar") if isinstance(row.get("metar"), dict) else {}


def market(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("market") if isinstance(row.get("market"), dict) else {}


def signals(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("signals") if isinstance(row.get("signals"), dict) else {}


def weather_core(row: Mapping[str, Any]) -> Mapping[str, Any]:
    return row.get("weather_core") if isinstance(row.get("weather_core"), dict) else {}


def snapshot_time(row: Mapping[str, Any]) -> str:
    return str(row.get("timestamp_utc") or row.get("timestamp_iso_utc") or "")


def parse_timestamp(value: Any) -> Optional[datetime]:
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
    return parsed.astimezone(timezone.utc)


def iso_timestamp(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def market_label_bucket(label: Any) -> Optional[int]:
    text = str(label or "")
    digits = ""
    started = False
    for char in text:
        if char.isdigit() or char in ".-,":
            digits += "." if char == "," else char
            started = True
        elif started:
            break
    value = safe_float(digits)
    return round_half_up(value) if value is not None else None


def best_market_from_odds(odds: Mapping[str, Any]) -> Dict[str, Any]:
    best: Dict[str, Any] = {}
    for label, raw_probability in odds.items():
        probability = normalize_probability(raw_probability)
        if probability is None:
            continue
        if not best or probability > float(best.get("probability") or -1.0):
            best = {
                "label": str(label),
                "bucket": market_label_bucket(label),
                "probability": probability,
            }
    return best


def market_leader(row: Mapping[str, Any]) -> Dict[str, Any]:
    payload = market(row)
    leader = payload.get("market_leader") if isinstance(payload.get("market_leader"), dict) else {}
    if leader:
        return {
            "label": str(leader.get("label") or ""),
            "bucket": round_half_up(leader.get("bucket")) if safe_float(leader.get("bucket")) is not None else market_label_bucket(leader.get("label")),
            "probability": normalize_probability(leader.get("probability")),
        }
    odds = payload.get("odds") if isinstance(payload.get("odds"), dict) else {}
    return best_market_from_odds(odds)


def compact_leader(leader: Mapping[str, Any]) -> str:
    label = str(leader.get("label") or "").strip()
    bucket = leader.get("bucket")
    if not label and bucket is not None:
        label = fmt_temp(bucket)
    elif label and "C" not in label and "°" not in label and "≤" not in label and "≥" not in label:
        label = f"{label}C"
    return f"{label or 'n/a'} {fmt_pct(leader.get('probability'))}"


def market_leader_changes(rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    changes: List[Dict[str, Any]] = []
    previous_key: Optional[Tuple[str, Optional[int]]] = None
    for row in rows:
        leader = market_leader(row)
        if not leader:
            continue
        key = (str(leader.get("label") or ""), leader.get("bucket"))
        if key == previous_key:
            continue
        changes.append(
            {
                "local_time": row.get("local_time"),
                "timestamp_utc": snapshot_time(row),
                "label": leader.get("label"),
                "bucket": leader.get("bucket"),
                "probability": leader.get("probability"),
                "leader_label": leader.get("label"),
                "leader_bucket": leader.get("bucket"),
                "leader_probability": leader.get("probability"),
            }
        )
        previous_key = key
    return changes


def temperature_points(rows: Sequence[Mapping[str, Any]], *, limit: int = 9) -> List[Dict[str, Any]]:
    points: List[Dict[str, Any]] = []
    seen = set()
    for row in rows:
        current = safe_float(metar(row).get("temp"))
        raw = safe_float(metar(row).get("raw_temp"))
        day_max = safe_float(observed(row).get("day_max"))
        key = (row.get("local_time"), current, raw, day_max)
        if key in seen:
            continue
        seen.add(key)
        points.append(
            {
                "local_time": row.get("local_time"),
                "timestamp_utc": snapshot_time(row),
                "current_temp_c": current,
                "raw_temp_c": raw,
                "day_max_c": day_max,
                "day_state": signals(row).get("day_state") or weather_core(row).get("day_state"),
            }
        )
    if len(points) <= limit:
        return points
    keep_indexes = {0, len(points) - 1}
    max_idx = max(range(len(points)), key=lambda idx: safe_float(points[idx].get("day_max_c")) or -999.0)
    keep_indexes.add(max_idx)
    step = max(1, len(points) // (limit - 2))
    keep_indexes.update(range(0, len(points), step))
    return [points[idx] for idx in sorted(keep_indexes)[:limit]]


def peak_snapshot(rows: Sequence[Mapping[str, Any]], truth_max: Optional[float]) -> Dict[str, Any]:
    points: List[Tuple[datetime, Mapping[str, Any], float]] = []
    for row in rows:
        timestamp = parse_timestamp(snapshot_time(row))
        day_max = safe_float(observed(row).get("day_max"))
        if timestamp is None or day_max is None:
            continue
        points.append((timestamp, row, day_max))

    if not points:
        return {
            "truth_peak_timestamp_utc": None,
            "truth_peak_local_time": None,
            "truth_peak_day_state": None,
            "truth_peak_observed_max_c": None,
            "truth_peak_current_temp_c": None,
            "truth_peak_source": "unknown",
        }

    source = "truth_threshold"
    target = truth_max
    if target is None:
        target = max(day_max for _, _, day_max in points)
        source = "observed_max"

    candidates = [(timestamp, row, day_max) for timestamp, row, day_max in points if day_max >= float(target) - 0.05]
    if not candidates:
        candidates = [max(points, key=lambda item: item[2])]
        source = "observed_max_fallback"

    timestamp, row, day_max = min(candidates, key=lambda item: item[0])
    return {
        "truth_peak_timestamp_utc": iso_timestamp(timestamp),
        "truth_peak_local_time": row.get("local_time"),
        "truth_peak_day_state": signals(row).get("day_state") or weather_core(row).get("day_state"),
        "truth_peak_observed_max_c": day_max,
        "truth_peak_current_temp_c": safe_float(metar(row).get("temp")),
        "truth_peak_source": source,
    }


def probability_for_bucket(probabilities: Mapping[str, Any], bucket: Optional[int]) -> Optional[float]:
    if bucket is None:
        return None
    for key in (bucket, str(bucket)):
        if key in probabilities:
            return safe_float(probabilities.get(key))
    return 0.0


def latest_herbie_by_key(rows: Iterable[Mapping[str, Any]]) -> Dict[Tuple[str, str], Mapping[str, Any]]:
    latest: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    latest_ts: Dict[Tuple[str, str], str] = {}
    for row in rows:
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if not icao or not local_date:
            continue
        key = (icao, local_date)
        ts = str(row.get("generated_at_utc") or row.get("cycle_utc") or "")
        if ts >= latest_ts.get(key, ""):
            latest[key] = row
            latest_ts[key] = ts
    return latest


def lessons_by_key(path: Path) -> Dict[Tuple[str, str], List[Mapping[str, Any]]]:
    payload = read_json(path, [])
    if not isinstance(payload, list):
        return {}
    grouped: DefaultDict[Tuple[str, str], List[Mapping[str, Any]]] = defaultdict(list)
    for item in payload:
        if not isinstance(item, dict):
            continue
        icao = str(item.get("station_icao") or "").upper()
        date = str(item.get("date") or "")
        if icao and date:
            grouped[(icao, date)].append(item)
    return dict(grouped)


def snapshot_paths(snapshot_dir: Path, *, start_date: Optional[str], end_date: Optional[str], max_days: Optional[int]) -> List[Path]:
    paths = sorted(snapshot_dir.glob("*.jsonl"))
    if start_date:
        paths = [path for path in paths if path.stem >= start_date]
    if end_date:
        paths = [path for path in paths if path.stem <= end_date]
    if max_days is not None and max_days > 0:
        paths = paths[-max_days:]
    return paths


def load_snapshot_groups(paths: Sequence[Path], city_filter: Optional[set[str]] = None) -> Dict[Tuple[str, str], List[Mapping[str, Any]]]:
    grouped: DefaultDict[Tuple[str, str], List[Mapping[str, Any]]] = defaultdict(list)
    for path in paths:
        for row in read_jsonl(path):
            icao = str(row.get("icao") or "").upper()
            local_date = str(row.get("local_date") or path.stem)
            if not icao or not local_date:
                continue
            if local_date > path.stem:
                continue
            if city_filter and icao not in city_filter:
                continue
            grouped[(icao, local_date)].append(row)
    return {key: sorted(rows, key=snapshot_time) for key, rows in grouped.items()}


def classify_case(row: Mapping[str, Any]) -> str:
    finality = str(row.get("truth_finality") or "")
    if not row.get("has_herbie"):
        return "no_herbie_yet"
    if finality == "pending":
        return "pending_truth"
    if finality != "confirmed":
        return "provisional_truth"
    error = safe_float(row.get("herbie_bucket_error"))
    if error is None:
        return "unscored"
    if error == 0:
        return "herbie_exact"
    if abs(error) <= 1:
        return "herbie_near"
    if error > 0:
        return "herbie_too_warm"
    return "herbie_too_cold"


def replay_rows(
    snapshot_groups: Mapping[Tuple[str, str], Sequence[Mapping[str, Any]]],
    herbie_by_key: Mapping[Tuple[str, str], Mapping[str, Any]],
    lessons: Mapping[Tuple[str, str], List[Mapping[str, Any]]],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for key, day_rows in sorted(snapshot_groups.items()):
        icao, local_date = key
        if not day_rows:
            continue
        first = day_rows[0]
        latest = day_rows[-1]
        truth = truth_for_snapshot(latest)
        truth_bucket = truth.get("truth_bucket_c")
        truth_bucket_int = round_half_up(truth_bucket) if safe_float(truth_bucket) is not None else None
        truth_max = safe_float(truth.get("truth_max_c"))
        temp_values = [safe_float(observed(row).get("day_max")) for row in day_rows]
        temp_values = [value for value in temp_values if value is not None]
        max_seen = max(temp_values) if temp_values else None
        leaders = market_leader_changes(day_rows)
        latest_leader = market_leader(latest)
        leader_buckets = [item.get("leader_bucket") for item in leaders if item.get("leader_bucket") is not None]
        leader_switch_count = max(0, len(leaders) - 1)
        final_bucket_seen_as_leader = truth_bucket_int in leader_buckets if truth_bucket_int is not None else None
        peak = peak_snapshot(day_rows, truth_max)

        herbie = herbie_by_key.get(key)
        probabilities = herbie.get("probabilities") if isinstance(herbie, dict) and isinstance(herbie.get("probabilities"), dict) else {}
        herbie_best = round_half_up(herbie.get("best_bucket_c")) if herbie and safe_float(herbie.get("best_bucket_c")) is not None else None
        herbie_forecast = safe_float(herbie.get("forecast_tmax_c")) if herbie else None
        herbie_prob_truth = probability_for_bucket(probabilities, truth_bucket_int) if herbie else None
        bucket_error = herbie_best - truth_bucket_int if herbie_best is not None and truth_bucket_int is not None else None
        tmax_error = herbie_forecast - truth_max if herbie_forecast is not None and truth_max is not None else None
        lesson_items = lessons.get(key, [])

        row: Dict[str, Any] = {
            "generated_at_utc": generated_now(),
            "mode": "shadow_only",
            "icao": icao,
            "city": latest.get("city") or first.get("city") or icao,
            "local_date": local_date,
            "snapshot_count": len(day_rows),
            "first_local_time": first.get("local_time"),
            "last_local_time": latest.get("local_time"),
            "latest_timestamp_utc": snapshot_time(latest),
            "truth_max_c": truth.get("truth_max_c"),
            "truth_bucket_c": truth_bucket_int,
            "truth_finality": truth.get("truth_finality"),
            "truth_status": truth.get("truth_status"),
            "truth_peak_timestamp_utc": peak.get("truth_peak_timestamp_utc"),
            "truth_peak_local_time": peak.get("truth_peak_local_time"),
            "truth_peak_day_state": peak.get("truth_peak_day_state"),
            "truth_peak_observed_max_c": peak.get("truth_peak_observed_max_c"),
            "truth_peak_current_temp_c": peak.get("truth_peak_current_temp_c"),
            "truth_peak_source": peak.get("truth_peak_source"),
            "observed_max_seen_c": max_seen,
            "latest_current_temp_c": safe_float(metar(latest).get("temp")),
            "latest_raw_temp_c": safe_float(metar(latest).get("raw_temp")),
            "latest_day_state": signals(latest).get("day_state") or weather_core(latest).get("day_state"),
            "latest_boundary_risk": signals(latest).get("boundary_risk_status") or weather_core(latest).get("boundary_risk_status"),
            "latest_source_divergence_status": observed(latest).get("temperature_source_divergence_status"),
            "latest_market_leader": compact_leader(latest_leader),
            "leader_switch_count": leader_switch_count,
            "final_bucket_seen_as_leader": final_bucket_seen_as_leader,
            "market_leader_path": " -> ".join(compact_leader(item) for item in leaders[:12]),
            "temperature_path": " | ".join(
                f"{point.get('local_time')} T {fmt_temp(point.get('current_temp_c'))} max {fmt_temp(point.get('day_max_c'))} {point.get('day_state') or ''}".strip()
                for point in temperature_points(day_rows)
            ),
            "has_herbie": bool(herbie),
            "herbie_cycle_utc": herbie.get("cycle_utc") if herbie else None,
            "herbie_forecast_tmax_c": herbie_forecast,
            "herbie_best_bucket_c": herbie_best,
            "herbie_best_probability": safe_float(herbie.get("best_probability")) if herbie else None,
            "herbie_probability_assigned_to_truth": herbie_prob_truth,
            "herbie_bucket_error": bucket_error,
            "herbie_abs_bucket_error": abs(bucket_error) if bucket_error is not None else None,
            "herbie_tmax_error_c": tmax_error,
            "herbie_probability_summary": herbie.get("probability_summary") if herbie else None,
            "herbie_source_bucket_votes": json.dumps(herbie.get("source_bucket_votes") or {}, ensure_ascii=False, sort_keys=True) if herbie else None,
            "lesson_count": len(lesson_items),
            "lesson_ids": ", ".join(str(item.get("lesson_id") or "") for item in lesson_items if item.get("lesson_id")),
        }
        row["case_class"] = classify_case(row)
        rows.append(row)
    return rows


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    with_herbie = [row for row in rows if row.get("has_herbie")]
    confirmed = [
        row
        for row in with_herbie
        if row.get("truth_finality") == "confirmed" and row.get("herbie_bucket_error") is not None
    ]
    scored = confirmed
    provisional = [row for row in with_herbie if row.get("truth_finality") == "provisional"]
    pending = [row for row in with_herbie if row.get("truth_finality") == "pending"]

    def rate(items: Sequence[Mapping[str, Any]], predicate) -> Optional[float]:
        if not items:
            return None
        return round(sum(1 for item in items if predicate(item)) / len(items), 3)

    def avg(items: Sequence[Mapping[str, Any]], field: str) -> Optional[float]:
        values = [safe_float(item.get(field)) for item in items]
        values = [value for value in values if value is not None]
        if not values:
            return None
        return round(sum(values) / len(values), 3)

    by_city: DefaultDict[str, Dict[str, Any]] = defaultdict(
        lambda: {
            "rows": 0,
            "with_herbie": 0,
            "scored": 0,
            "exact_hits": 0,
            "within_one": 0,
            "too_warm": 0,
            "too_cold": 0,
            "pending_truth": 0,
        }
    )
    for row in rows:
        icao = str(row.get("icao") or "")
        item = by_city[icao]
        item["icao"] = icao
        item["city"] = row.get("city") or icao
        item["rows"] += 1
        if row.get("has_herbie"):
            item["with_herbie"] += 1
        if row.get("truth_finality") == "pending":
            item["pending_truth"] += 1
        error = safe_float(row.get("herbie_bucket_error"))
        if error is None or row.get("truth_finality") != "confirmed":
            continue
        item["scored"] += 1
        if error == 0:
            item["exact_hits"] += 1
        if abs(error) <= 1:
            item["within_one"] += 1
        if error > 0:
            item["too_warm"] += 1
        elif error < 0:
            item["too_cold"] += 1

    city_rows = []
    for item in sorted(by_city.values(), key=lambda value: str(value.get("icao"))):
        scored_n = int(item["scored"] or 0)
        item["exact_hit_rate"] = round(item["exact_hits"] / scored_n, 3) if scored_n else None
        item["within_one_rate"] = round(item["within_one"] / scored_n, 3) if scored_n else None
        city_rows.append(item)

    class_counts: DefaultDict[str, int] = defaultdict(int)
    for row in rows:
        class_counts[str(row.get("case_class") or "unknown")] += 1

    return {
        "rows": len(rows),
        "with_herbie": len(with_herbie),
        "scored": len(scored),
        "confirmed_scored": len(confirmed),
        "provisional_with_herbie": len(provisional),
        "pending_with_herbie": len(pending),
        "exact_hit_rate_confirmed": rate(confirmed, lambda row: safe_float(row.get("herbie_bucket_error")) == 0),
        "within_one_rate_confirmed": rate(confirmed, lambda row: abs(safe_float(row.get("herbie_bucket_error")) or 999.0) <= 1),
        "mean_abs_bucket_error_confirmed": avg(confirmed, "herbie_abs_bucket_error"),
        "mean_tmax_error_c_confirmed": avg(confirmed, "herbie_tmax_error_c"),
        "class_counts": dict(sorted(class_counts.items())),
        "by_city": city_rows,
    }


def write_json(path: Path, rows: Sequence[Mapping[str, Any]], summary: Mapping[str, Any], source_paths: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at_utc": generated_now(),
        "mode": "shadow_only",
        "source_paths": dict(source_paths),
        "summary": summary,
        "rows": list(rows),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "icao",
        "city",
        "local_date",
        "truth_finality",
        "truth_max_c",
        "truth_bucket_c",
        "truth_peak_timestamp_utc",
        "truth_peak_local_time",
        "truth_peak_day_state",
        "truth_peak_observed_max_c",
        "truth_peak_current_temp_c",
        "truth_peak_source",
        "observed_max_seen_c",
        "latest_day_state",
        "latest_boundary_risk",
        "latest_source_divergence_status",
        "latest_market_leader",
        "leader_switch_count",
        "final_bucket_seen_as_leader",
        "has_herbie",
        "herbie_cycle_utc",
        "herbie_forecast_tmax_c",
        "herbie_best_bucket_c",
        "herbie_best_probability",
        "herbie_probability_assigned_to_truth",
        "herbie_bucket_error",
        "herbie_abs_bucket_error",
        "herbie_tmax_error_c",
        "case_class",
        "lesson_count",
        "lesson_ids",
        "market_leader_path",
        "temperature_path",
        "herbie_probability_summary",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_runs_jsonl(path: Path, summary: Mapping[str, Any], source_paths: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at_utc": generated_now(),
        "mode": "shadow_only",
        "summary": summary,
        "source_paths": dict(source_paths),
    }
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")


def write_markdown(path: Path, rows: Sequence[Mapping[str, Any]], summary: Mapping[str, Any], source_paths: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    misses = [
        row
        for row in rows
        if row.get("has_herbie") and row.get("truth_finality") == "confirmed" and safe_float(row.get("herbie_bucket_error")) not in (None, 0.0)
    ]
    misses = sorted(misses, key=lambda row: (safe_float(row.get("herbie_abs_bucket_error")) or 0.0), reverse=True)[:12]
    interesting = [
        row
        for row in rows
        if row.get("lesson_count") or row.get("leader_switch_count") or row.get("case_class") in {"herbie_too_warm", "herbie_too_cold"}
    ][:20]

    lines = [
        "# Polymeteo 2.0 Historical Replay",
        "",
        f"Generated: `{generated_now()}`",
        "",
        "Mode: shadow-only. This report does not change cards, signals, BUY/WAIT/NO, sizing, or execution.",
        "",
        "## Summary",
        "",
        f"- City-days: `{summary.get('rows')}`",
        f"- With Herbie: `{summary.get('with_herbie')}`",
        f"- Scored Herbie rows: `{summary.get('scored')}`",
        f"- Confirmed scored rows: `{summary.get('confirmed_scored')}`",
        f"- Exact hit confirmed: `{fmt_pct(summary.get('exact_hit_rate_confirmed'))}`",
        f"- Within +/-1 bucket confirmed: `{fmt_pct(summary.get('within_one_rate_confirmed'))}`",
        f"- Provisional with Herbie: `{summary.get('provisional_with_herbie')}`",
        f"- Pending with Herbie: `{summary.get('pending_with_herbie')}`",
        f"- Mean abs bucket error confirmed: `{summary.get('mean_abs_bucket_error_confirmed')}`",
        f"- Mean Tmax error confirmed: `{summary.get('mean_tmax_error_c_confirmed')}`",
        "",
        "## By City",
        "",
        "| City | Days | Herbie | Scored | Exact | +/-1 | Warm miss | Cold miss | Pending |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for item in summary.get("by_city") or []:
        lines.append(
            f"| {item.get('city')} / {item.get('icao')} | {item.get('rows')} | {item.get('with_herbie')} | "
            f"{item.get('scored')} | {fmt_pct(item.get('exact_hit_rate'))} | {fmt_pct(item.get('within_one_rate'))} | "
            f"{item.get('too_warm')} | {item.get('too_cold')} | {item.get('pending_truth')} |"
        )

    lines.extend(["", "## Largest Herbie Misses", ""])
    if not misses:
        lines.append("- No scored Herbie misses yet.")
    for row in misses:
        lines.append(
            f"- `{row.get('local_date')}` {row.get('city')} / `{row.get('icao')}`: "
            f"truth `{fmt_temp(row.get('truth_bucket_c'))}`, Herbie `{fmt_temp(row.get('herbie_best_bucket_c'))}`, "
            f"error `{row.get('herbie_bucket_error')}`, class `{row.get('case_class')}`, "
            f"market `{row.get('latest_market_leader')}`."
        )

    lines.extend(["", "## Interesting Replays", ""])
    if not interesting:
        lines.append("- No interesting cases selected yet.")
    for row in interesting:
        lines.extend(
            [
                f"### {row.get('local_date')} {row.get('city')} / {row.get('icao')}",
                "",
                (
                    f"- Fact: `{fmt_temp(row.get('truth_bucket_c'))}` "
                    f"({row.get('truth_finality')}, max `{fmt_temp(row.get('truth_max_c'))}`)."
                ),
                (
                    f"- Herbie: bucket `{fmt_temp(row.get('herbie_best_bucket_c'))}`, "
                    f"P(truth) `{fmt_pct(row.get('herbie_probability_assigned_to_truth'))}`, "
                    f"error `{row.get('herbie_bucket_error')}`, class `{row.get('case_class')}`."
                ),
                f"- Market path: `{row.get('market_leader_path') or 'n/a'}`",
                f"- Weather path: `{row.get('temperature_path') or 'n/a'}`",
            ]
        )
        if row.get("lesson_ids"):
            lines.append(f"- Lessons: `{row.get('lesson_ids')}`")
        lines.append("")

    lines.extend(["## Source Paths", ""])
    for key, value in source_paths.items():
        lines.append(f"- `{key}`: `{value}`")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def run_historical_replay(
    *,
    snapshot_dir: Path = DEFAULT_SNAPSHOT_DIR,
    herbie_jsonl: Path = DEFAULT_HERBIE_PROB_JSONL,
    casebook_json: Path = DEFAULT_CASEBOOK_JSON,
    json_path: Path = DEFAULT_JSON_PATH,
    csv_path: Path = DEFAULT_CSV_PATH,
    md_path: Path = DEFAULT_MD_PATH,
    runs_jsonl: Path = DEFAULT_RUNS_JSONL,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    max_days: Optional[int] = None,
    cities: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    city_filter = {city.upper() for city in cities if city} if cities else None
    paths = snapshot_paths(snapshot_dir, start_date=start_date, end_date=end_date, max_days=max_days)
    snapshot_groups = load_snapshot_groups(paths, city_filter=city_filter)
    herbie_rows = read_jsonl(herbie_jsonl)
    herbie_by_key = latest_herbie_by_key(herbie_rows)
    lesson_groups = lessons_by_key(casebook_json)
    rows = replay_rows(snapshot_groups, herbie_by_key, lesson_groups)
    summary = summarize(rows)
    source_paths = {
        "snapshot_dir": str(snapshot_dir),
        "snapshot_files": len(paths),
        "herbie_jsonl": str(herbie_jsonl),
        "casebook_json": str(casebook_json),
        "start_date": start_date,
        "end_date": end_date,
        "max_days": max_days,
        "cities": ",".join(sorted(city_filter)) if city_filter else None,
    }
    write_json(json_path, rows, summary, source_paths)
    write_csv(csv_path, rows)
    write_markdown(md_path, rows, summary, source_paths)
    write_runs_jsonl(runs_jsonl, summary, source_paths)
    return {
        "status": "ok",
        "row_count": len(rows),
        "with_herbie": summary.get("with_herbie"),
        "scored": summary.get("scored"),
        "confirmed_scored": summary.get("confirmed_scored"),
        "json_path": str(json_path),
        "csv_path": str(csv_path),
        "md_path": str(md_path),
        "runs_jsonl": str(runs_jsonl),
    }


def parse_cities(value: Optional[str]) -> Optional[List[str]]:
    if not value:
        return None
    return [item.strip().upper() for item in value.split(",") if item.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--herbie-jsonl", type=Path, default=DEFAULT_HERBIE_PROB_JSONL)
    parser.add_argument("--casebook-json", type=Path, default=DEFAULT_CASEBOOK_JSON)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--md", type=Path, default=DEFAULT_MD_PATH)
    parser.add_argument("--runs-jsonl", type=Path, default=DEFAULT_RUNS_JSONL)
    parser.add_argument("--start-date", default=None)
    parser.add_argument("--end-date", default=None)
    parser.add_argument("--max-days", type=int, default=None)
    parser.add_argument("--cities", default=None, help="Comma-separated ICAO filter, e.g. EGLC,EHAM,ZSPD")
    args = parser.parse_args()
    result = run_historical_replay(
        snapshot_dir=args.snapshot_dir,
        herbie_jsonl=args.herbie_jsonl,
        casebook_json=args.casebook_json,
        json_path=args.json,
        csv_path=args.csv,
        md_path=args.md,
        runs_jsonl=args.runs_jsonl,
        start_date=args.start_date,
        end_date=args.end_date,
        max_days=args.max_days,
        cities=parse_cities(args.cities),
    )
    print(
        "historical_replay "
        f"status={result.get('status')} rows={result.get('row_count')} "
        f"herbie={result.get('with_herbie')} scored={result.get('scored')} "
        f"report={result.get('md_path')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
