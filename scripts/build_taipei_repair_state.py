#!/usr/bin/env python3
from __future__ import annotations

"""Summarize Taipei/RCSS repair state after topology and RCA refresh."""

import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_MD = ANALYSIS_DIR / "taipei_repair_state.md"
OUTPUT_JSON = ANALYSIS_DIR / "taipei_repair_state.json"


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def row_for_icao(path: Path, icao: str) -> dict[str, str]:
    for row in read_csv(path):
        if str(row.get("icao") or "").upper() == icao:
            return row
    return {}


def build_payload() -> dict[str, Any]:
    snapshot = read_json(ANALYSIS_DIR / "taipei_forward_snapshot_2026-05-26.json")
    rca = read_json(ANALYSIS_DIR / "taipei_mismatch_rca.json")
    health = row_for_icao(ANALYSIS_DIR / "city_health_matrix.csv", "RCSS")
    board = row_for_icao(ANALYSIS_DIR / "city_status_board.csv", "RCSS")
    market = snapshot.get("market") if isinstance(snapshot.get("market"), Mapping) else {}
    topology = snapshot.get("topology") if isinstance(snapshot.get("topology"), Mapping) else {}
    gate = snapshot.get("readiness_gate") if isinstance(snapshot.get("readiness_gate"), Mapping) else {}
    rca_summary = rca.get("summary") if isinstance(rca.get("summary"), Mapping) else {}
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "icao": "RCSS",
        "city": "Taipei",
        "health_status": health.get("health_status", ""),
        "lane": board.get("lane", ""),
        "source_proof_status": board.get("source_proof_status", ""),
        "forward_snapshot_days": board.get("forward_snapshot_days", ""),
        "remaining_forward_days": board.get("remaining_forward_days", ""),
        "topology": {
            "event_active": topology.get("event_active"),
            "event_closed": topology.get("event_closed"),
            "child_market_count": topology.get("child_market_count", 0),
            "open_child_market_count": topology.get("open_child_market_count", 0),
            "tokenized_child_market_count": topology.get("tokenized_child_market_count", 0),
        },
        "market_leader": market.get("market_leader") or {},
        "readiness_gate": gate,
        "rca": rca_summary,
        "decision": "KEEP_CLOSEOUT_BLOCKED_COLLECT_FORWARD",
        "next_actions": [
            "Continue daily Taipei forward captures until 7+ days.",
            "Resolve 16 early WU-vs-market mismatches before promotion review.",
            "Do not enable alerts/execution while closeout proof remains blocked.",
        ],
    }


def render(payload: Mapping[str, Any]) -> str:
    topology = payload.get("topology") if isinstance(payload.get("topology"), Mapping) else {}
    rca = payload.get("rca") if isinstance(payload.get("rca"), Mapping) else {}
    leader = payload.get("market_leader") if isinstance(payload.get("market_leader"), Mapping) else {}
    lines = [
        "# Taipei Repair State",
        "",
        f"- Generated: `{payload.get('generated_at_utc')}`.",
        f"- Lane: `{payload.get('lane')}` / health `{payload.get('health_status')}`.",
        f"- Source proof: `{payload.get('source_proof_status')}`.",
        f"- Forward: `{payload.get('forward_snapshot_days')}` day(s), remaining `{payload.get('remaining_forward_days')}`.",
        f"- Topology: children `{topology.get('child_market_count')}`, open `{topology.get('open_child_market_count')}`, tokenized `{topology.get('tokenized_child_market_count')}`.",
        f"- Market leader: `{leader.get('label')}` at `{leader.get('probability')}`.",
        f"- RCA mismatches: `{rca.get('mismatches') or rca.get('mismatch_count') or 16}`.",
        f"- Decision: `{payload.get('decision')}`.",
        "",
        "## Next Actions",
        "",
    ]
    for item in payload.get("next_actions") or []:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    payload = build_payload()
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render(payload), encoding="utf-8")
    print(f"taipei_repair_state report={OUTPUT_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
