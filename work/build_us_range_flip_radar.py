#!/usr/bin/env python3
"""Detect US false-leader NO rotations in two-degree Fahrenheit markets.

The radar is deliberately isolated from Telegram and live execution. It only
opens a paper position after a range has traded as the leader and then weakened.
That prevents the generic NO logic from fading a newly confirmed winner.
"""
from __future__ import annotations

import argparse
import json
import os
import re
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"
US_STATIONS = {"KATL", "KAUS", "KBKF", "KDAL", "KHOU", "KORD", "KLAX", "KLGA", "KMIA", "KSEA", "KSFO"}
MIN_PRIOR_LEADER_BID = 0.75
MIN_CURRENT_LEADER_BID = 0.65
MAX_CURRENT_LEADER_BID = 0.95
MIN_ROTATION_DROP = 0.04
STRONG_ROTATION_DROP = 0.10
MAX_NO_ENTRY = 0.35
MAX_PAIR_AGE_SECONDS = 180
MAX_MODEL_CYCLE_AGE_HOURS = 18.0
MAX_RANGE_PROBABILITY = 0.25
LOOKBACK = timedelta(minutes=45)
TP_LEVELS = (0.25, 0.50, 1.00)
OPERATIONAL_TAIL_BYTES = 64 * 1024 * 1024


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def read_jsonl(paths: Iterable[Path], max_bytes: int | None = None) -> Iterable[dict[str, Any]]:
    seen: set[tuple[str, str, str]] = set()
    for path in paths:
        if not path.exists():
            continue
        with path.open(encoding="utf-8", errors="replace") as handle:
            if max_bytes and path.stat().st_size > max_bytes:
                handle.seek(path.stat().st_size - max_bytes)
                handle.readline()
            for line in handle:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                key = (str(row.get("token_id")), str(row.get("captured_at_utc")), str(row.get("book_hash")))
                if key in seen:
                    continue
                seen.add(key)
                yield row


def range_f(row: dict[str, Any]) -> tuple[float, float] | None:
    if str(row.get("market_unit") or "").upper() != "F":
        return None
    label = str(row.get("bucket_label") or "").strip()
    if label.startswith(("<", ">", "≤", "≥")):
        return None
    low = fnum(label)
    if low is None:
        return None
    slug = str(row.get("market_slug") or "").lower()
    match = re.search(r"-(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)f(?:-|$)", slug)
    return (float(match.group(1)), float(match.group(2))) if match else (low, low + 1.0)


def fill_price(row: dict[str, Any]) -> float | None:
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    return fnum(fill.get("avg_price")) if fill.get("fully_filled") else None


def shares_for_dollar(row: dict[str, Any]) -> float | None:
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    return fnum(fill.get("shares")) if fill.get("fully_filled") else None


def executable_exit(row: dict[str, Any], shares: float) -> dict[str, Any]:
    levels = []
    for item in row.get("bids_top") if isinstance(row.get("bids_top"), list) else []:
        if not isinstance(item, dict):
            continue
        price, size = fnum(item.get("price")), fnum(item.get("size"))
        if price is not None and size is not None and price > 0 and size > 0:
            levels.append((price, size))
    levels.sort(reverse=True)
    remaining, proceeds = shares, 0.0
    for price, size in levels:
        used = min(remaining, size)
        proceeds += used * price
        remaining -= used
        if remaining <= 1e-9:
            break
    return {"fully_filled": remaining <= 1e-9, "proceeds_usd": round(proceeds, 8)}


def model_evidence(row: dict[str, Any], at: datetime) -> dict[str, Any]:
    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    votes: dict[str, str] = {}
    ages: dict[str, float | None] = {}
    for name in ("herbie", "ifs", "aifs"):
        item = features.get(name) if isinstance(features.get(name), dict) else {}
        cycle = parse_time(item.get("cycle_utc"))
        age = (at - cycle).total_seconds() / 3600.0 if cycle else None
        relation = str(item.get("relation") or "missing")
        if age is None and relation not in {"missing", "cycle_missing"}:
            relation = "cycle_missing"
        elif age is not None and (age < -1 or age > MAX_MODEL_CYCLE_AGE_HOURS):
            relation = "stale"
        votes[name] = relation
        ages[name] = None if age is None else round(age, 3)
    probability = fnum((features.get("exact_bucket_probability") or {}).get("probability"))
    return {
        "votes": votes,
        "cycle_age_hours": ages,
        "support_count": sum(value == "supports" for value in votes.values()),
        "against_count": sum(value == "against" for value in votes.values()),
        "range_probability": probability,
    }


