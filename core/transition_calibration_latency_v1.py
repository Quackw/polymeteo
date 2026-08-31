"""Strict component latency evidence for Transition Calibration/Edge V1."""

from __future__ import annotations

from decimal import Decimal
import hashlib
import json
from typing import Any, Iterable, Mapping

from core.transition_dataset_v2 import parse_time


SCHEMA = "transition_calibration_latency_observation_v1"
PROCESSING_ORDER = (
    "source_observed_at_utc", "source_ingested_at_utc",
    "transition_detected_at_utc", "probability_decided_at_utc",
    "book_requested_at_utc", "book_received_at_utc", "edge_observed_at_utc",
)
ORDER = PROCESSING_ORDER[:-2] + ("market_snapshot_at_utc",) + PROCESSING_ORDER[-2:]
SAFETY = {
    "shadow_only": True, "economic_authority": False,
    "decision_influence": False, "order_path_allowed": False,
}


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode()).hexdigest()


def build_latency_observation(
    identity: Mapping[str, Any],
    clocks: Mapping[str, Any],
    *,
    max_transition_to_ready_seconds: Decimal | None = None,
) -> dict[str, Any]:
    key = {
        "edge_observation_id": identity.get("edge_observation_id"),
        "station": identity.get("station"),
        "station_local_date": identity.get("station_local_date"),
        "generation_id": identity.get("generation_id"),
    }
    base = {
        "schema_version": SCHEMA,
        "latency_observation_id": _digest({"schema": SCHEMA, **key}),
        **key,
        "safety": dict(SAFETY),
    }
    atomic_book = clocks.get("evidence_role") == "ATOMIC_REACHED_CAUSAL_BOOK"
    order = (
        "source_observed_at_utc", "source_ingested_at_utc",
        "transition_detected_at_utc", "book_requested_at_utc",
        "market_snapshot_at_utc", "book_received_at_utc",
        "probability_decided_at_utc", "edge_observed_at_utc",
    ) if atomic_book else ORDER
    parsed = {name: parse_time(clocks.get(name)) for name in order}
    missing = [name for name, value in parsed.items() if value is None]
    if missing:
        return {**base, "status": "WAITING", "reason_code": "LATENCY_CLOCKS_MISSING", "missing_clocks": missing}
    # The CLOB timestamp is the venue's last book update, not our request
    # timestamp. It may predate the GET request when the book did not change,
    # but it may never be later than the received response. Processing clocks
    # retain strict causal order independently.
    processing_order = (
        "source_observed_at_utc", "source_ingested_at_utc",
        "transition_detected_at_utc", "book_requested_at_utc",
        "book_received_at_utc", "probability_decided_at_utc",
        "edge_observed_at_utc",
    ) if atomic_book else PROCESSING_ORDER
    if (
        any(parsed[left] > parsed[right] for left, right in zip(processing_order, processing_order[1:]))
        or parsed["market_snapshot_at_utc"] > parsed["book_received_at_utc"]
    ):
        return {**base, "status": "INVALID", "reason_code": "LATENCY_CLOCK_ORDER_INVALID"}
    source_first_seen = parse_time(clocks.get("source_first_seen_at_utc"))
    bridge_emitted = parse_time(clocks.get("bridge_emitted_at_utc"))
    if clocks.get("source_first_seen_at_utc") and source_first_seen is None:
        return {
            **base, "status": "INVALID",
            "reason_code": "SOURCE_FIRST_SEEN_CLOCK_INVALID",
        }
    if clocks.get("bridge_emitted_at_utc") and bridge_emitted is None:
        return {
            **base, "status": "INVALID",
            "reason_code": "BRIDGE_EMITTED_CLOCK_INVALID",
        }
    if source_first_seen is not None and not (
        parsed["source_observed_at_utc"]
        <= source_first_seen
        <= parsed["source_ingested_at_utc"]
    ):
        return {
            **base, "status": "INVALID",
            "reason_code": "SOURCE_FIRST_SEEN_CLOCK_ORDER_INVALID",
        }
    if bridge_emitted is not None and not (
        parsed["source_ingested_at_utc"]
        <= bridge_emitted
        <= parsed["edge_observed_at_utc"]
    ):
        return {
            **base, "status": "INVALID",
            "reason_code": "BRIDGE_EMITTED_CLOCK_ORDER_INVALID",
        }
    pairs = {
        "source_to_ingestion_seconds": ("source_observed_at_utc", "source_ingested_at_utc"),
        "source_to_weather_snapshot_seconds": (
            "source_observed_at_utc", "source_ingested_at_utc"
        ),
        "ingestion_to_transition_seconds": ("source_ingested_at_utc", "transition_detected_at_utc"),
        "transition_to_probability_seconds": ("transition_detected_at_utc", "probability_decided_at_utc"),
        "probability_to_market_snapshot_seconds": ("probability_decided_at_utc", "market_snapshot_at_utc"),
        "probability_to_book_received_seconds": ("probability_decided_at_utc", "book_received_at_utc"),
        "transition_to_ready_seconds": ("transition_detected_at_utc", "edge_observed_at_utc"),
        "book_received_to_edge_seconds": ("book_received_at_utc", "edge_observed_at_utc"),
        "book_last_update_age_at_request_seconds": ("market_snapshot_at_utc", "book_requested_at_utc"),
        "market_snapshot_to_edge_seconds": ("market_snapshot_at_utc", "edge_observed_at_utc"),
        "source_to_edge_seconds": ("source_observed_at_utc", "edge_observed_at_utc"),
    }
    if atomic_book:
        pairs.pop("probability_to_market_snapshot_seconds")
        pairs.pop("probability_to_book_received_seconds")
        pairs["book_received_to_probability_seconds"] = (
            "book_received_at_utc", "probability_decided_at_utc",
        )
    durations = {
        name: str(Decimal(str((parsed[right] - parsed[left]).total_seconds())))
        for name, (left, right) in pairs.items()
    }
    if source_first_seen is not None:
        durations["source_to_first_seen_seconds"] = str(Decimal(str(
            (source_first_seen - parsed["source_observed_at_utc"]).total_seconds()
        )))
        durations["first_seen_to_weather_snapshot_seconds"] = str(Decimal(str(
            (parsed["source_ingested_at_utc"] - source_first_seen).total_seconds()
        )))
        durations["first_seen_to_edge_seconds"] = str(Decimal(str(
            (parsed["edge_observed_at_utc"] - source_first_seen).total_seconds()
        )))
    if bridge_emitted is not None:
        durations["weather_snapshot_to_bridge_seconds"] = str(Decimal(str(
            (bridge_emitted - parsed["source_ingested_at_utc"]).total_seconds()
        )))
        durations["bridge_to_edge_seconds"] = str(Decimal(str(
            (parsed["edge_observed_at_utc"] - bridge_emitted).total_seconds()
        )))
    optional_clocks = {}
    if source_first_seen is not None:
        optional_clocks["source_first_seen_at_utc"] = source_first_seen.isoformat()
    if bridge_emitted is not None:
        optional_clocks["bridge_emitted_at_utc"] = bridge_emitted.isoformat()
    accepted = {
        **base, "status": "ACCEPTED", "reason_code": "COMPONENT_LATENCY_PROVEN",
        "evidence_role": clocks.get("evidence_role") or "POST_DECISION_CAUSAL_BOOK",
        "clocks": {
            **{name: parsed[name].isoformat() for name in order},
            **optional_clocks,
        },
        "clock_semantics": {
            "source_ingested_at_utc": "weather_snapshot_captured_at_utc",
            "source_first_seen_at_utc": (
                "collector_first_receipt_of_exact_source_observation"
                if source_first_seen is not None else "NO_EVIDENCE"
            ),
        },
        "durations_seconds": durations,
    }
    if max_transition_to_ready_seconds is None:
        return accepted
    accepted["max_transition_to_ready_seconds"] = str(max_transition_to_ready_seconds)
    if Decimal(durations["transition_to_ready_seconds"]) > max_transition_to_ready_seconds:
        accepted["status"] = "REJECTED"
        accepted["reason_code"] = "TRANSITION_TO_READY_LATENCY_EXCEEDED"
    return accepted


def summarize_latency(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    values: dict[str, list[Decimal]] = {}
    counts = {"ACCEPTED": 0, "WAITING": 0, "INVALID": 0, "REJECTED": 0}
    for row in rows:
        status = str(row.get("status") or "INVALID")
        counts[status if status in counts else "INVALID"] += 1
        if status != "ACCEPTED":
            continue
        for name, raw in (row.get("durations_seconds") or {}).items():
            values.setdefault(name, []).append(Decimal(str(raw)))

    def percentile(data: list[Decimal], fraction: Decimal) -> str | None:
        if not data:
            return None
        ordered = sorted(data)
        index = int((Decimal(len(ordered) - 1) * fraction).to_integral_value())
        return str(ordered[index])

    return {
        "schema_version": "transition_calibration_latency_summary_v1",
        "status_counts": counts,
        "metrics": {
            name: {
                "count": len(data), "median_seconds": percentile(data, Decimal("0.5")),
                "p90_seconds": percentile(data, Decimal("0.9")),
                "p99_seconds": percentile(data, Decimal("0.99")),
                "max_seconds": str(max(data)),
            }
            for name, data in sorted(values.items())
        },
        "safety": dict(SAFETY),
    }
