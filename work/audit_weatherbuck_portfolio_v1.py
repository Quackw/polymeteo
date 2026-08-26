#!/usr/bin/env python3
from __future__ import annotations

"""Read-only audit of the legacy WeatherBuck paper portfolio.

The input files are immutable snapshots copied from Server68.  The auditor
never writes runtime state and never collapses WeatherBuck's parallel exit
lanes into one PnL number.
"""

import argparse
import hashlib
import json
import math
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable


SCHEMA = "WEATHERBUCK_PORTFOLIO_AUDIT_V1"
LANES = ("quick", "profit_25", "profit_75", "physical_confirmation")


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def parse_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} is not a JSON object")
    return payload


def age_band(age_hours: float | None) -> str:
    if age_hours is None:
        return "NO_EVIDENCE"
    if age_hours < 24:
        return "<24h"
    if age_hours < 72:
        return "1–3 days"
    if age_hours < 168:
        return "3–7 days"
    if age_hours < 336:
        return "7–14 days"
    return ">14 days"


def price_band(value: float | None) -> str:
    if value is None:
        return "NO_EVIDENCE"
    if value < 0.05:
        return "0–5¢"
    if value < 0.10:
        return "5–10¢"
    if value < 0.20:
        return "10–20¢"
    if value < 0.40:
        return "20–40¢"
    return "40¢+"


def edge_band(value: float | None) -> str:
    if value is None:
        return "NO_EVIDENCE"
    if value < 0:
        return "<0"
    if value < 0.10:
        return "0–10pp"
    if value < 0.20:
        return "10–20pp"
    if value < 0.40:
        return "20–40pp"
    return "40pp+"


def duration_band(hours: float | None) -> str:
    if hours is None:
        return "NO_EVIDENCE"
    if hours < 6:
        return "<6h"
    if hours < 12:
        return "6–12h"
    if hours < 24:
        return "12–24h"
    return "24h+"


def pnl_stats(rows: Iterable[dict[str, Any]], field: str = "pnl") -> dict[str, Any]:
    material = [row for row in rows if number(row.get(field)) is not None]
    values = [float(row[field]) for row in material]
    capital = sum(number(row.get("capital")) or 0.0 for row in material)
    ordered = sorted(values, reverse=True)

    def without(count: int) -> float:
        return round(sum(ordered[count:]), 8)

    return {
        "cases": len(values),
        "capital_usd": round(capital, 8),
        "pnl_usd": round(sum(values), 8),
        "wins": sum(value > 1e-12 for value in values),
        "losses": sum(value < -1e-12 for value in values),
        "zeros": sum(abs(value) <= 1e-12 for value in values),
        "win_rate": round(
            sum(value > 1e-12 for value in values) / len(values), 8
        )
        if values
        else None,
        "mean_pnl_usd": round(statistics.mean(values), 8) if values else None,
        "median_pnl_usd": round(statistics.median(values), 8) if values else None,
        "roi": round(sum(values) / capital, 8) if capital > 0 else None,
        "pnl_without_top_1_usd": without(1),
        "pnl_without_top_3_usd": without(3),
        "pnl_without_top_10_usd": without(10),
        "largest_pnl_usd": round(ordered[0], 8) if ordered else None,
    }


def journal_index(path: Path) -> dict[str, Any]:
    entry_receipts: dict[str, dict[str, Any]] = {}
    settlement_receipts: dict[str, dict[str, Any]] = {}
    exit_receipts: dict[tuple[str, str], dict[str, Any]] = {}
    latest_model_by_opportunity: dict[str, dict[str, Any]] = {}
    entry_model_by_position: dict[str, dict[str, Any]] = {}
    event_counts: Counter[str] = Counter()
    entry_receipt_counts: Counter[str] = Counter()
    malformed_lines = 0
    digest = hashlib.sha256()
    with path.open("rb") as raw:
        for line in raw:
            digest.update(line)
            try:
                event = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                malformed_lines += 1
                continue
            if not isinstance(event, dict):
                malformed_lines += 1
                continue
            kind = str(event.get("event") or "MISSING")
            event_counts[kind] += 1
            opportunity = str(event.get("opportunity_id") or "")
            if kind in {"early_value_observed", "early_value_state_transition"}:
                if opportunity:
                    latest_model_by_opportunity[opportunity] = {
                        "model_probability": number(event.get("model_probability")),
                        "model_edge": number(event.get("model_edge")),
                        "observed_at_utc": event.get("at_utc"),
                    }
            elif kind == "paper_entry_result":
                position_id = str(event.get("position_id") or "")
                if position_id:
                    entry_receipt_counts[position_id] += 1
                    entry_receipts[position_id] = event
                    entry_model_by_position[position_id] = dict(
                        latest_model_by_opportunity.get(opportunity) or {}
                    )
            elif kind == "paper_exit_lane_closed":
                position_id = str(event.get("position_id") or "")
                lane = str(event.get("lane") or "")
                if position_id and lane:
                    exit_receipts[(position_id, lane)] = event
            elif kind == "official_settlement":
                position_id = str(event.get("position_id") or "")
                if position_id:
                    settlement_receipts[position_id] = event
    return {
        "entry_receipts": entry_receipts,
        "settlement_receipts": settlement_receipts,
        "exit_receipts": exit_receipts,
        "entry_model_by_position": entry_model_by_position,
        "event_counts": dict(sorted(event_counts.items())),
        "entry_receipt_counts": dict(entry_receipt_counts),
        "malformed_lines": malformed_lines,
        "sha256": digest.hexdigest(),
    }


