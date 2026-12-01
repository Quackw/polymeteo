from __future__ import annotations

"""
ARCH_TAG: nightly
ARCH_ROLE: LLBG shadow-only autonomous night watch for archive integrity, bucket policy, source trust, timing lag, and consensus readiness.
"""

import csv
import math
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from project_paths import BASE_DIR
from analysis.project_llbg_bucket_calibration import (
    SHADOW_CALIBRATION_CSV_PATH,
    build_llbg_bucket_calibration_outputs,
)
from analysis.project_llbg_consensus_benchmark import (
    LAYER_SCORECARD_PATH,
    PEAK_TIMING_COMPARE_PATH,
    build_llbg_consensus_benchmark_outputs,
)
from analysis.project_llbg_hourly_archive import (
    END_DATE,
    LOCAL_TZ,
    START_DATE,
    build_llbg_hourly_archive_outputs,
)
from analysis.project_llbg_nightly_quality_pack import (
    LLBG_QUALITY_STATUS_JSON_PATH,
    build_llbg_nightly_quality_pack_outputs,
)
from analysis.project_llbg_source_reliability import (
    SOURCE_RELIABILITY_SCORES_PATH,
    build_llbg_source_reliability_outputs,
)
from analysis.project_llbg_timing_audit import (
    LLBG_ALERT_LAG_METRICS_PATH,
    build_llbg_timing_audit_outputs,
)


LLBG_ARCHIVE_CSV_PATH = Path("reports/analysis/llbg_hourly_archive.csv")

LLBG_AUTONOMOUS_WATCH_MD_PATH = Path("reports/nightly/llbg_autonomous_watch.md")
LLBG_AUTONOMOUS_WATCH_CSV_PATH = Path("reports/nightly/llbg_autonomous_watch.csv")
LLBG_BUCKET_POLICY_RANK_PATH = Path("reports/nightly/llbg_bucket_policy_rank.csv")
LLBG_SOURCE_TRUST_REFRESH_PATH = Path("reports/nightly/llbg_source_trust_refresh.csv")
LLBG_TIMING_LAG_AUDIT_PATH = Path("reports/nightly/llbg_timing_lag_audit.csv")
LLBG_CONSENSUS_REFRESH_PATH = Path("reports/nightly/llbg_consensus_refresh.md")

EXPECTED_HOURLY_BUCKETS = ((END_DATE - START_DATE).days + 1) * 24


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


def _round(value: Optional[float], digits: int = 3) -> str:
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


def _load_json(path: Path) -> Dict[str, Any]:
    try:
        import json

        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _parse_dt(value: str) -> Optional[datetime]:
    text = _clean(value)
    if not text:
        return None
    text = text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _run_builder(
    name: str,
    builder: Callable[[], Dict[str, Any]],
) -> Dict[str, Any]:
    try:
        outputs = builder()
        return {"step": name, "status": "rebuilt", "error": "", "outputs": outputs}
    except Exception as exc:
        return {"step": name, "status": "reused_existing", "error": f"{type(exc).__name__}: {exc}", "outputs": {}}


