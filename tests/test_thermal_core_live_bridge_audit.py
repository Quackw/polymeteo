from __future__ import annotations

import json
from pathlib import Path

from scripts.thermal_core_live_bridge_audit import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_bridge_audit_marks_sent_pass_row(tmp_path: Path) -> None:
    corridor = tmp_path / "corridor.json"
    shortlist = tmp_path / "shortlist.json"
    auto = tmp_path / "auto.json"
    row = {
        "bucket_c": 19,
        "city": "Ankara",
        "icao": "LTAC",
        "local_date": "2026-05-23",
        "side": "NO",
        "thermal_core_corridor_decision": "pass_live_corridor",
        "thermal_core_label": "post_peak_upper_NO",
        "thermal_core_corridor_price": 0.059,
    }
    write_json(corridor, {"rows": [row]})
    write_json(shortlist, {"rows": [dict(row, source="thermal_core_live_corridor")]})
    write_json(
        auto,
        {
            "orders": [
                dict(
                    row,
                    execution_status="live_submitted",
                    real_polymarket_order_sent=True,
                    execution={"polymarket_response": {"status": "open"}},
                )
            ]
        },
    )

    payload = build_payload(
        corridor_json=corridor,
        shortlist_json=shortlist,
        auto_bot_json=auto,
        generated_at_utc="2026-05-23T12:00:00+00:00",
    )

    assert payload["summary"]["has_bridge_regression"] is False
    assert payload["rows"][0]["status"] == "sent_to_polymarket"


def test_bridge_audit_catches_ankara_style_auto_block(tmp_path: Path) -> None:
    corridor = tmp_path / "corridor.json"
    shortlist = tmp_path / "shortlist.json"
    auto = tmp_path / "auto.json"
    row = {
        "bucket_c": 19,
        "city": "Ankara",
        "icao": "LTAC",
        "local_date": "2026-05-23",
        "side": "NO",
        "thermal_core_corridor_decision": "pass_live_corridor",
        "thermal_core_label": "post_peak_upper_NO",
    }
    write_json(corridor, {"rows": [row]})
    write_json(shortlist, {"rows": [dict(row, source="thermal_core_live_corridor")]})
    write_json(
        auto,
        {
            "orders": [
                dict(
                    row,
                    execution_status="live_blocked",
                    real_polymarket_order_sent=False,
                    execution={"block_reason": "edge_too_small:0.00pp"},
                )
            ]
        },
    )

    payload = build_payload(
        corridor_json=corridor,
        shortlist_json=shortlist,
        auto_bot_json=auto,
        generated_at_utc="2026-05-23T12:00:00+00:00",
    )

    assert payload["summary"]["has_bridge_regression"] is True
    assert payload["rows"][0]["status"] == "auto_bot_live_blocked"
    assert payload["rows"][0]["auto_bot_block_reason"] == "edge_too_small:0.00pp"


def test_bridge_audit_catches_missing_shortlist_row(tmp_path: Path) -> None:
    corridor = tmp_path / "corridor.json"
    shortlist = tmp_path / "shortlist.json"
    auto = tmp_path / "auto.json"
    write_json(
        corridor,
        {
            "rows": [
                {
                    "bucket_c": 19,
                    "city": "Ankara",
                    "icao": "LTAC",
                    "local_date": "2026-05-23",
                    "side": "NO",
                    "thermal_core_corridor_decision": "pass_live_corridor",
                    "thermal_core_label": "post_peak_upper_NO",
                }
            ]
        },
    )
    write_json(shortlist, {"rows": []})
    write_json(auto, {"orders": []})

    payload = build_payload(
        corridor_json=corridor,
        shortlist_json=shortlist,
        auto_bot_json=auto,
        generated_at_utc="2026-05-23T12:00:00+00:00",
    )

    assert payload["summary"]["has_bridge_regression"] is True
    assert payload["rows"][0]["status"] == "missing_from_daily_shortlist"
