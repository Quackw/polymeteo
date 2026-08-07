#!/usr/bin/env python3
"""Estimate whether today's maximum stops now or advances by one/two steps.

Research-only companion to Heating Strength Radar. It reads captured weather
snapshots causally and never influences Telegram, orders, or strategy state.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path(__file__).resolve().parents[1]))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.build_heating_strength_remaining_gain_radar import (
    BOOK_DIR,
    SAFETY,
    atomic_json,
    heating_features,
    observation_from_row,
    parse_time,
    snapshot_key,
)


OUT = ROOT / "outputs"
REPORT_JSON = OUT / "heating_ceiling_peak_radar.json"
REPORT_MD = OUT / "heating_ceiling_peak_radar.md"
JOURNAL_JSONL = OUT / "heating_ceiling_peak_journal.jsonl"
MAX_AGE_MINUTES = 35.0


def _softmax(scores: dict[str, float]) -> dict[str, float]:
    top = max(scores.values())
    weights = {key: math.exp(value - top) for key, value in scores.items()}
    total = sum(weights.values())
    return {key: round(value / total, 4) for key, value in weights.items()}


def estimate_ceiling(observations: list[dict[str, Any]]) -> dict[str, Any]:
    """Return causal stop/+1/+2 probabilities and an explicit confidence grade."""
    latest = observations[-1]
    heating = heating_features(observations)
    slopes = heating["slopes_native_per_hour"]
    short = slopes.get("30") if slopes.get("30") is not None else slopes.get("15")
    long = slopes.get("120") if slopes.get("120") is not None else slopes.get("60")
    step = 1.0 if latest["unit"] == "C" else 2.0
    remaining = latest.get("remaining_gain")
    reasons: list[str] = []
    missing: list[str] = []
    score = {"stop_now": 0.0, "plus_one": 0.0, "plus_two": 0.0}

    if short is None:
        missing.append("short_temperature_slope")
    elif short <= 0:
        score["stop_now"] += 2.4
        reasons.append("temperature_flat_or_falling")
    elif short >= 1.25 * step:
        score["plus_one"] += 1.8
        score["plus_two"] += 1.1
        reasons.append("strong_recent_heating")
    else:
        score["plus_one"] += 0.9
        reasons.append("positive_recent_heating")

    if short is not None and long is not None:
        if short < long * 0.45:
            score["stop_now"] += 1.6
            reasons.append("heating_decelerating")
        elif short > long * 1.2:
            score["plus_two"] += 0.7
            reasons.append("heating_accelerating")
    else:
        missing.append("slope_deceleration")

    if remaining is None:
        missing.append("remaining_gain")
    elif remaining <= 0.25 * step:
        score["stop_now"] += 2.0
        reasons.append("remaining_gain_exhausted")
    elif remaining < 1.35 * step:
        score["plus_one"] += 1.5
        reasons.append("remaining_gain_supports_one_step")
    elif remaining < 2.0 * step:
        score["plus_one"] += 1.0
        score["plus_two"] += 1.8
        reasons.append("remaining_gain_supports_two_steps")
    else:
        score["plus_one"] += 0.8
        score["plus_two"] += 2.6
        reasons.append("remaining_gain_clearly_supports_two_steps")

    phase = latest.get("phase")
    if phase in {"past_peak", "closeout", "ended"}:
        score["stop_now"] += 2.5
        reasons.append("day_phase_past_peak")
    elif phase == "near_peak":
        score["stop_now"] += 0.7
        score["plus_one"] += 0.5
        reasons.append("near_peak_transition")
    elif phase in {"morning_build", "afternoon_build"}:
        score["plus_one"] += 0.9
        reasons.append("active_heating_phase")
    else:
        missing.append("day_phase")

    cloud = latest.get("cloud")
    if cloud in {"BKN", "OVC"}:
        score["stop_now"] += 0.9
        reasons.append("substantial_cloud_cover")
    elif cloud in {"CLR", "SKC", "FEW"}:
        score["plus_one"] += 0.5
        reasons.append("limited_cloud_cover")
    else:
        missing.append("cloud_state")

    phenomena = {str(item).upper() for item in latest.get("phenomena") or []}
    if phenomena.intersection({"RA", "SHRA", "TS", "TSRA", "DZ"}):
        score["stop_now"] += 2.2
        reasons.append("cooling_or_convective_phenomena")

    wind = latest.get("wind_knots")
    if wind is None:
        missing.append("wind_speed")
    elif wind >= 18:
        score["stop_now"] += 0.5
        reasons.append("strong_wind_limits_simple_heating_case")

    age = latest.get("age_minutes")
    trustworthy = (
        age is not None
        and -5 <= age <= MAX_AGE_MINUTES
        and latest.get("verification_ready") is True
    )
    probabilities = _softmax(score)
    winner = max(probabilities, key=probabilities.get)
    known_core = 5 - sum(name in missing for name in (
        "short_temperature_slope", "remaining_gain", "day_phase", "cloud_state", "wind_speed"
    ))
    confidence = "high" if trustworthy and known_core >= 4 and probabilities[winner] >= 0.62 else (
        "medium" if trustworthy and known_core >= 3 else "low"
    )
    return {
        **SAFETY,
        "observed_maximum": latest.get("observed_max"),
        "market_unit": latest.get("unit"),
        "ceiling_call": winner,
        "probabilities": probabilities,
        "confidence": confidence,
        "scores": {key: round(value, 3) for key, value in score.items()},
        "reasons": reasons,
        "missing_evidence": sorted(set(missing)),
        "heating_strength": heating.get("heating_strength"),
        "heating_score": heating.get("heating_score"),
        "slopes_native_per_hour": slopes,
        "remaining_gain": remaining,
        "observation_at_utc": latest["at"].isoformat(),
    }


def stream_estimates(paths: Iterable[Path], tail_bytes: int | None = None) -> list[dict[str, Any]]:
    histories: dict[tuple[str, str], deque[dict[str, Any]]] = defaultdict(lambda: deque(maxlen=160))
    seen: set[tuple[str, str, str]] = set()
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for path in paths:
        if not path.exists():
            continue
        with path.open("rb") as handle:
            if tail_bytes and path.stat().st_size > tail_bytes:
                handle.seek(path.stat().st_size - tail_bytes)
                handle.readline()
            for raw in handle:
                try:
                    row = json.loads(raw.decode("utf-8", errors="replace"))
                except json.JSONDecodeError:
                    continue
                station, market_date, observation_id = snapshot_key(row)
                observation = observation_from_row(row)
                identity = (station, market_date, observation_id)
                if not station or not market_date or observation is None or identity in seen:
                    continue
                seen.add(identity)
                history = histories[(station, market_date)]
                history.append(observation)
                if len(history) < 2:
                    continue
                estimate = estimate_ceiling(list(history))
                latest[(station, market_date)] = {
                    "estimate_key": f"{station}|{market_date}|{estimate['observation_at_utc']}",
                    "station": station,
                    "city": row.get("city"),
                    "market_date": market_date,
                    "captured_at_utc": row.get("captured_at_utc"),
                    **estimate,
                }
    return sorted(latest.values(), key=lambda row: row["observation_at_utc"], reverse=True)


def append_journal(path: Path, rows: list[dict[str, Any]]) -> int:
    known: set[str] = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                known.add(str(json.loads(line).get("estimate_key") or ""))
            except json.JSONDecodeError:
                pass
    new = [row for row in rows if row["estimate_key"] not in known]
    if new:
        with path.open("a", encoding="utf-8") as handle:
            for row in new:
                handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return len(new)


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Heating Ceiling / Peak Radar", "",
        "Исследовательская оценка: остановка на текущем максимуме или продолжение на +1/+2.",
        "Рабочие решения, Telegram и ордера не меняются.", "",
        f"- городо-дней: `{payload['summary']['city_day_count']}`",
        f"- высокая уверенность: `{payload['summary']['high_confidence_count']}`",
        f"- новых записей: `{payload['summary']['new_journal_rows']}`", "",
        "| UTC | Город | Max | Оценка | Stop | +1 | +2 | Уверенность |",
        "|---|---|---:|---|---:|---:|---:|---|",
    ]
    for row in payload["latest_estimates"][:60]:
        p = row["probabilities"]
        lines.append(
            f"| {row['observation_at_utc']} | {row.get('city')} | {row.get('observed_maximum')}"
            f"{row.get('market_unit')} | {row['ceiling_call']} | {p['stop_now']:.1%} | "
            f"{p['plus_one']:.1%} | {p['plus_two']:.1%} | {row['confidence']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--books", action="append", type=Path)
    parser.add_argument("--date")
    parser.add_argument("--tail-bytes", type=int, default=256 * 1024 * 1024)
    parser.add_argument("--no-journal", action="store_true")
    args = parser.parse_args()
    paths = args.books or ([BOOK_DIR / f"books_{args.date}.jsonl"] if args.date else sorted(BOOK_DIR.glob("books_*.jsonl"))[-1:])
    rows = stream_estimates(paths, tail_bytes=args.tail_bytes)
    new_rows = 0 if args.no_journal else append_journal(JOURNAL_JSONL, rows)
    payload = {
        **SAFETY,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "input_files": [str(path) for path in paths],
        "summary": {
            "city_day_count": len(rows),
            "high_confidence_count": sum(row["confidence"] == "high" for row in rows),
            "stop_count": sum(row["ceiling_call"] == "stop_now" for row in rows),
            "plus_one_count": sum(row["ceiling_call"] == "plus_one" for row in rows),
            "plus_two_count": sum(row["ceiling_call"] == "plus_two" for row in rows),
            "new_journal_rows": new_rows,
        },
        "latest_estimates": rows,
    }
    atomic_json(REPORT_JSON, payload)
    REPORT_MD.write_text(render_markdown(payload), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
