#!/usr/bin/env python3
"""Build an observer-only POST_PEAK_UPPER_NO timing/price report.

The source airport journal is causal and generation-versioned, but too large
to rescan on every refresh.  This analyzer tails complete JSONL records and
keeps only compact station/date/token milestones.  It never creates a paper
position, computes strategy PnL, changes a gate, or sends an order/message.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from collections import Counter
from datetime import datetime, timezone
from itertools import chain
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_JOURNAL_DIR = (
    ROOT / "outputs" / "airport_degree_transition_shadow_v1" / "journal"
)
DEFAULT_BOOTSTRAP_BOARD = (
    ROOT / "outputs" / "airport_degree_transition_shadow_v1" / "latest.json"
)
DEFAULT_OUTPUT_DIR = ROOT / "outputs" / "post_peak_upper_no_timing_price_v1"
DEFAULT_SETTLEMENT_CACHE = ROOT / "outputs" / "pair_market_settlement_cache.json"
MILESTONE_MINUTES = (0, 5, 10, 20, 30)
DEFAULT_MILESTONE_MAX_LAG_MINUTES = 10.0
MAX_QUOTE_AGE_SECONDS = 300.0
MAX_FUTURE_QUOTE_SECONDS = 10.0


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_time(value: Any) -> datetime | None:
    if value in {None, ""}:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result else None


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def load_token_settlements(path: Path) -> dict[str, dict[str, Any]]:
    payload = read_json(path)
    settlements: dict[str, dict[str, Any]] = {}
    for cached in payload.values():
        if not isinstance(cached, Mapping):
            continue
        if cached.get("resolution_status") == "resolved":
            closed_at = cached.get("closed_time") or cached.get("checked_at_utc")
            for token, value in (cached.get("token_settlements") or {}).items():
                payout = number(value)
                if payout in {0.0, 1.0}:
                    settlements[str(token)] = {
                        "payout": payout,
                        "settled_at_utc": str(closed_at) if closed_at else None,
                        "evidence": "polymarket_resolved_token_outcome",
                    }
        event = cached.get("event")
        if not isinstance(event, Mapping):
            continue
        for market in event.get("markets") or []:
            if not isinstance(market, Mapping):
                continue
            if not market.get("closed") or str(
                market.get("umaResolutionStatus") or ""
            ).lower() != "resolved":
                continue
            try:
                tokens = json.loads(str(market.get("clobTokenIds") or "[]"))
                prices = json.loads(str(market.get("outcomePrices") or "[]"))
            except json.JSONDecodeError:
                continue
            if len(tokens) != len(prices):
                continue
            closed_at = market.get("closedTime") or event.get("closedTime")
            for token, value in zip(tokens, prices):
                payout = number(value)
                if payout in {0.0, 1.0}:
                    settlements[str(token)] = {
                        "payout": payout,
                        "settled_at_utc": str(closed_at) if closed_at else None,
                        "evidence": "polymarket_resolved_token_outcome",
                    }
    return settlements


def quote_age_seconds(quote: Mapping[str, Any], decision_at: datetime) -> float | None:
    captured = parse_time(quote.get("captured_at_utc") or quote.get("received_at_utc"))
    if captured is None:
        return None
    return round((decision_at - captured).total_seconds(), 3)


def executable_exit(quote: Mapping[str, Any], shares: float | None) -> bool:
    if shares is None or shares <= 0.0:
        return False
    remaining = shares
    for level in quote.get("bids_top") or []:
        if not isinstance(level, Mapping):
            continue
        price = number(level.get("price"))
        size = number(level.get("size"))
        if price is None or price <= 0.0 or size is None or size <= 0.0:
            continue
        remaining -= size
        if remaining <= 1e-9:
            return True
    return False


def compact_observation(
    event: Mapping[str, Any], *, generation_id: str | None
) -> dict[str, Any] | None:
    icao = str(event.get("icao") or "").strip().upper()
    local_date = str(event.get("local_date") or "").strip()
    decision_at = parse_time(event.get("decision_at_utc") or event.get("captured_at_utc"))
    observations = event.get("strategy_observations") or {}
    observer = observations.get("POST_PEAK_UPPER_NO") or {}
    quote = (event.get("ladder_roles") or {}).get("higher_step_1_no") or {}
    token_id = str(quote.get("token_id") or "").strip()
    if not icao or not local_date or decision_at is None or not token_id:
        return None

    fill = quote.get("fill_1usd") or {}
    shares = number(fill.get("shares"))
    fill_price = number(fill.get("avg_price"))
    best_ask = number(quote.get("best_ask"))
    entry_price = fill_price if fill.get("fully_filled") is True else best_ask
    age_seconds = quote_age_seconds(quote, decision_at)
    quote_fresh = bool(
        age_seconds is not None
        and -MAX_FUTURE_QUOTE_SECONDS <= age_seconds <= MAX_QUOTE_AGE_SECONDS
    )
    entry_executable = bool(
        quote.get("present") is True
        and fill.get("fully_filled") is True
        and shares is not None
        and shares > 0.0
        and entry_price is not None
        and quote_fresh
    )
    reversible = entry_executable and executable_exit(quote, shares)
    timing = event.get("timing_evidence") or {}
    weather = event.get("weather") or {}
    interval = quote.get("bucket_interval_c") or {}
    candidate_low_c = number(interval.get("low"))
    running_max_c = number(
        weather.get("running_daily_max_c")
        if weather.get("running_daily_max_c") is not None
        else weather.get("operational_running_daily_max_c")
    )
    candidate = observer.get("candidate") or {}
    risk = (candidate.get("monetary_shadow_contract") or {}).get(
        "strategy_risk_diagnostics"
    ) or {}
    confirmed = bool(
        observer.get("status") == "OBSERVED"
        and timing.get("status") == "causal_available"
        and timing.get("phase") == "AFTER_EXPECTED_WINDOW"
        and timing.get("fifth_layer_verdict") == "COOLING_STARTED"
    )
    return {
        "capture_generation_id": generation_id or event.get("capture_generation_id"),
        "decision_at_utc": decision_at.isoformat(),
        "icao": icao,
        "city": event.get("city"),
        "local_date": local_date,
        "market_unit": event.get("market_unit"),
        "bucket_rule": event.get("bucket_rule"),
        "event_slug": event.get("event_slug"),
        "token_id": token_id,
        "bucket_label": quote.get("bucket_label"),
        "candidate_low_c": candidate_low_c,
        "observer_status": observer.get("status"),
        "observer_reasons": list(observer.get("reasons") or []),
        "confirmed_post_peak_cooling": confirmed,
        "timing_phase": timing.get("phase"),
        "timing_verdict": timing.get("fifth_layer_verdict"),
        "minutes_to_p90": number((timing.get("minutes_to_peak") or {}).get("p90")),
        "current_temp_c": number(weather.get("current_temp_c")),
        "running_daily_max_c": running_max_c,
        "source": weather.get("source"),
        "source_status": event.get("source_status") or weather.get("source_status"),
        "source_observed_at_utc": weather.get("source_observed_at_utc"),
        "official_final_c": number(weather.get("official_final_c")),
        "quote": {
            "status": quote.get("status"),
            "captured_at_utc": quote.get("captured_at_utc"),
            "age_seconds": age_seconds,
            "fresh": quote_fresh,
            "best_ask": best_ask,
            "best_bid": number(quote.get("best_bid")),
            "ask_depth_usd": number(quote.get("ask_depth_usd")),
            "bid_depth_usd": number(quote.get("bid_depth_usd")),
            "spread": number(quote.get("spread")),
            "fill_1usd_fully_filled": fill.get("fully_filled") is True,
            "fill_1usd_average_ask": fill_price,
            "fill_1usd_shares": shares,
            "entry_price": entry_price,
            "entry_executable": entry_executable,
            "real_exit_executable": reversible,
        },
        "risk": {
            "status": risk.get("status"),
            "reason": risk.get("reason"),
            "late_cross_probability_status": risk.get(
                "late_cross_probability_status"
            ),
            "decision_influence": False,
        },
        "decision_influence": False,
    }


def case_key(observation: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(observation.get("icao") or ""),
            str(observation.get("local_date") or ""),
            str(observation.get("token_id") or ""),
        ]
    )


def snapshot_rank(snapshot: Mapping[str, Any]) -> tuple[float, str]:
    quote = snapshot.get("quote") or {}
    price = number(quote.get("entry_price"))
    return (price if price is not None else float("inf"), str(snapshot.get("decision_at_utc") or ""))


def update_case(
    cases: dict[str, dict[str, Any]],
    observation: Mapping[str, Any],
    *,
    milestone_max_lag_minutes: float,
) -> None:
    key = case_key(observation)
    if not key.strip("|"):
        return
    case = cases.setdefault(
        key,
        {
            "case_id": key,
            "icao": observation.get("icao"),
            "city": observation.get("city"),
            "local_date": observation.get("local_date"),
            "market_unit": observation.get("market_unit"),
            "bucket_rule": observation.get("bucket_rule"),
            "event_slug": observation.get("event_slug"),
            "token_id": observation.get("token_id"),
            "bucket_label": observation.get("bucket_label"),
            "candidate_low_c": observation.get("candidate_low_c"),
            "first_seen": None,
            "last_seen": None,
            "last_pre_confirmation": None,
            "best_pre_confirmation_entry": None,
            "best_reversible_pre_confirmation_entry": None,
            "confirmation": None,
            "milestones": {},
            "max_running_daily_max_c_after_confirmation": None,
            "late_cross_observed_after_confirmation": False,
            "official_final_c": None,
            "settlement": None,
        },
    )
    snapshot = dict(observation)
    case["last_seen"] = snapshot
    if case.get("first_seen") is None:
        case["first_seen"] = snapshot
    if snapshot.get("official_final_c") is not None:
        case["official_final_c"] = snapshot.get("official_final_c")

    confirmation = case.get("confirmation")
    if confirmation is None and snapshot.get("confirmed_post_peak_cooling") is True:
        case["confirmation"] = snapshot
        case["milestones"]["0"] = snapshot
        confirmation = snapshot
    elif confirmation is None:
        case["last_pre_confirmation"] = snapshot
        quote = snapshot.get("quote") or {}
        if quote.get("entry_executable") is True:
            prior = case.get("best_pre_confirmation_entry")
            if prior is None or snapshot_rank(snapshot) < snapshot_rank(prior):
                case["best_pre_confirmation_entry"] = snapshot
        if quote.get("real_exit_executable") is True:
            prior = case.get("best_reversible_pre_confirmation_entry")
            if prior is None or snapshot_rank(snapshot) < snapshot_rank(prior):
                case["best_reversible_pre_confirmation_entry"] = snapshot
        return

    confirmed_at = parse_time((case.get("confirmation") or {}).get("decision_at_utc"))
    observed_at = parse_time(snapshot.get("decision_at_utc"))
    if confirmed_at is None or observed_at is None:
        return
    offset_minutes = (observed_at - confirmed_at).total_seconds() / 60.0
    if offset_minutes < -1e-6:
        return
    for target in MILESTONE_MINUTES:
        label = str(target)
        if label in case["milestones"]:
            continue
        if target <= offset_minutes <= target + milestone_max_lag_minutes:
            case["milestones"][label] = {
                **snapshot,
                "actual_minutes_after_confirmation": round(offset_minutes, 3),
            }
    running = number(snapshot.get("running_daily_max_c"))
    prior_max = number(case.get("max_running_daily_max_c_after_confirmation"))
    if running is not None and (prior_max is None or running > prior_max):
        case["max_running_daily_max_c_after_confirmation"] = running
    candidate_low = number(case.get("candidate_low_c"))
    if running is not None and candidate_low is not None and running >= candidate_low:
        case["late_cross_observed_after_confirmation"] = True


def price_outcome(case: Mapping[str, Any]) -> str:
    confirmation = case.get("confirmation") or {}
    before = case.get("best_pre_confirmation_entry") or {}
    if not confirmation:
        return "not_confirmed"
    if not before:
        return "no_executable_pre_confirmation_quote"
    before_price = number((before.get("quote") or {}).get("entry_price"))
    confirmation_quote = confirmation.get("quote") or {}
    confirmation_price = number(confirmation_quote.get("entry_price"))
    if confirmation_quote.get("entry_executable") is not True or confirmation_price is None:
        return "ask_disappeared_or_not_executable_at_confirmation"
    if before_price is None:
        return "pre_confirmation_price_missing"
    delta = confirmation_price - before_price
    if delta > 1e-9:
        return "repriced_up_before_safe_confirmation"
    if delta < -1e-9:
        return "repriced_down_at_confirmation"
    return "price_unchanged_at_confirmation"


def minutes_between(first: Mapping[str, Any] | None, second: Mapping[str, Any] | None) -> float | None:
    first_at = parse_time((first or {}).get("decision_at_utc"))
    second_at = parse_time((second or {}).get("decision_at_utc"))
    if first_at is None or second_at is None:
        return None
    return round((second_at - first_at).total_seconds() / 60.0, 3)


def report_case(
    case: Mapping[str, Any], settlements: Mapping[str, Mapping[str, Any]]
) -> dict[str, Any]:
    row = dict(case)
    settlement = settlements.get(str(case.get("token_id") or ""))
    if settlement:
        row["settlement"] = dict(settlement)
    row["price_outcome"] = price_outcome(row)
    row["confirmation_delay_from_first_seen_minutes"] = minutes_between(
        row.get("first_seen"), row.get("confirmation")
    )
    row["confirmation_delay_from_best_entry_minutes"] = minutes_between(
        row.get("best_pre_confirmation_entry"), row.get("confirmation")
    )
    pre_price = number(
        ((row.get("best_pre_confirmation_entry") or {}).get("quote") or {}).get(
            "entry_price"
        )
    )
    confirmed_price = number(
        ((row.get("confirmation") or {}).get("quote") or {}).get("entry_price")
    )
    row["best_pre_confirmation_entry_price"] = pre_price
    row["confirmation_entry_price"] = confirmed_price
    row["confirmation_price_change"] = (
        round(confirmed_price - pre_price, 6)
        if confirmed_price is not None and pre_price is not None
        else None
    )
    payout = number((row.get("settlement") or {}).get("payout"))
    row["settlement_outcome"] = (
        "NO_WIN" if payout == 1.0 else "NO_LOSS" if payout == 0.0 else "OPEN"
    )
    row["decision_influence"] = False
    return row


def summarize(rows: Sequence[Mapping[str, Any]], source_stats: Mapping[str, Any]) -> dict[str, Any]:
    confirmed = [row for row in rows if row.get("confirmation")]
    settled = [row for row in rows if row.get("settlement_outcome") != "OPEN"]
    station_counts = Counter(str(row.get("icao") or "") for row in confirmed)
    date_counts = Counter(str(row.get("local_date") or "") for row in confirmed)
    outcomes = Counter(str(row.get("price_outcome") or "") for row in rows)
    settlement_outcomes = Counter(str(row.get("settlement_outcome") or "") for row in rows)
    milestone_counts = {
        str(target): sum(
            str(target) in (row.get("milestones") or {}) for row in confirmed
        )
        for target in MILESTONE_MINUTES
    }
    delays = [
        number(row.get("confirmation_delay_from_best_entry_minutes"))
        for row in confirmed
    ]
    delay_values = [value for value in delays if value is not None]
    return {
        "cases": len(rows),
        "confirmed_cases": len(confirmed),
        "cases_with_executable_pre_confirmation_quote": sum(
            row.get("best_pre_confirmation_entry") is not None for row in rows
        ),
        "cases_with_reversible_pre_confirmation_quote": sum(
            row.get("best_reversible_pre_confirmation_entry") is not None
            for row in rows
        ),
        "late_cross_observed_after_confirmation": sum(
            row.get("late_cross_observed_after_confirmation") is True
            for row in confirmed
        ),
        "settled_cases": len(settled),
        "by_price_outcome": dict(outcomes.most_common()),
        "by_settlement_outcome": dict(settlement_outcomes.most_common()),
        "confirmed_by_station": dict(station_counts.most_common()),
        "confirmed_by_date": dict(date_counts.most_common()),
        "milestone_coverage": milestone_counts,
        "mean_confirmation_delay_from_best_entry_minutes": (
            round(sum(delay_values) / len(delay_values), 3) if delay_values else None
        ),
        "source": dict(source_stats),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# POST_PEAK_UPPER_NO Timing / Price v1",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **observer-only**. No positions, strategy PnL, promotion, Telegram, live, risk, or orders.",
        "",
        "## Summary",
        "",
        f"- Cases: **{summary.get('cases')}**",
        f"- Confirmed post-peak cooling: **{summary.get('confirmed_cases')}**",
        f"- Executable quote before confirmation: **{summary.get('cases_with_executable_pre_confirmation_quote')}**",
        f"- Reversible quote before confirmation: **{summary.get('cases_with_reversible_pre_confirmation_quote')}**",
        f"- Late cross observed after confirmation: **{summary.get('late_cross_observed_after_confirmation')}**",
        f"- Settled cases: **{summary.get('settled_cases')}**",
        f"- Price outcomes: `{summary.get('by_price_outcome')}`",
        f"- Settlement outcomes: `{summary.get('by_settlement_outcome')}`",
        f"- Milestone coverage: `{summary.get('milestone_coverage')}`",
        f"- Mean confirmation delay from best entry: `{summary.get('mean_confirmation_delay_from_best_entry_minutes')}` min",
        "",
        "## Cases",
        "",
        "| Station | Date | NO bucket | Confirmed | Best pre | At confirm | Delay min | Price outcome | Late cross | Settlement |",
        "|---|---|---:|---|---:|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"| `{row.get('icao')}` | {row.get('local_date')} | {row.get('bucket_label')} | "
            f"{bool(row.get('confirmation'))} | {row.get('best_pre_confirmation_entry_price')} | "
            f"{row.get('confirmation_entry_price')} | {row.get('confirmation_delay_from_best_entry_minutes')} | "
            f"{row.get('price_outcome')} | {row.get('late_cross_observed_after_confirmation')} | "
            f"{row.get('settlement_outcome')} |"
        )
    lines.extend(
        [
            "",
            "## Policy",
            "",
            "This report measures evidence decay only. It cannot authorize a paper or live entry and does not infer missing books, prices, source observations, or settlements.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def journal_paths(
    journal_dir: Path,
    explicit: Sequence[Path],
    *,
    lookback_files: int = 1,
) -> list[Path]:
    candidates = list(explicit) if explicit else list(
        journal_dir.glob("airport_degree_transition_*.jsonl")
    )
    paths = sorted({path.resolve() for path in candidates if path.is_file()})
    if not explicit and lookback_files > 0:
        paths = paths[-lookback_files:]
    return paths


def read_new_generations(
    paths: Sequence[Path], state: dict[str, Any]
) -> Iterable[tuple[Path, int, Mapping[str, Any]]]:
    offsets = state.setdefault("source_offsets", {})
    seen = state.setdefault("seen_generation_ids", {})
    for path in paths:
        key = str(path)
        prior = offsets.get(key) if isinstance(offsets.get(key), Mapping) else {}
        start = int(prior.get("offset") or 0)
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_size < start or (
            prior.get("inode") is not None and int(prior.get("inode")) != stat.st_ino
        ):
            start = 0
        consumed = start
        with path.open("rb") as stream:
            stream.seek(start)
            while True:
                line_start = stream.tell()
                line = stream.readline()
                if not line:
                    break
                if not line.endswith(b"\n"):
                    consumed = line_start
                    break
                consumed = stream.tell()
                try:
                    payload = json.loads(line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    state["invalid_complete_lines"] = int(
                        state.get("invalid_complete_lines") or 0
                    ) + 1
                    continue
                if not isinstance(payload, Mapping):
                    continue
                generation = str(payload.get("capture_generation_id") or "")
                if generation and generation in seen:
                    continue
                yield path, line_start, payload
                if generation:
                    seen[generation] = str(path)
        offsets[key] = {
            "offset": consumed,
            "size": stat.st_size,
            "inode": stat.st_ino,
            "mtime_ns": stat.st_mtime_ns,
        }


def build_report(
    *,
    paths: Sequence[Path],
    prior_state: Mapping[str, Any] | None = None,
    settlements: Mapping[str, Mapping[str, Any]] | None = None,
    extra_generations: Sequence[Mapping[str, Any]] = (),
    milestone_max_lag_minutes: float = DEFAULT_MILESTONE_MAX_LAG_MINUTES,
    generated_at_utc: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    state = dict(prior_state or {})
    if state.get("schema_version") not in {None, "post_peak_upper_no_timing_price_state_v1"}:
        raise ValueError("unsupported timing/price state schema")
    state.setdefault("schema_version", "post_peak_upper_no_timing_price_state_v1")
    state.setdefault("source_offsets", {})
    state.setdefault("seen_generation_ids", {})
    state.setdefault("cases", {})
    cases = state["cases"]
    generations_read = 0
    events_read = 0
    observations_retained = 0
    generation_stream: list[Mapping[str, Any]] = []
    for generation in extra_generations:
        generation_id = str(generation.get("capture_generation_id") or "")
        if generation_id and generation_id in state["seen_generation_ids"]:
            continue
        generation_stream.append(generation)
        if generation_id:
            state["seen_generation_ids"][generation_id] = "bootstrap_board"
    generations_bootstrapped = len(generation_stream)
    journal_stream = (
        generation for _path, _offset, generation in read_new_generations(paths, state)
    )
    for generation in chain(generation_stream, journal_stream):
        generations_read += 1
        generation_id = str(generation.get("capture_generation_id") or "") or None
        for event in generation.get("events") or []:
            if not isinstance(event, Mapping):
                continue
            events_read += 1
            observation = compact_observation(event, generation_id=generation_id)
            if observation is None:
                continue
            observations_retained += 1
            update_case(
                cases,
                observation,
                milestone_max_lag_minutes=milestone_max_lag_minutes,
            )
    settlement_map = settlements or {}
    rows = [report_case(case, settlement_map) for case in cases.values()]
    rows.sort(
        key=lambda row: (
            0 if row.get("confirmation") else 1,
            str(row.get("local_date") or ""),
            str(row.get("icao") or ""),
            str(row.get("bucket_label") or ""),
        )
    )
    generated = generated_at_utc or now_utc()
    source_stats = {
        "journal_files": len(paths),
        "generations_read_this_run": generations_read,
        "generations_bootstrapped_this_run": generations_bootstrapped,
        "events_read_this_run": events_read,
        "observations_retained_this_run": observations_retained,
        "generations_seen_total": len(state.get("seen_generation_ids") or {}),
        "invalid_complete_lines_total": int(state.get("invalid_complete_lines") or 0),
    }
    payload = {
        "schema_version": "post_peak_upper_no_timing_price_report_v1",
        "generated_at_utc": generated,
        "mode": "observer_only",
        "decision_influence": False,
        "summary": summarize(rows, source_stats),
        "rows": rows,
        "policy": {
            "positions_created": 0,
            "strategy_pnl_computed": False,
            "paper_entry_allowed": False,
            "promotion_allowed": False,
            "telegram_sent": False,
            "orders_sent": False,
            "live_changed": False,
            "risk_changed": False,
            "missing_evidence_inferred": False,
        },
        "source_paths": {
            "journals": [str(path) for path in paths],
        },
    }
    state.update(
        {
            "updated_at_utc": generated,
            "milestone_minutes": list(MILESTONE_MINUTES),
            "milestone_max_lag_minutes": milestone_max_lag_minutes,
            "safety": dict(payload["policy"]),
        }
    )
    return payload, state


def run(
    *,
    journal_dir: Path = DEFAULT_JOURNAL_DIR,
    journals: Sequence[Path] = (),
    state_path: Path = DEFAULT_OUTPUT_DIR / "state.json",
    output_json: Path = DEFAULT_OUTPUT_DIR / "latest.json",
    output_md: Path = DEFAULT_OUTPUT_DIR / "latest.md",
    settlement_cache: Path = DEFAULT_SETTLEMENT_CACHE,
    bootstrap_board: Path | None = DEFAULT_BOOTSTRAP_BOARD,
    milestone_max_lag_minutes: float = DEFAULT_MILESTONE_MAX_LAG_MINUTES,
    journal_lookback_files: int = 1,
    start_at_end_if_new: bool = False,
) -> dict[str, Any]:
    paths = journal_paths(
        journal_dir,
        journals,
        lookback_files=max(0, journal_lookback_files),
    )
    prior_state = read_json(state_path)
    if start_at_end_if_new and not prior_state:
        prior_state = {
            "schema_version": "post_peak_upper_no_timing_price_state_v1",
            "source_offsets": {},
            "seen_generation_ids": {},
            "cases": {},
        }
        for path in paths:
            stat = path.stat()
            prior_state["source_offsets"][str(path)] = {
                "offset": stat.st_size,
                "size": stat.st_size,
                "inode": stat.st_ino,
                "mtime_ns": stat.st_mtime_ns,
                "initialized_at_end": True,
            }
    bootstrap = read_json(bootstrap_board) if bootstrap_board is not None else {}
    payload, state = build_report(
        paths=paths,
        prior_state=prior_state,
        settlements=load_token_settlements(settlement_cache),
        extra_generations=[bootstrap] if bootstrap.get("events") else [],
        milestone_max_lag_minutes=milestone_max_lag_minutes,
    )
    payload["source_paths"]["settlement_cache"] = str(settlement_cache)
    payload["source_paths"]["bootstrap_board"] = (
        str(bootstrap_board) if bootstrap_board is not None else None
    )
    atomic_json(state_path, state)
    atomic_json(output_json, payload)
    atomic_text(output_md, render_markdown(payload))
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build observer-only POST_PEAK_UPPER_NO timing/price evidence."
    )
    parser.add_argument("--journal-dir", type=Path, default=DEFAULT_JOURNAL_DIR)
    parser.add_argument("--journal", type=Path, action="append", default=[])
    parser.add_argument("--state", type=Path, default=DEFAULT_OUTPUT_DIR / "state.json")
    parser.add_argument("--output-json", type=Path, default=DEFAULT_OUTPUT_DIR / "latest.json")
    parser.add_argument("--output-md", type=Path, default=DEFAULT_OUTPUT_DIR / "latest.md")
    parser.add_argument("--settlement-cache", type=Path, default=DEFAULT_SETTLEMENT_CACHE)
    parser.add_argument("--bootstrap-board", type=Path, default=DEFAULT_BOOTSTRAP_BOARD)
    parser.add_argument(
        "--start-at-end-if-new",
        action="store_true",
        help="On first forward run, skip historical journal bytes and seed from --bootstrap-board.",
    )
    parser.add_argument(
        "--journal-lookback-files",
        type=int,
        default=1,
        help="Newest daily journal files to tail when --journal is not supplied; 0 means all.",
    )
    parser.add_argument(
        "--milestone-max-lag-minutes",
        type=float,
        default=DEFAULT_MILESTONE_MAX_LAG_MINUTES,
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    payload = run(
        journal_dir=args.journal_dir,
        journals=args.journal,
        state_path=args.state,
        output_json=args.output_json,
        output_md=args.output_md,
        settlement_cache=args.settlement_cache,
        bootstrap_board=args.bootstrap_board,
        milestone_max_lag_minutes=max(0.0, args.milestone_max_lag_minutes),
        journal_lookback_files=max(0, args.journal_lookback_files),
        start_at_end_if_new=args.start_at_end_if_new,
    )
    summary = payload["summary"]
    print(
        "post_peak_upper_no_timing_price_v1 "
        f"cases={summary['cases']} confirmed={summary['confirmed_cases']} "
        f"pre_executable={summary['cases_with_executable_pre_confirmation_quote']} "
        f"settled={summary['settled_cases']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
