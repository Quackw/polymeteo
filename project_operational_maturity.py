from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Sequence


P0_CITIES = ["RJTT", "ZSPD", "UUWW", "EFHK", "LTFM", "EGLC", "LTAC", "LLBG"]
KEY_SUPPORT_FIELDS = [
    "taf_support_flag",
    "wu_supported_flag",
    "pws_supported_flag",
    "nearby_supported_flag",
    "peak_timing_error",
]


ACTIVATION_THRESHOLDS = {
    "preview": {
        "minimum_live_sample_overall": 0,
        "minimum_live_sample_by_city": 0,
        "minimum_live_sample_by_regime": 0,
        "max_sparse_field_tolerance": 1.0,
        "max_instability_tolerance": 1.0,
        "minimum_positive_support_evidence": 0,
    },
    "shadow": {
        "minimum_live_sample_overall": 8,
        "minimum_live_sample_by_city": 1,
        "minimum_live_sample_by_regime": 2,
        "max_sparse_field_tolerance": 0.85,
        "max_instability_tolerance": 0.35,
        "minimum_positive_support_evidence": 2,
    },
    "guarded_live": {
        "minimum_live_sample_overall": 20,
        "minimum_live_sample_by_city": 2,
        "minimum_live_sample_by_regime": 3,
        "max_sparse_field_tolerance": 0.55,
        "max_instability_tolerance": 0.22,
        "minimum_positive_support_evidence": 6,
    },
    "broader_live": {
        "minimum_live_sample_overall": 40,
        "minimum_live_sample_by_city": 3,
        "minimum_live_sample_by_regime": 5,
        "max_sparse_field_tolerance": 0.30,
        "max_instability_tolerance": 0.15,
        "minimum_positive_support_evidence": 14,
    },
}


def _rate(num: int, den: int):
    if den <= 0:
        return None
    return round(num / den, 3)


def _pct(value):
    if value in (None, ""):
        return ""
    return f"{float(value) * 100:.1f}%"


def _metric(value, digits: int = 2):
    if value in (None, ""):
        return ""
    return f"{float(value):.{digits}f}"


def _sample_caution(sample_size: int) -> str:
    if sample_size >= 12:
        return "strong"
    if sample_size >= 6:
        return "limited"
    if sample_size >= 1:
        return "weak"
    return "none"


def render_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    rows = list(rows)
    if not rows:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def _live_rows(rows: Sequence[Dict]) -> List[Dict]:
    return [row for row in rows if not str(row.get("row_id") or "").startswith("backfill:")]


def _usable_live_rows(rows: Sequence[Dict]) -> List[Dict]:
    return [
        row for row in _live_rows(rows)
        if str(row.get("verification_quality_grade") or "").upper() in {"A", "B", "C"}
    ]


def _positive_support_rows(rows: Sequence[Dict]) -> List[Dict]:
    return [
        row for row in rows
        if any(
            row.get(flag) is True
            for flag in ("taf_support_flag", "wu_supported_flag", "pws_supported_flag", "nearby_supported_flag")
        )
    ]


def _max_sparse_ratio(rows: Sequence[Dict]) -> float:
    if not rows:
        return 1.0
    ratios = []
    for field in KEY_SUPPORT_FIELDS:
        missing = sum(1 for row in rows if row.get(field) is None)
        ratios.append(missing / len(rows))
    return round(max(ratios), 3) if ratios else 1.0


def _instability_rate(rows: Sequence[Dict], calibration_result: Dict[str, object]) -> float:
    if not rows:
        return 1.0
    rates = []
    overall = calibration_result.get("overall") or {}
    for key in ("overconfidence_rate_after", "underconfidence_rate_after"):
        value = overall.get(key)
        if value is not None:
            rates.append(float(value))
    false_upside = _rate(sum(1 for row in rows if row.get("false_upside_after_closeout_flag")), len(rows))
    if false_upside is not None:
        rates.append(float(false_upside))
    return round(max(rates), 3) if rates else 1.0


