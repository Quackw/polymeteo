from __future__ import annotations

import json
from pathlib import Path

from scripts import bucket_ladder_health_board as blhb


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_bucket_ladder_health_board_marks_healthy_city(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    write_json(
        probability,
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "city": "Shenzhen",
                    "local_date": "2026-06-03",
                    "market_unit": "C",
                    "probabilities": {"33": 0.2, "34": 0.5, "35": 0.3},
                }
            ]
        },
    )
    write_json(
        cvm,
        {
            "rows": [
                {"icao": "ZGSZ", "local_date": "2026-06-03", "bucket": 33, "market_verdict": "core_market_fair", "market_yes_price": 0.2},
                {"icao": "ZGSZ", "local_date": "2026-06-03", "bucket": 34, "market_verdict": "core_market_fair", "market_yes_price": 0.5},
                {"icao": "ZGSZ", "local_date": "2026-06-03", "bucket": 35, "market_verdict": "core_market_fair", "market_yes_price": 0.3},
            ]
        },
    )
    write_json(coverage, {"rows": []})
    write_json(source, {"rows": [{"icao": "ZGSZ", "category": "late_not_source_repair"}]})

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        generated_at_utc="2026-06-03T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["surface_status"] == "surface_ok"
    assert row["quote_status"] == "quote_ok"
    assert row["evidence_status"] == "evidence_ok"
    assert row["action"] == "watch_ok"


def test_bucket_ladder_health_board_prioritizes_quote_and_market_gaps(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    write_json(
        probability,
        {
            "rows": [
                {"icao": "KORD", "city": "Chicago", "local_date": "2026-06-03", "probabilities": {"78": 0.2, "79": 0.5, "80": 0.3}},
                {"icao": "ZGSZ", "city": "Shenzhen", "local_date": "2026-06-03", "probabilities": {"33": 0.2, "34": 0.5, "35": 0.3}},
            ]
        },
    )
    write_json(
        cvm,
        {
            "rows": [
                {"icao": "KORD", "local_date": "2026-06-03", "bucket": 79, "market_verdict": "missing_market_quote"},
                {"icao": "ZGSZ", "local_date": "2026-06-03", "bucket": 34, "market_verdict": "core_context_only", "market_yes_price": 0.999},
            ]
        },
    )
    write_json(
        coverage,
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "local_date": "2026-06-03",
                    "bucket_c": 34,
                    "coverage_status": "missing_winning_bucket",
                }
            ]
        },
    )
    write_json(source, {"rows": []})

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        generated_at_utc="2026-06-03T00:00:00+00:00",
    )

    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["KORD"]["action"] == "repair_quote_coverage"
    assert by_icao["KORD"]["missing_quote_buckets"] == [78, 79, 80]
    assert by_icao["ZGSZ"]["action"] == "repair_market_bucket_coverage"
    assert by_icao["ZGSZ"]["priority"] == "P0"


def test_bucket_ladder_health_board_demotes_gap_when_core_advanced_to_newer_surface(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    write_json(
        probability,
        {
            "rows": [
                {"icao": "ZGSZ", "city": "Shenzhen", "local_date": "2026-06-04", "probabilities": {"33": 0.2, "34": 0.5, "35": 0.3}},
            ]
        },
    )
    write_json(cvm, {"rows": []})
    write_json(
        coverage,
        {
            "rows": [
                {
                    "icao": "ZGSZ",
                    "local_date": "2026-06-03",
                    "bucket_c": 34,
                    "coverage_status": "missing_winning_bucket",
                }
            ]
        },
    )
    write_json(source, {"rows": []})

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        generated_at_utc="2026-06-03T17:00:00+00:00",
    )

    by_key = {(row["icao"], row["local_date"]): row for row in payload["rows"]}
    gap = by_key[("ZGSZ", "2026-06-03")]
    assert gap["action"] == "backfill_market_bucket_coverage_lesson"
    assert gap["priority"] == "P2"
    assert gap["latest_surface_date"] == "2026-06-04"


def test_bucket_ladder_health_board_tracks_source_limits(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    write_json(probability, {"rows": []})
    write_json(cvm, {"rows": []})
    write_json(coverage, {"rows": []})
    write_json(source, {"rows": [{"icao": "RPLL", "city": "Manila", "category": "runtime_repair_active"}]})

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        generated_at_utc="2026-06-03T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_status"] == "source_runtime_repair"
    assert row["action"] == "repair_source_runtime"


def test_bucket_ladder_health_board_verifies_unknown_quotes(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    write_json(
        probability,
        {"rows": [{"icao": "KORD", "city": "Chicago", "local_date": "2026-06-03", "probabilities": {"85": 0.2, "86": 0.5, "87": 0.3}}]},
    )
    write_json(cvm, {"rows": []})
    write_json(coverage, {"rows": []})
    write_json(source, {"rows": []})

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        generated_at_utc="2026-06-03T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["quote_status"] == "quote_unknown"
    assert row["action"] == "verify_quote_coverage"
