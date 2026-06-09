#!/usr/bin/env python3
"""Accumulated statistics for the updated weather brain model.

This board records compact read-only snapshots of the updated model stack:
weather brain decisions, city profiles, gap repair, truth audit, settled-truth
monitor, and strategy alignment gates. It does not read or change live state,
risk limits, orders, or execution journals.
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
BRAIN_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
PROFILE_JSON = ANALYSIS_DIR / "weather_brain_city_profile_board.json"
GAP_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
TRUTH_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"
MONITOR_JSON = ANALYSIS_DIR / "weather_brain_settled_truth_monitor.json"
STRATEGY_ALIGNMENT_JSON = ANALYSIS_DIR / "weather_brain_strategy_alignment_board.json"
PRE_FLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
INTRADAY_REPLAY_JSON = ANALYSIS_DIR / "weather_brain_intraday_replay.json"

STATS_JSONL = data_file("weather_brain_model_statistics_snapshots.jsonl")
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_model_statistics_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_model_statistics_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_model_statistics_board.csv"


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


def snapshot_key(snapshot: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(snapshot.get("brain_generated_at_utc") or ""),
            str(snapshot.get("gap_generated_at_utc") or ""),
            str(snapshot.get("truth_generated_at_utc") or ""),
            str(snapshot.get("strategy_alignment_generated_at_utc") or ""),
            str(snapshot.get("pre_flip_generated_at_utc") or ""),
            str(snapshot.get("replay_generated_at_utc") or ""),
        ]
    )


def current_snapshot(
    *,
    brain_json: Path = BRAIN_JSON,
    profile_json: Path = PROFILE_JSON,
    gap_json: Path = GAP_JSON,
    truth_json: Path = TRUTH_JSON,
    monitor_json: Path = MONITOR_JSON,
    strategy_alignment_json: Path = STRATEGY_ALIGNMENT_JSON,
    pre_flip_json: Path = PRE_FLIP_JSON,
    intraday_replay_json: Path = INTRADAY_REPLAY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    brain = read_json(brain_json)
    profile = read_json(profile_json)
    gap = read_json(gap_json)
    truth = read_json(truth_json)
    monitor = read_json(monitor_json)
    strategy = read_json(strategy_alignment_json)
    pre_flip = read_json(pre_flip_json)
    replay = read_json(intraday_replay_json)
    brain_summary = summary(brain)
    profile_summary = summary(profile)
    gap_summary = summary(gap)
    truth_summary = summary(truth)
    monitor_summary = summary(monitor)
    strategy_summary = summary(strategy)
    pre_flip_summary = summary(pre_flip)
    replay_summary = summary(replay)
    return {
        "generated_at_utc": generated_at_utc or now_utc(),
        "brain_generated_at_utc": brain.get("generated_at_utc"),
        "profile_generated_at_utc": profile.get("generated_at_utc"),
        "gap_generated_at_utc": gap.get("generated_at_utc"),
        "truth_generated_at_utc": truth.get("generated_at_utc"),
        "monitor_generated_at_utc": monitor.get("generated_at_utc"),
        "strategy_alignment_generated_at_utc": strategy.get("generated_at_utc"),
        "pre_flip_generated_at_utc": pre_flip.get("generated_at_utc"),
        "replay_generated_at_utc": replay.get("generated_at_utc"),
        "brain_rows": brain_summary.get("rows", 0),
        "brain_by_verdict": brain_summary.get("by_brain_verdict") or {},
        "brain_by_bucket_risk": brain_summary.get("by_bucket_risk") or {},
        "brain_primary_focus_count": len(brain_summary.get("primary_focus") or []),
        "profile_rows": profile_summary.get("rows", 0),
        "profile_by_moisture": profile_summary.get("by_moisture_profile") or {},
        "profile_by_water": profile_summary.get("by_water_proximity") or {},
        "profile_by_head_bias": profile_summary.get("by_head_bias") or {},
        "gap_by_priority": gap_summary.get("by_priority") or {},
        "gap_p0_count": len(gap_summary.get("p0_icaos") or []),
        "gap_p1_count": len(gap_summary.get("p1_icaos") or []),
        "truth_scored_snapshots": truth_summary.get("scored_snapshots", 0),
        "truth_claimed_scored_snapshots": truth_summary.get("claimed_scored_snapshots", 0),
        "truth_usable_hit_rate": truth_summary.get("usable_hit_rate"),
        "truth_quality": truth_summary.get("quality"),
        "truth_by_audit_verdict": truth_summary.get("by_audit_verdict") or {},
        "monitor_verdict": monitor_summary.get("automation_verdict"),
        "monitor_newly_settled_count": len(monitor_summary.get("newly_settled_icaos") or []),
        "monitor_active_p0_count": len(monitor_summary.get("active_p0_icaos") or []),
        "monitor_active_p1_count": len(monitor_summary.get("active_p1_icaos") or []),
        "strategy_alignment_rows": strategy_summary.get("rows", 0),
        "strategy_supported_rows": strategy_summary.get("supported_rows", 0),
        "strategy_by_gate": strategy_summary.get("by_weather_brain_gate") or {},
        "pre_flip_by_status": pre_flip_summary.get("by_alert_status") or {},
        "pre_flip_alert_candidates": pre_flip_summary.get("telegram_alert_candidates", 0),
        "replay_rows": replay_summary.get("series", 0),
        "replay_active_p1_count": replay_summary.get("active_p1", 0),
        "replay_by_status": replay_summary.get("by_replay_status") or {},
        "replay_by_head_visibility": replay_summary.get("by_head_visibility_answer") or {},
        "replay_saw_focus_early_count": len(replay_summary.get("saw_focus_early_icaos") or []),
        "replay_explained_after_move_count": len(replay_summary.get("explained_after_move_icaos") or []),
        "model_quality_only": True,
        "market_inputs_used_for_weather_brain": False,
        "strategy_inputs_used_for_weather_brain": False,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
    }


def append_snapshot(path: Path, snapshot: Mapping[str, Any]) -> int:
    key = snapshot_key(snapshot)
    existing = {snapshot_key(row) for row in iter_jsonl(path)}
    if not key or key in existing:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(dict(snapshot), ensure_ascii=False, sort_keys=True) + "\n")
    return 1


def merge_counter(items: Iterable[Mapping[str, Any]], field: str) -> dict[str, int]:
    counter: Counter[str] = Counter()
    for row in items:
        value = row.get(field)
        if isinstance(value, Mapping):
            counter.update({str(key): int(amount or 0) for key, amount in value.items()})
    return dict(counter)


def latest_by_generated(snapshots: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return sorted(snapshots, key=lambda row: str(row.get("generated_at_utc") or ""))


def unique_snapshots(snapshots: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    by_key: dict[str, Mapping[str, Any]] = {}
    for row in latest_by_generated(snapshots):
        key = snapshot_key(row)
        if key:
            by_key[key] = row
    return latest_by_generated(list(by_key.values()))


def aggregate_history(snapshots: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    ordered = unique_snapshots(snapshots)
    latest = ordered[-1] if ordered else {}
    scored = [safe_float(row.get("truth_usable_hit_rate")) for row in ordered]
    scored = [value for value in scored if value is not None]
    supported = [safe_float(row.get("strategy_supported_rows"), 0.0) or 0.0 for row in ordered]
    rows_seen = [safe_float(row.get("strategy_alignment_rows"), 0.0) or 0.0 for row in ordered]
    return {
        "snapshots": len(ordered),
        "first_snapshot_at_utc": ordered[0].get("generated_at_utc") if ordered else None,
        "latest_snapshot_at_utc": latest.get("generated_at_utc"),
        "latest_brain_rows": latest.get("brain_rows"),
        "latest_gap_p0_count": latest.get("gap_p0_count"),
        "latest_gap_p1_count": latest.get("gap_p1_count"),
        "latest_truth_quality": latest.get("truth_quality"),
        "latest_truth_usable_hit_rate": latest.get("truth_usable_hit_rate"),
        "average_truth_usable_hit_rate": None if not scored else round(sum(scored) / len(scored), 6),
        "latest_strategy_alignment_rows": latest.get("strategy_alignment_rows"),
        "latest_strategy_supported_rows": latest.get("strategy_supported_rows"),
        "average_strategy_supported_rows": None if not supported else round(sum(supported) / len(supported), 3),
        "average_strategy_alignment_rows": None if not rows_seen else round(sum(rows_seen) / len(rows_seen), 3),
        "by_brain_verdict_total": merge_counter(ordered, "brain_by_verdict"),
        "by_gap_priority_total": merge_counter(ordered, "gap_by_priority"),
        "by_strategy_gate_total": merge_counter(ordered, "strategy_by_gate"),
        "by_truth_audit_verdict_total": merge_counter(ordered, "truth_by_audit_verdict"),
        "by_replay_status_total": merge_counter(ordered, "replay_by_status"),
        "by_replay_head_visibility_total": merge_counter(ordered, "replay_by_head_visibility"),
        "latest_replay_rows": latest.get("replay_rows"),
        "latest_replay_active_p1_count": latest.get("replay_active_p1_count"),
        "latest_replay_saw_focus_early_count": latest.get("replay_saw_focus_early_count"),
        "latest_replay_explained_after_move_count": latest.get("replay_explained_after_move_count"),
        "latest_snapshot": latest,
    }


def build_payload(
    *,
    stats_jsonl: Path = STATS_JSONL,
    append_current: bool = True,
    generated_at_utc: str | None = None,
    brain_json: Path = BRAIN_JSON,
    profile_json: Path = PROFILE_JSON,
    gap_json: Path = GAP_JSON,
    truth_json: Path = TRUTH_JSON,
    monitor_json: Path = MONITOR_JSON,
    strategy_alignment_json: Path = STRATEGY_ALIGNMENT_JSON,
    pre_flip_json: Path = PRE_FLIP_JSON,
    intraday_replay_json: Path = INTRADAY_REPLAY_JSON,
) -> dict[str, Any]:
    snapshot = current_snapshot(
        brain_json=brain_json,
        profile_json=profile_json,
        gap_json=gap_json,
        truth_json=truth_json,
        monitor_json=monitor_json,
        strategy_alignment_json=strategy_alignment_json,
        pre_flip_json=pre_flip_json,
        intraday_replay_json=intraday_replay_json,
        generated_at_utc=generated_at_utc,
    )
    appended = append_snapshot(stats_jsonl, snapshot) if append_current else 0
    history = list(iter_jsonl(stats_jsonl))
    if not append_current and not history:
        history = [snapshot]
    aggregate = aggregate_history(history)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_model_statistics_board",
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used_for_weather_brain": False,
        "strategy_inputs_used_for_weather_brain": False,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            **{key: value for key, value in aggregate.items() if key != "latest_snapshot"},
            "new_snapshots_appended": appended,
        },
        "current_snapshot": snapshot,
        "rows": latest_by_generated(history)[-200:],
        "source_paths": {
            "stats_jsonl": str(stats_jsonl),
            "brain_json": str(brain_json),
            "profile_json": str(profile_json),
            "gap_json": str(gap_json),
            "truth_json": str(truth_json),
            "monitor_json": str(monitor_json),
            "strategy_alignment_json": str(strategy_alignment_json),
            "pre_flip_json": str(pre_flip_json),
            "intraday_replay_json": str(intraday_replay_json),
        },
    }


def pct(value: Any) -> str:
    parsed = safe_float(value)
    return "—" if parsed is None else f"{parsed * 100:.1f}%"


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = summary_from_payload(payload)
    latest = payload.get("current_snapshot") if isinstance(payload.get("current_snapshot"), Mapping) else {}
    lines = [
        "# Weather Brain Model Statistics Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only updated-model statistics**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Snapshots: **{summary.get('snapshots')}**",
        f"- New snapshots appended: **{summary.get('new_snapshots_appended')}**",
        f"- Latest gap P0/P1: **{summary.get('latest_gap_p0_count')} / {summary.get('latest_gap_p1_count')}**",
        f"- Latest truth quality: **{summary.get('latest_truth_quality')}**",
        f"- Latest truth usable hit rate: **{pct(summary.get('latest_truth_usable_hit_rate'))}**",
        f"- Latest strategy supported rows: **{summary.get('latest_strategy_supported_rows')} / {summary.get('latest_strategy_alignment_rows')}**",
        f"- Latest pre-flip alert candidates: **{latest.get('pre_flip_alert_candidates')}**",
        f"- Latest intraday replay rows / P1: **{summary.get('latest_replay_rows')} / {summary.get('latest_replay_active_p1_count')}**",
        f"- Latest replay saw focus early / explained after move: **{summary.get('latest_replay_saw_focus_early_count')} / {summary.get('latest_replay_explained_after_move_count')}**",
        "",
        "## Latest Snapshot",
        "",
        f"- Brain verdicts: `{latest.get('brain_by_verdict')}`",
        f"- Profile head bias: `{latest.get('profile_by_head_bias')}`",
        f"- Strategy gates: `{latest.get('strategy_by_gate')}`",
        f"- Pre-flip statuses: `{latest.get('pre_flip_by_status')}`",
        f"- Replay statuses: `{latest.get('replay_by_status')}`",
        f"- Replay head visibility: `{latest.get('replay_by_head_visibility')}`",
        f"- Truth verdicts: `{latest.get('truth_by_audit_verdict')}`",
    ]
    return "\n".join(lines) + "\n"


def summary_from_payload(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


CSV_FIELDS = [
    "generated_at_utc",
    "brain_rows",
    "brain_primary_focus_count",
    "gap_p0_count",
    "gap_p1_count",
    "truth_scored_snapshots",
    "truth_claimed_scored_snapshots",
    "truth_usable_hit_rate",
    "truth_quality",
    "monitor_verdict",
    "strategy_alignment_rows",
    "strategy_supported_rows",
    "pre_flip_alert_candidates",
    "replay_rows",
    "replay_active_p1_count",
    "replay_saw_focus_early_count",
    "replay_explained_after_move_count",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_weather_brain_model_statistics_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_model_statistics_board()
    summary = payload["summary"]
    print(
        "weather_brain_model_statistics_board "
        f"snapshots={summary['snapshots']} appended={summary['new_snapshots_appended']} "
        f"latest_gap_p0={summary['latest_gap_p0_count']} latest_gap_p1={summary['latest_gap_p1_count']} "
        f"strategy_supported={summary['latest_strategy_supported_rows']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
