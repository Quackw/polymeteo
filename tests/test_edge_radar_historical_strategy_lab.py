from scripts.edge_radar_historical_strategy_lab import (
    build_promotion_candidates,
    closeout_map_from_no_avoid,
    edge_to_pp,
    readiness_for_card,
    summarize_unique_strategy_candidates,
)


def test_edge_to_pp_accepts_fraction_or_points() -> None:
    assert edge_to_pp("-0.42") == -42.0
    assert edge_to_pp("-42") == -42.0


def test_no_card_requires_closed_evidence_for_micro_live() -> None:
    assert (
        readiness_for_card(
            code="NO_upper_neighbor_overpriced",
            side="NO",
            signals=45,
            closed=36,
            win_rate=0.72,
            pnl_per_closed=42.0,
        )
        == "micro_live_candidate"
    )


def test_yes_lr_stays_shadow_even_with_signals() -> None:
    assert (
        readiness_for_card(
            code="YES_LR_breakout",
            side="YES",
            signals=200,
            closed=100,
            win_rate=0.8,
            pnl_per_closed=10.0,
        )
        == "shadow_only"
    )


def test_closeout_summary_counts_only_real_no_wins_and_losses() -> None:
    closeouts = closeout_map_from_no_avoid(
        {
            "rows": [
                {"icao": "ZSPD", "local_date": "2026-05-20", "bucket_c": 27, "no_outcome": "NO_win_real"},
                {"icao": "RKPK", "local_date": "2026-05-20", "bucket_c": 19, "no_outcome": "NO_lose"},
                {"icao": "LLBG", "local_date": "2026-05-20", "bucket_c": 28, "avoid_effect": "saved", "settlement_yes": False},
            ]
        }
    )

    summary = summarize_unique_strategy_candidates(closeouts)

    assert summary["unique_candidates"] == 3
    assert summary["closed"] == 3
    assert summary["wins"] == 2
    assert summary["losses"] == 1
    assert summary["win_rate"] == 0.6667
    assert summary["by_city"][0]["closed"] == 1


def test_promotion_candidates_keep_broad_new_strategies_in_shadow() -> None:
    rows = build_promotion_candidates(
        [
            {
                "code": "NO_upper_neighbor_overpriced",
                "top_cities": [{"icao": "RKPK", "city": "Busan", "closed": 3, "wins": 3, "losses": 0, "win_rate": 1.0}],
            },
            {
                "code": "cheap_tail_NO",
                "top_cities": [{"icao": "LFPG", "city": "Paris", "closed": 5, "wins": 4, "losses": 1, "win_rate": 0.8}],
            },
        ]
    )

    assert rows[0]["recommended_action"] == "keep_micro_live_candidate"
    assert rows[1]["recommended_action"] == "shadow_priority_city_regime"
