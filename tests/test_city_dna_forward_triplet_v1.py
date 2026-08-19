from datetime import datetime, timezone

from work.build_city_dna_forward_triplet_v1 import (
    SAFETY, initialize_state, load_contract, process, report,
)


def source(cards):
    return {"schema_version": "opportunity_lifecycle_report_v1", "cards": cards}


def card(station, lifecycle, status="FILLED"):
    return {"station": station, "local_date": "2026-08-19", "event_slug": f"event-{station}",
            "lifecycle_id": lifecycle, "strategy_id": "same-upstream-contract", "token_id": f"t-{station}",
            "target_bucket_label": "31C", "execution_policies": {"market": {"status": status}}}


def dna():
    return {"schema_version": "city_dna_audit_v1", "rows": [
        {"station_icao": "LTFM", "primary_class": "EDGE", "evidence_grade": "PROVEN", "traits": ["EDGE_CANDIDATE"]},
        {"station_icao": "MPMG", "primary_class": "PROBLEM_EDGE_NOT_CONVERTED", "evidence_grade": "PROVEN", "traits": ["LIFECYCLE_PROBLEM"]},
        {"station_icao": "ZGGG", "primary_class": "NOISY", "evidence_grade": "PARTIAL", "traits": ["NOISY_REVERSAL_PRONE"]},
    ]}


def test_baseline_prevents_backfill_and_city_features_do_not_decide(tmp_path):
    contract, sha = load_contract(__import__("pathlib").Path("config/city_dna_forward_triplet_v1.json"))
    t0 = datetime(2026, 8, 18, 21, tzinfo=timezone.utc)
    state = initialize_state(sha, source([card("LTFM", "old")]), contract, now=t0)
    owner = {"schema_version": "unified_opportunity_lifecycle_state_v2", "receipts": {}, "events": {}}
    state = process(source([card("LTFM", "old"), card("MPMG", "new")]), owner, dna(), state, contract, sha, now=t0)
    assert set(state["observations"]) == {"new"}
    assert state["observations"]["new"]["city_features_observed_only"]["primary_class"] == "PROBLEM_EDGE_NOT_CONVERTED"
    assert state["safety"] == SAFETY and SAFETY["decision_influence"] is False


def test_same_execution_and_owner_contract_is_measured_for_all_three(tmp_path):
    contract, sha = load_contract(__import__("pathlib").Path("config/city_dna_forward_triplet_v1.json"))
    t0 = datetime(2026, 8, 18, 21, tzinfo=timezone.utc)
    state = initialize_state(sha, source([]), contract, now=t0)
    all_cards = [card(s, s) for s in ("LTFM", "MPMG", "ZGGG")]
    receipts = {s: {"source_lifecycle_id": s, "decision": "ACCEPTED_NEW_POSITION"} for s in ("LTFM", "MPMG", "ZGGG")}
    owner = {"schema_version": "unified_opportunity_lifecycle_state_v2", "receipts": receipts, "events": {}}
    state = process(source(all_cards), owner, dna(), state, contract, sha, now=t0)
    view = report(state, contract, now=t0)
    assert view["summary"]["cards"] == 3
    assert all(row["filled_cards"] == 1 and row["owner_accepted_cards"] == 1 for row in view["summary"]["by_station"].values())
    assert view["profit_proven"] is False
    assert view["official_settlement"]["closed_station_days"] == 0
    assert view["realized_paper_tp"]["not_added_to_official"] is True


def test_non_triplet_city_is_ignored(tmp_path):
    contract, sha = load_contract(__import__("pathlib").Path("config/city_dna_forward_triplet_v1.json"))
    t0 = datetime(2026, 8, 18, 21, tzinfo=timezone.utc)
    state = initialize_state(sha, source([]), contract, now=t0)
    owner = {"schema_version": "unified_opportunity_lifecycle_state_v2", "receipts": {}, "events": {}}
    state = process(source([card("EFHK", "outside")]), owner, dna(), state, contract, sha, now=t0)
    assert state["observations"] == {}


def test_rejected_owner_receipt_exposes_identity_gaps_without_changing_decision():
    contract, sha = load_contract(__import__("pathlib").Path("config/city_dna_forward_triplet_v1.json"))
    t0 = datetime(2026, 8, 19, 1, tzinfo=timezone.utc)
    state = initialize_state(sha, source([]), contract, now=t0)
    owner = {"schema_version": "unified_opportunity_lifecycle_state_v2", "receipts": {
        "r": {"source_lifecycle_id": "g", "decision": "REJECTED", "entry": {}}
    }, "events": {}}
    state = process(source([card("ZGGG", "g")]), owner, dna(), state, contract, sha, now=t0)
    observed = state["observations"]["g"]
    assert observed["economic_owner_decisions"] == ["REJECTED"]
    assert observed["economic_owner_diagnostic_class"] == "EXPECTED_FAIL_CLOSED_IDENTITY_GAP"
    assert observed["economic_owner_identity_gaps_observed"] == [
        "bucket_interval_missing", "capture_generation_id_missing",
        "entry_book_hash_missing", "settlement_authority_receipt_missing",
    ]
