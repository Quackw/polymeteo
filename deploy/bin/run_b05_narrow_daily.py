#!/usr/bin/env python3
"""Collect one completed market date into the frozen B05 shadow cohort."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work import build_b05_b06_contradiction_replay as replay
from work import build_b05_prospective_scorecard as scorecard


def merge_cases(existing: list[dict[str, Any]], incoming: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged = {
        str(row.get("case_key")): row
        for row in existing
        if isinstance(row, dict) and row.get("case_key")
    }
    for row in incoming:
        if isinstance(row, dict) and row.get("case_key"):
            merged[str(row["case_key"])] = row
    return sorted(merged.values(), key=lambda row: (str(row.get("detected_at_utc") or ""), str(row.get("case_key") or "")))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--target-date", default=(date.today() - timedelta(days=1)).isoformat())
    args = parser.parse_args()
    out = args.root / "outputs"
    config = scorecard.read(args.root / "config" / "b05_narrow_contradiction_shadow.json")
    rule = config.get("rule") if isinstance(config.get("rule"), dict) else {}
    threshold = replay.fnum(rule.get("minimum_cumulative_yes_bid_rise"))
    if threshold is None:
        raise ValueError("cohort threshold is missing")

    target = date.fromisoformat(args.target_date)
    capture_dates = ((target - timedelta(days=1)).isoformat(), target.isoformat(), (target + timedelta(days=1)).isoformat())
    paths = [out / "temperature_ladder_books" / f"books_{day}.jsonl" for day in capture_dates]
    reviews = replay.read_json(out / f"b06_source_lag_review_queue_{args.target_date}.json").get("rows", [])
    result = replay.build_streaming(
        replay.selected_book_stream(paths, {args.target_date}),
        reviews,
        stake_usd=1.0,
        consecutive_snapshots=int(rule.get("consecutive_executable_yes_snapshots") or 3),
        min_cumulative_rise=threshold,
        max_gap_minutes=float(rule.get("maximum_gap_minutes") or 15),
        pair_skew_seconds=float(rule.get("pair_skew_seconds") or 120),
    )
    result["summary"]["target_date"] = args.target_date
    result["summary"]["cohort_id"] = config.get("cohort_id")
    replay.atomic_json(out / f"b05_narrow_daily_replay_{args.target_date}.json", result)

    journal_path = out / "B05_NARROW_PROSPECTIVE_CASES.json"
    existing = scorecard.read(journal_path).get("rows", [])
    started = replay.parse_time(config.get("started_at_utc"))
    prospective = [
        row for row in result.get("rows", [])
        if started is not None and (detected := replay.parse_time(row.get("detected_at_utc"))) is not None and detected >= started
    ]
    combined = merge_cases(existing, prospective)
    replay.atomic_json(journal_path, {"schema_version": 1, "cohort_id": config.get("cohort_id"), "rows": combined})
    card = scorecard.build(config, {"rows": combined})
    scorecard.atomic_json(out / "B05_NARROW_PROSPECTIVE_SCORECARD.json", card)
    (out / "B05_NARROW_PROSPECTIVE_SCORECARD.md").write_text(scorecard.markdown(card), encoding="utf-8")
    print(json.dumps({
        "target_date": args.target_date,
        "daily_cases": len(result.get("rows", [])),
        "new_prospective_cases": len(prospective),
        "cohort_cases": len(combined),
        "scorecard_status": card["status"],
        "telegram_enabled": False,
        "live_enabled": False,
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
