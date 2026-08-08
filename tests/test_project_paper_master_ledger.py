from __future__ import annotations

from core.project_paper_master_ledger import (
    build_master,
    normalize_airport_transition_shadow_state,
    normalize_degree_state,
    normalize_full_passports,
    normalize_post_peak_v11_state,
    normalize_telegram_reconciliation,
)


def test_telegram_settlement_closes_loser_and_open_is_not_zero_pnl() -> None:
    rows = normalize_telegram_reconciliation(
        {
            "rows": [
                {
                    "alert_key": "loss",
                    "station": "KAAA",
                    "market_date": "2026-08-01",
                    "token_id": "1",
                    "side": "BUY YES",
                    "bucket": 30,
                    "result": "settlement_loss",
                    "executable_entry": True,
                    "pnl_usd": -1.04,
                },
                {
                    "alert_key": "open",
                    "station": "KBBB",
                    "market_date": "2026-08-01",
                    "token_id": "2",
                    "side": "BUY YES",
                    "bucket": 31,
                    "result": "open_unpriced",
                    "executable_entry": True,
                    "pnl_usd": None,
                },
            ]
        }
    )
    summary = build_master(rows)["summary"]["all_versioned_positions"]
    assert summary == {
        "positions": 2,
        "closed": 1,
        "open_or_unscored": 1,
        "wins": 0,
        "losses": 1,
        "flat": 0,
        "pnl_after_costs_usd": -1.04,
    }


def test_degree_versions_are_retained_but_exposure_overlap_is_reported() -> None:
    base = {
        "closed": {
            "KAAA|2026-08-01": {
                "market_date": "2026-08-01",
                "token_id": "token",
                "side": "NO",
                "bucket": 30,
                "entry_price": 0.4,
                "stake_usd": 1.0,
                "official_result_confirmed": True,
                "entry_passport_status": "complete",
                "pnl": {"hold": 1.45},
            }
        }
    }
    rows = normalize_degree_state(base, model_version="v7")
    rows += normalize_degree_state(base, model_version="v9")
    payload = build_master(rows)
    assert payload["summary"]["all_versioned_positions"]["positions"] == 2
    assert payload["summary"]["unique_exchange_exposures"] == 1
    assert payload["summary"]["overlapping_exchange_exposures"] == 1
    assert payload["accounting_policy"]["cross_version_pnl_is_not_additive"] is True


def test_legacy_hko_is_preserved_but_not_clean_evidence() -> None:
    rows = normalize_degree_state(
        {
            "closed": {
                "HKO|2026-08-02": {
                    "market_date": "2026-08-02",
                    "token_id": "hko-token",
                    "side": "NO",
                    "bucket": 28,
                    "entry_price": 0.68,
                    "official_result_confirmed": True,
                    "entry_passport_status": "complete",
                    "pnl": {"hold": 0.45},
                }
            }
        },
        model_version="v9",
    )
    payload = build_master(rows)
    assert payload["rows"][0]["source_anomaly"] == "hko_source_day_epoch_unconfirmed"
    assert payload["summary"]["all_versioned_positions"]["wins"] == 1
    assert payload["summary"]["clean_evidence_positions"]["wins"] == 0


def test_replacement_is_not_counted_as_an_independent_trade() -> None:
    rows = normalize_degree_state(
        {
            "closed": {
                "KAAA|replacement": {
                    "market_date": "2026-08-01",
                    "close_reason": "replacement",
                    "pnl": {"hold": 0.5},
                }
            }
        },
        model_version="v9",
    )
    assert rows == []


def test_full_passport_requires_main_assessment_lane() -> None:
    payload = {
        "rows": [
            {
                "assessment_lane": "main_assessment_ready",
                "passport_case_key": "ready",
                "icao": "KLAX",
                "local_date": "2026-07-04",
                "no_token_id": "no",
                "side": "NO",
                "strategy_bucket": 74,
                "entry_no_price": 0.017,
                "paper_pnl_usd": 57.8235,
                "closeout_status": "raw_watch_win",
            },
            {
                "assessment_lane": "research_only",
                "passport_case_key": "research",
                "paper_pnl_usd": 999,
            },
        ]
    }
    rows = normalize_full_passports(payload)
    assert len(rows) == 1
    assert rows[0]["pnl_after_costs_usd"] == 57.8235


