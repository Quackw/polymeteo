"""NO-only paper conveyor board for weather-brain candidates.

Read-only diagnostics. The board narrows the current paper simulator snapshot
to NO strategies and explains whether each row is ready for paper collection,
waiting for the next window, late, after-fact, or blocked by price/brain.
It does not change permissions, send Telegram, alter live flags, touch risk,
or place orders.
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
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
PRE_FLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_no_paper_conveyor_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_no_paper_conveyor_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_no_paper_conveyor_board.csv"

NO_CONVEYOR_STRATEGIES = {"pre_peak_stall_upper_NO", "post_peak_upper_NO"}
SIMULATED_PERMISSIONS = {
    "paper_observation_candidate",
    "paper_sim_weather_supported",
    "paper_sim_weather_supported_soft",
    "paper_trial_weather_supported",
}
MIN_REALISTIC_PRICE = 0.02
MAX_NO_CONVEYOR_PRICE = 0.75
CONVEYOR_TIMING = {"entry_window", "too_early_preheat", "watch_only"}

CSV_FIELDS = [
    "conveyor_status",
    "conveyor_reason",
    "icao",
    "city",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "entry_price",
    "paper_permission",
    "paper_outcome",
    "paper_timing_label",
    "preflip_signal_status",
    "raw_preflip_signal_status",
    "preflip_alert_status",
    "diagnostic_blocker_class",
    "diagnostic_blocker_reason_group",
    "diagnostic_blocker_subclass",
    "weather_brain_gate",
    "brain_verdict",
    "preflip_bucket_link_status",
    "preflip_candidate_market_verdict",
    "price_context_market_status",
    "truth_bucket",
]


def _rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def _price(row: Mapping[str, Any]) -> float | None:
    return safe_float(row.get("entry_price"))


def _key(row: Mapping[str, Any]) -> tuple[str, str]:
    return (str(row.get("icao") or "").strip().upper(), str(row.get("local_date") or "").strip())


def _preflip_by_key(preflip_json: Path) -> dict[tuple[str, str], Mapping[str, Any]]:
    if not preflip_json.exists():
        return {}
    payload = read_json(preflip_json)
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in _rows(payload):
        key = _key(row)
        if key[0] and key[1]:
            out[key] = row
    return out


def _raw_preflip_signal_status(preflip: Mapping[str, Any]) -> str:
    state = preflip.get("signal_state") if isinstance(preflip.get("signal_state"), Mapping) else {}
    return str(state.get("status") or "")


def classify(row: Mapping[str, Any]) -> tuple[str, str]:
    permission = str(row.get("paper_permission") or "")
    outcome = str(row.get("paper_outcome") or "")
    timing = str(row.get("paper_timing_label") or "")
    blocker = str(row.get("diagnostic_blocker_class") or "")
    reason = str(row.get("diagnostic_blocker_reason_group") or "")
    raw_status = str(row.get("raw_preflip_signal_status") or "")
    price = _price(row)

    if permission in SIMULATED_PERMISSIONS:
        return "collecting_paper", permission
    if outcome in {"paper_win", "paper_loss", "paper_blocked_replay_would_win", "paper_blocked_replay_would_lose"}:
        return "historical_replay_only", outcome
    if permission == "paper_blocked_after_fact_market_moved" or reason == "after_fact_market_already_moved":
        return "blocked_after_fact", "market_already_moved"
    if price is None:
        return "blocked_price_missing", "missing_entry_price"
    if price < MIN_REALISTIC_PRICE:
        return "blocked_price_too_tiny", "unrealistic_tiny_price"
    if price > MAX_NO_CONVEYOR_PRICE:
        return "blocked_price_too_expensive", "no_price_above_conveyor_cap"
    if raw_status == "active" and str(row.get("preflip_signal_status") or "") != "active":
        if (
            row.get("entry_price_defaulted") is True
            and str(row.get("price_context_diagnostic_class") or "") == "strategy_above_candidate_quote_missing"
        ):
            return "watch_preflip_active_suppressed", "raw_active_but_selected_strategy_bucket_quote_missing"
        return "watch_preflip_active_suppressed", "raw_signal_active_without_tg_review_candidate"
    if timing in CONVEYOR_TIMING and blocker in {"timing", "core_market", "bucket_alignment", "brain", "signal_state"}:
        if "cancelled" in reason or str(row.get("preflip_signal_status") or "") in {"cancelled", "weakened", "not_active"}:
            return "watch_next_window", reason or "signal_not_active"
        return "paper_conveyor_candidate", reason or blocker
    if timing == "late_hold":
        return "blocked_late", reason or "late_hold"
    if blocker == "brain":
        return "blocked_brain", reason or "brain_not_confirming"
    if blocker == "bucket_alignment":
        return "blocked_bucket_alignment", reason or "bucket_alignment"
    return "blocked_other", reason or permission or blocker or "unknown"


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    preflip_json: Path = PRE_FLIP_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    payload = read_json(paper_json)
    preflip_rows = _preflip_by_key(preflip_json)
    generated = generated_at_utc or str(payload.get("generated_at_utc") or now_utc())
    out_rows: list[dict[str, Any]] = []
    for row in _rows(payload):
        if str(row.get("side") or "").upper() != "NO":
            continue
        if str(row.get("strategy") or "") not in NO_CONVEYOR_STRATEGIES:
            continue
        current = dict(row)
        preflip = preflip_rows.get(_key(current), {})
        current["raw_preflip_signal_status"] = _raw_preflip_signal_status(preflip)
        status, reason = classify(current)
        current["conveyor_status"] = status
        current["conveyor_reason"] = reason
        out_rows.append(current)

    out_rows.sort(
        key=lambda row: (
            str(row.get("conveyor_status") or ""),
            str(row.get("local_date") or ""),
            str(row.get("icao") or ""),
            str(row.get("strategy") or ""),
            safe_float(row.get("entry_price"), 999.0) or 999.0,
        )
    )
    summary = {
        "rows": len(out_rows),
        "collecting_paper_rows": sum(1 for row in out_rows if row.get("conveyor_status") == "collecting_paper"),
        "paper_conveyor_candidate_rows": sum(1 for row in out_rows if row.get("conveyor_status") == "paper_conveyor_candidate"),
        "watch_next_window_rows": sum(1 for row in out_rows if row.get("conveyor_status") == "watch_next_window"),
        "watch_preflip_active_suppressed_rows": sum(
            1 for row in out_rows if row.get("conveyor_status") == "watch_preflip_active_suppressed"
        ),
        "blocked_after_fact_rows": sum(1 for row in out_rows if row.get("conveyor_status") == "blocked_after_fact"),
        "blocked_late_rows": sum(1 for row in out_rows if row.get("conveyor_status") == "blocked_late"),
        "by_status": dict(Counter(str(row.get("conveyor_status") or "") for row in out_rows)),
        "by_reason": dict(Counter(str(row.get("conveyor_reason") or "") for row in out_rows)),
        "by_strategy": dict(Counter(str(row.get("strategy") or "") for row in out_rows)),
        "by_icao": dict(Counter(str(row.get("icao") or "") for row in out_rows)),
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_brain_no_paper_conveyor_board",
        "read_only": True,
        "paper_only": True,
        "summary": summary,
        "rows": out_rows,
        "source_paths": {"paper_snapshot": str(paper_json), "preflip_snapshot": str(preflip_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain NO Paper Conveyor Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only NO paper conveyor diagnostics**. No Telegram, live flags, risk changes, or orders.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Collecting / candidates / next-window / suppressed-active: **{s.get('collecting_paper_rows')} / {s.get('paper_conveyor_candidate_rows')} / {s.get('watch_next_window_rows')} / {s.get('watch_preflip_active_suppressed_rows')}**",
        f"- After-fact / late: **{s.get('blocked_after_fact_rows')} / {s.get('blocked_late_rows')}**",
        f"- By status: `{s.get('by_status')}`",
        f"- By strategy: `{s.get('by_strategy')}`",
        "",
        "| Status | Reason | ICAO | Strategy | Bucket | Price | Timing | Permission |",
        "|---|---|---:|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {status} | {reason} | `{icao}` | {strategy} | {bucket} | {price} | {timing} | {permission} |".format(
                status=row.get("conveyor_status"),
                reason=row.get("conveyor_reason"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                bucket=row.get("strategy_bucket"),
                price=row.get("entry_price"),
                timing=row.get("paper_timing_label"),
                permission=row.get("paper_permission"),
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
    parser.add_argument("--paper-json", type=Path, default=PAPER_JSON)
    parser.add_argument("--preflip-json", type=Path, default=PRE_FLIP_JSON)
    parser.add_argument("--output-json", type=Path, default=OUTPUT_JSON)
    parser.add_argument("--output-md", type=Path, default=OUTPUT_MD)
    parser.add_argument("--output-csv", type=Path, default=OUTPUT_CSV)
    args = parser.parse_args()
    payload = build_payload(paper_json=args.paper_json, preflip_json=args.preflip_json)
    write_outputs(payload, output_json=args.output_json, output_md=args.output_md, output_csv=args.output_csv)
    s = payload["summary"]
    print(
        "weather_brain_no_paper_conveyor_board "
        f"rows={s['rows']} collecting={s['collecting_paper_rows']} "
        f"candidates={s['paper_conveyor_candidate_rows']} next_window={s['watch_next_window_rows']} "
        f"suppressed={s['watch_preflip_active_suppressed_rows']} "
        f"after_fact={s['blocked_after_fact_rows']} late={s['blocked_late_rows']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