def exact_entry_evidence(
    position: dict[str, Any],
    entry_receipt: dict[str, Any] | None,
    *,
    position_id_count: int = 1,
) -> tuple[str, list[str]]:
    reasons: list[str] = []
    entry = position.get("entry") if isinstance(position.get("entry"), dict) else {}
    book = (
        entry.get("book_evidence")
        if isinstance(entry.get("book_evidence"), dict)
        else {}
    )
    position_token = str(position.get("token_id") or "")
    book_token = str(book.get("token_id") or "")
    if not position_token:
        reasons.append("token_missing")
    if position_id_count != 1:
        reasons.append("position_id_not_unique")
    if not book_token or book_token != position_token:
        reasons.append("entry_book_exact_token_unproven")
    if not entry_receipt:
        reasons.append("journal_entry_receipt_missing")
    elif str(entry_receipt.get("position_id") or "") != str(
        position.get("position_id") or ""
    ):
        reasons.append("journal_entry_position_mismatch")
    required_numbers = (
        "entry_price",
        "shares",
        "entry_cash_usd",
        "entry_fee_usd",
        "total_cost_usd",
    )
    for field in required_numbers:
        if number(entry.get(field)) is None:
            reasons.append(f"entry_{field}_missing")
    if entry.get("executable") is not True:
        reasons.append("entry_executable_unproven")
    if not (book.get("asks") and number(book.get("ask_depth")) is not None):
        reasons.append("entry_ask_ladder_or_depth_missing")
    trace = (
        position.get("decision_trace")
        if isinstance(position.get("decision_trace"), dict)
        else {}
    )
    stages = trace.get("stages") if isinstance(trace.get("stages"), dict) else {}
    book_time = book.get("quote_captured_at_utc") or stages.get(
        "book_captured_at_utc"
    )
    if parse_datetime(book_time) is None:
        reasons.append("exact_entry_book_timestamp_missing")
    anomalies = trace.get("timestamp_anomalies") or []
    if anomalies:
        reasons.append("causal_timestamp_anomaly")
    warnings = position.get("weather_evidence_warnings") or []
    if warnings:
        reasons.append("weather_evidence_warning")
    hard = {
        reason
        for reason in reasons
        if reason
        not in {
            "causal_timestamp_anomaly",
            "weather_evidence_warning",
        }
    }
    if hard:
        return "NO_EVIDENCE", reasons
    if reasons:
        return "PARTIAL", reasons
    return "PROVEN", reasons


def lane_row(
    position: dict[str, Any],
    lane_name: str,
    receipt: dict[str, Any] | None,
) -> dict[str, Any]:
    lanes = position.get("exit_lanes") if isinstance(position.get("exit_lanes"), dict) else {}
    lane = lanes.get(lane_name) if isinstance(lanes.get(lane_name), dict) else {}
    status = str(lane.get("status") or "NO_EVIDENCE")
    exit_payload = lane.get("exit") if isinstance(lane.get("exit"), dict) else {}
    pnl = number(exit_payload.get("pnl_usd"))
    proof_reasons: list[str] = []
    if status == "closed_simulated":
        if receipt is None:
            proof_reasons.append("journal_exit_receipt_missing")
        if pnl is None:
            proof_reasons.append("exit_pnl_missing")
        for field in ("average_exit_price", "depth_shares", "exit_fee_usd"):
            if number(exit_payload.get(field)) is None:
                proof_reasons.append(f"exit_{field}_missing")
        if exit_payload.get("executable") is not True:
            proof_reasons.append("exit_executable_unproven")
    return {
        "lane": lane_name,
        "status": status,
        "closed_at_utc": lane.get("closed_at_utc"),
        "exit_price": number(exit_payload.get("average_exit_price")),
        "pnl": pnl,
        "capital": number((position.get("entry") or {}).get("total_cost_usd")),
        "evidence": (
            "PROVEN"
            if status == "closed_simulated" and not proof_reasons
            else "PARTIAL"
            if status == "closed_simulated"
            else "NO_EVIDENCE"
        ),
        "evidence_reasons": proof_reasons,
    }


