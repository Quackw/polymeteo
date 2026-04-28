from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: Ankara manual pilot decision log.

Creates and audits a manual pilot log for Ankara Tmax.  The log records
trade ideas, pass decisions, evidence, invalidation, risk units, and closeout
results.  It is report-only and does not execute trades or alter runtime.
"""

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


PILOT_DECISION_PATH = Path("reports/analysis/ankara_manual_pilot_decision.json")
PILOT_LOG_PATH = Path("reports/analysis/ankara_pilot_log.csv")
PILOT_LOG_TEMPLATE_PATH = Path("reports/analysis/ankara_pilot_log_template.md")
PILOT_LOG_SUMMARY_PATH = Path("reports/analysis/ankara_pilot_log_summary.md")
PILOT_LOG_GATE_PATH = Path("reports/analysis/ankara_pilot_promotion_gate.md")

PILOT_LOG_FIELDS = [
    "decision_id",
    "created_at_utc",
    "market_date",
    "checkpoint_local",
    "market_slug",
    "bucket_action",
    "entry_price",
    "market_implied_prob",
    "our_probability",
    "edge_pp",
    "spread_pp",
    "risk_pru",
    "decision",
    "thesis",
    "invalidation",
    "evidence_snapshot",
    "operator",
    "closeout_bucket",
    "pnl_pru",
    "process_breach",
    "settlement_surprise",
    "result_status",
    "notes",
]


def initialize_ankara_pilot_log(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = repo_root or Path(".")
    policy = load_policy(root / PILOT_DECISION_PATH)
    log_path = root / PILOT_LOG_PATH
    if not log_path.exists():
        write_csv(log_path, [])
    rows = load_log(log_path)
    summary = summarize_log(rows, policy)
    write_text(root / PILOT_LOG_TEMPLATE_PATH, render_template(policy))
    write_text(root / PILOT_LOG_SUMMARY_PATH, render_summary(summary))
    write_text(root / PILOT_LOG_GATE_PATH, render_gate(summary))
    return summary


def summarize_log(rows: Sequence[Dict[str, Any]], policy: Dict[str, Any]) -> Dict[str, Any]:
    logged = list(rows)
    closed = [row for row in logged if str(row.get("result_status") or "").lower() in {"win", "loss", "void", "pass_reviewed"}]
    entries = [row for row in logged if str(row.get("decision") or "").upper() in {"YES", "NO", "BUY_YES", "BUY_NO"}]
    pass_rows = [row for row in logged if str(row.get("decision") or "").upper() == "PASS"]
    clean_decisions = [
        row
        for row in closed
        if not truthy(row.get("process_breach")) and not truthy(row.get("settlement_surprise"))
    ]
    breaches = [row for row in logged if truthy(row.get("process_breach"))]
    settlement_surprises = [row for row in logged if truthy(row.get("settlement_surprise"))]
    total_risk = sum_float(row.get("risk_pru") for row in entries)
    total_pnl = sum_float(row.get("pnl_pru") for row in closed)
    max_daily = safe_float(policy.get("max_daily_risk_units")) or 0.0
    gate_ready = (
        policy.get("policy_state") == "MANUAL_PILOT_ALLOWED"
        and len(clean_decisions) >= 10
        and not breaches
        and not settlement_surprises
    )
    return {
        "policy_state": policy.get("policy_state", "UNKNOWN"),
        "automation_allowed": bool(policy.get("automation_allowed")),
        "max_daily_risk_units": max_daily,
        "logged_decisions": len(logged),
        "entry_decisions": len(entries),
        "pass_decisions": len(pass_rows),
        "closed_or_reviewed_decisions": len(closed),
        "clean_decisions": len(clean_decisions),
        "process_breaches": len(breaches),
        "settlement_surprises": len(settlement_surprises),
        "total_logged_risk_pru": round(total_risk, 3),
        "total_closed_pnl_pru": round(total_pnl, 3),
        "promotion_gate_ready": gate_ready,
        "remaining_clean_decisions_to_review": max(0, 10 - len(clean_decisions)),
    }


def validate_log_row(row: Dict[str, Any], policy: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    decision = str(row.get("decision") or "").upper()
    risk = safe_float(row.get("risk_pru")) or 0.0
    edge = safe_float(row.get("edge_pp"))
    spread = safe_float(row.get("spread_pp"))
    max_market = safe_float(policy.get("max_market_risk_units")) or 0.0
    max_outcome = safe_float(policy.get("max_single_outcome_risk_units")) or 0.0
    if decision not in {"PASS", "YES", "NO", "BUY_YES", "BUY_NO", "OBSERVE"}:
        errors.append("decision must be PASS, OBSERVE, YES, NO, BUY_YES, or BUY_NO")
    if decision in {"YES", "NO", "BUY_YES", "BUY_NO"}:
        if risk <= 0:
            errors.append("entry decision requires positive risk_pru")
        if risk > max_market:
            errors.append("risk_pru exceeds max one-market PRU")
        if risk > max_outcome:
            errors.append("risk_pru exceeds max one-bucket/outcome PRU")
        if edge is None or edge < 10:
            errors.append("entry decision requires edge_pp >= 10")
        if spread is not None and spread > 8:
            errors.append("entry decision spread_pp exceeds 8")
        if not str(row.get("thesis") or "").strip():
            errors.append("entry decision requires thesis")
        if not str(row.get("invalidation") or "").strip():
            errors.append("entry decision requires invalidation")
    if decision == "PASS" and risk != 0:
        errors.append("PASS decision risk_pru must be 0")
    return errors


def render_template(policy: Dict[str, Any]) -> str:
    return "\n".join(
        [
            "# Ankara Pilot Log Template",
            "",
            "Use this before any manual pilot action. PASS decisions should also be logged when a market was reviewed and rejected.",
            "",
            f"- Policy state: `{policy.get('policy_state', 'UNKNOWN')}`.",
            f"- Max daily risk: `{policy.get('max_daily_risk_units', 0)}` PRU.",
            f"- Max one market: `{policy.get('max_market_risk_units', 0)}` PRU.",
            f"- Max one bucket/outcome: `{policy.get('max_single_outcome_risk_units', 0)}` PRU.",
            "",
            "Required row fields:",
            "",
            "```csv",
            ",".join(PILOT_LOG_FIELDS),
            "```",
            "",
            "Minimum pre-entry note:",
            "",
            "```text",
            "decision_id: ANK-YYYYMMDD-01",
            "market_date:",
            "checkpoint_local: 09:00 / 12:00 / 14:00 / post-peak",
            "bucket_action: e.g. YES 21C / NO 23C / PASS",
            "entry_price:",
            "market_implied_prob:",
            "our_probability:",
            "edge_pp:",
            "spread_pp:",
            "risk_pru:",
            "thesis:",
            "invalidation:",
            "evidence_snapshot: LTAC source + current Tmax path + model/nowcast + market price",
            "```",
            "",
            "Rule: if thesis, invalidation, or edge cannot be written clearly, the decision is PASS.",
        ]
    ) + "\n"


def render_summary(summary: Dict[str, Any]) -> str:
    return "\n".join(
        [
            "# Ankara Pilot Log Summary",
            "",
            f"- Policy state: `{summary['policy_state']}`.",
            f"- Logged decisions: `{summary['logged_decisions']}`.",
            f"- Entry decisions: `{summary['entry_decisions']}`.",
            f"- PASS decisions: `{summary['pass_decisions']}`.",
            f"- Closed/reviewed decisions: `{summary['closed_or_reviewed_decisions']}`.",
            f"- Clean decisions: `{summary['clean_decisions']}`.",
            f"- Process breaches: `{summary['process_breaches']}`.",
            f"- Settlement surprises: `{summary['settlement_surprises']}`.",
            f"- Total logged risk: `{summary['total_logged_risk_pru']}` PRU.",
            f"- Total closed PnL: `{summary['total_closed_pnl_pru']}` PRU.",
            f"- Remaining clean decisions to review: `{summary['remaining_clean_decisions_to_review']}`.",
            f"- Promotion gate ready: `{summary['promotion_gate_ready']}`.",
            "",
            "Interpretation:",
            "",
            "- Empty log means Ankara can be watched, but no risk-limit increase is possible.",
            "- Ten clean logged decisions are required before any manual review of higher limits.",
            "- Any process breach or settlement surprise blocks promotion until postmortem.",
        ]
    ) + "\n"


def render_gate(summary: Dict[str, Any]) -> str:
    status = "READY_FOR_MANUAL_REVIEW" if summary["promotion_gate_ready"] else "NOT_READY"
    blockers = []
    if summary["clean_decisions"] < 10:
        blockers.append(f"needs {10 - summary['clean_decisions']} more clean logged decisions")
    if summary["process_breaches"]:
        blockers.append("process breach present")
    if summary["settlement_surprises"]:
        blockers.append("settlement surprise present")
    if summary["automation_allowed"]:
        blockers.append("policy unexpectedly allows automation")
    if not blockers:
        blockers.append("none")
    return "\n".join(
        [
            "# Ankara Pilot Promotion Gate",
            "",
            f"- Gate status: `{status}`.",
            f"- Clean decisions: `{summary['clean_decisions']}/10`.",
            f"- Blockers: `{'; '.join(blockers)}`.",
            "",
            "Promotion meaning:",
            "",
            "- `READY_FOR_MANUAL_REVIEW` does not mean auto-trading.",
            "- It only allows a human review of whether PRU limits can be adjusted.",
        ]
    ) + "\n"


def load_policy(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {
            "policy_state": "OBSERVE_ONLY",
            "automation_allowed": False,
            "max_daily_risk_units": 0.0,
            "max_market_risk_units": 0.0,
            "max_single_outcome_risk_units": 0.0,
        }
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"policy_state": "OBSERVE_ONLY", "automation_allowed": False}
    return payload if isinstance(payload, dict) else {"policy_state": "OBSERVE_ONLY", "automation_allowed": False}


def load_log(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=PILOT_LOG_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in PILOT_LOG_FIELDS})


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def safe_float(value: Any) -> Optional[float]:
    try:
        if value in {None, ""}:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def sum_float(values: Sequence[Any]) -> float:
    total = 0.0
    for value in values:
        number = safe_float(value)
        if number is not None:
            total += number
    return total


def truthy(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def now_utc_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


if __name__ == "__main__":
    result = initialize_ankara_pilot_log(Path("."))
    print(
        "Ankara pilot log: "
        f"decisions={result['logged_decisions']} clean={result['clean_decisions']}/10 "
        f"gate={result['promotion_gate_ready']}"
    )
