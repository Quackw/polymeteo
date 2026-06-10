"""Durable observed-source split diagnostics for weather-brain source repair.

Pure helper extracted from the runner-facing source reliability board. It reads
an already-loaded journal payload and returns review-only durability evidence;
it does not write files or change gates, Telegram, paper permissions, or live
policy.
"""

from __future__ import annotations

import math
from collections import Counter
from pathlib import Path
from typing import Any, Mapping


def _safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def observed_source_split_durable_detail(
    *,
    icao: str,
    journal_payload: Mapping[str, Any],
    journal_path: Path | None,
) -> dict[str, Any]:
    min_samples = 3
    samples = [
        sample
        for sample in journal_payload.get("samples", [])
        if isinstance(sample, Mapping) and str(sample.get("icao") or "").upper() == icao
    ]
    samples = sorted(samples, key=lambda item: str(item.get("recorded_at_utc") or ""))
    sample_count = len(samples)
    exact_counts: Counter[str] = Counter()
    closest_counts: Counter[str] = Counter()
    error_totals: dict[str, float] = {}
    error_counts: Counter[str] = Counter()
    latest_decisions = [
        sample.get("observed_source_split_decision")
        for sample in samples[-5:]
        if sample.get("observed_source_split_decision")
    ]
    for sample in samples:
        for source_name in sample.get("observed_source_exact_match_sources") or []:
            exact_counts[str(source_name)] += 1
        for source_name in sample.get("observed_source_closest_sources") or []:
            closest_counts[str(source_name)] += 1
        errors = sample.get("observed_source_errors_c")
        if isinstance(errors, Mapping):
            for source_name, error_value in errors.items():
                parsed = _safe_float(error_value)
                if parsed is None:
                    continue
                key = str(source_name)
                error_totals[key] = error_totals.get(key, 0.0) + parsed
                error_counts[key] += 1
    avg_errors = {
        source_name: round(total / error_counts[source_name], 2)
        for source_name, total in sorted(error_totals.items())
        if error_counts[source_name]
    }
    preferred_source: str | None = None
    deweight_candidates: list[str] = []
    durable_decision = "collect_more_source_split_samples"
    operator_decision = "collect durable observed-source samples before choosing or deweighting any source"
    if sample_count >= min_samples:
        strongest_exact = exact_counts.most_common(1)
        strongest_closest = closest_counts.most_common(1)
        if strongest_exact and strongest_exact[0][1] >= 2:
            preferred_source = strongest_exact[0][0]
            deweight_candidates = sorted(
                source_name
                for source_name, avg_error in avg_errors.items()
                if source_name != preferred_source and avg_error >= 1.5
            )
            durable_decision = "preferred_source_candidate_review_only"
            operator_decision = (
                f"{preferred_source} has durable truth support; keep TG/live suppressed until operator review and full strict gate"
            )
        elif strongest_closest and strongest_closest[0][1] >= 2:
            preferred_source = strongest_closest[0][0]
            deweight_candidates = sorted(
                source_name
                for source_name, avg_error in avg_errors.items()
                if source_name != preferred_source and avg_error >= 2.0
            )
            durable_decision = "closest_source_candidate_review_only"
            operator_decision = (
                f"{preferred_source} is repeatedly closest to truth; use as review evidence only until more closeouts confirm"
            )
        else:
            durable_decision = "durable_split_unresolved"
            operator_decision = "durable samples still do not isolate one reliable observed source; keep suppressed"
    return {
        "observed_source_split_durable_sample_count": sample_count,
        "observed_source_split_durable_min_samples": min_samples,
        "observed_source_split_durable_rows_to_resolution": max(0, min_samples - sample_count),
        "observed_source_split_journal_state": "durable_journal_active" if journal_path else "current_payload_only",
        "observed_source_split_journal_path": str(journal_path) if journal_path else None,
        "observed_source_truth_exact_counts": dict(sorted(exact_counts.items())),
        "observed_source_truth_closest_counts": dict(sorted(closest_counts.items())),
        "observed_source_avg_abs_error_c": avg_errors,
        "observed_source_durable_decision": durable_decision,
        "observed_source_durable_preferred_source": preferred_source,
        "observed_source_durable_deweight_candidates": deweight_candidates,
        "observed_source_durable_operator_decision": operator_decision,
        "observed_source_recent_split_decisions": latest_decisions,
        "observed_source_split_sample_keys": [
            str(sample.get("sample_key")) for sample in samples[-5:] if sample.get("sample_key")
        ],
    }
