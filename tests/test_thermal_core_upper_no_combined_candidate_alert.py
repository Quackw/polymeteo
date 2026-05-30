from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_upper_no_combined_candidate_alert import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def base_files(tmp_path: Path, *, fresh_price: float = 0.02) -> tuple[Path, Path, Path, Path]:
    combined = tmp_path / "combined.json"
    early = tmp_path / "early.json"
    quotes = tmp_path / "quotes.json"
    state = tmp_path / "state.json"
    write_json(
        combined,
        {
            "manual_micro_live_ready": True,
            "combined_strict_summary": {"wins": 9, "losses_or_flat": 0},
        },
    )
    write_json(
        early,
        {
            "generated_at_utc": "2026-05-29T12:00:00+00:00",
            "rows": [
                {
                    "early_executor_decision": "actionable_shadow",
                    "city": "Istanbul",
                    "icao": "LTFM",
                    "local_date": "2026-05-29",
                    "thermal_core_label": "post_peak_upper_NO",
                    "side": "NO",
                    "bucket_c": 26,
                    "candidate_side_price": 0.01,
                    "thermal_core_actual_temp_age_min": 7,
                    "no_auto_execution": True,
                    "reason": "strict upper NO edge",
                }
            ],
        },
    )
    write_json(
        quotes,
        {
            "rows": [
                {
                    "city": "Istanbul",
                    "icao": "LTFM",
                    "local_date": "2026-05-29",
                    "thermal_core_label": "post_peak_upper_NO",
                    "side": "NO",
                    "bucket_c": 26,
                    "fresh_price": fresh_price,
                    "fresh_no_price": fresh_price,
                    "quote_status": "ok",
                    "quote_updated_at_utc": "2026-05-29T12:00:30+00:00",
                    "token_bridge_status": "quote_tokens_present",
                    "no_token_id": "no-token",
                }
            ]
        },
    )
    return combined, early, quotes, state


def test_urgent_alert_uses_fresh_quote_price(tmp_path: Path) -> None:
    combined, early, quotes, state = base_files(tmp_path, fresh_price=0.02)

    payload = build_payload(
        combined_audit_json=combined,
        early_executor_json=early,
        quote_enricher_json=quotes,
        state_json=state,
        alerts_enabled=False,
        generated_at_utc="2026-05-29T12:01:00+00:00",
    )

    assert payload["summary"]["actionable_candidates"] == 1
    row = payload["selected_rows"][0]
    assert row["price"] == 0.02
    assert row["urgent_original_no_price"] == 0.01
    assert row["urgent_fresh_no_price"] == 0.02
    assert row["blockers"] == []


def test_urgent_alert_blocks_when_market_repriced_before_alert(tmp_path: Path) -> None:
    combined, early, quotes, state = base_files(tmp_path, fresh_price=0.999)

    payload = build_payload(
        combined_audit_json=combined,
        early_executor_json=early,
        quote_enricher_json=quotes,
        state_json=state,
        alerts_enabled=False,
        generated_at_utc="2026-05-29T12:01:00+00:00",
    )

    assert payload["summary"]["actionable_candidates"] == 0
    row = payload["candidate_rows"][0]
    assert row["price"] == 0.999
    assert "repriced_before_urgent_alert:0.010->0.999" in row["blockers"]


def test_urgent_alert_requires_fresh_quote_enrichment(tmp_path: Path) -> None:
    combined, early, quotes, state = base_files(tmp_path, fresh_price=0.02)
    write_json(quotes, {"rows": []})

    payload = build_payload(
        combined_audit_json=combined,
        early_executor_json=early,
        quote_enricher_json=quotes,
        state_json=state,
        alerts_enabled=False,
        generated_at_utc="2026-05-29T12:01:00+00:00",
    )

    assert payload["summary"]["actionable_candidates"] == 0
    assert "missing_fresh_quote_enrichment" in payload["candidate_rows"][0]["blockers"]


def test_urgent_alert_ignores_pre_peak_stall_shadow_rows(tmp_path: Path) -> None:
    combined, early, quotes, state = base_files(tmp_path, fresh_price=0.055)
    early_payload = json.loads(early.read_text(encoding="utf-8"))
    early_payload["rows"][0]["thermal_core_label"] = "pre_peak_stall_upper_NO"
    early_payload["rows"][0]["thermal_core_trade_permission"] = "shadow_priority"
    early_payload["rows"][0]["scanner_live_eligible"] = False
    write_json(early, early_payload)
    quote_payload = json.loads(quotes.read_text(encoding="utf-8"))
    quote_payload["rows"][0]["thermal_core_label"] = "pre_peak_stall_upper_NO"
    write_json(quotes, quote_payload)

    payload = build_payload(
        combined_audit_json=combined,
        early_executor_json=early,
        quote_enricher_json=quotes,
        state_json=state,
        alerts_enabled=False,
        generated_at_utc="2026-05-29T12:01:00+00:00",
    )

    assert payload["summary"]["candidates_seen"] == 0
    assert payload["summary"]["actionable_candidates"] == 0
    assert payload["selected_rows"] == []
