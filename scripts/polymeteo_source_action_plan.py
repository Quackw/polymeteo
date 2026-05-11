from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, Iterable, List, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import metric_or_blank, write_csv
from scripts.polymeteo_source_reliability_diagnostics import run_diagnostics


REPORT_PATH = Path("reports/analysis/polymeteo_source_action_plan.md")
ACTION_MATRIX_CSV_PATH = Path("reports/analysis/polymeteo_source_action_matrix.csv")
REMEDIATION_CSV_PATH = Path("reports/analysis/polymeteo_source_remediation_plan.csv")
PRIORITY_CSV_PATH = Path("reports/analysis/polymeteo_source_priority_ladder.csv")


CITY_ORDER = [
    "RJTT",
    "ZSPD",
    "UUWW",
    "EFHK",
    "EDDM",
    "LTFM",
    "EGLC",
    "LTAC",
    "LEMD",
    "LFPB",
    "EHAM",
    "EPWA",
    "LLBG",
]


CITY_ACTION_OVERRIDES: Dict[str, Dict[str, str]] = {
    "RJTT": {
        "weak_source": "models",
        "secondary_weak_source": "METAR",
        "failure_type": "wide spread; stale data",
        "severity": "P0",
        "fix_first": "Harden model-spread downgrade and add Tokyo stale-METAR alerting before trusting live upside.",
        "why_important": "Tokyo already combines the highest METAR staleness with one of the widest model spreads, so both Tmax and timing can drift together.",
        "expected_impact": "Cleaner Tmax base, safer late-day closeout, fewer false live-support narratives.",
        "decision_layer": "today-card Tmax, trading closeout confidence, timing risk",
    },
    "ZSPD": {
        "weak_source": "nowcast",
        "secondary_weak_source": "WU",
        "failure_type": "unreliable nowcast; weak WU evidence",
        "severity": "P0",
        "fix_first": "Start nightly nowcast hit/miss accounting and log WU-vs-airport support on each closeout.",
        "why_important": "Shanghai shows high alert-rate pressure and stale-heavy live history, so timing warnings can overpower a weak source base.",
        "expected_impact": "Less false risk escalation, better timing language, safer confidence downgrade on weak source regimes.",
        "decision_layer": "timing block, risk triggers, confidence_reason",
    },
    "UUWW": {
        "weak_source": "nowcast",
        "secondary_weak_source": "METAR",
        "failure_type": "unreliable nowcast; stale data",
        "severity": "P0",
        "fix_first": "Verify nowcast alerts against realized weather and downgrade unsupported high-alert loops in Moscow.",
        "why_important": "Moscow has the noisiest bootstrap nowcast regime, so timing/risk copy can become more confident than the evidence.",
        "expected_impact": "Sharper risk block, fewer noisy alerts, better trust in trading snapshot timing.",
        "decision_layer": "risk and timing, trading snapshot trust",
    },
    "EFHK": {
        "weak_source": "models",
        "secondary_weak_source": "TAF",
        "failure_type": "wide spread; weak TAF evidence",
        "severity": "P0",
        "fix_first": "Add per-city model reliability weighting for Helsinki and start TAF-support verification rows immediately.",
        "why_important": "Helsinki has the widest bootstrap model spread and enough closeout history to make model uncertainty operationally visible already.",
        "expected_impact": "More realistic Tmax base/risk separation and cleaner confidence penalties when ensemble disagreement spikes.",
        "decision_layer": "Tmax base, risk scenario, confidence",
    },
    "EDDM": {
        "weak_source": "WU",
        "secondary_weak_source": "nowcast",
        "failure_type": "weak WU evidence; low coverage",
        "severity": "P1",
        "fix_first": "Start writing WU support/divergence into nightly verification rows before trusting Munich live-resolution advantages.",
        "why_important": "Munich is a WU-driven city with only one closeout day, so source trust is almost entirely unverified today.",
        "expected_impact": "Prevents over-reading one good live source day as proof of stable source quality.",
        "decision_layer": "live-resolution trust, confidence_reason",
    },
    "LTFM": {
        "weak_source": "nowcast",
        "secondary_weak_source": "TAF",
        "failure_type": "unreliable nowcast; weak TAF evidence",
        "severity": "P0",
        "fix_first": "Add Istanbul nowcast verification loop and surface weak TAF support explicitly when timing risk rises.",
        "why_important": "Istanbul already shows high Tmax error with frequent nowcast alerting, so unsupported timing risk can distort both card and trade decisions.",
        "expected_impact": "Fewer false timing alarms and clearer separation between weather risk and source noise.",
        "decision_layer": "timing, confidence, trade timing",
    },
    "EGLC": {
        "weak_source": "PWS/nearby",
        "secondary_weak_source": "nowcast",
        "failure_type": "consensus conflict; weak PWS evidence",
        "severity": "P0",
        "fix_first": "Verify PWS support on closeout and downgrade London nearby/PWS stories when consensus is mixed.",
        "why_important": "London uses a special WU+PWS stack, so local hotspot noise can masquerade as real edge if consensus is not verified.",
        "expected_impact": "Safer live narration, fewer local-heat false positives, better observation trust score.",
        "decision_layer": "current conditions, observation trust, confidence",
    },
    "LTAC": {
        "weak_source": "nowcast",
        "secondary_weak_source": "WU",
        "failure_type": "unreliable nowcast; weak WU evidence",
        "severity": "P0",
        "fix_first": "Add Ankara-specific nowcast verification and keep history-weighted mode from outrunning weak live-source confirmation.",
        "why_important": "Ankara is both operationally important and special-cased, so source weakness there can bleed directly into the city’s history-weighted confidence story.",
        "expected_impact": "Safer history-weighted confidence and cleaner separation between live support and historical realism.",
        "decision_layer": "history-weighted confidence, timing, closeout trust",
    },
    "LEMD": {
        "weak_source": "WU",
        "secondary_weak_source": "TAF",
        "failure_type": "weak WU evidence; low coverage",
        "severity": "P1",
        "fix_first": "Start Madrid WU verification rows and only then decide whether WU materially improves the live-resolution path.",
        "why_important": "Madrid’s bootstrap quality looks calm, but there are too few closeout days to trust the WU-resolution edge.",
        "expected_impact": "Prevents premature trust upgrades on a low-sample city.",
        "decision_layer": "live-resolution trust, tomorrow support",
    },
    "LFPB": {
        "weak_source": "WU",
        "secondary_weak_source": "models",
        "failure_type": "weak WU evidence; low coverage",
        "severity": "P1",
        "fix_first": "Collect Paris WU verification support and compare it with model-spread days before changing confidence weighting.",
        "why_important": "Paris has low sample and moderate model uncertainty, so WU can look useful without enough proof.",
        "expected_impact": "More disciplined confidence on thin evidence and better city-specific reliability scoring later.",
        "decision_layer": "confidence, live/current wording",
    },
    "EHAM": {
        "weak_source": "WU",
        "secondary_weak_source": "TAF",
        "failure_type": "weak WU evidence; low coverage",
        "severity": "P1",
        "fix_first": "Treat Amsterdam as verification-first: log WU support and TAF support before trusting the live-resolution stack.",
        "why_important": "Amsterdam currently looks relatively stable, but the sample is too small to separate real source quality from luck.",
        "expected_impact": "Avoids false trust upgrades and stabilizes city-level reliability scoring.",
        "decision_layer": "confidence, tomorrow narrative",
    },
    "EPWA": {
        "weak_source": "WU",
        "secondary_weak_source": "nowcast",
        "failure_type": "weak WU evidence; low coverage",
        "severity": "P1",
        "fix_first": "Collect Warsaw WU support rows and verify whether nowcast alerts add signal or just noise.",
        "why_important": "Warsaw has little closeout history, so both live-resolution trust and timing-risk trust are still mostly hypothetical.",
        "expected_impact": "Stronger city-specific trust and fewer unsupported timing caveats.",
        "decision_layer": "confidence, timing, live support",
    },
    "LLBG": {
        "weak_source": "PWS/nearby",
        "secondary_weak_source": "TAF",
        "failure_type": "consensus conflict; weak PWS evidence",
        "severity": "P0",
        "fix_first": "Prioritize Tel Aviv PWS verification and nearby-consensus audit before using local heat support as evidence.",
        "why_important": "Tel Aviv has the most persistent mixed-consensus signal in bootstrap history, so local-source trust is the main reliability bottleneck.",
        "expected_impact": "Better observation trust, fewer local-bias narratives, cleaner confidence explanations.",
        "decision_layer": "observation trust, confidence, live explanation",
    },
}


