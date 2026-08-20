from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import gzip
import json
from pathlib import Path
import subprocess
import sys

from work import build_edge_receipt_v1 as mod
from tests.test_single_owner_lifecycle_v2 import card

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 8, 20, 7, 0, tzinfo=timezone.utc)


def contract():
    return mod.load_contract(ROOT / "config/edge_receipt_v1.json")


def proposal(*cards):
    return {"schema_version": "single_owner_proposal_board_v2", "cards": list(cards)}


def owner_for(row, decision="ACCEPTED_NEW_POSITION"):
    selection = row["selection"]
    source_entry = next(iter(row["execution_policies"].values()))["entry"]
    receipt = {
        "receipt_id": "owner-receipt", "station": row["station"], "local_date": row["local_date"],
        "event_slug": row["event_slug"], "token_id": row["token_id"], "decision": decision,
        "entry": {**source_entry, "at_utc": (T0 + timedelta(minutes=3)).isoformat()},
    }
    position = {
        "station": row["station"], "local_date": row["local_date"], "event_slug": row["event_slug"],
        "token_id": row["token_id"], "status": "OPEN", "entry_shares": 5, "remaining_shares": 5,
        "entry_total_cost_usd": 1.05, "realized_paper_tp_usd": 0,
        "tranches": {name: {"status": "OPEN"} for name in ("TP25", "TP50", "TP90")},
        "official_settlement": None, "causal_observed_at_utc": selection["weather_observed_at_utc"],
    }
    return {"receipts": {"owner-receipt": receipt}, "positions": {f"{row['station']}|{row['local_date']}": position}}


def forward_card(token="t33", bucket=33):
    row = card(token=token, bucket=bucket, at=T0 + timedelta(minutes=2), observed=T0 + timedelta(minutes=1))
    row["selection"]["source_authority_receipt"]["capture_generation_id"] = "authority-forward"
    row["proposal_evidence"] = {"crossing_assessment": {
        "status": "NEXT_BOUNDARY_CROSS_PROVEN", "observed_max_c": bucket - 1,
        "heating_verdict": "HEATING_CONTINUES", "exact_boundary_distance_c": .5,
        "current_bucket_interval_c": {"low": bucket - 1.5, "high": bucket - .5},
        "next_bucket_interval_c": {"low": bucket - .5, "high": bucket + .5},
        "reasons": [], "remaining_gain": {"status": "PROVEN", "low_c": 1, "median_c": 2,
            "high_c": 3, "source_observed_at_utc": (T0 + timedelta(seconds=30)).isoformat(),
            "computed_at_utc": (T0 + timedelta(minutes=1)).isoformat(), "phase_band": "BEFORE_P50"},
    }}
    return row


def test_forward_entry_receipt_is_complete_and_price_never_selects_bucket():
    cfg, sha = contract(); row = forward_card()
    state = mod.initialize_state(sha, proposal(), reference=T0)
    state, events = mod.process_cycle(proposal(row), owner_for(row), {"rows": []}, state, cfg, sha,
                                      reference=T0 + timedelta(minutes=4))
    receipt = next(iter(state["receipts"].values()))
    assert receipt["cohort_type"] == "FORWARD" and receipt["eligible_for_profit_proof"] is True
    assert receipt["decision"]["status"] == "ENTRY"
    assert receipt["identity"]["signal_generation_id"] == row["selection"]["capture_generation_id"]
    assert receipt["identity"]["authority_generation_id"] == "authority-forward"
    assert receipt["identity"]["book_generation_id"]
    assert receipt["selection"]["exact_next_bucket"] == "33"
    assert receipt["selection"]["price_used_for_selection"] is False
    assert receipt["causal_book"]["minimum_shares"] == 5
    assert receipt["weather"]["evidence_grade"]["previous_temperature_and_rate"] == "NO_EVIDENCE"
    assert events[0]["event"] == "ENTRY_FILLED"


