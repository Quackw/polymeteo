#!/usr/bin/env python3
"""Read-only audit for weather-brain primary-vs-runner separation thresholds."""

from __future__ import annotations

import csv
import json
import math
import re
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
TRUTH_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_runner_gap_threshold_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_runner_gap_threshold_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_runner_gap_threshold_audit.csv"

CLAIMED_VERDICTS = {"exact_hit", "runner_up_hit", "neighbor_miss", "wrong_bucket"}
MISS_VERDICTS = {"neighbor_miss", "wrong_bucket"}
THRESHOLDS = (0.05, 0.08, 0.10, 0.12, 0.15, 0.20)
PROB_RE = re.compile(r"prob=([0-9.]+)%")
REASON_KEYS = ("surface", "weather", "core", "path", "role", "support", "city_bucket", "city_bias", "risk")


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


def safe_float(value: Any) -> float | None:
    if value in (None, "", "-", "—", "n/a"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def safe_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def primary_probability(row: Mapping[str, Any]) -> float | None:
    text = str(row.get("why_this_bucket") or "")
    match = PROB_RE.search(text)
    if not match:
        return None
    return float(match.group(1)) / 100.0


def runner_probability(row: Mapping[str, Any]) -> float | None:
    runners = row.get("runner_up_buckets")
    if not isinstance(runners, list) or not runners or not isinstance(runners[0], Mapping):
        return None
    return safe_float(runners[0].get("probability"))


def runner_gap(row: Mapping[str, Any]) -> float | None:
    primary = primary_probability(row)
    runner = runner_probability(row)
    if primary is None or runner is None:
        return None
    return round(primary - runner, 6)


def split_reason_values(value: Any) -> list[str]:
    text = str(value or "").strip()
    if not text:
        return []
    return [item.strip() for item in text.replace("|", ",").split(",") if item.strip()]


def reason_tokens(row: Mapping[str, Any]) -> list[str]:
    tokens: list[str] = []
    for chunk in str(row.get("why_this_bucket") or "").split(";"):
        if "=" not in chunk:
            continue
        key, value = chunk.split("=", 1)
        key = key.strip()
        if key not in REASON_KEYS:
            continue
        tokens.extend(f"{key}:{item}" for item in split_reason_values(value))
    if row.get("brain_verdict"):
        tokens.append(f"brain:{row.get('brain_verdict')}")
    if row.get("bucket_risk"):
        tokens.append(f"bucket_risk:{row.get('bucket_risk')}")
    return tokens


def latest_claimed_rows(all_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for row in all_rows:
        verdict = str(row.get("audit_verdict") or "")
        if verdict not in CLAIMED_VERDICTS:
            continue
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if not icao or not local_date:
            continue
        current = dict(row)
        current["runner_gap"] = runner_gap(row)
        key = (icao, local_date)
        current_ts = str(current.get("detected_at_utc") or current.get("snapshot_hour_utc") or "")
        old_ts = str(latest.get(key, {}).get("detected_at_utc") or latest.get(key, {}).get("snapshot_hour_utc") or "")
        if key not in latest or current_ts >= old_ts:
            latest[key] = current
    return list(latest.values())


def threshold_row(items: Sequence[Mapping[str, Any]], threshold: float, *, brain_verdict: str | None = None) -> dict[str, Any]:
    scoped = [
        row
        for row in items
        if safe_float(row.get("runner_gap")) is not None
        and (brain_verdict is None or str(row.get("brain_verdict") or "") == brain_verdict)
    ]
    selected = [row for row in scoped if (safe_float(row.get("runner_gap")) or 0.0) < threshold]
    misses = [row for row in selected if str(row.get("audit_verdict") or "") in MISS_VERDICTS]
    hits = [row for row in selected if str(row.get("audit_verdict") or "") in {"exact_hit", "runner_up_hit"}]
    verdicts = Counter(str(row.get("audit_verdict") or "unknown") for row in selected)
    return {
        "scope": brain_verdict or "all",
        "threshold": threshold,
        "available_rows": len(scoped),
        "rows_below_threshold": len(selected),
        "hit_rows": len(hits),
        "miss_rows": len(misses),
        "miss_rate": round(len(misses) / len(selected), 4) if selected else None,
        "by_audit_verdict": dict(verdicts),
        "read_only": True,
        "core_forecast_logic_changed": False,
        "trading_logic_changed": False,
        "telegram_sent": 0,
        "orders_sent": 0,
    }


def worst_rows(items: Sequence[Mapping[str, Any]], limit: int = 16) -> list[dict[str, Any]]:
    with_gap = [row for row in items if safe_float(row.get("runner_gap")) is not None]
    with_gap.sort(
        key=lambda row: (
            -(safe_float(row.get("abs_bucket_error")) or 0.0),
            safe_float(row.get("runner_gap")) or 0.0,
            str(row.get("icao") or ""),
            str(row.get("local_date") or ""),
        )
    )
    out: list[dict[str, Any]] = []
    for row in with_gap[:limit]:
        out.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "brain_verdict": row.get("brain_verdict"),
                "bucket_risk": row.get("bucket_risk"),
                "primary_bucket": row.get("primary_bucket"),
                "truth_bucket": row.get("truth_bucket"),
                "bucket_error": row.get("bucket_error"),
                "abs_bucket_error": row.get("abs_bucket_error"),
                "audit_verdict": row.get("audit_verdict"),
                "runner_gap": row.get("runner_gap"),
                "why_this_bucket": row.get("why_this_bucket"),
            }
        )
    return out


