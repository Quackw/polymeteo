from __future__ import annotations

import json
from pathlib import Path

from scripts import core_error_board as ceb


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_core_error_board_flags_forward_false_positive(tmp_path: Path) -> None:
    conf = tmp_path / "conf.json"
    bucket = tmp_path / "bucket.json"
    market = tmp_path / "market.json"
    forward = tmp_path / "forward.json"
    write_json(conf, {"rows": [{"icao": "CYYZ", "city": "Toronto", "core_confidence": "core_confidence_medium", "core_confidence_score": 55}]})
    write_json(bucket, {"rows": [{"icao": "CYYZ", "bucket_posture": "best_bucket_watch", "probability_method": "herbie_probability_surface", "best_probability": 0.4}]})
    write_json(market, {"rows": []})
    write_json(forward, {"rows": [{"icao": "CYYZ", "outcome": "forward_core_died", "core_minus_yes_edge": 0.18}]})

    payload = ceb.build_payload(core_confidence_json=conf, bucket_probability_json=bucket, core_vs_market_json=market, forward_core_json=forward)

    assert payload["summary"]["by_error_type"]["forward_core_false_positive"] == 1
    row = payload["rows"][0]
    assert row["severity"] == "high"
    assert row["source_layer"] == "forward"


def test_core_error_board_flags_source_and_context(tmp_path: Path) -> None:
    conf = tmp_path / "conf.json"
    bucket = tmp_path / "bucket.json"
    market = tmp_path / "market.json"
    forward = tmp_path / "forward.json"
    write_json(conf, {"rows": [{"icao": "KDAL", "core_confidence": "core_blocked_source", "core_confidence_score": 0}]})
    write_json(bucket, {"rows": [{"icao": "KDAL", "bucket_posture": "probability_missing"}]})
    write_json(market, {"rows": [{"icao": "KDAL", "market_verdict": "missing_market_quote"}]})
    write_json(forward, {"rows": []})

    payload = ceb.build_payload(core_confidence_json=conf, bucket_probability_json=bucket, core_vs_market_json=market, forward_core_json=forward)

    types = {row["error_type"] for row in payload["rows"]}
    assert "source_blocks_core" in types
    assert "missing_bucket_probability" in types
    assert "missing_market_quote_for_core_bucket" in types


def test_core_error_board_no_errors_for_clean_high_confidence(tmp_path: Path) -> None:
    conf = tmp_path / "conf.json"
    bucket = tmp_path / "bucket.json"
    market = tmp_path / "market.json"
    forward = tmp_path / "forward.json"
    write_json(conf, {"rows": [{"icao": "NZWN", "core_confidence": "core_confidence_high", "core_confidence_score": 90, "weather_trust_verdict": "supports_early_heating_path"}]})
    write_json(bucket, {"rows": [{"icao": "NZWN", "bucket_posture": "strong_bucket_focus", "probability_method": "herbie_probability_surface", "best_probability": 0.55}]})
    write_json(market, {"rows": [{"icao": "NZWN", "market_verdict": "core_market_edge_watch"}]})
    write_json(forward, {"rows": [{"icao": "NZWN", "outcome": "pending_quote_path"}]})

    payload = ceb.build_payload(core_confidence_json=conf, bucket_probability_json=bucket, core_vs_market_json=market, forward_core_json=forward)

    assert payload["summary"]["by_error_type"] == {"forward_core_pending": 1}


def test_core_error_board_flags_stale_herbie_probability_surface(tmp_path: Path) -> None:
    conf = tmp_path / "conf.json"
    bucket = tmp_path / "bucket.json"
    market = tmp_path / "market.json"
    forward = tmp_path / "forward.json"
    write_json(conf, {"rows": [{"icao": "LTFM", "core_confidence": "core_confidence_medium", "core_confidence_score": 55}]})
    write_json(
        bucket,
        {
            "rows": [
                {
                    "icao": "LTFM",
                    "bucket_posture": "best_bucket_watch",
                    "probability_method": "fallback_forecast_bucket_normal",
                    "herbie_surface_status": "stale_local_date_available",
                    "best_probability": 0.4,
                }
            ]
        },
    )
    write_json(market, {"rows": []})
    write_json(forward, {"rows": []})

    payload = ceb.build_payload(core_confidence_json=conf, bucket_probability_json=bucket, core_vs_market_json=market, forward_core_json=forward)

    types = {row["error_type"] for row in payload["rows"]}
    assert "stale_herbie_probability_surface" in types
