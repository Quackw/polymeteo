from __future__ import annotations

from pathlib import Path

from scripts.thermal_core_early_entry_audit import build_payload, run_thermal_core_early_entry_audit


def write_json(path: Path, text: str) -> None:
    path.write_text(text.strip() + "\n", encoding="utf-8")


def test_passed_live_corridor_becomes_live_review_candidate(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    closeout_json = tmp_path / "closeout.json"
    write_json(
        corridor_json,
        """
        {
          "rows": [
            {
              "icao": "LFPB",
              "city": "Paris",
              "local_date": "2026-05-21",
              "side": "NO",
              "bucket_c": 25,
              "thermal_core_label": "post_peak_upper_NO",
              "thermal_core_corridor_decision": "pass_live_corridor",
              "thermal_core_corridor_permission": "live_micro_candidate",
              "thermal_core_corridor_score": 91,
              "thermal_core_corridor_price": 0.08,
              "opportunity_timing": "tradable_now",
              "thermal_core_corridor_blockers": []
            }
          ]
        }
        """,
    )
    write_json(closeout_json, '{"rows": []}')

    payload = build_payload(corridor_json=corridor_json, closeout_json=closeout_json)

    assert payload["summary"]["candidate_for_live_review"] == 1
    assert payload["rows"][0]["recommendation"] == "candidate_for_live_review"


def test_tradable_post_peak_no_with_review_block_gets_review_path_fix(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    closeout_json = tmp_path / "closeout.json"
    write_json(
        corridor_json,
        """
        {
          "rows": [
            {
              "icao": "OMDB",
              "city": "Dubai",
              "local_date": "2026-05-21",
              "side": "NO",
              "bucket_c": 42,
              "thermal_core_label": "post_peak_upper_NO",
              "thermal_core_corridor_decision": "block",
              "thermal_core_corridor_score": 88,
              "thermal_core_corridor_price": 0.09,
              "opportunity_timing": "tradable_now",
              "thermal_core_corridor_blockers": ["review_verdict_not_operator_review:shadow_only"]
            }
          ]
        }
        """,
    )
    write_json(closeout_json, '{"rows": []}')

    payload = build_payload(corridor_json=corridor_json, closeout_json=closeout_json)

    assert payload["summary"]["fix_review_path_before_live"] == 1
    assert payload["rows"][0]["recommendation"] == "fix_review_path_before_live"


def test_missing_token_is_mechanics_fix_not_live_candidate(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    closeout_json = tmp_path / "closeout.json"
    write_json(
        corridor_json,
        """
        {
          "rows": [
            {
              "icao": "ZSPD",
              "city": "Shanghai",
              "local_date": "2026-05-21",
              "side": "NO",
              "bucket_c": 26,
              "thermal_core_label": "post_peak_upper_NO",
              "thermal_core_corridor_decision": "block",
              "thermal_core_corridor_score": 90,
              "thermal_core_corridor_price": 0.05,
              "opportunity_timing": "tradable_now",
              "thermal_core_corridor_blockers": ["missing_side_token_id"]
            }
          ]
        }
        """,
    )
    write_json(closeout_json, '{"rows": []}')

    payload = build_payload(corridor_json=corridor_json, closeout_json=closeout_json)

    assert payload["summary"]["fix_mechanics_before_live"] == 1
    assert payload["rows"][0]["recommendation"] == "fix_mechanics_before_live"


def test_too_late_repricing_is_learning_only(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    closeout_json = tmp_path / "closeout.json"
    write_json(
        corridor_json,
        """
        {
          "rows": [
            {
              "icao": "RKSI",
              "city": "Seoul",
              "local_date": "2026-05-21",
              "side": "NO",
              "bucket_c": 21,
              "thermal_core_label": "post_peak_upper_NO",
              "thermal_core_corridor_decision": "block",
              "thermal_core_corridor_score": 85,
              "thermal_core_corridor_price": 0.001,
              "opportunity_timing": "missed_repricing_too_late",
              "thermal_core_corridor_blockers": ["price_below_tick:0.001<0.010"]
            }
          ]
        }
        """,
    )
    write_json(closeout_json, '{"rows": []}')

    payload = build_payload(corridor_json=corridor_json, closeout_json=closeout_json)

    assert payload["summary"]["missed_opportunity_learn_only"] == 1
    assert payload["rows"][0]["recommendation"] == "missed_opportunity_learn_only"


def test_too_late_fast_warm_is_also_counted_as_missed_opportunity(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    closeout_json = tmp_path / "closeout.json"
    write_json(
        corridor_json,
        """
        {
          "rows": [
            {
              "icao": "EDDM",
              "city": "Munich",
              "local_date": "2026-05-21",
              "side": "YES",
              "bucket_c": 22,
              "thermal_core_label": "fast_warm_breakout",
              "thermal_core_corridor_decision": "block",
              "thermal_core_corridor_score": 70,
              "thermal_core_corridor_price": 0.002,
              "opportunity_timing": "missed_repricing_too_late",
              "thermal_core_corridor_blockers": ["price_below_tick:0.002<0.010"]
            }
          ]
        }
        """,
    )
    write_json(closeout_json, '{"rows": []}')

    payload = build_payload(corridor_json=corridor_json, closeout_json=closeout_json)

    assert payload["summary"]["missed_opportunity_learn_only"] == 1
    assert payload["rows"][0]["recommendation"] == "missed_opportunity_learn_only"


def test_stale_corridor_snapshot_is_historical_not_active_missed(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    closeout_json = tmp_path / "closeout.json"
    write_json(
        corridor_json,
        """
        {
          "generated_at_utc": "2026-05-21T06:00:00+00:00",
          "rows": [
            {
              "icao": "RKSI",
              "city": "Seoul",
              "local_date": "2026-05-21",
              "side": "NO",
              "bucket_c": 21,
              "thermal_core_label": "post_peak_upper_NO",
              "thermal_core_corridor_decision": "block",
              "thermal_core_corridor_score": 85,
              "thermal_core_corridor_price": 0.001,
              "opportunity_timing": "missed_repricing_too_late",
              "thermal_core_corridor_blockers": ["price_below_tick:0.001<0.010"]
            }
          ]
        }
        """,
    )
    write_json(closeout_json, '{"rows": []}')

    payload = build_payload(
        corridor_json=corridor_json,
        closeout_json=closeout_json,
        generated_at_utc="2026-05-23T07:00:00+00:00",
    )

    assert payload["source_status"]["thermal_core_live_corridor_stale"] is True
    assert payload["summary"]["missed_opportunity_learn_only"] == 0
    assert payload["summary"]["historical_learn_only"] == 1
    assert payload["rows"][0]["opportunity_timing"] == "historical_source_snapshot"
    assert payload["rows"][0]["recommendation"] == "historical_learn_only"


def test_historical_row_date_is_not_active_missed_even_with_fresh_corridor(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    closeout_json = tmp_path / "closeout.json"
    write_json(
        corridor_json,
        """
        {
          "generated_at_utc": "2026-06-24T06:00:00+00:00",
          "rows": [
            {
              "icao": "RJTT",
              "city": "Tokyo",
              "local_date": "2026-05-28",
              "side": "YES",
              "bucket_c": 24,
              "thermal_core_label": "yes_ladder_hot",
              "thermal_core_corridor_decision": "block",
              "thermal_core_corridor_score": 80,
              "thermal_core_corridor_price": 0.0005,
              "opportunity_timing": "missed_repricing_too_late",
              "thermal_core_corridor_blockers": ["price_below_tick:0.001<0.010"]
            }
          ]
        }
        """,
    )
    write_json(closeout_json, '{"rows": []}')

    payload = build_payload(
        corridor_json=corridor_json,
        closeout_json=closeout_json,
        generated_at_utc="2026-06-24T07:00:00+00:00",
    )

    assert payload["source_status"]["thermal_core_live_corridor_stale"] is False
    assert payload["summary"]["missed_opportunity_learn_only"] == 0
    assert payload["summary"]["historical_learn_only"] == 1
    assert payload["summary"]["historical_local_date"] == 1
    assert payload["rows"][0]["opportunity_timing"] == "historical_local_date"


def test_pre_peak_stall_no_gets_shadow_review_not_live(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    closeout_json = tmp_path / "closeout.json"
    write_json(
        corridor_json,
        """
        {
          "rows": [
            {
              "icao": "LEMD",
              "city": "Madrid",
              "local_date": "2026-05-22",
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
    write_json(closeout_json, '{"rows": []}')

    payload = build_payload(corridor_json=corridor_json, closeout_json=closeout_json)

    assert payload["summary"]["pre_peak_stall_shadow_review"] == 1
    assert payload["rows"][0]["recommendation"] == "pre_peak_stall_shadow_review"
    assert payload["rows"][0]["price_cap"] == 0.35


def test_audit_writes_json_markdown_and_csv(tmp_path: Path) -> None:
    corridor_json = tmp_path / "corridor.json"
    closeout_json = tmp_path / "closeout.json"
    output_json = tmp_path / "audit.json"
    output_md = tmp_path / "audit.md"
    output_csv = tmp_path / "audit.csv"
    write_json(corridor_json, '{"rows": []}')
    write_json(closeout_json, '{"rows": []}')

    payload = run_thermal_core_early_entry_audit(
        corridor_json=corridor_json,
        closeout_json=closeout_json,
        output_json=output_json,
        output_md=output_md,
        output_csv=output_csv,
    )

    assert payload["summary"]["rows"] == 0
    assert output_json.exists()
    assert output_md.exists()
    assert output_csv.exists()
