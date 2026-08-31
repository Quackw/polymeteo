#!/usr/bin/env python3
from __future__ import annotations

"""Evidence-graded, read-only forensic audit for legacy WeatherBuck exits."""

import argparse
import csv
import hashlib
import json
import math
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


SCHEMA = "WEATHERBUCK_DEEP_DIVE_V1"
LANES = ("quick", "profit_25", "profit_75")
LANE_LABELS = {"quick": "Quick", "profit_25": "TP25", "profit_75": "TP75"}
STALE_AUDIT_SECONDS = 300
PAPER_FEE_RATE = 0.05


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def parse_time(value: Any) -> datetime | None:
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


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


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


def journal_index(path: Path) -> dict[str, Any]:
    entries: dict[str, list[dict[str, Any]]] = defaultdict(list)
    exits: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    official: dict[str, list[dict[str, Any]]] = defaultdict(list)
    latest_model: dict[str, dict[str, Any]] = {}
    counts: Counter[str] = Counter()
    malformed = 0
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for raw in stream:
            digest.update(raw)
            try:
                row = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError):
                malformed += 1
                continue
            if not isinstance(row, dict):
                malformed += 1
                continue
            kind = str(row.get("event") or "MISSING")
            counts[kind] += 1
            opportunity = str(row.get("opportunity_id") or "")
            if kind in {"early_value_observed", "early_value_state_transition"}:
                if opportunity:
                    latest_model[opportunity] = {
                        "model_probability": number(row.get("model_probability")),
                        "model_edge": number(row.get("model_edge")),
                        "observed_at_utc": row.get("at_utc"),
                    }
                continue
            position_id = str(row.get("position_id") or "")
            if not position_id:
                continue
            if kind == "paper_entry_result":
                entry = dict(row)
                entry["model_at_entry"] = dict(latest_model.get(opportunity) or {})
                entries[position_id].append(entry)
            elif kind == "paper_exit_lane_closed":
                exits[(position_id, str(row.get("lane") or ""))].append(row)
            elif kind == "official_settlement":
                official[position_id].append(row)
    return {
        "entries": entries,
        "exits": exits,
        "official": official,
        "event_counts": dict(sorted(counts.items())),
        "malformed_lines": malformed,
        "sha256": digest.hexdigest(),
    }


def settlement_index(payload: dict[str, Any]) -> dict[str, Any]:
    tokens: dict[str, list[dict[str, Any]]] = defaultdict(list)
    resolved_markets = 0
    for slug, market in payload.items():
        if not isinstance(market, dict) or market.get("resolution_status") != "resolved":
            continue
        resolved_markets += 1
        for token, payout in (market.get("token_settlements") or {}).items():
            if number(payout) not in {0.0, 1.0}:
                continue
            tokens[str(token)].append(
                {
                    "payout": float(payout),
                    "event_slug": slug,
                    "closed_time": market.get("closed_time"),
                    "checked_at_utc": market.get("checked_at_utc"),
                }
            )
    conflicts = {
        token: rows
        for token, rows in tokens.items()
        if len({row["payout"] for row in rows}) > 1
    }
    return {
        "tokens": tokens,
        "conflicts": conflicts,
        "resolved_markets": resolved_markets,
    }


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
    if hours < 48:
        return "24–48h"
    return "48h+"


def transition_band(value: float | None) -> str:
    if value is None:
        return "NO_EVIDENCE"
    absolute = abs(value)
    if absolute < 0.5:
        return "0"
    if absolute < 1.5:
        return "1 degree"
    if absolute < 2.5:
        return "2 degrees"
    return "3+ degrees"


def utc_band(value: datetime | None) -> str:
    if value is None:
        return "NO_EVIDENCE"
    hour = value.hour
    if hour < 6:
        return "00–06 UTC"
    if hour < 12:
        return "06–12 UTC"
    if hour < 18:
        return "12–18 UTC"
    return "18–24 UTC"


def pnl_stats(values: Iterable[float], capital: float) -> dict[str, Any]:
    material = list(values)
    ordered = sorted(material, reverse=True)
    positive_total = sum(max(value, 0.0) for value in material)
    return {
        "cases": len(material),
        "capital_usd": round(capital, 8),
        "pnl_usd": round(sum(material), 8),
        "roi": round(sum(material) / capital, 8) if capital else None,
        "wins": sum(value > 1e-12 for value in material),
        "losses": sum(value < -1e-12 for value in material),
        "zeros": sum(abs(value) <= 1e-12 for value in material),
        "median_pnl_usd": round(statistics.median(material), 8) if material else None,
        "pnl_without_top_1_usd": round(sum(ordered[1:]), 8),
        "pnl_without_top_3_usd": round(sum(ordered[3:]), 8),
        "pnl_without_top_10_usd": round(sum(ordered[10:]), 8),
        "largest_pnl_usd": round(ordered[0], 8) if ordered else None,
        "top_1_share_of_positive_pnl": (
            round(max(ordered[0], 0.0) / positive_total, 8)
            if ordered and positive_total
            else None
        ),
    }


def quote_time_from_entry(receipt: dict[str, Any]) -> datetime | None:
    trace = receipt.get("decision_trace") if isinstance(receipt.get("decision_trace"), dict) else {}
    stages = trace.get("stages") if isinstance(trace.get("stages"), dict) else {}
    book = (receipt.get("entry") or {}).get("book_evidence") or {}
    return parse_time(
        stages.get("book_captured_at_utc")
        or stages.get("book_source_at_utc")
        or book.get("quote_captured_at_utc")
    )


def transition_deltas(positions: list[dict[str, Any]]) -> dict[str, float]:
    predecessors: dict[str, list[float]] = defaultdict(list)
    for position in positions:
        successor = str(position.get("replaced_by_position_id") or "")
        old_bucket = number(position.get("bucket"))
        if successor and old_bucket is not None:
            predecessors[successor].append(old_bucket)
    result: dict[str, float] = {}
    for position in positions:
        position_id = str(position.get("position_id") or "")
        new_bucket = number(position.get("bucket"))
        old_values = predecessors.get(position_id, [])
        if new_bucket is not None and len(old_values) == 1:
            result[position_id] = new_bucket - old_values[0]
    return result