SOURCE_REMEDIATION = [
    {
        "source": "METAR",
        "current_weakness": "Bootstrap already shows freshness problems by city, but age-driven trust is still mostly heuristic and not yet verified by nightly rows.",
        "symptom": "Higher stale rates in RJTT, ZSPD, UUWW and moderately stale regimes in LEMD/LTFM/EHAM.",
        "city_examples": "RJTT, ZSPD, UUWW",
        "fix_plan": "Operationalize stale-METAR city alerting, store age buckets in verification rows, and split forecast error by freshness bucket.",
        "verification_measure": "stale_data_rate, observation_trust_score, tmax_absolute_error by freshness bucket",
        "priority": "P0",
    },
    {
        "source": "TAF",
        "current_weakness": "Verification-ready metadata exists, but no nightly rows have accumulated, so TAF support is still a blind spot.",
        "symptom": "Coverage report marks TAF as waiting_for_verification everywhere.",
        "city_examples": "EFHK, LTAC, LTFM, RJTT, ZSPD",
        "fix_plan": "Write `taf_tx`, `taf_support_flag` and `taf_tx_abs_error` on every day close and surface weak support in confidence_reason.",
        "verification_measure": "taf_support_score, taf_support_rate, taf_tx_abs_error",
        "priority": "P0",
    },
    {
        "source": "models",
        "current_weakness": "Ensemble spread is visible, but city-specific reliability weighting is not yet tied to verified outcomes.",
        "symptom": "EFHK and RJTT show the widest spreads; UUWW, ZSPD and EDDM also sit in noisy spread regimes.",
        "city_examples": "EFHK, RJTT, UUWW, ZSPD, EDDM",
        "fix_plan": "Use model spread as a stronger downgrade in weak cities and backtest spread-vs-error before any source-specific model weighting.",
        "verification_measure": "model_spread_avg, wide_model_spread_rate, tmax_absolute_error by spread bucket",
        "priority": "P0",
    },
    {
        "source": "consensus",
        "current_weakness": "Consensus exists in bootstrap snapshots, but mixed/local-hotspot regimes are not yet validated against outcomes.",
        "symptom": "LLBG shows extreme mixed consensus; EGLC also carries special local-source conflict risk.",
        "city_examples": "LLBG, EGLC",
        "fix_plan": "Promote consensus flags into nightly verification rows and add city alerts when mixed consensus coexists with weak source trust.",
        "verification_measure": "source_consistency_score, nearby_consensus_break_rate, observation_trust_score",
        "priority": "P0",
    },
    {
        "source": "nowcast",
        "current_weakness": "Nowcast statuses are present historically, but there is still no closed-loop hit/miss accounting.",
        "symptom": "UUWW, ZSPD, EDDM, EGLC, LTAC and LTFM all show elevated alert-rate pressure without verified support scores.",
        "city_examples": "UUWW, ZSPD, LTAC, LTFM, EDDM",
        "fix_plan": "Write realized-rain and realized-TS support flags nightly; downgrade repeated unsupported high-alert regimes.",
        "verification_measure": "nowcast_support_score, nowcast_hit_flag, nowcast_false_alarm_flag",
        "priority": "P0",
    },
    {
        "source": "WU",
        "current_weakness": "WU is configured for many cities, but its support/divergence against airport truth is not yet accumulated in verified history.",
        "symptom": "Coverage remains blank in the verified layer; low-sample WU cities can look stable without proof.",
        "city_examples": "ZSPD, RJTT, EDDM, LTAC, EHAM, EPWA, LEMD, LFPB, EFHK",
        "fix_plan": "Persist `wu_supported_flag` and `wu_metar_delta` at day close, then build per-city WU reliability buckets.",
        "verification_measure": "wu_metar_divergence_rate, wu_supported_flag, source_reliability_score",
        "priority": "P1",
    },
    {
        "source": "PWS",
        "current_weakness": "PWS is operational only in LLBG/EGLC, but it has zero verified support history and can distort local heat stories.",
        "symptom": "LLBG mixed consensus is extreme; EGLC has special PWS/nearby stack risk.",
        "city_examples": "LLBG, EGLC",
        "fix_plan": "Persist `pws_supported_flag` and compare PWS vs airport truth on closeout before using PWS to strengthen confidence.",
        "verification_measure": "pws_metar_divergence_rate, pws_supported_flag, observation_trust_score",
        "priority": "P1",
    },
    {
        "source": "nearby stations",
        "current_weakness": "Nearby freshness and clustering are partly tracked, but sparse/cluster bias is not yet summarized operationally by city.",
        "symptom": "Consensus conflicts exist, but the system still lacks a strong city-level action when nearby support is weak or biased.",
        "city_examples": "LLBG, EGLC",
        "fix_plan": "Add per-city nearby reliability summaries and alert when nearby support is sparse, stale or clustered on one side.",
        "verification_measure": "nearby_fresh_count, nearby_consensus_break_rate, source_consistency_score",
        "priority": "P1",
    },
    {
        "source": "satellite radiation",
        "current_weakness": "Satellite heating input exists in runtime, but it is not yet present in diagnostics, verification rows or reliability scoring.",
        "symptom": "No coverage or support metrics exist, so heating-support claims cannot be checked historically.",
        "city_examples": "EFHK, ZSPD, LTAC",
        "fix_plan": "Add satellite age/availability to source QC and log whether satellite-heating support matched realized warm-up days.",
        "verification_measure": "satellite availability rate, heating-support score, tmax error split by satellite availability",
        "priority": "P2",
    },
    {
        "source": "market odds",
        "current_weakness": "Market is visible in decision paths and reports, but it must stay explicitly outside weather-source trust.",
        "symptom": "In weak-source cities it is tempting to overread edge as weather evidence.",
        "city_examples": "LLBG, LTFM, ZSPD, UUWW",
        "fix_plan": "Keep market in a separate indirect-signal lane and add guardrails in reports so market never upgrades source trust.",
        "verification_measure": "guardrail only; no market metric should enter source_reliability_score",
        "priority": "P2",
    },
]


