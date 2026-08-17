#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

REPORT_CSV = OUT / f"weather_profit_protection_exit_sim_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_profit_protection_exit_sim_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_profit_protection_exit_sim_{RUN_DATE}.md"

ENTRY_STAKE_USD = 1.0
MIN_EXIT_NOTIONAL_USD = 1.0
FEE_RATE = 0.0

EXIT_MODES = [
    ("hold_to_settlement", None),
    ("exit_at_90", 0.90),
    ("exit_at_95", 0.95),
    ("exit_at_98", 0.98),
    ("exit_at_99", 0.99),
    ("exit_at_99_5", 0.995),
    ("exit_at_99_8", 0.998),
    ("partial_exit", None),
]

FIELDS = [
    "trade_key",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "lane",
    "entry_time_utc",
    "entry_price",
    "entry_price_cents",
    "entry_depth_usd",
    "outcome_status",
    "settlement_pnl",
    "exit_mode",
    "exit_status",
    "realistic_exit_pnl",
    "exit_time_utc",
    "exit_bid",
    "exit_bid_cents",
    "exit_liquidity_usd",
    "time_in_position_hours",
    "pnl_per_hour",
    "pnl_per_day",
    "capital_released_pct",
    "saved_vs_hold",
    "left_on_table_vs_hold",
    "reason",
    "event_url",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})


def fnum(value: Any) -> float | None:
    if value in (None, "", "None", "missing", "--"):
        return None
    try:
        return float(str(value).replace(",", ".").replace("c", ""))
    except (TypeError, ValueError):
        return None


def price_from_cents(value: Any) -> float | None:
    number = fnum(value)
    if number is None:
        return None
    return number / 100.0


def cents(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price * 100:.4f}".rstrip("0").rstrip(".") + "c"


def fmt(value: Any, digits: int = 6) -> str:
    number = fnum(value)
    if number is None:
        return ""
    return f"{number:.{digits}f}".rstrip("0").rstrip(".")


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def trade_key(row: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row.get("station", "")).strip().upper(),
        str(row.get("date", "")).strip(),
        str(row.get("side", "")).strip().upper(),
        str(row.get("bucket", "")).strip(),
    )


def key_text(key: tuple[str, str, str, str]) -> str:
    return "|".join(key)


def opposite_side(side: str) -> str:
    side = side.upper()
    return "BUY NO" if "YES" in side else "BUY YES"


def side_won(outcome_status: str) -> bool | None:
    text = (outcome_status or "").lower()
    if "win" in text:
        return True
    if "loss" in text:
        return False
    return None


def pnl_if_settled(entry_price: float | None, outcome_status: str) -> float | None:
    won = side_won(outcome_status)
    if won is None or entry_price is None or entry_price <= 0:
        return None
    shares = ENTRY_STAKE_USD / entry_price
    payout = shares if won else 0.0
    return round(payout - ENTRY_STAKE_USD, 6)


def normalize_entry(row: dict[str, str], source: str) -> dict[str, Any] | None:
    key = trade_key(row)
    if key == ("", "", "", ""):
        return None
    status = row.get("execution_proof", "")
    can_fill = row.get("can_fill_1usd", "")
    if status not in {"fill_depth_ok", "execution_proof_present"} and can_fill != "yes":
        return None

    entry_price = fnum(row.get("execution_price")) or fnum(row.get("best_ask")) or price_from_cents(row.get("best_ask_cents"))
    if entry_price is None:
        entry_price = fnum(row.get("entry_price")) or fnum(row.get("price")) or price_from_cents(row.get("signal_price_cents"))
    if entry_price is None or entry_price <= 0 or entry_price >= 1:
        return None

    entry_time = row.get("captured_at_utc") or row.get("entry_time_utc") or row.get("generated_at_utc")
    if not parse_dt(entry_time):
        return None

    return {
        "trade_key": key_text(key),
        "city": row.get("city", ""),
        "station": key[0],
        "date": key[1],
        "side": key[2],
        "bucket": key[3],
        "lane": row.get("lane") or row.get("hunt_type") or row.get("source_board") or source,
        "entry_time_utc": entry_time,
        "entry_dt": parse_dt(entry_time),
        "entry_price": entry_price,
        "entry_depth_usd": fnum(row.get("book_depth_usd")),
        "outcome_status": row.get("outcome_status", ""),
        "event_url": row.get("event_url", ""),
    }


