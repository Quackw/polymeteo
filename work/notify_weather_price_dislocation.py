#!/usr/bin/env python3
"""Observe sharp executable price dislocations without changing trade gates.

The watcher is deliberately independent from READY, paper positions, live
orders, risk and settlement.  It reads append-only order-book evidence,
compares the current bucket with its nearest neighbour and adds weather
context.  This observer is permanently shadow-only: every detected event is
journalled and this module has no Telegram delivery path.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    from work.notify_weather_ready_telegram import load_env_file
except ModuleNotFoundError:  # Direct execution from /opt/.../work.
    from notify_weather_ready_telegram import load_env_file


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path.cwd()))
OUT = ROOT / "outputs"
STATE_PATH = OUT / "weather_price_dislocation_state.json"
JOURNAL_PATH = OUT / "weather_price_dislocation_journal.jsonl"
BOOK_DIRS = (
    OUT / "temperature_ladder_books",
    OUT / "us_temperature_ladder_books",
)
FIFTH_LAYER_JOURNAL = OUT / "aviation_weather_enriched_v1" / "journal.jsonl"

LOOKBACK_MIN = float(os.environ.get("WEATHER_DISLOCATION_LOOKBACK_MIN", "35"))
MAX_NEIGHBOUR_AGE_MIN = float(os.environ.get("WEATHER_DISLOCATION_NEIGHBOUR_AGE_MIN", "7"))
MAX_WEATHER_AGE_MIN = float(os.environ.get("WEATHER_DISLOCATION_MAX_WEATHER_AGE_MIN", "10"))
MIN_BID_DROP = float(os.environ.get("WEATHER_DISLOCATION_MIN_BID_DROP", "0.35"))
MIN_ASK_DROP = float(os.environ.get("WEATHER_DISLOCATION_MIN_ASK_DROP", "0.20"))
MAX_CURRENT_ASK = float(os.environ.get("WEATHER_DISLOCATION_MAX_CURRENT_ASK", "0.45"))
MIN_REFERENCE_BID = float(os.environ.get("WEATHER_DISLOCATION_MIN_REFERENCE_BID", "0.45"))
MIN_NEIGHBOUR_BID = float(os.environ.get("WEATHER_DISLOCATION_MIN_NEIGHBOUR_BID", "0.25"))
MIN_NEIGHBOUR_GAIN = float(os.environ.get("WEATHER_DISLOCATION_MIN_NEIGHBOUR_GAIN", "0.15"))
SEED_BYTES = int(os.environ.get("WEATHER_DISLOCATION_SEED_BYTES", str(64 * 1024 * 1024)))


def require_shadow_only_runtime() -> None:
    """Fail closed if an obsolete deployment tries to enable Telegram."""
    raw = os.environ.get("WEATHER_DISLOCATION_TELEGRAM_ENABLED", "false")
    if str(raw).strip().lower() not in {"", "0", "false", "no", "off"}:
        raise RuntimeError(
            "price-dislocation observer is shadow-only; "
            "WEATHER_DISLOCATION_TELEGRAM_ENABLED must remain false"
        )


def parse_time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def book_files(run_date: str) -> list[Path]:
    paths: list[Path] = []
    for directory in BOOK_DIRS:
        candidate = directory / f"books_{run_date}.jsonl"
        if candidate.exists():
            paths.append(candidate)
    return paths


def read_incremental(path: Path, state: dict[str, Any], *, prime: bool) -> list[dict[str, Any]]:
    key = str(path)
    file_state = state.setdefault("files", {}).setdefault(key, {})
    size = path.stat().st_size
    old_size = int(file_state.get("size") or 0)
    offset = int(file_state.get("offset") or 0)
    if offset > size or old_size > size:
        offset = 0
    first_read = not file_state
    if first_read or offset == 0:
        offset = max(0, size - SEED_BYTES)
    rows: list[dict[str, Any]] = []
    with path.open("rb") as handle:
        handle.seek(offset)
        if offset:
            handle.readline()
        while True:
            raw = handle.readline()
            if not raw:
                break
            try:
                row = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(row, dict):
                compact = compact_book(row)
                if compact:
                    rows.append(compact)
        file_state["offset"] = handle.tell()
    file_state["size"] = size
    file_state["primed"] = bool(prime or file_state.get("primed"))
    return rows


def compact_book(row: dict[str, Any]) -> dict[str, Any] | None:
    if str(row.get("side") or "").upper() != "YES":
        return None
    captured = parse_time(row.get("captured_at_utc") or row.get("received_at_utc"))
    bid = number(row.get("best_bid"))
    ask = number(row.get("best_ask"))
    bucket = number(row.get("bucket_c_normalized") or row.get("bucket_c"))
    if captured is None or bucket is None or (bid is None and ask is None):
        return None
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    return {
        "captured_at_utc": captured.isoformat(),
        "event_slug": str(row.get("event_slug") or ""),
        "event_url": str(row.get("event_url") or ""),
        "token_id": str(row.get("token_id") or ""),
        "icao": str(row.get("icao") or "").upper(),
        "city": str(row.get("city") or ""),
        "local_date": str(row.get("local_date") or ""),
        "bucket_label": str(row.get("bucket_label") or row.get("bucket_c") or ""),
        "bucket": bucket,
        "market_unit": str(row.get("market_unit") or "C"),
        "best_bid": bid,
        "best_ask": ask,
        "bid_depth_usd": number(row.get("bid_depth_usd")) or 0.0,
        "ask_depth_usd": number(row.get("ask_depth_usd")) or 0.0,
        "fill_1usd": fill,
        "book_hash": str(row.get("book_hash") or ""),
    }


def latest_weather_rows(path: Path = FIFTH_LAYER_JOURNAL, tail_bytes: int = 8 * 1024 * 1024) -> dict[tuple[str, str], dict[str, Any]]:
    if not path.exists():
        return {}
    size = path.stat().st_size
    with path.open("rb") as handle:
        handle.seek(max(0, size - tail_bytes))
        data = handle.read()
    if size > tail_bytes:
        data = data.split(b"\n", 1)[-1]
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for raw in data.splitlines():
        try:
            row = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        key = (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""))
        if not all(key):
            continue
        if str(row.get("recorded_at_utc") or "") >= str(latest.get(key, {}).get("recorded_at_utc") or ""):
            latest[key] = row
    return latest


def weather_context(row: dict[str, Any] | None) -> dict[str, Any]:
    if not row:
        return {"summary": "нет свежего вывода пятого слоя", "flags": []}
    snapshot = row.get("weather_snapshot") if isinstance(row.get("weather_snapshot"), dict) else {}
    decision = row.get("decision") if isinstance(row.get("decision"), dict) else {}
    current = number(snapshot.get("current_temp_c"))
    maximum = number(snapshot.get("observed_max_c"))
    flags = snapshot.get("source_conflict_flags") or row.get("source_conflict_flags") or []
    if not isinstance(flags, list):
        flags = [str(flags)]
    pieces = []
    if current is not None:
        pieces.append(f"сейчас {current:g}°C")
    if maximum is not None:
        pieces.append(f"максимум {maximum:g}°C")
    verdict = {
        "HEATING_CONTINUES": "прогрев продолжается",
        "HEATING_LIMITED": "прогрев ограничен",
        "COOLING_STARTED": "началось охлаждение",
        "UNCERTAIN": "погода неустойчива",
    }.get(str(decision.get("verdict") or ""), "вывод не определён")
    return {
        "summary": "; ".join([verdict, *pieces]),
        "flags": [str(flag) for flag in flags if flag],
        "current_temp_c": current,
        "observed_max_c": maximum,
        "recorded_at_utc": row.get("recorded_at_utc"),
    }


def event_key(row: dict[str, Any], reference: dict[str, Any]) -> str:
    return "|".join(
        [
            row["event_slug"],
            row["bucket_label"],
            reference["captured_at_utc"][:16],
        ]
    )


def find_events(
    rows: list[dict[str, Any]],
    weather: dict[tuple[str, str], dict[str, Any]],
    sent_keys: set[str] | None = None,
) -> list[dict[str, Any]]:
    sent_keys = sent_keys or set()
    by_event: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for raw in rows:
        compact = compact_book(raw) if "captured_at_utc" not in raw or "bucket" not in raw else raw
        if compact:
            by_event[compact["event_slug"]].append(compact)
    events: list[dict[str, Any]] = []
    for event_rows in by_event.values():
        event_rows.sort(key=lambda item: item["captured_at_utc"])
        by_token: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in event_rows:
            by_token[row["token_id"]].append(row)
        latest_by_token = {token: values[-1] for token, values in by_token.items()}
        for token, history in by_token.items():
            current = history[-1]
            current_time = parse_time(current["captured_at_utc"])
            if current_time is None or current.get("best_bid") is None or current.get("best_ask") is None:
                continue
            cutoff = current_time - timedelta(minutes=LOOKBACK_MIN)
            prior = [
                point
                for point in history[:-1]
                if (parse_time(point["captured_at_utc"]) or current_time) >= cutoff
                and point.get("best_bid") is not None
                and point.get("best_ask") is not None
            ]
            if not prior:
                continue
            reference = max(prior, key=lambda point: point["best_bid"])
            bid_drop = reference["best_bid"] - current["best_bid"]
            ask_drop = reference["best_ask"] - current["best_ask"]
            fill = current.get("fill_1usd") if isinstance(current.get("fill_1usd"), dict) else {}
            if (
                reference["best_bid"] < MIN_REFERENCE_BID
                or bid_drop < MIN_BID_DROP
                or ask_drop < MIN_ASK_DROP
                or current["best_ask"] > MAX_CURRENT_ASK
                or fill.get("fully_filled") is not True
            ):
                continue
            neighbours = []
            for neighbour_token, neighbour in latest_by_token.items():
                if neighbour_token == token:
                    continue
                neighbour_time = parse_time(neighbour["captured_at_utc"])
                if neighbour_time is None or abs((current_time - neighbour_time).total_seconds()) > MAX_NEIGHBOUR_AGE_MIN * 60:
                    continue
                distance = abs(neighbour["bucket"] - current["bucket"])
                if 0 < distance <= 1.2:
                    neighbours.append((distance, neighbour_token, neighbour))
            if not neighbours:
                continue
            _, neighbour_token, neighbour = min(neighbours)
            neighbour_history = by_token[neighbour_token]
            reference_time = parse_time(reference["captured_at_utc"]) or current_time
            aligned_neighbour_history = [
                point
                for point in neighbour_history[:-1]
                if point.get("best_bid") is not None
                and abs(
                    (
                        (parse_time(point["captured_at_utc"]) or reference_time)
                        - reference_time
                    ).total_seconds()
                )
                <= 90
            ]
            if not aligned_neighbour_history:
                continue
            old_neighbour = min(
                aligned_neighbour_history,
                key=lambda point: abs(
                    (
                        (parse_time(point["captured_at_utc"]) or reference_time)
                        - reference_time
                    ).total_seconds()
                ),
            )
            old_neighbour_bid = old_neighbour["best_bid"]
            neighbour_gain = (neighbour.get("best_bid") or 0.0) - old_neighbour_bid
            if (neighbour.get("best_bid") or 0.0) < MIN_NEIGHBOUR_BID or neighbour_gain < MIN_NEIGHBOUR_GAIN:
                continue
            if not all(
                point.get("book_hash")
                for point in (reference, current, old_neighbour, neighbour)
            ):
                continue
            context = weather_context(weather.get((current["icao"], current["local_date"])))
            weather_time = parse_time(context.get("recorded_at_utc"))
            weather_fresh = (
                weather_time is not None
                and abs((current_time - weather_time).total_seconds())
                <= MAX_WEATHER_AGE_MIN * 60
            )
            weather_disputed = bool(context.get("flags")) or (
                context.get("observed_max_c") is not None
                and context["observed_max_c"] > current["bucket"]
            )
            if not weather_fresh or not weather_disputed:
                continue
            key = event_key(current, reference)
            if key in sent_keys:
                continue
            events.append(
                {
                    "schema_version": 1,
                    "event": "sharp_price_dislocation",
                    "event_key": key,
                    "detected_at_utc": datetime.now(timezone.utc).isoformat(),
                    "city": current["city"],
                    "icao": current["icao"],
                    "local_date": current["local_date"],
                    "event_slug": current["event_slug"],
                    "event_url": current["event_url"],
                    "bucket": current["bucket_label"],
                    "reference": reference,
                    "current": current,
                    "bid_drop": round(bid_drop, 6),
                    "ask_drop": round(ask_drop, 6),
                    "neighbour": neighbour,
                    "neighbour_reference": old_neighbour,
                    "neighbour_gain": round(neighbour_gain, 6),
                    "weather": context,
                    "safety": {
                        "ready": False,
                        "opens_position": False,
                        "changes_trade_filters": False,
                        "observation_only": True,
                    },
                }
            )
    events.sort(key=lambda item: item["current"]["captured_at_utc"])
    return events


def price(value: Any) -> str:
    number_value = number(value)
    return "?" if number_value is None else f"{number_value * 100:.1f}¢"


def build_message(event: dict[str, Any]) -> str:
    reference = event["reference"]
    current = event["current"]
    neighbour = event["neighbour"]
    weather = event["weather"]
    fill = current.get("fill_1usd") if isinstance(current.get("fill_1usd"), dict) else {}
    flags = weather.get("flags") or []
    lines = [
        "⚠️ Спорный погодный переворот цены — наблюдение, НЕ READY",
        "",
        str(event.get("city") or ""),
        f"Корзина: {event.get('bucket')} {current.get('market_unit')}",
        f"Bid: {price(reference.get('best_bid'))} → {price(current.get('best_bid'))}",
        f"Ask: {price(reference.get('best_ask'))} → {price(current.get('best_ask'))}",
        f"Покупка $1 по стакану: {price(fill.get('avg_price'))}",
        (
            f"Соседняя корзина {neighbour.get('bucket_label')}: "
            f"bid {price(neighbour.get('best_bid'))}, ask {price(neighbour.get('best_ask'))}"
        ),
        "",
        f"Погода: {weather.get('summary')}",
    ]
    if flags:
        lines.append("Спорные признаки: " + ", ".join(flags[:4]))
    lines.extend(
        [
            "",
            "Падение цены совпало со спорной погодной отметкой; причина ещё не доказана.",
            "Это отдельное наблюдение о возможном перевороте.",
            "Оно не разрешает покупку, не является READY и не отправляет ордер.",
        ]
    )
    if event.get("event_url"):
        lines.extend(["", str(event["event_url"])])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now().astimezone().date().isoformat())
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--prime", action="store_true")
    parser.add_argument("--replay", type=Path)
    args = parser.parse_args()

    load_env_file()
    require_shadow_only_runtime()
    state = read_json(STATE_PATH)
    sent_keys = set(state.get("sent_keys") or [])
    if args.replay:
        raw_rows = [
            json.loads(line)
            for line in args.replay.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    else:
        raw_rows = []
        for path in book_files(args.date):
            raw_rows.extend(read_incremental(path, state, prime=args.prime))
    history = state.get("history") if isinstance(state.get("history"), list) else []
    compact_rows = []
    for raw in raw_rows:
        compact = raw if "bucket" in raw and "captured_at_utc" in raw else compact_book(raw)
        if compact:
            compact_rows.append(compact)
    combined = [*history, *compact_rows]
    newest = max((parse_time(row.get("captured_at_utc")) for row in combined), default=None)
    if newest:
        history_cutoff = newest - timedelta(minutes=LOOKBACK_MIN + 10)
        combined = [
            row
            for row in combined
            if (parse_time(row.get("captured_at_utc")) or newest) >= history_cutoff
        ]
    events = [] if args.prime else find_events(combined, latest_weather_rows(), sent_keys)
    for event in events:
        message = build_message(event)
        record = {
            **event,
            "message": message,
            "delivery_mode": "shadow_only",
            "telegram_attempted": False,
            "telegram_ok": None,
        }
        append_jsonl(JOURNAL_PATH, record)
    state.update(
        {
            "schema_version": 1,
            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            "history": combined,
            "sent_keys": sorted(sent_keys)[-2000:],
            "last_detected": len(events),
            "last_delivered": 0,
            "safety": {
                "ready_unchanged": True,
                "orders_unchanged": True,
                "risk_unchanged": True,
                "telegram_sent": False,
                "delivery_mode": "shadow_only",
            },
        }
    )
    if not args.replay:
        write_json(STATE_PATH, state)
    print(
        json.dumps(
            {
                "detected": len(events),
                "delivered": 0,
                "delivery_mode": "shadow_only",
                "prime": args.prime,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
