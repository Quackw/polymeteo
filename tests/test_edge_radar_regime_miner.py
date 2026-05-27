from scripts.edge_radar_regime_miner import (
    edge_band,
    is_boundary_rounding_trap,
    is_cheap_tail_no,
    mine_regimes,
    recommendation,
)


def test_regime_miner_deduplicates_contracts_but_keeps_raw_rows() -> None:
    rows = [
        {
            "bucket_c": 27,
            "boundary_bucket": "safe_boundary",
            "boundary_margin_c": "-0.2",
            "city": "Shanghai",
            "confidence": 72,
            "edge_pct": "-0.82",
            "icao": "ZSPD",
            "local_date": "2026-05-20",
            "market_prob": 0.91,
        },
        {
            "bucket_c": 27,
            "boundary_bucket": "safe_boundary",
            "boundary_margin_c": "-0.2",
            "city": "Shanghai",
            "confidence": 72,
            "edge_pct": "-82",
            "icao": "ZSPD",
            "local_date": "2026-05-20",
            "market_prob": 0.91,
        },
    ]
    closeouts = {("ZSPD", "2026-05-20", 27.0): {"outcome": "NO_win_real"}}

    payload = mine_regimes(rows, closeouts)
    city = next(row for row in payload["regime_rows"] if row["strategy"] == "cheap_tail_NO" and row["scope"] == "city")

    assert city["raw_rows"] == 2
    assert city["unique_contracts"] == 1
    assert city["closed"] == 1
    assert city["wins"] == 1


def test_candidate_classifiers_and_bands() -> None:
    row = {
        "boundary_bucket": "safe_boundary",
        "boundary_margin_c": "0.3",
        "edge_pct": "-0.61",
        "market_prob": 0.86,
    }

    assert is_cheap_tail_no(row) is True
    assert is_boundary_rounding_trap(row) is True
    assert edge_band(-81) == "edge_le_-80pp"
    assert edge_band(-41) == "edge_-60_to_-40pp"


def test_recommendation_keeps_new_pockets_in_shadow_first() -> None:
    assert recommendation(strategy="cheap_tail_NO", closed=9, unique=12, win_rate=0.78) == "shadow_priority"
    assert recommendation(strategy="cheap_tail_NO", closed=5, unique=20, win_rate=0.8) == "shadow_watchlist"
    assert recommendation(strategy="cheap_tail_NO", closed=4, unique=30, win_rate=1.0) == "needs_closeout"
    assert recommendation(strategy="cheap_tail_NO", closed=9, unique=12, win_rate=0.3) == "reject_or_tighten"