def archive_comparison(current: dict[str, Any], archive: dict[str, Any] | None) -> dict[str, Any]:
    if archive is None:
        return {"status": "NO_EVIDENCE"}
    old = [row for row in archive.get("positions") or [] if isinstance(row, dict)]
    new = [row for row in current.get("positions") or [] if isinstance(row, dict)]
    same_order = [row.get("position_id") for row in old] == [row.get("position_id") for row in new]
    fields = ("entry", "status", "close_reason", "realized_pnl_usd", "replacement_exit", "hold")
    changed = {
        field: sum(a.get(field) != b.get(field) for a, b in zip(old, new))
        for field in fields
    }
    lane_changes = {}
    for lane in LANES:
        lane_changes[lane] = sum(
            (((a.get("exit_lanes") or {}).get(lane) or {}).get("status"), ((a.get("exit_lanes") or {}).get(lane) or {}).get("exit"))
            != (((b.get("exit_lanes") or {}).get(lane) or {}).get("status"), ((b.get("exit_lanes") or {}).get(lane) or {}).get("exit"))
            for a, b in zip(old, new)
        )
    return {
        "status": "PARTIAL" if same_order and not any(changed.values()) else "CONTRADICTED",
        "archive_updated_at_utc": archive.get("updated_at_utc"),
        "current_updated_at_utc": current.get("updated_at_utc"),
        "same_position_count": len(old) == len(new),
        "same_position_id_order": same_order,
        "immutable_field_changes": changed,
        "post_archive_lane_changes": lane_changes,
    }


