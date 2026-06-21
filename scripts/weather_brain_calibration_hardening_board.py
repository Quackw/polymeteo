#!/usr/bin/env python3
"""Shadow-only calibration hardening board for the weather brain.

This board translates verified forecast errors into city/regime/bucket
confidence-cap recommendations. It is diagnostic only: no core forecast changes,
no trading changes, no Telegram sends, no live flags, and no risk-limit changes.
"""

from __future__ import annotations

import csv
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
TRUTH_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
CALIBRATION_JSON = ANALYSIS_DIR / "weather_brain_calibration_source_scoring_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_calibration_hardening_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_calibration_hardening_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_calibration_hardening_board.csv"

SCORED_VERDICTS = {"exact_hit", "runner_up_hit", "neighbor_miss", "wrong_bucket"}
USABLE_VERDICTS = {"exact_hit", "runner_up_hit"}
MIN_SEGMENT_ROWS = 5


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def ratio(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def confidence_bin(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "unknown"
    lower = int(max(0, min(99, parsed)) // 10 * 10)
    return f"{lower:02d}-{lower + 9:02d}"


def error(row: Mapping[str, Any]) -> float | None:
    parsed = safe_float(row.get("bucket_error"))
    if parsed is not None:
        return parsed
    primary = bucket_int(row.get("primary_bucket"))
    truth = bucket_int(row.get("truth_bucket"))
    if primary is None or truth is None:
        return None
    return float(primary - truth)


def scored_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [row for row in rows(payload) if str(row.get("audit_verdict") or "") in SCORED_VERDICTS]


def metric_block(items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    errors = [item for row in items if (item := error(row)) is not None]
    abs_errors = [abs(item) for item in errors]
    n = len(items)
    usable = sum(1 for row in items if str(row.get("audit_verdict") or "") in USABLE_VERDICTS)
    wrong = sum(1 for row in items if str(row.get("audit_verdict") or "") == "wrong_bucket")
    high_conf_wrong = sum(
        1
        for row in items
        if (safe_float(row.get("confidence"), 0.0) or 0.0) >= 70
        and str(row.get("audit_verdict") or "") in {"neighbor_miss", "wrong_bucket"}
    )
    avg_conf_values = [safe_float(row.get("confidence")) for row in items]
    avg_conf_values = [item for item in avg_conf_values if item is not None]
    return {
        "rows": n,
        "mae": round(sum(abs_errors) / len(abs_errors), 4) if abs_errors else None,
        "rmse": round(math.sqrt(sum(item * item for item in errors) / len(errors)), 4) if errors else None,
        "bias": round(sum(errors) / len(errors), 4) if errors else None,
        "median_abs_error": round(statistics.median(abs_errors), 4) if abs_errors else None,
        "usable_hit_count": usable,
        "usable_hit_rate": ratio(usable, n),
        "wrong_bucket_count": wrong,
        "wrong_bucket_rate": ratio(wrong, n),
        "high_confidence_wrong_count": high_conf_wrong,
        "high_confidence_wrong_rate": ratio(high_conf_wrong, n),
        "avg_confidence": round(sum(avg_conf_values) / len(avg_conf_values), 4) if avg_conf_values else None,
    }


def recommendation(metrics: Mapping[str, Any]) -> tuple[str, int | None, str]:
    n = int(metrics.get("rows") or 0)
    bias = safe_float(metrics.get("bias"))
    mae = safe_float(metrics.get("mae"))
    usable = safe_float(metrics.get("usable_hit_rate"))
    high_wrong = safe_float(metrics.get("high_confidence_wrong_rate"), 0.0) or 0.0
    if n < MIN_SEGMENT_ROWS:
        return "collect_more_sample", None, "bootstrap_only"
    if mae is None or bias is None or usable is None:
        return "collect_metrics", None, "missing_metrics"
    if mae <= 1.0 and abs(bias) <= 0.5 and usable >= 0.65 and high_wrong <= 0.15:
        return "no_shadow_cap_needed", None, "calibration_safe"
    if bias <= -2.0 or mae >= 3.0 or high_wrong >= 0.35:
        return "strong_shadow_confidence_cap", 45, "false_confidence_or_large_underforecast"
    if bias <= -1.0 or mae >= 2.0 or usable < 0.50:
        return "medium_shadow_confidence_cap", 55, "city_or_regime_penalty_candidate"
    return "light_shadow_confidence_cap", 70, "watch_calibration_drift"


def segment_rows(scored: Sequence[Mapping[str, Any]], fields: Sequence[str], segment: str) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, ...], list[Mapping[str, Any]]] = defaultdict(list)
    for row in scored:
        enriched = dict(row)
        enriched["confidence_bin"] = confidence_bin(row.get("confidence"))
        enriched["primary_bucket_key"] = str(bucket_int(row.get("primary_bucket")) or "unknown")
        key = tuple(str(enriched.get(field) or "unknown") for field in fields)
        grouped[key].append(enriched)
    out: list[dict[str, Any]] = []
    for key, items in grouped.items():
        metrics = metric_block(items)
        action, cap, reason = recommendation(metrics)
        row = {"segment": segment}
        row.update({fields[index]: key[index] for index in range(len(fields))})
        row.update(metrics)
        row.update(
            {
                "cap_recommendation": action,
                "shadow_confidence_cap": cap,
                "cap_reason": reason,
                "read_only": True,
                "core_forecast_logic_changed": False,
                "trading_logic_changed": False,
                "telegram_sent": 0,
                "orders_sent": 0,
            }
        )
        out.append(row)
    priority = {"strong_shadow_confidence_cap": 0, "medium_shadow_confidence_cap": 1, "light_shadow_confidence_cap": 2}
    out.sort(key=lambda row: (priority.get(str(row.get("cap_recommendation")), 9), -int(row.get("rows") or 0), str(row)))
    return out


def build_payload(
    *,
    truth_audit_json: Path = TRUTH_AUDIT_JSON,
    calibration_json: Path = CALIBRATION_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    truth_payload = read_json(truth_audit_json)
    calibration_payload = read_json(calibration_json)
    scored = scored_rows(truth_payload)
    segments: list[dict[str, Any]] = []
    segments.extend(segment_rows(scored, ["icao"], "city"))
    segments.extend(segment_rows(scored, ["icao", "heating_path", "brain_verdict"], "city_regime"))
    segments.extend(segment_rows(scored, ["icao", "primary_bucket_key"], "city_bucket"))
    segments.extend(segment_rows(scored, ["icao", "confidence_bin"], "city_confidence"))
    actionable = [
        row
        for row in segments
        if row.get("cap_recommendation")
        in {"strong_shadow_confidence_cap", "medium_shadow_confidence_cap", "light_shadow_confidence_cap"}
    ]
    by_action = Counter(str(row.get("cap_recommendation")) for row in actionable)
    executive = calibration_payload.get("executive_summary") if isinstance(calibration_payload.get("executive_summary"), Mapping) else {}
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_calibration_hardening_board",
        "read_only": True,
        "shadow_only": True,
        "core_forecast_logic_changed": False,
        "trading_logic_changed": False,
        "telegram_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "truth_scored_rows": len(scored),
            "actionable_segments": len(actionable),
            "by_cap_recommendation": dict(by_action),
            "forecast_bootstrap_only": executive.get("forecast_bootstrap_only", len(scored) < 100),
            "overall_calibration_quality": executive.get("overall_calibration_quality"),
            "top_shadow_caps": actionable[:12],
            "next_action": "review shadow caps by city/regime; do not apply to core until validation gates pass",
        },
        "rows": segments,
        "source_paths": {
            "truth_audit_json": str(truth_audit_json),
            "calibration_json": str(calibration_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Calibration Hardening Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Shadow-only: no core forecast changes, no trading logic changes, no Telegram sends, no live flags, no risk-limit changes.",
        "",
        f"- Truth scored rows: **{summary.get('truth_scored_rows')}**",
        f"- Actionable segments: **{summary.get('actionable_segments')}**",
        f"- By cap: `{summary.get('by_cap_recommendation')}`",
        "",
        "| Segment | ICAO | Regime/Bucket/Confidence | Rows | Bias | MAE | Usable | Wrong | High-conf wrong | Cap | Reason |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in (payload.get("rows") or [])[:80]:
        if not isinstance(row, Mapping):
            continue
        if row.get("cap_recommendation") == "collect_more_sample":
            continue
        detail = row.get("heating_path") or row.get("primary_bucket_key") or row.get("confidence_bin") or "-"
        if row.get("brain_verdict"):
            detail = f"{detail}/{row.get('brain_verdict')}"
        lines.append(
            f"| {row.get('segment')} | `{row.get('icao')}` | {detail} | {row.get('rows')} | {row.get('bias')} | "
            f"{row.get('mae')} | {row.get('usable_hit_count')}/{row.get('usable_hit_rate')} | "
            f"{row.get('wrong_bucket_count')}/{row.get('wrong_bucket_rate')} | "
            f"{row.get('high_confidence_wrong_count')}/{row.get('high_confidence_wrong_rate')} | "
            f"{row.get('shadow_confidence_cap')} | {row.get('cap_reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "segment",
    "icao",
    "heating_path",
    "brain_verdict",
    "primary_bucket_key",
    "confidence_bin",
    "rows",
    "mae",
    "rmse",
    "bias",
    "median_abs_error",
    "usable_hit_count",
    "usable_hit_rate",
    "wrong_bucket_count",
    "wrong_bucket_rate",
    "high_confidence_wrong_count",
    "high_confidence_wrong_rate",
    "avg_confidence",
    "cap_recommendation",
    "shadow_confidence_cap",
    "cap_reason",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(payload.get("rows") or [])


def run_weather_brain_calibration_hardening_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_calibration_hardening_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
