#!/usr/bin/env python3
"""Shadow comparison of +1..+4 exact YES buckets after confirmed WU heating."""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_weather_strategy_arbiter as arb
from work.build_confirmed_heating_cheap_next_degree import (
    ENTRY_WINDOW_MINUTES,
    exact_target,
    qualify_events,
)
from work.build_one_active_degree_city_shadow import choose_one_active, metrics
from work.build_wu_only_lag_shadow import fnum, parse_time, read_json, read_jsonl

OUT = ROOT / "outputs"
STAKE_USD = 1.0
MIN_PRICE = 0.005
MAX_PRICE = 0.50
MAX_DEGREES_AHEAD = 4
MIN_SELECTOR_SCORE = 70


def now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def load_selector_events(paths: Iterable[Path]) -> list[dict[str, Any]]:
    """Load only fields used by qualification/scoring from capped journal tails."""
    keep = (
        "station", "city", "market_date", "observed_local_date", "native_unit",
        "market_unit", "market_timing_status", "observation_age_sec",
        "local_day_max_native", "local_day_max_first_seen_utc", "captured_at_utc",
        "remaining_gain_market", "event_url",
    )
    events: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, float]] = set()
    for path in paths:
        for row in read_jsonl(path, 32 * 1024 * 1024) or []:
            maximum = fnum(row.get("local_day_max_native"))
            at = parse_time(row.get("local_day_max_first_seen_utc") or row.get("captured_at_utc"))
            station = str(row.get("station") or "")
            market_date = str(row.get("market_date") or "")
            key = (station, market_date, at.isoformat() if at else "", maximum if maximum is not None else -999)
            if not station or not market_date or at is None or maximum is None or key in seen:
                continue
            seen.add(key)
            event = {name: row.get(name) for name in keep}
            event.update({"event_at": at, "maximum": maximum})
            events.append(event)
    return sorted(events, key=lambda row: row["event_at"])


def load_relevant_books(
    paths: Iterable[Path],
    events: list[dict[str, Any]],
    max_bytes: int | None = 64 * 1024 * 1024,
) -> list[dict[str, Any]]:
    windows: dict[tuple[str, str], list[tuple[datetime, datetime]]] = defaultdict(list)
    for event in events:
        start = event.get("event_at")
        if isinstance(start, datetime):
            windows[(str(event.get("station") or ""), str(event.get("market_date") or ""))].append(
                (start, start + timedelta(minutes=ENTRY_WINDOW_MINUTES))
            )
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for path in paths:
        if not path.exists():
            continue
        # Ladder journals can be hundreds of MB. Stream them and retain only
        # the causal 25-minute entry windows instead of materializing a day.
        read_limit = path.stat().st_size if max_bytes is None else max_bytes
        for row in read_jsonl(path, read_limit) or []:
            key = (str(row.get("icao") or ""), str(row.get("local_date") or ""))
            captured = parse_time(row.get("captured_at_utc"))
            if captured is None or not any(start <= captured <= end for start, end in windows.get(key, ())):
                continue
            if str(row.get("market_unit") or "").upper() != "C" or str(row.get("side") or "").upper() != "YES":
                continue
            identity = (str(row.get("token_id") or ""), str(row.get("captured_at_utc") or ""))
            if identity in seen:
                continue
            seen.add(identity)
            # Full ladder rows contain bulky diagnostics that are irrelevant to
            # entry selection. Keeping only execution fields prevents the
            # prospective observer from growing with journal size.
            rows.append({
                key: row.get(key)
                for key in (
                    "icao", "local_date", "captured_at_utc", "fetch_status",
                    "market_unit", "side", "bucket_label", "bucket_c_normalized",
                    "token_id", "event_url", "best_ask", "best_bid", "book_hash",
                    "order_min_size", "asks_top", "bids_top",
                )
            })
    return rows


def load_token_books(paths: Iterable[Path], tokens: set[str]) -> list[dict[str, Any]]:
    """Load the later order books only for tokens selected causally at entry."""
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for path in paths:
        if not path.exists():
            continue
        for row in read_jsonl(path, path.stat().st_size) or []:
            token = str(row.get("token_id") or "")
            identity = (token, str(row.get("captured_at_utc") or ""))
            if token not in tokens or identity in seen:
                continue
            seen.add(identity)
            rows.append({
                key: row.get(key)
                for key in (
                    "token_id", "captured_at_utc", "fetch_status", "best_ask",
                    "best_bid", "book_hash", "asks_top", "bids_top",
                )
            })
    return rows


