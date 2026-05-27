#!/usr/bin/env python3
"""Closeout monitor for EDGE RADAR shadow-watchlist rows.

Read-only: this script never places orders and never changes live flags. It
joins shadow-learning watchlist observations to available closeout labels and
keeps unresolved/missing-context rows visible instead of pretending they closed.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from scripts.edge_radar_historical_strategy_lab import (  # noqa: E402
    closeout_key,
    closeout_map_from_no_avoid,
    read_json,
    rows_from,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
SHADOW_FIREHOSE_JSONL = data_file("shadow_learning_firehose.jsonl")
NO_AVOID_CLOSEOUT_JSON = ANALYSIS_DIR / "polymeteo_2_0_no_avoid_closeout.json"
OUTPUT_JSON = ANALYSIS_DIR / "edge_radar_closeout_monitor.json"
OUTPUT_MD = ANALYSIS_DIR / "edge_radar_closeout_monitor.md"
OUTPUT_CSV = ANALYSIS_DIR / "edge_radar_closeout_monitor.csv"

WIN = "NO_win_real"
LOSS = "NO_lose"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                yield obj


def normalize_labels(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item or "").strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return ["EDGE_RADAR_shadow_watchlist"]


def is_edge_radar_row(row: Mapping[str, Any]) -> bool:
    return bool(row.get("edge_radar_watchlist")) or row.get("learning_class") == "EDGE_RADAR_shadow_watchlist"


def contract_identity(row: Mapping[str, Any], label: str) -> tuple[str, str, str, str]:
    return (
        label,
        str(row.get("icao") or "").upper(),
        str(row.get("local_date") or ""),
        str(row.get("bucket_c") or ""),
    )


def status_for_row(row: Mapping[str, Any], closeouts: Mapping[Any, Mapping[str, Any]]) -> tuple[str, Optional[str]]:
    key = closeout_key(row)
    if key is None:
        return "missing_contract_context", None
    closeout = closeouts.get(key)
    if not closeout:
        return "pending_closeout", None
    outcome = str(closeout.get("outcome") or "")
    if outcome == WIN:
        return "win", outcome
    if outcome == LOSS:
        return "loss", outcome
    if outcome == "pending":
        return "pending_closeout", outcome
    return "other_closeout", outcome or None


def recommendation(closed: int, wins: int, losses: int, missing_context: int, pending: int) -> str:
    win_rate = wins / closed if closed else None
    if closed >= 25 and win_rate is not None and win_rate >= 0.65:
        return "promotion_review_candidate"
    if closed >= 8 and win_rate is not None and win_rate >= 0.70:
        return "shadow_priority"
    if closed >= 5 and win_rate is not None and win_rate >= 0.75:
        return "shadow_watchlist"
    if pending and pending >= missing_context:
        return "pending_closeout"
    if missing_context:
        return "needs_contract_context"
    if closed >= 8 and win_rate is not None and win_rate <= 0.45:
        return "reject_or_tighten"
    return "collect_more"


def build_monitor(
    firehose_rows: Iterable[Mapping[str, Any]],
    closeout_payload: Mapping[str, Any],
) -> dict[str, Any]:
    closeouts = closeout_map_from_no_avoid(closeout_payload)
    observed = 0
    dedup: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    for row in firehose_rows:
        if not is_edge_radar_row(row):
            continue
        observed += 1
        for label in normalize_labels(row.get("edge_radar_labels")):
            key = contract_identity(row, label)
            if key in dedup:
                continue
            status, outcome = status_for_row(row, closeouts)
            dedup[key] = {
                "label": label,
                "timestamp_utc": row.get("timestamp_utc"),
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "bucket_c": row.get("bucket_c"),
                "side": row.get("side"),
                "closeout_side": row.get("shadow_closeout_side") or row.get("side"),
                "strategy": row.get("strategy"),
                "strategy_code": row.get("strategy_code"),
                "status": status,
                "outcome": outcome,
                "edge_radar_best_win_rate": row.get("edge_radar_best_win_rate"),
                "edge_radar_best_closed": row.get("edge_radar_best_closed"),
                "real_polymarket_order_sent": row.get("real_polymarket_order_sent"),
            }

    by_label: dict[str, dict[str, Any]] = {}
    by_city: dict[str, dict[str, Any]] = {}
    for row in dedup.values():
        for key, group_key in (("by_label", str(row["label"])), ("by_city", str(row.get("icao") or ""))):
            target = by_label if key == "by_label" else by_city
            item = target.setdefault(
                group_key,
                {
                    "label": row["label"] if key == "by_label" else None,
                    "icao": row.get("icao") if key == "by_city" else None,
                    "city": row.get("city") if key == "by_city" else None,
                    "unique_contracts": 0,
                    "closed": 0,
                    "wins": 0,
                    "losses": 0,
                    "pending": 0,
                    "missing_contract_context": 0,
                    "other": 0,
                },
            )
            item["unique_contracts"] += 1
            if row["status"] == "win":
                item["closed"] += 1
                item["wins"] += 1
            elif row["status"] == "loss":
                item["closed"] += 1
                item["losses"] += 1
            elif row["status"] == "pending_closeout":
                item["pending"] += 1
            elif row["status"] == "missing_contract_context":
                item["missing_contract_context"] += 1
            else:
                item["other"] += 1

    groups = []
    for item in by_label.values():
        closed = int(item["closed"])
        wins = int(item["wins"])
        losses = int(item["losses"])
        pending = int(item["pending"])
        missing = int(item["missing_contract_context"])
        item["win_rate"] = round(wins / closed, 4) if closed else None
        item["recommendation"] = recommendation(closed, wins, losses, missing, pending)
        groups.append(item)
    groups.sort(
        key=lambda row: (
            {
                "promotion_review_candidate": 0,
                "shadow_priority": 1,
                "shadow_watchlist": 2,
                "pending_closeout": 3,
                "needs_contract_context": 4,
                "collect_more": 5,
                "reject_or_tighten": 6,
            }.get(str(row["recommendation"]), 9),
            -(row.get("closed") or 0),
            -(row.get("win_rate") or 0.0),
            -(row.get("unique_contracts") or 0),
        )
    )

    city_groups = []
    for item in by_city.values():
        closed = int(item["closed"])
        wins = int(item["wins"])
        item["win_rate"] = round(wins / closed, 4) if closed else None
        city_groups.append(item)
    city_groups.sort(key=lambda row: (-(row.get("closed") or 0), -(row.get("unique_contracts") or 0)))

    status_counts = Counter(row["status"] for row in dedup.values())
    return {
        "observed_firehose_rows": observed,
        "unique_label_contract_rows": len(dedup),
        "by_status": dict(status_counts.most_common()),
        "groups": groups,
        "city_groups": city_groups,
        "rows": list(dedup.values()),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# EDGE RADAR Closeout Monitor",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        f"Mode: `{payload.get('mode')}`",
        "",
        "## Summary",
        "",
        f"- Observed firehose rows: **{summary.get('observed_firehose_rows')}**",
        f"- Unique label/contract rows: **{summary.get('unique_label_contract_rows')}**",
        f"- By status: `{summary.get('by_status')}`",
        "",
        "## Groups",
        "",
        "| Recommendation | Label | Unique | Closed | W/L | Pending | Missing Context | Win rate |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in payload.get("groups") or []:
        wr = row.get("win_rate")
        wr_text = "n/a" if wr is None else f"{wr * 100:.1f}%"
        lines.append(
            "| {rec} | {label} | {unique} | {closed} | {wins}/{losses} | {pending} | {missing} | {wr} |".format(
                rec=row.get("recommendation"),
                label=row.get("label"),
                unique=row.get("unique_contracts"),
                closed=row.get("closed"),
                wins=row.get("wins"),
                losses=row.get("losses"),
                pending=row.get("pending"),
                missing=row.get("missing_contract_context"),
                wr=wr_text,
            )
        )
    lines.append("")
    return "\n".join(lines)


def write_csv(path: Path, rows: Iterable[Mapping[str, Any]]) -> None:
    fieldnames = [
        "label",
        "timestamp_utc",
        "icao",
        "city",
        "local_date",
        "bucket_c",
        "side",
        "closeout_side",
        "strategy",
        "strategy_code",
        "status",
        "outcome",
        "edge_radar_best_win_rate",
        "edge_radar_best_closed",
        "real_polymarket_order_sent",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key) for key in fieldnames})


def build_payload(
    *,
    firehose_jsonl: Path = SHADOW_FIREHOSE_JSONL,
    no_avoid_closeout_json: Path = NO_AVOID_CLOSEOUT_JSON,
    generated_at_utc: Optional[str] = None,
) -> dict[str, Any]:
    closeout_payload = read_json(no_avoid_closeout_json, {})
    monitor = build_monitor(iter_jsonl(firehose_jsonl), closeout_payload if isinstance(closeout_payload, Mapping) else {})
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "analysis_only_no_live_changes",
        "source_paths": {
            "shadow_firehose": str(firehose_jsonl),
            "no_avoid_closeout": str(no_avoid_closeout_json),
        },
        "summary": {
            "observed_firehose_rows": monitor["observed_firehose_rows"],
            "unique_label_contract_rows": monitor["unique_label_contract_rows"],
            "by_status": monitor["by_status"],
        },
        "groups": monitor["groups"],
        "city_groups": monitor["city_groups"],
        "rows": monitor["rows"],
        "next_actions": [
            "Rows with missing_contract_context need bucket/local_date-bearing watchlist candidates.",
            "Rows with pending_closeout need the normal no_avoid/source closeout refresh.",
            "Only promotion_review_candidate groups should be reviewed for policy changes.",
        ],
    }


def run_edge_radar_closeout_monitor(
    *,
    firehose_jsonl: Path = SHADOW_FIREHOSE_JSONL,
    no_avoid_closeout_json: Path = NO_AVOID_CLOSEOUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        firehose_jsonl=firehose_jsonl,
        no_avoid_closeout_json=no_avoid_closeout_json,
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") or [])
    return payload


def main() -> int:
    payload = run_edge_radar_closeout_monitor()
    summary = payload.get("summary") or {}
    print(
        "edge_radar_closeout_monitor "
        f"observed={summary.get('observed_firehose_rows')} "
        f"unique={summary.get('unique_label_contract_rows')} "
        f"status={summary.get('by_status')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