def test_duplicate_model_rows_are_removed_without_dropping_observation_identity() -> None:
    row = {
        "model_position_key": "lane|one",
        "exposure_key": "KAAA|date|token|YES",
        "lane": "lane",
        "model_version": "v1",
        "proof_tier": "execution_and_exit_or_settlement_proven",
        "source_anomaly": None,
        "closed": True,
        "pnl_after_costs_usd": 1.0,
    }
    payload = build_master([dict(row), dict(row)])
    assert len(payload["rows"]) == 1
    assert payload["summary"]["duplicate_model_position_rows_removed"] == 1


def test_v11_is_a_separate_lane_and_partial_passport_is_not_clean_evidence() -> None:
    rows = normalize_post_peak_v11_state(
        {
            "closed": {
                "LFPB|2026-08-03": {
                    "icao": "LFPB",
                    "city": "Paris",
                    "market_date": "2026-08-03",
                    "bucket": 37,
                    "side": "NO",
                    "token_id": "paris-no-37",
                    "entry_price": 0.999,
                    "stake_usd": 1.0,
                    "entry_passport_status": "complete",
                    "official_result_confirmed": True,
                    "official_weather_result_confirmed": True,
                    "official_weather_closeout_status": "PROVEN",
                    "official_weather_closeout_passport": {
                        "official_daily_max_c": 36.0,
                    },
                    "selected_result": {
                        "hold_pnl_after_entry_costs_usd": 0.000951,
                    },
                },
                "EDDM|2026-08-03": {
                    "icao": "EDDM",
                    "city": "Munich",
                    "market_date": "2026-08-03",
                    "bucket": 37,
                    "side": "NO",
                    "token_id": "munich-no-37",
                    "entry_price": 0.993,
                    "stake_usd": 1.0,
                    "entry_passport_status": "partial",
                    "official_result_confirmed": True,
                    "official_weather_result_confirmed": False,
                    "official_weather_closeout_status": "PARTIAL",
                    "selected_result": {
                        "hold_pnl_after_entry_costs_usd": 0.006699,
                    },
                },
            },
            "active": {
                "HKO|2026-08-03": {
                    "icao": "HKO",
                    "city": "Hong Kong",
                    "market_date": "2026-08-03",
                    "bucket": 29,
                    "side": "NO",
                    "token_id": "hko-no-29",
                    "entry_price": 0.999,
                    "stake_usd": 1.0,
                    "entry_passport_status": "complete",
                }
            },
        }
    )
    payload = build_master(rows)

    assert {row["lane"] for row in rows} == {"post_peak_upper_no"}
    assert {row["model_version"] for row in rows} == {"v11"}
    assert payload["summary"]["by_version"]["v11"] == {
        "positions": 3,
        "closed": 2,
        "open_or_unscored": 1,
        "wins": 2,
        "losses": 0,
        "flat": 0,
        "pnl_after_costs_usd": 0.00765,
    }
    assert payload["summary"]["clean_evidence_positions"]["positions"] == 1
    paris = next(row for row in rows if row["station"] == "LFPB")
    munich = next(row for row in rows if row["station"] == "EDDM")
    assert paris["proof_tier"] == (
        "entry_passport_exchange_settlement_and_official_weather"
    )
    assert paris["evidence"]["official_daily_max_c"] == 36.0
    assert munich["source_anomaly"] == "official_weather_closeout_unproven"


