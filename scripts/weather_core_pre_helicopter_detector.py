#!/usr/bin/env python3
"""Detect early weather-core bucket lift before a full helicopter move.

This is the forward-looking bridge between the weather core and the helicopter
evidence chain. It looks for buckets that still trade low, but already have:
weather-core support, fresh quotes, sane local bucket ladder shape, and early
price lift. It is strictly read-only: no orders, no live flags, no risk changes.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
QUOTE_HISTORY_DIR = data_file("polymarket_quote_history")
QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.json")
SUPER_MODEL_JSON = ANALYSIS_DIR / "polymeteo_super_model_edge_audit.json"
BUCKET_V2_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_v2_quote_path_audit.json"
PROMOTION_GATE_JSON = ANALYSIS_DIR / "weather_core_helicopter_promotion_gate.json"
CITY_PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
WATCH_EVIDENCE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.csv"

ALLOWED_SOURCE_GRADES = {"A", "B"}
WATCH_SOURCE_GRADES = {"C"}
MIN_PRICE = 0.01
MAX_REHEARSAL_PRICE = 0.25
MAX_WATCH_PRICE = 0.35
AFTER_FACT_PRICE = 0.80
WINNER_NEIGHBOR_AFTER_FACT_PRICE = 0.80
MAX_QUOTE_AGE_MINUTES = 15.0
RECENT_LOOKBACK_MINUTES = 180.0
MIN_RECENT_MOVE = 0.015
MIN_SCORE_FOR_REHEARSAL = 75
MIN_SCORE_FOR_WATCH = 50


def now_dt() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def now_utc() -> str:
    return now_dt().isoformat()


def parse_dt(value: Any) -> datetime | None:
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


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def candidate_key(row: Mapping[str, Any]) -> tuple[str, str, str, float]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("local_date") or ""),
        str(row.get("side") or "").upper(),
        round(safe_float(row.get("bucket_c"), 0.0) or 0.0, 6),
    )


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def normalize_super_model_candidates(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    allowed_verdicts = {
        "weather_core_watch_candidate",
        "super_shadow_candidate",
        "live_gate_candidate",
        "shadow_source_repair",
    }
    for row in rows(payload):
        verdict = str(row.get("super_model_verdict") or "")
        if verdict not in allowed_verdicts:
            continue
        side = str(row.get("side") or "").upper()
        bucket = safe_float(row.get("bucket_c"))
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if not icao or not local_date or side not in {"YES", "NO"} or bucket is None:
            continue
        out.append(
            {
                "source_report": "polymeteo_super_model_edge_audit",
                "weather_core_source": verdict,
                "weather_core_supported": True,
                "icao": icao,
                "city": row.get("city"),
                "local_date": local_date,
                "strategy": row.get("strategy"),
                "side": side,
                "bucket_c": bucket,
                "source_grade": row.get("source_grade"),
                "model_probability": safe_float(row.get("model_probability")),
                "edge": safe_float(row.get("edge")),
                "market_price": safe_float(row.get("market_price")),
                "event_url": row.get("event_url"),
            }
        )
    return out


def normalize_bucket_v2_candidates(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        if row.get("permission") != "v2_soft_pre_signal":
            continue
        bucket = safe_float(row.get("bucket_c"))
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if not icao or not local_date or bucket is None:
            continue
        out.append(
            {
                "source_report": "thermal_core_bucket_flip_v2_quote_path_audit",
                "weather_core_source": "v2_soft_pre_signal",
                "weather_core_supported": True,
                "icao": icao,
                "city": row.get("city"),
                "local_date": local_date,
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "bucket_c": bucket,
                "source_grade": row.get("source_grade"),
                "model_probability": None,
                "edge": None,
                "market_price": safe_float(row.get("latest_price") or row.get("entry_price")),
                "event_url": row.get("event_url"),
            }
        )
    return out


def normalize_watch_evidence_candidates(payload: Mapping[str, Any], *, generated_at: datetime) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    cutoff = generated_at - timedelta(minutes=RECENT_LOOKBACK_MINUTES)
    for row in rows(payload):
        outcome = str(row.get("outcome") or "")
        if outcome not in {"pending_quote_path", "developing_or_partial", "helicopter"}:
            continue
        created_at = parse_dt(row.get("created_at_utc"))
        if created_at is None or created_at < cutoff or created_at > generated_at + timedelta(minutes=5):
            continue
        bucket = safe_float(row.get("bucket_c"))
        entry_price = safe_float(row.get("entry_price_used"), safe_float(row.get("entry_price")))
        max_price = safe_float(row.get("max_future_price"))
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        side = str(row.get("side") or "").upper()
        if not icao or not local_date or side not in {"YES", "NO"} or bucket is None or entry_price is None:
            continue
        if entry_price > MAX_WATCH_PRICE:
            continue
        out.append(
            {
                "source_report": "weather_core_watch_evidence_queue",
                "weather_core_source": f"watch_evidence_queue:{outcome}",
                "weather_core_supported": True,
                "icao": icao,
                "city": row.get("city"),
                "local_date": local_date,
                "strategy": row.get("strategy"),
                "side": side,
                "bucket_c": bucket,
                "source_grade": row.get("source_grade"),
                "model_probability": safe_float(row.get("model_probability")),
                "edge": safe_float(row.get("edge")),
                "market_price": entry_price,
                "evidence_entry_price": entry_price,
                "evidence_max_future_price": max_price,
                "evidence_move_from_entry_to_max": safe_float(row.get("move_from_entry_to_max")),
                "evidence_outcome": outcome,
                "evidence_created_at_utc": row.get("created_at_utc"),
                "event_url": row.get("event_url"),
            }
        )
    return out


def dedupe_candidates(candidates: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    by_key: dict[tuple[str, str, str, float, str], dict[str, Any]] = {}
    for candidate in candidates:
        key = (
            str(candidate.get("icao") or "").upper(),
            str(candidate.get("local_date") or ""),
            str(candidate.get("side") or "").upper(),
            round(safe_float(candidate.get("bucket_c"), 0.0) or 0.0, 6),
            str(candidate.get("strategy") or ""),
        )
        if not key[0] or not key[1] or key[2] not in {"YES", "NO"}:
            continue
        current = by_key.get(key)
        if current is None:
            by_key[key] = dict(candidate)
            continue
        current_price = safe_float(current.get("market_price"), 9.0) or 9.0
        new_price = safe_float(candidate.get("market_price"), 9.0) or 9.0
        if new_price < current_price:
            by_key[key] = dict(candidate)
    return list(by_key.values())


def quote_price(row: Mapping[str, Any], side: str) -> float | None:
    side = side.upper()
    if side == "YES":
        return safe_float(row.get("yes_price") or (row.get("price") if row.get("side") == "YES" else None))
    if side == "NO":
        return safe_float(row.get("no_price") or (row.get("price") if row.get("side") == "NO" else None))
    return None


def build_quote_index(cache_payload: Mapping[str, Any]) -> dict[tuple[str, str, str, float], Mapping[str, Any]]:
    indexed: dict[tuple[str, str, str, float], Mapping[str, Any]] = {}
    for row in rows(cache_payload):
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        bucket = safe_float(row.get("bucket_c"))
        if not icao or not local_date or bucket is None:
            continue
        for side in ("YES", "NO"):
            price = quote_price(row, side)
            token_id = row.get("yes_token_id") if side == "YES" else row.get("no_token_id")
            if price is None:
                continue
            key = (icao, local_date, side, round(bucket, 6))
            previous = indexed.get(key)
            current_ts = parse_dt(row.get("timestamp_utc") or row.get("observed_at_utc"))
            previous_ts = parse_dt(previous.get("timestamp_utc") if previous else None)
            if previous is None or (current_ts and previous_ts and current_ts >= previous_ts):
                payload = dict(row)
                payload["side"] = side
                payload["price"] = price
                payload["token_id"] = token_id
                indexed[key] = payload
    return indexed


def ladder_rows_for(
    quote_index: Mapping[tuple[str, str, str, float], Mapping[str, Any]],
    candidate: Mapping[str, Any],
) -> list[Mapping[str, Any]]:
    icao = str(candidate.get("icao") or "").upper()
    local_date = str(candidate.get("local_date") or "")
    side = str(candidate.get("side") or "").upper()
    out = [
        row
        for (row_icao, row_date, row_side, _bucket), row in quote_index.items()
        if row_icao == icao and row_date == local_date and row_side == side
    ]
    out.sort(key=lambda row: safe_float(row.get("bucket_c"), 0.0) or 0.0)
    return out


def ladder_shape(candidate: Mapping[str, Any], ladder: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    bucket = safe_float(candidate.get("bucket_c"))
    side = str(candidate.get("side") or "").upper()
    if bucket is None or not ladder:
        return {"ok": False, "blocker": "missing_bucket_ladder", "neighbors": []}
    local = [row for row in ladder if abs((safe_float(row.get("bucket_c"), 0.0) or 0.0) - bucket) <= 1.01]
    target = next((row for row in ladder if round(safe_float(row.get("bucket_c"), -999) or -999, 6) == round(bucket, 6)), None)
    target_price = safe_float(target.get("price")) if target else None
    neighbor_prices = [safe_float(row.get("price")) for row in local if safe_float(row.get("bucket_c")) != bucket]
    neighbor_prices = [price for price in neighbor_prices if price is not None]
    if target_price is None:
        return {"ok": False, "blocker": "missing_target_quote", "neighbors": local[:3]}
    max_neighbor = max(neighbor_prices) if neighbor_prices else None
    min_neighbor = min(neighbor_prices) if neighbor_prices else None
    winner_neighbor = next(
        (
            row
            for row in local
            if safe_float(row.get("bucket_c")) != bucket
            and (safe_float(row.get("price")) or 0.0) >= WINNER_NEIGHBOR_AFTER_FACT_PRICE
        ),
        None,
    )
    local_gap = (max_neighbor - target_price) if max_neighbor is not None else 0.0
    ok = local_gap <= 0.40
    if side == "NO" and target_price >= 0.60:
        ok = False
    return {
        "ok": ok,
        "blocker": None if ok else f"ladder_shape_not_local:{local_gap:.3f}>0.400",
        "target_price": round(target_price, 4),
        "max_neighbor_price": round(max_neighbor, 4) if max_neighbor is not None else None,
        "min_neighbor_price": round(min_neighbor, 4) if min_neighbor is not None else None,
        "winner_neighbor_bucket": winner_neighbor.get("bucket_c") if winner_neighbor else None,
        "winner_neighbor_price": round(safe_float(winner_neighbor.get("price"), 0.0) or 0.0, 4) if winner_neighbor else None,
        "neighbors": [
            {
                "bucket_c": row.get("bucket_c"),
                "price": round(safe_float(row.get("price"), 0.0) or 0.0, 4),
            }
            for row in local
        ],
    }


def iter_jsonl(path: Path) -> Iterable[Mapping[str, Any]]:
    if not path.exists():
        return
    try:
        handle = path.open("r", encoding="utf-8")
    except OSError:
        return
    with handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, Mapping):
                yield row


def build_recent_history_index(
    candidates: Sequence[Mapping[str, Any]],
    *,
    quote_history_dir: Path,
    generated_at: datetime,
) -> dict[tuple[str, str, str, float], list[Mapping[str, Any]]]:
    wanted = {candidate_key(candidate) for candidate in candidates}
    wanted = {key for key in wanted if key[0] and key[1] and key[2] in {"YES", "NO"} and key[3] != 0.0}
    indexed: dict[tuple[str, str, str, float], list[Mapping[str, Any]]] = {key: [] for key in wanted}
    if not wanted:
        return indexed
    wanted_dates = {key[1] for key in wanted}
    cutoff = generated_at - timedelta(minutes=RECENT_LOOKBACK_MINUTES)
    for local_date in wanted_dates:
        path = quote_history_dir / f"{local_date}.jsonl"
        for row in iter_jsonl(path):
            bucket = safe_float(row.get("bucket_c"))
            row_key = (
                str(row.get("icao") or "").upper(),
                str(row.get("local_date") or ""),
                str(row.get("side") or "").upper(),
                round(bucket, 6) if bucket is not None else -999.0,
            )
            if row_key not in indexed:
                continue
            observed = parse_dt(row.get("observed_at_utc") or row.get("timestamp_utc") or row.get("cache_timestamp_utc"))
            if observed is None or observed < cutoff:
                continue
            indexed[row_key].append(row)
    for values in indexed.values():
        values.sort(
            key=lambda row: parse_dt(row.get("observed_at_utc") or row.get("timestamp_utc") or "")
            or datetime.min.replace(tzinfo=timezone.utc)
        )
    return indexed


def history_features(history: Sequence[Mapping[str, Any]], current_price: float | None) -> dict[str, Any]:
    prices = [safe_float(row.get("price")) for row in history]
    prices = [price for price in prices if price is not None]
    if current_price is not None and (not prices or prices[-1] != current_price):
        prices.append(current_price)
    if not prices:
        return {"points": 0, "move": None, "lifting": False, "path": []}
    move = prices[-1] - min(prices)
    return {
        "points": len(prices),
        "move": round(move, 4),
        "lifting": move >= MIN_RECENT_MOVE,
        "path": [round(price, 4) for price in prices[-8:]],
    }


def promotion_verdicts(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    return {pair_key(row): row for row in rows(payload)}


def source_grade_for(candidate: Mapping[str, Any], passport_payload: Mapping[str, Any]) -> str:
    grade = str(candidate.get("source_grade") or "").upper()
    if grade and grade != "UNKNOWN":
        return grade
    icao = str(candidate.get("icao") or "").upper()
    local_date = str(candidate.get("local_date") or "")
    for row in rows(passport_payload):
        if str(row.get("icao") or "").upper() == icao and str(row.get("local_date") or "") == local_date:
            return str(row.get("source_grade") or row.get("rating") or "unknown").upper()
    return "UNKNOWN"


def classify(
    candidate: Mapping[str, Any],
    *,
    quote_index: Mapping[tuple[str, str, str, float], Mapping[str, Any]],
    history_index: Mapping[tuple[str, str, str, float], Sequence[Mapping[str, Any]]],
    promotion_by_pair: Mapping[tuple[str, str, str], Mapping[str, Any]],
    passport_payload: Mapping[str, Any],
    generated_at: datetime,
) -> dict[str, Any]:
    quote = quote_index.get(candidate_key(candidate))
    quote_ts = parse_dt(quote.get("timestamp_utc") if quote else None)
    quote_age = (generated_at - quote_ts).total_seconds() / 60.0 if quote_ts else None
    price = safe_float(quote.get("price") if quote else None)
    if price is None:
        price = safe_float(candidate.get("market_price"))
    source_grade = source_grade_for(candidate, passport_payload)
    promotion = promotion_by_pair.get(pair_key(candidate), {})
    promotion_verdict = str(promotion.get("verdict") or "no_pair_history")
    ladder = ladder_shape(candidate, ladder_rows_for(quote_index, candidate))
    history = history_features(history_index.get(candidate_key(candidate), []), price)

    blockers: list[str] = []
    score = 0
    if candidate.get("weather_core_supported"):
        score += 30
    else:
        blockers.append("weather_core_not_supported")
    if source_grade in ALLOWED_SOURCE_GRADES:
        score += 15
    elif source_grade in WATCH_SOURCE_GRADES:
        score += 6
    else:
        blockers.append(f"source_not_ready:{source_grade or 'unknown'}")
    if quote_ts is None:
        blockers.append("missing_fresh_quote")
    elif quote_age is not None and quote_age > MAX_QUOTE_AGE_MINUTES:
        blockers.append(f"quote_stale:{quote_age:.1f}m>{MAX_QUOTE_AGE_MINUTES:.0f}m")
    else:
        score += 15
    if price is None:
        blockers.append("missing_current_price")
    elif price >= AFTER_FACT_PRICE:
        blockers.append(f"after_fact_price:{price:.3f}>={AFTER_FACT_PRICE:.2f}")
    elif MIN_PRICE <= price <= MAX_REHEARSAL_PRICE:
        score += 20
    elif price < MIN_PRICE:
        score += 8
        blockers.append(f"price_below_rehearsal_floor:{price:.3f}<{MIN_PRICE:.2f}")
    elif price <= MAX_WATCH_PRICE:
        score += 8
        blockers.append(f"price_above_rehearsal_band:{price:.3f}>{MAX_REHEARSAL_PRICE:.2f}")
    else:
        blockers.append(f"price_too_high:{price:.3f}>{MAX_WATCH_PRICE:.2f}")
    if ladder.get("ok"):
        score += 10
    else:
        blockers.append(str(ladder.get("blocker") or "ladder_shape_not_ok"))
    winner_neighbor_price = safe_float(ladder.get("winner_neighbor_price"))
    winner_neighbor_bucket = safe_float(ladder.get("winner_neighbor_bucket"))
    if (
        str(candidate.get("side") or "").upper() == "YES"
        and price is not None
        and price <= MAX_WATCH_PRICE
        and winner_neighbor_price is not None
        and winner_neighbor_price >= WINNER_NEIGHBOR_AFTER_FACT_PRICE
    ):
        blockers.append(
            f"winner_neighbor_afterfact:{winner_neighbor_bucket:g}@{winner_neighbor_price:.3f}>={WINNER_NEIGHBOR_AFTER_FACT_PRICE:.2f}"
        )
    if history.get("lifting"):
        score += 10
    elif safe_float(price) is not None and (safe_float(price) or 0.0) <= 0.12:
        score += 4
        blockers.append("price_low_but_not_lifting_yet")
    else:
        blockers.append("price_not_lifting_yet")
    if promotion_verdict == "paper_live_rehearsal":
        score += 10
    elif promotion_verdict == "watch_only":
        score += 3
    elif promotion_verdict == "blocked_for_money":
        blockers.append("historical_pair_blocked_for_money")

    hard_blockers = [
        blocker
        for blocker in blockers
        if blocker.startswith(
            (
                "weather_core_not_supported",
                "source_not_ready",
                "missing_fresh_quote",
                "quote_stale",
                "missing_current_price",
                "after_fact_price",
                "winner_neighbor_afterfact",
                "price_too_high",
                "historical_pair_blocked_for_money",
            )
        )
    ]
    if not hard_blockers and score >= MIN_SCORE_FOR_REHEARSAL and source_grade in ALLOWED_SOURCE_GRADES:
        verdict = "pre_helicopter_rehearsal_candidate"
        next_action = "track in paper-live rehearsal; still no real-money permission from this detector"
    elif score >= MIN_SCORE_FOR_WATCH and not hard_blockers:
        verdict = "pre_helicopter_watch"
        next_action = "watch closely and keep collecting forward evidence"
    else:
        verdict = "blocked_pre_helicopter"
        next_action = "do not promote; missing weather/source/ladder/price quality"

    return {
        "verdict": verdict,
        "priority": "urgent" if verdict == "pre_helicopter_rehearsal_candidate" and (price or 9.0) <= 0.18 else "high" if verdict == "pre_helicopter_rehearsal_candidate" else "watch" if verdict == "pre_helicopter_watch" else "blocked",
        "next_action": next_action,
        "score": score,
        "blockers": sorted(set(blockers)),
        "icao": str(candidate.get("icao") or "").upper(),
        "city": candidate.get("city"),
        "local_date": candidate.get("local_date"),
        "strategy": candidate.get("strategy"),
        "side": str(candidate.get("side") or "").upper(),
        "bucket_c": candidate.get("bucket_c"),
        "source_grade": source_grade,
        "weather_core_source": candidate.get("weather_core_source"),
        "source_report": candidate.get("source_report"),
        "evidence_entry_price": candidate.get("evidence_entry_price"),
        "evidence_max_future_price": candidate.get("evidence_max_future_price"),
        "evidence_move_from_entry_to_max": candidate.get("evidence_move_from_entry_to_max"),
        "evidence_outcome": candidate.get("evidence_outcome"),
        "evidence_created_at_utc": candidate.get("evidence_created_at_utc"),
        "promotion_verdict": promotion_verdict,
        "current_price": round(price, 4) if price is not None else None,
        "quote_age_minutes": round(quote_age, 2) if quote_age is not None else None,
        "recent_points": history.get("points"),
        "recent_move": history.get("move"),
        "recent_price_path": history.get("path"),
        "ladder_target_price": ladder.get("target_price"),
        "ladder_max_neighbor_price": ladder.get("max_neighbor_price"),
        "ladder_min_neighbor_price": ladder.get("min_neighbor_price"),
        "ladder_winner_neighbor_bucket": ladder.get("winner_neighbor_bucket"),
        "ladder_winner_neighbor_price": ladder.get("winner_neighbor_price"),
        "ladder_neighbors": ladder.get("neighbors"),
        "event_url": (quote or {}).get("event_url") or candidate.get("event_url"),
        "read_only": True,
        "live_allowed": False,
        "real_polymarket_order_sent": False,
    }


def summarize(rows_out: Sequence[Mapping[str, Any]], *, candidate_count: int) -> dict[str, Any]:
    by_verdict = Counter(str(row.get("verdict")) for row in rows_out)
    by_strategy = Counter(str(row.get("strategy")) for row in rows_out)
    by_priority = Counter(str(row.get("priority")) for row in rows_out)
    ready = [row for row in rows_out if row.get("verdict") == "pre_helicopter_rehearsal_candidate"]
    watch = [row for row in rows_out if row.get("verdict") == "pre_helicopter_watch"]
    return {
        "candidates_scanned": candidate_count,
        "rows": len(rows_out),
        "pre_helicopter_rehearsal_candidates": len(ready),
        "pre_helicopter_watch": len(watch),
        "blocked_pre_helicopter": by_verdict.get("blocked_pre_helicopter", 0),
        "by_verdict": dict(by_verdict),
        "by_strategy": dict(by_strategy),
        "by_priority": dict(by_priority),
        "top_candidates": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket_c": row.get("bucket_c"),
                "price": row.get("current_price"),
                "score": row.get("score"),
                "priority": row.get("priority"),
            }
            for row in ready[:10]
        ],
        "top_watch": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket_c": row.get("bucket_c"),
                "price": row.get("current_price"),
                "score": row.get("score"),
            }
            for row in watch[:10]
        ],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Core Pre-Helicopter Detector",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only pre-signal detector**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Candidates scanned: **{s.get('candidates_scanned')}**",
        f"- Rehearsal candidates: **{s.get('pre_helicopter_rehearsal_candidates')}**",
        f"- Watch: **{s.get('pre_helicopter_watch')}**",
        f"- Blocked: **{s.get('blocked_pre_helicopter')}**",
        f"- By strategy: `{s.get('by_strategy')}`",
        "",
        "| Verdict | Priority | City | Strategy | Bucket | Grade | Price | Move | Score | Blockers |",
        "|---|---|---|---|---:|---|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('verdict')} | {row.get('priority')} | {row.get('city') or row.get('icao')} | "
            f"{row.get('strategy')} {row.get('side')} | {row.get('bucket_c')} | {row.get('source_grade')} | "
            f"{row.get('current_price')} | {row.get('recent_move')} | {row.get('score')} | "
            f"`{row.get('blockers')}` |"
        )
    return "\n".join(lines).rstrip() + "\n"


def build_payload(
    *,
    super_model_json: Path = SUPER_MODEL_JSON,
    bucket_v2_json: Path = BUCKET_V2_JSON,
    quote_cache_json: Path = QUOTE_CACHE_JSON,
    promotion_gate_json: Path = PROMOTION_GATE_JSON,
    city_passport_json: Path = CITY_PASSPORT_JSON,
    watch_evidence_json: Path = WATCH_EVIDENCE_JSON,
    quote_history_dir: Path = QUOTE_HISTORY_DIR,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated_dt = parse_dt(generated_at_utc) if generated_at_utc else now_dt()
    generated_dt = generated_dt or now_dt()
    super_model = read_json(super_model_json, {})
    bucket_v2 = read_json(bucket_v2_json, {})
    quote_cache = read_json(quote_cache_json, {})
    promotion_gate = read_json(promotion_gate_json, {})
    passport = read_json(city_passport_json, {})
    watch_evidence = read_json(watch_evidence_json, {})

    candidates = dedupe_candidates(
        [
            *normalize_super_model_candidates(super_model),
            *normalize_bucket_v2_candidates(bucket_v2),
            *normalize_watch_evidence_candidates(watch_evidence, generated_at=generated_dt),
        ]
    )
    quote_index = build_quote_index(quote_cache)
    history_index = build_recent_history_index(candidates, quote_history_dir=quote_history_dir, generated_at=generated_dt)
    promotion_by_pair = promotion_verdicts(promotion_gate)
    output_rows = [
        classify(
            candidate,
            quote_index=quote_index,
            history_index=history_index,
            promotion_by_pair=promotion_by_pair,
            passport_payload=passport,
            generated_at=generated_dt,
        )
        for candidate in candidates
    ]
    output_rows.sort(
        key=lambda row: (
            row.get("verdict") != "pre_helicopter_rehearsal_candidate",
            row.get("verdict") != "pre_helicopter_watch",
            -(safe_float(row.get("score"), 0.0) or 0.0),
            safe_float(row.get("current_price"), 9.0) or 9.0,
            str(row.get("icao")),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_dt.isoformat(),
        "mode": "weather_core_pre_helicopter_detector",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(output_rows, candidate_count=len(candidates)),
        "rows": output_rows,
        "thresholds": {
            "allowed_source_grades": sorted(ALLOWED_SOURCE_GRADES),
            "watch_source_grades": sorted(WATCH_SOURCE_GRADES),
            "min_price": MIN_PRICE,
            "max_rehearsal_price": MAX_REHEARSAL_PRICE,
            "max_watch_price": MAX_WATCH_PRICE,
            "after_fact_price": AFTER_FACT_PRICE,
            "winner_neighbor_after_fact_price": WINNER_NEIGHBOR_AFTER_FACT_PRICE,
            "max_quote_age_minutes": MAX_QUOTE_AGE_MINUTES,
            "recent_lookback_minutes": RECENT_LOOKBACK_MINUTES,
            "min_recent_move": MIN_RECENT_MOVE,
            "min_score_for_rehearsal": MIN_SCORE_FOR_REHEARSAL,
            "min_score_for_watch": MIN_SCORE_FOR_WATCH,
        },
        "source_paths": {
            "super_model_json": str(super_model_json),
            "bucket_v2_json": str(bucket_v2_json),
            "quote_cache_json": str(quote_cache_json),
            "promotion_gate_json": str(promotion_gate_json),
            "city_passport_json": str(city_passport_json),
            "watch_evidence_json": str(watch_evidence_json),
            "quote_history_dir": str(quote_history_dir),
        },
    }


def run_weather_core_pre_helicopter_detector(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") if isinstance(payload.get("rows"), list) else [],
        [
            "verdict",
            "priority",
            "icao",
            "city",
            "local_date",
            "strategy",
            "side",
            "bucket_c",
            "source_grade",
            "current_price",
            "recent_move",
            "score",
            "promotion_verdict",
            "weather_core_source",
            "source_report",
            "evidence_entry_price",
            "evidence_max_future_price",
            "evidence_move_from_entry_to_max",
            "evidence_outcome",
            "blockers",
        ],
    )
    return payload


def main() -> int:
    payload = run_weather_core_pre_helicopter_detector()
    s = payload["summary"]
    print(
        "weather_core_pre_helicopter_detector "
        f"rows={s['rows']} rehearsal={s['pre_helicopter_rehearsal_candidates']} "
        f"watch={s['pre_helicopter_watch']} blocked={s['blocked_pre_helicopter']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
