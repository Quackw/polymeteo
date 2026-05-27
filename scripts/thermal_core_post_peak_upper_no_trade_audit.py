#!/usr/bin/env python3
"""Trade audit for post_peak_upper_NO.

Read-only. This audits observed paper/shadow entries for the target strategy
label, separates strict live-candidate rows from research-only rows, and keeps
neighbor labels out of the strategy verdict.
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
EXIT_MONITOR_JSON = ANALYSIS_DIR / "thermal_core_upper_no_early_exit_monitor.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_post_peak_upper_no_trade_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_post_peak_upper_no_trade_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_post_peak_upper_no_trade_audit.csv"

TARGET_LABEL = "post_peak_upper_NO"
STRICT_CAP = 0.08
FRESH_QUOTE_MAX_AGE_MIN = 120.0
MIN_STRICT_CLOSED_FOR_REVIEW = 8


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


def rows_from_entry_quality(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("diagnostic_rows")
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def row_label(row: Mapping[str, Any]) -> str:
    return str(row.get("label") or row.get("thermal_core_label") or "")


def row_price(row: Mapping[str, Any]) -> float:
    return safe_float(row.get("entry_price"), safe_float(row.get("price")))


def is_strict_candidate(row: Mapping[str, Any]) -> bool:
    return (
        row_label(row) == TARGET_LABEL
        and row.get("micro_live_eligible") is True
        and row_price(row) <= STRICT_CAP
        and safe_float(row.get("quote_snapshot_age_min"), 999999.0) <= FRESH_QUOTE_MAX_AGE_MIN
    )


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    wins = [row for row in rows if safe_float(row.get("paper_pnl_usd")) > 0]
    losses = [row for row in rows if safe_float(row.get("paper_pnl_usd")) <= 0]
    by_exit = Counter(str(row.get("exit_status") or "unknown") for row in rows)
    by_icao = Counter(str(row.get("icao") or "UNKNOWN") for row in rows)
    by_band = Counter(str(row.get("price_band") or "unknown") for row in rows)
    prices = [row_price(row) for row in rows]
    pnl = round(sum(safe_float(row.get("paper_pnl_usd")) for row in rows), 4)
    return {
        "rows": len(rows),
        "closed": len(rows),
        "wins": len(wins),
        "losses_or_flat": len(losses),
        "win_rate_closed": round(len(wins) / len(rows), 4) if rows else None,
        "paper_pnl_usd": pnl,
        "avg_entry_price": round(sum(prices) / len(prices), 4) if prices else None,
        "min_entry_price": min(prices) if prices else None,
        "max_entry_price": max(prices) if prices else None,
        "by_exit_status": dict(sorted(by_exit.items())),
        "by_icao": dict(sorted(by_icao.items())),
        "by_price_band": dict(sorted(by_band.items())),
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
    output.sort(key=lambda row: (-int(row["wins"]), int(row["losses_or_flat"]), str(row["icao"])))
    return output


def trade_output(row: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city") or row.get("icao"),
        "local_date": row.get("local_date"),
        "label": row_label(row),
        "entry_price": row_price(row),
        "price_band": row.get("price_band"),
        "exit_status": row.get("exit_status"),
        "paper_pnl_usd": safe_float(row.get("paper_pnl_usd")),
        "quote_snapshot_age_min": safe_float(row.get("quote_snapshot_age_min"), -1.0),
        "micro_live_eligible": bool(row.get("micro_live_eligible")),
        "strict_candidate": is_strict_candidate(row),
        "exclusion_reasons": list(row.get("exclusion_reasons") or []),
    }


def build_payload(
    *,
    entry_quality_json: Path = ENTRY_QUALITY_JSON,
    exit_monitor_json: Path = EXIT_MONITOR_JSON,
    generated_at_utc: str | None = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    entry_quality = read_json(entry_quality_json, {})
    exit_monitor = read_json(exit_monitor_json, {})
    all_rows = rows_from_entry_quality(entry_quality)
    target_rows = [row for row in all_rows if row_label(row) == TARGET_LABEL]
    strict_rows = [row for row in target_rows if is_strict_candidate(row)]
    non_strict_rows = [row for row in target_rows if not is_strict_candidate(row)]
    loss_rows = [row for row in target_rows if safe_float(row.get("paper_pnl_usd")) <= 0]
    strict_summary = summarize(strict_rows)
    strict_closed = int(strict_summary.get("closed") or 0)
    strict_losses = int(strict_summary.get("losses_or_flat") or 0)
    readiness_gap = max(0, MIN_STRICT_CLOSED_FOR_REVIEW - strict_closed)
    verdict = (
        "manual_review_candidate_layer_stable_wait_more_evidence"
        if strict_losses == 0 and strict_closed < MIN_STRICT_CLOSED_FOR_REVIEW
        else "manual_review_candidate_layer_ready_for_operator_review"
        if strict_losses == 0
        else "strict_layer_has_losses_do_not_promote"
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_post_peak_upper_no_trade_audit",
        "read_only": True,
        "real_money_enabled": False,
        "micro_live_enabled": False,
        "target_label": TARGET_LABEL,
        "source_paths": {
            "entry_quality_audit": str(entry_quality_json),
            "upper_no_early_exit_monitor": str(exit_monitor_json),
        },
        "input_summary": exit_monitor.get("summary") if isinstance(exit_monitor, Mapping) else {},
        "policy": {
            "strict_layer": "post_peak_upper_NO_cap0.08_fresh_strict",
            "entry_no_price_max": STRICT_CAP,
            "quote_age_max_min": FRESH_QUOTE_MAX_AGE_MIN,
            "min_closed_for_review": MIN_STRICT_CLOSED_FOR_REVIEW,
            "manual_review_only": True,
            "auto_live_allowed": False,
        },
        "verdict": verdict,
        "readiness_gap_closed_cases": readiness_gap,
        "all_post_peak_summary": summarize(target_rows),
        "strict_candidate_summary": strict_summary,
        "non_strict_summary": summarize(non_strict_rows),
        "loss_flat_summary": summarize(loss_rows),
        "city_rows": city_rows(target_rows),
        "strict_city_rows": city_rows(strict_rows),
        "loss_flat_rows": [trade_output(row) for row in loss_rows],
        "trade_rows": [trade_output(row) for row in target_rows],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    all_summary = payload.get("all_post_peak_summary") if isinstance(payload.get("all_post_peak_summary"), Mapping) else {}
    strict = payload.get("strict_candidate_summary") if isinstance(payload.get("strict_candidate_summary"), Mapping) else {}
    non_strict = payload.get("non_strict_summary") if isinstance(payload.get("non_strict_summary"), Mapping) else {}
    loss = payload.get("loss_flat_summary") if isinstance(payload.get("loss_flat_summary"), Mapping) else {}
    lines = [
        "# post_peak_upper_NO Trade Audit",
        "",
        "Read-only audit. No live flags, no orders.",
        "",
        "## Verdict",
        "",
        f"- Verdict: **{payload.get('verdict')}**",
        f"- Readiness gap closed cases: **{payload.get('readiness_gap_closed_cases')}**",
        "",
        "## Summary",
        "",
        "| layer | rows | wins | loss-flat | win rate | pnl | avg entry |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        f"| all post_peak_upper_NO | {all_summary.get('rows')} | {all_summary.get('wins')} | {all_summary.get('losses_or_flat')} | {all_summary.get('win_rate_closed')} | {all_summary.get('paper_pnl_usd')} | {all_summary.get('avg_entry_price')} |",
        f"| strict cap0.08 fresh | {strict.get('rows')} | {strict.get('wins')} | {strict.get('losses_or_flat')} | {strict.get('win_rate_closed')} | {strict.get('paper_pnl_usd')} | {strict.get('avg_entry_price')} |",
        f"| non-strict/research | {non_strict.get('rows')} | {non_strict.get('wins')} | {non_strict.get('losses_or_flat')} | {non_strict.get('win_rate_closed')} | {non_strict.get('paper_pnl_usd')} | {non_strict.get('avg_entry_price')} |",
        f"| loss-flat rows | {loss.get('rows')} | {loss.get('wins')} | {loss.get('losses_or_flat')} | {loss.get('win_rate_closed')} | {loss.get('paper_pnl_usd')} | {loss.get('avg_entry_price')} |",
        "",
        "## Strict Cities",
        "",
        "| icao | city | rows | wins | loss-flat | pnl |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for row in payload.get("strict_city_rows") or []:
        lines.append(
            f"| {row.get('icao')} | {row.get('city')} | {row.get('rows')} | {row.get('wins')} | "
            f"{row.get('losses_or_flat')} | {row.get('paper_pnl_usd')} |"
        )
    lines.extend(["", "## Loss/Flat Rows", "", "| icao | city | entry | pnl | reasons |", "| --- | --- | ---: | ---: | --- |"])
    for row in payload.get("loss_flat_rows") or []:
        lines.append(
            f"| {row.get('icao')} | {row.get('city')} | {row.get('entry_price')} | {row.get('paper_pnl_usd')} | "
            f"{', '.join(row.get('exclusion_reasons') or [])} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "icao",
        "city",
        "local_date",
        "label",
        "entry_price",
        "price_band",
        "exit_status",
        "paper_pnl_usd",
        "quote_snapshot_age_min",
        "micro_live_eligible",
        "strict_candidate",
        "exclusion_reasons",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            output = dict(row)
            output["exclusion_reasons"] = ",".join(str(item) for item in row.get("exclusion_reasons") or [])
            writer.writerow(output)


def run_thermal_core_post_peak_upper_no_trade_audit(
    *,
    entry_quality_json: Path = ENTRY_QUALITY_JSON,
    exit_monitor_json: Path = EXIT_MONITOR_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(entry_quality_json=entry_quality_json, exit_monitor_json=exit_monitor_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("trade_rows") if isinstance(payload.get("trade_rows"), list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_post_peak_upper_no_trade_audit()
    strict = payload["strict_candidate_summary"]
    all_rows = payload["all_post_peak_summary"]
    print(
        "thermal_core_post_peak_upper_no_trade_audit "
        f"all={all_rows['wins']}/{all_rows['losses_or_flat']} "
        f"strict={strict['wins']}/{strict['losses_or_flat']} "
        f"gap={payload['readiness_gap_closed_cases']} -> {OUTPUT_JSON}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
