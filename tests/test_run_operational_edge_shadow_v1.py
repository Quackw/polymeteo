from __future__ import annotations

import json
from pathlib import Path

from work.run_operational_edge_shadow_v1 import run


ROOT = Path(__file__).resolve().parents[1]


def _write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _contract(boundary: str = "2026-08-25T14:00:00Z") -> dict:
    return {
        "schema_version": "operational_edge_shadow_contract_v1",
        "contract_id": "TEST_INPUT_COVERAGE",
        "status": "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE",
        "activated_at_utc": boundary,
        "mode": "FORWARD_ONLY_FAST_VS_STRICT_CONTROL",
        "independent_sample_policy": "FIRST_VALID_PAIR_PER_STATION_DAY",
        "model_policy": "FREEZE_FAST_CARD_MODEL_FOR_BOTH_BRANCHES",
        "control_book_policy": "FETCH_NEW_EXACT_TOKEN_BOOK_AT_STRICT_CONFIRMATION_NO_FALLBACK",
        "paper_only": True,
        "fee_rate": 0.05,
        "safety": {
            "main_owner_mutations": False,
            "main_position_mutations": False,
            "main_pnl_influence": False,
            "owner_blocked_shadow_influence": False,
            "live_trading_enabled": False,
            "real_orders_enabled": False,
            "production_risk_enabled": False,
            "telegram_sent": False,
        },
    }


def _run(tmp_path: Path, root: Path, cards: list[dict]) -> dict:
    contract_path = tmp_path / "contract.json"
    lifecycle_path = tmp_path / "lifecycle.json"
    journal = tmp_path / "cards.jsonl"
    _write(contract_path, _contract())
    lifecycle_path.write_text(
        (ROOT / "config/transition_v2_natural_paper_lifecycle_v1.json").read_text(),
        encoding="utf-8",
    )
    journal.write_text(
        "".join(json.dumps(row) + "\n" for row in cards), encoding="utf-8",
    )
    _write(tmp_path / "strict.json", {"cities": []})
    _write(tmp_path / "official.json", {"passports": {}})
    return run(
        bundle_roots=[root], card_journal=journal,
        strict_confirmation=tmp_path / "strict.json",
        official_closeouts=tmp_path / "official.json",
        contract_path=contract_path, lifecycle_contract_path=lifecycle_path,
        state_path=tmp_path / "state.json",
        receipt_journal=tmp_path / "receipts.jsonl",
        lifecycle_journal=tmp_path / "lifecycle.jsonl",
        report_path=tmp_path / "report.json",
        daily_report_path=tmp_path / "daily.md",
        recorded_at_utc="2026-08-25T14:05:00Z",
        fetcher=lambda _token: None,
    )


def test_missing_configured_bundle_root_is_broken_not_silently_green(tmp_path: Path) -> None:
    report = _run(tmp_path, tmp_path / "does-not-exist", [])
    assert report["input_coverage"]["status"] == "BROKEN"
    assert report["input_coverage"]["all_roots_exist"] is False


def test_post_boundary_card_without_exact_bundle_is_reported(tmp_path: Path) -> None:
    root = tmp_path / "captures"
    root.mkdir()
    card = {
        "canary_card_id": "CYYZ-2026-08-25-20",
        "source_request_id": "missing-request",
        "stages": {"book": {"evidence": {
            "captured_at_utc": "2026-08-25T14:01:00+00:00",
        }}},
    }
    report = _run(tmp_path, root, [card])
    assert report["input_coverage"]["post_boundary_candidate_cards"] == 1
    assert report["input_coverage"]["candidate_cards_missing_bundle"] == 1
    assert report["input_coverage"]["status"] == "BROKEN"


def test_pre_boundary_card_is_diagnostic_not_forward_candidate(tmp_path: Path) -> None:
    root = tmp_path / "captures"
    root.mkdir()
    card = {
        "canary_card_id": "KMIA-2026-08-25-84",
        "source_request_id": "old-request",
        "stages": {"book": {"evidence": {
            "captured_at_utc": "2026-08-25T13:59:59+00:00",
        }}},
    }
    report = _run(tmp_path, root, [card])
    assert report["input_coverage"]["post_boundary_candidate_cards"] == 0
    assert report["input_coverage"]["candidate_cards_missing_bundle"] == 0
    assert report["input_coverage"]["status"] == "PROVEN"