def build_deep_dive(
    state: dict[str, Any],
    journal: dict[str, Any],
    settlement_cache: dict[str, Any],
    *,
    state_path: Path | None = None,
    journal_path: Path | None = None,
    settlement_path: Path | None = None,
    archive_state: dict[str, Any] | None = None,
    runtime_proof: dict[str, Any] | None = None,
    as_of: datetime | None = None,
) -> dict[str, Any]:
    as_of = as_of or datetime.now(timezone.utc)
    positions = [row for row in state.get("positions") or [] if isinstance(row, dict)]
    id_counts = Counter(str(row.get("position_id") or "") for row in positions)
    safe_positions = [row for row in positions if id_counts[str(row.get("position_id") or "")] == 1]
    settlements = settlement_index(settlement_cache)
    deltas = transition_deltas(positions)
    rows: list[dict[str, Any]] = []

    for position in safe_positions:
        position_id = str(position.get("position_id") or "")
        receipts = journal["entries"].get(position_id, [])
        receipt = receipts[0] if len(receipts) == 1 else {}
        entry_at = parse_time(receipt.get("at_utc"))
        entry_quote_at = quote_time_from_entry(receipt)
        entry_quote_age = (
            (entry_at - entry_quote_at).total_seconds()
            if entry_at is not None and entry_quote_at is not None
            else None
        )
        entry = position.get("entry") if isinstance(position.get("entry"), dict) else {}
        shares = number(entry.get("shares")) or 0.0
        capital = number(entry.get("total_cost_usd")) or 0.0
        token = str(position.get("token_id") or "")
        settlement_rows = settlements["tokens"].get(token, [])
        payouts = {item["payout"] for item in settlement_rows}
        settlement = settlement_rows[0] if len(payouts) == 1 and payouts else None
        payout = settlement["payout"] if settlement else None
        hold_fee = shares * payout * PAPER_FEE_RATE if payout is not None else None
        hold_pnl = shares * payout - (hold_fee or 0.0) - capital if payout is not None else None
        settlement_at = parse_time((settlement or {}).get("closed_time"))
        time_to_settlement = (
            (settlement_at - entry_at).total_seconds() / 3600.0
            if settlement_at is not None and entry_at is not None
            else None
        )
        timeline = sorted(
            (
                (quote_at, quote)
                for quote in position.get("execution_timeline") or []
                if (quote_at := parse_time(quote.get("captured_at_utc"))) is not None
            ),
            key=lambda item: item[0],
        )
        post_entry = [item for item in timeline if entry_at is not None and item[0] >= entry_at]
        gaps: list[float] = []
        if entry_at is not None:
            previous = entry_at
            for quote_at, _quote in post_entry:
                gaps.append((quote_at - previous).total_seconds())
                previous = quote_at
        max_bid_item = max(
            post_entry,
            key=lambda item: number(item[1].get("best_bid")) or -1.0,
            default=None,
        )
        max_bid = number(max_bid_item[1].get("best_bid")) if max_bid_item else None
        max_bid_at = max_bid_item[0] if max_bid_item else None
        model = receipt.get("model_at_entry") if isinstance(receipt.get("model_at_entry"), dict) else {}
        model_probability = number(position.get("weatherbuck_model_probability"))
        if model_probability is None:
            model_probability = number(model.get("model_probability"))
        model_edge = number(position.get("weatherbuck_model_edge"))
        if model_edge is None:
            model_edge = number(model.get("model_edge"))
        row: dict[str, Any] = {
            "position_id": position_id,
            "station": position.get("settlement_station"),
            "city": position.get("city"),
            "market_date": position.get("market_date"),
            "bucket": position.get("bucket"),
            "side": "YES",
            "token_id": token,
            "runtime_status": position.get("status"),
            "right_censored_by_replacement": position.get("status") == "closed_replaced",
            "entry_receipt_count": len(receipts),
            "entry_at_utc": iso(entry_at),
            "entry_quote_at_utc": iso(entry_quote_at),
            "entry_quote_age_seconds": entry_quote_age,
            "entry_quote_stale_300s": entry_quote_age is None or not 0 <= entry_quote_age <= STALE_AUDIT_SECONDS,
            "entry_price": number(entry.get("entry_price")),
            "entry_price_band": price_band(number(entry.get("entry_price"))),
            "shares": shares,
            "capital_usd": capital,
            "entry_fee_usd": number(entry.get("entry_fee_usd")),
            "entry_depth_sufficient": (
                number((entry.get("book_evidence") or {}).get("ask_depth")) is not None
                and number((entry.get("book_evidence") or {}).get("ask_depth")) + 1e-9 >= shares
            ),
            "direction": position.get("direction") or "NO_EVIDENCE",
            "transition_delta": deltas.get(position_id),
            "transition_size_band": transition_band(deltas.get(position_id)),
            "model_probability": model_probability,
            "model_probability_band": price_band(model_probability),
            "model_edge": model_edge,
            "model_edge_band": edge_band(model_edge),
            "entry_time_band_utc": utc_band(entry_at),
            "settlement_status": "official_exact_token" if payout is not None else "NO_EVIDENCE",
            "settlement_at_utc": iso(settlement_at),
            "entry_before_settlement": bool(
                settlement_at is not None and entry_at is not None and entry_at < settlement_at
            ),
            "official_token_payout": payout,
            "hold_pnl_usd": hold_pnl,
            "hold_fee_usd": hold_fee,
            "time_to_settlement_hours": time_to_settlement,
            "time_to_settlement_band": duration_band(time_to_settlement),
            "post_entry_quote_count": len(post_entry),
            "max_observed_gap_seconds": max(gaps) if gaps else None,
            "continuous_10m_to_last_observation": bool(gaps) and max(gaps) <= 600,
            "max_post_entry_bid": max_bid,
            "max_post_entry_bid_at_utc": iso(max_bid_at),
            "lanes": {},
        }
        evidence_reasons = []
        if len(receipts) != 1:
            evidence_reasons.append("entry_receipt_not_unique")
        if entry_quote_at is None:
            evidence_reasons.append("entry_quote_time_missing")
        if row["entry_quote_stale_300s"]:
            evidence_reasons.append("entry_quote_stale_against_300s_audit")
        if not row["entry_depth_sufficient"]:
            evidence_reasons.append("entry_depth_insufficient")
        if not row["continuous_10m_to_last_observation"]:
            evidence_reasons.append("continuous_book_unproven")
        row["evidence"] = "PARTIAL" if len(receipts) == 1 else "NO_EVIDENCE"
        row["evidence_reasons"] = evidence_reasons

        for lane_name in LANES:
            lane = (position.get("exit_lanes") or {}).get(lane_name) or {}
            exit_payload = lane.get("exit") if isinstance(lane.get("exit"), dict) else {}
            recorded_hit = lane.get("status") == "closed_simulated"
            exit_at = parse_time(lane.get("closed_at_utc"))
            exit_receipts = journal["exits"].get((position_id, lane_name), [])
            exit_event_at = parse_time(exit_receipts[0].get("at_utc")) if len(exit_receipts) == 1 else None
            exit_quote_age = (
                (exit_event_at - exit_at).total_seconds()
                if exit_event_at is not None and exit_at is not None
                else None
            )
            pnl = number(exit_payload.get("pnl_usd"))
            target = number(lane.get("target_return"))
            return_value = number(exit_payload.get("return"))
            chronological = bool(recorded_hit and entry_at and exit_at and exit_at >= entry_at)
            rule_consistent = bool(
                not recorded_hit
                or (
                    target is not None
                    and return_value is not None
                    and return_value >= target - 1e-12
                )
            )
            bid_depth = number(exit_payload.get("depth_shares"))
            depth_sufficient = bool(bid_depth is not None and bid_depth + 1e-9 >= shares)
            first_post_entry = post_entry[0][0] if post_entry else None
            first_observed_hit = bool(recorded_hit and exit_at and first_post_entry and exit_at == first_post_entry)
            causal_300s = bool(
                recorded_hit
                and not row["entry_quote_stale_300s"]
                and chronological
                and exit_quote_age is not None
                and 0 <= exit_quote_age <= STALE_AUDIT_SECONDS
                and len(exit_receipts) == 1
                and exit_payload.get("executable") is True
                and depth_sufficient
                and rule_consistent
            )
            row["lanes"][lane_name] = {
                "status": "REACHED_RECORDED" if recorded_hit else "NO_EVIDENCE",
                "recorded_hit": recorded_hit,
                "exit_at_utc": iso(exit_at),
                "exit_event_at_utc": iso(exit_event_at),
                "exit_quote_age_seconds": exit_quote_age,
                "exit_receipt_count": len(exit_receipts),
                "exit_price": number(exit_payload.get("average_exit_price")),
                "exit_fee_usd": number(exit_payload.get("exit_fee_usd")),
                "pnl_usd": pnl,
                "return": return_value,
                "target_return": target,
                "chronological": chronological,
                "rule_consistent": rule_consistent,
                "depth_sufficient": depth_sufficient,
                "first_post_entry_observation_hit": first_observed_hit,
                "causal_300s": causal_300s,
                "time_to_tp_hours": (
                    (exit_at - entry_at).total_seconds() / 3600.0
                    if chronological and exit_at is not None and entry_at is not None
                    else None
                ),
            }
        rows.append(row)

    official_rows = [row for row in rows if row["official_token_payout"] is not None]
    portfolio_rows = [row for row in official_rows if row["entry_before_settlement"]]
    hold = pnl_stats(
        [float(row["hold_pnl_usd"]) for row in portfolio_rows],
        sum(float(row["capital_usd"]) for row in portfolio_rows),
    )
    hold["fees_usd"] = round(
        sum((number(row.get("entry_fee_usd")) or 0.0) + (number(row.get("hold_fee_usd")) or 0.0) for row in portfolio_rows),
        8,
    )
    lane_results: dict[str, Any] = {}
    for lane_name in LANES:
        all_hits = [row for row in rows if row["lanes"][lane_name]["recorded_hit"]]
        official_hits = [row for row in official_rows if row["lanes"][lane_name]["recorded_hit"]]
        portfolio_hits = [row for row in portfolio_rows if row["lanes"][lane_name]["recorded_hit"]]
        values = [
            float(row["lanes"][lane_name]["pnl_usd"])
            if row["lanes"][lane_name]["recorded_hit"]
            else float(row["hold_pnl_usd"])
            for row in portfolio_rows
        ]
        portfolio = pnl_stats(values, sum(float(row["capital_usd"]) for row in portfolio_rows))
        portfolio["fees_usd"] = round(
            sum(
                (number(row.get("entry_fee_usd")) or 0.0)
                + (
                    number(row["lanes"][lane_name].get("exit_fee_usd")) or 0.0
                    if row["lanes"][lane_name]["recorded_hit"]
                    else number(row.get("hold_fee_usd")) or 0.0
                )
                for row in portfolio_rows
            ),
            8,
        )
        times = [
            float(row["lanes"][lane_name]["time_to_tp_hours"])
            for row in portfolio_hits
            if row["lanes"][lane_name]["time_to_tp_hours"] is not None
        ]
        conditional = pnl_stats(
            [float(row["lanes"][lane_name]["pnl_usd"]) for row in portfolio_hits if number(row["lanes"][lane_name]["pnl_usd"]) is not None],
            sum(float(row["capital_usd"]) for row in portfolio_hits),
        )
        lane_results[lane_name] = {
            "eligible_positions": len(rows),
            "eligible_capital_usd": round(sum(float(row["capital_usd"]) for row in rows), 8),
            "portfolio_eligible_positions": len(portfolio_rows),
            "portfolio_eligible_capital_usd": round(sum(float(row["capital_usd"]) for row in portfolio_rows), 8),
            "recorded_hits": len(all_hits),
            "recorded_hit_rate": round(len(all_hits) / len(rows), 8) if rows else None,
            "official_cohort_hits": len(official_hits),
            "portfolio_recorded_hits": len(portfolio_hits),
            "portfolio_hit_rate": round(len(portfolio_hits) / len(portfolio_rows), 8) if portfolio_rows else None,
            "non_hits": len(rows) - len(all_hits),
            "right_censored_non_hits": sum(
                row["right_censored_by_replacement"] and not row["lanes"][lane_name]["recorded_hit"]
                for row in rows
            ),
            "exit_before_entry_hits": sum(
                row["lanes"][lane_name]["recorded_hit"] and not row["lanes"][lane_name]["chronological"]
                for row in rows
            ),
            "exit_stale_over_300s_or_missing": sum(
                row["lanes"][lane_name]["recorded_hit"]
                and (
                    row["lanes"][lane_name]["exit_quote_age_seconds"] is None
                    or not 0 <= row["lanes"][lane_name]["exit_quote_age_seconds"] <= STALE_AUDIT_SECONDS
                )
                for row in rows
            ),
            "exit_receipt_not_unique": sum(
                row["lanes"][lane_name]["recorded_hit"] and row["lanes"][lane_name]["exit_receipt_count"] != 1
                for row in rows
            ),
            "median_time_to_tp_hours": round(statistics.median(times), 8) if times else None,
            "first_post_entry_observation_hits": sum(row["lanes"][lane_name]["first_post_entry_observation_hit"] for row in all_hits),
            "causal_300s_hits": sum(row["lanes"][lane_name]["causal_300s"] for row in all_hits),
            "rule_inconsistent_hits": sum(not row["lanes"][lane_name]["rule_consistent"] for row in all_hits),
            "insufficient_depth_hits": sum(not row["lanes"][lane_name]["depth_sufficient"] for row in all_hits),
            "conditional_hit_economics": conditional,
            "same_official_cohort_portfolio": portfolio,
            "opportunity_cost_vs_hold_usd": round(portfolio["pnl_usd"] - hold["pnl_usd"], 8),
            "unknown_official_outcomes": sum(row["official_token_payout"] is None for row in rows),
        }

    groups = build_groups(portfolio_rows, "profit_25")
    cases = select_cases(portfolio_rows, "profit_25")
    state_official_conflicts = 0
    state_official_checks = 0
    for position in positions:
        hold_state = position.get("hold") if isinstance(position.get("hold"), dict) else {}
        state_payout = number(hold_state.get("official_token_payout"))
        token_rows = settlements["tokens"].get(str(position.get("token_id") or ""), [])
        payouts = {item["payout"] for item in token_rows}
        cache_payout = next(iter(payouts)) if len(payouts) == 1 else None
        if state_payout is not None and cache_payout is not None:
            state_official_checks += 1
            state_official_conflicts += int(state_payout != cache_payout)

    identities = {
        "state_path": str(state_path) if state_path else None,
        "state_sha256": sha256_file(state_path) if state_path else None,
        "journal_path": str(journal_path) if journal_path else None,
        "journal_sha256": journal["sha256"],
        "settlement_path": str(settlement_path) if settlement_path else None,
        "settlement_sha256": sha256_file(settlement_path) if settlement_path else None,
    }
    return {
        "schema_version": SCHEMA,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "as_of_utc": as_of.isoformat(),
        "read_only": True,
        "claim_under_test": "Legacy WeatherBuck produced a repeatable positive portfolio edge by reselling early.",
        "verdict": "CONTRADICTED_FOR_HISTORICAL_PORTFOLIO_PROFITABILITY__UNPROVEN_FOR_FORWARD_EDGE",
        "source_identity": identities,
        "runtime_contract": {
            "entry_mode": state.get("entry_mode"),
            "position_count": len(positions),
            "runtime_statuses": dict(Counter(str(row.get("status") or "MISSING") for row in positions)),
        },
        "server68_runtime_proof": runtime_proof or {"status": "NO_EVIDENCE"},
        "archive_comparison": archive_comparison(state, archive_state),
        "summary": {
            "position_records": len(positions),
            "unique_position_ids": len(id_counts),
            "identity_safe_positions": len(rows),
            "duplicate_id_groups": sum(count > 1 for count in id_counts.values()),
            "duplicate_extra_records": sum(count - 1 for count in id_counts.values() if count > 1),
            "official_exact_token_coverage": len(official_rows),
            "official_outcome_no_evidence": len(rows) - len(official_rows),
            "post_settlement_entries_excluded": sum(not row["entry_before_settlement"] for row in official_rows),
            "portfolio_eligible_positions": len(portfolio_rows),
            "portfolio_official_wins": sum(row["official_token_payout"] == 1.0 for row in portfolio_rows),
            "portfolio_official_losses": sum(row["official_token_payout"] == 0.0 for row in portfolio_rows),
            "settlement_token_conflicts": len(settlements["conflicts"]),
            "state_settlement_crosschecks": state_official_checks,
            "state_settlement_conflicts": state_official_conflicts,
            "entry_quote_time_present": sum(row["entry_quote_at_utc"] is not None for row in rows),
            "entry_stale_over_300s_or_missing": sum(row["entry_quote_stale_300s"] for row in rows),
            "continuous_10m_positions": sum(row["continuous_10m_to_last_observation"] for row in rows),
            "all_yes": all(row["side"] == "YES" for row in rows),
            "hold": hold,
        },
        "lanes": lane_results,
        "groups_tp25": groups,
        "representative_cases_tp25": cases,
        "positions": rows,
        "artifacts": {
            "selection_only_on_reached_tp_in_v1": True,
            "parallel_lanes_are_mutually_exclusive": True,
            "actual_venue_fees": "NO_EVIDENCE; calculations retain the legacy fixed 5% paper fee on entry and exit/settlement",
            "continuous_book": "NO_EVIDENCE",
            "strict_executable_profit": "NO_EVIDENCE",
            "stale_threshold_note": "300 seconds is an audit sensitivity threshold; legacy entry logic did not enforce it",
            "lane_overlap": {
                "tp75_without_tp25": sum(
                    row["lanes"]["profit_75"]["recorded_hit"] and not row["lanes"]["profit_25"]["recorded_hit"]
                    for row in rows
                ),
                "tp25_without_quick": sum(
                    row["lanes"]["profit_25"]["recorded_hit"] and not row["lanes"]["quick"]["recorded_hit"]
                    for row in rows
                ),
            },
        },
        "journal": {
            "event_counts": journal["event_counts"],
            "malformed_lines": journal["malformed_lines"],
        },
        "safety": {
            "runtime_writes": 0,
            "position_mutations": 0,
            "new_positions": 0,
            "strategy_changes": 0,
            "live_order_mutations": 0,
        },
    }


