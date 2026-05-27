#!/usr/bin/env python3
from __future__ import annotations

"""Build a forward-floor repair report for thin-base cities.

This runner is intentionally conservative: it does not fabricate forward days
or change gates. It records the current forward snapshot floor, topology/source
state, and the next safe collection action for each city.
"""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
STATUS_BOARD_CSV = ANALYSIS_DIR / "city_status_board.csv"
HEALTH_MATRIX_CSV = ANALYSIS_DIR / "city_health_matrix.csv"
SOURCE_INTEGRITY_CSV = ANALYSIS_DIR / "source_response_integrity_audit.csv"
OUTPUT_JSON = ANALYSIS_DIR / "thin_base_forward_snapshot_repair.json"
OUTPUT_CSV = ANALYSIS_DIR / "thin_base_forward_snapshot_repair.csv"
OUTPUT_MD = ANALYSIS_DIR / "thin_base_forward_snapshot_repair.md"

DEFAULT_ICAOS = ("KATL", "KHOU", "KMIA", "KORD", "ZUUU")
FORWARD_FLOOR = 7

FIELDS = [
    "icao",
    "city",
    "forward_snapshot_days",
    "remaining_forward_days",
    "forward_floor_met",
    "topology_status",
    "open_child_market_count",
    "integrity_status",
    "health_status",
    "lane",
    "source_blocker",
    "repair_status",
    "next_action",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def rows_by_icao(rows: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {str(row.get("icao") or "").upper(): row for row in rows if row.get("icao")}


def as_int(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def classify_repair(
    *,
    forward_days: int,
    remaining_days: int,
    topology_status: str,
    open_markets: int,
    integrity_status: str,
    health_status: str,
    lane: str,
) -> tuple[str, str]:
    if forward_days >= FORWARD_FLOOR and lane != "closeout_blocked":
        return "ready_for_edge_review", "Forward floor is met; run edge/liquidity review before any promotion."
    if lane == "closeout_blocked":
        return "source_first_then_forward", "Keep source-blocked until closeout proof is resolved; continue passive forward collection only."
    if topology_status != "quote_rows_present" or open_markets == 0:
        return "wait_for_market_topology", "No usable open market topology; wait for live market/quotes, then capture runtime snapshot."
    if integrity_status == "critical":
        return "repair_source_scan_before_counting", "Source/topology integrity is critical; repair scan coverage before counting new forward days."
    if health_status == "yellow" and remaining_days > 0:
        return "collect_more_forward_days", f"Collect {remaining_days} more real forward day(s), then rerun promotion/edge review."
    return "collect_more_forward_days", "Collect real runtime forward snapshots, then rerun city health and promotion review."


def build_rows(icaos: Sequence[str] = DEFAULT_ICAOS) -> list[dict[str, Any]]:
    board = rows_by_icao(read_csv(STATUS_BOARD_CSV))
    health = rows_by_icao(read_csv(HEALTH_MATRIX_CSV))
    integrity = rows_by_icao(read_csv(SOURCE_INTEGRITY_CSV))
    rows: list[dict[str, Any]] = []
    for icao in [code.upper() for code in icaos]:
        board_row = board.get(icao, {})
        health_row = health.get(icao, {})
        integrity_row = integrity.get(icao, {})
        forward_days = as_int(board_row.get("forward_snapshot_days") or health_row.get("forward_snapshot_days"))
        remaining = as_int(board_row.get("remaining_forward_days"))
        if remaining == 0 and forward_days < FORWARD_FLOOR:
            remaining = max(0, FORWARD_FLOOR - forward_days)
        topology_status = str(integrity_row.get("topology_status") or "")
        open_markets = as_int(integrity_row.get("open_child_market_count"))
        repair_status, next_action = classify_repair(
            forward_days=forward_days,
            remaining_days=remaining,
            topology_status=topology_status,
            open_markets=open_markets,
            integrity_status=str(integrity_row.get("status") or ""),
            health_status=str(health_row.get("health_status") or ""),
            lane=str(health_row.get("lane") or board_row.get("lane") or ""),
        )
        rows.append(
            {
                "icao": icao,
                "city": board_row.get("city") or health_row.get("city") or integrity_row.get("city") or icao,
                "forward_snapshot_days": forward_days,
                "remaining_forward_days": remaining,
                "forward_floor_met": str(forward_days >= FORWARD_FLOOR).lower(),
                "topology_status": topology_status or "missing",
                "open_child_market_count": open_markets,
                "integrity_status": integrity_row.get("status") or "missing",
                "health_status": health_row.get("health_status") or "missing",
                "lane": health_row.get("lane") or board_row.get("lane") or "",
                "source_blocker": health_row.get("blockers") or "",
                "repair_status": repair_status,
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
    lines = [
        "# Thin-Base Forward Snapshot Repair",
        "",
        f"- Generated: `{generated_at}`.",
        "- Scope: forward-floor cities only; read-only audit.",
        "- Safety: no live gates, alert allowlists, sizing, or execution policy changed.",
        "- Rule: do not synthesize forward days; only real runtime market/forecast/live snapshots can raise the floor.",
        "",
        "| ICAO | City | Forward | Topology | Integrity | Repair status | Next action |",
        "| --- | --- | ---: | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| `{row.get('icao')}` | {row.get('city')} | "
            f"`{row.get('forward_snapshot_days')}/{FORWARD_FLOOR}` | "
            f"`{row.get('topology_status')} ({row.get('open_child_market_count')})` | "
            f"`{row.get('integrity_status')}` | `{row.get('repair_status')}` | {row.get('next_action')} |"
        )
    return "\n".join(lines) + "\n"


def build_outputs(icaos: Sequence[str] = DEFAULT_ICAOS) -> dict[str, Any]:
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = build_rows(icaos)
    payload = {
        "generated_at_utc": generated_at,
        "mode": "read_only_thin_base_forward_snapshot_repair",
        "summary": {
            "rows": len(rows),
            "forward_floor_met": [row["icao"] for row in rows if row["forward_floor_met"] == "true"],
            "needs_more_forward": [row["icao"] for row in rows if row["forward_floor_met"] != "true"],
            "repair_status_counts": {
                status: sum(1 for row in rows if row["repair_status"] == status)
                for status in sorted({row["repair_status"] for row in rows})
            },
        },
        "rows": rows,
    }
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_csv(OUTPUT_CSV, rows)
    OUTPUT_MD.write_text(render_markdown(rows, generated_at=generated_at), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Build thin-base forward snapshot repair report.")
    parser.add_argument("--city", action="append", choices=DEFAULT_ICAOS, help="Limit to one city; repeat for several.")
    args = parser.parse_args()
    payload = build_outputs(tuple(args.city or DEFAULT_ICAOS))
    print(
        "thin_base_forward_snapshot_repair "
        f"needs_more={payload['summary']['needs_more_forward']} "
        f"floor_met={payload['summary']['forward_floor_met']} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
