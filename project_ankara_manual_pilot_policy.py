from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: Ankara manual pilot sizing and risk policy.

Report-only policy generator.  It converts the current Ankara evidence state
into strict manual-pilot rules.  It does not place trades, change live truth,
change thresholds, alter Telegram routing, or enable automation.
"""

import csv
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


SETTLEMENT_CONTRACT_PATH = Path("reports/analysis/ankara_settlement_contract.md")
REPAIR_REPORT_PATH = Path("reports/analysis/ankara_recent_ltac_archive_repair.md")
POLICY_MD_PATH = Path("reports/analysis/ankara_manual_pilot_sizing_policy.md")
RULES_CSV_PATH = Path("reports/analysis/ankara_manual_pilot_risk_rules.csv")
CHECKLIST_MD_PATH = Path("reports/analysis/ankara_manual_pilot_go_no_go_checklist.md")
DECISION_JSON_PATH = Path("reports/analysis/ankara_manual_pilot_decision.json")


def build_ankara_manual_pilot_policy(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    root = repo_root or Path(".")
    evidence = read_evidence(root)
    decision = decide_policy_state(evidence)
    rules = risk_rules()
    checklist = checklist_items()

    write_text(root / POLICY_MD_PATH, render_policy(evidence, decision, rules, checklist))
    write_csv(root / RULES_CSV_PATH, rules)
    write_text(root / CHECKLIST_MD_PATH, render_checklist(decision, checklist))
    write_json(root / DECISION_JSON_PATH, decision)
    return decision


def read_evidence(root: Path) -> Dict[str, Any]:
    contract = read_text(root / SETTLEMENT_CONTRACT_PATH)
    repair = read_text(root / REPAIR_REPORT_PATH)
    return {
        "settlement_status": extract_backtick_value(contract, "Status") or "UNKNOWN",
        "station_status": extract_backtick_value(contract, "Settlement station evidence") or "UNKNOWN",
        "closed_events": extract_int(contract, "Closed events found"),
        "comparable_rows": extract_int(contract, "Comparable LTAC rows"),
        "matches": extract_int(contract, "Bucket matches"),
        "mismatches": extract_int(contract, "Bucket mismatches"),
        "match_rate": extract_float(contract, "Match rate"),
        "repair_added_dates": extract_int(repair, "Added local dates"),
        "repair_casebook_rows": extract_int(repair, "Casebook rows after repair"),
    }


def decide_policy_state(evidence: Dict[str, Any]) -> Dict[str, Any]:
    settlement_ok = evidence.get("settlement_status") == "CONFIRMED"
    station_ok = evidence.get("station_status") == "CONFIRMED_SOURCE_LTAC"
    matches = int(evidence.get("matches") or 0)
    comparable = int(evidence.get("comparable_rows") or 0)
    mismatches = int(evidence.get("mismatches") or 0)
    casebook_rows = int(evidence.get("repair_casebook_rows") or 0)
    evidence_ok = settlement_ok and station_ok and matches >= 3 and comparable >= matches and mismatches == 0 and casebook_rows == 0
    state = "MANUAL_PILOT_ALLOWED" if evidence_ok else "OBSERVE_ONLY"
    max_daily_risk_units = 1.0 if evidence_ok else 0.0
    max_market_risk_units = 0.5 if evidence_ok else 0.0
    max_single_outcome_risk_units = 0.25 if evidence_ok else 0.0
    return {
        "policy_state": state,
        "evidence_ok": evidence_ok,
        "settlement_status": evidence.get("settlement_status"),
        "station_status": evidence.get("station_status"),
        "matches": matches,
        "comparable_rows": comparable,
        "mismatches": mismatches,
        "repair_casebook_rows": casebook_rows,
        "max_daily_risk_units": max_daily_risk_units,
        "max_market_risk_units": max_market_risk_units,
        "max_single_outcome_risk_units": max_single_outcome_risk_units,
        "automation_allowed": False,
        "aggressive_sizing_allowed": False,
        "live_truth_change_allowed": False,
        "reason": "Ankara settlement is confirmed at report level, but this is still a manual pilot with strict sizing."
        if evidence_ok
        else "Ankara evidence gates are not clean enough for manual pilot sizing.",
    }


def risk_rules() -> List[Dict[str, Any]]:
    return [
        {
            "rule_id": "ANK-PILOT-001",
            "category": "mode",
            "rule": "manual_only",
            "threshold": "always",
            "action": "No automated entries, no auto-hedge, no scheduled trading.",
            "severity": "hard_gate",
        },
        {
            "rule_id": "ANK-PILOT-002",
            "category": "daily_risk",
            "rule": "max_daily_risk",
            "threshold": "1.00 pilot risk unit",
            "action": "Stop all Ankara entries for the day once total possible loss reaches 1 PRU.",
            "severity": "hard_gate",
        },
        {
            "rule_id": "ANK-PILOT-003",
            "category": "market_risk",
            "rule": "max_single_market_risk",
            "threshold": "0.50 pilot risk unit",
            "action": "Do not risk more than 0.5 PRU on one Ankara daily market.",
            "severity": "hard_gate",
        },
        {
            "rule_id": "ANK-PILOT-004",
            "category": "outcome_risk",
            "rule": "max_single_bucket_risk",
            "threshold": "0.25 pilot risk unit",
            "action": "Split risk; never concentrate the pilot on one bucket/outcome.",
            "severity": "hard_gate",
        },
        {
            "rule_id": "ANK-PILOT-005",
            "category": "edge_gate",
            "rule": "minimum_edge",
            "threshold": ">= 10 percentage points after fees/slippage",
            "action": "If edge is below 10pp or cannot be computed from CLOB snapshot, pass.",
            "severity": "hard_gate",
        },
        {
            "rule_id": "ANK-PILOT-006",
            "category": "price_gate",
            "rule": "avoid_bad_liquidity",
            "threshold": "spread > 8pp OR thin book",
            "action": "Pass unless price improves; do not chase stale quotes.",
            "severity": "hard_gate",
        },
        {
            "rule_id": "ANK-PILOT-007",
            "category": "truth_gate",
            "rule": "settlement_source_must_be_clean",
            "threshold": "LTAC/WU source current + no missing closeout data",
            "action": "If LTAC/WU current or closeout evidence is stale/missing, observe only.",
            "severity": "hard_gate",
        },
        {
            "rule_id": "ANK-PILOT-008",
            "category": "anomaly_guard",
            "rule": "no_single_spike_dependency",
            "threshold": "single observation changes winning bucket without support",
            "action": "Pass or wait for next observation; never size from an isolated spike.",
            "severity": "hard_gate",
        },
        {
            "rule_id": "ANK-PILOT-009",
            "category": "model_conflict",
            "rule": "no_large_model_disagreement",
            "threshold": "model/nowcast spread > 1.5C near line",
            "action": "Pass unless live observations have already resolved the conflict.",
            "severity": "hard_gate",
        },
        {
            "rule_id": "ANK-PILOT-010",
            "category": "timing",
            "rule": "checkpoint_only",
            "threshold": "allowed review windows 09:00, 12:00, 14:00, post-peak",
            "action": "Do not make new decisions between checkpoints unless market reprices dramatically.",
            "severity": "soft_gate",
        },
        {
            "rule_id": "ANK-PILOT-011",
            "category": "loss_stop",
            "rule": "two_bad_days_pause",
            "threshold": "2 pilot losses or 1 settlement surprise",
            "action": "Pause Ankara pilot until a written postmortem is produced.",
            "severity": "hard_gate",
        },
        {
            "rule_id": "ANK-PILOT-012",
            "category": "promotion",
            "rule": "no_scale_without_log",
            "threshold": "10 manually logged pilot decisions with no process breach",
            "action": "Do not increase risk limits before the pilot log reaches 10 clean decisions.",
            "severity": "hard_gate",
        },
    ]


def checklist_items() -> List[Dict[str, str]]:
    return [
        {"item": "Settlement source still LTAC/WU", "go": "CONFIRMED", "no_go": "Any station ambiguity"},
        {"item": "Latest LTAC observation is current", "go": "Fresh enough for current checkpoint", "no_go": "Stale or missing source"},
        {"item": "Market CLOB snapshot captured", "go": "Entry price and spread recorded", "no_go": "No CLOB or stale odds"},
        {"item": "Edge is measurable", "go": ">=10pp after slippage", "no_go": "Edge unknown or <10pp"},
        {"item": "No anomaly dependency", "go": "Bucket not decided by isolated spike", "no_go": "Single spike / impossible jump"},
        {"item": "Timing checkpoint valid", "go": "09:00, 12:00, 14:00, or post-peak", "no_go": "Random impulse trade"},
        {"item": "Risk budget available", "go": "Daily risk <1 PRU and market risk <0.5 PRU", "no_go": "Limit already used"},
        {"item": "Operator note written before entry", "go": "Why this bucket, why now, what invalidates it", "no_go": "No written thesis"},
    ]


def render_policy(
    evidence: Dict[str, Any],
    decision: Dict[str, Any],
    rules: Sequence[Dict[str, Any]],
    checklist: Sequence[Dict[str, str]],
) -> str:
    return "\n".join(
        [
            "# Ankara Manual Pilot Sizing Policy",
            "",
            "Status: **MANUAL PILOT ONLY**.",
            "",
            "This policy defines when Ankara can be reviewed for a tiny manual Polymarket pilot. It does not authorize automation, aggressive sizing, live truth changes, settlement override, or Telegram trading signals.",
            "",
            "## Evidence Base",
            "",
            f"- Settlement status: `{evidence.get('settlement_status')}`.",
            f"- Settlement station: `{evidence.get('station_status')}`.",
            f"- Comparable settlement matches: `{evidence.get('matches')}/{evidence.get('comparable_rows')}`.",
            f"- Mismatches: `{evidence.get('mismatches')}`.",
            f"- Recent repair casebook rows: `{evidence.get('repair_casebook_rows')}`.",
            f"- Policy state: `{decision.get('policy_state')}`.",
            "",
            "## Pilot Risk Unit",
            "",
            "`1 PRU` = one manually chosen pilot risk unit. It should be small enough that losing it does not change behavior, confidence, or next-day operations. The system does not set this amount automatically.",
            "",
            "Hard limits:",
            "",
            f"- Max daily Ankara risk: `{decision.get('max_daily_risk_units')}` PRU.",
            f"- Max one Ankara market risk: `{decision.get('max_market_risk_units')}` PRU.",
            f"- Max one bucket/outcome risk: `{decision.get('max_single_outcome_risk_units')}` PRU.",
            "- Max open Ankara markets at once: `1`.",
            "- Max manual pilot decisions before review: `10`.",
            "",
            "## When We May Look",
            "",
            "- Only around structured checkpoints: 09:00, 12:00, 14:00 local, or post-peak once the day is mostly resolved.",
            "- Only when LTAC/WU source is current and market CLOB is available.",
            "- Only when the line is close enough that our forecast/observation edge can be measured.",
            "",
            "## When We Must Pass",
            "",
            "- Edge cannot be quantified from a fresh CLOB snapshot.",
            "- Edge is below 10 percentage points after spread/slippage.",
            "- The bucket depends on one isolated sensor spike or an impossible temperature jump.",
            "- Model/nowcast spread is above 1.5C near the market line and live observations have not resolved it.",
            "- LTAC/WU source is stale, missing, or station evidence changes.",
            "- We already used the daily PRU budget.",
            "- There is no written pre-entry thesis.",
            "",
            "## Risk Rules",
            "",
            "| Rule | Category | Threshold | Action |",
            "| --- | --- | --- | --- |",
            *[
                f"| `{row['rule_id']}` | {row['category']} | {row['threshold']} | {row['action']} |"
                for row in rules
            ],
            "",
            "## Operator Rule",
            "",
            "If the trade idea cannot be explained in two sentences using settlement source, current Tmax path, market price, and invalidation point, the action is `PASS`.",
        ]
    ) + "\n"


def render_checklist(decision: Dict[str, Any], checklist: Sequence[Dict[str, str]]) -> str:
    return "\n".join(
        [
            "# Ankara Manual Pilot Go/No-Go Checklist",
            "",
            f"Policy state: `{decision.get('policy_state')}`.",
            "",
            "Before any manual pilot entry, every row must be `GO`. One `NO-GO` means pass.",
            "",
            "| Check | GO | NO-GO |",
            "| --- | --- | --- |",
            *[f"| {row['item']} | {row['go']} | {row['no_go']} |" for row in checklist],
            "",
            "Required pre-entry note:",
            "",
            "```text",
            "Market:",
            "Bucket/action:",
            "Entry price / spread:",
            "Our probability / market implied:",
            "Evidence: settlement + LTAC state + model/nowcast path:",
            "Invalidation:",
            "Risk used in PRU:",
            "```",
        ]
    ) + "\n"


def extract_backtick_value(text: str, label: str) -> str:
    pattern = rf"- {re.escape(label)}:\s*`([^`]+)`"
    match = re.search(pattern, text)
    return match.group(1).strip() if match else ""


def extract_int(text: str, label: str) -> int:
    value = extract_backtick_value(text, label)
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def extract_float(text: str, label: str) -> float:
    value = extract_backtick_value(text, label)
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def read_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields: List[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


if __name__ == "__main__":
    result = build_ankara_manual_pilot_policy(Path("."))
    print(
        "Ankara manual pilot policy: "
        f"state={result['policy_state']} max_daily={result['max_daily_risk_units']}PRU "
        f"max_market={result['max_market_risk_units']}PRU"
    )
