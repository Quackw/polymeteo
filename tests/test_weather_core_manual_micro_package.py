from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_core_manual_micro_package import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_manual_micro_package_selects_top_three_manual_rows(tmp_path: Path) -> None:
    ladder = tmp_path / "ladder.json"
    forward = tmp_path / "forward.json"
    write_json(
        ladder,
        {
            "rows": [
                {"ladder": "manual_micro_ready", "score": 10, "icao": "A", "strategy": "s1", "side": "YES"},
                {"ladder": "manual_micro_ready", "score": 99, "icao": "B", "strategy": "s1", "side": "YES"},
                {"ladder": "manual_micro_ready", "score": 50, "icao": "C", "strategy": "s1", "side": "YES"},
                {"ladder": "manual_micro_ready", "score": 70, "icao": "D", "strategy": "s1", "side": "YES"},
                {"ladder": "blocked", "score": 100, "icao": "E", "strategy": "s1", "side": "YES"},
            ]
        },
    )
    write_json(forward, {"rows": []})

    payload = build_payload(ladder_json=ladder, forward_json=forward, top_n=3)

    assert payload["summary"]["top_icaos"] == ["B", "D", "C"]
    assert payload["summary"]["manual_only"] == 3


def test_manual_micro_package_marks_forward_clean_as_not_auto_wired(tmp_path: Path) -> None:
    ladder = tmp_path / "ladder.json"
    forward = tmp_path / "forward.json"
    write_json(ladder, {"rows": [{"ladder": "manual_micro_ready", "score": 99, "icao": "ZUCK", "strategy": "printed_bucket_market_lag_v2", "side": "YES"}]})
    write_json(
        forward,
        {
            "rows": [
                {
                    "status": "forward_clean",
                    "icao": "ZUCK",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "blockers": [],
                }
            ]
        },
    )

    payload = build_payload(ladder_json=ladder, forward_json=forward)

    assert payload["rows"][0]["forward_status"] == "forward_clean"
    assert "explicit live gate" in payload["rows"][0]["why_not_auto"]
