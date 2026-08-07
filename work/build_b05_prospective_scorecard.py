#!/usr/bin/env python3
"""Score only B05 cases detected after the frozen prospective start."""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_b05_b06_contradiction_replay as replay


def read(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def build(config: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
    started = replay.parse_time(config.get("started_at_utc"))
    if started is None:
        raise ValueError("cohort started_at_utc is invalid")
    rows = []
    for row in source.get("rows", []):
        if not isinstance(row, dict):
            continue
        detected = replay.parse_time(row.get("detected_at_utc"))
        if detected is not None and detected >= started:
            rows.append(row)

    resolved = []
    daily: dict[str, list[float]] = defaultdict(list)
    cities = set()
    for row in rows:
        outcome = row.get("no_outcome") if isinstance(row.get("no_outcome"), dict) else {}
        value = replay.fnum(outcome.get("hold_rule_contribution_usd"))
        if outcome.get("status") != "resolved" or value is None:
            continue
        resolved.append(value)
        daily[str(row.get("date") or "UNKNOWN")].append(value)
        cities.add(str(row.get("city") or row.get("station") or "UNKNOWN"))

    total = round(sum(resolved), 6)
    without_best_case = round(total - max(resolved), 6) if resolved else 0.0
    daily_totals = {day: round(sum(values), 6) for day, values in sorted(daily.items())}
    without_best_day = round(min((total - value for value in daily_totals.values()), default=0.0), 6)
    gate = config.get("promotion_gate") if isinstance(config.get("promotion_gate"), dict) else {}
    checks = {
        "minimum_resolved_cases": len(resolved) >= int(gate.get("minimum_resolved_cases") or 20),
        "minimum_market_dates": len(daily_totals) >= int(gate.get("minimum_market_dates") or 3),
        "minimum_cities": len(cities) >= int(gate.get("minimum_cities") or 5),
        "positive_after_fees": total > 0,
        "positive_without_best_case": without_best_case > 0,
        "positive_without_best_day": without_best_day > 0,
    }
    passed = all(checks.values())
    return {
        "schema_version": "b05_narrow_contradiction_scorecard_v1",
        "cohort_id": config.get("cohort_id"),
        "started_at_utc": config.get("started_at_utc"),
        "status": "RESEARCH_GATE_PASSED" if passed else "COLLECTING_PROSPECTIVE_SAMPLE",
        "prospective_cases": len(rows),
        "resolved_cases": len(resolved),
        "unresolved_cases": len(rows) - len(resolved),
        "market_dates": len(daily_totals),
        "cities": len(cities),
        "saved_no_losses": sum(value > 0 for value in resolved),
        "blocked_no_winners": sum(value < 0 for value in resolved),
        "hold_rule_result_usd": total,
        "result_without_best_case_usd": without_best_case,
        "result_without_best_day_usd": without_best_day,
        "daily_result_usd": daily_totals,
        "gate_checks": checks,
        "paper_only": True,
        "telegram_enabled": False,
        "live_enabled": False,
        "orders_enabled": False,
        "rows": rows,
    }


def markdown(payload: dict[str, Any]) -> str:
    return "\n".join([
        "# B05 Narrow Contradiction Prospective Scorecard", "",
        f"- cohort: `{payload['cohort_id']}`",
        f"- started: `{payload['started_at_utc']}`",
        f"- status: `{payload['status']}`",
        f"- prospective/resolved: `{payload['prospective_cases']}/{payload['resolved_cases']}`",
        f"- dates/cities: `{payload['market_dates']}/{payload['cities']}`",
        f"- result: `${payload['hold_rule_result_usd']}`",
        f"- without best case: `${payload['result_without_best_case_usd']}`",
        f"- without best day: `${payload['result_without_best_day_usd']}`", "",
        "Paper measurement only. Telegram, live trading and orders remain disabled.",
    ]) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=ROOT / "config" / "b05_narrow_contradiction_shadow.json")
    parser.add_argument("--replay", type=Path, required=True)
    parser.add_argument("--json-out", type=Path, default=ROOT / "outputs" / "B05_NARROW_PROSPECTIVE_SCORECARD.json")
    parser.add_argument("--md-out", type=Path, default=ROOT / "outputs" / "B05_NARROW_PROSPECTIVE_SCORECARD.md")
    args = parser.parse_args()
    payload = build(read(args.config), read(args.replay))
    atomic_json(args.json_out, payload)
    args.md_out.write_text(markdown(payload), encoding="utf-8")
    print(json.dumps({key: value for key, value in payload.items() if key != "rows"}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
