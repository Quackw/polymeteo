from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Sequence

from analysis.operational_maturity_activation import (
    ACTIVATION_THRESHOLDS,
    P0_CITIES,
    _live_rows,
    _positive_support_rows,
    _usable_live_rows,
    build_confidence_activation_readiness,
)
from analysis.operational_maturity_markdown import _metric, _pct, render_table
from analysis.operational_maturity_scenarios import (
    _latest_by_city,
    build_source_stress_rows,
    build_verification_scenario_rows,
    render_source_stress_report,
    render_verification_scenario_library,
)


def render_confidence_activation_criteria(readiness: Dict[str, object]) -> str:
    return "\n".join(
        [
            "# Confidence calibration activation criteria",
            "",
            "## Hard criteria",
            "- `preview`: report-only and diagnostics-only; no confidence effect in live engine.",
            "- `shadow`: needs non-trivial live sample, bounded sparse-field exposure, and instability below the shadow tolerance.",
            "- `guarded_live`: needs stable live evidence on P0 cities/regimes, meaningful positive support, and bounded instability.",
            "- `broader_live`: needs broad cross-city/regime stability and low sparse-field dependence.",
            "",
            "## Threshold table",
            render_table(
                ["Stage", "Metric", "Threshold"],
                [
                    [stage, metric_name, threshold]
                    for stage, thresholds in ACTIVATION_THRESHOLDS.items()
                    for metric_name, threshold in thresholds.items()
                ],
            ),
            "",
            "## Current state",
            render_table(
                ["Metric", "Current", "Interpretation"],
                [
                    ["usable live sample overall", readiness["current_metrics"]["minimum_live_sample_overall"], "usable `A/B/C` live rows available now"],
                    ["minimum live sample by P0 city", readiness["current_metrics"]["minimum_live_sample_by_city"], "weakest P0 city live coverage"],
                    ["minimum live sample by regime", readiness["current_metrics"]["minimum_live_sample_by_regime"], "weakest regime coverage"],
                    ["max sparse-field ratio", _pct(readiness["current_metrics"]["max_sparse_field_tolerance"]), "worst sparse key-field share across live rows"],
                    ["max instability rate", _pct(readiness["current_metrics"]["max_instability_tolerance"]), "max of over/underconfidence + false-upside instability"],
                    ["positive support evidence", readiness["current_metrics"]["minimum_positive_support_evidence"], "live rows with verified positive support"],
                ],
            ),
            "",
            "## Decision rule",
            "- If sample stays small: keep `report-only`.",
            "- If support is mixed: allow at most `shadow`.",
            "- If support stabilizes on a P0 subset: allow `guarded_live` only for that subset, not globally.",
            "- If reliability stabilizes across cities and regimes: consider broader activation.",
        ]
    ) + "\n"


def render_confidence_rollout_plan(readiness: Dict[str, object]) -> str:
    readiness_rows = readiness.get("readiness_rows") or []
    stage_rows = [row for row in readiness_rows if row["metric_name"] == "stage_verdict"]
    return "\n".join(
        [
            "# Confidence calibration rollout plan",
            "",
            "## Rollout ladder",
            render_table(
                ["Stage", "Current status", "Meaning", "Operator posture"],
                [
                    [
                        row["rollout_stage"],
                        row["status"],
                        (
                            "Preview only"
                            if row["rollout_stage"] == "preview"
                            else "Shadow comparison only"
                            if row["rollout_stage"] == "shadow"
                            else "Guarded live on tightly scoped subset"
                            if row["rollout_stage"] == "guarded_live"
                            else "Broader live activation"
                        ),
                        (
                            "safe to keep report-only"
                            if row["rollout_stage"] == "preview"
                            else "do not change operator confidence yet"
                            if row["rollout_stage"] == "shadow"
                            else "only if evidence stays stable on allowed subset"
                            if row["rollout_stage"] == "guarded_live"
                            else "only after cross-city/regime stability"
                        ),
                    ]
                    for row in stage_rows
                ],
            ),
            "",
            "## Current overall verdict",
            f"- **{readiness.get('overall_verdict')}**.",
            "",
            "## Why not enable early",
            "- Do not enable on bootstrap-only evidence.",
            "- Do not enable if positive support is present only on weak sample rows.",
            "- Do not enable if sparse fields still dominate the evidence layer.",
            "- Do not enable globally from one or two improving cities.",
        ]
    ) + "\n"