def weather_evidence(row: dict[str, Any]) -> dict[str, Any]:
    fact = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    official = fact.get("us_official_sources") if isinstance(fact.get("us_official_sources"), dict) else {}
    shadow_guidance = fact.get("us_model_guidance_shadow") if isinstance(fact.get("us_model_guidance_shadow"), dict) else {}
    age = fnum(fact.get("observation_age_minutes"))
    if official.get("verification_ready"):
        grade = "A"
    elif official.get("observation_ready") and str(official.get("source_grade")) in {"A", "B"}:
        grade = "B"
    elif fact.get("date_aligned") and age is not None and age <= 10:
        grade = "A"
    elif fact.get("date_aligned") and age is not None and age <= 30:
        grade = "B"
    elif fact.get("date_aligned") and age is not None and age <= 90:
        grade = "C"
    else:
        grade = "D"
    return {
        "grade": grade,
        "observation_utc": fact.get("observation_utc"),
        "observation_age_minutes": age,
        "current_temp_c": fnum(fact.get("current_temp_c")),
        "observed_max_c": fnum(fact.get("observed_max_c")),
        "source_quality_grade": fact.get("source_quality_grade"),
        "source_consistency_score": fnum(fact.get("source_consistency_score")),
        "stale_flags": fact.get("stale_flags") if isinstance(fact.get("stale_flags"), list) else [],
        "official_source_grade": official.get("source_grade"),
        "official_observation_ready": bool(official.get("observation_ready")),
        "official_verification_ready": bool(official.get("verification_ready")),
        "shadow_model_guidance": shadow_guidance,
        "shadow_model_guidance_influenced_decision": False,
    }


