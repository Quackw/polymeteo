#!/usr/bin/env python3
"""Persist first pre-helicopter signals and score them against future quotes.

This is the proof layer for "signal appeared before the move". It stores the
first time a pre-helicopter detector row appeared for a city/strategy/side/
bucket, then checks later quote history:

- proven_pre_helicopter: signal was seen before a >=0.80 / +0.35 move
- died: enough future quotes, but the bucket never moved
- developing_or_partial: some move or not enough proof yet
- pending_quote_path: too few future quote points

Read-only: no orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
DETECTOR_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
QUOTE_HISTORY_DIR = data_file("polymarket_quote_history")
JOURNAL_JSONL = data_file("weather_core_pre_signal_evidence_journal.jsonl")
OUTPUT_JSON = ANALYSIS_DIR / "weather_core_pre_signal_evidence_journal.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_core_pre_signal_evidence_journal.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_core_pre_signal_evidence_journal.csv"

TRACKED_VERDICTS = {"pre_helicopter_rehearsal_candidate", "pre_helicopter_watch"}
PROVEN_PRICE = 0.80
PROVEN_MOVE = 0.35
DEAD_MAX_PRICE = 0.25
MIN_FUTURE_POINTS = 2
FAST_RECHECK_LIMIT = 120


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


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


def signal_key(row: Mapping[str, Any]) -> str:
    bucket = safe_float(row.get("bucket_c") or row.get("bucket"))
    bucket_text = "" if bucket is None else str(round(bucket, 6))
    return "|".join(
        [
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("strategy") or ""),
            str(row.get("side") or "").upper(),
            bucket_text,
        ]
    )


def detector_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    detected_at = str(payload.get("generated_at_utc") or now_utc())
    out: list[dict[str, Any]] = []
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        verdict = str(row.get("verdict") or "")
        if verdict not in TRACKED_VERDICTS:
            continue
        key = signal_key(row)
        if not key:
            continue
        out.append(
            {
                "signal_key": key,
                "detected_at_utc": detected_at,
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": str(row.get("side") or "").upper(),
                "bucket_c": safe_float(row.get("bucket_c")),
                "verdict": verdict,
                "priority": row.get("priority"),
                "score": row.get("score"),
                "entry_price": safe_float(row.get("current_price")),
                "recent_move": row.get("recent_move"),
                "quote_age_minutes": row.get("quote_age_minutes"),
                "source_grade": row.get("source_grade"),
                "promotion_verdict": row.get("promotion_verdict"),
                "blockers": row.get("blockers") or [],
                "event_url": row.get("event_url"),
            }
        )
    return out


def append_first_signals(path: Path, rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    existing = {str(row.get("signal_key") or signal_key(row)) for row in iter_jsonl(path)}
    appended: list[dict[str, Any]] = []
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            key = str(row.get("signal_key") or signal_key(row))
            if not key or key in existing:
                continue
            payload = dict(row)
            payload["signal_key"] = key
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
            existing.add(key)
            appended.append(payload)
    return appended


def quote_history_paths(quote_history_dir: Path) -> list[Path]:
    return sorted(quote_history_dir.glob("*.jsonl"))


def quote_key(row: Mapping[str, Any]) -> tuple[str, str, str, float]:
    bucket = safe_float(row.get("bucket_c"))
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("local_date") or ""),
        str(row.get("side") or "").upper(),
        round(bucket, 6) if bucket is not None else -999.0,
    )


def build_quote_history_index(
    signals: Iterable[Mapping[str, Any]],
    quote_history_dir: Path,
) -> dict[tuple[str, str, str, float], list[Mapping[str, Any]]]:
    wanted = {quote_key(row) for row in signals}
    wanted = {key for key in wanted if key[0] and key[1] and key[2] in {"YES", "NO"} and key[3] != -999.0}
    indexed: dict[tuple[str, str, str, float], list[Mapping[str, Any]]] = {key: [] for key in wanted}
    wanted_dates = {key[1] for key in wanted}
    if not wanted_dates:
        return indexed
    for path in quote_history_paths(quote_history_dir):
        if path.stem not in wanted_dates:
            continue
        for row in iter_jsonl(path):
            key = quote_key(row)
            if key in indexed:
                indexed[key].append(row)
    for value in indexed.values():
        value.sort(key=lambda row: str(row.get("observed_at_utc") or row.get("cache_timestamp_utc") or row.get("timestamp_utc") or ""))
    return indexed


def future_prices(signal: Mapping[str, Any], quote_index: Mapping[tuple[str, str, str, float], list[Mapping[str, Any]]]) -> list[float]:
    detected = parse_dt(signal.get("detected_at_utc"))
    if detected is None:
        return []
    prices: list[float] = []
    for quote in quote_index.get(quote_key(signal), []):
        observed = parse_dt(quote.get("observed_at_utc") or quote.get("cache_timestamp_utc") or quote.get("timestamp_utc"))
        if observed is None or observed < detected:
            continue
        price = safe_float(quote.get("price"))
        if price is not None:
            prices.append(price)
    return prices


def score_signal(signal: Mapping[str, Any], quote_index: Mapping[tuple[str, str, str, float], list[Mapping[str, Any]]]) -> dict[str, Any]:
    prices = future_prices(signal, quote_index)
    entry = safe_float(signal.get("entry_price"))
    if entry is None and prices:
        entry = prices[0]
    max_price = max(prices) if prices else None
    min_price = min(prices) if prices else None
    last_price = prices[-1] if prices else None
    move = (max_price - entry) if max_price is not None and entry is not None else None
    if len(prices) < MIN_FUTURE_POINTS:
        outcome = "pending_quote_path"
    elif max_price is not None and move is not None and max_price >= PROVEN_PRICE and move >= PROVEN_MOVE:
        outcome = "proven_pre_helicopter"
    elif max_price is not None and max_price <= DEAD_MAX_PRICE:
        outcome = "died"
    else:
        outcome = "developing_or_partial"
    return {
        **dict(signal),
        "future_quote_points": len(prices),
        "entry_price_used": entry,
        "max_future_price": max_price,
        "min_future_price": min_price,
        "last_future_price": last_price,
        "move_from_entry_to_max": move,
        "outcome": outcome,
        "proved_before_move": outcome == "proven_pre_helicopter",
    }


def previous_scored_by_key(path: Path) -> dict[str, Mapping[str, Any]]:
    payload = read_json(path)
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        key = str(row.get("signal_key") or signal_key(row))
        if key:
            out[key] = row
    return out


def unresolved_recheck_keys(previous_rows: Iterable[Mapping[str, Any]], *, limit: int) -> set[str]:
    unresolved = [
        row
        for row in previous_rows
        if row.get("outcome") in {"pending_quote_path", "developing_or_partial"}
    ]
    unresolved.sort(
        key=lambda row: (
            parse_dt(row.get("detected_at_utc")) or datetime.min.replace(tzinfo=timezone.utc),
            str(row.get("icao") or ""),
        ),
        reverse=True,
    )
    keys: set[str] = set()
    for row in unresolved[: max(0, limit)]:
        key = str(row.get("signal_key") or signal_key(row))
        if key:
            keys.add(key)
    return keys


def summarize(scored: Sequence[Mapping[str, Any]], appended: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_outcome = Counter(str(row.get("outcome")) for row in scored)
    by_verdict = Counter(str(row.get("verdict")) for row in scored)
    by_strategy = Counter(str(row.get("strategy")) for row in scored)
    proven = [row for row in scored if row.get("outcome") == "proven_pre_helicopter"]
    clean = [
        row
        for row in proven
        if row.get("verdict") == "pre_helicopter_rehearsal_candidate"
        and str(row.get("priority") or "") == "urgent"
        and (safe_float(row.get("entry_price_used"), 9.0) or 9.0) <= 0.25
    ]
    return {
        "signals": len(scored),
        "new_signals_appended": len(appended),
        "proven_pre_helicopter": len(proven),
        "forward_clean_evidence": len(clean),
        "died": by_outcome.get("died", 0),
        "pending_or_developing": by_outcome.get("pending_quote_path", 0) + by_outcome.get("developing_or_partial", 0),
        "by_outcome": dict(by_outcome),
        "by_verdict": dict(by_verdict),
        "by_strategy": dict(by_strategy),
        "top_forward_clean": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket_c"),
                "entry": row.get("entry_price_used"),
                "max": row.get("max_future_price"),
                "move": row.get("move_from_entry_to_max"),
            }
            for row in sorted(clean, key=lambda item: safe_float(item.get("move_from_entry_to_max"), 0.0) or 0.0, reverse=True)[:10]
        ],
    }


def build_payload(
    *,
    detector_json: Path = DETECTOR_JSON,
    journal_jsonl: Path = JOURNAL_JSONL,
    quote_history_dir: Path = QUOTE_HISTORY_DIR,
    previous_output_json: Path = OUTPUT_JSON,
    generated_at_utc: str | None = None,
    fast_mode: bool = False,
    fast_recheck_limit: int = FAST_RECHECK_LIMIT,
) -> dict[str, Any]:
    detector = read_json(detector_json)
    new_signals = detector_rows(detector)
    appended = append_first_signals(journal_jsonl, new_signals)
    journal_rows = list(iter_jsonl(journal_jsonl))
    previous_by_key = previous_scored_by_key(previous_output_json) if fast_mode else {}
    recheck_keys = unresolved_recheck_keys(previous_by_key.values(), limit=fast_recheck_limit) if fast_mode else set()
    recheck_keys.update(str(row.get("signal_key") or signal_key(row)) for row in appended)

    reused: list[Mapping[str, Any]] = []
    to_score: list[Mapping[str, Any]] = []
    for row in journal_rows:
        key = str(row.get("signal_key") or signal_key(row))
        previous = previous_by_key.get(key)
        if fast_mode and previous is not None and key not in recheck_keys:
            reused.append(previous)
        else:
            to_score.append(row)

    quote_index = build_quote_history_index(to_score, quote_history_dir)
    scored = [*reused, *[score_signal(row, quote_index) for row in to_score]]
    scored.sort(
        key=lambda row: (
            row.get("outcome") != "proven_pre_helicopter",
            row.get("outcome") != "developing_or_partial",
            -(safe_float(row.get("move_from_entry_to_max"), 0.0) or 0.0),
            str(row.get("icao") or ""),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_core_pre_signal_evidence_journal",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            **summarize(scored, appended),
            "fast_mode": fast_mode,
            "fast_recheck_limit": fast_recheck_limit if fast_mode else None,
            "reused_previous_rows": len(reused),
            "rescored_rows": len(to_score),
        },
        "rows": scored,
        "thresholds": {
            "tracked_verdicts": sorted(TRACKED_VERDICTS),
            "proven_price": PROVEN_PRICE,
            "proven_move": PROVEN_MOVE,
            "dead_max_price": DEAD_MAX_PRICE,
            "min_future_points": MIN_FUTURE_POINTS,
        },
        "source_paths": {
            "detector_json": str(detector_json),
            "journal_jsonl": str(journal_jsonl),
            "quote_history_dir": str(quote_history_dir),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Core Pre-Signal Evidence Journal",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only proof journal**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Signals: **{s.get('signals')}**",
        f"- New signals appended: **{s.get('new_signals_appended')}**",
        f"- Proven pre-helicopter: **{s.get('proven_pre_helicopter')}**",
        f"- Forward-clean evidence: **{s.get('forward_clean_evidence')}**",
        f"- Died: **{s.get('died')}**",
        f"- Pending/developing: **{s.get('pending_or_developing')}**",
        f"- Top forward-clean: `{s.get('top_forward_clean')}`",
        "",
        "| Outcome | ICAO | Strategy | Side | Bucket | Entry | Max | Move | Detected |",
        "|---|---:|---|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {outcome} | `{icao}` | {strategy} | {side} | {bucket} | {entry} | {maxp} | {move} | {detected} |".format(
                outcome=row.get("outcome"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("bucket_c"),
                entry=row.get("entry_price_used"),
                maxp=row.get("max_future_price"),
                move=row.get("move_from_entry_to_max"),
                detected=row.get("detected_at_utc"),
            )
        )
    return "\n".join(lines) + "\n"


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    fields = [
        "outcome",
        "proved_before_move",
        "icao",
        "city",
        "local_date",
        "strategy",
        "side",
        "bucket_c",
        "verdict",
        "priority",
        "score",
        "entry_price_used",
        "max_future_price",
        "move_from_entry_to_max",
        "future_quote_points",
        "detected_at_utc",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_weather_core_pre_signal_evidence_journal(
    *,
    detector_json: Path = DETECTOR_JSON,
    journal_jsonl: Path = JOURNAL_JSONL,
    quote_history_dir: Path = QUOTE_HISTORY_DIR,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    fast_mode: bool = False,
) -> dict[str, Any]:
    payload = build_payload(
        detector_json=detector_json,
        journal_jsonl=journal_jsonl,
        quote_history_dir=quote_history_dir,
        previous_output_json=output_json,
        fast_mode=fast_mode,
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fast", action="store_true", help="reuse previous closed scores and recheck only new/recent unresolved signals")
    args = parser.parse_args()
    payload = run_weather_core_pre_signal_evidence_journal(fast_mode=args.fast)
    s = payload["summary"]
    print(
        "weather_core_pre_signal_evidence_journal "
        f"signals={s['signals']} new={s['new_signals_appended']} "
        f"proven={s['proven_pre_helicopter']} forward_clean={s['forward_clean_evidence']} "
        f"fast={s['fast_mode']} rescored={s['rescored_rows']} reused={s['reused_previous_rows']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