def test_repeat_is_idempotent_but_owner_outcome_change_is_visible_once():
    cfg, sha = contract(); row = forward_card(); owner = owner_for(row)
    state = mod.initialize_state(sha, proposal(), reference=T0)
    state, first = mod.process_cycle(proposal(row), owner, {"rows": []}, state, cfg, sha,
                                     reference=T0 + timedelta(minutes=4))
    state, second = mod.process_cycle(proposal(row), owner, {"rows": []}, state, cfg, sha,
                                      reference=T0 + timedelta(minutes=5))
    assert len(first) == 1 and second == []
    owner["positions"]["WSSS|2026-08-19"]["tranches"]["TP25"].update({
        "status": "CLOSED_TP_DEPTH_PROVEN", "closed_at_utc": (T0 + timedelta(minutes=6)).isoformat()})
    state, third = mod.process_cycle(proposal(row), owner, {"rows": []}, state, cfg, sha,
                                     reference=T0 + timedelta(minutes=7))
    assert len(third) == 1
    state, fourth = mod.process_cycle(proposal(row), owner, {"rows": []}, state, cfg, sha,
                                      reference=T0 + timedelta(minutes=8))
    assert fourth == []


def test_every_candidate_gets_visible_status():
    cfg, sha = contract(); rows = []
    accepted = forward_card("accepted", 33); rows.append(accepted)
    waiting = forward_card("waiting", 34); rows.append(waiting)
    expired = forward_card("expired", 35)
    next(iter(expired["execution_policies"].values()))["status"] = "EXPIRED_SETTLEMENT_AUTHORITY"; rows.append(expired)
    rejected = forward_card("rejected", 36); rows.append(rejected)
    owner = owner_for(accepted)
    rejected_owner = owner_for(rejected, "REJECTED")["receipts"]["owner-receipt"]
    rejected_owner["receipt_id"] = "owner-rejected"; rejected_owner["reason"] = "authority_not_clean"
    owner["receipts"]["owner-rejected"] = rejected_owner
    state = mod.initialize_state(sha, proposal(), reference=T0)
    state, _ = mod.process_cycle(proposal(*rows), owner, {"rows": []}, state, cfg, sha,
                                 reference=T0 + timedelta(minutes=5))
    statuses = {(row["identity"]["target_token_id"]): row["decision"]["status"] for row in state["receipts"].values()}
    assert statuses == {"accepted": "ENTRY", "waiting": "WAITING", "expired": "EXPIRED", "rejected": "REJECTED"}


def test_existing_signal_is_historical_and_not_profit_proof():
    cfg, sha = contract(); row = forward_card()
    state = mod.initialize_state(sha, proposal(row), reference=T0 + timedelta(minutes=3))
    state, _ = mod.process_cycle(proposal(row), owner_for(row), {"rows": []}, state, cfg, sha,
                                 reference=T0 + timedelta(minutes=4))
    receipt = next(iter(state["receipts"].values()))
    assert receipt["cohort_type"] == "HISTORICAL_DIAGNOSTIC"
    assert receipt["eligible_for_profit_proof"] is False


def test_no_signal_control_never_creates_a_position_or_selection():
    cfg, sha = contract(); state = mod.initialize_state(sha, proposal(), reference=T0)
    authority = {"generated_at_utc": (T0 + timedelta(minutes=1)).isoformat(), "rows": [{
        "station": "EFHK", "local_date": "2026-08-20", "event_slug": "helsinki-2026-08-20",
        "capture_generation_id": "auth-1", "verdict": "GREEN",
        "book_coverage": {"capture_generation_id": "book-1"},
        "source_authority": {"authorized_max_c": 17, "running_max_c": 17, "basis": "settlement"},
    }]}
    state, events = mod.process_cycle(proposal(), {"receipts": {}, "positions": {}}, authority,
                                      state, cfg, sha, reference=T0 + timedelta(minutes=2))
    receipt = next(iter(state["receipts"].values()))
    assert receipt["cohort_type"] == "NO_SIGNAL_CONTROL"
    assert receipt["decision"]["status"] == "OBSERVATION_ONLY"
    assert receipt["selection"] is None and receipt["causal_book"] is None
    assert events[0]["event"] == "CONTROL_CAPTURED"


