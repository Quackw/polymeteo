#!/usr/bin/env python3
"""Read-only integrity audit for the prospective degree-transition cohort."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any


ROLES = {
    "current_yes",
    "current_no",
    "higher_step_1_yes",
    "higher_step_2_yes",
}
POLICIES = {"fast_tp25", "partial_25_75", "hold"}
KNOWN_REPORTING_ONLY_ADAPTER_VERSION_SETS = {
    frozenset(
        {
            # 9943617b: comparison entry-unavailable reporting.
            "59274f61d9df992be9e1be9ffc96020ad6c938808d446290b7caeb69747e42f2",
            # 4685b448: correct "without largest winner" aggregation.
            "7b38847e198c325b091d7c8c9f3b9b58a02a6890cecaa2e1272ac4da026b46af",
        }
    )
}


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return payload


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(
        prefix=f".{path.name}.",
        dir=path.parent,
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def position_passports(position: dict[str, Any]) -> list[dict[str, Any]]:
    if position.get("position_type") == "transition_pair":
        return [
            leg.get("entry_passport")
            for leg in (position.get("legs") or {}).values()
            if isinstance(leg, dict)
            and isinstance(leg.get("entry_passport"), dict)
        ]
    passport = position.get("entry_passport")
    return [passport] if isinstance(passport, dict) else []


def audit_cohort(
    state: dict[str, Any],
    report: dict[str, Any],
) -> dict[str, Any]:
    collections = {
        name: state.get(name) or {}
        for name in ("active", "awaiting_settlement", "closed")
    }
    errors: list[str] = []
    warnings: list[str] = []

    for name, collection in collections.items():
        if not isinstance(collection, dict):
            errors.append(f"{name}_is_not_object")
            collections[name] = {}

    key_sets = {
        name: set(collection)
        for name, collection in collections.items()
    }
    overlaps = {
        f"{left}_and_{right}": sorted(key_sets[left] & key_sets[right])
        for left, right in (
            ("active", "awaiting_settlement"),
            ("active", "closed"),
            ("awaiting_settlement", "closed"),
        )
        if key_sets[left] & key_sets[right]
    }
    if overlaps:
        errors.append("position_exists_in_multiple_lifecycle_collections")

    rows: list[dict[str, Any]] = []
    for lifecycle, collection in collections.items():
        for key, position in collection.items():
            if not isinstance(position, dict):
                errors.append(f"invalid_position:{lifecycle}:{key}")
                continue
            rows.append(
                {
                    "key": str(key),
                    "lifecycle": lifecycle,
                    "position": position,
                }
            )

    expected_entries = len(rows)
    if int(report.get("entries") or 0) != expected_entries:
        errors.append("report_entry_count_mismatch")
    for report_key, lifecycle in (
        ("open", "active"),
        ("awaiting_official_settlement", "awaiting_settlement"),
        ("closed", "closed"),
    ):
        if int(report.get(report_key) or 0) != len(collections[lifecycle]):
            errors.append(f"report_{report_key}_count_mismatch")

    city_dates = Counter()
    missing_passports: list[str] = []
    missing_roles: dict[str, list[str]] = {}
    extra_roles: dict[str, list[str]] = {}
    contract_hashes: Counter[str] = Counter()
    adapter_hashes: Counter[str] = Counter()
    incomplete_closed_policies: list[str] = []
    incomplete_comparison_settlement: dict[str, list[str]] = {}

    for row in rows:
        key = row["key"]
        position = row["position"]
        city = str(position.get("city") or position.get("station") or key)
        market_date = str(position.get("market_date") or "")
        if row["lifecycle"] in {"active", "awaiting_settlement"}:
            city_dates[(city, market_date)] += 1

        passports = position_passports(position)
        if (
            position.get("entry_passport_status") != "complete"
            and position.get("position_type") != "transition_pair"
        ):
            missing_passports.append(key)
        if not passports:
            missing_passports.append(key)
        for passport in passports:
            adapter_hash = str(passport.get("adapter_code_sha256") or "")
            contract_hash = str(passport.get("contract_code_sha256") or "")
            if adapter_hash:
                adapter_hashes[adapter_hash] += 1
            if contract_hash:
                contract_hashes[contract_hash] += 1

        tracks = position.get("comparison_tracks")
        actual_roles = set(tracks) if isinstance(tracks, dict) else set()
        if ROLES - actual_roles:
            missing_roles[key] = sorted(ROLES - actual_roles)
        if actual_roles - ROLES:
            extra_roles[key] = sorted(actual_roles - ROLES)

        if (
            row["lifecycle"] == "closed"
            and position.get("official_result_confirmed") is True
            and position.get("local_day_finished") is True
        ):
            pnl = position.get("pnl")
            if not isinstance(pnl, dict) or not POLICIES.issubset(pnl):
                incomplete_closed_policies.append(key)
            results = position.get("comparison_results")
            unsettled_roles = []
            for role in ROLES:
                result = (
                    results.get(role)
                    if isinstance(results, dict)
                    else None
                )
                status = (
                    result.get("status")
                    if isinstance(result, dict)
                    else None
                )
                if status not in {
                    "officially_settled",
                    "entry_unavailable",
                }:
                    unsettled_roles.append(role)
            if unsettled_roles:
                incomplete_comparison_settlement[key] = sorted(
                    unsettled_roles
                )

    duplicate_open_city_dates = {
        f"{city}|{market_date}": count
        for (city, market_date), count in city_dates.items()
        if count > 1
    }
    if duplicate_open_city_dates:
        errors.append("multiple_open_monetary_positions_per_city_date")
    if missing_passports:
        errors.append("missing_or_incomplete_entry_passport")
    if missing_roles:
        errors.append("missing_comparison_role")
    if extra_roles:
        errors.append("unexpected_comparison_role")
    if len(contract_hashes) > 1:
        errors.append("mixed_trading_contract_versions")
    if incomplete_closed_policies:
        errors.append("official_close_missing_exit_policy")
    if incomplete_comparison_settlement:
        warnings.append("official_close_waiting_for_comparison_settlement")
    adapter_version_set = frozenset(adapter_hashes)
    frozen_evidence = report.get("frozen_evidence_cohort") or {}
    frozen_version_locked = (
        frozen_evidence.get("version_locked") is True
        and bool(frozen_evidence.get("adapter_code_sha256"))
        and bool(frozen_evidence.get("contract_code_sha256"))
    )
    if len(adapter_hashes) > 1:
        if frozen_version_locked:
            warnings.append(
                "multiple_historical_adapter_versions_partitioned"
            )
            adapter_version_classification = (
                "frozen_evidence_version_locked"
            )
        elif (
            adapter_version_set
            in KNOWN_REPORTING_ONLY_ADAPTER_VERSION_SETS
        ):
            warnings.append(
                "multiple_exact_adapter_versions_reporting_only"
            )
            adapter_version_classification = (
                "same_trading_mechanics_reporting_only_change"
            )
        else:
            warnings.append(
                "multiple_exact_adapter_versions_unreviewed"
            )
            adapter_version_classification = "review_required"
    elif adapter_hashes:
        adapter_version_classification = "single_exact_version"
    else:
        adapter_version_classification = "missing_version_evidence"

    safety = report.get("safety") or {}
    unsafe = {
        key: safety.get(key)
        for key in (
            "paper_only",
            "shadow_only",
            "telegram_sent",
            "orders_sent",
            "live_flags_changed",
            "risk_limits_changed",
        )
        if (
            (key in {"paper_only", "shadow_only"} and safety.get(key) is not True)
            or (
                key
                not in {"paper_only", "shadow_only"}
                and safety.get(key) is not False
            )
        )
    }
    if unsafe:
        errors.append("paper_safety_contract_broken")

    status = "FAIL" if errors else ("WARN" if warnings else "PASS")
    return {
        "schema_version": "degree_transition_cohort_audit_v1",
        "status": status,
        "positions": {
            "total": expected_entries,
            "active": len(collections["active"]),
            "awaiting_settlement": len(
                collections["awaiting_settlement"]
            ),
            "closed": len(collections["closed"]),
        },
        "errors": sorted(set(errors)),
        "warnings": sorted(set(warnings)),
        "details": {
            "lifecycle_overlaps": overlaps,
            "duplicate_open_city_dates": duplicate_open_city_dates,
            "missing_passports": sorted(set(missing_passports)),
            "missing_comparison_roles": missing_roles,
            "unexpected_comparison_roles": extra_roles,
            "closed_missing_exit_policies": incomplete_closed_policies,
            "closed_waiting_comparison_settlement": (
                incomplete_comparison_settlement
            ),
            "adapter_versions": dict(sorted(adapter_hashes.items())),
            "adapter_version_classification": (
                adapter_version_classification
            ),
            "trading_contract_versions": dict(
                sorted(contract_hashes.items())
            ),
            "unsafe_flags": unsafe,
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    audit = audit_cohort(load_json(args.state), load_json(args.report))
    if args.output is not None:
        atomic_json(args.output, audit)
    print(json.dumps(audit, ensure_ascii=False, sort_keys=True))
    return 1 if audit["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