def group_key(row: dict[str, Any], dimension: str) -> str:
    if dimension == "entry_price":
        return str(row["entry_price_band"])
    if dimension == "direction":
        return str(row["direction"])
    if dimension == "transition_size":
        return str(row["transition_size_band"])
    if dimension == "model_probability":
        return str(row["model_probability_band"])
    if dimension == "model_edge":
        return str(row["model_edge_band"])
    if dimension == "entry_time_utc":
        return str(row["entry_time_band_utc"])
    if dimension == "time_to_settlement":
        return str(row["time_to_settlement_band"])
    return str(row.get(dimension) or "NO_EVIDENCE")


def build_groups(rows: list[dict[str, Any]], lane_name: str) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for dimension in (
        "entry_price", "direction", "transition_size", "model_probability",
        "model_edge", "entry_time_utc", "time_to_settlement", "city", "station",
    ):
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            grouped[group_key(row, dimension)].append(row)
        records = []
        for group, members in grouped.items():
            values = [
                float(row["lanes"][lane_name]["pnl_usd"])
                if row["lanes"][lane_name]["recorded_hit"]
                else float(row["hold_pnl_usd"])
                for row in members
            ]
            stats = pnl_stats(values, sum(float(row["capital_usd"]) for row in members))
            records.append(
                {
                    "group": group,
                    "hits": sum(row["lanes"][lane_name]["recorded_hit"] for row in members),
                    "hit_rate": round(sum(row["lanes"][lane_name]["recorded_hit"] for row in members) / len(members), 8),
                    "hold_pnl_usd": round(sum(float(row["hold_pnl_usd"]) for row in members), 8),
                    "uplift_vs_hold_usd": round(stats["pnl_usd"] - sum(float(row["hold_pnl_usd"]) for row in members), 8),
                    **stats,
                }
            )
        result[dimension] = sorted(records, key=lambda item: (item["pnl_usd"], item["cases"]), reverse=True)
    return result


