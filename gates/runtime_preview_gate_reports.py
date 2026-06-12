from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional, Sequence


def _safe_float(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _boolish(value) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def _render_table(headers: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    if not rows:
        return "_no rows_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def render_policy_gate_report(
    rows: Sequence[Dict[str, object]],
    current_streaks: Optional[Dict[str, Dict[str, object]]] = None,
) -> str:
    current_streaks = current_streaks or {}
    verdict_counts = Counter(str(row.get("preview_verdict") or "") for row in rows)
    blocked = [row for row in rows if str(row.get("preview_verdict") or "") == "block_preview"]
    review = [row for row in rows if str(row.get("preview_verdict") or "") == "needs_review"]
    allowed = [row for row in rows if str(row.get("preview_verdict") or "") == "allow_preview"]

    streak_rows = []
    for row in blocked[:10]:
        streak = current_streaks.get(str(row.get("icao") or ""), {})
        streak_rows.append(
            [
                row.get("icao") or "",
                streak.get("cycles_in_state") or 1,
                streak.get("segment_started_at_utc") or row.get("updated_at_utc") or "",
                row.get("blocking_gates") or "",
                row.get("blocking_reason") or "",
            ]
        )

    lines = [
        "# Policy Gate Report",
        "",
        "## Executive summary",
        f"- Preview candidates allowed: **{verdict_counts.get('allow_preview', 0)}**.",
        f"- Preview candidates needing review: **{verdict_counts.get('needs_review', 0)}**.",
        f"- Preview candidates blocked: **{verdict_counts.get('block_preview', 0)}**.",
        "- This gate is runtime-only and never sends live orders. It only tags and logs signals.",
        "",
        "## Allowed preview candidates",
        _render_table(
            ["ICAO", "Decision", "Zone", "Allowed", "Signal conf", "Gate conf", "Conf thr", "Edge", "Reason"],
            [
                [
                    row.get("icao") or "",
                    row.get("decision") or "",
                    row.get("nightly_zone") or "",
                    row.get("allowed_mode") or "",
                    row.get("signal_confidence") or "",
                    row.get("gate_confidence") or "",
                    row.get("confidence_threshold") or "",
                    "" if row.get("edge_pct") in (None, "") else f"{float(row['edge_pct']):+.3f}",
                    row.get("decision_reason") or row.get("blocking_reason") or "",
                ]
                for row in allowed[:8]
            ],
        ),
        "",
        "## Needs review",
        _render_table(
            ["ICAO", "Decision", "Requested", "Allowed", "Signal conf", "Gate conf", "Conf thr", "Blocking gates", "Reason"],
            [
                [
                    row.get("icao") or "",
                    row.get("decision") or "",
                    row.get("requested_mode") or "",
                    row.get("allowed_mode") or "",
                    row.get("signal_confidence") or "",
                    row.get("gate_confidence") or "",
                    row.get("confidence_threshold") or "",
                    row.get("blocking_gates") or "",
                    row.get("blocking_reason") or "",
                ]
                for row in review[:8]
            ],
        ),
        "",
        "## Blocked preview candidates",
        _render_table(
            ["ICAO", "Decision", "Signal conf", "Gate conf", "Conf thr", "Blocking gates", "Reason"],
            [
                [
                    row.get("icao") or "",
                    row.get("decision") or "",
                    row.get("signal_confidence") or "",
                    row.get("gate_confidence") or "",
                    row.get("confidence_threshold") or "",
                    row.get("blocking_gates") or "",
                    row.get("blocking_reason") or "",
                ]
                for row in blocked[:10]
            ],
        ),
        "",
        "## Current blocked streaks",
        _render_table(
            ["ICAO", "Cycles", "Blocked since", "Gates", "Reason"],
            streak_rows,
        ),
    ]
    return "\n".join(lines) + "\n"


def render_preview_decision_timeline_report(
    timeline_rows: Sequence[Dict[str, object]],
    current_streaks: Dict[str, Dict[str, object]],
) -> str:
    recent_rows = sorted(
        timeline_rows,
        key=lambda row: str(row.get("segment_last_seen_at_utc") or ""),
        reverse=True,
    )[:15]
    current_rows = sorted(
        current_streaks.values(),
        key=lambda row: (
            {"allow_preview": 0, "needs_review": 1, "block_preview": 2}.get(str(row.get("preview_verdict") or ""), 9),
            -int(row.get("cycles_in_state") or 0),
            str(row.get("icao") or ""),
        ),
    )

    lines = [
        "# Preview Decision Timeline",
        "",
        "## What this shows",
        "- `preview_gate_history.csv` records every runtime evaluation cycle.",
        "- `preview_decision_timeline.csv` compresses that history into state segments per city.",
        "- This is still preview-only enforcement: no live action is triggered here.",
        "",
        "## Current streaks",
        _render_table(
            ["ICAO", "Verdict", "Cycles", "Since", "Decision", "Signal conf", "Gate conf", "Conf thr", "Gates"],
            [
                [
                    row.get("icao") or "",
                    row.get("preview_verdict") or "",
                    row.get("cycles_in_state") or 0,
                    row.get("segment_started_at_utc") or "",
                    row.get("decision") or "",
                    row.get("signal_confidence") or "",
                    row.get("gate_confidence") or "",
                    row.get("confidence_threshold") or "",
                    row.get("blocking_gates") or "",
                ]
                for row in current_rows[:12]
            ],
        ),
        "",
        "## Recent transitions",
        _render_table(
            ["ICAO", "Started", "Last seen", "Cycles", "Verdict", "Decision", "Signal conf", "Gate conf", "Conf thr", "Reason"],
            [
                [
                    row.get("icao") or "",
                    row.get("segment_started_at_utc") or "",
                    row.get("segment_last_seen_at_utc") or "",
                    row.get("cycles_in_state") or 0,
                    row.get("preview_verdict") or "",
                    row.get("decision") or "",
                    row.get("signal_confidence") or "",
                    row.get("gate_confidence") or "",
                    row.get("confidence_threshold") or "",
                    row.get("blocking_reason") or row.get("decision_reason") or "",
                ]
                for row in recent_rows
            ],
        ),
    ]
    return "\n".join(lines) + "\n"


def render_preview_gate_stats(
    rows: Sequence[Dict[str, object]],
    history_rows: Sequence[Dict[str, object]],
    current_streaks: Optional[Dict[str, Dict[str, object]]] = None,
) -> str:
    current_streaks = current_streaks or {}
    verdict_counts = Counter(str(row.get("preview_verdict") or "") for row in rows)
    blocking_gate_counts = Counter()
    pressure_class_counts = Counter(str(row.get("preview_pressure_class") or "") for row in rows)
    threshold_miss_count = 0
    startup_pressure_count = 0
    late_day_pressure_count = 0
    structural_market_count = 0
    candidate_rows = [row for row in rows if _boolish(row.get("preview_subset_candidate"))]
    for row in rows:
        for gate in [item.strip() for item in str(row.get("blocking_gates") or "").split(",") if item.strip()]:
            blocking_gate_counts[gate] += 1
        pressure_class = str(row.get("preview_pressure_class") or "")
        if pressure_class == "startup_transitional":
            startup_pressure_count += 1
        if pressure_class == "late_day_regime_lock":
            late_day_pressure_count += 1
        if pressure_class in {"market_structural", "promotion_or_evidence", "shadow_only_policy"}:
            structural_market_count += 1
        confidence = _safe_float(row.get("gate_confidence"))
        if confidence is None:
            confidence = _safe_float(row.get("confidence"))
        threshold = _safe_float(row.get("confidence_threshold"))
        if confidence is not None and threshold is not None and confidence < threshold:
            threshold_miss_count += 1

    total = len(rows)
    blocked = verdict_counts.get("block_preview", 0)
    blocked_ratio = (blocked / total) if total else 0.0
    persistent_blocked = sorted(
        [
            streak
            for streak in current_streaks.values()
            if str(streak.get("preview_verdict") or "") == "block_preview"
            and int(streak.get("cycles_in_state") or 0) >= 5
        ],
        key=lambda row: (-int(row.get("cycles_in_state") or 0), str(row.get("icao") or "")),
    )
    structural_gates = {"lead_lag_gate", "market_sanity_gate", "regime_gate", "shadow_only_policy", "promotion_ceiling"}
    persistent_structural_blocks = sum(
        1
        for streak in persistent_blocked
        if structural_gates.intersection(
            {item.strip() for item in str(streak.get("blocking_gates") or "").split(",") if item.strip()}
        )
    )

    policy_read = "balanced"
    if blocked and startup_pressure_count / max(blocked, 1) >= 0.6:
        policy_read = "startup_hold"
    elif total and blocked_ratio >= 0.8:
        if persistent_blocked and persistent_structural_blocks / max(len(persistent_blocked), 1) >= 0.6:
            policy_read = "structural_pressure"
        else:
            policy_read = "too_strict"
    elif total and verdict_counts.get("allow_preview", 0) >= max(4, total // 2) and threshold_miss_count == 0:
        policy_read = "possibly_too_soft"

    lines = [
        "# Preview Gate Stats",
        "",
        "## Snapshot",
        f"- Total gated signals: **{total}**.",
        f"- Allowed: **{verdict_counts.get('allow_preview', 0)}**.",
        f"- Needs review: **{verdict_counts.get('needs_review', 0)}**.",
        f"- Blocked: **{blocked}**.",
        f"- History rows accumulated: **{len(history_rows)}**.",
        f"- Confidence/threshold misses this cycle: **{threshold_miss_count}**.",
        f"- Startup-pressure blocks this cycle: **{startup_pressure_count}**.",
        f"- Late-day / regime locks this cycle: **{late_day_pressure_count}**.",
        f"- Structural market / policy blocks this cycle: **{structural_market_count}**.",
        f"- Persistent blocked cities (>=5 cycles): **{len(persistent_blocked)}**.",
        f"- Preview-ready subset candidates this cycle: **{len(candidate_rows)}**.",
        "",
        "## Pressure classes",
        _render_table(
            ["Class", "Hits"],
            [[label, hits] for label, hits in pressure_class_counts.most_common() if label],
        ),
        "",
        "## Most common blocking rules",
        _render_table(
            ["Gate", "Hits"],
            [[gate, hits] for gate, hits in blocking_gate_counts.most_common(8)],
        ),
        "",
        "## Persistent blocked cities",
        _render_table(
            ["ICAO", "Cycles", "Gates", "Reason"],
            [
                [
                    streak.get("icao") or "",
                    streak.get("cycles_in_state") or 0,
                    streak.get("blocking_gates") or "",
                    streak.get("blocking_reason") or "",
                ]
                for streak in persistent_blocked[:8]
            ],
        ),
        "",
        "## Preview-ready subset candidates",
        _render_table(
            ["ICAO", "Zone", "Decision", "Window", "Timing", "Conf margin", "Reason"],
            [
                [
                    row.get("icao") or "",
                    row.get("nightly_zone") or "",
                    row.get("decision") or "",
                    row.get("market_window_band") or "",
                    row.get("timing_status") or "",
                    row.get("confidence_margin") or "",
                    row.get("preview_subset_reason") or "",
                ]
                for row in candidate_rows[:8]
            ],
        ),
        "",
        "## Policy read",
        f"- Current read: **{policy_read}**.",
        "- `startup_hold` means the gate is mostly reacting to startup or recovery conditions, not to steady-state policy pressure.",
        "- `structural_pressure` means most long blocked streaks come from lead-lag / market / regime limits, not from warmup noise.",
        "- `too_strict` means almost every candidate dies at the first preview gate.",
        "- `possibly_too_soft` means many candidates survive without threshold pressure.",
        "",
    ]
    return "\n".join(lines) + "\n"


def render_preview_subset_candidates_report(rows: Sequence[Dict[str, object]]) -> str:
    candidates = [row for row in rows if _boolish(row.get("preview_subset_candidate"))]
    lines = [
        "# Preview Subset Candidates",
        "",
        "## What this means",
        "- These are not live-action approvals.",
        "- This shortlist only marks cities that look operationally closest to preview usability in the current cycle.",
        "- Typical pattern: fresh data, usable confidence, no hard shadow-only policy, but blocked by lead-lag or late-day regime timing.",
        "",
        "## Current candidates",
        _render_table(
            ["ICAO", "City", "Zone", "Decision", "Window", "Timing", "Conf margin", "Reason"],
            [
                [
                    row.get("icao") or "",
                    row.get("city") or "",
                    row.get("nightly_zone") or "",
                    row.get("decision") or "",
                    row.get("market_window_band") or "",
                    row.get("timing_status") or "",
                    row.get("confidence_margin") or "",
                    row.get("preview_subset_reason") or "",
                ]
                for row in candidates
            ],
        ),
    ]
    return "\n".join(lines) + "\n"
