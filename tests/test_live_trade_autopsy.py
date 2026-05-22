import unittest

from scripts.live_trade_autopsy import build_autopsy_payload, risk_flags_for_row


class LiveTradeAutopsyTests(unittest.TestCase):
    def test_micro_probe_loss_gets_no_go_rules(self) -> None:
        payload = build_autopsy_payload(
            {
                "rows": [
                    {
                        "bucket_c": 22,
                        "city": "Milan",
                        "city_status": "wait",
                        "confidence": "medium",
                        "edge_pct": -22.0,
                        "icao": "LIMC",
                        "local_date": "2026-05-16",
                        "micro_outcome": "NO_lose",
                        "operator_action": "NO micro-probe",
                        "pnl_usd": -1.0,
                        "price": 0.64,
                        "priority": "medium",
                        "rule_match": "dry_run_micro_probe",
                        "side": "NO",
                        "timestamp_utc": "2026-05-16T12:00:00+00:00",
                        "trust_level": "medium",
                    }
                ]
            },
            generated_at_utc="2026-05-18T00:00:00+00:00",
        )

        self.assertEqual(payload["summary"]["losses"], 1)
        self.assertIn("research_micro_probe", payload["losses"][0]["risk_flags"])
        self.assertIn("micro_probe_shadow_only", payload["losses"][0]["no_go_rules"])
        self.assertIn(
            "expensive_no_needs_high_trust_and_strong_branch",
            payload["losses"][0]["no_go_rules"],
        )

    def test_same_city_side_loss_cooldown_is_flagged(self) -> None:
        payload = build_autopsy_payload(
            {
                "rows": [
                    {
                        "bucket_c": 22,
                        "city": "Milan",
                        "icao": "LIMC",
                        "local_date": "2026-05-16",
                        "micro_outcome": "NO_lose",
                        "operator_action": "NO micro-probe",
                        "pnl_usd": -1.0,
                        "price": 0.60,
                        "rule_match": "dry_run_micro_probe",
                        "side": "NO",
                        "timestamp_utc": "2026-05-16T12:00:00+00:00",
                    },
                    {
                        "bucket_c": 21,
                        "city": "Milan",
                        "icao": "LIMC",
                        "local_date": "2026-05-17",
                        "micro_outcome": "NO_lose",
                        "operator_action": "NO micro-probe",
                        "pnl_usd": -1.0,
                        "price": 0.64,
                        "rule_match": "dry_run_micro_probe",
                        "side": "NO",
                        "timestamp_utc": "2026-05-17T12:00:00+00:00",
                    },
                ]
            },
            generated_at_utc="2026-05-18T00:00:00+00:00",
        )

        second_loss = payload["losses"][1]
        self.assertIn("same_city_side_recent_loss_1d", second_loss["risk_flags"])
        self.assertIn("cooldown_after_city_side_loss", second_loss["no_go_rules"])

    def test_avoid_yes_does_not_authorize_no(self) -> None:
        flags = risk_flags_for_row(
            {
                "herbie_risk": {"action": "avoid_yes", "risk_score": 105.0},
                "micro_outcome": "NO_lose",
                "price": 0.28,
                "side": "NO",
            }
        )

        self.assertIn("avoid_yes_is_not_no_permission", flags)
        self.assertIn("hard_disagreement_manual_no", flags)

    def test_manual_account_positions_are_counted_separately(self) -> None:
        payload = build_autopsy_payload(
            {"rows": []},
            generated_at_utc="2026-05-20T12:00:00+00:00",
            manual_position_snapshot_payload={
                "positions": [
                    {
                        "city": "Busan",
                        "icao": "RKPK",
                        "side": "YES",
                        "contract_label": "4c",
                        "entry_price": 0.04,
                        "mark_price": 0.001,
                        "cost_basis_usd": 1.0,
                        "current_value_usd": 0.03,
                        "unrealized_pnl_usd": -0.98,
                        "attribution": "manual_operator_entered",
                    },
                    {
                        "city": "Shanghai",
                        "icao": "ZSPD",
                        "side": "NO",
                        "contract_label": "4c",
                        "entry_price": 0.04,
                        "mark_price": 0.001,
                        "cost_basis_usd": 1.0,
                        "current_value_usd": 0.01,
                        "unrealized_pnl_usd": -0.99,
                        "attribution": "account_position_not_in_local_ledger",
                    },
                    {
                        "city": "Ankara",
                        "icao": "LTAC",
                        "side": "NO",
                        "contract_label": "18c",
                        "entry_price": 0.03,
                        "mark_price": 0.007,
                        "cost_basis_usd": 2.75,
                        "current_value_usd": 0.6,
                        "unrealized_pnl_usd": -2.15,
                        "attribution": "bot_live_order",
                    },
                ]
            },
        )

        account = payload["summary"]["account_positions"]
        self.assertEqual(account["positions"], 3)
        self.assertEqual(account["bot_live_positions"], 1)
        self.assertEqual(account["manual_positions"], 1)
        self.assertEqual(account["unattributed_or_external_positions"], 1)
        self.assertAlmostEqual(account["unrealized_pnl_usd"], -4.12)
        self.assertIn("manual_operator_entered", payload["account_positions"][0]["risk_flags"])
        self.assertIn("account_position_not_in_local_ledger", payload["account_positions"][1]["risk_flags"])
        self.assertIn("bot_live_order", payload["account_positions"][2]["risk_flags"])


if __name__ == "__main__":
    unittest.main()