def build_p0_decision_rows(
    *,
    watchlist_rows: Sequence[Dict],
    city_reliability_rows: Sequence[Dict],
    speci_auto_rows: Sequence[Dict],
    readiness: Dict[str, object],
) -> List[Dict]:
    watch_by_city = {row["icao"]: row for row in watchlist_rows}
    reliability_by_city = {row["icao"]: row for row in city_reliability_rows}
    pilot_by_city = {row["icao"]: row for row in speci_auto_rows}
    readiness_by_city = {row["icao"]: row for row in readiness.get("city_rows") or []}

    def _status_rank(status: str) -> int:
        return {"no-trade": 0, "low-trust": 1, "watch": 2, "improving": 3}.get(status, 9)

    rows = []
    for icao in P0_CITIES:
        watch = watch_by_city.get(icao, {})
        reliability = reliability_by_city.get(icao, {})
        pilot = pilot_by_city.get(icao, {})
        readiness_row = readiness_by_city.get(icao, {})
        latest_quality = watch.get("latest_verification_quality")
        evidence_state = watch.get("evidence_state") or "no_verified_rows"
        ops_tag = watch.get("ops_tag") or "watch"
        if ops_tag == "no-trade":
            recommended_status = "no-trade"
        elif evidence_state == "live_support_seen" and readiness_row.get("live_sample", 0) >= 2:
            recommended_status = "improving"
        elif ops_tag == "low-trust":
            recommended_status = "low-trust"
        else:
            recommended_status = "watch"
        live_evidence_readiness = (
            "none"
            if int(readiness_row.get("live_sample") or 0) == 0
            else "weak"
            if int(readiness_row.get("live_sample") or 0) < 2
            else "forming"
            if int(readiness_row.get("positive_support_live_rows") or 0) == 0
            else "support_seen"
        )
        likely_next_fixes = watch.get("tomorrow_action") or "continue live verification accumulation"
        rows.append(
            {
                "icao": icao,
                "latest_reliability_state": reliability.get("reliability_bucket"),
                "source_fragility": watch.get("current_weak_sources"),
                "evidence_strength": evidence_state,
                "live_evidence_readiness": live_evidence_readiness,
                "pilot_usefulness": pilot.get("recommendation"),
                "likely_next_fixes": likely_next_fixes,
                "tomorrow_action": watch.get("tomorrow_action"),
                "what_not_to_do": watch.get("decision_posture"),
                "readiness_for_calibration_uplift": (
                    "not_ready"
                    if int(readiness_row.get("live_sample") or 0) == 0
                    else "watch"
                    if int(readiness_row.get("positive_support_live_rows") or 0) == 0
                    else "candidate_subset_only"
                ),
                "recommended_status": recommended_status,
                "latest_verification_quality": latest_quality,
                "runtime_source_quality_grade": watch.get("runtime_source_quality_grade"),
                "usable_verified_sample": watch.get("usable_verified_sample"),
                "source_cause": watch.get("source_cause"),
                "live_sample": readiness_row.get("live_sample"),
                "positive_support_live_rows": readiness_row.get("positive_support_live_rows"),
                "sample_caution": readiness_row.get("sample_caution"),
            }
        )
    rows.sort(key=lambda row: (_status_rank(str(row.get("recommended_status"))), str(row.get("icao"))))
    return rows


def render_p0_decision_pack(rows: Sequence[Dict]) -> str:
    return "\n".join(
        [
            "# P0 city decision pack",
            "",
            "## Executive summary",
            "- This pack is operator-first: one line per P0 city, one status, one immediate action.",
            "- `no-trade` and `low-trust` are explicit operational states, not vague caution labels.",
            "- `improving` does not authorize broader calibration; it only marks cities where live evidence could soon matter.",
            "",
            render_table(
                ["ICAO", "Status", "Reliability", "Fragility", "Evidence", "Pilot", "Tomorrow action", "What not to do"],
                [
                    [
                        row["icao"],
                        row["recommended_status"],
                        row.get("latest_reliability_state"),
                        row.get("source_fragility"),
                        row.get("evidence_strength"),
                        row.get("pilot_usefulness"),
                        row.get("tomorrow_action"),
                        row.get("what_not_to_do"),
                    ]
                    for row in rows
                ],
            ),
            "",
            "## Calibration uplift readiness",
            render_table(
                ["ICAO", "Lift readiness", "Live sample", "Positive support", "Sample caution", "Source cause"],
                [
                    [
                        row["icao"],
                        row.get("readiness_for_calibration_uplift"),
                        row.get("live_sample"),
                        row.get("positive_support_live_rows"),
                        row.get("sample_caution"),
                        row.get("source_cause") or "-",
                    ]
                    for row in rows
                ],
            ),
        ]
    ) + "\n"


