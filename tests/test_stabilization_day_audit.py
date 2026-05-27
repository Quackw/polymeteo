from __future__ import annotations

import json
from pathlib import Path

from scripts.stabilization_day_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_build_payload_classifies_shadow_degraded_and_unit_blocks(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    thermal = tmp_path / "thermal.json"
    topology = tmp_path / "topology.json"
    quote = tmp_path / "quote.json"
    corridor = tmp_path / "corridor.json"
    paper = tmp_path / "paper.json"
    auto = tmp_path / "auto.json"
    write_json(
        source,
        {
            "summary": {
                "runtime_age_min": 1.0,
                "runtime_cycle_status": "success",
                "actual_bucket_not_scanned": 0,
                "status_counts": {"warning": 3},
            },
            "rows": [
                {
                    "icao": "LFPB",
                    "city": "Paris",
                    "status": "warning",
                    "issues": "preview_blocked",
                    "actual_bucket": "20",
                    "actual_bucket_scanned": True,
                },
                {
                    "icao": "NZWN",
                    "city": "Wellington",
                    "status": "critical",
                    "issues": "actual_bucket_missing|source_conflict_or_closeout_flag|preview_blocked",
                    "actual_bucket_scanned": True,
                },
                {
                    "icao": "KDAL",
                    "city": "Dallas",
                    "status": "warning",
                    "issues": "preview_blocked",
                    "actual_bucket": "74",
                    "actual_bucket_scanned": True,
                },
            ],
        },
    )
    write_json(thermal, {"rows": []})
    write_json(topology, {"rows": [{"icao": "LFPB", "open_child_market_count": 4}]})
    write_json(
        quote,
        {
            "rows": [
                {"icao": "LFPB", "city": "Paris", "thermal_core_label": "confirmed_bucket_lag", "market_unit": "C", "quote_status": "ok", "token_bridge_status": "quote_tokens_present"},
                {"icao": "NZWN", "city": "Wellington", "thermal_core_label": "confirmed_bucket_lag", "market_unit": "C", "quote_status": "ok", "token_bridge_status": "quote_tokens_present"},
                {"icao": "KDAL", "city": "Dallas", "thermal_core_label": "post_peak_upper_NO", "market_unit": "C", "quote_status": "ok", "token_bridge_status": "quote_tokens_present"},
            ]
        },
    )
    write_json(
        corridor,
        {
            "summary": {"pass_live_corridor": 0, "pass_shadow_corridor": 1},
            "rows": [
                {"icao": "LFPB", "thermal_core_corridor_decision": "pass_shadow_corridor", "market_unit": "C"},
                {"icao": "KDAL", "thermal_core_corridor_decision": "block", "market_unit": "C"},
            ],
        },
    )
    write_json(
        paper,
        {
            "summary": {"runtime_city_count": 3, "covered_city_count": 3, "missing_icaos": []},
            "rows": [{"icao": "LFPB"}, {"icao": "NZWN"}, {"icao": "KDAL"}],
        },
    )
    write_json(auto, {"summary": {"selected": 0, "live_orders": 0}})

    payload = build_payload(
        source_json=source,
        thermal_json=thermal,
        topology_json=topology,
        quote_json=quote,
        corridor_json=corridor,
        paper_json=paper,
        auto_bot_json=auto,
        generated_at_utc="2026-05-24T12:00:00+00:00",
    )

    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["LFPB"]["status"] == "shadow"
    assert by_icao["NZWN"]["status"] == "degraded"
    assert "actual_bucket_missing" in by_icao["NZWN"]["reasons"]
    assert by_icao["KDAL"]["status"] == "blocked"
    assert "us_unit_mismatch:C" in by_icao["KDAL"]["reasons"]
    assert payload["summary"]["us_unit_mismatch_count"] == 1


def test_build_payload_marks_live_ready_only_for_clean_live_pass(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    thermal = tmp_path / "thermal.json"
    topology = tmp_path / "topology.json"
    quote = tmp_path / "quote.json"
    corridor = tmp_path / "corridor.json"
    paper = tmp_path / "paper.json"
    auto = tmp_path / "auto.json"
    write_json(
        source,
        {
            "summary": {"runtime_age_min": 1.0, "actual_bucket_not_scanned": 0},
            "rows": [
                {
                    "icao": "LLBG",
                    "city": "Tel Aviv",
                    "status": "ok",
                    "issues": "",
                    "actual_bucket": "27",
                    "actual_bucket_scanned": True,
                }
            ],
        },
    )
    write_json(thermal, {"rows": []})
    write_json(topology, {"rows": [{"icao": "LLBG", "open_child_market_count": 3}]})
    write_json(quote, {"rows": [{"icao": "LLBG", "market_unit": "C", "quote_status": "ok", "token_bridge_status": "quote_tokens_present"}]})
    write_json(corridor, {"summary": {"pass_live_corridor": 1}, "rows": [{"icao": "LLBG", "thermal_core_corridor_decision": "pass_live_corridor", "market_unit": "C"}]})
    write_json(paper, {"summary": {"runtime_city_count": 1, "covered_city_count": 1, "missing_icaos": []}, "rows": [{"icao": "LLBG"}]})
    write_json(auto, {"summary": {"selected": 1, "live_orders": 0}})

    payload = build_payload(
        source_json=source,
        thermal_json=thermal,
        topology_json=topology,
        quote_json=quote,
        corridor_json=corridor,
        paper_json=paper,
        auto_bot_json=auto,
    )

    assert payload["rows"][0]["status"] == "live-ready"


def test_build_payload_keeps_closeout_mode_as_shadow_reason_not_source_degraded(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    thermal = tmp_path / "thermal.json"
    topology = tmp_path / "topology.json"
    quote = tmp_path / "quote.json"
    corridor = tmp_path / "corridor.json"
    paper = tmp_path / "paper.json"
    auto = tmp_path / "auto.json"
    write_json(
        source,
        {
            "summary": {"runtime_age_min": 1.0, "actual_bucket_not_scanned": 0},
            "rows": [
                {
                    "icao": "NZWN",
                    "city": "Wellington",
                    "status": "warning",
                    "issues": "closeout_mode_active|preview_blocked",
                    "actual_bucket": "7",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "6|7|8",
                }
            ],
        },
    )
    write_json(thermal, {"rows": []})
    write_json(topology, {"rows": [{"icao": "NZWN", "open_child_market_count": 3}]})
    write_json(quote, {"rows": [{"icao": "NZWN", "market_unit": "C", "quote_status": "ok", "token_bridge_status": "quote_tokens_present"}]})
    write_json(corridor, {"summary": {"pass_live_corridor": 0}, "rows": []})
    write_json(paper, {"summary": {"runtime_city_count": 1, "covered_city_count": 1, "missing_icaos": []}, "rows": [{"icao": "NZWN"}]})
    write_json(auto, {"summary": {"selected": 0, "live_orders": 0}})

    payload = build_payload(
        source_json=source,
        thermal_json=thermal,
        topology_json=topology,
        quote_json=quote,
        corridor_json=corridor,
        paper_json=paper,
        auto_bot_json=auto,
    )

    row = payload["rows"][0]
    assert row["status"] == "shadow"
    assert "closeout_mode_active" in row["reasons"]


def test_build_payload_keeps_nowcast_advisory_shadow_not_source_degraded(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    thermal = tmp_path / "thermal.json"
    topology = tmp_path / "topology.json"
    quote = tmp_path / "quote.json"
    corridor = tmp_path / "corridor.json"
    paper = tmp_path / "paper.json"
    auto = tmp_path / "auto.json"
    write_json(
        source,
        {
            "summary": {"runtime_age_min": 1.0, "actual_bucket_not_scanned": 0},
            "rows": [
                {
                    "icao": "KSEA",
                    "city": "Seattle",
                    "status": "warning",
                    "issues": "nowcast_conflict_advisory|preview_blocked",
                    "actual_bucket": "64",
                    "actual_bucket_scanned": True,
                    "scanned_strikes": "63|64|65",
                }
            ],
        },
    )
    write_json(thermal, {"rows": []})
    write_json(topology, {"rows": [{"icao": "KSEA", "open_child_market_count": 3}]})
    write_json(quote, {"rows": [{"icao": "KSEA", "market_unit": "F", "quote_status": "ok", "token_bridge_status": "quote_tokens_present"}]})
    write_json(corridor, {"summary": {"pass_live_corridor": 0}, "rows": []})
    write_json(paper, {"summary": {"runtime_city_count": 1, "covered_city_count": 1, "missing_icaos": []}, "rows": [{"icao": "KSEA"}]})
    write_json(auto, {"summary": {"selected": 0, "live_orders": 0}})

    payload = build_payload(
        source_json=source,
        thermal_json=thermal,
        topology_json=topology,
        quote_json=quote,
        corridor_json=corridor,
        paper_json=paper,
        auto_bot_json=auto,
    )

    row = payload["rows"][0]
    assert row["status"] == "shadow"
    assert "nowcast_conflict_advisory" in row["reasons"]
