from __future__ import annotations

"""
ARCH_TAG: nightly
ARCH_ROLE: LLBG shadow-only nightly quality pack, gates, delta tracking, and operator card.
"""

import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR
from analysis.project_llbg_bucket_calibration import (
    DAILY_MAX_RECONSTRUCTION_CSV_PATH,
    SHADOW_CALIBRATION_CSV_PATH,
    build_llbg_bucket_calibration_outputs,
)
from analysis.project_llbg_hourly_archive import END_DATE, START_DATE
from analysis.project_llbg_source_reliability import (
    SETTLEMENT_CROSSCHECK_PATH,
    SOURCE_RELIABILITY_SCORES_PATH,
    build_llbg_source_reliability_outputs,
)


LLBG_QUALITY_PACK_MD_PATH = Path("reports/nightly/llbg_quality_pack.md")
LLBG_QUALITY_PACK_CSV_PATH = Path("reports/nightly/llbg_quality_pack.csv")
LLBG_QUALITY_PACK_DELTA_PATH = Path("reports/nightly/llbg_quality_pack_delta.md")
LLBG_QUALITY_STATUS_JSON_PATH = Path("reports/nightly/llbg_quality_status.json")
LLBG_OPERATOR_CARD_PATH = Path("reports/nightly/llbg_operator_card.md")

ARCHIVE_PATH = Path("reports/analysis/llbg_hourly_archive.csv")

MIN_ARCHIVE_ROW_COVERAGE = 0.98
MIN_HOURLY_COMPLETENESS = 0.98
MIN_TIMESTAMP_CONSISTENCY = 0.995
MAX_CONFLICT_RATE = 0.001
MAX_DAILY_MAX_MAE_C = 0.05
MIN_DAILY_MAX_PRESERVATION_RATE = 0.999
MIN_SETTLEMENT_OVERLAP_DAYS = 30
MIN_SETTLEMENT_AGREEMENT_RATE = 0.99
SUSTAINED_PASS_NIGHTS_REQUIRED = 3


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _safe_float(value: Any) -> Optional[float]:
    text = _clean(value)
    if not text:
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _safe_int(value: Any) -> int:
    text = _clean(value)
    if not text:
        return 0
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return 0


def _float_or(value: Any, default: float) -> float:
    number = _safe_float(value)
    return default if number is None else number


def _round(value: Optional[float], digits: int = 4) -> str:
    if value is None or not math.isfinite(value):
        return ""
    return f"{round(float(value), digits):.{digits}f}"


def _read_csv_rows(path: Path) -> List[Dict[str, str]]:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except OSError:
        return []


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


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def _load_json(path: Path) -> Dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _first_row(rows: Iterable[Dict[str, Any]], key: str, value: str) -> Dict[str, Any]:
    for row in rows:
        if _clean(row.get(key)) == value:
            return dict(row)
    return {}


def _archive_source_switch_rate(archive_rows: Sequence[Dict[str, str]]) -> float:
    if len(archive_rows) <= 1:
        return 0.0
    switches = 0
    previous = _clean(archive_rows[0].get("source_name"))
    for row in archive_rows[1:]:
        current = _clean(row.get("source_name"))
        if current != previous:
            switches += 1
        previous = current
    return switches / (len(archive_rows) - 1)


def _gate(status: str, metric: str, value: Any, threshold: str, reason: str) -> Dict[str, Any]:
    return {
        "status": status,
        "metric": metric,
        "value": value,
        "threshold": threshold,
        "reason": reason,
    }


