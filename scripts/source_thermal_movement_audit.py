#!/usr/bin/env python3
from __future__ import annotations

"""Audit whether source quality and temperature movement can produce decisions.

This is read-only. It exists to catch the exact class of misses seen in Asia:
the station prints or approaches the true bucket, but the trading layer keeps
looking at an old/far bucket or has no usable market topology for the bucket
that now matters.
"""

import argparse
import csv
import json
import math
import os
import re
import sys
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from core.project_thermal_core import (  # noqa: E402
    build_thermal_core_snapshot_from_rows,
    infer_market_unit,
    market_bucket_for_c,
    parse_utc,
    safe_float,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
FEATURE_LOG_JSONL = data_file("dry_run_feature_log.jsonl")
DEFAULT_FEATURE_TAIL_ROWS = int(os.environ.get("POLYMETEO_SOURCE_THERMAL_FEATURE_TAIL_ROWS", "250000"))
DEFAULT_FEATURE_TAIL_BYTES = int(os.environ.get("POLYMETEO_SOURCE_THERMAL_FEATURE_TAIL_BYTES", str(64 * 1024 * 1024)))
DAY_STATE_JSON = data_file("day_state.json")
TOPOLOGY_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
QUOTE_ENRICHER_JSON = ANALYSIS_DIR / "thermal_core_quote_enricher.json"
SOURCE_BACKFILL_JSON = ANALYSIS_DIR / "source_passport_backfill.json"
OUT_JSON = ANALYSIS_DIR / "source_thermal_movement_audit.json"
OUT_CSV = ANALYSIS_DIR / "source_thermal_movement_audit.csv"
OUT_MD = ANALYSIS_DIR / "source_thermal_movement_audit.md"
LEGACY_SUPPORT_ICAOS = {
    # Current Paris high-temperature runtime resolves on LFPB. LFPG/CDG is kept
    # as support history elsewhere and should not appear as a missing live city
    # in this current-day scan audit.
    "LFPG": "LFPB",
}
HARD_SOURCE_CONFLICT_FLAGS = {
    "source_conflict",
    "source_divergence",
    "wu_metar_divergence",
    "pws_metar_divergence",
    "temperature_delta_gt_1c",
    "settlement_source_conflict",
}
FORECAST_CONFLICT_FLAGS = {
    "taf_conflict",
    "nowcast_conflict",
    "forecast_above_daymax_after_peak",
}

CSV_FIELDS = [
    "icao",
    "city",
    "local_date",
    "source_grade",
    "source_flags",
    "topology_status",
    "thermal_points",
    "current_c",
    "day_max_c",
    "actual_bucket",
    "current_bucket",
    "peak_local",
    "warm30_c_h",
    "warm60_c_h",
    "warm120_c_h",
    "expected_remaining_gain_c",
    "stall_h",
    "day_state",
    "temperature_phase",
    "trading_bias",
    "scanned_strikes",
    "actual_bucket_scanned",
    "actual_yes_latest",
    "upper_yes_max",
    "movement_status",
    "opportunity_class",
    "issues",
    "next_action",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def _tail_text(path: Path, *, max_bytes: int) -> str:
    if max_bytes <= 0:
        return path.read_text(encoding="utf-8", errors="ignore")
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        start = max(0, size - max_bytes)
        handle.seek(start)
        data = handle.read()
    text = data.decode("utf-8", errors="ignore")
    if start > 0:
        _head, _sep, text = text.partition("\n")
    return text


def read_jsonl(path: Path, *, max_rows: int | None = None, max_bytes: int | None = None) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] | deque[dict[str, Any]]
    rows = deque(maxlen=max_rows) if max_rows and max_rows > 0 else []
    try:
        if max_bytes is not None:
            lines = _tail_text(path, max_bytes=max_bytes).splitlines()
        else:
            lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return list(rows)
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return list(rows)


def _date_from_day_state(day_state: Mapping[str, Any]) -> str:
    counts: Counter[str] = Counter()
    for city in day_state.values():
        if isinstance(city, Mapping) and city.get("date"):
            counts[str(city["date"])] += 1
    if counts:
        return counts.most_common(1)[0][0]
    return datetime.now(timezone.utc).date().isoformat()


def _city_name_from_rows(rows: Sequence[Mapping[str, Any]], fallback: str) -> str:
    for row in reversed(rows):
        city = str(row.get("city") or "").strip()
        if city:
            return city
    return fallback


def _feature_index(rows: Iterable[Mapping[str, Any]], local_date: str) -> dict[str, list[Mapping[str, Any]]]:
    by_icao: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        if str(row.get("target_local_date") or "") != local_date:
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            by_icao[icao].append(row)
    return by_icao


def _feature_index_by_date(rows: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str], list[Mapping[str, Any]]]:
    by_key: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        local_date = str(row.get("target_local_date") or "").strip()
        icao = str(row.get("icao") or "").strip().upper()
        if local_date and icao:
            by_key[(local_date, icao)].append(row)
    return by_key