def build_confidence_activation_readiness(
    *,
    verification_rows: Sequence[Dict],
    calibration_result: Dict[str, object],
    city_reliability_rows: Sequence[Dict],
) -> Dict[str, object]:
    live_rows = _live_rows(verification_rows)
    usable_live_rows = _usable_live_rows(verification_rows)
    positive_support_rows = _positive_support_rows(usable_live_rows)
    live_by_city = Counter(str(row.get("icao") or "") for row in usable_live_rows)
    live_by_regime = Counter(str(row.get("issued_phase") or "unknown") for row in usable_live_rows)
    p0_live_city_counts = {city: live_by_city.get(city, 0) for city in P0_CITIES}

    minimum_live_sample_by_city = min(p0_live_city_counts.values()) if p0_live_city_counts else 0
    minimum_live_sample_by_regime = min(live_by_regime.values()) if live_by_regime else 0
    max_sparse_field_tolerance = _max_sparse_ratio(live_rows)
    instability_tolerance = _instability_rate(usable_live_rows, calibration_result)
    positive_support_count = len(positive_support_rows)
    positive_support_cities = sorted({str(row.get("icao") or "") for row in positive_support_rows})

    current_metrics = {
        "minimum_live_sample_overall": len(usable_live_rows),
        "minimum_live_sample_by_city": minimum_live_sample_by_city,
        "minimum_live_sample_by_regime": minimum_live_sample_by_regime,
        "max_sparse_field_tolerance": max_sparse_field_tolerance,
        "max_instability_tolerance": instability_tolerance,
        "minimum_positive_support_evidence": positive_support_count,
    }

    readiness_rows = []
    for stage, thresholds in ACTIVATION_THRESHOLDS.items():
        all_pass = True
        for metric_name, threshold in thresholds.items():
            current_value = current_metrics.get(metric_name)
            if metric_name.startswith("max_"):
                passed = current_value is not None and float(current_value) <= float(threshold)
            else:
                passed = current_value is not None and float(current_value) >= float(threshold)
            all_pass = all_pass and passed
            readiness_rows.append(
                {
                    "rollout_stage": stage,
                    "metric_name": metric_name,
                    "current_value": current_value,
                    "threshold_value": threshold,
                    "passes": passed,
                    "status": "ready" if passed else "blocked",
                }
            )
        readiness_rows.append(
            {
                "rollout_stage": stage,
                "metric_name": "stage_verdict",
                "current_value": "ready" if all_pass else "blocked",
                "threshold_value": "all criteria must pass",
                "passes": all_pass,
                "status": "ready" if all_pass else "blocked",
            }
        )

    city_reliability_by_icao = {row["icao"]: row for row in city_reliability_rows}
    city_rows = []
    for icao in P0_CITIES:
        city_rel = city_reliability_by_icao.get(icao, {})
        city_rows.append(
            {
                "icao": icao,
                "live_sample": live_by_city.get(icao, 0),
                "positive_support_live_rows": sum(1 for row in positive_support_rows if str(row.get("icao") or "") == icao),
                "reliability_bucket": city_rel.get("reliability_bucket"),
                "sample_caution": _sample_caution(int(live_by_city.get(icao, 0) or 0)),
            }
        )

    stage_ready = {
        row["rollout_stage"]: bool(row["passes"])
        for row in readiness_rows
        if row["metric_name"] == "stage_verdict"
    }
    if stage_ready.get("broader_live"):
        overall_verdict = "broader_live_candidate"
    elif stage_ready.get("guarded_live"):
        overall_verdict = "guarded_live_candidate"
    elif stage_ready.get("shadow"):
        overall_verdict = "shadow_ready"
    else:
        overall_verdict = "preview_only"

    return {
        "current_metrics": current_metrics,
        "positive_support_cities": positive_support_cities,
        "readiness_rows": readiness_rows,
        "city_rows": city_rows,
        "overall_verdict": overall_verdict,
    }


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


def _latest_by_city(rows: Sequence[Dict]) -> Dict[str, Dict]:
    latest = {}
    for row in rows:
        latest[str(row.get("icao") or "")] = row
    return latest


