from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from tests.test_generic_invalidated_target_reopen_v1 import group, heating, atomic as causal_atomic
from work import build_causal_transaction_orchestrator_v1 as causal
from work import build_single_owner_lifecycle_v2 as owner
from work import build_single_owner_proposal_board_v2 as proposals

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 19, 6, tzinfo=timezone.utc)


def test_proposal_boundary_keeps_pre_repair_candidate_as_baseline_only():
    causal_cfg, causal_sha = causal_contract()
    causal_state = causal.initialize_state(causal_sha, set(), reference=T0)
    at = T0 + timedelta(minutes=1)
    rows = causal_rows("g1", at, 29, 30, "generation-1")
    causal_state, _, _ = causal.process_cycle(
        rows, [heat(at, 29)], causal_atomic(rows), causal_state, causal_cfg, causal_sha,
        reference=at + timedelta(seconds=5), owner_proposal_only=True,
    )
    authority = authority_audit(
        [{"generation": "authority-clean", "maximum": 29.4}],
        at + timedelta(seconds=4),
    )
    before = proposals.build(
        causal_state, authority, reference=at + timedelta(seconds=6),
        proposal_activation_boundary_utc=at + timedelta(seconds=5),
    )
    assert before["cards"] == []

    later_at = at + timedelta(minutes=1)
    later_rows = causal_rows("g2", later_at, 30, 31, "generation-2")
    causal_state, _, _ = causal.process_cycle(
        later_rows, [heat(later_at, 30)], causal_atomic(later_rows), causal_state,
        causal_cfg, causal_sha, reference=later_at + timedelta(seconds=5),
        owner_proposal_only=True,
    )
    later_authority = authority_audit(
        [{"generation": "authority-later", "maximum": 30.4}],
        later_at + timedelta(seconds=4),
    )
    after = proposals.build(
        causal_state, later_authority, reference=later_at + timedelta(seconds=6),
        proposal_activation_boundary_utc=at + timedelta(seconds=5),
    )
    assert len(after["cards"]) == 1
    assert after["cards"][0]["selection"]["capture_generation_id"] == "generation-2"


def causal_contract():
    return causal.load_contract(ROOT / "config/causal_transaction_orchestrator_v1.json")


def owner_contract():
    return owner.load_contract(ROOT / "config/single_owner_lifecycle_v2.json")


def causal_rows(request: str, at: datetime, current: int, target: int, generation: str):
    rows = group(request, at, station="WSSS", current=current, target=target)
    for row in rows:
        row["capture_generation_id"] = generation
    return rows


def heat(at: datetime, current: int):
    row = heating("WSSS", at, current=current)["latest_assessments"]["WSSS|2026-08-18"]
    row["local_date"] = "2026-08-18"
    row["computed_at_utc"] = (at + timedelta(seconds=3)).isoformat()
    return row


def authority_audit(rows, generated_at):
    values = []
    for row in rows:
        values.append({
            "station": "WSSS", "local_date": "2026-08-18", "event_slug": "event",
            "capture_generation_id": row["generation"], "verdict": "GREEN",
            "new_positive_paper_entry_allowed": True,
            "source_authority": {
                "authorized_max_c": row["maximum"], "basis": "settlement_station_test_receipt",
                "source_conflict": False, "potential_stale_source_conflict": False,
            },
        })
    return {
        "schema_version": "weather_source_authority_audit_v1", "generated_at_utc": generated_at.isoformat(),
        "capture_generation_id": rows[-1]["generation"], "rows": values,
        "safety": {key: value for key, value in owner.SAFETY.items() if key != "monetary_permission"},
    }


def market_quote(token: str, at: datetime, *, bid=.10, size=100):
    return {
        "token_id": token, "side": "YES", "captured_at_utc": at.isoformat(),
        "capture_generation_id": f"exit-{at.timestamp()}", "book_hash": f"exit-book-{at.timestamp()}",
        "best_bid": bid, "best_ask": bid+.01, "bids_top": [{"price": bid, "size": size}],
        "asks_top": [{"price": bid+.01, "size": size}], "order_min_size": 5,
    }


def atomic(*quotes):
    return {"events": [{"market_ladder": list(quotes)}]}


def owner_entry_quote(card):
    entry = next(iter(card["execution_policies"].values()))["entry"]
    ask = float(entry["asks_top"][0]["price"])
    captured = datetime.fromisoformat(card["selection"]["selected_at_utc"]) + timedelta(milliseconds=500)
    return {
        "token_id": card["token_id"], "side": card["side"],
        "captured_at_utc": captured.isoformat(),
        "capture_generation_id": f"owner-{captured.timestamp()}", "book_hash": f"owner-book-{captured.timestamp()}",
        "best_bid": max(0.001, ask-.01), "best_ask": ask,
        "bids_top": [{"price": max(0.001, ask-.01), "size": 100}],
        "asks_top": list(entry["asks_top"]), "order_min_size": entry.get("order_min_size") or 5,
    }


