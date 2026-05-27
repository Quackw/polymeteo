#!/usr/bin/env python3
from __future__ import annotations

"""Weather-core probability calibration diagnostics.

This is a report-only tool. It reads the market-free weather core feature log
and checks whether confidence bands behave honestly against resolved buckets.
"""

import argparse
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


DEFAULT_INPUT_PATH = BASE_DIR / "data" / "weather_core_feature_log.jsonl"
DEFAULT_REPORT_PATH = BASE_DIR / "reports" / "analysis" / "weather_core_calibration.md"
DEFAULT_JSON_PATH = BASE_DIR / "reports" / "analysis" / "weather_core_calibration_latest.json"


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


def confidence_bucket(value: Any) -> str:
    confidence = safe_float(value)
    if confidence is None:
        return "unknown"
    lower = int(confidence // 10 * 10)
    upper = min(lower + 9, 100)
    return f"{lower:02d}-{upper:02d}"


def resolved_rows(rows: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    return [row for row in rows if row.get("exact_bucket_hit") in (0, 1)]


def group_summary(rows: Sequence[Mapping[str, Any]], key: str) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        if key == "confidence_decile":
            value = confidence_bucket(row.get("confidence"))
        else:
            value = str(row.get(key) or "unknown")
        grouped[value].append(row)

    result: List[Dict[str, Any]] = []
    for value, scoped in sorted(grouped.items()):
        n = len(scoped)
        hits = sum(1 for row in scoped if row.get("exact_bucket_hit") == 1)
        abs_errors = [
            abs(float(row["forecast_error_c"]))
            for row in scoped
            if safe_float(row.get("forecast_error_c")) is not None
        ]
        severe = [
            row
            for row in scoped
            if safe_float(row.get("abs_bucket_error")) is not None and float(row["abs_bucket_error"]) >= 2
        ]
        result.append(
            {
                "segment": key,
                "segment_value": value,
                "n": n,
                "exact_bucket_hit_rate": hits / n if n else None,
                "forecast_mae_c": sum(abs_errors) / len(abs_errors) if abs_errors else None,
                "severe_miss_rate": len(severe) / n if n else None,
            }
        )
    return result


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
    lines = [
        "# Weather Core Calibration",
        "",
        f"- Generated at UTC: `{payload.get('generated_at_utc')}`.",
        f"- Input: `{payload.get('input_path')}`.",
        "- Mode: **weather-only / report-only**. Polymarket prices are not used.",
        f"- Resolved rows: **{payload.get('resolved_count')}**.",
        "",
        "## Confidence Bands",
        "",
        "| Band | Rows | Exact bucket | Forecast MAE | Severe miss |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in payload.get("by_confidence_band", []):
        lines.append(
            f"| `{row['segment_value']}` | {row['n']} | {pct(row.get('exact_bucket_hit_rate'))} | "
            f"{fmt(row.get('forecast_mae_c'), 2)}°C | {pct(row.get('severe_miss_rate'))} |"
        )
    lines.extend(
        [
            "",
            "## Confidence Deciles",
            "",
            "| Confidence | Rows | Exact bucket | Forecast MAE | Severe miss |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in payload.get("by_confidence_decile", []):
        lines.append(
            f"| `{row['segment_value']}` | {row['n']} | {pct(row.get('exact_bucket_hit_rate'))} | "
            f"{fmt(row.get('forecast_mae_c'), 2)}°C | {pct(row.get('severe_miss_rate'))} |"
        )
    lines.extend(
        [
            "",
            "## Practical Read",
            "- This is a calibration proxy: confidence should rise when exact bucket hits rise and severe misses fall.",
            "- If high confidence still has many severe misses, the card must stay WAIT-heavy in that regime.",
            "- This report is for calibration work only; it does not alter BUY/WAIT/NO.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_weather_core_calibration_report(
    *,
    input_path: Path = DEFAULT_INPUT_PATH,
    report_path: Path = DEFAULT_REPORT_PATH,
    json_path: Path = DEFAULT_JSON_PATH,
) -> Dict[str, Any]:
    rows = resolved_rows(load_jsonl(input_path))
    payload = {
        "status": "ok",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "input_path": str(input_path),
        "report_path": str(report_path),
        "json_path": str(json_path),
        "resolved_count": len(rows),
        "by_confidence_band": group_summary(rows, "confidence_band"),
        "by_confidence_decile": group_summary(rows, "confidence_decile"),
        "by_season": group_summary(rows, "season"),
        "by_icao": group_summary(rows, "icao"),
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(render_report(payload), encoding="utf-8")
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return payload


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build weather-core calibration diagnostics.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_PATH)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_PATH)
    parser.add_argument("--json", type=Path, default=DEFAULT_JSON_PATH)
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> None:
    args = parse_args(argv)
    result = run_weather_core_calibration_report(
        input_path=args.input,
        report_path=args.report,
        json_path=args.json,
    )
    print(
        "weather_core_calibration "
        f"status={result.get('status')} resolved={result.get('resolved_count')} "
        f"report={result.get('report_path')}"
    )


if __name__ == "__main__":
    main()
