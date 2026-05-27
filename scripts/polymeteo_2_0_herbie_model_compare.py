#!/usr/bin/env python3
"""Compare two Herbie bucket-probability voices in shadow mode."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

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
from scripts.polymeteo_2_0_herbie_probability_scoreboard import latest_by_station_date  # noqa: E402


DEFAULT_LEFT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bucket_probabilities_conda_gfs_fxx72_allcities.json"
DEFAULT_RIGHT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bucket_probabilities_latest.json"
DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_model_compare.json"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_model_compare.csv"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_model_compare.md"


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_surfaces(path: Path) -> List[Mapping[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get("surfaces") or []
    return [row for row in rows if isinstance(row, dict)]


def surface_index(rows: Iterable[Mapping[str, Any]]) -> Dict[Tuple[str, str], Mapping[str, Any]]:
    indexed: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if icao and local_date:
            indexed[(icao, local_date)] = row
    return indexed


def _bucket(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return round_half_up(parsed)


def probability_for(row: Mapping[str, Any], bucket: Optional[int]) -> Optional[float]:
    if bucket is None:
        return None
    probabilities = row.get("probabilities") if isinstance(row.get("probabilities"), dict) else {}
    for key in (bucket, str(bucket)):
        if key in probabilities:
            return safe_float(probabilities[key])
    return 0.0


def classify_disagreement(bucket_delta: Optional[int], mean_delta: Optional[float]) -> str:
    if bucket_delta is None:
        return "missing"
    abs_bucket = abs(bucket_delta)
    abs_mean = abs(mean_delta or 0.0)
    if abs_bucket == 0 and abs_mean < 0.75:
        return "agree"
    if abs_bucket <= 1 and abs_mean < 1.75:
        return "soft_disagreement"
    if abs_bucket <= 2:
        return "hard_disagreement"
    return "major_disagreement"


def caution_from(row: Mapping[str, Any]) -> str:
    status = str(row.get("disagreement_status") or "")
    truth_finality = str(row.get("truth_finality") or "")
    truth_bucket = _bucket(row.get("truth_bucket_c"))
    left_bucket = _bucket(row.get("left_best_bucket_c"))
    right_bucket = _bucket(row.get("right_best_bucket_c"))
    if status in {"hard_disagreement", "major_disagreement"}:
        return "model_conflict_shadow_only"
    if truth_finality == "confirmed" and truth_bucket is not None:
        if left_bucket != truth_bucket and right_bucket != truth_bucket:
            return "both_missed_confirmed"
        if left_bucket == truth_bucket and right_bucket != truth_bucket:
            return "left_closer_confirmed"
        if right_bucket == truth_bucket and left_bucket != truth_bucket:
            return "right_closer_confirmed"
    if status == "soft_disagreement":
        return "watch_neighbor_bucket"
    return "normal_shadow_watch"


def build_rows(
    *,
    left_rows: Iterable[Mapping[str, Any]],
    right_rows: Iterable[Mapping[str, Any]],
    left_label: str,
    right_label: str,
    snapshots_by_key: Mapping[Tuple[str, str], Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    left = surface_index(left_rows)
    right = surface_index(right_rows)
    keys = sorted(set(left) | set(right))
    rows: List[Dict[str, Any]] = []
    for key in keys:
        left_item = left.get(key)
        right_item = right.get(key)
        icao, local_date = key
        base = left_item or right_item or {}

        left_bucket = _bucket(left_item.get("best_bucket_c")) if left_item else None
        right_bucket = _bucket(right_item.get("best_bucket_c")) if right_item else None
        left_mean = safe_float(left_item.get("mean_true_tmax_c")) if left_item else None
        right_mean = safe_float(right_item.get("mean_true_tmax_c")) if right_item else None
        bucket_delta = left_bucket - right_bucket if left_bucket is not None and right_bucket is not None else None
        mean_delta = round(left_mean - right_mean, 3) if left_mean is not None and right_mean is not None else None

        snapshot = snapshots_by_key.get(key)
        truth = truth_for_snapshot(snapshot) if snapshot is not None else {
            "truth_max_c": None,
            "truth_bucket_c": None,
            "truth_finality": "pending",
            "truth_status": "no_snapshot_for_station_date",
            "snapshot_timestamp_utc": None,
        }
        truth_bucket = _bucket(truth.get("truth_bucket_c"))

        row = {
            "generated_at_utc": now_iso(),
            "mode": "shadow_only",
            "icao": icao,
            "city": base.get("city") or icao,
            "local_date": local_date,
            "left_label": left_label,
            "right_label": right_label,
            "left_present": left_item is not None,
            "right_present": right_item is not None,
            "left_best_bucket_c": left_bucket,
            "right_best_bucket_c": right_bucket,
            "left_best_probability": left_item.get("best_probability") if left_item else None,
            "right_best_probability": right_item.get("best_probability") if right_item else None,
            "left_mean_true_tmax_c": left_mean,
            "right_mean_true_tmax_c": right_mean,
            "left_std_true_tmax_c": left_item.get("std_true_tmax_c") if left_item else None,
            "right_std_true_tmax_c": right_item.get("std_true_tmax_c") if right_item else None,
            "left_ensemble_count": left_item.get("ensemble_count") if left_item else None,
            "right_ensemble_count": right_item.get("ensemble_count") if right_item else None,
            "left_ensemble_spread_c": left_item.get("ensemble_spread_c") if left_item else None,
            "right_ensemble_spread_c": right_item.get("ensemble_spread_c") if right_item else None,
            "bucket_delta_left_minus_right": bucket_delta,
            "mean_delta_left_minus_right_c": mean_delta,
            "disagreement_status": classify_disagreement(bucket_delta, mean_delta),
            "left_probability_for_truth": probability_for(left_item, truth_bucket) if left_item else None,
            "right_probability_for_truth": probability_for(right_item, truth_bucket) if right_item else None,
            "left_probability_summary": left_item.get("probability_summary") if left_item else "",
            "right_probability_summary": right_item.get("probability_summary") if right_item else "",
            **truth,
        }
        row["caution"] = caution_from(row)
        rows.append(row)
    return rows


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    confirmed = [row for row in rows if row.get("truth_finality") == "confirmed"]
    counts: Dict[str, int] = {}
    for row in rows:
        status = str(row.get("disagreement_status") or "unknown")
        counts[status] = counts.get(status, 0) + 1

    def exact_hits(items: Sequence[Mapping[str, Any]], side: str) -> Optional[float]:
        usable = []
        for row in items:
            truth_bucket = _bucket(row.get("truth_bucket_c"))
            side_bucket = _bucket(row.get(f"{side}_best_bucket_c"))
            if truth_bucket is not None and side_bucket is not None:
                usable.append(side_bucket == truth_bucket)
        if not usable:
            return None
        return round(sum(1 for value in usable if value) / len(usable), 3)

    hard = counts.get("hard_disagreement", 0) + counts.get("major_disagreement", 0)
    return {
        "rows": len(rows),
        "confirmed": len(confirmed),
        "disagreement_counts": counts,
        "hard_or_major_disagreements": hard,
        "left_confirmed_exact_rate": exact_hits(confirmed, "left"),
        "right_confirmed_exact_rate": exact_hits(confirmed, "right"),
    }


def write_json(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_csv(rows: Sequence[Mapping[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "generated_at_utc",
        "icao",
        "city",
        "local_date",
        "truth_finality",
        "truth_bucket_c",
        "left_label",
        "right_label",
        "left_best_bucket_c",
        "right_best_bucket_c",
        "bucket_delta_left_minus_right",
        "mean_delta_left_minus_right_c",
        "disagreement_status",
        "caution",
        "left_best_probability",
        "right_best_probability",
        "left_probability_for_truth",
        "right_probability_for_truth",
        "left_ensemble_count",
        "right_ensemble_count",
        "left_ensemble_spread_c",
        "right_ensemble_spread_c",
        "left_probability_summary",
        "right_probability_summary",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def _fmt_percent(value: Any) -> str:
    parsed = safe_float(value)
    return f"{parsed * 100:.1f}%" if parsed is not None else "—"


def write_markdown(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    summary = payload.get("summary") or {}
    rows = list(payload.get("rows") or [])
    lines = [
        "# Polymeteo 2.0 Herbie Model Compare",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This report does not affect BUY/WAIT/NO.",
        "",
        f"Left: `{payload.get('left_label')}` from `{payload.get('left_path')}`",
        f"Right: `{payload.get('right_label')}` from `{payload.get('right_path')}`",
        f"Snapshot: `{payload.get('snapshot_path')}`",
        "",
        "## Bottom Line",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Confirmed rows: **{summary.get('confirmed')}**",
        f"- Hard/major disagreements: **{summary.get('hard_or_major_disagreements')}**",
        f"- Left confirmed exact rate: **{summary.get('left_confirmed_exact_rate')}**",
        f"- Right confirmed exact rate: **{summary.get('right_confirmed_exact_rate')}**",
        f"- Status counts: `{json.dumps(summary.get('disagreement_counts') or {}, ensure_ascii=False, sort_keys=True)}`",
        "",
        "## Comparison Rows",
        "",
        "| City | Date | Truth | Left bucket | Right bucket | Delta | Status | Caution | P truth L/R |",
        "|---|---|---:|---:|---:|---:|---|---|---|",
    ]
    priority = {
        "major_disagreement": 0,
        "hard_disagreement": 1,
        "soft_disagreement": 2,
        "agree": 3,
        "missing": 4,
    }
    for row in sorted(rows, key=lambda item: (priority.get(str(item.get("disagreement_status")), 9), str(item.get("city")), str(item.get("local_date")))):
        lines.append(
            "| {city} | {date} | {truth}C {finality} | {lb}C | {rb}C | {delta} | {status} | {caution} | {lp} / {rp} |".format(
                city=row.get("city") or row.get("icao"),
                date=row.get("local_date"),
                truth=row.get("truth_bucket_c"),
                finality=row.get("truth_finality"),
                lb=row.get("left_best_bucket_c"),
                rb=row.get("right_best_bucket_c"),
                delta=row.get("bucket_delta_left_minus_right"),
                status=row.get("disagreement_status"),
                caution=row.get("caution"),
                lp=_fmt_percent(row.get("left_probability_for_truth")),
                rp=_fmt_percent(row.get("right_probability_for_truth")),
            )
        )
    lines.extend(
        [
            "",
            "## Reading This",
            "",
            "- `agree`: the two model voices point to the same bucket or very close center.",
            "- `soft_disagreement`: neighbor-bucket disagreement; useful as a caution flag.",
            "- `hard/major_disagreement`: model conflict; keep shadow-only and avoid confidence upgrades.",
            "- Confirmed rows are the only rows that count as model quality proof.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def run_model_compare(
    *,
    left_json: Path = DEFAULT_LEFT_JSON,
    right_json: Path = DEFAULT_RIGHT_JSON,
    left_label: str = "GFS",
    right_label: str = "GEFS",
    snapshot_path: Optional[Path] = None,
    snapshot_dir: Path = DEFAULT_SNAPSHOT_DIR,
    json_path: Path = DEFAULT_JSON_PATH,
    csv_path: Path = DEFAULT_CSV_PATH,
    markdown_path: Path = DEFAULT_MD_PATH,
) -> Dict[str, Any]:
    resolved_snapshot_path = snapshot_path or latest_snapshot_path(snapshot_dir)
    snapshots = latest_by_station_date(load_jsonl(resolved_snapshot_path)) if resolved_snapshot_path else {}
    rows = build_rows(
        left_rows=load_surfaces(left_json),
        right_rows=load_surfaces(right_json),
        left_label=left_label,
        right_label=right_label,
        snapshots_by_key=snapshots,
    )
    payload = {
        "schema_version": 1,
        "generated_at_utc": now_iso(),
        "mode": "shadow_only",
        "left_label": left_label,
        "right_label": right_label,
        "left_path": str(left_json),
        "right_path": str(right_json),
        "snapshot_path": str(resolved_snapshot_path) if resolved_snapshot_path else None,
        "summary": summarize(rows),
        "rows": rows,
    }
    write_json(payload, json_path)
    write_csv(rows, csv_path)
    write_markdown(payload, markdown_path)
    return {
        "status": "ok",
        "row_count": len(rows),
        "markdown_path": str(markdown_path),
        "csv_path": str(csv_path),
        "json_path": str(json_path),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--left-json", type=Path, default=DEFAULT_LEFT_JSON)
    parser.add_argument("--right-json", type=Path, default=DEFAULT_RIGHT_JSON)
    parser.add_argument("--left-label", default="GFS")
    parser.add_argument("--right-label", default="GEFS")
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MD_PATH)
    args = parser.parse_args(argv)

    run_model_compare(
        left_json=args.left_json,
        right_json=args.right_json,
        left_label=args.left_label,
        right_label=args.right_label,
        snapshot_path=args.snapshot,
        snapshot_dir=args.snapshot_dir,
        json_path=args.json,
        csv_path=args.csv,
        markdown_path=args.markdown,
    )
    print(args.markdown)
    print(args.csv)
    print(args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
