#!/usr/bin/env python3
from __future__ import annotations

"""Build a shadow edge report for Polymeteo 2.0.

Weather probabilities are compared with market prices after the weather-only
calculation. This is report-only and must not affect live decisions.
"""

import argparse
import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


DEFAULT_SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
DEFAULT_PROBABILITY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_bucket_probabilities_shadow.json"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_edge_shadow.csv"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_edge_shadow.json"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_edge_shadow.md"

LABEL_RE = re.compile(r"-?\d+(?:\.\d+)?")


def safe_float(value: Any) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        return None
    return parsed


def round_half_up(value: float) -> int:
    return int(float(value) + 0.5)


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


def load_surfaces(path: Path) -> Dict[str, Mapping[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    surfaces = payload.get("surfaces", [])
    if not isinstance(surfaces, list):
        return {}
    result: Dict[str, Mapping[str, Any]] = {}
    for surface in surfaces:
        if not isinstance(surface, dict):
            continue
        icao = str(surface.get("icao") or "").upper()
        if icao:
            result[icao] = surface
    return result


def parse_market_label(label: str) -> Optional[Tuple[str, float]]:
    text = str(label or "").strip()
    if not text:
        return None
    normalized = text.replace("°C", "").replace("C", "").strip().lower()
    number_match = LABEL_RE.search(normalized)
    if not number_match:
        return None
    bucket = float(number_match.group(0))

    if normalized.startswith(("≥", ">=")) or "or higher" in normalized or "или выше" in normalized:
        return "gte", bucket
    if normalized.startswith(("≤", "<=")) or "or lower" in normalized or "или ниже" in normalized:
        return "lte", bucket
    return "exact", bucket


def probability_for_contract(probabilities: Mapping[str, Any], operator: str, bucket: float) -> Optional[float]:
    parsed: Dict[float, float] = {}
    for key, value in probabilities.items():
        parsed_bucket = safe_float(key)
        parsed_probability = safe_float(value)
        if parsed_bucket is None or parsed_probability is None:
            continue
        parsed[parsed_bucket] = parsed_probability
    if not parsed:
        return None

    if operator == "exact":
        return parsed.get(float(bucket), 0.0)
    if operator == "gte":
        return sum(probability for candidate, probability in parsed.items() if candidate >= float(bucket))
    if operator == "lte":
        return sum(probability for candidate, probability in parsed.items() if candidate <= float(bucket))
    return None


def _surface_probabilities(surface: Mapping[str, Any]) -> Mapping[str, Any]:
    probabilities = surface.get("probabilities")
    return probabilities if isinstance(probabilities, dict) else {}


def _first_float(*values: Any) -> Optional[float]:
    for value in values:
        parsed = safe_float(value)
        if parsed is not None:
            return parsed
    return None


def classify_edge_row(row: Mapping[str, Any]) -> Tuple[str, List[str]]:
    flags: List[str] = []
    edge = safe_float(row.get("edge")) or 0.0
    market_probability = safe_float(row.get("market_probability")) or 0.0
    weather_probability = safe_float(row.get("weather_probability")) or 0.0
    calibration_n = int(safe_float(row.get("calibration_sample_size")) or 0)
    calibration_method = str(row.get("calibration_method") or "")
    market_leader_probability = safe_float(row.get("market_leader_probability")) or 0.0
    market_leader_label = str(row.get("market_leader_label") or "")
    market_label = str(row.get("market_label") or "")
    operator = str(row.get("operator") or "")
    bucket = safe_float(row.get("bucket_c"))
    observed_max = safe_float(row.get("observed_max_c"))
    day_state = str(row.get("day_state") or "").upper()
    divergence = str(row.get("source_divergence_status") or "")

    if calibration_n < 30 or calibration_method == "fallback":
        flags.append("weak_calibration")
    if edge > 0 and market_leader_probability >= 0.9 and market_leader_label and market_label != market_leader_label:
        flags.append("against_strong_market_leader")
    parsed_leader = parse_market_label(market_leader_label)
    if (
        edge > 0
        and operator == "exact"
        and bucket is not None
        and parsed_leader is not None
        and parsed_leader[0] == "exact"
        and market_leader_probability >= 0.35
        and bucket - parsed_leader[1] >= 2.0
    ):
        flags.append("far_above_market_leader")
    if edge > 0 and operator == "exact" and bucket is not None and observed_max is not None:
        observed_bucket = round_half_up(observed_max)
        if bucket < observed_bucket:
            flags.append("contract_below_observed_max")
        elif bucket - observed_max >= 2.0 and weather_probability < 0.25:
            flags.append("far_above_observed_max")
    if edge > 0 and operator == "lte" and bucket is not None and observed_max is not None and observed_max > bucket:
        flags.append("lte_breached_by_observed_max")
    if edge > 0 and market_probability <= 0.005 and weather_probability < 0.3:
        flags.append("thin_tail_contract")
    if divergence and divergence != "aligned":
        flags.append("source_conflict")
    if day_state in {"CLOSEOUT", "PAST_PEAK", "COOLING", "STALLING"}:
        flags.append(f"day_state_{day_state.lower()}")

    if edge <= 0:
        return "avoid_or_expensive", flags
    if flags:
        return "study_only", flags
    if edge >= 0.05:
        return "candidate_watch", flags
    return "small_edge", flags


def build_edge_rows(
    surfaces: Mapping[str, Mapping[str, Any]],
    latest_snapshots: Mapping[str, Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for icao, surface in sorted(surfaces.items()):
        snapshot = latest_snapshots.get(icao)
        if snapshot is None:
            continue
        market = snapshot.get("market") if isinstance(snapshot.get("market"), dict) else {}
        odds = market.get("odds") if isinstance(market.get("odds"), dict) else {}
        market_leader = market.get("market_leader") if isinstance(market.get("market_leader"), dict) else {}
        weather_core = snapshot.get("weather_core") if isinstance(snapshot.get("weather_core"), dict) else {}
        observed = snapshot.get("observed") if isinstance(snapshot.get("observed"), dict) else {}
        core_truth = weather_core.get("truth") if isinstance(weather_core.get("truth"), dict) else {}
        source_agreement = weather_core.get("source_agreement") if isinstance(weather_core.get("source_agreement"), dict) else {}
        probabilities = _surface_probabilities(surface)
        for label, market_price_raw in sorted(odds.items(), key=lambda item: str(item[0])):
            parsed_label = parse_market_label(str(label))
            market_probability = safe_float(market_price_raw)
            if parsed_label is None or market_probability is None:
                continue
            operator, bucket = parsed_label
            weather_probability = probability_for_contract(probabilities, operator, bucket)
            if weather_probability is None:
                continue
            edge = weather_probability - market_probability
            row = {
                "icao": icao,
                "city": snapshot.get("city") or surface.get("city") or icao,
                "timestamp_utc": snapshot.get("timestamp_utc"),
                "local_date": snapshot.get("local_date") or surface.get("local_date"),
                "local_time": snapshot.get("local_time") or surface.get("local_time"),
                "market_label": label,
                "operator": operator,
                "bucket_c": bucket,
                "weather_probability": round(weather_probability, 6),
                "market_probability": round(market_probability, 6),
                "edge": round(edge, 6),
                "edge_pct": round(edge * 100.0, 2),
                "abs_edge_pct": round(abs(edge) * 100.0, 2),
                "weather_best_bucket_c": surface.get("best_bucket_c"),
                "weather_best_probability": surface.get("best_probability"),
                "forecast_tmax_c": surface.get("forecast_tmax_c"),
                "mean_true_tmax_c": surface.get("mean_true_tmax_c"),
                "std_true_tmax_c": surface.get("std_true_tmax_c"),
                "calibration_sample_size": surface.get("calibration_sample_size"),
                "calibration_method": surface.get("calibration_method"),
                "ensemble_count": surface.get("ensemble_count"),
                "ensemble_spread_c": surface.get("ensemble_spread_c"),
                "market_leader_label": market_leader.get("label"),
                "market_leader_probability": market_leader.get("probability"),
                "observed_max_c": _first_float(
                    observed.get("temperature_truth_max"),
                    core_truth.get("max_c"),
                    observed.get("market_reference_max"),
                    observed.get("day_max"),
                ),
                "observed_truth_status": observed.get("temperature_truth_status") or core_truth.get("status"),
                "observed_contract_status": observed.get("temperature_truth_contract_status") or core_truth.get("decision_ladder"),
                "day_state": weather_core.get("day_state"),
                "source_quality_grade": source_agreement.get("quality_grade"),
                "source_divergence_status": source_agreement.get("divergence_status"),
                "odds_updated_at": market.get("odds_updated_at"),
                "polymarket_url": market.get("polymarket_url"),
            }
            edge_status, warning_flags = classify_edge_row(row)
            row["edge_status"] = edge_status
            row["warning_flags"] = ";".join(warning_flags)
            rows.append(row)
    return rows


def best_positive_by_station(rows: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    best: Dict[str, Mapping[str, Any]] = {}
    for row in rows:
        icao = str(row.get("icao") or "")
        edge = safe_float(row.get("edge")) or 0.0
        if edge <= 0:
            continue
        current = best.get(icao)
        if current is None or edge > float(current.get("edge") or 0.0):
            best[icao] = row
    return sorted(best.values(), key=lambda row: float(row.get("edge") or 0.0), reverse=True)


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
        "edge",
        "edge_pct",
        "abs_edge_pct",
        "weather_best_bucket_c",
        "weather_best_probability",
        "forecast_tmax_c",
        "mean_true_tmax_c",
        "std_true_tmax_c",
        "calibration_sample_size",
        "calibration_method",
        "ensemble_count",
        "ensemble_spread_c",
        "market_leader_label",
        "market_leader_probability",
        "observed_max_c",
        "observed_truth_status",
        "observed_contract_status",
        "day_state",
        "source_quality_grade",
        "source_divergence_status",
        "edge_status",
        "warning_flags",
        "odds_updated_at",
        "polymarket_url",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_json(rows: List[Mapping[str, Any]], path: Path, snapshot_path: Path, probability_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "mode": "shadow_only",
        "snapshot_path": str(snapshot_path),
        "probability_path": str(probability_path),
        "rows": rows,
        "best_positive_by_station": best_positive_by_station(rows),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_markdown(rows: List[Mapping[str, Any]], path: Path, snapshot_path: Path, probability_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    generated = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    top_positive = best_positive_by_station(rows)[:12]
    top_negative = sorted(rows, key=lambda row: float(row.get("edge") or 0.0))[:12]
    lines = [
        "# Polymeteo 2.0 Edge Shadow",
        "",
        f"Generated: `{generated}`",
        "",
        "Mode: **shadow-only**. This report compares weather probability with market price and does not affect BUY/WAIT/NO.",
        "",
        f"Snapshot: `{snapshot_path}`",
        f"Probability surface: `{probability_path}`",
        "",
        "Important: the current probability surface is still a normal-calibration bridge, not the final KDE/ensemble engine. Use this report for learning, not execution.",
        "",
        "## Positive Edge Candidates",
        "",
        "| City | ICAO | Bucket | Weather | Market | Edge | Status | Warnings |",
        "|---|---:|---:|---:|---:|---:|---|---|",
    ]
    if not top_positive:
        lines.append("| No positive candidates |  |  |  |  |  |  |  |")
    for row in top_positive:
        lines.append(
            "| {city} | `{icao}` | {label} | {weather:.1f}% | {market:.1f}% | {edge:+.1f}% | {status} | {warnings} |".format(
                city=row.get("city"),
                icao=row.get("icao"),
                label=row.get("market_label"),
                weather=float(row.get("weather_probability") or 0.0) * 100.0,
                market=float(row.get("market_probability") or 0.0) * 100.0,
                edge=float(row.get("edge") or 0.0) * 100.0,
                status=row.get("edge_status") or "",
                warnings=row.get("warning_flags") or "clean",
            )
        )
    lines.extend(
        [
            "",
            "## Expensive / Avoid Side",
            "",
            "| City | ICAO | Bucket | Weather | Market | Edge |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for row in top_negative:
        lines.append(
            "| {city} | `{icao}` | {label} | {weather:.1f}% | {market:.1f}% | {edge:+.1f}% |".format(
                city=row.get("city"),
                icao=row.get("icao"),
                label=row.get("market_label"),
                weather=float(row.get("weather_probability") or 0.0) * 100.0,
                market=float(row.get("market_probability") or 0.0) * 100.0,
                edge=float(row.get("edge") or 0.0) * 100.0,
            )
        )
    lines.extend(
        [
            "",
            "## How To Read",
            "",
            "- Weather > Market: possible theoretical discount, only if source checks and timing also agree.",
            "- Weather < Market: market looks expensive versus our weather-only surface.",
            "- Large edge with weak calibration or closeout conflict is a warning, not a signal.",
            "",
            "## Next Actions",
            "",
            "1. Score whether these edges would have improved yesterday's outcomes.",
            "2. Replace the normal bridge with KDE after expanding the ensemble via Herbie/xarray.",
            "3. Keep this separate from sizing and execution until calibration is honest.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, default=None)
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR)
    parser.add_argument("--probabilities", type=Path, default=DEFAULT_PROBABILITY_JSON)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MD_PATH)
    args = parser.parse_args(argv)

    snapshot_path = args.snapshot or latest_snapshot_path(args.snapshot_dir)
    if snapshot_path is None:
        raise SystemExit(f"No snapshots found in {args.snapshot_dir}")
    if not args.probabilities.exists():
        raise SystemExit(f"Probability surface not found: {args.probabilities}")

    surfaces = load_surfaces(args.probabilities)
    snapshots = latest_by_station(load_jsonl(snapshot_path))
    rows = build_edge_rows(surfaces, snapshots)
    rows = sorted(rows, key=lambda row: (str(row.get("icao")), str(row.get("market_label"))))

    write_csv(rows, args.csv)
    write_json(rows, args.json, snapshot_path, args.probabilities)
    write_markdown(rows, args.markdown, snapshot_path, args.probabilities)
    print(args.markdown)
    print(args.csv)
    print(args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
