"""Observation fate board for paper-only weather-brain candidates.

This report explains what happened to cases that were ever marked as
``paper_observation_candidate``. It is read-only diagnostics: no Telegram,
live flags, risk changes, or orders.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from scripts.weather_brain_paper_trade_io import now_utc, read_json, safe_float


BASE_DIR = ROOT
ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CURRENT_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
HISTORY_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator_history.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_observation_fate_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_observation_fate_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_observation_fate_board.csv"

CSV_FIELDS = [
    "fate_status",
    "fate_reason",
    "truth_status",
    "paper_case_history_key",
    "icao",
    "city",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "entry_price",
    "current_paper_permission",
    "current_paper_outcome",
    "historical_paper_outcome",
    "historical_paper_pnl_usd",
    "historical_truth_bucket",
    "first_seen_at_utc",
    "last_seen_at_utc",
    "historical_closed_at_utc",
    "history_seen_count",
    "paper_permissions_seen_history",
    "paper_outcomes_seen_history",
    "paper_observation_reason",
    "diagnostic_blocker_class",
    "diagnostic_blocker_subclass",
]


def _rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def _history_key(row: Mapping[str, Any]) -> str:
    return str(row.get("paper_case_history_key") or row.get("paper_trade_id") or "")


def _is_observation_history(row: Mapping[str, Any]) -> bool:
    if row.get("ever_observation_candidate") is True:
        return True
    if str(row.get("current_paper_permission") or row.get("paper_permission") or "") == "paper_observation_candidate":
        return True
    return "paper_observation_candidate" in {str(item) for item in row.get("paper_permissions_seen_history") or []}


def _fate(row: Mapping[str, Any]) -> tuple[str, str]:
    current_permission = str(row.get("current_paper_permission") or row.get("paper_permission") or "")
    historical_outcome = str(row.get("historical_paper_outcome") or "")
    current_outcome = str(row.get("current_paper_outcome") or row.get("paper_outcome") or "")
    if row.get("ever_closed") is True or historical_outcome in {"paper_win", "paper_loss"}:
        if historical_outcome == "paper_win":
            return "closed_win", "truth_closed_win"
        if historical_outcome == "paper_loss":
            return "closed_loss", "truth_closed_loss"
        return "closed_unknown", "truth_closed_without_outcome"
    if current_permission == "paper_observation_candidate":
        if current_outcome in {"paper_win", "paper_loss"}:
            return f"active_observation_{current_outcome.removeprefix('paper_')}", "current_observation_closed"
        if current_outcome == "paper_not_simulated_no_bucket":
            return "active_observation_no_bucket", "waiting_for_truth_bucket"
        return "active_observation_pending", "waiting_for_truth"
    if current_permission == "paper_blocked_after_fact_market_moved":
        return "reclassified_after_fact_market_moved", "market_moved_before_truth"
    if current_permission == "paper_blocked_by_signal_state":
        return "reclassified_signal_state", "signal_cancelled_or_not_active"
    if current_permission == "paper_blocked_waiting_near_peak":
        return "reclassified_waiting_near_peak", "waiting_near_peak"
    if current_permission == "paper_blocked_by_weather_brain":
        return "reclassified_weather_brain", "weather_brain_no_longer_supports"
    if current_permission == "paper_watch_only_brain_uncertain":
        return "reclassified_watch_only", "brain_uncertain_watch_only"
    if current_permission:
        return "reclassified_other", current_permission
    return "missing_current_snapshot", "not_seen_in_current_snapshot"


def _truth_status(row: Mapping[str, Any]) -> str:
    if row.get("ever_closed") is True or str(row.get("historical_paper_outcome") or "") in {"paper_win", "paper_loss"}:
        return "closed"
    current_outcome = str(row.get("current_paper_outcome") or row.get("paper_outcome") or "")
    if current_outcome == "paper_not_simulated_no_bucket":
        return "no_truth_bucket"
    if current_outcome in {"paper_win", "paper_loss"}:
        return "closed"
    return "pending_truth"


def build_payload(
    *,
    current_json: Path = CURRENT_JSON,
    history_json: Path = HISTORY_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    current_payload = read_json(current_json)
    history_payload = read_json(history_json)
    generated = generated_at_utc or str(current_payload.get("generated_at_utc") or history_payload.get("generated_at_utc") or now_utc())
    current_by_key = {_history_key(row): row for row in _rows(current_payload) if _history_key(row)}

    rows_out: list[dict[str, Any]] = []
    for history_row in _rows(history_payload):
        if not _is_observation_history(history_row):
            continue
        key = _history_key(history_row)
        current = current_by_key.get(key, {})
        merged = dict(history_row)
        if current:
            merged.update(
                {
                    "current_paper_permission": current.get("paper_permission"),
                    "current_paper_outcome": current.get("paper_outcome"),
                    "paper_observation_reason": current.get("paper_observation_reason")
                    or history_row.get("paper_observation_reason"),
                    "diagnostic_blocker_class": current.get("diagnostic_blocker_class"),
                    "diagnostic_blocker_subclass": current.get("diagnostic_blocker_subclass"),
                }
            )
        fate_status, fate_reason = _fate(merged)
        merged.update(
            {
                "fate_status": fate_status,
                "fate_reason": fate_reason,
                "truth_status": _truth_status(merged),
            }
        )
        rows_out.append(merged)

    rows_out.sort(
        key=lambda row: (
            str(row.get("truth_status") or ""),
            str(row.get("side") or ""),
            str(row.get("icao") or ""),
            str(row.get("strategy") or ""),
            str(row.get("strategy_bucket") or ""),
        )
    )
    closed = [row for row in rows_out if row.get("truth_status") == "closed"]
    wins = sum(1 for row in closed if str(row.get("historical_paper_outcome") or "") == "paper_win")
    losses = sum(1 for row in closed if str(row.get("historical_paper_outcome") or "") == "paper_loss")
    pnl = round(sum(safe_float(row.get("historical_paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4)
    summary = {
        "rows": len(rows_out),
        "active_observation_rows": sum(1 for row in rows_out if str(row.get("fate_status") or "").startswith("active_observation")),
        "reclassified_rows": sum(1 for row in rows_out if str(row.get("fate_status") or "").startswith("reclassified")),
        "closed_rows": len(closed),
        "pending_truth_rows": sum(1 for row in rows_out if row.get("truth_status") == "pending_truth"),
        "no_truth_bucket_rows": sum(1 for row in rows_out if row.get("truth_status") == "no_truth_bucket"),
        "wins": wins,
        "losses": losses,
        "win_rate": round(wins / len(closed), 4) if closed else None,
        "pnl_usd": pnl,
        "by_side": dict(Counter(str(row.get("side") or "") for row in rows_out)),
        "by_fate_status": dict(Counter(str(row.get("fate_status") or "") for row in rows_out)),
        "by_fate_reason": dict(Counter(str(row.get("fate_reason") or "") for row in rows_out)),
        "by_truth_status": dict(Counter(str(row.get("truth_status") or "") for row in rows_out)),
        "by_current_permission": dict(Counter(str(row.get("current_paper_permission") or "") for row in rows_out)),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_brain_observation_fate_board",
        "read_only": True,
        "paper_only": True,
        "summary": summary,
        "rows": rows_out,
        "source_paths": {
            "current_snapshot": str(current_json),
            "history": str(history_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Observation Fate Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **paper-only observation fate diagnostics**. No Telegram, live flags, risk changes, or orders.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Active / reclassified / closed: **{s.get('active_observation_rows')} / {s.get('reclassified_rows')} / {s.get('closed_rows')}**",
        f"- Pending truth / no truth bucket: **{s.get('pending_truth_rows')} / {s.get('no_truth_bucket_rows')}**",
        f"- Wins / losses / PnL: **{s.get('wins')} / {s.get('losses')} / {s.get('pnl_usd')}**",
        f"- By side: `{s.get('by_side')}`",
        f"- By fate: `{s.get('by_fate_status')}`",
        f"- By reason: `{s.get('by_fate_reason')}`",
        "",
        "| Fate | Reason | Truth | ICAO | Strategy | Side | Bucket | Price | Current permission | Outcome |",
        "|---|---|---|---:|---|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {fate} | {reason} | {truth} | `{icao}` | {strategy} | {side} | {bucket} | {price} | {perm} | {outcome} |".format(
                fate=row.get("fate_status"),
                reason=row.get("fate_reason"),
                truth=row.get("truth_status"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("strategy_bucket"),
                price=row.get("entry_price"),
                perm=row.get("current_paper_permission"),
                outcome=row.get("historical_paper_outcome") or row.get("current_paper_outcome"),
            )
        )
    return "\n".join(lines) + "\n"


def write_outputs(payload: Mapping[str, Any], *, output_json: Path = OUTPUT_JSON, output_md: Path = OUTPUT_MD, output_csv: Path = OUTPUT_CSV) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current-json", type=Path, default=CURRENT_JSON)
    parser.add_argument("--history-json", type=Path, default=HISTORY_JSON)
    parser.add_argument("--output-json", type=Path, default=OUTPUT_JSON)
    parser.add_argument("--output-md", type=Path, default=OUTPUT_MD)
    parser.add_argument("--output-csv", type=Path, default=OUTPUT_CSV)
    args = parser.parse_args()

    payload = build_payload(current_json=args.current_json, history_json=args.history_json)
    write_outputs(payload, output_json=args.output_json, output_md=args.output_md, output_csv=args.output_csv)
    s = payload["summary"]
    print(
        "weather_brain_observation_fate_board "
        f"rows={s['rows']} active={s['active_observation_rows']} "
        f"reclassified={s['reclassified_rows']} closed={s['closed_rows']} "
        f"pending_truth={s['pending_truth_rows']} pnl={s['pnl_usd']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
