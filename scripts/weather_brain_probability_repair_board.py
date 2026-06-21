#!/usr/bin/env python3
"""Shadow repair board for bucket probability calibration.

It converts probability calibration gaps into repair targets and advisory caps.
No probability thresholds, core forecast logic, Telegram sends, trading logic,
live flags, or risk limits are changed.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PROBABILITY_JSON = ANALYSIS_DIR / "probability_calibration_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_probability_repair_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_probability_repair_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_probability_repair_board.csv"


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


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def table(payload: Mapping[str, Any], key: str) -> list[Mapping[str, Any]]:
    value = payload.get(key)
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def repair_for(row: Mapping[str, Any]) -> tuple[str, str, int | None]:
    quality = str(row.get("quality") or "")
    gap = safe_float(row.get("calibration_gap"))
    expected = safe_float(row.get("expected_hit_rate"))
    observed = safe_float(row.get("observed_hit_rate"))
    if quality == "too_few_samples":
        return "collect_more_probability_truth", "bootstrap_only", None
    if gap is None or expected is None or observed is None:
        return "collect_metrics", "missing_metrics", None
    if quality == "well_calibrated":
        return "no_repair", "calibrated", None
    if gap <= -0.30:
        return "strong_overconfidence_repair", "expected_far_above_observed", 45
    if gap <= -0.15:
        return "medium_overconfidence_repair", "expected_above_observed", 55
    if gap <= -0.07:
        return "light_overconfidence_watch", "mild_expected_above_observed", 70
    if gap >= 0.15:
        return "underconfidence_review", "observed_above_expected", None
    if quality == "miscalibrated_repair":
        return "brier_shape_repair", "miscalibrated_brier_or_shape", 65
    return "usable_watch", "watch_only", None


def repair_rows(source_rows: Sequence[Mapping[str, Any]], *, segment: str, label_field: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in source_rows:
        action, reason, cap = repair_for(row)
        if action in {"no_repair", "collect_more_probability_truth"}:
            if action == "collect_more_probability_truth" and int(row.get("n") or 0) >= 3:
                pass
            else:
                continue
        n = int(row.get("n") or 0)
        expected = safe_float(row.get("expected_hit_rate"))
        observed = safe_float(row.get("observed_hit_rate"))
        expected_hits = round(n * expected, 3) if expected is not None else None
        observed_hits = round(n * observed, 3) if observed is not None else None
        excess_expected_hits = (
            round(max(0.0, expected_hits - observed_hits), 3)
            if expected_hits is not None and observed_hits is not None
            else None
        )
        out.append(
            {
                "segment": segment,
                "segment_value": row.get(label_field),
                "rows": n,
                "expected_hit_rate": row.get("expected_hit_rate"),
                "observed_hit_rate": row.get("observed_hit_rate"),
                "expected_hits": expected_hits,
                "observed_hits": observed_hits,
                "excess_expected_hits": excess_expected_hits,
                "calibration_gap": row.get("calibration_gap"),
                "mean_brier": row.get("mean_brier"),
                "quality": row.get("quality"),
                "repair_action": action,
                "repair_reason": reason,
                "shadow_probability_cap": cap,
                "candidate_safety_rule": "downgrade or suppress TG candidate if this probability segment is the only support",
                "read_only": True,
                "core_forecast_logic_changed": False,
                "trading_logic_changed": False,
                "telegram_sent": 0,
                "orders_sent": 0,
                "live_flags_changed": False,
                "risk_limits_changed": False,
            }
        )
    priority = {
        "strong_overconfidence_repair": 0,
        "medium_overconfidence_repair": 1,
        "light_overconfidence_watch": 2,
        "brier_shape_repair": 3,
        "underconfidence_review": 4,
        "collect_more_probability_truth": 5,
    }
    out.sort(key=lambda item: (priority.get(str(item.get("repair_action")), 9), -int(item.get("rows") or 0), str(item)))
    return out


def build_payload(
    *,
    probability_json: Path = PROBABILITY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    payload = read_json(probability_json)
    repairs: list[dict[str, Any]] = []
    repairs.extend(repair_rows(table(payload, "by_probability_bin"), segment="probability_bin", label_field="probability_bin"))
    repairs.extend(repair_rows(table(payload, "by_probability_method"), segment="probability_method", label_field="probability_method"))
    repairs.extend(repair_rows(table(payload, "by_bucket_posture"), segment="bucket_posture", label_field="bucket_posture"))
    repairs.extend(repair_rows(table(payload, "by_icao"), segment="icao", label_field="icao"))
    s = summary(payload)
    by_action = Counter(str(row.get("repair_action")) for row in repairs)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_probability_repair_board",
        "read_only": True,
        "shadow_only": True,
        "core_forecast_logic_changed": False,
        "trading_logic_changed": False,
        "telegram_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "scored_observations": s.get("scored_observations"),
            "high_probability_observations": s.get("high_probability_observations"),
            "high_probability_misses": s.get("high_probability_misses"),
            "repair_rows": len(repairs),
            "by_repair_action": dict(by_action),
            "top_repairs": repairs[:12],
            "next_action": "repair overconfident probability segments in shadow before any decision influence",
        },
        "rows": repairs,
        "recent_high_probability_misses": payload.get("recent_high_probability_misses") or [],
        "source_paths": {"probability_json": str(probability_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Weather Brain Probability Repair Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Shadow-only: no threshold changes, no core/trading/TG/live/risk changes.",
        "",
        f"- Scored observations: **{s.get('scored_observations')}**",
        f"- High probability misses: **{s.get('high_probability_misses')}**",
        f"- Repair rows: **{s.get('repair_rows')}**",
        f"- By repair: `{s.get('by_repair_action')}`",
        "",
        "| Segment | Value | Rows | Expected | Observed | Excess Hits | Gap | Brier | Action | Cap |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|---:|",
    ]
    for row in payload.get("rows") or []:
        if isinstance(row, Mapping):
            lines.append(
                f"| {row.get('segment')} | `{row.get('segment_value')}` | {row.get('rows')} | "
                f"{row.get('expected_hit_rate')} | {row.get('observed_hit_rate')} | "
                f"{row.get('excess_expected_hits')} | {row.get('calibration_gap')} | "
                f"{row.get('mean_brier')} | {row.get('repair_action')} | {row.get('shadow_probability_cap')} |"
            )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "segment",
    "segment_value",
    "rows",
    "expected_hit_rate",
    "observed_hit_rate",
    "expected_hits",
    "observed_hits",
    "excess_expected_hits",
    "calibration_gap",
    "mean_brier",
    "quality",
    "repair_action",
    "repair_reason",
    "shadow_probability_cap",
    "candidate_safety_rule",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(payload.get("rows") or [])


def run_weather_brain_probability_repair_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_probability_repair_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
