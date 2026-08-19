from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from work import build_single_owner_lifecycle_v2 as mod

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 19, 6, tzinfo=timezone.utc)


def contract():
    return mod.load_contract(ROOT / "config/single_owner_lifecycle_v2.json")


def authority(maximum=32, *, station="WSSS", local_date="2026-08-19", event_slug="event-a",
              role="SETTLEMENT", unit="C"):
    return {
        "audit_verdict": "GREEN", "source_role": role, "source_conflict": False,
        "potential_stale_source_conflict": False, "station": station,
        "local_date": local_date, "event_slug": event_slug, "unit": unit, "authorized_max_c": maximum,
        "new_positive_paper_entry_allowed": True,
    }


def card(token="t32", bucket=32, *, at=None, observed=None, strategy="causal_transaction_orchestrator_v1",
         contract_version="causal_transaction_orchestrator_opportunity_v1", proposal_class="REACHED_EXACT",
         probability=.75, edge=.10, auth=None, slug="event-a", policy="ADAPTIVE", side="YES", price=.20):
    at = at or T0 + timedelta(minutes=1)
    observed = observed or at - timedelta(seconds=30)
    generation = f"g-{token}-{at.timestamp()}"; book_hash = f"book-{token}-{at.timestamp()}"
    return {
        "lifecycle_id": f"life-{strategy}-{token}-{at.timestamp()}-{policy}",
        "strategy_id": strategy, "source_contract_version": contract_version,
        "source_activation_boundary_utc": T0.isoformat(), "station": "WSSS",
        "local_date": "2026-08-19", "event_slug": slug, "token_id": token, "side": side,
        "target_bucket_label": str(bucket), "target_bucket_interval_c": {"low": bucket-.5, "high": bucket+.5},
        "selection": {
            "proposal_class": proposal_class, "weather_observed_at_utc": observed.isoformat(),
            "source_received_at_utc": (observed + timedelta(seconds=15)).isoformat(),
            "source_proposed_at_utc": (observed + timedelta(seconds=10)).isoformat(),
            "selected_at_utc": (observed + timedelta(seconds=20)).isoformat(),
            "causal_state_id": f"state-{token}-{observed.timestamp()}", "formula_version": "frozen-v1",
            "probability": probability, "after_cost_edge": edge, "weather_selected_before_sizing": True,
            "capture_generation_id": generation, "source_authority_receipt": auth or authority(bucket, event_slug=slug),
        },
        "execution_policies": {policy: {"status": "OWNER_PROPOSAL_READY", "entry": {
            "at_utc": None, "quote_captured_at_utc": (observed + timedelta(seconds=5)).isoformat(),
            "capture_generation_id": generation, "book_hash": book_hash,
            "asks_top": [{"price": price, "size": 100}], "average_price": price,
            "shares": 5, "order_min_size": 5, "fee_usd": .05, "total_cost_usd": 1.05,
        }}}, "safety": dict(mod.SAFETY),
    }


def quote_for(row, *, bid=.19, at=None, size=100, exact_entry=False):
    entry = next(iter(row["execution_policies"].values()))["entry"]
    selected = datetime.fromisoformat(row["selection"]["selected_at_utc"])
    captured = selected + timedelta(seconds=1) if exact_entry else (at or T0 + timedelta(minutes=2))
    return {
        "token_id": row["token_id"], "side": row["side"], "captured_at_utc": captured.isoformat(),
        "capture_generation_id": f"owner-{captured.timestamp()}",
        "book_hash": f"owner-book-{captured.timestamp()}",
        "best_bid": bid, "best_ask": bid+.01, "bids_top": [{"price": bid, "size": size}],
        "asks_top": [{"price": bid+.01, "size": size}], "order_min_size": 5,
    }


def atomic(*quotes):
    return {"events": [{"market_ladder": list(quotes)}]}


def source(*cards):
    value = {"schema_version": "single_owner_proposal_board_v2", "cards": list(cards), "safety": dict(mod.SAFETY)}
    for row in value["cards"]:
        auth = row["selection"]["source_authority_receipt"]
        auth.setdefault("capture_generation_id", f"authority-{row['selection']['capture_generation_id']}")
    return value


