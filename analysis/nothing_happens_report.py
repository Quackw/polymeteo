#!/usr/bin/env python3
import argparse
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from project_paths import BASE_DIR, data_file
from trading.project_trading import coerce_market_probability, parse_contract_key


SNAPSHOT_DIR = BASE_DIR / "data" / "backtest_snapshots"
STATS_FILE = BASE_DIR / "forecast_history.json"
DAY_STATE_FILE = data_file("day_state.json")
HISTORY_FILE = BASE_DIR / "data" / "nothing_happens_history.json"


def contract_anchor_temp(key: str) -> Optional[float]:
    parsed = parse_contract_key(key)
    if parsed is None:
        return None
    operator, value = parsed
    if operator == "below":
        return float(value) - 0.5
    if operator == "exceed":
        return float(value) + 0.5
    return float(value)


def market_implied_temp(odds: Dict[str, float]) -> Optional[float]:
    weighted = 0.0
    total_prob = 0.0
    for key, raw_price in (odds or {}).items():
        prob = coerce_market_probability(raw_price)
        anchor = contract_anchor_temp(str(key))
        if prob is None or anchor is None:
            continue
        weighted += prob * anchor
        total_prob += prob
    if total_prob <= 0:
        return None
    return weighted / total_prob


def market_favorite(odds: Dict[str, float]) -> Tuple[Optional[str], Optional[float]]:
    best_key = None
    best_prob = None
    for key, raw_price in (odds or {}).items():
        prob = coerce_market_probability(raw_price)
        if prob is None:
            continue
        if best_prob is None or prob > best_prob:
            best_key = str(key)
            best_prob = prob
    return best_key, best_prob


def load_final_max_map() -> Dict[Tuple[str, str], Dict[str, object]]:
    final_map: Dict[Tuple[str, str], Dict[str, object]] = {}

    if STATS_FILE.exists():
        stats = json.loads(STATS_FILE.read_text(encoding="utf-8"))
        for icao, items in stats.items():
            for item in items or []:
                date = item.get("date")
                real_max = item.get("real_max")
                if not date or real_max is None:
                    continue
                final_map[(icao, date)] = {
                    "final_max": float(real_max),
                    "provisional": False,
                    "source": "forecast_history",
                }

    if DAY_STATE_FILE.exists():
        day_state = json.loads(DAY_STATE_FILE.read_text(encoding="utf-8"))
        for icao, item in day_state.items():
            date = item.get("date")
            real_max = item.get("day_max")
            if not date or real_max is None:
                continue
            key = (icao, date)
            real_max = float(real_max)
            existing = final_map.get(key)
            if existing is None or real_max >= float(existing.get("final_max") or real_max):
                final_map[key] = {
                    "final_max": real_max,
                    "provisional": True,
                    "source": "day_state",
                }

    return final_map


def iter_snapshot_rows(dates: Optional[List[str]] = None) -> Iterable[dict]:
    if not SNAPSHOT_DIR.exists():
        return []
    paths = sorted(SNAPSHOT_DIR.glob("*.jsonl"))
    if dates:
        wanted = {f"{d}.jsonl" for d in dates}
        paths = [path for path in paths if path.name in wanted]
    for path in paths:
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    yield json.loads(line)


def score_nothing_happens_candidate(row: dict, final_max: float) -> Optional[dict]:
    current_temp = row.get("metar", {}).get("temp")
    our_forecast = row.get("forecast", {}).get("final_max")
    odds = row.get("market", {}).get("odds") or {}
    observed_day_max = row.get("observed", {}).get("day_max")

    if current_temp is None or our_forecast is None or not odds:
        return None

    current_temp = float(current_temp)
    our_forecast = float(our_forecast)
    final_max = max(
        float(final_max),
        current_temp,
        float(observed_day_max) if observed_day_max is not None else current_temp,
    )

    implied_temp = market_implied_temp(odds)
    favorite_label, favorite_prob = market_favorite(odds)
    if implied_temp is None or favorite_label is None or favorite_prob is None:
        return None

    actual_remaining = final_max - current_temp
    market_remaining = implied_temp - current_temp
    our_remaining = our_forecast - current_temp
    market_overpricing = market_remaining - actual_remaining

    if market_remaining < 1.0:
        return None
    if actual_remaining > 1.0:
        return None
    if our_remaining > 1.2:
        return None
    if market_overpricing < 0.8:
        return None

    score = market_overpricing + max(0.0, favorite_prob - 0.30) + max(0.0, 0.8 - actual_remaining)

    return {
        "timestamp_utc": row.get("timestamp_utc"),
        "local_date": row.get("local_date"),
        "local_time": row.get("local_time"),
        "icao": row.get("icao"),
        "city": row.get("city"),
        "current_temp": round(current_temp, 1),
        "our_forecast": round(our_forecast, 1),
        "final_max": round(final_max, 1),
        "market_implied_temp": round(implied_temp, 1),
        "favorite_label": favorite_label,
        "favorite_prob": round(favorite_prob, 3),
        "actual_remaining": round(actual_remaining, 1),
        "our_remaining": round(our_remaining, 1),
        "market_remaining": round(market_remaining, 1),
        "market_overpricing": round(market_overpricing, 1),
        "score": round(score, 2),
    }


