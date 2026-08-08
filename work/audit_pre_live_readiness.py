#!/usr/bin/env python3
"""Fail-closed, read-only readiness audit for a future limited live mode.

The auditor never imports an order executor, signs an order, changes risk, or
prints credential values.  Presence checks are boolean-only.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


REQUIRED_CREDENTIAL_GROUPS = {
    "private_key": ("POLYMETEO_POLYMARKET_PRIVATE_KEY", "PRIVATE_KEY"),
    "api_key": ("POLYMETEO_POLYMARKET_API_KEY", "POLYMARKET_API_KEY", "API_KEY"),
    "api_secret": ("POLYMETEO_POLYMARKET_API_SECRET", "POLYMARKET_API_SECRET", "SECRET"),
    "api_passphrase": (
        "POLYMETEO_POLYMARKET_API_PASSPHRASE",
        "POLYMARKET_API_PASSPHRASE",
        "PASSPHRASE",
    ),
    "funder_address": (
        "POLYMETEO_POLYMARKET_FUNDER_ADDRESS",
        "POLYMETEO_POLYMARKET_DEPOSIT_WALLET_ADDRESS",
        "FUNDER_ADDRESS",
        "DEPOSIT_WALLET_ADDRESS",
    ),
}


def _now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _presence_only(env: Mapping[str, str]) -> dict[str, bool]:
    return {
        label: any(bool(str(env.get(name) or "").strip()) for name in names)
        for label, names in REQUIRED_CREDENTIAL_GROUPS.items()
    }


def audit(config: Mapping[str, Any], *, env: Mapping[str, str], root: Path) -> dict[str, Any]:
    safety = dict(config.get("safety") or {})
    risk = dict(config.get("risk_envelope") or {})
    gates = dict(config.get("required_gates") or {})
    evidence = dict(config.get("evidence_admission") or {})
    paths = dict(config.get("paths") or {})

    credentials = _presence_only(env)
    kill_path = root / str(gates.get("kill_switch_path") or "")
    audit_path = root / str(paths.get("audit_journal") or "")
    runbook_path = root / str(paths.get("runbook") or "")

    safe_default_off = all(
        safety.get(key) is False
        for key in (
            "live_enabled",
            "order_submission_enabled",
            "telegram_trading_actions_enabled",
            "risk_changes_authorized",
            "explicit_user_confirmation_recorded",
        )
    )
    zero_caps = all(float(risk.get(key) or 0.0) == 0.0 for key in (
        "max_order_usd",
        "max_open_position_usd",
        "daily_stake_cap_usd",
        "daily_loss_cap_usd",
        "total_live_cap_usd",
    )) and int(risk.get("max_orders_per_day") or 0) == 0
    empty_allowlist = not list(risk.get("allowlisted_station_dates") or [])
    profit_proven = evidence.get("current_profit_proven") is True

    blockers: list[str] = []
    if not all(credentials.values()):
        blockers.append("credential_presence_incomplete")
    if not kill_path.exists():
        blockers.append("kill_switch_not_armed")
    if zero_caps:
        blockers.append("live_risk_limits_not_authorized")
    if empty_allowlist:
        blockers.append("live_allowlist_empty")
    if not profit_proven:
        blockers.append("causal_after_cost_profit_not_proven")
    if safety.get("explicit_user_confirmation_recorded") is not True:
        blockers.append("immediate_user_confirmation_missing")
    if not runbook_path.is_file():
        blockers.append("runbook_missing")

    return {
        "schema_version": 1,
        "generated_at_utc": _now_utc(),
        "status": "NO_GO" if blockers else "READY_FOR_EXPLICIT_ENABLE_DECISION",
        "order_submission_attempted": False,
        "secret_values_emitted": False,
        "safe_default_off": safe_default_off,
        "credential_presence": credentials,
        "kill_switch": {"required": True, "armed": kill_path.exists()},
        "risk_envelope": {
            "zero_caps": zero_caps,
            "allowlist_empty": empty_allowlist,
            "allowed_sides_empty": not list(risk.get("allowed_sides") or []),
        },
        "evidence": {
            "profit_proven": profit_proven,
            "minimum_new_causal_official_closes": int(
                evidence.get("minimum_new_causal_official_closes") or 0
            ),
        },
        "operations": {
            "runbook_present": runbook_path.is_file(),
            "audit_journal_configured": bool(str(paths.get("audit_journal") or "")),
            "audit_journal_exists": audit_path.is_file(),
        },
        "blockers": blockers,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    result = audit(config, env=os.environ, root=args.root.resolve())
    rendered = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if result["status"] != "BROKEN" else 2


if __name__ == "__main__":
    raise SystemExit(main())