def render_p0_city_dossiers(rows: Sequence[Dict]) -> str:
    lines = [
        "# P0 city dossiers",
        "",
        "## Executive summary",
        "- These dossiers are operational: one status, one main weakness, one immediate action, one boundary on what not to do.",
        "- `no-trade` means source fragility is strong enough to block any aggressive confidence-driven interpretation.",
        "- `improving` is still evidence-limited and does not authorize broad calibration uplift.",
        "",
        render_table(
            ["ICAO", "Status", "Reliability", "Fragility", "Evidence", "Pilot", "Tomorrow action"],
            [
                [
                    row["icao"],
                    row["recommended_status"],
                    row.get("latest_reliability_state"),
                    row.get("source_fragility"),
                    row.get("evidence_strength"),
                    row.get("pilot_usefulness"),
                    row.get("tomorrow_action"),
                ]
                for row in rows
            ],
        ),
        "",
    ]
    for row in rows:
        lines.extend(
            [
                f"## {row['icao']}",
                f"- Current status: **{row.get('recommended_status')}**.",
                f"- Reliability state: **{row.get('latest_reliability_state') or 'unknown'}**.",
                f"- Source fragility: **{row.get('source_fragility') or 'not isolated yet'}**.",
                f"- Evidence strength: **{row.get('evidence_strength') or 'none'}**; live readiness: **{row.get('live_evidence_readiness')}**.",
                f"- Latest verification quality: **{row.get('latest_verification_quality') or 'n/a'}**; runtime source grade: **{row.get('runtime_source_quality_grade') or 'n/a'}**.",
                f"- Pilot usefulness: **{row.get('pilot_usefulness') or 'n/a'}**.",
                f"- Likely next fix: **{row.get('likely_next_fixes') or row.get('tomorrow_action') or 'continue accumulation'}**.",
                f"- Tomorrow action: **{row.get('tomorrow_action') or 'continue live verification accumulation'}**.",
                f"- What not to do: **{row.get('what_not_to_do') or 'do not force confidence uplift without evidence'}**.",
                f"- Calibration uplift readiness: **{row.get('readiness_for_calibration_uplift') or 'not_ready'}**.",
                "",
            ]
        )
    return "\n".join(lines) + "\n"


def render_operator_brief_style_guide() -> str:
    return "\n".join(
        [
            "# Operator brief style guide",
            "",
            "## Goal",
            "- The operator should understand tomorrow's posture in 30–60 seconds.",
            "",
            "## Rules",
            "- Lead with the tag: `no-trade`, `low-trust`, `caution`, `watch`, or `improving`.",
            "- One city = one main cause, one tomorrow action, one 'what not to do'.",
            "- Do not dump engineering counters unless they change a decision.",
            "- If evidence is bootstrap-only, say that plainly.",
            "- If there is no positive live support yet, do not imply growing trust.",
            "",
            "## Preferred wording",
            "- `no-trade: source stack still fragile; wait for fresh closeout evidence.`",
            "- `low-trust: use the brief, but do not let confidence drive aggressive action.`",
            "- `watch: evidence is thin, but not actively broken.`",
            "- `improving: early support exists, but still too small for calibration uplift.`",
            "",
            "## Anti-patterns",
            "- Avoid repeating the same cause in multiple sections.",
            "- Avoid vague wording like `monitor closely` without saying what to watch.",
            "- Avoid mixing bootstrap findings with verified support as if they were equal.",
        ]
    ) + "\n"


def build_trade_eligibility_rules(
    *,
    watchlist_rows: Sequence[Dict],
    readiness: Dict[str, object],
) -> List[Dict]:
    overall_verdict = readiness.get("overall_verdict") or "preview_only"
    rules = [
        {
            "rule_name": "hard_no_go_on_source_fragility",
            "trigger": "ops_tag=no-trade or latest verification grade in D/F",
            "trade_eligibility": "reject",
            "reason": "source stack is too weak for any confidence-driven action",
        },
        {
            "rule_name": "weak_evidence_lockout",
            "trigger": "evidence_state in backfill_only/live_row_no_positive_support_yet",
            "trade_eligibility": "reject",
            "reason": "verification maturity is not high enough for actionability",
        },
        {
            "rule_name": "sample_size_lockout",
            "trigger": "overall readiness stays preview_only or city live sample < 2",
            "trade_eligibility": "reject",
            "reason": "sample remains too small for safe trading-style interpretation",
        },
        {
            "rule_name": "source_fragility_caution",
            "trigger": "ops_tag=low-trust",
            "trade_eligibility": "watch_only",
            "reason": "brief can inform monitoring, not action",
        },
        {
            "rule_name": "future_guarded_subset_only",
            "trigger": "live_support_seen on city and readiness reaches at least shadow/guarded subset thresholds",
            "trade_eligibility": "future_subset_only",
            "reason": "possible future guarded enable after evidence hard gates pass",
        },
    ]
    for rule in rules:
        rule["current_system_state"] = overall_verdict
    return rules


