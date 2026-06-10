#!/usr/bin/env python3
"""Close out simulated thermal-core paper orders.

Read-only: no orders and no live flags.  This joins the paper-order ledger to
daily settlement facts so the operator can see whether the launch rehearsal is
actually winning before real capital is allowed.
"""

from __future__ import annotations

import csv
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from scripts.thermal_core_closeout_monitor import build_monitor, load_thermal_closeout_facts  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PAPER_ORDERS_JSONL = data_file("thermal_core_paper_orders.jsonl")
NO_AVOID_CLOSEOUT_JSON = ANALYSIS_DIR / "polymeteo_2_0_no_avoid_closeout.json"
WEATHER_BRAIN_PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
WEATHER_BRAIN_PAPER_HISTORY_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator_history.json"
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_paper_order_closeout.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_paper_order_closeout.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_paper_order_closeout.csv"

SUPPORTED_WEATHER_BRAIN_PERMISSIONS = {
    "paper_sim_weather_supported",
    "paper_sim_weather_supported_soft",
    "paper_trial_weather_supported",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                yield payload


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def load_paper_orders(path: Path = PAPER_ORDERS_JSONL) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in iter_jsonl(path):
        key = str(row.get("simulated_order_key") or row.get("entry_key") or "")
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        normalized = dict(row)
        normalized.setdefault("strategy_code", f"THERMAL_CORE_{normalized.get('thermal_core_label') or ''}")
        normalized.setdefault("source", "thermal_core_paper_order_simulator")
        normalized.setdefault("shadow_closeout_side", normalized.get("side"))
        rows.append(normalized)
    return rows


def rows_from_json(path: Path) -> list[dict[str, Any]]:
    payload = read_json(path, {})
    rows = payload.get("rows") if isinstance(payload, Mapping) else None
    return [dict(row) for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def weather_brain_order_key(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            "weather_brain",
            str(row.get("icao") or "").strip().upper(),
            str(row.get("local_date") or "").strip(),
            str(row.get("strategy") or "").strip(),
            str(row.get("side") or "").strip().upper(),
            str(row.get("strategy_bucket") or "").strip(),
        ]
    )


def normalize_weather_brain_paper_row(row: Mapping[str, Any]) -> dict[str, Any] | None:
    icao = str(row.get("icao") or "").strip().upper()
    local_date = str(row.get("local_date") or "").strip()
    side = str(row.get("side") or "").strip().upper()
    bucket = row.get("strategy_bucket")
    strategy = str(row.get("strategy") or "").strip()
    if not icao or not local_date or side not in {"YES", "NO"} or bucket in (None, "") or not strategy:
        return None
    permission = str(row.get("paper_permission") or "")
    stake = row.get("stake_usd") if permission in SUPPORTED_WEATHER_BRAIN_PERMISSIONS else None
    return {
        "bucket_c": bucket,
        "city": row.get("city"),
        "icao": icao,
        "local_date": local_date,
        "market_unit": row.get("market_unit") or row.get("bucket_unit"),
        "side": side,
        "simulated_order_key": weather_brain_order_key(row),
        "stake_usd": stake,
        "thermal_core_label": strategy,
        "strategy_code": f"THERMAL_CORE_{strategy}",
        "source": "weather_brain_paper_trade_simulator_bridge",
        "shadow_closeout_side": side,
        "paper_permission": permission,
        "weather_brain_gate": row.get("weather_brain_gate"),
        "paper_case_history_key": row.get("paper_case_history_key"),
    }


def load_weather_brain_paper_orders(
    *,
    paper_json: Path = WEATHER_BRAIN_PAPER_JSON,
    paper_history_json: Path = WEATHER_BRAIN_PAPER_HISTORY_JSON,
) -> list[dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    for source_row in [*rows_from_json(paper_history_json), *rows_from_json(paper_json)]:
        row = normalize_weather_brain_paper_row(source_row)
        if not row:
            continue
        by_key.setdefault(str(row["simulated_order_key"]), row)
    return list(by_key.values())


def build_paper_order_closeout(
    *,
    paper_orders: Sequence[Mapping[str, Any]],
    closeout_payload: Mapping[str, Any],
    daily_facts: Optional[Mapping[tuple[str, str], Mapping[str, Any]]] = None,
    reference_date: Optional[date] = None,
) -> Dict[str, Any]:
    monitor = build_monitor(
        candidate_rows=paper_orders,
        closeout_payload=closeout_payload,
        daily_facts=daily_facts if daily_facts is not None else load_thermal_closeout_facts(),
        reference_date=reference_date,
    )
    rows = []
    orders_by_key = {
        (
            str(order.get("icao") or "").upper(),
            str(order.get("local_date") or ""),
            str(order.get("side") or "").upper(),
            float(order.get("bucket_c") or -999),
        ): order
        for order in paper_orders
    }
    for row in monitor.get("rows") or []:
        item = dict(row)
        source_order = orders_by_key.get(
            (
                str(row.get("source_icao") or row.get("icao") or "").upper(),
                str(row.get("local_date") or ""),
                str(row.get("side") or "").upper(),
                float(row.get("bucket_c") or -998),
            ),
            {},
        )
        stake = source_order.get("stake_usd")
        item["paper_stake_usd"] = stake
        item["paper_order_source"] = source_order.get("source")
        item["paper_permission"] = source_order.get("paper_permission")
        item["paper_case_history_key"] = source_order.get("paper_case_history_key")
        if row.get("status") == "win":
            item["paper_pnl_usd"] = stake
        elif row.get("status") == "loss":
            item["paper_pnl_usd"] = -stake if stake is not None else None
        else:
            item["paper_pnl_usd"] = None
        rows.append(item)
    closed = int(monitor.get("closed") or 0)
    pnl_values = [row.get("paper_pnl_usd") for row in rows if row.get("paper_pnl_usd") is not None]
    summary = {
        "paper_orders": len(paper_orders),
        "weather_brain_bridge_orders": sum(
            1 for order in paper_orders if str(order.get("source") or "") == "weather_brain_paper_trade_simulator_bridge"
        ),
        "thermal_paper_orders": sum(
            1 for order in paper_orders if str(order.get("source") or "") != "weather_brain_paper_trade_simulator_bridge"
        ),
        "closed": closed,
        "wins": monitor.get("wins", 0),
        "losses": monitor.get("losses", 0),
        "pending": int((monitor.get("by_status") or {}).get("pending_closeout", 0)),
        "win_rate": round(float(monitor.get("wins") or 0) / closed, 4) if closed else None,
        "paper_pnl_usd": round(sum(float(value) for value in pnl_values), 4) if pnl_values else 0.0,
        "by_status": monitor.get("by_status"),
        "by_outcome": monitor.get("by_outcome"),
    }
    return {
        "summary": summary,
        "groups": monitor.get("groups") or [],
        "city_groups": monitor.get("city_groups") or [],
        "rows": rows,
    }


def build_payload(
    *,
    paper_orders_jsonl: Path = PAPER_ORDERS_JSONL,
    closeout_json: Path = NO_AVOID_CLOSEOUT_JSON,
    weather_brain_paper_json: Path = WEATHER_BRAIN_PAPER_JSON,
    weather_brain_paper_history_json: Path = WEATHER_BRAIN_PAPER_HISTORY_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    paper_orders = [
        *load_paper_orders(paper_orders_jsonl),
        *load_weather_brain_paper_orders(
            paper_json=weather_brain_paper_json,
            paper_history_json=weather_brain_paper_history_json,
        ),
    ]
    closeout_payload = read_json(closeout_json, {})
    closeout = build_paper_order_closeout(paper_orders=paper_orders, closeout_payload=closeout_payload)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_paper_order_closeout",
        "read_only": True,
        "source_paths": {
            "paper_orders_jsonl": str(paper_orders_jsonl),
            "no_avoid_closeout_json": str(closeout_json),
            "weather_brain_paper_json": str(weather_brain_paper_json),
            "weather_brain_paper_history_json": str(weather_brain_paper_history_json),
        },
        **closeout,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Paper Order Closeout",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only paper closeout**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Paper orders: **{summary.get('paper_orders')}**",
        f"- Closed W/L: **{summary.get('wins')}/{summary.get('losses')}**",
        f"- Pending: **{summary.get('pending')}**",
        f"- Win rate: **{'n/a' if summary.get('win_rate') is None else round(float(summary.get('win_rate')) * 100, 1)}%**",
        f"- Paper PnL: **{summary.get('paper_pnl_usd')}**",
        "",
        "| Status | Outcome | City | Class | Side | Bucket | Stake | PnL | Basis |",
        "|---|---|---|---|---|---:|---:|---:|---|",
    ]
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    if not rows:
        lines.append("| - | - | - | - | - | - | - | - | No paper orders yet |")
    for row in rows[:80]:
        lines.append(
            f"| {row.get('status')} | {row.get('outcome')} | {row.get('city')} / {row.get('icao')} | "
            f"{row.get('label')} | {row.get('side')} | {row.get('bucket_c')} {row.get('market_unit') or ''} | "
            f"{row.get('paper_stake_usd')} | {row.get('paper_pnl_usd')} | {row.get('resolution_basis')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_thermal_core_paper_order_closeout(
    *,
    paper_orders_jsonl: Path = PAPER_ORDERS_JSONL,
    closeout_json: Path = NO_AVOID_CLOSEOUT_JSON,
    weather_brain_paper_json: Path = WEATHER_BRAIN_PAPER_JSON,
    weather_brain_paper_history_json: Path = WEATHER_BRAIN_PAPER_HISTORY_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(
        paper_orders_jsonl=paper_orders_jsonl,
        closeout_json=closeout_json,
        weather_brain_paper_json=weather_brain_paper_json,
        weather_brain_paper_history_json=weather_brain_paper_history_json,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") or [],
        [
            "status",
            "outcome",
            "icao",
            "city",
            "local_date",
            "label",
            "side",
            "bucket_c",
            "market_unit",
            "price",
            "paper_stake_usd",
            "paper_pnl_usd",
            "resolution_basis",
            "actual_max_c",
            "actual_market_bucket",
        ],
    )
    return payload


def main() -> int:
    payload = run_thermal_core_paper_order_closeout()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_paper_order_closeout "
        f"orders={summary.get('paper_orders')} "
        f"closed={summary.get('closed')} "
        f"pending={summary.get('pending')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
