#!/usr/bin/env python3
"""Build B10 strategy-specific Telegram messages without sending anything."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def fnum(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def route_row(
    *, strategy_id: str, signal_key: str, date: str, city: Any, station: Any,
    opened_at_utc: Any, side: Any, bucket: Any, legs: list[dict[str, Any]],
    entry_cost_usd: Any, entry_fully_filled: bool, status: Any,
    realized_pnl_usd: Any, exit_proven: bool, event_url: Any, evidence: dict[str, Any],
) -> dict[str, Any]:
    missing = []
    required = {
        "signal_key": signal_key, "date": date, "city": city, "station": station,
        "opened_at_utc": opened_at_utc, "entry_cost_usd": entry_cost_usd,
    }
    for field, value in required.items():
        if value in (None, ""):
            missing.append(field)
    if not legs:
        missing.append("legs")
    if any(not leg.get("token_id") for leg in legs):
        missing.append("leg_token_id")
    if not entry_fully_filled:
        missing.append("entry_not_fully_filled")
    route_decision = "SHADOW_ROUTE_READY" if not missing else "SHADOW_HOLD_INCOMPLETE"
    leg_text = " + ".join(
        f"{str(leg.get('side') or '').upper()} {leg.get('bucket')}"
        for leg in legs
    )
    message = (
        f"PAPER {strategy_id} | {city} | {date}\n"
        f"Вход: {leg_text} | стоимость ${float(entry_cost_usd or 0):.2f}\n"
        f"Основание: {evidence.get('summary') or 'strategy contract satisfied'}\n"
        f"Выход: B07, только полностью исполнимый стакан | live: запрещён"
    )
    return {
        "schema_version": "b10_shadow_route_v1",
        "route_key": f"{strategy_id}|{signal_key}",
        "strategy_id": strategy_id,
        "signal_key": signal_key,
        "date": date,
        "city": city,
        "station": station,
        "opened_at_utc": opened_at_utc,
        "side": side,
        "bucket": bucket,
        "legs": legs,
        "entry_cost_usd": fnum(entry_cost_usd),
        "entry_fully_filled": bool(entry_fully_filled),
        "status": status,
        "realized_pnl_usd": fnum(realized_pnl_usd),
        "exit_proven": bool(exit_proven),
        "event_url": event_url,
        "evidence": evidence,
        "route_decision": route_decision,
        "hold_reasons": sorted(set(missing)),
        "shadow_message": message,
        "telegram_sent": False,
        "order_sent": False,
        "live_changed": False,
    }


def b04_rows(outputs: Path, start_date: str, end_date: str) -> list[dict[str, Any]]:
    rows = []
    for path in sorted(outputs.glob("weather_strategy_arbiter_????-??-??.json")):
        for row in read_json(path).get("rows", []):
            if not isinstance(row, dict):
                continue
            date = str(row.get("date") or "")
            if not start_date <= date <= end_date:
                continue
            if row.get("mode") != "ADJACENT_EXCLUSION_PAIR":
                continue
            if row.get("shadow_permission") != "SHADOW_PAPER_ONLY":
                continue
            raw_legs = [leg for leg in row.get("legs", []) if isinstance(leg, dict)]
            legs = [
                {
                    "side": leg.get("side"), "bucket": leg.get("bucket_c"),
                    "token_id": str(leg.get("token_id") or ""), "shares": fnum(leg.get("shares")),
                }
                for leg in raw_legs
            ]
            entry = row.get("entry_pair_10usd") if isinstance(row.get("entry_pair_10usd"), dict) else {}
            entry_filled = bool(entry.get("fully_filled", True)) and len(legs) == 2
            proof = row.get("paper_exit_proof") if isinstance(row.get("paper_exit_proof"), dict) else {}
            rows.append(route_row(
                strategy_id="B04_ADJACENT_PAIR", signal_key=str(row.get("signal_key") or ""),
                date=date, city=row.get("city"), station=row.get("station"),
                opened_at_utc=row.get("opened_at_utc"), side="PAIR", bucket=row.get("target_bucket_c"),
                legs=legs, entry_cost_usd=row.get("entry_cost_usd"), entry_fully_filled=entry_filled,
                status=row.get("status"), realized_pnl_usd=row.get("paper_realized_pnl_usd"),
                exit_proven=bool(proof.get("fully_filled") and proof.get("realized_pnl_usd") is not None),
                event_url=row.get("event_url"),
                evidence={
                    "summary": row.get("why") or "NO current/reached + YES next",
                    "target_bucket": row.get("target_bucket_c"),
                    "excluded_bucket": row.get("excluded_bucket_c"),
                    "remaining_gain_c": row.get("remaining_gain_c"),
                },
            ))
    return rows


def b06_rows(outputs: Path, start_date: str, end_date: str) -> list[dict[str, Any]]:
    rows = []
    for path in sorted(outputs.glob("b06_source_lag_recovery_????-??-??.json")):
        for row in read_json(path).get("rows", []):
            if not isinstance(row, dict):
                continue
            date = str(row.get("date") or "")
            if not start_date <= date <= end_date:
                continue
            fill = row.get("entry_fill") if isinstance(row.get("entry_fill"), dict) else {}
            token = str(row.get("token_id") or "")
            proof_fill = row.get("tp25_exit_fill") if isinstance(row.get("tp25_exit_fill"), dict) else {}
            rows.append(route_row(
                strategy_id="B06_SOURCE_LAG", signal_key=str(row.get("signal_key") or ""),
                date=date, city=row.get("city"), station=row.get("station"),
                opened_at_utc=row.get("opened_at_utc"), side=row.get("side"), bucket=row.get("bucket"),
                legs=[{"side": row.get("side"), "bucket": row.get("bucket"), "token_id": token,
                       "shares": fnum(fill.get("shares"))}],
                entry_cost_usd=row.get("entry_total_cash_usd") or fill.get("cost_usd"),
                entry_fully_filled=bool(fill.get("fully_filled")), status=row.get("status"),
                realized_pnl_usd=row.get("realized_pnl_usd"),
                exit_proven=bool(proof_fill.get("fully_filled") and row.get("tp25_exit_at_utc")
                                 and row.get("realized_pnl_usd") is not None),
                event_url=row.get("event_url"),
                evidence={
                    "summary": "official/source evidence arrived before market repriced",
                    "causal_boundary_at_utc": row.get("causal_boundary_at_utc"),
                    "official_provider": (row.get("source") or {}).get("official_provider"),
                    "official_max_c": (row.get("source") or {}).get("official_max_c"),
                    "live_proxy_max_c": (row.get("source") or {}).get("live_proxy_max_c"),
                },
            ))
    return rows


def cohort(rows: list[dict[str, Any]]) -> dict[str, Any]:
    routed = [row for row in rows if row["route_decision"] == "SHADOW_ROUTE_READY"]
    proven = [row for row in routed if row.get("exit_proven") and fnum(row.get("realized_pnl_usd")) is not None]
    pnls = [fnum(row.get("realized_pnl_usd")) or 0 for row in proven]
    return {
        "opportunities": len(rows),
        "shadow_route_ready": len(routed),
        "held_incomplete": len(rows) - len(routed),
        "independent_days": len({row.get("date") for row in routed}),
        "independent_cities": len({row.get("station") for row in routed}),
        "depth_proven_exits": len(proven),
        "realized_pnl_usd": round(sum(pnls), 6),
        "without_best_usd": round(sum(pnls) - max(pnls), 6) if pnls else 0.0,
        "minimum_sample_reached": len(routed) >= 10,
        "promotion_ready": False,
    }


def build(outputs: Path, start_date: str, end_date: str) -> dict[str, Any]:
    rows = b04_rows(outputs, start_date, end_date) + b06_rows(outputs, start_date, end_date)
    unique = {row["route_key"]: row for row in rows}
    rows = sorted(unique.values(), key=lambda row: (str(row.get("opened_at_utc")), row["route_key"]))
    groups = {
        strategy: cohort([row for row in rows if row["strategy_id"] == strategy])
        for strategy in ("B04_ADJACENT_PAIR", "B06_SOURCE_LAG")
    }
    summary = {
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "start_date": start_date, "end_date": end_date,
        "unique_opportunities": len(rows),
        "shadow_route_ready": sum(row["route_decision"] == "SHADOW_ROUTE_READY" for row in rows),
        "held_incomplete": sum(row["route_decision"] != "SHADOW_ROUTE_READY" for row in rows),
        "first_signals_lost": 0,
        "telegram_sent": 0, "orders_sent": 0,
        "active_notifier_changed": False, "live_changed": False,
        "prospective_target": "10-20 independent entries per strategy before promotion review",
        "policy": "shadow render only; B04 and B06 PnL are never combined",
    }
    return {"schema_version": 1, "summary": summary, "cohorts": groups, "rows": rows}


def write(report: dict[str, Any], outputs: Path) -> None:
    atomic_json(outputs / "B10_SHADOW_SIGNAL_ROUTER.json", report)
    summary = report["summary"]
    lines = [
        "# B10 Shadow Signal Router", "",
        f"- opportunities: `{summary['unique_opportunities']}`",
        f"- route ready: `{summary['shadow_route_ready']}`",
        f"- held incomplete: `{summary['held_incomplete']}`",
        "- Telegram sent: `0`", "- live changed: `false`", "",
        "| Date | City | Strategy | Route | Exit proof | Realized PnL |",
        "|---|---|---|---|---|---:|",
    ]
    for row in report["rows"]:
        lines.append(
            f"| {row.get('date')} | {row.get('city')} | {row.get('strategy_id')} | "
            f"{row.get('route_decision')} | {row.get('exit_proven')} | {row.get('realized_pnl_usd') or ''} |"
        )
    lines += ["", "B04 and B06 remain separate prospective paper cohorts. No messages or orders are sent."]
    (outputs / "B10_SHADOW_SIGNAL_ROUTER.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--start-date", default="2026-07-17")
    parser.add_argument("--end-date", default=datetime.now(timezone.utc).date().isoformat())
    args = parser.parse_args()
    report = build(args.outputs, args.start_date, args.end_date)
    write(report, args.outputs)
    print(json.dumps({"summary": report["summary"], "cohorts": report["cohorts"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