def reached_report(at: datetime, *, probability=.70, reasons=None, ask=.30):
    return {
        "schema_version": proposals.REACHED_SOURCE_SCHEMA,
        "generated_at_utc": (at + timedelta(seconds=5)).isoformat(),
        "capture_generation_id": "reached-generation",
        "observations": [{
            "family": "REACHED_BUCKET_RECEIVER", "status": "PROVEN" if not reasons else "NO_EVIDENCE",
            "reasons": list(reasons or []), "station": "WSSS", "local_date": "2026-08-18",
            "event_slug": "event", "capture_generation_id": "reached-generation",
            "captured_at_utc": at.isoformat(), "observation_id": "reached-observation-30",
            "candidate": {
                "bucket_label": "30C", "bucket_interval_c": {"low": 29.5, "high": 30.5},
                "weather_probability": probability, "side": "YES",
            },
            "execution_receipt": {
                "token_id": "token30", "side": "YES", "quote_captured_at_utc": at.isoformat(),
                "book_hash": "reached-book", "order_min_size": 5,
                "asks_top": [{"price": ask, "size": 100}], "bids_top": [{"price": ask-.01, "size": 100}],
            },
        }],
        "safety": dict(owner.SAFETY),
    }


def test_reached_receiver_reaches_owner_and_adapts_one_dollar_to_five_shares():
    causal_cfg, causal_sha = causal_contract(); owner_cfg, owner_sha = owner_contract()
    causal_state = causal.initialize_state(causal_sha, set(), reference=T0)
    empty = {"schema_version": proposals.SCHEMA, "cards": [], "safety": dict(owner.SAFETY)}
    owner_state = owner.initialize_state(owner_sha, empty, reference=T0)
    at = T0 + timedelta(minutes=1)
    audit = authority_audit(
        [{"generation": "authority-generation", "maximum": 30.1}],
        at + timedelta(seconds=4),
    )
    board = proposals.build(
        causal_state, audit, reference=at + timedelta(seconds=6),
        reached_report=reached_report(at, probability=.70, ask=.30),
        reached_activation_boundary_utc=T0.isoformat(),
    )
    assert len(board["cards"]) == 1
    card = board["cards"][0]
    assert card["selection"]["proposal_class"] == "REACHED_EXACT"
    quote = owner_entry_quote(card)
    owner_state, events = owner.process_cycle(
        board, atomic(quote), {}, owner_state, owner_cfg, owner_sha,
        reference=datetime.fromisoformat(quote["captured_at_utc"]) + timedelta(milliseconds=100),
    )
    position = owner_state["positions"]["WSSS|2026-08-18"]
    assert position["entry_shares"] == 5
    assert position["entry_total_cost_usd"] > 1
    assert events[0]["event"] == "POSITION_OPENED"


def test_reached_receiver_accepts_only_fixed_one_dollar_minimum_as_execution_only_blocker():
    _, causal_sha = causal_contract()
    causal_state = causal.initialize_state(causal_sha, set(), reference=T0)
    at = T0 + timedelta(minutes=1)
    audit = authority_audit(
        [{"generation": "authority-generation", "maximum": 30.1}],
        at + timedelta(seconds=4),
    )
    allowed = proposals.build(
        causal_state, audit, reference=at + timedelta(seconds=6),
        reached_report=reached_report(at, reasons=["fixed_one_dollar_order_minimum_not_met"]),
        reached_activation_boundary_utc=T0.isoformat(),
    )
    blocked = proposals.build(
        causal_state, audit, reference=at + timedelta(seconds=6),
        reached_report=reached_report(at, reasons=["timing_snapshot_stale"]),
        reached_activation_boundary_utc=T0.isoformat(),
    )
    assert len(allowed["cards"]) == 1
    assert blocked["cards"] == []


