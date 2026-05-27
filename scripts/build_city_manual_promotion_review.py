#!/usr/bin/env python3
from __future__ import annotations

"""Build manual promotion review sheets for B-to-A city candidates.

Read-only: this report never changes live gates, alert allowlists, sizing, or
execution policy. It narrows generic PROMOTION_REVIEW into operator outcomes.
"""

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PROMOTION_JSON = ANALYSIS_DIR / "city_promotion_review.json"
SOURCE_RELIABILITY_CSV = ANALYSIS_DIR / "polymeteo_source_reliability_summary.csv"
ACTIVE_WINDOW_MD = ANALYSIS_DIR / "thermal_core_active_window_audit.md"
OUTPUT_JSON = ANALYSIS_DIR / "city_manual_promotion_review.json"
OUTPUT_CSV = ANALYSIS_DIR / "city_manual_promotion_review.csv"
OUTPUT_MD = ANALYSIS_DIR / "city_manual_promotion_review.md"

B_TO_A_ICAOS = ("HKO", "KLAX", "KLGA", "KSEA", "RKPK")

FIELDS = [
    "icao",
    "city",
    "generic_decision",
    "manual_outcome",
    "forward_snapshot_days",
    "no_record",
    "avoid_record",
    "source_status",
    "source_note",
    "source_false_upside_risk",
    "active_window_present",
    "risk_notes",
    "next_action",
]


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def rows_by_icao(rows: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("icao") or "").upper(): row for row in rows if row.get("icao")}


def promotion_rows() -> dict[str, Mapping[str, Any]]:
    rows = read_json(PROMOTION_JSON).get("rows")
    return rows_by_icao(rows if isinstance(rows, list) else [])


def source_rows() -> dict[str, Mapping[str, Any]]:
    return rows_by_icao(read_csv(SOURCE_RELIABILITY_CSV))


def active_window_codes() -> set[str]:
    if not ACTIVE_WINDOW_MD.exists():
        return set()
    text = ACTIVE_WINDOW_MD.read_text(encoding="utf-8", errors="replace")
    return {icao for icao in B_TO_A_ICAOS if icao in text}


def false_upside_risk(source: Mapping[str, Any]) -> bool:
    note = str(source_note(source)).lower()
    rate = float(source.get("false_upside_after_closeout_rate") or 0.0)
    return "false upside" in note or "warns" in note or rate >= 0.45


def source_note(source: Mapping[str, Any]) -> str:
    return str(source.get("quality_note") or source.get("note") or source.get("source_note") or "")


def manual_outcome_for(row: Mapping[str, Any], source: Mapping[str, Any], *, active_window_present: bool) -> tuple[str, str, str]:
    if row.get("decision") != "PROMOTION_REVIEW":
        return "keep_shadow", "generic review gate is not promotion-ready", "Fix generic promotion review blockers first."

    no_candidates = int(float(row.get("no_candidates") or 0))
    no_wins = int(float(row.get("no_wins") or 0))
    no_losses = int(float(row.get("no_losses") or 0))
    avoid_total = int(float(row.get("avoid_total") or 0))
    source_risk = false_upside_risk(source)
    risks: list[str] = []
    if source_risk:
        risks.append("source history warns about closeout false upside")
    if no_candidates < 3 and avoid_total < 5:
        risks.append("closed strategy sample is still small")
    if no_losses > 0 and no_wins <= no_losses:
        risks.append("NO evidence is not positive")
    if not active_window_present:
        risks.append("city-specific active-window audit missing")

    if source_risk:
        return (
            "keep_shadow_source_risk",
            "; ".join(risks),
            "Keep shadow-only and review false-upside closeout cases before any micro-live permission.",
        )
    if risks:
        return (
            "keep_shadow_more_evidence",
            "; ".join(risks),
            "Collect more closed outcomes and rerun manual promotion review.",
        )
    return (
        "ready_for_operator_micro_live_review",
        "forward floor, source history, active window, and shadow edge checks are clean enough for operator review",
        "Operator may review liquidity/spread and choose promote_micro_live or keep_shadow; no automatic gate change.",
    )


def build_rows() -> list[dict[str, Any]]:
    promotions = promotion_rows()
    sources = source_rows()
    windows = active_window_codes()
    rows: list[dict[str, Any]] = []
    for icao in B_TO_A_ICAOS:
        promotion = promotions.get(icao, {})
        source = sources.get(icao, {})
        active_present = icao in windows
        outcome, risks, next_action = manual_outcome_for(promotion, source, active_window_present=active_present)
        rows.append(
            {
                "icao": icao,
                "city": promotion.get("city") or source.get("city") or icao,
                "generic_decision": promotion.get("decision", ""),
                "manual_outcome": outcome,
                "forward_snapshot_days": promotion.get("forward_snapshot_days", ""),
                "no_record": f"{promotion.get('no_wins', 0)}/{promotion.get('no_candidates', 0)}",
                "avoid_record": f"{promotion.get('avoid_saved', 0)}/{promotion.get('avoid_total', 0)}",
                "source_status": source.get("source_status") or source.get("status") or "",
                "source_note": source_note(source),
                "source_false_upside_risk": str(false_upside_risk(source)).lower(),
                "active_window_present": str(active_present).lower(),
                "risk_notes": risks,
                "next_action": next_action,
            }
        )
    return rows


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})


def render_markdown(rows: Sequence[Mapping[str, Any]], *, generated_at: str) -> str:
    counts = Counter(str(row.get("manual_outcome") or "") for row in rows)
    lines = [
        "# City Manual Promotion Review",
        "",
        f"- Generated: `{generated_at}`.",
        "- Scope: B-to-A promotion candidates only: `HKO`, `KLAX`, `KLGA`, `KSEA`, `RKPK`.",
        "- Safety: read-only; no live gates, alert allowlists, sizing, or execution policy changed.",
        f"- Manual outcomes: `{dict(sorted(counts.items()))}`.",
        "",
        "| ICAO | City | Outcome | Forward | NO | Avoid | Source risk | Active windows | Next action |",
        "| --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row.get('icao')}` | {row.get('city')} | `{row.get('manual_outcome')}` | "
            f"`{row.get('forward_snapshot_days')}` | `{row.get('no_record')}` | `{row.get('avoid_record')}` | "
            f"`{row.get('source_false_upside_risk')}` | `{row.get('active_window_present')}` | {row.get('next_action')} |"
        )
    lines.extend(["", "## Risk Notes", ""])
    for row in rows:
        lines.append(f"- `{row.get('icao')}`: {row.get('risk_notes') or 'no blocking risk in this read-only review'}")
    return "\n".join(lines) + "\n"


def build_outputs() -> dict[str, Any]:
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = build_rows()
    payload = {
        "generated_at_utc": generated_at,
        "mode": "read_only_manual_promotion_review",
        "summary": {
            "rows": len(rows),
            "manual_outcomes": dict(sorted(Counter(row["manual_outcome"] for row in rows).items())),
            "ready_for_operator_micro_live_review": [
                row["icao"] for row in rows if row["manual_outcome"] == "ready_for_operator_micro_live_review"
            ],
            "keep_shadow": [row["icao"] for row in rows if row["manual_outcome"] != "ready_for_operator_micro_live_review"],
        },
        "rows": rows,
    }
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_csv(OUTPUT_CSV, rows)
    OUTPUT_MD.write_text(render_markdown(rows, generated_at=generated_at), encoding="utf-8")
    return payload


def main() -> int:
    payload = build_outputs()
    print(
        "city_manual_promotion_review "
        f"outcomes={payload['summary']['manual_outcomes']} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