def test_two_lab_claims_cannot_occupy_station_day_or_change_canonical_receipt():
    cfg, sha = contract(); canonical = forward_card()
    board = proposal(canonical)
    board["lab_proposals"] = [
        {"station": "WSSS", "local_date": "2026-08-19", "token_id": "lab-a"},
        {"station": "WSSS", "local_date": "2026-08-19", "token_id": "lab-b"},
    ]
    owner = owner_for(canonical)
    before = hashlib.sha256(json.dumps(owner, sort_keys=True).encode()).hexdigest()
    state = mod.initialize_state(sha, proposal(), reference=T0)
    state, _ = mod.process_cycle(board, owner, {"rows": []}, state, cfg, sha,
                                 reference=T0 + timedelta(minutes=4))
    after = hashlib.sha256(json.dumps(owner, sort_keys=True).encode()).hexdigest()
    assert len(state["receipts"]) == 1
    assert next(iter(state["receipts"].values()))["identity"]["target_token_id"] == "t33"
    assert before == after and len(owner["positions"]) == 1


def test_global_receipt_error_is_fail_open_and_does_not_mutate_owner(tmp_path):
    proposal_path = tmp_path / "proposal.json"; owner_path = tmp_path / "owner.json"
    authority_path = tmp_path / "authority.json"; output = tmp_path / "edge"
    row = forward_card(); proposal_path.write_text(json.dumps(proposal(row)))
    owner_path.write_text("{broken-json")
    authority_path.write_text(json.dumps({"rows": []}))
    before = owner_path.read_bytes()
    result = subprocess.run([
        sys.executable, str(ROOT / "work/build_edge_receipt_v1.py"),
        "--proposal-board", str(proposal_path), "--owner-state", str(owner_path),
        "--authority", str(authority_path), "--output-dir", str(output), "--initialize",
    ], cwd=ROOT, capture_output=True, text=True, check=False)
    assert result.returncode == 0
    assert json.loads(result.stdout)["status"] == "RECEIPT_ERROR"
    assert json.loads(result.stdout)["paper_entry_blocked"] is False
    assert owner_path.read_bytes() == before
    assert json.loads((output / "health.json").read_text())["event"] == "RECEIPT_ERROR"


def test_report_keeps_paper_tp_and_official_result_separate():
    cfg, sha = contract(); row = forward_card(); owner = owner_for(row)
    position = owner["positions"]["WSSS|2026-08-19"]
    position["realized_paper_tp_usd"] = .25
    position["official_settlement"] = {"status": "CLOSED_OFFICIAL", "realized_pnl_usd": -.80,
                                       "official_daily_max_c": 32}
    state = mod.initialize_state(sha, proposal(), reference=T0)
    state, _ = mod.process_cycle(proposal(row), owner, {"rows": []}, state, cfg, sha,
                                 reference=T0 + timedelta(minutes=4))
    outcome = next(iter(state["receipts"].values()))["outcome"]
    assert outcome["realized_paper_tp_pnl_after_costs_usd"] == .25
    assert outcome["official_hold_result_usd"] == -.80
    assert "combined_pnl" not in outcome


