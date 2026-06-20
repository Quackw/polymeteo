#!/usr/bin/env python3
"""Read-only blocker board for open strict windows with zero candidates.

This board explains why an entry window can be open while the strict paper
signal board still has zero candidates. It reads existing strict paper output
only. It does not send Telegram messages, place orders, change risk, toggle
live flags, or change paper permissions.
"""

from __future__ import annotations

import csv
import json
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
STRICT_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
OBSERVER_JSON = ANALYSIS_DIR / "weather_brain_strict_window_observer.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_strict_window_blocker_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_strict_window_blocker_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_strict_window_blocker_board.csv"

WINDOW_STATUSES = {"entry_window", "sniper_window_watch"}

CSV_FIELDS = [
    "rank",
    "window_blocker_class",
    "window_blocker_reason",
    "next_action",
    "icao",
    "city",
    "local_date",
    "strategy",
    "paper_permission",
    "paper_outcome",
    "city_timing_status",
    "paper_timing_label",
    "diagnostic_blocker_class",
    "diagnostic_blocker_reason_group",
    "effective_flow_blocker_class",
    "timing_allowed_failure_class",
    "timing_allowed_core_repair_class",
    "post_timing_primary_blocker_class",
    "price_context_repair_class",
    "telegram_row_state",
    "strategy_bucket",
    "preflip_model_quality_only",
    "preflip_candidate_core_probability",
    "preflip_candidate_market_no_price",
    "preflip_candidate_market_yes_price",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def is_current_window(row: Mapping[str, Any]) -> bool:
    status = str(row.get("city_timing_status") or "").strip()
    effective = str(row.get("effective_flow_blocker_class") or "").strip()
    return status in WINDOW_STATUSES and effective != "historical_local_date"


def is_historical_window(row: Mapping[str, Any]) -> bool:
    status = str(row.get("city_timing_status") or "").strip()
    effective = str(row.get("effective_flow_blocker_class") or "").strip()
    return status in WINDOW_STATUSES and effective == "historical_local_date"


def is_actual_entry(row: Mapping[str, Any]) -> bool:
    return str(row.get("city_timing_status") or "").strip() == "entry_window"


def blocker(row: Mapping[str, Any]) -> tuple[str, str, str]:
    failure = str(row.get("timing_allowed_failure_class") or "").strip()
    core_repair = str(row.get("timing_allowed_core_repair_class") or "").strip()
    post = str(row.get("post_timing_primary_blocker_class") or "").strip()
    price = str(row.get("price_context_repair_class") or "").strip()
    reason = str(row.get("diagnostic_blocker_reason_group") or "").strip()
    effective = str(row.get("effective_flow_blocker_class") or "").strip()
    permission = str(row.get("paper_permission") or "").strip()

    if failure == "strategy_not_selected_by_preflip_alignment" or price == "strategy_not_selected_by_preflip_alignment":
        return (
            "strategy_not_selected",
            failure or price,
            "repair pre-flip strategy selection before strict review",
        )
    if failure == "core_probability_too_low" or core_repair == "core_probability_repair_needed":
        return (
            "probability_surface_quality",
            failure or core_repair,
            "refresh model/Herbie probability surface before strict promotion",
        )
    if core_repair == "repair_bucket_alignment_before_core_confirmation" or "bucket_alignment" in reason:
        return (
            "bucket_alignment",
            core_repair or reason,
            "repair bucket alignment before treating the row as strict-ready",
        )
    if permission == "paper_watch_only_brain_uncertain" or "brain_uncertain" in reason:
        return (
            "brain_uncertain",
            permission or reason,
            "keep review-only until the weather brain leaves uncertain mode",
        )
    if post:
        return (post, post, str(row.get("post_timing_primary_next_action") or "review post-window blocker"))
    if price and price != "ok":
        return (price, price, "repair price/quote context before strict review")
    if effective:
        return (effective, effective, "repair effective flow blocker before strict review")
    return ("unknown_window_blocker", "unknown", "inspect row before changing gates")


def compact_row(row: Mapping[str, Any], *, rank: int) -> dict[str, Any]:
    blocker_class, blocker_reason, next_action = blocker(row)
    out = {
        "rank": rank,
        "window_blocker_class": blocker_class,
        "window_blocker_reason": blocker_reason,
        "next_action": next_action,
    }
    for key in CSV_FIELDS:
        if key in out:
            continue
        value = row.get(key)
        if value not in (None, "", [], {}):
            out[key] = value
    return out


def build_payload() -> dict[str, Any]:
    strict = read_json(STRICT_JSON)
    observer = read_json(OBSERVER_JSON)
    strict_summary = summary(strict)
    observer_summary = summary(observer)
    strict_rows = rows(strict)
    candidates = [row for row in strict_rows if bool(row.get("strict_paper_signal_candidate"))]
    current_rows = [row for row in strict_rows if is_current_window(row)]
    historical_window_rows = [row for row in strict_rows if is_historical_window(row)]
    actual_entry_rows = [row for row in current_rows if is_actual_entry(row)]
    compacted = [compact_row(row, rank=idx + 1) for idx, row in enumerate(current_rows[:50])]

    blocker_counts = Counter(row.get("window_blocker_class") for row in compacted)
    actual_entry_blocker_counts = Counter(
        blocker(row)[0]
        for row in actual_entry_rows
    )

    summary_payload = {
        "strict_rows": strict_summary.get("rows") or len(strict_rows),
        "strict_paper_signal_candidates": len(candidates),
        "current_window_rows": len(current_rows),
        "historical_window_rows_excluded": len(historical_window_rows),
        "actual_entry_window_rows": len(actual_entry_rows),
        "sniper_window_watch_rows": sum(
            1 for row in current_rows if str(row.get("city_timing_status") or "") == "sniper_window_watch"
        ),
        "by_window_blocker_class": dict(blocker_counts.most_common()),
        "by_actual_entry_blocker_class": dict(actual_entry_blocker_counts.most_common()),
        "by_city_timing_status": dict(Counter(str(row.get("city_timing_status") or "") for row in current_rows)),
        "by_diagnostic_blocker_class": dict(
            Counter(str(row.get("diagnostic_blocker_class") or "") for row in current_rows).most_common()
        ),
        "by_effective_flow_blocker_class": dict(
            Counter(str(row.get("effective_flow_blocker_class") or "") for row in current_rows).most_common()
        ),
        "by_timing_allowed_failure_class": dict(
            Counter(str(row.get("timing_allowed_failure_class") or "none") for row in current_rows).most_common()
        ),
        "by_price_context_repair_class": dict(
            Counter(str(row.get("price_context_repair_class") or "none") for row in current_rows).most_common()
        ),
        "observer_status": observer.get("status") or observer_summary.get("status"),
        "observer_entry_window_rows": observer.get("entry_window_rows") or observer_summary.get("entry_window_rows"),
        "observer_active_entry_rows": observer.get("active_entry_rows") or observer_summary.get("active_entry_rows"),
        "telegram_auto_send_allowed_by_this_board": strict_summary.get("telegram_auto_send_allowed_by_this_board"),
        "next_action": (
            "repair probability-surface, strategy-selection, bucket-alignment, and brain-certainty blockers before "
            "considering any gate changes"
        ),
    }

    return {
        "generated_at_utc": now_utc(),
        "mode": "weather_brain_strict_window_blocker_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "telegram_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "trading_logic_changed": False,
        "source_paths": {
            "strict": str(STRICT_JSON),
            "observer": str(OBSERVER_JSON),
        },
        "summary": summary_payload,
        "rows": compacted,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Weather Brain Strict Window Blocker Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: no Telegram sends, no orders, no live flags, no risk changes.",
        "",
        f"- Strict rows: **{s.get('strict_rows')}**",
        f"- Strict candidates: **{s.get('strict_paper_signal_candidates')}**",
        f"- Current window rows: **{s.get('current_window_rows')}**",
        f"- Actual entry-window rows: **{s.get('actual_entry_window_rows')}**",
        f"- Sniper-watch rows: **{s.get('sniper_window_watch_rows')}**",
        f"- Blockers: `{s.get('by_window_blocker_class')}`",
        f"- Actual entry blockers: `{s.get('by_actual_entry_blocker_class')}`",
        f"- Effective flow blockers: `{s.get('by_effective_flow_blocker_class')}`",
        f"- Price repair classes: `{s.get('by_price_context_repair_class')}`",
        f"- Next action: {s.get('next_action')}",
        "",
        "| Rank | ICAO | Timing | Strategy | Blocker | Reason | Next action |",
        "|---:|---|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {rank} | `{icao}` | {timing} | {strategy} | {blocker} | {reason} | {action} |".format(
                rank=row.get("rank"),
                icao=row.get("icao"),
                timing=row.get("city_timing_status"),
                strategy=row.get("strategy"),
                blocker=row.get("window_blocker_class"),
                reason=row.get("window_blocker_reason"),
                action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def main() -> int:
    payload = build_payload()
    write_outputs(payload)
    s = payload["summary"]
    print(
        "weather_brain_strict_window_blocker_board "
        f"window_rows={s['current_window_rows']} entry_rows={s['actual_entry_window_rows']} "
        f"candidates={s['strict_paper_signal_candidates']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
