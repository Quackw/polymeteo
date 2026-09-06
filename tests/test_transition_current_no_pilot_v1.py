from __future__ import annotations

from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "transition_current_no_pilot_v1",
    ROOT / "work/run_transition_current_no_pilot_v1.py",
)
module = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(module)


def test_fill_including_fee_respects_budget_minimum_and_depth() -> None:
    book = {
        "fetch_status": "ok",
        "book_hash": "hash",
        "token_id": "no-current",
        "book_asset_id": "no-current",
        "order_min_size": "5",
        "asks_top": [{"price": 0.70, "size": 10}, {"price": 0.72, "size": 10}],
    }
    fill, reason = module.fill_including_fee(book, 5.0, 0.05)
    assert reason is None
    assert fill["shares"] >= 5
    assert 0 <= 5.0 - fill["total_cost_usd"] < 0.000012
    assert fill["average_ask"] >= 0.70


def test_current_no_must_be_adjacent_to_next_bucket() -> None:
    card = {
        "station": "TEST",
        "local_date": "2026-09-06",
        "event_slug": "event",
        "official_reached": 30,
        "source_request_id": "request",
        "probability_outputs": [{
            "model_role": "FULL_CONTROL",
            "exact_next": {"bucket_bounds": {"low": 30.5, "high": 31.5}},
        }],
    }
    request = {"request_id": "request", "station": "TEST", "local_date": "2026-09-06", "new_max_native": 30}
    row = {
        "side": "NO", "icao": "TEST", "local_date": "2026-09-06", "event_slug": "event",
        "token_id": "no30", "bucket_interval_market_unit": {"low": 29.5, "high": 30.5, "unit": "C"},
    }
    selected, reasons = module.current_no_row({"request": request, "ladder_latest": {"rows": [row]}}, card)
    assert selected["token_id"] == "no30"
    assert reasons == []


def test_source_first_seen_requires_identity_and_official_authority() -> None:
    request = {
        "observed_at_utc": "2026-09-06T10:00:00+00:00",
        "source_first_seen_at_utc": "2026-09-06T10:00:10+00:00",
        "source_first_seen_status": "PROVEN",
        "source_observation_id": "observation",
        "market_unit": "C",
        "source_passport": {"strict_source_identity": True, "settlement_station": "TEST"},
        "event_source_authority": {"status": "PROVEN", "station": "TEST", "local_date": "2026-09-06", "market_unit": "C", "provider": "NOAA_WRH"},
    }
    card = {"station": "TEST", "local_date": "2026-09-06", "official_provider": "NOAA_WRH", "model_recorded_at_utc": "2026-09-06T10:00:20+00:00"}
    first_seen, reasons = module.source_evidence({"request": request}, card)
    assert first_seen == datetime(2026, 9, 6, 10, 0, 10, tzinfo=timezone.utc)
    assert reasons == []


def test_initialization_excludes_all_preexisting_cards() -> None:
    contract = json.loads((ROOT / "config/transition_current_no_pilot_v1.json").read_text())
    state = module.initialize({"old": {}}, contract, "sha")
    assert state["baseline_card_ids"] == ["old"]
    assert state["seen_card_ids"] == ["old"]
    assert state["attempts"] == {}
    assert state["review_deadline_utc"] == "2026-09-13T10:10:00+00:00"


def test_card_state_integrity_is_required(tmp_path) -> None:
    path = tmp_path / "state.json"
    value = {
        "schema_version": "source_lead_causal_model_state_v1",
        "cards": {"card": {"card_id": "card"}},
    }
    value["integrity_sha256"] = module.digest(value)
    path.write_text(json.dumps(value))
    assert set(module.load_cards(path)) == {"card"}
    value["cards"]["other"] = {}
    path.write_text(json.dumps(value))
    try:
        module.load_cards(path)
    except ValueError as exc:
        assert "integrity" in str(exc)
    else:
        raise AssertionError("tampered card state was accepted")