def test_reached_receiver_does_not_promote_wrong_authorized_bucket_or_missing_probability():
    _, causal_sha = causal_contract()
    causal_state = causal.initialize_state(causal_sha, set(), reference=T0)
    at = T0 + timedelta(minutes=1)
    wrong = authority_audit(
        [{"generation": "authority-generation", "maximum": 29.1}],
        at + timedelta(seconds=4),
    )
    assert proposals.build(
        causal_state, wrong, reference=at + timedelta(seconds=6),
        reached_report=reached_report(at),
        reached_activation_boundary_utc=T0.isoformat(),
    )["cards"] == []
    clean = authority_audit(
        [{"generation": "authority-generation", "maximum": 30.1}],
        at + timedelta(seconds=4),
    )
    assert proposals.build(
        causal_state, clean, reference=at + timedelta(seconds=6),
        reached_report=reached_report(at, probability=None),
        reached_activation_boundary_utc=T0.isoformat(),
    )["cards"] == []


def test_reached_receiver_has_separate_no_backfill_boundary():
    _, causal_sha = causal_contract()
    causal_state = causal.initialize_state(causal_sha, set(), reference=T0)
    at = T0 + timedelta(minutes=1)
    audit = authority_audit(
        [{"generation": "authority-generation", "maximum": 30.1}],
        at + timedelta(seconds=4),
    )
    board = proposals.build(
        causal_state, audit, reference=at + timedelta(seconds=6),
        reached_report=reached_report(at),
        reached_activation_boundary_utc=at.isoformat(),
    )
    assert board["cards"] == []
    assert board["reached_activation_boundary_utc"] == at.isoformat()


def test_p1_canary_one_causal_orchestrator_to_one_owner():
    causal_cfg, causal_sha = causal_contract(); owner_cfg, owner_sha = owner_contract()
    causal_state = causal.initialize_state(causal_sha, set(), reference=T0)
    owner_state = owner.initialize_state(owner_sha, {"schema_version": proposals.SCHEMA, "cards": [], "safety": dict(owner.SAFETY)}, reference=T0)
    at = T0 + timedelta(minutes=1); rows = causal_rows("g1", at, 29, 30, "generation-1")
    causal_state, _, _ = causal.process_cycle(rows, [heat(at, 29)], causal_atomic(rows), causal_state,
                                              causal_cfg, causal_sha, reference=at+timedelta(seconds=5),
                                              owner_proposal_only=True)
    audit = authority_audit([{"generation": "generation-1", "maximum": 29.4}], at+timedelta(seconds=4, milliseconds=500))
    board = proposals.build(causal_state, audit, reference=at+timedelta(seconds=6))
    assert len(board["cards"]) == 1
    owner_state, events = owner.process_cycle(board, atomic(owner_entry_quote(board["cards"][0])), {}, owner_state, owner_cfg, owner_sha,
                                              reference=at+timedelta(seconds=6))
    assert list(owner_state["positions"]) == ["WSSS|2026-08-18"]
    assert owner_state["positions"]["WSSS|2026-08-18"]["token_id"] == "token30"
    assert events[0]["event"] == "POSITION_OPENED"


def test_p1_canary_real_producers_with_distinct_post_proposal_generations_reach_owner():
    causal_cfg, causal_sha = causal_contract(); owner_cfg, owner_sha = owner_contract()
    causal_state = causal.initialize_state(causal_sha, set(), reference=T0)
    owner_state = owner.initialize_state(owner_sha, {"schema_version": proposals.SCHEMA, "cards": [], "safety": dict(owner.SAFETY)}, reference=T0)
    at = T0 + timedelta(minutes=1); rows = causal_rows("g1", at, 29, 30, "generation-1")
    causal_state, _, _ = causal.process_cycle(
        rows, [heat(at, 29)], causal_atomic(rows), causal_state, causal_cfg, causal_sha,
        reference=at+timedelta(seconds=5), owner_proposal_only=True)
    independent_authority_generation = authority_audit(
        [{"generation": "generation-other", "maximum": 29.4}], at+timedelta(seconds=4, milliseconds=500))
    board = proposals.build(causal_state, independent_authority_generation, reference=at+timedelta(seconds=6))
    assert len(board["cards"]) == 1
    policy = next(iter(board["cards"][0]["execution_policies"].values()))
    assert policy["status"] == proposals.OWNER_READY_STATUS
    assert board["cards"][0]["selection"]["capture_generation_id"] == "generation-1"
    assert board["cards"][0]["selection"]["source_authority_receipt"]["capture_generation_id"] == "generation-other"
    owner_state, events = owner.process_cycle(board, atomic(owner_entry_quote(board["cards"][0])), {}, owner_state, owner_cfg, owner_sha,
                                              reference=at+timedelta(seconds=6))
    assert list(owner_state["positions"]) == ["WSSS|2026-08-18"]
    assert events[0]["event"] == "POSITION_OPENED"