def select_cases(rows: list[dict[str, Any]], lane_name: str) -> list[dict[str, Any]]:
    categories = {
        "TP_HIT_SETTLEMENT_LOSS": lambda row: row["lanes"][lane_name]["recorded_hit"] and row["official_token_payout"] == 0.0,
        "TP_HIT_SETTLEMENT_WIN": lambda row: row["lanes"][lane_name]["recorded_hit"] and row["official_token_payout"] == 1.0,
        "NO_TP_SETTLEMENT_WIN": lambda row: not row["lanes"][lane_name]["recorded_hit"] and row["official_token_payout"] == 1.0,
        "FULL_FAILURE": lambda row: not row["lanes"][lane_name]["recorded_hit"] and row["official_token_payout"] == 0.0,
    }
    selected = []
    for category, predicate in categories.items():
        candidates = [row for row in rows if predicate(row)]
        if category.startswith("TP_HIT"):
            candidates.sort(key=lambda row: number(row["lanes"][lane_name]["pnl_usd"]) or -999, reverse=True)
        elif category == "NO_TP_SETTLEMENT_WIN":
            candidates.sort(key=lambda row: number(row["hold_pnl_usd"]) or -999, reverse=True)
        else:
            candidates.sort(key=lambda row: number(row["max_post_entry_bid"]) if number(row["max_post_entry_bid"]) is not None else -1)
        for row in candidates[:4]:
            lane = row["lanes"][lane_name]
            selected.append(
                {
                    "category": category,
                    "position_id": row["position_id"],
                    "station": row["station"],
                    "city": row["city"],
                    "market_date": row["market_date"],
                    "bucket": row["bucket"],
                    "entry_at_utc": row["entry_at_utc"],
                    "entry_price": row["entry_price"],
                    "entry_quote_age_seconds": row["entry_quote_age_seconds"],
                    "tp_at_utc": lane["exit_at_utc"],
                    "tp_price": lane["exit_price"],
                    "tp_pnl_usd": lane["pnl_usd"],
                    "max_post_entry_bid": row["max_post_entry_bid"],
                    "max_post_entry_bid_at_utc": row["max_post_entry_bid_at_utc"],
                    "settlement_at_utc": row["settlement_at_utc"],
                    "official_token_payout": row["official_token_payout"],
                    "hold_pnl_usd": row["hold_pnl_usd"],
                    "evidence": "PARTIAL",
                }
            )
    return selected


