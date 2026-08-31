#!/usr/bin/env python3
"""End-of-day virtual PnL grader for Polymeteo dry-run trades."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

try:
    from project_paths import data_file
    from trading.project_trading import parse_contract_key
    from forecast.project_weather import round_half_up
    from sources.project_wu_history_confirm import fetch_wu_daily_history_summary
except ModuleNotFoundError:  # pragma: no cover - direct script execution.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from project_paths import data_file
    from trading.project_trading import parse_contract_key
    from forecast.project_weather import round_half_up
    from sources.project_wu_history_confirm import fetch_wu_daily_history_summary


LEDGER_PATH = data_file("dry_run_ledger.jsonl")
DAY_STATE_PATH = data_file("day_state.json", legacy_name="day_state.json")


STATION_META: dict[str, dict[str, Any]] = {
    "UUWW": {"name": "Moscow", "tz": "Europe/Moscow", "wu_enabled": False},
    "LLBG": {"name": "Tel Aviv", "tz": "Asia/Jerusalem", "wu_enabled": False},
    "LTFM": {"name": "Istanbul", "tz": "Europe/Istanbul", "wu_enabled": False},
    "EGLC": {"name": "London", "tz": "Europe/London", "wu_enabled": True, "wu_icao": "EGLC"},
    "ZSPD": {"name": "Shanghai", "tz": "Asia/Shanghai", "wu_enabled": True, "wu_icao": "ZSPD"},
    "RJTT": {"name": "Tokyo", "tz": "Asia/Tokyo", "wu_enabled": True, "wu_icao": "RJTT"},
    "RKPK": {"name": "Busan", "tz": "Asia/Seoul", "wu_enabled": True, "wu_icao": "RKPK"},
    "EDDM": {"name": "Munich", "tz": "Europe/Berlin", "wu_enabled": True, "wu_icao": "EDDM"},
    "LFPG": {"name": "Paris", "tz": "Europe/Paris", "wu_enabled": True, "wu_icao": "LFPG"},
    "LFPB": {"name": "Paris Le Bourget", "tz": "Europe/Paris", "wu_enabled": True, "wu_icao": "LFPB"},
    "EPWA": {"name": "Warsaw", "tz": "Europe/Warsaw", "wu_enabled": True, "wu_icao": "EPWA"},
    "EHAM": {"name": "Amsterdam", "tz": "Europe/Amsterdam", "wu_enabled": True, "wu_icao": "EHAM"},
    "LEMD": {"name": "Madrid", "tz": "Europe/Madrid", "wu_enabled": True, "wu_icao": "LEMD"},
    "LTAC": {"name": "Ankara", "tz": "Europe/Istanbul", "wu_enabled": True, "wu_icao": "LTAC"},
    "EFHK": {"name": "Helsinki", "tz": "Europe/Helsinki", "wu_enabled": True, "wu_icao": "EFHK"},
}


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if result != result:
        return None
    return result


def _safe_date_from_timestamp(timestamp: Any, city: str) -> Optional[str]:
    text = str(timestamp or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text[:10] if len(text) >= 10 else None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    tz_name = str(STATION_META.get(city, {}).get("tz") or "UTC")
    if ZoneInfo is not None:
        try:
            return dt.astimezone(ZoneInfo(tz_name)).date().isoformat()
        except Exception:
            pass
    return dt.astimezone(timezone.utc).date().isoformat()


def _today_for_city(city: str, now_utc: Optional[datetime] = None) -> str:
    now = now_utc or datetime.now(timezone.utc)
    tz_name = str(STATION_META.get(city, {}).get("tz") or "UTC")
    if ZoneInfo is not None:
        try:
            return now.astimezone(ZoneInfo(tz_name)).date().isoformat()
        except Exception:
            pass
    return now.date().isoformat()


def read_ledger(path: Path = LEDGER_PATH) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _load_day_state(path: Path = DAY_STATE_PATH) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _wu_max_from_payload(payload: Mapping[str, Any], target_date: str) -> Optional[float]:
    valid_local = list(payload.get("validTimeLocal") or [])
    temperature_max = list(payload.get("temperatureMax") or [])
    for idx, local_value in enumerate(valid_local):
        if str(local_value or "")[:10] != target_date:
            continue
        if idx >= len(temperature_max):
            return None
        return _safe_float(temperature_max[idx])
    return None


def fetch_final_tmax(city: str, target_date: str, *, timeout: float = 12.0) -> dict[str, Any]:
    """Fetch/derive the Tmax used to settle a virtual trade."""
    code = str(city or "").upper()
    meta = STATION_META.get(code, {})
    if meta.get("wu_enabled"):
        wu_icao = str(meta.get("wu_icao") or code)
        try:
            payload = fetch_wu_daily_history_summary(wu_icao, timeout=timeout)
            tmax = _wu_max_from_payload(payload, target_date)
            if tmax is not None:
                return {
                    "ok": True,
                    "final_tmax": float(tmax),
                    "source": "wu_daily_history_summary",
                    "finalized": target_date < _today_for_city(code),
                }
        except Exception as exc:
            wu_error = f"{type(exc).__name__}: {str(exc)[:180]}"
        else:
            wu_error = "target_date_missing_or_pending"
    else:
        wu_error = "not_wu_resolved"

    day_state = _load_day_state()
    state_row = day_state.get(code) or {}
    state_date = str(state_row.get("date") or state_row.get("day_state_date") or "")
    state_tmax = _safe_float(state_row.get("day_max"))
    if state_date == target_date and state_tmax is not None:
        return {
            "ok": True,
            "final_tmax": state_tmax,
            "source": "day_state_fallback",
            "finalized": False,
            "warning": wu_error,
        }

    return {
        "ok": False,
        "final_tmax": None,
        "source": "unavailable",
        "finalized": False,
        "warning": wu_error,
    }


def _contract_yes_resolved(final_tmax: float, strike: float, contract_label: Optional[Any] = None) -> bool:
    if contract_label in (None, ""):
        return final_tmax >= float(strike)
    parsed = parse_contract_key(contract_label)
    if parsed is None:
        return final_tmax >= float(strike)
    operator, threshold = parsed
    if operator == "below":
        return final_tmax <= float(threshold)
    if operator == "exceed":
        return final_tmax >= float(threshold)
    return float(round_half_up(final_tmax)) == float(threshold)


def resolve_trade(trade: Mapping[str, Any], *, target_date: Optional[str] = None) -> dict[str, Any]:
    city = str(trade.get("city") or "").upper()
    strike = _safe_float(trade.get("strike"))
    position = str(trade.get("position") or "").upper()
    price = _safe_float(trade.get("implied_prob"))
    risk = _safe_float(trade.get("virtual_risk")) or 0.0
    trade_date = target_date or _safe_date_from_timestamp(trade.get("timestamp"), city)

    if not city or strike is None or price is None or position not in {"YES", "NO"} or not trade_date:
        return {"status": "INVALID", "net_pnl": 0.0, "reason": "malformed_trade", "trade": dict(trade)}
    if price <= 0.0 or price >= 1.0:
        return {"status": "INVALID", "net_pnl": 0.0, "reason": "unexecutable_price", "trade": dict(trade)}

    settlement = fetch_final_tmax(city, trade_date)
    final_tmax = _safe_float(settlement.get("final_tmax"))
    if not settlement.get("ok") or final_tmax is None:
        return {
            "status": "PENDING",
            "net_pnl": 0.0,
            "reason": settlement.get("warning") or "settlement_unavailable",
            "target_date": trade_date,
            "settlement": settlement,
            "trade": dict(trade),
        }

    yes_resolved = _contract_yes_resolved(final_tmax, float(strike), trade.get("contract_label"))
    won = (position == "YES" and yes_resolved) or (position == "NO" and not yes_resolved)
    if won:
        gross_payout = float(risk) / float(price)
        net_pnl = gross_payout - float(risk)
    else:
        gross_payout = 0.0
        net_pnl = -float(risk)

    return {
        "status": "WIN" if won else "LOSS",
        "won": bool(won),
        "net_pnl": round(net_pnl, 2),
        "gross_payout": round(gross_payout, 2),
        "target_date": trade_date,
        "final_tmax": final_tmax,
        "yes_resolved": bool(yes_resolved),
        "settlement": settlement,
        "trade": dict(trade),
    }


def grade_trades(
    trades: Iterable[Mapping[str, Any]],
    *,
    target_date: Optional[str] = None,
) -> list[dict[str, Any]]:
    results = []
    for trade in trades:
        city = str(trade.get("city") or "").upper()
        trade_date = target_date or _safe_date_from_timestamp(trade.get("timestamp"), city)
        if target_date and trade_date != target_date:
            continue
        results.append(resolve_trade(trade, target_date=trade_date))
    return results


def render_markdown_report(results: list[dict[str, Any]], *, target_date: Optional[str] = None) -> str:
    settled = [row for row in results if row.get("status") in {"WIN", "LOSS"}]
    wins = [row for row in settled if row.get("status") == "WIN"]
    losses = [row for row in settled if row.get("status") == "LOSS"]
    pending = [row for row in results if row.get("status") == "PENDING"]
    invalid = [row for row in results if row.get("status") == "INVALID"]
    total_pnl = round(sum(float(row.get("net_pnl") or 0.0) for row in settled), 2)
    winrate = (len(wins) / len(settled) * 100.0) if settled else None

    date_label = target_date or "current local trade dates"
    lines = [
        f"# DRY RUN PnL REPORT | {date_label}",
        "",
        f"- Total Virtual Trades Fired: {len(results)}",
        f"- Settled: {len(settled)} | Pending: {len(pending)} | Invalid: {len(invalid)}",
        f"- Wins / Losses: {len(wins)} / {len(losses)}",
        f"- Winrate: {'N/A' if winrate is None else f'{winrate:.1f}%'}",
        f"- Net Virtual Profit/Loss: ${total_pnl:+.2f}",
    ]

    if results:
        lines.extend(
            [
                "",
                "| City | Date | Position | Strike | Price | Final Tmax | Result | Net PnL |",
                "| --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for row in results:
            trade = row.get("trade") or {}
            price = _safe_float(trade.get("implied_prob"))
            final_tmax = _safe_float(row.get("final_tmax"))
            lines.append(
                "| "
                + " | ".join(
                    [
                        str(trade.get("city") or "—"),
                        str(row.get("target_date") or "—"),
                        str(trade.get("position") or "—"),
                        f"{_safe_float(trade.get('strike')):.1f}" if _safe_float(trade.get("strike")) is not None else "—",
                        f"{price:.2f}" if price is not None else "—",
                        f"{final_tmax:.1f}" if final_tmax is not None else "—",
                        str(row.get("status") or "—"),
                        f"${float(row.get('net_pnl') or 0.0):+.2f}",
                    ]
                )
                + " |"
            )

    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Grade Polymeteo dry-run ledger PnL.")
    parser.add_argument("--date", help="Target local trade date YYYY-MM-DD. Defaults to each trade timestamp date.")
    parser.add_argument("--ledger", type=Path, default=LEDGER_PATH)
    args = parser.parse_args()

    trades = read_ledger(args.ledger)
    if args.date:
        trades = [
            trade
            for trade in trades
            if _safe_date_from_timestamp(trade.get("timestamp"), str(trade.get("city") or "").upper()) == args.date
        ]
    results = grade_trades(trades, target_date=args.date)
    print(render_markdown_report(results, target_date=args.date))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
