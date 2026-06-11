from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from scripts.polymeteo_backtest_post_analysis import metric_or_blank, pct
from scripts.polymeteo_discrepancy_resolution_policy import (
    anti_circumvention_rules,
    blocked_if_floor_replay_fails,
    conflict_priority_sets,
    enhance_conflict_register,
    gate_refinement_rows,
    overconfident_claims,
    replay_design_rows,
    underspecified_claims,
)


def maybe_float(value: object) -> Optional[float]:
    if value in (None, "", "None"):
        return None
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


def maybe_int(value: object) -> Optional[int]:
    if value in (None, "", "None"):
        return None
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def maybe_bool(value: object) -> bool:
    return str(value).strip().lower() == "true"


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


def decision_confidence(row: Dict) -> str:
    trust = row.get("trust_level")
    stats = row.get("statistical_reliability")
    if trust == "high" and stats == "high":
        return "strong"
    if trust in {"high", "medium"} and stats in {"high", "medium"}:
        return "moderate"
    return "weak"


def disposition_from_eligibility(row: Dict) -> str:
    mapping = {
        "ready now": "promote",
        "need more history": "defer",
        "hold": "hold",
        "separate gate required": "gate",
    }
    return mapping.get(str(row.get("promotion_eligibility")), "hold")


def primary_blocking_reason(row: Dict) -> str:
    if row.get("promotion_eligibility") == "need more history":
        return "low sample"
    confidence_action = row.get("confidence_action")
    if confidence_action == "cap":
        return "high-confidence miscalibration"
    if confidence_action in {"rebucket", "shrink"}:
        return "confidence / regime miscalibration"
    if row.get("signal_status") == "last_better":
        return "best_signal issues"
    regime_warning = row.get("regime_change_warning") or ""
    if regime_warning:
        return "late-day fragility"
    hit_rate = maybe_float(row.get("contract_hit_rate"))
    if hit_rate is not None and hit_rate < 0.60:
        return "unstable closeout behavior"
    bias = maybe_float(row.get("bias"))
    over = maybe_float(row.get("overforecast_share"))
    if bias is not None and abs(bias) >= 0.45:
        return "systematic bias"
    if over is not None and over >= 0.70:
        return "systematic overforecast"
    return str(row.get("promotion_reason") or "gating reason not yet explicit")


def usefulness_score(row: Dict) -> float:
    base = maybe_float(row.get("overall_robustness_score")) or 0.0
    if row.get("promotion_eligibility") == "separate gate required":
        base += 8.0
    if row.get("promotion_eligibility") == "need more history":
        base -= 15.0
    if row.get("statistical_reliability") == "low":
        base -= 10.0
    if maybe_bool(row.get("raw_vs_robust_conflict")):
        base -= 10.0
    if decision_confidence(row) == "weak":
        base -= 5.0
    return round(base, 2)


def risk_of_misleading_score(row: Dict) -> float:
    score = 0.0
    if maybe_bool(row.get("raw_vs_robust_conflict")):
        score += 30.0
    if row.get("statistical_reliability") == "low":
        score += 25.0
    if row.get("trust_level") == "low":
        score += 20.0
    quality_rank = maybe_int(row.get("quality_rank")) or 99
    if quality_rank <= 5:
        score += 20.0
    n = maybe_int(row.get("station_day_n")) or 0
    if n < 3:
        score += 15.0
    if row.get("confidence_action") in {"cap", "rebucket", "shrink"}:
        score += 15.0
    if row.get("signal_status") == "last_better":
        score += 10.0
    if row.get("promotion_eligibility") != "ready now":
        score += 5.0
    return score


def add_ranks(rows: Sequence[Dict], score_field: str, rank_field: str, reverse: bool = True) -> None:
    ordered = sorted(rows, key=lambda row: maybe_float(row.get(score_field)) or -999.0, reverse=reverse)
    for idx, row in enumerate(ordered, start=1):
        row[rank_field] = idx


