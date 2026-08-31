from __future__ import annotations

from core.transition_dataset_adapters_v2 import adapt_station_max_jump_bundle
from tests.test_transition_dataset_adapters_v2 import busan_bundle


def test_decision_waits_for_precise_exact_next_book_clock() -> None:
    value = busan_bundle()
    event = value["atomic_probability_passport"]["events"][0]
    role = event["ladder_roles"]["higher_step_1_yes"]
    event["captured_at_utc"] = "2026-08-21T01:53:02Z"
    role["received_at_utc"] = "2026-08-21T01:53:02.462386Z"
    role["captured_at_utc"] = "2026-08-21T01:53:02.462386Z"

    result = adapt_station_max_jump_bundle(value)

    assert result.row is not None
    assert result.row["decision_at_utc"] == "2026-08-21T01:53:02.462386+00:00"
    assert result.row["adapter_evidence"]["exact_next_book_known_at_utc"] == (
        "2026-08-21T01:53:02.462386+00:00"
    )