def build_verification_scenario_rows(
    *,
    verification_rows: Sequence[Dict],
    watchlist_rows: Sequence[Dict],
    speci_auto_rows: Sequence[Dict],
) -> List[Dict]:
    latest_by_city = _latest_by_city(verification_rows)
    watch_by_city = {row["icao"]: row for row in watchlist_rows}
    pilot_by_city = {row["icao"]: row for row in speci_auto_rows}

    def _cities_matching(predicate) -> List[str]:
        cities = []
        for icao, latest in latest_by_city.items():
            watch = watch_by_city.get(icao, {})
            pilot = pilot_by_city.get(icao, {})
            if predicate(icao, latest, watch, pilot):
                cities.append(icao)
        return sorted(cities)

    scenarios = [
        {
            "scenario_name": "stale observation day",
            "definition": "Airport observations are old enough to weaken trust even if the source is technically alive.",
            "trigger": "METAR age at issue >= 30 min or watchlist stale_risk=high",
            "risk": "confidence can look cleaner than the observation base deserves",
            "expected_system_behavior": "downgrade confidence, tag city as no-trade/low-trust, avoid upside language",
            "what_not_to_do": "do not read stale observations as fresh support",
            "cities_affected": _cities_matching(lambda _icao, latest, watch, _pilot: (latest.get("metar_age_at_issue") or 0) >= 30 or watch.get("stale_risk") == "high"),
        },
        {
            "scenario_name": "weak TAF support",
            "definition": "TAF is present but not verified as supportive, or support field is still sparse.",
            "trigger": "taf_present_at_issue=True and taf_support_flag is not True",
            "risk": "TAF gets overstated in explanation without verified backing",
            "expected_system_behavior": "move TAF into risk/supporting context rather than core trust uplift",
            "what_not_to_do": "do not treat mere TAF presence as verified support",
            "cities_affected": _cities_matching(lambda _icao, latest, _watch, _pilot: bool(latest.get("taf_present_at_issue")) and latest.get("taf_support_flag") is not True),
        },
        {
            "scenario_name": "WU/PWS unsupported",
            "definition": "Local live source exists, but no verified support confirms that it improved the read.",
            "trigger": "wu_supported_flag / pws_supported_flag is missing or false while city depends on local live stack",
            "risk": "local-source trust outruns evidence",
            "expected_system_behavior": "keep WU/PWS as supporting context only and surface weak-evidence wording",
            "what_not_to_do": "do not convert WU/PWS presence into confidence uplift by itself",
            "cities_affected": _cities_matching(lambda icao, latest, watch, _pilot: ("WU" in str(watch.get("current_weak_sources") or "") or "PWS" in str(watch.get("current_weak_sources") or "")) and latest.get("wu_supported_flag") is not True and latest.get("pws_supported_flag") is not True),
        },
        {
            "scenario_name": "nearby conflict",
            "definition": "Nearby-station stack is sparse or disagreeing with airport truth.",
            "trigger": "nearby_supported_flag is not True or weak source includes nearby",
            "risk": "consensus can look informative while actually increasing ambiguity",
            "expected_system_behavior": "treat nearby as mixed evidence and keep operator posture conservative",
            "what_not_to_do": "do not let nearby disagreement create false precision",
            "cities_affected": _cities_matching(lambda _icao, latest, watch, _pilot: latest.get("nearby_supported_flag") is not True and "nearby" in str(watch.get("current_weak_sources") or "").lower()),
        },
        {
            "scenario_name": "high model spread",
            "definition": "Model stack disagrees enough that forecast shape is fragile even if live observations are fresh.",
            "trigger": "model_spread_at_issue >= 2.5 or spread risk=high",
            "risk": "forecast_max story becomes unstable across sources/regimes",
            "expected_system_behavior": "downgrade confidence and prefer safer operator stance",
            "what_not_to_do": "do not let a single model or average hide wide disagreement",
            "cities_affected": _cities_matching(lambda _icao, latest, watch, _pilot: (latest.get("model_spread_at_issue") or 0) >= 2.5 or watch.get("current_spread_risk") == "high"),
        },
        {
            "scenario_name": "closeout day",
            "definition": "Day is already in post-peak/closeout semantics, so fact-first handling must dominate.",
            "trigger": "past_peak_at_issue=True or closeout_mode_at_issue=True",
            "risk": "false upside after closeout",
            "expected_system_behavior": "use closeout wording only; treat residual forecast upside as conflict/risk",
            "what_not_to_do": "do not talk about renewed growth after closeout",
            "cities_affected": _cities_matching(lambda _icao, latest, _watch, _pilot: bool(latest.get("past_peak_at_issue")) or bool(latest.get("closeout_mode_at_issue"))),
        },
        {
            "scenario_name": "false peak risk",
            "definition": "System still sees upside after effective peak/closeout.",
            "trigger": "false_upside_after_closeout_flag=True or forecast-above-daymax conflict appears after peak",
            "risk": "card/trading path can overstate remaining upside",
            "expected_system_behavior": "send the signal into conflict flags and block uplift",
            "what_not_to_do": "do not let post-peak forecast value become the displayed active scenario",
            "cities_affected": _cities_matching(lambda _icao, latest, _watch, _pilot: bool(latest.get("false_upside_after_closeout_flag")) or "forecast_above_daymax_after_peak" in set(latest.get("source_conflict_flags_at_issue") or [])),
        },
        {
            "scenario_name": "late update risk",
            "definition": "Useful source arrives too late to stabilize the decision path before closeout.",
            "trigger": "stale or unchanged observation state near operational decision window",
            "risk": "operator may mistake absence of new data for confirmation",
            "expected_system_behavior": "explicitly say evidence is late/unchanged and keep posture conservative",
            "what_not_to_do": "do not treat unchanged publish state as a fresh confirmation",
            "cities_affected": _cities_matching(lambda _icao, latest, watch, _pilot: watch.get("stale_risk") in {"medium", "high"}),
        },
        {
            "scenario_name": "no-trade regime",
            "definition": "Source fragility is strong enough to block any aggressive confidence-driven interpretation.",
            "trigger": "watchlist tag=no-trade",
            "risk": "weak evidence still being read as actionable",
            "expected_system_behavior": "surface explicit no-trade tag and short operator boundary",
            "what_not_to_do": "do not override the tag just because a single source looks cleaner",
            "cities_affected": _cities_matching(lambda _icao, _latest, watch, _pilot: watch.get("ops_tag") == "no-trade"),
        },
        {
            "scenario_name": "pilot source available but not verified",
            "definition": "Candidate source fits the city/regime, but live verified uplift is not there yet.",
            "trigger": "pilot recommendation in adopt/pilot and after_verified_uplift_state is pending",
            "risk": "source expansion by enthusiasm instead of evidence",
            "expected_system_behavior": "keep the source in pilot mode and define next checkpoint",
            "what_not_to_do": "do not promote candidate source to trusted support before live rows confirm it",
            "cities_affected": _cities_matching(lambda _icao, _latest, _watch, pilot: str(pilot.get("recommendation") or "") in {"adopt", "pilot"} and str(pilot.get("after_verified_uplift_state") or "") == "pending_live_verified_rows"),
        },
        {
            "scenario_name": "source-fit without forecast uplift",
            "definition": "Source availability/use-case fit is real, but forecast improvement is still unproven.",
            "trigger": "pilot verdict explicitly says availability/support fit without verified forecast uplift",
            "risk": "operator confuses better source access with better forecast quality",
            "expected_system_behavior": "report availability uplift separately from forecast uplift",
            "what_not_to_do": "do not count source-fit as forecast verification",
            "cities_affected": _cities_matching(lambda _icao, _latest, _watch, pilot: "not yet verified" in str(pilot.get("uplift_verdict") or "")),
        },
        {
            "scenario_name": "mixed evidence state",
            "definition": "Different cities/regimes sit on different evidence layers, so the package cannot be summarized with one generic trust message.",
            "trigger": "watchlist contains both bootstrap-only and live-but-no-positive-support states",
            "risk": "flat reporting hides city-level divergence",
            "expected_system_behavior": "keep city-level tags and avoid flattening to one global trust story",
            "what_not_to_do": "do not present bootstrap and verified evidence as equally mature",
            "cities_affected": sorted({row["icao"] for row in watchlist_rows if row.get("evidence_state") in {"backfill_only", "live_row_no_positive_support_yet", "live_support_seen"}}),
        },
    ]
    for scenario in scenarios:
        cities = scenario["cities_affected"]
        scenario["current_signal"] = "active" if cities else "not_seen"
        scenario["city_count"] = len(cities)
        scenario["cities_affected"] = ", ".join(cities) if cities else "-"
    return scenarios