PRIORITY_LADDER = [
    {
        "priority": "P0",
        "focus": "Immediate trust protection",
        "items": "stale METAR/WU/PWS handling; TAF verification hooks; source conflict flags; confidence downgrade on weak trust; city alerts for bad source regimes",
        "why_now": "These changes stop silent bad-source influence immediately and directly improve today-card/trading trust.",
        "do_not_do_yet": "Do not recalibrate forecast logic or source-specific weights before verified rows accumulate.",
    },
    {
        "priority": "P1",
        "focus": "Verified reliability layer",
        "items": "per-city reliability scoring; nightly verification summary; backtest rows; source cause in confidence_reason; nowcast verification loop",
        "why_now": "This turns bootstrap diagnostics into evidence-based city/source trust rather than heuristics.",
        "do_not_do_yet": "Do not claim WU/PWS/TAF superiority from bootstrap-only evidence.",
    },
    {
        "priority": "P2",
        "focus": "Refinement and scaling",
        "items": "seasonality-aware trust; richer historical segmentation; city clusters; source-specific calibration curves; market-signal guardrails",
        "why_now": "Useful after verified history exists and the main source-QC loop is already stable.",
        "do_not_do_yet": "Do not add complexity before nightly verification is producing stable rows.",
    },
]


IMPLEMENTATION_ORDER = [
    {
        "step": 1,
        "component": "source_qc_contract",
        "status": "already shipped; extend operational coverage",
        "next_action": "Ensure all source flags/ages are populated on every poll cycle and exposed in reports consistently.",
    },
    {
        "step": 2,
        "component": "verification_row",
        "status": "highest-priority next evidence path",
        "next_action": "Make nightly rows accumulate reliably for all active cities and include TAF/WU/PWS/nowcast support fields every day-close.",
    },
    {
        "step": 3,
        "component": "backtest runner",
        "status": "ready but data-starved",
        "next_action": "Run walk-forward diagnostics on source verification rows once closeout history exists by city.",
    },
    {
        "step": 4,
        "component": "confidence calibration",
        "status": "partly wired; wait for verified evidence",
        "next_action": "Let confidence react more strongly to verified low-reliability buckets, not just bootstrap heuristics.",
    },
    {
        "step": 5,
        "component": "city remediation actions",
        "status": "operational after verified scoring",
        "next_action": "Apply city/source fixes only after nightly evidence identifies repeatable weak regimes.",
    },
]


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