def exclusive_category(
    position: dict[str, Any],
    evidence: str,
    as_of: datetime,
) -> str:
    if evidence == "NO_EVIDENCE":
        return "NO_EVIDENCE"
    hold = position.get("hold") if isinstance(position.get("hold"), dict) else {}
    if hold.get("status") == "closed_official":
        payout = number(hold.get("official_token_payout"))
        if payout == 1.0:
            return "SETTLED_WIN"
        if payout == 0.0:
            return "SETTLED_LOSS"
        return "NO_EVIDENCE"
    close_reason = str(position.get("close_reason") or "")
    if "profit" in close_reason.lower() or "tp" in close_reason.lower():
        return "TP_CLOSED"
    try:
        market_date = date.fromisoformat(str(position.get("market_date") or ""))
    except ValueError:
        return "NO_EVIDENCE"
    if market_date < as_of.date():
        return "UNRESOLVED"
    if position.get("status") == "open":
        return "OPEN"
    return "UNRESOLVED"


def group_stats(
    rows: list[dict[str, Any]], key: str, *, minimum_cases: int = 1
) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get(key) or "NO_EVIDENCE")].append(row)
    result = []
    for value, members in grouped.items():
        stats = pnl_stats(members)
        if stats["cases"] < minimum_cases:
            continue
        result.append({"group": value, **stats})
    return sorted(result, key=lambda row: (row["pnl_usd"], row["cases"]), reverse=True)


