from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from work import build_strategy_ledger as ledger


ROOT = Path(__file__).resolve().parents[1]
BUILDER_PATH = ROOT / "work" / "build_b06_legacy_receipt_v1.py"
SPEC = importlib.util.spec_from_file_location("b06_legacy_receipt", BUILDER_PATH)
BUILDER = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(BUILDER)
REPORTER_PATH = ROOT / "work" / "report_b06_retired_v1.py"
REPORTER_SPEC = importlib.util.spec_from_file_location("b06_retired_report", REPORTER_PATH)
REPORTER = importlib.util.module_from_spec(REPORTER_SPEC)
assert REPORTER_SPEC.loader is not None
REPORTER_SPEC.loader.exec_module(REPORTER)


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def b06_row(date: str, signal: str, token: str) -> dict:
    return {
        "date": date,
        "station": "TEST",
        "city": "Test City",
        "signal_key": signal,
        "token_id": token,
        "side": "YES",
        "bucket": 20,
        "opened_at_utc": f"{date}T10:00:00+00:00",
        "entry_fill": {
            "fully_filled": True,
            "avg_price": 0.2,
            "cost_usd": 1.0,
        },
        "entry_total_cash_usd": 1.01,
        "status": "closed_tp25_depth_proven",
        "tp25_exit_at_utc": f"{date}T10:05:00+00:00",
        "tp25_exit_fill": {"fully_filled": True},
        "realized_pnl_usd": 0.25,
        "best_executable_pnl_usd": 0.3,
    }


def config(tmp_path: Path) -> tuple[Path, dict]:
    payload = {
        "schema_version": "b06_legacy_retirement_v1",
        "generation_id": "TEST_GENERATION",
        "receipt_relative_path": "b06_legacy_receipts_v1/TEST_GENERATION/receipt.json",
        "receipt_required": True,
        "forward_b06_admissions_allowed": False,
        "safety": {
            "paper_only": True,
            "history_preserved": True,
            "historical_pnl_rewritten": False,
            "telegram_sent": False,
            "orders_sent": False,
            "risk_changed": False,
            "live_changed": False,
        },
    }
    path = tmp_path / "retirement.json"
    write_json(path, payload)
    return path, payload


def test_sealed_receipt_preserves_strategy_ledger_groups(tmp_path: Path) -> None:
    date = "2026-08-28"
    outputs = tmp_path / "outputs"
    recovery = b06_row(date, "RECOVERY", "token-recovery")
    wu_only = b06_row(date, "WU_ONLY", "token-wu")
    write_json(outputs / f"b06_source_lag_recovery_{date}.json", {"rows": [recovery]})
    write_json(outputs / f"wu_only_lag_shadow_{date}.json", {"rows": [wu_only]})
    config_path, config_payload = config(tmp_path)

    before, _ = ledger.collect(outputs, date, legacy_b06_config=None)
    receipt = BUILDER.build(outputs, config_payload)
    destination = outputs / config_payload["receipt_relative_path"]
    BUILDER.atomic_create(destination, receipt)
    BUILDER.validate(json.loads(destination.read_text()), config_payload)
    after, _ = ledger.collect(outputs, date, legacy_b06_config=config_path)

    assert after == before
    assert {row["strategy_id"] for row in after} == {
        "b06_source_lag", "b06_wu_only_lag"
    }


def test_configured_missing_receipt_fails_closed(tmp_path: Path) -> None:
    config_path, _ = config(tmp_path)
    with pytest.raises(FileNotFoundError, match="required B06 legacy receipt missing"):
        ledger.collect(tmp_path / "outputs", "2026-08-28", config_path)


def test_receipt_row_tampering_is_rejected(tmp_path: Path) -> None:
    date = "2026-08-28"
    outputs = tmp_path / "outputs"
    write_json(
        outputs / f"b06_source_lag_recovery_{date}.json",
        {"rows": [b06_row(date, "RECOVERY", "token-recovery")]},
    )
    config_path, config_payload = config(tmp_path)
    receipt = BUILDER.build(outputs, config_payload)
    receipt["sources"][0]["rows"][0]["realized_pnl_usd"] = 999
    destination = outputs / config_payload["receipt_relative_path"]
    write_json(destination, receipt)

    with pytest.raises(ValueError, match="payload hash mismatch|rows hash mismatch"):
        ledger.collect(outputs, date, config_path)


def test_immutable_receipt_refuses_different_overwrite(tmp_path: Path) -> None:
    destination = tmp_path / "receipt.json"
    BUILDER.atomic_create(destination, {"a": 1})
    with pytest.raises(FileExistsError, match="immutable receipt already differs"):
        BUILDER.atomic_create(destination, {"a": 2})


def test_retirement_status_has_zero_trading_mutations(tmp_path: Path) -> None:
    outputs = tmp_path / "outputs"
    config_path, config_payload = config(tmp_path)
    receipt = BUILDER.build(outputs, config_payload)
    BUILDER.atomic_create(outputs / config_payload["receipt_relative_path"], receipt)

    report = REPORTER.build(outputs, config_path)

    assert report["status"] == "RETIRED_EVIDENCE_SEALED"
    assert report["forward_b06_admissions_allowed"] is False
    assert report["historical_pnl_rewritten"] is False
    assert report["trading_mutations"] == 0
