from __future__ import annotations

import json

from scripts.thermal_core_near_deal_watch import build_payload


def write_json(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_builds_post_peak_near_deal_and_yes_lp_cards(tmp_path):
    blocker = tmp_path / "blocker.json"
    readiness = tmp_path / "readiness.json"
    yes_lp = tmp_path / "yes_lp.json"
    yes_lp_exit = tmp_path / "yes_lp_exit.json"
    write_json(
        blocker,
        {
            "rows": [
                {
                    "urgency": "near_miss",
                    "thermal_core_label": "post_peak_upper_NO",
                    "blocker_group": "no_price_too_expensive",
                    "city": "Paris",
                    "icao": "LFPB",
                    "local_date": "2026-05-23",
                    "side": "NO",
                    "bucket_c": 22,
                    "price": 0.28,
                    "fresh_no_price": 0.28,
                    "polymarket_url": "https://polymarket.com/event/paris",
                    "reason": "no_price_above_live_cap:0.280>0.220",
                    "live_cap": 0.22,
                    "score": 82,
                }
            ]
        },
    )
    write_json(readiness, {"rows": []})
    write_json(
        yes_lp,
        {
            "rows": [
                {
                    "plan_key": "yes-lp-1",
                    "permission": "paper_ladder_entry",
                    "city": "Madrid",
                    "icao": "LEMD",
                    "local_date": "2026-05-23",
                    "bucket_c": 32,
                    "entry_price": 0.07,
                    "target_exit_price": 0.19,
                    "stop_price": 0.031,
                }
            ]
        },
    )
    write_json(yes_lp_exit, {"rows": []})

    payload = build_payload(
        blocker_json=blocker,
        readiness_json=readiness,
        yes_lp_json=yes_lp,
        yes_lp_exit_json=yes_lp_exit,
        generated_at_utc="2026-05-23T10:00:00+00:00",
    )

    assert payload["summary"]["cards"] == 2
    assert payload["summary"]["post_peak_near_deals"] == 1
    assert payload["summary"]["yes_lp_watch"] == 1
    assert payload["rows"][0]["missing"] == "price <= 0.22"
    assert payload["rows"][0]["fresh_no_price"] == 0.28
    assert payload["rows"][0]["polymarket_url"] == "https://polymarket.com/event/paris"
    assert payload["rows"][1]["card_type"] == "yes_lp_paper_entry_watch"


def test_closed_yes_lp_plan_is_not_reported_as_near_deal(tmp_path):
    yes_lp = tmp_path / "yes_lp.json"
    yes_lp_exit = tmp_path / "yes_lp_exit.json"
    write_json(
        yes_lp,
        {
            "rows": [
                {
                    "plan_key": "yes-lp-1",
                    "permission": "paper_repricing_entry",
                    "city": "Seoul",
                    "icao": "RKSI",
                    "bucket_c": 20,
                }
            ]
        },
    )
    write_json(yes_lp_exit, {"rows": [{"plan_key": "yes-lp-1", "exit_status": "target_hit"}]})

    payload = build_payload(
        blocker_json=tmp_path / "missing_blocker.json",
        readiness_json=tmp_path / "missing_readiness.json",
        yes_lp_json=yes_lp,
        yes_lp_exit_json=yes_lp_exit,
        generated_at_utc="2026-05-23T10:00:00+00:00",
    )

    assert payload["summary"]["cards"] == 0


def test_builds_pre_peak_stall_shadow_watch_card(tmp_path):
    blocker = tmp_path / "blocker.json"
    readiness = tmp_path / "readiness.json"
    yes_lp = tmp_path / "yes_lp.json"
    yes_lp_exit = tmp_path / "yes_lp_exit.json"
    write_json(
        blocker,
        {
            "rows": [
                {
                    "urgency": "shadow",
                    "thermal_core_label": "pre_peak_stall_upper_NO",
                    "blocker_group": "pre_peak_stall_shadow_not_live",
                    "city": "Madrid",
                    "icao": "LEMD",
                    "local_date": "2026-05-23",
                    "side": "NO",
                    "bucket_c": 33,
                    "price": 0.29,
                    "score": 74,
                }
            ]
        },
    )
    write_json(readiness, {"rows": []})
    write_json(yes_lp, {"rows": []})
    write_json(yes_lp_exit, {"rows": []})

    payload = build_payload(
        blocker_json=blocker,
        readiness_json=readiness,
        yes_lp_json=yes_lp,
        yes_lp_exit_json=yes_lp_exit,
        generated_at_utc="2026-05-23T10:00:00+00:00",
    )

    assert payload["summary"]["cards"] == 1
    assert payload["summary"]["pre_peak_stall_watch"] == 1
    assert payload["rows"][0]["card_type"] == "pre_peak_stall_upper_NO_watch"
    assert payload["rows"][0]["missing"] == "shadow closeout proof before live"


def test_builds_waiting_window_card_for_normal_post_peak_blocker(tmp_path):
    blocker = tmp_path / "blocker.json"
    readiness = tmp_path / "readiness.json"
    yes_lp = tmp_path / "yes_lp.json"
    yes_lp_exit = tmp_path / "yes_lp_exit.json"
    write_json(
        blocker,
        {
            "rows": [
                {
                    "urgency": "normal",
                    "thermal_core_label": "post_peak_upper_NO",
                    "blocker_group": "other_blocker",
                    "city": "Atlanta",
                    "icao": "KATL",
                    "local_date": "2026-05-24",
                    "side": "NO",
                    "bucket_c": 88,
                    "price": 0.18,
                    "score": 86,
                    "blockers": ["active_window_too_early:post_peak_upper_NO:11.50<17.00"],
                }
            ]
        },
    )
    write_json(readiness, {"rows": []})
    write_json(yes_lp, {"rows": []})
    write_json(yes_lp_exit, {"rows": []})

    payload = build_payload(
        blocker_json=blocker,
        readiness_json=readiness,
        yes_lp_json=yes_lp,
        yes_lp_exit_json=yes_lp_exit,
        generated_at_utc="2026-05-24T10:00:00+00:00",
    )

    assert payload["summary"]["cards"] == 1
    assert payload["rows"][0]["urgency"] == "watch"
    assert payload["rows"][0]["missing"] == "wait for post-peak review window"
