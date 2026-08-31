"""Fail-closed integrity contract for the Polymeteo stabilization window."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping


SCHEMA = "polymeteo_stabilization_freeze_contract_v1"
STATUS = "ACTIVE_HARD_FREEZE"


def parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_contract(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("STABILIZATION_FREEZE_CONTRACT_NOT_OBJECT")
    return value


def validate_freeze(root: Path, contract: Mapping[str, Any]) -> dict[str, Any]:
    safety = contract.get("safety") if isinstance(contract.get("safety"), Mapping) else {}
    targets = contract.get("evidence_targets") if isinstance(contract.get("evidence_targets"), Mapping) else {}
    reasons: list[str] = []
    if contract.get("schema_version") != SCHEMA:
        reasons.append("FREEZE_SCHEMA_INVALID")
    if contract.get("status") != STATUS:
        reasons.append("FREEZE_STATUS_NOT_ACTIVE")
    if parse_time(contract.get("activated_at_utc")) is None:
        reasons.append("FREEZE_BOUNDARY_INVALID")
    if int(targets.get("minimum_strict_completed_trades") or 0) != 3:
        reasons.append("STRICT_TRADE_MINIMUM_CHANGED")
    if int(targets.get("preferred_strict_completed_trades") or 0) != 5:
        reasons.append("STRICT_TRADE_PREFERRED_CHANGED")
    if int(targets.get("minimum_independent_station_days") or 0) != 30:
        reasons.append("STATION_DAY_MINIMUM_CHANGED")
    required_safety = {
        "paper_only": True,
        "live_trading_enabled": False,
        "real_orders_enabled": False,
        "production_risk_enabled": False,
        "telegram_decision_influence": False,
        "historical_pnl_rewritten": False,
    }
    for key, expected in required_safety.items():
        if safety.get(key) is not expected:
            reasons.append(f"FREEZE_SAFETY_INVALID:{key}")

    artifacts = contract.get("protected_artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        reasons.append("PROTECTED_ARTIFACTS_MISSING")
        artifacts = []
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for artifact in artifacts:
        if not isinstance(artifact, Mapping):
            reasons.append("PROTECTED_ARTIFACT_ROW_INVALID")
            continue
        relative = str(artifact.get("path") or "")
        expected = str(artifact.get("sha256") or "")
        relative_path = Path(relative)
        safe_relative = bool(relative and not relative_path.is_absolute() and ".." not in relative_path.parts)
        if not safe_relative or relative in seen:
            reasons.append(f"PROTECTED_ARTIFACT_IDENTITY_INVALID:{relative}")
            continue
        seen.add(relative)
        path = root / relative_path
        actual = sha256(path) if path.is_file() else None
        match = bool(len(expected) == 64 and actual == expected)
        rows.append({
            "path": relative,
            "category": artifact.get("category"),
            "expected_sha256": expected,
            "actual_sha256": actual,
            "match": match,
        })
        if not match:
            reasons.append(f"PROTECTED_ARTIFACT_DRIFT:{relative}")
    return {
        "status": "PROVEN" if not reasons else "BROKEN",
        "contract_id": contract.get("contract_id"),
        "activated_at_utc": contract.get("activated_at_utc"),
        "protected_artifact_count": len(rows),
        "matched_artifact_count": sum(row["match"] for row in rows),
        "reasons": reasons,
        "artifacts": rows,
    }


def assert_freeze(root: Path, contract_path: Path) -> dict[str, Any]:
    report = validate_freeze(root, read_contract(contract_path))
    if report["status"] != "PROVEN":
        raise RuntimeError("STABILIZATION_FREEZE_DRIFT:" + ",".join(report["reasons"]))
    return report
