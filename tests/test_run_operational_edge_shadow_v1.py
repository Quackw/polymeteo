from __future__ import annotations

import json
from pathlib import Path

from work.run_operational_edge_shadow_v1 import run
from work.run_operational_edge_shadow_v1 import _model_card_for_event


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
        "fast_input_policy": "PROOF_ELIGIBLE_SOURCE_DIVERGENCE_FAST_OPEN_EXACT_BOOK",
        "model_card_delivery_grace_seconds": 300,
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


def _run(tmp_path: Path, divergence: dict | None, cards: list[dict], *, now="2026-08-25T14:05:00Z") -> dict:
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
    _write(tmp_path / "model-state.json", {
        "schema_version": "source_lead_causal_model_state_v1", "cards": {},
    })
    divergence_path = tmp_path / "divergence.json"
    if divergence is not None:
        _write(divergence_path, divergence)
    return run(
        divergence_state=divergence_path, card_journal=journal,
        model_card_state=tmp_path / "model-state.json",
        strict_confirmation=tmp_path / "strict.json",
        official_closeouts=tmp_path / "official.json",
        contract_path=contract_path, lifecycle_contract_path=lifecycle_path,
        state_path=tmp_path / "state.json",
        receipt_journal=tmp_path / "receipts.jsonl",
        lifecycle_journal=tmp_path / "lifecycle.jsonl",
        report_path=tmp_path / "report.json",
        daily_report_path=tmp_path / "daily.md",
        recorded_at_utc=now,
        fetcher=lambda _token: None,
    )


def test_missing_divergence_state_is_broken_not_silently_green(tmp_path: Path) -> None:
    report = _run(tmp_path, None, [])
    assert report["input_coverage"]["status"] == "BROKEN"
    assert report["input_coverage"]["divergence_state_present"] is False


def test_post_boundary_divergence_without_model_waits_bounded_delivery(tmp_path: Path) -> None:
    event = {
        "event_id": "event-1", "proof_eligible": True,
        "opened_at_utc": "2026-08-25T14:01:00+00:00",
    }
    report = _run(tmp_path, {
        "schema_version": "source_divergence_shadow_state_v1",
        "events": {"event-1": event},
    }, [], now="2026-08-25T14:05:00Z")
    assert report["input_coverage"]["proof_divergence_events"] == 1
    assert report["input_coverage"]["pending_model_card_delivery"] == 1
    assert report["input_coverage"]["status"] == "PROVEN"


def test_pre_boundary_divergence_is_diagnostic_not_forward_candidate(tmp_path: Path) -> None:
    report = _run(tmp_path, {
        "schema_version": "source_divergence_shadow_state_v1",
        "events": {"old": {
            "event_id": "old", "proof_eligible": True,
            "opened_at_utc": "2026-08-25T13:59:59+00:00",
        }},
    }, [])
    assert report["input_coverage"]["proof_divergence_events"] == 0
    assert report["input_coverage"]["status"] == "PROVEN"


def test_source_lead_card_is_matched_only_by_exact_identity_and_fast_open_clock() -> None:
    event = {
        "station": "ZGSZ", "local_date": "2026-08-26", "fast_value": 31.0,
        "opened_at_utc": "2026-08-26T05:26:19+00:00",
        "snapshots": [{"books": [{"bucket": 32.0, "token_id": "yes32"}]}],
    }
    card = {
        "schema_version": "source_lead_causal_model_card_v1",
        "station": "ZGSZ", "local_date": "2026-08-26",
        "official_reached": 31.0, "target": 32.0, "exact_token_id": "yes32",
        "model_recorded_at_utc": "2026-08-26T05:26:16+00:00",
        "model_decision_at_utc": "2026-08-26T05:26:16+00:00",
        "atomic_snapshot_at_utc": "2026-08-26T05:26:15+00:00",
    }
    assert _model_card_for_event(event, [], [card]) is card
    late = dict(card, model_recorded_at_utc="2026-08-26T05:26:20+00:00")
    assert _model_card_for_event(event, [], [late]) is None
    neighbor = dict(card, exact_token_id="neighbor")
    assert _model_card_for_event(event, [], [neighbor]) is None