def feature_slice_rows(items: Sequence[Mapping[str, Any]], *, max_gap: float = 0.10, min_rows: int = 8) -> list[dict[str, Any]]:
    scoped = [row for row in items if (safe_float(row.get("runner_gap")) or 0.0) < max_gap]
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for row in scoped:
        for token in reason_tokens(row):
            grouped.setdefault(token, []).append(row)
    out: list[dict[str, Any]] = []
    for token, token_rows in grouped.items():
        if len(token_rows) < min_rows:
            continue
        misses = [row for row in token_rows if str(row.get("audit_verdict") or "") in MISS_VERDICTS]
        hits = [row for row in token_rows if str(row.get("audit_verdict") or "") in {"exact_hit", "runner_up_hit"}]
        out.append(
            {
                "feature": token,
                "max_gap": max_gap,
                "rows": len(token_rows),
                "hit_rows": len(hits),
                "miss_rows": len(misses),
                "miss_rate": round(len(misses) / len(token_rows), 4) if token_rows else None,
                "by_audit_verdict": dict(Counter(str(row.get("audit_verdict") or "unknown") for row in token_rows)),
                "sample_misses": worst_rows(misses, 4),
                "read_only": True,
                "core_forecast_logic_changed": False,
                "trading_logic_changed": False,
                "telegram_sent": 0,
                "orders_sent": 0,
            }
        )
    out.sort(
        key=lambda row: (
            -(safe_float(row.get("miss_rate")) or 0.0),
            -int(row.get("miss_rows") or 0),
            -int(row.get("rows") or 0),
            str(row.get("feature") or ""),
        )
    )
    return out


def policy_experiment_row(
    items: Sequence[Mapping[str, Any]],
    *,
    name: str,
    max_gap: float,
    any_tokens: set[str] | None = None,
    all_token_groups: Sequence[set[str]] = (),
    baseline_misses: int = 0,
    baseline_hits: int = 0,
) -> dict[str, Any]:
    selected: list[Mapping[str, Any]] = []
    for row in items:
        gap = safe_float(row.get("runner_gap"))
        if gap is None or gap >= max_gap:
            continue
        row_tokens = set(reason_tokens(row))
        if any_tokens and not row_tokens.intersection(any_tokens):
            continue
        if any(not row_tokens.intersection(group) for group in all_token_groups):
            continue
        selected.append(row)
    misses = [row for row in selected if str(row.get("audit_verdict") or "") in MISS_VERDICTS]
    hits = [row for row in selected if str(row.get("audit_verdict") or "") in {"exact_hit", "runner_up_hit"}]
    return {
        "experiment": name,
        "max_gap": max_gap,
        "rows": len(selected),
        "hit_rows": len(hits),
        "miss_rows": len(misses),
        "miss_rate": round(len(misses) / len(selected), 4) if selected else None,
        "captured_low_gap_miss_share": round(len(misses) / baseline_misses, 4) if baseline_misses else None,
        "hit_cost_share": round(len(hits) / baseline_hits, 4) if baseline_hits else None,
        "by_audit_verdict": dict(Counter(str(row.get("audit_verdict") or "unknown") for row in selected)),
        "sample_misses": worst_rows(misses, 4),
        "read_only": True,
        "core_forecast_logic_changed": False,
        "trading_logic_changed": False,
        "telegram_sent": 0,
        "orders_sent": 0,
    }