def test_report_keeps_primary_and_sensitivity_non_additive() -> None:
    contract = json.loads((ROOT / "config/transition_current_no_pilot_v1.json").read_text())
    attempt = {
        "local_date": "2026-09-06",
        "branches": {
            "primary_60s": {"entry_status": "PAPER_ENTRY", "fill": {"total_cost_usd": 5}, "settlement_pnl_usd": 1},
            "sensitivity_300s": {"entry_status": "PAPER_ENTRY", "fill": {"total_cost_usd": 5}, "settlement_pnl_usd": 1},
        },
    }
    state = {
        "activation_boundary_utc": contract["activated_at_utc"],
        "review_deadline_utc": "2026-09-13T10:10:00+00:00",
        "pilot_frozen_at_utc": None,
        "pilot_freeze_reason": None,
        "attempts": {"a": attempt},
    }
    value = module.report(state, contract, generated=datetime(2026, 9, 6, 12, tzinfo=timezone.utc), new_attempts=1)
    assert value["primary_60s"]["net_pnl_usd"] == 1
    assert value["sensitivity_300s"]["net_pnl_usd"] == 1
    assert "Diagnostic stop" in value["interpretation"]


def test_process_card_uses_first_seen_model_then_exact_no_book(monkeypatch) -> None:
    contract = json.loads((ROOT / "config/transition_current_no_pilot_v1.json").read_text())
    card = {
        "schema_version": "source_lead_causal_model_card_v1",
        "station": "TEST", "local_date": "2026-09-06", "event_slug": "event",
        "source_request_id": "request", "official_provider": "NOAA_WRH",
        "official_reached": 30, "target": 31, "exact_token_id": "yes31",
        "model_recorded_at_utc": "2026-09-06T10:10:20+00:00",
        "probability_outputs": [{
            "model_role": "FULL_CONTROL", "model_version": "transition_pnext_full_control_v1",
            "calibrated_p_next": 0.90, "safety": {"paper_only": True},
            "exact_next": {"bucket_bounds": {"low": 30.5, "high": 31.5}},
        }],
    }
    row = {
        "side": "NO", "icao": "TEST", "local_date": "2026-09-06", "event_slug": "event",
        "token_id": "no30", "bucket_label": "30", "order_min_size": "5", "min_tick": "0.01",
        "bucket_interval_market_unit": {"low": 29.5, "high": 30.5, "unit": "C"},
        "captured_at_utc": "2026-09-06T10:10:15+00:00", "best_ask": 0.70,
    }
    request = {
        "request_id": "request", "station": "TEST", "local_date": "2026-09-06",
        "new_max_native": 30, "market_unit": "C",
        "observed_at_utc": "2026-09-06T10:10:00+00:00",
        "source_first_seen_at_utc": "2026-09-06T10:10:10+00:00",
        "source_first_seen_status": "PROVEN", "source_observation_id": "observation",
        "source_passport": {"strict_source_identity": True, "settlement_station": "TEST"},
        "event_source_authority": {"status": "PROVEN", "station": "TEST", "local_date": "2026-09-06", "market_unit": "C", "provider": "NOAA_WRH"},
    }
    bundle = {
        "schema_version": "station_max_jump_atomic_evidence_bundle_v1",
        "validation": {"status": "PROVEN"}, "request": request,
        "ladder_latest": {"rows": [row]},
    }
    monkeypatch.setattr(module, "fetch_book", lambda target: {
        "fetch_status": "ok", "book_hash": "hash", "token_id": target["token_id"],
        "book_asset_id": target["token_id"], "book_timestamp": "1788689430000",
        "received_at_utc": "2026-09-06T10:10:30+00:00", "order_min_size": "5",
        "best_ask": 0.70, "best_bid": 0.68,
        "asks_top": [{"price": 0.70, "size": 20}], "bids_top": [{"price": 0.68, "size": 20}],
    })
    attempt = module.process_card("card", card, bundle, contract)
    assert attempt["end_to_end_seconds"] == 20
    assert attempt["branches"]["primary_60s"]["entry_status"] == "PAPER_ENTRY"
    assert attempt["branches"]["sensitivity_300s"]["entry_status"] == "PAPER_ENTRY"
    assert attempt["atomic_pre_model_book"]["best_ask"] == 0.70
