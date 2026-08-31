from __future__ import annotations

from pathlib import Path

from scripts.polymarket_connection_refresh_loop import run_cycle, settlement_audit_health


def test_settlement_audit_transport_success_is_not_green_when_events_are_missing() -> None:
    assert settlement_audit_health({"rows": 48, "matches": 0, "event_missing": 48}) == "degraded_all_events_missing"
    assert settlement_audit_health({"rows": 48, "matches": 47, "event_missing": 1}) == "degraded_incomplete"
    assert settlement_audit_health({"rows": 48, "matches": 48, "event_missing": 0}) == "ok"


def test_dynamic_event_contract_health_uses_exact_identity_not_legacy_family() -> None:
    summary = {
        "rows": 51,
        "source_contract_coverage_status": "PROVEN",
        "settlement_identity_matches": 51,
        "settlement_identity_mismatches": 0,
        "settlement_identity_unproven": 0,
        "configured_source_family_drift_count": 44,
        "mismatches": 44,
    }
    assert settlement_audit_health(summary) == "ok"
    assert settlement_audit_health({
        **summary,
        "settlement_identity_mismatches": 1,
    }) == "degraded_identity_mismatch"


def test_refresh_loop_runs_topology_before_hub(tmp_path: Path) -> None:
    calls: list[str] = []

    def topology_runner() -> dict:
        calls.append("topology")
        return {
            "summary": {
                "listing_discovery_failed": False,
                "visible_page_status": "ok",
            }
        }

    def hub_runner() -> dict:
        calls.append("hub")
        return {
            "health": {
                "status": "ok",
                "issues": [],
                "quote_rows": 4,
                "open_child_markets": 2,
                "topology_age_sec": 12.0,
            }
        }

    def bucket_flip_watch_runner() -> dict:
        calls.append("bucket_flip_watch")
        return {"summary": {"actionable_watch_rows": 1}}

    def bucket_flip_v2_runner() -> dict:
        calls.append("bucket_flip_v2")
        return {"summary": {"rows": 2, "shadow_candidates": ["ZSPD"]}}

    def quote_history_runner() -> dict:
        calls.append("quote_history")
        return {"summary": {"new_rows_appended": 4}}

    def quote_enricher_runner() -> dict:
        calls.append("quote_enricher")
        return {"summary": {"review_eligible": 1}}

    def booster_audit_runner() -> dict:
        calls.append("booster_audit")
        return {"summary": {"trust_level": "fallback_visible"}}

    def settlement_source_audit_runner() -> dict:
        calls.append("settlement_source_audit")
        return {"summary": {"rows": 48, "matches": 48, "mismatches": 0, "event_missing": 0}}

    def bucket_flip_simulator_runner() -> dict:
        calls.append("bucket_flip_simulator")
        return {"summary": {"new_plans_appended": 1}}

    def bucket_flip_exit_runner() -> dict:
        calls.append("bucket_flip_exit")
        return {"summary": {"plans": 1}}

    def bucket_flip_missed_audit_runner() -> dict:
        calls.append("bucket_flip_missed_audit")
        return {"summary": {"below_min_tick": 2}}

    def city_group_review_runner() -> dict:
        calls.append("city_group_review")
        return {"summary": {"rows": 9}}

    payload = run_cycle(
        topology_runner=topology_runner,
        hub_runner=hub_runner,
        quote_history_runner=quote_history_runner,
        booster_audit_runner=booster_audit_runner,
        settlement_source_audit_runner=settlement_source_audit_runner,
        quote_enricher_runner=quote_enricher_runner,
        bucket_flip_watch_runner=bucket_flip_watch_runner,
        bucket_flip_v2_runner=bucket_flip_v2_runner,
        bucket_flip_simulator_runner=bucket_flip_simulator_runner,
        bucket_flip_exit_runner=bucket_flip_exit_runner,
        bucket_flip_missed_audit_runner=bucket_flip_missed_audit_runner,
        city_group_review_runner=city_group_review_runner,
        output_json=tmp_path / "loop.json",
        output_md=tmp_path / "loop.md",
        log_path=tmp_path / "loop.log",
    )

    assert calls == [
        "topology",
        "hub",
        "quote_history",
        "quote_enricher",
        "booster_audit",
        "settlement_source_audit",
        "bucket_flip_watch",
        "bucket_flip_v2",
        "bucket_flip_simulator",
        "bucket_flip_exit",
        "bucket_flip_missed_audit",
        "city_group_review",
    ]
    assert payload["status"] == "ok"
    assert payload["hub_health"]["quote_rows"] == 4
    assert payload["quote_history_status"] == "ok"
    assert payload["quote_history_summary"]["new_rows_appended"] == 4
    assert payload["quote_enricher_status"] == "ok"
    assert payload["booster_audit_status"] == "ok"
    assert payload["booster_audit_summary"]["trust_level"] == "fallback_visible"
    assert payload["settlement_source_audit_status"] == "ok"
    assert payload["settlement_source_audit_summary"]["mismatches"] == 0
    assert payload["bucket_flip_status"] == "ok"
    assert payload["bucket_flip_v2_summary"]["shadow_candidates"] == ["ZSPD"]
    assert payload["bucket_flip_missed_audit_summary"]["below_min_tick"] == 2
    assert payload["city_group_review_status"] == "ok"
    assert (tmp_path / "loop.json").exists()
    assert (tmp_path / "loop.md").exists()
    assert (tmp_path / "loop.log").exists()


def test_refresh_loop_still_runs_hub_after_topology_failure(tmp_path: Path) -> None:
    calls: list[str] = []

    def topology_runner() -> dict:
        calls.append("topology")
        raise RuntimeError("network down")

    def hub_runner() -> dict:
        calls.append("hub")
        return {
            "health": {
                "status": "degraded",
                "issues": ["using_last_good_quote_cache"],
                "quote_rows": 4,
                "open_child_markets": 2,
                "topology_age_sec": 999.0,
                "last_good_cache_used": True,
            }
        }

    def quote_enricher_runner() -> dict:
        calls.append("quote_enricher")
        return {"summary": {}}

    def quote_history_runner() -> dict:
        calls.append("quote_history")
        return {"summary": {}}

    def settlement_source_audit_runner() -> dict:
        calls.append("settlement_source_audit")
        return {"summary": {"rows": 48, "matches": 48, "mismatches": 0, "event_missing": 0}}

    def city_group_review_runner() -> dict:
        calls.append("city_group_review")
        return {"summary": {}}

    payload = run_cycle(
        topology_runner=topology_runner,
        hub_runner=hub_runner,
        quote_history_runner=quote_history_runner,
        quote_enricher_runner=quote_enricher_runner,
        settlement_source_audit_runner=settlement_source_audit_runner,
        city_group_review_runner=city_group_review_runner,
        include_bucket_flip=False,
        output_json=tmp_path / "loop.json",
        output_md=tmp_path / "loop.md",
        log_path=tmp_path / "loop.log",
    )

    assert calls == ["topology", "hub", "quote_history", "quote_enricher", "settlement_source_audit", "city_group_review"]
    assert payload["status"] == "degraded"
    assert payload["topology_status"] == "failed"
    assert payload["hub_health"]["last_good_cache_used"] is True
    assert payload["bucket_flip_status"] == "skipped"