def policy_experiment_rows(items: Sequence[Mapping[str, Any]], *, max_gap: float = 0.10) -> list[dict[str, Any]]:
    low_gap = [row for row in items if (safe_float(row.get("runner_gap")) or 0.0) < max_gap]
    baseline_misses = len([row for row in low_gap if str(row.get("audit_verdict") or "") in MISS_VERDICTS])
    baseline_hits = len([row for row in low_gap if str(row.get("audit_verdict") or "") in {"exact_hit", "runner_up_hit"}])
    neighbor_shape = {"role:neighbor_noise", "support:surface_shape"}
    weak_context = {
        "weather:weather_context_watch",
        "core:core_confidence_low",
        "brain:brain_weather_watch",
    }
    rows_out = [
        policy_experiment_row(
            items,
            name="low_gap_baseline",
            max_gap=max_gap,
            baseline_misses=baseline_misses,
            baseline_hits=baseline_hits,
        ),
        policy_experiment_row(
            items,
            name="low_gap_neighbor_or_surface_shape",
            max_gap=max_gap,
            any_tokens=neighbor_shape,
            baseline_misses=baseline_misses,
            baseline_hits=baseline_hits,
        ),
        policy_experiment_row(
            items,
            name="low_gap_weak_weather_or_core",
            max_gap=max_gap,
            any_tokens=weak_context,
            baseline_misses=baseline_misses,
            baseline_hits=baseline_hits,
        ),
        policy_experiment_row(
            items,
            name="low_gap_neighbor_shape_and_weak_context",
            max_gap=max_gap,
            all_token_groups=(neighbor_shape, weak_context),
            baseline_misses=baseline_misses,
            baseline_hits=baseline_hits,
        ),
    ]
    return rows_out


def build_payload(
    *,
    truth_audit_json: Path = TRUTH_AUDIT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    claimed = latest_claimed_rows(rows(read_json(truth_audit_json)))
    with_gap = [row for row in claimed if safe_float(row.get("runner_gap")) is not None]
    threshold_rows = [threshold_row(claimed, threshold) for threshold in THRESHOLDS]
    threshold_rows.extend(threshold_row(claimed, threshold, brain_verdict="brain_uncertain") for threshold in THRESHOLDS)
    low_gap_010 = [row for row in with_gap if (safe_float(row.get("runner_gap")) or 0.0) < 0.10]
    low_gap_misses = [row for row in low_gap_010 if str(row.get("audit_verdict") or "") in MISS_VERDICTS]
    low_gap_feature_slices = feature_slice_rows(with_gap)
    low_gap_policy_experiments = policy_experiment_rows(with_gap)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_runner_gap_threshold_audit",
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
            "claimed_latest_city_date_rows": len(claimed),
            "runner_gap_available_rows": len(with_gap),
            "low_gap_010_rows": len(low_gap_010),
            "low_gap_010_miss_rows": len(low_gap_misses),
            "low_gap_010_miss_rate": round(len(low_gap_misses) / len(low_gap_010), 4) if low_gap_010 else None,
            "threshold_rows": threshold_rows,
            "low_gap_feature_slices": low_gap_feature_slices[:24],
            "low_gap_policy_experiments": low_gap_policy_experiments,
            "worst_low_gap_rows": worst_rows([row for row in with_gap if (safe_float(row.get("runner_gap")) or 0.0) < 0.12]),
            "next_action": "use this audit for offline policy review only; do not change live gates or paper permissions from threshold or feature stats alone",
        },
        "rows": threshold_rows + low_gap_feature_slices[:24] + low_gap_policy_experiments,
        "source_paths": {
            "truth_audit_json": str(truth_audit_json),
        },
    }


