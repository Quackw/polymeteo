"""Output helpers for polymeteo_hardened_floor_policy_resolution.

Pure markdown/report rendering only. This module does not load project CSVs,
derive policy rows, or write runtime artifacts.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Sequence

from scripts.polymeteo_backtest_post_analysis import metric_or_blank, pct
from scripts.polymeteo_hardened_floor_policy_tables import smallest_additional_evidence_set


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


def build_report(
    city_rows: Sequence[Dict],
    floor_rows: Sequence[Dict],
    floor_delta_rows: Sequence[Dict],
    signal_rows: Sequence[Dict],
    station_rows: Sequence[Dict],
    unblock_rows: Sequence[Dict],
    failure_rows: Sequence[Dict],
    failure_state_rows_data: Sequence[Dict],
    gate_rows_data: Sequence[Dict],
    anti_rows: Sequence[Dict],
    decision_rows: Sequence[Dict],
    risk_rows: Sequence[Dict],
    late_rows: Sequence[Dict],
    *,
    floor_positive_case_count: int,
) -> str:
    overall_signal = next(row for row in signal_rows if row["scope"] == "overall_closeout")
    triggered_count = len(floor_rows)
    harmful_count = sum(1 for row in floor_rows if (float(row["delta_abs_error"]) if row["delta_abs_error"] not in (None, "") else 0.0) > 0)
    positive_count = floor_positive_case_count
    cluster_counts = Counter(row["cluster"] for row in late_rows)
    gate_cities = [row for row in city_rows if row.get("promotion_eligibility") == "separate gate required"]
    defer_cities = [row for row in city_rows if row.get("promotion_eligibility") == "need more history"]

    lines = [
        "# Polymeteo Hardened Floor-Policy Resolution",
        "",
        f"_Generated at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Unblock conditions",
        "",
        render_table(
            ["ID", "Path", "Criterion", "Mandatory", "Applies to", "Current status", "Missing evidence"],
            [
                [
                    row["criterion_id"],
                    row["path"],
                    row["criterion"],
                    row["mandatory_status"],
                    row["applies_to"],
                    row["current_status"],
                    row["missing_evidence"],
                ]
                for row in unblock_rows
            ],
        ),
        "",
        "- Today only the **narrow floor-policy-only replay** is eligible to move; everything else is still downstream of missing evidence.",
        "- Signal-policy and station-correction work remain path-specific and cannot be piggybacked onto floor-policy evidence.",
        "",
        "## Failure policy",
        "",
        "### Failure-state policy",
        "",
        "- If the next narrow replay fails, **baseline stays**.",
        "- No runtime change.",
        "- No threshold change.",
        "- No staging promotion.",
        "- No station-correction promotion.",
        "- No best-signal policy upgrade.",
        "- No observed-floor defaulting.",
        "- No confidence-based rollout authorization.",
        "",
        render_table(
            ["What stays blocked", "Baseline stays", "Cannot change now", "Evidence to retry", "Inspect-only status"],
            [
                [
                    row["blocked_item"],
                    "yes" if row["baseline_stays"] else "no",
                    row["cannot_change_now"],
                    row["evidence_to_retry"],
                    row["inspect_only_status"],
                ]
                for row in failure_state_rows_data
            ],
        ),
        "",
        "### Fail taxonomy",
        "",
        render_table(
            ["ID", "Fail type", "What it means", "Blocked state", "Next analysis"],
            [
                [
                    row["fail_id"],
                    row["fail_type"],
                    row["what_it_means"],
                    row["blocked_state"],
                    row["next_analysis"],
                ]
                for row in failure_rows
            ],
        ),
        "",
        "## Observed-floor hotspot",
        "",
        f"- Triggered cases in current forensic set: **{triggered_count}**",
        f"- Harmful triggered cases: **{harmful_count} / {triggered_count}**",
        f"- Helpful triggered cases: **{positive_count}**",
        "- Current recommendation: **isolate**, not keep and not default.",
        "",
        render_table(
            ["Date", "City", "ICAO", "Peak regime", "Freshness", "Nowcast", "Floor", "Base pred", "Shadow pred", "Δ|err|", "Recommendation"],
            [
                [
                    row["eval_date"],
                    row["city"],
                    row["icao"],
                    row["peak_regime"],
                    row["freshness_bucket"],
                    row["nowcast_status"],
                    metric_or_blank(row.get("observed_floor")),
                    metric_or_blank(row.get("baseline_predictedmax")),
                    metric_or_blank(row.get("shadow_predictedmax")),
                    metric_or_blank(row.get("delta_abs_error")),
                    row["recommendation"],
                ]
                for row in floor_rows
            ],
        ),
        "",
        "### Delta table",
        "",
        render_table(
            ["ICAO", "Peak regime", "Cases", "Avg Δ|err|", "Max Δ|err|", "Worse", "Helped", "Recommendation"],
            [
                [
                    row["icao"],
                    row["peak_regime"],
                    row["cases"],
                    metric_or_blank(row.get("avg_delta_abs_error")),
                    metric_or_blank(row.get("max_delta_abs_error")),
                    row["worse_cases"],
                    row["helped_cases"],
                    row["cluster_recommendation"],
                ]
                for row in floor_delta_rows
            ],
        ),
        "",
        "- Trigger conditions are currently tightly clustered: `past_peak_or_locked`, prediction increase, and mostly `boundary risk = high`.",
        "- There is still **no convincing positive case** for keeping observed-floor override as default behavior.",
        "",
        "## Late-day fragility",
        "",
        render_table(
            ["City", "ICAO", "Cluster", "Late-day signal", "Confidence", "Signal status", "Policy response"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["cluster"],
                    row["late_day_signal"],
                    row["confidence_action"],
                    row["signal_status"],
                    row["policy_response"],
                ]
                for row in late_rows
            ],
        ),
        "",
        f"- Cluster counts: `{dict(cluster_counts)}`",
        "- The pattern is still **systemic first, local second**: multiple cities degrade late or in locked state, but they do it through different mechanisms.",
        "- Cities with confidence-linked late-day fragility should remain behind a **separate gate** until confidence honesty improves.",
        "",
        "## Dangerous decisions",
        "",
        render_table(
            ["Rank", "Dangerous mistake", "Why dangerous", "Why tempting", "How to detect drift"],
            [
                [row["rank"], row["decision"], row["harm"], row["why_tempting"], row["drift_signal"]]
                for row in risk_rows
            ],
        ),
        "",
        "## Signal policy proof",
        "",
        f"- Overall closeout evidence: `best = {pct(overall_signal['best_hit_rate'])}` vs `last = {pct(overall_signal['last_hit_rate'])}` over `{overall_signal['comparable_n']}` comparable rows.",
        "- Current rule: **best_signal is not an automatic upgrade**.",
        "",
        render_table(
            ["Scope", "City", "ICAO", "Comparable n", "Best hit-rate", "Last hit-rate", "Δ best-last", "Proof status"],
            [
                [
                    row["scope"],
                    row["city"],
                    row["icao"],
                    row["comparable_n"],
                    pct(row.get("best_hit_rate")),
                    pct(row.get("last_hit_rate")),
                    pct(row.get("hit_rate_delta_best_minus_last")),
                    row["proof_status"],
                ]
                for row in signal_rows
            ],
        ),
        "",
        "### Reconsideration rule",
        "",
        "- `best_signal` can be reconsidered only after a closeout-first pass where:",
        "  1. overall closeout hit-rate for best beats last by at least `5pp`;",
        "  2. no medium-sample gate city shows `best` underperforming `last` by more than `10pp`;",
        "  3. the evidence is city-aware, not just one global average;",
        "  4. the change is still non-worse under the hardened gate.",
        "",
        "### Explicit prohibition rule",
        "",
        "- `high confidence != rollout authorization`",
        "- `best_signal != rollout authorization`",
        "- `raw score != rollout authorization`",
        "- Safe alternative pathway: `baseline -> narrow replay -> hardened gate -> only then staging consideration`.",
        "",
        "## Station correction discipline",
        "",
        render_table(
            ["City", "ICAO", "n", "Bias", "Overforecast", "Hit-rate", "Inspect?", "Status", "Gap"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["station_day_n"],
                    metric_or_blank(row.get("bias")),
                    pct(row.get("overforecast_share")),
                    pct(row.get("contract_hit_rate")),
                    "yes" if row["inspection_eligible"] else "no",
                    row["status"],
                    row["current_evidence_gap"],
                ]
                for row in station_rows
            ],
        ),
        "",
        "- Station correction is still **watch**, not rollout-ready.",
        "- The current evidence is insufficient because the broad `station_correction` intervention already failed and several hotspot cities still have tiny samples or confidence-dominated failure modes.",
        "",
        "## Gate hardening",
        "",
        render_table(
            ["Rule ID", "Type", "Rule", "Pass condition", "Blocked by", "Soft warning"],
            [
                [
                    row["rule_id"],
                    row["type"],
                    row["rule"],
                    row["pass_condition"],
                    row["blocked_by"] or "n/a",
                    row["soft_warning"] or "",
                ]
                for row in gate_rows_data
            ],
        ),
        "",
        "### Pass / fail rulebook",
        "",
        "- Any hard-fail hit means **baseline stays**.",
        "- Soft warnings do not allow rollout; they only define whether a clean pass can be narrated safely.",
        "- Improvement limited to one lucky city, one fold, or one regime family still counts as a failure.",
        "",
        "### Blocked-by list",
        "",
        render_table(
            ["Rule ID", "Blocked by", "Operational meaning"],
            [
                [
                    row["rule_id"],
                    row["blocked_by"] or "n/a",
                    "candidate remains local / baseline only" if row["type"] == "hard_fail" else "candidate still cannot be narrated as proven",
                ]
                for row in gate_rows_data
            ],
        ),
        "",
        "### Soft-warning list",
        "",
        render_table(
            ["Rule ID", "Soft warning", "Why it matters"],
            [
                [row["rule_id"], row["soft_warning"], row["rule"]]
                for row in gate_rows_data
                if row["soft_warning"]
            ],
        ),
        "",
        "### Decision tree",
        "",
        "1. Hard fail anywhere -> **baseline / hold**.",
        "2. Hard rules pass but soft warnings remain strong -> **replay or defer, not stage**.",
        "3. Hard rules pass and soft warnings are bounded -> **staging becomes eligible**, not automatic.",
        "4. Staging is never considered before the narrow replay passes.",
        "5. Prod review stays blocked until replay and future staging both succeed.",
        "",
        "## Anti-circumvention rules",
        "",
        render_table(
            ["Rule", "Prevents", "How to verify"],
            [
                [row["rule"], row["prevents"], row["verify_in_report"]]
                for row in anti_rows
            ],
        ),
        "",
        "## Trust / readiness framework",
        "",
        "- `trust_level` stays constrained by sample size, statistical reliability, stability, and confidence honesty.",
        "- `promotion_eligibility` remains the city-level source of truth.",
        "- `decision_confidence` is still weak for most gate cities because the current evidence is not decision-safe yet.",
        "",
        "### Current city buckets",
        "",
        f"- `separate gate required`: `{', '.join(row['icao'] for row in gate_cities)}`",
        f"- `need more history`: `{', '.join(row['icao'] for row in defer_cities)}`",
        "- `ready now`: none",
        "",
        "## Usefulness ranking",
        "",
        render_table(
            ["City", "ICAO", "Trust", "Eligibility", "Main blocker"],
            [
                [
                    row["city"],
                    row["icao"],
                    row["trust_level"],
                    row["promotion_eligibility"],
                    row["promotability_reason"],
                ]
                for row in sorted(city_rows, key=lambda item: int(item.get("overall_robustness_rank") or 999))
            ],
        ),
        "",
        "- No city is currently safe to use as a standalone proof point.",
        "",
        "## Decision state table",
        "",
        render_table(
            ["Direction", "State", "Owner rationale", "What must change"],
            [
                [row["direction"], row["state"], row["owner_rationale"], row["what_must_change"]]
                for row in decision_rows
            ],
        ),
        "",
        "## Risk hierarchy",
        "",
        render_table(
            ["Rank", "Risky false decision", "Potential harm", "Why tempting", "How to detect drift"],
            [
                [row["rank"], row["decision"], row["harm"], row["why_tempting"], row["drift_signal"]]
                for row in risk_rows
            ],
        ),
        "",
        "## Final recommendation",
        "",
        "- Keep the global answer at **HOLD** until a narrow floor-policy-only replay clears the hardened gate.",
        "- Treat observed-floor override as **isolated and unsafe by default**.",
        "- Keep best-signal policy and station correction blocked from rollout paths.",
        "- The next safest analysis is still a single-purpose floor-policy-only replay, not a broader retune.",
        "- " + smallest_additional_evidence_set(),
    ]
    return "\n".join(lines) + "\n"
