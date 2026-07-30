#!/usr/bin/env python3
"""Build one lightweight health contract for the paper strategy pipeline."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def check(
    name: str,
    ok: bool,
    state: str,
    detail: str,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    return {
        "name": name,
        "ok": bool(ok),
        "state": state,
        "detail": detail,
        "evidence": evidence,
    }


def scheduler_state(scheduler: dict[str, Any]) -> tuple[bool, str]:
    """Treat a lock deferral with an explicit retry as healthy serialization."""
    live_disabled = scheduler.get("live_trading_allowed") is False
    status = scheduler.get("status")
    if status == "ok" and live_disabled:
        return True, "PASS"
    safely_deferred = (
        status == "deferred"
        and scheduler.get("reason") == "shared_analysis_queue_busy"
        and scheduler.get("will_retry_on_next_timer") is True
        and live_disabled
    )
    if safely_deferred:
        return True, "DEFERRED"
    return False, "BROKEN"


def build(outputs: Path, date: str) -> dict[str, Any]:
    source = read_json(
        outputs / f"settlement_source_alignment_audit_{date}.json"
    ).get("summary", {})
    ladder = read_json(
        outputs / f"polymarket_day_ladder_replay_{date}.json"
    ).get("summary", {})
    execution = read_json(
        outputs / f"weather_execution_snapshot_{date}.json"
    ).get("summary", {})
    ledger = read_json(outputs / "STRATEGY_LEDGER.json")
    b10 = read_json(outputs / "B10_SHADOW_SIGNAL_ROUTER.json")
    scheduler = read_json(outputs / "weather_analysis_scheduler_status.json")
    coverage = read_json(
        outputs / "ACTIVE_MARKET_COVERAGE_RECONCILIATION.json"
    ).get("summary", {})

    audited_source_cities = int(source.get("city_count") or 0)
    market_cities = int(ladder.get("cities") or 0)
    critical_sources = int(source.get("critical_count") or 0)
    unknown_products = int(source.get("unknown_settlement_product_count") or 0)
    full_books = int(ladder.get("full_executable_series") or 0)
    execution_proofs = int(execution.get("execution_proof_present") or 0)
    ledger_summary = ledger.get("summary", ledger)
    paper_groups = int(ledger_summary.get("paper_trade_groups") or 0)
    selected_groups = int(ledger_summary.get("selected_trade_groups") or 0)
    b10_summary = b10.get("summary", {})
    route_ready = int(b10_summary.get("shadow_route_ready") or 0)
    route_total = int(b10_summary.get("unique_opportunities") or 0)
    route_held = int(b10_summary.get("held_incomplete") or 0)
    first_lost = int(b10_summary.get("first_signals_lost") or 0)
    cohorts = b10.get("cohorts", {})
    proven_exits = sum(
        int(row.get("depth_proven_exits") or 0) for row in cohorts.values()
    )
    promotion_ready = any(
        bool(row.get("promotion_ready")) for row in cohorts.values()
    )
    scheduler_ok, scheduler_check_state = scheduler_state(scheduler)
    source_contract_ok = (
        audited_source_cities > 0
        and critical_sources == 0
        and unknown_products == 0
    )

    checks = [
        check(
            "coverage",
            coverage.get("status") == "PASS",
            "PASS" if coverage.get("status") == "PASS" else "BROKEN",
            "Every active city is mapped or explicitly quarantined.",
            {
                "source_cities": int(coverage.get("source_cities") or 0),
                "market_cities": market_cities,
                "explicit_quarantines": int(
                    coverage.get("explicit_quarantines") or 0
                ),
                "unresolved_gaps": int(coverage.get("unresolved_gaps") or 0),
            },
        ),
        check(
            "source_contract",
            source_contract_ok,
            "PASS" if source_contract_ok else "BROKEN",
            "Audited settlement truth is separated from trajectory proxies.",
            {
                "audited_source_cities": audited_source_cities,
                "critical_mismatches": critical_sources,
                "unknown_settlement_products": unknown_products,
                "trajectory_proxy_warnings": int(source.get("warning_count") or 0),
            },
        ),
        check(
            "executable_books",
            full_books > 0 and execution_proofs > 0,
            "PASS" if full_books > 0 and execution_proofs > 0 else "BROKEN",
            "Synchronized executable books and fill proofs are being captured.",
            {
                "full_executable_series": full_books,
                "execution_proofs": execution_proofs,
            },
        ),
        check(
            "strategy_decisions",
            paper_groups > 0 and selected_groups > 0,
            "PASS" if paper_groups > 0 and selected_groups > 0 else "BROKEN",
            "Paper decisions are deduplicated into one strategy ledger.",
            {
                "paper_groups": paper_groups,
                "selected_overlap_free_groups": selected_groups,
            },
        ),
        check(
            "paper_execution",
            route_total > 0 and route_ready + route_held == route_total,
            (
                "PASS"
                if route_total > 0 and route_ready + route_held == route_total
                else "COLLECTING" if route_total == 0 else "BROKEN"
            ),
            "Every B04/B06 opportunity is a complete paper entry or explicit hold.",
            {
                "opportunities": route_total,
                "route_ready": route_ready,
                "held_incomplete": route_held,
            },
        ),
        check(
            "depth_proven_exit",
            proven_exits > 0,
            "PASS" if proven_exits > 0 else "COLLECTING",
            "At least one exit is proven against executable bid depth.",
            {"depth_proven_exits": proven_exits},
        ),
        check(
            "shadow_delivery",
            route_ready == route_total - route_held
            and first_lost == 0
            and route_total > 0,
            (
                "PASS"
                if route_ready == route_total - route_held
                and first_lost == 0
                and route_total > 0
                else "BROKEN"
            ),
            "Every complete B04/B06 opportunity reaches the shadow router.",
            {
                "route_ready": route_ready,
                "held_incomplete": route_held,
                "first_signals_lost": first_lost,
                "telegram_sent": int(b10_summary.get("telegram_sent") or 0),
                "orders_sent": int(b10_summary.get("orders_sent") or 0),
            },
        ),
        check(
            "serialized_scheduler",
            scheduler_ok,
            scheduler_check_state,
            "The analysis chain is serialized with live trading disabled.",
            {
                "status": scheduler.get("status"),
                "reason": scheduler.get("reason"),
                "task": scheduler.get("task"),
                "runtime_seconds": scheduler.get("runtime_seconds"),
                "will_retry_on_next_timer": scheduler.get(
                    "will_retry_on_next_timer"
                ),
                "live_trading_allowed": scheduler.get("live_trading_allowed"),
            },
        ),
    ]

    broken = [row["name"] for row in checks if row["state"] == "BROKEN"]
    operational = not broken
    return {
        "schema_version": 2,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "date": date,
        "summary": {
            "operational_state": (
                "HEALTHY_PAPER_PIPELINE" if operational else "BROKEN_PIPELINE"
            ),
            "research_state": (
                "PROMOTION_REVIEW_ALLOWED"
                if promotion_ready
                else "COLLECTING_PROSPECTIVE_SAMPLE"
            ),
            "money_ready": False,
            "live_trading_allowed": False,
            "broken_links": broken,
            "passed_links": sum(row["state"] == "PASS" for row in checks),
            "deferred_links": sum(row["state"] == "DEFERRED" for row in checks),
            "total_links": len(checks),
            "next_gate": (
                "10-20 independent prospective B04/B06 entries "
                "with depth-proven exits"
            ),
        },
        "checks": checks,
        "safety": "measurement only; no Telegram, order, risk, or live changes",
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    summary = report["summary"]
    lines = [
        "# Сквозное состояние системы",
        "",
        f"- Техническое состояние: **{summary['operational_state']}**",
        f"- Исследование: **{summary['research_state']}**",
        f"- Реальные деньги: **{'разрешены' if summary['money_ready'] else 'не разрешены'}**",
        f"- Пройдено звеньев: **{summary['passed_links']}/{summary['total_links']}**",
        "",
        "| Звено | Состояние | Что проверено |",
        "|---|---|---|",
    ]
    for row in report["checks"]:
        lines.append(f"| {row['name']} | {row['state']} | {row['detail']} |")
    lines += ["", f"Следующий рубеж: {summary['next_gate']}.", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument(
        "--date", default=datetime.now(timezone.utc).date().isoformat()
    )
    args = parser.parse_args()
    report = build(args.outputs, args.date)
    atomic_json(args.outputs / "SYSTEM_END_TO_END_CONTRACT.json", report)
    write_markdown(args.outputs / "SYSTEM_END_TO_END_CONTRACT.md", report)
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