def test_reprice_requires_full_executable_bid_depth_and_tracks_excursions():
    cfg, sha = contract(); row = forward_card(); owner = owner_for(row)
    state = mod.initialize_state(sha, proposal(), reference=T0)
    shallow = {"events": [{"market_ladder": [{
        "token_id": row["token_id"], "captured_at_utc": (T0 + timedelta(minutes=3)).isoformat(),
        "bids_top": [{"price": .40, "size": 4}], "book_hash": "shallow",
    }]}]}
    state, _ = mod.process_cycle(proposal(row), owner, {"rows": []}, state, cfg, sha,
                                 reference=T0 + timedelta(minutes=4), atomic=shallow)
    receipt = next(iter(state["receipts"].values()))
    assert receipt["outcome"]["first_market_reprice_timestamp_utc"] is None
    assert receipt["outcome"]["maximum_executable_tp"] is None

    deep = {"events": [{"market_ladder": [{
        "token_id": row["token_id"], "captured_at_utc": (T0 + timedelta(minutes=5)).isoformat(),
        "bids_top": [{"price": .40, "size": 3}, {"price": .30, "size": 10}], "book_hash": "deep",
    }]}]}
    state, events = mod.process_cycle(proposal(row), owner, {"rows": []}, state, cfg, sha,
                                      reference=T0 + timedelta(minutes=6), atomic=deep)
    receipt = next(iter(state["receipts"].values()))
    assert receipt["outcome"]["first_market_reprice_timestamp_utc"] == (T0 + timedelta(minutes=5)).isoformat()
    assert receipt["outcome"]["price_at_first_reprice"] == .36
    assert receipt["outcome"]["maximum_executable_bid"] == .36
    assert receipt["outcome"]["maximum_favorable_excursion"] == .8
    assert receipt["outcome"]["maximum_adverse_excursion"] == .8
    assert receipt["outcome"]["executable_reprice_evidence"] == "PROVEN_BID_DEPTH"
    assert len(events) == 1


def operational_bundle(path, *, generation="g-wuhan-36"):
    def quote(bucket, side, ask):
        return {"bucket_normalized_c": float(bucket), "bucket_label": str(bucket),
                "bucket_interval_c": {"low": bucket - .5, "high": bucket + .5},
                "side": side, "token_id": f"{side.lower()}-{bucket}",
                "captured_at_utc": (T0 + timedelta(minutes=2)).isoformat(),
                "capture_generation_id": generation, "best_bid": max(0.01, ask - .02),
                "best_ask": ask, "bids_top": [{"price": max(0.01, ask - .02), "size": 20}],
                "asks_top": [{"price": ask, "size": 20}], "bid_depth_usd": 1,
                "ask_depth_usd": 1, "spread": .02, "order_min_size": 5,
                "fill_1usd": {"fully_filled": True, "shares": round(1 / ask, 8),
                               "cost_usd": 1, "avg_price": ask}, "book_hash": f"book-{side}-{bucket}"}
    request = {"station": "ZHHH", "local_date": "2026-08-20",
               "request_id": "r-wuhan-36", "previous_max_native": 35,
               "new_max_native": 36, "observed_at_utc": (T0 + timedelta(minutes=1)).isoformat(),
               "captured_at_utc": (T0 + timedelta(minutes=1, seconds=10)).isoformat(),
               "trigger_source": "wu_fast_current", "event_slug": None,
               "local_day_max_provenance": {"status": "PROVEN"}}
    ladder = [quote(35, "NO", .99), quote(36, "YES", .19), quote(37, "YES", .04)]
    event = {"icao": "ZHHH", "local_date": "2026-08-20",
             "event_slug": "highest-temperature-in-wuhan-on-august-20-2026",
             "capture_generation_id": generation, "market_ladder": ladder}
    payload = {"request": request, "validation": {"status": "PROVEN"},
               "atomic_probability_passport": {"events": [event]}}
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        json.dump(payload, handle)


