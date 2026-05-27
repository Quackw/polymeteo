from __future__ import annotations

"""
ARCH_TAG: nightly
ARCH_ROLE: Paris night-low shadow quality pack and operator status.

This module is report-only. It does not alter live truth, settlement contracts,
Telegram output, market alerts, or trading routes.
"""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR
from analysis.project_night_low_temperature import (
    PARIS_ICAO,
    build_daily_low_profiles,
    build_night_paris_status,
    filter_observations,
    summarize_low_max_correlation,
)


NIGHT_PARIS_QUALITY_PACK_MD_PATH = Path("reports/nightly/night_paris_quality_pack.md")
NIGHT_PARIS_QUALITY_PACK_CSV_PATH = Path("reports/nightly/night_paris_quality_pack.csv")
NIGHT_PARIS_QUALITY_DELTA_PATH = Path("reports/nightly/night_paris_quality_delta.md")
NIGHT_PARIS_QUALITY_STATUS_JSON_PATH = Path("reports/nightly/night_paris_quality_status.json")
NIGHT_PARIS_OPERATOR_CARD_PATH = Path("reports/nightly/night_paris_operator_card.md")

BACKTEST_SNAPSHOTS_DIR = Path("data/backtest_snapshots")

MIN_WATCH_SAMPLE_DAYS = 30
MIN_PROMOTION_SAMPLE_DAYS = 60
MIN_GOOD_COVERAGE_RATE = 0.8
MIN_LONG_HISTORY_CORRELATION_SAMPLE = 30


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _safe_float(value: Any) -> Optional[float]:
    text = _clean(value)
    if not text:
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _round(value: Optional[float], digits: int = 3) -> str:
    if value is None:
        return ""
    return f"{round(float(value), digits):.{digits}f}"


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def _write_csv_rows(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row.keys():
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _load_json(path: Path) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def load_paris_snapshot_rows(repo_root: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    snapshots_dir = repo_root / BACKTEST_SNAPSHOTS_DIR
    for path in sorted(snapshots_dir.glob("*.jsonl")):
        try:
            with path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    text = line.strip()
                    if not text:
                        continue
                    try:
                        row = json.loads(text)
                    except json.JSONDecodeError:
                        continue
                    if _clean(row.get("icao")).upper() == PARIS_ICAO:
                        rows.append(row)
        except OSError:
            continue
    return rows


def build_night_paris_metrics(profiles: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    sample_days = len(profiles)
    good_days = sum(1 for row in profiles if row.get("coverage_status") == "good")
    partial_days = sum(1 for row in profiles if row.get("coverage_status") == "partial")
    thin_days = sum(1 for row in profiles if row.get("coverage_status") == "thin")
    good_rate = good_days / sample_days if sample_days else 0.0
    latest = profiles[-1] if profiles else {}
    correlation = summarize_low_max_correlation(profiles)

    return {
        "icao": PARIS_ICAO,
        "city": "Paris",
        "mode": "shadow_only",
        "sample_days": sample_days,
        "good_coverage_days": good_days,
        "partial_coverage_days": partial_days,
        "thin_coverage_days": thin_days,
        "good_coverage_rate": round(good_rate, 4),
        "latest_local_date": latest.get("local_date") or "",
        "latest_coverage_status": latest.get("coverage_status") or "",
        "latest_cold_window_min_c": latest.get("cold_window_min_c"),
        "latest_cold_window_min_time_local": latest.get("cold_window_min_time_local") or "",
        "latest_day_max_c": latest.get("day_max_c"),
        "latest_daily_amplitude_c": latest.get("daily_amplitude_c"),
        "low_max_correlation": correlation.get("correlation"),
        "average_cold_window_min_c": correlation.get("average_cold_window_min_c"),
        "average_day_max_c": correlation.get("average_day_max_c"),
        "average_amplitude_c": correlation.get("average_amplitude_c"),
        "correlation_sample_days": correlation.get("sample_days"),
        "correlation_interpretation": correlation.get("interpretation"),
        "settlement_low_reference_status": "missing",
        "live_runtime_impact": "none",
    }


def _gate(status: str, metric: str, value: Any, threshold: str, reason: str) -> Dict[str, Any]:
    return {
        "status": status,
        "metric": metric,
        "value": value,
        "threshold": threshold,
        "reason": reason,
    }


def build_night_paris_quality_gates(metrics: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    sample_days = int(metrics.get("sample_days") or 0)
    good_rate = _safe_float(metrics.get("good_coverage_rate")) or 0.0
    corr_sample = int(metrics.get("correlation_sample_days") or 0)
    settlement_status = _clean(metrics.get("settlement_low_reference_status")).lower()

    if sample_days >= MIN_PROMOTION_SAMPLE_DAYS:
        sample_status = "pass"
        sample_reason = "sample is long enough for promotion review"
    elif sample_days >= MIN_WATCH_SAMPLE_DAYS:
        sample_status = "watch"
        sample_reason = "sample is usable for watch, not promotion"
    else:
        sample_status = "caution"
        sample_reason = "sample is still short; keep low-temp contour shadow-only"

    coverage_status = "pass" if good_rate >= MIN_GOOD_COVERAGE_RATE else "fail"
    correlation_status = "pass" if corr_sample >= MIN_LONG_HISTORY_CORRELATION_SAMPLE else "caution"
    settlement_status_out = "pass" if settlement_status == "available" else "needs_reference"

    return {
        "sample_size_gate": _gate(
            sample_status,
            "sample_days",
            sample_days,
            f"watch>={MIN_WATCH_SAMPLE_DAYS}; promotion>={MIN_PROMOTION_SAMPLE_DAYS}",
            sample_reason,
        ),
        "coverage_gate": _gate(
            coverage_status,
            "good_coverage_rate",
            _round(good_rate),
            f">={MIN_GOOD_COVERAGE_RATE:.2f}",
            "evening/night/morning coverage is usable" if coverage_status == "pass" else "cold-window coverage is too thin",
        ),
        "settlement_low_reference_gate": _gate(
            settlement_status_out,
            "settlement_low_reference_status",
            settlement_status or "missing",
            "available",
            "low-temperature settlement reference is known" if settlement_status_out == "pass" else "low-temperature market settlement source is not documented yet",
        ),
        "correlation_discipline_gate": _gate(
            correlation_status,
            "correlation_sample_days",
            corr_sample,
            f">={MIN_LONG_HISTORY_CORRELATION_SAMPLE}",
            "low-vs-max correlation can be interpreted with more confidence" if correlation_status == "pass" else "correlation is diagnostic only on this sample",
        ),
    }


def night_paris_recommendation(gates: Dict[str, Dict[str, Any]]) -> Tuple[str, str, str]:
    statuses = {str(row.get("status") or "") for row in gates.values()}
    if "fail" in statuses:
        return "hold", "high", "coverage repair before any watch use"
    if gates.get("settlement_low_reference_gate", {}).get("status") != "pass":
        return "shadow_only_caution", "medium", "document low-temperature settlement source before market use"
    if gates.get("sample_size_gate", {}).get("status") in {"caution", "watch"}:
        return "watch_shadow", "medium", "collect more closed nights before promotion"
    return "watch_candidate", "low", "eligible for manual watch review; still no auto-trading"


def build_delta_summary(current_status: Dict[str, Any], previous_status: Dict[str, Any]) -> Dict[str, Any]:
    if not previous_status:
        return {
            "has_previous": False,
            "drift_status": "baseline_initialized",
            "changes": ["baseline initialized for next nightly comparison"],
        }

    changes: List[str] = []
    for key in ("recommendation", "risk_level"):
        if _clean(current_status.get(key)) != _clean(previous_status.get(key)):
            changes.append(f"{key} changed: {previous_status.get(key)} -> {current_status.get(key)}")

    current_metrics = current_status.get("metrics") if isinstance(current_status.get("metrics"), dict) else {}
    previous_metrics = previous_status.get("metrics") if isinstance(previous_status.get("metrics"), dict) else {}
    for key in ("sample_days", "good_coverage_rate", "low_max_correlation"):
        if _clean(current_metrics.get(key)) != _clean(previous_metrics.get(key)):
            changes.append(f"{key} changed: {previous_metrics.get(key)} -> {current_metrics.get(key)}")

    current_gates = current_status.get("gates") if isinstance(current_status.get("gates"), dict) else {}
    previous_gates = previous_status.get("gates") if isinstance(previous_status.get("gates"), dict) else {}
    for key, gate in current_gates.items():
        previous_gate = previous_gates.get(key) if isinstance(previous_gates.get(key), dict) else {}
        if _clean(gate.get("status")) != _clean(previous_gate.get("status")):
            changes.append(f"{key} changed: {previous_gate.get('status')} -> {gate.get('status')}")

    return {
        "has_previous": True,
        "drift_status": "meaningful_change" if changes else "stable",
        "changes": changes or ["no material night-low quality change"],
    }


def render_quality_pack(status: Dict[str, Any]) -> str:
    metrics = status.get("metrics") if isinstance(status.get("metrics"), dict) else {}
    gates = status.get("gates") if isinstance(status.get("gates"), dict) else {}

    lines = [
        "# Night Paris Quality Pack",
        "",
        "Scope: LFPG / Paris low-temperature shadow contour. This report does not change live truth, Telegram cards, alerts, thresholds, settlement logic, or trading routes.",
        "",
        "## Verdict",
        f"- Recommendation: **{status.get('recommendation')}**.",
        f"- Risk level: **{status.get('risk_level')}**.",
        f"- Operator action: {status.get('operator_action')}.",
        f"- Live impact: `{status.get('live_runtime_impact')}`.",
        "",
        "## Current Evidence",
        f"- Snapshot sample days: **{metrics.get('sample_days')}**.",
        f"- Coverage: **{metrics.get('good_coverage_days')} good / {metrics.get('partial_coverage_days')} partial / {metrics.get('thin_coverage_days')} thin**.",
        f"- Latest date: **{metrics.get('latest_local_date')}**; cold-window low **{metrics.get('latest_cold_window_min_c')}°C** at **{metrics.get('latest_cold_window_min_time_local')}**.",
        f"- Latest day max: **{metrics.get('latest_day_max_c')}°C**; amplitude **{metrics.get('latest_daily_amplitude_c')}°C**.",
        f"- Low ↔ max correlation: **{metrics.get('low_max_correlation')}**.",
        f"- Correlation read: {metrics.get('correlation_interpretation')}.",
        "",
        "## Gates",
        "| Gate | Status | Value | Threshold | Reason |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name, gate in gates.items():
        lines.append(
            f"| {name} | {gate.get('status')} | {gate.get('value')} | {gate.get('threshold')} | {gate.get('reason')} |"
        )

    lines.extend(
        [
            "",
            "## Product Meaning",
            "- Paris night-low can now be monitored every nightly run as a separate contour.",
            "- Current evidence is useful for analysis, not for market-confirmed low-temperature alerts.",
            "- The low-temperature settlement source is still the main blocker.",
            "- Weak low↔max correlation means the night low should not be used as a direct daytime max predictor.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_delta_summary(delta: Dict[str, Any]) -> str:
    lines = [
        "# Night Paris Quality Delta",
        "",
        f"- Drift status: **{delta.get('drift_status')}**.",
        f"- Has previous status: **{delta.get('has_previous')}**.",
        "",
        "## Changes",
    ]
    for item in delta.get("changes") or []:
        lines.append(f"- {item}")
    return "\n".join(lines) + "\n"


def render_operator_card(status: Dict[str, Any]) -> str:
    metrics = status.get("metrics") if isinstance(status.get("metrics"), dict) else {}
    return "\n".join(
        [
            "# Night Paris Operator Card",
            "",
            f"- City: **Paris / LFPG**.",
            f"- Mode: **{status.get('mode')}**.",
            f"- Recommendation: **{status.get('recommendation')}**.",
            f"- Sample: **{metrics.get('sample_days')} nights**.",
            f"- Latest low: **{metrics.get('latest_cold_window_min_c')}°C** at **{metrics.get('latest_cold_window_min_time_local')}**.",
            f"- Coverage: **{metrics.get('good_coverage_days')} good days**; latest coverage `{metrics.get('latest_coverage_status')}`.",
            f"- Low↔max correlation: **{metrics.get('low_max_correlation')}**.",
            f"- Main blocker: **{status.get('operator_action')}**.",
            "",
            "Do not use for market-confirmed low-temperature signals until settlement source and longer closeout evidence are available.",
        ]
    ) + "\n"


def profile_rows_for_csv(profiles: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    fields = [
        "local_date",
        "observation_count",
        "coverage_status",
        "night_min_c",
        "night_min_time_local",
        "morning_min_c",
        "morning_min_time_local",
        "evening_min_c",
        "evening_min_time_local",
        "cold_window_min_c",
        "cold_window_min_time_local",
        "day_max_c",
        "day_max_time_local",
        "daily_amplitude_c",
    ]
    return [{key: row.get(key) for key in fields} for row in profiles]


def build_night_paris_quality_pack_outputs(repo_root: Optional[Path] = None) -> Dict[str, Path]:
    root = Path(repo_root or BASE_DIR)
    previous_status = _load_json(root / NIGHT_PARIS_QUALITY_STATUS_JSON_PATH)

    snapshot_rows = load_paris_snapshot_rows(root)
    observations = filter_observations(snapshot_rows, icao=PARIS_ICAO)
    profiles = build_daily_low_profiles(observations)
    metrics = build_night_paris_metrics(profiles)
    gates = build_night_paris_quality_gates(metrics)
    recommendation, risk_level, operator_action = night_paris_recommendation(gates)
    baseline_status = build_night_paris_status(profiles)

    status: Dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "city": "Paris",
        "icao": PARIS_ICAO,
        "mode": "shadow_only",
        "recommendation": recommendation,
        "risk_level": risk_level,
        "operator_action": operator_action,
        "live_runtime_impact": "none",
        "truth_contract_impact": "none",
        "settlement_contract_impact": "none",
        "metrics": metrics,
        "gates": gates,
        "baseline_status": baseline_status,
    }
    delta = build_delta_summary(status, previous_status)
    status["delta"] = delta

    quality_pack_path = root / NIGHT_PARIS_QUALITY_PACK_MD_PATH
    csv_path = root / NIGHT_PARIS_QUALITY_PACK_CSV_PATH
    delta_path = root / NIGHT_PARIS_QUALITY_DELTA_PATH
    status_path = root / NIGHT_PARIS_QUALITY_STATUS_JSON_PATH
    operator_card_path = root / NIGHT_PARIS_OPERATOR_CARD_PATH

    _write_text(quality_pack_path, render_quality_pack(status))
    _write_csv_rows(csv_path, profile_rows_for_csv(profiles))
    _write_text(delta_path, render_delta_summary(delta))
    _write_json(status_path, status)
    _write_text(operator_card_path, render_operator_card(status))

    return {
        "quality_pack_path": quality_pack_path,
        "quality_pack_csv_path": csv_path,
        "delta_path": delta_path,
        "status_json_path": status_path,
        "operator_card_path": operator_card_path,
    }


__all__ = [
    "NIGHT_PARIS_OPERATOR_CARD_PATH",
    "NIGHT_PARIS_QUALITY_DELTA_PATH",
    "NIGHT_PARIS_QUALITY_PACK_CSV_PATH",
    "NIGHT_PARIS_QUALITY_PACK_MD_PATH",
    "NIGHT_PARIS_QUALITY_STATUS_JSON_PATH",
    "build_delta_summary",
    "build_night_paris_metrics",
    "build_night_paris_quality_gates",
    "build_night_paris_quality_pack_outputs",
    "load_paris_snapshot_rows",
    "night_paris_recommendation",
    "profile_rows_for_csv",
    "render_operator_card",
    "render_quality_pack",
]
