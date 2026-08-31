"""Official-outcome scoring for paired Transition V2 shadow observations."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Mapping

from core.transition_outcome_labels_v2 import label_from_official_closeout


SCHEMA = "transition_shadow_outcome_evaluation_v1"


def evaluate_shadow_outcome(
    receipt: Mapping[str, Any], row: Mapping[str, Any],
    passport: Mapping[str, Any] | None,
) -> dict[str, Any]:
    if receipt.get("status") != "SCORED" or receipt.get("probability_output_count") != 2:
        return {"status": "REJECTED", "reason_code": "PAIRED_SHADOW_RECEIPT_NOT_SCORED"}
    if receipt.get("dataset_row_id") != row.get("dataset_row_id"):
        return {"status": "REJECTED", "reason_code": "OUTCOME_DATASET_ROW_ID_MISMATCH"}
    if not isinstance(passport, Mapping) or passport.get("status") != "PROVEN":
        return {
            "status": "WAITING", "reason_code": "OFFICIAL_OUTCOME_NOT_PROVEN",
            "shadow_observation_id": receipt.get("shadow_observation_id"),
        }
    labelled = label_from_official_closeout(row, passport)
    if labelled.row is None:
        return {
            "status": "REJECTED", "reason_code": labelled.reason_code,
            "shadow_observation_id": receipt.get("shadow_observation_id"),
        }
    target = 1.0 if labelled.row["target_next_reached"] else 0.0
    scores = []
    for output in receipt["probability_outputs"]:
        probability = float(output["calibrated_p_next"])
        clipped = max(1e-12, min(1.0 - 1e-12, probability))
        scores.append({
            "model_role": output["model_role"],
            "model_version": output["model_version"],
            "calibration_version": output["calibration_version"],
            "calibrated_p_next": probability,
            "brier": (probability - target) ** 2,
            "log_loss": -(target * math.log(clipped) + (1.0 - target) * math.log(1.0 - clipped)),
            "classification_correct_at_0_5_diagnostic_only": (probability >= 0.5) == bool(target),
        })
    identity = {
        "shadow_observation_id": receipt["shadow_observation_id"],
        "label_receipt_id": labelled.row["label_receipt_id"],
    }
    evaluation_id = hashlib.sha256(json.dumps(
        identity, sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()
    return {
        "schema_version": SCHEMA,
        "shadow_outcome_evaluation_id": evaluation_id,
        "shadow_observation_id": receipt["shadow_observation_id"],
        "dataset_row_id": row["dataset_row_id"],
        "station": row["station"],
        "market_date": row["market_date"],
        "target_next_reached": bool(target),
        "label_known_at_utc": labelled.row["label_known_at_utc"],
        "label_receipt_id": labelled.row["label_receipt_id"],
        "label_evidence": labelled.row["label_evidence"],
        "status": "LABELLED",
        "reason_code": "PAIRED_SHADOW_OFFICIAL_OUTCOME_SCORED",
        "model_scores": scores,
        "safety": {
            "paper_only": True, "shadow_only": True,
            "decision_influence": False, "economic_eligible": False,
            "paper_entry_allowed": False, "orders_sent": False,
        },
    }
