#!/usr/bin/env python3
"""Read-only focus board for earlier market-inertia NO capture.

The board turns late/reprice rows into a small timing worklist. It does not
change schedules or gates; it tells the operator which timezone groups should
be watched earlier by the existing bounded fast_quote observer.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.weather_market_inertia_expensive_seed_board import PAPER_JSON  # noqa: E402
from scripts.weather_market_inertia_late_reprice_board import (  # noqa: E402
    build_rows as build_late_reprice_rows,
    read_json,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_early_focus_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_early_focus_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_early_focus_board.csv"

PRIMARY_FOCUS_GROUPS = ("LATAM_CENTRAL", "US_CENTRAL")
LOCAL_WATCH_START_HOUR = 8
LOCAL_WATCH_END_HOUR = 14


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any) -> float | None:
    if value in (None, "", "n/a", "—"):
        return None
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def focus_tier(row: Mapping[str, Any]) -> int:
    group = str(row.get("timezone_group") or "")
    gate = str(row.get("weather_brain_gate") or "")
    if group in PRIMARY_FOCUS_GROUPS and gate == "weather_brain_runner_supported":
        return 0
    if gate == "weather_brain_runner_supported":
        return 1
    if group in PRIMARY_FOCUS_GROUPS:
        return 2
    return 3


def focus_reason(row: Mapping[str, Any]) -> str:
    group = str(row.get("timezone_group") or "")
    gate = str(row.get("weather_brain_gate") or "")
    if group in PRIMARY_FOCUS_GROUPS and gate == "weather_brain_runner_supported":
        return "primary_group_runner_supported_late_reprice"
    if gate == "weather_brain_runner_supported":
        return "runner_supported_late_reprice"
    if group in PRIMARY_FOCUS_GROUPS:
        return "primary_group_late_reprice_watch"
    return "secondary_late_reprice_watch"


def kyiv_hour_for_local(hour: int, kyiv_offset_hours: Any) -> tuple[int, str]:
    try:
        offset = int(kyiv_offset_hours)
    except (TypeError, ValueError):
        offset = 0
    raw_hour = hour - offset
    day_shift = "same_kyiv_day"
    if raw_hour < 0:
        day_shift = "previous_kyiv_day"
    elif raw_hour >= 24:
        day_shift = "next_kyiv_day"
    return raw_hour % 24, day_shift


def watch_window_hint(kyiv_offset_hours: Any) -> dict[str, Any]:
    start_hour, start_shift = kyiv_hour_for_local(LOCAL_WATCH_START_HOUR, kyiv_offset_hours)
    end_hour, end_shift = kyiv_hour_for_local(LOCAL_WATCH_END_HOUR, kyiv_offset_hours)
    return {
        "recommended_local_watch_window": f"{LOCAL_WATCH_START_HOUR:02d}:00-{LOCAL_WATCH_END_HOUR:02d}:00 local",
        "recommended_kyiv_watch_window": f"{start_hour:02d}:00-{end_hour:02d}:00 Kyiv",
        "recommended_kyiv_watch_start_hour": start_hour,
        "recommended_kyiv_watch_end_hour": end_hour,
        "recommended_kyiv_watch_day_shift": start_shift if start_shift == end_shift else f"{start_shift}_to_{end_shift}",
    }


def early_focus_row(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "focus_tier": focus_tier(row),
        "focus_reason": focus_reason(row),
        **watch_window_hint(row.get("kyiv_offset_hours")),
        "recommended_observer_mode": "fast_quote",
        "recommended_action": (
            "watch this timezone group earlier with bounded fast_quote; "
            "do not loosen price, live, risk, or Telegram gates"
        ),
        "read_only": True,
        **dict(row),
    }


def build_rows(paper_payload: Mapping[str, Any], generated_at_utc: str | None) -> list[dict[str, Any]]:
    late_rows = build_late_reprice_rows(paper_payload, generated_at_utc)
    out = [early_focus_row(row) for row in late_rows]

    def sort_int(row: Mapping[str, Any], key: str) -> int:
        value = row.get(key)
        return int(value) if value is not None else 99

    out.sort(
        key=lambda row: (
            sort_int(row, "focus_tier"),
            sort_int(row, "repair_priority"),
            str(row.get("timezone_group") or ""),
            -float(row.get("seed_no_price") or 0.0),
            str(row.get("icao") or ""),
        )
    )
    return out


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_group = Counter(str(row.get("timezone_group")) for row in out_rows)
    by_tier = Counter(str(row.get("focus_tier")) for row in out_rows)
    by_reason = Counter(str(row.get("focus_reason")) for row in out_rows)
    runner_supported = [
        row for row in out_rows if row.get("weather_brain_gate") == "weather_brain_runner_supported"
    ]
    primary_rows = [row for row in out_rows if row.get("focus_tier") == 0]
    focus_groups = []
    for row in out_rows:
        group = str(row.get("timezone_group") or "")
        if group and group not in focus_groups:
            focus_groups.append(group)
    group_plan = []
    for group, _count in by_group.most_common(12):
        group_rows = [row for row in out_rows if str(row.get("timezone_group")) == group]
        first = group_rows[0] if group_rows else {}
        top_icaos = []
        for row in group_rows:
            icao = str(row.get("icao") or "")
            if icao and icao not in top_icaos:
                top_icaos.append(icao)
        seed_prices = [price for row in group_rows if (price := safe_float(row.get("seed_no_price"))) is not None]
        group_plan.append(
            {
                "timezone_group": group,
                "rows": len(group_rows),
                "runner_supported_rows": sum(
                    1 for row in group_rows if row.get("weather_brain_gate") == "weather_brain_runner_supported"
                ),
                "top_icaos": top_icaos[:6],
                "max_seed_no_price": round(max(seed_prices), 6) if seed_prices else None,
                "kyiv_offset_hours": first.get("kyiv_offset_hours"),
                "recommended_local_watch_window": first.get("recommended_local_watch_window"),
                "recommended_kyiv_watch_window": first.get("recommended_kyiv_watch_window"),
                "recommended_kyiv_watch_day_shift": first.get("recommended_kyiv_watch_day_shift"),
                "recommended_observer_mode": "fast_quote",
                "why": "late/reprice evidence; capture quote and depth before NO ask moves away",
            }
        )
    return {
        "rows": len(out_rows),
        "runner_supported_rows": len(runner_supported),
        "primary_focus_rows": len(primary_rows),
        "primary_focus_groups": [group for group in PRIMARY_FOCUS_GROUPS if by_group.get(group, 0) > 0],
        "focus_groups": focus_groups,
        "by_focus_group": dict(by_group.most_common(12)),
        "by_focus_tier": dict(by_tier.most_common(8)),
        "by_focus_reason": dict(by_reason.most_common(12)),
        "group_watch_plan": group_plan,
        "recommended_observer_mode": "fast_quote",
        "next_action": (
            "start with primary runner-supported groups, then secondary one-bucket late/reprice rows; "
            "collect quote/depth proof before market reprices"
        ),
    }


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    paper_payload = read_json(paper_json)
    out_rows = build_rows(paper_payload, generated)
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_early_focus_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": summarize(out_rows),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "tg_eligible_by_this_board": False,
            "orders_sent_by_this_board": 0,
            "scheduling_changed_by_this_board": False,
        },
        "source_paths": {"paper_json": str(paper_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Early Focus Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only early focus diagnosis**. No scheduler, no promotion, no Telegram/live eligibility.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Runner-supported rows: **{s.get('runner_supported_rows')}**",
        f"- Primary focus rows: **{s.get('primary_focus_rows')}**",
        f"- Primary focus groups: `{s.get('primary_focus_groups')}`",
        f"- Focus groups: `{s.get('focus_groups')}`",
        f"- By focus group: `{s.get('by_focus_group')}`",
        f"- Group watch plan: `{s.get('group_watch_plan')}`",
        f"- Next action: **{s.get('next_action')}**",
        "",
        "| Tier | Reason | Group | Kyiv watch | ICAO | Date | NO | Gate |",
        "|---:|---|---|---|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"| {row.get('focus_tier')} | {row.get('focus_reason')} | {row.get('timezone_group')} | "
            f"{row.get('recommended_kyiv_watch_window')} {row.get('recommended_kyiv_watch_day_shift')} | "
            f"`{row.get('icao')}` | {row.get('local_date')} | {row.get('seed_no_price')} | "
            f"{row.get('weather_brain_gate')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "focus_tier",
    "focus_reason",
    "recommended_local_watch_window",
    "recommended_kyiv_watch_window",
    "recommended_kyiv_watch_start_hour",
    "recommended_kyiv_watch_end_hour",
    "recommended_kyiv_watch_day_shift",
    "recommended_observer_mode",
    "recommended_action",
    "repair_priority",
    "capture_lane",
    "timezone_group",
    "kyiv_offset_hours",
    "icao",
    "city",
    "local_date",
    "strategy",
    "strategy_bucket",
    "weather_primary_bucket",
    "bucket_gap_above_primary",
    "seed_no_price",
    "timing_group",
    "paper_permission",
    "paper_timing_label",
    "preflip_signal_status",
    "diagnostic_blocker_reason_group",
    "weather_brain_gate",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, out_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in out_rows:
            writer.writerow(dict(row))


def run_weather_market_inertia_early_focus_board(
    *,
    paper_json: Path = PAPER_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(paper_json=paper_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_early_focus_board()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_early_focus_board "
        f"rows={s.get('rows')} "
        f"primary={s.get('primary_focus_rows')} "
        f"groups={s.get('primary_focus_groups')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
