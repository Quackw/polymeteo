"""Report row and markdown builders for polymeteo_source_upgrade_package.

Pure report-shaping helpers only: no package orchestration and no file writes.
"""

from __future__ import annotations

from typing import Dict, List, Sequence

from evidence.project_source_candidates import SOURCE_CANDIDATES
from scripts.polymeteo_backtest_post_analysis import metric_or_blank
from scripts.polymeteo_source_upgrade_package_helpers import _pct, render_table
from scripts.polymeteo_source_upgrade_package_paths import CITY_UPGRADE_CANDIDATE


def build_city_reliability_rows(action_rows: Sequence[Dict], reliability_diagnostics: Dict[str, Dict]) -> List[Dict]:
    rows = []
    for action in action_rows:
        reliability = reliability_diagnostics.get(action["icao"], {})
        rows.append(
            {
                "icao": action["icao"],
                "city": action["city"],
                "priority": action["severity"],
                "weak_source": action["weak_source"],
                "secondary_weak_source": action["secondary_weak_source"],
                "evidence_status": action["evidence_status"],
                "verification_rows": reliability.get("sample_size") or action.get("verification_rows"),
                "usable_verified_sample_size": reliability.get("usable_verified_sample_size"),
                "reliability_score": reliability.get("reliability_score"),
                "reliability_bucket": reliability.get("reliability_bucket"),
                "weak_sample_flag": reliability.get("weak_sample_flag"),
                "reliability_caution": reliability.get("reliability_caution"),
                "approx_rate_band_95": reliability.get("approx_rate_band_95"),
                "stale_metar_rate": reliability.get("stale_metar_rate", action.get("stale_metar_rate")),
                "taf_support_rate": reliability.get("taf_support_rate"),
                "wu_support_rate": reliability.get("wu_support_rate"),
                "pws_support_rate": reliability.get("pws_support_rate"),
                "nowcast_false_alarm_rate": reliability.get("nowcast_false_alarm_rate"),
                "false_upside_after_closeout_rate": reliability.get("false_upside_after_closeout_rate"),
                "quality_note": action.get("quality_note"),
            }
        )
    return rows


def build_confidence_calibration_report(calibration_result: Dict[str, object]) -> str:
    overall = calibration_result.get("overall") or {}
    return "\n".join(
        [
            "# Confidence calibration report",
            "",
            "## Executive summary",
            f"- Calibration-evaluable rows: **{overall.get('row_count', 0)}**.",
            f"- Excluded rows (weak grade / warmup / missing confidence): **{overall.get('excluded_row_count', 0)}**.",
            f"- Average confidence shift: **{metric_or_blank(overall.get('avg_confidence_shift'), 2)}**.",
            f"- Overconfidence: **{_pct(overall.get('overconfidence_rate_before')) or 'n/a'} -> {_pct(overall.get('overconfidence_rate_after')) or 'n/a'}**.",
            f"- Underconfidence: **{_pct(overall.get('underconfidence_rate_before')) or 'n/a'} -> {_pct(overall.get('underconfidence_rate_after')) or 'n/a'}**.",
            "",
            "## Mean confidence by error bucket",
            render_table(
                ["Error bucket", "Sample", "Caution", "Mean conf before", "Mean conf after", "Mean error"],
                [
                    [
                        row["segment_value"],
                        row["sample_size"],
                        row["reliability_caution"],
                        metric_or_blank(row.get("mean_confidence_before"), 2),
                        metric_or_blank(row.get("mean_confidence_after"), 2),
                        metric_or_blank(row.get("mean_realized_error"), 2),
                    ]
                    for row in calibration_result.get("mean_confidence_by_error_bucket") or []
                ],
            ),
            "",
            "## City confidence drift",
            render_table(
                ["ICAO", "Sample", "Shift", "Overconf before", "Overconf after", "Weak sample"],
                [
                    [
                        row["segment_value"],
                        row["sample_size"],
                        metric_or_blank(row.get("avg_confidence_shift"), 2),
                        _pct(row.get("overconfidence_rate_before")),
                        _pct(row.get("overconfidence_rate_after")),
                        row["weak_sample_flag"],
                    ]
                    for row in calibration_result.get("city_level_confidence_drift") or []
                ],
            ),
            "",
            "## Regime confidence drift",
            render_table(
                ["Regime", "Sample", "Shift", "Overconf before", "Overconf after", "Weak sample"],
                [
                    [
                        row["segment_value"],
                        row["sample_size"],
                        metric_or_blank(row.get("avg_confidence_shift"), 2),
                        _pct(row.get("overconfidence_rate_before")),
                        _pct(row.get("overconfidence_rate_after")),
                        row["weak_sample_flag"],
                    ]
                    for row in calibration_result.get("regime_level_confidence_drift") or []
                ],
            ),
            "",
            "## Calibration rule",
            "- `D/F` verification rows are excluded from primary calibration evidence.",
        ]
    ) + "\n"