def build_archive_sanity_summary(root: Path) -> Dict[str, Any]:
    rows = _read_csv_rows(root / LLBG_ARCHIVE_CSV_PATH)
    seen_timestamps = set()
    hourly_counts: Dict[str, int] = {}
    minute_counts: Dict[int, int] = {}
    duplicate_timestamps = 0
    utc_local_alignment_failures = 0
    source_switches = 0
    previous_source = None
    conflict_count = 0

    for row in rows:
        timestamp_utc = _parse_dt(_clean(row.get("timestamp_utc")))
        timestamp_local = _parse_dt(_clean(row.get("timestamp_local")))
        if timestamp_utc is None or timestamp_local is None:
            utc_local_alignment_failures += 1
            continue
        key_utc = timestamp_utc.isoformat()
        if key_utc in seen_timestamps:
            duplicate_timestamps += 1
        seen_timestamps.add(key_utc)

        local_expected = timestamp_utc.astimezone(LOCAL_TZ)
        if local_expected.replace(second=0, microsecond=0) != timestamp_local.replace(second=0, microsecond=0):
            utc_local_alignment_failures += 1

        hour_key = timestamp_local.replace(minute=0, second=0, microsecond=0).isoformat()
        hourly_counts[hour_key] = hourly_counts.get(hour_key, 0) + 1
        minute_counts[timestamp_utc.minute] = minute_counts.get(timestamp_utc.minute, 0) + 1

        source_name = _clean(row.get("source_name"))
        if previous_source is not None and source_name != previous_source:
            source_switches += 1
        previous_source = source_name

        if _clean(row.get("source_conflict")):
            conflict_count += 1

    multi_observation_hours = sum(1 for count in hourly_counts.values() if count > 1)
    max_observations_per_hour = max(hourly_counts.values()) if hourly_counts else 0
    missing_hourly_buckets = max(0, EXPECTED_HOURLY_BUCKETS - len(hourly_counts))
    source_switch_rate = source_switches / (len(rows) - 1) if len(rows) > 1 else 0.0
    conflict_rate = conflict_count / len(rows) if rows else 0.0
    minute_signature = ",".join(str(minute) for minute, _ in sorted(minute_counts.items(), key=lambda item: (-item[1], item[0]))[:4])

    stable = (
        duplicate_timestamps == 0
        and utc_local_alignment_failures <= 24
        and missing_hourly_buckets <= 72
        and conflict_rate <= 0.001
    )
    return {
        "row_count": len(rows),
        "duplicate_timestamps": duplicate_timestamps,
        "distinct_hourly_buckets": len(hourly_counts),
        "missing_hourly_buckets": missing_hourly_buckets,
        "source_switches": source_switches,
        "source_switch_rate": source_switch_rate,
        "conflict_count": conflict_count,
        "conflict_rate": conflict_rate,
        "utc_local_alignment_failures": utc_local_alignment_failures,
        "multi_observation_hours": multi_observation_hours,
        "max_observations_per_hour": max_observations_per_hour,
        "dominant_intra_hour_minutes": minute_signature,
        "archive_state": "stable" if stable else "caution",
    }