def build_quality_gates(metrics: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    archive_row_coverage = _safe_float(metrics.get("archive_row_coverage")) or 0.0
    hourly_bucket_completeness = _safe_float(metrics.get("hourly_bucket_completeness")) or 0.0
    conflict_rate = _safe_float(metrics.get("conflict_rate")) or 0.0
    conflict_count = _safe_int(metrics.get("conflict_count"))
    timestamp_consistency = _safe_float(metrics.get("timestamp_consistency_rate")) or 0.0
    daily_max_error = _float_or(metrics.get("daily_max_reconstruction_error_c"), 999.0)
    preservation_rate = _safe_float(metrics.get("daily_max_preservation_rate")) or 0.0
    settlement_days = _safe_int(metrics.get("settlement_overlap_days"))
    settlement_agreement = _safe_float(metrics.get("settlement_agreement_rate"))

    coverage_pass = archive_row_coverage >= MIN_ARCHIVE_ROW_COVERAGE and hourly_bucket_completeness >= MIN_HOURLY_COMPLETENESS
    conflict_pass = conflict_rate <= MAX_CONFLICT_RATE
    timestamp_pass = timestamp_consistency >= MIN_TIMESTAMP_CONSISTENCY
    max_pass = daily_max_error <= MAX_DAILY_MAX_MAE_C and preservation_rate >= MIN_DAILY_MAX_PRESERVATION_RATE
    settlement_pass = settlement_days >= MIN_SETTLEMENT_OVERLAP_DAYS and settlement_agreement is not None and settlement_agreement >= MIN_SETTLEMENT_AGREEMENT_RATE

    return {
        "coverage_gate": _gate(
            "pass" if coverage_pass else "fail",
            "archive_row_coverage + hourly_bucket_completeness",
            f"{_round(archive_row_coverage)}/{_round(hourly_bucket_completeness)}",
            f">={MIN_ARCHIVE_ROW_COVERAGE:.2f} and >={MIN_HOURLY_COMPLETENESS:.2f}",
            "archive and hourly buckets are complete enough" if coverage_pass else "archive coverage is below nightly threshold",
        ),
        "conflict_gate": _gate(
            "pass" if conflict_pass else "fail",
            "conflict_rate",
            f"{conflict_count} rows / {_round(conflict_rate, 5)}",
            f"<={MAX_CONFLICT_RATE:.3f}",
            "source conflicts are rare and explicitly flagged" if conflict_pass else "source conflicts exceed threshold",
        ),
        "timestamp_consistency_gate": _gate(
            "pass" if timestamp_pass else "fail",
            "timestamp_consistency_rate",
            _round(timestamp_consistency),
            f">={MIN_TIMESTAMP_CONSISTENCY:.3f}",
            "timestamps are stable" if timestamp_pass else "timestamp consistency is below threshold",
        ),
        "daily_max_preservation_gate": _gate(
            "pass" if max_pass else "fail",
            "hybrid daily max MAE + preservation rate",
            f"{_round(daily_max_error, 3)}C / {_round(preservation_rate)}",
            f"MAE<={MAX_DAILY_MAX_MAE_C:.2f}C and rate>={MIN_DAILY_MAX_PRESERVATION_RATE:.3f}",
            "hybrid/max-preserving policies preserve daily max" if max_pass else "daily max is not preserved enough for trusted actuals",
        ),
        "settlement_agreement_gate": _gate(
            "pass" if settlement_pass else "needs_reference",
            "date-matched settlement agreement",
            f"{settlement_days} days / {_round(settlement_agreement) if settlement_agreement is not None else 'n/a'}",
            f">={MIN_SETTLEMENT_OVERLAP_DAYS} days and agreement>={MIN_SETTLEMENT_AGREEMENT_RATE:.2f}",
            "date-matched settlement agreement is strong" if settlement_pass else "no strong date-matched settlement reference is available for archive promotion",
        ),
    }


def _gate_summary(gates: Dict[str, Dict[str, Any]]) -> Tuple[str, str, str, bool]:
    statuses = {str(row.get("status")) for row in gates.values()}
    core_gate_names = {"coverage_gate", "conflict_gate", "timestamp_consistency_gate", "daily_max_preservation_gate"}
    core_pass = all(gates.get(name, {}).get("status") == "pass" for name in core_gate_names)
    if "fail" in statuses:
        return "hold", "high", "shadow_only_hold", False
    if gates.get("settlement_agreement_gate", {}).get("status") != "pass":
        return "caution", "medium", "shadow_only_caution", False
    if statuses == {"pass"}:
        return "go", "low", "trusted_backbone_candidate", core_pass
    return "caution", "medium", "shadow_only_caution", False


def _consecutive_pass_nights(previous_status: Dict[str, Any], all_gates_pass: bool) -> int:
    previous_count = _safe_int(previous_status.get("consecutive_all_gates_pass_nights"))
    return previous_count + 1 if all_gates_pass else 0


def _classify_with_sustained_gate(recommendation: str, consecutive_pass_nights: int) -> Tuple[str, bool]:
    if recommendation == "go" and consecutive_pass_nights >= SUSTAINED_PASS_NIGHTS_REQUIRED:
        return "go", True
    if recommendation == "go":
        return "caution", False
    return recommendation, False


def _metric_delta(current: Dict[str, Any], previous: Dict[str, Any], key: str) -> Optional[float]:
    current_value = _safe_float(current.get(key))
    previous_metrics = previous.get("metrics") if isinstance(previous.get("metrics"), dict) else {}
    previous_value = _safe_float(previous_metrics.get(key))
    if current_value is None or previous_value is None:
        return None
    return current_value - previous_value


def build_delta_summary(current: Dict[str, Any], previous_status: Dict[str, Any]) -> Dict[str, Any]:
    if not previous_status:
        return {
            "has_previous": False,
            "night_over_night_drift": "baseline_initialized",
            "changes": ["baseline initialized for next nightly comparison"],
            "metric_deltas": {},
        }

    previous_metrics = previous_status.get("metrics") if isinstance(previous_status.get("metrics"), dict) else {}
    previous_gates = previous_status.get("gates") if isinstance(previous_status.get("gates"), dict) else {}
    current_metrics = current.get("metrics") if isinstance(current.get("metrics"), dict) else {}
    current_gates = current.get("gates") if isinstance(current.get("gates"), dict) else {}

    metric_keys = [
        "archive_row_coverage",
        "hourly_bucket_completeness",
        "source_switch_rate",
        "conflict_rate",
        "daily_max_reconstruction_error_c",
        "temp_bias_vs_shadow_truth_c",
        "settlement_agreement_rate",
    ]
    metric_deltas = {
        key: _round(_metric_delta(current_metrics, previous_status, key), 6)
        for key in metric_keys
        if _metric_delta(current_metrics, previous_status, key) is not None
    }

    changes: List[str] = []
    for key in metric_keys:
        delta = _metric_delta(current_metrics, previous_status, key)
        if delta is None:
            continue
        if abs(delta) >= 0.001:
            changes.append(f"{key} changed by {_round(delta, 6)}")

    current_conflicts = _safe_int(current_metrics.get("conflict_count"))
    previous_conflicts = _safe_int(previous_metrics.get("conflict_count"))
    if current_conflicts != previous_conflicts:
        changes.append(f"conflict_count changed {previous_conflicts}->{current_conflicts}")

    for name, gate in current_gates.items():
        previous_gate = previous_gates.get(name) if isinstance(previous_gates.get(name), dict) else {}
        previous_status_value = _clean(previous_gate.get("status"))
        current_status_value = _clean(gate.get("status"))
        if previous_status_value and previous_status_value != current_status_value:
            changes.append(f"{name} changed {previous_status_value}->{current_status_value}")

    previous_recommendation = _clean(previous_status.get("recommendation"))
    current_recommendation = _clean(current.get("recommendation"))
    if previous_recommendation and previous_recommendation != current_recommendation:
        changes.append(f"recommendation changed {previous_recommendation}->{current_recommendation}")

    return {
        "has_previous": True,
        "night_over_night_drift": "meaningful_change" if changes else "no_meaningful_change",
        "changes": changes or ["no meaningful metric/gate drift"],
        "metric_deltas": metric_deltas,
    }


def collect_quality_metrics(repo_root: Path) -> Dict[str, Any]:
    score_rows = _read_csv_rows(repo_root / SOURCE_RELIABILITY_SCORES_PATH)
    shadow_rows = _read_csv_rows(repo_root / SHADOW_CALIBRATION_CSV_PATH)
    settlement_rows = _read_csv_rows(repo_root / SETTLEMENT_CROSSCHECK_PATH)
    daily_rows = _read_csv_rows(repo_root / DAILY_MAX_RECONSTRUCTION_CSV_PATH)
    archive_rows = _read_csv_rows(repo_root / ARCHIVE_PATH)

    canonical = _first_row(score_rows, "source_name", "canonical_merged_archive")
    noaa = _first_row(score_rows, "source_name", "NOAA_ISD")
    iem = _first_row(score_rows, "source_name", "IEM_ASOS")
    hybrid = _first_row(shadow_rows, "item", "hybrid")
    max_preserving = _first_row(shadow_rows, "item", "max_preserving")
    last_valid = _first_row(shadow_rows, "item", "last_valid")
    archive_settlement = _first_row(settlement_rows, "scope", "archive_2023_2025")

    expected_days = (END_DATE - START_DATE).days + 1
    distinct_days = _safe_int(canonical.get("distinct_days"))
    archive_row_coverage = min(1.0, (distinct_days / expected_days) if expected_days else 0.0)
    hourly_bucket_completeness = _safe_float(canonical.get("coverage_rate")) or 0.0
    settlement_overlap_days = _safe_int(archive_settlement.get("overlap_days"))
    settlement_agreement_rate = _safe_float(archive_settlement.get("agreement_rate"))
    conflict_rate = _safe_float(canonical.get("temperature_conflict_rate_vs_peer")) or 0.0
    conflict_count = _safe_int(canonical.get("temperature_conflict_count_vs_peer"))

    source_trust_status = "trusted-backtest-product" if _clean(canonical.get("maturity_label")) == "trusted-backtest-product" else "needs_review"
    bucket_policy_status = "stable" if _float_or(hybrid.get("mae_c"), 999.0) <= MAX_DAILY_MAX_MAE_C and _float_or(max_preserving.get("mae_c"), 999.0) <= MAX_DAILY_MAX_MAE_C else "unstable"

    return {
        "icao": "LLBG",
        "city": "Tel Aviv",
        "archive_rows": _safe_int(canonical.get("row_count")) or len(archive_rows),
        "archive_days": distinct_days,
        "archive_row_coverage": archive_row_coverage,
        "hourly_bucket_completeness": hourly_bucket_completeness,
        "valid_observation_rate": _safe_float(canonical.get("valid_observation_rate")) or 0.0,
        "timestamp_consistency_rate": _safe_float(canonical.get("timestamp_consistency_rate")) or 0.0,
        "source_switch_rate": _archive_source_switch_rate(archive_rows),
        "conflict_count": conflict_count,
        "conflict_rate": conflict_rate,
        "daily_max_reconstruction_error_c": _safe_float(hybrid.get("mae_c")),
        "daily_max_preservation_rate": _safe_float(hybrid.get("exact_daily_max_rate")),
        "temp_bias_vs_shadow_truth_c": _safe_float(hybrid.get("bias_c")),
        "max_preserving_mae_c": _safe_float(max_preserving.get("mae_c")),
        "last_valid_max_lost_days": _safe_int(last_valid.get("max_lost_days")),
        "last_valid_large_loss_days": _safe_int(last_valid.get("max_lost_gt_0_5_days")),
        "settlement_overlap_days": settlement_overlap_days,
        "settlement_agreement_rate": settlement_agreement_rate,
        "settlement_drift_status": _clean(archive_settlement.get("divergence_status")) or "unknown",
        "source_trust_status": source_trust_status,
        "bucket_policy_status": bucket_policy_status,
        "primary_row_source": "NOAA_ISD",
        "primary_source_score": _safe_float(noaa.get("reliability_score")),
        "fallback_source": "IEM_ASOS",
        "fallback_source_score": _safe_float(iem.get("reliability_score")),
        "merged_archive_score": _safe_float(canonical.get("reliability_score")),
    }


def build_quality_status(repo_root: Path, generated_at: Optional[datetime] = None) -> Dict[str, Any]:
    generated = generated_at or datetime.now(timezone.utc)
    previous_status = _load_json(repo_root / LLBG_QUALITY_STATUS_JSON_PATH)
    metrics = collect_quality_metrics(repo_root)
    gates = build_quality_gates(metrics)
    preliminary_recommendation, risk_classification, archive_status, all_gates_pass = _gate_summary(gates)
    settlement_gate_status = gates["settlement_agreement_gate"]["status"]
    consecutive_pass_nights = _consecutive_pass_nights(previous_status, all_gates_pass)
    recommendation, trusted_backbone_eligible = _classify_with_sustained_gate(preliminary_recommendation, consecutive_pass_nights)
    if preliminary_recommendation == "go" and recommendation == "caution":
        archive_status = "trusted_candidate_waiting_sustained_window"
        risk_classification = "medium"

    current = {
        "generated_at_utc": generated.isoformat(timespec="seconds"),
        "module": "llbg_nightly_quality_pack",
        "mode": "shadow_only",
        "icao": "LLBG",
        "city": "Tel Aviv",
        "archive_status": archive_status,
        "nightly_calibration_status": metrics.get("bucket_policy_status"),
        "source_trust_status": metrics.get("source_trust_status"),
        "bucket_policy_stable": metrics.get("bucket_policy_status") == "stable",
        "settlement_drift_emerging": settlement_gate_status == "fail",
        "settlement_attention_required": settlement_gate_status != "pass",
        "recommendation": recommendation,
        "risk_classification": risk_classification,
        "trusted_backbone_eligible": trusted_backbone_eligible,
        "consecutive_all_gates_pass_nights": consecutive_pass_nights,
        "live_runtime_impact": "none",
        "metrics": metrics,
        "gates": gates,
        "input_artifacts": {
            "archive": str(ARCHIVE_PATH),
            "source_reliability_scores": str(SOURCE_RELIABILITY_SCORES_PATH),
            "shadow_calibration": str(SHADOW_CALIBRATION_CSV_PATH),
            "daily_max_reconstruction": str(DAILY_MAX_RECONSTRUCTION_CSV_PATH),
            "settlement_crosscheck": str(SETTLEMENT_CROSSCHECK_PATH),
        },
    }
    current["delta_vs_previous"] = build_delta_summary(current, previous_status)
    return current


def _gate_table(gates: Dict[str, Dict[str, Any]]) -> List[str]:
    lines = [
        "| Gate | Status | Value | Threshold | Reason |",
        "| --- | --- | ---: | --- | --- |",
    ]
    for name, gate in gates.items():
        lines.append(
            "| {name} | {status} | {value} | {threshold} | {reason} |".format(
                name=name,
                status=gate.get("status") or "",
                value=gate.get("value") or "",
                threshold=gate.get("threshold") or "",
                reason=gate.get("reason") or "",
            )
        )
    return lines


def render_quality_pack(status: Dict[str, Any]) -> str:
    metrics = status.get("metrics") if isinstance(status.get("metrics"), dict) else {}
    gates = status.get("gates") if isinstance(status.get("gates"), dict) else {}
    delta = status.get("delta_vs_previous") if isinstance(status.get("delta_vs_previous"), dict) else {}
    lines = [
        "# LLBG Nightly Quality Pack",
        "",
        f"_Generated at {status.get('generated_at_utc')} UTC. Shadow-only; live truth is untouched._",
        "",
        "## Verdict",
        "",
        f"- Recommendation: `{status.get('recommendation')}`.",
        f"- Archive status: `{status.get('archive_status')}`.",
        f"- Risk classification: `{status.get('risk_classification')}`.",
        f"- Trusted backbone eligible: `{status.get('trusted_backbone_eligible')}`.",
        f"- Live runtime impact: `{status.get('live_runtime_impact')}`.",
        "",
        "## Core Metrics",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
        f"| archive_rows | {metrics.get('archive_rows')} |",
        f"| archive_row_coverage | {_round(_safe_float(metrics.get('archive_row_coverage')))} |",
        f"| hourly_bucket_completeness | {_round(_safe_float(metrics.get('hourly_bucket_completeness')))} |",
        f"| source_switch_rate | {_round(_safe_float(metrics.get('source_switch_rate')))} |",
        f"| conflict_count / conflict_rate | {metrics.get('conflict_count')} / {_round(_safe_float(metrics.get('conflict_rate')), 5)} |",
        f"| daily_max_reconstruction_error_c | {_round(_safe_float(metrics.get('daily_max_reconstruction_error_c')), 3)} |",
        f"| temp_bias_vs_shadow_truth_c | {_round(_safe_float(metrics.get('temp_bias_vs_shadow_truth_c')), 3)} |",
        f"| settlement_agreement_rate | {_round(_safe_float(metrics.get('settlement_agreement_rate'))) or 'n/a'} |",
        "",
        "## Gates",
        "",
    ]
    lines.extend(_gate_table(gates))
    lines.extend(
        [
            "",
            "## Source / Bucket Summary",
            "",
            f"- Source trust: `{metrics.get('source_trust_status')}`; primary row source `{metrics.get('primary_row_source')}` score `{metrics.get('primary_source_score')}`.",
            f"- Fallback source `{metrics.get('fallback_source')}` score `{metrics.get('fallback_source_score')}`.",
            f"- Bucket policy: `{metrics.get('bucket_policy_status')}`; `last_valid` lost max on `{metrics.get('last_valid_max_lost_days')}` days.",
            f"- Settlement drift: `{metrics.get('settlement_drift_status')}`.",
            "",
            "## Delta vs Previous Night",
            "",
        ]
    )
    for change in delta.get("changes") or []:
        lines.append(f"- {change}")
    lines.append("")
    return "\n".join(lines)


def render_delta_report(status: Dict[str, Any]) -> str:
    delta = status.get("delta_vs_previous") if isinstance(status.get("delta_vs_previous"), dict) else {}
    metric_deltas = delta.get("metric_deltas") if isinstance(delta.get("metric_deltas"), dict) else {}
    lines = [
        "# LLBG Quality Pack Delta",
        "",
        f"_Generated at {status.get('generated_at_utc')} UTC._",
        "",
        f"- Drift status: `{delta.get('night_over_night_drift')}`.",
        f"- Has previous snapshot: `{delta.get('has_previous')}`.",
        "",
        "## Changes",
        "",
    ]
    for change in delta.get("changes") or []:
        lines.append(f"- {change}")
    lines.extend(["", "## Metric Deltas", ""])
    if metric_deltas:
        for key, value in metric_deltas.items():
            lines.append(f"- `{key}`: `{value}`")
    else:
        lines.append("- none")
    lines.append("")
    return "\n".join(lines)


def render_operator_card(status: Dict[str, Any]) -> str:
    metrics = status.get("metrics") if isinstance(status.get("metrics"), dict) else {}
    gates = status.get("gates") if isinstance(status.get("gates"), dict) else {}
    failing = [name for name, gate in gates.items() if gate.get("status") != "pass"]
    lines = [
        "# LLBG Operator Card",
        "",
        f"_Generated at {status.get('generated_at_utc')} UTC. Internal/operator-only._",
        "",
        f"- Current archive status: `{status.get('archive_status')}`.",
        f"- Nightly calibration status: `{status.get('nightly_calibration_status')}`.",
        f"- Source trust status: `{status.get('source_trust_status')}`.",
        f"- Bucket policy stable: `{status.get('bucket_policy_stable')}`.",
        f"- Settlement drift emerging: `{status.get('settlement_drift_emerging')}`.",
        f"- Settlement attention required: `{status.get('settlement_attention_required')}`.",
        f"- Operator recommendation: `{status.get('recommendation')}`.",
        "",
        "## Watch",
        "",
        f"- Failing / non-pass gates: `{', '.join(failing) or 'none'}`.",
        f"- Conflicts: `{metrics.get('conflict_count')}` rows, rate `{_round(_safe_float(metrics.get('conflict_rate')), 5)}`.",
        f"- Settlement: `{metrics.get('settlement_drift_status')}`; archive overlap days `{metrics.get('settlement_overlap_days')}`.",
        "",
        "## Allowed Use",
        "",
        "- Allowed: nightly quality pack, shadow actuals archive, source reliability monitoring.",
        "- Not allowed: live truth replacement, settlement truth replacement, production alert thresholds.",
        "",
    ]
    return "\n".join(lines)


def build_quality_csv_row(status: Dict[str, Any]) -> Dict[str, Any]:
    metrics = status.get("metrics") if isinstance(status.get("metrics"), dict) else {}
    gates = status.get("gates") if isinstance(status.get("gates"), dict) else {}
    delta = status.get("delta_vs_previous") if isinstance(status.get("delta_vs_previous"), dict) else {}
    row: Dict[str, Any] = {
        "generated_at_utc": status.get("generated_at_utc"),
        "icao": status.get("icao"),
        "city": status.get("city"),
        "mode": status.get("mode"),
        "recommendation": status.get("recommendation"),
        "risk_classification": status.get("risk_classification"),
        "archive_status": status.get("archive_status"),
        "nightly_calibration_status": status.get("nightly_calibration_status"),
        "source_trust_status": status.get("source_trust_status"),
        "bucket_policy_stable": status.get("bucket_policy_stable"),
        "settlement_drift_emerging": status.get("settlement_drift_emerging"),
        "settlement_attention_required": status.get("settlement_attention_required"),
        "trusted_backbone_eligible": status.get("trusted_backbone_eligible"),
        "consecutive_all_gates_pass_nights": status.get("consecutive_all_gates_pass_nights"),
        "night_over_night_drift": delta.get("night_over_night_drift"),
    }
    for key in [
        "archive_rows",
        "archive_row_coverage",
        "hourly_bucket_completeness",
        "source_switch_rate",
        "conflict_count",
        "conflict_rate",
        "daily_max_reconstruction_error_c",
        "temp_bias_vs_shadow_truth_c",
        "settlement_agreement_rate",
        "settlement_overlap_days",
    ]:
        row[key] = metrics.get(key)
    for gate_name, gate in gates.items():
        row[f"{gate_name}_status"] = gate.get("status")
        row[f"{gate_name}_reason"] = gate.get("reason")
    return row


def build_llbg_nightly_quality_pack_outputs(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root or BASE_DIR)
    # Refresh shadow inputs from local archive/raw files only. This does not fetch
    # network data and does not touch live truth, settlement logic, or alerts.
    build_llbg_bucket_calibration_outputs(root)
    build_llbg_source_reliability_outputs(root)

    status = build_quality_status(root)
    quality_path = root / LLBG_QUALITY_PACK_MD_PATH
    csv_path = root / LLBG_QUALITY_PACK_CSV_PATH
    delta_path = root / LLBG_QUALITY_PACK_DELTA_PATH
    json_path = root / LLBG_QUALITY_STATUS_JSON_PATH
    operator_path = root / LLBG_OPERATOR_CARD_PATH

    _write_text(quality_path, render_quality_pack(status))
    _write_csv_rows(csv_path, [build_quality_csv_row(status)])
    _write_text(delta_path, render_delta_report(status))
    _write_json(json_path, status)
    _write_text(operator_path, render_operator_card(status))

    return {
        "quality_pack_path": quality_path,
        "quality_pack_csv_path": csv_path,
        "delta_path": delta_path,
        "status_json_path": json_path,
        "operator_card_path": operator_path,
        "recommendation": status.get("recommendation"),
        "risk_classification": status.get("risk_classification"),
        "gates": status.get("gates"),
        "metrics": status.get("metrics"),
    }


__all__ = [
    "LLBG_QUALITY_PACK_MD_PATH",
    "LLBG_QUALITY_PACK_CSV_PATH",
    "LLBG_QUALITY_PACK_DELTA_PATH",
    "LLBG_QUALITY_STATUS_JSON_PATH",
    "LLBG_OPERATOR_CARD_PATH",
    "build_llbg_nightly_quality_pack_outputs",
    "build_quality_gates",
    "build_quality_status",
    "build_delta_summary",
    "collect_quality_metrics",
    "render_quality_pack",
    "render_operator_card",
]
