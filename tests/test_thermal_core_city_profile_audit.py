from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_city_profile_audit import build_payload, run_thermal_core_city_profile_audit


def test_city_profile_audit_classifies_plateau_and_weather(tmp_path: Path) -> None:
    source = tmp_path / "corridor.json"
    source.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "city": "Paris",
                        "icao": "LFPB",
                        "local_date": "2026-05-22",
                        "thermal_core_actual_temp_age_min": 4,
                        "thermal_core_label": "confirmed_bucket_lag",
                        "thermal_core_class": "slow_warm+post_peak_stall",
                        "thermal_core_corridor_decision": "pass_live_corridor",
                        "thermal_core_corridor_permission": "live_micro_candidate",
                        "thermal_core_current_c": 28,
                        "thermal_core_day_max_c": 28,
                        "thermal_core_expected_remaining_gain_c": 0.2,
                        "thermal_core_peak_hour": 15.0,
                        "thermal_core_peak_local": "15:00",
                        "thermal_core_post_peak_stall_h": 1.2,
                        "thermal_core_warm_rate_60m_c_h": 0.1,
                        "thermal_core_weather_condition": "FEW, wind 4kt",
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = build_payload(input_json=source, generated_at_utc="2026-05-22T12:00:00+00:00")

    row = payload["rows"][0]
    assert row["profile"] == "marine/coastal brake"
    assert row["phase"] == "spent_or_plateau"
    assert row["plateau_proof"] == "strong_plateau_proof"
    assert "sun_support" in row["weather_modifiers"]
    assert row["action"] == "paper_or_live_review_confirmed_lag"


def test_city_profile_audit_writes_reports(tmp_path: Path) -> None:
    source = tmp_path / "corridor.json"
    out_json = tmp_path / "out.json"
    out_md = tmp_path / "out.md"
    out_csv = tmp_path / "out.csv"
    source.write_text('{"rows":[]}', encoding="utf-8")

    payload = run_thermal_core_city_profile_audit(
        input_json=source,
        output_json=out_json,
        output_md=out_md,
        output_csv=out_csv,
    )

    assert payload["summary"]["cities"] == 0
    assert out_json.exists()
    assert out_md.exists()
    assert out_csv.exists()
