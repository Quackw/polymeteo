#!/usr/bin/env python3
"""Audit the combined Upper NO strict-fresh live-candidate layer.

Read-only. Combines post_peak_upper_NO and pre_peak_stall_upper_NO under one
strict Upper NO class, but does not enable live trading or place orders.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
ENTRY_QUALITY_JSON = ANALYSIS_DIR / "thermal_core_upper_no_entry_quality_audit.json"
SHADOW_INTEGRITY_JSON = ANALYSIS_DIR / "thermal_core_upper_no_shadow_integrity_audit.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_combined_live_candidate_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_upper_no_combined_live_candidate_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_upper_no_combined_live_candidate_audit.csv"

ALLOWED_LABELS = {"post_peak_upper_NO", "pre_peak_stall_upper_NO"}
STRICT_CAP = 0.08
FRESH_QUOTE_MAX_AGE_MIN = 120.0
MIN_CLOSED_FOR_MANUAL_REVIEW = 8


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def safe_float(value: Any, default: float = 0.0) -> float:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def label(row: Mapping[str, Any]) -> str:
    return str(row.get("label") or row.get("thermal_core_label") or "")


def entry_price(row: Mapping[str, Any]) -> float:
    return safe_float(row.get("entry_price"), safe_float(row.get("price")))


def diagnostic_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("diagnostic_rows")
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def is_combined_strict(row: Mapping[str, Any]) -> bool:
    return (
        label(row) in ALLOWED_LABELS
        and row.get("micro_live_eligible") is True
        and entry_price(row) <= STRICT_CAP
        and safe_float(row.get("quote_snapshot_age_min"), 999999.0) <= FRESH_QUOTE_MAX_AGE_MIN
    )


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    wins = [row for row in rows if safe_float(row.get("paper_pnl_usd")) > 0]
    losses = [row for row in rows if safe_float(row.get("paper_pnl_usd")) <= 0]
    prices = [entry_price(row) for row in rows]
    by_label = Counter(label(row) or "unknown" for row in rows)
    by_icao = Counter(str(row.get("icao") or "UNKNOWN") for row in rows)
    by_exit = Counter(str(row.get("exit_status") or "unknown") for row in rows)
    return {
        "rows": len(rows),
        "closed": len(rows),
        "wins": len(wins),
        "losses_or_flat": len(losses),
        "pending": 0,
        "win_rate_closed": round(len(wins) / len(rows), 4) if rows else None,
        "paper_pnl_usd": round(sum(safe_float(row.get("paper_pnl_usd")) for row in rows), 4),
        "avg_entry_price": round(sum(prices) / len(prices), 4) if prices else None,
        "min_entry_price": min(prices) if prices else None,
        "max_entry_price": max(prices) if prices else None,
        "by_label": dict(sorted(by_label.items())),
        "by_icao": dict(sorted(by_icao.items())),
        "by_exit_status": dict(sorted(by_exit.items())),
    }


def city_rows(rows: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get("icao") or "UNKNOWN")].append(row)
    output = []
    for icao, group in grouped.items():
        summary = summarize(group)
        output.append(
            {
                "icao": icao,
                "city": next((row.get("city") for row in group if row.get("city")), icao),
                **summary,
            }
        )
    output.sort(key=lambda row: (-int(row["wins"]), str(row["icao"])))
    return output


def row_output(row: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city") or row.get("icao"),
        "local_date": row.get("local_date"),
        "label": label(row),
        "entry_price": entry_price(row),
        "exit_status": row.get("exit_status"),
        "paper_pnl_usd": safe_float(row.get("paper_pnl_usd")),
        "quote_snapshot_age_min": safe_float(row.get("quote_snapshot_age_min"), -1.0),
    }


def build_payload(
    *,
    entry_quality_json: Path = ENTRY_QUALITY_JSON,
    shadow_integrity_json: Path = SHADOW_INTEGRITY_JSON,
    generated_at_utc: str | None = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    entry_quality = read_json(entry_quality_json, {})
    shadow_integrity = read_json(shadow_integrity_json, {})
    rows = [row for row in diagnostic_rows(entry_quality) if label(row) in ALLOWED_LABELS]
    strict_rows = [row for row in rows if is_combined_strict(row)]
    strict_summary = summarize(strict_rows)
    closed = int(strict_summary.get("closed") or 0)
    losses = int(strict_summary.get("losses_or_flat") or 0)
    ready = closed >= MIN_CLOSED_FOR_MANUAL_REVIEW and losses == 0
    verdict = "ready_for_manual_micro_live_review_not_auto_live" if ready else "collect_more_strict_evidence"
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_upper_no_combined_live_candidate_audit",
        "read_only": True,
        "real_money_enabled": False,
        "micro_live_enabled": False,
        "auto_live_allowed": False,
        "operator_approval_required": True,
        "combined_class": "upper_NO_strict_fresh_combined",
        "allowed_labels": sorted(ALLOWED_LABELS),
        "verdict": verdict,
        "manual_micro_live_ready": ready,
        "policy": {
            "entry_no_price_max": STRICT_CAP,
            "quote_age_max_min": FRESH_QUOTE_MAX_AGE_MIN,
            "min_closed_for_manual_review": MIN_CLOSED_FOR_MANUAL_REVIEW,
            "stake_usd": 1.0,
            "max_open_trades": 1,
            "max_trades_per_day": 2,
            "daily_loss_stop_usd": 1.0,
            "manual_review_only": True,
            "live_flags_to_remain_off_until_explicit_confirmation": True,
        },
        "shadow_integrity_reference": {
            "cap_0_08_ecological_strict_fresh_summary": shadow_integrity.get(
                "cap_0_08_ecological_strict_fresh_summary"
            ),
            "cap_0_08_deadline_strict_summary": shadow_integrity.get("cap_0_08_deadline_strict_summary"),
            "raw_shadow_summary": shadow_integrity.get("raw_shadow_summary"),
        },
        "combined_strict_summary": strict_summary,
        "combined_strict_city_rows": city_rows(strict_rows),
        "combined_strict_rows": [row_output(row) for row in strict_rows],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("combined_strict_summary") if isinstance(payload.get("combined_strict_summary"), Mapping) else {}
    lines = [
        "# Combined Upper NO Strict-Fresh Candidate Audit",
        "",
        "Read-only audit. No live flags, no orders.",
        "",
        "## Verdict",
        "",
        f"- Combined class: **{payload.get('combined_class')}**",
        f"- Verdict: **{payload.get('verdict')}**",
        f"- Manual micro-live ready: **{payload.get('manual_micro_live_ready')}**",
        f"- Allowed labels: `{payload.get('allowed_labels')}`",
        f"- Real-money enabled: **{payload.get('real_money_enabled')}**",
        f"- Micro-live enabled: **{payload.get('micro_live_enabled')}**",
        "",
        "## Summary",
        "",
        f"- Closed / wins / loss-flat: **{summary.get('closed')} / {summary.get('wins')} / {summary.get('losses_or_flat')}**",
        f"- Win rate: **{summary.get('win_rate_closed')}**",
        f"- By label: `{summary.get('by_label')}`",
        f"- By ICAO: `{summary.get('by_icao')}`",
        "",
        "## Policy",
        "",
    ]
    policy = payload.get("policy") if isinstance(payload.get("policy"), Mapping) else {}
    for key, value in policy.items():
        lines.append(f"- {key}: `{value}`")
    lines.extend(["", "## Rows", "", "| icao | city | label | entry | pnl |", "| --- | --- | --- | ---: | ---: |"])
    for row in payload.get("combined_strict_rows") or []:
        lines.append(
            f"| {row.get('icao')} | {row.get('city')} | {row.get('label')} | "
            f"{row.get('entry_price')} | {row.get('paper_pnl_usd')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["icao", "city", "local_date", "label", "entry_price", "exit_status", "paper_pnl_usd", "quote_snapshot_age_min"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def run_thermal_core_upper_no_combined_live_candidate_audit(
    *,
    entry_quality_json: Path = ENTRY_QUALITY_JSON,
    shadow_integrity_json: Path = SHADOW_INTEGRITY_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(entry_quality_json=entry_quality_json, shadow_integrity_json=shadow_integrity_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("combined_strict_rows") if isinstance(payload.get("combined_strict_rows"), list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_upper_no_combined_live_candidate_audit()
    summary = payload["combined_strict_summary"]
    print(
        "thermal_core_upper_no_combined_live_candidate_audit "
        f"verdict={payload['verdict']} "
        f"combined={summary['wins']}/{summary['losses_or_flat']} "
        f"ready={payload['manual_micro_live_ready']} -> {OUTPUT_JSON}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