def _pct(value):
    if value in (None, ""):
        return ""
    return f"{float(value) * 100:.1f}%"


def build_action_rows(summary_rows: Sequence[Dict]) -> List[Dict]:
    by_icao = {row["icao"]: row for row in summary_rows}
    rows: List[Dict] = []
    for icao in CITY_ORDER:
        summary = by_icao.get(icao)
        if not summary:
            continue
        override = CITY_ACTION_OVERRIDES[icao]
        row = {
            "icao": icao,
            "city": summary["city"],
            "evidence_status": summary["evidence_status"],
            "weak_source": override["weak_source"],
            "secondary_weak_source": override["secondary_weak_source"],
            "failure_type": override["failure_type"],
            "severity": override["severity"],
            "fix_first": override["fix_first"],
            "why_important": override["why_important"],
            "expected_impact": override["expected_impact"],
            "decision_layer": override["decision_layer"],
            "station_day_rows": summary["station_day_rows"],
            "verification_rows": summary["verification_rows"],
            "stale_metar_rate": summary["stale_metar_rate"],
            "model_spread_avg": summary["model_spread_avg"],
            "mixed_consensus_rate": summary["mixed_consensus_rate"],
            "nowcast_alert_rate": summary["nowcast_alert_rate"],
            "tmax_mae": summary["tmax_mae"],
            "quality_note": summary["quality_note"],
        }
        rows.append(row)
    return rows


