#!/usr/bin/env python3
"""Score Herbie bucket probability surfaces against available Tmax truth."""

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
from scripts.polymeteo_2_0_edge_scoreboard import (  # noqa: E402
    latest_snapshot_path,
    load_jsonl,
    round_half_up,
    safe_float,
    truth_for_snapshot,
)


DEFAULT_PROBABILITY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bucket_probabilities_latest.json"
DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_probability_scoreboard.json"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_probability_scoreboard.csv"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_probability_scoreboard.md"
DEFAULT_JSONL_PATH = BASE_DIR / "data" / "polymeteo2_herbie_probability_scoreboard.jsonl"


def generated_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_probability_surfaces(path: Path) -> List[Mapping[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get("surfaces") or []
    return [row for row in rows if isinstance(row, dict)]


def latest_by_station_date(snapshots: Iterable[Mapping[str, Any]]) -> Dict[Tuple[str, str], Mapping[str, Any]]:
    latest: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    latest_ts: Dict[Tuple[str, str], str] = {}
    for snapshot in snapshots:
        icao = str(snapshot.get("icao") or "").upper()
        local_date = str(snapshot.get("local_date") or "")
        ts = str(snapshot.get("timestamp_utc") or "")
        if not icao or not local_date:
            continue
        key = (icao, local_date)
        if ts >= latest_ts.get(key, ""):
            latest[key] = snapshot
            latest_ts[key] = ts
    return latest


def probability_for_bucket(probabilities: Mapping[str, Any], bucket: Optional[int]) -> Optional[float]:
    if bucket is None:
        return None
    for key in (bucket, str(bucket)):
        if key in probabilities:
            return safe_float(probabilities.get(key))
    return 0.0


def score_surfaces(
    surfaces: Iterable[Mapping[str, Any]],
    snapshots_by_key: Mapping[Tuple[str, str], Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for item in surfaces:
        icao = str(item.get("icao") or "").upper()
        local_date = str(item.get("local_date") or "")
        snapshot = snapshots_by_key.get((icao, local_date))
        truth: Dict[str, Any]
        if snapshot is None:
            truth = {
                "truth_max_c": None,
                "truth_bucket_c": None,
                "truth_finality": "pending",
                "truth_status": "no_snapshot_for_station_date",
                "snapshot_timestamp_utc": None,
            }
        else:
            truth = truth_for_snapshot(snapshot)

        probabilities = item.get("probabilities") if isinstance(item.get("probabilities"), dict) else {}
        best_bucket = item.get("best_bucket_c")
        best_bucket_int = round_half_up(float(best_bucket)) if safe_float(best_bucket) is not None else None
        truth_bucket = truth.get("truth_bucket_c")
        truth_bucket_int = round_half_up(float(truth_bucket)) if safe_float(truth_bucket) is not None else None
        current_bucket_match = best_bucket_int == truth_bucket_int if truth_bucket_int is not None and best_bucket_int is not None else None
        top_hit = current_bucket_match if truth.get("truth_finality") == "confirmed" else None
        bucket_error = best_bucket_int - truth_bucket_int if truth_bucket_int is not None and best_bucket_int is not None else None
        prob_truth = probability_for_bucket(probabilities, truth_bucket_int)

        rows.append(
            {
                "generated_at_utc": generated_now(),
                "mode": "shadow_only",
                "icao": icao,
                "city": item.get("city") or icao,
                "local_date": local_date,
                "cycle_utc": item.get("cycle_utc"),
                "forecast_tmax_c": item.get("forecast_tmax_c"),
                "mean_true_tmax_c": item.get("mean_true_tmax_c"),
                "std_true_tmax_c": item.get("std_true_tmax_c"),
                "best_bucket_c": best_bucket_int,
                "best_probability": item.get("best_probability"),
                "probability_assigned_to_truth": prob_truth,
                "current_bucket_match": current_bucket_match,
                "top_bucket_hit": top_hit,
                "bucket_error": bucket_error,
                "abs_bucket_error": abs(bucket_error) if bucket_error is not None else None,
                "calibration_sample_size": item.get("calibration_sample_size"),
                "calibration_method": item.get("calibration_method"),
                "ensemble_count": item.get("ensemble_count"),
                "ensemble_spread_c": item.get("ensemble_spread_c"),
                "probability_summary": item.get("probability_summary"),
                **truth,
            }
        )
    return rows


def summarize(rows: Iterable[Mapping[str, Any]]) -> Dict[str, Any]:
    rows = list(rows)
    confirmed = [row for row in rows if row.get("truth_finality") == "confirmed"]
    provisional = [row for row in rows if row.get("truth_finality") == "provisional"]
    pending = [row for row in rows if row.get("truth_finality") == "pending"]

    def hit_rate(items: List[Mapping[str, Any]]) -> Optional[float]:
        usable = [row for row in items if row.get("top_bucket_hit") is not None]
        if not usable:
            return None
        return round(sum(1 for row in usable if row.get("top_bucket_hit") is True) / len(usable), 3)

    def avg(items: List[Mapping[str, Any]], field: str) -> Optional[float]:
        values = [safe_float(row.get(field)) for row in items]
        values = [value for value in values if value is not None]
        if not values:
            return None
        return round(sum(values) / len(values), 3)

    by_city: DefaultDict[str, Dict[str, Any]] = defaultdict(
        lambda: {
            "city": "",
            "rows": 0,
            "confirmed": 0,
            "provisional": 0,
            "pending": 0,
            "top_hits": 0,
            "top_misses": 0,
        }
    )
    for row in rows:
        icao = str(row.get("icao") or "")
        item = by_city[icao]
        item["city"] = row.get("city") or icao
        item["rows"] += 1
        finality = str(row.get("truth_finality") or "pending")
        if finality in {"confirmed", "provisional", "pending"}:
            item[finality] += 1
        if row.get("top_bucket_hit") is True:
            item["top_hits"] += 1
        elif row.get("top_bucket_hit") is False:
            item["top_misses"] += 1

    city_rows = []
    for icao, item in sorted(by_city.items()):
        usable = item["top_hits"] + item["top_misses"]
        item["icao"] = icao
        item["top_hit_rate"] = round(item["top_hits"] / usable, 3) if usable else None
        city_rows.append(item)

    return {
        "rows": len(rows),
        "confirmed": len(confirmed),
        "provisional": len(provisional),
        "pending": len(pending),
        "top_hit_rate_confirmed": hit_rate(confirmed),
        "top_hit_rate_confirmed_or_provisional": hit_rate(confirmed + provisional),
        "avg_prob_truth_confirmed": avg(confirmed, "probability_assigned_to_truth"),
        "mean_abs_bucket_error_confirmed": avg(confirmed, "abs_bucket_error"),
        "by_city": city_rows,
    }


def write_json(rows: Sequence[Mapping[str, Any]], summary: Mapping[str, Any], path: Path, probability_path: Path, snapshot_path: Optional[Path]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at_utc": generated_now(),
        "mode": "shadow_only",
        "probability_path": str(probability_path),
        "snapshot_path": str(snapshot_path) if snapshot_path else None,
        "summary": summary,
        "rows": list(rows),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_csv(rows: Sequence[Mapping[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "generated_at_utc",
        "icao",
        "city",
        "local_date",
        "truth_finality",
        "truth_max_c",
        "truth_bucket_c",
        "best_bucket_c",
        "best_probability",
        "probability_assigned_to_truth",
        "current_bucket_match",
        "top_bucket_hit",
        "bucket_error",
        "abs_bucket_error",
        "forecast_tmax_c",
        "mean_true_tmax_c",
        "std_true_tmax_c",
        "calibration_sample_size",
        "calibration_method",
        "ensemble_count",
        "ensemble_spread_c",
        "snapshot_timestamp_utc",
        "probability_summary",
        "truth_status",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_jsonl(rows: Iterable[Mapping[str, Any]], path: Path) -> None:
    items = list(rows)
    if not items:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in items:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def write_markdown(rows: Sequence[Mapping[str, Any]], summary: Mapping[str, Any], path: Path, probability_path: Path, snapshot_path: Optional[Path]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Polymeteo 2.0 Herbie Probability Scoreboard",
        "",
        f"Generated: `{generated_now()}`",
        "",
        "Mode: **shadow-only**. This report does not affect BUY/WAIT/NO.",
        "",
        f"Probability source: `{probability_path}`",
        f"Snapshot source: `{snapshot_path}`",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Confirmed / provisional / pending: **{summary.get('confirmed')} / {summary.get('provisional')} / {summary.get('pending')}**",
        f"- Top-bucket hit rate confirmed: **{summary.get('top_hit_rate_confirmed')}**",
        f"- Avg probability assigned to truth confirmed: **{summary.get('avg_prob_truth_confirmed')}**",
        f"- Mean absolute bucket error confirmed: **{summary.get('mean_abs_bucket_error_confirmed')}**",
        "",
        "## Rows",
        "",
        "| City | Date | Truth | Best bucket | P(best) | P(truth) | Confirmed hit | Current match | Finality | Surface |",
        "|---|---|---:|---:|---:|---:|---|---|---|---|",
    ]
    for row in rows:
        best_p = safe_float(row.get("best_probability"))
        truth_p = safe_float(row.get("probability_assigned_to_truth"))
        lines.append(
            "| {city} | {date} | {truth}C | {best}C | {best_p} | {truth_p} | {hit} | {current} | {finality} | {surface} |".format(
                city=row.get("city") or row.get("icao"),
                date=row.get("local_date"),
                truth=row.get("truth_bucket_c"),
                best=row.get("best_bucket_c"),
                best_p=f"{best_p * 100:.1f}%" if best_p is not None else "—",
                truth_p=f"{truth_p * 100:.1f}%" if truth_p is not None else "—",
                hit=row.get("top_bucket_hit"),
                current=row.get("current_bucket_match"),
                finality=row.get("truth_finality"),
                surface=row.get("probability_summary"),
            )
        )
    lines.extend(
        [
            "",
            "## Reading This",
            "",
            "- Confirmed hit is filled only for confirmed rows.",
            "- Current match is a monitoring hint for open-day/provisional rows.",
            "- Pending rows must not be treated as settled model quality.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def run_herbie_probability_scoreboard(
    *,
    probability_json: Path = DEFAULT_PROBABILITY_JSON,
    snapshot_path: Optional[Path] = None,
    snapshot_dir: Path = DEFAULT_SNAPSHOT_DIR,
    json_path: Path = DEFAULT_JSON_PATH,
    csv_path: Path = DEFAULT_CSV_PATH,
    markdown_path: Path = DEFAULT_MD_PATH,
    jsonl_path: Path = DEFAULT_JSONL_PATH,
) -> Dict[str, Any]:
    resolved_snapshot_path = snapshot_path or latest_snapshot_path(snapshot_dir)
    snapshots = latest_by_station_date(load_jsonl(resolved_snapshot_path)) if resolved_snapshot_path else {}
    rows = score_surfaces(load_probability_surfaces(probability_json), snapshots)
    summary = summarize(rows)
    write_json(rows, summary, json_path, probability_json, resolved_snapshot_path)
    write_csv(rows, csv_path)
    write_markdown(rows, summary, markdown_path, probability_json, resolved_snapshot_path)
    write_jsonl(rows, jsonl_path)
    return {
        "status": "ok",
        "row_count": len(rows),
        "confirmed_count": summary.get("confirmed"),
        "provisional_count": summary.get("provisional"),
        "pending_count": summary.get("pending"),
        "top_hit_rate_confirmed": summary.get("top_hit_rate_confirmed"),
        "probability_path": str(probability_json),
        "snapshot_path": str(resolved_snapshot_path) if resolved_snapshot_path else None,
        "markdown_path": str(markdown_path),
        "csv_path": str(csv_path),
        "json_path": str(json_path),
        "jsonl_path": str(jsonl_path),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--probability-json", type=Path, default=DEFAULT_PROBABILITY_JSON)
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MD_PATH)
    parser.add_argument("--jsonl", type=Path, default=DEFAULT_JSONL_PATH)
    args = parser.parse_args(argv)

    run_herbie_probability_scoreboard(
        probability_json=args.probability_json,
        snapshot_path=args.snapshot,
        snapshot_dir=args.snapshot_dir,
        json_path=args.json,
        csv_path=args.csv,
        markdown_path=args.markdown,
        jsonl_path=args.jsonl,
    )
    print(args.markdown)
    print(args.csv)
    print(args.json)
    print(args.jsonl)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