def test_wuhan_operational_high_receipt_freezes_three_roles_without_trade(tmp_path):
    cfg, sha = contract(); state = mod.initialize_state(sha, proposal(), reference=T0)
    state = mod.seal({**mod._unsigned(state),
                      "operational_high_activation_boundary_utc": T0.isoformat()})
    artifact = tmp_path / "bundle.json.gz"; operational_bundle(artifact)
    owner = {"positions": {"ZHHH|2026-08-20": {"side": "NO", "bucket": "32"}}}
    before = hashlib.sha256(json.dumps(owner, sort_keys=True).encode()).hexdigest()
    row = {"station": "ZHHH", "local_date": "2026-08-20", "status": "PROVEN",
           "request_id": "r-wuhan-36", "artifact": str(artifact)}
    state, events = mod.process_operational_high_results([row], state, cfg, sha,
                                                         reference=T0 + timedelta(minutes=3))
    receipt = next(iter(state["receipts"].values()))
    assert receipt["cohort_type"] == "FORWARD" and receipt["eligible_for_profit_proof"] is False
    assert receipt["weather"]["reached_truth_status"] == "PROVISIONAL_REACHED_OBSERVED"
    assert receipt["weather"]["terminal_truth_status"] == "UNPROVEN"
    assert set(receipt["market_roles"]) == {"YES_REACHED_EXACT", "NO_PREVIOUS_EXACT", "YES_EXACT_NEXT"}
    assert receipt["market_roles"]["YES_REACHED_EXACT"]["token_id"] == "yes-36"
    assert receipt["market_roles"]["NO_PREVIOUS_EXACT"]["token_id"] == "no-35"
    assert receipt["market_roles"]["YES_EXACT_NEXT"]["token_id"] == "yes-37"
    assert all(value["price_used_for_selection"] is False for value in receipt["market_roles"].values())
    assert receipt["decision"] == {"status": "OBSERVATION_ONLY", "reason": "operational_high_measurement_only"}
    assert receipt["economic_ownership"]["position_created"] is False
    assert hashlib.sha256(json.dumps(owner, sort_keys=True).encode()).hexdigest() == before
    assert events[0]["event"] == "OPERATIONAL_HIGH_OBSERVED"


def test_wuhan_operational_high_is_idempotent_and_bundle_error_is_fail_open(tmp_path):
    cfg, sha = contract(); state = mod.initialize_state(sha, proposal(), reference=T0)
    artifact = tmp_path / "bundle.json.gz"; operational_bundle(artifact)
    row = {"station": "ZHHH", "local_date": "2026-08-20", "status": "PROVEN",
           "request_id": "r-wuhan-36", "artifact": str(artifact)}
    state, first = mod.process_operational_high_results([row], state, cfg, sha,
                                                        reference=T0 + timedelta(minutes=3))
    state, second = mod.process_operational_high_results([row], state, cfg, sha,
                                                         reference=T0 + timedelta(minutes=4))
    assert len(first) == 1 and second == [] and len(state["receipts"]) == 1
    broken = tmp_path / "broken.gz"; broken.write_text("broken")
    error_row = {"station": "ZHHH", "local_date": "2026-08-20", "status": "PROVEN",
                 "request_id": "r-broken", "artifact": str(broken)}
    state, errors = mod.process_operational_high_results([error_row], state, cfg, sha,
                                                         reference=T0 + timedelta(minutes=5))
    receipt = [value for value in state["receipts"].values()
               if (value.get("decision") or {}).get("status") == "RECEIPT_ERROR"][0]
    assert receipt["paper_entry_blocked"] is False
    assert receipt["safety"]["fail_open_for_paper_entry"] is True
    assert errors[0]["event"] == "OPERATIONAL_HIGH_OBSERVED"


def hko_snapshot(*, current=29.7, running_max=29.7, observed="2026-08-20T05:40:00+00:00"):
    return {
        "schema_version": "hko_official_temperature_v5", "station": "HKO",
        "date": "2026-08-20", "bucket_rule": "one_decimal_floor",
        "hko_current_temp_c": current, "hko_running_daily_max_c": running_max,
        "observed_at_utc": observed,
        "observed_at_local": datetime.fromisoformat(observed).astimezone(
            timezone(timedelta(hours=8))).isoformat(),
        "generated_at_utc": (datetime.fromisoformat(observed) + timedelta(minutes=2)).isoformat(),
        "hko_source_day_epoch_confirmed": True,
        "hko_source_day_epoch_status": "confirmed_after_reported_max_changed",
        "collector_sha256": "hko-collector", "final_source_payload_sha256": "hko-final-source",
        "final_published": False, "hko_final_daily_max_c": None,
    }