def _quote_enricher_rows(payload: Mapping[str, Any], local_date: str) -> list[dict[str, Any]]:
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    output: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("local_date") or "") != local_date:
            continue
        icao = str(row.get("icao") or "").strip().upper()
        strike = safe_float(row.get("bucket_c"))
        yes = safe_float(row.get("fresh_yes_price") or row.get("yes_probability"))
        if not icao or strike is None or yes is None:
            continue
        if yes > 1.0:
            yes /= 100.0
        if not (0.0 <= yes <= 1.0):
            continue
        output.append(
            {
                "icao": icao,
                "city": row.get("city"),
                "target_local_date": local_date,
                "timestamp_utc": row.get("quote_updated_at_utc")
                or row.get("source_timestamp_utc")
                or row.get("generated_at_utc"),
                "strike_c": strike,
                "market_prob": yes,
                "contract_label": row.get("bucket_label"),
                "source": "thermal_core_quote_enricher",
            }
        )
    return output


def _market_bucket_values_from_label(label: str) -> list[int]:
    range_match = re.search(r"(-?\d+(?:\.\d+)?)\s*(?:-|–|—|to)\s*(-?\d+(?:\.\d+)?)", label, flags=re.IGNORECASE)
    if range_match:
        lo, hi = sorted((int(round(float(range_match.group(1)))), int(round(float(range_match.group(2))))))
        return list(range(lo, hi + 1))
    numbers = [int(round(float(item))) for item in re.findall(r"-?\d+(?:\.\d+)?", label)]
    if not numbers:
        return []
    return [numbers[0]]


def _topology_quote_rows(payload: Mapping[str, Any], local_date: str) -> list[dict[str, Any]]:
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    output: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("local_date") or "") != local_date:
            continue
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        child_markets = row.get("child_markets") if isinstance(row.get("child_markets"), list) else []
        for child in child_markets:
            if not isinstance(child, Mapping):
                continue
            # Prefer the raw Polymarket title because Fahrenheit markets often
            # expose compact UI labels such as "66" for a full "66-67°F" range.
            label = str(child.get("raw_title") or child.get("label") or "").strip()
            values = _market_bucket_values_from_label(label)
            yes = safe_float(child.get("yes_price"))
            if not label or not values or yes is None or not (0.0 <= yes <= 1.0):
                continue
            output.append(
                {
                    "icao": icao,
                    "city": row.get("city"),
                    "target_local_date": local_date,
                    "timestamp_utc": row.get("generated_at_utc"),
                    "strike_c": values[0],
                    "market_bucket_values": values,
                    "market_prob": yes,
                    "contract_label": label,
                    "source": "polymarket_topology_child_market",
                }
            )
    return output


