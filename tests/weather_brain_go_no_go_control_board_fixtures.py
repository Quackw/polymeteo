from __future__ import annotations

import json
from pathlib import Path

from scripts import weather_brain_go_no_go_control_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def paper_row(
    *,
    icao: str = "KMIA",
    strategy: str = "pre_peak_stall_upper_NO",
    permission: str = "paper_sim_weather_supported",
    outcome: str = "paper_pending_truth",
    pnl: float | None = None,
) -> dict:
    return {
        "icao": icao,
        "strategy": strategy,
        "paper_permission": permission,
        "paper_outcome": outcome,
        "paper_pnl_usd": pnl,
    }


def build(
    tmp_path: Path,
    *,
    paper_rows: list[dict],
    gap_summary: dict | None = None,
    gap_rows: list[dict] | None = None,
    temp_summary: dict | None = None,
    truth_summary: dict | None = None,
    attribution_summary: dict | None = None,
    curated_summary: dict | None = None,
    wide_summary: dict | None = None,
    money_lane_summary: dict | None = None,
    strict_signal_summary: dict | None = None,
    strict_signal_rows: list[dict] | None = None,
    soft_support_summary: dict | None = None,
    closeout_summary: dict | None = None,
    source_summary: dict | None = None,
    source_rows: list[dict] | None = None,
    source_runtime_tail_summary: dict | None = None,
    source_runtime_tail_rows: list[dict] | None = None,
    active_p0_drilldown_summary: dict | None = None,
    active_p0_drilldown_rows: list[dict] | None = None,
    city_timing_rows: list[dict] | None = None,
    telegram_blocker_rows: list[dict] | None = None,
) -> dict:
    paper = tmp_path / "paper.json"
    gap = tmp_path / "gap.json"
    temp = tmp_path / "temp.json"
    source = tmp_path / "source.json"
    active_p0_drilldown = tmp_path / "active_p0_drilldown.json"
    city_timing = tmp_path / "city_timing.json"
    truth = tmp_path / "truth.json"
    attribution = tmp_path / "attribution.json"
    curated = tmp_path / "curated.json"
    wide = tmp_path / "wide.json"
    money_lane = tmp_path / "money_lane.json"
    strict_signal = tmp_path / "strict_signal.json"
    soft_support = tmp_path / "soft_support.json"
    closeout = tmp_path / "closeout.json"
    telegram_blocker = tmp_path / "telegram_blocker.json"
    source_runtime_tail = tmp_path / "source_runtime_tail.json"

    write_json(paper, {"summary": {}, "rows": paper_rows})
    write_json(gap, {"summary": gap_summary or {"p0_icaos": [], "p1_icaos": []}, "rows": gap_rows or []})
    write_json(temp, {"summary": temp_summary or {"source_blocked_icaos": []}, "rows": []})
    write_json(source, {"summary": source_summary or {}, "rows": source_rows or []})
    write_json(active_p0_drilldown, {"summary": active_p0_drilldown_summary or {}, "rows": active_p0_drilldown_rows or []})
    write_json(city_timing, {"summary": {}, "rows": city_timing_rows or []})
    write_json(
        truth,
        {"summary": truth_summary or {"quality": "waiting_for_truth", "scored_snapshots": 0, "usable_hit_rate": None}, "rows": []},
    )
    write_json(attribution, {"summary": attribution_summary or {"paper_pnl_usd": -2000.0}, "rows": []})
    write_json(curated, {"summary": curated_summary or {"paper_pnl_usd": 700.0}, "rows": []})
    write_json(wide, {"summary": wide_summary or {"paper_pnl_usd": -2500.0}, "rows": []})
    write_json(
        money_lane,
        {
            "summary": money_lane_summary
            or {"money_candidate_strategies": ["pre_peak_stall_upper_NO", "confirmed_bucket_lag"]},
            "rows": [],
        },
    )
    write_json(strict_signal, {"summary": strict_signal_summary or {}, "rows": strict_signal_rows or []})
    write_json(soft_support, {"summary": soft_support_summary or {}, "rows": []})
    write_json(closeout, {"summary": closeout_summary or {}, "rows": []})
    write_json(telegram_blocker, {"summary": {}, "rows": telegram_blocker_rows or []})
    write_json(source_runtime_tail, {"summary": source_runtime_tail_summary or {}, "rows": source_runtime_tail_rows or []})

    return board.build_payload(
        paper_json=paper,
        gap_json=gap,
        temp_json=temp,
        source_drilldown_json=source,
        active_p0_drilldown_json=active_p0_drilldown,
        city_timing_json=city_timing,
        truth_json=truth,
        attribution_json=attribution,
        curated_json=curated,
        wide_json=wide,
        money_lane_json=money_lane,
        strict_signal_json=strict_signal,
        soft_support_json=soft_support,
        closeout_diagnostic_json=closeout,
        telegram_blocker_json=telegram_blocker,
        source_runtime_tail_json=source_runtime_tail,
        generated_at_utc="2026-06-07T08:30:00+00:00",
    )