def enhance_disposition_rows(rows: Sequence[Dict]) -> List[Dict]:
    result = []
    for row in rows:
        item = dict(row)
        item["decision_confidence"] = decision_confidence(item)
        item["disposition"] = disposition_from_eligibility(item)
        item["blocking_reason"] = primary_blocking_reason(item)
        item["usefulness_score"] = usefulness_score(item)
        item["risk_of_misleading_score"] = risk_of_misleading_score(item)
        item["proof_point_allowed"] = False
        result.append(item)
    add_ranks(result, "usefulness_score", "usefulness_rank", reverse=True)
    add_ranks(result, "risk_of_misleading_score", "risk_of_misleading_rank", reverse=True)
    return sorted(result, key=lambda row: (maybe_int(row.get("usefulness_rank")) or 999, row.get("icao", "")))


def floor_case_table(rows: Sequence[Dict]) -> List[Dict]:
    result = []
    for row in rows:
        if not maybe_bool(row.get("floor_override_triggered")):
            continue
        delta = maybe_float(row.get("delta_abs_error")) or 0.0
        suggestion = "isolate"
        if delta <= 0:
            suggestion = "modify"
        result.append(
            {
                "eval_date": row.get("eval_date"),
                "city": row.get("city"),
                "icao": row.get("icao"),
                "peak_regime": row.get("peak_regime"),
                "boundary_risk_status": row.get("boundary_risk_status"),
                "consensus_status": row.get("consensus_status"),
                "nowcast_status": row.get("nowcast_status"),
                "freshness_bucket": row.get("freshness_bucket"),
                "observed_floor": maybe_float(row.get("observed_floor")),
                "baseline_predictedmax": maybe_float(row.get("baseline_predictedmax")),
                "shadow_predictedmax": maybe_float(row.get("shadow_predictedmax")),
                "baseline_abs_error": maybe_float(row.get("baseline_abs_error")),
                "shadow_abs_error": maybe_float(row.get("shadow_abs_error")),
                "delta_abs_error": delta,
                "prediction_increased": maybe_bool(row.get("prediction_increased")),
                "rule_suggestion": suggestion,
            }
        )
    return sorted(result, key=lambda item: item["delta_abs_error"], reverse=True)


def floor_case_delta_rows(rows: Sequence[Dict]) -> List[Dict]:
    grouped: Dict[Tuple[str, str], List[Dict]] = {}
    for row in rows:
        key = (row["icao"], row["peak_regime"])
        grouped.setdefault(key, []).append(row)
    result = []
    for (icao, peak_regime), scoped_rows in sorted(grouped.items()):
        deltas = [maybe_float(row["delta_abs_error"]) or 0.0 for row in scoped_rows]
        result.append(
            {
                "icao": icao,
                "peak_regime": peak_regime,
                "n": len(scoped_rows),
                "avg_delta_abs_error": sum(deltas) / len(deltas),
                "max_delta_abs_error": max(deltas),
                "worse_cases": len([value for value in deltas if value > 0]),
                "helped_cases": len([value for value in deltas if value < 0]),
            }
        )
    return sorted(result, key=lambda item: item["avg_delta_abs_error"], reverse=True)


def top_late_day_fragility(rows: Sequence[Dict]) -> List[Dict]:
    result = []
    for row in rows:
        warning = row.get("regime_change_warning") or ""
        if not warning and row.get("worst_peak_regime") != "past_peak_or_locked":
            continue
        systemic = "systemic" if warning or row.get("daily_stability_status") in {"fragile", "mixed"} else "local"
        if "high-confidence only in late-day regime" in warning:
            policy = "confidence gating first"
        elif "late-day / locked regime remains weakest" in warning:
            policy = "late-day gate first"
        else:
            policy = "regime guardrails"
        result.append(
            {
                "city": row.get("city"),
                "icao": row.get("icao"),
                "late_day_signal": warning or "worst regime is past_peak_or_locked",
                "systemic_or_local": systemic,
                "signal_status": row.get("signal_status"),
                "confidence_action": row.get("confidence_action"),
                "decision_confidence": row.get("decision_confidence"),
                "policy_response": policy,
                "stability_score": maybe_float(row.get("stability_score")) or 0.0,
            }
        )
    return sorted(result, key=lambda item: item["stability_score"])


