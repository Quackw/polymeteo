#!/usr/bin/env python3
from __future__ import annotations

"""Build verdicts for remaining source/closeout blocked cities.

The batch is read-only. It does not alter city gates directly; it produces a
manual promotion/blocking verdict for the operator and health reports.
"""

import argparse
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
OUTPUT_CSV = ANALYSIS_DIR / "source_closeout_rca_batch.csv"
OUTPUT_JSON = ANALYSIS_DIR / "source_closeout_rca_batch.json"
OUTPUT_MD = ANALYSIS_DIR / "source_closeout_rca_batch.md"

VERDICT_FIELDS = [
    "icao",
    "city",
    "verdict",
    "confidence",
    "sample_summary",
    "forward_days",
    "remaining_forward_days",
    "blocker_count",
    "blocker_dates",
    "reason",
    "next_action",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fields: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def row_by_icao(path: Path, icao: str) -> dict[str, str]:
    for row in read_csv(path):
        if str(row.get("icao") or "").upper() == icao:
            return row
    return {}


def as_int(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def rate(rows: Sequence[Mapping[str, Any]], key: str) -> tuple[int, int, float]:
    values = [str(row.get(key) or "") for row in rows if str(row.get(key) or "")]
    matches = sum(1 for value in values if value == "true")
    return matches, len(values), round(matches / len(values), 3) if values else 0.0


def board_forward(icao: str) -> tuple[int, int]:
    board = row_by_icao(ANALYSIS_DIR / "city_status_board.csv", icao)
    return as_int(board.get("forward_snapshot_days")), as_int(board.get("remaining_forward_days"))


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def taipei_verdict() -> dict[str, Any]:
    rows = read_csv(ANALYSIS_DIR / "taipei_mismatch_rca.csv")
    override = read_json(ANALYSIS_DIR / "taipei_source_override_audit.json")
    override_summary = override.get("summary") if isinstance(override.get("summary"), Mapping) else {}
    source_counts = override_summary.get("source_family_counts") if isinstance(override_summary.get("source_family_counts"), Mapping) else {}
    cwa_count = as_int(source_counts.get("cwa_46692_taipei"))
    wu_count = as_int(source_counts.get("wu_rcss"))
    p0 = [row for row in rows if str(row.get("review_priority") or "") == "P0"]
    large = [row for row in rows if "large" in str(row.get("classification") or "") or "source_conflict" in str(row.get("classification") or "")]
    iem_present = [row for row in rows if str(row.get("iem_status") or "") == "present"]
    wu_iem = rate(rows, "wu_web_matches_iem")
    forward, remaining = board_forward("RCSS")
    if cwa_count or wu_count:
        reason = (
            f"Taipei source override audit found CWA 46692 on {cwa_count}/{len(rows)} mismatch pages "
            f"and WU/RCSS on {wu_count}/{len(rows)} pages. The CWA subset explains why RCSS/WU was the wrong "
            "assumption there, but the WU/RCSS subset still settles away from current WU and IEM."
        )
        next_action = "Keep closeout_blocked; compare CWA 46692 archived 0.1C readings for the CWA subset and get rendered WU finality/revision proof for the WU/RCSS subset."
    elif rows and len(iem_present) == len(rows) and wu_iem[0] == wu_iem[1]:
        reason = "Early Taipei markets have 16 mismatches where WU-Web and RCSS IEM/ASOS agree, but the market settled away from both station sources."
        next_action = "Keep closeout_blocked; find rendered Polymarket settlement/source override for the March 17-April 3 mismatch cluster and continue forward capture to 7+ days."
    else:
        reason = "Early Taipei markets have 16 WU-vs-market mismatches; many are large/source-conflict cases and the independent source proof is not closed yet."
        next_action = "Keep closeout_blocked; verify March 17-April 3 settlement source/page proof and continue forward capture to 7+ days."
    return {
        "icao": "RCSS",
        "city": "Taipei",
        "verdict": "hard_source_block",
        "confidence": "high",
        "sample_summary": (
            f"mismatches={len(rows)} p0={len(p0)} large_or_source_conflict={len(large)} "
            f"iem_present={len(iem_present)}/{len(rows)} cwa_override={cwa_count}/{len(rows)} wu_rcss_pages={wu_count}/{len(rows)}"
        ),
        "forward_days": forward,
        "remaining_forward_days": remaining,
        "blocker_count": len(rows),
        "blocker_dates": "|".join(str(row.get("local_date") or "") for row in rows[:20]),
        "reason": reason,
        "next_action": next_action,
    }


def seoul_verdict() -> dict[str, Any]:
    rows = read_csv(ANALYSIS_DIR / "seoul_closeout_rca.csv")
    drilldown = {}
    try:
        drilldown = json.loads((ANALYSIS_DIR / "seoul_rounding_drilldown.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        drilldown = {}
    drilldown_summary = drilldown.get("summary") if isinstance(drilldown.get("summary"), Mapping) else {}
    one_degree = 0
    for row in rows:
        market = str(row.get("market_winning_bucket") or "")
        iem = as_int(row.get("iem_rksi_bucket"))
        digits = "".join(ch for ch in market if ch == "-" or ch.isdigit())
        try:
            market_value = int(digits) if digits not in {"", "-"} else None
        except ValueError:
            market_value = None
        if market_value is not None and abs(market_value - iem) == 1:
            one_degree += 1
    forward, remaining = board_forward("RKSI")
    return {
        "icao": "RKSI",
        "city": "Seoul",
        "verdict": "hard_source_block",
        "confidence": "medium",
        "sample_summary": f"mismatches={len(rows)} one_degree={one_degree} drilldown={drilldown_summary.get('verdict_counts', {})}",
        "forward_days": forward,
        "remaining_forward_days": remaining,
        "blocker_count": len(rows),
        "blocker_dates": "|".join(str(row.get("local_date") or "") for row in rows[:20]),
        "reason": "Seoul has 20 one-degree market-vs-IEM mismatches with mixed +1/-1 direction; slug dates match row dates and no consistent rounding/date rule is proven.",
        "next_action": "Get rendered WU/source proof for Seoul or a verified alternate station mapping; only then downgrade from closeout_blocked.",
    }


def shenzhen_verdict() -> dict[str, Any]:
    probe = read_csv(ANALYSIS_DIR / "shenzhen_wu_web_settlement_probe.csv")
    market_wu = rate(probe, "market_matches_wu_web_v1")
    names = Counter(str(row.get("wu_web_v1_obs_name") or "") for row in probe if row.get("wu_web_v1_obs_name"))
    dominant_name = names.most_common(1)[0][0] if names else ""
    forward, remaining = board_forward("ZGSZ")
    return {
        "icao": "ZGSZ",
        "city": "Shenzhen",
        "verdict": "hard_source_block",
        "confidence": "high",
        "sample_summary": f"market_wu={market_wu[0]}/{market_wu[1]} dominant_obs={dominant_name}",
        "forward_days": forward,
        "remaining_forward_days": remaining,
        "blocker_count": market_wu[1] - market_wu[0],
        "blocker_dates": "",
        "reason": "WU v1 endpoint identity resolves to Lau Fau Shan rather than Shenzhen Bao'an/ZGSZ; cannot treat alignment as settlement proof.",
        "next_action": "Get rendered WU page proof or a verified Shenzhen Bao'an endpoint. If unavailable, keep hard source block/archive-only.",
    }


def chengdu_verdict() -> dict[str, Any]:
    rows = read_csv(ANALYSIS_DIR / "chengdu_wu_web_settlement_probe.csv")
    drilldown = {}
    try:
        drilldown = json.loads((ANALYSIS_DIR / "chengdu_blocker_drilldown.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        drilldown = {}
    drilldown_summary = drilldown.get("summary") if isinstance(drilldown.get("summary"), Mapping) else {}
    market_wu = rate(rows, "market_matches_wu_web_v1")
    market_daily = rate(rows, "market_matches_daily_archive")
    mismatch_rows = [row for row in rows if str(row.get("market_matches_wu_web_v1") or "") == "false"]
    p0_dates = [str(row.get("local_date") or "") for row in mismatch_rows]
    forward, remaining = board_forward("ZUUU")
    if bool(drilldown_summary.get("all_blockers_explained")):
        verdict = "resolve_to_yellow"
        confidence = "medium"
        reason = "Residual Chengdu blockers are explained by date-key mismatch and a sparse WU row where complete daily archive matches."
        next_action = "Move to weak_edge/forward collection; keep shadow-only until 7+ forward days and edge review."
    elif market_wu[1] >= 20 and market_wu[2] >= 0.95:
        verdict = "resolve_to_yellow"
        confidence = "medium"
        reason = "WU-web closeout sample is strong enough to leave source-blocked state."
        next_action = "Move to weak_edge/forward collection; continue review of residual mismatch rows."
    else:
        verdict = "hard_source_block"
        confidence = "medium"
        reason = f"WU-web closeout sample is below threshold: {market_wu[0]}/{market_wu[1]} ({market_wu[2]})."
        next_action = "Review mismatch dates against rendered WU page and market rules before downgrade."
    return {
        "icao": "ZUUU",
        "city": "Chengdu",
        "verdict": verdict,
        "confidence": confidence,
        "sample_summary": f"market_wu={market_wu[0]}/{market_wu[1]} market_daily={market_daily[0]}/{market_daily[1]}",
        "forward_days": forward,
        "remaining_forward_days": remaining,
        "blocker_count": len(mismatch_rows),
        "blocker_dates": "|".join(p0_dates),
        "reason": reason,
        "next_action": next_action,
    }


def build_rows() -> list[dict[str, Any]]:
    rows = [taipei_verdict(), seoul_verdict(), shenzhen_verdict(), chengdu_verdict()]
    order = {"resolve_to_yellow": 0, "hard_source_block": 1}
    return sorted(rows, key=lambda row: (order.get(str(row["verdict"]), 9), str(row["icao"])))


def render_report(rows: Sequence[Mapping[str, Any]], *, generated_at: str) -> str:
    counts = Counter(str(row.get("verdict") or "") for row in rows)
    lines = [
        "# Source Closeout RCA Batch",
        "",
        f"- Generated: `{generated_at}`.",
        "- Scope: remaining red/source-blocked cities only.",
        "- Safety: verdict report only; no alert or execution flags changed.",
        f"- Verdict counts: `{dict(sorted(counts.items()))}`.",
        "",
        "| Verdict | ICAO | City | Sample | Forward | Blockers | Next action |",
        "| --- | --- | --- | --- | ---: | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row.get('verdict')}` | `{row.get('icao')}` | {row.get('city')} | "
            f"`{row.get('sample_summary')}` | `{row.get('forward_days')}/{int(row.get('forward_days') or 0) + int(row.get('remaining_forward_days') or 0)}` | "
            f"`{row.get('blocker_dates') or row.get('blocker_count')}` | {row.get('next_action')} |"
        )
    lines.extend(["", "## Reads", ""])
    for row in rows:
        lines.extend(
            [
                f"### {row.get('icao')} {row.get('city')}",
                "",
                f"- Verdict: `{row.get('verdict')}` / confidence `{row.get('confidence')}`.",
                f"- Reason: {row.get('reason')}",
                f"- Next: {row.get('next_action')}",
                "",
            ]
        )
    return "\n".join(lines)


def build_outputs() -> dict[str, Any]:
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = build_rows()
    payload = {
        "generated_at_utc": generated_at,
        "summary": {
            "rows": len(rows),
            "verdict_counts": dict(sorted(Counter(str(row["verdict"]) for row in rows).items())),
            "resolve_to_yellow": [row["icao"] for row in rows if row["verdict"] == "resolve_to_yellow"],
            "hard_source_block": [row["icao"] for row in rows if row["verdict"] == "hard_source_block"],
        },
        "rows": rows,
    }
    write_csv(OUTPUT_CSV, rows, VERDICT_FIELDS)
    write_json(OUTPUT_JSON, payload)
    OUTPUT_MD.write_text(render_report(rows, generated_at=generated_at), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Build source closeout RCA verdict batch.")
    parser.parse_args()
    payload = build_outputs()
    print(
        "source_closeout_rca_batch "
        f"resolve_to_yellow={payload['summary']['resolve_to_yellow']} "
        f"hard_source_block={payload['summary']['hard_source_block']} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