def test_airport_transition_official_close_is_separate_and_clean_with_weather() -> None:
    rows = normalize_airport_transition_shadow_state({
        "active_positions": {
            "WMKK|2026-08-04": {
                "token_id": "open-token", "side": "YES", "bucket_label": "32",
                "stake_usd": .2, "entry_fee_usd": .01, "entry_average_ask": .1,
                "official_weather_result_confirmed": True,
                "official_weather_final_c": 31.0,
                "official_market_settlement_pending": True,
            },
        },
        "closed_positions": {
            "RCSS|2026-08-03": {
                "token_id": "closed-token", "side": "NO", "bucket_label": "36",
                "stake_usd": 1.0, "entry_fee_usd": .02, "entry_average_ask": .5,
                "official_result_confirmed": True, "final_value_per_share": 1.0,
                "position_pnl_after_costs_usd": .98,
                "settlement_evidence": "polymarket_resolved_token_outcomes",
                "official_weather_result_confirmed": True,
                "official_weather_final_c": 35.0,
            },
        },
    })
    payload = build_master(rows)

    assert payload["summary"]["by_version"]["airport_transition_shadow_v1"]["closed"] == 1
    assert payload["summary"]["clean_evidence_positions"]["wins"] == 1
    assert next(row for row in rows if row["closed"])["evidence"]["official_weather_final_c"] == 35.0
    active = next(row for row in rows if not row["closed"])
    assert active["status"] == "active"
    assert active["evidence"]["official_weather_result_confirmed"] is True
    assert active["evidence"]["official_weather_final_c"] == 31.0


def test_airport_transition_replacement_history_is_separate_accounting_leg() -> None:
    rows = normalize_airport_transition_shadow_state({
        "active_positions": {
            "EHAM|2026-08-05": {
                "token_id": "new-token", "side": "YES", "bucket_label": "33",
                "stake_usd": .72, "entry_fee_usd": .03, "entry_average_ask": .04,
                "prior_realized_pnl_usd": -.17,
                "replacement_history": [{
                    "replacement_id": "replace-1",
                    "sold_token_id": "old-token",
                    "bought_token_id": "new-token",
                    "sold_bucket_label": "32",
                    "bought_bucket_label": "33",
                    "side": "YES",
                    "closed_at_utc": "2026-08-05T06:00:00+00:00",
                    "replacement_realized_pnl_usd": -.17,
                    "replacement_economics": {"old_entry_cost_usd": 1.04},
                }],
            },
        },
    })
    payload = build_master(rows)

    assert len(rows) == 2
    replacement = next(
        row for row in rows
        if row["accounting_component"] == "replacement_realized_leg"
    )
    assert replacement["closed"] is True
    assert replacement["pnl_after_costs_usd"] == -.17
    assert payload["summary"]["by_version"]["airport_transition_shadow_v1"][
        "pnl_after_costs_usd"
    ] == -.17
    assert payload["summary"]["clean_evidence_positions"][
        "pnl_after_costs_usd"
    ] == -.17


def test_airport_transition_legacy_replacement_carry_is_not_lost() -> None:
    rows = normalize_airport_transition_shadow_state({
        "active_positions": {
            "EDDM|2026-08-05": {
                "token_id": "current-token", "side": "YES", "bucket_label": "37",
                "stake_usd": 1.0, "entry_fee_usd": .02,
                "prior_realized_pnl_usd": -1.06579968,
            },
        },
    })
    payload = build_master(rows)

    carry = next(
        row for row in rows
        if row["accounting_component"] == "legacy_replacement_carry"
    )
    assert carry["source_anomaly"] == "replacement_leg_detail_unavailable"
    assert carry["pnl_after_costs_usd"] == -1.06579968
    assert payload["summary"]["by_version"]["airport_transition_shadow_v1"][
        "pnl_after_costs_usd"
    ] == -1.0658


def test_airport_transition_settlement_and_replacements_are_not_double_counted() -> None:
    rows = normalize_airport_transition_shadow_state({
        "closed_positions": {
            "EDDM|2026-08-04": {
                "token_id": "final-token", "side": "YES", "bucket_label": "37",
                "official_result_confirmed": True, "final_value_per_share": 1.0,
                "current_leg_pnl_after_costs_usd": .8,
                "position_pnl_after_costs_usd": .5,
                "prior_realized_pnl_usd": -.3,
                "replacement_history": [{
                    "replacement_id": "replace-old",
                    "sold_token_id": "old-token", "side": "YES",
                    "replacement_realized_pnl_usd": -.3,
                }],
            },
        },
    })
    summary = build_master(rows)["summary"]["by_version"][
        "airport_transition_shadow_v1"
    ]

    assert summary["closed"] == 2
    assert summary["pnl_after_costs_usd"] == .5
