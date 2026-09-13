"""Admission regressions: old exposure exits and frozen inputs remain usable."""
import ast
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Mapping
import unittest
from unittest.mock import patch

from core.paper_city_scope_v1 import load_policy, new_entry_allowed, project_passport, station_of

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = Path(os.environ.get("POLYMETEO_SCOPE_CANDIDATE", str(ROOT)))
BEFORE = Path(os.environ.get("POLYMETEO_SCOPE_BEFORE", str(ROOT)))


def function(root, relative, name, extra=None):
    tree = ast.parse((root / relative).read_text())
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    ns = dict(Any=Any, Mapping=Mapping, deepcopy=deepcopy, datetime=datetime,
              defaultdict=defaultdict)
    ns.update(extra or {})
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(root / relative), "exec"), ns)
    return ns[name]


class ScopeTests(unittest.TestCase):
    def test_five_only_and_unknown_fail_closed(self):
        policy = load_policy()
        self.assertEqual(set(policy["active_stations"]), {"WSSS", "EFHK", "EHAM", "LTFM", "HKO"})
        for station in policy["active_stations"]:
            self.assertTrue(new_entry_allowed(station))
        for station in ["RCSS", "KJFK", "ZSJN", "ZHCC", "", None, "Singapore"]:
            self.assertFalse(new_entry_allowed(station))

    def test_conflicting_station_identity_rejected(self):
        self.assertEqual(station_of({"station": "EHAM", "icao": "RCSS"}), "")
        self.assertFalse(new_entry_allowed({"city": "Amsterdam"}))
        self.assertTrue(new_entry_allowed({"station": " efhk ", "icao": "EFHK"}))

    def test_missing_policy_blocks_only_admission(self):
        with patch("core.paper_city_scope_v1.load_policy", side_effect=OSError("missing")):
            self.assertFalse(new_entry_allowed("EHAM"))

    def test_projection_keeps_full_original_and_exact_five_rows(self):
        policy = load_policy()
        events = [{"icao": s, "weather": {"t": 20}, "market_ladder": [{"token_id": s}]}
                  for s in policy["active_stations"] + ["RCSS", "KJFK"]]
        full = {"events": events, "capture_generation_id": "original"}
        saved = deepcopy(full)
        view = project_passport(full, policy, "a" * 64)
        self.assertEqual(full, saved)
        self.assertEqual(view["events"], events[:5])
        self.assertEqual(view["paper_city_scope"]["excluded_events"], 2)
        self.assertEqual(view["capture_generation_id"], "original")

    def test_paused_limit_cannot_fill_from_old_cached_book(self):
        relative = "work/run_next_degree_limit_entry_shadow.py"
        f = function(CANDIDATE, relative, "update_order", {"utc_now": lambda: datetime.now(timezone.utc)})
        for status in ["resting", "fallback_waiting_fresh_book"]:
            order = dict(station="RCSS", status=status)
            f(order, {})
            self.assertEqual(order["status"], "cancelled_operator_city_paused")

    def test_filled_paused_position_still_exits_identically(self):
        relative = "work/run_next_degree_limit_entry_shadow.py"
        ns = dict(parse_time=lambda x: datetime.fromisoformat(x) if x else None,
                  number=lambda x: float(x) if x is not None else None,
                  sell_fill=lambda row, shares: dict(fully_filled=True, net_proceeds_usd=1.5))
        original = dict(station="RCSS", status="filled", requested_shares=2,
                        stake_usd=1, entry_cash_usd=1, placed_at_utc="2026-09-08T10:00:00+00:00")
        old, new = deepcopy(original), deepcopy(original)
        row = dict(captured_at_utc="2026-09-08T11:00:00+00:00")
        function(BEFORE, relative, "update_order", ns)(old, row)
        function(CANDIDATE, relative, "update_order", ns)(new, row)
        self.assertEqual(new, old)
        self.assertEqual(new["status"], "closed_tp25")
        self.assertEqual(new["realized_pnl_usd"], .5)

    def test_paused_immediate_order_cannot_be_created(self):
        f = function(CANDIDATE, "work/run_next_degree_limit_entry_shadow.py", "place_orders")
        self.assertEqual(f({"station": "KJFK"}, {}, datetime.now(timezone.utc)), [])

    def test_paused_flip_preserves_existing_exposure(self):
        f = function(CANDIDATE, "work/flip_paper_contract.py", "register_confirmed_flip")
        state = dict(positions=[{"station": "RCSS", "status": "open"}], active_exposures={"Taipei": "old"})
        before = deepcopy(state)
        result = f(state, {"station": "RCSS", "event_key": "cached-signal"})
        self.assertEqual(result["reason"], "operator_city_paused")
        self.assertEqual(state["positions"], before["positions"])
        self.assertEqual(state["active_exposures"], before["active_exposures"])

    def test_natural_bridge_rejects_without_mutating_old_owner(self):
        relative = "core/transition_natural_paper_bridge_v1.py"
        candidate = dict(economic_event_id="RCSS|2026-09-08", card_id="new", source_request_id="r")
        ns = dict(_validate_state=lambda s: None, _contract_mode=lambda c: ("ACTIVE_MULTI", None),
                  _card_candidate=lambda *args: (candidate, "OK"), RECEIPT_SCHEMA="receipt",
                  _digest=lambda x: hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest())
        state = dict(baseline_card_ids=[], processed_card_ids=[], receipts=[],
                     positions={"old": {"status": "PAPER_FILLED"}}, owners={"old-event": "old-owner"})
        f = function(CANDIDATE, relative, "process_card", ns)
        updated, receipt = f({"canary_card_id": "new"}, state, {}, operator_admission_allowed=False)
        self.assertEqual(receipt["reason_code"], "OPERATOR_CITY_PAUSED")
        self.assertEqual(updated["positions"], state["positions"])
        self.assertEqual(updated["owners"], state["owners"])
        self.assertIn("new", updated["processed_card_ids"])
        _, again = f({"canary_card_id": "new"}, updated, {}, operator_admission_allowed=False)
        self.assertEqual(again["reason_code"], "IDEMPOTENT_DUPLICATE")

    def test_admitted_bridge_behavior_identical(self):
        relative = "core/transition_natural_paper_bridge_v1.py"
        candidate = dict(economic_event_id="EHAM|2026-09-08", card_id="new", source_request_id="r")
        ns = dict(_validate_state=lambda s: None, _contract_mode=lambda c: ("ACTIVE_MULTI", None),
                  _card_candidate=lambda *args: (candidate, "OK"), RECEIPT_SCHEMA="receipt",
                  _digest=lambda x: hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest())
        state = dict(baseline_card_ids=[], processed_card_ids=[], receipts=[], positions={}, owners={})
        args = ({"canary_card_id": "new"}, state, {})
        old = function(BEFORE, relative, "process_card", ns)(*args)
        new = function(CANDIDATE, relative, "process_card", ns)(*args, operator_admission_allowed=True)
        self.assertEqual(old, new)
        self.assertEqual(new[1]["status"], "ENTRY")


if __name__ == "__main__":
    unittest.main()
