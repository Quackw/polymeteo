#!/usr/bin/env python3
"""Read-only TempXline-style protective overlay for paper signal review.

This board ports only defensive lessons from the separate TempXline lab:
bad/expensive YES vetoes, market-lag watch cities, and active-window routing.
It never creates a trade permission, sends Telegram, places orders, changes
live flags, or changes risk limits.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
STRICT_SIGNAL_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "tempxline_protective_overlay_board.json"
OUTPUT_MD = ANALYSIS_DIR / "tempxline_protective_overlay_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "tempxline_protective_overlay_board.csv"

MARKET_LAG_WATCH_ICAOS = {
    "WMKK": "market_often_lags",
    "OPKC": "market_often_lags",
    "RPLL": "market_often_lags",
    "ZUCK": "market_often_lags",
    "CYYZ": "market_often_lags",
    "ZBAA": "market_sometimes_lags",
    "WSSS": "market_sometimes_lags",
    "KSFO": "market_sometimes_lags",
}
ACTIVE_WINDOW_STATUSES = {"entry_window", "sniper_window_watch"}
PRE_RECORD_STATUSES = {"preheat_wait", "preheat_watch_only"}
POST_WINDOW_STATUSES = {"late_watch_only", "post_close_block"}
EXPENSIVE_YES_PRICE = 0.85
MID_YES_PRICE = 0.55
LOW_YES_OBSERVE_PRICE = 0.35
EXPENSIVE_NO_REVIEW_PRICE = 0.35


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def signal_price(row: Mapping[str, Any]) -> float | None:
    side = str(row.get("side") or "").upper()
    if side == "NO":
        for key in ("entry_price_effective", "entry_price", "candidate_no_price"):
            price = safe_float(row.get(key))
            if price is not None:
                return price
    if side == "YES":
        for key in ("entry_price_effective", "entry_price", "candidate_yes_price"):
            price = safe_float(row.get(key))
            if price is not None:
                return price
    for key in ("entry_price_effective", "entry_price", "price"):
        price = safe_float(row.get(key))
        if price is not None:
            return price
    return None


def protective_class(row: Mapping[str, Any]) -> tuple[str, str, list[str]]:
    icao = str(row.get("icao") or "").strip().upper()
    side = str(row.get("side") or "").strip().upper()
    price = signal_price(row)
    timing = str(row.get("city_timing_status") or row.get("paper_timing_label") or "").strip()
    reasons: list[str] = []

    if icao in MARKET_LAG_WATCH_ICAOS:
        reasons.append(f"market_lag_watch:{MARKET_LAG_WATCH_ICAOS[icao]}")
    if timing in ACTIVE_WINDOW_STATUSES:
        reasons.append("active_window_watch")
    elif timing in PRE_RECORD_STATUSES:
        reasons.append("short_pre_record_watch")
    elif timing in POST_WINDOW_STATUSES:
        reasons.append("post_window_or_late_watch_only")

    if side == "YES" and price is not None:
        if price >= EXPENSIVE_YES_PRICE:
            return (
                "veto_bad_yes",
                "do not promote expensive YES; market already looks caught up",
                reasons + ["expensive_yes_price"],
            )
        if price >= MID_YES_PRICE:
            return (
                "observe_bad_yes",
                "keep mid/expensive YES in observation until discount and weather proof are cleaner",
                reasons + ["mid_yes_price"],
            )
        if price <= LOW_YES_OBSERVE_PRICE:
            return (
                "observe_low_yes",
                "low YES needs proof of clean discount and movement before any review",
                reasons + ["low_yes_needs_motion_proof"],
            )
    if side == "NO" and price is not None and price > EXPENSIVE_NO_REVIEW_PRICE:
        return (
            "observe_expensive_no",
            "NO is not vetoed, but high entry price needs manual/review proof",
            reasons + ["expensive_no_review"],
        )
    if "active_window_watch" in reasons:
        return (
            "priority_watch_only",
            "watch current window, but this overlay grants no trade permission",
            reasons,
        )
    if any(reason.startswith("market_lag_watch:") for reason in reasons):
        return (
            "market_lag_watch_only",
            "city has lag history; watch first, but require normal strict gates",
            reasons,
        )
    return (
        "no_extra_protective_flag",
        "no TempXline protective flag beyond existing strict gates",
        reasons,
    )


def overlay_row(row: Mapping[str, Any]) -> dict[str, Any]:
    cls, action, reasons = protective_class(row)
    return {
        "workstream": "tempxline_protective_overlay",
        "decision": cls,
        "next_action": action,
        "protective_reasons": reasons,
        "icao": row.get("icao"),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "strategy_bucket": row.get("strategy_bucket"),
        "entry_price": signal_price(row),
        "city_timing_status": row.get("city_timing_status") or row.get("paper_timing_label"),
        "strict_paper_signal_candidate": bool(row.get("strict_paper_signal_candidate")),
        "source_strict_blockers": row.get("blockers") or [],
        "market_lag_watch_class": MARKET_LAG_WATCH_ICAOS.get(str(row.get("icao") or "").strip().upper()),
        "money_allowed_by_this_report": False,
        "telegram_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "read_only": True,
    }


def build_payload(
    *,
    strict_signal_json: Path = STRICT_SIGNAL_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    source_payload = read_json(strict_signal_json)
    out_rows = [overlay_row(row) for row in rows(source_payload)]
    by_decision = Counter(str(row.get("decision")) for row in out_rows)
    flagged = [
        row for row in out_rows
        if str(row.get("decision")) not in {"no_extra_protective_flag"}
    ]
    veto_rows = [row for row in out_rows if str(row.get("decision")).startswith("veto_")]
    observe_rows = [
        row for row in out_rows
        if str(row.get("decision")).startswith("observe_")
        or str(row.get("decision")).endswith("_watch_only")
    ]
    market_lag_rows = [
        row for row in out_rows if str(row.get("market_lag_watch_class") or "").strip()
    ]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "read_only_tempxline_protective_overlay",
        "read_only": True,
        "money_allowed_by_this_report": False,
        "telegram_allowed_by_this_report": False,
        "real_orders_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "flagged_rows": len(flagged),
            "veto_rows": len(veto_rows),
            "observe_rows": len(observe_rows),
            "market_lag_watch_rows": len(market_lag_rows),
            "by_decision": dict(by_decision),
            "veto_icaos": [str(row.get("icao")) for row in veto_rows if row.get("icao")],
            "market_lag_watch_icaos": sorted({str(row.get("icao")) for row in market_lag_rows if row.get("icao")}),
            "top_actions": [
                "use this overlay only as a protective veto/watch layer",
                "do not treat market-lag watch rows as trade permission",
                "keep existing strict paper, Telegram, live, and risk gates unchanged",
            ],
        },
        "rows": out_rows,
        "source_paths": {"strict_signal_json": str(strict_signal_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# TempXline Protective Overlay Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only protective overlay**. No Telegram sends, no orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Flagged rows: **{summary.get('flagged_rows')}**",
        f"- Veto rows: **{summary.get('veto_rows')}** `{summary.get('veto_icaos')}`",
        f"- Observe rows: **{summary.get('observe_rows')}**",
        f"- Market-lag watch ICAOs: `{summary.get('market_lag_watch_icaos')}`",
        f"- Decisions: `{summary.get('by_decision')}`",
        "",
        "| Decision | ICAO | Strategy | Side | Price | Timing | Next action |",
        "|---|---|---|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        if row.get("decision") == "no_extra_protective_flag":
            continue
        lines.append(
            "| {decision} | `{icao}` | {strategy} | {side} | {price} | {timing} | {action} |".format(
                decision=row.get("decision"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                price=row.get("entry_price"),
                timing=row.get("city_timing_status"),
                action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "workstream",
    "decision",
    "next_action",
    "protective_reasons",
    "icao",
    "city",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "entry_price",
    "city_timing_status",
    "strict_paper_signal_candidate",
    "source_strict_blockers",
    "market_lag_watch_class",
    "money_allowed_by_this_report",
    "telegram_allowed_by_this_report",
    "real_orders_sent",
    "orders_sent",
    "live_flags_changed",
    "risk_limits_changed",
    "read_only",
]


def write_outputs(payload: Mapping[str, Any], *, output_json: Path, output_md: Path, output_csv: Path) -> None:
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_tempxline_protective_overlay_board(
    *,
    strict_signal_json: Path = STRICT_SIGNAL_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(strict_signal_json=strict_signal_json)
    write_outputs(payload, output_json=output_json, output_md=output_md, output_csv=output_csv)
    return payload


def main() -> None:
    run_tempxline_protective_overlay_board()


if __name__ == "__main__":
    main()