def load_case_outcomes() -> dict[tuple[str, str, str, str], dict[str, str]]:
    out: dict[tuple[str, str, str, str], dict[str, str]] = {}
    for path in sorted(OUT.glob("weather_case_outcome_tracker_*.csv")):
        for row in read_csv(path):
            key = trade_key(row)
            if key != ("", "", "", ""):
                out[key] = row
    return out


def load_entries() -> list[dict[str, Any]]:
    entries: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    cases = load_case_outcomes()
    paths = list(OUT.glob("weather_paper_realism_audit_*.csv"))
    paths += list(OUT.glob("weather_execution_timing_proof_board_*.csv"))
    paths += list(OUT.glob("weather_execution_proof_scorecard_*.csv"))
    for path in sorted(paths):
        for row in read_csv(path):
            entry = normalize_entry(row, path.stem)
            if not entry:
                continue
            key = trade_key(entry)
            case = cases.get(key, {})
            if case:
                entry["outcome_status"] = case.get("outcome_status", entry.get("outcome_status", ""))
                entry["event_url"] = entry.get("event_url") or case.get("event_url", "")
            old = entries.get(key)
            if old is None or entry["entry_dt"] < old["entry_dt"]:
                entries[key] = entry
    return list(entries.values())


def normalize_snapshot(row: dict[str, str]) -> dict[str, Any] | None:
    key = trade_key(row)
    if key == ("", "", "", ""):
        return None
    captured = row.get("captured_at_utc") or row.get("generated_at_utc")
    dt = parse_dt(captured)
    ask = fnum(row.get("best_ask")) or price_from_cents(row.get("best_ask_cents"))
    depth = fnum(row.get("book_depth_usd"))
    if dt is None or ask is None or ask <= 0 or ask >= 1:
        return None
    return {
        "key": key,
        "captured_at_utc": captured,
        "dt": dt,
        "best_ask": ask,
        "book_depth_usd": depth,
        "can_fill_1usd": row.get("can_fill_1usd", ""),
    }


def load_snapshots() -> dict[tuple[str, str, str, str], list[dict[str, Any]]]:
    out: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    paths = list(OUT.glob("weather_execution_snapshot_*.csv"))
    paths += list(OUT.glob("weather_execution_proof_capture_*.csv"))
    paths += list(OUT.glob("weather_exit_side_snapshot_*.csv"))
    for path in sorted(paths):
        for row in read_csv(path):
            snap = normalize_snapshot(row)
            if snap:
                out[snap["key"]].append(snap)
    for rows in out.values():
        rows.sort(key=lambda item: item["dt"])
    return out


def exit_bid_snapshots(entry: dict[str, Any], snapshots: dict[tuple[str, str, str, str], list[dict[str, Any]]]) -> list[dict[str, Any]]:
    key = (
        entry["station"],
        entry["date"],
        opposite_side(entry["side"]),
        entry["bucket"],
    )
    entry_dt = entry["entry_dt"]
    rows = []
    for snap in snapshots.get(key, []):
        if snap["dt"] < entry_dt:
            continue
        if snap.get("can_fill_1usd") != "yes":
            continue
        depth = snap.get("book_depth_usd")
        if depth is None or depth < MIN_EXIT_NOTIONAL_USD:
            continue
        bid = 1.0 - snap["best_ask"]
        if bid <= 0 or bid >= 1:
            continue
        rows.append({**snap, "exit_bid": bid, "exit_liquidity_usd": depth})
    return rows


def simulate_full_exit(entry: dict[str, Any], threshold: float, exit_rows: list[dict[str, Any]]) -> dict[str, Any]:
    hit = next((row for row in exit_rows if row["exit_bid"] >= threshold), None)
    if not hit:
        return {
            "exit_status": "exit_impossible_no_bid_liquidity",
            "realistic_exit_pnl": None,
            "reason": f"нет bid/liquidity для выхода по {threshold:.1%}",
        }
    shares = ENTRY_STAKE_USD / entry["entry_price"]
    value = shares * hit["exit_bid"] * (1.0 - FEE_RATE)
    pnl = value - ENTRY_STAKE_USD
    hours = (hit["dt"] - entry["entry_dt"]).total_seconds() / 3600.0
    return {
        "exit_status": "exit_filled_sim",
        "realistic_exit_pnl": round(pnl, 6),
        "exit_time_utc": hit["captured_at_utc"],
        "exit_bid": hit["exit_bid"],
        "exit_liquidity_usd": hit["exit_liquidity_usd"],
        "time_in_position_hours": round(hours, 4),
        "capital_released_pct": 100.0,
        "reason": "выход смоделирован через synthetic bid = 1 - opposite ask",
    }