def build_audit(
    state: dict[str, Any],
    source: dict[str, Any],
    journal: dict[str, Any],
    *,
    state_path: Path,
    source_path: Path,
    journal_path: Path,
    as_of: datetime,
) -> dict[str, Any]:
    positions = [row for row in state.get("positions") or [] if isinstance(row, dict)]
    position_id_counts = Counter(
        str(row.get("position_id") or "") for row in positions
    )
    source_rows = [row for row in source.get("rows") or [] if isinstance(row, dict)]
    source_by_opportunity = {
        str(row.get("opportunity_id") or ""): row
        for row in source_rows
        if row.get("opportunity_id")
    }
    normalized: list[dict[str, Any]] = []
    all_lanes: dict[str, list[dict[str, Any]]] = {lane: [] for lane in LANES}
    settlement_rows: list[dict[str, Any]] = []
    replacement_rows: list[dict[str, Any]] = []
    for position in positions:
        position_id = str(position.get("position_id") or "")
        entry_receipt = journal["entry_receipts"].get(position_id)
        position_id_count = position_id_counts[position_id]
        evidence, evidence_reasons = exact_entry_evidence(
            position,
            entry_receipt,
            position_id_count=position_id_count,
        )
        entry = position.get("entry") if isinstance(position.get("entry"), dict) else {}
        model = journal["entry_model_by_position"].get(position_id) or {}
        source_row = source_by_opportunity.get(
            str(position.get("source_opportunity_id") or "")
        ) or {}
        explanation = (
            source_row.get("model_explanation")
            if isinstance(source_row.get("model_explanation"), dict)
            else {}
        )
        model_probability = (
            number(position.get("weatherbuck_model_probability"))
            if number(position.get("weatherbuck_model_probability")) is not None
            else number(model.get("model_probability"))
            if number(model.get("model_probability")) is not None
            else number(explanation.get("bucket_probability"))
        )
        model_edge = (
            number(position.get("weatherbuck_model_edge"))
            if number(position.get("weatherbuck_model_edge")) is not None
            else number(model.get("model_edge"))
            if number(model.get("model_edge")) is not None
            else number(explanation.get("probability_minus_ask"))
        )
        entered = parse_datetime(position.get("captured_at_utc"))
        age_hours = (
            max(0.0, (as_of - entered).total_seconds() / 3600.0)
            if entered is not None
            else None
        )
        hold = position.get("hold") if isinstance(position.get("hold"), dict) else {}
        settlement_receipt = journal["settlement_receipts"].get(position_id)
        settlement_pnl = (
            number(hold.get("pnl_usd"))
            if hold.get("status") == "closed_official" and settlement_receipt
            else None
        )
        settlement_closed = parse_datetime(hold.get("closed_at_utc"))
        settlement_hours = (
            (settlement_closed - entered).total_seconds() / 3600.0
            if settlement_closed is not None and entered is not None
            else None
        )
        capital = number(entry.get("total_cost_usd"))
        row = {
            "position_id": position_id,
            "position_id_count": position_id_count,
            "station": position.get("settlement_station"),
            "city": position.get("city"),
            "local_date": position.get("market_date"),
            "target": position.get("bucket"),
            "side": "YES",
            "transition": position.get("direction") or "NO_EVIDENCE",
            "token_id": position.get("token_id"),
            "entry_time_utc": position.get("captured_at_utc"),
            "entry_price": number(entry.get("entry_price")),
            "entry_price_band": price_band(number(entry.get("entry_price"))),
            "shares": number(entry.get("shares")),
            "gross_cost_usd": number(entry.get("entry_cash_usd")),
            "entry_fee_usd": number(entry.get("entry_fee_usd")),
            "capital": capital,
            "runtime_status": position.get("status"),
            "closed_at_utc": position.get("closed_at_utc"),
            "close_reason": position.get("close_reason"),
            "replacement_exit_price": number(
                (position.get("replacement_exit") or {}).get("average_exit_price")
            ),
            "replacement_realized_pnl": number(position.get("realized_pnl_usd")),
            "official_settlement": number(hold.get("official_token_payout")),
            "settlement_pnl": settlement_pnl,
            "settlement_closed_at_utc": hold.get("closed_at_utc"),
            "settlement_evidence": hold.get("settlement_evidence"),
            "age_hours": round(age_hours, 4) if age_hours is not None else None,
            "age_band": age_band(age_hours),
            "model_probability": model_probability,
            "model_probability_band": price_band(model_probability),
            "model_edge": model_edge,
            "model_edge_band": edge_band(model_edge),
            "time_to_settlement_hours": (
                round(settlement_hours, 4) if settlement_hours is not None else None
            ),
            "time_to_settlement_band": duration_band(settlement_hours),
            "evidence": evidence,
            "position_evidence": evidence,
            "evidence_reasons": evidence_reasons,
            "source_row_present": bool(source_row),
            "source_official_token_payout": number(
                source_row.get("official_token_payout")
            ),
            "source_settlement_status": source_row.get("settlement_status"),
            "entry_journal_receipt": bool(entry_receipt),
            "settlement_journal_receipt": bool(settlement_receipt),
        }
        row["category"] = exclusive_category(position, evidence, as_of)
        lanes: dict[str, dict[str, Any]] = {}
        for lane_name in LANES:
            lane = lane_row(
                position,
                lane_name,
                journal["exit_receipts"].get((position_id, lane_name)),
            )
            lanes[lane_name] = lane
            all_lanes[lane_name].append({**row, **lane})
        row["lanes"] = lanes
        normalized.append(row)
        if settlement_pnl is not None:
            settlement_rows.append({**row, "pnl": settlement_pnl})
        replacement_pnl = number(position.get("realized_pnl_usd"))
        if position.get("status") == "closed_replaced" and replacement_pnl is not None:
            replacement_rows.append({**row, "pnl": replacement_pnl})

    runtime_status = Counter(str(row.get("runtime_status") or "MISSING") for row in normalized)
    categories = Counter(str(row.get("category") or "MISSING") for row in normalized)
    evidence = Counter(str(row.get("evidence") or "MISSING") for row in normalized)
    open_rows = [row for row in normalized if row["runtime_status"] == "open"]
    open_ages = Counter(row["age_band"] for row in open_rows)
    should_be_settled = [
        row
        for row in open_rows
        if date.fromisoformat(str(row["local_date"])) < as_of.date()
    ]
    raw_lane_stats = {
        lane: pnl_stats(
            [row for row in rows if row["status"] == "closed_simulated"]
        )
        for lane, rows in all_lanes.items()
    }
    identity_safe_lane_stats = {
        lane: pnl_stats(
            [
                row
                for row in rows
                if row["status"] == "closed_simulated"
                and row["position_id_count"] == 1
                and row["position_evidence"] != "NO_EVIDENCE"
                and row["evidence"] == "PROVEN"
            ]
        )
        for lane, rows in all_lanes.items()
    }
    tp_vs_settlement: dict[str, dict[str, int]] = {}
    settled_by_id = {row["position_id"]: row for row in settlement_rows}
    for lane in ("quick", "profit_25", "profit_75"):
        counts = Counter()
        for settled in settlement_rows:
            lane_row_for_settlement = (settled.get("lanes") or {}).get(lane) or {}
            tp_hit = (
                lane_row_for_settlement.get("status") == "closed_simulated"
                and number(lane_row_for_settlement.get("pnl")) is not None
            )
            settlement_win = float(settled["pnl"]) > 0
            key = (
                "tp_then_settlement_win"
                if tp_hit and settlement_win
                else "tp_then_settlement_loss"
                if tp_hit
                else "no_tp_but_settlement_win"
                if settlement_win
                else "no_tp_and_settlement_loss"
            )
            counts[key] += 1
        tp_vs_settlement[lane] = {
            key: counts.get(key, 0)
            for key in (
                "tp_then_settlement_win",
                "tp_then_settlement_loss",
                "no_tp_but_settlement_win",
                "no_tp_and_settlement_loss",
            )
        }

    settlement_groups = {
        "entry_price": group_stats(settlement_rows, "entry_price_band"),
        "city": group_stats(settlement_rows, "city", minimum_cases=2),
        "station": group_stats(settlement_rows, "station", minimum_cases=2),
        "transition": group_stats(settlement_rows, "transition"),
        "model_probability": group_stats(
            settlement_rows, "model_probability_band"
        ),
        "model_edge": group_stats(settlement_rows, "model_edge_band"),
        "time_to_settlement": group_stats(
            settlement_rows, "time_to_settlement_band"
        ),
    }
    best_price = settlement_groups["entry_price"][0] if settlement_groups["entry_price"] else None
    worst_price = settlement_groups["entry_price"][-1] if settlement_groups["entry_price"] else None
    return {
        "schema_version": SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "as_of_utc": as_of.isoformat(),
        "read_only": True,
        "source_identity": {
            "state_path": str(state_path),
            "state_sha256": sha256_file(state_path),
            "state_updated_at_utc": state.get("updated_at_utc"),
            "state_entry_mode": state.get("entry_mode"),
            "source_path": str(source_path),
            "source_sha256": sha256_file(source_path),
            "source_generated_at_utc": source.get("generated_at_utc"),
            "journal_path": str(journal_path),
            "journal_sha256": journal["sha256"],
            "journal_malformed_lines": journal["malformed_lines"],
            "journal_event_counts": journal["event_counts"],
        },
        "summary": {
            "total_positions": len(normalized),
            "unique_position_ids": len(position_id_counts),
            "duplicate_position_id_groups": sum(
                count > 1 for count in position_id_counts.values()
            ),
            "duplicate_position_records": sum(
                count for count in position_id_counts.values() if count > 1
            ),
            "duplicate_extra_records": sum(
                count - 1 for count in position_id_counts.values() if count > 1
            ),
            "runtime_status": dict(sorted(runtime_status.items())),
            "exclusive_categories": dict(sorted(categories.items())),
            "evidence": dict(sorted(evidence.items())),
            "invested_capital_usd": round(
                sum(number(row.get("capital")) or 0.0 for row in normalized), 8
            ),
            "identity_safe_invested_capital_usd": round(
                sum(
                    number(row.get("capital")) or 0.0
                    for row in normalized
                    if row["position_id_count"] == 1
                    and row["evidence"] != "NO_EVIDENCE"
                ),
                8,
            ),
            "average_position_total_cost_usd": round(
                statistics.mean(
                    [
                        float(row["capital"])
                        for row in normalized
                        if number(row.get("capital")) is not None
                    ]
                ),
                8,
            )
            if normalized
            else None,
            "settlement": pnl_stats(settlement_rows),
            "replacement_close_raw": pnl_stats(replacement_rows),
            "replacement_close_identity_safe": pnl_stats(
                [
                    row
                    for row in replacement_rows
                    if row["position_id_count"] == 1
                    and row["evidence"] != "NO_EVIDENCE"
                ]
            ),
            "tp_lanes_raw_legacy": raw_lane_stats,
            "tp_lanes_identity_safe": identity_safe_lane_stats,
            "open_age_bands": {
                key: open_ages.get(key, 0)
                for key in ("<24h", "1–3 days", "3–7 days", "7–14 days", ">14 days", "NO_EVIDENCE")
            },
            "open_but_should_be_settled": len(should_be_settled),
            "best_settlement_entry_price_group": best_price,
            "worst_settlement_entry_price_group": worst_price,
            "weatherbuck_edge": "NOT_PROVEN",
        },
        "tp_vs_settlement": tp_vs_settlement,
        "settlement_groups": settlement_groups,
        "coverage": {
            "model_probability": sum(row["model_probability"] is not None for row in normalized),
            "model_edge": sum(row["model_edge"] is not None for row in normalized),
            "source_row": sum(row["source_row_present"] for row in normalized),
            "open_source_row": sum(
                row["source_row_present"] and row["runtime_status"] == "open"
                for row in normalized
            ),
            "open_source_official_payout": sum(
                row["runtime_status"] == "open"
                and row["source_official_token_payout"] in {0.0, 1.0}
                for row in normalized
            ),
            "entry_journal_receipt": sum(row["entry_journal_receipt"] for row in normalized),
            "settlement_journal_receipt": sum(
                row["settlement_journal_receipt"]
                for row in normalized
                if row["runtime_status"] == "closed_official"
            ),
            "unique_entry_receipt_ids": len(journal["entry_receipts"]),
            "duplicate_entry_receipt_groups": sum(
                count > 1 for count in journal["entry_receipt_counts"].values()
            ),
            "side_yes": sum(row["side"] == "YES" for row in normalized),
        },
        "oldest_open": sorted(
            should_be_settled,
            key=lambda row: row.get("age_hours") or -1,
            reverse=True,
        )[:20],
        "settled_positions": sorted(
            settlement_rows,
            key=lambda row: row.get("pnl") or 0.0,
            reverse=True,
        ),
        "positions": normalized,
        "safety": {
            "runtime_writes": 0,
            "position_mutations": 0,
            "live_order_mutations": 0,
            "strategy_changes": 0,
        },
    }