def render_polymarket_readiness_framework(
    *,
    trade_rules: Sequence[Dict],
    watchlist_rows: Sequence[Dict],
    readiness: Dict[str, object],
) -> str:
    blocked_cities = [row["icao"] for row in watchlist_rows if row.get("ops_tag") in {"no-trade", "low-trust"}]
    return "\n".join(
        [
            "# Polymarket readiness framework",
            "",
            "## Principle",
            "- This framework does not trade. It maps source/evidence quality into future eligibility boundaries.",
            "",
            "## Current state",
            f"- Overall activation readiness: **{readiness.get('overall_verdict')}**.",
            f"- Cities currently blocked by source fragility or low trust: **{', '.join(blocked_cities) if blocked_cities else 'none'}**.",
            "",
            render_table(
                ["Rule", "Trigger", "Eligibility", "Reason", "Current state"],
                [
                    [
                        row["rule_name"],
                        row["trigger"],
                        row["trade_eligibility"],
                        row["reason"],
                        row["current_system_state"],
                    ]
                    for row in trade_rules
                ],
            ),
        ]
    ) + "\n"


def render_trade_no_go_conditions(trade_rules: Sequence[Dict]) -> str:
    no_go_rules = [row for row in trade_rules if row.get("trade_eligibility") == "reject"]
    return "\n".join(
        [
            "# Trade no-go conditions",
            "",
            "## No-go rules",
            *[f"- **{row['rule_name']}**: {row['trigger']} -> {row['reason']}." for row in no_go_rules],
        ]
    ) + "\n"


def build_stage_progress_rows(
    *,
    readiness: Dict[str, object],
    verification_rows: Sequence[Dict],
) -> List[Dict]:
    live_rows = _live_rows(verification_rows)
    usable_live_rows = _usable_live_rows(verification_rows)
    positive_support_rows = _positive_support_rows(usable_live_rows)
    current_stage = "stage_1_backfill_heavy"
    if len(live_rows) > 0:
        current_stage = "stage_2_mixed_evidence"
    if len(positive_support_rows) >= 4:
        current_stage = "stage_3_live_verified_support"
    if readiness.get("overall_verdict") in {"shadow_ready", "guarded_live_candidate", "broader_live_candidate"}:
        current_stage = "stage_4_guarded_calibration"
    stage_rows = [
        {
            "stage_id": "stage_1_backfill_heavy",
            "stage_name": "stage 1 — backfill-heavy",
            "gate": "verification exists but live rows are absent or negligible",
            "status": "current" if current_stage == "stage_1_backfill_heavy" else "completed",
        },
        {
            "stage_id": "stage_2_mixed_evidence",
            "stage_name": "stage 2 — mixed evidence",
            "gate": "live rows start to appear, but sparse fields and weak samples still dominate",
            "status": "current" if current_stage == "stage_2_mixed_evidence" else "next" if current_stage == "stage_1_backfill_heavy" else "completed",
        },
        {
            "stage_id": "stage_3_live_verified_support",
            "stage_name": "stage 3 — live verified support",
            "gate": "positive live support rows exist across more than one city/regime",
            "status": "current" if current_stage == "stage_3_live_verified_support" else "next" if current_stage in {"stage_1_backfill_heavy", "stage_2_mixed_evidence"} else "completed",
        },
        {
            "stage_id": "stage_4_guarded_calibration",
            "stage_name": "stage 4 — guarded calibration",
            "gate": "shadow/guarded readiness passes on evidence-based thresholds",
            "status": "current" if current_stage == "stage_4_guarded_calibration" else "future",
        },
        {
            "stage_id": "stage_5_selective_trade_readiness",
            "stage_name": "stage 5 — selective trade readiness",
            "gate": "source fragility lockouts are stable and city/regime evidence is strong enough for selective future mapping",
            "status": "future",
        },
        {
            "stage_id": "stage_6_production_grade_operational_tool",
            "stage_name": "stage 6 — production-grade operational tool",
            "gate": "cross-city verified reliability, mature calibration governance, and stable operator outputs",
            "status": "future",
        },
    ]
    return stage_rows