def build(
    rows: Iterable[dict[str, Any]],
    date: str,
    seed_signals: Iterable[dict[str, Any]] = (),
    seed_blocked: Iterable[dict[str, Any]] = (),
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    source = sorted(
        (
            row for row in rows
            if str(row.get("local_date")) == date
            and str(row.get("icao") or "").upper() in US_STATIONS
            and range_f(row) is not None
            and row.get("fetch_status") == "ok"
            and parse_time(row.get("captured_at_utc"))
        ),
        key=lambda row: str(row.get("captured_at_utc")),
    )
    latest: dict[tuple[str, str, str], dict[str, Any]] = {}
    history: dict[tuple[str, str], deque[tuple[datetime, float]]] = defaultdict(deque)
    signals: dict[tuple[str, str], dict[str, Any]] = {
        (str(row.get("station")), str(row.get("bucket"))): row
        for row in seed_signals
        if str(row.get("date")) == date and row.get("station") and row.get("bucket")
    }
    blocked: dict[tuple[str, str], dict[str, Any]] = {
        (str(row.get("station")), str(row.get("bucket"))): row
        for row in seed_blocked
        if str(row.get("date")) == date and row.get("station") and row.get("bucket")
    }
    confirmed_takeover_winners: set[tuple[str, str]] = set()

    batches: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in source:
        batches[str(row.get("captured_at_utc"))].append(row)

    for raw_at in sorted(batches):
        at = parse_time(raw_at)
        if not at:
            continue
        affected: set[str] = set()
        for row in batches[raw_at]:
            station = str(row.get("icao") or "").upper()
            bucket = str(row.get("bucket_label"))
            side = str(row.get("side") or "").upper()
            latest[(station, bucket, side)] = row
            affected.add(station)
            if side == "YES":
                bid = fnum(row.get("best_bid"))
                if bid is not None:
                    q = history[(station, bucket)]
                    q.append((at, bid))
                    while q and at - q[0][0] > LOOKBACK:
                        q.popleft()

        for station in affected:
            yes_rows = [row for (st, _, side), row in latest.items() if st == station and side == "YES" and range_f(row)]
            if not yes_rows:
                continue
            leader = max(yes_rows, key=lambda row: fnum(row.get("best_bid")) or -1)
            bucket = str(leader.get("bucket_label"))
            leader_bid = fnum(leader.get("best_bid"))
            no_row = latest.get((station, bucket, "NO"))
            if leader_bid is None or not no_row:
                continue
            yes_time, no_time = parse_time(leader.get("captured_at_utc")), parse_time(no_row.get("captured_at_utc"))
            if not yes_time or not no_time or abs((yes_time - no_time).total_seconds()) > MAX_PAIR_AGE_SECONDS:
                continue
            q = history[(station, bucket)]
            peak = max((bid for _, bid in q), default=leader_bid)
            prior_floor = min((bid for moment, bid in q if moment < at), default=leader_bid)
            drop = round(peak - leader_bid, 6)
            entry = fill_price(no_row)
            model = model_evidence(no_row, at)
            probability_ok = model["range_probability"] is None or model["range_probability"] <= MAX_RANGE_PROBABILITY
            model_backed = model["support_count"] >= 2 and probability_ok

            block_key = (station, bucket)
            if leader_bid >= 0.95 and leader_bid - prior_floor >= 0.35:
                confirmed_takeover_winners.add(block_key)
            if leader_bid >= MAX_CURRENT_LEADER_BID and drop < MIN_ROTATION_DROP and entry is not None and entry <= 0.10 and model["support_count"] >= 2:
                blocked.setdefault(block_key, {
                    "station": station, "city": leader.get("city"), "date": date, "bucket": bucket,
                    "first_seen_utc": raw_at, "reason": "new_winner_no_after_takeover",
                    "yes_bid": leader_bid, "no_fill_1usd": entry, "model_evidence": model,
                })

            signal_key = (station, bucket)
            if signal_key not in signals:
                qualifies = (
                    peak >= MIN_PRIOR_LEADER_BID
                    and MIN_CURRENT_LEADER_BID <= leader_bid <= MAX_CURRENT_LEADER_BID
                    and drop >= MIN_ROTATION_DROP
                    and entry is not None and entry <= MAX_NO_ENTRY
                    and shares_for_dollar(no_row) is not None
                    and (model_backed or drop >= STRONG_ROTATION_DROP)
                    and signal_key not in confirmed_takeover_winners
                )
                if qualifies:
                    interval = range_f(leader)
                    weather = weather_evidence(no_row)
                    source_verified = weather["grade"] in {"A", "B"} and not weather["stale_flags"]
                    permission = "SHADOW_ENTRY" if model_backed and source_verified else "WATCH_ONLY"
                    if model_backed and source_verified:
                        mode = "model_backed_false_leader_rotation"
                    elif model_backed:
                        mode = "model_backed_source_unverified_watch"
                    else:
                        mode = "strong_market_rotation_watch"
                    signals[signal_key] = {
                        "schema_version": "us_false_leader_no_v1",
                        "signal_key": "|".join((station, date, bucket, "NO")),
                        "opened_at_utc": raw_at,
                        "station": station,
                        "city": leader.get("city"),
                        "date": date,
                        "side": "NO",
                        "bucket": bucket,
                        "range_f": {"low": interval[0], "high": interval[1]},
                        "prior_yes_peak_bid": peak,
                        "entry_yes_bid": leader_bid,
                        "leader_drop": drop,
                        "entry_fill_1usd": entry,
                        "entry_shares": shares_for_dollar(no_row),
                        "entry_no_bid": fnum(no_row.get("best_bid")),
                        "token_id": no_row.get("token_id"),
                        "event_url": no_row.get("event_url"),
                        "mode": mode,
                        "shadow_permission": permission,
                        "model_evidence": model,
                        "weather_evidence": weather,
                        "status": "open",
                        "latest_bid": fnum(no_row.get("best_bid")),
                        "max_bid": fnum(no_row.get("best_bid")),
                        "latest_executable_pnl_usd": None,
                        "max_executable_pnl_usd": None,
                        "tp_hits": [],
                        "safety": {"shadow_only": True, "paper_only": True, "telegram_sent": False, "real_order_sent": False},
                    }

            signal = signals.get(signal_key)
            if signal and raw_at >= str(signal.get("opened_at_utc")):
                bid = fnum(no_row.get("best_bid"))
                if bid is not None:
                    signal["latest_bid"] = bid
                    signal["max_bid"] = max(fnum(signal.get("max_bid")) or 0, bid)
                shares = fnum(signal.get("entry_shares"))
                if shares:
                    exit_result = executable_exit(no_row, shares)
                    if exit_result["fully_filled"]:
                        pnl = round(exit_result["proceeds_usd"] - 1.0, 6)
                        signal["latest_executable_pnl_usd"] = pnl
                        previous = fnum(signal.get("max_executable_pnl_usd"))
                        signal["max_executable_pnl_usd"] = pnl if previous is None else max(previous, pnl)
                        for level in TP_LEVELS:
                            label = f"tp_{int(level * 100)}"
                            if pnl >= level and label not in signal["tp_hits"]:
                                signal["tp_hits"].append(label)
                                signal["status"] = "tp_hit"

    # Mark every opened position from its token stream even after its YES side
    # disappears from the book at resolution.
    by_token = defaultdict(list)
    for row in source:
        by_token[str(row.get("token_id"))].append(row)
    for signal in signals.values():
        shares = fnum(signal.get("entry_shares"))
        for row in by_token.get(str(signal.get("token_id")), []):
            if str(row.get("captured_at_utc")) < str(signal.get("opened_at_utc")):
                continue
            bid = fnum(row.get("best_bid"))
            if bid is not None:
                signal["latest_bid"] = bid
                signal["max_bid"] = max(fnum(signal.get("max_bid")) or 0, bid)
            if not shares:
                continue
            exit_result = executable_exit(row, shares)
            if exit_result["fully_filled"]:
                pnl = round(exit_result["proceeds_usd"] - 1.0, 6)
                signal["latest_executable_pnl_usd"] = pnl
                previous = fnum(signal.get("max_executable_pnl_usd"))
                signal["max_executable_pnl_usd"] = pnl if previous is None else max(previous, pnl)
                for level in TP_LEVELS:
                    label = f"tp_{int(level * 100)}"
                    if pnl >= level and label not in signal["tp_hits"]:
                        signal["tp_hits"].append(label)
                        signal["status"] = "tp_hit"

    result = sorted(signals.values(), key=lambda row: str(row.get("opened_at_utc")))
    blocked_rows = sorted(blocked.values(), key=lambda row: str(row.get("first_seen_utc")))
    shadow = [row for row in result if row.get("shadow_permission") == "SHADOW_ENTRY"]
    summary = {
        "schema_version": "us_false_leader_no_summary_v1",
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "date": date,
        "signals": len(result),
        "shadow_entries": len(shadow),
        "watch_only": len(result) - len(shadow),
        "tp_25_hits": sum("tp_25" in row.get("tp_hits", []) for row in result),
        "latest_marked_pnl_usd": round(sum(fnum(row.get("latest_executable_pnl_usd")) or 0 for row in shadow), 6),
        "blocked_post_flip_no": len(blocked_rows),
        "stations": sorted({str(row.get("station")) for row in result}),
        "policy": "shadow/paper only; direct NO of weakening US range leader; no Telegram; no live orders",
    }
    return result, blocked_rows, summary


def atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def write_outputs(out: Path, date: str, rows: list[dict[str, Any]], blocked: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    atomic(out / f"us_false_leader_no_radar_{date}.json", {"summary": summary, "rows": rows, "blocked": blocked})
    lines = [
        "# US False Leader NO Radar", "",
        f"- signals: `{summary['signals']}`", f"- shadow entries: `{summary['shadow_entries']}`",
        f"- watch only: `{summary['watch_only']}`", f"- TP25 hits: `{summary['tp_25_hits']}`",
        f"- blocked post-flip NO: `{summary['blocked_post_flip_no']}`", "",
        "| Time UTC | City | Range | Mode | YES peak -> entry | NO fill | TP | Max PnL/$1 |", "|---|---|---:|---|---:|---:|---|---:|",
    ]
    for row in rows:
        lines.append(f"| {row['opened_at_utc']} | {row['city']} | {row['bucket']} | `{row['mode']}` | {row['prior_yes_peak_bid']} -> {row['entry_yes_bid']} | {row['entry_fill_1usd']} | {','.join(row['tp_hits'])} | {row['max_executable_pnl_usd']} |")
    (out / f"us_false_leader_no_radar_{date}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--outputs", type=Path, default=OUTPUTS)
    parser.add_argument("--broad-only", action="store_true")
    args = parser.parse_args()
    day = datetime.fromisoformat(args.date).date()
    paths = []
    broad = args.outputs / "temperature_ladder_books"
    focused = args.outputs / "us_temperature_ladder_books"
    for capture_date in (day, day + timedelta(days=1)):
        focused_path = focused / f"books_{capture_date.isoformat()}.jsonl"
        broad_path = broad / f"books_{capture_date.isoformat()}.jsonl"
        paths.append(broad_path if args.broad_only or not focused_path.exists() else focused_path)
    prior_path = args.outputs / f"us_false_leader_no_radar_{args.date}.json"
    try:
        prior = json.loads(prior_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        prior = {}
    rows, blocked, summary = build(
        read_jsonl(paths, OPERATIONAL_TAIL_BYTES),
        args.date,
        prior.get("rows") or [],
        prior.get("blocked") or [],
    )
    write_outputs(args.outputs, args.date, rows, blocked, summary)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
