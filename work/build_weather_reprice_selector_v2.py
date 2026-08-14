#!/usr/bin/env python3
"""Prospective selector over the frozen weather reprice laboratory.

The selector does not create or mutate laboratory positions.  It records which
new v1 entry groups would belong to a conservative CORE cohort or to a small
TAIL_FLIP research cohort.  Calibration uses only exact official outcomes that
were already closed before the candidate entry timestamp.  Existing v1 entry
groups are seeded on initialization and can never be backfilled.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Iterable, Mapping


ROOT = Path(__file__).resolve().parents[1]
CONTRACT_SCHEMA = "weather_reprice_selector_contract_v2"
STATE_SCHEMA = "weather_reprice_selector_state_v2"
REPORT_SCHEMA = "weather_reprice_selector_report_v2"
LAB_STATE_SCHEMA = "weather_reprice_strategy_lab_state_v1"
REQUIRED_POLICIES = {
    "HOLD_OFFICIAL",
    "REPRICE_TP25",
    "REPRICE_TP50",
    "REPRICE_TP90",
    "SPLIT_TP25_TP90_HOLD",
}
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def sha256_json(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as stream:
        return json.load(stream)


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    with incoming.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(incoming, path)


def read_contract(path: Path) -> dict[str, Any]:
    value = read_json(path)
    if not isinstance(value, dict) or value.get("schema_version") != CONTRACT_SCHEMA:
        raise ValueError("selector contract schema mismatch")
    if value.get("safety") != SAFETY:
        raise ValueError("selector safety contract mismatch")
    calibration = value.get("calibration") or {}
    edges = calibration.get("probability_bin_edges") or []
    if (
        not isinstance(edges, list)
        or len(edges) < 3
        or any(number(row) is None for row in edges)
        or [float(row) for row in edges] != sorted(float(row) for row in edges)
        or float(edges[0]) != 0.0
        or float(edges[-1]) <= 1.0
    ):
        raise ValueError("probability bin edges invalid")
    for key in ("minimum_bin_samples", "minimum_family_samples"):
        if int(calibration.get(key) or 0) < 1:
            raise ValueError(f"{key} invalid")
    alpha = number(calibration.get("beta_prior_alpha"))
    beta = number(calibration.get("beta_prior_beta"))
    z = number(calibration.get("wilson_one_sided_z"))
    if alpha is None or beta is None or alpha <= 0 or beta <= 0:
        raise ValueError("beta prior invalid")
    if z is None or z <= 0 or z > 4:
        raise ValueError("wilson z invalid")
    tail = value.get("tail_flip") or {}
    if not 0 < float(tail.get("maximum_average_ask") or 0) <= 0.05:
        raise ValueError("tail ask cap invalid")
    if not 0 < float(tail.get("minimum_raw_weather_probability") or 0) <= 1:
        raise ValueError("tail probability floor invalid")
    return value


def lab_positions(lab: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for section in ("active_positions", "closed_positions"):
        value = lab.get(section)
        if not isinstance(value, Mapping):
            raise ValueError(f"lab {section} missing")
        rows.extend(dict(row) for row in value.values() if isinstance(row, Mapping))
    return rows


def entry_groups(rows: Iterable[Mapping[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        group_id = str(row.get("entry_group_id") or "")
        if group_id:
            grouped[group_id].append(dict(row))
    return dict(grouped)


def _hold_row(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any] | None:
    matches = [dict(row) for row in rows if row.get("exit_policy") == "HOLD_OFFICIAL"]
    return matches[0] if len(matches) == 1 else None


def initialize_state(
    lab: Mapping[str, Any], contract: Mapping[str, Any], *, reference: datetime,
) -> dict[str, Any]:
    groups = entry_groups(lab_positions(lab))
    return {
        "schema_version": STATE_SCHEMA,
        "cohort_id": contract["cohort_id"],
        "contract_sha256": sha256_json(contract),
        "activation_boundary_utc": reference.isoformat(),
        "initialized_at_utc": reference.isoformat(),
        "updated_at_utc": reference.isoformat(),
        "processed_entry_group_ids": sorted(groups),
        "selected_exposures": {},
        "evaluations": [],
        "safety": dict(SAFETY),
    }


def validate_state(state: Mapping[str, Any], contract: Mapping[str, Any]) -> None:
    if state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("selector state schema mismatch; initialize explicitly")
    if state.get("cohort_id") != contract.get("cohort_id"):
        raise ValueError("selector cohort mismatch")
    if state.get("contract_sha256") != sha256_json(contract):
        raise ValueError("selector contract changed; start a new versioned cohort")
    if state.get("safety") != SAFETY:
        raise ValueError("selector state safety mismatch")
    if parse_time(state.get("activation_boundary_utc")) is None:
        raise ValueError("selector activation boundary missing")
    if not isinstance(state.get("processed_entry_group_ids"), list):
        raise ValueError("processed entry groups invalid")
    if not isinstance(state.get("selected_exposures"), Mapping):
        raise ValueError("selected exposures invalid")


def _official_outcome(row: Mapping[str, Any]) -> tuple[datetime, bool] | None:
    official = row.get("official_settlement")
    if not isinstance(official, Mapping) or official.get("status") != "PROVEN":
        return None
    closed_at = parse_time(official.get("closed_at_utc"))
    pnl = number(official.get("hold_pnl_after_entry_costs_usd"))
    if closed_at is None or pnl is None:
        return None
    return closed_at, pnl > 0


def training_rows_as_of(
    all_rows: Iterable[Mapping[str, Any]], *, entry_at: datetime,
    candidate_local_date: str,
) -> list[dict[str, Any]]:
    """Return unique prior-day HOLD outcomes knowable before entry_at."""

    unique: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in all_rows:
        if row.get("exit_policy") != "HOLD_OFFICIAL":
            continue
        outcome = _official_outcome(row)
        if outcome is None or outcome[0] > entry_at:
            continue
        if str(row.get("local_date") or "") >= candidate_local_date:
            continue
        key = (
            str(row.get("station") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("token_id") or ""),
        )
        if not all(key):
            continue
        current = unique.get(key)
        candidate = dict(row)
        if current is None or str(candidate.get("entry_at_utc")) < str(current.get("entry_at_utc")):
            unique[key] = candidate
    return list(unique.values())


def probability_bin(probability: float, edges: list[float]) -> tuple[float, float]:
    for low, high in zip(edges, edges[1:]):
        if low <= probability < high:
            return low, high
    raise ValueError("probability outside configured bins")


def _stats(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    values = list(rows)
    wins = 0
    for row in values:
        outcome = _official_outcome(row)
        wins += int(outcome is not None and outcome[1])
    return {"samples": len(values), "wins": wins, "losses": len(values) - wins}


def wilson_lower(wins: int, samples: int, z: float) -> float:
    if samples <= 0:
        return 0.0
    p = wins / samples
    denominator = 1.0 + z * z / samples
    center = p + z * z / (2.0 * samples)
    radius = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * samples)) / samples)
    return max(0.0, (center - radius) / denominator)


def _calibration(
    history: list[dict[str, Any]], *, probability: float, family: str,
    contract: Mapping[str, Any],
) -> dict[str, Any]:
    calibration = contract["calibration"]
    edges = [float(row) for row in calibration["probability_bin_edges"]]
    low, high = probability_bin(probability, edges)
    bin_rows = [
        row for row in history
        if (p := number(row.get("weather_probability"))) is not None and low <= p < high
    ]
    family_rows = [row for row in history if row.get("signal_family") == family]
    bin_stats = _stats(bin_rows)
    family_stats = _stats(family_rows)
    alpha = float(calibration["beta_prior_alpha"])
    beta = float(calibration["beta_prior_beta"])
    z = float(calibration["wilson_one_sided_z"])
    for stats in (bin_stats, family_stats):
        stats["posterior_mean"] = (
            (stats["wins"] + alpha) / (stats["samples"] + alpha + beta)
        )
        stats["wilson_lower"] = wilson_lower(stats["wins"], stats["samples"], z)
    return {
        "history_cutoff_rule": "prior_local_date_and_official_closed_at_not_after_candidate_entry",
        "history_unique_token_count": len(history),
        "probability_bin": {"low": low, "high": high},
        "bin": bin_stats,
        "family": family_stats,
        "posterior_probability": min(
            bin_stats["posterior_mean"], family_stats["posterior_mean"]
        ),
        "conservative_probability": min(
            bin_stats["wilson_lower"], family_stats["wilson_lower"]
        ),
    }


def _group_contract(rows: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, list[str]]:
    reasons: list[str] = []
    hold = _hold_row(rows)
    policies = {str(row.get("exit_policy") or "") for row in rows}
    if hold is None:
        reasons.append("hold_policy_missing_or_duplicate")
    if policies != REQUIRED_POLICIES:
        reasons.append("five_policy_group_incomplete")
    if hold is None:
        return None, reasons
    identity_keys = (
        "station", "local_date", "token_id", "signal_family", "entry_at_utc",
        "entry_capture_generation_id", "entry_group_id", "side", "bucket_label",
    )
    identity = {key: hold.get(key) for key in identity_keys}
    for row in rows:
        if any(row.get(key) != value for key, value in identity.items()):
            reasons.append("group_entry_identity_mismatch")
            break
    if hold.get("paper_only") is not True or hold.get("decision_influence") is not False:
        reasons.append("entry_safety_mismatch")
    return hold, sorted(set(reasons))


def evaluate_group(
    rows: list[dict[str, Any]], all_rows: list[dict[str, Any]],
    contract: Mapping[str, Any], *, selected_exposure_keys: set[str],
) -> dict[str, Any]:
    hold, reasons = _group_contract(rows)
    group_id = str(rows[0].get("entry_group_id") or "") if rows else ""
    if hold is None:
        return {
            "entry_group_id": group_id,
            "selection_status": "OBSERVATION_ONLY",
            "reasons": reasons,
            "safety": dict(SAFETY),
        }
    entry_at = parse_time(hold.get("entry_at_utc"))
    raw_probability = number(hold.get("weather_probability"))
    average_ask = number(hold.get("entry_average_ask"))
    total_cost = number(hold.get("entry_total_cost_usd"))
    shares = number(hold.get("shares"))
    family = str(hold.get("signal_family") or "")
    exposure_key = "|".join((
        str(hold.get("station") or "").upper(),
        str(hold.get("local_date") or ""),
        str(hold.get("token_id") or ""),
    ))
    if not all(exposure_key.split("|")):
        reasons.append("exposure_identity_missing")
    if exposure_key in selected_exposure_keys:
        reasons.append("duplicate_token_exposure")
    if entry_at is None:
        reasons.append("entry_time_missing")
    if raw_probability is None or not 0 <= raw_probability <= 1:
        reasons.append("raw_probability_invalid")
    if average_ask is None or average_ask <= 0 or average_ask >= 1:
        reasons.append("entry_average_ask_invalid")
    if total_cost is None or total_cost <= 0 or shares is None or shares <= 0:
        reasons.append("entry_cost_or_shares_invalid")
    if reasons:
        return {
            "entry_group_id": group_id,
            "exposure_key": exposure_key,
            "signal_family": family,
            "selection_status": "OBSERVATION_ONLY",
            "reasons": sorted(set(reasons)),
            "safety": dict(SAFETY),
        }
    assert entry_at is not None and raw_probability is not None
    assert average_ask is not None and total_cost is not None and shares is not None
    history = training_rows_as_of(
        all_rows,
        entry_at=entry_at,
        candidate_local_date=str(hold.get("local_date") or ""),
    )
    calibration = _calibration(
        history, probability=raw_probability, family=family, contract=contract,
    )
    minimum_bin = int(contract["calibration"]["minimum_bin_samples"])
    minimum_family = int(contract["calibration"]["minimum_family_samples"])
    if calibration["bin"]["samples"] < minimum_bin:
        reasons.append("calibration_bin_sample_too_small")
    if calibration["family"]["samples"] < minimum_family:
        reasons.append("calibration_family_sample_too_small")
    break_even_probability = total_cost / shares
    core_edge = calibration["conservative_probability"] * shares - total_cost
    tail_edge = calibration["posterior_probability"] * shares - total_cost
    lane: str | None = None
    core = contract["core"]
    tail = contract["tail_flip"]
    if not reasons and family not in set(core["quarantined_signal_families"]):
        if core_edge >= float(core["minimum_conservative_expected_pnl_usd"]):
            lane = "CORE"
        else:
            reasons.append("core_conservative_edge_below_floor")
    elif family in set(core["quarantined_signal_families"]):
        reasons.append("signal_family_quarantined_from_core")
    tail_reasons: list[str] = []
    if lane is None:
        if family not in set(tail["allowed_signal_families"]):
            tail_reasons.append("signal_family_not_tail_eligible")
        if average_ask > float(tail["maximum_average_ask"]):
            tail_reasons.append("tail_entry_average_ask_above_cap")
        if raw_probability < float(tail["minimum_raw_weather_probability"]):
            tail_reasons.append("tail_raw_probability_below_floor")
        if tail_edge < float(tail["minimum_posterior_expected_pnl_usd"]):
            tail_reasons.append("tail_posterior_edge_below_floor")
        if not any(row.startswith("calibration_") for row in reasons) and not tail_reasons:
            lane = "TAIL_FLIP"
    if lane is None:
        reasons.extend(tail_reasons)
    return {
        "entry_group_id": group_id,
        "exposure_key": exposure_key,
        "station": hold.get("station"),
        "local_date": hold.get("local_date"),
        "token_id": hold.get("token_id"),
        "event_slug": hold.get("event_slug"),
        "signal_family": family,
        "entry_at_utc": hold.get("entry_at_utc"),
        "entry_capture_generation_id": hold.get("entry_capture_generation_id"),
        "side": hold.get("side"),
        "bucket_label": hold.get("bucket_label"),
        "entry_average_ask": average_ask,
        "entry_total_cost_usd": total_cost,
        "shares": shares,
        "raw_weather_probability": raw_probability,
        "break_even_probability": break_even_probability,
        "core_conservative_expected_pnl_usd": core_edge,
        "tail_posterior_expected_pnl_usd": tail_edge,
        "calibration": calibration,
        "selection_status": "SELECTED" if lane else "OBSERVATION_ONLY",
        "selector_lane": lane,
        "reasons": [] if lane else sorted(set(reasons)),
        "policy_position_ids": {
            str(row["exit_policy"]): str(row["position_id"]) for row in rows
        },
        "safety": dict(SAFETY),
    }


def refresh_selection(selection: Mapping[str, Any], positions: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    value = dict(selection)
    policy_status: dict[str, Any] = {}
    for policy, position_id in (selection.get("policy_position_ids") or {}).items():
        row = positions.get(str(position_id))
        policy_status[str(policy)] = {
            "position_id": str(position_id),
            "status": row.get("status") if row else "MISSING",
            "paper_exit": row.get("paper_exit") if row else None,
            "official_settlement": row.get("official_settlement") if row else None,
        }
    value["policy_status"] = policy_status
    return value


def process_cycle(
    lab: Mapping[str, Any], state: Mapping[str, Any], contract: Mapping[str, Any],
    *, reference: datetime,
) -> tuple[dict[str, Any], dict[str, Any]]:
    validate_state(state, contract)
    rows = lab_positions(lab)
    groups = entry_groups(rows)
    processed = set(str(row) for row in state["processed_entry_group_ids"])
    selections = {str(k): dict(v) for k, v in state["selected_exposures"].items()}
    selected_keys = {str(row.get("exposure_key") or "") for row in selections.values()}
    boundary = parse_time(state["activation_boundary_utc"])
    assert boundary is not None
    candidates: list[tuple[datetime, str, list[dict[str, Any]]]] = []
    for group_id, group_rows in groups.items():
        if group_id in processed:
            continue
        hold = _hold_row(group_rows)
        entry_at = parse_time(hold.get("entry_at_utc")) if hold else None
        if entry_at is None or entry_at <= boundary:
            processed.add(group_id)
            continue
        candidates.append((entry_at, group_id, group_rows))
    evaluations = list(state.get("evaluations") or [])
    new_selected = 0
    for _, group_id, group_rows in sorted(candidates, key=lambda row: (row[0], row[1])):
        evaluation = evaluate_group(
            group_rows, rows, contract, selected_exposure_keys=selected_keys,
        )
        evaluation["evaluated_at_utc"] = reference.isoformat()
        evaluations.append(evaluation)
        processed.add(group_id)
        if evaluation["selection_status"] == "SELECTED":
            selector_id = sha256_json({
                "cohort_id": contract["cohort_id"],
                "entry_group_id": group_id,
                "selector_lane": evaluation["selector_lane"],
            })
            selections[selector_id] = evaluation
            selected_keys.add(str(evaluation["exposure_key"]))
            new_selected += 1
    position_map = {
        str(row.get("position_id") or ""): row for row in rows if row.get("position_id")
    }
    selections = {
        key: refresh_selection(value, position_map) for key, value in selections.items()
    }
    next_state = {
        **dict(state),
        "processed_entry_group_ids": sorted(processed),
        "selected_exposures": selections,
        "evaluations": evaluations[-10000:],
        "updated_at_utc": reference.isoformat(),
    }
    counts = defaultdict(int)
    for row in selections.values():
        counts[str(row.get("selector_lane") or "UNKNOWN")] += 1
    rejection_counts = defaultdict(int)
    for row in evaluations:
        if row.get("selection_status") != "SELECTED":
            for reason in row.get("reasons") or []:
                rejection_counts[str(reason)] += 1
    report = {
        "schema_version": REPORT_SCHEMA,
        "cohort_id": contract["cohort_id"],
        "activation_boundary_utc": state["activation_boundary_utc"],
        "generated_at_utc": reference.isoformat(),
        "summary": {
            "processed_entry_groups": len(processed),
            "evaluated_post_boundary_groups": len(evaluations),
            "selected_unique_token_exposures": len(selections),
            "selected_core": counts["CORE"],
            "selected_tail_flip": counts["TAIL_FLIP"],
            "new_selected_this_cycle": new_selected,
            "profit_proven": False,
            "reason": "prospective selector requires independent official closes",
        },
        "selections": sorted(
            selections.values(), key=lambda row: (str(row.get("entry_at_utc")), str(row.get("entry_group_id")))
        ),
        "recent_evaluations": evaluations[-200:],
        "rejection_counts": dict(sorted(rejection_counts.items())),
        "safety": dict(SAFETY),
    }
    return next_state, report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--lab-state", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--initialize", action="store_true")
    args = parser.parse_args()
    contract = read_contract(args.config)
    lab = read_json(args.lab_state)
    if not isinstance(lab, Mapping) or lab.get("schema_version") != LAB_STATE_SCHEMA:
        raise ValueError("weather reprice lab state schema mismatch")
    reference = utc_now()
    if args.initialize:
        state = initialize_state(lab, contract, reference=reference)
        report = {
            "schema_version": REPORT_SCHEMA,
            "cohort_id": contract["cohort_id"],
            "activation_boundary_utc": state["activation_boundary_utc"],
            "generated_at_utc": reference.isoformat(),
            "summary": {
                "processed_entry_groups": len(state["processed_entry_group_ids"]),
                "evaluated_post_boundary_groups": 0,
                "selected_unique_token_exposures": 0,
                "selected_core": 0,
                "selected_tail_flip": 0,
                "new_selected_this_cycle": 0,
                "profit_proven": False,
                "reason": "initialized without backfill",
            },
            "selections": [],
            "recent_evaluations": [],
            "rejection_counts": {},
            "safety": dict(SAFETY),
        }
    else:
        state = read_json(args.state)
        state, report = process_cycle(
            lab, state, contract, reference=reference,
        )
    atomic_json(args.state, state)
    atomic_json(args.output, report)
    print(json.dumps({
        **report["summary"], "decision_influence": False,
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
