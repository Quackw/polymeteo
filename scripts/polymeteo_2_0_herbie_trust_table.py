#!/usr/bin/env python3
"""Build a shadow-only trust table for Herbie/GEFS city-day performance.

This report turns the historical replay into an explicit "where can we trust
Herbie?" layer. It does not affect live cards, signals, BUY/WAIT/NO, sizing, or
execution.

When available, the T-window scoreboard is the preferred source because it
preserves multiple model cycles per city-day. The compact historical replay is
kept as a fallback for older runs and tests.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, DefaultDict, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


DEFAULT_REPLAY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_replay_latest.json"
DEFAULT_T_WINDOW_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_t_window_scoreboard.json"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_trust_table.json"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_trust_table.csv"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_trust_table.md"
DEFAULT_RUNS_JSONL = BASE_DIR / "data" / "polymeteo2_herbie_trust_table_runs.jsonl"


def generated_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any) -> Optional[float]:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def fmt_number(value: Any, digits: int = 2) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    return f"{number:.{digits}f}"


def fmt_pct(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    return f"{number * 100.0:.0f}%"


def read_replay(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {"rows": [], "summary": {}}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"rows": [], "summary": {}}
    return payload if isinstance(payload, dict) else {"rows": [], "summary": {}}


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


def cycle_window(cycle_utc: Any) -> str:
    text = str(cycle_utc or "")
    if "T00:" in text:
        return "cycle_00z"
    if "T06:" in text:
        return "cycle_06z"
    if "T12:" in text:
        return "cycle_12z"
    if "T18:" in text:
        return "cycle_18z"
    return "cycle_unknown"


def lead_hours_to_peak(row: Mapping[str, Any]) -> Optional[float]:
    cycle = parse_timestamp(row.get("herbie_cycle_utc"))
    peak = parse_timestamp(row.get("truth_peak_timestamp_utc"))
    if cycle is None or peak is None:
        return None
    return (peak - cycle).total_seconds() / 3600.0


def forecast_window_type(row: Mapping[str, Any]) -> str:
    lead = lead_hours_to_peak(row)
    if lead is None:
        return cycle_window(row.get("herbie_cycle_utc"))
    if lead < -1.0:
        return "post_peak"
    if lead <= 9.0:
        return "T_minus_6h"
    if lead <= 15.0:
        return "T_minus_12h"
    if lead <= 24.0:
        return "T_minus_18h"
    if lead <= 42.0:
        return "T_minus_30h"
    return "long_range"


def regime_from_row(row: Mapping[str, Any]) -> str:
    day_state = str(row.get("latest_day_state") or "").upper()
    boundary = str(row.get("latest_boundary_risk") or "").lower()
    source_divergence = str(row.get("latest_source_divergence_status") or "").lower()

    if "high" in boundary or "conflict" in source_divergence:
        return "boundary_or_source_trap"
    if day_state in {"ACCELERATING", "GROWING", "PRE_SUNRISE"}:
        return "day_growing"
    if day_state in {"STALLING", "CAPPED", "CAPPED_CLOUDY"}:
        return "capped_or_stalling"
    if day_state in {"PEAK_LOCKED", "PAST_PEAK"}:
        return "past_peak"
    if day_state in {"UNSTABLE", "NEUTRAL"}:
        return day_state.lower()
    return "regime_unknown"


def bias_direction(mean_bias: Optional[float], *, deadband: float = 0.35) -> str:
    if mean_bias is None:
        return "unknown"
    if mean_bias > deadband:
        return "over"
    if mean_bias < -deadband:
        return "under"
    return "neutral"


def reliability_score(*, sample_size: int, mae: Optional[float], rmse: Optional[float], within_one_rate: Optional[float]) -> float:
    if sample_size <= 0 or mae is None:
        return 0.0
    sample_factor = min(1.0, sample_size / 20.0)
    mae_score = max(0.0, 1.0 - (mae / 3.0))
    rmse_score = max(0.0, 1.0 - ((rmse or mae) / 4.0))
    within_score = within_one_rate if within_one_rate is not None else 0.0
    score = (0.35 * mae_score) + (0.25 * rmse_score) + (0.25 * within_score) + (0.15 * sample_factor)
    if sample_size < 5:
        score *= 0.55
    elif sample_size < 10:
        score *= 0.8
    return round(max(0.0, min(1.0, score)), 3)


def recommended_weight(score: float, sample_size: int) -> float:
    if sample_size < 3:
        return 0.05
    if score < 0.35:
        return 0.10
    if score < 0.55:
        return 0.20
    if score < 0.75:
        return 0.35
    return 0.50


def trust_level(score: float, sample_size: int) -> str:
    if sample_size < 5:
        return "low"
    if score >= 0.70:
        return "high"
    if score >= 0.45:
        return "medium"
    return "low"


def main_issue_for(*, direction: str, mae: Optional[float], sample_size: int, within_one_rate: Optional[float]) -> str:
    if sample_size < 5:
        return "too_few_confirmed_facts"
    if mae is not None and mae >= 2.0:
        return "volatile"
    if within_one_rate is not None and within_one_rate < 0.5:
        return "bucket_unstable"
    if direction == "over":
        return "over"
    if direction == "under":
        return "under"
    return "stable"


def comment_for(row: Mapping[str, Any]) -> str:
    sample_size = int(row.get("sample_size") or 0)
    direction = str(row.get("herbie_bias_direction") or "unknown")
    mean_bias = safe_float(row.get("mean_bias_c"))
    reliability = safe_float(row.get("herbie_reliability_score")) or 0.0
    correction = safe_float(row.get("constant_correction_c"))

    if direction == "under":
        prefix = "Мало фактов, но " if sample_size < 5 else ""
        return f"{prefix}Herbie холодит: raw стоит поднимать примерно на {fmt_number(correction, 1)}C, но только как shadow-поправку."
    if direction == "over":
        prefix = "Мало фактов, но " if sample_size < 5 else ""
        return f"{prefix}Herbie жарит: raw стоит опускать примерно на {fmt_number(abs(correction), 1)}C, особенно без live-подтверждения."
    if sample_size < 5:
        return "Мало подтверждённых фактов: использовать только как справочный голос."
    if reliability >= 0.65:
        return "Смещение небольшое: можно использовать как один из весомых погодных голосов."
    return f"Смещение около {fmt_number(mean_bias, 1)}C, но разброс ещё высокий: вес ограничить."


def confirmed_herbie_rows(rows: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    selected: List[Mapping[str, Any]] = []
    for row in rows:
        if not row.get("has_herbie"):
            continue
        if row.get("truth_finality") != "confirmed":
            continue
        if safe_float(row.get("herbie_tmax_error_c")) is None and safe_float(row.get("herbie_bucket_error")) is None:
            continue
        selected.append(row)
    return selected


def aggregate_group(key: Tuple[str, str, str], rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    icao, window_type, regime = key
    city = str(rows[-1].get("city") or icao)
    tmax_errors = [safe_float(row.get("herbie_tmax_error_c")) for row in rows]
    tmax_errors = [value for value in tmax_errors if value is not None]
    bucket_errors = [safe_float(row.get("herbie_bucket_error")) for row in rows]
    bucket_errors = [value for value in bucket_errors if value is not None]
    sample_size = len(rows)
    mean_bias = sum(tmax_errors) / len(tmax_errors) if tmax_errors else None
    median_bias = statistics.median(tmax_errors) if tmax_errors else None
    mae = sum(abs(value) for value in tmax_errors) / len(tmax_errors) if tmax_errors else None
    rmse = math.sqrt(sum(value * value for value in tmax_errors) / len(tmax_errors)) if tmax_errors else None
    exact_rate = sum(1 for value in bucket_errors if value == 0) / len(bucket_errors) if bucket_errors else None
    within_one_rate = sum(1 for value in bucket_errors if abs(value) <= 1) / len(bucket_errors) if bucket_errors else None
    warm_miss = sum(1 for value in bucket_errors if value > 0)
    cold_miss = sum(1 for value in bucket_errors if value < 0)
    direction = bias_direction(mean_bias)
    score = reliability_score(sample_size=sample_size, mae=mae, rmse=rmse, within_one_rate=within_one_rate)
    level = trust_level(score, sample_size)
    issue = main_issue_for(direction=direction, mae=mae, sample_size=sample_size, within_one_rate=within_one_rate)
    result = {
        "city_id": icao,
        "city": city,
        "window_type": window_type,
        "regime": regime,
        "sample_size": sample_size,
        "mean_bias_c": round(mean_bias, 3) if mean_bias is not None else None,
        "median_bias_c": round(median_bias, 3) if median_bias is not None else None,
        "mae_c": round(mae, 3) if mae is not None else None,
        "rmse_c": round(rmse, 3) if rmse is not None else None,
        "exact_bucket_rate": round(exact_rate, 3) if exact_rate is not None else None,
        "within_one_bucket_rate": round(within_one_rate, 3) if within_one_rate is not None else None,
        "warm_miss_count": warm_miss,
        "cold_miss_count": cold_miss,
        "herbie_bias_direction": direction,
        "constant_correction_c": round(-mean_bias, 3) if mean_bias is not None else None,
        "herbie_reliability_score": score,
        "trust_level": level,
        "main_issue": issue,
        "recommended_weight": recommended_weight(score, sample_size),
        "first_local_date": min(str(row.get("local_date") or "") for row in rows),
        "last_local_date": max(str(row.get("local_date") or "") for row in rows),
    }
    result["comments"] = comment_for(result)
    return result


def build_trust_rows(replay_rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    confirmed = confirmed_herbie_rows(replay_rows)
    grouped: DefaultDict[Tuple[str, str, str], List[Mapping[str, Any]]] = defaultdict(list)
    city_grouped: DefaultDict[Tuple[str, str, str], List[Mapping[str, Any]]] = defaultdict(list)
    for row in confirmed:
        icao = str(row.get("icao") or "").upper()
        if not icao:
            continue
        window_type = str(row.get("window_type") or forecast_window_type(row))
        regime = str(row.get("regime") or regime_from_row(row))
        grouped[(icao, window_type, regime)].append(row)
        city_grouped[(icao, "all_cycles", "all_regimes")].append(row)

    rows = [aggregate_group(key, values) for key, values in grouped.items()]
    rows.extend(aggregate_group(key, values) for key, values in city_grouped.items())
    return sorted(rows, key=lambda row: (str(row.get("city_id")), str(row.get("window_type")), str(row.get("regime"))))


def normalize_t_window_row(row: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "has_herbie": True,
        "truth_finality": row.get("truth_finality"),
        "herbie_cycle_utc": row.get("cycle_utc") or row.get("herbie_cycle_utc"),
        "truth_peak_timestamp_utc": row.get("truth_peak_timestamp_utc"),
        "latest_day_state": row.get("latest_day_state"),
        "latest_boundary_risk": row.get("latest_boundary_risk"),
        "latest_source_divergence_status": row.get("latest_source_divergence_status"),
        "herbie_tmax_error_c": row.get("tmax_error_c"),
        "herbie_bucket_error": row.get("bucket_error"),
        "window_type": row.get("window_type"),
        "regime": row.get("regime"),
    }


def t_window_replay_payload(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    normalized = [normalize_t_window_row(row) for row in rows if isinstance(row, dict)]
    confirmed = [
        row
        for row in normalized
        if row.get("truth_finality") == "confirmed"
        and safe_float(row.get("herbie_tmax_error_c")) is not None
        and safe_float(row.get("herbie_bucket_error")) is not None
    ]
    return {
        "source_kind": "t_window_scoreboard",
        "rows": normalized,
        "summary": {
            "rows": summary.get("rows", len(normalized)),
            "with_herbie": summary.get("rows", len(normalized)),
            "confirmed_scored": summary.get("confirmed_rows", len(confirmed)),
            "source_kind": "t_window_scoreboard",
        },
    }


def summarize(rows: Sequence[Mapping[str, Any]], replay_summary: Mapping[str, Any]) -> Dict[str, Any]:
    city_rows = [row for row in rows if row.get("window_type") == "all_cycles" and row.get("regime") == "all_regimes"]
    high = [row for row in city_rows if (safe_float(row.get("herbie_reliability_score")) or 0.0) >= 0.65]
    low = [row for row in city_rows if (safe_float(row.get("herbie_reliability_score")) or 0.0) < 0.35]
    return {
        "generated_at_utc": generated_now(),
        "mode": "shadow_only",
        "replay_rows": replay_summary.get("rows"),
        "replay_with_herbie": replay_summary.get("with_herbie"),
        "replay_confirmed_scored": replay_summary.get("confirmed_scored"),
        "source_kind": replay_summary.get("source_kind") or "historical_replay",
        "trust_rows": len(rows),
        "city_level_rows": len(city_rows),
        "high_reliability_city_count": len(high),
        "low_reliability_city_count": len(low),
    }


def write_json(path: Path, rows: Sequence[Mapping[str, Any]], summary: Mapping[str, Any], source_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at_utc": generated_now(),
        "mode": "shadow_only",
        "source_json": str(source_path),
        "source_kind": summary.get("source_kind") or "historical_replay",
        "summary": dict(summary),
        "trust_table": list(rows),
        "bias_correction_rules": [
            {
                "city_id": row.get("city_id"),
                "window_type": row.get("window_type"),
                "regime": row.get("regime"),
                "correction_type": "constant",
                "params": {"offset_c": row.get("constant_correction_c")},
                "sample_size": row.get("sample_size"),
                "effective_from": row.get("last_local_date"),
                "effective_to": None,
                "shadow_only": True,
            }
            for row in rows
            if row.get("constant_correction_c") is not None
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "city_id",
        "city",
        "window_type",
        "regime",
        "sample_size",
        "mean_bias_c",
        "median_bias_c",
        "mae_c",
        "rmse_c",
        "exact_bucket_rate",
        "within_one_bucket_rate",
        "warm_miss_count",
        "cold_miss_count",
        "herbie_bias_direction",
        "trust_level",
        "main_issue",
        "constant_correction_c",
        "herbie_reliability_score",
        "recommended_weight",
        "first_local_date",
        "last_local_date",
        "comments",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_markdown(path: Path, rows: Sequence[Mapping[str, Any]], summary: Mapping[str, Any], source_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    city_rows = [row for row in rows if row.get("window_type") == "all_cycles" and row.get("regime") == "all_regimes"]
    city_rows = sorted(city_rows, key=lambda row: (-(safe_float(row.get("sample_size")) or 0), str(row.get("city_id"))))
    detail_rows = [row for row in rows if row not in city_rows]

    lines = [
        "# Polymeteo 2.0 Herbie Trust Table",
        "",
        f"Generated: `{generated_now()}`",
        "",
        "Mode: **shadow-only**. Herbie remains one weather voice, not a trade decision engine.",
        "",
        f"Source: `{summary.get('source_kind') or 'historical_replay'}` `{source_path}`",
        "",
        "## Summary",
        "",
        f"- Replay city-days: `{summary.get('replay_rows')}`",
        f"- Replay with Herbie: `{summary.get('replay_with_herbie')}`",
        f"- Confirmed Herbie scored: `{summary.get('replay_confirmed_scored')}`",
        f"- Trust rows: `{summary.get('trust_rows')}`",
        "",
        "## City-Level Trust",
        "",
        "| City | n | Trust | Issue | Bias | MAE | RMSE | Exact | +/-1 | Direction | Weight | Comment |",
        "|---|---:|---|---|---:|---:|---:|---:|---:|---|---:|---|",
    ]
    if not city_rows:
        lines.append("| n/a | 0 | low | too_few_confirmed_facts | n/a | n/a | n/a | n/a | n/a | unknown | 0.00 | Нет подтверждённых Herbie-фактов. |")
    for row in city_rows:
        lines.append(
            "| {city} / {icao} | {n} | {trust} | {issue} | {bias}C | {mae}C | {rmse}C | {exact} | {within} | {direction} | {weight} | {comment} |".format(
                city=row.get("city"),
                icao=row.get("city_id"),
                n=row.get("sample_size"),
                trust=row.get("trust_level"),
                issue=row.get("main_issue"),
                bias=fmt_number(row.get("mean_bias_c")),
                mae=fmt_number(row.get("mae_c")),
                rmse=fmt_number(row.get("rmse_c")),
                exact=fmt_pct(row.get("exact_bucket_rate")),
                within=fmt_pct(row.get("within_one_bucket_rate")),
                direction=row.get("herbie_bias_direction"),
                weight=fmt_number(row.get("recommended_weight")),
                comment=row.get("comments"),
            )
        )

    lines.extend(
        [
            "",
            "## Window/Regime Detail",
            "",
            "| City | Window | Regime | n | Trust | Issue | Bias | MAE | Direction | Weight |",
            "|---|---|---|---:|---|---|---:|---:|---|---:|",
        ]
    )
    for row in detail_rows:
        lines.append(
            "| {city} / {icao} | {window} | {regime} | {n} | {trust} | {issue} | {bias}C | {mae}C | {direction} | {weight} |".format(
                city=row.get("city"),
                icao=row.get("city_id"),
                window=row.get("window_type"),
                regime=row.get("regime"),
                n=row.get("sample_size"),
                trust=row.get("trust_level"),
                issue=row.get("main_issue"),
                bias=fmt_number(row.get("mean_bias_c")),
                mae=fmt_number(row.get("mae_c")),
                direction=row.get("herbie_bias_direction"),
                weight=fmt_number(row.get("recommended_weight")),
            )
        )

    lines.extend(
        [
            "",
            "## Reading",
            "",
            "- `Bias` is Herbie minus fact. Negative means Herbie was colder than reality.",
            "- `Weight` is deliberately capped while sample sizes are small.",
            "- Constant corrections are exported in JSON, but they are shadow-only until we have enough confirmed facts.",
            "",
            "## Next",
            "",
            "1. Expand Herbie coverage to the missing cities.",
            "2. Keep backfilling true T-30/T-18/T-12/T-6 windows as more model cycles are collected.",
            "3. Use this table to feed BMA-lite weights, not direct BUY/WAIT/NO.",
            "",
        ]
    )
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def write_run(path: Path, summary: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"generated_at_utc": generated_now(), "summary": dict(summary)}, ensure_ascii=False, sort_keys=True) + "\n")


def run_trust_table(
    *,
    replay_json: Path = DEFAULT_REPLAY_JSON,
    t_window_json: Optional[Path] = None,
    json_path: Path = DEFAULT_JSON_PATH,
    csv_path: Path = DEFAULT_CSV_PATH,
    md_path: Path = DEFAULT_MD_PATH,
    runs_jsonl: Path = DEFAULT_RUNS_JSONL,
) -> Dict[str, Any]:
    source_path = replay_json
    replay = None
    if t_window_json is not None:
        replay = t_window_replay_payload(t_window_json)
        if replay is not None:
            source_path = t_window_json
    if replay is None:
        replay = read_replay(replay_json)
    replay_rows = replay.get("rows") if isinstance(replay.get("rows"), list) else []
    replay_summary = replay.get("summary") if isinstance(replay.get("summary"), dict) else {}
    trust_rows = build_trust_rows(replay_rows)
    summary = summarize(trust_rows, replay_summary)
    write_json(json_path, trust_rows, summary, source_path)
    write_csv(csv_path, trust_rows)
    write_markdown(md_path, trust_rows, summary, source_path)
    write_run(runs_jsonl, summary)
    return {
        "status": "ok",
        "trust_rows": len(trust_rows),
        "city_level_rows": summary.get("city_level_rows"),
        "md_path": str(md_path),
        "json_path": str(json_path),
        "csv_path": str(csv_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay-json", type=Path, default=DEFAULT_REPLAY_JSON)
    parser.add_argument("--t-window-json", type=Path, default=DEFAULT_T_WINDOW_JSON)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV_PATH)
    parser.add_argument("--md", type=Path, default=DEFAULT_MD_PATH)
    parser.add_argument("--runs-jsonl", type=Path, default=DEFAULT_RUNS_JSONL)
    args = parser.parse_args()
    result = run_trust_table(
        replay_json=args.replay_json,
        t_window_json=args.t_window_json,
        json_path=args.json,
        csv_path=args.csv,
        md_path=args.md,
        runs_jsonl=args.runs_jsonl,
    )
    print(f"herbie_trust_table status={result['status']} rows={result['trust_rows']} report={result['md_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
