from __future__ import annotations

import json
from pathlib import Path

from work.audit_pre_live_readiness import audit


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "pre_live_limited_mode_v1.json"


def test_pre_live_contract_is_default_off_and_no_go() -> None:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    result = audit(config, env={}, root=ROOT)

    assert result["status"] == "NO_GO"
    assert result["safe_default_off"] is True
    assert result["order_submission_attempted"] is False
    assert result["risk_envelope"]["zero_caps"] is True
    assert result["risk_envelope"]["allowlist_empty"] is True
    assert "causal_after_cost_profit_not_proven" in result["blockers"]
    assert "immediate_user_confirmation_missing" in result["blockers"]


def test_credential_audit_never_emits_secret_values(tmp_path: Path) -> None:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    sentinel = "TOP_SECRET_SENTINEL"
    env = {
        "POLYMETEO_POLYMARKET_PRIVATE_KEY": sentinel,
        "POLYMETEO_POLYMARKET_API_KEY": sentinel,
        "POLYMETEO_POLYMARKET_API_SECRET": sentinel,
        "POLYMETEO_POLYMARKET_API_PASSPHRASE": sentinel,
        "POLYMETEO_POLYMARKET_FUNDER_ADDRESS": sentinel,
    }
    result = audit(config, env=env, root=tmp_path)

    assert all(result["credential_presence"].values())
    assert sentinel not in json.dumps(result, sort_keys=True)
    assert result["secret_values_emitted"] is False


def test_readiness_cannot_pass_without_positive_caps_allowlist_and_confirmation(tmp_path: Path) -> None:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    config["evidence_admission"]["current_profit_proven"] = True
    env = {names[0]: "present" for names in (
        ("POLYMETEO_POLYMARKET_PRIVATE_KEY",),
        ("POLYMETEO_POLYMARKET_API_KEY",),
        ("POLYMETEO_POLYMARKET_API_SECRET",),
        ("POLYMETEO_POLYMARKET_API_PASSPHRASE",),
        ("POLYMETEO_POLYMARKET_FUNDER_ADDRESS",),
    )}
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "auto_bot_kill_switch").touch()

    result = audit(config, env=env, root=tmp_path)

    assert result["status"] == "NO_GO"
    assert "live_risk_limits_not_authorized" in result["blockers"]
    assert "live_allowlist_empty" in result["blockers"]
    assert "immediate_user_confirmation_missing" in result["blockers"]