def build_report(
    city_rows: Sequence[Dict],
    conflict_rows: Sequence[Dict],
    gate_rows: Sequence[Dict],
    floor_rows: Sequence[Dict],
) -> str:
    use_order = sorted(city_rows, key=lambda row: maybe_int(row.get("usefulness_rank")) or 999)
    misleading_order = sorted(city_rows, key=lambda row: maybe_int(row.get("risk_of_misleading_rank")) or 999)
    no_proof = [row for row in city_rows if not maybe_bool(row.get("proof_point_allowed"))]
    late_day_rows = top_late_day_fragility(city_rows)
    claims = overconfident_claims()
    underspecified = underspecified_claims()
    priorities = conflict_priority_sets(conflict_rows)
    anti_rules = anti_circumvention_rules()
    replay_rows = replay_design_rows()
    blocked_rows = blocked_if_floor_replay_fails()

    known = [
        "baseline remains the only safe runtime state right now",
        "current calibration candidate failed the formal walk-forward gate",
        "negative bias, overforecast, high-confidence miscalibration and late-day fragility are real, repeated problems",
        "best_signal is weaker than last_signal on station-day closeout evidence",
    ]
    unknown = [
        "whether a conditional floor-policy-only variant can improve late-day behavior without flipping into underforecast",
        "which cities can eventually become real rollout proof points once more validated history exists",
        "whether any confidence intervention can improve honesty without harming hit-rate",
    ]
    must_not = [
        "must not promote any failed candidate into runtime or staging",
        "must not treat repo-prepared staging/prod plans as if live VPS staging already exists",
        "must not treat strong raw city metrics as proof when trust/statistical reliability remain weak",
    ]
    should_next = [
        "run one narrow floor-policy-only walk-forward pass under the hardened gate",
        "keep comparison set fixed and small",
        "if gate fails again, keep baseline and accumulate validated history",
    ]

    lines = [
        "# Polymeteo Deep Discrepancy-Resolution Audit",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Conflict map",
        "",
        render_table(
            ["ID", "Type", "Severity", "Conflicting conclusions", "Likely correct side", "Why dangerous", "Minimum extra evidence"],
            [
                [
                    row["id"],
                    row["type"],
                    row["severity"],
                    row["inconsistency"],
                    row["correct_interpretation"],
                    row["unsafe_action_to_avoid"],
                    row["minimum_extra_evidence_needed"],
                ]
                for row in conflict_rows
            ],
        ),
        "",
        "## Overconfident claims",
        "",
        render_table(
            ["Claim", "Risk", "Safer wording"],
            [[row["claim"], row["risk"], row["safer_wording"]] for row in claims],
        ),
        "",
        "## Under-specified claims",
        "",
        render_table(
            ["Claim", "What is missing", "Needed fields / metrics"],
            [[row["claim"], row["missing"], row["needed_fields"]] for row in underspecified],
        ),
        "",
        "## Trust / readiness framework",
        "",
        "- `trust_level`: combines sample adequacy, statistical reliability, stability, confidence honesty and raw-vs-robust conflict.",
        "- `promotion_eligibility`: source-of-truth release bucket from the city decision-grade layer.",
        "- `decision_confidence`: `strong / moderate / weak` based on how much of the city profile is actually decision-safe rather than merely pretty.",
        "- `ready now` still requires enough sample, stable behavior, honest confidence and no special gate trigger.",
        "",
        "## Usefulness ranking",
        "",
        render_table(
            ["Rank", "City", "ICAO", "Usefulness", "Decision confidence", "Disposition", "Why useful"],
            [
                [
                    row["usefulness_rank"],
                    row["city"],
                    row["icao"],
                    metric_or_blank(maybe_float(row.get("usefulness_score"))),
                    row["decision_confidence"],
                    row["disposition"],
                    row["blocking_reason"] if row["disposition"] == "gate" else row["promotion_eligibility"],
                ]
                for row in use_order
            ],
        ),
        "",
        "## Risk-of-misleading ranking",
        "",
        render_table(
            ["Rank", "City", "ICAO", "Risk", "Why misleading"],
            [
                [
                    row["risk_of_misleading_rank"],
                    row["city"],
                    row["icao"],
                    metric_or_blank(maybe_float(row.get("risk_of_misleading_score"))),
                    row["blocking_reason"] if maybe_bool(row.get("raw_vs_robust_conflict")) else row["sample_note"],
                ]
                for row in misleading_order
            ],
        ),
        "",
        "## Cities that must not be used as proof points",
        "",
        render_table(
            ["City", "ICAO", "Why not"],
            [[row["city"], row["icao"], row["blocking_reason"]] for row in no_proof],
        ),
        "",
        "## City disposition table",
        "",
        render_table(
            ["City", "ICAO", "Disposition", "Trust", "Decision confidence", "Stat reliability", "Blocking reason"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["disposition"],
                    row["trust_level"],
                    row["decision_confidence"],
                    row["statistical_reliability"],
                    row["blocking_reason"],
                ]
                for row in city_rows
            ],
        ),
        "",
        "## Observed-floor override deep dive",
        "",
        f"- Triggered cases: **{len(floor_rows)}**",
        f"- Cases where floor override worsened error: **{len([row for row in floor_rows if maybe_float(row['delta_abs_error']) and maybe_float(row['delta_abs_error']) > 0])}**",
        f"- Cases where it helped: **{len([row for row in floor_rows if maybe_float(row['delta_abs_error']) and maybe_float(row['delta_abs_error']) < 0])}**",
        "- Current safe interpretation: floor override is not safe as a default; it should be isolated and tested as a conditional rule only.",
        "",
        render_table(
            ["Date", "City", "ICAO", "Peak regime", "Floor", "Base pred", "Shadow pred", "Δ|err|", "Rule suggestion"],
            [
                [
                    row["eval_date"],
                    row["city"],
                    row["icao"],
                    row["peak_regime"],
                    metric_or_blank(maybe_float(row["observed_floor"])),
                    metric_or_blank(maybe_float(row["baseline_predictedmax"])),
                    metric_or_blank(maybe_float(row["shadow_predictedmax"])),
                    metric_or_blank(maybe_float(row["delta_abs_error"])),
                    row["rule_suggestion"],
                ]
                for row in floor_rows[:12]
            ],
        ),
        "",
        "## Late-day / locked fragility deep dive",
        "",
        render_table(
            ["City", "ICAO", "Late-day signal", "Systemic/local", "Confidence action", "Signal status", "Policy response"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["late_day_signal"],
                    row["systemic_or_local"],
                    row["confidence_action"],
                    row["signal_status"],
                    row["policy_response"],
                ]
                for row in late_day_rows
            ],
        ),
        "",
        "- The problem is **systemic first, local second**: many cities show late-day / locked weakness, but severity and response differ by city.",
        "- Best-vs-last and confidence problems are often tied into the same late-day surface rather than being independent issues.",
        "",
        "## Gate hardening",
        "",
        render_table(
            ["Rule ID", "Category", "Rule", "Pass condition", "Blocked by", "Soft warning"],
            [
                [
                    row["rule_id"],
                    row["category"],
                    row["rule"],
                    row["pass_condition"],
                    row["blocked_by"],
                    row["soft_warning"],
                ]
                for row in gate_rows
            ],
        ),
        "",
        "### Pass / fail rulebook",
        "",
        "- Candidate can move forward only if every hard-fail rule remains green.",
        "- Any single `blocked_by` condition means immediate fallback to baseline.",
        "- Soft warnings do not automatically fail the candidate, but they prevent confident promotion language and keep decision confidence conservative.",
        "",
        "### Blocked-by list",
        "",
        render_table(
            ["Rule ID", "Blocked by", "What it means operationally"],
            [
                [
                    row["rule_id"],
                    row["blocked_by"] or "n/a",
                    "candidate stays local / baseline only" if row["category"] == "hard_fail" else "candidate may still be blocked by narrative caution",
                ]
                for row in gate_rows
            ],
        ),
        "",
        "### Soft-warning list",
        "",
        render_table(
            ["Rule ID", "Soft warning", "Meaning"],
            [
                [
                    row["rule_id"],
                    row["soft_warning"] or "",
                    row["rationale"],
                ]
                for row in gate_rows
                if row["soft_warning"]
            ],
        ),
        "",
        "### Decision tree",
        "",
        "1. Candidate fails any hard rule -> **baseline stays**.",
        "2. Candidate passes hard rules but soft warnings remain -> **no promotion language; candidate may move only to tightly monitored staging**.",
        "3. Candidate passes hard rules and soft warnings are acceptable -> **staging smoke becomes allowed**.",
        "4. Staging smoke fails -> **rollback / baseline**.",
        "5. Staging smoke passes -> **prod-prep only, not auto-promote**.",
        "",
        "### Anti-circumvention rules",
        "",
        render_table(
            ["Rule", "Prevents", "How to verify"],
            [[row["rule"], row["prevents"], row["check_in_report"]] for row in anti_rules],
        ),
        "",
        "## Floor-policy-only replay design",
        "",
        render_table(
            ["Section", "Item", "Value", "Note"],
            [[row["section"], row["item"], row["value"], row["note"]] for row in replay_rows],
        ),
        "",
        "### If floor-policy-only replay also fails",
        "",
        render_table(
            ["What stays blocked", "Why", "Evidence required to unblock later"],
            [[row["blocked_item"], row["why"], row["evidence_to_unblock"]] for row in blocked_rows],
        ),
        "",
        "- If this replay fails, operational answer remains **HOLD**.",
        "- Baseline stays as the only safe runtime state.",
        "- The next acceptable move is more validated history plus another narrow replay, not a broader retune.",
        "",
        "## Discrepancy resolution priorities",
        "",
        "### Resolve first",
        "",
        render_table(
            ["ID", "Conflict", "Safe action now"],
            [[row["id"], row["inconsistency"], row["safe_action_now"]] for row in priorities["resolve_first"]],
        ),
        "",
        "### Leave as caveat for now",
        "",
        render_table(
            ["ID", "Conflict", "Why caveat is enough for now"],
            [[row["id"], row["inconsistency"], row["minimum_extra_evidence_needed"]] for row in priorities["leave_as_caveat"]],
        ),
        "",
        "### Highest overstating risk",
        "",
        render_table(
            ["ID", "Conflict", "Unsafe action to avoid"],
            [[row["id"], row["inconsistency"], row["unsafe_action_to_avoid"]] for row in priorities["highest_overstating_risk"]],
        ),
        "",
        "## Decision summary",
        "",
        "**What we know**",
        "",
        *[f"- {item}" for item in known],
        "",
        "**What we do not know**",
        "",
        *[f"- {item}" for item in unknown],
        "",
        "**What we must not do**",
        "",
        *[f"- {item}" for item in must_not],
        "",
        "**What we should do next**",
        "",
        *[f"- {item}" for item in should_next],
    ]

    flattened: List[str] = []
    for item in lines:
        if isinstance(item, list):
            flattened.extend(item)
        else:
            flattened.append(item)
    return "\n".join(flattened) + "\n"
