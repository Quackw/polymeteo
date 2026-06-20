#!/usr/bin/env python3
"""Backtest v0 for the updated weather brain.

This replay scores what the weather brain claimed against settled truth rows
already collected by weather_brain_truth_audit. It is intentionally model-only:
no Telegram sends, no live flags, no risk limits, no orders, and no market-PnL
claims.
"""

from __future__ import annotations

import csv
import json
import math
import re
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
PAPER_SIM_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_backtest_v0.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_backtest_v0.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_backtest_v0.csv"

SCORED_VERDICTS = {"exact_hit", "runner_up_hit", "neighbor_miss", "wrong_bucket"}
USABLE_HITS = {"exact_hit", "runner_up_hit"}
MISS_VERDICTS = {"neighbor_miss", "wrong_bucket"}
PROB_RE = re.compile(r"prob=([0-9.]+)%")
REASON_KEYS = ("surface", "weather", "core", "path", "role", "support", "city_bucket", "city_bias", "risk")
ZERO_HIT_COST_REVIEW_CITIES = {"KSFO", "LLBG", "UUWW", "RPLL", "ZSPD", "KMIA"}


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
    if value in (None, "", "—", "n/a"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def safe_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def runner_buckets(row: Mapping[str, Any]) -> list[int]:
    out: list[int] = []
    for item in row.get("runner_up_buckets") or []:
        if isinstance(item, Mapping):
            bucket = safe_int(item.get("bucket"))
            if bucket is not None:
                out.append(bucket)
    return out


def primary_probability(row: Mapping[str, Any]) -> float | None:
    match = PROB_RE.search(str(row.get("why_this_bucket") or ""))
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


def low_gap_weak_context_guard(row: Mapping[str, Any], *, max_gap: float = 0.10) -> bool:
    gap = safe_float(row.get("runner_gap"))
    if gap is None or gap >= max_gap:
        return False
    tokens = set(reason_tokens(row))
    neighbor_shape = {"role:neighbor_noise", "support:surface_shape"}
    weak_context = {
        "weather:weather_context_watch",
        "core:core_confidence_low",
        "brain:brain_weather_watch",
    }
    return bool(tokens.intersection(neighbor_shape)) and bool(tokens.intersection(weak_context))


def narrow_low_gap_review_guard(row: Mapping[str, Any]) -> bool:
    if not low_gap_weak_context_guard(row):
        return False
    icao = str(row.get("icao") or "").upper()
    brain = str(row.get("brain_verdict") or "")
    return icao in ZERO_HIT_COST_REVIEW_CITIES or brain == "brain_weather_watch"


def score_row(row: Mapping[str, Any]) -> dict[str, Any]:
    truth = safe_int(row.get("truth_bucket"))
    primary = safe_int(row.get("primary_bucket"))
    audit_verdict = str(row.get("audit_verdict") or "")
    bucket_error = safe_int(row.get("bucket_error"))
    usable_hit = audit_verdict in USABLE_HITS
    exact_hit = audit_verdict == "exact_hit"
    missed = audit_verdict in MISS_VERDICTS
    if bucket_error is None and truth is not None and primary is not None:
        bucket_error = primary - truth
    return {
        "snapshot_key": row.get("snapshot_key"),
        "snapshot_hour_utc": row.get("snapshot_hour_utc"),
        "detected_at_utc": row.get("detected_at_utc"),
        "icao": row.get("icao"),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "market_unit": row.get("market_unit"),
        "brain_verdict": row.get("brain_verdict"),
        "core_confidence": row.get("core_confidence"),
        "confidence": row.get("confidence"),
        "heating_path": row.get("heating_path"),
        "source_trust": row.get("source_trust"),
        "bucket_risk": row.get("bucket_risk"),
        "primary_bucket": primary,
        "runner_buckets": runner_buckets(row),
        "runner_gap": runner_gap(row),
        "truth_bucket": truth,
        "truth_status": row.get("truth_status"),
        "truth_max_c": row.get("truth_max_c"),
        "audit_verdict": audit_verdict,
        "bucket_error": bucket_error,
        "abs_bucket_error": abs(bucket_error) if bucket_error is not None else None,
        "exact_hit": exact_hit,
        "usable_hit": usable_hit,
        "missed": missed,
        "why_this_bucket": row.get("why_this_bucket"),
        "what_would_change_my_mind": row.get("what_would_change_my_mind") or [],
    }


def group_metrics(scored: Sequence[Mapping[str, Any]], key: str) -> list[dict[str, Any]]:
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in scored:
        groups[str(row.get(key) or "unknown")].append(row)
    out: list[dict[str, Any]] = []
    for label, items in groups.items():
        exact = sum(1 for row in items if row.get("exact_hit"))
        usable = sum(1 for row in items if row.get("usable_hit"))
        missed = sum(1 for row in items if row.get("missed"))
        wrong = sum(1 for row in items if row.get("audit_verdict") == "wrong_bucket")
        errors = [safe_float(row.get("abs_bucket_error")) for row in items if safe_float(row.get("abs_bucket_error")) is not None]
        out.append(
            {
                key: label,
                "rows": len(items),
                "exact_hits": exact,
                "usable_hits": usable,
                "misses": missed,
                "wrong_bucket": wrong,
                "exact_rate": rate(exact, len(items)),
                "usable_rate": rate(usable, len(items)),
                "miss_rate": rate(missed, len(items)),
                "mean_abs_bucket_error": round(sum(errors) / len(errors), 4) if errors else None,
            }
        )
    out.sort(key=lambda row: (-int(row.get("rows") or 0), str(row.get(key))))
    return out


def paper_overlay(payload: Mapping[str, Any]) -> dict[str, Any]:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    return {
        "paper_supported_rows": summary.get("paper_supported_rows"),
        "paper_closed_rows": summary.get("paper_closed_rows"),
        "paper_pending_truth_rows": summary.get("paper_pending_truth_rows"),
        "paper_wins": summary.get("paper_wins"),
        "paper_losses": summary.get("paper_losses"),
        "paper_win_rate": summary.get("paper_win_rate"),
        "paper_pnl_usd": summary.get("paper_pnl_usd"),
        "by_permission": summary.get("by_permission"),
    }


def guardrail_replay(scored: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    experiments = [
        {
            "experiment": "low_gap_neighbor_shape_and_weak_context",
            "blocked_rows": [row for row in scored if low_gap_weak_context_guard(row)],
        },
        {
            "experiment": "narrow_zero_hit_cost_city_or_weather_watch",
            "blocked_rows": [row for row in scored if narrow_low_gap_review_guard(row)],
        }
    ]
    total_hits = sum(1 for row in scored if row.get("usable_hit"))
    total_misses = sum(1 for row in scored if row.get("missed"))
    out: list[dict[str, Any]] = []
    for experiment in experiments:
        blocked = experiment["blocked_rows"]
        blocked_ids = {id(row) for row in blocked}
        kept = [row for row in scored if id(row) not in blocked_ids]
        blocked_hits = sum(1 for row in blocked if row.get("usable_hit"))
        blocked_misses = sum(1 for row in blocked if row.get("missed"))
        kept_hits = sum(1 for row in kept if row.get("usable_hit"))
        kept_misses = sum(1 for row in kept if row.get("missed"))
        out.append(
            {
                "experiment": experiment["experiment"],
                "read_only": True,
                "model_logic_changed": False,
                "paper_permissions_changed": False,
                "telegram_sent": 0,
                "orders_sent": 0,
                "blocked_rows": len(blocked),
                "blocked_usable_hits": blocked_hits,
                "blocked_misses": blocked_misses,
                "protected_miss_share": rate(blocked_misses, total_misses),
                "hit_cost_share": rate(blocked_hits, total_hits),
                "kept_rows": len(kept),
                "kept_usable_hits": kept_hits,
                "kept_misses": kept_misses,
                "kept_usable_rate": rate(kept_hits, len(kept)),
                "kept_miss_rate": rate(kept_misses, len(kept)),
                "sample_blocked_misses": [
                    {
                        "icao": row.get("icao"),
                        "local_date": row.get("local_date"),
                        "primary_bucket": row.get("primary_bucket"),
                        "truth_bucket": row.get("truth_bucket"),
                        "bucket_error": row.get("bucket_error"),
                        "runner_gap": row.get("runner_gap"),
                        "audit_verdict": row.get("audit_verdict"),
                    }
                    for row in blocked
                    if row.get("missed")
                ][:8],
            }
        )
    return out


def guardrail_segment_row(items: Sequence[Mapping[str, Any]], *, segment_key: str, segment: str) -> dict[str, Any]:
    blocked = [row for row in items if low_gap_weak_context_guard(row)]
    hits = sum(1 for row in items if row.get("usable_hit"))
    misses = sum(1 for row in items if row.get("missed"))
    blocked_hits = sum(1 for row in blocked if row.get("usable_hit"))
    blocked_misses = sum(1 for row in blocked if row.get("missed"))
    return {
        "segment_key": segment_key,
        "segment": segment,
        "rows": len(items),
        "usable_hits": hits,
        "misses": misses,
        "blocked_rows": len(blocked),
        "blocked_usable_hits": blocked_hits,
        "blocked_misses": blocked_misses,
        "protected_miss_share": rate(blocked_misses, misses),
        "hit_cost_share": rate(blocked_hits, hits),
        "read_only": True,
        "model_logic_changed": False,
        "paper_permissions_changed": False,
        "telegram_sent": 0,
        "orders_sent": 0,
    }


def guardrail_segments(
    scored: Sequence[Mapping[str, Any]],
    *,
    key: str,
    min_rows: int = 3,
    min_blocked_rows: int = 1,
    limit: int = 12,
) -> list[dict[str, Any]]:
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in scored:
        groups[str(row.get(key) or "unknown")].append(row)
    out: list[dict[str, Any]] = []
    for segment, items in groups.items():
        if len(items) < min_rows:
            continue
        segment_row = guardrail_segment_row(items, segment_key=key, segment=segment)
        if int(segment_row.get("blocked_rows") or 0) < min_blocked_rows:
            continue
        out.append(segment_row)
    out.sort(
        key=lambda row: (
            -(safe_float(row.get("protected_miss_share")) or 0.0),
            safe_float(row.get("hit_cost_share")) if safe_float(row.get("hit_cost_share")) is not None else 999.0,
            -int(row.get("blocked_misses") or 0),
            str(row.get("segment") or ""),
        )
    )
    return out[:limit]


def latest_city_date_rows(scored: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    latest: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in scored:
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if not icao or not local_date:
            continue
        key = (icao, local_date)
        current_ts = str(row.get("detected_at_utc") or row.get("snapshot_hour_utc") or "")
        old_ts = str(latest.get(key, {}).get("detected_at_utc") or latest.get(key, {}).get("snapshot_hour_utc") or "")
        if key not in latest or current_ts >= old_ts:
            latest[key] = row
    return list(latest.values())


def build_payload(
    *,
    truth_audit_json: Path = TRUTH_AUDIT_JSON,
    paper_sim_json: Path = PAPER_SIM_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    truth_payload = read_json(truth_audit_json)
    all_rows = rows(truth_payload)
    scored = [score_row(row) for row in all_rows if str(row.get("audit_verdict") or "") in SCORED_VERDICTS]
    pending = [row for row in all_rows if str(row.get("audit_verdict") or "") == "pending_truth"]
    exact = sum(1 for row in scored if row.get("exact_hit"))
    usable = sum(1 for row in scored if row.get("usable_hit"))
    missed = sum(1 for row in scored if row.get("missed"))
    wrong = sum(1 for row in scored if row.get("audit_verdict") == "wrong_bucket")
    errors = [safe_float(row.get("abs_bucket_error")) for row in scored if safe_float(row.get("abs_bucket_error")) is not None]
    miss_rows = [row for row in scored if row.get("missed")]
    guardrails = guardrail_replay(scored)
    latest_scored = latest_city_date_rows(scored)
    latest_guardrails = guardrail_replay(latest_scored)
    latest_guardrail_segments = {
        "by_icao": guardrail_segments(latest_scored, key="icao", min_rows=2),
        "by_brain_verdict": guardrail_segments(latest_scored, key="brain_verdict"),
        "by_core_confidence": guardrail_segments(latest_scored, key="core_confidence"),
        "by_heating_path": guardrail_segments(latest_scored, key="heating_path"),
    }

    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_backtest_v0",
        "read_only": True,
        "model_quality_only": True,
        "market_pnl_claimed": False,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "truth_audit_rows": len(all_rows),
            "scored_rows": len(scored),
            "pending_truth_rows": len(pending),
            "exact_hits": exact,
            "usable_hits": usable,
            "misses": missed,
            "wrong_bucket": wrong,
            "exact_rate": rate(exact, len(scored)),
            "usable_rate": rate(usable, len(scored)),
            "miss_rate": rate(missed, len(scored)),
            "mean_abs_bucket_error": round(sum(errors) / len(errors), 4) if errors else None,
            "quality_status": "waiting_for_settled_truth" if not scored else ("repair_needed" if wrong else "usable_sample"),
            "paper_overlay": paper_overlay(read_json(paper_sim_json)),
            "guardrail_replay": guardrails,
            "latest_city_date_scored_rows": len(latest_scored),
            "latest_city_date_guardrail_replay": latest_guardrails,
            "latest_city_date_guardrail_segments": latest_guardrail_segments,
            "top_miss_icaos": [str(row.get("icao")) for row in miss_rows[:12]],
        },
        "by_brain_verdict": group_metrics(scored, "brain_verdict"),
        "by_core_confidence": group_metrics(scored, "core_confidence"),
        "by_heating_path": group_metrics(scored, "heating_path"),
        "by_icao": group_metrics(scored, "icao"),
        "rows": scored,
        "pending_rows": [
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "brain_verdict": row.get("brain_verdict"),
                "primary_bucket": row.get("primary_bucket"),
                "detected_at_utc": row.get("detected_at_utc"),
            }
            for row in pending
        ][:100],
        "source_paths": {
            "truth_audit_json": str(truth_audit_json),
            "paper_sim_json": str(paper_sim_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Backtest v0",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **model-only replay**. No Telegram sends, no live flags, no risk-limit changes, no orders.",
        "",
        f"- Truth audit rows: **{summary.get('truth_audit_rows')}**",
        f"- Scored rows: **{summary.get('scored_rows')}**",
        f"- Pending truth rows: **{summary.get('pending_truth_rows')}**",
        f"- Exact hit rate: **{summary.get('exact_rate')}**",
        f"- Usable hit rate primary+runner: **{summary.get('usable_rate')}**",
        f"- Miss rate: **{summary.get('miss_rate')}**",
        f"- Mean abs bucket error: **{summary.get('mean_abs_bucket_error')}**",
        f"- Quality status: `{summary.get('quality_status')}`",
        "",
        "## Guardrail Replay",
        "",
        "| Experiment | Blocked | Protected misses | Hit cost | Kept usable | Kept miss |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in summary.get("guardrail_replay") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {experiment} | {blocked} | {protected} | {hit_cost} | {usable} | {miss} |".format(
                experiment=row.get("experiment"),
                blocked=row.get("blocked_rows"),
                protected=row.get("protected_miss_share"),
                hit_cost=row.get("hit_cost_share"),
                usable=row.get("kept_usable_rate"),
                miss=row.get("kept_miss_rate"),
            )
        )
    lines.extend(
        [
            "",
            "## Latest City/Date Guardrail Replay",
            "",
            f"Latest city/date scored rows: **{summary.get('latest_city_date_scored_rows')}**",
            "",
            "| Experiment | Blocked | Protected misses | Hit cost | Kept usable | Kept miss |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for row in summary.get("latest_city_date_guardrail_replay") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {experiment} | {blocked} | {protected} | {hit_cost} | {usable} | {miss} |".format(
                experiment=row.get("experiment"),
                blocked=row.get("blocked_rows"),
                protected=row.get("protected_miss_share"),
                hit_cost=row.get("hit_cost_share"),
                usable=row.get("kept_usable_rate"),
                miss=row.get("kept_miss_rate"),
            )
        )
    segments = summary.get("latest_city_date_guardrail_segments")
    if isinstance(segments, Mapping):
        for title, rows_for_segment in (
            ("Latest Guardrail By City", segments.get("by_icao")),
            ("Latest Guardrail By Brain", segments.get("by_brain_verdict")),
            ("Latest Guardrail By Core", segments.get("by_core_confidence")),
            ("Latest Guardrail By Heating Path", segments.get("by_heating_path")),
        ):
            lines.extend(
                [
                    "",
                    f"## {title}",
                    "",
                    "| Segment | Rows | Blocked | Protected misses | Hit cost | Blocked hits | Blocked misses |",
                    "|---|---:|---:|---:|---:|---:|---:|",
                ]
            )
            for row in rows_for_segment or []:
                if not isinstance(row, Mapping):
                    continue
                lines.append(
                    "| {segment} | {rows} | {blocked} | {protected} | {hit_cost} | {blocked_hits} | {blocked_misses} |".format(
                        segment=row.get("segment"),
                        rows=row.get("rows"),
                        blocked=row.get("blocked_rows"),
                        protected=row.get("protected_miss_share"),
                        hit_cost=row.get("hit_cost_share"),
                        blocked_hits=row.get("blocked_usable_hits"),
                        blocked_misses=row.get("blocked_misses"),
                    )
                )
    lines.extend(
        [
            "",
            "## By Brain Verdict",
            "",
            "| Brain verdict | Rows | Exact | Usable | Miss | MAE |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for row in payload.get("by_brain_verdict") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {label} | {rows} | {exact} | {usable} | {miss} | {mae} |".format(
                label=row.get("brain_verdict"),
                rows=row.get("rows"),
                exact=row.get("exact_rate"),
                usable=row.get("usable_rate"),
                miss=row.get("miss_rate"),
                mae=row.get("mean_abs_bucket_error"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "local_date",
    "brain_verdict",
    "core_confidence",
    "confidence",
    "heating_path",
    "primary_bucket",
    "runner_buckets",
    "truth_bucket",
    "audit_verdict",
    "bucket_error",
    "abs_bucket_error",
    "exact_hit",
    "usable_hit",
    "missed",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            writer.writerow(
                {
                    **{field: row.get(field) for field in CSV_FIELDS if field != "runner_buckets"},
                    "runner_buckets": ";".join(str(item) for item in row.get("runner_buckets") or []),
                }
            )


def run_weather_brain_backtest_v0() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_backtest_v0()
    print(f"weather_brain_backtest_v0 {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