def build_bucket_policy_rank_rows(root: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any], List[str]]:
    policy_rows = [
        row for row in _read_csv_rows(root / SHADOW_CALIBRATION_CSV_PATH) if _clean(row.get("section")) == "bucket_policy"
    ]
    timing_rows = {
        _clean(row.get("policy")): row
        for row in _read_csv_rows(root / LLBG_ALERT_LAG_METRICS_PATH)
        if _clean(row.get("segment_type")) == "overall"
    }
    priority = {"max_preserving": 0, "hybrid": 1, "last_valid": 2}
    ranked_rows: List[Dict[str, Any]] = []

    for row in policy_rows:
        policy = _clean(row.get("item"))
        timing = timing_rows.get(policy, {})
        mae_c = _safe_float(row.get("mae_c"))
        exact_rate = _safe_float(row.get("exact_daily_max_rate"))
        not_at_all_rate = _safe_float(timing.get("not_at_all_rate"))
        p90_abs_error = _safe_float(timing.get("p90_abs_peak_timestamp_error_min"))
        mae_c = 999.0 if mae_c is None else mae_c
        exact_rate = 0.0 if exact_rate is None else exact_rate
        not_at_all_rate = 0.0 if not_at_all_rate is None else not_at_all_rate
        p90_abs_error = 999.0 if p90_abs_error is None else p90_abs_error
        max_lost_days = _safe_int(row.get("max_lost_days"))
        score = (
            exact_rate * 1000.0
            - mae_c * 100.0
            - not_at_all_rate * 300.0
            - p90_abs_error * 0.5
            - max_lost_days * 0.01
            - priority.get(policy, 9) * 0.001
        )

        if policy == "max_preserving" and exact_rate >= 0.999 and not_at_all_rate == 0.0:
            label = "default_for_max_work"
        elif policy == "hybrid" and exact_rate >= 0.999 and not_at_all_rate == 0.0:
            label = "co_best_when_support_fields_matter"
        else:
            label = "shadow_only_snapshots"

        ranked_rows.append(
            {
                "policy": policy,
                "rank_score": _round(score, 3),
                "daily_max_mae_c": _clean(row.get("mae_c")),
                "exact_daily_max_rate": _clean(row.get("exact_daily_max_rate")),
                "integer_bucket_hit_rate": _clean(row.get("integer_bucket_hit_rate")),
                "max_lost_days": _clean(row.get("max_lost_days")),
                "p90_abs_peak_timestamp_error_min": _clean(timing.get("p90_abs_peak_timestamp_error_min")),
                "mean_alert_lag_min": _clean(timing.get("mean_alert_lag_min")),
                "not_at_all_rate": _clean(timing.get("not_at_all_rate")),
                "intra_hour_peak_loss_rate": _clean(timing.get("intra_hour_peak_loss_rate")),
                "recommended_use": _clean(row.get("recommended_use")),
                "verdict": _clean(row.get("verdict")),
                "operational_label": label,
            }
        )

    ranked_rows.sort(
        key=lambda row: (
            -(_safe_float(row.get("rank_score")) or -9999.0),
            priority.get(_clean(row.get("policy")), 9),
        )
    )
    for index, row in enumerate(ranked_rows, start=1):
        row["rank"] = index

    best = ranked_rows[0] if ranked_rows else {}
    issues: List[str] = []
    if not best:
        issues.append("bucket issue")
    elif _clean(best.get("policy")) not in {"max_preserving", "hybrid"}:
        issues.append("bucket issue")
    return ranked_rows, best, issues


def build_source_trust_refresh_rows(root: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any], List[str]]:
    score_rows = _read_csv_rows(root / SOURCE_RELIABILITY_SCORES_PATH)
    priority = {
        "canonical_merged_archive": 0,
        "NOAA_ISD": 1,
        "IEM_ASOS": 2,
    }
    ranked_rows: List[Dict[str, Any]] = []
    for row in score_rows:
        source_name = _clean(row.get("source_name"))
        if not source_name:
            continue
        if source_name == "canonical_merged_archive":
            trust_role = "analysis_backbone"
        elif source_name == "NOAA_ISD":
            trust_role = "primary_raw_source"
        elif source_name == "IEM_ASOS":
            trust_role = "support_fallback"
        else:
            trust_role = "auxiliary"

        ranked_rows.append(
            {
                "source_name": source_name,
                "trust_role": trust_role,
                "reliability_score": _clean(row.get("reliability_score")),
                "coverage_rate": _clean(row.get("coverage_rate")),
                "continuity_rate": _clean(row.get("continuity_rate")),
                "timestamp_consistency_rate": _clean(row.get("timestamp_consistency_rate")),
                "temperature_conflict_rate_vs_peer": _clean(row.get("temperature_conflict_rate_vs_peer")),
                "daily_max_mae_vs_canonical_c": _clean(row.get("daily_max_mae_vs_canonical_c")),
                "maturity_label": _clean(row.get("maturity_label")),
                "allowed_use_cases": _clean(row.get("allowed_use_cases")),
                "notes": _clean(row.get("notes")),
            }
        )

    ranked_rows.sort(
        key=lambda row: (
            priority.get(_clean(row.get("source_name")), 9),
            -(_safe_float(row.get("reliability_score")) or -999.0),
        )
    )
    for index, row in enumerate(ranked_rows, start=1):
        row["rank"] = index

    backbone = next((row for row in ranked_rows if _clean(row.get("trust_role")) == "analysis_backbone"), {})
    raw_source = next((row for row in ranked_rows if _clean(row.get("trust_role")) == "primary_raw_source"), {})
    issues: List[str] = []
    if not backbone or not raw_source:
        issues.append("source issue")
    return ranked_rows, backbone, raw_source, issues


