#!/usr/bin/env python3
"""Replay the B05/B06 contradiction HOLD rule without changing active strategy code.

The rule is deliberately one-sided: rising executable YES books may HOLD a
potential opposite NO when the weather source is weak or under source-lag
review. It never creates a YES entry, Telegram message, or live order.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict, deque
from datetime import date as date_type
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_weather_strategy_arbiter as arb


OUT = ROOT / "outputs"
DEFAULT_STAKE_USD = 1.0
DEFAULT_CONSECUTIVE_SNAPSHOTS = 3
DEFAULT_MIN_CUMULATIVE_RISE = 0.10
DEFAULT_MAX_GAP_MINUTES = 15.0
DEFAULT_PAIR_SKEW_SECONDS = 120.0
ADJACENT_MIN_C = 0.75
ADJACENT_MAX_C = 1.25


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def read_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    with path.open("rb") as handle:
        for raw in handle:
            try:
                value = json.loads(raw)
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(value, dict):
                yield value


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(incoming, path)


def numeric_bucket(row: dict[str, Any]) -> float | None:
    label = str(row.get("bucket_label") or "").strip()
    if label.startswith(("<", ">", "<=", ">=", "≤", "≥")):
        return None
    normalized = fnum(row.get("bucket_c_normalized"))
    return normalized if normalized is not None else fnum(label)


def book_time(row: dict[str, Any]) -> datetime | None:
    return parse_time(row.get("captured_at_utc"))


def executable_yes_snapshot(row: dict[str, Any], stake_usd: float) -> dict[str, Any] | None:
    if row.get("fetch_status") != "ok" or str(row.get("side") or "").upper() != "YES":
        return None
    buy = arb.buy_fill(row, stake_usd)
    if not buy.get("fully_filled"):
        return None
    bid_probe = arb.sell_fill(row, 1.0)
    if not bid_probe.get("fully_filled") or bid_probe.get("avg_price") is None:
        return None
    return {
        "at_utc": row.get("captured_at_utc"),
        "executable_bid": float(bid_probe["avg_price"]),
    }


def lag_review_index(rows: Iterable[dict[str, Any]]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    result: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if not isinstance(row, dict) or row.get("review_status") != "NEEDS_TIMESTAMPED_OFFICIAL_CORRECTION_REVIEW":
            continue
        station, market_date = str(row.get("station") or ""), str(row.get("date") or "")
        evidence = parse_time(row.get("candidate_evidence_at_utc"))
        if station and market_date and evidence:
            result[(station, market_date)].append(row)
    for values in result.values():
        values.sort(key=lambda row: str(row.get("candidate_evidence_at_utc") or ""))
    return result


def source_contradiction(
    yes_row: dict[str, Any], receiver_bucket: float, reviews: dict[tuple[str, str], list[dict[str, Any]]]
) -> dict[str, Any] | None:
    station = str(yes_row.get("icao") or yes_row.get("station") or "")
    market_date = str(yes_row.get("local_date") or "")
    captured = book_time(yes_row)
    weather = yes_row.get("weather_facts") if isinstance(yes_row.get("weather_facts"), dict) else {}
    grade = str(weather.get("source_quality_grade") or "").upper()
    observed = fnum(weather.get("observed_max_c"))
    if grade in {"C", "D"} and observed is not None and ADJACENT_MIN_C <= receiver_bucket - observed <= ADJACENT_MAX_C:
        return {
            "kind": "weak_source_grade",
            "source_quality_grade": grade,
            "weak_source_bucket_c": observed,
            "receiver_gap_c": round(receiver_bucket - observed, 4),
            "review_signal_key": None,
        }

    if captured is None:
        return None
    for review in reviews.get((station, market_date), []):
        evidence = parse_time(review.get("candidate_evidence_at_utc"))
        if evidence is None or evidence > captured:
            continue
        source = review.get("source") if isinstance(review.get("source"), dict) else {}
        bases = [
            fnum(review.get("bucket")),
            fnum(source.get("official_max_c")),
        ]
        matched = next(
            (base for base in bases if base is not None and ADJACENT_MIN_C <= receiver_bucket - base <= ADJACENT_MAX_C),
            None,
        )
        if matched is not None:
            return {
                "kind": "source_lag_review",
                "source_quality_grade": grade or None,
                "weak_source_bucket_c": matched,
                "receiver_gap_c": round(receiver_bucket - matched, 4),
                "review_signal_key": review.get("signal_key"),
                "review_evidence_at_utc": review.get("candidate_evidence_at_utc"),
            }
    return None


def paired_no_row(
    no_rows: list[dict[str, Any]], detected_at: datetime, max_skew_seconds: float
) -> dict[str, Any] | None:
    eligible = []
    for row in no_rows:
        captured = book_time(row)
        if captured is None or abs((captured - detected_at).total_seconds()) > max_skew_seconds:
            continue
        eligible.append((abs((captured - detected_at).total_seconds()), captured, row))
    if not eligible:
        return None
    eligible.sort(key=lambda item: (item[0], item[1]))
    return eligible[0][2]


def no_outcome(
    entry_row: dict[str, Any], no_rows: list[dict[str, Any]], stake_usd: float, hold_at: datetime
) -> dict[str, Any]:
    entry = arb.buy_fill(entry_row, stake_usd)
    if not entry.get("fully_filled") or not entry.get("shares") or entry.get("avg_price") is None:
        return {"status": "unresolved", "reason": "opposite_no_not_executable_at_hold"}
    shares, entry_price = float(entry["shares"]), float(entry["avg_price"])
    entry_fee = arb.taker_fee(shares, entry_price)
    latest: tuple[datetime, dict[str, Any], dict[str, Any]] | None = None
    for row in no_rows:
        captured = book_time(row)
        if captured is None or captured <= hold_at:
            continue
        exit_fill = arb.sell_fill(row, shares)
        if exit_fill.get("fully_filled"):
            latest = (captured, row, exit_fill)
    if latest is None:
        return {
            "status": "unresolved",
            "reason": "no_later_complete_no_exit",
            "entry_fill": entry,
            "entry_fee_usd": round(entry_fee, 8),
        }
    captured, row, exit_fill = latest
    exit_price = float(exit_fill["avg_price"])
    exit_fee = arb.taker_fee(shares, exit_price)
    pnl = float(exit_fill["proceeds_usd"]) - exit_fee - stake_usd - entry_fee
    if pnl < -1e-9:
        classification = "saved_no_loss"
    elif pnl > 1e-9:
        classification = "blocked_no_winner"
    else:
        classification = "resolved_flat"
    return {
        "status": "resolved",
        "classification": classification,
        "entry_fill": entry,
        "entry_fee_usd": round(entry_fee, 8),
        "latest_exit_at_utc": captured.isoformat(),
        "latest_exit_fill": exit_fill,
        "latest_exit_fee_usd": round(exit_fee, 8),
        "hypothetical_no_pnl_usd": round(pnl, 6),
        "hold_rule_contribution_usd": round(-pnl, 6),
        "latest_exit_book_hash": row.get("book_hash"),
    }


def summarize(cases: list[dict[str, Any]], stake_usd: float, **extra: Any) -> dict[str, Any]:
    resolved = [case for case in cases if case["no_outcome"].get("status") == "resolved"]
    contributions = [float(case["no_outcome"]["hold_rule_contribution_usd"]) for case in resolved]
    saved = [value for value in contributions if value > 0]
    blocked = [-value for value in contributions if value < 0]
    total = round(sum(contributions), 6)
    best = max(contributions) if contributions else 0.0
    summary = {
        "schema_version": "b05_b06_contradiction_hold_replay_v1",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "cases": len(cases),
        "saved_no_losses": sum(case["no_outcome"].get("classification") == "saved_no_loss" for case in cases),
        "saved_no_loss_usd": round(sum(saved), 6),
        "blocked_no_winners": sum(case["no_outcome"].get("classification") == "blocked_no_winner" for case in cases),
        "blocked_no_winner_cost_usd": round(sum(blocked), 6),
        "unresolved": sum(case["no_outcome"].get("status") == "unresolved" for case in cases),
        "resolved_flat": sum(case["no_outcome"].get("classification") == "resolved_flat" for case in cases),
        "hold_rule_result_usd": total,
        "hold_rule_result_without_best_usd": round(total - best, 6) if contributions else 0.0,
        "stake_usd_per_hypothetical_no": stake_usd,
        "automatic_yes_entries": 0,
        "policy": (
            "replay only; HOLD opposite NO after consecutive executable YES acceleration and "
            "adjacent weak/lagging source; latest executable NO mark; fees included"
        ),
    }
    summary.update(extra)
    return {"summary": summary, "rows": cases}


def build(
    rows: Iterable[dict[str, Any]],
    review_rows: Iterable[dict[str, Any]] = (),
    *,
    stake_usd: float = DEFAULT_STAKE_USD,
    consecutive_snapshots: int = DEFAULT_CONSECUTIVE_SNAPSHOTS,
    min_cumulative_rise: float = DEFAULT_MIN_CUMULATIVE_RISE,
    max_gap_minutes: float = DEFAULT_MAX_GAP_MINUTES,
    pair_skew_seconds: float = DEFAULT_PAIR_SKEW_SECONDS,
) -> dict[str, Any]:
    if consecutive_snapshots < 2:
        raise ValueError("consecutive_snapshots must be at least 2")
    if stake_usd <= 0 or min_cumulative_rise <= 0 or max_gap_minutes <= 0 or pair_skew_seconds < 0:
        raise ValueError("stake, rise, and gap must be positive; pair skew must be non-negative")
    source = [row for row in rows if isinstance(row, dict) and book_time(row) and numeric_bucket(row) is not None]
    source.sort(key=lambda row: str(row.get("captured_at_utc") or ""))
    reviews = lag_review_index(review_rows)
    by_leg: dict[tuple[str, str, float, str], list[dict[str, Any]]] = defaultdict(list)
    for row in source:
        station = str(row.get("icao") or row.get("station") or "")
        market_date = str(row.get("local_date") or "")
        side = str(row.get("side") or "").upper()
        bucket = numeric_bucket(row)
        if station and market_date and side in {"YES", "NO"} and bucket is not None:
            by_leg[(station, market_date, bucket, side)].append(row)

    cases = []
    for (station, market_date, receiver_bucket, side), yes_rows in sorted(by_leg.items()):
        if side != "YES":
            continue
        no_rows = by_leg.get((station, market_date, receiver_bucket, "NO"), [])
        run: deque[dict[str, Any]] = deque(maxlen=max(2, consecutive_snapshots))
        triggered = False
        for yes_row in yes_rows:
            point = executable_yes_snapshot(yes_row, stake_usd)
            if point is None:
                run.clear()
                continue
            if run:
                previous_at = parse_time(run[-1]["at_utc"])
                current_at = parse_time(point["at_utc"])
                gap = (current_at - previous_at).total_seconds() / 60 if previous_at and current_at else None
                if gap is None or gap <= 0 or gap > max_gap_minutes or point["executable_bid"] <= run[-1]["executable_bid"]:
                    run.clear()
            run.append(point)
            if len(run) < consecutive_snapshots:
                continue
            rise = float(run[-1]["executable_bid"]) - float(run[0]["executable_bid"])
            contradiction = source_contradiction(yes_row, receiver_bucket, reviews)
            detected_at = parse_time(point["at_utc"])
            if rise < min_cumulative_rise or contradiction is None or detected_at is None:
                continue
            no_row = paired_no_row(no_rows, detected_at, pair_skew_seconds)
            if no_row is None:
                outcome = {"status": "unresolved", "reason": "paired_no_book_missing_at_hold"}
                hold_at = detected_at
            else:
                hold_at = max(detected_at, book_time(no_row) or detected_at)
                outcome = no_outcome(no_row, no_rows, stake_usd, hold_at)
            cases.append({
                "schema_version": "b05_b06_contradiction_hold_replay_v1",
                "case_key": f"{station}|{market_date}|{receiver_bucket:g}|CONTRADICTION_HOLD",
                "station": station,
                "city": yes_row.get("city"),
                "date": market_date,
                "receiver_bucket_c": receiver_bucket,
                "yes_token_id": yes_row.get("token_id"),
                "opposite_no_token_id": no_row.get("token_id") if no_row else None,
                "detected_at_utc": detected_at.isoformat(),
                "hold_at_utc": hold_at.isoformat(),
                "decision": "HOLD_OPPOSITE_NO",
                "automatic_yes_entry": False,
                "yes_acceleration": {
                    "consecutive_executable_snapshots": len(run),
                    "first_bid": run[0]["executable_bid"],
                    "last_bid": run[-1]["executable_bid"],
                    "cumulative_rise": round(rise, 6),
                    "snapshots": [{"at_utc": item["at_utc"], "executable_bid": item["executable_bid"]} for item in run],
                },
                "source_contradiction": contradiction,
                "no_outcome": outcome,
                "safety": {
                    "replay_only": True,
                    "paper_only": True,
                    "telegram_sent": False,
                    "order_sent": False,
                    "active_strategy_changed": False,
                },
            })
            triggered = True
            break
        if triggered:
            continue

    return summarize(cases, stake_usd, execution_mode="materialized_unit_test_reference")


def build_streaming(
    rows: Iterable[dict[str, Any]],
    review_rows: Iterable[dict[str, Any]] = (),
    *,
    stake_usd: float = DEFAULT_STAKE_USD,
    consecutive_snapshots: int = DEFAULT_CONSECUTIVE_SNAPSHOTS,
    min_cumulative_rise: float = DEFAULT_MIN_CUMULATIVE_RISE,
    max_gap_minutes: float = DEFAULT_MAX_GAP_MINUTES,
    pair_skew_seconds: float = DEFAULT_PAIR_SKEW_SECONDS,
) -> dict[str, Any]:
    """One-pass replay with state bounded by active market keys and pair windows."""
    if consecutive_snapshots < 2:
        raise ValueError("consecutive_snapshots must be at least 2")
    if stake_usd <= 0 or min_cumulative_rise <= 0 or max_gap_minutes <= 0 or pair_skew_seconds < 0:
        raise ValueError("stake, rise, and gap must be positive; pair skew must be non-negative")

    reviews = lag_review_index(review_rows)
    yes_runs: dict[tuple[str, str, float], deque[dict[str, Any]]] = {}
    recent_no: dict[tuple[str, str, float], deque[dict[str, Any]]] = {}
    recent_no_order: deque[tuple[datetime, tuple[str, str, float], dict[str, Any]]] = deque()
    pending: dict[tuple[str, str, float], dict[str, Any]] = {}
    active_cases: dict[tuple[str, str, float], dict[str, Any]] = {}
    triggered: set[tuple[str, str, float]] = set()
    cases: list[dict[str, Any]] = []
    input_rows = 0
    peak_recent_no_rows = 0
    peak_pending_cases = 0

    def update_exit(case: dict[str, Any], no_row: dict[str, Any]) -> None:
        position = case.get("_position")
        captured = book_time(no_row)
        if not isinstance(position, dict) or captured is None or captured <= position["hold_at"]:
            return
        exit_fill = arb.sell_fill(no_row, float(position["shares"]))
        if not exit_fill.get("fully_filled") or exit_fill.get("avg_price") is None:
            return
        exit_price = float(exit_fill["avg_price"])
        exit_fee = arb.taker_fee(float(position["shares"]), exit_price)
        pnl = float(exit_fill["proceeds_usd"]) - exit_fee - stake_usd - float(position["entry_fee"])
        classification = "saved_no_loss" if pnl < -1e-9 else ("blocked_no_winner" if pnl > 1e-9 else "resolved_flat")
        case["no_outcome"] = {
            "status": "resolved",
            "classification": classification,
            "entry_fill": position["entry_fill"],
            "entry_fee_usd": round(float(position["entry_fee"]), 8),
            "latest_exit_at_utc": captured.isoformat(),
            "latest_exit_fill": exit_fill,
            "latest_exit_fee_usd": round(exit_fee, 8),
            "hypothetical_no_pnl_usd": round(pnl, 6),
            "hold_rule_contribution_usd": round(-pnl, 6),
            "latest_exit_book_hash": no_row.get("book_hash"),
        }

    def finalize(key: tuple[str, str, float]) -> None:
        item = pending.pop(key)
        candidates = item["no_candidates"]
        no_row = min(
            candidates,
            key=lambda row: (abs((book_time(row) - item["detected_at"]).total_seconds()), book_time(row)),
        ) if candidates else None
        hold_at = max(item["detected_at"], book_time(no_row) or item["detected_at"]) if no_row else item["detected_at"]
        if no_row is None:
            outcome = {"status": "unresolved", "reason": "paired_no_book_missing_at_hold"}
            position = None
        else:
            entry = arb.buy_fill(no_row, stake_usd)
            if not entry.get("fully_filled") or not entry.get("shares") or entry.get("avg_price") is None:
                outcome = {"status": "unresolved", "reason": "opposite_no_not_executable_at_hold"}
                position = None
            else:
                shares, entry_price = float(entry["shares"]), float(entry["avg_price"])
                entry_fee = arb.taker_fee(shares, entry_price)
                outcome = {
                    "status": "unresolved",
                    "reason": "no_later_complete_no_exit",
                    "entry_fill": entry,
                    "entry_fee_usd": round(entry_fee, 8),
                }
                position = {"shares": shares, "entry_fill": entry, "entry_fee": entry_fee, "hold_at": hold_at}
        run = item["run"]
        case = {
            "schema_version": "b05_b06_contradiction_hold_replay_v1",
            "case_key": f"{key[0]}|{key[1]}|{key[2]:g}|CONTRADICTION_HOLD",
            "station": key[0], "city": item.get("city"), "date": key[1],
            "receiver_bucket_c": key[2], "yes_token_id": item.get("yes_token_id"),
            "opposite_no_token_id": no_row.get("token_id") if no_row else None,
            "detected_at_utc": item["detected_at"].isoformat(), "hold_at_utc": hold_at.isoformat(),
            "decision": "HOLD_OPPOSITE_NO", "automatic_yes_entry": False,
            "yes_acceleration": {
                "consecutive_executable_snapshots": len(run),
                "first_bid": run[0]["executable_bid"], "last_bid": run[-1]["executable_bid"],
                "cumulative_rise": round(run[-1]["executable_bid"] - run[0]["executable_bid"], 6),
                "snapshots": [{"at_utc": point["at_utc"], "executable_bid": point["executable_bid"]} for point in run],
            },
            "source_contradiction": item["contradiction"], "no_outcome": outcome,
            "safety": {"replay_only": True, "paper_only": True, "telegram_sent": False, "order_sent": False, "active_strategy_changed": False},
        }
        if position is not None:
            case["_position"] = position
            for candidate in candidates:
                update_exit(case, candidate)
            active_cases[key] = case
        cases.append(case)

    def expire(now: datetime) -> None:
        for key, item in list(pending.items()):
            if now > item["deadline"]:
                finalize(key)

    def trim_recent_no(now: datetime) -> None:
        while recent_no_order and (now - recent_no_order[0][0]).total_seconds() > pair_skew_seconds:
            _, old_key, old_row = recent_no_order.popleft()
            queue = recent_no.get(old_key)
            if queue and queue[0] is old_row:
                queue.popleft()
            if queue is not None and not queue:
                recent_no.pop(old_key, None)

    for row in rows:
        input_rows += 1
        if not isinstance(row, dict):
            continue
        captured, bucket = book_time(row), numeric_bucket(row)
        if captured is None or bucket is None:
            continue
        station = str(row.get("icao") or row.get("station") or "")
        market_date = str(row.get("local_date") or "")
        side = str(row.get("side") or "").upper()
        if not station or not market_date or side not in {"YES", "NO"}:
            continue
        key = (station, market_date, bucket)
        expire(captured)
        trim_recent_no(captured)

        if side == "NO":
            queue = recent_no.setdefault(key, deque())
            queue.append(row)
            recent_no_order.append((captured, key, row))
            peak_recent_no_rows = max(peak_recent_no_rows, len(recent_no_order))
            item = pending.get(key)
            if item and abs((captured - item["detected_at"]).total_seconds()) <= pair_skew_seconds:
                item["no_candidates"].append(row)
            case = active_cases.get(key)
            if case is not None:
                update_exit(case, row)
            continue

        if key in triggered:
            continue
        run = yes_runs.setdefault(key, deque(maxlen=consecutive_snapshots))
        point = executable_yes_snapshot(row, stake_usd)
        if point is None:
            run.clear()
            continue
        if run:
            previous_at = parse_time(run[-1]["at_utc"])
            gap = (captured - previous_at).total_seconds() / 60 if previous_at else None
            if gap is None or gap <= 0 or gap > max_gap_minutes or point["executable_bid"] <= run[-1]["executable_bid"]:
                run.clear()
        run.append(point)
        if len(run) < consecutive_snapshots:
            continue
        rise = run[-1]["executable_bid"] - run[0]["executable_bid"]
        contradiction = source_contradiction(row, bucket, reviews)
        if rise < min_cumulative_rise or contradiction is None:
            continue
        prior_no = [
            candidate for candidate in recent_no.get(key, ())
            if abs(((book_time(candidate) or captured) - captured).total_seconds()) <= pair_skew_seconds
        ]
        pending[key] = {
            "detected_at": captured,
            "deadline": captured + timedelta(seconds=pair_skew_seconds),
            "city": row.get("city"),
            "yes_token_id": row.get("token_id"),
            "run": tuple(run),
            "contradiction": contradiction,
            "no_candidates": prior_no,
        }
        triggered.add(key)
        peak_pending_cases = max(peak_pending_cases, len(pending))

    for key in list(pending):
        finalize(key)
    for case in cases:
        case.pop("_position", None)
    return summarize(
        cases,
        stake_usd,
        execution_mode="streaming_one_pass",
        streaming_input_rows=input_rows,
        peak_recent_no_rows=peak_recent_no_rows,
        peak_pending_cases=peak_pending_cases,
        retained_full_book_history=False,
    )


def markdown(payload: dict[str, Any], start_date: str, end_date: str) -> str:
    summary = payload["summary"]
    lines = [
        "# B05/B06 Contradiction HOLD Replay",
        "",
        f"- range: `{start_date}` to `{end_date}`",
        f"- cases: `{summary['cases']}`",
        f"- saved NO losses: `{summary['saved_no_losses']}`",
        f"- saved NO loss value: `${summary['saved_no_loss_usd']}`",
        f"- blocked NO winners: `{summary['blocked_no_winners']}`",
        f"- blocked NO winner cost: `${summary['blocked_no_winner_cost_usd']}`",
        f"- unresolved: `{summary['unresolved']}`",
        f"- HOLD result: `${summary['hold_rule_result_usd']}`",
        f"- result without best: `${summary['hold_rule_result_without_best_usd']}`",
        "- automatic YES entries: `0`",
        "",
        "| Date | City | Bucket | Detection | Source reason | NO outcome | HOLD contribution |",
        "|---|---|---:|---|---|---|---:|",
    ]
    for case in payload["rows"]:
        outcome = case["no_outcome"]
        contribution = outcome.get("hold_rule_contribution_usd")
        lines.append(
            f"| {case['date']} | {case.get('city') or case['station']} | {case['receiver_bucket_c']:g} | "
            f"{case['detected_at_utc']} | {case['source_contradiction']['kind']} | "
            f"{outcome.get('classification') or outcome.get('reason')} | "
            f"{'' if contribution is None else f'${contribution:.6f}'} |"
        )
    lines += [
        "",
        "This is a diagnostic HOLD replay. It does not create YES entries, send Telegram messages, or place orders.",
        "An unresolved case remains unscored until a later fully executable NO exit exists.",
    ]
    return "\n".join(lines) + "\n"


def date_range(start: str, end: str) -> Iterable[str]:
    current, finish = date_type.fromisoformat(start), date_type.fromisoformat(end)
    if finish < current:
        raise ValueError("end date must not precede start date")
    while current <= finish:
        yield current.isoformat()
        current += timedelta(days=1)


def selected_book_stream(paths: Iterable[Path], allowed_market_dates: set[str]) -> Iterable[dict[str, Any]]:
    for path in paths:
        for row in read_jsonl(path) or ():
            if str(row.get("local_date") or "") in allowed_market_dates:
                yield row


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--stake-usd", type=float, default=DEFAULT_STAKE_USD)
    parser.add_argument("--consecutive-snapshots", type=int, default=DEFAULT_CONSECUTIVE_SNAPSHOTS)
    parser.add_argument("--min-cumulative-rise", type=float, default=DEFAULT_MIN_CUMULATIVE_RISE)
    parser.add_argument("--max-gap-minutes", type=float, default=DEFAULT_MAX_GAP_MINUTES)
    parser.add_argument("--pair-skew-seconds", type=float, default=DEFAULT_PAIR_SKEW_SECONDS)
    args = parser.parse_args()

    dates = list(date_range(args.start_date, args.end_date))
    allowed_dates = set(dates)
    capture_start = date_type.fromisoformat(args.start_date) - timedelta(days=1)
    capture_end = date_type.fromisoformat(args.end_date) + timedelta(days=1)
    capture_dates = list(date_range(capture_start.isoformat(), capture_end.isoformat()))
    book_paths = [args.outputs / "temperature_ladder_books" / f"books_{capture_date}.jsonl" for capture_date in capture_dates]
    reviews = []
    for market_date in dates:
        reviews.extend(read_json(args.outputs / f"b06_source_lag_review_queue_{market_date}.json").get("rows", []))
    payload = build_streaming(
        selected_book_stream(book_paths, allowed_dates),
        reviews,
        stake_usd=args.stake_usd,
        consecutive_snapshots=args.consecutive_snapshots,
        min_cumulative_rise=args.min_cumulative_rise,
        max_gap_minutes=args.max_gap_minutes,
        pair_skew_seconds=args.pair_skew_seconds,
    )
    payload["summary"]["start_date"] = args.start_date
    payload["summary"]["end_date"] = args.end_date
    stem = f"b05_b06_contradiction_replay_{args.start_date}_{args.end_date}"
    atomic_json(args.outputs / f"{stem}.json", payload)
    (args.outputs / f"{stem}.md").write_text(markdown(payload, args.start_date, args.end_date), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