def build_report(dates: Optional[List[str]] = None, limit: int = 15) -> dict:
    final_map = load_final_max_map()
    candidates: List[dict] = []
    by_day_city: Dict[Tuple[str, str], dict] = {}
    scanned = 0

    for row in iter_snapshot_rows(dates=dates):
        scanned += 1
        key = (row.get("icao"), row.get("local_date"))
        final_info = final_map.get(key)
        if not final_info:
            continue
        candidate = score_nothing_happens_candidate(row, final_info["final_max"])
        if not candidate:
            continue
        candidate["provisional"] = bool(final_info.get("provisional"))
        candidate["final_source"] = final_info.get("source")
        day_city_key = (candidate["icao"], candidate["local_date"])
        best = by_day_city.get(day_city_key)
        if best is None or candidate["score"] > best["score"]:
            by_day_city[day_city_key] = candidate

    candidates = sorted(by_day_city.values(), key=lambda item: item["score"], reverse=True)

    per_city = defaultdict(int)
    for item in candidates:
        per_city[item["icao"]] += 1

    scored_days = []
    hits = 0
    provisional_hits = 0
    for item in candidates:
        hit = item["actual_remaining"] <= 1.0
        record = {
            **item,
            "hit": hit,
            "classification": "hit" if hit else "miss",
        }
        scored_days.append(record)
        if item.get("provisional"):
            if hit:
                provisional_hits += 1
        elif hit:
            hits += 1

    return {
        "scanned_snapshots": scanned,
        "candidate_days": len(candidates),
        "resolved_candidate_days": sum(0 if item.get("provisional") else 1 for item in candidates),
        "resolved_hits": hits,
        "provisional_hits": provisional_hits,
        "history": scored_days,
        "top_candidates": candidates[:limit],
        "per_city_hits": dict(sorted(per_city.items())),
    }


def compact_history_rows(report: dict) -> List[dict]:
    rows = []
    for item in report.get("history", []):
        rows.append(
            {
                "date": item["local_date"],
                "icao": item["icao"],
                "city": item["city"],
                "timestamp_utc": item["timestamp_utc"],
                "local_time": item["local_time"],
                "current_temp": item["current_temp"],
                "our_forecast": item["our_forecast"],
                "market_implied_temp": item["market_implied_temp"],
                "final_max": item["final_max"],
                "market_overpricing": item["market_overpricing"],
                "favorite_label": item["favorite_label"],
                "favorite_prob": item["favorite_prob"],
                "score": item["score"],
                "hit": item["hit"],
                "classification": item["classification"],
                "provisional": bool(item.get("provisional")),
                "final_source": item.get("final_source"),
            }
        )
    return rows


def write_history(report: dict, path: Path = HISTORY_FILE) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "summary": {
            "scanned_snapshots": report["scanned_snapshots"],
            "candidate_days": report["candidate_days"],
            "resolved_candidate_days": report["resolved_candidate_days"],
            "resolved_hits": report["resolved_hits"],
            "provisional_hits": report["provisional_hits"],
            "hit_rate": round(
                report["resolved_hits"] / report["resolved_candidate_days"], 3
            ) if report["resolved_candidate_days"] else None,
            "per_city_hits": report["per_city_hits"],
        },
        "items": compact_history_rows(report),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def render_report(report: dict) -> str:
    lines = [
        "NOTHING HAPPENS REPORT",
        "",
        f"Snapshots scanned: {report['scanned_snapshots']}",
        f"Candidate days: {report['candidate_days']}",
    ]
    if report["resolved_candidate_days"]:
        lines.append(
            f"Resolved hit-rate: {report['resolved_hits']}/{report['resolved_candidate_days']} "
            f"({report['resolved_hits']/report['resolved_candidate_days']*100:.1f}%)"
        )
    if report["per_city_hits"]:
        city_bits = [f"{icao} {count}" for icao, count in report["per_city_hits"].items()]
        lines.append("Hits by city: " + " | ".join(city_bits))
    lines.append("")
    lines.append("Top calm-day opportunities:")

    if not report["top_candidates"]:
        lines.append("  none")
        return "\n".join(lines)

    for item in report["top_candidates"]:
        provisional = " provisional" if item.get("provisional") else ""
        lines.extend(
            [
                f"- {item['local_date']} {item['city']} | {item['local_time']}{provisional}",
                (
                    f"  T now {item['current_temp']:.1f}°C | market implied {item['market_implied_temp']:.1f}°C "
                    f"(+{item['market_remaining']:.1f}) | our forecast {item['our_forecast']:.1f}°C "
                    f"(+{item['our_remaining']:.1f}) | fact {item['final_max']:.1f}°C "
                    f"(+{item['actual_remaining']:.1f})"
                ),
                (
                    f"  Favorite market bucket: {item['favorite_label']} @ {item['favorite_prob']*100:.1f}% | "
                    f"overpricing +{item['market_overpricing']:.1f}°C | score {item['score']:.2f}"
                ),
            ]
        )

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Research report for calm intraday 'nothing happens' weather days.")
    parser.add_argument("--date", action="append", help="Snapshot UTC date file to scan, e.g. 2026-04-14")
    parser.add_argument("--limit", type=int, default=15, help="How many candidate days to print")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of text")
    parser.add_argument("--write-history", action="store_true", help="Save compact history to data/nothing_happens_history.json")
    args = parser.parse_args()

    report = build_report(dates=args.date, limit=args.limit)
    if args.write_history:
        path = write_history(report)
        if not args.json:
            print(f"History saved: {path}")
            print("")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_report(report))


if __name__ == "__main__":
    main()