def build_timing_lag_watch_rows(root: Path) -> Tuple[List[Dict[str, Any]], Dict[str, Any], List[str]]:
    lag_rows = [
        row for row in _read_csv_rows(root / LLBG_ALERT_LAG_METRICS_PATH) if _clean(row.get("segment_type")) == "overall"
    ]
    timing_compare_rows = _read_csv_rows(root / PEAK_TIMING_COMPARE_PATH)
    rows: List[Dict[str, Any]] = []

    for row in lag_rows:
        policy = _clean(row.get("policy"))
        rows.append(
            {
                "layer": policy,
                "layer_group": "bucket_policy",
                "days": _clean(row.get("days")),
                "median_max_detection_lag_min": _clean(row.get("median_max_detection_lag_min")),
                "p90_abs_peak_timestamp_error_min": _clean(row.get("p90_abs_peak_timestamp_error_min")),
                "mean_alert_lag_min": _clean(row.get("mean_alert_lag_min")),
                "exactly_on_time_rate": _clean(row.get("exactly_on_time_rate")),
                "not_at_all_rate": _clean(row.get("not_at_all_rate")),
                "boundary_sensitivity_rate": _clean(row.get("boundary_sensitivity_rate")),
                "timing_verdict": (
                    "safe_for_timing"
                    if (_safe_float(row.get("not_at_all_rate")) or 0.0) == 0.0
                    and (_safe_float(row.get("p90_abs_peak_timestamp_error_min")) or 999.0) <= 30.0
                    else "unsafe_for_hard_alert_timing"
                ),
            }
        )

    for row in timing_compare_rows:
        layer = _clean(row.get("layer"))
        if layer in {"max_preserving_bucket", "hybrid_bucket", "last_valid_bucket"}:
            continue
        rows.append(
            {
                "layer": layer,
                "layer_group": "reference_or_model",
                "days": _clean(row.get("days")),
                "median_max_detection_lag_min": "",
                "p90_abs_peak_timestamp_error_min": _clean(row.get("p90_abs_peak_timestamp_error_min")),
                "mean_alert_lag_min": "",
                "exactly_on_time_rate": "",
                "not_at_all_rate": _clean(row.get("not_at_all_rate")),
                "boundary_sensitivity_rate": _clean(row.get("boundary_sensitivity_rate")),
                "timing_verdict": _clean(row.get("timing_verdict")),
            }
        )

    best_bucket = next((row for row in rows if _clean(row.get("layer")) == "max_preserving"), {})
    issues: List[str] = []
    if not best_bucket:
        issues.append("timing issue")
    return rows, best_bucket, issues


