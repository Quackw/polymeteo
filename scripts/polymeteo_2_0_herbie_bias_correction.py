#!/usr/bin/env python3
"""Score shadow-only Herbie bias correction against confirmed city-days.

The correction layer is deliberately conservative:

- Herbie remains a weather voice, not a trading decision.
- Confirmed scoring uses leave-one-out rules so a row never trains on itself.
- Corrections are capped and fall back from specific city/window/regime rules
  to broader city/global rules when samples are thin.
- When available, T-window scoreboard rows are preferred over the compact
  historical replay so the gate can learn by city + window + regime.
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
from scripts.polymeteo_2_0_edge_scoreboard import round_half_up, safe_float  # noqa: E402
from scripts.polymeteo_2_0_herbie_trust_table import forecast_window_type, regime_from_row  # noqa: E402


DEFAULT_REPLAY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_replay_latest.json"
DEFAULT_T_WINDOW_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_t_window_scoreboard.json"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bias_correction.json"
DEFAULT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bias_correction.csv"
DEFAULT_MD_PATH = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bias_correction.md"
DEFAULT_RUNS_JSONL = BASE_DIR / "data" / "polymeteo2_herbie_bias_correction_runs.jsonl"
DEFAULT_MIN_SAMPLES = 3
DEFAULT_MIN_GLOBAL_SAMPLES = 5
DEFAULT_MAX_ABS_CORRECTION_C = 3.0

RuleKey = Tuple[str, str, str]
RowIdentity = Tuple[str, str, str, str]


def generated_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def fmt_number(value: Any, digits: int = 2) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    return f"{number:.{digits}f}"


def fmt_pct(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    return f"{number * 100.0:.1f}%"


def capped_offset(value: float, *, max_abs_c: float) -> float:
    return max(-max_abs_c, min(max_abs_c, value))


def row_identity(row: Mapping[str, Any]) -> RowIdentity:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("local_date") or ""),
        str(row.get("herbie_cycle_utc") or ""),
        str(row.get("model_group") or row.get("model_id") or ""),
    )


def confirmed_scored_rows(rows: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    selected: List[Mapping[str, Any]] = []
    for row in rows:
        if not row.get("has_herbie"):
            continue
        if row.get("truth_finality") != "confirmed":
            continue
        if safe_float(row.get("herbie_forecast_tmax_c")) is None:
            continue
        if safe_float(row.get("truth_max_c")) is None:
            continue
        selected.append(row)
    return selected


def group_keys_for_row(row: Mapping[str, Any]) -> List[RuleKey]:
    icao = str(row.get("icao") or "").upper()
    window = str(row.get("window_type") or forecast_window_type(row))
    regime = str(row.get("regime") or regime_from_row(row))
    return [
        (icao, window, regime),
        (icao, window, "all_regimes"),
        (icao, "all_cycles", "all_regimes"),
        ("GLOBAL", window, regime),
        ("GLOBAL", window, "all_regimes"),
        ("GLOBAL", "all_cycles", "all_regimes"),
    ]


def build_error_groups(rows: Iterable[Mapping[str, Any]], *, exclude_identity: Optional[RowIdentity] = None) -> Dict[RuleKey, List[float]]:
    groups: DefaultDict[RuleKey, List[float]] = defaultdict(list)
    for row in rows:
        if exclude_identity is not None and row_identity(row) == exclude_identity:
            continue
        error = safe_float(row.get("herbie_tmax_error_c"))
        if error is None:
            continue
        icao = str(row.get("icao") or "").upper()
        window = str(row.get("window_type") or forecast_window_type(row))
        regime = str(row.get("regime") or regime_from_row(row))
        keys = [
            (icao, window, regime),
            (icao, window, "all_regimes"),
            (icao, "all_cycles", "all_regimes"),
            ("GLOBAL", window, regime),
            ("GLOBAL", window, "all_regimes"),
            ("GLOBAL", "all_cycles", "all_regimes"),
        ]
        for key in keys:
            groups[key].append(error)
    return dict(groups)


def select_correction_rule(
    row: Mapping[str, Any],
    groups: Mapping[RuleKey, Sequence[float]],
    *,
    min_samples: int = DEFAULT_MIN_SAMPLES,
    min_global_samples: int = DEFAULT_MIN_GLOBAL_SAMPLES,
    max_abs_c: float = DEFAULT_MAX_ABS_CORRECTION_C,
) -> Dict[str, Any]:
    for key in group_keys_for_row(row):
        values = list(groups.get(key) or [])
        required = min_global_samples if key[0] == "GLOBAL" else min_samples
        if len(values) < required:
            continue
        mean_bias = sum(values) / len(values)
        offset = capped_offset(-mean_bias, max_abs_c=max_abs_c)
        return {
            "rule_key": {"city_id": key[0], "window_type": key[1], "regime": key[2]},
            "sample_size": len(values),
            "mean_bias_c": round(mean_bias, 3),
            "offset_c": round(offset, 3),
            "correction_type": "constant_leave_one_out",
        }
    return {
        "rule_key": None,
        "sample_size": 0,
        "mean_bias_c": None,
        "offset_c": 0.0,
        "correction_type": "none",
    }


def score_rows(
    replay_rows: Sequence[Mapping[str, Any]],
    *,
    min_samples: int = DEFAULT_MIN_SAMPLES,
    min_global_samples: int = DEFAULT_MIN_GLOBAL_SAMPLES,
    max_abs_c: float = DEFAULT_MAX_ABS_CORRECTION_C,
) -> List[Dict[str, Any]]:
    confirmed = confirmed_scored_rows(replay_rows)
    rows: List[Dict[str, Any]] = []
    for row in confirmed:
        groups = build_error_groups(confirmed, exclude_identity=row_identity(row))
        rule = select_correction_rule(
            row,
            groups,
            min_samples=min_samples,
            min_global_samples=min_global_samples,
            max_abs_c=max_abs_c,
        )
        raw_tmax = safe_float(row.get("herbie_forecast_tmax_c"))
        truth_max = safe_float(row.get("truth_max_c"))
        if raw_tmax is None or truth_max is None:
            continue
        offset = safe_float(rule.get("offset_c")) or 0.0
        corrected_tmax = raw_tmax + offset
        raw_bucket = round_half_up(raw_tmax)
        corrected_bucket = round_half_up(corrected_tmax)
        truth_bucket = round_half_up(truth_max)
        raw_bucket_error = raw_bucket - truth_bucket
        corrected_bucket_error = corrected_bucket - truth_bucket
        raw_tmax_error = raw_tmax - truth_max
        corrected_tmax_error = corrected_tmax - truth_max
        raw_abs = abs(raw_bucket_error)
        corrected_abs = abs(corrected_bucket_error)
        if corrected_abs < raw_abs:
            outcome = "improved"
        elif corrected_abs > raw_abs:
            outcome = "worse"
        else:
            outcome = "same"
        rows.append(
            {
                "generated_at_utc": generated_now(),
                "mode": "shadow_only",
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "window_type": str(row.get("window_type") or forecast_window_type(row)),
                "regime": str(row.get("regime") or regime_from_row(row)),
                "herbie_cycle_utc": row.get("herbie_cycle_utc"),
                "model_group": row.get("model_group"),
                "truth_max_c": round(truth_max, 3),
                "truth_bucket_c": truth_bucket,
                "raw_tmax_c": round(raw_tmax, 3),
                "raw_bucket_c": raw_bucket,
                "raw_tmax_error_c": round(raw_tmax_error, 3),
                "raw_bucket_error": raw_bucket_error,
                "corrected_tmax_c": round(corrected_tmax, 3),
                "corrected_bucket_c": corrected_bucket,
                "corrected_tmax_error_c": round(corrected_tmax_error, 3),
                "corrected_bucket_error": corrected_bucket_error,
                "correction_offset_c": round(offset, 3),
                "correction_rule": rule,
                "correction_applied": bool(rule.get("rule_key")),
                "outcome": outcome,
            }
        )
    return rows


def normalize_t_window_row(row: Mapping[str, Any]) -> Dict[str, Any]:
    forecast = safe_float(row.get("forecast_tmax_c"))
    truth = safe_float(row.get("truth_max_c"))
    return {
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "has_herbie": True,
        "truth_finality": row.get("truth_finality"),
        "herbie_cycle_utc": row.get("cycle_utc") or row.get("herbie_cycle_utc"),
        "model_group": row.get("model_group"),
        "truth_peak_timestamp_utc": row.get("truth_peak_timestamp_utc"),
        "latest_day_state": row.get("latest_day_state"),
        "latest_boundary_risk": row.get("latest_boundary_risk"),
        "latest_source_divergence_status": row.get("latest_source_divergence_status"),
        "herbie_forecast_tmax_c": forecast,
        "truth_max_c": truth,
        "herbie_tmax_error_c": row.get("tmax_error_c"),
        "herbie_bucket_error": row.get("bucket_error"),
        "window_type": row.get("window_type"),
        "regime": row.get("regime"),
    }


def t_window_replay_payload(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    payload = read_json(path, None)
    if not isinstance(payload, dict):
        return None
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    normalized = [normalize_t_window_row(row) for row in rows if isinstance(row, dict)]
    confirmed = confirmed_scored_rows(normalized)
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


def average(values: Iterable[float]) -> Optional[float]:
    numbers = [value for value in values if math.isfinite(value)]
    if not numbers:
        return None
    return sum(numbers) / len(numbers)


def summarize(rows: Sequence[Mapping[str, Any]], replay_summary: Mapping[str, Any]) -> Dict[str, Any]:
    total = len(rows)
    corrected = [row for row in rows if row.get("correction_applied")]
    raw_exact = sum(1 for row in rows if row.get("raw_bucket_error") == 0)
    corrected_exact = sum(1 for row in rows if row.get("corrected_bucket_error") == 0)
    raw_within_one = sum(1 for row in rows if abs(int(row.get("raw_bucket_error") or 0)) <= 1)
    corrected_within_one = sum(1 for row in rows if abs(int(row.get("corrected_bucket_error") or 0)) <= 1)
    improved = sum(1 for row in rows if row.get("outcome") == "improved")
    worse = sum(1 for row in rows if row.get("outcome") == "worse")
    same = sum(1 for row in rows if row.get("outcome") == "same")

    city_groups: DefaultDict[str, List[Mapping[str, Any]]] = defaultdict(list)
    detail_groups: DefaultDict[RuleKey, List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        icao = str(row.get("icao") or "")
        city_groups[icao].append(row)
        detail_groups[(icao, str(row.get("window_type") or ""), str(row.get("regime") or ""))].append(row)

    def summarize_gate_rows(group_rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        group_total = len(group_rows)
        raw_mae = average(abs(int(row.get("raw_bucket_error") or 0)) for row in group_rows) or 0.0
        corrected_mae = average(abs(int(row.get("corrected_bucket_error") or 0)) for row in group_rows) or 0.0
        raw_exact_rate = sum(1 for row in group_rows if row.get("raw_bucket_error") == 0) / group_total
        corrected_exact_rate = sum(1 for row in group_rows if row.get("corrected_bucket_error") == 0) / group_total
        raw_within_one_rate = sum(1 for row in group_rows if abs(int(row.get("raw_bucket_error") or 0)) <= 1) / group_total
        corrected_within_one_rate = sum(1 for row in group_rows if abs(int(row.get("corrected_bucket_error") or 0)) <= 1) / group_total
        candidate = (
            corrected_mae < raw_mae
            and corrected_within_one_rate >= raw_within_one_rate
            and corrected_exact_rate >= raw_exact_rate
        )
        return {
            "rows": group_total,
            "correction_applied": sum(1 for row in group_rows if row.get("correction_applied")),
            "raw_exact_rate": round(raw_exact_rate, 3),
            "corrected_exact_rate": round(corrected_exact_rate, 3),
            "raw_within_one_rate": round(raw_within_one_rate, 3),
            "corrected_within_one_rate": round(corrected_within_one_rate, 3),
            "raw_mean_abs_bucket_error": round(raw_mae, 3),
            "corrected_mean_abs_bucket_error": round(corrected_mae, 3),
            "avg_offset_c": round(average(float(row.get("correction_offset_c") or 0.0) for row in group_rows) or 0.0, 3),
            "use_correction_candidate": candidate,
            "recommendation": "candidate_for_bma_weight" if candidate else "observe_only",
        }

    by_city = []
    for icao, city_rows in sorted(city_groups.items()):
        metrics = summarize_gate_rows(city_rows)
        by_city.append(
            {
                "icao": icao,
                "city": city_rows[-1].get("city") or icao,
                "window_type": "all_cycles",
                "regime": "all_regimes",
                **metrics,
            }
        )

    by_detail = []
    for (icao, window, regime), group_rows in sorted(detail_groups.items()):
        metrics = summarize_gate_rows(group_rows)
        by_detail.append(
            {
                "icao": icao,
                "city": group_rows[-1].get("city") or icao,
                "window_type": window,
                "regime": regime,
                **metrics,
            }
        )

    return {
        "generated_at_utc": generated_now(),
        "mode": "shadow_only",
        "replay_rows": replay_summary.get("rows"),
        "replay_with_herbie": replay_summary.get("with_herbie"),
        "confirmed_scored_input": replay_summary.get("confirmed_scored"),
        "source_kind": replay_summary.get("source_kind") or "historical_replay",
        "rows": total,
        "correction_applied_rows": len(corrected),
        "raw_exact_rate": round(raw_exact / total, 3) if total else None,
        "corrected_exact_rate": round(corrected_exact / total, 3) if total else None,
        "raw_within_one_rate": round(raw_within_one / total, 3) if total else None,
        "corrected_within_one_rate": round(corrected_within_one / total, 3) if total else None,
        "raw_mean_abs_bucket_error": round(average(abs(int(row.get("raw_bucket_error") or 0)) for row in rows) or 0.0, 3) if total else None,
        "corrected_mean_abs_bucket_error": round(average(abs(int(row.get("corrected_bucket_error") or 0)) for row in rows) or 0.0, 3) if total else None,
        "raw_mean_abs_tmax_error_c": round(average(abs(float(row.get("raw_tmax_error_c") or 0.0)) for row in rows) or 0.0, 3) if total else None,
        "corrected_mean_abs_tmax_error_c": round(average(abs(float(row.get("corrected_tmax_error_c") or 0.0)) for row in rows) or 0.0, 3) if total else None,
        "improved_rows": improved,
        "worse_rows": worse,
        "same_rows": same,
        "by_city": by_city,
        "by_detail": by_detail,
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
        "rows": list(rows),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "icao",
        "city",
        "local_date",
        "window_type",
        "regime",
        "herbie_cycle_utc",
        "model_group",
        "truth_max_c",
        "truth_bucket_c",
        "raw_tmax_c",
        "raw_bucket_c",
        "raw_tmax_error_c",
        "raw_bucket_error",
        "corrected_tmax_c",
        "corrected_bucket_c",
        "corrected_tmax_error_c",
        "corrected_bucket_error",
        "correction_offset_c",
        "correction_applied",
        "outcome",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_markdown(path: Path, rows: Sequence[Mapping[str, Any]], summary: Mapping[str, Any], source_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Polymeteo 2.0 Herbie Bias Correction",
        "",
        f"Generated: `{generated_now()}`",
        "",
        "Mode: **shadow-only**. Bias correction is scored only; it does not affect BUY/WAIT/NO.",
        "",
        f"Source: `{summary.get('source_kind') or 'historical_replay'}` `{source_path}`",
        "",
        "## Summary",
        "",
        f"- Confirmed rows scored: `{summary.get('rows')}`",
        f"- Correction applied rows: `{summary.get('correction_applied_rows')}`",
        f"- Raw exact / corrected exact: `{fmt_pct(summary.get('raw_exact_rate'))}` / `{fmt_pct(summary.get('corrected_exact_rate'))}`",
        f"- Raw +/-1 / corrected +/-1: `{fmt_pct(summary.get('raw_within_one_rate'))}` / `{fmt_pct(summary.get('corrected_within_one_rate'))}`",
        f"- Raw MAE bucket / corrected MAE bucket: `{fmt_number(summary.get('raw_mean_abs_bucket_error'))}` / `{fmt_number(summary.get('corrected_mean_abs_bucket_error'))}`",
        f"- Raw MAE Tmax / corrected MAE Tmax: `{fmt_number(summary.get('raw_mean_abs_tmax_error_c'))}C` / `{fmt_number(summary.get('corrected_mean_abs_tmax_error_c'))}C`",
        f"- Improved / worse / same: `{summary.get('improved_rows')}` / `{summary.get('worse_rows')}` / `{summary.get('same_rows')}`",
        "",
        "## By City",
        "",
        "| City | Rows | Corrected | Raw exact | Corr exact | Raw +/-1 | Corr +/-1 | Raw MAE | Corr MAE | Avg offset | Gate |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for item in summary.get("by_city") or []:
        lines.append(
            "| {city} / {icao} | {rows} | {applied} | {raw_exact} | {corr_exact} | {raw_one} | {corr_one} | {raw_mae} | {corr_mae} | {offset}C | {gate} |".format(
                city=item.get("city"),
                icao=item.get("icao"),
                rows=item.get("rows"),
                applied=item.get("correction_applied"),
                raw_exact=fmt_pct(item.get("raw_exact_rate")),
                corr_exact=fmt_pct(item.get("corrected_exact_rate")),
                raw_one=fmt_pct(item.get("raw_within_one_rate")),
                corr_one=fmt_pct(item.get("corrected_within_one_rate")),
                raw_mae=fmt_number(item.get("raw_mean_abs_bucket_error")),
                corr_mae=fmt_number(item.get("corrected_mean_abs_bucket_error")),
                offset=fmt_number(item.get("avg_offset_c")),
                gate=item.get("recommendation"),
            )
        )

    lines.extend(
        [
            "",
            "## By City / Window / Regime",
            "",
            "| City | Window | Regime | Rows | Corrected | Raw exact | Corr exact | Raw +/-1 | Corr +/-1 | Raw MAE | Corr MAE | Avg offset | Gate |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    for item in summary.get("by_detail") or []:
        lines.append(
            "| {city} / {icao} | {window} | {regime} | {rows} | {applied} | {raw_exact} | {corr_exact} | {raw_one} | {corr_one} | {raw_mae} | {corr_mae} | {offset}C | {gate} |".format(
                city=item.get("city"),
                icao=item.get("icao"),
                window=item.get("window_type"),
                regime=item.get("regime"),
                rows=item.get("rows"),
                applied=item.get("correction_applied"),
                raw_exact=fmt_pct(item.get("raw_exact_rate")),
                corr_exact=fmt_pct(item.get("corrected_exact_rate")),
                raw_one=fmt_pct(item.get("raw_within_one_rate")),
                corr_one=fmt_pct(item.get("corrected_within_one_rate")),
                raw_mae=fmt_number(item.get("raw_mean_abs_bucket_error")),
                corr_mae=fmt_number(item.get("corrected_mean_abs_bucket_error")),
                offset=fmt_number(item.get("avg_offset_c")),
                gate=item.get("recommendation"),
            )
        )

    largest = sorted(rows, key=lambda row: abs(float(row.get("raw_bucket_error") or 0)), reverse=True)[:12]
    lines.extend(
        [
            "",
            "## Largest Raw Errors",
            "",
            "| City | Date | Window | Truth | Raw | Corrected | Offset | Outcome | Rule n |",
            "|---|---|---|---:|---:|---:|---:|---|---:|",
        ]
    )
    for row in largest:
        rule = row.get("correction_rule") if isinstance(row.get("correction_rule"), dict) else {}
        lines.append(
            "| {city} / {icao} | {date} | {window} | {truth}C | {raw}C | {corrected}C | {offset}C | {outcome} | {n} |".format(
                city=row.get("city"),
                icao=row.get("icao"),
                date=row.get("local_date"),
                window=row.get("window_type"),
                truth=row.get("truth_bucket_c"),
                raw=row.get("raw_bucket_c"),
                corrected=row.get("corrected_bucket_c"),
                offset=fmt_number(row.get("correction_offset_c")),
                outcome=row.get("outcome"),
                n=rule.get("sample_size") or 0,
            )
        )

    lines.extend(
        [
            "",
            "## Reading",
            "",
            "- This is leave-one-out scoring for confirmed rows: the tested row is excluded from its correction rule.",
            "- If corrected exact improves but +/-1 worsens, the correction is too aggressive.",
            "- `candidate_for_bma_weight` means the city improved exact rate, +/-1 rate, and bucket MAE together; otherwise keep it observe-only.",
            "- Until sample sizes grow, use this only to tune BMA-lite weights and card explanations.",
            "",
        ]
    )
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def write_run(path: Path, summary: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"generated_at_utc": generated_now(), "summary": dict(summary)}, ensure_ascii=False, sort_keys=True) + "\n")


def run_bias_correction(
    *,
    replay_json: Path = DEFAULT_REPLAY_JSON,
    t_window_json: Optional[Path] = None,
    json_path: Path = DEFAULT_JSON_PATH,
    csv_path: Path = DEFAULT_CSV_PATH,
    md_path: Path = DEFAULT_MD_PATH,
    runs_jsonl: Path = DEFAULT_RUNS_JSONL,
    min_samples: int = DEFAULT_MIN_SAMPLES,
    min_global_samples: int = DEFAULT_MIN_GLOBAL_SAMPLES,
    max_abs_c: float = DEFAULT_MAX_ABS_CORRECTION_C,
) -> Dict[str, Any]:
    source_path = replay_json
    replay = None
    if t_window_json is not None:
        replay = t_window_replay_payload(t_window_json)
        if replay is not None:
            source_path = t_window_json
    if replay is None:
        replay = read_json(replay_json, {"rows": [], "summary": {}})
    replay_rows = replay.get("rows") if isinstance(replay.get("rows"), list) else []
    replay_summary = replay.get("summary") if isinstance(replay.get("summary"), dict) else {}
    rows = score_rows(
        replay_rows,
        min_samples=min_samples,
        min_global_samples=min_global_samples,
        max_abs_c=max_abs_c,
    )
    summary = summarize(rows, replay_summary)
    write_json(json_path, rows, summary, source_path)
    write_csv(csv_path, rows)
    write_markdown(md_path, rows, summary, source_path)
    write_run(runs_jsonl, summary)
    return {
        "status": "ok",
        "rows": len(rows),
        "corrected_rows": summary.get("correction_applied_rows"),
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
    parser.add_argument("--min-samples", type=int, default=DEFAULT_MIN_SAMPLES)
    parser.add_argument("--min-global-samples", type=int, default=DEFAULT_MIN_GLOBAL_SAMPLES)
    parser.add_argument("--max-abs-c", type=float, default=DEFAULT_MAX_ABS_CORRECTION_C)
    args = parser.parse_args()
    result = run_bias_correction(
        replay_json=args.replay_json,
        t_window_json=args.t_window_json,
        json_path=args.json,
        csv_path=args.csv,
        md_path=args.md,
        runs_jsonl=args.runs_jsonl,
        min_samples=args.min_samples,
        min_global_samples=args.min_global_samples,
        max_abs_c=args.max_abs_c,
    )
    print(f"herbie_bias_correction status={result['status']} rows={result['rows']} report={result['md_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
