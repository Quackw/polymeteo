#!/usr/bin/env python3
"""Compare the next exact degree with one degree higher in shadow mode.

The decision uses only the WU progression event and the latest ladder book at
or before that event.  It never sends Telegram messages or orders.
"""
from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
MAX_BOOK_LAG_SECONDS = 360


def number(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "", "None") else None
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
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def read_jsonl(paths: Iterable[Path]) -> Iterable[dict[str, Any]]:
    for path in paths:
        if not path.exists():
            continue
        with path.open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict):
                    yield row


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def candidate_score(book: dict[str, Any], observed: float, remaining: float | None) -> tuple[float, dict[str, float]]:
    target = number(book.get("bucket_c_normalized") or book.get("bucket_c"))
    ask = number(book.get("best_ask"))
    bid = number(book.get("best_bid"))
    if target is None or ask is None:
        return -999.0, {"invalid": -999.0}
    gap = target - observed
    probability = number(((book.get("model_features") or {}).get("exact_bucket_probability") or {}).get("probability"))
    components: dict[str, float] = {}
    components["distance"] = 26.0 if abs(gap - 1.0) < 0.25 else 10.0 if abs(gap - 2.0) < 0.25 else -40.0
    if remaining is None:
        components["remaining_gain"] = 0.0
    elif remaining >= gap + 0.35:
        components["remaining_gain"] = 20.0
    elif remaining >= gap - 0.25:
        components["remaining_gain"] = 12.0
    else:
        components["remaining_gain"] = -18.0
    components["model_probability"] = round(min(25.0, max(0.0, (probability or 0.0) * 100.0)), 3)
    if ask <= 0.03:
        components["entry_value"] = 9.0
    elif ask <= 0.12:
        components["entry_value"] = 12.0
    elif ask <= 0.25:
        components["entry_value"] = 6.0
    else:
        components["entry_value"] = 0.0
    ratio = (bid / ask) if bid is not None and ask > 0 else 0.0
    components["book"] = 10.0 if ratio >= 0.6 else 5.0 if ratio >= 0.25 else 0.0
    return round(sum(components.values()), 3), components


def build(events: list[dict[str, Any]], books: Iterable[dict[str, Any]], generated_at: datetime) -> dict[str, Any]:
    usable_events: list[dict[str, Any]] = []
    for event in events:
        opened = parse_time(event.get("opened_at_utc"))
        observed = number(event.get("observed_max_c"))
        if opened is None or observed is None or str(event.get("side")) != "YES":
            continue
        usable_events.append({**event, "_opened": opened, "_observed": observed})

    lookup: dict[tuple[str, str, int], list[dict[str, Any]]] = defaultdict(list)
    for event in usable_events:
        for offset in (1, 2):
            lookup[(str(event.get("station")), str(event.get("date")), int(round(event["_observed"] + offset)))].append(event)

    snapshots: dict[tuple[str, str, str], dict[str, Any]] = {}
    later_bids: dict[tuple[str, str, str], float] = {}
    for book in books:
        if str(book.get("side")) != "YES":
            continue
        captured = parse_time(book.get("captured_at_utc"))
        target = number(book.get("bucket_c_normalized") or book.get("bucket_c"))
        station, date = str(book.get("icao") or ""), str(book.get("local_date") or "")
        if captured is None or target is None:
            continue
        matching = lookup.get((station, date, int(round(target))), [])
        for event in matching:
            event_key = str(event.get("candidate_key"))
            token = str(book.get("token_id") or "")
            key = (event_key, token, str(int(round(target))))
            lag = (event["_opened"] - captured).total_seconds()
            if 0 <= lag <= MAX_BOOK_LAG_SECONDS:
                prior = snapshots.get(key)
                if prior is None or captured > prior["_captured"]:
                    snapshots[key] = {**book, "_captured": captured, "_lag": lag}
            if captured >= event["_opened"]:
                bid = number(book.get("best_bid"))
                if bid is not None:
                    later_bids[key] = max(later_bids.get(key, 0.0), bid)

    decisions: list[dict[str, Any]] = []
    for event in usable_events:
        choices: list[dict[str, Any]] = []
        for offset in (1, 2):
            target = int(round(event["_observed"] + offset))
            matches = [(key, book) for key, book in snapshots.items() if key[0] == str(event.get("candidate_key")) and key[2] == str(target)]
            if not matches:
                continue
            key, book = max(matches, key=lambda item: item[1]["_captured"])
            score, components = candidate_score(book, event["_observed"], number(event.get("remaining_gain_at_event")))
            ask = number(book.get("best_ask"))
            max_bid = later_bids.get(key)
            gross_pnl = ((max_bid / ask) - 1.0) if ask and max_bid is not None else None
            choices.append({
                "target_bucket": target, "offset_c": offset, "token_id": key[1],
                "book_at_utc": book["_captured"].isoformat(), "book_lag_seconds": round(book["_lag"], 3),
                "entry_ask": ask, "entry_bid": number(book.get("best_bid")), "max_later_bid": max_bid,
                "max_gross_pnl_per_1usd": round(gross_pnl, 6) if gross_pnl is not None else None,
                "score": score, "score_components": components,
            })
        choices.sort(key=lambda row: (-row["score"], row["offset_c"]))
        selected = choices[0] if choices else None
        decisions.append({
            "decision_key": event.get("candidate_key"), "station": event.get("station"), "city": event.get("city"),
            "date": event.get("date"), "decision_at_utc": event["_opened"].isoformat(),
            "observed_max_c": event["_observed"], "remaining_gain_c": number(event.get("remaining_gain_at_event")),
            "choices": choices, "selected_target_bucket": selected.get("target_bucket") if selected else None,
            "selected_score": selected.get("score") if selected else None,
            "decision": "selected_best_pre_entry_degree" if selected else "missing_synchronized_books",
        })

    complete = [row for row in decisions if len(row["choices"]) == 2]
    return {
        "schema_version": "degree_choice_shadow_v1", "generated_at_utc": generated_at.isoformat(),
        "name_ru": "Выбор между ближайшим и ещё одним градусом",
        "policy": "Shadow only; synchronized pre-entry books; one selected degree per WU progression event; no Telegram or orders",
        "summary": {"events": len(decisions), "complete_comparisons": len(complete), "missing_comparisons": len(decisions) - len(complete)},
        "rows": decisions, "paper_only": True, "telegram_permission": False, "order_permission": False, "live_permission": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--recent-book-days", type=int, default=3)
    args = parser.parse_args()
    source = read_json(args.outputs / "confirmed_heating_cheap_next_degree_scorecard.json")
    events = source.get("rows") if isinstance(source.get("rows"), list) else []
    today = datetime.now(timezone.utc).date()
    paths = [args.outputs / "temperature_ladder_books" / f"books_{today - timedelta(days=days)}.jsonl" for days in range(args.recent_book_days)]
    report = build(events, read_jsonl(paths), datetime.now(timezone.utc).replace(microsecond=0))
    atomic_json(args.outputs / "degree_choice_shadow.json", report)
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