def render_evidence_maturity_roadmap(stage_rows: Sequence[Dict]) -> str:
    current = next((row for row in stage_rows if row.get("status") == "current"), None)
    return "\n".join(
        [
            "# Evidence maturity roadmap",
            "",
            f"- Current stage: **{current.get('stage_name') if current else 'unknown'}**.",
            "",
            render_table(
                ["Stage", "Gate", "Status"],
                [
                    [
                        row["stage_name"],
                        row["gate"],
                        row["status"],
                    ]
                    for row in stage_rows
                ],
            ),
        ]
    ) + "\n"


def build_speci_auto_success_metrics(speci_auto_rows: Sequence[Dict]) -> List[Dict]:
    rows = []
    for row in speci_auto_rows:
        recommendation = str(row.get("recommendation") or "")
        rows.append(
            {
                "icao": row["icao"],
                "source_name": "SPECI/AUTO",
                "success_metric": "live_closeout_capture_gain",
                "target": ">=1 earlier closeout-support event vs standard METAR on city/regime watchlist",
                "measurement": "compare closeout confirmation timing and observation freshness before/after pilot",
                "enabled_when": recommendation in {"adopt", "pilot"},
            }
        )
        rows.append(
            {
                "icao": row["icao"],
                "source_name": "SPECI/AUTO",
                "success_metric": "observation_trust_uplift",
                "target": "higher observation_trust_score on quick-change / closeout cycles without increasing source conflicts",
                "measurement": "delta in source_qc freshness + trust vs baseline cycles",
                "enabled_when": recommendation in {"adopt", "pilot"},
            }
        )
        rows.append(
            {
                "icao": row["icao"],
                "source_name": "SPECI/AUTO",
                "success_metric": "verified_forecast_support",
                "target": "live verified row shows better support or reduced false-upside after closeout",
                "measurement": "compare live verification rows before/after pilot on target city/regime",
                "enabled_when": recommendation in {"adopt", "pilot"},
            }
        )
    return rows


def render_speci_auto_reeval_plan(speci_auto_rows: Sequence[Dict]) -> str:
    return "\n".join(
        [
            "# SPECI / AUTO re-evaluation plan",
            "",
            "## Exact source path",
            "- Primary path: official AviationWeather Data API / METAR data feed for raw METAR/SPECI/AUTO observations.",
            "- Secondary optional path: WIFS only if approved access is needed for richer aviation feeds.",
            "",
            "## Re-evaluation trigger",
            "- Re-run the pilot assessment after at least **4 new live rows overall** and at least **1 live closeout row** on any pilot-target P0 city.",
            "- Re-run earlier if `RJTT`, `UUWW`, `EGLC`, or `LLBG` shows an obvious closeout-cadence gap that SPECI/AUTO would plausibly close.",
            "",
            "## Success rule",
            "- `adopt`: pilot shows measurable closeout/observation-trust uplift on live rows without creating extra source conflicts.",
            "- `defer`: source is available but live rows still do not show verified support.",
            "- `reject`: source path adds complexity or noise without verified operational gain.",
            "",
            "## Terms / access rule",
            "- Do not move beyond pilot scope without staying on the official source path and documenting access constraints.",
        ]
    ) + "\n"


def build_nightly_artifact_integrity_rows(expected_paths: Dict[str, Path]) -> List[Dict]:
    rows = []
    for artifact_name, path in expected_paths.items():
        exists = path.exists()
        size = path.stat().st_size if exists else 0
        status = "ok" if exists and size > 0 else "missing"
        rows.append(
            {
                "artifact_name": artifact_name,
                "path": str(path),
                "exists": exists,
                "size_bytes": size,
                "status": status,
            }
        )
    return rows


def render_nightly_package_run_report(
    *,
    integrity_rows: Sequence[Dict],
    generation_time_utc: str,
    summary_status: str,
) -> str:
    missing = [row for row in integrity_rows if row["status"] != "ok"]
    return "\n".join(
        [
            "# Nightly package run report",
            "",
            f"- Generated at: **{generation_time_utc}**",
            f"- Summary status: **{summary_status}**",
            f"- Artifact completeness: **{len(integrity_rows) - len(missing)}/{len(integrity_rows)} present**",
            "",
            render_table(
                ["Artifact", "Status", "Size", "Path"],
                [
                    [
                        row["artifact_name"],
                        row["status"],
                        row["size_bytes"],
                        row["path"],
                    ]
                    for row in integrity_rows
                ],
            ),
            "",
            "## Interpretation",
            "- `ok` means file exists and is non-empty after the nightly run.",
            "- `missing` means the package has a silent hole and should not be treated as complete.",
        ]
    ) + "\n"