def pct(value: Any) -> str:
    parsed = safe_float(value)
    return "-" if parsed is None else f"{parsed * 100:.1f}%"


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Runner Gap Threshold Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: read-only offline threshold review. No market prices, strategy permissions, Telegram sends, live flags, risk changes, or orders.",
        "",
        f"- Claimed latest city/date rows: **{summary.get('claimed_latest_city_date_rows')}**",
        f"- Runner-gap available rows: **{summary.get('runner_gap_available_rows')}**",
        f"- Rows with runner_gap < 0.10: **{summary.get('low_gap_010_rows')}**",
        f"- Miss rate under 0.10: **{pct(summary.get('low_gap_010_miss_rate'))}**",
        "",
        "## Thresholds",
        "",
        "| Scope | Threshold | Rows | Hits | Misses | Miss rate | Verdicts |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in summary.get("threshold_rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {scope} | {threshold:.2f} | {rows} | {hits} | {misses} | {miss_rate} | `{verdicts}` |".format(
                scope=row.get("scope"),
                threshold=safe_float(row.get("threshold")) or 0.0,
                rows=row.get("rows_below_threshold"),
                hits=row.get("hit_rows"),
                misses=row.get("miss_rows"),
                miss_rate=pct(row.get("miss_rate")),
                verdicts=row.get("by_audit_verdict"),
            )
        )
    lines.extend(
        [
            "",
            "## Low-Gap Feature Slices",
            "",
            "| Feature | Rows | Hits | Misses | Miss rate | Verdicts |",
            "|---|---:|---:|---:|---:|---|",
        ]
    )
    for row in summary.get("low_gap_feature_slices") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {feature} | {rows} | {hits} | {misses} | {miss_rate} | `{verdicts}` |".format(
                feature=row.get("feature"),
                rows=row.get("rows"),
                hits=row.get("hit_rows"),
                misses=row.get("miss_rows"),
                miss_rate=pct(row.get("miss_rate")),
                verdicts=row.get("by_audit_verdict"),
            )
        )
    lines.extend(
        [
            "",
            "## Low-Gap Policy Experiments",
            "",
            "| Experiment | Rows | Hits | Misses | Miss rate | Miss capture | Hit cost | Verdicts |",
            "|---|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    for row in summary.get("low_gap_policy_experiments") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {experiment} | {rows} | {hits} | {misses} | {miss_rate} | {capture} | {hit_cost} | `{verdicts}` |".format(
                experiment=row.get("experiment"),
                rows=row.get("rows"),
                hits=row.get("hit_rows"),
                misses=row.get("miss_rows"),
                miss_rate=pct(row.get("miss_rate")),
                capture=pct(row.get("captured_low_gap_miss_share")),
                hit_cost=pct(row.get("hit_cost_share")),
                verdicts=row.get("by_audit_verdict"),
            )
        )
    lines.extend(
        [
            "",
            "## Worst Low-Gap Rows",
            "",
            "| ICAO | Date | Brain | Primary | Truth | Error | Gap | Verdict |",
            "|---|---:|---|---:|---:|---:|---:|---|",
        ]
    )
    for row in summary.get("worst_low_gap_rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| `{icao}` | {date} | {brain} | {primary} | {truth} | {error} | {gap} | {verdict} |".format(
                icao=row.get("icao"),
                date=row.get("local_date"),
                brain=row.get("brain_verdict"),
                primary=row.get("primary_bucket"),
                truth=row.get("truth_bucket"),
                error=row.get("bucket_error"),
                gap=row.get("runner_gap"),
                verdict=row.get("audit_verdict"),
            )
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "scope",
    "threshold",
    "available_rows",
    "rows_below_threshold",
    "hit_rows",
    "miss_rows",
    "miss_rate",
    "by_audit_verdict",
    "feature",
    "experiment",
    "max_gap",
    "rows",
    "captured_low_gap_miss_share",
    "hit_cost_share",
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


def run_weather_brain_runner_gap_threshold_audit() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_runner_gap_threshold_audit()
    summary = payload["summary"]
    print(
        "weather_brain_runner_gap_threshold_audit "
        f"claimed={summary['claimed_latest_city_date_rows']} "
        f"with_gap={summary['runner_gap_available_rows']} "
        f"low_gap_010_miss_rate={summary['low_gap_010_miss_rate']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
