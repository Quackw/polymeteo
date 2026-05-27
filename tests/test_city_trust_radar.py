from __future__ import annotations

from scripts.polymeteo_2_0_city_trust_radar import build_radar_rows, classify_city


def test_classify_city_prioritizes_no_when_no_candidates_exist() -> None:
    row = classify_city(
        no_candidates=2,
        no_wins=1,
        no_losses=0,
        avoid_yes=4,
        saved_yes_losses=2,
        missed_yes_winners=0,
        bma_status="observe_only_bias_gate",
        recommended_weight=0.0,
    )

    assert row["default_side"] == "NO/WAIT"
    assert row["battle_side"] == "NO"
    assert row["battle_label"] == "NO / WAIT"
    assert row["no_zone"] == "приоритет NO shadow"
    assert "bias-gate" in row["herbie_trust"]


def test_build_radar_rows_keeps_bma_only_city_as_watch() -> None:
    rows = build_radar_rows(
        no_avoid_rows=[],
        bma_rows=[
            {
                "city_id": "EGLC",
                "city": "London",
                "window_type": "all_cycles",
                "regime": "all_regimes",
                "bma_status": "reference_only",
                "recommended_weight": 0.0,
            }
        ],
    )

    assert len(rows) == 1
    assert rows[0]["icao"] == "EGLC"
    assert rows[0]["default_side"] == "WAIT"
    assert rows[0]["battle_side"] == "WATCH"
    assert rows[0]["battle_label"] == "только наблюдать"
