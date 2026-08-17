#!/usr/bin/env python3
"""Build a fail-closed money-launch readiness board without placing orders."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
CANONICAL_ARBITER = re.compile(r"weather_strategy_arbiter_\d{4}-\d{2}-\d{2}\.json")


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def strategy_evidence(out: Path) -> dict[str, Any]:
    rows: dict[str, dict[str, Any]] = {}
    for path in sorted(out.glob("weather_strategy_arbiter_*.json")):
        if not CANONICAL_ARBITER.fullmatch(path.name):
            continue
        payload = read_json(path)
        for row in payload.get("rows", []):
            if not isinstance(row, dict) or row.get("shadow_permission") != "SHADOW_PAPER_ONLY":
                continue
            key = str(row.get("signal_key") or "")
            if key:
                rows[key] = row

    causal = list(rows.values())
    closed = [row for row in causal if row.get("status") == "paper_tp_closed"]
    proof_audit = read_json(out / "weather_arbiter_exit_proof_audit.json")
    proof_summary = proof_audit.get("summary", {})
    proof_available = bool(proof_summary)
    realized_total = float(proof_summary.get("verified_realized_pnl_usd") or 0) if proof_available else 0.0
    without_best = float(proof_summary.get("verified_without_best_usd") or 0) if proof_available else 0.0
    cities = {str(row.get("station") or row.get("city")) for row in causal}
    days = {str(row.get("date")) for row in causal if row.get("date")}
    return {
        "causal_signals": len(causal),
        "closed_signals": len(closed),
        "independent_days": len(days),
        "cities": len(cities),
        "realized_pnl_usd": round(realized_total, 6),
        "realized_pnl_without_best_usd": round(without_best, 6),
        "exit_proof_available": proof_available,
        "verified_closed_signals": int(proof_summary.get("verified_closed") or 0),
        "unverified_closed_signals": int(proof_summary.get("unverified_closed", len(closed))),
        "all_closes_verified": proof_summary.get("all_canonical_closes_verified") is True,
    }


def assess(out: Path) -> dict[str, Any]:
    today = datetime.now(timezone.utc).date().isoformat()
    micro = read_json(out / f"weather_micro_live_readiness_{today}.json")
    safety = read_json(out / f"weather_outcome_safety_audit_{today}.json")
    integrity = read_json(out / f"weather_project_integrity_audit_{today}.json")
    launch = read_json(out / f"weather_live_launch_pack_{today}.json")
    executor = read_json(out / "weather_live_executor_validation.json")
    evidence = strategy_evidence(out)

    safety_summary = safety.get("summary", {})
    launch_summary = launch.get("summary", {})
    micro_summary = micro.get("summary", {})
    executor_ok = bool(
        executor.get("tests_passed") is True
        and executor.get("kill_switch_tested") is True
        and executor.get("idempotency_tested") is True
        and executor.get("balance_cap_tested") is True
        and executor.get("live_enabled") is False
        and 0 < float(executor.get("max_stake_usd") or 0) <= 1.0
    )

    gates = [
        ("outcome_safety", safety_summary.get("status") == "pass" and safety_summary.get("critical_count") == 0,
         "fresh pass with zero critical outcome errors"),
        ("project_integrity", bool(integrity) and not integrity.get("blockers"),
         "fresh project audit with no blockers"),
        ("strategy_sample", evidence["causal_signals"] >= 10,
         f"10 causal signals required; current {evidence['causal_signals']}"),
        ("independent_days", evidence["independent_days"] >= 5,
         f"5 market days required; current {evidence['independent_days']}"),
        ("independent_cities", evidence["cities"] >= 5,
         f"5 cities required; current {evidence['cities']}"),
        ("positive_realized_pnl", evidence["realized_pnl_usd"] > 0,
         f"positive fee/depth-proven PnL required; current {evidence['realized_pnl_usd']}"),
        ("positive_without_best", evidence["realized_pnl_without_best_usd"] > 0,
         f"PnL without largest winner must stay positive; current {evidence['realized_pnl_without_best_usd']}"),
        ("exit_proof_coverage", evidence["all_closes_verified"],
         f"every canonical close needs atomic depth proof; verified {evidence['verified_closed_signals']}, unverified {evidence['unverified_closed_signals']}"),
        ("existing_money_gate", micro_summary.get("money_allowed") is True,
         f"existing readiness must allow money; current {micro_summary.get('money_allowed')}"),
        ("ready_signal", int(launch_summary.get("ready_count") or 0) > 0,
         f"at least one fresh READY signal required; current {launch_summary.get('ready_count', 0)}"),
        ("validated_executor", executor_ok,
         "separate executor validation must prove kill switch, idempotency, balance cap and $1 maximum while live remains disabled"),
    ]
    gate_rows = [{"gate": name, "ok": ok, "evidence": detail} for name, ok, detail in gates]
    ready = all(row["ok"] for row in gate_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "decision": "GO_FOR_MANUAL_REVIEW" if ready else "NO_GO",
        "money_allowed": False,
        "orders_sent": False,
        "strategy_evidence": evidence,
        "gates": gate_rows,
        "failed_gates": [row["gate"] for row in gate_rows if not row["ok"]],
        "policy": "read-only readiness board; never enables live trading or sends orders",
    }


def write_report(report: dict[str, Any], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "weather_tomorrow_money_go_no_go.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    lines = [
        "# Tomorrow Money Go/No-Go", "",
        f"- decision: `{report['decision']}`",
        f"- money allowed by this board: `{report['money_allowed']}`",
        f"- orders sent: `{report['orders_sent']}`", "",
        "| Gate | Result | Evidence |", "|---|---|---|",
    ]
    for row in report["gates"]:
        lines.append(f"| {row['gate']} | {'PASS' if row['ok'] else 'FAIL'} | {row['evidence']} |")
    lines += ["", "This report is read-only and fails closed.", ""]
    (out / "weather_tomorrow_money_go_no_go.md").write_text("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    args = parser.parse_args()
    report = assess(args.outputs)
    write_report(report, args.outputs)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
