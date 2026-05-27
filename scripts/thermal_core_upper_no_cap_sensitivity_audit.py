#!/usr/bin/env python3
"""Audit entry-cap sensitivity for upper-bucket NO early rows.

Read-only. Uses the exit monitor row history and simulates which rows would
remain under different NO entry caps.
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
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_cap_sensitivity_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_upper_no_cap_sensitivity_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_upper_no_cap_sensitivity_audit.csv"

CAPS = [0.05, 0.08, 0.12, 0.18, 0.35]
CURRENT_MICRO_LIVE_CAP = 0.08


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


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def row_price(row: Mapping[str, Any]) -> Optional[float]:
    return safe_float(row.get("entry_price"), safe_float(row.get("price")))


def row_win(row: Mapping[str, Any]) -> Optional[bool]:
    if not row.get("is_closed"):
        return None
    pnl = safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0
    return pnl > 0


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    closed = [row for row in rows if row.get("is_closed")]
    wins = [row for row in closed if row_win(row) is True]
    losses = [row for row in closed if row_win(row) is False]
    pending = [row for row in rows if not row.get("is_closed")]
    prices = [row_price(row) for row in rows]
    prices = [price for price in prices if price is not None]
    pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4)
    by_label = Counter(str(row.get("thermal_core_label") or "unknown") for row in rows)
    by_exit_status = Counter(str(row.get("exit_status") or "unknown") for row in rows)
    by_icao = Counter(str(row.get("icao") or "UNKNOWN") for row in rows)
    return {
        "rows": len(rows),
        "closed": len(closed),
        "wins": len(wins),
        "losses_or_flat": len(losses),
        "pending": len(pending),
        "win_rate_closed": round(len(wins) / len(closed), 4) if closed else None,
        "paper_pnl_usd": pnl,
        "avg_pnl_per_row": round(pnl / len(rows), 4) if rows else None,
        "avg_entry_price": round(sum(prices) / len(prices), 4) if prices else None,
        "min_entry_price": min(prices) if prices else None,
        "max_entry_price": max(prices) if prices else None,
        "by_label": dict(sorted(by_label.items())),
        "by_exit_status": dict(sorted(by_exit_status.items())),
        "by_icao": dict(sorted(by_icao.items())),
    }


def summarize_by(rows: Sequence[Mapping[str, Any]], field: str) -> Dict[str, Any]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get(field) or "unknown")].append(row)
    return {key: summarize(group) for key, group in sorted(grouped.items())}


def retained_rows(rows: Sequence[Mapping[str, Any]], cap: float) -> list[Mapping[str, Any]]:
    return [row for row in rows if (row_price(row) is not None and (row_price(row) or 0.0) <= cap)]


def excluded_loss_rows(rows: Sequence[Mapping[str, Any]], cap: float) -> list[Dict[str, Any]]:
    output: list[Dict[str, Any]] = []
    for row in rows:
        price = row_price(row)
        if price is None or price <= cap or row_win(row) is not False:
            continue
        output.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "label": row.get("thermal_core_label"),
                "entry_price": price,
                "exit_status": row.get("exit_status"),
                "paper_pnl_usd": row.get("paper_pnl_usd"),
                "order_key": row.get("order_key"),
            }
        )
    return output


def cap_row(all_rows: Sequence[Mapping[str, Any]], cap: float) -> Dict[str, Any]:
    kept = retained_rows(all_rows, cap)
    excluded = [row for row in all_rows if row not in kept]
    summary = summarize(kept)
    return {
        "cap": cap,
        **summary,
        "excluded_rows": len(excluded),
        "excluded_losses_or_flat": sum(1 for row in excluded if row_win(row) is False),
        "excluded_wins": sum(1 for row in excluded if row_win(row) is True),
        "excluded_loss_rows": excluded_loss_rows(all_rows, cap),
        "by_label_detail": summarize_by(kept, "thermal_core_label"),
        "by_city_detail": summarize_by(kept, "icao"),
        "by_exit_status_detail": summarize_by(kept, "exit_status"),
    }


def build_payload(
    *,
    exit_monitor_json: Path = EXIT_MONITOR_JSON,
    caps: Sequence[float] = CAPS,
    generated_at_utc: str | None = None,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    exit_payload = read_json(exit_monitor_json, {})
    rows = payload_rows(exit_payload if isinstance(exit_payload, Mapping) else {})
    cap_rows = [cap_row(rows, float(cap)) for cap in caps]
    current = next((row for row in cap_rows if abs(float(row.get("cap") or 0.0) - CURRENT_MICRO_LIVE_CAP) < 1e-9), None)
    best_by_win_rate = sorted(
        [row for row in cap_rows if row.get("closed")],
        key=lambda row: (
            safe_float(row.get("win_rate_closed"), -1.0) or -1.0,
            int(row.get("wins") or 0),
            safe_float(row.get("paper_pnl_usd"), -999999.0) or -999999.0,
        ),
        reverse=True,
    )
    best_by_pnl = sorted(
        cap_rows,
        key=lambda row: (
            safe_float(row.get("paper_pnl_usd"), -999999.0) or -999999.0,
            int(row.get("wins") or 0),
        ),
        reverse=True,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_upper_no_cap_sensitivity_audit",
        "read_only": True,
        "source_paths": {"upper_no_early_exit_monitor": str(exit_monitor_json)},
        "input_summary": exit_payload.get("summary") if isinstance(exit_payload, Mapping) else {},
        "current_micro_live_cap": CURRENT_MICRO_LIVE_CAP,
        "all_rows_summary": summarize(rows),
        "cap_rows": cap_rows,
        "current_cap_summary": current,
        "best_by_win_rate": best_by_win_rate[0] if best_by_win_rate else None,
        "best_by_pnl": best_by_pnl[0] if best_by_pnl else None,
        "operator_takeaways": {
            "current_cap_excludes_all_known_losses": bool(current and current.get("excluded_losses_or_flat") == 2),
            "current_cap_retained_losses_or_flat": int((current or {}).get("losses_or_flat") or 0),
            "current_cap_retained_rows": int((current or {}).get("rows") or 0),
            "known_loss_count": int(summarize(rows).get("losses_or_flat") or 0),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    takeaways = payload.get("operator_takeaways") if isinstance(payload.get("operator_takeaways"), Mapping) else {}
    lines = [
        "# Upper-NO Cap Sensitivity Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only cap simulation over real upper-NO exit-monitor rows.",
        "",
        "## Takeaways",
        "",
        f"- Current cap: **{payload.get('current_micro_live_cap')}**",
        f"- Current cap retained rows: **{takeaways.get('current_cap_retained_rows')}**",
        f"- Current cap retained losses/flat: **{takeaways.get('current_cap_retained_losses_or_flat')}**",
        f"- Current cap excludes all known losses: **{takeaways.get('current_cap_excludes_all_known_losses')}**",
        "",
        "## Cap Table",
        "",
        "| Cap | Rows | Closed | W/L/P | Win rate | PnL | Avg row PnL | Excluded W/L |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in payload.get("cap_rows", []):
        lines.append(
            f"| {row.get('cap')} | {row.get('rows')} | {row.get('closed')} | "
            f"{row.get('wins')}/{row.get('losses_or_flat')}/{row.get('pending')} | "
            f"{row.get('win_rate_closed')} | {row.get('paper_pnl_usd')} | {row.get('avg_pnl_per_row')} | "
            f"{row.get('excluded_wins')}/{row.get('excluded_losses_or_flat')} |"
        )
    lines.extend(["", "## Current Cap By Label", ""])
    current = payload.get("current_cap_summary") if isinstance(payload.get("current_cap_summary"), Mapping) else {}
    by_label = current.get("by_label_detail") if isinstance(current.get("by_label_detail"), Mapping) else {}
    lines.extend(["| Label | Rows | W/L/P | Win rate | PnL | Avg entry |", "|---|---:|---:|---:|---:|---:|"])
    for label, data in by_label.items():
        if not isinstance(data, Mapping):
            continue
        lines.append(
            f"| {label} | {data.get('rows')} | {data.get('wins')}/{data.get('losses_or_flat')}/{data.get('pending')} | "
            f"{data.get('win_rate_closed')} | {data.get('paper_pnl_usd')} | {data.get('avg_entry_price')} |"
        )
    lines.extend(["", "## Losses Excluded At Current Cap", ""])
    excluded_losses = current.get("excluded_loss_rows") if isinstance(current.get("excluded_loss_rows"), list) else []
    if not excluded_losses:
        lines.append("- None")
    for row in excluded_losses:
        lines.append(
            f"- `{row.get('icao')}` {row.get('city')} {row.get('label')}: "
            f"entry={row.get('entry_price')}, status={row.get('exit_status')}, pnl={row.get('paper_pnl_usd')}"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(
    payload: Mapping[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> None:
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("cap_rows") or [],
        [
            "cap",
            "rows",
            "closed",
            "wins",
            "losses_or_flat",
            "pending",
            "win_rate_closed",
            "paper_pnl_usd",
            "avg_pnl_per_row",
            "avg_entry_price",
            "min_entry_price",
            "max_entry_price",
            "excluded_rows",
            "excluded_wins",
            "excluded_losses_or_flat",
        ],
    )


def run_thermal_core_upper_no_cap_sensitivity_audit(
    *,
    exit_monitor_json: Path = EXIT_MONITOR_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(exit_monitor_json=exit_monitor_json)
    persist_payload(payload, output_json=output_json, output_md=output_md, output_csv=output_csv)
    return payload


def main() -> int:
    payload = run_thermal_core_upper_no_cap_sensitivity_audit()
    current = payload.get("current_cap_summary") if isinstance(payload.get("current_cap_summary"), Mapping) else {}
    print(
        "thermal_core_upper_no_cap_sensitivity_audit "
        f"cap={payload.get('current_micro_live_cap')} "
        f"rows={current.get('rows')} "
        f"wins={current.get('wins')} "
        f"losses={current.get('losses_or_flat')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
