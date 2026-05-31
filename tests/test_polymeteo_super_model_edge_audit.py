from __future__ import annotations

import json
from pathlib import Path

from scripts.polymeteo_super_model_edge_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_super_model_promotes_strong_upper_no_to_shadow_candidate(tmp_path: Path) -> None:
    write_json(
        tmp_path / "thermal_core_live_corridor.json",
        {
            "rows": [
                {
                    "icao": "EHAM",
                    "city": "Amsterdam",
                    "local_date": "2026-05-31",
                    "thermal_core_label": "post_peak_upper_NO",
                    "side": "NO",
                    "bucket_c": 26,
                    "actual_market_bucket": 24,
                    "candidate_no_price": 0.08,
                }
            ]
        },
    )
    write_json(tmp_path / "thermal_core_upper_no_micro_live_corridor.json", {"summary": {"closed": 90, "win_rate_closed": 0.878, "paper_pnl_usd": 3058.94}, "rows": []})
    write_json(tmp_path / "thermal_core_bucket_flip_v2_quote_path_audit.json", {"rows": []})
    write_json(tmp_path / "thermal_core_bucket_flip_strategy_scoreboard.json", {"summary": {"paper_pnl_usd": 100}})
    write_json(tmp_path / "city_passport_matrix.json", {"rows": [{"icao": "EHAM", "local_date": "2026-05-31", "rating": "B", "readiness": "shadow_candidate"}]})
    write_json(
        tmp_path / "polymeteo_2_0_bucket_probabilities_shadow.json",
        {
            "surfaces": [
                {
                    "icao": "EHAM",
                    "local_date": "2026-05-31",
                    "probabilities": {"23": 0.1, "24": 0.35, "25": 0.4, "26": 0.1, "27": 0.05},
                }
            ]
        },
    )
    write_json(tmp_path / "thermal_core_hard_source_drilldown.json", {"rows": []})
    write_json(tmp_path / "live_pool_builder.json", {"rows": []})

    payload = build_payload(analysis_dir=tmp_path, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["summary"]["super_shadow_candidates"] == 1
    row = payload["rows"][0]
    assert row["super_model_verdict"] == "super_shadow_candidate"
    assert row["model_probability"] == 0.85
    assert round(row["edge"], 2) == 0.77


def test_super_model_blocks_hard_source_city_even_with_edge(tmp_path: Path) -> None:
    write_json(
        tmp_path / "thermal_core_live_corridor.json",
        {"rows": [{"icao": "ZUUU", "local_date": "2026-05-31", "thermal_core_label": "post_peak_upper_NO", "side": "NO", "bucket_c": 30, "candidate_no_price": 0.1}]},
    )
    write_json(tmp_path / "thermal_core_upper_no_micro_live_corridor.json", {"summary": {"closed": 90, "win_rate_closed": 0.878, "paper_pnl_usd": 3058.94}, "rows": []})
    write_json(tmp_path / "thermal_core_bucket_flip_v2_quote_path_audit.json", {"rows": []})
    write_json(tmp_path / "thermal_core_bucket_flip_strategy_scoreboard.json", {"summary": {}})
    write_json(tmp_path / "city_passport_matrix.json", {"rows": [{"icao": "ZUUU", "local_date": "2026-05-31", "rating": "C"}]})
    write_json(tmp_path / "polymeteo_2_0_bucket_probabilities_shadow.json", {"surfaces": [{"icao": "ZUUU", "local_date": "2026-05-31", "probabilities": {"27": 0.5, "28": 0.3, "29": 0.1, "30": 0.1}}]})
    write_json(tmp_path / "thermal_core_hard_source_drilldown.json", {"rows": [{"icao": "ZUUU", "live_verdict": "live_blocked"}]})
    write_json(tmp_path / "live_pool_builder.json", {"rows": []})

    payload = build_payload(analysis_dir=tmp_path, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["summary"]["blocked_source"] == 1
    assert payload["rows"][0]["super_model_verdict"] == "blocked_source"


def test_super_model_marks_live_gate_candidate_only_when_existing_pool_allows(tmp_path: Path) -> None:
    write_json(
        tmp_path / "thermal_core_live_corridor.json",
        {"rows": [{"icao": "RJTT", "local_date": "2026-05-31", "thermal_core_label": "post_peak_upper_NO", "side": "NO", "bucket_c": 31, "candidate_no_price": 0.12}]},
    )
    write_json(tmp_path / "thermal_core_upper_no_micro_live_corridor.json", {"summary": {"closed": 90, "win_rate_closed": 0.878, "paper_pnl_usd": 3058.94}, "rows": []})
    write_json(tmp_path / "thermal_core_bucket_flip_v2_quote_path_audit.json", {"rows": []})
    write_json(tmp_path / "thermal_core_bucket_flip_strategy_scoreboard.json", {"summary": {}})
    write_json(tmp_path / "city_passport_matrix.json", {"rows": [{"icao": "RJTT", "local_date": "2026-05-31", "rating": "B"}]})
    write_json(tmp_path / "polymeteo_2_0_bucket_probabilities_shadow.json", {"surfaces": [{"icao": "RJTT", "local_date": "2026-05-31", "probabilities": {"28": 0.45, "29": 0.35, "30": 0.1, "31": 0.1}}]})
    write_json(tmp_path / "thermal_core_hard_source_drilldown.json", {"rows": []})
    write_json(tmp_path / "live_pool_builder.json", {"rows": [{"icao": "RJTT", "local_date": "2026-05-31", "router_strategy": "post_peak_upper_NO", "router_permission": "auto_live_allowed"}]})

    payload = build_payload(analysis_dir=tmp_path, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["summary"]["live_gate_candidates"] == 1
    assert payload["rows"][0]["super_model_verdict"] == "live_gate_candidate"


def test_super_model_uses_weather_core_inferred_probability_when_surface_missing(tmp_path: Path) -> None:
    write_json(
        tmp_path / "thermal_core_live_corridor.json",
        {
            "rows": [
                {
                    "icao": "RKSI",
                    "city": "Seoul",
                    "local_date": "2026-05-31",
                    "thermal_core_label": "post_peak_upper_NO",
                    "side": "NO",
                    "bucket_c": 28,
                    "actual_market_bucket": 27,
                    "candidate_no_price": 0.18,
                }
            ]
        },
    )
    write_json(tmp_path / "thermal_core_upper_no_micro_live_corridor.json", {"summary": {"closed": 90, "win_rate_closed": 0.878, "paper_pnl_usd": 3058.94}, "rows": []})
    write_json(tmp_path / "thermal_core_bucket_flip_v2_quote_path_audit.json", {"rows": []})
    write_json(tmp_path / "thermal_core_bucket_flip_strategy_scoreboard.json", {"summary": {}})
    write_json(
        tmp_path / "city_passport_matrix.json",
        {
            "rows": [
                {
                    "icao": "RKSI",
                    "local_date": "2026-05-31",
                    "rating": "B",
                    "readiness": "shadow_candidate",
                    "actual_bucket": 27,
                    "expected_remaining_gain_c": 0.1,
                    "router_phase": "post_peak_stall",
                }
            ]
        },
    )
    write_json(tmp_path / "polymeteo_2_0_bucket_probabilities_shadow.json", {"surfaces": []})
    write_json(tmp_path / "thermal_core_hard_source_drilldown.json", {"rows": []})
    write_json(tmp_path / "live_pool_builder.json", {"rows": []})

    payload = build_payload(analysis_dir=tmp_path, generated_at_utc="2026-05-31T00:00:00+00:00")

    assert payload["summary"]["weather_core_watch_candidates"] == 1
    row = payload["rows"][0]
    assert row["super_model_verdict"] == "weather_core_watch_candidate"
    assert row["model_probability_source"] == "weather_core_inferred_upper_no"
    assert row["model_probability"] > 0.72
