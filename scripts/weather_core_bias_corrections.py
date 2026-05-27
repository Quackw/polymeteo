#!/usr/bin/env python3
from __future__ import annotations

"""Build city/regime bias corrections for the market-free weather core.

The artifact is deliberately shadow-only: it describes how much the weather
core has historically over/under-shot Tmax by city and regime, but it does not
change trading decisions by itself.
"""

import argparse
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


DEFAULT_INPUT_PATH = BASE_DIR / "data" / "weather_core_feature_log.jsonl"
DEFAULT_OUTPUT_PATH = BASE_DIR / "reports" / "analysis" / "weather_core_bias_corrections.json"
DEFAULT_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "weather_core_bias_corrections.md"

MIN_CITY_ROWS = 30
MIN_SEGMENT_ROWS = 25
SHRINKAGE_K = 50.0
MAX_CORRECTION_C = 2.0


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def round_half_up(value: Any) -> Optional[int]:
    number = safe_float(value)
    if number is None:
        return None
    return int(math.floor(number + 0.5))


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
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


def valid_training_row(row: Mapping[str, Any]) -> bool:
    if not row.get("icao"):
        return False
    if safe_float(row.get("forecast_max_c")) is None:
        return False
    if safe_float(row.get("truth_max_c")) is None:
        return False
    if row.get("exact_bucket_hit") not in (0, 1):
        return False
    divergence = str(row.get("truth_divergence_status") or "")
    return divergence not in {"source_divergence", "proxy_above_settlement", "settlement_above_proxy"}


def segment_values(row: Mapping[str, Any]) -> Dict[str, str]:
    return {
        "icao": str(row.get("icao") or "").upper(),
        "season": str(row.get("season") or "unknown"),
        "day_state": str(row.get("day_state") or "unknown"),
        "time_segment": str(row.get("time_segment") or "unknown"),
    }


def segment_keys(row: Mapping[str, Any]) -> List[Tuple[str, str]]:
    values = segment_values(row)
    icao = values["icao"]
    return [
        ("city_season_day_time", "|".join([icao, values["season"], values["day_state"], values["time_segment"]])),
        ("city_season_day", "|".join([icao, values["season"], values["day_state"]])),
        ("city_season", "|".join([icao, values["season"]])),
        ("city", icao),
    ]


def correction_for_errors(errors: Sequence[float]) -> Dict[str, Any]:
    n = len(errors)
    if not errors:
        return {
            "n": 0,
            "bias_c": None,
            "mae_c": None,
            "correction_c": 0.0,
            "shrinkage": 0.0,
        }
    bias = sum(errors) / n
    mae = sum(abs(value) for value in errors) / n
    shrinkage = n / (n + SHRINKAGE_K)
    correction = -bias * shrinkage
    correction = max(-MAX_CORRECTION_C, min(MAX_CORRECTION_C, correction))
    return {
        "n": n,
        "bias_c": round(bias, 3),
        "mae_c": round(mae, 3),
        "correction_c": round(correction, 3),
        "shrinkage": round(shrinkage, 3),
    }


def score_rows(rows: Sequence[Mapping[str, Any]], corrections: Mapping[str, Mapping[str, Any]]) -> Dict[str, Any]:
    raw_hits = 0
    corrected_hits = 0
    raw_abs_errors: List[float] = []
    corrected_abs_errors: List[float] = []
    usable = 0
    for row in rows:
        forecast = safe_float(row.get("forecast_max_c"))
        truth = safe_float(row.get("truth_max_c"))
        truth_bucket = round_half_up(row.get("truth_bucket") if row.get("truth_bucket") is not None else truth)
        if forecast is None or truth is None or truth_bucket is None:
            continue
        correction = lookup_correction(row, corrections).get("correction_c")
        correction_value = safe_float(correction) or 0.0
        raw_bucket = round_half_up(forecast)
        corrected_forecast = forecast + correction_value
        corrected_bucket = round_half_up(corrected_forecast)
        if raw_bucket is None or corrected_bucket is None:
            continue
        usable += 1
        raw_hits += int(raw_bucket == truth_bucket)
        corrected_hits += int(corrected_bucket == truth_bucket)
        raw_abs_errors.append(abs(forecast - truth))
        corrected_abs_errors.append(abs(corrected_forecast - truth))
    return {
        "n": usable,
        "raw_exact_hit_rate": raw_hits / usable if usable else None,
        "corrected_exact_hit_rate": corrected_hits / usable if usable else None,
        "raw_mae_c": sum(raw_abs_errors) / len(raw_abs_errors) if raw_abs_errors else None,
        "corrected_mae_c": sum(corrected_abs_errors) / len(corrected_abs_errors) if corrected_abs_errors else None,
    }


