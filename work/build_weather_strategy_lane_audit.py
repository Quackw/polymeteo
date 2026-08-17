#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

TIMING_CSV = OUT / f"weather_execution_timing_proof_board_{RUN_DATE}.csv"
REALISM_CSV = OUT / f"weather_paper_realism_audit_{RUN_DATE}.csv"
WATCH_CSV = OUT / f"weather_watch_lesson_scorecard_{RUN_DATE}.csv"
MONEY_CSV = OUT / f"weather_money_hunt_board_{RUN_DATE}.csv"
SNAPSHOT_CSV = OUT / f"weather_execution_snapshot_{RUN_DATE}.csv"

REPORT_CSV = OUT / f"weather_strategy_lane_audit_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_strategy_lane_audit_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_strategy_lane_audit_{RUN_DATE}.md"

FIELDS = [
    "strategy_lane",
    "total_rows",
    "provable_before_move",
    "price_moved_before_proof",
    "no_orderbook_or_fill",
    "late_after_fact",
    "watch_only_not_live",
    "needs_review",
    "closed_win_lessons",
    "closed_loss_lessons",
    "open_lessons",
    "realistic_win_evidence",
    "realistic_loss_evidence",
    "ready_or_manual_now",
    "watch_fast_now",
    "snapshot_signals",
    "snapshot_first",
    "snapshot_plus_15s",
    "snapshot_plus_30s",
    "snapshot_plus_60s",
    "snapshot_fill_ok",
    "snapshot_ask_moved",
    "top_blocker",
    "decision",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})


def lane_of(row: dict[str, str]) -> str:
    text = " ".join(
        [
            row.get("lane", ""),
            row.get("hunt_type", ""),
            row.get("source_board", ""),
            row.get("reason", ""),
            row.get("why", ""),
            row.get("side", ""),
        ]
    ).lower()
    if "dying" in text or "receiver_no" in text:
        return "dying_no"
    if "upper_bucket_fade" in text or "upper fade" in text:
        return "upper_fade_no"
    if "source_lag" in text or "wu_shift" in text or "source-review" in text:
        return "source_lag_receiver"
    if "preprint" in text or "pre-print" in text:
        return "preprint_yes"
    if "cheap" in text or "bottom" in text:
        return "cheap_yes"
    if "buy no" in text:
        return "other_no"
    return "other_watch"


def add(counter: defaultdict[str, Counter], lane: str, key: str, value: str = "1") -> None:
    counter[lane][key] += 1
    if value != "1":
        counter[lane][f"{key}:{value}"] += 1