def initialized(board=None):
    cfg, sha = contract()
    return cfg, sha, mod.initialize_state(sha, board or source(), reference=T0)


def open_one(row=None):
    cfg, sha, state = initialized(); row = row or card()
    selected = datetime.fromisoformat(row["selection"]["selected_at_utc"])
    reference = max(T0 + timedelta(minutes=2), selected + timedelta(seconds=10))
    state, _ = mod.process_cycle(source(row), atomic(quote_for(row, exact_entry=True)), {}, state, cfg, sha,
                                 reference=reference)
    return cfg, sha, state, row


def closeout(maximum=32, *, collected=None):
    return {"passports": {"WSSS|2026-08-19": {
        "status": "PROVEN", "source_finalized": True, "station_aligned": True, "date_aligned": True,
        "station": "WSSS", "market_date": "2026-08-19", "official_daily_max_c": maximum,
        "collected_at_utc": (collected or T0 + timedelta(minutes=10)).isoformat(), "passport_sha256": "official",
    }}}


def reason(state):
    return next(iter(state["receipts"].values()))["reason"]


def test_same_station_date_different_slugs_have_one_owner_and_one_selected_alternative():
    cfg, sha, state = initialized(); a = card(token="t32", slug="a", edge=.05); b = card(token="t33", bucket=33, slug="b", edge=.20)
    state, _ = mod.process_cycle(source(a, b), atomic(quote_for(a, bid=.29, exact_entry=True), quote_for(b, bid=.09, exact_entry=True)), {}, state, cfg, sha,
                                 reference=T0 + timedelta(minutes=2))
    assert list(state["positions"]) == ["WSSS|2026-08-19"]
    assert state["positions"]["WSSS|2026-08-19"]["token_id"] == "t33"
    assert sorted(r["decision"] for r in state["receipts"].values()) == ["ACCEPTED_NEW_POSITION", "REJECTED"]


def test_foreign_source_is_persisted_and_rejected_before_position():
    cfg, sha, state = initialized(); row = card(strategy="legacy_other_source")
    state, _ = mod.process_cycle(source(row), atomic(quote_for(row, exact_entry=True)), {}, state, cfg, sha,
                                 reference=T0 + timedelta(minutes=2))
    assert not state["positions"] and reason(state) == "unregistered_new_entry_source"


def test_old_weather_observation_cannot_enter_after_new_authority_boundary():
    cfg, sha, state = initialized()
    row = card(at=T0 + timedelta(minutes=2), observed=T0 - timedelta(seconds=1))
    state, _ = mod.process_cycle(
        source(row), atomic(quote_for(row, exact_entry=True)), {}, state, cfg, sha,
        reference=T0 + timedelta(minutes=3))
    assert reason(state) == "proposal_weather_observation_not_after_owner_boundary"
    assert not state["positions"]


def test_missing_probability_is_rejected_before_owner_sizing():
    cfg, sha, state = initialized(); row = card(); row["selection"]["probability"] = None
    state, _ = mod.process_cycle(source(row), atomic(quote_for(row, exact_entry=True)), {}, state, cfg, sha,
                                 reference=T0 + timedelta(minutes=2))
    assert not state["positions"] and reason(state) == "probability_missing"


def test_source_edge_is_ignored_and_owner_recomputes_it_from_fresh_book():
    cfg, sha, state = initialized(); row = card(edge=-99)
    state, _ = mod.process_cycle(source(row), atomic(quote_for(row, exact_entry=True)), {}, state, cfg, sha,
                                 reference=T0 + timedelta(minutes=2))
    receipt = next(iter(state["receipts"].values()))
    assert receipt["decision"] == "ACCEPTED_NEW_POSITION"
    assert receipt["after_cost_edge"] > 0