def simulate_partial_exit(entry: dict[str, Any], exit_rows: list[dict[str, Any]], settlement_pnl: float | None) -> dict[str, Any]:
    plan = [(0.50, 0.90), (0.30, 0.98)]
    shares_total = ENTRY_STAKE_USD / entry["entry_price"]
    used_fraction = 0.0
    cash = 0.0
    last_dt = entry["entry_dt"]
    notes = []
    for fraction, threshold in plan:
        hit = next((row for row in exit_rows if row["exit_bid"] >= threshold), None)
        if not hit:
            notes.append(f"{fraction:.0%}@{threshold:.0%} нет bid")
            continue
        used_fraction += fraction
        cash += shares_total * fraction * hit["exit_bid"] * (1.0 - FEE_RATE)
        last_dt = max(last_dt, hit["dt"])
        notes.append(f"{fraction:.0%}@{threshold:.0%} ok")
    remaining = max(0.0, 1.0 - used_fraction)
    won = side_won(entry.get("outcome_status", ""))
    if won is None:
        settlement_cash = 0.0
        status = "partial_exit_open_no_settlement" if used_fraction > 0 else "partial_open_no_settlement"
    else:
        settlement_cash = shares_total * remaining if won else 0.0
        status = "partial_exit_sim" if used_fraction > 0 else "exit_impossible_no_bid_liquidity"
    pnl = cash + settlement_cash - ENTRY_STAKE_USD if won is not None or used_fraction > 0 else None
    hours = (last_dt - entry["entry_dt"]).total_seconds() / 3600.0 if used_fraction > 0 else None
    return {
        "exit_status": status,
        "realistic_exit_pnl": None if pnl is None else round(pnl, 6),
        "exit_time_utc": last_dt.isoformat() if used_fraction > 0 else "",
        "exit_bid": "",
        "exit_liquidity_usd": "",
        "time_in_position_hours": "" if hours is None else round(hours, 4),
        "capital_released_pct": round(used_fraction * 100.0, 2),
        "reason": "; ".join(notes) or "нет bid/liquidity для partial exit",
    }


def row_for_mode(entry: dict[str, Any], mode: str, threshold: float | None, exit_rows: list[dict[str, Any]]) -> dict[str, Any]:
    settlement_pnl = pnl_if_settled(entry["entry_price"], entry.get("outcome_status", ""))
    if mode == "hold_to_settlement":
        result = {
            "exit_status": "hold_to_settlement",
            "realistic_exit_pnl": settlement_pnl,
            "exit_time_utc": "",
            "exit_bid": "",
            "exit_liquidity_usd": "",
            "time_in_position_hours": "",
            "capital_released_pct": 0.0,
            "reason": "baseline: держим до settlement/100%",
        }
    elif mode == "partial_exit":
        result = simulate_partial_exit(entry, exit_rows, settlement_pnl)
    else:
        assert threshold is not None
        result = simulate_full_exit(entry, threshold, exit_rows)

    pnl = result.get("realistic_exit_pnl")
    hours = fnum(result.get("time_in_position_hours"))
    pnl_per_hour = None
    if pnl is not None and hours is not None and hours > 0:
        pnl_per_hour = pnl / hours
    saved = None
    left = None
    if pnl is not None and settlement_pnl is not None:
        saved = max(0.0, pnl - settlement_pnl)
        left = max(0.0, settlement_pnl - pnl)
    return {
        "trade_key": entry["trade_key"],
        "city": entry["city"],
        "station": entry["station"],
        "date": entry["date"],
        "side": entry["side"],
        "bucket": entry["bucket"],
        "lane": entry["lane"],
        "entry_time_utc": entry["entry_time_utc"],
        "entry_price": fmt(entry["entry_price"]),
        "entry_price_cents": cents(entry["entry_price"]),
        "entry_depth_usd": fmt(entry.get("entry_depth_usd"), 2),
        "outcome_status": entry.get("outcome_status", ""),
        "settlement_pnl": "" if settlement_pnl is None else round(settlement_pnl, 6),
        "exit_mode": mode,
        "exit_status": result.get("exit_status", ""),
        "realistic_exit_pnl": "" if pnl is None else round(pnl, 6),
        "exit_time_utc": result.get("exit_time_utc", ""),
        "exit_bid": fmt(result.get("exit_bid")),
        "exit_bid_cents": cents(result.get("exit_bid")),
        "exit_liquidity_usd": fmt(result.get("exit_liquidity_usd"), 2),
        "time_in_position_hours": result.get("time_in_position_hours", ""),
        "pnl_per_hour": "" if pnl_per_hour is None else round(pnl_per_hour, 6),
        "pnl_per_day": "" if pnl_per_hour is None else round(pnl_per_hour * 24.0, 6),
        "capital_released_pct": result.get("capital_released_pct", ""),
        "saved_vs_hold": "" if saved is None else round(saved, 6),
        "left_on_table_vs_hold": "" if left is None else round(left, 6),
        "reason": result.get("reason", ""),
        "event_url": entry.get("event_url", ""),
    }


