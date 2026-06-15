from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_soft_support_control_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def paper_row(
    *,
    icao: str = "CYYZ",
    strategy: str = "pre_peak_stall_upper_NO",
    permission: str = "paper_sim_weather_supported_soft",
    outcome: str = "paper_pending_truth",
    pnl: float | None = None,
    soft_reason: str = "watch_only_uncertain_gate:runner_visible_but_brain_uncertain",
    **overrides: object,
) -> dict:
    row = {
        "icao": icao,
        "strategy": strategy,
        "paper_permission": permission,
        "paper_outcome": outcome,
        "paper_pnl_usd": pnl,
        "paper_soft_reason": soft_reason,
    }
    row.update(overrides)
    return row


def build_payload(
    tmp_path: Path,
    *,
    paper_rows: list[dict],
    paper_summary: dict | None = None,
    source_summary: dict | None = None,
    source_rows: list[dict] | None = None,
) -> dict:
    paper = tmp_path / "paper.json"
    source = tmp_path / "source.json"
    write_json(paper, {"summary": paper_summary or {}, "rows": paper_rows})
    write_json(source, {"summary": source_summary or {}, "rows": source_rows or []})
    return board.build_payload(
        paper_json=paper,
        source_drilldown_json=source,
        generated_at_utc="2026-06-07T12:00:00+00:00",
    )