def test_owner_waits_for_post_authority_quote_then_fills_same_proposal_once():
    cfg, sha, state = initialized(); row = card()
    state, events = mod.process_cycle(source(row), atomic(), {}, state, cfg, sha,
                                      reference=T0 + timedelta(minutes=2))
    waiting = next(iter(state["receipts"].values()))
    assert waiting["decision"] == "WAITING_OWNER_ENTRY"
    assert waiting["reason"] == "owner_entry_book_missing"
    assert not state["positions"] and events == []

    state, events = mod.process_cycle(source(row), atomic(quote_for(row, exact_entry=True)), {}, state, cfg, sha,
                                      reference=T0 + timedelta(minutes=2, seconds=1))
    receipt = next(iter(state["receipts"].values()))
    assert receipt["decision"] == "ACCEPTED_NEW_POSITION"
    assert state["cumulative_diagnostics"]["proposals_seen"] == 1
    assert events[0]["event"] == "POSITION_OPENED"


def test_pre_authority_quote_waits_and_never_becomes_a_fill():
    cfg, sha, state = initialized(); row = card()
    proposal_entry = next(iter(row["execution_policies"].values()))["entry"]
    early = quote_for(row, at=datetime.fromisoformat(proposal_entry["quote_captured_at_utc"]))
    state, _ = mod.process_cycle(source(row), atomic(early), {}, state, cfg, sha,
                                 reference=T0 + timedelta(minutes=2))
    receipt = next(iter(state["receipts"].values()))
    assert receipt["decision"] == "WAITING_OWNER_ENTRY"
    assert receipt["reason"] == "owner_entry_not_after_proposal_ready"
    assert not state["positions"]


def test_operational_authority_is_rejected():
    cfg, sha, state = initialized(); row = card(auth=authority(role="OPERATIONAL"))
    state, _ = mod.process_cycle(source(row), atomic(quote_for(row, exact_entry=True)), {}, state, cfg, sha,
                                 reference=T0 + timedelta(minutes=2))
    assert reason(state) == "operational_source_cannot_settle"


def test_no_side_cannot_hide_inside_enabled_causal_class():
    cfg, sha, state = initialized(); row = card(side="NO")
    state, _ = mod.process_cycle(source(row), atomic(quote_for(row, exact_entry=True)), {}, state, cfg, sha,
                                 reference=T0 + timedelta(minutes=2))
    assert reason(state) == "market_side_not_enabled" and not state["positions"]


@pytest.mark.parametrize(("auth","expected"), [
    (authority(station="BAD"), "settlement_station_or_date_mismatch"),
    (authority(local_date="2026-08-18"), "settlement_station_or_date_mismatch"),
    (authority(unit="F"), "settlement_unit_mismatch"),
])
def test_authority_identity_conflicts_are_exact(auth, expected):
    cfg, sha, state = initialized(); row = card(auth=auth)
    state, _ = mod.process_cycle(source(row), atomic(quote_for(row, exact_entry=True)), {}, state, cfg, sha,
                                 reference=T0 + timedelta(minutes=2))
    assert reason(state) == expected


def test_generation_or_book_mismatch_rejected():
    cfg, sha, state = initialized(); row = card()
    next(iter(row["execution_policies"].values()))["entry"]["capture_generation_id"] = "wrong"
    state, _ = mod.process_cycle(source(row), atomic(), {}, state, cfg, sha, reference=T0 + timedelta(minutes=2))
    assert reason(state) == "generation_aligned_proposal_book_missing"


def test_repeated_receipt_is_idempotent_and_alternative_policies_do_not_add_risk():
    row = card(); second = deepcopy(row); second["execution_policies"]["LIMIT"] = deepcopy(next(iter(row["execution_policies"].values())))
    cfg, sha, state = initialized()
    state, _ = mod.process_cycle(source(second), atomic(quote_for(row, exact_entry=True)), {}, state, cfg, sha,
                                 reference=T0 + timedelta(minutes=2))
    before = deepcopy({key: state[key] for key in ("receipts", "positions", "capital_ledger", "economic_history", "cumulative_diagnostics")})
    state, events = mod.process_cycle(source(second), atomic(quote_for(row, exact_entry=True)), {}, state, cfg, sha,
                                      reference=T0 + timedelta(minutes=3))
    after = {key: state[key] for key in before}
    assert len(state["positions"]) == 1 and after == before and events == []


