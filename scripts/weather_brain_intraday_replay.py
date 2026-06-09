#!/usr/bin/env python3
"""Intraday replay for weather-brain decisions.

This board reconstructs the model path from existing journals: when a city/day
first had a primary bucket, runner-up buckets, focus verdict, uncertainty, or a
missing-bucket state. It is read-only and never sends Telegram, changes live
flags, changes risk limits, or places orders.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


DATA_DIR = BASE_DIR / "data"
ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"

DECISION_JOURNAL = DATA_DIR / "weather_brain_decision_journal.jsonl"
PROBABILITY_JOURNAL = DATA_DIR / "bucket_probability_core_journal.jsonl"
TIMING_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_signal_timing_audit.json"
TRUTH_AUDIT_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_intraday_replay.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_intraday_replay.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_intraday_replay.csv"

FOCUS_VERDICTS = {
    "brain_primary_bucket_focus",
    "brain_primary_with_neighbor_watch",
    "brain_bucket_hold_market_catchup",
    "brain_weather_watch",
}
MISSING_VERDICTS = {"brain_missing_bucket", "missing_bucket"}
UNCERTAIN_VERDICTS = {"brain_uncertain", "brain_late_context"}
TRUTH_HITS = {"exact_hit", "runner_up_hit"}
TRUTH_MISSES = {"neighbor_miss", "wrong_bucket"}
REPLAY_P1_STATUSES = {
    "after_fact_learning",
    "late_context_learning",
    "missing_primary_trace",
    "too_early_learning",
    "truth_repair_needed",
}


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


def read_jsonl(path: Path) -> list[Mapping[str, Any]]:
    if not path.exists():
        return []
    out: list[Mapping[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, Mapping):
                    out.append(row)
    except OSError:
        return []
    return out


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


def parse_time(value: Any) -> datetime:
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def sort_key(row: Mapping[str, Any]) -> tuple[datetime, datetime, str]:
    return (
        parse_time(row.get("detected_at_utc")),
        parse_time(row.get("snapshot_hour_utc")),
        str(row.get("snapshot_key") or ""),
    )


def key_for(row: Mapping[str, Any]) -> tuple[str, str]:
    return (str(row.get("icao") or "").strip().upper(), str(row.get("local_date") or "").strip())


def unique_path(values: Iterable[Any]) -> list[Any]:
    out: list[Any] = []
    seen: set[str] = set()
    for value in values:
        if value in (None, "", []):
            continue
        marker = json.dumps(value, sort_keys=True, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
        if marker in seen:
            continue
        seen.add(marker)
        out.append(value)
    return out


def unique_strings(values: Iterable[Any]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = str(value or "").strip().upper()
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
    return out


def runner_buckets(row: Mapping[str, Any]) -> list[int]:
    out: list[int] = []
    for item in row.get("runner_up_buckets") or []:
        if isinstance(item, Mapping):
            bucket = safe_int(item.get("bucket"))
            if bucket is not None:
                out.append(bucket)
    return out


def first_at(items: list[Mapping[str, Any]], predicate: Any) -> Mapping[str, Any] | None:
    for item in items:
        if predicate(item):
            return item
    return None


def first_match(items: list[Mapping[str, Any]], predicate: Any) -> tuple[int, Mapping[str, Any]] | None:
    for index, item in enumerate(items):
        if predicate(item):
            return index, item
    return None


def latest_by_key(items: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for item in items:
        key = key_for(item)
        if not key[0] or not key[1]:
            continue
        if key not in out or sort_key(item) > sort_key(out[key]):
            out[key] = item
    return out


def probability_overlay(rows_in: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    groups: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows_in:
        key = key_for(row)
        if key[0] and key[1]:
            groups[key].append(row)
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for key, items in groups.items():
        items.sort(key=sort_key)
        buckets = unique_path(safe_int(item.get("bucket")) for item in items)
        methods = unique_path(item.get("probability_method") for item in items)
        confidences = unique_path(item.get("core_confidence") for item in items)
        latest = items[-1] if items else {}
        out[key] = {
            "probability_snapshots": len(items),
            "probability_bucket_path": buckets[:12],
            "probability_methods": methods[:8],
            "latest_core_confidence": latest.get("core_confidence"),
            "core_confidence_path": confidences[:8],
        }
    return out


def timing_overlay(path: Path) -> dict[tuple[str, str], Mapping[str, Any]]:
    return latest_by_key(rows(read_json(path)))


def truth_overlay(path: Path) -> dict[tuple[str, str], Mapping[str, Any]]:
    return latest_by_key(rows(read_json(path)))


def minutes_between(start: Any, end: Any) -> float | None:
    start_dt = parse_time(start)
    end_dt = parse_time(end)
    if start_dt == datetime.min.replace(tzinfo=timezone.utc):
        return None
    if end_dt == datetime.min.replace(tzinfo=timezone.utc):
        return None
    delta = (end_dt - start_dt).total_seconds() / 60.0
    if not math.isfinite(delta) or delta < 0:
        return None
    return round(delta, 1)


def replay_status(*, row: Mapping[str, Any], timing: Mapping[str, Any], truth: Mapping[str, Any]) -> tuple[str, str]:
    truth_verdict = str(truth.get("audit_verdict") or "")
    timing_class = str(timing.get("timing_class") or "")
    if truth_verdict in TRUTH_HITS:
        return "truth_usable_hit", "truth confirms primary/runner path; keep collecting replay samples"
    if truth_verdict in TRUTH_MISSES:
        return "truth_repair_needed", "truth disagrees with model path; inspect first focus and runner separation"
    if row.get("first_primary_bucket") is None:
        return "missing_primary_trace", "restore bucket visibility before timing can be trusted"
    if timing_class == "live_window":
        return "live_window_observed", "good timing sample; wait for settled truth"
    if timing_class == "pre_peak_runner_watch":
        return "pre_peak_runner_watch_replay", "runner/neighbor was visible early; keep watch-only until focus or near-peak confirmation"
    if timing_class == "bucket_hold_waiting_near_peak":
        return "bucket_hold_waiting_near_peak_replay", "bucket hold idea is visible but held until near-peak confirmation"
    if timing_class == "after_fact":
        return "after_fact_learning", "model saw it too late for alerting; learn earlier evidence"
    if timing_class == "too_early":
        return "too_early_learning", "model saw a hold idea before peak confirmation; keep gate strict"
    if timing_class == "late_context":
        return "late_context_learning", "keep as weather lesson/context, not alert timing"
    if row.get("first_focus_at_utc"):
        return "pending_truth_replay", "focus exists; wait for settled truth"
    return "observe_only_replay", "no focus yet; continue collecting head evidence"


def head_visibility_answer(*, row: Mapping[str, Any], timing: Mapping[str, Any], truth: Mapping[str, Any]) -> str:
    truth_verdict = str(truth.get("audit_verdict") or "")
    timing_class = str(timing.get("timing_class") or "")
    if row.get("first_primary_bucket") is None:
        return "never_saw_primary"
    if timing_class == "pre_peak_runner_watch":
        return "pre_peak_runner_watch"
    if timing_class == "bucket_hold_waiting_near_peak":
        return "waiting_near_peak_confirmation"
    if timing_class == "after_fact":
        return "explained_after_move"
    if timing_class == "late_context":
        return "late_context_only"
    if timing_class == "too_early":
        return "saw_hold_too_early"
    if truth_verdict in TRUTH_MISSES and row.get("first_focus_at_utc"):
        return "saw_focus_but_wrong_bucket"
    if row.get("first_focus_at_utc"):
        return "saw_focus_before_settle"
    return "saw_bucket_without_focus"


def build_group_row(
    key: tuple[str, str],
    items: list[Mapping[str, Any]],
    *,
    probability: Mapping[str, Any],
    timing: Mapping[str, Any],
    truth: Mapping[str, Any],
) -> dict[str, Any]:
    items.sort(key=sort_key)
    first = items[0]
    latest = items[-1]
    primary_match = first_match(items, lambda item: safe_int(item.get("primary_bucket")) is not None)
    runner_match = first_match(items, lambda item: bool(runner_buckets(item)))
    focus_match = first_match(items, lambda item: str(item.get("brain_verdict") or "") in FOCUS_VERDICTS and safe_int(item.get("primary_bucket")) is not None)
    missing_match = first_match(
        items,
        lambda item: str(item.get("brain_verdict") or "") in MISSING_VERDICTS or safe_int(item.get("primary_bucket")) is None,
    )
    uncertain_match = first_match(items, lambda item: str(item.get("brain_verdict") or "") in UNCERTAIN_VERDICTS)
    primary_first = primary_match[1] if primary_match else None
    runner_first = runner_match[1] if runner_match else None
    focus_first = focus_match[1] if focus_match else None
    missing_first = missing_match[1] if missing_match else None
    uncertain_first = uncertain_match[1] if uncertain_match else None
    first_seen_at = first.get("detected_at_utc") or first.get("snapshot_hour_utc")
    first_primary_at = (primary_first or {}).get("detected_at_utc") if primary_first else None
    first_focus_at = (focus_first or {}).get("detected_at_utc") if focus_first else None
    base = {
        "icao": key[0],
        "local_date": key[1],
        "city": latest.get("city") or first.get("city"),
        "market_unit": latest.get("market_unit") or first.get("market_unit"),
        "snapshots": len(items),
        "first_seen_at_utc": first_seen_at,
        "last_seen_at_utc": latest.get("detected_at_utc") or latest.get("snapshot_hour_utc"),
        "first_primary_bucket": safe_int(primary_first.get("primary_bucket")) if primary_first else None,
        "first_primary_bucket_at_utc": first_primary_at,
        "first_primary_snapshot_index": (primary_match[0] + 1) if primary_match else None,
        "latest_primary_bucket": safe_int(latest.get("primary_bucket")),
        "first_runner_bucket": runner_buckets(runner_first)[0] if runner_first and runner_buckets(runner_first) else None,
        "first_runner_bucket_at_utc": (runner_first or {}).get("detected_at_utc") if runner_first else None,
        "first_runner_snapshot_index": (runner_match[0] + 1) if runner_match else None,
        "latest_runner_buckets": runner_buckets(latest),
        "first_focus_at_utc": first_focus_at,
        "first_focus_snapshot_index": (focus_match[0] + 1) if focus_match else None,
        "first_focus_verdict": (focus_first or {}).get("brain_verdict") if focus_first else None,
        "first_missing_bucket_at_utc": (missing_first or {}).get("detected_at_utc") if missing_first else None,
        "first_uncertain_at_utc": (uncertain_first or {}).get("detected_at_utc") if uncertain_first else None,
        "verdict_path": unique_path(item.get("brain_verdict") for item in items),
        "primary_path": unique_path(safe_int(item.get("primary_bucket")) for item in items),
        "runner_path": unique_path(bucket for item in items for bucket in runner_buckets(item)),
        "heating_path": unique_path(item.get("heating_path") for item in items),
        "source_trust_path": unique_path(item.get("source_trust") for item in items),
        "primary_delay_minutes": minutes_between(first_seen_at, first_primary_at),
        "focus_delay_minutes": minutes_between(first_seen_at, first_focus_at),
        "focus_after_primary_minutes": minutes_between(first_primary_at, first_focus_at),
        "latest_bucket_risk": latest.get("bucket_risk"),
        "latest_confidence": latest.get("confidence"),
        "latest_timing_class": timing.get("timing_class"),
        "latest_timing_severity": timing.get("severity"),
        "latest_timing_next_action": timing.get("next_action"),
        "late_detection_reason": timing.get("late_detection_reason"),
        "expected_early_signal": timing.get("expected_early_signal"),
        "truth_status": truth.get("truth_status"),
        "truth_bucket": safe_int(truth.get("truth_bucket")),
        "truth_audit_verdict": truth.get("audit_verdict"),
        "bucket_error": safe_int(truth.get("bucket_error")),
        "read_only": True,
        "model_quality_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
    }
    base.update(probability)
    status, next_action = replay_status(row=base, timing=timing, truth=truth)
    base["replay_status"] = status
    base["replay_priority"] = "P1" if status in REPLAY_P1_STATUSES else "clean"
    base["head_visibility_answer"] = head_visibility_answer(row=base, timing=timing, truth=truth)
    base["next_replay_action"] = next_action
    return base


def build_payload(
    *,
    decision_journal: Path = DECISION_JOURNAL,
    probability_journal: Path = PROBABILITY_JOURNAL,
    timing_audit_json: Path = TIMING_AUDIT_JSON,
    truth_audit_json: Path = TRUTH_AUDIT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    decisions = read_jsonl(decision_journal)
    probability = probability_overlay(read_jsonl(probability_journal))
    timing = timing_overlay(timing_audit_json)
    truth = truth_overlay(truth_audit_json)
    groups: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in decisions:
        key = key_for(row)
        if key[0] and key[1]:
            groups[key].append(row)

    out_rows = [
        build_group_row(
            key,
            items,
            probability=probability.get(key, {}),
            timing=timing.get(key, {}),
            truth=truth.get(key, {}),
        )
        for key, items in groups.items()
    ]
    out_rows.sort(key=lambda row: (str(row.get("replay_status")), str(row.get("icao")), str(row.get("local_date"))))
    by_status = Counter(str(row.get("replay_status")) for row in out_rows)
    by_priority = Counter(str(row.get("replay_priority")) for row in out_rows)
    by_visibility = Counter(str(row.get("head_visibility_answer")) for row in out_rows)
    by_timing = Counter(str(row.get("latest_timing_class") or "no_timing_overlay") for row in out_rows)
    by_truth = Counter(str(row.get("truth_audit_verdict") or "no_truth_overlay") for row in out_rows)
    summary = {
        "series": len(out_rows),
        "decision_snapshots": len(decisions),
        "probability_snapshots": sum(int(row.get("probability_snapshots") or 0) for row in out_rows),
        "by_replay_status": dict(by_status),
        "by_replay_priority": dict(by_priority),
        "by_head_visibility_answer": dict(by_visibility),
        "by_timing_class": dict(by_timing),
        "by_truth_audit_verdict": dict(by_truth),
        "active_p0": 0,
        "active_p1": by_priority.get("P1", 0),
        "live_window_icaos": unique_strings(row["icao"] for row in out_rows if row.get("replay_status") == "live_window_observed"),
        "pre_peak_runner_watch_icaos": unique_strings(row["icao"] for row in out_rows if row.get("replay_status") == "pre_peak_runner_watch_replay"),
        "bucket_hold_waiting_near_peak_icaos": unique_strings(row["icao"] for row in out_rows if row.get("replay_status") == "bucket_hold_waiting_near_peak_replay"),
        "after_fact_icaos": unique_strings(row["icao"] for row in out_rows if row.get("replay_status") == "after_fact_learning"),
        "explained_after_move_icaos": unique_strings(row["icao"] for row in out_rows if row.get("head_visibility_answer") == "explained_after_move"),
        "saw_focus_early_icaos": unique_strings(row["icao"] for row in out_rows if row.get("head_visibility_answer") == "saw_focus_before_settle"),
        "bucket_without_focus_icaos": unique_strings(row["icao"] for row in out_rows if row.get("head_visibility_answer") == "saw_bucket_without_focus"),
        "late_context_only_icaos": unique_strings(row["icao"] for row in out_rows if row.get("head_visibility_answer") == "late_context_only"),
        "too_early_icaos": unique_strings(row["icao"] for row in out_rows if row.get("replay_status") == "too_early_learning"),
        "missing_primary_icaos": unique_strings(row["icao"] for row in out_rows if row.get("replay_status") == "missing_primary_trace"),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_intraday_replay",
        "read_only": True,
        "model_quality_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summary,
        "rows": out_rows,
        "source_paths": {
            "decision_journal": str(decision_journal),
            "probability_journal": str(probability_journal),
            "timing_audit_json": str(timing_audit_json),
            "truth_audit_json": str(truth_audit_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Intraday Replay",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **weather-brain replay QA**. No Telegram sends, no live flags, no risk-limit changes, no orders.",
        "",
        f"- Series: **{summary.get('series')}**",
        f"- Decision snapshots: **{summary.get('decision_snapshots')}**",
        f"- Active P0: **{summary.get('active_p0')}**",
        f"- Active P1: **{summary.get('active_p1')}**",
        f"- Replay statuses: `{summary.get('by_replay_status')}`",
        f"- Head visibility answers: `{summary.get('by_head_visibility_answer')}`",
        f"- Timing overlay: `{summary.get('by_timing_class')}`",
        "",
        "| Status | Head answer | ICAO | City | Date | First primary | Focus at | Timing | Truth | Next action |",
        "|---|---|---:|---|---:|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {status} | {answer} | `{icao}` | {city} | {date} | {primary} | {focus} | {timing} | {truth} | {action} |".format(
                status=row.get("replay_status"),
                answer=row.get("head_visibility_answer"),
                icao=row.get("icao"),
                city=row.get("city"),
                date=row.get("local_date"),
                primary=row.get("first_primary_bucket"),
                focus=row.get("first_focus_at_utc"),
                timing=row.get("latest_timing_class"),
                truth=row.get("truth_audit_verdict"),
                action=row.get("next_replay_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "replay_status",
    "replay_priority",
    "head_visibility_answer",
    "icao",
    "city",
    "local_date",
    "market_unit",
    "snapshots",
    "first_seen_at_utc",
    "last_seen_at_utc",
    "first_primary_bucket",
    "first_primary_bucket_at_utc",
    "first_primary_snapshot_index",
    "latest_primary_bucket",
    "first_runner_bucket",
    "first_runner_bucket_at_utc",
    "first_runner_snapshot_index",
    "latest_runner_buckets",
    "first_focus_at_utc",
    "first_focus_snapshot_index",
    "first_focus_verdict",
    "verdict_path",
    "primary_path",
    "runner_path",
    "heating_path",
    "primary_delay_minutes",
    "focus_delay_minutes",
    "focus_after_primary_minutes",
    "latest_timing_class",
    "late_detection_reason",
    "expected_early_signal",
    "truth_audit_verdict",
    "truth_bucket",
    "bucket_error",
    "next_replay_action",
]


def compact(value: Any) -> Any:
    if isinstance(value, list):
        return ";".join(str(item) for item in value)
    return value


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow({field: compact(row.get(field)) for field in CSV_FIELDS})


def run_weather_brain_intraday_replay() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_intraday_replay()
    print(f"weather_brain_intraday_replay {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
