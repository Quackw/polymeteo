#!/usr/bin/env python3
"""Paper replay using fast WU current facts before historical WU catches up."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_wu_only_lag_shadow as core


OUT = ROOT / "outputs"


def fast_facts(state: dict[str, Any], date: str) -> list[dict[str, Any]]:
    rows = []
    for station, value in (state.get("stations") or {}).items():
        if not isinstance(value, dict):
            continue
        if value.get("observed_local_date") != date or value.get("market_date") != date:
            continue
        maximum = core.fnum(value.get("local_day_max_native"))
        seen = core.parse_time(value.get("local_day_max_first_seen_utc"))
        if maximum is None or seen is None:
            continue
        rows.append(
            {
                "date": date,
                "station": station,
                "city": value.get("city"),
                "market_unit": value.get("native_unit"),
                "source_lag_override_status": core.WU_OVERRIDE,
                "official_source_status": "confirmed",
                "market_timing_status": value.get("market_timing_status"),
                "source_lag_official_bucket": maximum,
                "generated_at_utc": seen.isoformat(),
                "event_url": value.get("event_url"),
                "fast_fact_source": "wu_current_local_day_max",
                "historical_confirmation_status": value.get("historical_confirmation_status"),
                "next_bucket_at_fact": value.get("next_bucket"),
                "next_yes_price_at_fact": value.get("next_yes_price"),
                "quote_timestamp_at_fact": value.get("quote_timestamp_utc"),
            }
        )
    return rows


def relabel(state: dict[str, Any], rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    for case in (state.get("cases") or {}).values():
        if not isinstance(case, dict):
            continue
        case["schema_version"] = "wu_fast_lag_shadow_v1"
        case["strategy_id"] = "b06_wu_fast_lag"
        case["fact_status"] = "provisional_current_api_fact"
        case["requires_historical_confirmation"] = True
        case["decision_inputs"] = ["Wunderground current local-day maximum", "Polymarket order book"]
    for case in rows:
        case["strategy_id"] = "b06_wu_fast_lag"
    state["schema_version"] = "wu_fast_lag_shadow_state_v1"
    summary["policy"] = "Fast WU current fact versus lagging market; isolated paper/shadow only"
    summary["fact_status"] = "provisional_until_wu_history_confirmation"


def write(outputs: Path, date: str, state: dict[str, Any], rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    core.atomic_json(outputs / "wu_fast_lag_shadow_state.json", state)
    core.atomic_json(outputs / f"wu_fast_lag_shadow_{date}.json", {"summary": summary, "rows": rows})
    lines = [
        "# B06-WU Fast Lag", "",
        "Отдельная prospective paper-когорта: быстрый WU Current против задержки рынка.", "",
        f"- date: `{date}`",
        f"- daily/all cases: `{len(rows)}/{summary['all_cases']}`",
        f"- open/TP25: `{summary['open']}/{summary['closed_tp25_depth_proven']}`",
        f"- realized PnL: `${summary['realized_pnl_usd']}`",
        "- Telegram: `false`",
        "- orders: `false`", "",
        "Каждый факт позже должен быть подтверждён WU Historical. Модели не могут блокировать или менять направление.", "",
        "## Screening", "",
    ]
    lines.extend(f"- `{key}`: `{value}`" for key, value in sorted(summary["screening"].items()))
    (outputs / f"wu_fast_lag_shadow_{date}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--stake-usd", type=float, default=1.0)
    args = parser.parse_args()
    market_date = datetime.fromisoformat(args.date).date()
    facts = fast_facts(core.read_json(args.outputs / "wu_fast_current_state.json"), args.date)
    previous = core.read_json(args.outputs / "wu_fast_lag_shadow_state.json")
    book_paths = [
        args.outputs / "temperature_ladder_books" / f"books_{day.isoformat()}.jsonl"
        for day in (market_date - timedelta(days=1), market_date)
    ]
    books = core.select_relevant_books(book_paths, facts, previous, args.date)
    state, rows, summary = core.build(facts, books, previous, args.date, args.stake_usd)
    relabel(state, rows, summary)
    write(args.outputs, args.date, state, rows, summary)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
