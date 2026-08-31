"""Frozen, read-only Transition V2 calibration and market-edge checkpoint.

The report joins already immutable probability, official-outcome, causal-book,
eligibility and latency records.  It never creates an owner, position, order or
paper action.  FULL and SIMPLIFIED remain alternative research lines and are
never summed into one portfolio result.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_EVEN
import hashlib
import json
import math
from statistics import median
from typing import Any, Iterable, Mapping

from core.transition_calibration_evaluation_adapter_v1 import build_evaluation_rows
from core.transition_calibration_latency_v1 import summarize_latency
from core.transition_calibration_metrics_v1 import station_day_metrics
from core.transition_calibration_walk_forward_v1 import walk_forward
from core.transition_dataset_v2 import parse_time


SCHEMA = "transition_calibration_frozen_checkpoint_v1"
MODEL_ROLES = ("FULL_CONTROL", "SIMPLIFIED_SHADOW")
SAFETY = {
    "shadow_only": True,
    "economic_authority": False,
    "decision_influence": False,
    "paper_entry_allowed": False,
    "owner_creation_allowed": False,
    "position_creation_allowed": False,
    "order_path_allowed": False,
    "portfolio_mutation_allowed": False,
    "risk_mutation_allowed": False,
}


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except Exception:
        return None
    return result if result.is_finite() else None


def _float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _before(value: Any, cutoff: Any) -> bool:
    parsed = parse_time(value)
    return parsed is not None and parsed <= cutoff


def _latest(rows: Iterable[Mapping[str, Any]], key: str) -> list[dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for raw in rows:
        row = dict(raw)
        identity = str(row.get(key) or "")
        if identity:
            result[identity] = row
    return list(result.values())


def _latest_before(
    rows: Iterable[Mapping[str, Any]],
    key: str,
    timestamp_field: str,
    cutoff: Any,
    *,
    allow_missing_timestamp: bool = False,
) -> list[dict[str, Any]]:
    """Select the latest revision only from records causally known by cutoff.

    Filtering after ``_latest`` can silently discard a valid older revision when
    the same identity also has a post-cutoff update.  The frozen checkpoint must
    therefore apply its causal boundary before revision collapse.
    """

    eligible: list[dict[str, Any]] = []
    for raw in rows:
        row = dict(raw)
        value = row.get(timestamp_field)
        if value is None and allow_missing_timestamp:
            eligible.append(row)
        elif _before(value, cutoff):
            eligible.append(row)
    return _latest(eligible, key)


def _station_day_weighted_mean(rows: list[Mapping[str, Any]], field: str) -> float | None:
    grouped: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in rows:
        value = _float(row.get(field))
        if value is not None:
            grouped[(str(row.get("station")), str(row.get("station_local_date")))].append(value)
    if not grouped:
        return None
    return sum(sum(values) / len(values) for values in grouped.values()) / len(grouped)


def _distribution(rows: list[Mapping[str, Any]], field: str) -> dict[str, Any]:
    values = sorted(value for row in rows if (value := _float(row.get(field))) is not None)
    if not values:
        return {"count": 0}

    def percentile(fraction: float) -> float:
        position = (len(values) - 1) * fraction
        low = math.floor(position)
        high = math.ceil(position)
        if low == high:
            return values[low]
        return values[low] + (values[high] - values[low]) * (position - low)

    return {
        "count": len(values),
        "minimum": values[0],
        "p10": percentile(0.10),
        "median": median(values),
        "p90": percentile(0.90),
        "maximum": values[-1],
        "station_day_weighted_mean": _station_day_weighted_mean(rows, field),
    }


def _fee(shares: Decimal, price: Decimal, rate: Decimal) -> Decimal:
    if shares <= 0 or rate <= 0 or not Decimal("0") < price < Decimal("1"):
        return Decimal("0")
    rounded = (shares * rate * price * (Decimal("1") - price)).quantize(
        Decimal("0.00001"), rounding=ROUND_HALF_EVEN,
    )
    return max(rounded, Decimal("0.00001"))


def _money(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def _economics_line(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ordered = sorted(rows, key=lambda row: (row["entry_at_utc"], row["observation_id"]))
    gross_cost = sum((row["gross_cost"] for row in ordered), Decimal("0"))
    fees = sum((row["entry_fee"] for row in ordered), Decimal("0"))
    proceeds = sum((row["proceeds"] for row in ordered), Decimal("0"))
    gross_pnl = proceeds - gross_cost
    net_pnl = proceeds - gross_cost - fees
    positive = sorted((row["net_pnl"] for row in ordered if row["net_pnl"] > 0), reverse=True)
    cumulative = Decimal("0")
    peak = Decimal("0")
    drawdown = Decimal("0")
    for row in ordered:
        cumulative += row["net_pnl"]
        peak = max(peak, cumulative)
        drawdown = max(drawdown, peak - cumulative)
    station_pnl: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    for row in ordered:
        station_pnl[row["station"]] += row["net_pnl"]
    station_rank = sorted(station_pnl.items(), key=lambda item: item[1], reverse=True)
    return {
        "hypothetical_entry_count": len(ordered),
        "independent_station_day_count": len({(row["station"], row["station_local_date"]) for row in ordered}),
        "independent_calendar_date_count": len({row["station_local_date"] for row in ordered}),
        "wins": sum(row["target_won"] for row in ordered),
        "losses": sum(not row["target_won"] for row in ordered),
        "hit_rate": (sum(row["target_won"] for row in ordered) / len(ordered)) if ordered else None,
        "gross_cost": _money(gross_cost),
        "entry_fees": _money(fees),
        "gross_proceeds": _money(proceeds),
        "gross_pnl": _money(gross_pnl),
        "net_pnl_under_frozen_fee_contract": _money(net_pnl),
        "roi_after_entry_fee": _money(net_pnl / (gross_cost + fees)) if gross_cost + fees > 0 else None,
        "maximum_drawdown_diagnostic": _money(drawdown),
        "net_pnl_without_largest_winner": _money(net_pnl - sum(positive[:1])),
        "net_pnl_without_three_largest_winners": _money(net_pnl - sum(positive[:3])),
        "largest_winner": _money(positive[0]) if positive else None,
        "largest_loser": _money(min((row["net_pnl"] for row in ordered), default=Decimal("0"))),
        "station_concentration": [
            {"station": station, "net_pnl": _money(pnl)} for station, pnl in station_rank[:5]
        ],
        "rows": [
            {
                key: (_money(value) if isinstance(value, Decimal) else value)
                for key, value in row.items()
            }
            for row in ordered
        ],
    }


def _deduplicate_economic_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep the first causally eligible capture for each observation identity."""

    first: dict[str, dict[str, Any]] = {}
    for row in sorted(rows, key=lambda item: (item["entry_at_utc"], item["observation_id"])):
        first.setdefault(str(row["observation_id"]), row)
    return list(first.values())


