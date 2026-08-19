from work import build_causal_candidate_journal as module


def row(*, proof_status="PROVEN", observed_max=35, model_tmax=33.5):
    return {
        "side": "NO",
        "bucket_label": "35",
        "fetch_status": "ok",
        "best_bid": 0.11,
        "fill_1usd": {"avg_price": 0.14, "fully_filled": True},
        "model_features": {
            "captured_with_book": True,
            "bucket_interval_c": {"low": 34.5, "high": 35.5},
            "herbie": {"relation": "supports", "adjusted_tmax_c": model_tmax},
            "ifs": {"relation": "supports", "tmax_c": model_tmax},
            "aifs": {"relation": "supports", "tmax_c": model_tmax},
        },
        "weather_facts": {
            "market_source_contract_v10": {
                "wu_intraday_settlement_station_observation": {
                    "status": proof_status,
                    "station_day_max_native": observed_max,
                    "settlement_source_identity_status": "PROVEN",
                },
            },
        },
    }


def test_shenzhen_no35_is_blocked_when_exact_wu_receipt_is_degraded():
    qualified, _price, _votes, blockers = module.qualify(
        row(proof_status="NO_EVIDENCE", observed_max=32)
    )

    assert qualified is False
    assert blockers == ["source_degraded_no_new_opposite_position"]


def test_model_below_no_is_blocked_after_exact_bucket_was_reached():
    qualified, _price, _votes, blockers = module.qualify(
        row(proof_status="PROVEN", observed_max=35, model_tmax=34)
    )

    assert qualified is False
    assert blockers == ["reached_bucket_conflicts_with_model_below_no"]


def test_explicit_upper_continuation_is_not_blocked_by_reached_bucket_guard():
    qualified, _price, _votes, blockers = module.qualify(
        row(proof_status="PROVEN", observed_max=35, model_tmax=36)
    )

    assert qualified is True
    assert blockers == []


def test_guard_does_not_claim_authority_over_other_source_families():
    candidate = row()
    candidate["weather_facts"] = {"market_source_contract_v10": {}}

    qualified, _price, _votes, blockers = module.qualify(candidate)

    assert qualified is True
    assert blockers == []


def test_degraded_source_is_recorded_as_blocked_proposal_without_position():
    candidate = row(proof_status="NO_EVIDENCE", observed_max=32)
    candidate.update({
        "icao": "ZGSZ",
        "local_date": "2026-08-19",
        "token_id": "no35",
        "captured_at_utc": "2026-08-19T06:15:55+00:00",
    })

    state, positions, summary = module.build(
        [candidate], "2026-08-19", {"cases": {}},
    )

    assert positions == []
    assert summary["opened_this_run"] == 0
    assert summary["blocked_source_authority_admissions"] == 1
    assert state["cases"] == {}
    assert state["last_blocked_admissions"] == [{
        "schema_version": "causal_candidate_blocked_admission_v1",
        "status": "BLOCKED_PROPOSAL",
        "station": "ZGSZ",
        "date": "2026-08-19",
        "side": "NO",
        "bucket": "35",
        "token_id": "no35",
        "captured_at_utc": "2026-08-19T06:15:55+00:00",
        "reasons": ["source_degraded_no_new_opposite_position"],
        "accounting_eligible": False,
        "paper_position_created": False,
        "decision_influence": False,
    }]


def test_guard_is_forward_only_and_does_not_rewrite_existing_position():
    candidate = row(proof_status="NO_EVIDENCE", observed_max=32)
    candidate.update({
        "icao": "ZGSZ",
        "local_date": "2026-08-19",
        "token_id": "no35",
        "captured_at_utc": "2026-08-19T06:20:55+00:00",
        "bids_top": [],
    })
    existing = {
        "schema_version": "causal_candidate_v4",
        "candidate_key": "ZGSZ|2026-08-19|NO|35|no35",
        "opened_at_utc": "2026-08-19T06:15:55+00:00",
        "station": "ZGSZ",
        "date": "2026-08-19",
        "side": "NO",
        "bucket": "35",
        "token_id": "no35",
        "entry_fill": 0.14,
        "entry_shares": 7.142857,
        "entry_cash_usd": 1.043,
        "status": "open",
        "max_bid": 0.11,
    }

    state, positions, summary = module.build(
        [candidate], "2026-08-19", {"cases": {"no35": existing}},
    )

    assert summary["opened_this_run"] == 0
    assert summary["blocked_source_authority_admissions"] == 0
    assert positions[0]["opened_at_utc"] == "2026-08-19T06:15:55+00:00"
    assert state["cases"]["no35"]["status"] == "open"
