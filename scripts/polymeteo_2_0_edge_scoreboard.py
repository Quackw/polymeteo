#!/usr/bin/env python3
from __future__ import annotations

"""Score Polymeteo 2.0 shadow edges against available temperature truth.

This report answers a narrow question: did a weather-vs-market edge point to a
contract that would resolve YES according to the currently available truth?
Open-day rows remain provisional and must not be treated as settled PnL.
"""

import argparse
import csv
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, DefaultDict, Dict, Iterable, List, Mapping, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.polymeteo_2_0_edge_shadow import parse_market_label, safe_float  # noqa: E402


DEFAULT_EDGE_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_edge_shadow.json"
DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_edge_scoreboard.csv"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_edge_scoreboard.json"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_edge_scoreboard.md"

CONFIRMED_MARKERS = {"market_confirmed", "direct_observation", "verified_direct", "verified_finalized"}
PROVISIONAL_MARKERS = {"candidate", "display_only", "proxy_only_open_day", "observed_day_max"}


def round_half_up(value: float) -> int:
    return int(math.floor(float(value) + 0.5))


def latest_snapshot_path(snapshot_dir: Path) -> Optional[Path]:
    paths = sorted(snapshot_dir.glob("*.jsonl"))
    return paths[-1] if paths else None


def load_jsonl(path: Path) -> Iterable[Mapping[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                yield payload


def latest_by_station(snapshots: Iterable[Mapping[str, Any]]) -> Dict[str, Mapping[str, Any]]:
    latest: Dict[str, Mapping[str, Any]] = {}
    latest_ts: Dict[str, str] = {}
    for snapshot in snapshots:
        icao = str(snapshot.get("icao") or "").upper()
        ts = str(snapshot.get("timestamp_utc") or "")
        if not icao:
            continue
        if ts >= latest_ts.get(icao, ""):
            latest[icao] = snapshot
            latest_ts[icao] = ts
    return latest


def load_edge_rows(path: Path) -> List[Mapping[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload.get("rows", [])
    return [row for row in rows if isinstance(row, dict)]


def _first_float(*values: Any) -> Optional[float]:
    for value in values:
        parsed = safe_float(value)
        if parsed is not None:
            return parsed
    return None


def truth_for_snapshot(snapshot: Mapping[str, Any]) -> Dict[str, Any]:
    observed = snapshot.get("observed") if isinstance(snapshot.get("observed"), dict) else {}
    weather_core = snapshot.get("weather_core") if isinstance(snapshot.get("weather_core"), dict) else {}
    core_truth = weather_core.get("truth") if isinstance(weather_core.get("truth"), dict) else {}

    truth_max = _first_float(
        observed.get("temperature_truth_max"),
        core_truth.get("max_c"),
        observed.get("market_reference_max"),
        observed.get("day_max"),
    )

    status_values = [
        str(observed.get("temperature_truth_contract_status") or "").strip(),
        str(observed.get("temperature_truth_status") or "").strip(),
        str(observed.get("temperature_decision_ladder") or "").strip(),
        str(core_truth.get("status") or "").strip(),
        str(core_truth.get("decision_ladder") or "").strip(),
        str(observed.get("market_reference_status") or "").strip(),
    ]
    lowered = {value.lower() for value in status_values if value}
    if lowered & {"market_confirmed", "verified_direct", "verified_finalized"}:
        finality = "confirmed"
    elif truth_max is not None and lowered & CONFIRMED_MARKERS and not lowered & {"display_only"}:
        finality = "confirmed"
    elif truth_max is not None and (lowered & PROVISIONAL_MARKERS or not lowered):
        finality = "provisional"
    else:
        finality = "pending"

    return {
        "truth_max_c": truth_max,
        "truth_bucket_c": round_half_up(truth_max) if truth_max is not None else None,
        "truth_finality": finality,
        "truth_status": ";".join(status_values),
        "snapshot_timestamp_utc": snapshot.get("timestamp_utc"),
    }


def contract_yes_resolved(truth_max_c: float, operator: str, bucket_c: float) -> bool:
    if operator == "gte":
        return float(truth_max_c) >= float(bucket_c)
    if operator == "lte":
        return float(truth_max_c) <= float(bucket_c)
    return round_half_up(float(truth_max_c)) == round_half_up(float(bucket_c))


def score_edge_rows(
    edge_rows: Iterable[Mapping[str, Any]],
    latest_snapshots: Mapping[str, Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    scored: List[Dict[str, Any]] = []
    for edge_row in edge_rows:
        icao = str(edge_row.get("icao") or "").upper()
        snapshot = latest_snapshots.get(icao)
        label = str(edge_row.get("market_label") or "")
        parsed = parse_market_label(label)
        row = dict(edge_row)
        if snapshot is None or parsed is None:
            row.update(
                {
                    "truth_max_c": None,
                    "truth_bucket_c": None,
                    "truth_finality": "pending",
                    "yes_resolved": None,
                    "positive_edge_hit": None,
                    "negative_edge_correct_avoid": None,
                    "score_bucket": "pending",
                }
            )
            scored.append(row)
            continue

        operator, bucket = parsed
        truth = truth_for_snapshot(snapshot)
        truth_max = safe_float(truth.get("truth_max_c"))
        if truth_max is None:
            yes_resolved: Optional[bool] = None
        else:
            yes_resolved = contract_yes_resolved(truth_max, operator, bucket)

        edge = safe_float(edge_row.get("edge")) or 0.0
        positive_edge_hit = bool(yes_resolved) if edge > 0 and yes_resolved is not None else None
        negative_edge_correct_avoid = (not bool(yes_resolved)) if edge < 0 and yes_resolved is not None else None
        if yes_resolved is None:
            score_bucket = "pending"
        elif edge > 0:
            score_bucket = "positive_hit" if yes_resolved else "positive_miss"
        elif edge < 0:
            score_bucket = "negative_correct_avoid" if not yes_resolved else "negative_wrong_avoid"
        else:
            score_bucket = "flat"

        row.update(
            {
                **truth,
                "yes_resolved": yes_resolved,
                "positive_edge_hit": positive_edge_hit,
                "negative_edge_correct_avoid": negative_edge_correct_avoid,
                "score_bucket": score_bucket,
            }
        )
        scored.append(row)
    return scored


def summarize(rows: Iterable[Mapping[str, Any]]) -> Dict[str, Any]:
    rows = list(rows)
    positive = [row for row in rows if (safe_float(row.get("edge")) or 0.0) > 0]
    negative = [row for row in rows if (safe_float(row.get("edge")) or 0.0) < 0]
    confirmed = [row for row in rows if row.get("truth_finality") == "confirmed"]
    provisional = [row for row in rows if row.get("truth_finality") == "provisional"]

    def rate(items: List[Mapping[str, Any]], field: str) -> Optional[float]:
        usable = [row for row in items if row.get(field) is not None]
        if not usable:
            return None
        return sum(1 for row in usable if row.get(field) is True) / len(usable)

    by_city: DefaultDict[str, Dict[str, Any]] = defaultdict(
        lambda: {
            "city": "",
            "positive_edges": 0,
            "positive_hits": 0,
            "positive_misses": 0,
            "confirmed_positive_edges": 0,
            "provisional_positive_edges": 0,
            "avg_positive_edge_pct": 0.0,
            "study_only_positive_edges": 0,
            "candidate_watch_positive_edges": 0,
        }
    )
    positive_edge_sums: DefaultDict[str, float] = defaultdict(float)
    for row in positive:
        icao = str(row.get("icao") or "")
        item = by_city[icao]
        item["city"] = row.get("city") or icao
        item["positive_edges"] += 1
        positive_edge_sums[icao] += float(row.get("edge_pct") or 0.0)
        if row.get("positive_edge_hit") is True:
            item["positive_hits"] += 1
        elif row.get("positive_edge_hit") is False:
            item["positive_misses"] += 1
        if row.get("truth_finality") == "confirmed":
            item["confirmed_positive_edges"] += 1
        elif row.get("truth_finality") == "provisional":
            item["provisional_positive_edges"] += 1
        if row.get("edge_status") == "study_only":
            item["study_only_positive_edges"] += 1
        elif row.get("edge_status") == "candidate_watch":
            item["candidate_watch_positive_edges"] += 1

    city_rows = []
    for icao, item in by_city.items():
        count = int(item["positive_edges"] or 0)
        item["icao"] = icao
        item["avg_positive_edge_pct"] = round(positive_edge_sums[icao] / count, 2) if count else 0.0
        item["positive_hit_rate"] = round(item["positive_hits"] / count, 3) if count else None
        city_rows.append(item)

    by_edge_status: DefaultDict[str, Dict[str, Any]] = defaultdict(
        lambda: {
            "positive_edges": 0,
            "positive_hits": 0,
            "positive_misses": 0,
            "confirmed_positive_edges": 0,
            "provisional_positive_edges": 0,
            "avg_edge_pct": 0.0,
        }
    )
    status_edge_sums: DefaultDict[str, float] = defaultdict(float)
    for row in positive:
        status = str(row.get("edge_status") or "unknown")
        item = by_edge_status[status]
        item["positive_edges"] += 1
        status_edge_sums[status] += float(row.get("edge_pct") or 0.0)
        if row.get("positive_edge_hit") is True:
            item["positive_hits"] += 1
        elif row.get("positive_edge_hit") is False:
            item["positive_misses"] += 1
        if row.get("truth_finality") == "confirmed":
            item["confirmed_positive_edges"] += 1
        elif row.get("truth_finality") == "provisional":
            item["provisional_positive_edges"] += 1

    status_rows = []
    for status, item in by_edge_status.items():
        count = int(item["positive_edges"] or 0)
        item["edge_status"] = status
        item["avg_edge_pct"] = round(status_edge_sums[status] / count, 2) if count else 0.0
        item["positive_hit_rate"] = round(item["positive_hits"] / count, 3) if count else None
        status_rows.append(item)

    return {
        "rows_total": len(rows),
        "positive_edges": len(positive),
        "negative_edges": len(negative),
        "confirmed_rows": len(confirmed),
        "provisional_rows": len(provisional),
        "positive_hit_rate_all_available": rate(positive, "positive_edge_hit"),
        "positive_hit_rate_confirmed": rate([row for row in positive if row.get("truth_finality") == "confirmed"], "positive_edge_hit"),
        "negative_correct_avoid_rate_all_available": rate(negative, "negative_edge_correct_avoid"),
        "edge_status_rows": sorted(status_rows, key=lambda item: str(item.get("edge_status"))),
        "city_rows": sorted(city_rows, key=lambda item: (item["positive_hits"] - item["positive_misses"], item["avg_positive_edge_pct"]), reverse=True),
    }


def write_csv(rows: List[Mapping[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "icao",
        "city",
        "timestamp_utc",
        "local_date",
        "local_time",
        "market_label",
        "operator",
        "bucket_c",
        "weather_probability",
        "market_probability",
        "edge_pct",
        "edge_status",
        "warning_flags",
        "truth_max_c",
        "truth_bucket_c",
        "truth_finality",
        "truth_status",
        "yes_resolved",
        "positive_edge_hit",
        "negative_edge_correct_avoid",
        "score_bucket",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def _fmt_rate(value: Optional[float]) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def write_json(rows: List[Mapping[str, Any]], summary: Mapping[str, Any], path: Path, edge_path: Path, snapshot_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "mode": "shadow_only",
        "edge_path": str(edge_path),
        "snapshot_path": str(snapshot_path),
        "summary": summary,
        "rows": rows,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_markdown(rows: List[Mapping[str, Any]], summary: Mapping[str, Any], path: Path, edge_path: Path, snapshot_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    generated = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    positive = [row for row in rows if (safe_float(row.get("edge")) or 0.0) > 0]
    top_positive = sorted(positive, key=lambda row: float(row.get("edge") or 0.0), reverse=True)[:14]
    city_rows = list(summary.get("city_rows") or [])[:14]
    status_rows = list(summary.get("edge_status_rows") or [])

    lines = [
        "# Polymeteo 2.0 Edge Scoreboard",
        "",
        f"Generated: `{generated}`",
        "",
        "Mode: **shadow-only**. This scores weather-vs-market edges against currently available truth and does not affect trading.",
        "",
        f"Edge source: `{edge_path}`",
        f"Truth snapshot: `{snapshot_path}`",
        "",
        "## Summary",
        "",
        f"- Rows scored: **{summary.get('rows_total', 0)}**",
        f"- Positive edges: **{summary.get('positive_edges', 0)}**",
        f"- Negative edges: **{summary.get('negative_edges', 0)}**",
        f"- Confirmed rows: **{summary.get('confirmed_rows', 0)}**",
        f"- Provisional rows: **{summary.get('provisional_rows', 0)}**",
        f"- Positive-edge hit rate, all available truth: **{_fmt_rate(summary.get('positive_hit_rate_all_available'))}**",
        f"- Positive-edge hit rate, confirmed only: **{_fmt_rate(summary.get('positive_hit_rate_confirmed'))}**",
        f"- Negative-edge correct avoid rate: **{_fmt_rate(summary.get('negative_correct_avoid_rate_all_available'))}**",
        "",
        "Important: provisional rows are useful for live learning, but not final proof.",
        "",
        "## Status Breakdown",
        "",
        "| Edge status | Positive edges | Hits | Misses | Confirmed | Provisional | Hit rate | Avg edge |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in status_rows:
        lines.append(
            "| {status} | {positive} | {hits} | {misses} | {confirmed} | {provisional} | {hit_rate} | {avg:+.1f}% |".format(
                status=row.get("edge_status"),
                positive=row.get("positive_edges"),
                hits=row.get("positive_hits"),
                misses=row.get("positive_misses"),
                confirmed=row.get("confirmed_positive_edges"),
                provisional=row.get("provisional_positive_edges"),
                hit_rate=_fmt_rate(row.get("positive_hit_rate")),
                avg=float(row.get("avg_edge_pct") or 0.0),
            )
        )
    lines.extend(
        [
            "",
        "## Top Positive Edges",
        "",
        "| City | ICAO | Bucket | Edge | Status | Truth | Result | Warnings |",
        "|---|---:|---:|---:|---|---:|---|---|",
        ]
    )
    for row in top_positive:
        truth = "pending"
        if row.get("truth_max_c") is not None:
            truth = f"{float(row.get('truth_max_c')):.1f}C ({row.get('truth_finality')})"
        lines.append(
            "| {city} | `{icao}` | {label} | {edge:+.1f}% | {status} | {truth} | {result} | {warnings} |".format(
                city=row.get("city"),
                icao=row.get("icao"),
                label=row.get("market_label"),
                edge=float(row.get("edge_pct") or 0.0),
                status=row.get("edge_status") or "",
                truth=truth,
                result=row.get("score_bucket") or "",
                warnings=row.get("warning_flags") or "clean",
            )
        )

    lines.extend(
        [
            "",
            "## City Summary",
            "",
            "| City | ICAO | Positive edges | Hits | Misses | Confirmed | Provisional | Avg edge | Candidate watch | Study only |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in city_rows:
        lines.append(
            "| {city} | `{icao}` | {positive} | {hits} | {misses} | {confirmed} | {provisional} | {avg:+.1f}% | {candidate} | {study} |".format(
                city=row.get("city"),
                icao=row.get("icao"),
                positive=row.get("positive_edges"),
                hits=row.get("positive_hits"),
                misses=row.get("positive_misses"),
                confirmed=row.get("confirmed_positive_edges"),
                provisional=row.get("provisional_positive_edges"),
                avg=float(row.get("avg_positive_edge_pct") or 0.0),
                candidate=row.get("candidate_watch_positive_edges"),
                study=row.get("study_only_positive_edges"),
            )
        )

    lines.extend(
        [
            "",
            "## Reading Rules",
            "",
            "- `positive_hit`: our weather probability was above market and the contract currently resolves YES.",
            "- `positive_miss`: our weather probability was above market, but the contract currently resolves NO.",
            "- `confirmed`: stronger evidence; `provisional`: open-day learning only.",
            "- `study_only` means the edge had warning flags and should not be treated as a trade candidate.",
            "",
            "## Next Actions",
            "",
            "1. Run this scoreboard after closeout for each day.",
            "2. Use confirmed-only hit rate to decide which cities can graduate from study-only to watchlist.",
            "3. Add Herbie/xarray only after the current edge layer is measurable, not just visually interesting.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--edge", type=Path, default=DEFAULT_EDGE_JSON)
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MD_PATH)
    args = parser.parse_args(argv)

    snapshot_path = args.snapshot or latest_snapshot_path(args.snapshot_dir)
    if snapshot_path is None:
        raise SystemExit(f"No snapshots found in {args.snapshot_dir}")
    if not args.edge.exists():
        raise SystemExit(f"Edge report not found: {args.edge}")

    edge_rows = load_edge_rows(args.edge)
    snapshots = latest_by_station(load_jsonl(snapshot_path))
    rows = score_edge_rows(edge_rows, snapshots)
    rows = sorted(rows, key=lambda row: (str(row.get("icao")), str(row.get("market_label"))))
    summary = summarize(rows)

    write_csv(rows, args.csv)
    write_json(rows, summary, args.json, args.edge, snapshot_path)
    write_markdown(rows, summary, args.markdown, args.edge, snapshot_path)
    print(args.markdown)
    print(args.csv)
    print(args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
