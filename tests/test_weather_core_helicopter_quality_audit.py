from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_core_helicopter_quality_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_quality_audit_promotes_clean_low_entry_helicopter(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence.json"
    passport = tmp_path / "passport.json"
    promotion = tmp_path / "promotion.json"
    write_json(
        evidence,
        {
            "rows": [
                {
                    "evidence_id": "rksi-yes-27",
                    "icao": "RKSI",
                    "city": "Seoul",
                    "local_date": "2026-05-31",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 27,
                    "source_grade": "B",
                    "city_readiness": "watch_shadow",
                    "outcome": "helicopter",
                    "entry_price_used": 0.18,
                    "max_future_price": 0.99,
                    "move_from_entry_to_max": 0.81,
                    "future_quote_points": 8,
                }
            ]
        },
    )
    write_json(passport, {"rows": [{"icao": "RKSI", "city": "Seoul", "rating": "B"}]})
    write_json(
        promotion,
        {
            "rows": [
                {
                    "icao": "RKSI",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "promotion_bucket": "paper_first_candidate",
                }
            ]
        },
    )

    payload = build_payload(
        evidence_json=evidence,
        passport_json=passport,
        promotion_json=promotion,
        generated_at_utc="2026-06-01T00:00:00+00:00",
    )

    assert payload["summary"]["helicopter_rows"] == 1
    assert payload["summary"]["paper_to_micro_live_candidate_rows"] == 1
    row = payload["rows"][0]
    assert row["quality_verdict"] == "paper_to_micro_live_candidate"
    assert row["quality_blockers"] == []
    assert row["entry_band"] == "excellent_under_0_20"


def test_quality_audit_keeps_c_source_expensive_entry_shadow_first(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence.json"
    passport = tmp_path / "passport.json"
    promotion = tmp_path / "promotion.json"
    write_json(
        evidence,
        {
            "rows": [
                {
                    "evidence_id": "ltac-yes-17",
                    "icao": "LTAC",
                    "city": "Ankara",
                    "local_date": "2026-05-31",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "bucket_c": 17,
                    "source_grade": "C",
                    "city_readiness": "watch_shadow",
                    "outcome": "helicopter",
                    "entry_price_used": 0.31,
                    "max_future_price": 0.94,
                    "move_from_entry_to_max": 0.63,
                    "future_quote_points": 5,
                }
            ]
        },
    )
    write_json(passport, {"rows": [{"icao": "LTAC", "city": "Ankara", "rating": "C"}]})
    write_json(promotion, {"rows": []})

    payload = build_payload(
        evidence_json=evidence,
        passport_json=passport,
        promotion_json=promotion,
        generated_at_utc="2026-06-01T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["quality_verdict"] == "watch_priority"
    assert "entry_watch_only_above_0_25" in row["quality_blockers"]
    assert "source_grade_C_shadow_first" in row["quality_blockers"]
    assert payload["summary"]["paper_to_micro_live_candidate_rows"] == 0


def test_quality_audit_keeps_sub_tick_dust_as_training_only(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence.json"
    passport = tmp_path / "passport.json"
    promotion = tmp_path / "promotion.json"
    write_json(
        evidence,
        {
            "rows": [
                {
                    "evidence_id": "dust",
                    "icao": "RJTT",
                    "city": "Tokyo",
                    "strategy": "pre_peak_stall_upper_NO",
                    "side": "NO",
                    "bucket_c": 27,
                    "source_grade": "B",
                    "city_readiness": "watch_shadow",
                    "outcome": "helicopter",
                    "entry_price_used": 0.002,
                    "max_future_price": 0.99,
                    "move_from_entry_to_max": 0.988,
                    "future_quote_points": 10,
                }
            ]
        },
    )
    write_json(passport, {"rows": [{"icao": "RJTT", "city": "Tokyo", "rating": "B"}]})
    write_json(promotion, {"rows": []})

    payload = build_payload(evidence_json=evidence, passport_json=passport, promotion_json=promotion)

    row = payload["rows"][0]
    assert row["quality_verdict"] == "training_only"
    assert row["entry_band"] == "sub_tick_dust"
    assert "sub_tick_dust" in row["quality_blockers"]