def score_option(event: dict[str, Any], row: dict[str, Any], fill: dict[str, Any], degree_ahead: int) -> dict[str, Any]:
    ask = fnum(fill.get("avg_price")) or 1.0
    bid = fnum(row.get("best_bid")) or 0.0
    ratio = bid / ask if ask > 0 else 0.0
    remaining = fnum(event.get("remaining_gain_market"))
    minutes = fnum(event.get("heating_step_minutes"))

    components: dict[str, int] = {"confirmed_wu_progress": 25}
    components["heating_pace"] = 12 if minutes is not None and minutes <= 45 else 7 if minutes is not None and minutes <= 90 else 3
    components["entry_value"] = 20 if ask <= .05 else 16 if ask <= .10 else 11 if ask <= .20 else 5
    components["book_quality"] = 15 if ratio >= .70 else 9 if ratio >= .35 else 3 if ratio > 0 else 0
    if remaining is None:
        components["forecast_support"] = 4
        forecast_margin = None
    else:
        forecast_margin = remaining - degree_ahead
        components["forecast_support"] = 18 if forecast_margin >= 0 else 8 if forecast_margin >= -1 else -8
    # Exact buckets can also be too low: if substantial heating remains beyond
    # the target, buying that exact degree is a middle-step trap.
    components["middle_step_risk"] = -20 if forecast_margin is not None and forecast_margin > 3 else -8 if forecast_margin is not None and forecast_margin > 2 else 0
    # Far buckets need stronger evidence; this is a soft penalty, not a veto.
    components["distance_cost"] = -(degree_ahead - 1) * 6
    score = max(0, min(100, sum(components.values())))
    return {
        "degree_ahead": degree_ahead,
        "target_bucket": float(event["maximum"] + degree_ahead),
        "entry_at_utc": row.get("captured_at_utc"),
        "token_id": str(row.get("token_id") or ""),
        "event_url": row.get("event_url") or event.get("event_url"),
        "entry_fill": fill,
        "entry_best_ask": row.get("best_ask"),
        "entry_best_bid": row.get("best_bid"),
        "entry_book_hash": row.get("book_hash"),
        "bid_ask_ratio": round(ratio, 4),
        "score_components": components,
        "selector_score": score,
    }


def options_for_event(event: dict[str, Any], books: list[dict[str, Any]], stake: float) -> list[dict[str, Any]]:
    deadline = event["event_at"] + timedelta(minutes=ENTRY_WINDOW_MINUTES)
    first: dict[int, tuple[datetime, dict[str, Any], dict[str, Any]]] = {}
    for row in books:
        captured = parse_time(row.get("captured_at_utc"))
        if captured is None or captured < event["event_at"] or captured > deadline or row.get("fetch_status") != "ok":
            continue
        if str(row.get("icao") or "") != str(event.get("station") or "") or str(row.get("local_date") or "") != str(event.get("market_date") or ""):
            continue
        for degree_ahead in range(1, MAX_DEGREES_AHEAD + 1):
            if degree_ahead in first or not exact_target(row, event["maximum"] + degree_ahead):
                continue
            fill = arb.buy_fill(row, stake)
            price = fnum(fill.get("avg_price"))
            shares = fnum(fill.get("shares"))
            minimum = fnum(row.get("order_min_size")) or 5.0
            if fill.get("fully_filled") and price is not None and shares is not None and shares >= minimum and MIN_PRICE <= price <= MAX_PRICE:
                first[degree_ahead] = (captured, row, fill)
    return [score_option(event, row, fill, degree) for degree, (_, row, fill) in sorted(first.items())]


def mark_choice(choice: dict[str, Any], stake: float) -> None:
    shares = fnum((choice.get("entry_fill") or {}).get("shares")) or 0.0
    entry_fee = arb.taker_fee(shares, fnum((choice.get("entry_fill") or {}).get("avg_price")) or 0.0)
    cost = stake + entry_fee
    choice.update({
        "opened_at_utc": choice.get("entry_at_utc"),
        "candidate_key": choice.get("decision_key") or choice.get("token_id"),
        "entry_total_cash_usd": round(cost, 8),
        "latest_executable_pnl_usd": None,
        "max_executable_pnl_usd": None,
        "max_executable_pnl_at_utc": None,
        "status": "open",
    })