def hko_atomic():
    def quote(bucket, side):
        return {"bucket_normalized_c": float(bucket), "bucket_label": str(bucket), "side": side,
                "token_id": f"hko-{side.lower()}-{bucket}", "captured_at_utc": T0.isoformat(),
                "capture_generation_id": "hko-book", "best_bid": .10, "best_ask": .12,
                "bids_top": [{"price": .10, "size": 20}], "asks_top": [{"price": .12, "size": 20}],
                "order_min_size": 5, "fill_1usd": {"fully_filled": True, "shares": 8.333333},
                "book_hash": f"hko-{side}-{bucket}"}
    return {"events": [{"icao": "HKO", "local_date": "2026-08-20",
                         "event_slug": "highest-temperature-in-hong-kong-on-august-20-2026",
                         "capture_generation_id": "hko-book",
                         "market_ladder": [quote(bucket, side) for bucket in (29, 30) for side in ("YES", "NO")]}]}


def test_hko_decimal_phase_freezes_floor_distance_phase_and_both_sides():
    cfg, sha = contract(); state = mod.initialize_state(sha, proposal(), reference=T0)
    state = mod.seal({**mod._unsigned(state), "hko_decimal_phase_activation_boundary_utc": T0.isoformat()})
    owner = {"positions": {"HKO|2026-08-20": {"token_id": "old"}}}
    before = hashlib.sha256(json.dumps(owner, sort_keys=True).encode()).hexdigest()
    state, events = mod.process_hko_decimal_snapshots(
        [hko_snapshot()], state, cfg, sha, reference=T0 + timedelta(minutes=4), atomic=hko_atomic())
    receipt = next(iter(state["receipts"].values())); weather = receipt["weather"]
    assert weather["running_decimal_max_c"] == 29.7
    assert weather["reached_bucket"] == 29 and weather["exact_next_bucket"] == 30
    assert weather["distance_to_next_boundary_c"] == .3 and weather["local_phase"] == "12_TO_14"
    assert weather["motion"] == "NEW_DECIMAL_HIGH"
    assert set(receipt["market_roles"]) == {
        "YES_REACHED_EXACT", "NO_REACHED_EXACT", "YES_EXACT_NEXT", "NO_EXACT_NEXT"}
    assert all(role["price_used_for_selection"] is False for role in receipt["market_roles"].values())
    assert receipt["decision"] == {"status": "OBSERVATION_ONLY", "reason": "hko_decimal_phase_measurement_only"}
    assert receipt["economic_ownership"]["station_day_claimed"] is False
    assert hashlib.sha256(json.dumps(owner, sort_keys=True).encode()).hexdigest() == before
    assert events[0]["event"] == "HKO_DECIMAL_PHASE_OBSERVED"


def test_hko_motion_reheat_cooling_idempotence_and_fail_open():
    cfg, sha = contract(); state = mod.initialize_state(sha, proposal(), reference=T0)
    rows = [hko_snapshot(current=29.7, running_max=29.7),
            hko_snapshot(current=28.8, running_max=29.7, observed="2026-08-20T06:00:00+00:00"),
            hko_snapshot(current=29.1, running_max=29.7, observed="2026-08-20T06:20:00+00:00")]
    state, first = mod.process_hko_decimal_snapshots(rows, state, cfg, sha,
                                                     reference=T0 + timedelta(minutes=5), atomic={})
    motions = [(event["receipt"].get("weather") or {}).get("motion") for event in first]
    assert motions == ["NEW_DECIMAL_HIGH", "COOLING_FROM_HIGH", "REHEATING_BELOW_HIGH"]
    state, duplicate = mod.process_hko_decimal_snapshots(rows[-1:], state, cfg, sha,
                                                         reference=T0 + timedelta(minutes=6), atomic={})
    assert duplicate == []
    broken = {**hko_snapshot(observed="2026-08-20T06:30:00+00:00"),
              "hko_source_day_epoch_confirmed": False}
    state, errors = mod.process_hko_decimal_snapshots([broken], state, cfg, sha,
                                                      reference=T0 + timedelta(minutes=7), atomic={})
    assert errors[0]["receipt"]["decision"]["status"] == "RECEIPT_ERROR"
    assert errors[0]["receipt"]["paper_entry_blocked"] is False
