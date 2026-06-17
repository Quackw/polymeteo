from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_confirmed_lag_learning_audit import build_payload as build_confirmed_lag_payload
from scripts.thermal_core_upper_no_combined_candidate_alert import build_payload as build_upper_no_alert_payload
from scripts.thermal_core_upper_no_combined_live_candidate_audit import build_payload as build_upper_no_audit_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_combined_upper_no_audit_is_manual_review_only(tmp_path: Path) -> None:
    entry_quality = tmp_path / "entry_quality.json"
    shadow_integrity = tmp_path / "shadow_integrity.json"
    write_json(
        entry_quality,
        {
            "diagnostic_rows": [
                {
                    "thermal_core_label": "post_peak_upper_NO",
                    "micro_live_eligible": True,
                    "entry_price": 0.04,
                    "paper_pnl_usd": 0.96,
                    "quote_snapshot_age_min": 4,
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "local_date": "2026-05-28",
                    "exit_status": "target_hit",
                }
            ]
            * 8
        },
    )
    write_json(shadow_integrity, {"cap_0_08_ecological_strict_fresh_summary": {"wins": 8, "losses": 0}})

    payload = build_upper_no_audit_payload(
        entry_quality_json=entry_quality,
        shadow_integrity_json=shadow_integrity,
        generated_at_utc="2026-05-28T12:00:00+00:00",
    )

    assert payload["manual_micro_live_ready"] is True
    assert payload["auto_live_allowed"] is False
    assert payload["real_money_enabled"] is False
    assert payload["operator_approval_required"] is True


def test_combined_upper_no_alert_defaults_to_report_only(tmp_path: Path) -> None:
    combined = tmp_path / "combined.json"
    early = tmp_path / "early.json"
    state = tmp_path / "state.json"
    write_json(
        combined,
        {
            "manual_micro_live_ready": True,
            "combined_strict_summary": {"wins": 8, "losses_or_flat": 0},
        },
    )
    write_json(
        early,
        {
            "generated_at_utc": "2026-05-28T11:59:00+00:00",
            "rows": [
                {
                    "thermal_core_label": "post_peak_upper_NO",
                    "side": "NO",
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "local_date": "2026-05-28",
                    "bucket_c": 22,
                    "candidate_no_price": 0.04,
                    "thermal_core_actual_temp_age_min": 5,
                    "no_auto_execution": True,
                    "reason": "strict test candidate",
                }
            ],
        },
    )
    calls: list[str] = []

    payload = build_upper_no_alert_payload(
        combined_audit_json=combined,
        early_executor_json=early,
        state_json=state,
        generated_at_utc="2026-05-28T12:00:00+00:00",
        telegram_notifier=lambda message: calls.append(message) or {"ok": True},
    )

    assert payload["summary"]["actionable_candidates"] == 0
    assert payload["summary"]["alerts_enabled"] is False
    assert payload["selected_rows"] == []
    assert "missing_fresh_quote_enrichment" in payload["candidate_rows"][0]["blockers"]
    assert calls == []
    assert payload["real_money_order_sent"] is False
    assert payload["micro_live_enabled"] is False


def test_confirmed_lag_learning_audit_is_paper_only(tmp_path: Path) -> None:
    live = tmp_path / "live.json"
    candidates = tmp_path / "candidates.json"
    simulator = tmp_path / "simulator.json"
    subtype = tmp_path / "subtype.json"
    state = tmp_path / "state.json"
    write_json(live, {"rows": []})
    write_json(
        candidates,
        {
            "rows": [
                {
                    "thermal_core_label": "confirmed_bucket_lag",
                    "side": "YES",
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "local_date": "2026-05-28",
                    "bucket_c": 22,
                    "yes_token_id": "yes-eham-22",
                    "candidate_yes_price": 0.32,
                }
            ]
        },
    )
    write_json(
        simulator,
        {
            "rows": [
                {
                    "strategy": "yes_lp_confirmed_bucket_repricing",
                    "icao": "EHAM",
                    "local_date": "2026-05-28",
                    "bucket_c": 22,
                    "yes_token_id": "yes-eham-22",
                    "permission": "paper_repricing_entry",
                    "entry_price": 0.32,
                }
            ]
        },
    )
    write_json(subtype, {"confirmed_lag_city_tiers": [{"icao": "EHAM", "city_tier": "v2_whitelist", "v2_paper_allowed": True}]})

    payload = build_confirmed_lag_payload(
        live_corridor_json=live,
        candidate_generator_json=candidates,
        repricing_simulator_json=simulator,
        subtype_audit_json=subtype,
        state_json=state,
        generated_at_utc="2026-05-28T12:00:00+00:00",
    )

    assert payload["policy"]["orders_placed"] is False
    assert payload["policy"]["live_flags_changed"] is False
    assert payload["summary"]["observations"] == 1
    assert payload["rows"][0]["paper_only"] is True
    assert payload["rows"][0]["counts_toward_core_strategy_pnl"] is True
