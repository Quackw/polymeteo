from __future__ import annotations

# ARCH_TAG: canonical-analysis
# ARCH_ROLE: nightly guardrail builder used by policy gating and promotion readiness checks.

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


MODE_ORDER = {
    "shadow": 0,
    "preview": 1,
    "canary": 2,
    "live": 3,
}


def safe_float(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def load_json(path: Path) -> Dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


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


def mode_min(*modes: str) -> str:
    return min(modes, key=lambda item: MODE_ORDER.get(item, -1))


def mode_at_least(mode: str, threshold: str) -> bool:
    return MODE_ORDER.get(mode, -1) >= MODE_ORDER.get(threshold, -1)


def readiness_stage_value(readiness_rows: Sequence[Dict[str, str]], stage: str) -> str:
    row = next(
        (item for item in readiness_rows if item.get("rollout_stage") == stage and item.get("metric_name") == "stage_verdict"),
        None,
    )
    return str((row or {}).get("current_value") or "blocked")


def promotion_ceiling_mode(readiness_rows: Sequence[Dict[str, str]]) -> str:
    if readiness_stage_value(readiness_rows, "broader_live") == "ready":
        return "live"
    if readiness_stage_value(readiness_rows, "guarded_live") == "ready":
        return "canary"
    if readiness_stage_value(readiness_rows, "preview") == "ready":
        return "preview"
    return "shadow"


def requested_mode_for_candidate(positioning_row: Dict[str, str], city_row: Dict[str, str]) -> str:
    nightly_zone = str(positioning_row.get("nightly_zone") or city_row.get("zone") or "").strip().lower()
    decision = str(positioning_row.get("decision") or "").strip().upper()
    edge_profile = str(positioning_row.get("edge_profile") or city_row.get("edge_profile") or "").strip()
    actionability = str(city_row.get("actionability") or "").strip()
    ops_tag = str(positioning_row.get("ops_tag") or city_row.get("ops_tag") or "").strip()

    if nightly_zone == "red" or actionability == "reject" or ops_tag == "no-trade":
        return "shadow"

    if decision == "BUY" or nightly_zone == "green" or actionability == "manual_candidate":
        return "canary"
    if decision == "WAIT" or nightly_zone == "amber" or actionability == "watch_only" or edge_profile in {"signal_led_candidate", "mixed_balanced"}:
        return "preview"
    return "shadow"


def evidence_gate(
    *,
    evidence_state: str,
    latest_grade: str,
    ops_tag: str,
    weak_sample: bool,
) -> Tuple[str, str]:
    if ops_tag == "no-trade" or latest_grade in {"D", "F"} or evidence_state in {"backfill_only", "no_verified_rows"}:
        return ("shadow", "evidence gate failed: no-trade or weak verified evidence")
    if weak_sample or evidence_state == "live_row_no_positive_support_yet":
        return ("preview", "evidence gate capped at preview: sample/support still weak")
    if evidence_state in {"verified", "live_support_seen"} and latest_grade in {"A", "B"}:
        return ("canary", "evidence gate passed for canary: live/verified support with A/B quality")
    if evidence_state in {"verified", "live_support_seen"}:
        return ("preview", "evidence gate passed for preview: usable evidence but not A/B canary-grade")
    return ("shadow", "evidence gate failed: evidence state undefined")


def freshness_gate(
    *,
    freshness_band: str,
    source_statuses: Dict[str, Dict],
    runtime_issues: Dict[str, object],
) -> Tuple[str, str]:
    metar_pipeline = source_statuses.get("metar_pipeline") or {}
    if bool(runtime_issues.get("cycle_missing")) or bool(runtime_issues.get("startup_warming_up")):
        return ("shadow", "freshness gate failed: runtime cycle not stable")
    if metar_pipeline.get("status") != "fresh" or metar_pipeline.get("health_state") not in {"healthy", "degraded"}:
        return ("shadow", "freshness gate failed: METAR pipeline is not fresh")
    if freshness_band == "fresh" and metar_pipeline.get("current_mode") != "cache_bridge_only":
        return ("canary", "freshness gate passed for canary: fresh observation and live METAR path")
    if freshness_band == "aging":
        return ("preview", "freshness gate capped at preview: aging observation")
    return ("shadow", "freshness gate failed: stale or unknown observation age")


def lead_lag_gate(
    *,
    edge_profile: str,
    latest_market_verdict: str,
    signal_led_days: int,
    market_led_days: int,
    five_minute_windows: int,
) -> Tuple[str, str]:
    if latest_market_verdict in {"false positive signal", "no-trade", "late signal"}:
        return ("shadow", f"lead-lag gate failed: latest market verdict is {latest_market_verdict}")
    if edge_profile == "signal_led_candidate" and signal_led_days >= max(2, market_led_days + 1) and five_minute_windows < 8:
        return ("canary", "lead-lag gate passed for canary: signal-led history with manageable repricing bursts")
    if edge_profile in {"signal_led_candidate", "mixed_balanced"} and signal_led_days >= 1 and five_minute_windows < 12:
        return ("preview", "lead-lag gate passed for preview: edge exists, but repricing remains execution-sensitive")
    return ("shadow", "lead-lag gate failed: market is faster or edge is too noisy")


def regime_gate(
    *,
    late_day_bias: str,
    day_state: str,
    live_window_status: str,
    timing_status: str,
) -> Tuple[str, str]:
    if late_day_bias == "closed" or live_window_status == "closed_by_day_state":
        return ("shadow", "regime gate failed: day already in closeout / post-peak lock")
    if timing_status in {"blind", "severe_drift"}:
        return ("shadow", "regime gate failed: timing regime is blind or severely drifting")
    if timing_status == "unstable" or late_day_bias == "late_risk":
        return ("preview", "regime gate capped at preview: timing regime still unstable or late-risk")
    if day_state in {"PRE_SUNRISE", "UNKNOWN", ""}:
        return ("preview", "regime gate capped at preview: regime not mature enough for action")
    return ("canary", "regime gate passed for canary: regime is interpretable and not late-locked")


def confidence_gate(confidence: Optional[float]) -> Tuple[str, str]:
    if confidence is None:
        return ("shadow", "confidence gate failed: confidence is missing")
    if confidence >= 90.0:
        return ("live", "confidence gate passed for live: very strong confidence")
    if confidence >= 80.0:
        return ("canary", "confidence gate passed for canary: strong confidence")
    if confidence >= 68.0:
        return ("preview", "confidence gate passed for preview: workable confidence")
    return ("shadow", "confidence gate failed: confidence below workable threshold")


def market_sanity_gate(
    *,
    source_statuses: Dict[str, Dict],
    market_window_band: str,
    latest_market_verdict: str,
    five_minute_windows: int,
) -> Tuple[str, str]:
    odds_source = source_statuses.get("odds") or {}
    if latest_market_verdict in {"false positive signal", "no-trade"}:
        return ("shadow", "market sanity gate failed: latest market behavior is noisy or no-trade")
    if market_window_band == "closed":
        return ("shadow", "market sanity gate failed: repricing window already closed")
    if odds_source.get("status") == "fresh" and odds_source.get("health_state") == "healthy" and market_window_band == "open" and five_minute_windows < 8:
        return ("canary", "market sanity gate passed for canary: market feed healthy and repricing window open")
    if market_window_band in {"open", "tight"}:
        return ("preview", "market sanity gate capped at preview: market sanity incomplete or window too tight for action")
    return ("shadow", "market sanity gate failed: market sanity data incomplete")


def peak_timing_gate(
    *,
    timing_status: str,
    peak_timing_error_h: Optional[float],
) -> Tuple[str, str]:
    if timing_status in {"blind", "severe_drift"}:
        return ("shadow", "peak timing gate failed: timing blind/severe")
    if peak_timing_error_h is None:
        return ("preview", "peak timing gate capped at preview: actual error is not fully observed yet")
    if peak_timing_error_h <= 2.0 and timing_status == "stable":
        return ("live", "peak timing gate passed for live: stable timing within 2h")
    if peak_timing_error_h <= 3.0 and timing_status in {"stable", "caution"}:
        return ("canary", "peak timing gate passed for canary: timing within 3h")
    if peak_timing_error_h <= 6.0:
        return ("preview", "peak timing gate capped at preview: timing still usable but not action-clean")
    return ("shadow", "peak timing gate failed: timing drift too large")


def stale_cascade_gate(runtime_issues: Dict[str, object], source_statuses: Dict[str, Dict]) -> Tuple[str, str]:
    metar_pipeline = source_statuses.get("metar_pipeline") or {}
    if bool(runtime_issues.get("listener_stale")):
        return ("shadow", "stale cascade gate failed: listener stale")
    if runtime_issues.get("stale_sources") or runtime_issues.get("stale_cities"):
        return ("shadow", "stale cascade gate failed: stale cascade detected in runtime")
    if metar_pipeline.get("status") != "fresh":
        return ("shadow", "stale cascade gate failed: METAR pipeline is not fresh")
    return ("canary", "stale cascade gate passed: runtime currently stable")


def describe_promotion_block(readiness_rows: Sequence[Dict[str, str]], target_mode: str) -> str:
    if target_mode == "canary":
        stage = "guarded_live"
    elif target_mode == "live":
        stage = "broader_live"
    else:
        stage = "preview"
    verdict = readiness_stage_value(readiness_rows, stage)
    return f"promotion ceiling blocked at {stage}={verdict}"


def build_promotion_criteria_rows(
    *,
    readiness_rows: Sequence[Dict[str, str]],
    source_statuses: Dict[str, Dict],
    runtime_issues: Dict[str, object],
) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    preview_ready = readiness_stage_value(readiness_rows, "preview")
    shadow_ready = readiness_stage_value(readiness_rows, "shadow")
    guarded_ready = readiness_stage_value(readiness_rows, "guarded_live")
    broader_ready = readiness_stage_value(readiness_rows, "broader_live")
    odds = source_statuses.get("odds") or {}
    metar = source_statuses.get("metar_pipeline") or {}

    rows.extend(
        [
            {
                "from_mode": "shadow",
                "to_mode": "preview",
                "criterion_group": "promotion",
                "criterion_name": "preview_stage_verdict",
                "threshold": "preview stage = ready",
                "current_value": preview_ready,
                "status": "pass" if preview_ready == "ready" else "blocked",
                "notes": "manual review is allowed only when preview readiness exists",
            },
            {
                "from_mode": "shadow",
                "to_mode": "preview",
                "criterion_group": "runtime",
                "criterion_name": "no_stale_cascade",
                "threshold": "no listener/source/city stale cascade",
                "current_value": "clear" if not runtime_issues.get("listener_stale") and not runtime_issues.get("stale_sources") and not runtime_issues.get("stale_cities") else "stale_detected",
                "status": "pass" if not runtime_issues.get("listener_stale") and not runtime_issues.get("stale_sources") and not runtime_issues.get("stale_cities") else "blocked",
                "notes": "preview should never be formed from a visibly stale runtime",
            },
            {
                "from_mode": "shadow",
                "to_mode": "preview",
                "criterion_group": "source_health",
                "criterion_name": "metar_pipeline_health",
                "threshold": "metar_pipeline fresh/healthy",
                "current_value": f"{metar.get('status')}/{metar.get('health_state')}",
                "status": "pass" if metar.get("status") == "fresh" and metar.get("health_state") in {"healthy", "degraded"} else "blocked",
                "notes": "source freshness remains the first hard gate even for preview",
            },
            {
                "from_mode": "preview",
                "to_mode": "canary",
                "criterion_group": "promotion",
                "criterion_name": "guarded_live_stage_verdict",
                "threshold": "guarded_live stage = ready",
                "current_value": guarded_ready,
                "status": "pass" if guarded_ready == "ready" else "blocked",
                "notes": "canary is impossible until guarded_live readiness passes",
            },
            {
                "from_mode": "preview",
                "to_mode": "canary",
                "criterion_group": "promotion",
                "criterion_name": "shadow_stage_verdict",
                "threshold": "shadow stage = ready",
                "current_value": shadow_ready,
                "status": "pass" if shadow_ready == "ready" else "blocked",
                "notes": "shadow metrics must already be strong before any action subset",
            },
            {
                "from_mode": "preview",
                "to_mode": "canary",
                "criterion_group": "market_sanity",
                "criterion_name": "odds_source_health",
                "threshold": "odds source fresh/healthy",
                "current_value": f"{odds.get('status')}/{odds.get('health_state')}",
                "status": "pass" if odds.get("status") == "fresh" and odds.get("health_state") == "healthy" else "blocked",
                "notes": "missing market sanity feed forces preview-only behavior",
            },
            {
                "from_mode": "canary",
                "to_mode": "live",
                "criterion_group": "promotion",
                "criterion_name": "broader_live_stage_verdict",
                "threshold": "broader_live stage = ready",
                "current_value": broader_ready,
                "status": "pass" if broader_ready == "ready" else "blocked",
                "notes": "live action requires the strictest global readiness gate",
            },
        ]
    )

    for row in readiness_rows:
        stage = row.get("rollout_stage")
        if stage not in {"shadow", "guarded_live", "broader_live"}:
            continue
        if row.get("metric_name") == "stage_verdict":
            continue
        if stage == "shadow":
            from_mode, to_mode = "shadow", "preview"
        elif stage == "guarded_live":
            from_mode, to_mode = "preview", "canary"
        else:
            from_mode, to_mode = "canary", "live"
        rows.append(
            {
                "from_mode": from_mode,
                "to_mode": to_mode,
                "criterion_group": "activation_readiness",
                "criterion_name": row.get("metric_name"),
                "threshold": row.get("threshold_value"),
                "current_value": row.get("current_value"),
                "status": row.get("status"),
                "notes": f"derived from {stage} activation readiness",
            }
        )
    return rows


def evaluate_city_guardrails(
    *,
    positioning_row: Dict[str, str],
    city_row: Dict[str, str],
    weak_sample: bool,
    readiness_rows: Sequence[Dict[str, str]],
    source_statuses: Dict[str, Dict],
    runtime_issues: Dict[str, object],
) -> Dict[str, object]:
    requested_mode = requested_mode_for_candidate(positioning_row, city_row)
    global_ceiling = promotion_ceiling_mode(readiness_rows)

    confidence = safe_float(positioning_row.get("confidence"))
    signal_led_days = int(safe_float(positioning_row.get("signal_led_days")) or 0)
    market_led_days = int(safe_float(positioning_row.get("market_led_days")) or 0)
    five_minute_windows = int(safe_float(positioning_row.get("five_minute_reprice_windows")) or 0)
    peak_timing_error = safe_float(positioning_row.get("peak_timing_error_h"))

    gates = {
        "evidence_gate": evidence_gate(
            evidence_state=str(positioning_row.get("evidence_state") or city_row.get("evidence_state") or ""),
            latest_grade=str(positioning_row.get("latest_verification_quality") or city_row.get("latest_verification_quality") or ""),
            ops_tag=str(positioning_row.get("ops_tag") or city_row.get("ops_tag") or ""),
            weak_sample=weak_sample,
        ),
        "freshness_gate": freshness_gate(
            freshness_band=str(positioning_row.get("freshness_band") or ""),
            source_statuses=source_statuses,
            runtime_issues=runtime_issues,
        ),
        "lead_lag_gate": lead_lag_gate(
            edge_profile=str(positioning_row.get("edge_profile") or city_row.get("edge_profile") or ""),
            latest_market_verdict=str(city_row.get("latest_market_verdict") or ""),
            signal_led_days=signal_led_days,
            market_led_days=market_led_days,
            five_minute_windows=five_minute_windows,
        ),
        "regime_gate": regime_gate(
            late_day_bias=str(positioning_row.get("late_day_bias") or ""),
            day_state=str(positioning_row.get("day_state") or ""),
            live_window_status=str(positioning_row.get("live_window_status") or ""),
            timing_status=str(positioning_row.get("timing_status") or city_row.get("timing_status") or ""),
        ),
        "confidence_gate": confidence_gate(confidence),
        "market_sanity_gate": market_sanity_gate(
            source_statuses=source_statuses,
            market_window_band=str(positioning_row.get("market_window_band") or ""),
            latest_market_verdict=str(city_row.get("latest_market_verdict") or ""),
            five_minute_windows=five_minute_windows,
        ),
        "peak_timing_gate": peak_timing_gate(
            timing_status=str(positioning_row.get("timing_status") or city_row.get("timing_status") or ""),
            peak_timing_error_h=peak_timing_error,
        ),
        "stale_cascade_gate": stale_cascade_gate(runtime_issues, source_statuses),
    }

    gate_ceiling = mode_min(global_ceiling, *(mode for mode, _ in gates.values()))
    allowed_mode = mode_min(requested_mode, gate_ceiling)
    blocked = MODE_ORDER.get(allowed_mode, -1) < MODE_ORDER.get(requested_mode, -1)

    blocking_gates: List[str] = []
    explanations: List[str] = []
    for gate_name, (gate_mode, explanation) in gates.items():
        if MODE_ORDER.get(gate_mode, -1) < MODE_ORDER.get(requested_mode, -1):
            blocking_gates.append(gate_name)
            explanations.append(explanation)
    if MODE_ORDER.get(global_ceiling, -1) < MODE_ORDER.get(requested_mode, -1):
        blocking_gates.insert(0, "promotion_ceiling")
        explanations.insert(0, describe_promotion_block(readiness_rows, requested_mode))

    return {
        "icao": positioning_row.get("icao") or city_row.get("icao"),
        "city": positioning_row.get("city") or city_row.get("city"),
        "nightly_zone": positioning_row.get("nightly_zone") or city_row.get("zone"),
        "requested_mode": requested_mode,
        "allowed_mode": allowed_mode,
        "global_promotion_ceiling": global_ceiling,
        "blocked": blocked,
        "blocking_gates": ", ".join(blocking_gates),
        "blocking_reason": "; ".join(explanations),
        "action_candidate": city_row.get("actionability") or positioning_row.get("decision"),
        "ops_tag": positioning_row.get("ops_tag") or city_row.get("ops_tag"),
        "evidence_state": positioning_row.get("evidence_state") or city_row.get("evidence_state"),
        "latest_verification_quality": positioning_row.get("latest_verification_quality") or city_row.get("latest_verification_quality"),
        "confidence": confidence,
        "freshness_band": positioning_row.get("freshness_band"),
        "lead_lag_profile": positioning_row.get("edge_profile") or city_row.get("edge_profile"),
        "latest_market_verdict": city_row.get("latest_market_verdict"),
        "market_window_band": positioning_row.get("market_window_band"),
        "peak_timing_error_h": peak_timing_error,
        "timing_status": positioning_row.get("timing_status") or city_row.get("timing_status"),
        "day_state": positioning_row.get("day_state"),
        "live_window_status": positioning_row.get("live_window_status"),
        "evidence_gate": gates["evidence_gate"][0],
        "freshness_gate": gates["freshness_gate"][0],
        "lead_lag_gate": gates["lead_lag_gate"][0],
        "regime_gate": gates["regime_gate"][0],
        "confidence_gate": gates["confidence_gate"][0],
        "market_sanity_gate": gates["market_sanity_gate"][0],
        "peak_timing_gate": gates["peak_timing_gate"][0],
        "stale_cascade_gate": gates["stale_cascade_gate"][0],
    }


def render_shadow_action_guardrails(
    *,
    evaluation_rows: Sequence[Dict[str, object]],
    readiness_rows: Sequence[Dict[str, str]],
) -> str:
    global_ceiling = promotion_ceiling_mode(readiness_rows)
    requested_counts = Counter(str(row.get("requested_mode") or "") for row in evaluation_rows)
    allowed_counts = Counter(str(row.get("allowed_mode") or "") for row in evaluation_rows)
    blocked_rows = [row for row in evaluation_rows if row.get("blocked")]
    block_counts = Counter()
    for row in blocked_rows:
        for item in str(row.get("blocking_gates") or "").split(","):
            item = item.strip()
            if item:
                block_counts[item] += 1

    return "\n".join(
        [
            "# Shadow-to-action guardrails",
            "",
            "## Goal",
            "- Separate research signal from any action path and let safety gates win over signal enthusiasm.",
            "",
            "## Current status",
            f"- Global promotion ceiling now: **{global_ceiling}**.",
            f"- Requested modes: `shadow={requested_counts.get('shadow', 0)}`, `preview={requested_counts.get('preview', 0)}`, `canary={requested_counts.get('canary', 0)}`, `live={requested_counts.get('live', 0)}`.",
            f"- Allowed modes after gates: `shadow={allowed_counts.get('shadow', 0)}`, `preview={allowed_counts.get('preview', 0)}`, `canary={allowed_counts.get('canary', 0)}`, `live={allowed_counts.get('live', 0)}`.",
            f"- Blocked candidates logged: **{len(blocked_rows)}**.",
            "",
            "## Hard rule",
            "- If any action gate fails, the signal is retained for analysis but action is blocked.",
            "- If data are incomplete or ambiguous, the mode falls back to `shadow` or `preview`, never to `canary` or `live`.",
            "- If promotion readiness conflicts with city-level enthusiasm, promotion readiness wins.",
            "",
            "## Most common blocking gates",
            render_table(
                ["Gate", "Blocked cases"],
                [[gate, count] for gate, count in block_counts.most_common()],
            ),
            "",
            "## Current city outcomes",
            render_table(
                ["City", "Requested", "Allowed", "Blocking gates", "Reason"],
                [
                    [
                        row["icao"],
                        row["requested_mode"],
                        row["allowed_mode"],
                        row["blocking_gates"] or "-",
                        row["blocking_reason"] or "-",
                    ]
                    for row in evaluation_rows
                ],
            ),
        ]
    ) + "\n"


def render_decision_gate_spec() -> str:
    return "\n".join(
        [
            "# Decision gate spec",
            "",
            "## Evaluation order",
            "1. Determine requested mode from current signal posture: `shadow`, `preview`, or `canary`.",
            "2. Apply the global promotion ceiling from activation readiness.",
            "3. Evaluate every hard gate independently.",
            "4. Final allowed mode is the minimum of requested mode, promotion ceiling, and all gate ceilings.",
            "5. If final allowed mode is lower than requested mode, action is blocked and the reason is written to the blocked-action log.",
            "",
            "## Required gates",
            render_table(
                ["Gate", "What it checks", "Preview ceiling", "Canary ceiling", "Live ceiling"],
                [
                    ["evidence_gate", "verified maturity / grade / ops tag / weak sample", "usable evidence", "live or verified support with A/B quality", "same plus broader promotion readiness"],
                    ["freshness_gate", "source freshness and live METAR path", "aging obs allowed", "fresh obs + non-cache METAR path", "same"],
                    ["lead_lag_gate", "signal-led advantage vs market", "tentative edge", "clear signal-led edge + manageable 5m bursts", "same"],
                    ["regime_gate", "late-day lock, state, timing regime", "interpretable but unstable allowed", "open and interpretable regime", "same"],
                    ["confidence_gate", "current confidence strength", ">=68", ">=80", ">=90"],
                    ["market_sanity_gate", "odds feed / repricing window sanity", "open or tight window", "fresh market sanity feed + open window", "same"],
                    ["peak_timing_gate", "timing drift / peak consistency", "<=6h usable", "<=3h", "<=2h stable"],
                    ["stale_cascade_gate", "runtime stale cascade / listener / source stability", "must be clear", "must be clear", "must be clear"],
                ],
            ),
            "",
            "## Safety precedence",
            "- Promotion ceiling beats city-level enthusiasm.",
            "- Runtime stale or missing market sanity downgrades action before any signal score matters.",
            "- `no-trade`, `backfill_only`, and `D/F` verification quality collapse the mode to `shadow`.",
        ]
    ) + "\n"


def render_shadow_mode_policy() -> str:
    return "\n".join(
        [
            "# Shadow mode policy",
            "",
            "## Purpose",
            "- Keep collecting and evaluating signals without any right to action when evidence is incomplete, unstable, or operationally unsafe.",
            "",
            "## Fall back to shadow when",
            "- evidence is `backfill_only`, `no_verified_rows`, or verification quality is `D/F`;",
            "- freshness is stale or the runtime shows a stale cascade;",
            "- peak timing is blind/severely drifting;",
            "- market sanity is missing and the signal is otherwise action-like;",
            "- requested mode is ambiguous or promotion readiness is below the requested mode.",
            "",
            "## What shadow still keeps",
            "- full signal trace for post-analysis;",
            "- gate-by-gate failure reasons;",
            "- city-level candidate history for future preview/canary promotion.",
            "",
            "## What shadow never allows",
            "- autonomous entry;",
            "- canary promotion by manual optimism;",
            "- overriding blocked gates with narrative confidence.",
        ]
    ) + "\n"


def render_canary_entry_conditions(
    *,
    evaluation_rows: Sequence[Dict[str, object]],
    readiness_rows: Sequence[Dict[str, str]],
) -> str:
    canary_ready_rows = [row for row in evaluation_rows if row.get("allowed_mode") in {"canary", "live"}]
    return "\n".join(
        [
            "# Canary entry conditions",
            "",
            "## Canary is allowed only if",
            "- global `guarded_live` promotion readiness is `ready`;",
            "- evidence gate is at least `canary`;",
            "- freshness gate is `canary` with a live, non-cache METAR path;",
            "- lead-lag gate is `canary` with a real signal-led profile;",
            "- regime gate is not late-locked;",
            "- confidence is at least `80`;",
            "- market sanity gate is `canary` with healthy market feed and non-closed repricing window;",
            "- peak timing gate is `canary` or better;",
            "- stale cascade gate is clear.",
            "",
            "## Current state",
            f"- Global guarded-live verdict: **{readiness_stage_value(readiness_rows, 'guarded_live')}**.",
            f"- Cities currently reaching canary or better after all gates: **{', '.join(row['icao'] for row in canary_ready_rows) if canary_ready_rows else 'none'}**.",
            "",
            "## Policy",
            "- If any one of the above is missing, the mode falls back to `preview` or `shadow`.",
            "- Canary is a narrow subset only; it is never inferred from a single green nightly zone.",
        ]
    ) + "\n"


def build_guardrail_outputs(repo_root: Path) -> Dict[str, object]:
    report_dir = repo_root / "reports" / "analysis"
    report_dir.mkdir(parents=True, exist_ok=True)

    positioning_rows = load_csv_rows(report_dir / "current_positioning_matrix.csv")
    city_rows = {row["icao"]: row for row in load_csv_rows(report_dir / "city_status_matrix.csv")}
    readiness_rows = load_csv_rows(report_dir / "confidence_activation_readiness.csv")
    reliability_rows = {row["icao"]: row for row in load_csv_rows(report_dir / "source_city_reliability.csv")}
    runtime_snapshot = load_json(repo_root / "runtime" / "polymeteo_minute_state.json")
    source_statuses = runtime_snapshot.get("sources") or {}
    runtime_issues = runtime_snapshot.get("issues") or {}

    evaluation_rows: List[Dict[str, object]] = []
    for positioning_row in positioning_rows:
        icao = str(positioning_row.get("icao") or "")
        city_row = city_rows.get(icao, {})
        reliability_row = reliability_rows.get(icao, {})
        weak_sample = str(reliability_row.get("weak_sample_flag") or "").strip().lower() in {"1", "true", "yes"}
        evaluation_rows.append(
            evaluate_city_guardrails(
                positioning_row=positioning_row,
                city_row=city_row,
                weak_sample=weak_sample,
                readiness_rows=readiness_rows,
                source_statuses=source_statuses,
                runtime_issues=runtime_issues,
            )
        )

    promotion_rows = build_promotion_criteria_rows(
        readiness_rows=readiness_rows,
        source_statuses=source_statuses,
        runtime_issues=runtime_issues,
    )
    blocked_rows = [row for row in evaluation_rows if row.get("blocked")]

    guardrails_path = report_dir / "shadow_action_guardrails.md"
    decision_gate_path = report_dir / "decision_gate_spec.md"
    promotion_csv_path = report_dir / "promotion_criteria_matrix.csv"
    shadow_policy_path = report_dir / "shadow_mode_policy.md"
    canary_conditions_path = report_dir / "canary_entry_conditions.md"
    blocked_log_path = report_dir / "blocked_action_log.csv"

    guardrails_path.write_text(
        render_shadow_action_guardrails(
            evaluation_rows=evaluation_rows,
            readiness_rows=readiness_rows,
        ),
        encoding="utf-8",
    )
    decision_gate_path.write_text(render_decision_gate_spec(), encoding="utf-8")
    shadow_policy_path.write_text(render_shadow_mode_policy(), encoding="utf-8")
    canary_conditions_path.write_text(
        render_canary_entry_conditions(
            evaluation_rows=evaluation_rows,
            readiness_rows=readiness_rows,
        ),
        encoding="utf-8",
    )

    for path, rows in (
        (promotion_csv_path, promotion_rows),
        (blocked_log_path, blocked_rows),
    ):
        fieldnames = sorted({key for row in rows for key in row.keys()}) if rows else []
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    return {
        "guardrails_path": guardrails_path,
        "decision_gate_path": decision_gate_path,
        "promotion_criteria_path": promotion_csv_path,
        "shadow_mode_policy_path": shadow_policy_path,
        "canary_entry_conditions_path": canary_conditions_path,
        "blocked_action_log_path": blocked_log_path,
        "evaluation_rows": evaluation_rows,
        "blocked_rows": blocked_rows,
        "promotion_rows": promotion_rows,
        "promotion_ceiling_mode": promotion_ceiling_mode(readiness_rows),
    }
