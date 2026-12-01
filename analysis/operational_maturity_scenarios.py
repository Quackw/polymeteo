from __future__ import annotations

from typing import Dict, List, Sequence

from analysis.operational_maturity_activation import _live_rows
from analysis.operational_maturity_markdown import render_table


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
