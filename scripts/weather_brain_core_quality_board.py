#!/usr/bin/env python3
"""Read-only core quality board for weather-brain primary buckets.

This board answers whether the weather-brain core is pointing at the right
bucket by city, day, and brain regime. It is diagnostic only: it does not read
market prices, strategy permissions, Telegram gates, risk settings, or order
journals.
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

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_core_quality_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_core_quality_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_core_quality_board.csv"

RESOLVED_VERDICTS = {"exact_hit", "runner_up_hit", "neighbor_miss", "wrong_bucket", "context_only_not_claimed"}
CLAIMED_VERDICTS = {"exact_hit", "runner_up_hit", "neighbor_miss", "wrong_bucket"}
HIT_VERDICTS = {"exact_hit", "runner_up_hit"}
MIN_SEGMENT_ROWS = 3
UNCERTAIN_VERDICT = "brain_uncertain"
DRILLDOWN_REASON_KEYS = (
    "weather",
    "core",
    "surface",
    "path",
    "role",
    "support",
    "city_bias",
    "city_bucket",
    "risk",
)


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
    if value in (None, "", "-", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def ratio(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def row_error(row: Mapping[str, Any]) -> int | None:
    parsed = safe_int(row.get("bucket_error"))
    if parsed is not None:
        return parsed
    primary = safe_int(row.get("primary_bucket"))
    truth = safe_int(row.get("truth_bucket"))
    if primary is None or truth is None:
        return None
    return primary - truth


def split_reason_values(value: Any) -> list[str]:
    text = str(value or "").strip()
    if not text:
        return []
    out: list[str] = []
    for chunk in text.replace("|", ",").split(","):
        item = chunk.strip()
        if item:
            out.append(item)
    return out


def reason_tokens(row: Mapping[str, Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {key: [] for key in DRILLDOWN_REASON_KEYS}
    text = str(row.get("why_this_bucket") or "")
    for part in text.split(";"):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        key = key.strip()
        if key not in out:
            continue
        out[key].extend(split_reason_values(value))
    return {key: values for key, values in out.items() if values}


def top_counter(values: Sequence[Any], limit: int = 5) -> dict[str, int]:
    counter = Counter(str(value) for value in values if value not in (None, "", "-", "—"))
    return dict(counter.most_common(limit))


def latest_rows_by_city_date(all_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for row in all_rows:
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if not icao or not local_date:
            continue
        current = dict(row)
        key = (icao, local_date)
        current_ts = str(current.get("detected_at_utc") or current.get("snapshot_hour_utc") or "")
        old_ts = str(latest.get(key, {}).get("detected_at_utc") or latest.get(key, {}).get("snapshot_hour_utc") or "")
        if key not in latest or current_ts >= old_ts:
            latest[key] = current
    return list(latest.values())


def resolved_latest_rows(all_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in latest_rows_by_city_date(all_rows):
        verdict = str(row.get("audit_verdict") or "")
        error = row_error(row)
        if verdict in RESOLVED_VERDICTS and error is not None:
            row = dict(row)
            row["bucket_error"] = error
            row["abs_bucket_error"] = abs(error)
            out.append(row)
    return out


def metric_block(items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    errors = [item for row in items if (item := row_error(row)) is not None]
    abs_errors = [abs(item) for item in errors]
    exact = sum(1 for row in items if row.get("audit_verdict") == "exact_hit" or row_error(row) == 0)
    within_1 = sum(1 for item in abs_errors if item <= 1)
    within_2 = sum(1 for item in abs_errors if item <= 2)
    within_3 = sum(1 for item in abs_errors if item <= 3)
    claimed = sum(1 for row in items if str(row.get("audit_verdict") or "") in CLAIMED_VERDICTS)
    hit = sum(1 for row in items if str(row.get("audit_verdict") or "") in HIT_VERDICTS)
    wrong = sum(1 for row in items if str(row.get("audit_verdict") or "") == "wrong_bucket")
    context_only = sum(1 for row in items if str(row.get("audit_verdict") or "") == "context_only_not_claimed")
    n = len(items)
    return {
        "rows": n,
        "claimed_rows": claimed,
        "context_only_rows": context_only,
        "exact_rate": ratio(exact, n),
        "within_1_rate": ratio(within_1, n),
        "within_2_rate": ratio(within_2, n),
        "within_3_rate": ratio(within_3, n),
        "claimed_hit_rate": ratio(hit, claimed),
        "wrong_bucket_rate": ratio(wrong, n),
        "mae": round(sum(abs_errors) / len(abs_errors), 4) if abs_errors else None,
        "median_abs_error": round(statistics.median(abs_errors), 4) if abs_errors else None,
        "max_abs_error": max(abs_errors) if abs_errors else None,
        "bias": round(sum(errors) / len(errors), 4) if errors else None,
    }


def quality_label(metrics: Mapping[str, Any]) -> str:
    rows_count = int(metrics.get("rows") or 0)
    mae = safe_float(metrics.get("mae"))
    exact = safe_float(metrics.get("exact_rate"))
    within_2 = safe_float(metrics.get("within_2_rate"))
    max_abs = safe_float(metrics.get("max_abs_error"), 0.0) or 0.0
    wrong = safe_float(metrics.get("wrong_bucket_rate"), 0.0) or 0.0
    if rows_count < MIN_SEGMENT_ROWS:
        return "small_sample_watch"
    if mae is None or exact is None or within_2 is None:
        return "missing_metrics"
    if exact >= 0.95 and within_2 >= 0.98 and max_abs <= 2:
        return "core_trust"
    if within_2 >= 0.90 and mae <= 1.0 and wrong <= 0.10:
        return "core_watch"
    return "core_repair_review"


def segment_rows(scored: Sequence[Mapping[str, Any]], fields: Sequence[str], segment: str) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, ...], list[Mapping[str, Any]]] = defaultdict(list)
    for row in scored:
        key = tuple(str(row.get(field) or "unknown") for field in fields)
        grouped[key].append(row)
    out: list[dict[str, Any]] = []
    for key, items in grouped.items():
        metrics = metric_block(items)
        quality = quality_label(metrics)
        row = {"segment": segment}
        row.update({fields[index]: key[index] for index in range(len(fields))})
        row.update(metrics)
        row.update(
            {
                "quality": quality,
                "read_only": True,
                "core_forecast_logic_changed": False,
                "trading_logic_changed": False,
                "telegram_sent": 0,
                "orders_sent": 0,
            }
        )
        out.append(row)
    priority = {"core_repair_review": 0, "core_watch": 1, "small_sample_watch": 2, "core_trust": 3}
    out.sort(
        key=lambda row: (
            priority.get(str(row.get("quality")), 9),
            -(safe_float(row.get("max_abs_error"), 0.0) or 0.0),
            -(safe_float(row.get("mae"), 0.0) or 0.0),
            -int(row.get("rows") or 0),
            str(row),
        )
    )
    return out


def worst_rows(scored: Sequence[Mapping[str, Any]], limit: int = 20) -> list[dict[str, Any]]:
    ordered = sorted(
        scored,
        key=lambda row: (
            -(safe_float(row.get("abs_bucket_error"), 0.0) or 0.0),
            str(row.get("local_date") or ""),
            str(row.get("icao") or ""),
        ),
    )
    out: list[dict[str, Any]] = []
    for row in ordered[:limit]:
        out.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "brain_verdict": row.get("brain_verdict"),
                "heating_path": row.get("heating_path"),
                "source_trust": row.get("source_trust"),
                "primary_bucket": row.get("primary_bucket"),
                "truth_bucket": row.get("truth_bucket"),
                "bucket_error": row_error(row),
                "abs_bucket_error": safe_int(row.get("abs_bucket_error")),
                "audit_verdict": row.get("audit_verdict"),
                "why_this_bucket": row.get("why_this_bucket"),
            }
        )
    return out


def uncertain_profile_action(profile: Mapping[str, Any]) -> str:
    top_reasons = profile.get("top_reasons") if isinstance(profile.get("top_reasons"), Mapping) else {}
    flat_reasons = set()
    for values in top_reasons.values():
        if isinstance(values, Mapping):
            flat_reasons.update(str(key) for key in values)
    bias = safe_float(profile.get("bias"), 0.0) or 0.0
    if "weather_warns_against_bucket_chase" in flat_reasons:
        return "keep_uncertain_blocked_until_weather_separator"
    if "surface_neighbor_blur" in flat_reasons or any(str(item).startswith("runner_gap:") for item in flat_reasons):
        return "require_primary_runner_separation"
    if "core_confidence_low" in flat_reasons or "core_watch_only" in flat_reasons:
        return "require_core_confidence_upgrade"
    if bias < -1.0:
        return "review_underforecast_bias"
    if bias > 1.0:
        return "review_overforecast_bias"
    return "keep_observe_only_until_more_truth"


def uncertain_repair_profiles(scored: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in scored:
        if str(row.get("brain_verdict") or "") != UNCERTAIN_VERDICT:
            continue
        grouped[str(row.get("icao") or "unknown").upper()].append(row)
    profiles: list[dict[str, Any]] = []
    for icao, items in grouped.items():
        metrics = metric_block(items)
        quality = quality_label(metrics)
        max_abs = safe_float(metrics.get("max_abs_error"), 0.0) or 0.0
        if quality not in {"core_repair_review", "core_watch"} and max_abs < 2:
            continue
        parsed_reasons = [reason_tokens(row) for row in items]
        top_reasons: dict[str, dict[str, int]] = {}
        for key in DRILLDOWN_REASON_KEYS:
            values: list[str] = []
            for item in parsed_reasons:
                values.extend(item.get(key, []))
            counted = top_counter(values)
            if counted:
                top_reasons[key] = counted
        profile = {
            "icao": icao,
            "city": next((row.get("city") for row in items if row.get("city")), None),
            "rows": metrics.get("rows"),
            "exact_rate": metrics.get("exact_rate"),
            "within_2_rate": metrics.get("within_2_rate"),
            "mae": metrics.get("mae"),
            "bias": metrics.get("bias"),
            "max_abs_error": metrics.get("max_abs_error"),
            "quality": quality,
            "underforecast_rows": sum(1 for row in items if (row_error(row) or 0) < 0),
            "overforecast_rows": sum(1 for row in items if (row_error(row) or 0) > 0),
            "exact_rows": sum(1 for row in items if row_error(row) == 0),
            "top_heating_path": top_counter([row.get("heating_path") for row in items]),
            "top_source_trust": top_counter([row.get("source_trust") for row in items]),
            "top_bucket_risk": top_counter([row.get("bucket_risk") for row in items]),
            "top_reasons": top_reasons,
            "worst_rows": worst_rows(items, 5),
            "read_only": True,
            "core_forecast_logic_changed": False,
            "trading_logic_changed": False,
            "telegram_sent": 0,
            "orders_sent": 0,
        }
        profile["next_action"] = uncertain_profile_action(profile)
        profiles.append(profile)
    profiles.sort(
        key=lambda row: (
            0 if row.get("quality") == "core_repair_review" else 1,
            -(safe_float(row.get("max_abs_error"), 0.0) or 0.0),
            -(safe_float(row.get("mae"), 0.0) or 0.0),
            str(row.get("icao") or ""),
        )
    )
    return profiles


def merge_reason_counts(items: Sequence[Mapping[str, Any]], limit: int = 5) -> dict[str, dict[str, int]]:
    merged: dict[str, Counter[str]] = {key: Counter() for key in DRILLDOWN_REASON_KEYS}
    for item in items:
        reasons = item.get("top_reasons") if isinstance(item.get("top_reasons"), Mapping) else {}
        for key in DRILLDOWN_REASON_KEYS:
            values = reasons.get(key)
            if not isinstance(values, Mapping):
                continue
            for reason, count in values.items():
                merged[key][str(reason)] += int(count or 0)
    return {key: dict(counter.most_common(limit)) for key, counter in merged.items() if counter}


def worst_profile_rows(items: Sequence[Mapping[str, Any]], limit: int = 8) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items:
        for row in item.get("worst_rows") if isinstance(item.get("worst_rows"), list) else []:
            if isinstance(row, Mapping):
                out.append(dict(row))
    out.sort(
        key=lambda row: (
            -(safe_float(row.get("abs_bucket_error"), 0.0) or 0.0),
            str(row.get("icao") or ""),
            str(row.get("local_date") or ""),
        )
    )
    return out[:limit]


def uncertain_separator_frontier(profiles: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for profile in profiles:
        action = str(profile.get("next_action") or "keep_observe_only_until_more_truth")
        grouped[action].append(profile)
    frontier: list[dict[str, Any]] = []
    for action, items in grouped.items():
        rows_count = sum(int(item.get("rows") or 0) for item in items)
        worst_error = max((safe_float(item.get("max_abs_error"), 0.0) or 0.0 for item in items), default=0.0)
        weighted_abs_error = sum(
            (safe_float(item.get("mae"), 0.0) or 0.0) * int(item.get("rows") or 0) for item in items
        )
        cities = sorted(
            [
                {
                    "icao": item.get("icao"),
                    "city": item.get("city"),
                    "rows": item.get("rows"),
                    "exact_rate": item.get("exact_rate"),
                    "within_2_rate": item.get("within_2_rate"),
                    "mae": item.get("mae"),
                    "bias": item.get("bias"),
                    "max_abs_error": item.get("max_abs_error"),
                }
                for item in items
            ],
            key=lambda row: (
                -(safe_float(row.get("max_abs_error"), 0.0) or 0.0),
                -(safe_float(row.get("mae"), 0.0) or 0.0),
                str(row.get("icao") or ""),
            ),
        )
        frontier.append(
            {
                "next_action": action,
                "city_count": len(items),
                "rows": rows_count,
                "weighted_mae": round(weighted_abs_error / rows_count, 4) if rows_count else None,
                "max_abs_error": int(worst_error) if float(worst_error).is_integer() else worst_error,
                "cities": cities[:8],
                "top_reasons": merge_reason_counts(items),
                "worst_rows": worst_profile_rows(items),
                "read_only": True,
                "core_forecast_logic_changed": False,
                "trading_logic_changed": False,
                "telegram_sent": 0,
                "orders_sent": 0,
            }
        )
    frontier.sort(
        key=lambda row: (
            -(safe_float(row.get("max_abs_error"), 0.0) or 0.0),
            -(safe_float(row.get("weighted_mae"), 0.0) or 0.0),
            str(row.get("next_action") or ""),
        )
    )
    return frontier


def build_payload(
    *,
    truth_audit_json: Path = TRUTH_AUDIT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    truth_payload = read_json(truth_audit_json)
    all_rows = rows(truth_payload)
    scored = resolved_latest_rows(all_rows)
    pending = [row for row in latest_rows_by_city_date(all_rows) if str(row.get("audit_verdict") or "") == "pending_truth"]
    segments: list[dict[str, Any]] = []
    overall = metric_block(scored)
    segments.extend(segment_rows(scored, ["brain_verdict"], "brain_verdict"))
    segments.extend(segment_rows(scored, ["local_date"], "local_date"))
    segments.extend(segment_rows(scored, ["icao"], "city"))
    segments.extend(segment_rows(scored, ["icao", "brain_verdict"], "city_brain_verdict"))
    repair_segments = [row for row in segments if row.get("quality") == "core_repair_review"]
    watch_segments = [row for row in segments if row.get("quality") in {"core_repair_review", "core_watch"}]
    uncertain_profiles = uncertain_repair_profiles(scored)
    separator_frontier = uncertain_separator_frontier(uncertain_profiles)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_core_quality_board",
        "read_only": True,
        "market_inputs_used": False,
        "strategy_inputs_used": False,
        "core_forecast_logic_changed": False,
        "trading_logic_changed": False,
        "telegram_sent": 0,
        "orders_sent": 0,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "latest_city_date_rows": len(latest_rows_by_city_date(all_rows)),
            "resolved_latest_city_date_rows": len(scored),
            "pending_latest_city_date_rows": len(pending),
            "overall_quality": quality_label(overall),
            "overall": overall,
            "by_brain_verdict": dict(Counter(str(row.get("brain_verdict") or "unknown") for row in scored)),
            "repair_segment_count": len(repair_segments),
            "watch_segment_count": len(watch_segments),
            "top_repair_segments": repair_segments[:12],
            "uncertain_repair_profiles": uncertain_profiles[:16],
            "uncertain_separator_frontier": separator_frontier,
            "worst_rows": worst_rows(scored, 20),
            "next_action": "review uncertain_repair_profiles before changing any model or trading gate",
        },
        "rows": segments,
        "source_paths": {
            "truth_audit_json": str(truth_audit_json),
        },
    }


def pct(value: Any) -> str:
    parsed = safe_float(value)
    return "-" if parsed is None else f"{parsed * 100:.1f}%"


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    overall = summary.get("overall") if isinstance(summary.get("overall"), Mapping) else {}
    lines = [
        "# Weather Brain Core Quality Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: read-only weather-brain core QA. No market prices, strategy permissions, Telegram sends, live flags, risk changes, or orders.",
        "",
        f"- Latest city/date rows: **{summary.get('latest_city_date_rows')}**",
        f"- Resolved latest city/date rows: **{summary.get('resolved_latest_city_date_rows')}**",
        f"- Pending latest city/date rows: **{summary.get('pending_latest_city_date_rows')}**",
        f"- Overall quality: **{summary.get('overall_quality')}**",
        f"- Exact / within 1 / within 2: **{pct(overall.get('exact_rate'))} / {pct(overall.get('within_1_rate'))} / {pct(overall.get('within_2_rate'))}**",
        f"- MAE / bias / max abs error: **{overall.get('mae')} / {overall.get('bias')} / {overall.get('max_abs_error')}**",
        "",
        "## Top Repair Or Watch Segments",
        "",
        "| Segment | ICAO | Date | Brain | Rows | Exact | Within2 | MAE | Bias | Max | Quality |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    visible = [
        row
        for row in payload.get("rows") or []
        if isinstance(row, Mapping) and row.get("quality") in {"core_repair_review", "core_watch"}
    ][:80]
    for row in visible:
        lines.append(
            "| {segment} | `{icao}` | {date} | {brain} | {rows} | {exact} | {within2} | {mae} | {bias} | {max_abs} | {quality} |".format(
                segment=row.get("segment"),
                icao=row.get("icao") or "-",
                date=row.get("local_date") or "-",
                brain=row.get("brain_verdict") or "-",
                rows=row.get("rows"),
                exact=pct(row.get("exact_rate")),
                within2=pct(row.get("within_2_rate")),
                mae=row.get("mae"),
                bias=row.get("bias"),
                max_abs=row.get("max_abs_error"),
                quality=row.get("quality"),
            )
        )
    lines.extend(
        [
            "",
            "## Brain Uncertain Drilldown",
            "",
            "| ICAO | Rows | Exact | Within2 | MAE | Bias | Max | Main reason | Next action |",
            "|---|---:|---:|---:|---:|---:|---:|---|---|",
        ]
    )
    for row in summary.get("uncertain_repair_profiles") or []:
        if not isinstance(row, Mapping):
            continue
        reasons = row.get("top_reasons") if isinstance(row.get("top_reasons"), Mapping) else {}
        main_reason = "-"
        for key in ("weather", "surface", "core", "city_bucket", "risk"):
            value = reasons.get(key)
            if isinstance(value, Mapping) and value:
                main_reason = f"{key}:{next(iter(value))}"
                break
        lines.append(
            "| `{icao}` | {rows} | {exact} | {within2} | {mae} | {bias} | {max_abs} | {main_reason} | {action} |".format(
                icao=row.get("icao"),
                rows=row.get("rows"),
                exact=pct(row.get("exact_rate")),
                within2=pct(row.get("within_2_rate")),
                mae=row.get("mae"),
                bias=row.get("bias"),
                max_abs=row.get("max_abs_error"),
                main_reason=main_reason,
                action=row.get("next_action"),
            )
        )
    lines.extend(
        [
            "",
            "## Brain Uncertain Separator Frontier",
            "",
            "| Next action | Cities | Rows | Weighted MAE | Max error | Top cities |",
            "|---|---:|---:|---:|---:|---|",
        ]
    )
    for row in summary.get("uncertain_separator_frontier") or []:
        if not isinstance(row, Mapping):
            continue
        top_cities = ", ".join(
            str(item.get("icao") or "-")
            for item in (row.get("cities") if isinstance(row.get("cities"), list) else [])[:5]
            if isinstance(item, Mapping)
        )
        lines.append(
            "| {action} | {city_count} | {rows} | {weighted_mae} | {max_abs} | {cities} |".format(
                action=row.get("next_action"),
                city_count=row.get("city_count"),
                rows=row.get("rows"),
                weighted_mae=row.get("weighted_mae"),
                max_abs=row.get("max_abs_error"),
                cities=top_cities or "-",
            )
        )
        reasons = row.get("top_reasons") if isinstance(row.get("top_reasons"), Mapping) else {}
        if reasons:
            reason_bits = []
            for key in ("surface", "risk", "weather", "core", "city_bucket"):
                values = reasons.get(key)
                if isinstance(values, Mapping) and values:
                    reason_bits.append(f"{key}:{next(iter(values))}")
            if reason_bits:
                lines.append(f"  - Main reasons: {', '.join(reason_bits)}")
        worst = row.get("worst_rows") if isinstance(row.get("worst_rows"), list) else []
        if worst:
            worst_bits = []
            for item in worst[:3]:
                if not isinstance(item, Mapping):
                    continue
                worst_bits.append(
                    "{icao} {date} {primary}->{truth} ({error})".format(
                        icao=item.get("icao"),
                        date=item.get("local_date"),
                        primary=item.get("primary_bucket"),
                        truth=item.get("truth_bucket"),
                        error=item.get("bucket_error"),
                    )
                )
            if worst_bits:
                lines.append(f"  - Worst rows: {', '.join(worst_bits)}")
    lines.extend(
        [
            "",
            "## Worst Latest Rows",
            "",
            "| ICAO | Date | Brain | Primary | Truth | Error | Verdict |",
            "|---|---:|---|---:|---:|---:|---|",
        ]
    )
    for row in summary.get("worst_rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| `{icao}` | {date} | {brain} | {primary} | {truth} | {error} | {verdict} |".format(
                icao=row.get("icao"),
                date=row.get("local_date"),
                brain=row.get("brain_verdict"),
                primary=row.get("primary_bucket"),
                truth=row.get("truth_bucket"),
                error=row.get("bucket_error"),
                verdict=row.get("audit_verdict"),
            )
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "segment",
    "icao",
    "local_date",
    "brain_verdict",
    "rows",
    "claimed_rows",
    "context_only_rows",
    "exact_rate",
    "within_1_rate",
    "within_2_rate",
    "within_3_rate",
    "claimed_hit_rate",
    "wrong_bucket_rate",
    "mae",
    "median_abs_error",
    "max_abs_error",
    "bias",
    "quality",
    "read_only",
    "core_forecast_logic_changed",
    "trading_logic_changed",
    "telegram_sent",
    "orders_sent",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(payload.get("rows") or [])


def run_weather_brain_core_quality_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_core_quality_board()
    summary = payload["summary"]
    print(
        "weather_brain_core_quality_board "
        f"resolved={summary['resolved_latest_city_date_rows']} "
        f"pending={summary['pending_latest_city_date_rows']} "
        f"quality={summary['overall_quality']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
