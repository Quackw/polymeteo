from __future__ import annotations

import json
from pathlib import Path

from scripts.weather_core_money_promotion_ladder import build_payload


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def gate_row(icao: str, *, strategy: str = "printed_bucket_market_lag_v2", side: str = "YES", best_entry: float = 0.12) -> dict:
    return {
        "verdict": "paper_live_rehearsal",
        "icao": icao,
        "city": "Test City",
        "strategy": strategy,
        "side": side,
        "sample_bucket_c": 27,
        "primary_buyable": 1,
        "wins": 1,
        "losses_or_flat": 0,
        "win_rate": 1.0,
        "paper_pnl_usd": 5.0,
        "best_entry": best_entry,
    }


def source_row(icao: str, *, grade: str = "B") -> dict:
    return {
        "icao": icao,
        "source_grade": grade,
        "source_status": "contract_ok",
        "settlement_match_status": "match",
    }


def test_ladder_promotes_clean_evidence_to_manual_micro_ready(tmp_path: Path) -> None:
    gate = tmp_path / "gate.json"
    source = tmp_path / "source.json"
    hard = tmp_path / "hard.json"
    pre = tmp_path / "pre.json"
    write_json(gate, {"rows": [gate_row("NZWN")]})
    write_json(source, {"rows": [source_row("NZWN")]})
    write_json(hard, {"summary": {"hard_source_icaos": []}})
    write_json(pre, {"rows": []})

    payload = build_payload(promotion_gate_json=gate, source_passport_json=source, hard_source_json=hard, pre_helicopter_json=pre)

    assert payload["summary"]["manual_micro_ready"] == 1
    assert payload["rows"][0]["ladder"] == "manual_micro_ready"
    assert payload["rows"][0]["evidence_blockers"] == []
    assert payload["rows"][0]["forward_blockers"] == ["missing_current_pre_helicopter_signal"]


def test_ladder_marks_auto_micro_ready_only_with_current_forward_signal(tmp_path: Path) -> None:
    gate = tmp_path / "gate.json"
    source = tmp_path / "source.json"
    hard = tmp_path / "hard.json"
    pre = tmp_path / "pre.json"
    write_json(gate, {"rows": [gate_row("ZUCK")]})
    write_json(source, {"rows": [source_row("ZUCK")]})
    write_json(hard, {"summary": {"hard_source_icaos": []}})
    write_json(
        pre,
        {
            "rows": [
                {
                    "icao": "ZUCK",
                    "strategy": "printed_bucket_market_lag_v2",
                    "side": "YES",
                    "verdict": "pre_helicopter_rehearsal_candidate",
                    "priority": "urgent",
                    "score": 91,
                    "blockers": [],
                }
            ]
        },
    )

    payload = build_payload(promotion_gate_json=gate, source_passport_json=source, hard_source_json=hard, pre_helicopter_json=pre)

    assert payload["summary"]["auto_micro_ready"] == 1
    assert payload["rows"][0]["ladder"] == "auto_micro_ready"
    assert payload["rows"][0]["blockers"] == []


def test_ladder_blocks_hard_source_even_if_evidence_is_clean(tmp_path: Path) -> None:
    gate = tmp_path / "gate.json"
    source = tmp_path / "source.json"
    hard = tmp_path / "hard.json"
    pre = tmp_path / "pre.json"
    write_json(gate, {"rows": [gate_row("RKPK")]})
    write_json(source, {"rows": [source_row("RKPK")]})
    write_json(hard, {"summary": {"hard_source_icaos": ["RKPK"]}})
    write_json(pre, {"rows": []})

    payload = build_payload(promotion_gate_json=gate, source_passport_json=source, hard_source_json=hard, pre_helicopter_json=pre)

    assert payload["summary"]["blocked"] == 1
    assert payload["rows"][0]["ladder"] == "blocked"
    assert "hard_source_live_blocked" in payload["rows"][0]["blockers"]