def build_report(
    *,
    diagnostics_result: Dict[str, object],
    action_rows: Sequence[Dict],
) -> str:
    summary_rows = diagnostics_result["summary_rows"]
    coverage_rows = diagnostics_result["coverage_rows"]
    verification_rows = diagnostics_result["verification_rows"]
    p0_cities = [row["icao"] for row in action_rows if row["severity"] == "P0"]
    p1_cities = [row["icao"] for row in action_rows if row["severity"] == "P1"]

    bootstrap_ready = [row["source"] for row in coverage_rows if row["status"] in {"bootstrapped", "partial_bootstrap"}]
    waiting_verified = [row["source"] for row in coverage_rows if row["status"] == "waiting_for_verification"]

    lines = [
        "# Polymeteo source action matrix and verification upgrade plan",
        "",
        "## Executive summary",
        f"- Main weakness right now is **not dead sources, but unverified source trust**: bootstrap diagnostics already show where METAR freshness, model spread, consensus and nowcast are weak, while `TAF/WU/PWS` still lack verified closeout evidence.",
        f"- Highest-priority cities today: **{', '.join(p0_cities)}**.",
        f"- Sources to fix first: **METAR freshness, models, nowcast, TAF hooks, consensus/PWS where local-source stacks exist**.",
        f"- Immediate max-effect move: make nightly verification rows accumulate for all active cities so bootstrap warnings can turn into verified city/source reliability buckets.",
        "",
        "## Bootstrap vs verified evidence",
        f"- Bootstrap layer already usable: **{', '.join(bootstrap_ready)}**.",
        f"- Verified layer still waiting on history: **{', '.join(waiting_verified)}**.",
        f"- Current verified row count: **{len(verification_rows)}**.",
        "- Therefore the action matrix below is **bootstrap-driven and operational**, but it is not pretending to be verified truth where day-close evidence is still missing.",
        "",
        "## Source action matrix",
        render_table(
            ["ICAO", "Weak source", "Secondary", "Failure type", "Severity", "Fix first", "Expected impact"],
            [
                [
                    row["icao"],
                    row["weak_source"],
                    row["secondary_weak_source"],
                    row["failure_type"],
                    row["severity"],
                    row["fix_first"],
                    row["expected_impact"],
                ]
                for row in action_rows
            ],
        ),
        "",
        "## City detail",
        render_table(
            [
                "ICAO",
                "Evidence",
                "Days",
                "METAR stale",
                "Model spread",
                "Consensus mixed",
                "Nowcast alert",
                "Tmax MAE",
                "Decision layer",
            ],
            [
                [
                    row["icao"],
                    row["evidence_status"],
                    row["station_day_rows"],
                    _pct(row["stale_metar_rate"]),
                    metric_or_blank(row["model_spread_avg"], 2),
                    _pct(row["mixed_consensus_rate"]),
                    _pct(row["nowcast_alert_rate"]),
                    metric_or_blank(row["tmax_mae"], 2),
                    row["decision_layer"],
                ]
                for row in action_rows
            ],
        ),
        "",
        "## Source remediation section",
    ]

    for row in SOURCE_REMEDIATION:
        lines.extend(
            [
                f"### {row['source']}",
                f"- Current weakness: {row['current_weakness']}",
                f"- Symptom in diagnostics: {row['symptom']}",
                f"- City examples: {row['city_examples']}",
                f"- Fix plan: {row['fix_plan']}",
                f"- Verification measure: {row['verification_measure']}",
                f"- Priority: {row['priority']}",
                "",
            ]
        )

    lines.extend(
        [
            "## Priority plan",
            render_table(
                ["Priority", "Focus", "Items", "Why this order", "Do not do yet"],
                [
                    [
                        row["priority"],
                        row["focus"],
                        row["items"],
                        row["why_now"],
                        row["do_not_do_yet"],
                    ]
                    for row in PRIORITY_LADDER
                ],
            ),
            "",
            "## Recommended implementation order",
            render_table(
                ["Step", "Component", "Status", "Next action"],
                [
                    [row["step"], row["component"], row["status"], row["next_action"]]
                    for row in IMPLEMENTATION_ORDER
                ],
            ),
            "",
            "## What not to do too early",
            "- Do not recalibrate forecast logic from bootstrap-only source diagnostics.",
            "- Do not promote WU/PWS/TAF as trusted source upgrades before nightly verification rows exist.",
            "- Do not let market odds leak into weather source reliability.",
            "",
            "## Acceptance criteria",
            "- Bootstrap diagnostics remains valid and keeps showing coverage/stale/spread/conflict signals without pretending to be verified truth.",
            "- Verified rows start accumulating every day close for active cities.",
            "- Source reliability score becomes city-aware and source-aware, not global-only.",
            "- Confidence reacts to evidence-backed source weakness, not just generic heuristics.",
            "- Top weak cities get a concrete remediation path with a measurable verification target.",
            "",
            "## Next step after this document",
            "- Operational next move is still simple: make nightly verification rows accumulate reliably, then rerun this planner so P0 cities start moving from bootstrap warnings to verified action paths.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_action_plan(repo_root: Path) -> Dict[str, object]:
    diagnostics_result = run_diagnostics(repo_root)
    action_rows = build_action_rows(diagnostics_result["summary_rows"])

    report_text = build_report(
        diagnostics_result=diagnostics_result,
        action_rows=action_rows,
    )

    report_path = repo_root / REPORT_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report_text, encoding="utf-8")

    write_csv(repo_root / ACTION_MATRIX_CSV_PATH, action_rows)
    write_csv(repo_root / REMEDIATION_CSV_PATH, SOURCE_REMEDIATION)
    write_csv(repo_root / PRIORITY_CSV_PATH, PRIORITY_LADDER)

    return {
        "report_path": str(report_path),
        "action_matrix_path": str(repo_root / ACTION_MATRIX_CSV_PATH),
        "remediation_path": str(repo_root / REMEDIATION_CSV_PATH),
        "priority_path": str(repo_root / PRIORITY_CSV_PATH),
        "action_rows": action_rows,
        "diagnostics_result": diagnostics_result,
    }


def main() -> None:
    result = run_action_plan(REPO_ROOT)
    print(result["report_path"])
    print(result["action_matrix_path"])
    print(result["remediation_path"])
    print(result["priority_path"])


if __name__ == "__main__":
    main()
