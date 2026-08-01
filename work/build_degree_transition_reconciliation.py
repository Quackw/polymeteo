#!/usr/bin/env python3
"""Build one honest read-only reconciliation for the paper cohort."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


POLICIES = ("fast_tp25", "partial_25_75", "hold")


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


def policy_values(payload: Any) -> dict[str, float]:
    source = payload if isinstance(payload, dict) else {}
    return {
        policy: round(float(source.get(policy) or 0.0), 6)
        for policy in POLICIES
    }


def selected_entry_passports(
    cohort_report: dict[str, Any],
    frozen_evidence: dict[str, Any],
    frozen_version_locked: bool,
) -> dict[str, Any]:
    if not frozen_version_locked:
        return cohort_report.get("entry_passports") or {}

    # Membership in the frozen evidence cohort already requires a complete,
    # versioned entry passport.  Report only that selected cohort here rather
    # than the passports from the full historical state.
    entries = int(frozen_evidence.get("entries") or 0)
    return {
        "scope": "frozen_evidence_cohort",
        "positions_by_status": {"complete": entries},
        "positions_complete": entries,
        "positions_total": entries,
    }


def build_reconciliation(
    cohort_report: dict[str, Any],
    cohort_audit: dict[str, Any],
    census_report: dict[str, Any],
) -> dict[str, Any]:
    audit_status = str(cohort_audit.get("status") or "MISSING")
    audit_ok = audit_status in {"PASS", "WARN"}
    audit_warnings = set(cohort_audit.get("warnings") or [])
    frozen_evidence = cohort_report.get("frozen_evidence_cohort") or {}
    frozen_version_locked = (
        frozen_evidence.get("version_locked") is True
        and bool(frozen_evidence.get("adapter_code_sha256"))
        and bool(frozen_evidence.get("contract_code_sha256"))
    )
    version_review_ok = (
        frozen_version_locked
        or (
            "multiple_exact_adapter_versions_unreviewed"
            not in audit_warnings
        )
    )
    raw_official_closed = int(
        cohort_report.get("officially_settled_closed") or 0
    )
    hko_contract = (
        (cohort_audit.get("details") or {}).get(
            "frozen_hko_source_contract"
        )
        or {}
    )
    hko_contract_applies = hko_contract.get("applicable") is True
    official_closed = int(
        hko_contract.get(
            "eligible_officially_settled_closed",
            raw_official_closed,
        )
        if hko_contract_applies
        else raw_official_closed
        or 0
    )
    raw_gate = cohort_report.get("evidence_gate") or {}
    gate = dict(raw_gate)
    if hko_contract_applies:
        gate["independent_closed"] = int(
            hko_contract.get(
                "eligible_independent_closed",
                gate.get("independent_closed") or 0,
            )
        )
        gate["independent_days"] = int(
            hko_contract.get(
                "eligible_independent_days",
                gate.get("independent_days") or 0,
            )
        )
        gate["met"] = bool(
            gate["independent_closed"]
            >= int(gate.get("required_independent_closed") or 20)
            and gate["independent_days"]
            >= int(gate.get("required_independent_days") or 3)
        )
        gate["excluded_hko_source_contract_positions"] = len(
            hko_contract.get("invalid_officially_closed_hko_positions") or []
        )
    post_repair_gate = (
        (cohort_audit.get("details") or {}).get(
            "post_repair_evidence_gate"
        )
        or {}
    )
    completion_gate = post_repair_gate if post_repair_gate else gate
    gate_met = completion_gate.get("met") is True
    financial_claims_allowed = (
        audit_ok
        and version_review_ok
        and official_closed > 0
    )

    if not audit_ok:
        status = "INTEGRITY_FAILED"
    elif not version_review_ok:
        status = "VERSION_REVIEW_REQUIRED"
    elif gate_met:
        status = "EVIDENCE_GATE_MET"
    elif official_closed:
        status = "COLLECTING_MORE_OFFICIAL_CLOSES"
    else:
        status = "WAITING_FOR_FIRST_OFFICIAL_CLOSE"

    if not financial_claims_allowed:
        pnl_source: dict[str, Any] = {}
        without_largest_source: dict[str, Any] = {}
    elif hko_contract_applies:
        pnl_source = hko_contract.get("eligible_pnl_after_costs") or {}
        without_largest_source = (
            hko_contract.get("eligible_pnl_without_largest_winner") or {}
        )
    else:
        pnl_source = cohort_report.get("pnl_after_costs") or {}
        without_largest_source = (
            cohort_report.get("pnl_without_largest_winner") or {}
        )
    selected_pnl = policy_values(pnl_source)
    without_largest = policy_values(without_largest_source)

    census_claims_ready = (
        census_report.get("financial_claims_ready") is True
    )
    return {
        "schema_version": "degree_transition_reconciliation_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "authoritative_financial_source": (
            "prospective_passport_cohort_only"
        ),
        "financial_claims_allowed": financial_claims_allowed,
        "selected_positions": {
            "entries": int(
                (
                    frozen_evidence.get("entries")
                    if frozen_version_locked
                    else cohort_report.get("entries")
                )
                or 0
            ),
            "open": int(
                (
                    frozen_evidence.get("open")
                    if frozen_version_locked
                    else cohort_report.get("open")
                )
                or 0
            ),
            "awaiting_official_settlement": int(
                (
                    frozen_evidence.get(
                        "awaiting_official_settlement"
                    )
                    if frozen_version_locked
                    else cohort_report.get(
                        "awaiting_official_settlement"
                    )
                )
                or 0
            ),
            "closed": int(
                (
                    frozen_evidence.get("closed")
                    if frozen_version_locked
                    else cohort_report.get("closed")
                )
                or 0
            ),
            "officially_settled_closed": official_closed,
            "raw_officially_settled_closed": raw_official_closed,
            "hko_source_contract": hko_contract,
            "provisional_replacement_closed": int(
                (
                    frozen_evidence.get("provisional_replacement_closed")
                    if frozen_version_locked
                    else cohort_report.get(
                        "provisional_replacement_closed"
                    )
                )
                or 0
            ),
            "pnl_after_costs": selected_pnl,
            "pnl_without_largest_winner": without_largest,
            "comparison_portfolios": cohort_report.get(
                "comparison_portfolios"
            )
            or {},
            "entry_passports": selected_entry_passports(
                cohort_report,
                frozen_evidence,
                frozen_version_locked,
            ),
            "open_exit_evidence": (
                (cohort_audit.get("details") or {}).get(
                    "frozen_open_exit_evidence"
                )
                or {}
            ),
            "passport_coverage": (
                (cohort_audit.get("details") or {}).get(
                    "frozen_passport_coverage"
                )
                or {}
            ),
            "code_versions": cohort_report.get("cohort_code_versions") or {},
            "evidence_gate": gate,
            "post_repair_evidence_gate": post_repair_gate,
            "frozen_evidence_cohort": frozen_evidence,
            "decision": cohort_report.get("decision"),
        },
        "observation_census": {
            "event_count": int(census_report.get("census_event_count") or 0),
            "execution_status_counts": (
                census_report.get("execution_status_counts") or {}
            ),
            "closed_scored": int(
                census_report.get("all_signals_closed_scored") or 0
            ),
            "unscored_or_open": int(
                census_report.get("all_signals_unscored_or_open") or 0
            ),
            "financial_claims_ready": census_claims_ready,
            "financial_claims_blockers": (
                census_report.get("financial_claims_blockers") or []
            ),
            "pnl_is_authoritative": False,
            "note": (
                "observations_are_not_trades_and_are_never_added_to_"
                "prospective_pnl"
            ),
        },
        "integrity": {
            "status": audit_status,
            "errors": cohort_audit.get("errors") or [],
            "warnings": cohort_audit.get("warnings") or [],
            "positions": cohort_audit.get("positions") or {},
            "adapter_version_classification": (
                (cohort_audit.get("details") or {}).get(
                    "adapter_version_classification"
                )
            ),
        },
        "safety": cohort_report.get("safety") or {},
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cohort-report", type=Path, required=True)
    parser.add_argument("--cohort-audit", type=Path, required=True)
    parser.add_argument("--census-report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    report = build_reconciliation(
        load_json(args.cohort_report),
        load_json(args.cohort_audit),
        load_json(args.census_report),
    )
    atomic_json(args.output, report)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 1 if report["status"] == "INTEGRITY_FAILED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
