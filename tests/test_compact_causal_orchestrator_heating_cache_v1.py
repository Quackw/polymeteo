from work.compact_causal_orchestrator_heating_cache_v1 import compact_store, required_heating_keys


def test_compaction_keeps_only_actionable_exact_epoch() -> None:
    rows = [{
        "station": "oejn",
        "local_date": "2026-08-21",
        "trigger_observed_at_utc": "2026-08-21T09:00:00+00:00",
    }]
    wanted = required_heating_keys(rows)
    store = {
        "OEJN|2026-08-21|2026-08-21T09:00:00+00:00": {"remaining_heat": 2.0},
        "OEJN|2026-08-20|2026-08-20T09:00:00+00:00": {"remaining_heat": 1.0},
        "broken": "not-a-row",
    }

    result, counts = compact_store(store, wanted)

    assert list(result) == ["OEJN|2026-08-21|2026-08-21T09:00:00+00:00"]
    assert counts == {"before": 3, "after": 1, "removed": 2}


def test_incomplete_identity_is_not_retained() -> None:
    assert required_heating_keys([{"station": "OEJN", "local_date": "2026-08-21"}]) == set()