def build_upgrade_matrix_v2(action_rows: Sequence[Dict]) -> List[Dict]:
    rows = []
    for action in action_rows:
        candidate = CITY_UPGRADE_CANDIDATE.get(
            action["icao"],
            {"additional_source": "none yet", "verification_test": "keep collecting verification rows", "priority": action["severity"]},
        )
        rows.append(
            {
                "icao": action["icao"],
                "city": action["city"],
                "current_weakness": action["failure_type"],
                "source_fix_needed": action["fix_first"],
                "additional_source_needed": candidate["additional_source"],
                "verification_test": candidate["verification_test"],
                "priority": candidate["priority"],
                "decision_layer": action["decision_layer"],
            }
        )
    return rows


def flatten_backtest_suite(suite: Dict[str, object]) -> List[Dict]:
    rows = []
    summary = dict(suite.get("summary") or {})
    rows.append({"scope": "overall", "segment": "all", "segment_value": "all", **summary})
    rows.extend(suite.get("city_day_backtest") or [])
    rows.extend(suite.get("source_backtest") or [])
    rows.extend(suite.get("regime_backtest") or [])
    calibration = dict(suite.get("confidence_calibration_comparison") or {})
    rows.append(
        {
            "scope": "confidence_calibration",
            "segment": "before_after",
            "segment_value": "source_aware_adjustment",
            "row_count": calibration.get("row_count"),
            "avg_confidence_shift": calibration.get("avg_confidence_shift"),
            "overconfidence_rate_before": calibration.get("overconfidence_rate_before"),
            "overconfidence_rate_after": calibration.get("overconfidence_rate_after"),
            "underconfidence_rate_before": calibration.get("underconfidence_rate_before"),
            "underconfidence_rate_after": calibration.get("underconfidence_rate_after"),
        }
    )
    return rows


def build_daily_report(
    *,
    backfill_info: Dict[str, int],
    diagnostics_result: Dict[str, object],
    action_result: Dict[str, object],
    verification_rows: Sequence[Dict],
    suite: Dict[str, object],
    city_reliability_rows: Sequence[Dict],
    upgrade_rows: Sequence[Dict],
) -> str:
    calibration = suite.get("confidence_calibration_comparison") or {}
    top_p0 = [row["icao"] for row in action_result["action_rows"] if row["severity"] == "P0"]
    verified_top = sorted(
        city_reliability_rows,
        key=lambda item: (item.get("reliability_score") is None, -(item.get("reliability_score") or 0.0)),
    )[:5]
    lines = [
        "# Source quality daily report",
        "",
        "## Executive summary",
        f"- Verification rows currently stored: **{len(verification_rows)}**.",
        f"- Historical backfill appended this run: **{backfill_info['appended']}** rows.",
        f"- Highest-priority cities remain: **{', '.join(top_p0)}**.",
        f"- Confidence calibration comparison currently shows `overconfidence_rate` **{_pct(calibration.get('overconfidence_rate_before')) or 'n/a'} -> {_pct(calibration.get('overconfidence_rate_after')) or 'n/a'}**.",
        "",
        "## Verified reliability leaders / laggards",
        render_table(
            ["ICAO", "Weak source", "Reliability", "Bucket", "TAF support", "WU support", "False upside"],
            [
                [
                    row["icao"],
                    row["weak_source"],
                    metric_or_blank(row.get("reliability_score"), 2),
                    row.get("reliability_bucket"),
                    _pct(row.get("taf_support_rate")),
                    _pct(row.get("wu_support_rate")),
                    _pct(row.get("false_upside_after_closeout_rate")),
                ]
                for row in verified_top
            ],
        ),
        "",
        "## Source expansion recommendation snapshot",
        render_table(
            ["Source", "Recommendation", "Priority", "Expected uplift", "Best use case"],
            [
                [
                    row["source_name"],
                    row["recommendation"],
                    row["priority"],
                    row["expected_uplift"],
                    row["best_use_case"],
                ]
                for row in SOURCE_CANDIDATES
            ],
        ),
        "",
        "## Upgrade matrix v2",
        render_table(
            ["ICAO", "Weakness", "Source fix", "Additional source", "Verification test", "Priority"],
            [
                [
                    row["icao"],
                    row["current_weakness"],
                    row["source_fix_needed"],
                    row["additional_source_needed"],
                    row["verification_test"],
                    row["priority"],
                ]
                for row in upgrade_rows
            ],
        ),
        "",
        "## What changed operationally",
        "- `source_qc_contract` is now richer and verification-ready.",
        "- Nightly verification row schema is unified for runtime and historical backfill.",
        "- A verification-aware source backtest suite now exists with city/source/regime slices and confidence before/after comparison.",
        "- Additional sources are now evaluated under the rule: no adoption without a verification method and uplift hypothesis.",
    ]
    return "\n".join(lines) + "\n"