def _topology_index(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    output: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if icao and local_date:
            output[(local_date, icao)] = row
    return output


def _active_market_icaos(source_backfill_json: Path) -> set[str]:
    payload = read_json(source_backfill_json, {})
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    active = {
        str(row.get("icao") or "").strip().upper()
        for row in rows
        if isinstance(row, Mapping) and row.get("icao") and row.get("polymarket_city") is not False
    }
    return {icao for icao in active if icao}


def _yes_probability(row: Mapping[str, Any]) -> float | None:
    value = safe_float(row.get("market_prob") or row.get("yes_probability") or row.get("price"))
    if value is not None and value > 1.0:
        value /= 100.0
    if value is None or not (0.0 <= value <= 1.0):
        return None
    return value


def _strike_values(row: Mapping[str, Any]) -> list[int]:
    values = row.get("market_bucket_values")
    if isinstance(values, list):
        output: list[int] = []
        for item in values:
            parsed = safe_float(item)
            if parsed is not None:
                output.append(int(round(parsed)))
        if output:
            return sorted(set(output))
    value = safe_float(row.get("strike_c") or row.get("bucket_c"))
    if value is None:
        return []
    return [int(round(value))]


def _contract_label(row: Mapping[str, Any]) -> str:
    return str(row.get("contract_label") or row.get("market_bucket") or "").strip()


def _contract_contains_bucket(row: Mapping[str, Any], bucket: int | None) -> bool:
    if bucket is None:
        return False
    values = _strike_values(row)
    if bucket in values:
        return True
    label = _contract_label(row)
    if not values or not label:
        return False
    threshold = values[0]
    if "≥" in label or ">=" in label or "or higher" in label.lower():
        return bucket >= threshold
    if "≤" in label or "<=" in label or "or lower" in label.lower() or "or below" in label.lower():
        return bucket <= threshold
    return False


def _contract_is_strictly_above_bucket(row: Mapping[str, Any], bucket: int | None) -> bool:
    if bucket is None or _contract_contains_bucket(row, bucket):
        return False
    values = _strike_values(row)
    return bool(values) and min(values) > bucket


def _strike(row: Mapping[str, Any]) -> int | None:
    values = _strike_values(row)
    return values[0] if values else None


def _latest_row(rows: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    def key(row: Mapping[str, Any]) -> str:
        return str(row.get("timestamp_utc") or row.get("generated_at_utc") or "")

    return sorted(rows, key=key)[-1] if rows else {}


def _latest_yes_for_strike(rows: Sequence[Mapping[str, Any]], strike: int) -> float | None:
    matched = [row for row in rows if _contract_contains_bucket(row, strike) and _yes_probability(row) is not None]
    if not matched:
        return None
    return _yes_probability(_latest_row(matched))


def _best_yes_for_upper(
    rows: Sequence[Mapping[str, Any]],
    actual_bucket: int | None,
) -> tuple[int | None, float | None, Mapping[str, Any]]:
    if actual_bucket is None:
        return None, None, {}
    candidates: list[tuple[float, str, int, Mapping[str, Any]]] = []
    for row in rows:
        yes = _yes_probability(row)
        values = _strike_values(row)
        if yes is None or not values or not _contract_is_strictly_above_bucket(row, actual_bucket):
            continue
        timestamp = str(row.get("timestamp_utc") or row.get("generated_at_utc") or "")
        candidates.append((yes, timestamp, min(values), row))
    if not candidates:
        return None, None, {}
    yes, _timestamp, bucket, row = sorted(candidates, key=lambda item: (item[0], item[1]))[-1]
    return bucket, yes, row


def _max_yes_for_upper(rows: Sequence[Mapping[str, Any]], actual_bucket: int | None) -> float | None:
    return _best_yes_for_upper(rows, actual_bucket)[1]


def _format_float(value: Any, digits: int = 3) -> Any:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return round(parsed, digits)


def _source_info(city_state: Mapping[str, Any]) -> tuple[str, list[str], dict[str, Any]]:
    qc = city_state.get("last_source_qc_info") if isinstance(city_state.get("last_source_qc_info"), Mapping) else {}
    grade = str(qc.get("source_quality_grade") or qc.get("quality_grade") or qc.get("quality") or "unknown")
    flags: list[str] = []
    for field in ("source_conflict_flags", "stale_flags", "parse_flags"):
        value = qc.get(field)
        if isinstance(value, list):
            flags.extend(str(item) for item in value)
        elif value:
            flags.append(str(value))
    return grade, flags, dict(qc)


def _movement_status(snapshot: Mapping[str, Any], city_state: Mapping[str, Any]) -> str:
    day_info = city_state.get("last_day_state_info") if isinstance(city_state.get("last_day_state_info"), Mapping) else {}
    thermal_class = str(snapshot.get("thermal_core_class") or "")
    state = str(day_info.get("state") or "")
    phase = str(day_info.get("temperature_phase") or "")
    if "post_peak_stall" in thermal_class or state == "STALLING" or phase == "past_peak":
        return "post_peak_or_stalling"
    if "fast_warm" in thermal_class:
        return "fast_warm"
    if "slow_warm" in thermal_class:
        return "slow_warm"
    if "insufficient_thermal_trace" in thermal_class:
        return "insufficient_trace"
    return "normal"


def _opportunity_and_issues(
    *,
    rows: Sequence[Mapping[str, Any]],
    actual_bucket: int | None,
    current_bucket: int | None,
    movement_status: str,
    topology_status: str,
    source_grade: str,
    source_flags: Sequence[str],
    warm30_c_h: float | None = None,
    warm60_c_h: float | None = None,
    expected_remaining_gain_c: float | None = None,
) -> tuple[str, list[str], str]:
    issues: list[str] = []
    if not rows:
        issues.append("no_feature_rows")
    # The topology watchdog is an external discovery layer and can fail because
    # of a transient network problem. If the dry-run feature rows already carry
    # quote/child-market coverage, scan coverage is available for this audit.
    if topology_status in {"vanished_or_404", "fetch_failed"} and not rows:
        issues.append("market_topology_unavailable")
    if str(source_grade).upper() in {"D", "F", "UNKNOWN"}:
        issues.append("weak_source_grade")
    normalized_flags = {str(flag) for flag in source_flags}
    if normalized_flags & HARD_SOURCE_CONFLICT_FLAGS:
        issues.append("source_conflict")
    if normalized_flags & FORECAST_CONFLICT_FLAGS:
        issues.append("forecast_conflict")
    if actual_bucket is None:
        issues.append("missing_actual_bucket")
        return "no_actual_bucket", issues, "restore_temperature_trace_before_trade_logic"

    strikes = {strike for row in rows for strike in _strike_values(row)}
    actual_seen = any(_contract_contains_bucket(row, actual_bucket) for row in rows)
    actual_yes = _latest_yes_for_strike(rows, actual_bucket)
    upper_yes = _max_yes_for_upper(rows, actual_bucket)

    if not actual_seen:
        issues.append("actual_bucket_not_scanned")
        if movement_status == "post_peak_or_stalling":
            return "missing_confirmed_bucket_quote_scan", issues, "scan_actual_bucket_and_nearest_upper_children"
        return "missing_actual_bucket_quote_scan", issues, "scan_actual_bucket_children"

    recent_stall = warm30_c_h is not None and warm30_c_h <= 0.8
    hourly_stall = warm60_c_h is not None and warm60_c_h <= 1.1
    little_model_room = expected_remaining_gain_c is not None and expected_remaining_gain_c <= 1.2
    pre_peak_stall_setup = (
        movement_status == "slow_warm"
        or (movement_status in {"normal", "fast_warm"} and recent_stall and hourly_stall)
        or (movement_status in {"normal", "slow_warm"} and recent_stall and little_model_room)
        or (movement_status in {"normal", "slow_warm"} and hourly_stall and little_model_room)
    )
    pre_peak_watch_setup = (
        movement_status != "post_peak_or_stalling"
        and upper_yes is not None
        and upper_yes >= 0.18
        and (recent_stall or hourly_stall or little_model_room)
    )
    if movement_status != "post_peak_or_stalling" and pre_peak_stall_setup and upper_yes is not None and upper_yes >= 0.18:
        return "pre_peak_stall_upper_NO_candidate", issues, "operator_review_pre_peak_upper_no_before_reprice"
    if pre_peak_watch_setup:
        return "pre_peak_stall_upper_NO_watch", issues, "collect_pre_peak_upper_no_watch_snapshots"
    if movement_status == "post_peak_or_stalling" and actual_yes is not None and actual_yes <= 0.80:
        return "confirmed_bucket_lag_candidate", issues, "operator_review_yes_current_bucket"
    if movement_status == "post_peak_or_stalling" and upper_yes is not None and upper_yes >= 0.30:
        return "post_peak_upper_NO_candidate", issues, "operator_review_no_upper_bucket"
    if movement_status == "post_peak_or_stalling" and actual_yes is not None and actual_yes > 0.80:
        return "confirmed_bucket_seen_late", issues, "record_late_market_repricing_lesson"
    if current_bucket is not None and actual_bucket > current_bucket:
        return "warming_bucket_watch", issues, "watch_for_touch_or_confirmed_bucket_lag"
    return "no_clear_trade_edge", issues, "keep_collecting"


def build_payload(
    *,
    local_date: str | None = None,
    feature_log_jsonl: Path = FEATURE_LOG_JSONL,
    day_state_json: Path = DAY_STATE_JSON,
    topology_json: Path = TOPOLOGY_JSON,
    quote_enricher_json: Path = QUOTE_ENRICHER_JSON,
    source_backfill_json: Path = SOURCE_BACKFILL_JSON,
) -> dict[str, Any]:
    day_state = read_json(day_state_json, {})
    if not isinstance(day_state, Mapping):
        day_state = {}
    target_date = local_date or _date_from_day_state(day_state)
    feature_tail_rows = None if local_date else DEFAULT_FEATURE_TAIL_ROWS
    feature_tail_bytes = None if local_date else DEFAULT_FEATURE_TAIL_BYTES
    feature_rows = read_jsonl(feature_log_jsonl, max_rows=feature_tail_rows, max_bytes=feature_tail_bytes)
    by_date_icao = _feature_index_by_date(feature_rows)
    quote_payload = read_json(quote_enricher_json, {})
    topology_payload = read_json(topology_json, {})
    active_icaos = _active_market_icaos(source_backfill_json)
    topology_by_date_icao = _topology_index(topology_payload)
    for legacy_icao, canonical_icao in LEGACY_SUPPORT_ICAOS.items():
        if canonical_icao in day_state:
            for key in list(by_date_icao):
                if key[1] == legacy_icao:
                    by_date_icao.pop(key, None)
    feature_icaos_for_target = {icao for (date, icao) in by_date_icao if date == target_date}
    all_icaos = sorted(set(day_state) | feature_icaos_for_target)
    if active_icaos:
        all_icaos = [icao for icao in all_icaos if icao in active_icaos]
    rows: list[dict[str, Any]] = []
    for icao in all_icaos:
        city_state = day_state.get(icao) if isinstance(day_state.get(icao), Mapping) else {}
        city_local_date = str(city_state.get("date") or target_date)
        city_rows = list(by_date_icao.get((city_local_date, icao), []))
        city_rows.extend(row for row in _quote_enricher_rows(quote_payload, city_local_date) if row.get("icao") == icao)
        city_rows.extend(row for row in _topology_quote_rows(topology_payload, city_local_date) if row.get("icao") == icao)
        snapshot = build_thermal_core_snapshot_from_rows(
            icao=icao,
            local_date=city_local_date,
            rows=city_rows,
            day_state_json=day_state_json,
        )
        latest = _latest_row(city_rows)
        unit = infer_market_unit(icao, latest.get("strike_c") or latest.get("bucket_c"))
        actual_bucket = market_bucket_for_c(safe_float(snapshot.get("thermal_core_day_max_c")), unit)
        current_bucket = market_bucket_for_c(safe_float(snapshot.get("thermal_core_current_c")), unit)
        source_grade, source_flags, qc = _source_info(city_state)
        topology_row = topology_by_date_icao.get((city_local_date, icao), {})
        topology_status = str(topology_row.get("topology_status") or "unknown")
        movement_status = _movement_status(snapshot, city_state)
        warm30 = safe_float(snapshot.get("thermal_core_warm_rate_30m_c_h"))
        warm60 = safe_float(snapshot.get("thermal_core_warm_rate_60m_c_h"))
        warm120 = safe_float(snapshot.get("thermal_core_warm_rate_120m_c_h"))
        expected_remaining_gain = safe_float(snapshot.get("thermal_core_expected_remaining_gain_c"))
        opportunity, issues, next_action = _opportunity_and_issues(
            rows=city_rows,
            actual_bucket=actual_bucket,
            current_bucket=current_bucket,
            movement_status=movement_status,
            topology_status=topology_status,
            source_grade=source_grade,
            source_flags=source_flags,
            warm30_c_h=warm30,
            warm60_c_h=warm60,
            expected_remaining_gain_c=expected_remaining_gain,
        )
        day_info = city_state.get("last_day_state_info") if isinstance(city_state.get("last_day_state_info"), Mapping) else {}
        strikes = sorted({strike for row in city_rows for strike in _strike_values(row)})
        actual_yes = _latest_yes_for_strike(city_rows, actual_bucket) if actual_bucket is not None else None
        upper_yes_bucket, upper_yes, upper_yes_row = _best_yes_for_upper(city_rows, actual_bucket)
        row = {
            "icao": icao,
            "city": _city_name_from_rows(city_rows, icao),
            "local_date": city_local_date,
            "source_grade": source_grade,
            "source_flags": source_flags,
            "source_freshness_score": qc.get("freshness_score"),
            "source_consistency_score": qc.get("source_consistency_score"),
            "metar_age_min": qc.get("metar_age_min"),
            "wu_age_min": qc.get("wu_age_min"),
            "topology_status": topology_status,
            "topology_issues": topology_row.get("issues") if isinstance(topology_row, Mapping) else [],
            "thermal_points": snapshot.get("thermal_core_points"),
            "current_c": snapshot.get("thermal_core_current_c"),
            "day_max_c": snapshot.get("thermal_core_day_max_c"),
            "actual_bucket": actual_bucket,
            "current_bucket": current_bucket,
            "peak_local": snapshot.get("thermal_core_peak_local"),
            "warm30_c_h": warm30,
            "warm60_c_h": warm60,
            "warm120_c_h": warm120,
            "expected_remaining_gain_c": expected_remaining_gain,
            "stall_h": snapshot.get("thermal_core_post_peak_stall_h"),
            "thermal_class": snapshot.get("thermal_core_class"),
            "day_state": day_info.get("state"),
            "temperature_phase": day_info.get("temperature_phase"),
            "trading_bias": day_info.get("trading_bias"),
            "scanned_strikes": strikes,
            "actual_bucket_scanned": any(_contract_contains_bucket(row, actual_bucket) for row in city_rows)
            if actual_bucket is not None
            else False,
            "actual_yes_latest": _format_float(actual_yes),
            "upper_yes_max": _format_float(upper_yes),
            "upper_yes_bucket": upper_yes_bucket,
            "upper_yes_source_timestamp_utc": upper_yes_row.get("timestamp_utc")
            or upper_yes_row.get("generated_at_utc"),
            "upper_yes_source": upper_yes_row.get("source"),
            "movement_status": movement_status,
            "opportunity_class": opportunity,
            "issues": issues,
            "next_action": next_action,
        }
        rows.append(row)

    issue_counts = Counter(issue for row in rows for issue in row["issues"])
    opportunity_counts = Counter(str(row["opportunity_class"]) for row in rows)
    movement_counts = Counter(str(row["movement_status"]) for row in rows)
    summary = {
        "local_date": target_date,
        "city_count": len(rows),
        "issue_counts": dict(sorted(issue_counts.items())),
        "opportunity_counts": dict(sorted(opportunity_counts.items())),
        "movement_counts": dict(sorted(movement_counts.items())),
        "market_topology_unavailable": issue_counts.get("market_topology_unavailable", 0),
        "missing_confirmed_bucket_quote_scan": opportunity_counts.get("missing_confirmed_bucket_quote_scan", 0),
        "confirmed_bucket_lag_candidates": opportunity_counts.get("confirmed_bucket_lag_candidate", 0),
        "post_peak_upper_no_candidates": opportunity_counts.get("post_peak_upper_NO_candidate", 0),
        "pre_peak_stall_upper_no_candidates": opportunity_counts.get("pre_peak_stall_upper_NO_candidate", 0),
        "pre_peak_stall_upper_no_watch": opportunity_counts.get("pre_peak_stall_upper_NO_watch", 0),
    }
    return {
        "generated_at_utc": now_utc(),
        "mode": "read_only_source_thermal_movement_audit",
        "schema_version": 1,
        "source_paths": {
            "feature_log": str(feature_log_jsonl),
            "feature_log_tail_rows": feature_tail_rows,
            "feature_log_tail_bytes": feature_tail_bytes,
            "day_state": str(day_state_json),
            "topology": str(topology_json),
            "quote_enricher": str(quote_enricher_json),
            "source_passport_backfill": str(source_backfill_json),
        },
        "summary": summary,
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    lines = [
        "# Source Thermal Movement Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        f"Local date: `{summary.get('local_date')}`",
        "",
        "Read-only audit: source quality, temperature movement, scanned buckets, and missed thermal opportunities.",
        "",
        "## Summary",
        "",
        f"- Cities: **{summary.get('city_count')}**",
        f"- Topology unavailable: **{summary.get('market_topology_unavailable')}**",
        f"- Missing confirmed-bucket quote scans: **{summary.get('missing_confirmed_bucket_quote_scan')}**",
        f"- Confirmed-bucket lag candidates: **{summary.get('confirmed_bucket_lag_candidates')}**",
        f"- Post-peak upper-NO candidates: **{summary.get('post_peak_upper_no_candidates')}**",
        f"- Pre-peak stall upper-NO candidates: **{summary.get('pre_peak_stall_upper_no_candidates')}**",
        "",
        "## City Rows",
        "",
        "| City | Source | Move | Max | Scanned | Opportunity | Issues | Next action |",
        "|---|---|---|---:|---|---|---|---|",
    ]
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        scanned = ",".join(str(x) for x in row.get("scanned_strikes") or [])
        issues = ",".join(str(x) for x in row.get("issues") or [])
        lines.append(
            "| {city} `{icao}` | {grade} | {move} | {maxv}→{bucket} | {scanned} | `{opp}` | {issues} | {next_action} |".format(
                city=row.get("city") or "",
                icao=row.get("icao") or "",
                grade=row.get("source_grade") or "",
                move=row.get("movement_status") or "",
                maxv=row.get("day_max_c") if row.get("day_max_c") is not None else "n/a",
                bucket=row.get("actual_bucket") if row.get("actual_bucket") is not None else "n/a",
                scanned=scanned or "none",
                opp=row.get("opportunity_class") or "",
                issues=issues or "none",
                next_action=row.get("next_action") or "",
            )
        )
    return "\n".join(lines).rstrip() + "\n"


def write_outputs(payload: Mapping[str, Any], *, output_json: Path, output_csv: Path, output_md: Path) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = {field: row.get(field) for field in CSV_FIELDS}
            flat["source_flags"] = "|".join(str(x) for x in (row.get("source_flags") or []))
            flat["scanned_strikes"] = "|".join(str(x) for x in (row.get("scanned_strikes") or []))
            flat["issues"] = "|".join(str(x) for x in (row.get("issues") or []))
            writer.writerow(flat)
    output_md.write_text(render_markdown(payload), encoding="utf-8")


def run_audit(
    *,
    local_date: str | None = None,
    feature_log_jsonl: Path = FEATURE_LOG_JSONL,
    day_state_json: Path = DAY_STATE_JSON,
    topology_json: Path = TOPOLOGY_JSON,
    quote_enricher_json: Path = QUOTE_ENRICHER_JSON,
    source_backfill_json: Path = SOURCE_BACKFILL_JSON,
    output_json: Path = OUT_JSON,
    output_csv: Path = OUT_CSV,
    output_md: Path = OUT_MD,
) -> dict[str, Any]:
    payload = build_payload(
        local_date=local_date,
        feature_log_jsonl=feature_log_jsonl,
        day_state_json=day_state_json,
        topology_json=topology_json,
        quote_enricher_json=quote_enricher_json,
        source_backfill_json=source_backfill_json,
    )
    write_outputs(payload, output_json=output_json, output_csv=output_csv, output_md=output_md)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit source quality and thermal movement coverage.")
    parser.add_argument("--date", dest="local_date", default=None, help="Market local date to audit, YYYY-MM-DD.")
    args = parser.parse_args()
    payload = run_audit(local_date=args.local_date)
    summary = payload.get("summary") or {}
    print(
        "source_thermal_movement_audit "
        f"date={summary.get('local_date')} "
        f"cities={summary.get('city_count')} "
        f"topology_unavailable={summary.get('market_topology_unavailable')} "
        f"missing_confirmed_bucket_scans={summary.get('missing_confirmed_bucket_quote_scan')} "
        f"confirmed_lag={summary.get('confirmed_bucket_lag_candidates')} "
        f"upper_no={summary.get('post_peak_upper_no_candidates')} "
        f"pre_peak_no={summary.get('pre_peak_stall_upper_no_candidates')} "
        f"report={OUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
