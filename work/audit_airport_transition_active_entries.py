#!/usr/bin/env python3
"""Audit the causal entry contract of active Airport Transition positions."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Mapping


def _key(event: Mapping[str, Any]) -> str:
    return f"{str(event.get('icao') or '').upper()}|{event.get('local_date') or ''}"


def _entry_snapshot(journal_dir: Path) -> tuple[dict[str, dict[str, Any]], list[str]]:
    snapshots: dict[str, dict[str, Any]] = {}
    read_errors: list[str] = []
    for path in sorted(journal_dir.glob("airport_degree_transition_*.jsonl")):
        lines = path.read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                # A concurrently appended final record may be copied between
                # writes.  Do not lose older evidence or call the file green.
                read_errors.append(f"{path.name}:{index}")
                continue
            events = {_key(event): event for event in record.get("events") or []}
            for action in record.get("portfolio_actions") or []:
                action_name = str(action.get("action") or "")
                if action_name not in {"OPEN", "REPLACE"}:
                    continue
                exposure = str(action.get("exposure_key") or "")
                event = events.get(exposure) or {}
                token = (
                    action.get("token_id") if action_name == "OPEN"
                    else action.get("bought_token_id")
                )
                selection = event.get("single_monetary_shadow_selection") or {}
                snapshots[exposure] = {
                    "action": action_name,
                    "token_id": str(token or ""),
                    "record_id": record.get("record_id"),
                    "capture_generation_id": record.get("capture_generation_id"),
                    "event": event,
                    "selection": selection,
                }
    return snapshots, read_errors


def audit(state: Mapping[str, Any], journal_dir: Path) -> dict[str, Any]:
    positions = state.get("active_positions") or {}
    # Current accounting epochs carry an immutable execution receipt and
    # station passport inside each position.  Read the large historical
    # journal only for legacy positions that still need that fallback.
    needs_journal_fallback = any(
        not isinstance(position.get("entry_execution_receipt"), Mapping)
        for position in positions.values()
    )
    snapshots, journal_read_errors = (
        _entry_snapshot(journal_dir) if needs_journal_fallback else ({}, [])
    )
    rows: list[dict[str, Any]] = []
    for exposure, position in sorted(positions.items()):
        receipt = position.get("entry_execution_receipt")
        passport = position.get("entry_passport")
        if isinstance(receipt, Mapping):
            receipt_quote = receipt.get("quote") or {}
            receipt_fill = receipt.get("fill") or {}
            receipt_freshness = receipt.get("freshness") or {}
            timing = position.get("entry_timing_evidence") or {}
            minutes = timing.get("minutes_to_peak") or {}
            reasons: list[str] = []
            evidence_reasons: list[str] = []
            if receipt.get("status") != "PROVEN":
                reasons.append("entry_execution_receipt_not_proven")
            if str(receipt.get("token_id") or "") != str(position.get("token_id") or ""):
                reasons.append("entry_receipt_token_mismatch")
            if str(receipt.get("capture_generation_id") or "") != str(
                position.get("capture_generation_id") or ""
            ):
                reasons.append("entry_receipt_generation_mismatch")
            age_seconds = receipt_freshness.get("age_seconds")
            if (
                receipt_freshness.get("status") != "fresh"
                or not isinstance(age_seconds, (int, float))
                or age_seconds > 300
            ):
                reasons.append("entry_quote_not_fresh_at_decision")
            if not isinstance(receipt_quote.get("best_ask"), (int, float)):
                reasons.append("entry_ask_missing")
            if float(receipt_quote.get("ask_depth_usd") or 0.0) <= 0.0:
                reasons.append("entry_ask_depth_missing")
            if not isinstance(receipt_quote.get("spread"), (int, float)):
                reasons.append("entry_spread_missing")
            if receipt_fill.get("fully_filled") is not True:
                reasons.append("entry_fill_not_proven")
            if not isinstance(receipt.get("entry_fee_usd"), (int, float)):
                reasons.append("entry_fee_missing")
            if not isinstance(passport, Mapping) or passport.get("status") != "PROVEN":
                reasons.append("entry_station_passport_not_proven")
            elif str(passport.get("capture_generation_id") or "") != str(
                position.get("capture_generation_id") or ""
            ):
                reasons.append("entry_passport_generation_mismatch")
            if (position.get("entry_monetary_shadow_contract") or {}).get("status") != "ELIGIBLE":
                reasons.append("entry_contract_not_proven")
            if timing.get("status") != "causal_available":
                reasons.append("causal_timing_not_available_at_entry")
            timing_sample_count = timing.get("sample_count")
            if (
                isinstance(timing_sample_count, (int, float))
                and timing_sample_count < 3
            ):
                evidence_reasons.append("timing_profile_sparse_history")
            if str(timing.get("confidence") or "").lower() == "low":
                evidence_reasons.append("timing_profile_low_confidence")
            p10 = minutes.get("p10")
            if (
                timing.get("phase") == "BEFORE_EXPECTED_WINDOW"
                and isinstance(p10, (int, float))
                and p10 > 120
            ):
                reasons.append("entry_more_than_two_hours_before_p10")
            status = (
                "BROKEN" if reasons else
                "NO_EVIDENCE" if evidence_reasons else
                "PROVEN"
            )
            rows.append({
                "exposure_key": exposure,
                "status": status,
                "reasons": sorted(set(reasons + evidence_reasons)),
                "proof_source": "embedded_position_receipt",
                "strategy": position.get("strategy"),
                "bucket_label": position.get("bucket_label"),
                "side": position.get("side"),
                "opened_at_utc": position.get("opened_at_utc"),
                "entry_average_ask": position.get("entry_average_ask"),
                "stake_usd": position.get("stake_usd"),
                "prior_realized_pnl_usd": position.get("prior_realized_pnl_usd"),
                "entry_capture_generation_id": receipt.get("capture_generation_id"),
                "entry_phase": timing.get("phase"),
                "entry_minutes_to_peak": minutes,
                "entry_heating_verdict": timing.get("fifth_layer_verdict"),
                "entry_source_status": (position.get("entry_weather") or {}).get("source_status"),
                "entry_exit_status": "not_part_of_entry_proof",
                "entry_quote_age_seconds": age_seconds,
                "entry_ask_depth_usd": receipt_quote.get("ask_depth_usd"),
                "entry_spread": receipt_quote.get("spread"),
                "entry_fee_usd": receipt.get("entry_fee_usd"),
                "calibration_sample_size": None,
            })
            continue

        snapshot = snapshots.get(str(exposure)) or {}
        event = snapshot.get("event") or {}
        selection = snapshot.get("selection") or {}
        timing = event.get("timing_evidence") or {}
        minutes = timing.get("minutes_to_peak") or {}
        economics = selection.get("economics") or {}
        surface = event.get("joint_probability_surface") or {}
        reasons: list[str] = []
        evidence_reasons: list[str] = []
        if not snapshot:
            reasons.append("entry_generation_not_found")
        if snapshot and snapshot.get("token_id") != str(position.get("token_id") or ""):
            reasons.append("current_leg_entry_generation_not_found")
        if (position.get("entry_monetary_shadow_contract") or {}).get("status") != "ELIGIBLE":
            reasons.append("entry_contract_not_proven")
        if str(position.get("strategy") or "") == "EARLY_FORECAST_VALUE":
            reasons.append("forecast_only_used_for_money")
        if int(surface.get("calibration_sample_size") or 0) <= 0:
            reasons.append("probability_surface_not_calibrated")
        if event and event.get("source_status") != "complete":
            reasons.append("source_not_complete_at_entry")
        if timing.get("status") != "causal_available":
            reasons.append("causal_timing_not_available_at_entry")
        timing_sample_count = timing.get("sample_count")
        if (
            isinstance(timing_sample_count, (int, float))
            and timing_sample_count < 3
        ):
            evidence_reasons.append("timing_profile_sparse_history")
        if str(timing.get("confidence") or "").lower() == "low":
            evidence_reasons.append("timing_profile_low_confidence")
        p10 = minutes.get("p10")
        if timing.get("phase") == "BEFORE_EXPECTED_WINDOW" and isinstance(p10, (int, float)) and p10 > 120:
            reasons.append("entry_more_than_two_hours_before_p10")
        if (
            str(position.get("strategy") or "") in {
                "PRE_HIT_NEXT_YES", "REHEAT_REVERSAL_YES", "OVERSHOOT_ROTATION"
            }
            and timing.get("fifth_layer_verdict") != "HEATING_CONTINUES"
        ):
            reasons.append("heating_not_confirmed_at_entry")
        if economics.get("exit_status") != "executable":
            reasons.append("real_exit_not_executable_at_entry")
        status = (
            "NO_EVIDENCE" if not snapshot else
            "BROKEN" if reasons else
            "NO_EVIDENCE" if evidence_reasons else
            "PROVEN"
        )
        rows.append({
            "exposure_key": exposure,
            "status": status,
            "reasons": sorted(set(reasons + evidence_reasons)),
            "strategy": position.get("strategy"),
            "bucket_label": position.get("bucket_label"),
            "side": position.get("side"),
            "opened_at_utc": position.get("opened_at_utc"),
            "entry_average_ask": position.get("entry_average_ask"),
            "stake_usd": position.get("stake_usd"),
            "prior_realized_pnl_usd": position.get("prior_realized_pnl_usd"),
            "entry_capture_generation_id": snapshot.get("capture_generation_id"),
            "entry_phase": timing.get("phase"),
            "entry_minutes_to_peak": minutes,
            "entry_heating_verdict": timing.get("fifth_layer_verdict"),
            "entry_source_status": event.get("source_status"),
            "entry_exit_status": economics.get("exit_status"),
            "calibration_sample_size": surface.get("calibration_sample_size"),
            "proof_source": "historical_journal_fallback",
        })
    counts = {status: sum(row["status"] == status for row in rows) for status in ("PROVEN", "NO_EVIDENCE", "BROKEN")}
    overall_status = (
        "BROKEN" if counts["BROKEN"]
        else "NO_EVIDENCE" if counts["NO_EVIDENCE"] or journal_read_errors
        else "PROVEN"
    )
    return {
        "schema_version": "airport_transition_active_entry_audit_v2",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "overall_status": overall_status,
        "state_updated_at_utc": state.get("updated_at_utc"),
        "active_positions": len(rows),
        "status_counts": counts,
        "prior_replacement_pnl_usd": round(sum(float(row.get("prior_realized_pnl_usd") or 0.0) for row in rows), 8),
        "journal_read_status": "PROVEN" if not journal_read_errors else "NO_EVIDENCE",
        "journal_read_errors": journal_read_errors,
        "rows": rows,
        "all_observations_retained": True,
        "decision_influence": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--journal-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = audit(json.loads(args.state.read_text(encoding="utf-8")), args.journal_dir)
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