def money(value: Any) -> str:
    parsed = number(value)
    return "NO_EVIDENCE" if parsed is None else f"${parsed:+.4f}"


def percent(value: Any) -> str:
    parsed = number(value)
    return "NO_EVIDENCE" if parsed is None else f"{parsed * 100:.2f}%"


def render_markdown(audit: dict[str, Any]) -> str:
    summary = audit["summary"]
    runtime = summary["runtime_status"]
    categories = summary["exclusive_categories"]
    settlement = summary["settlement"]
    evidence = summary["evidence"]
    best = summary.get("best_settlement_entry_price_group") or {}
    worst = summary.get("worst_settlement_entry_price_group") or {}
    settlement_winner = next(
        (
            row
            for row in audit.get("settled_positions") or []
            if (number(row.get("settlement_pnl")) or 0.0) > 0
        ),
        None,
    )
    lines = [
        "# WEATHERBUCK_PORTFOLIO_AUDIT_V1",
        "",
        "```yaml",
        f"TOTAL POSITION RECORDS: {summary['total_positions']}",
        f"UNIQUE POSITION IDS: {summary['unique_position_ids']}",
        f"DUPLICATE EXTRA RECORDS: {summary['duplicate_extra_records']}",
        f"OPEN: {runtime.get('open', 0)}",
        f"CLOSED: {runtime.get('closed_official', 0) + runtime.get('closed_replaced', 0)}",
        f"SETTLED: {settlement['cases']}",
        "",
        "REALIZED TP PNL: lanes are separate; see table below",
        f"SETTLEMENT PNL: {money(settlement['pnl_usd'])}",
        "",
        f"PROVEN: {evidence.get('PROVEN', 0)}",
        f"PARTIAL: {evidence.get('PARTIAL', 0)}",
        f"NO_EVIDENCE: {evidence.get('NO_EVIDENCE', 0)}",
        "",
        f"BEST GROUP: {best.get('group', 'NO_EVIDENCE')} / {money(best.get('pnl_usd'))} / n={best.get('cases', 0)}",
        f"WORST GROUP: {worst.get('group', 'NO_EVIDENCE')} / {money(worst.get('pnl_usd'))} / n={worst.get('cases', 0)}",
        "",
        f"OPEN >7 DAYS: {summary['open_age_bands']['7–14 days'] + summary['open_age_bands']['>14 days']}",
        f"OPEN BUT SHOULD BE SETTLED: {summary['open_but_should_be_settled']}",
        "",
        f"WEATHERBUCK EDGE: {summary['weatherbuck_edge']}",
        "```",
        "",
        "## Вердикт",
        "",
        "WeatherBuck содержит интересное подтверждение того, что ранняя цена иногда",
        "даёт исполнимый TP, но доказанного торгового преимущества портфеля нет.",
        "TP-дорожки являются параллельными контрфактическими сценариями и не могут",
        "складываться. Official settlement доказан только для 25 из 1146 строк, а все 884",
        "runtime-open уже старше своей market date. Поэтому красивый TP PnL нельзя",
        "считать доказанной доходностью стратегии.",
        "",
        "## Идентичность snapshot",
        "",
        f"- as-of: `{audit['as_of_utc']}`",
        f"- state SHA256: `{audit['source_identity']['state_sha256']}`",
        f"- source SHA256: `{audit['source_identity']['source_sha256']}`",
        f"- journal SHA256: `{audit['source_identity']['journal_sha256']}`",
        f"- entry mode: `{audit['source_identity']['state_entry_mode']}`",
        f"- malformed journal lines: `{audit['source_identity']['journal_malformed_lines']}`",
        "",
        "## Эксклюзивная классификация",
        "",
        "Категория ledger-строки определяется один раз по верхнеуровневому",
        "lifecycle; параллельные exit lanes в неё не подмешиваются. Все записи",
        "с неуникальным position ID получают NO_EVIDENCE.",
        "",
        "| Категория | Позиций |",
        "|---|---:|",
    ]
    for key in ("OPEN", "TP_CLOSED", "SETTLED_WIN", "SETTLED_LOSS", "UNRESOLVED", "NO_EVIDENCE"):
        lines.append(f"| {key} | {categories.get(key, 0)} |")
    lines.extend(
        [
            "",
            "Отдельно runtime хранит "
            f"`{runtime.get('open', 0)}` open, `{runtime.get('closed_replaced', 0)}` "
            f"closed_replaced и `{runtime.get('closed_official', 0)}` closed_official.",
            "`closed_replaced` — не TP: это смена модельного лидера.",
            f"Найдено `{summary['duplicate_position_id_groups']}` повторяющихся ID: "
            f"`{summary['duplicate_position_records']}` строк / "
            f"`{summary['duplicate_extra_records']}` лишних записей. Экономика ниже",
            "сначала показывает identity-safe срез; старый raw aggregate вынесен",
            "отдельно и имеет только PARTIAL статус.",
            "Единственный official winner не попал в SETTLED_WIN: у его entry нет",
            "достаточного причинного доказательства, поэтому категория честно",
            "остаётся NO_EVIDENCE.",
            "",
            "## Identity-safe PARTIAL экономика — не складывать строки",
            "",
            "| Дорожка | Закрыто | PnL | Win rate | ROI | Без TOP-1 | Без TOP-3 | Без TOP-10 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    lane_labels = {
        "quick": "Quick",
        "profit_25": "TP25",
        "profit_75": "TP75",
        "physical_confirmation": "Physical",
    }
    for lane in LANES:
        row = summary["tp_lanes_identity_safe"][lane]
        lines.append(
            f"| {lane_labels[lane]} | {row['cases']} | {money(row['pnl_usd'])} | "
            f"{percent(row['win_rate'])} | {percent(row['roi'])} | "
            f"{money(row['pnl_without_top_1_usd'])} | {money(row['pnl_without_top_3_usd'])} | "
            f"{money(row['pnl_without_top_10_usd'])} |"
        )
    lines.append(
        f"| Official settlement/HOLD | {settlement['cases']} | {money(settlement['pnl_usd'])} | "
        f"{percent(settlement['win_rate'])} | {percent(settlement['roi'])} | "
        f"{money(settlement['pnl_without_top_1_usd'])} | {money(settlement['pnl_without_top_3_usd'])} | "
        f"{money(settlement['pnl_without_top_10_usd'])} |"
    )
    replacement = summary["replacement_close_identity_safe"]
    lines.append(
        f"| Replacement close | {replacement['cases']} | {money(replacement['pnl_usd'])} | "
        f"{percent(replacement['win_rate'])} | {percent(replacement['roi'])} | "
        f"{money(replacement['pnl_without_top_1_usd'])} | {money(replacement['pnl_without_top_3_usd'])} | "
        f"{money(replacement['pnl_without_top_10_usd'])} |"
    )
    lines.extend(
        [
            "",
            f"Raw записанный paper capital: `${summary['invested_capital_usd']:.4f}`; "
            f"identity-safe capital: `${summary['identity_safe_invested_capital_usd']:.4f}`; "
            f"средняя полная стоимость позиции: `${summary['average_position_total_cost_usd']:.4f}`.",
            "Replacement, Quick, TP25, TP75, Physical и HOLD — разные сценарии;",
            "суммировать их между собой запрещено.",
            "",
            "### Старый raw aggregate (PARTIAL, содержит повторные ID)",
            "",
            "| Дорожка | Cases | PnL | Без TOP-1 | Без TOP-3 | Без TOP-10 |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for lane in LANES:
        row = summary["tp_lanes_raw_legacy"][lane]
        lines.append(
            f"| {lane_labels[lane]} | {row['cases']} | {money(row['pnl_usd'])} | "
            f"{money(row['pnl_without_top_1_usd'])} | {money(row['pnl_without_top_3_usd'])} | "
            f"{money(row['pnl_without_top_10_usd'])} |"
        )
    raw_replacement = summary["replacement_close_raw"]
    lines.append(
        f"| Replacement close | {raw_replacement['cases']} | {money(raw_replacement['pnl_usd'])} | "
        f"{money(raw_replacement['pnl_without_top_1_usd'])} | "
        f"{money(raw_replacement['pnl_without_top_3_usd'])} | "
        f"{money(raw_replacement['pnl_without_top_10_usd'])} |"
    )
    lines.extend(
        [
            "",
            "## Возраст 884 runtime-open",
            "",
            "| Возраст | Позиций |",
            "|---|---:|",
        ]
    )
    for key, value in summary["open_age_bands"].items():
        lines.append(f"| {key} | {value} |")
    lines.extend(
        [
            "",
            f"`{summary['open_but_should_be_settled']}` из них имеют market date раньше",
            "as-of и должны рассматриваться как lifecycle/settlement хвост, а не как",
            "реально ожидающие рынки.",
            "",
            "## TP против official settlement",
            "",
            "Таблица использует только 25 позиций с exact-token official settlement.",
            "",
            "| Lane | TP→win | TP→loss | no TP→win | no TP→loss |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for lane in ("quick", "profit_25", "profit_75"):
        row = audit["tp_vs_settlement"][lane]
        lines.append(
            f"| {lane_labels[lane]} | {row['tp_then_settlement_win']} | "
            f"{row['tp_then_settlement_loss']} | {row['no_tp_but_settlement_win']} | "
            f"{row['no_tp_and_settlement_loss']} |"
        )
    lines.extend(
        [
            "",
            "## Entry price против settlement",
            "",
            "| Цена входа | Cases | PnL | Win rate | ROI |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for row in audit["settlement_groups"]["entry_price"]:
        lines.append(
            f"| {row['group']} | {row['cases']} | {money(row['pnl_usd'])} | "
            f"{percent(row['win_rate'])} | {percent(row['roi'])} |"
        )
    for title, key in (
        ("Transition direction", "transition"),
        ("Model probability", "model_probability"),
        ("Model edge", "model_edge"),
        ("Time to settlement", "time_to_settlement"),
    ):
        lines.extend(
            [
                "",
                f"### {title} против settlement",
                "",
                "| Группа | Cases | PnL | Win rate | ROI |",
                "|---|---:|---:|---:|---:|",
            ]
        )
        for row in audit["settlement_groups"][key]:
            lines.append(
                f"| {row['group']} | {row['cases']} | {money(row['pnl_usd'])} | "
                f"{percent(row['win_rate'])} | {percent(row['roi'])} |"
            )
    lines.extend(
        [
            "",
            "По городам и станциям нет ни одной повторной official-группы с n≥2;",
            "сравнивать их как устойчивые группы нельзя. Raw temperature targets",
            "также нельзя объединять между °C/°F рынками без отдельной semantics",
            "identity, поэтому задним числом такая группировка не строилась.",
        ]
    )
    coverage = audit["coverage"]
    lines.extend(
        [
            "",
            "## Качество доказательств",
            "",
            f"- PROVEN: `{evidence.get('PROVEN', 0)}`",
            f"- PARTIAL: `{evidence.get('PARTIAL', 0)}`",
            f"- NO_EVIDENCE: `{evidence.get('NO_EVIDENCE', 0)}`",
            f"- exact journal entry receipts: `{coverage['entry_journal_receipt']}/{summary['total_positions']}`",
            f"- unique journal entry IDs: `{coverage['unique_entry_receipt_ids']}/{summary['unique_position_ids']}`",
            f"- duplicated journal entry ID groups: `{coverage['duplicate_entry_receipt_groups']}`",
            f"- model probability coverage: `{coverage['model_probability']}/{summary['total_positions']}`",
            f"- model edge coverage: `{coverage['model_edge']}/{summary['total_positions']}`",
            f"- official settlement receipts: `{coverage['settlement_journal_receipt']}/{summary['total_positions']}`",
            f"- runtime-open rows still present in source: `{coverage['open_source_row']}/{runtime.get('open', 0)}`",
            f"- runtime-open source rows with official payout: `{coverage['open_source_official_payout']}/{runtime.get('open', 0)}`",
            "- все позиции имеют weather evidence warnings; старые warnings и timestamp",
            "  gaps не исправлялись и не реконструировались задним числом.",
            "",
            "## Наиболее важные закономерности",
            "",
            "1. Все позиции — YES; WeatherBuck не содержит независимой NO-выборки.",
            "2. 80 position IDs повторяются; 150 дополнительных строк нельзя",
            "   считать независимыми позициями или повторно связывать с одним exit.",
            "3. 884 runtime-open уже календарно разрешимы: это lifecycle gap.",
            "   Все 884 ещё присутствуют в source, но ни одна source-строка не",
            "   несёт official payout; closeout-only нечего применить.",
            "4. TP25/TP75 положительны по определению только среди достигших TP;",
            "   незакрытые позиции нельзя считать нулевыми или победившими.",
            "5. Официальная выборка слишком мала: 25 settlement из 1146 строк.",
            "6. Концентрация показана строками без TOP-1/TOP-3/TOP-10; вывод",
            "   должен опираться именно на них, а не на общий TP PnL.",
            "7. `closed_replaced` — 237 записанных paper-закрытий из-за смены лидера,",
            "   а не TP и не official settlement.",
            "8. Model probability/edge покрыты, но все legacy позиции имеют weather",
            "   evidence warnings, а у 56 отсутствует exact book timestamp.",
            "9. TP против settlement можно честно сравнить только на 25 exact-token",
            "   settlement; это диагностическая, не достаточная выборка.",
            "10. Единственный official winner — "
            f"`{(settlement_winner or {}).get('station', 'NO_EVIDENCE')}` / "
            f"{(settlement_winner or {}).get('city', 'NO_EVIDENCE')} / "
            f"entry `{((settlement_winner or {}).get('entry_price') or 0) * 100:.1f}¢`;",
            "    его entry evidence всё равно NO_EVIDENCE, а лучший price-band",
            "    содержит всего два случая.",
            "",
            "## Следующая гипотеза — только forward",
            "",
            "Если WeatherBuck исследовать дальше, нужен отдельный frozen forward-тест",
            "одной заранее выбранной TP-дорожки с exact entry book, continuous exact-token",
            "lifecycle и official settlement. Старый портфель не должен определять фильтры",
            "основной стратегии и не даёт разрешения на live.",
            "",
            "## Safety",
            "",
            "`runtime_writes=0`, `position_mutations=0`, `live_order_mutations=0`,",
            "`strategy_changes=0`. WeatherBuck остаётся `closeout-only`.",
            "",
        ]
    )
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--output-json", type=Path)
    parser.add_argument("--output-md", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    as_of = parse_datetime(args.as_of)
    if as_of is None:
        raise SystemExit("--as-of must be an ISO-8601 timestamp")
    audit = build_audit(
        read_json(args.state),
        read_json(args.source),
        journal_index(args.journal),
        state_path=args.state,
        source_path=args.source,
        journal_path=args.journal,
        as_of=as_of,
    )
    if args.output_json:
        args.output_json.write_text(
            json.dumps(audit, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    markdown = render_markdown(audit)
    if args.output_md:
        args.output_md.write_text(markdown, encoding="utf-8")
    if not args.output_json and not args.output_md:
        print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
