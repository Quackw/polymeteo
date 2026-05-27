from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest import TestCase

from scripts.build_city_promotion_review import build_review_rows, review_city


class CityPromotionReviewTests(TestCase):
    def test_promotion_review_when_forward_floor_and_strategy_signal_are_positive(self) -> None:
        row = review_city(
            {
                "icao": "RKPK",
                "name": "Busan",
                "maturity_stage": "shadow_collecting_forward",
                "trade_readiness": "shadow_collecting_forward",
                "forward_snapshot_days": 7,
                "remaining_forward_days": 0,
            },
            trust={"no_candidates": 4, "no_wins": 3, "no_losses": 1},
            live_city={},
        )

        self.assertEqual(row["decision"], "PROMOTION_REVIEW")
        self.assertEqual(row["priority"], 8)

    def test_hold_forward_until_required_days_are_collected(self) -> None:
        row = review_city(
            {
                "icao": "KAUS",
                "name": "Austin",
                "maturity_stage": "shadow_collecting_forward",
                "trade_readiness": "shadow_collecting_forward",
                "forward_snapshot_days": 6,
                "remaining_forward_days": 1,
            },
            trust={"avoid_yes": 6, "saved_yes_losses": 5, "missed_yes_winners": 0},
            live_city={},
        )

        self.assertEqual(row["decision"], "HOLD_FORWARD")
        self.assertIn("needs 1 more", row["reason"])

    def test_closeout_review_stage_blocks_promotion(self) -> None:
        row = review_city(
            {
                "icao": "RKSI",
                "name": "Seoul",
                "maturity_stage": "shadow_closeout_review",
                "trade_readiness": "shadow_closeout_review",
                "forward_snapshot_days": 12,
                "remaining_forward_days": 0,
            },
            trust={"no_candidates": 7, "no_wins": 5, "no_losses": 2},
            live_city={},
        )

        self.assertEqual(row["decision"], "BLOCK_CLOSEOUT_REVIEW")

    def test_build_review_rows_joins_maturity_trust_and_live_pnl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            maturity_json = base / "maturity.json"
            trust_json = base / "trust.json"
            live_json = base / "live.json"
            maturity_json.write_text(
                json.dumps(
                    {
                        "rows": [
                            {
                                "icao": "HKO",
                                "name": "Hong Kong",
                                "maturity_stage": "shadow_collecting_forward",
                                "trade_readiness": "shadow_collecting_forward",
                                "forward_snapshot_days": 7,
                                "remaining_forward_days": 0,
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            trust_json.write_text(
                json.dumps({"rows": [{"icao": "HKO", "no_candidates": 2, "no_wins": 2, "no_losses": 0}]}),
                encoding="utf-8",
            )
            live_json.write_text(
                json.dumps({"summary": {"real_live": {"by_city": {"HKO": {"pnl_usd": -1.23}}}}}),
                encoding="utf-8",
            )

            rows = build_review_rows(
                maturity_json=maturity_json,
                trust_json=trust_json,
                micro_live_json=live_json,
                source_thermal_csv=base / "missing_source_thermal.csv",
            )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["decision"], "PROMOTION_REVIEW")
        self.assertEqual(rows[0]["real_live_pnl_usd"], -1.23)
