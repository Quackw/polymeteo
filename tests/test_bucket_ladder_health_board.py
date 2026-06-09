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


def test_bucket_ladder_health_board_marks_quote_date_gap_as_refresh_not_p0(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    write_json(
        probability,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "city": "Toronto",
                    "local_date": "2026-06-09",
                    "probabilities": {"21": 0.24, "22": 0.36, "23": 0.24},
                    "bucket_roles": {
                        "22": {"roles": ["forecast_target"], "support": ["model_tmax"]},
                    },
                }
            ]
        },
    )
    write_json(
        cvm,
        {
            "rows": [
                {
                    "icao": "CYYZ",
                    "local_date": "2026-06-09",
                    "bucket": 22,
                    "market_verdict": "market_quote_date_gap",
                    "quote_cache_latest_date": "2026-06-08",
                }
            ]
        },
    )
    write_json(coverage, {"rows": []})
    write_json(source, {"rows": []})

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        generated_at_utc="2026-06-09T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert row["action"] == "refresh_current_market_quotes"
    assert row["quote_status"] == "quote_date_gap"
    assert row["missing_quote_buckets"] == []
    assert row["quote_date_gap_buckets"] == [22]
    assert row["quote_cache_latest_date"] == "2026-06-08"


def test_bucket_ladder_health_board_demotes_noncritical_tail_quote_gap(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    write_json(
        probability,
        {
            "rows": [
                {
                    "icao": "LEMD",
                    "city": "Madrid",
                    "local_date": "2026-06-04",
                    "probabilities": {"26": 0.078, "27": 0.244, "28": 0.356, "29": 0.244, "30": 0.078},
                    "bucket_roles": {
                        "26": {"roles": ["tail_noise"], "support": ["surface_shape"]},
                        "27": {"roles": ["neighbor_noise"], "support": ["surface_shape"]},
                        "28": {"roles": ["forecast_target"], "support": ["model_tmax"]},
                        "29": {"roles": ["neighbor_noise"], "support": ["surface_shape"]},
                        "30": {"roles": ["observed_day_max"], "support": ["temperature_trace"]},
                    },
                }
            ]
        },
    )
    write_json(
        cvm,
        {
            "rows": [
                {"icao": "LEMD", "local_date": "2026-06-04", "bucket": 26, "market_verdict": "missing_market_quote"},
                {"icao": "LEMD", "local_date": "2026-06-04", "bucket": 27, "market_yes_price": 0.1},
                {"icao": "LEMD", "local_date": "2026-06-04", "bucket": 28, "market_yes_price": 0.5},
                {"icao": "LEMD", "local_date": "2026-06-04", "bucket": 29, "market_yes_price": 0.3},
                {"icao": "LEMD", "local_date": "2026-06-04", "bucket": 30, "market_yes_price": 0.1},
            ]
        },
    )
    write_json(coverage, {"rows": []})
    write_json(source, {"rows": []})

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert row["action"] == "verify_noncritical_quote_coverage"
    assert row["quote_coverage_scope"] == "tail_gap"
    assert row["critical_missing_quote_buckets"] == []


def test_bucket_ladder_health_board_keeps_critical_quote_gap_as_repair(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    write_json(
        probability,
        {
            "rows": [
                {
                    "icao": "KSFO",
                    "city": "San Francisco",
                    "local_date": "2026-06-04",
                    "probabilities": {"67": 0.133, "68": 0.628, "69": 0.209},
                    "bucket_roles": {
                        "67": {"roles": ["neighbor_noise"], "support": ["surface_shape"]},
                        "68": {"roles": ["current_trace", "observed_day_max"], "support": ["temperature_trace"]},
                        "69": {"roles": ["next_threshold"], "support": ["heating_path_threshold"]},
                    },
                }
            ]
        },
    )
    write_json(
        cvm,
        {
            "rows": [
                {"icao": "KSFO", "local_date": "2026-06-04", "bucket": 67, "market_yes_price": 0.2},
                {"icao": "KSFO", "local_date": "2026-06-04", "bucket": 68, "market_verdict": "missing_market_quote"},
                {"icao": "KSFO", "local_date": "2026-06-04", "bucket": 69, "market_yes_price": 0.3},
            ]
        },
    )
    write_json(coverage, {"rows": []})
    write_json(source, {"rows": []})

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["priority"] == "P1"
    assert row["action"] == "repair_partial_quote_coverage"
    assert row["quote_coverage_scope"] == "critical_gap"
    assert row["critical_missing_quote_buckets"] == [68]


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


def test_bucket_ladder_health_board_demotes_clean_sample_collection_when_surface_and_quotes_are_usable(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    write_json(
        probability,
        {
            "rows": [
                {
                    "icao": "KATL",
                    "city": "Atlanta",
                    "local_date": "2026-06-06",
                    "market_unit": "F",
                    "probabilities": {"75": 0.65, "76": 0.30, "77": 0.05},
                    "heating_path": "accelerating",
                }
            ]
        },
    )
    write_json(
        cvm,
        {
            "rows": [
                {"icao": "KATL", "local_date": "2026-06-06", "bucket": 75, "market_yes_price": 0.5},
                {"icao": "KATL", "local_date": "2026-06-06", "bucket": 76, "market_yes_price": 0.3},
                {"icao": "KATL", "local_date": "2026-06-06", "bucket": 77, "market_yes_price": 0.2},
            ]
        },
    )
    write_json(coverage, {"rows": []})
    write_json(source, {"rows": [{"icao": "KATL", "category": "clean_sample_collection"}]})

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        generated_at_utc="2026-06-06T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_status"] == "source_ok"
    assert row["quote_status"] == "quote_ok"
    assert row["surface_status"] == "surface_ok"
    assert row["action"] == "watch_ok"
    assert row["priority"] == "P2"
    assert payload["summary"]["clean_sample_icaos"] == []


def test_bucket_ladder_health_board_demotes_late_quote_coverage_to_p2(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    write_json(
        probability,
        {
            "rows": [
                {
                    "icao": "ZSQD",
                    "city": "Qingdao",
                    "local_date": "2026-06-05",
                    "market_unit": "C",
                    "probabilities": {"25": 0.23, "26": 0.55, "27": 0.18},
                    "heating_path": "peak_locked",
                }
            ]
        },
    )
    write_json(cvm, {"rows": []})
    write_json(coverage, {"rows": []})
    write_json(source, {"rows": [{"icao": "ZSQD", "category": "late_not_source_repair"}]})

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        generated_at_utc="2026-06-06T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_status"] == "source_late_context"
    assert row["quote_status"] == "quote_unknown"
    assert row["action"] == "verify_quote_coverage"
    assert row["priority"] == "P2"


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


def test_bucket_ladder_health_board_uses_clearance_to_clear_stale_source_tail(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    clearance = tmp_path / "clearance.json"
    write_json(
        probability,
        {
            "rows": [
                {
                    "icao": "FACT",
                    "city": "Cape Town",
                    "local_date": "2026-06-04",
                    "probabilities": {"17": 0.2, "18": 0.5, "19": 0.3},
                }
            ]
        },
    )
    write_json(
        cvm,
        {
            "rows": [
                {"icao": "FACT", "local_date": "2026-06-04", "bucket": 17, "market_verdict": "core_market_fair", "market_yes_price": 0.2},
                {"icao": "FACT", "local_date": "2026-06-04", "bucket": 18, "market_verdict": "core_market_fair", "market_yes_price": 0.5},
                {"icao": "FACT", "local_date": "2026-06-04", "bucket": 19, "market_verdict": "core_market_fair", "market_yes_price": 0.3},
            ]
        },
    )
    write_json(coverage, {"rows": []})
    write_json(source, {"rows": [{"icao": "FACT", "city": "Cape Town", "category": "clean_sample_collection"}]})
    write_json(clearance, {"rows": [{"icao": "FACT", "clearance_verdict": "clear_to_watch"}]})

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        source_clearance_json=clearance,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_status"] == "source_ok"
    assert row["source_clearance_verdict"] == "clear_to_watch"
    assert row["action"] == "watch_ok"


def test_bucket_ladder_health_board_does_not_let_stale_clearance_override_current_source_block(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    clearance = tmp_path / "clearance.json"
    write_json(
        probability,
        {
            "rows": [
                {
                    "icao": "RPLL",
                    "city": "Manila",
                    "local_date": "2026-06-05",
                    "probabilities": {"27": 0.2, "28": 0.3, "29": 0.5},
                }
            ]
        },
    )
    write_json(
        cvm,
        {
            "rows": [
                {"icao": "RPLL", "local_date": "2026-06-05", "bucket": 27, "market_verdict": "core_market_fair", "market_yes_price": 0.2},
                {"icao": "RPLL", "local_date": "2026-06-05", "bucket": 28, "market_verdict": "core_market_fair", "market_yes_price": 0.3},
                {"icao": "RPLL", "local_date": "2026-06-05", "bucket": 29, "market_verdict": "core_market_fair", "market_yes_price": 0.5},
            ]
        },
    )
    write_json(coverage, {"rows": []})
    write_json(source, {"rows": [{"icao": "RPLL", "city": "Manila", "category": "stale_clearance_current_source_block"}]})
    write_json(clearance, {"rows": [{"icao": "RPLL", "clearance_verdict": "clear_to_watch"}]})

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        source_clearance_json=clearance,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_status"] == "source_evidence_watch"
    assert row["source_clearance_verdict"] == "clear_to_watch"
    assert row["action"] == "collect_source_evidence"
    assert row["priority"] == "P1"


def test_bucket_ladder_health_board_clears_persisted_stale_clearance_tail(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    clearance = tmp_path / "clearance.json"
    write_json(
        probability,
        {
            "rows": [
                {
                    "icao": "RPLL",
                    "city": "Manila",
                    "local_date": "2026-06-05",
                    "heating_path": "accelerating",
                    "probabilities": {"29": 0.1, "30": 0.55, "31": 0.2, "32": 0.13},
                }
            ]
        },
    )
    write_json(
        cvm,
        {
            "rows": [
                {"icao": "RPLL", "local_date": "2026-06-05", "bucket": 29, "market_verdict": "core_market_fair", "market_yes_price": 0.1},
                {"icao": "RPLL", "local_date": "2026-06-05", "bucket": 30, "market_verdict": "core_market_fair", "market_yes_price": 0.55},
                {"icao": "RPLL", "local_date": "2026-06-05", "bucket": 31, "market_verdict": "core_market_fair", "market_yes_price": 0.2},
                {"icao": "RPLL", "local_date": "2026-06-05", "bucket": 32, "market_verdict": "core_market_fair", "market_yes_price": 0.13},
            ]
        },
    )
    write_json(coverage, {"rows": []})
    write_json(source, {"rows": [{"icao": "RPLL", "city": "Manila", "category": "stale_clearance_current_source_block"}]})
    write_json(
        clearance,
        {
            "rows": [
                {
                    "icao": "RPLL",
                    "clearance_verdict": "clear_to_watch",
                    "repair_status": "cleared_persisted",
                    "consecutive_pass": 3,
                    "required_clean_samples": 3,
                }
            ]
        },
    )

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        source_clearance_json=clearance,
        generated_at_utc="2026-06-05T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_status"] == "source_ok"
    assert row["source_clearance_verdict"] == "clear_to_watch"
    assert row["action"] == "watch_ok"
    assert row["priority"] == "P2"


def test_bucket_ladder_health_board_keeps_brain_source_warning_soft(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    write_json(
        probability,
        {
            "rows": [
                {
                    "icao": "KAUS",
                    "city": "Austin",
                    "local_date": "2026-06-04",
                    "probabilities": {"90": 0.2, "91": 0.5, "92": 0.3},
                }
            ]
        },
    )
    write_json(
        cvm,
        {
            "rows": [
                {"icao": "KAUS", "local_date": "2026-06-04", "bucket": 90, "market_verdict": "core_market_fair", "market_yes_price": 0.2},
                {"icao": "KAUS", "local_date": "2026-06-04", "bucket": 91, "market_verdict": "core_market_fair", "market_yes_price": 0.5},
                {"icao": "KAUS", "local_date": "2026-06-04", "bucket": 92, "market_verdict": "core_market_fair", "market_yes_price": 0.3},
            ]
        },
    )
    write_json(coverage, {"rows": []})
    write_json(source, {"rows": [{"icao": "KAUS", "city": "Austin", "category": "warning_not_brain_source_block"}]})

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["source_status"] == "source_warning"
    assert row["action"] == "watch_ok"


def test_bucket_ladder_health_board_demotes_peak_locked_source_evidence_tail(tmp_path: Path) -> None:
    probability = tmp_path / "probability.json"
    cvm = tmp_path / "cvm.json"
    coverage = tmp_path / "coverage.json"
    source = tmp_path / "source.json"
    write_json(
        probability,
        {
            "rows": [
                {
                    "icao": "KMIA",
                    "city": "Miami",
                    "local_date": "2026-06-04",
                    "probabilities": {"82": 0.2, "83": 0.5, "84": 0.3},
                    "heating_path": "peak_locked",
                }
            ]
        },
    )
    write_json(
        cvm,
        {
            "rows": [
                {"icao": "KMIA", "local_date": "2026-06-04", "bucket": 82, "market_yes_price": 0.2},
                {"icao": "KMIA", "local_date": "2026-06-04", "bucket": 83, "market_yes_price": 0.5},
                {"icao": "KMIA", "local_date": "2026-06-04", "bucket": 84, "market_yes_price": 0.3},
            ]
        },
    )
    write_json(coverage, {"rows": []})
    write_json(source, {"rows": [{"icao": "KMIA", "city": "Miami", "category": "source_evidence_watch"}]})

    payload = blhb.build_payload(
        bucket_probability_json=probability,
        core_vs_market_json=cvm,
        market_coverage_json=coverage,
        source_reconciliation_json=source,
        generated_at_utc="2026-06-04T00:00:00+00:00",
    )

    row = payload["rows"][0]
    assert row["priority"] == "P2"
    assert row["action"] == "collect_source_evidence"
    assert row["source_status"] == "source_evidence_watch"
    assert "no longer blocks current brain vision" in row["detail"]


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
