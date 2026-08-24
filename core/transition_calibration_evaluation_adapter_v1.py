"""Join frozen probability receipts to later official outcomes without leakage."""

from __future__ import annotations

import json
from typing import Any, Iterable, Mapping


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def build_evaluation_rows(
    probability_receipts: Iterable[Mapping[str, Any]],
    outcome_evaluations: Iterable[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    receipts: dict[str, dict[str, Any]] = {}
    for raw in probability_receipts:
        row = dict(raw)
        identity = str(row.get("shadow_observation_id") or "")
        if not identity:
            continue
        existing = receipts.get(identity)
        if existing is not None and _canonical(existing) != _canonical(row):
            # Observer re-runs may change only the diagnostic record timestamp.
            left = {key: value for key, value in existing.items() if key != "observer_recorded_at_utc"}
            right = {key: value for key, value in row.items() if key != "observer_recorded_at_utc"}
            if _canonical(left) != _canonical(right):
                raise ValueError("EVALUATION_ADAPTER_PROBABILITY_COLLISION")
        receipts[identity] = row
    outcomes: dict[str, dict[str, Any]] = {}
    for raw in outcome_evaluations:
        row = dict(raw)
        identity = str(row.get("shadow_observation_id") or "")
        if not identity:
            continue
        if identity in outcomes and _canonical(outcomes[identity]) != _canonical(row):
            raise ValueError("EVALUATION_ADAPTER_OUTCOME_COLLISION")
        outcomes[identity] = row

    rows = []
    reasons: dict[str, int] = {}
    for identity, outcome in sorted(outcomes.items()):
        if outcome.get("status") != "LABELLED":
            reasons["OUTCOME_NOT_LABELLED"] = reasons.get("OUTCOME_NOT_LABELLED", 0) + 1
            continue
        receipt = receipts.get(identity)
        if receipt is None:
            reasons["PROBABILITY_RECEIPT_MISSING"] = reasons.get("PROBABILITY_RECEIPT_MISSING", 0) + 1
            continue
        if receipt.get("status") != "SCORED":
            reasons["PROBABILITY_RECEIPT_NOT_SCORED"] = reasons.get("PROBABILITY_RECEIPT_NOT_SCORED", 0) + 1
            continue
        outputs = receipt.get("probability_outputs")
        outputs = outputs if isinstance(outputs, list) else []
        by_role = {row.get("model_role"): row for row in outputs if isinstance(row, Mapping)}
        if set(by_role) != {"FULL_CONTROL", "SIMPLIFIED_SHADOW"}:
            reasons["PAIRED_PROBABILITIES_MISSING"] = reasons.get("PAIRED_PROBABILITIES_MISSING", 0) + 1
            continue
        rows.append({
            "observation_id": identity,
            "dataset_row_id": receipt.get("dataset_row_id"),
            "station": receipt.get("station"),
            "station_local_date": receipt.get("market_date"),
            "decision_at_utc": receipt.get("decision_at_utc"),
            "label_known_at_utc": outcome.get("label_known_at_utc"),
            "label": bool(outcome.get("target_next_reached")),
            "full_raw": by_role["FULL_CONTROL"].get("transition_probability_raw"),
            "simplified_raw": by_role["SIMPLIFIED_SHADOW"].get("transition_probability_raw"),
            # Existing Transition receipts do not prove a post-decision
            # request/receive two-sided book.  Never synthesize midpoint from a
            # later or merely captured quote.
            "market_midpoint": None,
            "market_status": "WAITING_CAUSAL_REQUEST_RECEIVE_BOOK",
            "label_source": (outcome.get("label_evidence") or {}).get("closeout_reason"),
        })
    return rows, {
        "probability_receipt_count": len(receipts),
        "outcome_evaluation_count": len(outcomes),
        "evaluation_row_count": len(rows),
        "rejection_reasons": dict(sorted(reasons.items())),
        "market_midpoint_available_count": 0,
        "market_midpoint_waiting_count": len(rows),
        "safety": {"economic_authority": False, "future_market_fill_allowed": False},
    }