def decision(row: dict[str, Any]) -> str:
    provable = int(row.get("provable_before_move") or 0)
    moved = int(row.get("price_moved_before_proof") or 0)
    no_book = int(row.get("no_orderbook_or_fill") or 0)
    wins = int(row.get("closed_win_lessons") or 0)
    losses = int(row.get("closed_loss_lessons") or 0)
    realistic = int(row.get("realistic_win_evidence") or 0)
    if provable == 0:
        return "not_proven_yet"
    if losses > wins and realistic == 0:
        return "model_risk_review"
    if moved > provable or no_book > provable:
        return "timing_capture_repair_first"
    if realistic > 0 and wins >= losses:
        return "promising_paper_lane"
    return "collect_more_proof"


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    stats: defaultdict[str, Counter] = defaultdict(Counter)
    blockers: defaultdict[str, Counter] = defaultdict(Counter)

    for row in read_csv(TIMING_CSV):
        lane = lane_of(row)
        status = row.get("timing_status", "")
        add(stats, lane, "total_rows")
        if status.startswith("PROVABLE"):
            add(stats, lane, "provable_before_move")
        elif status == "PRICE_MOVED_BEFORE_PROOF":
            add(stats, lane, "price_moved_before_proof")
        elif status in {"NO_ORDERBOOK_PROOF", "NO_FILL_PROOF", "SNAPSHOT_NO_ORDERBOOK_PROOF"}:
            add(stats, lane, "no_orderbook_or_fill")
        elif status == "LATE_AFTER_FACT":
            add(stats, lane, "late_after_fact")
        elif status == "WATCH_ONLY_NOT_LIVE":
            add(stats, lane, "watch_only_not_live")
        else:
            add(stats, lane, "needs_review")
        why = row.get("why", "")
        if why:
            blockers[lane][why] += 1

    for row in read_csv(WATCH_CSV):
        lane = lane_of(row)
        outcome = row.get("watch_lesson_status") or row.get("outcome_status", "")
        if "win" in outcome:
            add(stats, lane, "closed_win_lessons")
        elif "loss" in outcome:
            add(stats, lane, "closed_loss_lessons")
        elif "open" in outcome:
            add(stats, lane, "open_lessons")

    for row in read_csv(REALISM_CSV):
        lane = lane_of(row)
        realism = row.get("realism_status", "")
        if realism == "realistic_win_evidence":
            add(stats, lane, "realistic_win_evidence")
        elif realism == "realistic_loss_evidence":
            add(stats, lane, "realistic_loss_evidence")

    for row in read_csv(MONEY_CSV):
        lane = lane_of(row)
        status = row.get("hunt_status", "")
        if status in {"READY", "MANUAL_$1_REVIEW"}:
            add(stats, lane, "ready_or_manual_now")
        elif status == "WATCH_FAST":
            add(stats, lane, "watch_fast_now")
        reason = row.get("reason", "")
        if reason:
            blockers[lane][reason] += 1

    snapshot_signals: defaultdict[str, set[str]] = defaultdict(set)
    for row in read_csv(SNAPSHOT_CSV):
        lane = lane_of(row)
        signal_key = row.get("signal_key", "")
        if signal_key:
            snapshot_signals[lane].add(signal_key)
        stage = row.get("snapshot_stage", "")
        if stage == "first":
            add(stats, lane, "snapshot_first")
        elif stage == "plus_15s":
            add(stats, lane, "snapshot_plus_15s")
        elif stage == "plus_30s":
            add(stats, lane, "snapshot_plus_30s")
        elif stage == "plus_60s":
            add(stats, lane, "snapshot_plus_60s")
        if row.get("capture_status") == "execution_proof_present" and row.get("can_fill_1usd") == "yes":
            add(stats, lane, "snapshot_fill_ok")
        elif row.get("capture_status") == "ask_moved":
            add(stats, lane, "snapshot_ask_moved")

    rows: list[dict[str, Any]] = []
    all_lanes = sorted(stats)
    for lane in all_lanes:
        item: dict[str, Any] = {"strategy_lane": lane}
        for field in FIELDS:
            if field in {"strategy_lane", "top_blocker", "decision"}:
                continue
            item[field] = stats[lane].get(field, 0)
        item["snapshot_signals"] = len(snapshot_signals.get(lane, set()))
        top = blockers[lane].most_common(1)
        item["top_blocker"] = top[0][0] if top else ""
        item["decision"] = decision(item)
        rows.append(item)

    rows.sort(key=lambda item: (item["decision"] != "promising_paper_lane", -int(item.get("provable_before_move") or 0), item["strategy_lane"]))
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "rows": len(rows),
        "totals": {field: sum(int(row.get(field) or 0) for row in rows) for field in FIELDS if field not in {"strategy_lane", "top_blocker", "decision"}},
        "decisions": dict(Counter(str(row.get("decision", "")) for row in rows)),
        "rule": "Diagnostic only. The KPI is provable_before_move, not paper win. It never changes entry filters or orders.",
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Strategy Lane Audit - {RUN_DATE}",
        "",
        "Главный KPI: `provable_before_move`, а не красивый paper-win.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- decisions: `{summary['decisions']}`",
        f"- totals: `{summary['totals']}`",
        "- real money: `OFF`",
        "",
        "| Lane | Rows | Provable | Moved | Snap signals | First | Fill ok | Ask moved | Wins | Losses | Decision |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows:
        lines.append(
            "| {lane} | {rows} | {provable} | {moved} | {signals} | {first} | {fill} | {ask_moved} | {wins} | {losses} | `{decision}` |".format(
                lane=row.get("strategy_lane", ""),
                rows=row.get("total_rows", 0),
                provable=row.get("provable_before_move", 0),
                moved=row.get("price_moved_before_proof", 0),
                signals=row.get("snapshot_signals", 0),
                first=row.get("snapshot_first", 0),
                fill=row.get("snapshot_fill_ok", 0),
                ask_moved=row.get("snapshot_ask_moved", 0),
                wins=row.get("closed_win_lessons", 0),
                losses=row.get("closed_loss_lessons", 0),
                decision=row.get("decision", ""),
            )
        )
    lines.extend(["", "## Top Blockers", ""])
    for row in rows:
        if row.get("top_blocker"):
            lines.append(f"- `{row.get('strategy_lane')}`: {row.get('top_blocker')}")
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build_rows()
    write_csv(REPORT_CSV, rows)
    REPORT_JSON.write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_md(rows, summary)
    print(REPORT_MD)
    print(REPORT_CSV)
    print(REPORT_JSON)


if __name__ == "__main__":
    main()
