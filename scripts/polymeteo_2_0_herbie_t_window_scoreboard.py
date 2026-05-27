#!/usr/bin/env python3
"""Score every Herbie Tmax cycle by forecast window.

The historical replay intentionally keeps one compact row per city-day. This
scoreboard keeps the model-cycle rows instead, so T-30/T-18/T-12/T-6 windows can
be learned separately. It is shadow-only and does not touch live decisions.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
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
from scripts.polymeteo_2_0_historical_replay import (  # noqa: E402
    load_snapshot_groups,
    peak_snapshot,
    snapshot_paths,
)
from scripts.polymeteo_2_0_herbie_trust_table import forecast_window_type, regime_from_row  # noqa: E402


DEFAULT_HERBIE_JSONL = BASE_DIR / "data" / "polymeteo2_herbie_tmax_shadow.jsonl"
DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_CLOSEOUT_AUDIT_JSONL = BASE_DIR / "data" / "source_closeout_audit.jsonl"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_t_window_scoreboard.json"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_t_window_scoreboard.csv"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_t_window_scoreboard.md"
DEFAULT_RUNS_JSONL = BASE_DIR / "data" / "polymeteo2_herbie_t_window_scoreboard_runs.jsonl"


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


def nested(mapping: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    value = mapping.get(key)
    return value if isinstance(value, dict) else {}


def latest_snapshot_for_day(day_rows: Sequence[Mapping[str, Any]]) -> Optional[Mapping[str, Any]]:
    if not day_rows:
        return None
    return day_rows[-1]


def load_closeout_truth(path: Optional[Path]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    if path is None or not path.exists():
        return {}
    latest: Dict[Tuple[str, str], Dict[str, Any]] = {}
    latest_ts: Dict[Tuple[str, str], str] = {}
    for row in read_jsonl(path):
        if str(row.get("audit_status") or "") != "finalized":
            continue
        if row.get("skip_reason"):
            continue
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("date_local") or "")
        if not icao or not local_date:
            continue
        candidates = [
            safe_float(row.get("day_max")),
            safe_float(row.get("truth_path_guard_reference_max")),
            safe_float(row.get("predicted_max")),
        ]
        values = [value for value in candidates if value is not None]
        if not values:
            continue
        truth_max = max(values)
        timestamp = str(row.get("timestamp_utc") or "")
        key = (icao, local_date)
        if timestamp >= latest_ts.get(key, ""):
            latest[key] = {
                "truth_max_c": truth_max,
                "truth_bucket_c": round_half_up(truth_max),
                "truth_finality": "confirmed",
                "truth_status": "source_closeout_audit:finalized",
                "snapshot_timestamp_utc": row.get("timestamp_utc"),
                "source_closeout_quality_grade": row.get("verification_quality_grade"),
                "source_closeout_consensus_status": row.get("consensus_status"),
            }
            latest_ts[key] = timestamp
    return latest


def merge_closeout_truth(snapshot_truth: Mapping[str, Any], closeout_truth: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    if not closeout_truth:
        return dict(snapshot_truth)
    merged = dict(snapshot_truth)
    merged.update(closeout_truth)
    if snapshot_truth.get("truth_status"):
        merged["truth_status"] = f"{snapshot_truth.get('truth_status')};{closeout_truth.get('truth_status')}"
    return merged


def model_group_key(row: Mapping[str, Any]) -> str:
    model_id = str(row.get("model_id") or "").strip()
    if model_id:
        return model_id
    model = str(row.get("model") or "").strip()
    product = str(row.get("product") or "").strip()
    return "_".join(part for part in (model, product) if part) or "unknown"


def forecast_tmax(row: Mapping[str, Any]) -> Optional[float]:
    for key in ("tmax_p50_c", "tmax_mean_c", "tmax_max_c"):
        value = safe_float(row.get(key))
        if value is not None:
            return value
    return None


def top_bucket(row: Mapping[str, Any], forecast: Optional[float]) -> Optional[int]:
    value = safe_float(row.get("top_bucket"))
    if value is not None:
        return round_half_up(value)
    if forecast is not None:
        return round_half_up(forecast)
    return None


def dedupe_herbie_summaries(rows: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    latest: Dict[Tuple[str, str, str, str], Mapping[str, Any]] = {}
    latest_ts: Dict[Tuple[str, str, str, str], str] = {}
    for row in rows:
        if row.get("phase") != "ensemble_tmax_summary":
            continue
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        cycle = str(row.get("cycle_utc") or "")
        group = model_group_key(row)
        if not icao or not local_date or not cycle:
            continue
        key = (icao, local_date, cycle, group)
        ts = str(row.get("generated_at_utc") or "")
        if ts >= latest_ts.get(key, ""):
            latest[key] = row
            latest_ts[key] = ts
    return [latest[key] for key in sorted(latest)]


def score_rows(
    herbie_rows: Sequence[Mapping[str, Any]],
    snapshot_groups: Mapping[Tuple[str, str], Sequence[Mapping[str, Any]]],
    closeout_truth: Optional[Mapping[Tuple[str, str], Mapping[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    scored: List[Dict[str, Any]] = []
    for herbie in herbie_rows:
        icao = str(herbie.get("icao") or "").upper()
        local_date = str(herbie.get("local_date") or "")
        day_rows = snapshot_groups.get((icao, local_date), [])
        latest = latest_snapshot_for_day(day_rows)
        closeout = (closeout_truth or {}).get((icao, local_date))
        if latest is None:
            truth = {
                "truth_max_c": None,
                "truth_bucket_c": None,
                "truth_finality": "pending",
                "truth_status": "no_snapshot_for_station_date",
            }
            truth = merge_closeout_truth(truth, closeout)
            peak = {}
            latest_day_state = None
            latest_boundary_risk = None
            latest_source_divergence = None
        else:
            truth = merge_closeout_truth(truth_for_snapshot(latest), closeout)
            truth_max_for_peak = safe_float(truth.get("truth_max_c"))
            peak = peak_snapshot(day_rows, truth_max_for_peak)
            latest_day_state = nested(latest, "signals").get("day_state") or nested(latest, "weather_core").get("day_state")
            latest_boundary_risk = nested(latest, "signals").get("boundary_risk_status") or nested(latest, "weather_core").get("boundary_risk_status")
            latest_source_divergence = nested(latest, "observed").get("temperature_source_divergence_status")

        forecast = forecast_tmax(herbie)
        best_bucket = top_bucket(herbie, forecast)
        truth_max = safe_float(truth.get("truth_max_c"))
        truth_bucket = truth.get("truth_bucket_c")
        truth_bucket_int = round_half_up(truth_bucket) if safe_float(truth_bucket) is not None else None
        bucket_error = best_bucket - truth_bucket_int if best_bucket is not None and truth_bucket_int is not None else None
        tmax_error = forecast - truth_max if forecast is not None and truth_max is not None else None

        row: Dict[str, Any] = {
            "generated_at_utc": generated_now(),
            "mode": "shadow_only",
            "icao": icao,
            "city": herbie.get("city") or (latest.get("city") if latest else None) or icao,
            "local_date": local_date,
            "model_group": model_group_key(herbie),
            "cycle_utc": herbie.get("cycle_utc"),
            "herbie_cycle_utc": herbie.get("cycle_utc"),
            "member_count": herbie.get("member_count"),
            "forecast_tmax_c": round(forecast, 3) if forecast is not None else None,
            "raw_top_bucket_c": best_bucket,
            "source_tmax_p10_c": herbie.get("tmax_p10_c"),
            "source_tmax_p50_c": herbie.get("tmax_p50_c"),
            "source_tmax_p90_c": herbie.get("tmax_p90_c"),
            "source_tmax_spread_c": herbie.get("tmax_spread_c"),
            "source_bucket_probabilities": json.dumps(herbie.get("bucket_probabilities") or {}, ensure_ascii=False, sort_keys=True),
            "truth_max_c": truth.get("truth_max_c"),
            "truth_bucket_c": truth_bucket_int,
            "truth_finality": truth.get("truth_finality"),
            "truth_status": truth.get("truth_status"),
            "truth_peak_timestamp_utc": peak.get("truth_peak_timestamp_utc"),
            "truth_peak_local_time": peak.get("truth_peak_local_time"),
            "latest_day_state": latest_day_state,
            "latest_boundary_risk": latest_boundary_risk,
            "latest_source_divergence_status": latest_source_divergence,
            "bucket_error": bucket_error,
            "abs_bucket_error": abs(bucket_error) if bucket_error is not None else None,
            "tmax_error_c": round(tmax_error, 3) if tmax_error is not None else None,
        }
        row["window_type"] = forecast_window_type(row)
        row["regime"] = regime_from_row(row)
        if row["truth_finality"] == "confirmed" and bucket_error is not None:
            if bucket_error == 0:
                row["case_class"] = "exact"
            elif abs(bucket_error) <= 1:
                row["case_class"] = "near"
            elif bucket_error > 0:
                row["case_class"] = "too_warm"
            else:
                row["case_class"] = "too_cold"
        else:
            row["case_class"] = str(row["truth_finality"] or "pending")
        scored.append(row)
    return scored


def average(values: Iterable[float]) -> Optional[float]:
    numbers = [value for value in values if math.isfinite(value)]
    if not numbers:
        return None
    return sum(numbers) / len(numbers)


def summarize_group(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    confirmed = [row for row in rows if row.get("truth_finality") == "confirmed" and row.get("bucket_error") is not None]
    exact = sum(1 for row in confirmed if row.get("bucket_error") == 0)
    within_one = sum(1 for row in confirmed if abs(int(row.get("bucket_error") or 0)) <= 1)
    return {
        "rows": len(rows),
        "confirmed": len(confirmed),
        "exact_rate": round(exact / len(confirmed), 3) if confirmed else None,
        "within_one_rate": round(within_one / len(confirmed), 3) if confirmed else None,
        "mean_bias_c": round(average(float(row.get("tmax_error_c") or 0.0) for row in confirmed) or 0.0, 3) if confirmed else None,
        "mean_abs_bucket_error": round(average(abs(int(row.get("bucket_error") or 0)) for row in confirmed) or 0.0, 3) if confirmed else None,
        "too_cold": sum(1 for row in confirmed if int(row.get("bucket_error") or 0) < 0),
        "too_warm": sum(1 for row in confirmed if int(row.get("bucket_error") or 0) > 0),
    }


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    confirmed = [row for row in rows if row.get("truth_finality") == "confirmed" and row.get("bucket_error") is not None]
    by_window: DefaultDict[str, List[Mapping[str, Any]]] = defaultdict(list)
    by_city: DefaultDict[str, List[Mapping[str, Any]]] = defaultdict(list)
    by_model: DefaultDict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        by_window[str(row.get("window_type") or "unknown")].append(row)
        by_city[str(row.get("icao") or "")].append(row)
        by_model[str(row.get("model_group") or "unknown")].append(row)

    return {
        "generated_at_utc": generated_now(),
        "mode": "shadow_only",
        "rows": len(rows),
        "confirmed_rows": len(confirmed),
        "pending_or_provisional_rows": len(rows) - len(confirmed),
        "overall": summarize_group(rows),
        "by_window": [
            {"window_type": key, **summarize_group(items)}
            for key, items in sorted(by_window.items())
        ],
        "by_city": [
            {"icao": key, "city": (items[-1].get("city") if items else key), **summarize_group(items)}
            for key, items in sorted(by_city.items())
        ],
        "by_model_group": [
            {"model_group": key, **summarize_group(items)}
            for key, items in sorted(by_model.items())
        ],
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
        "model_group",
        "cycle_utc",
        "window_type",
        "regime",
        "member_count",
        "forecast_tmax_c",
        "raw_top_bucket_c",
        "truth_finality",
        "truth_max_c",
        "truth_bucket_c",
        "truth_peak_timestamp_utc",
        "truth_peak_local_time",
        "bucket_error",
        "abs_bucket_error",
        "tmax_error_c",
        "case_class",
        "latest_day_state",
        "latest_boundary_risk",
        "latest_source_divergence_status",
        "source_tmax_spread_c",
        "source_bucket_probabilities",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def fmt_pct(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    return f"{number * 100.0:.1f}%"


def fmt_number(value: Any, digits: int = 2) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    return f"{number:.{digits}f}"


def table_lines(items: Sequence[Mapping[str, Any]], *, label_key: str, label_title: str) -> List[str]:
    lines = [
        f"| {label_title} | Rows | Confirmed | Exact | +/-1 | Bias | MAE bucket | Cold | Warm |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for item in items:
        lines.append(
            "| {label} | {rows} | {confirmed} | {exact} | {within} | {bias}C | {mae} | {cold} | {warm} |".format(
                label=item.get(label_key),
                rows=item.get("rows"),
                confirmed=item.get("confirmed"),
                exact=fmt_pct(item.get("exact_rate")),
                within=fmt_pct(item.get("within_one_rate")),
                bias=fmt_number(item.get("mean_bias_c")),
                mae=fmt_number(item.get("mean_abs_bucket_error")),
                cold=item.get("too_cold"),
                warm=item.get("too_warm"),
            )
        )
    return lines


def write_markdown(path: Path, rows: Sequence[Mapping[str, Any]], summary: Mapping[str, Any], source_paths: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    overall = summary.get("overall") if isinstance(summary.get("overall"), dict) else {}
    largest = sorted(
        [row for row in rows if row.get("truth_finality") == "confirmed" and row.get("abs_bucket_error") is not None],
        key=lambda row: abs(float(row.get("bucket_error") or 0.0)),
        reverse=True,
    )[:12]
    lines = [
        "# Polymeteo 2.0 Herbie T-Window Scoreboard",
        "",
        f"Generated: `{generated_now()}`",
        "",
        "Mode: **shadow-only**. Scores model cycles by T-window; no live BUY/WAIT/NO changes.",
        "",
        f"Source Herbie JSONL: `{source_paths.get('herbie_jsonl')}`",
        f"Source snapshots: `{source_paths.get('snapshot_dir')}`",
        "",
        "## Summary",
        "",
        f"- Herbie cycle rows: `{summary.get('rows')}`",
        f"- Confirmed scored rows: `{summary.get('confirmed_rows')}`",
        f"- Overall exact / +/-1: `{fmt_pct(overall.get('exact_rate'))}` / `{fmt_pct(overall.get('within_one_rate'))}`",
        f"- Overall bias / MAE bucket: `{fmt_number(overall.get('mean_bias_c'))}C` / `{fmt_number(overall.get('mean_abs_bucket_error'))}`",
        "",
        "## By Window",
        "",
    ]
    lines.extend(table_lines(summary.get("by_window") or [], label_key="window_type", label_title="Window"))
    lines.extend(["", "## By City", ""])
    lines.extend(table_lines(summary.get("by_city") or [], label_key="icao", label_title="City"))
    lines.extend(["", "## By Model Group", ""])
    lines.extend(table_lines(summary.get("by_model_group") or [], label_key="model_group", label_title="Model"))
    lines.extend(
        [
            "",
            "## Largest Confirmed Misses",
            "",
            "| City | Date | Model | Window | Truth | Forecast | Bucket | Error | Regime |",
            "|---|---|---|---|---:|---:|---:|---:|---|",
        ]
    )
    for row in largest:
        lines.append(
            "| {city} / {icao} | {date} | {model} | {window} | {truth}C | {forecast}C | {bucket}C | {error} | {regime} |".format(
                city=row.get("city"),
                icao=row.get("icao"),
                date=row.get("local_date"),
                model=row.get("model_group"),
                window=row.get("window_type"),
                truth=row.get("truth_bucket_c"),
                forecast=fmt_number(row.get("forecast_tmax_c")),
                bucket=row.get("raw_top_bucket_c"),
                error=row.get("bucket_error"),
                regime=row.get("regime"),
            )
        )
    lines.extend(
        [
            "",
            "## Reading",
            "",
            "- This report preserves multiple model cycles per city-day; use it for lead-window learning.",
            "- Negative bias means Herbie/GFS/GEFS forecast was colder than final fact.",
            "- Keep it shadow-only until every city/window has enough confirmed rows.",
            "",
        ]
    )
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def write_run(path: Path, summary: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"generated_at_utc": generated_now(), "summary": dict(summary)}, ensure_ascii=False, sort_keys=True) + "\n")


def run_t_window_scoreboard(
    *,
    herbie_jsonl: Path = DEFAULT_HERBIE_JSONL,
    snapshot_dir: Path = DEFAULT_SNAPSHOT_DIR,
    closeout_audit_jsonl: Optional[Path] = None,
    json_path: Path = DEFAULT_JSON_PATH,
    csv_path: Path = DEFAULT_CSV_PATH,
    md_path: Path = DEFAULT_MD_PATH,
    runs_jsonl: Path = DEFAULT_RUNS_JSONL,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Dict[str, Any]:
    paths = snapshot_paths(snapshot_dir, start_date=start_date, end_date=end_date, max_days=None)
    snapshot_groups = load_snapshot_groups(paths)
    herbie_rows = dedupe_herbie_summaries(read_jsonl(herbie_jsonl))
    closeout_truth = load_closeout_truth(closeout_audit_jsonl)
    rows = score_rows(herbie_rows, snapshot_groups, closeout_truth=closeout_truth)
    summary = summarize(rows)
    source_paths = {
        "herbie_jsonl": str(herbie_jsonl),
        "snapshot_dir": str(snapshot_dir),
        "closeout_audit_jsonl": str(closeout_audit_jsonl) if closeout_audit_jsonl else "",
    }
    write_json(json_path, rows, summary, source_paths)
    write_csv(csv_path, rows)
    write_markdown(md_path, rows, summary, source_paths)
    write_run(runs_jsonl, summary)
    return {"status": "ok", "rows": len(rows), "confirmed_rows": summary.get("confirmed_rows"), "md_path": str(md_path)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--herbie-jsonl", type=Path, default=DEFAULT_HERBIE_JSONL)
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--closeout-audit-jsonl", type=Path, default=DEFAULT_CLOSEOUT_AUDIT_JSONL)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--md", type=Path, default=DEFAULT_MD_PATH)
    parser.add_argument("--runs-jsonl", type=Path, default=DEFAULT_RUNS_JSONL)
    parser.add_argument("--start-date", default=None)
    parser.add_argument("--end-date", default=None)
    args = parser.parse_args()
    result = run_t_window_scoreboard(
        herbie_jsonl=args.herbie_jsonl,
        snapshot_dir=args.snapshot_dir,
        closeout_audit_jsonl=args.closeout_audit_jsonl,
        json_path=args.json,
        csv_path=args.csv,
        md_path=args.md,
        runs_jsonl=args.runs_jsonl,
        start_date=args.start_date,
        end_date=args.end_date,
    )
    print(f"herbie_t_window_scoreboard status={result['status']} rows={result['rows']} confirmed={result['confirmed_rows']} report={result['md_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