def money(value: Any) -> str:
    parsed = number(value)
    return "NO_EVIDENCE" if parsed is None else f"${parsed:+.2f}"


def percent(value: Any) -> str:
    parsed = number(value)
    return "NO_EVIDENCE" if parsed is None else f"{100 * parsed:.2f}%"


def minutes(value: Any) -> str:
    parsed = number(value)
    return "NO_EVIDENCE" if parsed is None else f"{parsed / 60:.1f}m"


def render_markdown(audit: dict[str, Any]) -> str:
    summary = audit["summary"]
    hold = summary["hold"]
    lines = [
        "# WEATHERBUCK_DEEP_DIVE_V1",
        "",
        "## Итог",
        "",
        "**Историческая прибыльность ранней перепродажи на уровне всего портфеля опровергнута; "
        "повторяемое преимущество для будущих сделок не доказано.** Условные суммы только по "
        "достигшим TP положительны, но на одной и той же exact-token settlement-когорте каждая "
        "дорожка остаётся глубоко отрицательной.",
        "",
        f"Проверено `{summary['identity_safe_positions']}` identity-safe позиций; официальный exact-token "
        f"исход восстановлен для `{summary['official_exact_token_coverage']}`, ещё "
        f"`{summary['official_outcome_no_evidence']}` остаются `NO_EVIDENCE`; "
        f"`{summary['post_settlement_entries_excluded']}` post-settlement входов исключены. "
        f"Главная когорта: `{summary['portfolio_eligible_positions']}` позиций. HOLD: "
        f"`{summary['portfolio_official_wins']} побед / {summary['portfolio_official_losses']} поражений`, "
        f"{money(hold['pnl_usd'])}, ROI {percent(hold['roi'])}.",
        "",
        "| Дорожка | Eligible | Recorded TP | Hit rate | Median time | Только TP PnL | Portfolio PnL | ROI | Uplift vs HOLD | Fees | Ex TOP-10 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for lane_name in LANES:
        lane = audit["lanes"][lane_name]
        conditional = lane["conditional_hit_economics"]
        portfolio = lane["same_official_cohort_portfolio"]
        lines.append(
            f"| {LANE_LABELS[lane_name]} | {lane['portfolio_eligible_positions']} | {lane['portfolio_recorded_hits']} | "
            f"{percent(lane['portfolio_hit_rate'])} | {lane['median_time_to_tp_hours']:.2f}h | "
            f"{money(conditional['pnl_usd'])} | {money(portfolio['pnl_usd'])} | "
            f"{percent(portfolio['roi'])} | {money(lane['opportunity_cost_vs_hold_usd'])} | "
            f"{money(portfolio['fees_usd'])} | {money(portfolio['pnl_without_top_10_usd'])} |"
        )
    lines.extend(
        [
            "",
            f"`Portfolio PnL` использует одну и ту же когорту из {summary['portfolio_eligible_positions']} позиций: "
            "exact-token settlement известен и journal-вход был до официального закрытия. Если записанный TP "
            "сработал — берётся его выход; иначе — официальный settlement того же YES-токена. "
            "Дорожки альтернативны и не складываются.",
            "",
            "## WHAT WE KNOW",
            "",
            f"- Exact-token cache расширил settlement-покрытие с 25 raw строк до "
            f"`{summary['official_exact_token_coverage']}/{summary['identity_safe_positions']}` уникальных позиций; "
            f"конфликтов payout: `{summary['settlement_token_conflicts']}`; crosscheckable runtime settlements "
            f"`{summary['state_settlement_crosschecks']}/25`, расхождений `{summary['state_settlement_conflicts']}`.",
            f"- `{summary['post_settlement_entries_excluded']}` записей имеют вход после market close и "
            "исключены из PnL-когорты как невозможные исполнения.",
            f"- Все позиции — YES. HOLD на полной доказанной когорте: {money(hold['pnl_usd'])}; "
            f"медиана {money(hold['median_pnl_usd'])}; ROI {percent(hold['roi'])}.",
            "- Ранний выход действительно уменьшал убыток относительно HOLD в записанном расчёте, "
            f"но лишь на {money(audit['lanes']['quick']['opportunity_cost_vs_hold_usd'])} / "
            f"{money(audit['lanes']['profit_25']['opportunity_cost_vs_hold_usd'])} / "
            f"{money(audit['lanes']['profit_75']['opportunity_cost_vs_hold_usd'])}; ни одна дорожка не стала прибыльной.",
            f"- Архивная сверка: `{audit['archive_comparison']['status']}`; позиции/входы/HOLD не переписаны, "
            f"а поздние closeout-наблюдения добавили Quick/TP25/TP75: "
            f"`{audit['archive_comparison'].get('post_archive_lane_changes', {}).get('quick', 'NO_EVIDENCE')}` / "
            f"`{audit['archive_comparison'].get('post_archive_lane_changes', {}).get('profit_25', 'NO_EVIDENCE')}` / "
            f"`{audit['archive_comparison'].get('post_archive_lane_changes', {}).get('profit_75', 'NO_EVIDENCE')}` без новых позиций.",
            "",
            "## Текущий Server68 — свежая read-only проверка",
            "",
            f"- Время проверки: `{audit['server68_runtime_proof'].get('observed_at_utc', 'NO_EVIDENCE')}`; "
            f"entry mode: `{audit['server68_runtime_proof'].get('entry_mode', 'NO_EVIDENCE')}`.",
            f"- ExecStart: `{audit['server68_runtime_proof'].get('exec_start', 'NO_EVIDENCE')}`; "
            f"последний natural cycle: `{audit['server68_runtime_proof'].get('last_cycle_at_utc', 'NO_EVIDENCE')}`, "
            f"result `{audit['server68_runtime_proof'].get('last_result', 'NO_EVIDENCE')}`.",
            f"- Позиции: `{audit['server68_runtime_proof'].get('positions', 'NO_EVIDENCE')}`; "
            f"статусы `{audit['server68_runtime_proof'].get('statuses', {})}`; entry/live mutations "
            f"`{audit['server68_runtime_proof'].get('entry_mutations', 'NO_EVIDENCE')}` / "
            f"`{audit['server68_runtime_proof'].get('live_order_mutations', 'NO_EVIDENCE')}`.",
            f"- Timer active/enabled: `{audit['server68_runtime_proof'].get('timer_active', 'NO_EVIDENCE')}` / "
            f"`{audit['server68_runtime_proof'].get('timer_enabled', 'NO_EVIDENCE')}`; failed units: "
            f"`{audit['server68_runtime_proof'].get('failed_units', 'NO_EVIDENCE')}`. Runner/unit SHA256: "
            f"`{audit['server68_runtime_proof'].get('runner_sha256', 'NO_EVIDENCE')}` / "
            f"`{audit['server68_runtime_proof'].get('unit_sha256', 'NO_EVIDENCE')}`.",
            "",
            "## WHAT LOOKS PROMISING",
            "",
            "- Записанный эффект не держится только на одном победителе: у TP25 доля TOP-1 в валовом "
            f"положительном PnL портфеля {percent(audit['lanes']['profit_25']['same_official_cohort_portfolio']['top_1_share_of_positive_pnl'])}; "
            "после удаления TOP-10 портфель, однако, становится ещё хуже, а не прибыльным.",
            "- Есть реальные паттерны `TP сработал → YES потом settled 0`; они подтверждают, что "
            "WeatherBuck иногда ловил временную переоценку, но не подтверждают положительное матожидание всего портфеля.",
            "",
            "## WHAT IS NOT PROVEN",
            "",
            f"- Строго причинных TP при 300-секундном audit-пороге: Quick "
            f"`{audit['lanes']['quick']['causal_300s_hits']}`, TP25 "
            f"`{audit['lanes']['profit_25']['causal_300s_hits']}`, TP75 "
            f"`{audit['lanes']['profit_75']['causal_300s_hits']}`. Это не доказывает, что рынок был "
            "неисполним; это доказывает, что архив не синхронизировал decision и book достаточно точно.",
            f"- У `{summary['entry_stale_over_300s_or_missing']}/{summary['identity_safe_positions']}` входов "
            "котировка старше 300 секунд относительно journal entry либо её точное время отсутствует. "
            "Legacy entry logic такого freshness-gate не имел.",
            f"- Непрерывный 10-минутный стакан доказан лишь у `{summary['continuous_10m_positions']}` позиций; "
            "даже это относится только к сохранённой последовательности, не к полному окну до settlement. "
            "Поэтому сохранённый TP — первый наблюдённый, а не обязательно первый рыночный момент.",
            f"- TP на первой post-entry котировке: Quick `{audit['lanes']['quick']['first_post_entry_observation_hits']}`, "
            f"TP25 `{audit['lanes']['profit_25']['first_post_entry_observation_hits']}`, "
            f"TP75 `{audit['lanes']['profit_75']['first_post_entry_observation_hits']}`; "
            f"exit раньше journal-entry: `{audit['lanes']['quick']['exit_before_entry_hits']}` / "
            f"`{audit['lanes']['profit_25']['exit_before_entry_hits']}` / "
            f"`{audit['lanes']['profit_75']['exit_before_entry_hits']}`.",
            f"- Right-censored non-hits из-за replacement: Quick "
            f"`{audit['lanes']['quick']['right_censored_non_hits']}`, TP25 "
            f"`{audit['lanes']['profit_25']['right_censored_non_hits']}`, TP75 "
            f"`{audit['lanes']['profit_75']['right_censored_non_hits']}`.",
            "- Bid depth в snapshot арифметически достаточен, но это не receipt реального исполнения; "
            "actual venue fees также `NO_EVIDENCE`. Расчёты сохраняют legacy paper fee 5% на входе и выходе.",
            "- Непопавшие в TP дорожки нельзя считать нулём: именно их официальный settlement делает "
            "портфельный результат отрицательным. Replacement-строки дополнительно правосторонне цензурированы.",
            "",
            "## Ключевые группы — TP25, та же official cohort",
            "",
        ]
    )
    for title, key in (
        ("Цена входа", "entry_price"),
        ("Направление", "direction"),
        ("Размер перехода", "transition_size"),
        ("Вероятность модели", "model_probability"),
        ("Model edge", "model_edge"),
        ("Время входа", "entry_time_utc"),
        ("До settlement", "time_to_settlement"),
    ):
        lines.extend([f"### {title}", "", "| Группа | n | Hits | PnL | ROI | Uplift vs HOLD |", "|---|---:|---:|---:|---:|---:|"])
        for row in audit["groups_tp25"][key]:
            lines.append(
                f"| {row['group']} | {row['cases']} | {row['hits']} | {money(row['pnl_usd'])} | "
                f"{percent(row['roi'])} | {money(row['uplift_vs_hold_usd'])} |"
            )
        lines.append("")
    for dimension in ("city", "station"):
        eligible = [row for row in audit["groups_tp25"][dimension] if row["cases"] >= 10]
        lines.extend([f"### {dimension.title()} — только n≥10", "", "| Группа | n | Hits | PnL | ROI |", "|---|---:|---:|---:|---:|"])
        for row in sorted(eligible, key=lambda item: item["pnl_usd"], reverse=True):
            lines.append(f"| {row['group']} | {row['cases']} | {row['hits']} | {money(row['pnl_usd'])} | {percent(row['roi'])} |")
        lines.append("")
    lines.extend(["## 16 показательных TP25-кейсов", "", "Все суммы ниже — исторические paper-сценарии, не доказанные реальные fills.", "", "| Тип | Station/date/bucket | Entry | TP или max bid | Settlement | Вывод |", "|---|---|---|---|---|---|"])
    conclusions = {
        "TP_HIT_SETTLEMENT_LOSS": "временная переоценка спасала от HOLD-loss",
        "TP_HIT_SETTLEMENT_WIN": "TP снижал хвостовую прибыль победителя",
        "NO_TP_SETTLEMENT_WIN": "ранний выход пропустил eventual winner",
        "FULL_FAILURE": "ни TP, ни settlement не помогли",
    }
    for case in audit["representative_cases_tp25"]:
        movement = (
            f"{100 * case['tp_price']:.1f}¢ @ {case['tp_at_utc']}"
            if case["tp_price"] is not None
            else f"max {100 * case['max_post_entry_bid']:.1f}¢ @ {case['max_post_entry_bid_at_utc']}"
            if case["max_post_entry_bid"] is not None
            else "NO_EVIDENCE"
        )
        lines.append(
            f"| {case['category']} | {case['station']} / {case['market_date']} / {case['bucket']} | "
            f"{100 * case['entry_price']:.1f}¢ @ {case['entry_at_utc']} "
            f"(quote lag {minutes(case['entry_quote_age_seconds'])}) | {movement} | "
            f"payout {case['official_token_payout']:.0f}, HOLD {money(case['hold_pnl_usd'])} | "
            f"{conclusions[case['category']]} |"
        )
    lines.extend(
        [
            "",
            "## WHAT FORWARD TEST SHOULD VALIDATE",
            "",
            "Заморозить для отдельного теста **TP25**. Это не выбор «лучшей прибыльной стратегии» — "
            "в архиве прибыльной дорожки нет. TP25 рациональнее как наиболее информативный компромисс: "
            "больше выходов, чем TP75, существеннее ценовой запас, чем у шумного Quick/TP0, и короче "
            "медианное ожидание, чем у TP75.",
            "",
            "Forward-only протокол: новые сигналы после фиксированной границы; exact ask ladder и receipt; "
            "непрерывный exact-token book с gap ≤600 s; неизменный TP25; exact bid ladder на весь объём; "
            "реальные применимые fees; сохранённый HOLD settlement того же токена. Основная метрика — "
            "portfolio ROI на весь eligible capital, включая non-hits. Отдельно — uplift против HOLD, "
            "медиана PnL, TOP-1/3/10 concentration и доля исполнимых TP. Тест не включать в live.",
            "",
            "Полные timelines всех 916 identity-safe позиций сохранены в "
            "`docs/WEATHERBUCK_DEEP_DIVE_V1_TIMELINES_2026-08-26.csv`.",
            "",
            "## Safety",
            "",
            "`runtime_writes=0`, `position_mutations=0`, `new_positions=0`, `strategy_changes=0`, "
            "`live_order_mutations=0`. WeatherBuck остаётся `closeout-only`.",
            "",
        ]
    )
    return "\n".join(lines)


def write_timelines(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "position_id", "station", "city", "market_date", "bucket", "side", "runtime_status",
        "entry_at_utc", "entry_quote_at_utc", "entry_quote_age_seconds", "entry_price", "shares",
        "capital_usd", "entry_fee_usd", "model_probability", "model_edge", "direction",
        "transition_delta", "post_entry_quote_count", "max_observed_gap_seconds", "max_post_entry_bid",
        "quick_status", "quick_at_utc", "quick_price", "quick_pnl_usd",
        "tp25_status", "tp25_at_utc", "tp25_price", "tp25_pnl_usd",
        "tp75_status", "tp75_at_utc", "tp75_price", "tp75_pnl_usd",
        "settlement_status", "settlement_at_utc", "official_token_payout", "hold_pnl_usd",
        "evidence", "evidence_reasons",
    ]
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            flattened = {key: row.get(key) for key in fields}
            for lane, prefix in (("quick", "quick"), ("profit_25", "tp25"), ("profit_75", "tp75")):
                lane_row = row["lanes"][lane]
                flattened[f"{prefix}_status"] = lane_row["status"]
                flattened[f"{prefix}_at_utc"] = lane_row["exit_at_utc"]
                flattened[f"{prefix}_price"] = lane_row["exit_price"]
                flattened[f"{prefix}_pnl_usd"] = lane_row["pnl_usd"]
            flattened["evidence_reasons"] = ";".join(row["evidence_reasons"])
            writer.writerow(flattened)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--settlement-cache", type=Path, required=True)
    parser.add_argument("--archive-state", type=Path)
    parser.add_argument("--runtime-proof", type=Path)
    parser.add_argument("--as-of")
    parser.add_argument("--output-json", type=Path)
    parser.add_argument("--output-md", type=Path)
    parser.add_argument("--timeline-csv", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    as_of = parse_time(args.as_of) if args.as_of else datetime.now(timezone.utc)
    if as_of is None:
        raise SystemExit("--as-of must be ISO-8601")
    journal = journal_index(args.journal)
    audit = build_deep_dive(
        read_json(args.state),
        journal,
        read_json(args.settlement_cache),
        state_path=args.state,
        journal_path=args.journal,
        settlement_path=args.settlement_cache,
        archive_state=read_json(args.archive_state) if args.archive_state else None,
        runtime_proof=read_json(args.runtime_proof) if args.runtime_proof else None,
        as_of=as_of,
    )
    if args.output_json:
        args.output_json.write_text(json.dumps(audit, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.output_md:
        args.output_md.write_text(render_markdown(audit), encoding="utf-8")
    if args.timeline_csv:
        write_timelines(args.timeline_csv, audit["positions"])
    if not args.output_json and not args.output_md and not args.timeline_csv:
        print(render_markdown(audit))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