def build_consensus_refresh_summary(root: Path) -> Tuple[Dict[str, Any], str, List[str]]:
    score_rows = _read_csv_rows(root / LAYER_SCORECARD_PATH)

    def _row(layer: str) -> Dict[str, Any]:
        return next((row for row in score_rows if _clean(row.get("layer")) == layer), {})

    runtime = _row("current_runtime_forecast")
    consensus_all = _row("consensus_all_available")
    consensus_internal = _row("consensus_internal_aifs")
    aifs_single = _row("aifs_single")
    aifs_ens_mean = _row("aifs_ens_mean")

    consensus_gap = any(
        (_safe_float(row.get("consensus_gain_over_best_single_mae_c")) or 0.0) < 0.0
        for row in [consensus_all, consensus_internal]
        if row
    )
    ecmwf_peak_gap = any(
        (_safe_float(row.get("daily_max_hit_rate")) or 0.0) == 0.0
        for row in [aifs_single, aifs_ens_mean]
        if row
    )

    summary = {
        "best_max_detection_layer": "raw_archive_observation",
        "best_timing_layer": "raw_archive_observation",
        "best_operational_prediction_layer": _clean(runtime.get("layer")) or "unknown",
        "best_operational_prediction_mae_c": _clean(runtime.get("mae_c")),
        "consensus_gap": consensus_gap,
        "ecmwf_peak_gap": ecmwf_peak_gap,
        "consensus_all_mae_c": _clean(consensus_all.get("mae_c")),
        "consensus_all_gain_over_best_single_mae_c": _clean(consensus_all.get("consensus_gain_over_best_single_mae_c")),
        "consensus_internal_mae_c": _clean(consensus_internal.get("mae_c")),
        "consensus_internal_gain_over_best_single_mae_c": _clean(consensus_internal.get("consensus_gain_over_best_single_mae_c")),
    }

    lines = [
        "# LLBG Consensus Refresh",
        "",
        "## Verdict",
        "",
        "- Raw archive remains the primary reference for historical actuals and timing.",
        "- `max_preserving` remains the clearest default bucket for max work; `hybrid` stays co-best when support fields matter.",
        f"- Best operational prediction sample remains `{summary['best_operational_prediction_layer']}` with MAE `{summary['best_operational_prediction_mae_c'] or 'n/a'}C`.",
        "",
        "## Consensus Check",
        "",
        f"- `consensus_internal_aifs` MAE: `{summary['consensus_internal_mae_c'] or 'n/a'}C`; gain vs best single: `{summary['consensus_internal_gain_over_best_single_mae_c'] or 'n/a'}C`.",
        f"- `consensus_all_available` MAE: `{summary['consensus_all_mae_c'] or 'n/a'}C`; gain vs best single: `{summary['consensus_all_gain_over_best_single_mae_c'] or 'n/a'}C`.",
        f"- Consensus uplift status: `{'negative_or_flat' if consensus_gap else 'positive'}`.",
        "",
        "## Timing Note",
        "",
        "- Raw archive is still the timing reference.",
        "- `max_preserving` and `hybrid` preserve timing well enough for archive replay.",
        "- `last_valid` remains unsafe for hard max / alert timing because it can hide intra-hour peaks.",
        "",
        "## ECMWF Shadow",
        "",
        f"- ECMWF shadow peak gap flagged: `{'yes' if ecmwf_peak_gap else 'no'}`.",
        "- Treat ECMWF shadow layers as diagnostic only until they show repeatable gain on date-matched overlap.",
        "",
    ]
    issues = ["model disagreement"] if consensus_gap or ecmwf_peak_gap else []
    return summary, "\n".join(lines), issues


def classify_watch_verdict(
    *,
    archive_summary: Dict[str, Any],
    best_bucket: Dict[str, Any],
    raw_source: Dict[str, Any],
    timing_best_bucket: Dict[str, Any],
    consensus_summary: Dict[str, Any],
    quality_status: Dict[str, Any],
) -> Dict[str, Any]:
    issues: List[str] = []
    settlement_gate = (
        ((quality_status.get("gates") or {}).get("settlement_agreement_gate") or {}).get("status")
        if isinstance(quality_status.get("gates"), dict)
        else None
    )

    archive_red = (
        _safe_int(archive_summary.get("duplicate_timestamps")) > 0
        or _safe_int(archive_summary.get("utc_local_alignment_failures")) > 24
        or (_safe_float(archive_summary.get("conflict_rate")) or 0.0) > 0.001
    )
    if archive_summary.get("archive_state") != "stable":
        issues.append("source issue")

    bucket_red = not best_bucket or _clean(best_bucket.get("policy")) not in {"max_preserving", "hybrid"}
    if bucket_red:
        issues.append("bucket issue")

    if not raw_source or _clean(raw_source.get("source_name")) != "NOAA_ISD":
        issues.append("source issue")

    timing_red = (
        not timing_best_bucket
        or (_safe_float(timing_best_bucket.get("not_at_all_rate")) or 0.0) > 0.0
        or (_safe_float(timing_best_bucket.get("p90_abs_peak_timestamp_error_min")) or 999.0) > 60.0
    )
    if timing_red:
        issues.append("timing issue")

    if consensus_summary.get("consensus_gap") or consensus_summary.get("ecmwf_peak_gap"):
        issues.append("model disagreement")

    if settlement_gate != "pass":
        issues.append("settlement sensitivity")

    unique_issues = []
    for issue in issues:
        if issue not in unique_issues:
            unique_issues.append(issue)

    if archive_red or bucket_red or timing_red:
        state = "RED"
    elif unique_issues:
        state = "YELLOW"
    else:
        state = "GREEN"

    if state == "GREEN":
        recommendation = "stable, trusted for current shadow use"
    elif state == "YELLOW":
        recommendation = "usable in shadow with caution; keep live untouched"
    else:
        recommendation = "not stable enough for promotion; investigate blockers before reuse"

    return {
        "state": state,
        "issue_categories": unique_issues,
        "recommendation": recommendation,
    }


