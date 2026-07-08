from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_market_inertia_frozen_forward_test_board import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_frozen_forward_test_sets_future_evaluation_window(tmp_path: Path) -> None:
    self_deception = tmp_path / "self_deception.json"
    write_json(
        self_deception,
        {
            "summary": {
                "verdict": "book_proof_only_not_full_passport",
                "trusted_paper_pnl_usd": 0,
                "research_raw_watch_pnl_usd": 6755.5417,
                "full_passport_rows": 0,
            }
        },
    )

    payload = build_payload(
        self_deception_json=self_deception,
        generated_at_utc="2026-07-08T18:40:00+00:00",
    )

    summary = payload["summary"]
    assert summary["freeze_started_at_utc"] == "2026-07-08T18:40:00+00:00"
    assert summary["earliest_evaluation_at_utc"] == "2026-07-09T18:40:00+00:00"
    assert summary["final_evaluation_at_utc"] == "2026-07-10T18:40:00+00:00"
    assert summary["trusted_paper_pnl_at_freeze"] == 0
    assert summary["research_raw_watch_pnl_at_freeze"] == 6755.5417
    assert payload["frozen_rules"]["count_trusted_pnl_from"] == "full_deal_passport_only"
    assert "raw_watch_research_only" in payload["frozen_rules"]["exclude_from_trusted_pnl"]
