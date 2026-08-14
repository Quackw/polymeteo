from __future__ import annotations

from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path

import pytest

import work.build_station_max_jump_forward_cohort_v1 as module


NOW = datetime(2026, 8, 10, 1, 0, tzinfo=timezone.utc)


def contract() -> tuple[dict, str]:
    value = json.loads(
        (module.ROOT / "config/station_max_jump_forward_cohort_v1.json").read_text()
    )
    return value, module.sha256_json(value)


def bundle(
    request_id: str | None = None, *, min_size: float = 5.0,
    with_timing: bool = False,
) -> dict:
    generation = "jump-forward-generation"
    identity = {
        "station": "RPLL",
        "local_date": "2026-08-10",
        "previous_max_native": 30.0,
        "new_max_native": 31.0,
        "observed_at_utc": "2026-08-10T00:59:00+00:00",
        "captured_at_utc": "2026-08-10T00:59:05+00:00",
    }
    request = {
        "schema_version": "station_max_jump_atomic_request_v1",
        "request_id": request_id or hashlib.sha256(
            json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        **identity,
        "city": "Manila",
        "jump_native": 1.0,
        "native_unit": "C",
        "market_unit": "C",
        "paper_only": True,
        "shadow_only": True,
        "decision_influence": False,
        "orders_sent": False,
        "telegram_sent": False,
        "live_changed": False,
        "risk_changed": False,
    }
    roles = {}
    specs = {
        "current_yes": ("YES", 31, 0.10),
        "current_no": ("NO", 31, 0.15),
        "higher_step_1_yes": ("YES", 32, 0.08),
        "higher_step_2_yes": ("YES", 33, 0.05),
    }
    for index, (role, (side, bucket, price)) in enumerate(specs.items()):
        shares = 1.0 / price
        roles[role] = {
            "present": True,
            "capture_generation_id": generation,
            "captured_at_utc": f"2026-08-10T00:59:{10 + index:02d}+00:00",
            "side": side,
            "bucket_label": str(bucket),
            "bucket_market_unit": bucket,
            "bucket_interval_c": {"low": bucket - 0.5, "high": bucket + 0.5},
            "token_id": f"token-{role}",
            "book_hash": f"book-{role}",
            "best_ask": price,
            "best_bid": None,
            "ask_depth_usd": 100.0,
            "bid_depth_usd": 0.0,
            "spread": None,
            "asks_top": [{"price": price, "size": 100.0}],
            "bids_top": [],
            "order_min_size": min_size,
            "fill_1usd": {
                "fully_filled": True,
                "cost_usd": 1.0,
                "shares": shares,
                "avg_price": price,
            },
        }
    ladder_rows = []
    for value in roles.values():
        row = dict(value)
        row["bucket_c"] = row["bucket_market_unit"]
        # Production ladder rows normalize this field to ``bucket_c`` while
        # the atomic role remains the market-native identity authority.  The
        # exchange minimum is likewise kept on the atomic role in production.
        row.pop("bucket_market_unit")
        row.pop("order_min_size")
        ladder_rows.append(row)
    event = {
        "icao": "RPLL",
        "local_date": "2026-08-10",
        "event_slug": "highest-temperature-in-manila-on-august-10-2026",
        "market_unit": "C",
        "bucket_rule": "nearest_integer",
        "capture_generation_id": generation,
        "captured_at_utc": "2026-08-10T00:59:20+00:00",
        "source_status": "complete",
        "model": {
            "calibration_method": "all_time",
            "calibration_sample_size": 25,
            "calibration_compatibility": {
                "status": "PROVEN",
                "reason": (
                    "calibration_model_and_anchor_run_match_forecast_ensemble"
                ),
            },
        },
        "weather": {"running_daily_max_c": 31.0},
        "ladder_roles": roles,
        "market_ladder": [dict(value) for value in roles.values()],
        "probability_surface": {
            "status": "available",
            "rows": [
                {
                    "bucket_label": str(bucket),
                    "bucket_market_unit": bucket,
                    "interval_c": {"low": bucket - 0.5, "high": bucket + 0.5},
                    "probability": probability,
                }
                for bucket, probability in ((31, 0.2), (32, 0.6), (33, 0.2))
            ],
        },
    }
    result = {
        "schema_version": "station_max_jump_atomic_evidence_bundle_v1",
        "request": request,
        "atomic_probability_passport": {
            "capture_generation_id": generation,
            "probability_formula_version": (
                "market_interval_exact_run_calibrated_normal_v3"
            ),
            "events": [event],
        },
        "ladder_latest": {"rows": ladder_rows},
        "validation": {"status": "PROVEN", "reasons": []},
        "safety": dict(module.SAFETY),
    }
    if with_timing:
        # A real exit bid is mandatory for the phase strategy even though the
        # four-role hold-only research cohort may retain ask-only entries.
        for role in ("current_yes", "higher_step_1_yes"):
            roles[role]["best_bid"] = roles[role]["best_ask"] / 2
            roles[role]["bid_depth_usd"] = 20.0
            roles[role]["bids_top"] = [{
                "price": roles[role]["best_bid"], "size": 100.0
            }]
            roles[role]["spread"] = roles[role]["best_ask"] - roles[role]["best_bid"]
        # Refresh the duplicated full-ladder and source rows after adding bids.
        event["market_ladder"] = [dict(value) for value in roles.values()]
        result["ladder_latest"]["rows"] = []
        for value in roles.values():
            row = dict(value)
            row["bucket_c"] = row["bucket_market_unit"]
            row.pop("bucket_market_unit")
            row.pop("order_min_size")
            result["ladder_latest"]["rows"].append(row)
        result["peak_timing_snapshot"] = {
            "schema_version": module.TIMING_SNAPSHOT_SCHEMA,
            "status": "PROVEN",
            "reasons": [],
            "station": "RPLL",
            "local_date": "2026-08-10",
            "captured_at_utc": "2026-08-10T00:59:08+00:00",
            "as_of_utc": "2026-08-10T00:58:00+00:00",
            "source_cutoff_utc": "2026-08-10T00:57:00+00:00",
            "phase": "BEFORE_EXPECTED_WINDOW",
            "fifth_layer_verdict": "HEATING_CONTINUES",
            "decision_influence": False,
        }
    return result


def write_bundle(capture_dir: Path, value: dict) -> Path:
    request_id = value["request"]["request_id"]
    path = capture_dir / request_id / "evidence_bundle.json.gz"
    path.parent.mkdir(parents=True)
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        json.dump(value, stream)
    return path


def initialized(capture_dir: Path, *, reference: datetime = NOW) -> tuple[dict, dict, str]:
    config, digest = contract()
    state = module.initialize_state(capture_dir, digest, reference=reference)
    return state, config, digest


def test_initialize_excludes_every_existing_bundle_from_forward_score(tmp_path: Path) -> None:
    captures = tmp_path / "captures"
    write_bundle(captures, bundle())
    state, config, digest = initialized(captures)

    next_state, report, appended = module.process_cycle(
        capture_dir=captures,
        state=state,
        contract=config,
        contract_sha256=digest,
        token_settlements={},
        reference=NOW,
    )

    assert next_state["preexisting_bundle_count"] == 1
    assert next_state["all_preexisting_bundles_excluded_from_forward_score"] is True
    assert report["forward_jump_requests"] == 0
    assert appended == []


def test_new_proven_jump_freezes_four_real_ask_entries_even_without_bid(tmp_path: Path) -> None:
    captures = tmp_path / "captures"
    state, config, digest = initialized(
        captures, reference=datetime(2026, 8, 10, 0, 58, tzinfo=timezone.utc)
    )
    write_bundle(captures, bundle())

    next_state, report, appended = module.process_cycle(
        capture_dir=captures,
        state=state,
        contract=config,
        contract_sha256=digest,
        token_settlements={},
        reference=NOW,
    )

    assert len(appended) == 4
    assert report["paper_entries"] == 4
    assert report["entry_rejections"] == 0
    assert {row["role"] for row in appended} == set(module.REQUIRED_ROLES)
    assert all(row["entry_status"] == "PAPER_ENTRY" for row in appended)
    assert all(row["early_exit_evidence"] == "NO_EVIDENCE" for row in appended)
    assert all(row["entry_fee_usd"] > 0 for row in appended)
    assert all(row["decision_influence"] is False for row in appended)
    assert next_state["safety"]["telegram_sent"] is False


def test_bundle_finishing_after_activation_but_triggered_before_is_quarantined(
    tmp_path: Path,
) -> None:
    captures = tmp_path / "captures"
    state, config, digest = initialized(
        captures, reference=datetime(2026, 8, 10, 0, 59, 6, tzinfo=timezone.utc)
    )
    write_bundle(captures, bundle())

    _, report, appended = module.process_cycle(
        capture_dir=captures,
        state=state,
        contract=config,
        contract_sha256=digest,
        token_settlements={},
        reference=NOW,
    )

    assert len(appended) == 4
    assert report["retained_role_observations"] == 4
    assert report["forward_jump_requests"] == 0
    assert report["forward_role_observations"] == 0
    assert report["preactivation_quarantined_jump_requests"] == 1
    assert report["preactivation_quarantined_role_observations"] == 4
    assert report["paper_entries"] == 0
    assert report["entry_rejections"] == 0


def test_order_minimum_or_pretrigger_quote_is_observation_only(tmp_path: Path) -> None:
    config, digest = contract()
    value = bundle(min_size=50.0)
    value["atomic_probability_passport"]["events"][0]["ladder_roles"]["current_yes"][
        "captured_at_utc"
    ] = "2026-08-10T00:59:04+00:00"

    rows = module.observations_for_bundle(
        value,
        config,
        digest,
        activation=datetime(2026, 8, 10, 0, 58, tzinfo=timezone.utc),
    )

    current_yes = next(row for row in rows if row["role"] == "current_yes")
    assert current_yes["entry_status"] == "OBSERVATION_ONLY"
    assert "quote_outside_causal_capture_window" in current_yes["entry_reasons"]
    assert "order_minimum_not_met" in current_yes["entry_reasons"]
    assert current_yes["shares"] is None


def test_source_and_consumer_rejection_reasons_are_never_hidden() -> None:
    config, digest = contract()
    value = bundle()
    value["validation"] = {
        "status": "NO_EVIDENCE",
        "reasons": ["atomic_weather_does_not_include_trigger_max"],
    }
    value["atomic_probability_passport"]["events"][0]["weather"][
        "running_daily_max_c"
    ] = 30.0

    rows = module.observations_for_bundle(
        value,
        config,
        digest,
        activation=datetime(2026, 8, 10, 0, 58, tzinfo=timezone.utc),
    )

    for row in rows:
        assert "producer_validation_not_proven" in row["entry_reasons"]
        assert (
            "producer_validation:atomic_weather_does_not_include_trigger_max"
            in row["entry_reasons"]
        )
        assert "consumer_atomic_revalidation_failed" in row["entry_reasons"]
        assert (
            "consumer_atomic:atomic_weather_does_not_include_trigger_max"
            in row["entry_reasons"]
        )


def test_phase_strategy_uses_full_surface_mode_while_heating() -> None:
    config, digest = contract()
    rows = module.observations_for_bundle(
        bundle(with_timing=True),
        config,
        digest,
        activation=datetime(2026, 8, 10, 0, 58, tzinfo=timezone.utc),
    )
    selected = next(row for row in rows if row["role"] == module.PHASE_STRATEGY_ROLE)
    assert len(rows) == 5
    assert selected["strategy_id"] == module.PHASE_STRATEGY_ID
    assert selected["phase_strategy_source_role"] == "probability_surface_mode_yes"
    assert selected["bucket_label"] == "32"
    assert selected["phase_strategy_weather_probability"] == pytest.approx(0.6)
    assert selected["phase_strategy_expected_settlement_pnl_usd"] > 0
    assert selected["entry_status"] == "PAPER_ENTRY"
    assert selected["phase_strategy_full_ladder_evaluated"] is True
    assert selected["phase_strategy_calibration_variant"] == (
        "HORIZON_MATCHED_STATION_CALIBRATION"
    )
    assert selected["decision_influence"] is False


def test_phase_strategy_reports_run_aligned_fallback_separately() -> None:
    config, digest = contract()
    value = bundle(with_timing=True)
    event = value["atomic_probability_passport"]["events"][0]
    event["model"] = {
        "calibration_method": "fallback",
        "calibration_sample_size": 0,
        "calibration_compatibility": {
            "status": "BROKEN",
            "reason": (
                "calibration_anchor_run_incompatible_with_forecast_horizon"
            ),
        },
    }
    rows = module.observations_for_bundle(
        value,
        config,
        digest,
        activation=datetime(2026, 8, 10, 0, 58, tzinfo=timezone.utc),
    )
    selected = next(
        row for row in rows if row["role"] == module.PHASE_STRATEGY_ROLE
    )

    assert selected["phase_strategy_calibration_variant"] == (
        "RUN_ALIGNED_UNCALIBRATED_FALLBACK"
    )
    assert selected["phase_strategy_probability_formula_version"] == (
        "market_interval_exact_run_calibrated_normal_v3"
    )
    assert selected["phase_strategy_calibration_compatibility_status"] == (
        "BROKEN"
    )


def test_phase_strategy_never_labels_missing_calibration_as_matched() -> None:
    config, digest = contract()
    value = bundle(with_timing=True)
    value["atomic_probability_passport"]["events"][0].pop("model")
    rows = module.observations_for_bundle(
        value,
        config,
        digest,
        activation=datetime(2026, 8, 10, 0, 58, tzinfo=timezone.utc),
    )
    selected = next(
        row for row in rows if row["role"] == module.PHASE_STRATEGY_ROLE
    )

    assert selected["phase_strategy_calibration_variant"] == (
        "UNPROVEN_CALIBRATION_CONTRACT"
    )


def test_phase_strategy_uses_current_yes_only_after_cooling() -> None:
    config, digest = contract()
    value = bundle(with_timing=True)
    value["peak_timing_snapshot"].update({
        "phase": "AFTER_EXPECTED_WINDOW",
        "fifth_layer_verdict": "COOLING_STARTED",
    })
    rows = module.observations_for_bundle(
        value,
        config,
        digest,
        activation=datetime(2026, 8, 10, 0, 58, tzinfo=timezone.utc),
    )
    selected = next(row for row in rows if row["role"] == module.PHASE_STRATEGY_ROLE)
    assert selected["phase_strategy_source_role"] == "current_yes_after_cooling"
    assert selected["bucket_label"] == "31"
    assert selected["entry_status"] == "PAPER_ENTRY"


def test_phase_strategy_fails_closed_on_future_timing_or_missing_bid() -> None:
    config, digest = contract()
    value = bundle(with_timing=True)
    value["peak_timing_snapshot"]["captured_at_utc"] = "2026-08-10T01:00:00+00:00"
    value["peak_timing_snapshot"]["as_of_utc"] = "2026-08-10T01:01:00+00:00"
    value["atomic_probability_passport"]["events"][0]["ladder_roles"][
        "higher_step_1_yes"
    ]["best_bid"] = None
    rows = module.observations_for_bundle(
        value,
        config,
        digest,
        activation=datetime(2026, 8, 10, 0, 58, tzinfo=timezone.utc),
    )
    selected = next(row for row in rows if row["role"] == module.PHASE_STRATEGY_ROLE)
    assert selected["entry_status"] == "OBSERVATION_ONLY"
    assert "peak_timing_after_atomic_capture" in selected["entry_reasons"]
    assert "peak_timing_causal_clock_invalid" in selected["entry_reasons"]
    assert selected["monetary_permission"] is False
    assert selected["orders_sent"] is False
    assert selected["telegram_sent"] is False


def test_exact_official_token_payout_scores_after_entry_fee_only() -> None:
    config, digest = contract()
    receipt = module.observations_for_bundle(
        bundle(),
        config,
        digest,
        activation=datetime(2026, 8, 10, 0, 58, tzinfo=timezone.utc),
    )[0]
    result = module.settlement_for(
        receipt,
        {receipt["token_id"]: (1.0, "2026-08-11T00:00:00+00:00")},
        reference=datetime(2026, 8, 12, tzinfo=timezone.utc),
    )

    expected = receipt["shares"] - receipt["entry_total_cost_usd"]
    assert result["status"] == "PROVEN"
    assert result["won"] is True
    assert result["hold_pnl_after_entry_costs_usd"] == pytest.approx(expected)


def test_future_or_preentry_settlement_cannot_score() -> None:
    config, digest = contract()
    receipt = module.observations_for_bundle(
        bundle(),
        config,
        digest,
        activation=datetime(2026, 8, 10, 0, 58, tzinfo=timezone.utc),
    )[0]
    future = module.settlement_for(
        receipt,
        {receipt["token_id"]: (1.0, "2026-08-12T00:00:00+00:00")},
        reference=NOW,
    )
    preentry = module.settlement_for(
        receipt,
        {receipt["token_id"]: (1.0, "2026-08-09T00:00:00+00:00")},
        reference=NOW,
    )

    assert future == {"status": "BROKEN", "reason": "official_settlement_clock_invalid"}
    assert preentry == {"status": "BROKEN", "reason": "official_settlement_clock_invalid"}


def test_cycle_is_idempotent_and_later_closeout_scores_frozen_receipt(tmp_path: Path) -> None:
    captures = tmp_path / "captures"
    state, config, digest = initialized(
        captures, reference=datetime(2026, 8, 10, 0, 58, tzinfo=timezone.utc)
    )
    write_bundle(captures, bundle())
    first_state, first_report, first_appended = module.process_cycle(
        capture_dir=captures,
        state=state,
        contract=config,
        contract_sha256=digest,
        token_settlements={},
        reference=NOW,
    )
    receipt = next(
        row for row in first_state["observations_by_id"].values()
        if row["role"] == "current_yes"
    )
    second_state, second_report, second_appended = module.process_cycle(
        capture_dir=captures,
        state=first_state,
        contract=config,
        contract_sha256=digest,
        token_settlements={
            receipt["token_id"]: (1.0, "2026-08-11T00:00:00+00:00")
        },
        reference=datetime(2026, 8, 12, tzinfo=timezone.utc),
    )

    assert len(first_appended) == 4
    assert second_appended == []
    assert second_report["forward_role_observations"] == first_report["forward_role_observations"]
    settlement = second_state["settlements_by_observation_id"][receipt["observation_id"]]
    assert settlement["status"] == "PROVEN"
    assert settlement["won"] is True


def test_contract_change_after_activation_fails_closed(tmp_path: Path) -> None:
    captures = tmp_path / "captures"
    state, config, digest = initialized(captures)
    state["contract_sha256"] = "0" * 64

    with pytest.raises(ValueError, match="contract changed"):
        module.process_cycle(
            capture_dir=captures,
            state=state,
            contract=config,
            contract_sha256=digest,
            token_settlements={},
            reference=NOW,
        )


def test_bundle_directory_identity_mismatch_is_never_an_entry(tmp_path: Path) -> None:
    captures = tmp_path / "captures"
    state, config, digest = initialized(
        captures, reference=datetime(2026, 8, 10, 0, 58, tzinfo=timezone.utc)
    )
    value = bundle("b" * 64)
    path = captures / ("c" * 64) / "evidence_bundle.json.gz"
    path.parent.mkdir(parents=True)
    with gzip.open(path, "wt", encoding="utf-8") as stream:
        json.dump(value, stream)

    _, report, appended = module.process_cycle(
        capture_dir=captures,
        state=state,
        contract=config,
        contract_sha256=digest,
        token_settlements={},
        reference=NOW,
    )

    assert report["paper_entries"] == 0
    assert len(appended) == 4
    assert all(
        "bundle_path_request_identity_mismatch" in row["entry_reasons"]
        for row in appended
    )


def test_corrupt_bundle_is_retained_as_non_monetary_observation(tmp_path: Path) -> None:
    captures = tmp_path / "captures"
    state, config, digest = initialized(
        captures, reference=datetime(2026, 8, 10, 0, 58, tzinfo=timezone.utc)
    )
    path = captures / ("d" * 64) / "evidence_bundle.json.gz"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not-gzip")

    next_state, report, appended = module.process_cycle(
        capture_dir=captures,
        state=state,
        contract=config,
        contract_sha256=digest,
        token_settlements={},
        reference=NOW,
    )

    assert report["forward_role_observations"] == 1
    assert report["paper_entries"] == 0
    assert appended[0]["entry_reasons"] == ["bundle_unreadable"]
    assert appended[0]["monetary_permission"] is False
    assert appended[0]["observation_id"] in next_state["observations_by_id"]


def test_tampered_request_or_atomic_quote_fails_independent_revalidation() -> None:
    config, digest = contract()
    value = bundle()
    value["request"]["captured_at_utc"] = "2026-08-10T00:59:06+00:00"
    value["atomic_probability_passport"]["events"][0]["ladder_roles"]["current_yes"][
        "best_ask"
    ] = 0.09

    rows = module.observations_for_bundle(
        value,
        config,
        digest,
        activation=datetime(2026, 8, 10, 0, 58, tzinfo=timezone.utc),
    )

    assert all(row["entry_status"] == "OBSERVATION_ONLY" for row in rows)
    assert all(
        "consumer_request_revalidation_failed" in row["entry_reasons"] for row in rows
    )
    current_yes = next(row for row in rows if row["role"] == "current_yes")
    assert "atomic_role_ladder_row_mismatch" in current_yes["entry_reasons"]


def test_promotion_is_never_automatic() -> None:
    config, _ = contract()
    score = module._role_scorecard([], {}, config["acceptance"])
    assert score["promotion_evidence_status"] == "NO_EVIDENCE"
    assert score["promotion_authorized"] is False
    assert "minimum_official_closes_not_reached" in score["promotion_evidence_reasons"]