def render_autonomous_watch(
    *,
    step_rows: Sequence[Dict[str, Any]],
    archive_summary: Dict[str, Any],
    best_bucket: Dict[str, Any],
    backbone: Dict[str, Any],
    raw_source: Dict[str, Any],
    timing_best_bucket: Dict[str, Any],
    consensus_summary: Dict[str, Any],
    verdict: Dict[str, Any],
) -> str:
    issue_text = ", ".join(verdict.get("issue_categories") or []) or "none"
    lines = [
        "# LLBG Autonomous Watch",
        "",
        "## Night Verdict",
        "",
        f"- State: `{verdict.get('state')}`.",
        f"- Best bucket policy: `{_clean(best_bucket.get('policy')) or 'unknown'}`.",
        f"- Analysis backbone: `{_clean(backbone.get('source_name')) or 'unknown'}`.",
        f"- Primary raw source: `{_clean(raw_source.get('source_name')) or 'unknown'}`.",
        f"- Timing policy for max work: `{_clean(timing_best_bucket.get('layer')) or 'unknown'}`.",
        f"- Consensus status: `{'shadow_only_gap' if consensus_summary.get('consensus_gap') else 'stable_support'}`.",
        f"- Issues: {issue_text}.",
        "",
        "## Archive Integrity Sweep",
        "",
        f"- Rows: `{archive_summary.get('row_count', 0)}` across `{archive_summary.get('distinct_hourly_buckets', 0)}` hourly buckets.",
        f"- Missing hourly buckets: `{archive_summary.get('missing_hourly_buckets', 0)}`.",
        f"- Duplicate timestamps: `{archive_summary.get('duplicate_timestamps', 0)}`.",
        f"- UTC/local alignment failures: `{archive_summary.get('utc_local_alignment_failures', 0)}`.",
        f"- Conflict density: `{_round(_safe_float(archive_summary.get('conflict_rate')) or 0.0, 5)}` with `{archive_summary.get('conflict_count', 0)}` flagged rows.",
        f"- Multi-observation hours: `{archive_summary.get('multi_observation_hours', 0)}`; max observations per hour: `{archive_summary.get('max_observations_per_hour', 0)}`.",
        f"- Dominant intra-hour minutes: `{archive_summary.get('dominant_intra_hour_minutes') or 'unknown'}`.",
        "",
        "## Bucket Policy Stress Test",
        "",
        f"- Default for max work: `{_clean(best_bucket.get('policy')) or 'unknown'}`.",
        f"- Daily max MAE: `{_clean(best_bucket.get('daily_max_mae_c')) or 'n/a'}C`.",
        f"- P90 peak timestamp error: `{_clean(best_bucket.get('p90_abs_peak_timestamp_error_min')) or 'n/a'} min`.",
        f"- Not-at-all rate: `{_clean(best_bucket.get('not_at_all_rate')) or 'n/a'}`.",
        "",
        "## Source Trust Refresh",
        "",
        f"- Analysis backbone: `{_clean(backbone.get('source_name')) or 'unknown'}` score `{_clean(backbone.get('reliability_score')) or 'n/a'}`.",
        f"- Primary raw source: `{_clean(raw_source.get('source_name')) or 'unknown'}` score `{_clean(raw_source.get('reliability_score')) or 'n/a'}`.",
        f"- Raw-source maturity: `{_clean(raw_source.get('maturity_label')) or 'unknown'}`.",
        "",
        "## Timing Lag Audit",
        "",
        f"- Best bucket timing: `{_clean(timing_best_bucket.get('layer')) or 'unknown'}`.",
        f"- Median max-detection lag: `{_clean(timing_best_bucket.get('median_max_detection_lag_min')) or 'n/a'} min`.",
        f"- P90 peak timestamp error: `{_clean(timing_best_bucket.get('p90_abs_peak_timestamp_error_min')) or 'n/a'} min`.",
        f"- Mean alert lag: `{_clean(timing_best_bucket.get('mean_alert_lag_min')) or 'n/a'} min`.",
        "",
        "## Consensus Refresh",
        "",
        f"- Best operational prediction sample: `{consensus_summary.get('best_operational_prediction_layer') or 'unknown'}`.",
        f"- Consensus-all gain vs best single: `{consensus_summary.get('consensus_all_gain_over_best_single_mae_c') or 'n/a'}C`.",
        f"- Consensus gap flagged: `{'yes' if consensus_summary.get('consensus_gap') else 'no'}`.",
        f"- ECMWF peak gap flagged: `{'yes' if consensus_summary.get('ecmwf_peak_gap') else 'no'}`.",
        "",
        "## Step Status",
        "",
    ]
    for row in step_rows:
        detail = _clean(row.get("error"))
        tail = f" (`{detail}`)" if detail else ""
        lines.append(f"- `{row.get('step')}`: `{row.get('status')}`{tail}.")
    lines.extend(
        [
            "",
            "## Operational Recommendation",
            "",
            f"- {verdict.get('recommendation')}.",
            "- Keep LLBG in shadow-only/nightly use; do not change live truth, settlement contract, thresholds, or Telegram runtime from this watch.",
            "",
        ]
    )
    return "\n".join(lines)


