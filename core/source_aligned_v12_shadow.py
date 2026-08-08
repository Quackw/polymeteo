"""Source-aligned four-way paper comparison for a future v12.

The module is deliberately shadow-only.  It compares current YES, current NO,
+1 YES and +2 YES from one atomic generation using the normalized weather
surface and executable books.  It never sends an order or mutates v11.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from core.post_peak_upper_no_v11 import book_execution_observation
from core.airport_degree_transition_shadow_v1 import source_integrity_observation


SCHEMA_VERSION = "source_aligned_v12_shadow_event_v1"
ROLE_ORDER = ("current_yes", "current_no", "higher_step_1_yes", "higher_step_2_yes")


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def timing_passport(
    timing: dict[str, Any] | None,
    *,
    station: str,
    local_date: str,
    captured_at_utc: Any,
) -> dict[str, Any]:
    row = timing if isinstance(timing, dict) else {}
    capture = _time(captured_at_utc)
    as_of = _time(row.get("as_of_utc"))
    cutoff = _time(row.get("source_cutoff_utc"))
    reasons: list[str] = []
    processing_warnings: list[str] = []
    if not row:
        reasons.append("timing_source_missing")
    if row and str(row.get("station") or "").upper() != station.upper():
        reasons.append("timing_station_mismatch")
    if row and str(row.get("local_date") or "") != local_date:
        reasons.append("timing_date_mismatch")
    if capture is None:
        reasons.append("capture_time_missing")
    if row and as_of is None:
        reasons.append("timing_as_of_missing")
    elif capture is not None and as_of is not None and as_of > capture:
        # The timing layer may be computed after the book snapshot during a
        # replay.  Causality is determined by the newest evidence cutoff,
        # below, rather than by this processing timestamp.
        processing_warnings.append("timing_computed_after_capture")
    if row and cutoff is None:
        reasons.append("timing_source_cutoff_missing")
    elif capture is not None and cutoff is not None and cutoff > capture:
        reasons.append("weather_future_leakage")
    return {
        "status": "causal_available" if not reasons else "incomplete",
        "reasons": sorted(set(reasons)),
        "processing_warnings": sorted(set(processing_warnings)),
        "phase": row.get("phase"),
        "watch_status": row.get("watch_status"),
        "minutes_to_peak": row.get("minutes_to_peak") or {},
        "expected_peak_local": row.get("expected_peak_local") or {},
        "historical_peak_range_local": row.get("historical_peak_range_local") or {},
        "fifth_layer_verdict": row.get("fifth_layer_verdict"),
        "uncertainty_reasons": row.get("uncertainty_reasons") or [],
        "as_of_utc": row.get("as_of_utc"),
        "source_cutoff_utc": row.get("source_cutoff_utc"),
        "decision_influence": False,
    }


def build_v12_event(
    event: dict[str, Any],
    *,
    peak_timing: dict[str, Any] | None,
    stake_usd: float = 1.0,
    fee_rate: float = 0.05,
) -> dict[str, Any]:
    source_integrity = source_integrity_observation(event)
    surface_rows = ((event.get("probability_surface") or {}).get("rows") or [])
    probabilities = {
        str(row.get("bucket_label") or ""): float(row.get("probability") or 0.0)
        for row in surface_rows if isinstance(row, dict)
    }
    roles = event.get("ladder_roles") if isinstance(event.get("ladder_roles"), dict) else {}
    current_label = str((roles.get("current_yes") or {}).get("bucket_label") or "")
    current_probability = probabilities.get(current_label)
    alternatives: dict[str, Any] = {}
    for role in ROLE_ORDER:
        quote = roles.get(role) if isinstance(roles.get(role), dict) else {}
        label = str(quote.get("bucket_label") or "")
        yes_probability = probabilities.get(label)
        probability = (
            None if current_probability is None else 1.0 - current_probability
            if role == "current_no" else yes_probability
        )
        execution = book_execution_observation(
            quote,
            stake_usd=stake_usd,
            fee_rate=fee_rate,
        ) if quote.get("present") else {
            "entry_execution_status": "unavailable",
            "entry_rejection": quote.get("status") or "source_missing",
            "decision_influence": False,
        }
        shares = _num(execution.get("shares"))
        entry_fee = _num(execution.get("entry_fee_usd")) or 0.0
        expected_pnl = (
            float(probability) * shares - stake_usd - entry_fee
            if probability is not None
            and shares is not None
            and execution.get("entry_execution_status") == "executable"
            else None
        )
        alternatives[role] = {
            "role": role,
            "side": "NO" if role == "current_no" else "YES",
            "bucket_label": label or None,
            "bucket_market_unit": quote.get("bucket_market_unit"),
            "weather_probability": (
                round(float(probability), 8) if probability is not None else None
            ),
            "quote": quote,
            "execution": execution,
            "expected_settlement_pnl_usd": (
                round(expected_pnl, 8) if expected_pnl is not None else None
            ),
            "evidence_warnings": (
                ["current_no_requires_upper_pass_probability_and_timing"]
                if role == "current_no" else []
            ),
            "decision_influence": False,
        }
    timing = timing_passport(
        peak_timing,
        station=str(event.get("icao") or ""),
        local_date=str(event.get("local_date") or ""),
        captured_at_utc=next(
            (
                (alternative.get("quote") or {}).get("captured_at_utc")
                for alternative in alternatives.values()
                if (alternative.get("quote") or {}).get("captured_at_utc")
            ),
            None,
        ),
    )
    eligible = [
        alternative for alternative in alternatives.values()
        if alternative.get("expected_settlement_pnl_usd") is not None
        and alternative["execution"].get("entry_execution_status") == "executable"
    ]
    best = max(eligible, key=lambda item: item["expected_settlement_pnl_usd"], default=None)
    source_complete = (
        event.get("source_status") == "complete"
        and source_integrity["status"] == "PROVEN"
    )
    selection = (
        {
            "role": best["role"],
            "side": best["side"],
            "bucket_label": best["bucket_label"],
            "weather_probability": best["weather_probability"],
            "expected_settlement_pnl_usd": best["expected_settlement_pnl_usd"],
            "selection_formula": "normalized_source_weather_then_executable_economics",
            "decision_influence": False,
        }
        if source_complete
        and timing["status"] == "causal_available"
        and best is not None
        and best["expected_settlement_pnl_usd"] > 0.0
        else None
    )
    promotion_reasons = []
    if not source_complete:
        promotion_reasons.append("source_evidence_incomplete")
        if source_integrity["code"] != "SOURCE_EVIDENCE_INCOMPLETE":
            promotion_reasons.append(source_integrity["code"].lower())
    if timing["status"] != "causal_available":
        promotion_reasons.extend(timing["reasons"])
    if selection is None:
        promotion_reasons.append("positive_executable_shadow_edge_not_observed")
    elif selection.get("role") == "current_no":
        promotion_reasons.append("current_no_timing_conditioning_not_calibrated")
    return {
        "schema_version": SCHEMA_VERSION,
        "icao": event.get("icao"),
        "city": event.get("city"),
        "local_date": event.get("local_date"),
        "event_slug": event.get("event_slug"),
        # The atomic passport generation belongs to the whole event.  Quote
        # rows may legitimately omit their own id when the weather source is
        # missing during station-day rollover; retain the observation's
        # causal generation even though no monetary selection is allowed.
        "capture_generation_id": event.get("capture_generation_id") or next(
            (
                (alternative.get("quote") or {}).get("capture_generation_id")
                for alternative in alternatives.values()
                if (alternative.get("quote") or {}).get("capture_generation_id")
            ),
            None,
        ),
        "source_status": event.get("source_status"),
        "source_integrity": source_integrity,
        "weather": event.get("weather"),
        "probability_surface": event.get("probability_surface"),
        "timing_passport": timing,
        "alternatives": alternatives,
        # Evidence-only books for already frozen paper tokens that moved out
        # of current/NO/+1/+2.  They cannot participate in degree selection.
        "retained_position_quotes": event.get("retained_position_quotes") or [],
        "single_monetary_shadow_selection": selection,
        "promotion_gate": {
            "status": "not_ready" if promotion_reasons else "replay_ready",
            "reasons": sorted(set(promotion_reasons)),
            "requires_replay": True,
            "requires_new_official_closures": 20,
        },
        "all_observations_retained": True,
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "safety": {
            "orders_sent": False,
            "telegram_sent": False,
            "live_changed": False,
            "risk_changed": False,
        },
    }
