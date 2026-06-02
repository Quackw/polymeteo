#!/usr/bin/env python3
"""Forward evidence journal for weather-core vs market signals.

This layer persists first core-vs-market edge signals, then scores them against
future quote history. It answers the money-critical question: did the weather
core see a bucket/price mismatch before the market moved, or was it after-fact?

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
CORE_VS_MARKET_JSON = ANALYSIS_DIR / "core_vs_market_board.json"
QUOTE_HISTORY_DIR = data_file("polymarket_quote_history")
JOURNAL_JSONL = data_file("forward_core_evidence_journal.jsonl")
OUTPUT_JSON = ANALYSIS_DIR / "forward_core_evidence_board.json"
OUTPUT_MD = ANALYSIS_DIR / "forward_core_evidence_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "forward_core_evidence_board.csv"

TRACKED_VERDICTS = {"core_market_edge_strong_watch", "core_market_edge_watch"}
PROVEN_PRICE = 0.80
PROVEN_MOVE = 0.25
DEAD_MAX_PRICE = 0.25
MIN_FUTURE_POINTS = 2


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


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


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
    bucket = safe_float(row.get("bucket") or row.get("bucket_c"))
    bucket_text = "" if bucket is None else str(round(bucket, 6))
    return "|".join(
        [
            str(row.get("icao") or "").upper(),
            str(row.get("local_date") or ""),
            str(row.get("target") or ""),
            bucket_text,
        ]
    )


def tracked_core_rows(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    detected_at = str(payload.get("generated_at_utc") or now_utc())
    out: list[dict[str, Any]] = []
    for row in rows(payload):
        verdict = str(row.get("market_verdict") or "")
        if verdict not in TRACKED_VERDICTS:
            continue
        bucket = safe_float(row.get("bucket"))
        entry = safe_float(row.get("market_yes_price"))
        if bucket is None or entry is None:
            continue
        out.append(
            {
                "signal_key": signal_key(row),
                "detected_at_utc": detected_at,
                "icao": str(row.get("icao") or "").upper(),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "target": row.get("target"),
                "bucket": bucket,
                "side": "YES",
                "market_verdict": verdict,
                "core_probability": safe_float(row.get("core_probability")),
                "entry_price": entry,
                "core_minus_yes_edge": safe_float(row.get("core_minus_yes_edge")),
                "core_confidence": row.get("core_confidence"),
                "core_bucket_posture": row.get("core_bucket_posture"),
                "heating_path": row.get("heating_path"),
                "weather_trust_verdict": row.get("weather_trust_verdict"),
                "probability_method": row.get("probability_method"),
                "ladder_ok": row.get("ladder_ok"),
                "ladder_blocker": row.get("ladder_blocker"),
                "recent_lift_ok": row.get("recent_lift_ok"),
                "recent_lift_move": row.get("recent_lift_move"),
                "recent_lift_points": row.get("recent_lift_points"),
                "event_url": row.get("event_url"),
            }
        )
    return out


def append_first_signals(path: Path, rows_to_append: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    existing = {str(row.get("signal_key") or signal_key(row)) for row in iter_jsonl(path)}
    appended: list[dict[str, Any]] = []
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows_to_append:
            key = str(row.get("signal_key") or signal_key(row))
            if not key or key in existing:
                continue
            payload = dict(row)
            payload["signal_key"] = key
            handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")
            existing.add(key)
            appended.append(payload)
    return appended


def quote_key(row: Mapping[str, Any]) -> tuple[str, str, str, float]:
    bucket = safe_float(row.get("bucket_c") if row.get("bucket_c") is not None else row.get("bucket"))
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("local_date") or ""),
        str(row.get("side") or "YES").upper(),
        round(bucket, 6) if bucket is not None else -999.0,
    )


def build_quote_history_index(signals: Iterable[Mapping[str, Any]], quote_history_dir: Path) -> dict[tuple[str, str, str, float], list[Mapping[str, Any]]]:
    wanted = {quote_key(row) for row in signals}
    wanted = {key for key in wanted if key[0] and key[1] and key[2] == "YES" and key[3] != -999.0}
    indexed: dict[tuple[str, str, str, float], list[Mapping[str, Any]]] = {key: [] for key in wanted}
    wanted_dates = {key[1] for key in wanted}
    for path in sorted(quote_history_dir.glob("*.jsonl")):
        if path.stem not in wanted_dates:
            continue
        for row in iter_jsonl(path):
            key = quote_key(row)
            if key in indexed:
                indexed[key].append(row)
    for values in indexed.values():
        values.sort(key=lambda row: str(row.get("observed_at_utc") or row.get("cache_timestamp_utc") or row.get("timestamp_utc") or ""))
    return indexed


def future_prices(signal: Mapping[str, Any], quote_index: Mapping[tuple[str, str, str, float], Sequence[Mapping[str, Any]]]) -> list[float]:
    detected = parse_dt(signal.get("detected_at_utc"))
    if detected is None:
        return []
    prices: list[float] = []
    for quote in quote_index.get(quote_key(signal), []):
        observed = parse_dt(quote.get("observed_at_utc") or quote.get("cache_timestamp_utc") or quote.get("timestamp_utc"))
        if observed is None or observed < detected:
            continue
        price = safe_float(quote.get("price") if quote.get("price") is not None else quote.get("yes_price"))
        if price is not None:
            prices.append(price)
    return prices


def score_signal(signal: Mapping[str, Any], quote_index: Mapping[tuple[str, str, str, float], Sequence[Mapping[str, Any]]]) -> dict[str, Any]:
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
        outcome = "forward_core_clean"
    elif max_price is not None and max_price <= DEAD_MAX_PRICE:
        outcome = "forward_core_died"
    else:
        outcome = "forward_core_developing"
    return {
        **dict(signal),
        "future_quote_points": len(prices),
        "entry_price_used": entry,
        "max_future_price": max_price,
        "min_future_price": min_price,
        "last_future_price": last_price,
        "move_from_entry_to_max": move,
        "outcome": outcome,
        "proved_before_move": outcome == "forward_core_clean",
    }


def summarize(scored: Sequence[Mapping[str, Any]], appended: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_outcome = Counter(str(row.get("outcome")) for row in scored)
    by_icao = Counter(str(row.get("icao")) for row in scored)
    by_verdict = Counter(str(row.get("market_verdict")) for row in scored)
    clean = [row for row in scored if row.get("outcome") == "forward_core_clean"]
    developing = [row for row in scored if row.get("outcome") == "forward_core_developing"]
    return {
        "signals": len(scored),
        "new_signals_appended": len(appended),
        "forward_core_clean": len(clean),
        "forward_core_developing": len(developing),
        "forward_core_died": by_outcome.get("forward_core_died", 0),
        "pending_quote_path": by_outcome.get("pending_quote_path", 0),
        "by_outcome": dict(by_outcome),
        "by_icao": dict(by_icao),
        "by_market_verdict": dict(by_verdict),
        "top_forward_core_clean": [
            {
                "icao": row.get("icao"),
                "bucket": row.get("bucket"),
                "entry": row.get("entry_price_used"),
                "max": row.get("max_future_price"),
                "move": row.get("move_from_entry_to_max"),
                "core_probability": row.get("core_probability"),
                "edge": row.get("core_minus_yes_edge"),
            }
            for row in sorted(clean, key=lambda item: safe_float(item.get("move_from_entry_to_max"), 0.0) or 0.0, reverse=True)[:10]
        ],
        "top_developing": [
            {
                "icao": row.get("icao"),
                "bucket": row.get("bucket"),
                "entry": row.get("entry_price_used"),
                "last": row.get("last_future_price"),
                "move": row.get("move_from_entry_to_max"),
            }
            for row in sorted(developing, key=lambda item: safe_float(item.get("move_from_entry_to_max"), 0.0) or 0.0, reverse=True)[:10]
        ],
    }


def build_payload(
    *,
    core_vs_market_json: Path = CORE_VS_MARKET_JSON,
    journal_jsonl: Path = JOURNAL_JSONL,
    quote_history_dir: Path = QUOTE_HISTORY_DIR,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    core_vs_market = read_json(core_vs_market_json)
    signals = tracked_core_rows(core_vs_market)
    appended = append_first_signals(journal_jsonl, signals)
    journal_rows = list(iter_jsonl(journal_jsonl))
    quote_index = build_quote_history_index(journal_rows, quote_history_dir)
    scored = [score_signal(row, quote_index) for row in journal_rows]
    scored.sort(
        key=lambda row: (
            row.get("outcome") != "forward_core_clean",
            row.get("outcome") != "forward_core_developing",
            -(safe_float(row.get("move_from_entry_to_max"), 0.0) or 0.0),
            str(row.get("icao") or ""),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "forward_core_evidence_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(scored, appended),
        "rows": scored,
        "thresholds": {
            "tracked_verdicts": sorted(TRACKED_VERDICTS),
            "proven_price": PROVEN_PRICE,
            "proven_move": PROVEN_MOVE,
            "dead_max_price": DEAD_MAX_PRICE,
            "min_future_points": MIN_FUTURE_POINTS,
        },
        "source_paths": {
            "core_vs_market_json": str(core_vs_market_json),
            "journal_jsonl": str(journal_jsonl),
            "quote_history_dir": str(quote_history_dir),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Forward Core Evidence Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only core proof journal**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Signals: **{s.get('signals')}**",
        f"- New signals appended: **{s.get('new_signals_appended')}**",
        f"- Forward core clean: **{s.get('forward_core_clean')}**",
        f"- Developing: **{s.get('forward_core_developing')}**",
        f"- Died: **{s.get('forward_core_died')}**",
        f"- Pending quote path: **{s.get('pending_quote_path')}**",
        f"- Top clean: `{s.get('top_forward_core_clean')}`",
        "",
        "| Outcome | ICAO | Target | Bucket | Entry | Max | Move | Core P | Edge | Detected |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {outcome} | `{icao}` | {target} | {bucket} | {entry} | {maxp} | {move} | {core_p} | {edge} | {detected} |".format(
                outcome=row.get("outcome"),
                icao=row.get("icao"),
                target=row.get("target"),
                bucket=row.get("bucket"),
                entry=row.get("entry_price_used"),
                maxp=row.get("max_future_price"),
                move=row.get("move_from_entry_to_max"),
                core_p=row.get("core_probability"),
                edge=row.get("core_minus_yes_edge"),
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
        "target",
        "bucket",
        "market_verdict",
        "core_probability",
        "entry_price_used",
        "core_minus_yes_edge",
        "max_future_price",
        "move_from_entry_to_max",
        "future_quote_points",
        "core_confidence",
        "heating_path",
        "ladder_ok",
        "ladder_blocker",
        "recent_lift_ok",
        "recent_lift_move",
        "recent_lift_points",
        "detected_at_utc",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_forward_core_evidence_board(
    *,
    core_vs_market_json: Path = CORE_VS_MARKET_JSON,
    journal_jsonl: Path = JOURNAL_JSONL,
    quote_history_dir: Path = QUOTE_HISTORY_DIR,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(core_vs_market_json=core_vs_market_json, journal_jsonl=journal_jsonl, quote_history_dir=quote_history_dir)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> int:
    payload = run_forward_core_evidence_board()
    s = payload["summary"]
    print(
        "forward_core_evidence_board "
        f"signals={s['signals']} new={s['new_signals_appended']} "
        f"clean={s['forward_core_clean']} developing={s['forward_core_developing']} died={s['forward_core_died']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