def render_verification_scenario_library(rows: Sequence[Dict]) -> str:
    return "\n".join(
        [
            "# Verification scenario library",
            "",
            "## Goal",
            "- Verification and operations should react to concrete regimes and failure classes, not only to global averages.",
            "",
            render_table(
                ["Scenario", "Trigger", "Risk", "Expected behavior", "What not to do", "Current signal", "Cities"],
                [
                    [
                        row["scenario_name"],
                        row["trigger"],
                        row["risk"],
                        row["expected_system_behavior"],
                        row["what_not_to_do"],
                        row["current_signal"],
                        row["cities_affected"],
                    ]
                    for row in rows
                ],
            ),
        ]
    ) + "\n"


def build_source_stress_rows(
    *,
    watchlist_rows: Sequence[Dict],
    readiness: Dict[str, object],
    verification_rows: Sequence[Dict],
) -> List[Dict]:
    latest_by_city = _latest_by_city(verification_rows)
    live_rows = _live_rows(verification_rows)
    readiness_by_city = {row["icao"]: row for row in readiness.get("city_rows") or []}
    cases = [
        {
            "stress_case": "source missing",
            "failure_mode": "station cycle lacks expected source payload",
            "current_exposure": "moderate",
            "expected_guardrail": "fallback + low-trust/no-trade tag instead of silent optimism",
            "current_status": "guarded",
            "recommendation": "keep source_quality_grade and alerts visible in digest/watchlist",
        },
        {
            "stress_case": "source stale",
            "failure_mode": "airport/live source is alive but too old",
            "current_exposure": "high" if any(row.get("stale_risk") == "high" for row in watchlist_rows) else "moderate",
            "expected_guardrail": "confidence downgrade and explicit stale wording",
            "current_status": "guarded_but_live_sample_missing",
            "recommendation": "use no-trade/low-trust rather than letting stale observations read as support",
        },
        {
            "stress_case": "source conflict",
            "failure_mode": "airport, nearby, WU, or forecast semantics disagree",
            "current_exposure": "high" if any(latest.get("source_conflict_flags_at_issue") for latest in latest_by_city.values()) else "moderate",
            "expected_guardrail": "conflict flags feed operator posture and confidence reasons",
            "current_status": "guarded",
            "recommendation": "keep conflicts visible in watchlist and do not flatten them in digest",
        },
        {
            "stress_case": "tiny sample",
            "failure_mode": "support looks promising but sample is too small",
            "current_exposure": "high" if len(live_rows) < 8 else "moderate",
            "expected_guardrail": "report-only or shadow-only, never broad enable",
            "current_status": "guarded",
            "recommendation": "hold v3 in preview/shadow until live sample gates pass",
        },
        {
            "stress_case": "false positive uplift",
            "failure_mode": "source-fit gets mistaken for verified forecast uplift",
            "current_exposure": "high",
            "expected_guardrail": "separate source-fit from forecast uplift in pilot reports",
            "current_status": "guarded",
            "recommendation": "keep pilot verdicts explicit: availability uplift yes, forecast uplift pending",
        },
        {
            "stress_case": "pilot unavailable",
            "failure_mode": "candidate source exists on paper but no practical runtime path is ready",
            "current_exposure": "moderate",
            "expected_guardrail": "defer activation and keep expected gain hypothesis only",
            "current_status": "guarded",
            "recommendation": "do not move beyond pilot scope without source-path + terms + checkpoint",
        },
        {
            "stress_case": "broken closeout trigger",
            "failure_mode": "live row writer misses the local-day close boundary",
            "current_exposure": "historical_high_current_waiting",
            "expected_guardrail": "finalize-before-reset and protected midnight thread",
            "current_status": "patched_waiting_for_real_rollover",
            "recommendation": "verify next real live rows instead of masking gap in reports",
        },
        {
            "stress_case": "weak evidence but high confidence",
            "failure_mode": "confidence narrative outruns verification maturity",
            "current_exposure": "moderate",
            "expected_guardrail": "confidence_reason points to source weakness and sample caution",
            "current_status": "partially_guarded",
            "recommendation": "keep calibration bounded and report-only until live evidence matures",
        },
        {
            "stress_case": "city fragility with conflicting nearby support",
            "failure_mode": "local city stack is noisy and nearby consensus is not trustworthy",
            "current_exposure": "high" if any("nearby" in str(row.get("current_weak_sources") or "").lower() for row in watchlist_rows) else "moderate",
            "expected_guardrail": "city-level no-trade/low-trust tags and operator action",
            "current_status": "guarded",
            "recommendation": "treat nearby as mixed support, not as auto-consensus",
        },
    ]
    for case in cases:
        case["live_readiness"] = readiness.get("overall_verdict")
    return cases


def render_source_stress_report(rows: Sequence[Dict]) -> str:
    return "\n".join(
        [
            "# Source stress test report",
            "",
            "## Goal",
            "- Stress cases answer where the current evidence/ops layer is resilient and where it could still mislead operators.",
            "",
            render_table(
                ["Stress case", "Failure mode", "Exposure", "Expected guardrail", "Current status", "Recommendation"],
                [
                    [
                        row["stress_case"],
                        row["failure_mode"],
                        row["current_exposure"],
                        row["expected_guardrail"],
                        row["current_status"],
                        row["recommendation"],
                    ]
                    for row in rows
                ],
            ),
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