def _first_station_day_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build a non-overlapping diagnostic: one first eligible event per station-day."""

    first: dict[tuple[str, str], dict[str, Any]] = {}
    for row in sorted(rows, key=lambda item: (item["entry_at_utc"], item["observation_id"])):
        key = (str(row["station"]), str(row["station_local_date"]))
        first.setdefault(key, row)
    return list(first.values())


def build_frozen_checkpoint(
    probability_receipts: Iterable[Mapping[str, Any]],
    outcomes: Iterable[Mapping[str, Any]],
    edge_records: Iterable[Mapping[str, Any]],
    eligibility_records: Iterable[Mapping[str, Any]],
    latency_records: Iterable[Mapping[str, Any]],
    calibration_manifest: Mapping[str, Any],
    fee_contract: Mapping[str, Any],
    *,
    dataset_cutoff_utc: str,
    source_manifest: Mapping[str, Any] | None = None,
    runtime_safety: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one immutable research checkpoint without future-price fallback."""

    cutoff = parse_time(dataset_cutoff_utc)
    if cutoff is None:
        raise ValueError("FROZEN_CHECKPOINT_CUTOFF_INVALID")
    receipts = [dict(row) for row in probability_receipts if _before(row.get("decision_at_utc"), cutoff)]
    labels = [dict(row) for row in outcomes if _before(row.get("label_known_at_utc"), cutoff)]
    edges = _latest_before(
        edge_records,
        "observation_id",
        "edge_observed_at_utc",
        cutoff,
        allow_missing_timestamp=True,
    )
    eligibilities = _latest_before(
        eligibility_records,
        "eligibility_id",
        "earliest_shadow_execution_at_utc",
        cutoff,
        allow_missing_timestamp=True,
    )
    latencies = _latest_before(
        latency_records,
        "latency_observation_id",
        "latency_observed_at_utc",
        cutoff,
        allow_missing_timestamp=True,
    )

    evaluation_rows, adapter_report = build_evaluation_rows(receipts, labels)
    accepted_by_probability = {
        str(row.get("probability_observation_id")): row
        for row in edges if row.get("status") == "ACCEPTED"
    }
    for row in evaluation_rows:
        edge = accepted_by_probability.get(str(row["observation_id"]))
        midpoint = _float((edge.get("market") or {}).get("midpoint_reference_probability")) if edge else None
        row["market_midpoint"] = midpoint
        row["market_status"] = "CAUSAL_TWO_SIDED" if midpoint is not None else "WAITING_CAUSAL_REQUEST_RECEIVE_BOOK"

    walk = walk_forward(evaluation_rows, calibration_manifest)
    raw_metrics = {
        "FULL_CONTROL": station_day_metrics(evaluation_rows, "full_raw"),
        "SIMPLIFIED_SHADOW": station_day_metrics(evaluation_rows, "simplified_raw"),
    } if evaluation_rows else {}
    causal_rows = [row for row in evaluation_rows if row.get("market_midpoint") is not None]
    causal_metrics: dict[str, Any] = {}
    if causal_rows:
        causal_metrics = {
            "FULL_CONTROL": station_day_metrics(causal_rows, "full_raw"),
            "SIMPLIFIED_SHADOW": station_day_metrics(causal_rows, "simplified_raw"),
            "MARKET": station_day_metrics(causal_rows, "market_midpoint"),
        }
    calibrated_predictions = [
        row for row in walk["predictions"] if row.get("calibration_status") == "CALIBRATED"
    ]
    calibrated_metrics: dict[str, Any] = {}
    if calibrated_predictions:
        calibrated_metrics = {
            "FULL_RAW": station_day_metrics(calibrated_predictions, "full_raw"),
            "FULL_CALIBRATED": station_day_metrics(calibrated_predictions, "full_calibrated"),
            "SIMPLIFIED_RAW": station_day_metrics(calibrated_predictions, "simplified_raw"),
            "SIMPLIFIED_CALIBRATED": station_day_metrics(calibrated_predictions, "simplified_calibrated"),
        }

    edge_status_counts = Counter(str(row.get("status") or "INVALID") for row in edges)
    edge_reason_counts = Counter(str(row.get("reason_code") or "UNKNOWN") for row in edges)
    edge_lines: dict[str, Any] = {}
    accepted_edges = [row for row in edges if row.get("status") == "ACCEPTED"]
    for role in MODEL_ROLES:
        distribution_rows = [
            {
                "station": row.get("station"),
                "station_local_date": row.get("station_local_date"),
                "edge": (row.get("raw_edge") or {}).get(role),
            }
            for row in accepted_edges
        ]
        edge_lines[role] = {
            "raw_edge_distribution": _distribution(distribution_rows, "edge"),
            "raw_positive_count": sum(
                (_decimal((row.get("raw_edge") or {}).get(role)) or Decimal("0")) > 0
                for row in accepted_edges
            ),
        }

    outcomes_by_probability = {
        str(row.get("shadow_observation_id")): row for row in labels if row.get("status") == "LABELLED"
    }
    fee_frozen = parse_time(fee_contract.get("frozen_at_utc"))
    fee_rate = _decimal(fee_contract.get("fee_rate"))
    fee_contract_valid = bool(
        fee_contract.get("schema_version") == "transition_v2_execution_observation_contract_v1"
        and fee_contract.get("status") == "FROZEN_FORWARD_OBSERVATION_ONLY"
        and fee_frozen is not None and fee_rate is not None and fee_rate >= 0
    )
    economics_rows: dict[str, list[dict[str, Any]]] = {role: [] for role in MODEL_ROLES}
    fee_unknown_rows = 0
    for eligibility in eligibilities:
        if eligibility.get("status") != "FROZEN":
            continue
        probability_id = str(eligibility.get("probability_observation_id") or "")
        outcome = outcomes_by_probability.get(probability_id)
        if outcome is None:
            continue
        execution = eligibility.get("execution") or {}
        shares = _decimal(eligibility.get("research_quantity_shares"))
        gross_cost = _decimal(eligibility.get("gross_cost"))
        price = _decimal(execution.get("vwap_per_1_payout"))
        entered = parse_time(eligibility.get("earliest_shadow_execution_at_utc"))
        if shares is None or shares <= 0 or gross_cost is None or price is None or entered is None:
            continue
        if not fee_contract_valid or entered < fee_frozen:
            fee_unknown_rows += 1
            continue
        entry_fee = _fee(shares, price, fee_rate)
        target_won = bool(outcome.get("target_next_reached"))
        proceeds = shares if target_won else Decimal("0")
        for role in MODEL_ROLES:
            line = (eligibility.get("raw_lines") or {}).get(role) or {}
            if line.get("eligible") is not True:
                continue
            economics_rows[role].append({
                "observation_id": probability_id,
                "station": eligibility.get("station"),
                "station_local_date": eligibility.get("station_local_date"),
                "entry_at_utc": entered.isoformat(),
                "target_won": target_won,
                "gross_cost": gross_cost,
                "entry_fee": entry_fee,
                "proceeds": proceeds,
                "gross_pnl": proceeds - gross_cost,
                "net_pnl": proceeds - gross_cost - entry_fee,
                "raw_edge": _decimal(line.get("raw_edge")),
            })

    economics: dict[str, Any] = {}
    for role, raw_rows in economics_rows.items():
        unique_rows = _deduplicate_economic_rows(raw_rows)
        economics[role] = {
            "all_unique_transition_attempts": _economics_line(unique_rows),
            "one_first_eligible_transition_per_station_day": _economics_line(
                _first_station_day_rows(unique_rows),
            ),
            "aggregation_contract": (
                "TRANSITIONS_REPORTED_SEPARATELY; "
                "NON_OVERLAPPING_DIAGNOSTIC_USES_FIRST_ELIGIBLE_EVENT_PER_STATION_DAY"
            ),
        }
    economic_days = max(
        (
            line["one_first_eligible_transition_per_station_day"]["independent_station_day_count"]
            for line in economics.values()
        ),
        default=0,
    )
    economic_calendar_dates = max(
        (
            line["one_first_eligible_transition_per_station_day"]["independent_calendar_date_count"]
            for line in economics.values()
        ),
        default=0,
    )
    checkpoint_status = "READY_FOR_OPERATOR_REVIEW" if economic_days >= 20 else "WAIT_FOR_EVIDENCE"
    next_checkpoint = 100
    runtime = dict(runtime_safety or {})
    mutation_counters = dict(runtime.get("mutation_counters") or {})
    mutation_zero = bool(mutation_counters) and all(int(value) == 0 for value in mutation_counters.values())
    limitations = [
        "SHADOW_ECONOMICS_IS_COUNTERFACTUAL_NOT_A_POSITION",
        "FULL_AND_SIMPLIFIED_ARE_ALTERNATIVES_NOT_ONE_PORTFOLIO",
        "MULTIPLE_TRANSITIONS_WITHIN_ONE_STATION_DAY_ARE_NOT_SUMMED_IN_THE_NON_OVERLAPPING_DIAGNOSTIC",
        "NEXT_100_DAY_CHECKPOINT_IS_PROSPECTIVE_AND_NOT_AN_ACTIVATION_TRIGGER",
    ]
    if economic_calendar_dates == 1:
        limitations.append("CURRENT_CAUSAL_EXECUTABLE_OFFICIAL_ECONOMICS_COVERS_ONLY_ONE_CALENDAR_DATE")
    if economic_days < 20:
        limitations.append("PROFITABILITY_NOT_PROVEN_BELOW_20_CAUSAL_EXECUTABLE_OFFICIAL_STATION_DAYS")
    report = {
        "schema_version": SCHEMA,
        "dataset_cutoff_utc": cutoff.isoformat(),
        "checkpoint_status": checkpoint_status,
        "reason_code": (
            "MINIMUM_20_CAUSAL_EXECUTABLE_OFFICIAL_STATION_DAYS_REACHED"
            if economic_days >= 20 else "WAITING_FOR_20_CAUSAL_EXECUTABLE_OFFICIAL_STATION_DAYS"
        ),
        "next_pre_registered_checkpoint_independent_station_days": next_checkpoint,
        "source_manifest": dict(source_manifest or {}),
        "coverage": {
            "probability_receipt_count": len(receipts),
            "official_evaluation_row_count": len(evaluation_rows),
            "official_independent_station_day_count": len({(row["station"], row["station_local_date"]) for row in evaluation_rows}),
            "causal_market_official_row_count": len(causal_rows),
            "causal_market_official_station_day_count": len({(row["station"], row["station_local_date"]) for row in causal_rows}),
            "shadow_economics_station_day_count": economic_days,
            "shadow_economics_calendar_date_count": economic_calendar_dates,
            "accepted_edge_count": edge_status_counts.get("ACCEPTED", 0),
            "calibrated_prediction_count": len(calibrated_predictions),
            "calibrated_validation_station_day_count": len({(row["station"], row["station_local_date"]) for row in calibrated_predictions}),
            "fee_unknown_settled_eligibility_rows": fee_unknown_rows,
        },
        "probability": {
            "paired_raw_official_metrics": raw_metrics,
            "walk_forward_common_cohort_metrics": walk["metrics"],
            "walk_forward_calibration_status_counts": dict(Counter(row["calibration_status"] for row in walk["predictions"])),
            "calibrated_only_common_metrics": calibrated_metrics,
            "fold_count": len(walk["folds"]),
            "eligible_calibration_fold_count": sum(fold["eligibility"]["status"] == "ELIGIBLE" for fold in walk["folds"]),
        },
        "market_comparable_cohort": causal_metrics,
        "edge": {
            "status_counts": dict(sorted(edge_status_counts.items())),
            "reason_counts": dict(sorted(edge_reason_counts.items())),
            "models": edge_lines,
            "no_future_book_fallback": True,
        },
        "shadow_hold_economics": {
            "fee_contract_id": fee_contract.get("contract_id"),
            "fee_contract_frozen_at_utc": fee_contract.get("frozen_at_utc"),
            "fee_contract_status": "APPLIED_POST_BOUNDARY_ONLY" if fee_contract_valid else "UNKNOWN",
            "alternatives_summed": False,
            "models": economics,
        },
        "latency": summarize_latency(latencies),
        "reconciliation": {
            "evaluation_adapter": adapter_report,
            "edge_latest_record_count": len(edges),
            "edge_status_total": sum(edge_status_counts.values()),
            "edge_statuses_reconcile": sum(edge_status_counts.values()) == len(edges),
        },
        "runtime_safety": {
            **runtime,
            "mutation_counters_all_zero": mutation_zero,
        },
        "safety": dict(SAFETY),
        "limitations": limitations,
    }
    report["checkpoint_id"] = _digest({
        "schema_version": SCHEMA,
        "dataset_cutoff_utc": report["dataset_cutoff_utc"],
        "source_manifest": report["source_manifest"],
        "coverage": report["coverage"],
        "probability": report["probability"],
        "market_comparable_cohort": report["market_comparable_cohort"],
        "edge": report["edge"],
        "shadow_hold_economics": report["shadow_hold_economics"],
        "latency": report["latency"],
        "safety": report["safety"],
    })
    return report
