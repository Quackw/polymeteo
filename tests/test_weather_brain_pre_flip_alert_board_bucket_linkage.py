from scripts import weather_brain_pre_flip_alert_board as board


def test_bucket_linkage_uses_directional_strategy_bucket_when_runner_candidate_missing() -> None:
    detail = board.bucket_linkage_detail(
        status="observe_only",
        primary_bucket=27,
        raw_candidate_bucket=None,
        strategy_gate={
            "strategy_core_gate": "strategy_entry_window_watch",
            "strategy_core_reasons": ["entry_window_strategy:pre_peak_stall_upper_NO"],
            "strategy_alignment": {
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 32,
            },
        },
    )

    assert detail == {
        "candidate_next_bucket": 32,
        "raw_candidate_next_bucket": None,
        "candidate_bucket_source": "directional_strategy_bucket",
        "candidate_bucket_link_status": "candidate_aligned",
        "strategy_alignment_bucket": 32,
    }


def test_bucket_linkage_finds_directional_strategy_row_when_gate_has_no_alignment() -> None:
    detail = board.bucket_linkage_detail(
        status="observe_only",
        primary_bucket=27,
        raw_candidate_bucket=None,
        strategy_gate={
            "strategy_core_gate": "weather_only_watch",
            "strategy_core_reasons": ["strategy_core_not_ready"],
            "strategy_alignment": {},
        },
        strategy_rows=[
            {
                "icao": "HKO",
                "local_date": "2026-06-10",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 32,
                "weather_brain_gate": "profile_supports_upper_no_caution",
                "strategy_decision": "review_only_city_quarantine",
                "alignment_score": 70,
            }
        ],
        local_date="2026-06-10",
    )

    assert detail == {
        "candidate_next_bucket": 32,
        "raw_candidate_next_bucket": None,
        "candidate_bucket_source": "directional_strategy_bucket",
        "candidate_bucket_link_status": "candidate_aligned",
        "strategy_alignment_bucket": 32,
    }


def test_bucket_linkage_primary_fallback_alignment_stays_diagnostic_only() -> None:
    detail = board.bucket_linkage_detail(
        status="observe_only",
        primary_bucket=18,
        raw_candidate_bucket=None,
        strategy_gate={
            "strategy_core_gate": "weather_only_watch",
            "strategy_core_reasons": ["strategy_core_not_ready"],
            "strategy_alignment": {},
        },
        strategy_rows=[
            {
                "icao": "EDDM",
                "local_date": "2026-06-09",
                "strategy": "printed_bucket_market_lag_v2",
                "side": "YES",
                "strategy_bucket": 18,
                "weather_brain_gate": "primary_visible_but_brain_uncertain",
                "strategy_decision": "blocked_by_late_price",
                "alignment_score": 45,
            }
        ],
        local_date="2026-06-09",
    )

    assert detail == {
        "candidate_next_bucket": None,
        "raw_candidate_next_bucket": None,
        "candidate_bucket_source": "missing_candidate",
        "candidate_bucket_link_status": "primary_fallback_aligned",
        "strategy_alignment_bucket": 18,
    }


def test_bucket_linkage_keeps_mismatched_strategy_alignment_bucket_with_runner_candidate() -> None:
    detail = board.bucket_linkage_detail(
        status="pre_flip_watch",
        primary_bucket=74,
        raw_candidate_bucket=75,
        strategy_gate={
            "strategy_core_gate": "weather_only_watch",
            "strategy_core_reasons": ["strategy_core_not_ready"],
            "strategy_alignment": {},
        },
        strategy_rows=[
            {
                "icao": "KLAX",
                "local_date": "2026-06-14",
                "strategy": "pre_peak_stall_upper_NO",
                "side": "NO",
                "strategy_bucket": 72,
                "weather_brain_gate": "runner_visible_but_brain_uncertain",
                "strategy_decision": "watch_only",
                "alignment_score": 40,
                "source_board": "strategy_decision_board",
            }
        ],
        local_date="2026-06-14",
    )

    assert detail == {
        "candidate_next_bucket": 75,
        "raw_candidate_next_bucket": 75,
        "candidate_bucket_source": "runner_next",
        "candidate_bucket_link_status": "primary_fallback_mismatch",
        "strategy_alignment_bucket": 72,
    }


def test_hydrate_strategy_alignment_keeps_runner_mismatch_diagnostic_only() -> None:
    hydrated = board.hydrate_strategy_alignment(
        strategy_gate={
            "strategy_core_gate": "weather_only_watch",
            "strategy_core_reasons": ["strategy_core_not_ready"],
            "strategy_core_blockers": ["no_strategy_bucket_alignment", "core_market_not_confirming_strategy"],
            "strategy_alignment": {},
        },
        inferred_alignment={
            "icao": "KLAX",
            "source_board": "strategy_decision_board",
            "strategy": "pre_peak_stall_upper_NO",
            "side": "NO",
            "strategy_bucket": 72,
            "weather_brain_gate": "runner_visible_but_brain_uncertain",
            "alignment_score": 40,
            "alignment_reason": "bucket is runner-up but brain is uncertain/context-only",
        },
        bucket_linkage={
            "candidate_next_bucket": 75,
            "candidate_bucket_source": "runner_next",
            "candidate_bucket_link_status": "primary_fallback_mismatch",
            "strategy_alignment_bucket": 72,
        },
    )

    assert hydrated["strategy_alignment"] == {}
    assert hydrated["strategy_core_blockers"] == [
        "no_strategy_bucket_alignment",
        "core_market_not_confirming_strategy",
    ]