def test_older_receipt_arriving_late_cannot_replace_newer_position():
    newer = card(token="t33", bucket=33, at=T0+timedelta(minutes=3), observed=T0+timedelta(minutes=2))
    cfg, sha, state, _ = open_one(newer)
    older = card(token="t32", bucket=32, at=T0+timedelta(minutes=3), observed=T0+timedelta(minutes=1, seconds=50))
    state, _ = mod.process_cycle(source(newer, older), atomic(quote_for(older, exact_entry=True), quote_for(newer, at=T0+timedelta(minutes=4))),
                                 {}, state, cfg, sha, reference=T0+timedelta(minutes=3, seconds=10))
    assert state["positions"]["WSSS|2026-08-19"]["token_id"] == "t33"
    assert [r for r in state["receipts"].values() if r["receipt_id"] != state["positions"]["WSSS|2026-08-19"]["active_receipt_id"]][0]["reason"] == "replacement_receipt_not_causally_later"


def test_replacement_needs_fresh_full_bid_and_never_creates_double_exposure():
    cfg, sha, state, first = open_one(); second = card(token="t33", bucket=33, at=T0+timedelta(minutes=3), observed=T0+timedelta(minutes=2, seconds=30))
    stale = quote_for(first, at=T0+timedelta(minutes=1))
    state, _ = mod.process_cycle(source(first, second), atomic(stale, quote_for(second, exact_entry=True)), {}, state, cfg, sha,
                                 reference=T0+timedelta(minutes=4))
    assert state["positions"]["WSSS|2026-08-19"]["token_id"] == "t32"
    assert state["cumulative_diagnostics"]["correct_candidate_blocked_by_owner"] == 1
    third = card(token="t34", bucket=34, at=T0+timedelta(minutes=5), observed=T0+timedelta(minutes=4, seconds=30))
    shallow = quote_for(first, at=T0+timedelta(minutes=5), size=1)
    state, _ = mod.process_cycle(source(first, second, third), atomic(shallow, quote_for(third, exact_entry=True)), {}, state, cfg, sha,
                                 reference=T0+timedelta(minutes=5, seconds=10))
    assert len(state["positions"]) == 1 and state["positions"]["WSSS|2026-08-19"]["token_id"] == "t32"


def test_full_fresh_replacement_closes_before_open_and_preserves_tp():
    cfg, sha, state, first = open_one()
    tp = quote_for(first, bid=.50, at=T0+timedelta(minutes=2, seconds=30))
    state, _ = mod.process_cycle(source(first), atomic(tp), {}, state, cfg, sha, reference=T0+timedelta(minutes=2, seconds=40))
    prior_tp = state["positions"]["WSSS|2026-08-19"]["realized_paper_tp_usd"]
    second = card(token="t33", bucket=33, at=T0+timedelta(minutes=3), observed=T0+timedelta(minutes=2, seconds=35))
    old_exit = quote_for(first, bid=.20, at=T0+timedelta(minutes=3))
    state, _ = mod.process_cycle(source(first, second), atomic(old_exit, quote_for(second, exact_entry=True)), {}, state, cfg, sha,
                                 reference=T0+timedelta(minutes=3, seconds=10))
    position = state["positions"]["WSSS|2026-08-19"]
    assert position["token_id"] == "t33" and position["realized_paper_tp_usd"] == pytest.approx(prior_tp)
    assert [x["event"] for x in state["capital_ledger"] if "REPLACEMENT" in x["event"]] == [
        "CAPITAL_CLOSED_FOR_REPLACEMENT", "CAPITAL_OPENED_AFTER_REPLACEMENT"]


def test_tp_book_replay_does_not_decrement_twice():
    cfg, sha, state, row = open_one(); q = quote_for(row, bid=.50, at=T0+timedelta(minutes=3))
    state, _ = mod.process_cycle(source(row), atomic(q), {}, state, cfg, sha, reference=T0+timedelta(minutes=3, seconds=1))
    before = deepcopy(state["positions"])
    state, events = mod.process_cycle(source(row), atomic(q), {}, state, cfg, sha, reference=T0+timedelta(minutes=3, seconds=2))
    assert state["positions"] == before and events == []