def test_p1_canary_authority_captured_before_weather_observation_cannot_release_owner():
    causal_cfg, causal_sha = causal_contract(); owner_cfg, owner_sha = owner_contract()
    causal_state = causal.initialize_state(causal_sha, set(), reference=T0)
    owner_state = owner.initialize_state(owner_sha, {"schema_version": proposals.SCHEMA, "cards": [], "safety": dict(owner.SAFETY)}, reference=T0)
    at = T0 + timedelta(minutes=1); rows = causal_rows("g1", at, 29, 30, "proposal-generation")
    causal_state, _, _ = causal.process_cycle(
        rows, [heat(at, 29)], causal_atomic(rows), causal_state, causal_cfg, causal_sha,
        reference=at+timedelta(seconds=5), owner_proposal_only=True)
    pre_observation = authority_audit(
        [{"generation": "authority-generation", "maximum": 29.4}], at-timedelta(seconds=1))
    board = proposals.build(causal_state, pre_observation, reference=at+timedelta(seconds=6))
    assert next(iter(board["cards"][0]["execution_policies"].values()))["status"] == proposals.WAITING_AUTHORITY_STATUS
    owner_state, events = owner.process_cycle(board, atomic(), {}, owner_state, owner_cfg, owner_sha,
                                              reference=at+timedelta(seconds=6))
    assert not owner_state["receipts"] and not owner_state["positions"] and events == []


def test_p1_canary_waits_past_non_clean_receipt_and_uses_first_clean_authority():
    causal_cfg, causal_sha = causal_contract()
    causal_state = causal.initialize_state(causal_sha, set(), reference=T0)
    at = T0 + timedelta(minutes=1); rows = causal_rows("g1", at, 29, 30, "proposal-generation")
    causal_state, _, _ = causal.process_cycle(
        rows, [heat(at, 29)], causal_atomic(rows), causal_state, causal_cfg, causal_sha,
        reference=at+timedelta(seconds=5), owner_proposal_only=True)
    blocked = authority_audit(
        [{"generation": "authority-blocked", "maximum": 29.4}], at+timedelta(seconds=3))
    blocked["rows"][0]["verdict"] = "NO_EVIDENCE"
    blocked["rows"][0]["new_positive_paper_entry_allowed"] = False
    clean = authority_audit(
        [{"generation": "authority-clean", "maximum": 29.4}], at+timedelta(seconds=4))
    clean["authority_receipt_replay"] = {
        "schema_version": "weather_source_authority_receipt_replay_v1",
        "generations": [{
            "capture_generation_id": "authority-blocked",
            "generated_at_utc": blocked["generated_at_utc"],
            "rows": blocked["rows"],
        }],
    }
    board = proposals.build(causal_state, clean, reference=at+timedelta(seconds=6))
    card = board["cards"][0]
    assert next(iter(card["execution_policies"].values()))["status"] == proposals.OWNER_READY_STATUS
    assert card["selection"]["source_authority_receipt"]["capture_generation_id"] == "authority-clean"


def test_p1_canary_historical_exact_generation_receipt_reaches_owner():
    causal_cfg, causal_sha = causal_contract(); owner_cfg, owner_sha = owner_contract()
    causal_state = causal.initialize_state(causal_sha, set(), reference=T0)
    owner_state = owner.initialize_state(owner_sha, {"schema_version": proposals.SCHEMA, "cards": [], "safety": dict(owner.SAFETY)}, reference=T0)
    at = T0 + timedelta(minutes=1); rows = causal_rows("g1", at, 29, 30, "generation-1")
    causal_state, _, _ = causal.process_cycle(
        rows, [heat(at, 29)], causal_atomic(rows), causal_state, causal_cfg, causal_sha,
        reference=at+timedelta(seconds=5), owner_proposal_only=True)
    exact = authority_audit(
        [{"generation": "generation-1", "maximum": 29.4}], at+timedelta(seconds=4, milliseconds=500))
    latest = authority_audit(
        [{"generation": "generation-new", "maximum": 29.4}], at+timedelta(seconds=5, milliseconds=500))
    latest["authority_receipt_replay"] = {
        "schema_version": "weather_source_authority_receipt_replay_v1",
        "generations": [{
            "capture_generation_id": "generation-1",
            "generated_at_utc": exact["generated_at_utc"],
            "rows": exact["rows"],
        }],
    }
    board = proposals.build(causal_state, latest, reference=at+timedelta(seconds=6))
    policy = next(iter(board["cards"][0]["execution_policies"].values()))
    assert policy["status"] == proposals.OWNER_READY_STATUS
    assert board["cards"][0]["selection"]["source_received_at_utc"] == exact["generated_at_utc"]
    owner_state, events = owner.process_cycle(
        board, atomic(owner_entry_quote(board["cards"][0])), {}, owner_state, owner_cfg, owner_sha,
        reference=at+timedelta(seconds=6))
    assert len(owner_state["positions"]) == 1 and events[0]["event"] == "POSITION_OPENED"


