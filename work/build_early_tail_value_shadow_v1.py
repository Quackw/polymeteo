#!/usr/bin/env python3
"""Append-only observer and forward scorecard for early tail value research.

The source-aligned v12 decision journal is read incrementally.  All available
alternatives are classified, while at most one first research candidate per
station/date is frozen for counterfactual $1 accounting.  Exact token payouts
may close those frozen receipts.  Nothing here can select or move paper/live
money in another strategy.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.early_tail_value_shadow_v1 import classify_alternative


STATE_SCHEMA = "early_tail_value_shadow_state_v1"
REPORT_SCHEMA = "early_tail_value_shadow_report_v1"
OBSERVATION_SCHEMA = "early_tail_value_shadow_journal_v1"


def canonical(value: Any) -> str:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def parse_time(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def append_jsonl(path: Path, rows: Iterable[Mapping[str, Any]]) -> int:
    materialized = list(rows)
    if not materialized:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o644)
    with os.fdopen(descriptor, "ab") as stream:
        for row in materialized:
            stream.write((canonical(row) + "\n").encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    return len(materialized)


def iter_new_records(
    journal_dir: Path,
    offsets: dict[str, int],
    identities: dict[str, dict[str, int]],
    *,
    freeze: datetime,
) -> Iterable[dict[str, Any]]:
    """Yield complete post-freeze JSONL records and retain byte offsets."""

    freeze_date = freeze.date().isoformat()
    for path in sorted(journal_dir.glob("decisions_*.jsonl")):
        date_part = path.stem.removeprefix("decisions_")
        key = str(path.resolve())
        stat = path.stat()
        identity = {"device": int(stat.st_dev), "inode": int(stat.st_ino)}
        if identities.get(key) != identity:
            offsets[key] = 0
            identities[key] = identity
        if date_part < freeze_date:
            offsets[key] = stat.st_size
            continue
        start = min(int(offsets.get(key) or 0), stat.st_size)
        with path.open("rb") as stream:
            stream.seek(start)
            while True:
                line_start = stream.tell()
                line = stream.readline()
                if not line:
                    break
                if not line.endswith(b"\n"):
                    stream.seek(line_start)
                    break
                offsets[key] = stream.tell()
                try:
                    record = json.loads(line)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    yield {"_integrity_error": "malformed_source_journal_row"}
                    continue
                generated = parse_time(record.get("board_generated_at_utc"))
                if generated is not None and generated >= freeze:
                    yield record


def _observation_id(record_id: str, row: Mapping[str, Any]) -> str:
    identity = {
        "record_id": record_id,
        "station": row.get("station"),
        "local_date": row.get("local_date"),
        "capture_generation_id": row.get("capture_generation_id"),
        "role": row.get("role"),
    }
    return hashlib.sha256(canonical(identity).encode("utf-8")).hexdigest()


def _candidate_receipt(
    event: Mapping[str, Any],
    row: Mapping[str, Any],
    *,
    observed_at_utc: str,
) -> dict[str, Any] | None:
    alternatives = event.get("alternatives") or {}
    alternative = alternatives.get(str(row.get("role") or ""))
    if not isinstance(alternative, Mapping):
        return None
    quote = alternative.get("quote") or {}
    execution = alternative.get("execution") or {}
    token_id = str(quote.get("token_id") or "")
    shares = execution.get("shares")
    stake = execution.get("stake_usd")
    if not token_id or shares is None or stake is None:
        return None
    receipt = {
        "schema_version": "early_tail_value_frozen_candidate_v1",
        "strategy_id": row.get("strategy_id"),
        "station": row.get("station"),
        "local_date": row.get("local_date"),
        "event_slug": row.get("event_slug"),
        "capture_generation_id": row.get("capture_generation_id"),
        "selected_at_utc": observed_at_utc,
        "role": row.get("role"),
        "side": row.get("side"),
        "bucket_label": row.get("bucket_label"),
        "bucket_interval_c": quote.get("bucket_interval_c"),
        "token_id": token_id,
        "weather_probability": row.get("weather_probability"),
        "break_even_win_probability": row.get("break_even_win_probability"),
        "point_estimate_edge": row.get("point_estimate_edge"),
        "entry_average_ask": row.get("average_executable_ask"),
        "entry_best_bid": row.get("best_bid"),
        "entry_spread": row.get("spread"),
        "entry_ask_depth_usd": row.get("ask_depth_usd"),
        "entry_bid_depth_usd": row.get("bid_depth_usd"),
        "stake_usd": stake,
        "shares": shares,
        "entry_fee_usd": execution.get("entry_fee_usd") or 0.0,
        "timing_passport": event.get("timing_passport") or {},
        "source_integrity": event.get("source_integrity") or {},
        "weather": event.get("weather") or {},
        "all_observations_retained": True,
        "monetary_permission": False,
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
    }
    receipt["receipt_sha256"] = hashlib.sha256(
        canonical(receipt).encode("utf-8")
    ).hexdigest()
    return receipt


def _settlement_for_receipt(
    receipt: Mapping[str, Any], settlement_cache: Mapping[str, Any]
) -> dict[str, Any]:
    event_slug = str(receipt.get("event_slug") or "")
    token_id = str(receipt.get("token_id") or "")
    event = settlement_cache.get(event_slug)
    if not isinstance(event, Mapping):
        return {"status": "NO_EVIDENCE", "reason": "event_settlement_missing"}
    if event.get("resolution_status") != "resolved":
        return {"status": "NO_EVIDENCE", "reason": "event_not_resolved"}
    settlements = event.get("token_settlements") or {}
    if token_id not in settlements:
        return {"status": "BROKEN", "reason": "frozen_token_not_in_settlement"}
    try:
        payout = float(settlements[token_id])
        shares = float(receipt.get("shares"))
        stake = float(receipt.get("stake_usd"))
        entry_fee = float(receipt.get("entry_fee_usd") or 0.0)
    except (TypeError, ValueError):
        return {"status": "BROKEN", "reason": "frozen_receipt_economics_invalid"}
    pnl = payout * shares - stake - entry_fee
    return {
        "status": "PROVEN",
        "reason": "exact_frozen_token_payout_joined",
        "payout": payout,
        "won": payout > 0.0,
        "hold_pnl_after_entry_costs_usd": round(pnl, 8),
        "settlement_checked_at_utc": event.get("checked_at_utc"),
        "event_resolution_status": event.get("resolution_status"),
    }


def _scorecard(
    frozen: Mapping[str, Mapping[str, Any]],
    settlements: Mapping[str, Mapping[str, Any]],
    contract: Mapping[str, Any],
) -> dict[str, Any]:
    proven = [
        (key, settlements[key])
        for key in frozen
        if (settlements.get(key) or {}).get("status") == "PROVEN"
    ]
    pnls = [float(row.get("hold_pnl_after_entry_costs_usd") or 0.0) for _, row in proven]
    wins = sum(bool(row.get("won")) for _, row in proven)
    dates = {str((frozen.get(key) or {}).get("local_date") or "") for key, _ in proven}
    dates.discard("")
    pnl = sum(pnls)
    best = max(pnls, default=0.0)
    pnl_ex_best = pnl - best if pnls else 0.0
    average_break_even = (
        sum(float((frozen[key]).get("break_even_win_probability") or 0.0) for key, _ in proven)
        / len(proven)
        if proven
        else None
    )
    hit_rate = wins / len(proven) if proven else None
    acceptance = contract.get("acceptance") or {}
    reasons: list[str] = []
    if len(proven) < int(acceptance.get("evidence_cohort_size") or 300):
        reasons.append("evidence_cohort_size_not_reached")
    if pnl <= 0.0:
        reasons.append("pnl_after_costs_not_positive")
    if pnl_ex_best <= 0.0:
        reasons.append("pnl_excluding_best_case_not_positive")
    if (
        hit_rate is None
        or average_break_even is None
        or hit_rate <= average_break_even
    ):
        reasons.append("hit_rate_not_above_aggregate_break_even")
    reasons.append("probability_calibration_report_not_attached")
    return {
        "frozen_candidates": len(frozen),
        "officially_scored": len(proven),
        "wins": wins,
        "losses": len(proven) - wins,
        "independent_local_dates": len(dates),
        "hold_pnl_after_entry_costs_usd": round(pnl, 8),
        "best_case_pnl_usd": round(best, 8) if pnls else None,
        "pnl_excluding_best_case_usd": round(pnl_ex_best, 8) if pnls else None,
        "observed_hit_rate": round(hit_rate, 8) if hit_rate is not None else None,
        "aggregate_break_even_probability": (
            round(average_break_even, 8) if average_break_even is not None else None
        ),
        "technical_sample_ready": bool(
            len(proven) >= int(acceptance.get("technical_closures") or 20)
            and len(dates)
            >= int(acceptance.get("technical_independent_local_dates") or 3)
        ),
        "provisional_sample_ready": len(proven)
        >= int(acceptance.get("provisional_cohort_size") or 100),
        "profit_status": "PROVEN" if not reasons else "NO_EVIDENCE",
        "profit_reasons": sorted(set(reasons)),
    }


def build_cycle(
    contract: dict[str, Any],
    state: dict[str, Any],
    records: Iterable[dict[str, Any]],
    settlement_cache: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    if state and state.get("schema_version") != STATE_SCHEMA:
        raise ValueError("unsupported early-tail state schema")
    seen_record_ids = set(state.get("seen_record_ids") or [])
    frozen = dict(state.get("frozen_first_candidate_by_station_date") or {})
    prior_counts = state.get("counts") or {}
    count_names = (
        "source_records",
        "alternatives_scanned",
        "tail_observations_appended",
        "integrity_errors",
    )
    counts = {name: int(prior_counts.get(name) or 0) for name in count_names}
    appended: list[dict[str, Any]] = []

    for record in records:
        if record.get("_integrity_error"):
            counts["integrity_errors"] += 1
            continue
        record_id = str(record.get("record_id") or "")
        if not record_id:
            counts["integrity_errors"] += 1
            continue
        if record_id in seen_record_ids:
            continue
        seen_record_ids.add(record_id)
        counts["source_records"] += 1
        observed_at = str(
            record.get("board_generated_at_utc")
            or record.get("recorded_at_utc")
            or ""
        )
        for event in record.get("selection_events") or []:
            if not isinstance(event, Mapping):
                continue
            classified = [
                classify_alternative(dict(event), role, contract)
                for role in sorted((event.get("alternatives") or {}).keys())
            ]
            for row in classified:
                counts["alternatives_scanned"] += 1
                # The authoritative v12 journal already retains every ordinary
                # alternative.  Duplicate only the defined tail cohort here,
                # keeping this observer small without deleting observations.
                if not row.get("tail_definition_matched"):
                    continue
                observation = {
                    **row,
                    "schema_version": OBSERVATION_SCHEMA,
                    "record_id": record_id,
                    "observed_at_utc": observed_at,
                }
                observation["observation_id"] = _observation_id(record_id, row)
                appended.append(observation)
                counts["tail_observations_appended"] += 1
            candidates = [row for row in classified if row.get("research_candidate")]
            if not candidates:
                continue
            best = max(
                candidates,
                key=lambda row: float(row.get("point_estimate_edge") or 0.0),
            )
            key = f"{best.get('station')}|{best.get('local_date')}"
            if key in frozen:
                continue
            receipt = _candidate_receipt(event, best, observed_at_utc=observed_at)
            if receipt is None:
                counts["integrity_errors"] += 1
                continue
            frozen[key] = receipt

    settlements = {
        key: _settlement_for_receipt(receipt, settlement_cache)
        for key, receipt in frozen.items()
    }
    next_state = {
        "schema_version": STATE_SCHEMA,
        "strategy_id": contract.get("strategy_id"),
        "frozen_at_utc": contract.get("frozen_at_utc"),
        "seen_record_ids": sorted(seen_record_ids),
        "frozen_first_candidate_by_station_date": frozen,
        "settlements_by_station_date": settlements,
        "counts": counts,
        "all_observations_retained": True,
        "authoritative_all_alternatives_source": "source_aligned_v12_decision_journal",
        "observer_journal_scope": "tail_definition_matched_only",
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
    }
    report = {
        "schema_version": REPORT_SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "strategy_id": contract.get("strategy_id"),
        "forward_freeze": {
            "frozen_at_utc": contract.get("frozen_at_utc"),
            "selection_policy": contract.get("forward_selection_policy"),
            "historical_control_cases_excluded": contract.get(
                "historical_control_cases_are_excluded_from_forward_acceptance"
            ),
        },
        "scorecard": _scorecard(frozen, settlements, contract),
        "frozen_candidates": frozen,
        "settlements": settlements,
        "counts": counts,
        "all_observations_retained": True,
        "authoritative_all_alternatives_source": "source_aligned_v12_decision_journal",
        "observer_journal_scope": "tail_definition_matched_only",
        "monetary_permission": False,
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "safety": contract.get("safety") or {},
    }
    return next_state, report, appended


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--config", type=Path, default=ROOT / "config/early_tail_value_shadow_v1.json"
    )
    parser.add_argument(
        "--source-journal-dir",
        dest="source_journal_dir",
        type=Path,
        default=ROOT / "outputs/source_aligned_v12_shadow/journal",
    )
    parser.add_argument(
        "--settlement-cache",
        type=Path,
        default=ROOT / "outputs/pair_market_settlement_cache.json",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "outputs/early_tail_value_shadow_v1",
    )
    args = parser.parse_args()

    contract = json.loads(args.config.read_text(encoding="utf-8"))
    freeze = parse_time(contract.get("frozen_at_utc"))
    if freeze is None:
        raise ValueError("contract frozen_at_utc is required")
    state_path = args.output_dir / "state.json"
    state = (
        json.loads(state_path.read_text(encoding="utf-8"))
        if state_path.exists()
        else {}
    )
    offsets = dict(state.get("source_offsets") or {})
    identities = dict(state.get("source_file_identities") or {})
    records = list(
        iter_new_records(args.source_journal_dir, offsets, identities, freeze=freeze)
    )
    settlement_cache = (
        json.loads(args.settlement_cache.read_text(encoding="utf-8"))
        if args.settlement_cache.exists()
        else {}
    )
    next_state, report, observations = build_cycle(
        contract, state, records, settlement_cache
    )
    next_state["source_offsets"] = offsets
    next_state["source_file_identities"] = identities
    journal_path = args.output_dir / (
        "observations_" + datetime.now(timezone.utc).date().isoformat() + ".jsonl"
    )
    append_jsonl(journal_path, observations)
    atomic_json(state_path, next_state)
    atomic_json(args.output_dir / "latest.json", report)
    print(canonical(report["scorecard"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
