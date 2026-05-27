import json
import unittest
from pathlib import Path

from scripts.validate_operator_lesson_taxonomy import validate


ROOT = Path(__file__).resolve().parents[1]


class OperatorLessonTaxonomyTests(unittest.TestCase):
    def test_taxonomy_covers_every_casebook_lesson(self) -> None:
        self.assertEqual(validate(), [])

    def test_recent_manual_lessons_have_strategy_classes(self) -> None:
        rows = json.loads((ROOT / "reports/analysis/operator_lesson_taxonomy.json").read_text())
        by_id = {row["lesson_id"]: row for row in rows}

        self.assertEqual(
            by_id["AMSTERDAM_EHAM_30C_SOURCE_DISCO_29_31_FALSE_NEIGHBORS_MAY26"]["primary_class"],
            "source_disco_exact_bucket_anchor",
        )
        self.assertEqual(
            by_id["MILAN_LIMC_33C_QUIET_ANCHOR_34C_FALSE_UPPER_MAY26"]["primary_class"],
            "quiet_exact_bucket_anchor",
        )
        self.assertEqual(
            by_id["TORONTO_CYYZ_28C_NORTH_AMERICA_CELSIUS_ANCHOR_MAY26"]["segment"],
            "north_america_celsius",
        )


if __name__ == "__main__":
    unittest.main()
