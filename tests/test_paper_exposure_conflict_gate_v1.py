from datetime import datetime, timedelta, timezone

from work import build_paper_exposure_conflict_gate_v1 as mod

T0 = datetime(2026, 8, 19, tzinfo=timezone.utc)


def proposal(pid, *, side="YES", bucket="88", token="yes88", at=T0, station="KBKF"):
    return {"proposal_id": pid, "source": "test", "station": station, "local_date": "2026-08-19",
            "event_owner_id": f"{station}|2026-08-19", "token_id": token, "bucket": bucket,
            "side": side, "opened_at_utc": at.isoformat(), "status": "OPEN", "strategy": pid}


def test_baseline_preserves_earliest_owner_and_exposes_existing_opposite_conflict():
    state = mod.initialize_state("sha", [proposal("early"), proposal("late-no", side="NO", token="no88", at=T0+timedelta(minutes=1))], T0)
    assert state["owners"]["KBKF|2026-08-19"]["proposal_id"] == "early"
    assert state["decisions"]["late-no"]["decision"] == "BLOCKED_OPPOSITE_SIDE_CONFLICT"


def test_new_opposite_side_is_blocked_but_retained_as_shadow_decision():
    state = mod.initialize_state("sha", [proposal("early")], T0)
    state = mod.process(state, [proposal("early"), proposal("late-no", side="NO", token="no88", at=T0+timedelta(minutes=1))], "sha", T0+timedelta(minutes=2))
    row = state["decisions"]["late-no"]
    assert row["decision"] == "BLOCKED_OPPOSITE_SIDE_CONFLICT"
    assert row["gate_status"] == "BLOCKED_PROPOSAL"
    assert row["accounting_eligible"] is False
    assert row["position_pnl_must_not_be_computed_here"] is True
    assert row["baseline"] is False
    assert state["owners"]["KBKF|2026-08-19"]["proposal_id"] == "early"


def test_new_same_token_same_side_is_deduplicated():
    state = mod.initialize_state("sha", [proposal("early")], T0)
    state = mod.process(state, [proposal("dup", at=T0+timedelta(minutes=1))], "sha", T0+timedelta(minutes=2))
    assert state["decisions"]["dup"]["decision"] == "BLOCKED_DUPLICATE_EXPOSURE"


def test_new_bucket_requires_canonical_replacement_instead_of_parallel_position():
    state = mod.initialize_state("sha", [proposal("early")], T0)
    state = mod.process(state, [proposal("next", bucket="90", token="yes90", at=T0+timedelta(minutes=1))], "sha", T0+timedelta(minutes=2))
    assert state["decisions"]["next"]["decision"] == "BLOCKED_EVENT_ALREADY_OWNED_REPLACEMENT_REQUIRES_CANONICAL_LIFECYCLE"


def test_report_never_combines_pnl_and_keeps_safety_closed():
    state = mod.initialize_state("sha", [proposal("early")], T0)
    value = mod.report(state, T0)
    assert value["accounting"]["combined_pnl_usd"] is None
    assert value["accounting"]["blocked_proposals_excluded"] is True
    assert value["ready_for_live"] is False
    assert value["safety"] == mod.SAFETY


def test_real_source_shapes_are_normalized_and_ladder_side_comes_from_exposure_key():
    operator = {"levels": {"early": {"active_positions": {"op-1": {
        "status": "OPEN", "station": "KBKF", "market_date": "2026-08-19",
        "side": "YES", "bucket_label": "88°F", "token_id": "yes88",
        "opened_at_utc": T0.isoformat(),
    }}}}}
    ledger = {"combined_trade_groups": [{
        "status": "OPEN", "station": "KBKF", "date": "2026-08-19",
        "side": "YES_LADDER", "bucket": "88F", "trade_group_id": "ledger-1",
        "exposure_keys": ["KBKF|2026-08-19|no88|NO"],
        "entry_at_utc": (T0 + timedelta(minutes=1)).isoformat(),
    }]}
    rows, scan = mod.scan_proposals(operator, ledger)
    assert len(rows) == 2
    assert rows[1]["side"] == "NO"
    assert rows[1]["token_id"] == "no88"
    assert scan == {"open_rows_seen": 2, "normalized_proposals": 2, "skipped_open_rows": [], "coverage_status": "PROVEN"}


def test_unrecognized_open_rows_are_visible_and_make_boundary_partial():
    rows, scan = mod.scan_proposals(
        {"levels": {"x": {"active_positions": {"bad": {"status": "OPEN"}}}}},
        {"combined_trade_groups": []},
    )
    value = mod.report(mod.initialize_state("sha", rows, T0), T0, scan)
    assert value["boundary_status"] == "PARTIAL"
    assert value["input_coverage"]["skipped_open_rows"] == [{"source": "operator:x", "row_id": "bad"}]