def build_llbg_autonomous_watch_outputs(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = Path(repo_root or BASE_DIR)

    step_rows = [
        _run_builder("archive_sanity_sweep", lambda: build_llbg_hourly_archive_outputs(root, skip_download=True)),
        _run_builder("bucket_policy_stress_test", lambda: build_llbg_bucket_calibration_outputs(root)),
        _run_builder("source_trust_refresh", lambda: build_llbg_source_reliability_outputs(root)),
        _run_builder("timing_lag_audit", lambda: build_llbg_timing_audit_outputs(root)),
        _run_builder("consensus_refresh", lambda: build_llbg_consensus_benchmark_outputs(root)),
        _run_builder("nightly_quality_pack", lambda: build_llbg_nightly_quality_pack_outputs(root)),
    ]

    archive_summary = build_archive_sanity_summary(root)
    bucket_rows, best_bucket, bucket_issues = build_bucket_policy_rank_rows(root)
    source_rows, backbone, raw_source, source_issues = build_source_trust_refresh_rows(root)
    timing_rows, timing_best_bucket, timing_issues = build_timing_lag_watch_rows(root)
    consensus_summary, consensus_refresh_text, consensus_issues = build_consensus_refresh_summary(root)
    quality_status = _load_json(root / LLBG_QUALITY_STATUS_JSON_PATH)

    verdict = classify_watch_verdict(
        archive_summary=archive_summary,
        best_bucket=best_bucket,
        raw_source=raw_source,
        timing_best_bucket=timing_best_bucket,
        consensus_summary=consensus_summary,
        quality_status=quality_status,
    )
    extra_issues = []
    for issue in bucket_issues + source_issues + timing_issues + consensus_issues:
        if issue not in extra_issues and issue not in verdict["issue_categories"]:
            extra_issues.append(issue)
    verdict["issue_categories"] = list(verdict["issue_categories"]) + extra_issues

    md_path = root / LLBG_AUTONOMOUS_WATCH_MD_PATH
    csv_path = root / LLBG_AUTONOMOUS_WATCH_CSV_PATH
    bucket_rank_path = root / LLBG_BUCKET_POLICY_RANK_PATH
    source_refresh_path = root / LLBG_SOURCE_TRUST_REFRESH_PATH
    timing_audit_path = root / LLBG_TIMING_LAG_AUDIT_PATH
    consensus_refresh_path = root / LLBG_CONSENSUS_REFRESH_PATH

    summary_row = {
        "generated_at_utc": datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
        "icao": "LLBG",
        "city": "Tel Aviv",
        "state": verdict.get("state"),
        "best_bucket_policy": _clean(best_bucket.get("policy")),
        "analysis_backbone": _clean(backbone.get("source_name")),
        "primary_raw_source": _clean(raw_source.get("source_name")),
        "archive_state": archive_summary.get("archive_state"),
        "missing_hourly_buckets": archive_summary.get("missing_hourly_buckets"),
        "conflict_rate": _round(_safe_float(archive_summary.get("conflict_rate")) or 0.0, 5),
        "timing_p90_abs_peak_timestamp_error_min": _clean(timing_best_bucket.get("p90_abs_peak_timestamp_error_min")),
        "timing_mean_alert_lag_min": _clean(timing_best_bucket.get("mean_alert_lag_min")),
        "consensus_gap": bool(consensus_summary.get("consensus_gap")),
        "ecmwf_peak_gap": bool(consensus_summary.get("ecmwf_peak_gap")),
        "issue_categories": "|".join(verdict.get("issue_categories") or []),
        "operational_recommendation": verdict.get("recommendation"),
        "live_runtime_impact": "none",
    }

    _write_csv_rows(bucket_rank_path, bucket_rows)
    _write_csv_rows(source_refresh_path, source_rows)
    _write_csv_rows(timing_audit_path, timing_rows)
    _write_text(consensus_refresh_path, consensus_refresh_text)
    _write_csv_rows(csv_path, [summary_row])
    _write_text(
        md_path,
        render_autonomous_watch(
            step_rows=step_rows,
            archive_summary=archive_summary,
            best_bucket=best_bucket,
            backbone=backbone,
            raw_source=raw_source,
            timing_best_bucket=timing_best_bucket,
            consensus_summary=consensus_summary,
            verdict=verdict,
        ),
    )

    return {
        "watch_md_path": str(md_path),
        "watch_csv_path": str(csv_path),
        "bucket_rank_path": str(bucket_rank_path),
        "source_trust_refresh_path": str(source_refresh_path),
        "timing_lag_audit_path": str(timing_audit_path),
        "consensus_refresh_path": str(consensus_refresh_path),
        "state": verdict.get("state"),
        "best_bucket_policy": _clean(best_bucket.get("policy")),
        "primary_raw_source": _clean(raw_source.get("source_name")),
        "analysis_backbone": _clean(backbone.get("source_name")),
    }


__all__ = [
    "LLBG_AUTONOMOUS_WATCH_MD_PATH",
    "LLBG_AUTONOMOUS_WATCH_CSV_PATH",
    "LLBG_BUCKET_POLICY_RANK_PATH",
    "LLBG_SOURCE_TRUST_REFRESH_PATH",
    "LLBG_TIMING_LAG_AUDIT_PATH",
    "LLBG_CONSENSUS_REFRESH_PATH",
    "build_archive_sanity_summary",
    "build_bucket_policy_rank_rows",
    "build_consensus_refresh_summary",
    "build_llbg_autonomous_watch_outputs",
    "build_source_trust_refresh_rows",
    "build_timing_lag_watch_rows",
    "classify_watch_verdict",
]