def test_p1_canary_missing_authority_expires_without_owner_receipt():
    causal_cfg, causal_sha = causal_contract(); owner_cfg, owner_sha = owner_contract()
    causal_state = causal.initialize_state(causal_sha, set(), reference=T0)
    owner_state = owner.initialize_state(owner_sha, {"schema_version": proposals.SCHEMA, "cards": [], "safety": dict(owner.SAFETY)}, reference=T0)
    at = T0 + timedelta(minutes=1); rows = causal_rows("g1", at, 29, 30, "generation-1")
    causal_state, _, _ = causal.process_cycle(
        rows, [heat(at, 29)], causal_atomic(rows), causal_state, causal_cfg, causal_sha,
        reference=at+timedelta(seconds=5), owner_proposal_only=True)
    wrong = authority_audit(
        [{"generation": "generation-other", "maximum": 29.4}], at+timedelta(seconds=6))
    wrong["rows"][0]["event_slug"] = "different-event"
    board = proposals.build(causal_state, wrong, reference=at+timedelta(minutes=12))
    policy = next(iter(board["cards"][0]["execution_policies"].values()))
    assert policy["status"] == proposals.EXPIRED_AUTHORITY_STATUS
    owner_state, events = owner.process_cycle(board, atomic(), {}, owner_state, owner_cfg, owner_sha,
                                              reference=at+timedelta(minutes=12))
    assert not owner_state["receipts"] and not owner_state["positions"] and events == []


def test_p1_canary_two_full_exit_then_causal_replacement():
    causal_cfg, causal_sha = causal_contract(); owner_cfg, owner_sha = owner_contract()
    causal_state = causal.initialize_state(causal_sha, set(), reference=T0)
    empty = {"schema_version": proposals.SCHEMA, "cards": [], "safety": dict(owner.SAFETY)}
    owner_state = owner.initialize_state(owner_sha, empty, reference=T0)
    first_at = T0 + timedelta(minutes=1); first = causal_rows("g1", first_at, 29, 30, "generation-1")
    causal_state, _, _ = causal.process_cycle(first, [heat(first_at, 29)], causal_atomic(first), causal_state,
                                              causal_cfg, causal_sha, reference=first_at+timedelta(seconds=5),
                                              owner_proposal_only=True)
    audit1 = authority_audit([{"generation": "generation-1", "maximum": 29.4}], first_at+timedelta(seconds=4, milliseconds=500))
    board1 = proposals.build(causal_state, audit1, reference=first_at+timedelta(seconds=6))
    owner_state, _ = owner.process_cycle(board1, atomic(owner_entry_quote(board1["cards"][0])), {}, owner_state, owner_cfg, owner_sha,
                                         reference=first_at+timedelta(seconds=6))

    second_at = T0 + timedelta(minutes=11); second = causal_rows("g2", second_at, 30, 31, "generation-2")
    causal_state, _, _ = causal.process_cycle(second, [heat(second_at, 30)], causal_atomic(second), causal_state,
                                              causal_cfg, causal_sha, reference=second_at+timedelta(seconds=5),
                                              owner_proposal_only=True)
    audit2 = authority_audit([
        {"generation": "generation-1", "maximum": 29.4},
        {"generation": "generation-2", "maximum": 30.4},
    ], second_at+timedelta(seconds=4, milliseconds=500))
    board2 = proposals.build(causal_state, audit2, reference=second_at+timedelta(seconds=6))
    old_exit = market_quote("token30", second_at+timedelta(seconds=5, milliseconds=500), bid=.10)
    new_card = next(card for card in board2["cards"] if card["token_id"] == "token31")
    owner_state, events = owner.process_cycle(board2, atomic(old_exit, owner_entry_quote(new_card)), {}, owner_state, owner_cfg, owner_sha,
                                              reference=second_at+timedelta(seconds=6))
    position = owner_state["positions"]["WSSS|2026-08-18"]
    assert position["token_id"] == "token31" and len(position["upgrade_history"]) == 1
    assert [row["event"] for row in owner_state["capital_ledger"]][-2:] == [
        "CAPITAL_CLOSED_FOR_REPLACEMENT", "CAPITAL_OPENED_AFTER_REPLACEMENT"]
    assert events[-1]["event"] == "POSITION_REPLACED"