def event_slug(url: Any) -> str:
    return str(url or "").split("/event/")[-1].split("?")[0].strip("/")


def apply_forward_result(
    choice: dict[str, Any],
    books: list[dict[str, Any]],
    settlements: dict[str, Any],
) -> None:
    """Attach executable marks and resolved payout without changing entry choice."""
    token = str(choice.get("token_id") or "")
    opened = parse_time(choice.get("entry_at_utc"))
    shares = fnum((choice.get("entry_fill") or {}).get("shares"))
    cost = fnum(choice.get("entry_total_cash_usd"))
    if not token or opened is None or shares is None or cost is None:
        return
    for row in sorted(books, key=lambda item: parse_time(item.get("captured_at_utc")) or opened):
        captured = parse_time(row.get("captured_at_utc"))
        if str(row.get("token_id") or "") != token or captured is None or captured < opened:
            continue
        fill = arb.sell_fill(row, shares)
        if not fill.get("fully_filled"):
            continue
        price = fnum(fill.get("avg_price")) or 0.0
        pnl = float(fill["proceeds_usd"]) - arb.taker_fee(shares, price) - cost
        choice["latest_executable_pnl_usd"] = round(pnl, 6)
        if choice.get("max_executable_pnl_usd") is None or pnl > float(choice["max_executable_pnl_usd"]):
            choice["max_executable_pnl_usd"] = round(pnl, 6)
            choice["max_executable_pnl_at_utc"] = row.get("captured_at_utc")
            choice["max_executable_exit_fill"] = fill

    record = settlements.get(event_slug(choice.get("event_url")))
    payouts = record.get("token_settlements") if isinstance(record, dict) else None
    if not isinstance(payouts, dict) or record.get("resolution_status") != "resolved" or token not in payouts:
        return
    payout_per_share = fnum(payouts.get(token)) or 0.0
    pnl = shares * payout_per_share - cost
    choice.update({
        "status": "settled_win" if pnl > 0 else "settled_loss",
        "closed_at_utc": record.get("closed_time") or record.get("checked_at_utc"),
        "settlement_payout_per_share": payout_per_share,
        "realized_pnl_usd": round(pnl, 6),
        "settlement_evidence": "polymarket_resolved_token_outcome",
    })


def cohort_metrics(decisions: list[dict[str, Any]]) -> dict[str, Any]:
    result = metrics(decisions)
    settled = [row for row in decisions if str(row.get("status") or "").startswith("settled_")]
    result["settled_cases"] = len(settled)
    result["settlement_wins"] = sum(row.get("status") == "settled_win" for row in settled)
    result["settlement_losses"] = sum(row.get("status") == "settled_loss" for row in settled)
    return result