@pytest.mark.parametrize("with_tp", [False, True])
def test_official_closes_every_remaining_share_without_recounting_tp(with_tp):
    cfg, sha, state, row = open_one()
    if with_tp:
        q = quote_for(row, bid=.50, at=T0+timedelta(minutes=3))
        state, _ = mod.process_cycle(source(row), atomic(q), {}, state, cfg, sha, reference=T0+timedelta(minutes=3, seconds=1))
    tp_before = state["positions"]["WSSS|2026-08-19"]["realized_paper_tp_usd"]
    state, _ = mod.process_cycle(source(row), atomic(), closeout(), state, cfg, sha, reference=T0+timedelta(minutes=11))
    position = state["positions"]["WSSS|2026-08-19"]
    assert position["remaining_shares"] == 0 and position["status"] == "CLOSED_OFFICIAL"
    assert position["realized_paper_tp_usd"] == pytest.approx(tp_before)
    before = deepcopy({key: state[key] for key in ("receipts", "positions", "capital_ledger", "economic_history", "cumulative_diagnostics")})
    state, events = mod.process_cycle(source(row), atomic(), closeout(), state, cfg, sha, reference=T0+timedelta(minutes=12))
    assert {key: state[key] for key in before} == before and events == []


def test_officially_closed_station_day_cannot_be_reopened():
    cfg, sha, state, row = open_one()
    state, _ = mod.process_cycle(source(row), atomic(), closeout(), state, cfg, sha, reference=T0+timedelta(minutes=11))
    later = card(token="t33", bucket=33, at=T0+timedelta(minutes=12), observed=T0+timedelta(minutes=11, seconds=30))
    state, _ = mod.process_cycle(source(row, later), atomic(quote_for(later, exact_entry=True)), closeout(), state, cfg, sha,
                                 reference=T0+timedelta(minutes=13))
    rejected = [r for r in state["receipts"].values() if r.get("token_id") == "t33"][0]
    assert rejected["reason"] == "economic_event_already_closed_official"
    assert state["positions"]["WSSS|2026-08-19"]["status"] == "CLOSED_OFFICIAL"


def test_open_mark_is_executable_or_explicit_no_evidence_and_never_added():
    cfg, sha, state, row = open_one(); fresh = quote_for(row, bid=.18, at=T0+timedelta(minutes=3))
    report = mod.build_report(state, atomic(fresh), cfg, reference=T0+timedelta(minutes=3, seconds=1))
    mark = report["open_mark"]["positions"]["WSSS|2026-08-19"]
    assert mark["status"] == "EXECUTABLE" and report["open_mark"]["not_added_to_official_or_realized"] is True
    shallow = quote_for(row, bid=.18, at=T0+timedelta(minutes=3), size=1)
    report = mod.build_report(state, atomic(shallow), cfg, reference=T0+timedelta(minutes=3, seconds=1))
    assert report["open_mark"]["positions"]["WSSS|2026-08-19"] == {"status": "NO_EVIDENCE", "reason": "insufficient_bid_depth"}


def test_rejection_counts_survive_empty_cycle_and_safety_stays_off():
    cfg, sha, state = initialized(); bad = card(strategy="legacy")
    state, _ = mod.process_cycle(source(bad), atomic(quote_for(bad, exact_entry=True)), {}, state, cfg, sha,
                                 reference=T0+timedelta(minutes=2))
    totals = deepcopy(state["cumulative_diagnostics"]["rejection_counts"])
    state, _ = mod.process_cycle(source(), atomic(), {}, state, cfg, sha, reference=T0+timedelta(minutes=3))
    assert state["cumulative_diagnostics"]["rejection_counts"] == totals
    assert state["safety"] == mod.SAFETY and all(not state["safety"][key] for key in (
        "decision_influence", "monetary_permission", "orders_sent", "telegram_sent", "live_changed", "risk_changed"))
