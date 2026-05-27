from __future__ import annotations

import json
from pathlib import Path

from scripts.degraded_city_live_unblock_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_build_payload_groups_degraded_cities_and_tracks_nzwn(tmp_path: Path) -> None:
    stabilization = tmp_path / "stabilization.json"
    source = tmp_path / "source.json"
    corridor = tmp_path / "corridor.json"
    near = tmp_path / "near.json"
    yes_exit = tmp_path / "yes_exit.json"
    nzwn_watch = tmp_path / "nzwn.jsonl"
    write_json(
        stabilization,
        {
            "rows": [
                {
                    "status": "degraded",
                    "icao": "NZWN",
                    "city": "Wellington",
                    "candidate_labels": "confirmed_bucket_lag",
                    "quote_rows": 1,
                    "shadow_rows": 0,
                    "live_pass_rows": 0,
                    "reasons": "actual_bucket_missing|source_conflict_or_closeout_flag|preview_blocked",
                },
                {
                    "status": "shadow",
                    "icao": "LFPB",
                    "city": "Paris",
                    "candidate_labels": "yes_ladder_hot",
                    "quote_rows": 2,
                    "shadow_rows": 1,
                    "live_pass_rows": 0,
                    "reasons": "preview_blocked",
                },
                {
                    "status": "blocked",
                    "icao": "KDAL",
                    "city": "Dallas",
                    "candidate_labels": "post_peak_upper_NO",
                    "quote_rows": 2,
                    "shadow_rows": 0,
                    "live_pass_rows": 0,
                    "reasons": "us_unit_mismatch:C",
                },
            ]
        },
    )
    write_json(
        source,
        {
            "rows": [
                {
                    "icao": "NZWN",
                    "city": "Wellington",
                    "status": "critical",
                    "actual_bucket": "",
                    "actual_bucket_scanned": True,
                    "issues": "actual_bucket_missing|source_conflict_or_closeout_flag",
                }
            ]
        },
    )
    write_json(corridor, {"rows": [{"icao": "LFPB", "thermal_core_corridor_decision": "pass_shadow_corridor"}]})
    write_json(near, {"rows": [{"icao": "LFPB"}, {"icao": "NZWN"}]})
    write_json(yes_exit, {"summary": {"closed": 2, "wins": 1}})

    payload = build_payload(
        stabilization_json=stabilization,
        source_json=source,
        corridor_json=corridor,
        near_deal_json=near,
        yes_lp_exit_json=yes_exit,
        nzwn_watch_jsonl=nzwn_watch,
        generated_at_utc="2026-05-24T12:00:00+00:00",
    )

    by_icao = {row["icao"]: row for row in payload["rows"]}
    assert by_icao["NZWN"]["promotion_lane"] == "source_degraded"
    assert "restore_actual_bucket" in by_icao["NZWN"]["source_blockers"]
    assert by_icao["LFPB"]["promotion_lane"] == "shadow_collecting"
    assert by_icao["KDAL"]["promotion_lane"] == "mechanics_blocked"
    assert payload["summary"]["source_blocker_counts"]["restore_actual_bucket"] == 1
    assert payload["summary"]["source_blocker_counts"]["clear_source_conflict"] == 1
    assert payload["summary"]["mechanics_blocker_counts"]["fix_us_fahrenheit_unit"] == 1
    assert payload["summary"]["nzwn_watch"]["current"]["actual_bucket_missing"] is True
    assert payload["summary"]["yes_lp_exit_summary"]["closed"] == 2


def test_nzwn_watch_detects_flap_when_previous_missing_then_current_ok(tmp_path: Path) -> None:
    stabilization = tmp_path / "stabilization.json"
    source = tmp_path / "source.json"
    corridor = tmp_path / "corridor.json"
    near = tmp_path / "near.json"
    yes_exit = tmp_path / "yes_exit.json"
    nzwn_watch = tmp_path / "nzwn.jsonl"
    nzwn_watch.write_text(
        json.dumps(
            {
                "timestamp_utc": "2026-05-24T11:00:00+00:00",
                "icao": "NZWN",
                "actual_bucket": "",
                "actual_bucket_missing": True,
                "issues": "actual_bucket_missing",
            },
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    write_json(stabilization, {"rows": [{"status": "shadow", "icao": "NZWN", "city": "Wellington", "candidate_labels": "confirmed_bucket_lag", "quote_rows": 1, "shadow_rows": 0, "reasons": "preview_blocked"}]})
    write_json(source, {"rows": [{"icao": "NZWN", "city": "Wellington", "status": "warning", "actual_bucket": "7", "actual_bucket_scanned": True, "issues": "preview_blocked"}]})
    write_json(corridor, {"rows": []})
    write_json(near, {"rows": []})
    write_json(yes_exit, {"summary": {}})

    payload = build_payload(
        stabilization_json=stabilization,
        source_json=source,
        corridor_json=corridor,
        near_deal_json=near,
        yes_lp_exit_json=yes_exit,
        nzwn_watch_jsonl=nzwn_watch,
        generated_at_utc="2026-05-24T12:00:00+00:00",
    )

    assert payload["summary"]["nzwn_watch"]["current"]["actual_bucket_missing"] is False
    assert payload["summary"]["nzwn_watch"]["flap_detected"] is True