def lookup_correction(row: Mapping[str, Any], corrections: Mapping[str, Mapping[str, Any]]) -> Dict[str, Any]:
    for scope, key in segment_keys(row):
        correction = corrections.get(f"{scope}:{key}")
        if isinstance(correction, dict):
            return dict(correction)
    return {"scope": "none", "segment_key": "", "correction_c": 0.0, "n": 0}


def build_bias_corrections(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    training_rows = [row for row in rows if valid_training_row(row)]
    grouped: Dict[str, List[float]] = defaultdict(list)
    city_rows: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for row in training_rows:
        forecast = safe_float(row.get("forecast_max_c"))
        truth = safe_float(row.get("truth_max_c"))
        if forecast is None or truth is None:
            continue
        error = forecast - truth
        city_rows[str(row.get("icao") or "").upper()].append(row)
        for scope, key in segment_keys(row):
            grouped[f"{scope}:{key}"].append(error)

    corrections: Dict[str, Dict[str, Any]] = {}
    for composite_key, errors in grouped.items():
        scope, segment_key = composite_key.split(":", 1)
        min_rows = MIN_CITY_ROWS if scope == "city" else MIN_SEGMENT_ROWS
        if len(errors) < min_rows:
            continue
        payload = correction_for_errors(errors)
        payload.update(
            {
                "scope": scope,
                "segment_key": segment_key,
                "mode": "shadow_only",
            }
        )
        corrections[composite_key] = payload

    city_payload: Dict[str, Dict[str, Any]] = {}
    for icao, scoped_rows in sorted(city_rows.items()):
        city_correction = corrections.get(f"city:{icao}") or correction_for_errors(
            [
                float(row["forecast_error_c"])
                for row in scoped_rows
                if safe_float(row.get("forecast_error_c")) is not None
            ]
        )
        scored = score_rows(scoped_rows, corrections)
        city_payload[icao] = {
            **city_correction,
            "score": {
                key: (round(value, 4) if isinstance(value, float) else value)
                for key, value in scored.items()
            },
        }
        raw_hit = safe_float(scored.get("raw_exact_hit_rate"))
        corrected_hit = safe_float(scored.get("corrected_exact_hit_rate"))
        city_payload[icao]["apply_in_runtime"] = bool(
            corrected_hit is not None
            and raw_hit is not None
            and corrected_hit >= raw_hit - 0.005
        )
        city_payload[icao]["runtime_guard"] = (
            "exact_bucket_safe"
            if city_payload[icao]["apply_in_runtime"]
            else "shadow_report_only_exact_bucket_worse"
        )

    return {
        "schema_version": 1,
        "status": "ok",
        "mode": "shadow_only",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "input_path": str(DEFAULT_INPUT_PATH),
        "training_row_count": len(training_rows),
        "min_city_rows": MIN_CITY_ROWS,
        "min_segment_rows": MIN_SEGMENT_ROWS,
        "shrinkage_k": SHRINKAGE_K,
        "max_correction_c": MAX_CORRECTION_C,
        "description": (
            "Negative correction means the weather core has been too warm. "
            "This artifact is market-free and does not alter trading decisions."
        ),
        "cities": city_payload,
        "corrections": corrections,
        "overall_score": {
            key: (round(value, 4) if isinstance(value, float) else value)
            for key, value in score_rows(training_rows, corrections).items()
        },
    }


def fmt(value: Any, digits: int = 2) -> str:
    number = safe_float(value)
    if number is None:
        return "—"
    return f"{number:.{digits}f}"


def pct(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "—"
    return f"{number * 100:.1f}%"


def render_report(payload: Mapping[str, Any]) -> str:
    score = payload.get("overall_score") if isinstance(payload.get("overall_score"), dict) else {}
    lines = [
        "# Weather Core Bias Corrections",
        "",
        f"- Generated at UTC: `{payload.get('generated_at_utc')}`.",
        f"- Training rows: **{payload.get('training_row_count')}**.",
        "- Mode: **shadow-only / market-free**. Polymarket prices are not used.",
        f"- Correction clamp: ±{payload.get('max_correction_c')}°C; shrinkage K={payload.get('shrinkage_k')}.",
        f"- Raw exact hit: **{pct(score.get('raw_exact_hit_rate'))}** → corrected: **{pct(score.get('corrected_exact_hit_rate'))}**.",
        f"- Raw MAE: **{fmt(score.get('raw_mae_c'), 2)}°C** → corrected: **{fmt(score.get('corrected_mae_c'), 2)}°C**.",
        "",
        "## City Corrections",
        "",
        "| City | Rows | Bias | Correction | Raw exact | Corrected exact | Raw MAE | Corrected MAE | Runtime guard |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    cities = payload.get("cities") if isinstance(payload.get("cities"), dict) else {}
    for icao, item in sorted(cities.items()):
        city_score = item.get("score") if isinstance(item.get("score"), dict) else {}
        guard = str(item.get("runtime_guard") or "")
        lines.append(
            f"| `{icao}` | {item.get('n', 0)} | {fmt(item.get('bias_c'), 2)}°C | "
            f"{fmt(item.get('correction_c'), 2)}°C | {pct(city_score.get('raw_exact_hit_rate'))} | "
            f"{pct(city_score.get('corrected_exact_hit_rate'))} | {fmt(city_score.get('raw_mae_c'), 2)}°C | "
            f"{fmt(city_score.get('corrected_mae_c'), 2)}°C | {guard} |"
        )
    lines.extend(
        [
            "",
            "## Practical Read",
            "- Positive bias means the core was too warm; correction will be negative.",
            "- Segment corrections override city fallback only when enough rows exist.",
            "- Runtime can display/apply this inside `weather_core` as shadow-corrected fields, without touching BUY/WAIT/NO.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_weather_core_bias_corrections(
    *,
    input_path: Path = DEFAULT_INPUT_PATH,
    output_path: Path = DEFAULT_OUTPUT_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
) -> Dict[str, Any]:
    rows = load_jsonl(input_path)
    payload = build_bias_corrections(rows)
    payload["input_path"] = str(input_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_report(payload), encoding="utf-8")
    return {
        "status": payload.get("status"),
        "training_row_count": payload.get("training_row_count"),
        "city_count": len(payload.get("cities") or {}),
        "correction_count": len(payload.get("corrections") or {}),
        "output_path": str(output_path),
        "report_path": str(report_path),
        "overall_score": payload.get("overall_score") or {},
    }


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build market-free weather core bias corrections.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_PATH)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    result = run_weather_core_bias_corrections(
        input_path=args.input,
        output_path=args.output,
        report_path=args.report,
    )
    score = result.get("overall_score") or {}
    print(
        "weather_core_bias_corrections "
        f"status={result['status']} training={result['training_row_count']} "
        f"cities={result['city_count']} corrections={result['correction_count']} "
        f"raw_hit={pct(score.get('raw_exact_hit_rate'))} corrected_hit={pct(score.get('corrected_exact_hit_rate'))} "
        f"output={result['output_path']}"
    )
    print(f"report={result['report_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
