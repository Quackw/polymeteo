#!/usr/bin/env python3
"""Bucket probability calibration board for the weather core.

This report turns the weather-first bucket probability surface into a
calibration journal. Each run records current bucket probabilities, then scores
historical snapshots once a truth bucket is available. It is read-only: no
orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
BUCKET_PROBABILITY_JSON = ANALYSIS_DIR / "bucket_probability_core_board.json"
FEATURE_LOG_JSONL = data_file("weather_core_feature_log.jsonl")
CLOSEOUT_JSON = ANALYSIS_DIR / "thermal_core_paper_order_closeout.json"
JOURNAL_JSONL = data_file("bucket_probability_core_journal.jsonl")

OUTPUT_JSON = ANALYSIS_DIR / "probability_calibration_board.json"
OUTPUT_MD = ANALYSIS_DIR / "probability_calibration_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "probability_calibration_board.csv"

MIN_BIN_ROWS = 5


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_dt(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def snapshot_hour(value: Any) -> str:
    parsed = parse_dt(value) or datetime.now(timezone.utc)
    parsed = parsed.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    return parsed.isoformat()


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_bucket(value: Any) -> int | None:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return int(round(parsed))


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


def iter_jsonl(path: Path) -> Iterable[Mapping[str, Any]]:
    if not path.exists():
        return
    try:
        handle = path.open("r", encoding="utf-8")
    except OSError:
        return
    with handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, Mapping):
                yield row


def probability_bin(probability: Any) -> str:
    parsed = safe_float(probability)
    if parsed is None:
        return "unknown"
    clipped = min(max(parsed, 0.0), 1.0)
    lower = int(math.floor(clipped * 10.0) * 10)
    if lower >= 100:
        return "100"
    return f"{lower:02d}-{lower + 9:02d}"


def snapshot_key(row: Mapping[str, Any], bucket: int, generated_at_utc: str) -> str:
    return "|".join(
        [
            snapshot_hour(generated_at_utc),
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            str(bucket),
        ]
    )


def current_probability_observations(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    generated = str(payload.get("generated_at_utc") or now_utc())
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        probabilities = row.get("probabilities")
        if not icao or not local_date or not isinstance(probabilities, Mapping):
            continue
        best_bucket = safe_bucket(row.get("best_bucket"))
        next_bucket = safe_bucket(row.get("next_bucket"))
        for bucket_key, probability_value in probabilities.items():
            bucket = safe_bucket(bucket_key)
            probability = safe_float(probability_value)
            if bucket is None or probability is None:
                continue
            target_tags = []
            if best_bucket == bucket:
                target_tags.append("best")
            if next_bucket == bucket:
                target_tags.append("next")
            if not target_tags:
                target_tags.append("surface")
            out.append(
                {
                    "snapshot_key": snapshot_key(row, bucket, generated),
                    "snapshot_hour_utc": snapshot_hour(generated),
                    "detected_at_utc": generated,
                    "icao": icao,
                    "city": row.get("city"),
                    "local_date": local_date,
                    "market_unit": row.get("market_unit"),
                    "bucket": bucket,
                    "probability": round(probability, 6),
                    "probability_bin": probability_bin(probability),
                    "target_tags": target_tags,
                    "probability_method": row.get("probability_method"),
                    "bucket_posture": row.get("bucket_posture"),
                    "core_confidence": row.get("core_confidence"),
                    "core_confidence_score": row.get("core_confidence_score"),
                    "heating_path": row.get("heating_path"),
                    "weather_trust_verdict": row.get("weather_trust_verdict"),
                }
            )
    return out


def append_first_snapshots(path: Path, observations: Iterable[Mapping[str, Any]]) -> int:
    existing = {str(row.get("snapshot_key") or "") for row in iter_jsonl(path)}
    path.parent.mkdir(parents=True, exist_ok=True)
    appended = 0
    with path.open("a", encoding="utf-8") as handle:
        for row in observations:
            key = str(row.get("snapshot_key") or "")
            if not key or key in existing:
                continue
            handle.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")
            existing.add(key)
            appended += 1
    return appended


def truth_lookup(feature_log_jsonl: Path) -> dict[tuple[str, str], dict[str, Any]]:
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for row in iter_jsonl(feature_log_jsonl):
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or row.get("target_local_date") or "")
        truth_bucket = safe_bucket(row.get("truth_bucket"))
        if truth_bucket is None:
            truth_bucket = safe_bucket(row.get("day_max_c") or row.get("truth_max_c"))
        if not icao or not local_date or truth_bucket is None:
            continue
        key = (icao, local_date)
        ts = str(row.get("timestamp_utc") or row.get("generated_at_utc") or "")
        current_ts = str(out.get(key, {}).get("timestamp_utc") or "")
        if key not in out or ts >= current_ts:
            out[key] = {
                "icao": icao,
                "local_date": local_date,
                "truth_bucket": truth_bucket,
                "truth_status": row.get("truth_status") or row.get("temperature_truth_status"),
                "truth_max_c": safe_float(row.get("truth_max_c") or row.get("day_max_c")),
                "truth_source": "weather_core_feature_log",
                "timestamp_utc": ts,
            }
    return out


def closeout_truth_lookup(closeout_json: Path) -> dict[tuple[str, str], dict[str, Any]]:
    payload = read_json(closeout_json)
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows(payload):
        status = str(row.get("status") or "")
        if status not in {"win", "loss"}:
            continue
        icao = str(row.get("icao") or row.get("source_icao") or "").upper()
        local_date = str(row.get("local_date") or row.get("target_local_date") or "")
        truth_bucket = safe_bucket(row.get("actual_market_bucket"))
        if truth_bucket is None:
            truth_bucket = safe_bucket(row.get("actual_bucket") or row.get("truth_bucket"))
        if not icao or not local_date or truth_bucket is None:
            continue
        key = (icao, local_date)
        ts = str(row.get("timestamp_utc") or payload.get("generated_at_utc") or "")
        current_ts = str(out.get(key, {}).get("timestamp_utc") or "")
        if key not in out or ts >= current_ts:
            out[key] = {
                "icao": icao,
                "local_date": local_date,
                "truth_bucket": truth_bucket,
                "truth_status": row.get("resolution_basis") or status,
                "truth_max_c": safe_float(row.get("actual_max_c")),
                "truth_source": "thermal_core_paper_order_closeout",
                "official_settlement": bool(row.get("official_settlement")),
                "timestamp_utc": ts,
            }
    return out


def combined_truth_lookup(feature_log_jsonl: Path, closeout_json: Path) -> dict[tuple[str, str], dict[str, Any]]:
    out = truth_lookup(feature_log_jsonl)
    for key, fact in closeout_truth_lookup(closeout_json).items():
        current = out.get(key)
        current_source = str((current or {}).get("truth_source") or "")
        current_status = str((current or {}).get("truth_status") or "")
        current_is_open_proxy = current_source == "weather_core_feature_log" and current_status in {
            "",
            "proxy_only_open_day",
            "current_temp_fallback",
        }
        if current is None or current_is_open_proxy:
            out[key] = fact
    return out


def scored_rows(journal_jsonl: Path, feature_log_jsonl: Path, closeout_json: Path) -> list[dict[str, Any]]:
    truth = combined_truth_lookup(feature_log_jsonl, closeout_json)
    out: list[dict[str, Any]] = []
    for row in iter_jsonl(journal_jsonl):
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        bucket = safe_bucket(row.get("bucket"))
        probability = safe_float(row.get("probability"))
        fact = truth.get((icao, local_date))
        if not fact or bucket is None or probability is None:
            continue
        hit = 1 if bucket == fact.get("truth_bucket") else 0
        scored = dict(row)
        scored.update(
            {
                "truth_bucket": fact.get("truth_bucket"),
                "truth_status": fact.get("truth_status"),
                "truth_max_c": fact.get("truth_max_c"),
                "truth_source": fact.get("truth_source"),
                "hit": hit,
                "error": round(hit - probability, 6),
                "abs_error": round(abs(hit - probability), 6),
                "brier": round((probability - hit) ** 2, 6),
            }
        )
        out.append(scored)
    return out


def calibration_quality(*, n: int, expected: float | None, observed: float | None, brier: float | None) -> str:
    if n < MIN_BIN_ROWS:
        return "too_few_samples"
    if expected is None or observed is None or brier is None:
        return "missing"
    gap = abs(expected - observed)
    if gap <= 0.07 and brier <= 0.18:
        return "well_calibrated"
    if gap <= 0.14 and brier <= 0.24:
        return "usable_watch"
    return "miscalibrated_repair"


def group_summary(scored: Sequence[Mapping[str, Any]], group_keys: Sequence[str]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, ...], list[Mapping[str, Any]]] = defaultdict(list)
    for row in scored:
        key = tuple(str(row.get(item) or "unknown") for item in group_keys)
        grouped[key].append(row)
    out: list[dict[str, Any]] = []
    for key, values in sorted(grouped.items()):
        n = len(values)
        expected_values = [safe_float(row.get("probability")) for row in values]
        hit_values = [safe_float(row.get("hit")) for row in values]
        briers = [safe_float(row.get("brier")) for row in values]
        expected = sum(v for v in expected_values if v is not None) / n if n else None
        observed = sum(v for v in hit_values if v is not None) / n if n else None
        brier = sum(v for v in briers if v is not None) / n if n else None
        row = {group_keys[index]: key[index] for index in range(len(group_keys))}
        row.update(
            {
                "n": n,
                "expected_hit_rate": None if expected is None else round(expected, 6),
                "observed_hit_rate": None if observed is None else round(observed, 6),
                "calibration_gap": None if expected is None or observed is None else round(observed - expected, 6),
                "mean_brier": None if brier is None else round(brier, 6),
                "quality": calibration_quality(n=n, expected=expected, observed=observed, brier=brier),
            }
        )
        out.append(row)
    return out


def top_repairs(by_segment: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    repairs = [row for row in by_segment if row.get("quality") == "miscalibrated_repair"]
    repairs.sort(key=lambda row: (-(safe_float(row.get("n")) or 0), -(abs(safe_float(row.get("calibration_gap")) or 0.0))))
    return [dict(row) for row in repairs[:10]]


def build_payload(
    *,
    bucket_probability_json: Path = BUCKET_PROBABILITY_JSON,
    feature_log_jsonl: Path = FEATURE_LOG_JSONL,
    closeout_json: Path = CLOSEOUT_JSON,
    journal_jsonl: Path = JOURNAL_JSONL,
    append_current: bool = True,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    current_payload = read_json(bucket_probability_json)
    current = current_probability_observations(current_payload)
    appended = append_first_snapshots(journal_jsonl, current) if append_current else 0
    scored = scored_rows(journal_jsonl, feature_log_jsonl, closeout_json)
    by_bin = group_summary(scored, ["probability_bin"])
    by_method = group_summary(scored, ["probability_method"])
    by_posture = group_summary(scored, ["bucket_posture"])
    by_icao = group_summary(scored, ["icao"])
    high_conf = [row for row in scored if (safe_float(row.get("probability")) or 0.0) >= 0.30]
    high_conf_misses = [row for row in high_conf if row.get("hit") == 0]
    by_quality = Counter(str(row.get("quality")) for row in by_bin)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "probability_calibration_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "current_observations": len(current),
            "new_snapshots_appended": appended,
            "scored_observations": len(scored),
            "unique_scored_city_days": len({(row.get("icao"), row.get("local_date")) for row in scored}),
            "high_probability_observations": len(high_conf),
            "high_probability_misses": len(high_conf_misses),
            "by_bin_quality": dict(by_quality),
            "top_repair_bins": top_repairs(by_bin),
            "top_repair_methods": top_repairs(by_method),
            "top_repair_postures": top_repairs(by_posture),
            "top_repair_icaos": top_repairs(by_icao),
        },
        "by_probability_bin": by_bin,
        "by_probability_method": by_method,
        "by_bucket_posture": by_posture,
        "by_icao": by_icao,
        "recent_high_probability_misses": [
            {
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "bucket": row.get("bucket"),
                "probability": row.get("probability"),
                "truth_bucket": row.get("truth_bucket"),
                "probability_method": row.get("probability_method"),
                "bucket_posture": row.get("bucket_posture"),
                "heating_path": row.get("heating_path"),
                "weather_trust_verdict": row.get("weather_trust_verdict"),
            }
            for row in sorted(high_conf_misses, key=lambda item: str(item.get("detected_at_utc") or ""), reverse=True)[:20]
        ],
        "source_paths": {
            "bucket_probability_json": str(bucket_probability_json),
            "feature_log_jsonl": str(feature_log_jsonl),
            "closeout_json": str(closeout_json),
            "journal_jsonl": str(journal_jsonl),
        },
    }


def pct(value: Any) -> str:
    parsed = safe_float(value)
    return "—" if parsed is None else f"{parsed * 100:.1f}%"


def fmt(value: Any, digits: int = 4) -> str:
    parsed = safe_float(value)
    return "—" if parsed is None else f"{parsed:.{digits}f}"


def render_table(rows_to_render: Sequence[Mapping[str, Any]], label_field: str) -> list[str]:
    lines = [
        f"| {label_field} | Rows | Expected | Observed | Gap | Brier | Quality |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows_to_render:
        lines.append(
            f"| `{row.get(label_field)}` | {row.get('n')} | {pct(row.get('expected_hit_rate'))} | "
            f"{pct(row.get('observed_hit_rate'))} | {pct(row.get('calibration_gap'))} | "
            f"{fmt(row.get('mean_brier'))} | {row.get('quality')} |"
        )
    return lines


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Probability Calibration Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only bucket probability calibration**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Current observations: **{summary.get('current_observations')}**",
        f"- New snapshots appended: **{summary.get('new_snapshots_appended')}**",
        f"- Scored observations: **{summary.get('scored_observations')}**",
        f"- High-probability misses: **{summary.get('high_probability_misses')}**",
        "",
        "## Probability Bins",
        "",
        *render_table(payload.get("by_probability_bin") or [], "probability_bin"),
        "",
        "## Methods",
        "",
        *render_table(payload.get("by_probability_method") or [], "probability_method"),
        "",
        "## Practical Read",
        "- Expected should roughly match observed. Big gaps mean the core is over/under-confident.",
        "- `miscalibrated_repair` bins are not money blockers by themselves, but they are model-repair targets.",
        "- This board calibrates the weather core; market price is not used to approve trades here.",
    ]
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "segment",
    "segment_value",
    "n",
    "expected_hit_rate",
    "observed_hit_rate",
    "calibration_gap",
    "mean_brier",
    "quality",
]


def tagged_rows(segment: str, rows_to_tag: Sequence[Mapping[str, Any]], value_field: str) -> list[dict[str, Any]]:
    out = []
    for row in rows_to_tag:
        item = dict(row)
        item["segment"] = segment
        item["segment_value"] = item.get(value_field)
        out.append(item)
    return out


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    csv_rows = []
    csv_rows.extend(tagged_rows("probability_bin", payload.get("by_probability_bin") or [], "probability_bin"))
    csv_rows.extend(tagged_rows("probability_method", payload.get("by_probability_method") or [], "probability_method"))
    csv_rows.extend(tagged_rows("bucket_posture", payload.get("by_bucket_posture") or [], "bucket_posture"))
    csv_rows.extend(tagged_rows("icao", payload.get("by_icao") or [], "icao"))
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(csv_rows)


def run_probability_calibration_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_probability_calibration_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
