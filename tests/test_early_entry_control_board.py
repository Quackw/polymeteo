from __future__ import annotations

import json
from pathlib import Path

from scripts import early_entry_control_board as board


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def paper_row(
    *,
    icao: str = "RJTT",
    strategy: str = "pre_peak_stall_upper_NO",
    pnl: float | None = 1.0,
    realistic_entry: bool = True,
) -> dict:
    return {
        "icao": icao,
        "strategy": strategy,
        "realistic_entry": realistic_entry,
        "paper_pnl_usd": pnl,
    }


def registry_row(strategy: str, status: str) -> dict:
    return {
        "strategy": strategy,
        "status": status,
        "reason": f"{strategy}:{status}",
        "next_action": f"next:{strategy}",
    }


def build(
    tmp_path: Path,
    *,
    paper_rows: list[dict],
    gap_summary: dict | None = None,
    temp_summary: dict | None = None,
    registry_rows: list[dict] | None = None,
) -> dict:
    paper = tmp_path / "paper_first.json"
    gap = tmp_path / "gap.json"
    temp = tmp_path / "temp.json"
    registry = tmp_path / "registry.json"

    write_json(paper, {"summary": {}, "rows": paper_rows})
    write_json(gap, {"summary": gap_summary or {"p0_icaos": [], "p1_icaos": []}, "rows": []})
    write_json(temp, {"summary": temp_summary or {"source_blocked_icaos": []}, "rows": []})
    write_json(
        registry,
        {
            "summary": {},
            "rows": registry_rows
            or [
                registry_row("pre_peak_stall_upper_NO", "paper"),
                registry_row("post_peak_upper_NO", "shadow"),
            ],
        },
    )

    return board.build_payload(
        paper_first_json=paper,
        gap_json=gap,
        temp_json=temp,
        registry_json=registry,
        generated_at_utc="2026-06-07T09:00:00+00:00",
    )


def test_early_entry_board_filters_only_target_strategies(tmp_path: Path) -> None:
    payload = build(
        tmp_path,
        paper_rows=[
            paper_row(strategy="pre_peak_stall_upper_NO", pnl=2.0),
            paper_row(strategy="post_peak_upper_NO", pnl=1.0),
            paper_row(strategy="printed_bucket_market_lag_v2", pnl=9.0),
            paper_row(strategy="pre_peak_stall_upper_NO", pnl=None, realistic_entry=False),
        ],
    )

    summary = payload["summary"]
    assert summary["early_rows"] == 2
    assert summary["early_closed_rows"] == 2
    assert summary["early_pnl_usd"] == 3.0


def test_early_entry_board_waits_for_more_closes(tmp_path: Path) -> None:
    rows = [
        paper_row(icao="RJTT", strategy="pre_peak_stall_upper_NO", pnl=89.0),
        paper_row(icao="ZUUU", strategy="pre_peak_stall_upper_NO", pnl=89.0),
        paper_row(icao="KLGA", strategy="pre_peak_stall_upper_NO", pnl=74.0),
        paper_row(icao="KHOU", strategy="pre_peak_stall_upper_NO", pnl=-1.0),
        paper_row(icao="LEMD", strategy="post_peak_upper_NO", pnl=63.0),
    ]
    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "collecting_early_entry_closes"
    assert summary["early_entry_verdict"] == "wait_more_early_entry_closes"
    assert summary["early_closed_rows"] == 5
    assert summary["strategy_totals"]["pre_peak_stall_upper_NO"]["wins"] == 3
    assert summary["strategy_totals"]["post_peak_upper_NO"]["wins"] == 1


def test_early_entry_board_passes_validation_window(tmp_path: Path) -> None:
    rows = []
    rows += [paper_row(icao="RJTT", strategy="pre_peak_stall_upper_NO", pnl=2.0) for _ in range(3)]
    rows += [paper_row(icao="ZUUU", strategy="pre_peak_stall_upper_NO", pnl=2.0) for _ in range(3)]
    rows += [paper_row(icao="LEMD", strategy="post_peak_upper_NO", pnl=1.5) for _ in range(2)]
    rows += [paper_row(icao="KLGA", strategy="post_peak_upper_NO", pnl=-1.0) for _ in range(2)]
    payload = build(tmp_path, paper_rows=rows)

    summary = payload["summary"]
    assert summary["stage"] == "early_validation_window"
    assert summary["early_entry_verdict"] == "early_validation_pass_so_far"
    assert summary["early_closed_rows"] == 10
    assert summary["early_win_rate"] == 0.8


def test_early_entry_board_holds_when_quality_repairs_are_active(tmp_path: Path) -> None:
    rows = [paper_row(icao="RJTT", strategy="pre_peak_stall_upper_NO", pnl=1.0) for _ in range(12)]
    payload = build(
        tmp_path,
        paper_rows=rows,
        gap_summary={"p0_icaos": ["LLBG"], "p1_icaos": []},
        temp_summary={"source_blocked_icaos": ["LLBG"]},
    )

    summary = payload["summary"]
    assert summary["early_entry_verdict"] == "hold_quality_repairs"
    assert summary["active_p0_icaos"] == ["LLBG"]
    assert summary["source_blocked_icaos"] == ["LLBG"]


def test_run_board_refreshes_downstream_chain_before_paper_first(tmp_path: Path, monkeypatch) -> None:
    calls: list[tuple[str, dict]] = []

    def fake_queue(**kwargs):
        calls.append(("queue", kwargs))
        return {}

    def fake_promotion(**kwargs):
        calls.append(("promotion", kwargs))
        return {}

    def fake_paper_first(**kwargs):
        calls.append(("paper_first", kwargs))
        paper_json = kwargs["output_json"]
        write_json(paper_json, {"summary": {}, "rows": [paper_row()]})
        return {}

    monkeypatch.setattr(board, "run_weather_core_watch_evidence_queue", fake_queue)
    monkeypatch.setattr(board, "run_helicopter_promotion_matrix", fake_promotion)
    monkeypatch.setattr(board, "run_weather_core_paper_first_simulator", fake_paper_first)

    gap = tmp_path / "gap.json"
    temp = tmp_path / "temp.json"
    registry = tmp_path / "registry.json"
    write_json(gap, {"summary": {"p0_icaos": [], "p1_icaos": []}, "rows": []})
    write_json(temp, {"summary": {"source_blocked_icaos": []}, "rows": []})
    write_json(
        registry,
        {
            "summary": {},
            "rows": [
                registry_row("pre_peak_stall_upper_NO", "paper"),
                registry_row("post_peak_upper_NO", "shadow"),
            ],
        },
    )

    board.run_early_entry_control_board(
        watch_evidence_json=tmp_path / "watch.json",
        watch_evidence_md=tmp_path / "watch.md",
        promotion_json=tmp_path / "promotion.json",
        promotion_md=tmp_path / "promotion.md",
        paper_first_json=tmp_path / "paper.json",
        gap_json=gap,
        temp_json=temp,
        registry_json=registry,
        output_json=tmp_path / "out.json",
        output_md=tmp_path / "out.md",
        output_csv=tmp_path / "out.csv",
    )

    assert [name for name, _ in calls] == ["queue", "promotion", "paper_first"]
    assert calls[1][1]["evidence_json"] == tmp_path / "watch.json"
    assert calls[2][1]["promotion_json"] == tmp_path / "promotion.json"
