from __future__ import annotations

from pathlib import Path

from scripts.thermal_core_blocker_audit import build_payload, run_thermal_core_blocker_audit


def write_json(path: Path, text: str) -> None:
    path.write_text(text.strip() + "\n", encoding="utf-8")


def test_blocker_audit_marks_pass_live_corridor_as_live_ready(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    early_json = tmp_path / "early.json"
    write_json(
        corridor_json,
        """
        {
          "summary": {"pass_live_corridor": 1},
          "rows": [
            {
              "icao": "LFPB",
              "city": "Paris",
              "side": "NO",
              "bucket_c": 25,
              "thermal_core_label": "post_peak_upper_NO",
              "thermal_core_corridor_decision": "pass_live_corridor",
              "thermal_core_corridor_permission": "live_micro_candidate",
              "thermal_core_corridor_score": 92,
              "thermal_core_corridor_price": 0.08,
              "thermal_core_corridor_blockers": []
            }
          ]
        }
        """,
    )
    write_json(early_json, '{"summary": {}}')

    payload = build_payload(corridor_json=corridor_json, early_entry_json=early_json)

    assert payload["summary"]["live_pass"] == 1
    assert payload["rows"][0]["blocker_group"] == "live_ready"
    assert payload["rows"][0]["operator_action"] == "allow_live_micro"


def test_blocker_audit_says_expensive_post_peak_no_needs_earlier_detector(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    early_json = tmp_path / "early.json"
    write_json(
        corridor_json,
        """
        {
          "rows": [
            {
              "icao": "EPWA",
              "city": "Warsaw",
              "side": "NO",
              "bucket_c": 24,
              "thermal_core_label": "post_peak_upper_NO",
              "thermal_core_corridor_decision": "block",
              "thermal_core_corridor_score": 88,
              "thermal_core_corridor_price": 0.58,
              "opportunity_timing": "too_expensive_now",
              "thermal_core_corridor_blockers": ["no_price_above_live_cap:0.580>0.220"]
            }
          ]
        }
        """,
    )
    write_json(early_json, '{"summary": {}}')

    payload = build_payload(corridor_json=corridor_json, early_entry_json=early_json)

    assert payload["summary"]["too_expensive_post_peak_no"] == 1
    assert payload["rows"][0]["blocker_group"] == "no_price_too_expensive"
    assert payload["rows"][0]["operator_action"] == "create_pre_peak_stall_detector"


def test_blocker_audit_marks_review_path_near_miss(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    early_json = tmp_path / "early.json"
    write_json(
        corridor_json,
        """
        {
          "rows": [
            {
              "icao": "EHAM",
              "city": "Amsterdam",
              "side": "NO",
              "bucket_c": 25,
              "thermal_core_label": "post_peak_upper_NO",
              "thermal_core_corridor_decision": "block",
              "thermal_core_corridor_score": 91,
              "thermal_core_corridor_price": 0.18,
              "opportunity_timing": "tradable_now",
              "thermal_core_corridor_blockers": ["review_verdict_not_operator_review:shadow_only"]
            }
          ]
        }
        """,
    )
    write_json(early_json, '{"summary": {}}')

    payload = build_payload(corridor_json=corridor_json, early_entry_json=early_json)

    assert payload["summary"]["near_miss"] == 1
    assert payload["rows"][0]["blocker_group"] == "review_path_shadow"
    assert payload["rows"][0]["urgency"] == "near_miss"


def test_blocker_audit_keeps_fast_warm_as_touch_exit_not_live(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    early_json = tmp_path / "early.json"
    write_json(
        corridor_json,
        """
        {
          "rows": [
            {
              "icao": "LEMD",
              "city": "Madrid",
              "side": "YES",
              "bucket_c": 32,
              "thermal_core_label": "fast_warm_breakout",
              "thermal_core_corridor_decision": "block",
              "thermal_core_corridor_score": 70,
              "thermal_core_corridor_price": 0.09,
              "opportunity_timing": "tradable_now",
              "thermal_core_corridor_blockers": ["review_verdict_not_touch_exit:shadow_only"]
            }
          ]
        }
        """,
    )
    write_json(early_json, '{"summary": {}}')

    payload = build_payload(corridor_json=corridor_json, early_entry_json=early_json)

    assert payload["rows"][0]["blocker_group"] == "fast_warm_touch_exit_not_live"
    assert payload["rows"][0]["operator_action"] == "build_touch_exit_before_live"


def test_blocker_audit_counts_pre_peak_stall_shadow_rows(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    early_json = tmp_path / "early.json"
    write_json(
        corridor_json,
        """
        {
          "rows": [
            {
              "icao": "LEMD",
              "city": "Madrid",
              "side": "NO",
              "bucket_c": 33,
              "thermal_core_label": "pre_peak_stall_upper_NO",
              "thermal_core_corridor_decision": "pass_shadow_corridor",
              "thermal_core_corridor_permission": "shadow_pre_peak_stall",
              "thermal_core_corridor_score": 74,
              "thermal_core_corridor_price": 0.29,
              "opportunity_timing": "tradable_now",
              "thermal_core_corridor_blockers": ["review_verdict_not_pre_peak_stall:shadow_only"]
            }
          ]
        }
        """,
    )
    write_json(early_json, '{"summary": {}}')

    payload = build_payload(corridor_json=corridor_json, early_entry_json=early_json)

    assert payload["summary"]["pre_peak_stall_upper_no_rows"] == 1
    assert payload["summary"]["pre_peak_stall_shadow_rows"] == 1
    assert payload["rows"][0]["blocker_group"] == "pre_peak_stall_shadow_not_live"
    assert payload["rows"][0]["operator_action"] == "collect_pre_peak_stall_closeout"


def test_blocker_audit_marks_expensive_pre_peak_no_as_price_block(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    early_json = tmp_path / "early.json"
    write_json(
        corridor_json,
        """
        {
          "rows": [
            {
              "icao": "ZUUU",
              "city": "Chengdu",
              "side": "NO",
              "bucket_c": 29,
              "thermal_core_label": "pre_peak_stall_upper_NO",
              "thermal_core_corridor_decision": "block",
              "thermal_core_corridor_score": 35,
              "thermal_core_corridor_price": 0.72,
              "fresh_no_price": 0.72,
              "fresh_yes_price": 0.31,
              "polymarket_url": "https://polymarket.com/event/highest-temperature-in-chengdu-on-may-24-2026",
              "thermal_core_corridor_blockers": [
                "review_verdict_not_pre_peak_stall:shadow_only",
                "pre_peak_no_price_above_shadow_cap:0.720>0.350"
              ]
            }
          ]
        }
        """,
    )
    write_json(early_json, '{"summary": {}}')

    payload = build_payload(corridor_json=corridor_json, early_entry_json=early_json)

    assert payload["rows"][0]["blocker_group"] == "no_price_too_expensive"
    assert payload["rows"][0]["operator_action"] == "create_pre_peak_stall_detector"
    assert payload["rows"][0]["fresh_no_price"] == 0.72
    assert payload["rows"][0]["polymarket_url"].endswith("may-24-2026")


def test_blocker_audit_escalates_pre_peak_missing_token_as_urgent_fix(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    early_json = tmp_path / "early.json"
    write_json(
        corridor_json,
        """
        {
          "rows": [
            {
              "icao": "ZUUU",
              "city": "Chengdu",
              "side": "NO",
              "bucket_c": 31,
              "thermal_core_label": "pre_peak_stall_upper_NO",
              "thermal_core_corridor_decision": "block",
              "thermal_core_corridor_score": 44,
              "thermal_core_corridor_price": 0.32,
              "opportunity_timing": "tradable_now",
              "thermal_core_corridor_blockers": ["missing_side_token_id"]
            }
          ]
        }
        """,
    )
    write_json(early_json, '{"summary": {}}')

    payload = build_payload(corridor_json=corridor_json, early_entry_json=early_json)

    assert payload["rows"][0]["blocker_group"] == "mechanics_missing_token"
    assert payload["rows"][0]["urgency"] == "urgent_fix"
    assert payload["rows"][0]["operator_action"] == "fix_market_topology"


def test_blocker_audit_writes_outputs(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    early_json = tmp_path / "early.json"
    output_json = tmp_path / "out.json"
    output_md = tmp_path / "out.md"
    output_csv = tmp_path / "out.csv"
    write_json(corridor_json, '{"rows": []}')
    write_json(early_json, '{"summary": {}}')

    payload = run_thermal_core_blocker_audit(
        corridor_json=corridor_json,
        early_entry_json=early_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
    )

    assert payload["summary"]["rows"] == 0
    assert output_json.exists()
    assert output_md.exists()
    assert output_csv.exists()