def build() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    entries = load_entries()
    snapshots = load_snapshots()
    rows: list[dict[str, Any]] = []
    for entry in entries:
        exit_rows = exit_bid_snapshots(entry, snapshots)
        for mode, threshold in EXIT_MODES:
            rows.append(row_for_mode(entry, mode, threshold, exit_rows))

    mode_stats: dict[str, dict[str, Any]] = {}
    for mode, _ in EXIT_MODES:
        mode_rows = [row for row in rows if row["exit_mode"] == mode]
        pnl_values = [fnum(row.get("realistic_exit_pnl")) for row in mode_rows]
        pnl_values = [value for value in pnl_values if value is not None]
        exit_fills = [
            row
            for row in mode_rows
            if row["exit_status"] in {"exit_filled_sim", "partial_exit_sim", "partial_exit_open_no_settlement"}
        ]
        impossible = [row for row in mode_rows if "impossible" in str(row.get("exit_status"))]
        comparable = [
            row
            for row in mode_rows
            if row["exit_mode"] != "hold_to_settlement"
            and fnum(row.get("settlement_pnl")) is not None
            and fnum(row.get("realistic_exit_pnl")) is not None
        ]
        saved_values = [fnum(row.get("saved_vs_hold")) or 0 for row in comparable]
        left_values = [fnum(row.get("left_on_table_vs_hold")) or 0 for row in comparable]
        saved = sum(saved_values)
        left = sum(left_values)
        avg_hours_vals = [fnum(row.get("time_in_position_hours")) for row in exit_fills]
        avg_hours_vals = [value for value in avg_hours_vals if value is not None]
        mode_stats[mode] = {
            "trades": len(mode_rows),
            "pnl_sum": round(sum(pnl_values), 6) if pnl_values else None,
            "pnl_count": len(pnl_values),
            "early_exit_fills": len(exit_fills),
            "exit_impossible": len(impossible),
            "paired_compare_count": len(comparable),
            "early_exit_saved_count": sum(1 for value in saved_values if value > 0),
            "early_exit_left_on_table_count": sum(1 for value in left_values if value > 0),
            "saved_vs_hold_sum": round(saved, 6),
            "left_on_table_sum": round(left, 6),
            "avg_exit_hours": round(sum(avg_hours_vals) / len(avg_hours_vals), 4) if avg_hours_vals else None,
        }

    pnl_candidates = {k: v for k, v in mode_stats.items() if v["pnl_sum"] is not None}
    best_pnl = max(pnl_candidates, key=lambda k: pnl_candidates[k]["pnl_sum"]) if pnl_candidates else ""
    fastest = min(
        (k for k, v in mode_stats.items() if v["avg_exit_hours"] is not None),
        key=lambda k: mode_stats[k]["avg_exit_hours"],
        default="",
    )
    comparable_modes = {k: v for k, v in mode_stats.items() if v["paired_compare_count"] > 0}
    risk_reducer = (
        max(comparable_modes, key=lambda k: comparable_modes[k]["saved_vs_hold_sum"])
        if comparable_modes
        else "insufficient_settlement_data"
    )
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "policy": "paper/shadow simulation only; no orders; exit requires bid or synthetic bid from opposite ask with depth",
        "entry_stake_usd": ENTRY_STAKE_USD,
        "fee_rate": FEE_RATE,
        "entry_count": len(entries),
        "row_count": len(rows),
        "mode_stats": mode_stats,
        "best_pnl_mode": best_pnl,
        "risk_reducer_mode": risk_reducer,
        "fastest_capital_release_mode": fastest,
        "exit_status_counts": dict(Counter(row["exit_status"] for row in rows)),
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    stats = summary["mode_stats"]
    lines = [
        f"# Weather Profit Protection / Early Exit Simulation - {RUN_DATE}",
        "",
        "Read-only слой: основную стратегию, Telegram и real money не трогает.",
        "",
        "## Правила симуляции",
        "",
        "- вход: только paper/shadow строки с доказанным стаканом или timing proof;",
        "- выход: только через bid; если прямого bid нет, используется synthetic bid = `1 - opposite ask`; last price не используется;",
        f"- минимальная ликвидность выхода: `${MIN_EXIT_NOTIONAL_USD:g}`;",
        f"- stake: `${ENTRY_STAKE_USD:g}`, fee в модели: `{FEE_RATE}`;",
        "- если bid/liquidity нет, exit считается невозможным.",
        "",
        "## Итог по режимам",
        "",
        "| Mode | PnL sum | PnL count | Early exits | Exit impossible | Paired compare | Saved # | Left # | Saved vs hold | Left on table | Avg exit h |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for mode, _ in EXIT_MODES:
        st = stats.get(mode, {})
        lines.append(
            "| {mode} | {pnl} | {cnt} | {fills} | {bad} | {cmp} | {saved_n} | {left_n} | {saved} | {left} | {hours} |".format(
                mode=mode,
                pnl=st.get("pnl_sum"),
                cnt=st.get("pnl_count"),
                fills=st.get("early_exit_fills"),
                bad=st.get("exit_impossible"),
                cmp=st.get("paired_compare_count"),
                saved_n=st.get("early_exit_saved_count"),
                left_n=st.get("early_exit_left_on_table_count"),
                saved=st.get("saved_vs_hold_sum"),
                left=st.get("left_on_table_sum"),
                hours=st.get("avg_exit_hours"),
            )
        )
    lines.extend(
        [
            "",
            "## Вывод",
            "",
            f"- лучший PnL: `{summary['best_pnl_mode'] or 'нет данных'}`",
            f"- лучшее снижение риска: `{summary['risk_reducer_mode'] or 'нет данных'}`",
            f"- быстрее освобождает капитал: `{summary['fastest_capital_release_mode'] or 'нет данных'}`",
            f"- статусы выхода: `{summary['exit_status_counts']}`",
            "- `saved/left` считаются только там, где одновременно есть settlement outcome и реальный exit bid.",
            "",
            "## Сделки с невозможным выходом",
            "",
            "| City | Side | Bucket | Entry | Mode | Reason |",
            "|---|---|---:|---:|---|---|",
        ]
    )
    impossible = [row for row in rows if "impossible" in str(row.get("exit_status"))]
    for row in impossible[:30]:
        lines.append(
            "| {city} | {side} | {bucket} | {entry} | {mode} | {reason} |".format(
                city=row.get("city", ""),
                side=row.get("side", ""),
                bucket=row.get("bucket", ""),
                entry=row.get("entry_price_cents", ""),
                mode=row.get("exit_mode", ""),
                reason=row.get("reason", ""),
            )
        )
    lines.extend(
        [
            "",
            "## Что читать осторожно",
            "",
            "Если ранние выходы почти все `exit_impossible_no_bid_liquidity`, это не провал стратегии.",
            "Это значит: мы пока снимаем входной ask лучше, чем выходной bid. Теперь симулятор также читает `weather_exit_side_snapshot_*`, где выход доказывается через opposite ask.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build()
    write_csv(REPORT_CSV, rows)
    REPORT_JSON.write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_md(rows, summary)
    print(REPORT_MD)
    print(REPORT_CSV)
    print(REPORT_JSON)


if __name__ == "__main__":
    main()
