from __future__ import annotations

from analysis.project_istanbul_free_ensemble_sources import (
    grib_range_from_gefs_idx,
    percentile,
    source_beats_reference,
    tmax_steps_for_cycle,
)


def test_gefs_idx_range_parser_finds_2m_temperature() -> None:
    idx_text = "\n".join(
        [
            "1:0:d=2026042700:HGT:10 mb:12 hour fcst:",
            "2:100:d=2026042700:TMP:2 m above ground:12 hour fcst:",
            "3:250:d=2026042700:RH:2 m above ground:12 hour fcst:",
        ]
    )

    assert grib_range_from_gefs_idx(idx_text, "TMP", "2 m above ground") == (100, 249)


def test_tmax_steps_follow_run_cycle_for_istanbul_15_local() -> None:
    assert tmax_steps_for_cycle("20260427", "00", max_days=3) == [12, 36, 60]
    assert tmax_steps_for_cycle("20260427", "06", max_days=3) == [6, 30, 54]
    assert tmax_steps_for_cycle("20260427", "18", max_days=3) == [18, 42, 66]


def test_percentile_linear_interpolation() -> None:
    assert round(percentile([1.0, 2.0, 3.0, 4.0], 5), 2) == 1.15
    assert round(percentile([1.0, 2.0, 3.0, 4.0], 95), 2) == 3.85


def test_source_extra_spread_gate_requires_repeated_wins() -> None:
    rows = [
        {"source": "gefs", "valid_date_local": "2026-04-27", "spread_c": "2.0"},
        {"source": "openmeteo", "valid_date_local": "2026-04-27", "spread_c": "1.0"},
        {"source": "gefs", "valid_date_local": "2026-04-28", "spread_c": "1.7"},
        {"source": "openmeteo", "valid_date_local": "2026-04-28", "spread_c": "1.0"},
        {"source": "gefs", "valid_date_local": "2026-04-29", "spread_c": "1.2"},
        {"source": "openmeteo", "valid_date_local": "2026-04-29", "spread_c": "1.0"},
    ]

    assert source_beats_reference(rows, "gefs", "openmeteo", margin=0.5, min_days=2)
    assert not source_beats_reference(rows, "gefs", "openmeteo", margin=0.5, min_days=3)
