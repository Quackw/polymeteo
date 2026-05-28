#!/usr/bin/env python3
"""Entry-quality audit for upper-bucket NO early shadow rows.

Read-only. Explains which entry bands, labels, cities, and quote-quality gates
separate the clean micro-live corridor from noisier shadow history.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EXIT_MONITOR_JSON = ANALYSIS_DIR / "thermal_core_upper_no_early_exit_monitor.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_entry_quality_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_upper_no_entry_quality_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_upper_no_entry_quality_audit.csv"

MICRO_LIVE_CAP = 0.08
FRESH_QUOTE_MAX_AGE_MIN = 120.0
PRICE_BANDS = [
    ("0.00-0.08_micro_live", 0.0, 0.08),
    ("0.08-0.12_paper_only", 0.08, 0.12),
    ("0.12-0.18_research_shadow", 0.12, 0.18),
    ("0.18+_research_only", 0.18, 1.0),
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def payload_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def row_price(row: Mapping[str, Any]) -> Optional[float]:
    return safe_float(row.get("entry_price"), safe_float(row.get("price")))


def row_pnl(row: Mapping[str, Any]) -> float:
    return safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0


def row_win(row: Mapping[str, Any]) -> Optional[bool]:
    if not row.get("is_closed"):
        return None
    return row_pnl(row) > 0


def quote_fresh(row: Mapping[str, Any]) -> bool:
    age = safe_float(row.get("quote_snapshot_age_min"))
    return age is not None and age <= FRESH_QUOTE_MAX_AGE_MIN


def price_band(price: Optional[float]) -> str:
    if price is None:
        return "missing_price"
    for label, low, high in PRICE_BANDS:
        if price >= low and price <= high:
            return label
    return "outside_expected_range"


def qualifies_micro_live(row: Mapping[str, Any]) -> bool:
    price = row_price(row)
    return bool(
        price is not None
        and price <= MICRO_LIVE_CAP
        and quote_fresh(row)
        and str(row.get("side") or "").upper() == "NO"
        and str(row.get("exit_status") or "") in {"target_hit", "timeout"}
    )


def qualifies_micro_live_cap_fresh(row: Mapping[str, Any]) -> bool:
    price = row_price(row)
    return bool(
        price is not None
        and price <= MICRO_LIVE_CAP
        and quote_fresh(row)
        and str(row.get("side") or "").upper() == "NO"
    )


def exclusion_reasons(row: Mapping[str, Any]) -> list[str]:
    reasons: list[str] = []
    price = row_price(row)
    if price is None:
        reasons.append("missing_entry_price")
    elif price > MICRO_LIVE_CAP:
        reasons.append(f"entry_above_cap:{price:.3f}>{MICRO_LIVE_CAP:.2f}")
    if not quote_fresh(row):
        age = safe_float(row.get("quote_snapshot_age_min"))
        reasons.append(f"quote_not_fresh:{age}" if age is not None else "quote_age_missing")
    if str(row.get("side") or "").upper() != "NO":
        reasons.append("side_not_no")
    if str(row.get("exit_status") or "") not in {"target_hit", "timeout"}:
        reasons.append(f"exit_status_not_clean:{row.get('exit_status')}")
    return reasons


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    closed = [row for row in rows if row.get("is_closed")]
    wins = [row for row in closed if row_win(row) is True]
    losses = [row for row in closed if row_win(row) is False]
    pending = [row for row in rows if not row.get("is_closed")]
    prices = [row_price(row) for row in rows]
    prices = [price for price in prices if price is not None]
    return {
        "rows": len(rows),
        "closed": len(closed),
        "wins": len(wins),
        "losses_or_flat": len(losses),
        "pending": len(pending),
        "win_rate_closed": round(len(wins) / len(closed), 4) if closed else None,
        "paper_pnl_usd": round(sum(row_pnl(row) for row in closed), 4),
        "avg_entry_price": round(sum(prices) / len(prices), 4) if prices else None,
        "min_entry_price": min(prices) if prices else None,
        "max_entry_price": max(prices) if prices else None,
        "by_exit_status": dict(sorted(Counter(str(row.get("exit_status") or "unknown") for row in rows).items())),
        "by_label": dict(sorted(Counter(str(row.get("thermal_core_label") or "unknown") for row in rows).items())),
        "by_icao": dict(sorted(Counter(str(row.get("icao") or "UNKNOWN") for row in rows).items())),
    }


def summarize_by(rows: Sequence[Mapping[str, Any]], key: str) -> Dict[str, Any]:
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[str(row.get(key) or "unknown")].append(row)
    return {group_key: summarize(group_rows) for group_key, group_rows in sorted(groups.items())}


def summarize_by_price_band(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[price_band(row_price(row))].append(row)
    return {group_key: summarize(group_rows) for group_key, group_rows in sorted(groups.items())}


def diagnostic_rows(rows: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    output: list[Dict[str, Any]] = []
    for row in rows:
        price = row_price(row)
        output.append(
            {
                "order_key": row.get("order_key"),
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "label": row.get("thermal_core_label"),
                "entry_price": price,
                "price_band": price_band(price),
                "exit_status": row.get("exit_status"),
                "is_win": row_win(row),
                "paper_pnl_usd": row_pnl(row),
                "quote_snapshot_age_min": safe_float(row.get("quote_snapshot_age_min")),
                "micro_live_eligible": qualifies_micro_live(row),
                "exclusion_reasons": exclusion_reasons(row),
            }
        )
    return output


def top_loss_rows(rows: Sequence[Mapping[str, Any]], limit: int = 10) -> list[Dict[str, Any]]:
    losses = [row for row in diagnostic_rows(rows) if row.get("is_win") is False]
    return sorted(losses, key=lambda row: safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0)[:limit]


def build_payload(
    *,
    exit_monitor_json: Path = EXIT_MONITOR_JSON,
    generated_at_utc: str | None = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    exit_payload = read_json(exit_monitor_json, {})
    rows = payload_rows(exit_payload if isinstance(exit_payload, Mapping) else {})
    eligible = [row for row in rows if qualifies_micro_live(row)]
    cap_fresh = [row for row in rows if qualifies_micro_live_cap_fresh(row)]
    excluded = [row for row in rows if not qualifies_micro_live(row)]
    diagnostics = diagnostic_rows(rows)
    exclusion_counter: Counter[str] = Counter()
    for row in diagnostics:
        for reason in row.get("exclusion_reasons") or []:
            exclusion_counter[str(reason).split(":", 1)[0]] += 1
    label_detail = summarize_by(eligible, "thermal_core_label")
    city_detail = summarize_by(eligible, "icao")
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_upper_no_entry_quality_audit",
        "read_only": True,
        "real_money_enabled": False,
        "source_paths": {"upper_no_early_exit_monitor": str(exit_monitor_json)},
        "policy": {
            "micro_live_cap": MICRO_LIVE_CAP,
            "fresh_quote_max_age_min": FRESH_QUOTE_MAX_AGE_MIN,
            "eligible_exit_statuses": ["target_hit", "timeout"],
            "real_money_requires_explicit_confirmation": True,
        },
        "input_summary": exit_payload.get("summary") if isinstance(exit_payload, Mapping) else {},
        "all_rows_summary": summarize(rows),
        "micro_live_cap_fresh_summary": summarize(cap_fresh),
        "micro_live_cap_fresh_loss_rows": top_loss_rows(cap_fresh),
        "micro_live_candidate_summary": summarize(eligible),
        "excluded_summary": summarize(excluded),
        "by_price_band": summarize_by_price_band(rows),
        "micro_live_candidate_by_label": label_detail,
        "micro_live_candidate_by_city": city_detail,
        "exclusion_reason_counts": dict(sorted(exclusion_counter.items())),
        "loss_rows": top_loss_rows(rows),
        "diagnostic_rows": diagnostics,
        "operator_takeaways": {
            "micro_live_candidate_rows": len(eligible),
            "micro_live_candidate_losses_or_flat": summarize(eligible)["losses_or_flat"],
            "micro_live_candidate_win_rate": summarize(eligible)["win_rate_closed"],
            "micro_live_cap_fresh_rows": len(cap_fresh),
            "micro_live_cap_fresh_losses_or_flat": summarize(cap_fresh)["losses_or_flat"],
            "micro_live_cap_fresh_win_rate": summarize(cap_fresh)["win_rate_closed"],
            "keep_cap_0_08": (
                summarize(eligible)["losses_or_flat"] == 0
                and summarize(cap_fresh)["losses_or_flat"] == 0
                and len(eligible) >= 8
            ),
            "avoid_expensive_entries": any("entry_above_cap" in reason for row in diagnostics for reason in row["exclusion_reasons"]),
            "freshness_is_material": exclusion_counter.get("quote_not_fresh", 0) > 0,
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    takeaways = payload.get("operator_takeaways") if isinstance(payload.get("operator_takeaways"), Mapping) else {}
    candidate = (
        payload.get("micro_live_candidate_summary")
        if isinstance(payload.get("micro_live_candidate_summary"), Mapping)
        else {}
    )
    cap_fresh = (
        payload.get("micro_live_cap_fresh_summary")
        if isinstance(payload.get("micro_live_cap_fresh_summary"), Mapping)
        else {}
    )
    all_rows = payload.get("all_rows_summary") if isinstance(payload.get("all_rows_summary"), Mapping) else {}
    lines = [
        "# Upper NO Entry Quality Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only audit. No orders, no live flags, no money.",
        "",
        "## Takeaways",
        "",
        f"- Raw shadow rows: **{all_rows.get('rows')}**, wins/losses: **{all_rows.get('wins')} / {all_rows.get('losses_or_flat')}**",
        (
            f"- Micro-live candidate rows: **{candidate.get('rows')}**, "
            f"wins/losses: **{candidate.get('wins')} / {candidate.get('losses_or_flat')}**"
        ),
        (
            f"- Cap/fresh rows before clean-exit filter: **{cap_fresh.get('rows')}**, "
            f"wins/losses: **{cap_fresh.get('wins')} / {cap_fresh.get('losses_or_flat')}**"
        ),
        f"- Keep cap 0.08: **{takeaways.get('keep_cap_0_08')}**",
        f"- Freshness material: **{takeaways.get('freshness_is_material')}**",
        f"- Avoid expensive entries: **{takeaways.get('avoid_expensive_entries')}**",
        "",
        "## Price Bands",
        "",
        "| Band | Rows | Wins | Losses/flat | Win rate | PnL |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for band, summary in (payload.get("by_price_band") or {}).items():
        lines.append(
            f"| {band} | {summary.get('rows')} | {summary.get('wins')} | "
            f"{summary.get('losses_or_flat')} | {summary.get('win_rate_closed')} | {summary.get('paper_pnl_usd')} |"
        )
    lines.extend(["", "## Candidate Labels", "", "| Label | Rows | Wins | Losses/flat | PnL |", "| --- | ---: | ---: | ---: | ---: |"])
    for label, summary in (payload.get("micro_live_candidate_by_label") or {}).items():
        lines.append(
            f"| {label} | {summary.get('rows')} | {summary.get('wins')} | "
            f"{summary.get('losses_or_flat')} | {summary.get('paper_pnl_usd')} |"
        )
    lines.extend(["", "## Loss Rows", "", "| ICAO | Label | Entry | Status | PnL | Exclusion reasons |", "| --- | --- | ---: | --- | ---: | --- |"])
    for row in payload.get("loss_rows") or []:
        lines.append(
            f"| {row.get('icao')} | {row.get('label')} | {row.get('entry_price')} | "
            f"{row.get('exit_status')} | {row.get('paper_pnl_usd')} | {', '.join(row.get('exclusion_reasons') or [])} |"
        )
    return "\n".join(lines) + "\n"


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "order_key",
        "icao",
        "city",
        "local_date",
        "label",
        "entry_price",
        "price_band",
        "exit_status",
        "is_win",
        "paper_pnl_usd",
        "quote_snapshot_age_min",
        "micro_live_eligible",
        "exclusion_reasons",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            output = dict(row)
            output["exclusion_reasons"] = ",".join(str(reason) for reason in row.get("exclusion_reasons") or [])
            writer.writerow(output)


def run_thermal_core_upper_no_entry_quality_audit(
    *,
    exit_monitor_json: Path = EXIT_MONITOR_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(exit_monitor_json=exit_monitor_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    diagnostic_value = payload.get("diagnostic_rows")
    write_csv(output_csv, diagnostic_value if isinstance(diagnostic_value, list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_upper_no_entry_quality_audit()
    summary = payload["micro_live_candidate_summary"]
    print(
        "thermal_core_upper_no_entry_quality_audit "
        f"candidate={summary['wins']}/{summary['losses_or_flat']} "
        f"rows={summary['rows']} -> {OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
