from __future__ import annotations

from scripts.run_source_closeout_rca_batch import build_rows


def test_source_closeout_rca_batch_returns_four_red_city_verdicts() -> None:
    rows = build_rows()
    by_icao = {row["icao"]: row for row in rows}

    assert set(by_icao) == {"RCSS", "RKSI", "ZGSZ", "ZUUU"}
    assert by_icao["RCSS"]["verdict"] == "hard_source_block"
    assert "cwa_override=" in by_icao["RCSS"]["sample_summary"]
    assert by_icao["RKSI"]["verdict"] == "hard_source_block"
    assert by_icao["ZGSZ"]["verdict"] == "hard_source_block"
    assert by_icao["ZUUU"]["verdict"] in {"resolve_to_yellow", "hard_source_block"}