def executable_exit_at(
    position: dict[str, Any], books: list[dict[str, Any]], at: datetime,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """Return the latest fully executable sell available no later than ``at``."""
    token = str(position.get("token_id") or "")
    opened = parse_time(position.get("opened_at_utc"))
    shares = fnum((position.get("entry_fill") or {}).get("shares"))
    if not token or opened is None or shares is None:
        return None
    eligible: list[tuple[datetime, dict[str, Any]]] = []
    for row in books:
        captured = parse_time(row.get("captured_at_utc"))
        if str(row.get("token_id") or "") == token and captured is not None and opened <= captured <= at:
            eligible.append((captured, row))
    for _, row in sorted(eligible, key=lambda item: item[0], reverse=True):
        fill = arb.sell_fill(row, shares)
        if fill.get("fully_filled"):
            return row, fill
    return None


def simulate_confirmed_replacement(
    decisions: list[dict[str, Any]], books: list[dict[str, Any]],
    *, max_score_drop: int = 0,
) -> dict[str, Any]:
    """Compare first-entry hold with causal upgrades after a new WU maximum."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for source in decisions:
        opened = parse_time(source.get("opened_at_utc"))
        key = (str(source.get("station") or ""), str(source.get("date") or ""))
        if opened is not None and all(key):
            groups[key].append(source)

    hold_positions: list[dict[str, Any]] = []
    replacement_legs: list[dict[str, Any]] = []
    final_positions: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    replacements: list[dict[str, Any]] = []
    for key, group in groups.items():
        ordered = sorted(group, key=lambda row: parse_time(row.get("opened_at_utc")) or datetime.max.replace(tzinfo=timezone.utc))
        first = dict(ordered[0])
        first["shadow_decision"] = "hold_first_qualified"
        hold_positions.append(first)

        active = dict(ordered[0])
        active["shadow_decision"] = "replacement_initial_entry"
        replacement_legs.append(active)
        for source in ordered[1:]:
            candidate = dict(source)
            opened = parse_time(candidate.get("opened_at_utc"))
            score_delta = int(candidate.get("selector_score") or 0) - int(active.get("selector_score") or 0)
            physical_progression = (
                (fnum(candidate.get("observed_max_c")) or -999) > (fnum(active.get("observed_max_c")) or -999)
                and (fnum(candidate.get("target_bucket")) or -999) > (fnum(active.get("target_bucket")) or -999)
                and str(candidate.get("token_id") or "") != str(active.get("token_id") or "")
            )
            stronger = (
                physical_progression
                and int(candidate.get("selector_score") or 0) >= MIN_SELECTOR_SCORE
                and score_delta >= -max_score_drop
            )
            exit_pair = executable_exit_at(active, books, opened) if stronger and opened is not None else None
            if not stronger or exit_pair is None:
                if not physical_progression:
                    reason = "replacement_rejected_no_physical_progression"
                elif int(candidate.get("selector_score") or 0) < MIN_SELECTOR_SCORE:
                    reason = "replacement_rejected_below_minimum_score"
                elif score_delta < -max_score_drop:
                    reason = "replacement_rejected_score_drop_too_large"
                else:
                    reason = "replacement_rejected_no_executable_bid"
                candidate["shadow_decision"] = reason
                candidate["replacement_score_delta"] = score_delta
                candidate["blocked_by_candidate_key"] = active.get("candidate_key")
                rejected.append(candidate)
                continue

            exit_row, exit_fill = exit_pair
            shares = fnum((active.get("entry_fill") or {}).get("shares")) or 0.0
            exit_price = fnum(exit_fill.get("avg_price")) or 0.0
            cost = fnum(active.get("entry_total_cash_usd")) or 0.0
            realized = float(exit_fill["proceeds_usd"]) - arb.taker_fee(shares, exit_price) - cost
            active.update({
                "status": "replaced", "closed_at_utc": exit_row.get("captured_at_utc"),
                "realized_pnl_usd": round(realized, 6), "replacement_exit_fill": exit_fill,
                "replacement_exit_book_hash": exit_row.get("book_hash"),
                "replaced_by_candidate_key": candidate.get("candidate_key"),
            })
            candidate["shadow_decision"] = (
                "replacement_accepted_stronger_confirmation"
                if score_delta >= 0 else "replacement_accepted_physical_progression"
            )
            candidate["replacement_score_delta"] = score_delta
            candidate["replaces_candidate_key"] = active.get("candidate_key")
            replacement_legs.append(candidate)
            replacements.append({
                "station": key[0], "date": key[1],
                "from_candidate_key": active.get("candidate_key"),
                "to_candidate_key": candidate.get("candidate_key"),
                "closed_at_utc": active.get("closed_at_utc"),
                "old_position_realized_pnl_usd": active.get("realized_pnl_usd"),
                "new_entry_total_cash_usd": candidate.get("entry_total_cash_usd"),
                "score_delta": score_delta,
            })
            active = candidate
        final_positions.append(active)

    return {
        "policy": (
            "Одна позиция на город-день. Замена разрешена только после нового максимума WU, "
            f"если новая ступень выше, ее балл снижен не более чем на {max_score_drop} пунктов "
            "и старую можно полностью закрыть по реальному bid."
        ),
        "max_score_drop": max_score_drop,
        "independent_city_days": len(groups),
        "hold_first": {"positions": hold_positions, "metrics": cohort_metrics(hold_positions)},
        "replace_stronger": {
            "legs": replacement_legs, "metrics": cohort_metrics(replacement_legs),
            "final_positions": final_positions, "final_metrics": cohort_metrics(final_positions),
            "replacements": replacements, "replacement_count": len(replacements),
            "rejected_count": len(rejected), "rejected": rejected,
        },
    }


def replacement_policy_summary(report: dict[str, Any]) -> dict[str, Any]:
    replacement = report.get("replace_stronger") or {}
    final_positions = replacement.get("final_positions") or []
    replacements = replacement.get("replacements") or []
    return {
        "replacement_count": int(replacement.get("replacement_count") or 0),
        "rejected_count": int(replacement.get("rejected_count") or 0),
        "replacement_realized_pnl_usd": round(sum(
            float(row.get("old_position_realized_pnl_usd") or 0.0)
            for row in replacements
        ), 6),
        "final_position_count": len(final_positions),
        "final_exact_bucket_matches": sum(bool(row.get("observed_exact_bucket_match")) for row in final_positions),
        "path_metrics": replacement.get("metrics") or {},
        "final_metrics": replacement.get("final_metrics") or cohort_metrics(final_positions),
    }


def build_replacement_lifecycle_audit(
    decisions: list[dict[str, Any]],
    replacement_report: dict[str, Any],
    observed_final_maxima: dict[tuple[str, str], float],
    expected_stations: set[str] | None = None,
) -> dict[str, Any]:
    """Explain the complete entry -> replacement -> confirmation path per city-day."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in decisions:
        key = (str(row.get("station") or ""), str(row.get("date") or ""))
        if all(key):
            groups[key].append(row)

    replacements_by_key: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in (replacement_report.get("replace_stronger") or {}).get("replacements") or []:
        replacements_by_key[(str(row.get("station") or ""), str(row.get("date") or ""))].append(row)
    rejected_by_key: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in (replacement_report.get("replace_stronger") or {}).get("rejected") or []:
        rejected_by_key[(str(row.get("station") or ""), str(row.get("date") or ""))].append(row)

    cases: list[dict[str, Any]] = []
    issue_counts: dict[str, int] = defaultdict(int)
    audited_keys = set(groups) | set(observed_final_maxima)
    for key in sorted(audited_keys):
        rows = groups.get(key, [])
        final_max = observed_final_maxima.get(key)
        if not rows:
            issue_counts["early_entry_missing"] += 1
            cases.append({
                "station": key[0], "date": key[1], "city": None,
                "early_entry": None,
                "later_candidate_count": 0,
                "accepted_replacements": [],
                "rejected_replacements": [],
                "final_active_candidate_key": None,
                "final_active_target_bucket": None,
                "observed_final_max_c": final_max,
                "confirmation": "no_eligible_entry",
                "hold_eligible": False,
                "issues": ["early_entry_missing"],
            })
            continue
        ordered = sorted(rows, key=lambda row: parse_time(row.get("opened_at_utc")) or datetime.max.replace(tzinfo=timezone.utc))
        accepted = replacements_by_key.get(key, [])
        rejected = rejected_by_key.get(key, [])
        active_key = accepted[-1].get("to_candidate_key") if accepted else ordered[0].get("candidate_key")
        active = next((row for row in ordered if row.get("candidate_key") == active_key), ordered[0])
        final_target = fnum(active.get("target_bucket"))
        exact_match = final_max is not None and final_target is not None and final_max == final_target

        issues: list[str] = []
        if len(ordered) > 1 and not accepted:
            issues.append("later_candidates_but_no_replacement")
        if rejected:
            issues.append("replacement_candidates_rejected")
        if final_max is None:
            issues.append("final_maximum_missing")
        elif not exact_match:
            issues.append("final_active_bucket_lost")
        for issue in issues:
            issue_counts[issue] += 1

        cases.append({
            "station": key[0], "date": key[1], "city": ordered[0].get("city"),
            "early_entry": {
                "candidate_key": ordered[0].get("candidate_key"),
                "opened_at_utc": ordered[0].get("opened_at_utc"),
                "observed_max_c": ordered[0].get("observed_max_c"),
                "target_bucket": ordered[0].get("target_bucket"),
            },
            "later_candidate_count": max(0, len(ordered) - 1),
            "accepted_replacements": accepted,
            "rejected_replacements": [
                {
                    "candidate_key": row.get("candidate_key"),
                    "observed_max_c": row.get("observed_max_c"),
                    "target_bucket": row.get("target_bucket"),
                    "reason": row.get("shadow_decision"),
                }
                for row in rejected
            ],
            "final_active_candidate_key": active.get("candidate_key"),
            "final_active_target_bucket": final_target,
            "observed_final_max_c": final_max,
            "confirmation": "exact_final_bucket_confirmed" if exact_match else "not_confirmed",
            "hold_eligible": bool(exact_match),
            "issues": issues,
        })

    stations_audited = sorted({row["station"] for row in cases})
    expected = sorted({str(station).upper() for station in (expected_stations or set()) if station})
    stations_without_observations = sorted(set(expected) - set(stations_audited))
    helsinki = [row for row in cases if row["station"] == "EFHK"]
    return {
        "policy": (
            "Обязательный аудит каждого города: ранний вход -> причинная замена по исполнимому bid/ask -> "
            "сверка с финальным максимумом -> удержание только подтвержденной итоговой ступени."
        ),
        "audited_city_days": len(cases),
        "city_days_with_entry": len(groups),
        "city_days_without_entry": len(audited_keys - set(groups)),
        "expected_station_count": len(expected),
        "stations_audited_count": len(stations_audited),
        "stations_audited": stations_audited,
        "stations_without_observations": stations_without_observations,
        "coverage_complete": not stations_without_observations if expected else None,
        "issue_counts": dict(sorted(issue_counts.items())),
        "cases": cases,
        "helsinki_regression": {
            "required": True,
            "present": bool(helsinki),
            "cases": helsinki,
            "status": "checked" if helsinki else "missing_from_input_window",
        },
    }


def attach_analysis(
    report: dict[str, Any],
    forward_books: list[dict[str, Any]],
    settlements: dict[str, Any],
    observed_final_maxima: dict[tuple[str, str], float] | None = None,
    expected_stations: set[str] | None = None,
) -> None:
    observed_final_maxima = observed_final_maxima or {}
    for decision in report["decisions"]:
        final_max = observed_final_maxima.get((str(decision.get("station") or ""), str(decision.get("date") or "")))
        if final_max is not None:
            decision["observed_final_max_c"] = final_max
            decision["observed_exact_bucket_match"] = final_max == fnum(decision.get("target_bucket"))
            decision["observed_outcome_evidence"] = "final_maximum_in_wu_snapshot_journal"
        apply_forward_result(decision, forward_books, settlements)
    accepted, blocked = choose_one_active(report["decisions"])
    report["metrics"] = cohort_metrics(report["decisions"])
    report["degree_comparison"] = {
        f"plus_{degree}_c": cohort_metrics([
            row for row in report["decisions"] if int(row.get("degree_ahead") or 0) == degree
        ])
        for degree in (1, 2)
    }
    report["one_active_city"] = {
        "policy": "Одна активная позиция на станцию и рыночную дату; следующая разрешена только после закрытия предыдущей.",
        "accepted": accepted,
        "blocked_repeated": blocked,
        "accepted_metrics": cohort_metrics(accepted),
        "blocked_count": len(blocked),
    }
    report["hold_vs_replacement"] = simulate_confirmed_replacement(report["decisions"], forward_books)
    physical_progression = simulate_confirmed_replacement(
        report["decisions"], forward_books, max_score_drop=10,
    )
    strict_summary = replacement_policy_summary(report["hold_vs_replacement"])
    physical_summary = replacement_policy_summary(physical_progression)
    report["replacement_policy_comparison"] = {
        "paper_only": True,
        "question": (
            "Возвращает ли новый подтвержденный максимум полезные победы, если разрешить замену "
            "на более высокую ступень при снижении причинного балла не более чем на 10 пунктов?"
        ),
        "strict_score": strict_summary,
        "physical_progression": physical_summary,
        "extra_replacements": (
            physical_summary["replacement_count"] - strict_summary["replacement_count"]
        ),
        "physical_progression_report": physical_progression,
    }
    report["replacement_lifecycle_audit"] = build_replacement_lifecycle_audit(
        report["decisions"], report["hold_vs_replacement"], observed_final_maxima, expected_stations,
    )
    report["progress_to_50"] = {
        "target_independent_paper_trades": 50,
        "recorded_decisions": len(report["decisions"]),
        "independent_city_days": report["hold_vs_replacement"]["independent_city_days"],
        "remaining_independent_city_days": max(0, 50 - report["hold_vs_replacement"]["independent_city_days"]),
    }
    report["schema_version"] = "multi_degree_choice_shadow_v5"


def build(events: list[dict[str, Any]], books: list[dict[str, Any]], stake: float, generated: datetime) -> dict[str, Any]:
    qualified, screening = qualify_events(events, datetime(2026, 7, 10, tzinfo=timezone.utc))
    decisions: list[dict[str, Any]] = []
    for event in qualified:
        options = options_for_event(event, books, stake)
        if not options:
            continue
        selected = max(options, key=lambda option: (option["selector_score"], option["bid_ask_ratio"], -option["entry_best_ask"]))
        if selected["selector_score"] < MIN_SELECTOR_SCORE:
            continue
        decision = {
            "decision_key": f"{event['station']}|{event['market_date']}|{event['maximum']:g}",
            "station": event["station"], "city": event.get("city"), "date": event["market_date"],
            "wu_event_at_utc": event["event_at"].isoformat(), "observed_max_c": event["maximum"],
            "previous_max_c": event["previous_maximum"], "heating_step_minutes": event["heating_step_minutes"],
            "remaining_gain_at_event": event.get("remaining_gain_market"), "options": options,
            **selected,
        }
        mark_choice(decision, stake)
        decisions.append(decision)
    # One comparable choice per WU event; no orders and no interaction with the production arbiter.
    return {
        "schema_version": "multi_degree_choice_shadow_v1", "generated_at_utc": generated.isoformat(),
        "name_ru": "Выбор лучшей ступени +1…+4 после прогрева", "screening": screening,
        "decisions": decisions, "metrics": metrics(decisions),
        "paper_only": True, "telegram_permission": False, "order_permission": False, "live_permission": False,
        "policy": "На каждом новом максимуме WU сравниваются исполнимые exact YES +1…+4°C; выбирается одна ступень с баллом >=70 только по данным до входа.",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--stake-usd", type=float, default=STAKE_USD)
    parser.add_argument("--now")
    parser.add_argument("--history-start")
    parser.add_argument("--history-end")
    parser.add_argument("--stations", help="Comma-separated ICAO stations for targeted replay")
    parser.add_argument("--full-books", action="store_true")
    parser.add_argument("--output-name", default="multi_degree_choice_shadow.json")
    args = parser.parse_args()
    generated = parse_time(args.now) if args.now else now()
    if generated is None:
        raise SystemExit("invalid --now")
    if bool(args.history_start) != bool(args.history_end):
        raise SystemExit("--history-start and --history-end must be used together")
    if args.history_start:
        first = datetime.fromisoformat(args.history_start).date()
        last = datetime.fromisoformat(args.history_end).date()
        days = {(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)}
    else:
        # Prospective cycle only needs the current rolling window. Long historical
        # replay is a separate offline job and must not burden the live observer.
        days = {(generated - timedelta(days=i)).date().isoformat() for i in range(2)}
    events = load_selector_events([args.outputs / f"wu_fast_current_snapshots_{day}.jsonl" for day in sorted(days)])
    stations = {item.strip().upper() for item in (args.stations or "").split(",") if item.strip()}
    if stations:
        events = [event for event in events if str(event.get("station") or "").upper() in stations]
    qualified, _ = qualify_events(events, datetime(2026, 7, 10, tzinfo=timezone.utc))
    market_days = {str(e.get("market_date") or "") for e in qualified}
    books = load_relevant_books(
        [args.outputs / "temperature_ladder_books" / f"books_{day}.jsonl" for day in sorted(market_days)],
        qualified,
        None if args.full_books else 64 * 1024 * 1024,
    )
    report = build(events, books, args.stake_usd, generated)
    if args.history_start:
        tokens = {str(row.get("token_id") or "") for row in report["decisions"] if row.get("token_id")}
        forward_books = load_token_books(
            [args.outputs / "temperature_ladder_books" / f"books_{day}.jsonl" for day in sorted(market_days)],
            tokens,
        )
        final_maxima: dict[tuple[str, str], float] = {}
        for event in events:
            key = (str(event.get("station") or ""), str(event.get("market_date") or ""))
            maximum = fnum(event.get("maximum"))
            if maximum is not None:
                final_maxima[key] = max(final_maxima.get(key, maximum), maximum)
        city_plan = read_json(args.outputs / "herbie_active_city_plan.json")
        expected_stations = {
            str(station).upper()
            for station in (city_plan.get("stations") if isinstance(city_plan, dict) else []) or []
            if station
        }
        attach_analysis(
            report,
            forward_books,
            read_json(args.outputs / "pair_market_settlement_cache.json"),
            final_maxima,
            expected_stations,
        )
    atomic_json(args.outputs / args.output_name, report)
    print(json.dumps({"decisions": len(report["decisions"]), "metrics": report["metrics"]}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
