#!/usr/bin/env python3
"""Shadow-only strategy branch report for Polymeteo 2.0.

The report turns current replay/scoreboard artifacts into several hypothetical
trading branches. It is intentionally simple and conservative: prices are
clipped to a realistic 2c-98c execution band, unresolved rows are counted but
not used as proof, and every number is labelled as simulation-only.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


EDGE_SCOREBOARD_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_edge_scoreboard.json"
HERBIE_SCOREBOARD_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_probability_scoreboard.json"
HERBIE_BIAS_CORRECTION_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bias_correction.json"
HISTORICAL_REPLAY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_replay_latest.json"
OPERATOR_TRADES_JSONL = BASE_DIR / "data" / "operator_shadow_trades.jsonl"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_strategy_branch_report.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_strategy_branch_report.md"
STAKE_USD = 100.0
MIN_PRICE = 0.02
MAX_PRICE = 0.98


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number):
        return None
    return number


def round_half_up(value: Any) -> Optional[int]:
    number = safe_float(value)
    if number is None:
        return None
    return int(math.floor(number + 0.5))


def clipped_price(value: Any) -> Optional[float]:
    number = safe_float(value)
    if number is None:
        return None
    if number > 1.0:
        number /= 100.0
    if number <= 0.0 or number >= 1.0:
        return None
    return max(MIN_PRICE, min(MAX_PRICE, number))


def profit_for_binary(*, price: float, won: bool, stake: float = STAKE_USD) -> float:
    return round((stake / price - stake) if won else -stake, 2)


def parse_contract_yes(label: Any, strike: Any, truth_bucket: Any, truth_max: Any) -> Optional[bool]:
    bucket = round_half_up(truth_bucket)
    tmax = safe_float(truth_max)
    strike_value = safe_float(strike)
    text = str(label or "").replace("°C", "").replace("C", "").strip()
    if bucket is None and tmax is None:
        return None
    if text.startswith(("≥", ">=")):
        threshold = safe_float(text.replace("≥", "").replace(">=", "").strip())
        if threshold is None:
            threshold = strike_value
        return None if threshold is None or tmax is None else tmax >= threshold
    if text.startswith(("≤", "<=")):
        threshold = safe_float(text.replace("≤", "").replace("<=", "").strip())
        if threshold is None:
            threshold = strike_value
        return None if threshold is None or tmax is None else tmax <= threshold
    if strike_value is None:
        strike_value = safe_float(text)
    if strike_value is None or bucket is None:
        return None
    return bucket == round_half_up(strike_value)


def truth_map(replay_rows: Sequence[Mapping[str, Any]]) -> Dict[Tuple[str, str], Mapping[str, Any]]:
    result: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    for row in replay_rows:
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        if icao and local_date:
            result[(icao, local_date)] = row
    return result


@dataclass
class SimTrade:
    branch: str
    city: str
    icao: str
    local_date: str
    side: str
    label: str
    price: Optional[float]
    won: Optional[bool]
    pnl: Optional[float]
    finality: str
    notes: str


def summarize_trades(name: str, trades: Sequence[SimTrade]) -> Dict[str, Any]:
    settled = [trade for trade in trades if trade.won is not None]
    wins = [trade for trade in settled if trade.won]
    losses = [trade for trade in settled if trade.won is False]
    confirmed = [trade for trade in settled if trade.finality == "confirmed"]
    confirmed_wins = [trade for trade in confirmed if trade.won]
    confirmed_losses = [trade for trade in confirmed if trade.won is False]
    pnl_rows = [trade for trade in settled if trade.pnl is not None]
    confirmed_pnl_rows = [trade for trade in confirmed if trade.pnl is not None]
    pnl = round(sum(float(trade.pnl or 0.0) for trade in pnl_rows), 2)
    confirmed_pnl = round(sum(float(trade.pnl or 0.0) for trade in confirmed_pnl_rows), 2)
    unique_contracts = {
        (trade.icao, trade.local_date, trade.side, trade.label)
        for trade in trades
    }
    confirmed_unique_contracts = {
        (trade.icao, trade.local_date, trade.side, trade.label)
        for trade in confirmed
    }
    return {
        "name": name,
        "signals": len(trades),
        "unique_contracts": len(unique_contracts),
        "settled": len(settled),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": round(len(wins) / len(settled), 4) if settled else None,
        "confirmed_settled": len(confirmed),
        "confirmed_unique_contracts": len(confirmed_unique_contracts),
        "confirmed_wins": len(confirmed_wins),
        "confirmed_losses": len(confirmed_losses),
        "confirmed_win_rate": round(len(confirmed_wins) / len(confirmed), 4) if confirmed else None,
        "pnl_usd_per_100_risk": pnl,
        "confirmed_pnl_usd_per_100_risk": confirmed_pnl,
        "avg_pnl_per_signal": round(pnl / len(pnl_rows), 2) if pnl_rows else None,
        "confirmed_avg_pnl_per_signal": round(confirmed_pnl / len(confirmed_pnl_rows), 2) if confirmed_pnl_rows else None,
        "by_finality": dict(Counter(trade.finality for trade in trades)),
        "examples": [trade.__dict__ for trade in list(trades)[:10]],
    }


def edge_trade(row: Mapping[str, Any], *, side: str, branch: str, notes: str) -> Optional[SimTrade]:
    market_prob = clipped_price(row.get("market_probability"))
    if market_prob is None:
        return None
    yes_resolved = row.get("yes_resolved")
    if not isinstance(yes_resolved, bool):
        return None
    if side == "YES":
        price = market_prob
        won = yes_resolved
    else:
        price = 1.0 - market_prob
        price = clipped_price(price)
        if price is None:
            return None
        won = not yes_resolved
    return SimTrade(
        branch=branch,
        city=str(row.get("city") or ""),
        icao=str(row.get("icao") or ""),
        local_date=str(row.get("local_date") or ""),
        side=side,
        label=str(row.get("market_label") or row.get("bucket_c") or ""),
        price=round(price, 4),
        won=won,
        pnl=profit_for_binary(price=price, won=won),
        finality=str(row.get("truth_finality") or "unknown"),
        notes=notes,
    )


def warning_set(row: Mapping[str, Any]) -> set[str]:
    raw = str(row.get("warning_flags") or "")
    if not raw:
        return set()
    return {item.strip() for item in raw.split(";") if item.strip()}


def build_edge_branches(rows: Sequence[Mapping[str, Any]]) -> Dict[str, List[SimTrade]]:
    branches: Dict[str, List[SimTrade]] = defaultdict(list)
    for row in rows:
        edge = safe_float(row.get("edge_pct")) or 0.0
        warnings = warning_set(row)
        finality = str(row.get("truth_finality") or "")
        is_clean = not warnings
        is_danger_tail = bool(warnings & {"far_above_observed_max", "far_above_market_leader", "thin_tail_contract"})
        against_leader = "against_strong_market_leader" in warnings

        if edge >= 5.0:
            trade = edge_trade(row, side="YES", branch="A_aggressive_positive_edge", notes="BUY every +5pp positive edge")
            if trade:
                branches[trade.branch].append(trade)
        if edge >= 10.0 and is_clean:
            trade = edge_trade(row, side="YES", branch="B_clean_positive_edge", notes="BUY only clean +10pp edges")
            if trade:
                branches[trade.branch].append(trade)
        if edge >= 10.0 and not is_danger_tail and not against_leader and finality == "confirmed":
            trade = edge_trade(row, side="YES", branch="C_confirmed_style_positive_edge", notes="strict +10pp, no tail/leader warnings")
            if trade:
                branches[trade.branch].append(trade)

        if edge <= -5.0:
            trade = edge_trade(row, side="NO", branch="D_aggressive_overpriced_no", notes="BUY NO when weather says market is >=5pp overpriced")
            if trade:
                branches[trade.branch].append(trade)
        if edge <= -10.0 and not is_clean:
            trade = edge_trade(row, side="NO", branch="E_filtered_overpriced_no", notes="BUY NO on strong negative edge with warning context")
            if trade:
                branches[trade.branch].append(trade)
    return branches


def build_herbie_branch(herbie_rows: Sequence[Mapping[str, Any]], edge_rows: Sequence[Mapping[str, Any]]) -> List[SimTrade]:
    market_by_key = market_rows_by_bucket(edge_rows)

    trades: List[SimTrade] = []
    for row in herbie_rows:
        bucket = round_half_up(row.get("best_bucket_c"))
        if bucket is None:
            continue
        key = (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""), bucket)
        market_row = market_by_key.get(key)
        if not market_row:
            continue
        herbie_prob = safe_float(row.get("best_probability"))
        market_prob = safe_float(market_row.get("market_probability"))
        if herbie_prob is None or market_prob is None or herbie_prob - market_prob < 0.05:
            continue
        trade = edge_trade(market_row, side="YES", branch="F_herbie_top_bucket_discount", notes="Herbie top bucket at least +5pp over market")
        if trade:
            trades.append(trade)
    return trades


def market_rows_by_bucket(edge_rows: Sequence[Mapping[str, Any]]) -> Dict[Tuple[str, str, int], Mapping[str, Any]]:
    market_by_key: Dict[Tuple[str, str, int], Mapping[str, Any]] = {}
    for row in edge_rows:
        bucket = round_half_up(row.get("bucket_c"))
        if bucket is not None:
            market_by_key[(str(row.get("icao") or "").upper(), str(row.get("local_date") or ""), bucket)] = row
    return market_by_key


def correction_exact(row: Mapping[str, Any], prefix: str) -> bool:
    return safe_float(row.get(f"{prefix}_bucket_error")) == 0


def correction_within_one(row: Mapping[str, Any], prefix: str) -> bool:
    error = safe_float(row.get(f"{prefix}_bucket_error"))
    return error is not None and abs(error) <= 1


def correction_rate(rows: Sequence[Mapping[str, Any]], predicate: Callable[[Mapping[str, Any]], bool]) -> Optional[float]:
    return round(sum(1 for row in rows if predicate(row)) / len(rows), 4) if rows else None


def build_herbie_correction_summary(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    corrected = [row for row in rows if row.get("correction_applied")]
    changed = [
        row
        for row in rows
        if round_half_up(row.get("raw_bucket_c")) is not None
        and round_half_up(row.get("corrected_bucket_c")) is not None
        and round_half_up(row.get("raw_bucket_c")) != round_half_up(row.get("corrected_bucket_c"))
    ]
    by_window: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    by_city: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        by_window[str(row.get("window_type") or "unknown")].append(row)
        by_city[str(row.get("icao") or "unknown")].append(row)

    def group_summary(group_rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        return {
            "rows": len(group_rows),
            "raw_exact": correction_rate(group_rows, lambda row: correction_exact(row, "raw")),
            "corrected_exact": correction_rate(group_rows, lambda row: correction_exact(row, "corrected")),
            "raw_within_one": correction_rate(group_rows, lambda row: correction_within_one(row, "raw")),
            "corrected_within_one": correction_rate(group_rows, lambda row: correction_within_one(row, "corrected")),
            "improved": sum(1 for row in group_rows if row.get("outcome") == "improved"),
            "worse": sum(1 for row in group_rows if row.get("outcome") == "worse"),
        }

    return {
        "rows": len(rows),
        "correction_applied_rows": len(corrected),
        "changed_bucket_rows": len(changed),
        "raw_exact": correction_rate(rows, lambda row: correction_exact(row, "raw")),
        "corrected_exact": correction_rate(rows, lambda row: correction_exact(row, "corrected")),
        "raw_within_one": correction_rate(rows, lambda row: correction_within_one(row, "raw")),
        "corrected_within_one": correction_rate(rows, lambda row: correction_within_one(row, "corrected")),
        "improved": sum(1 for row in rows if row.get("outcome") == "improved"),
        "worse": sum(1 for row in rows if row.get("outcome") == "worse"),
        "same": sum(1 for row in rows if row.get("outcome") == "same"),
        "by_window": {window: group_summary(group_rows) for window, group_rows in sorted(by_window.items())},
        "by_city": {city: group_summary(group_rows) for city, group_rows in sorted(by_city.items())},
    }


def build_herbie_correction_branches(
    correction_rows: Sequence[Mapping[str, Any]],
    edge_rows: Sequence[Mapping[str, Any]],
) -> Dict[str, List[SimTrade]]:
    market_by_key = market_rows_by_bucket(edge_rows)
    branches: Dict[str, List[SimTrade]] = defaultdict(list)

    for row in correction_rows:
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("local_date") or "")
        raw_bucket = round_half_up(row.get("raw_bucket_c"))
        corrected_bucket = round_half_up(row.get("corrected_bucket_c"))
        if not icao or not local_date or raw_bucket is None or corrected_bucket is None:
            continue

        raw_market = market_by_key.get((icao, local_date, raw_bucket))
        corrected_market = market_by_key.get((icao, local_date, corrected_bucket))
        changed = raw_bucket != corrected_bucket

        if raw_market:
            trade = edge_trade(
                raw_market,
                side="YES",
                branch="I_herbie_raw_bucket_yes",
                notes="BUY raw Herbie bucket when that Polymarket bucket exists",
            )
            if trade:
                branches[trade.branch].append(trade)

        if corrected_market:
            trade = edge_trade(
                corrected_market,
                side="YES",
                branch="J_herbie_corrected_bucket_yes",
                notes="BUY bias-corrected Herbie bucket when that Polymarket bucket exists",
            )
            if trade:
                branches[trade.branch].append(trade)

        if changed and corrected_market:
            trade = edge_trade(
                corrected_market,
                side="YES",
                branch="K_herbie_corrected_switch_yes",
                notes="BUY corrected bucket only when correction changed raw Herbie bucket",
            )
            if trade:
                branches[trade.branch].append(trade)

        if changed and raw_market:
            trade = edge_trade(
                raw_market,
                side="NO",
                branch="L_corrected_avoid_raw_bucket_no",
                notes="BUY NO against raw Herbie bucket when correction moved away from it",
            )
            if trade:
                branches[trade.branch].append(trade)

    return branches


def is_avoid_candidate(row: Mapping[str, Any]) -> bool:
    edge = safe_float(row.get("edge_pct")) or 0.0
    warnings = warning_set(row)
    danger_warnings = {
        "far_above_observed_max",
        "far_above_market_leader",
        "thin_tail_contract",
        "against_strong_market_leader",
        "dead_exact_bucket",
    }
    return (
        str(row.get("edge_status") or "") == "avoid_or_expensive"
        or edge <= -5.0
        or bool(warnings & danger_warnings)
    )


def build_avoid_summary(edge_rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    candidates = [row for row in edge_rows if is_avoid_candidate(row)]
    settled = [row for row in candidates if isinstance(row.get("yes_resolved"), bool)]
    saved = [row for row in settled if row.get("yes_resolved") is False]
    missed = [row for row in settled if row.get("yes_resolved") is True]
    confirmed = [row for row in settled if row.get("truth_finality") == "confirmed"]
    confirmed_saved = [row for row in confirmed if row.get("yes_resolved") is False]
    confirmed_missed = [row for row in confirmed if row.get("yes_resolved") is True]

    by_city: Dict[str, Dict[str, Any]] = {}
    for row in candidates:
        icao = str(row.get("icao") or "")
        item = by_city.setdefault(
            icao,
            {
                "icao": icao,
                "city": row.get("city") or icao,
                "candidates": 0,
                "settled": 0,
                "saved": 0,
                "missed_winners": 0,
                "confirmed_settled": 0,
                "confirmed_saved": 0,
                "confirmed_missed_winners": 0,
            },
        )
        item["candidates"] += 1
        if isinstance(row.get("yes_resolved"), bool):
            item["settled"] += 1
            if row.get("yes_resolved") is False:
                item["saved"] += 1
            else:
                item["missed_winners"] += 1
            if row.get("truth_finality") == "confirmed":
                item["confirmed_settled"] += 1
                if row.get("yes_resolved") is False:
                    item["confirmed_saved"] += 1
                else:
                    item["confirmed_missed_winners"] += 1

    city_rows = sorted(
        by_city.values(),
        key=lambda item: (-(item["confirmed_saved"] + item["saved"]), str(item["icao"])),
    )
    return {
        "definition": "avoid candidate = avoid_or_expensive edge status, negative edge <= -5pp, or dead/thin/far-above/leader warning",
        "candidates": len(candidates),
        "settled": len(settled),
        "saved_bad_yes": len(saved),
        "missed_yes_winners": len(missed),
        "save_rate": round(len(saved) / len(settled), 4) if settled else None,
        "confirmed_settled": len(confirmed),
        "confirmed_saved_bad_yes": len(confirmed_saved),
        "confirmed_missed_yes_winners": len(confirmed_missed),
        "confirmed_save_rate": round(len(confirmed_saved) / len(confirmed), 4) if confirmed else None,
        "by_city": city_rows,
        "examples": [
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "market_label": row.get("market_label"),
                "edge_pct": row.get("edge_pct"),
                "edge_status": row.get("edge_status"),
                "warning_flags": row.get("warning_flags"),
                "truth_finality": row.get("truth_finality"),
                "yes_resolved": row.get("yes_resolved"),
            }
            for row in candidates[:12]
        ],
    }


def build_operator_branches(rows: Sequence[Mapping[str, Any]], truth_by_key: Mapping[Tuple[str, str], Mapping[str, Any]]) -> Dict[str, List[SimTrade]]:
    branches: Dict[str, List[SimTrade]] = defaultdict(list)
    for row in rows:
        icao = str(row.get("icao") or "").upper()
        local_date = str(row.get("target_local_date") or "")
        truth = truth_by_key.get((icao, local_date), {})
        finality = str(truth.get("truth_finality") or "unknown")
        truth_bucket = truth.get("truth_bucket_c")
        truth_max = truth.get("truth_max_c")
        action = str(row.get("action") or "").upper()

        if action == "BUY":
            price = clipped_price(row.get("market_yes_price_at_press") or row.get("market_price_at_press"))
            if price is None:
                continue
            won = parse_contract_yes(row.get("market_contract_label_at_press"), row.get("market_strike"), truth_bucket, truth_max)
            branches["G_manual_operator_buy_yes"].append(
                SimTrade(
                    branch="G_manual_operator_buy_yes",
                    city=str(row.get("icao") or ""),
                    icao=icao,
                    local_date=local_date,
                    side="YES",
                    label=str(row.get("market_contract_label_at_press") or row.get("market_strike") or ""),
                    price=round(price, 4),
                    won=won,
                    pnl=profit_for_binary(price=price, won=won) if won is not None else None,
                    finality=finality,
                    notes="manual BUY button shadow result",
                )
            )
        elif action == "CENTER":
            raw_center = safe_float(row.get("bot_target"))
            if raw_center is None:
                extra = row.get("extra") if isinstance(row.get("extra"), dict) else {}
                raw_center = safe_float(extra.get("scenario_center_raw_c"))
            center_bucket = round_half_up(raw_center)
            won = None if center_bucket is None or round_half_up(truth_bucket) is None else center_bucket == round_half_up(truth_bucket)
            branches["H_manual_center_bucket"].append(
                SimTrade(
                    branch="H_manual_center_bucket",
                    city=str(row.get("icao") or ""),
                    icao=icao,
                    local_date=local_date,
                    side="CENTER",
                    label=f"{raw_center} -> {center_bucket}" if center_bucket is not None else "n/a",
                    price=None,
                    won=won,
                    pnl=None,
                    finality=finality,
                    notes="center button accuracy only; no market price",
                )
            )
    return branches


def aggregate_replay(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    with_herbie = [row for row in rows if row.get("has_herbie")]
    confirmed = [row for row in with_herbie if row.get("truth_finality") == "confirmed" and row.get("herbie_bucket_error") is not None]
    all_available = [row for row in with_herbie if row.get("truth_bucket_c") is not None and row.get("herbie_bucket_error") is not None]
    def hit_rate(items: Sequence[Mapping[str, Any]], predicate: Callable[[Mapping[str, Any]], bool]) -> Optional[float]:
        return round(sum(1 for item in items if predicate(item)) / len(items), 4) if items else None
    return {
        "city_days": len(rows),
        "with_herbie": len(with_herbie),
        "herbie_available_scored": len(all_available),
        "herbie_confirmed_scored": len(confirmed),
        "herbie_exact_available": hit_rate(all_available, lambda row: safe_float(row.get("herbie_bucket_error")) == 0),
        "herbie_within_one_available": hit_rate(all_available, lambda row: abs(safe_float(row.get("herbie_bucket_error")) or 999.0) <= 1),
        "herbie_exact_confirmed": hit_rate(confirmed, lambda row: safe_float(row.get("herbie_bucket_error")) == 0),
        "herbie_within_one_confirmed": hit_rate(confirmed, lambda row: abs(safe_float(row.get("herbie_bucket_error")) or 999.0) <= 1),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    lines = [
        "# Polymeteo 2.0 Strategy Branch Report",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only simulation**. No live trading, no BUY/WAIT/NO changes.",
        "",
        "## What We Know",
        "",
    ]
    replay = payload.get("replay_summary") or {}
    lines.extend(
        [
            f"- Historical city-days reconstructed: **{replay.get('city_days')}**",
            f"- City-days with Herbie: **{replay.get('with_herbie')}**",
            f"- Herbie scored rows, available truth: **{replay.get('herbie_available_scored')}**",
            f"- Herbie scored rows, confirmed only: **{replay.get('herbie_confirmed_scored')}**",
            f"- Herbie exact / +/-1, available: **{pct(replay.get('herbie_exact_available'))} / {pct(replay.get('herbie_within_one_available'))}**",
            f"- Herbie exact / +/-1, confirmed: **{pct(replay.get('herbie_exact_confirmed'))} / {pct(replay.get('herbie_within_one_confirmed'))}**",
            "",
            "## Strategy Branches",
            "",
            "| Branch | Signals | Unique | Settled | Wins | Losses | Win rate | Confirmed | Conf. unique | Conf. win rate | PnL all | PnL confirmed |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for branch in payload.get("branches") or []:
        lines.append(
            "| "
            + " | ".join(
                [
                    str(branch.get("name")),
                    str(branch.get("signals")),
                    str(branch.get("unique_contracts")),
                    str(branch.get("settled")),
                    str(branch.get("wins")),
                    str(branch.get("losses")),
                    pct(branch.get("win_rate")),
                    str(branch.get("confirmed_settled")),
                    str(branch.get("confirmed_unique_contracts")),
                    pct(branch.get("confirmed_win_rate")),
                    money(branch.get("pnl_usd_per_100_risk")),
                    money(branch.get("confirmed_pnl_usd_per_100_risk")),
                ]
            )
            + " |"
        )
    avoid = payload.get("avoid_summary") or {}
    lines.extend(
        [
            "",
            "## NO / Avoid Branch",
            "",
            f"- Avoid candidates: **{avoid.get('candidates')}**",
            f"- Settled avoid checks: **{avoid.get('settled')}**",
            f"- Saved bad YES: **{avoid.get('saved_bad_yes')}**",
            f"- Missed YES winners: **{avoid.get('missed_yes_winners')}**",
            f"- Save rate: **{pct(avoid.get('save_rate'))}**",
            f"- Confirmed settled avoid checks: **{avoid.get('confirmed_settled')}**",
            f"- Confirmed saved bad YES: **{avoid.get('confirmed_saved_bad_yes')}**",
            f"- Confirmed save rate: **{pct(avoid.get('confirmed_save_rate'))}**",
            "",
            "| City | Candidates | Settled | Saved | Missed winners | Confirmed saved |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for item in avoid.get("by_city") or []:
        lines.append(
            f"| {item.get('city')} / {item.get('icao')} | {item.get('candidates')} | {item.get('settled')} | "
            f"{item.get('saved')} | {item.get('missed_winners')} | {item.get('confirmed_saved')} |"
        )
    correction = payload.get("herbie_correction_summary") or {}
    lines.extend(
        [
            "",
            "## Herbie Raw vs Corrected",
            "",
            f"- Confirmed T-window rows: **{correction.get('rows')}**",
            f"- Rows where correction changed bucket: **{correction.get('changed_bucket_rows')}**",
            f"- Raw exact / corrected exact: **{pct(correction.get('raw_exact'))} / {pct(correction.get('corrected_exact'))}**",
            f"- Raw +/-1 / corrected +/-1: **{pct(correction.get('raw_within_one'))} / {pct(correction.get('corrected_within_one'))}**",
            f"- Improved / worse / same: **{correction.get('improved')} / {correction.get('worse')} / {correction.get('same')}**",
            "",
            "| Window | Rows | Raw exact | Corr exact | Raw +/-1 | Corr +/-1 | Improved | Worse |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for window, item in (correction.get("by_window") or {}).items():
        lines.append(
            "| "
            + " | ".join(
                [
                    str(window),
                    str(item.get("rows")),
                    pct(item.get("raw_exact")),
                    pct(item.get("corrected_exact")),
                    pct(item.get("raw_within_one")),
                    pct(item.get("corrected_within_one")),
                    str(item.get("improved")),
                    str(item.get("worse")),
                ]
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "## Reading",
            "",
            "- Positive-edge BUY branches are currently weak; they mostly show what **not** to trust yet.",
            "- Negative-edge/overpriced-NO branches are the more promising first trading shape.",
            "- Corrected Herbie is useful only behind a gate; raw Herbie remains dangerous as a direct YES trigger.",
            "- If corrected Herbie moves away from the raw bucket, the first useful shape is often avoid/NO against the raw bucket, not blind YES on the corrected bucket.",
            "- Operator BUY/CENTER rows are useful as human-training data, but must be separated from model proof.",
            "",
            "## Practical Strategy Draft",
            "",
            "1. Weather core decides likely bucket without looking at price.",
            "2. Market price is used only after that as a discount/overprice check.",
            "3. First live candidate is not aggressive YES; it is avoiding bad upper neighbors and buying NO only when a bucket is physically dying.",
            "4. YES entries need stricter proof: source agreement, not against strong market leader, no thin-tail warning, no far-above-observed-max, and confirmed city-specific calibration.",
            "5. Herbie enters as one more vote, not as boss, until we have at least 50-100 confirmed Herbie city-days.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def pct(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    return f"{number * 100:.1f}%"


def money(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    return f"${number:+.2f}"


def run_strategy_branch_report(
    *,
    edge_path: Path = EDGE_SCOREBOARD_JSON,
    herbie_path: Path = HERBIE_SCOREBOARD_JSON,
    bias_correction_path: Path = HERBIE_BIAS_CORRECTION_JSON,
    replay_path: Path = HISTORICAL_REPLAY_JSON,
    operator_path: Path = OPERATOR_TRADES_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    edge_payload = read_json(edge_path, {})
    herbie_payload = read_json(herbie_path, {})
    bias_payload = read_json(bias_correction_path, {})
    replay_payload = read_json(replay_path, {})
    edge_rows = edge_payload.get("rows") if isinstance(edge_payload.get("rows"), list) else []
    herbie_rows = herbie_payload.get("rows") if isinstance(herbie_payload.get("rows"), list) else []
    correction_rows = bias_payload.get("rows") if isinstance(bias_payload.get("rows"), list) else []
    replay_rows = replay_payload.get("rows") if isinstance(replay_payload.get("rows"), list) else []
    operator_rows = read_jsonl(operator_path)

    branches = build_edge_branches(edge_rows)
    branches["F_herbie_top_bucket_discount"].extend(build_herbie_branch(herbie_rows, edge_rows))
    for name, trades in build_herbie_correction_branches(correction_rows, edge_rows).items():
        branches[name].extend(trades)
    for name, trades in build_operator_branches(operator_rows, truth_map(replay_rows)).items():
        branches[name].extend(trades)

    branch_summaries = [summarize_trades(name, trades) for name, trades in sorted(branches.items())]
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only_simulation",
        "stake_usd": STAKE_USD,
        "price_clip": {"min": MIN_PRICE, "max": MAX_PRICE},
        "source_paths": {
            "edge_scoreboard": str(edge_path),
            "herbie_scoreboard": str(herbie_path),
            "herbie_bias_correction": str(bias_correction_path),
            "historical_replay": str(replay_path),
            "operator_trades": str(operator_path),
        },
        "output_paths": {
            "json": str(output_json),
            "markdown": str(output_md),
        },
        "replay_summary": aggregate_replay(replay_rows),
        "herbie_correction_summary": build_herbie_correction_summary(correction_rows),
        "avoid_summary": build_avoid_summary(edge_rows),
        "branches": branch_summaries,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_strategy_branch_report()
    print(
        "strategy_branch_report "
        f"branches={len(payload.get('branches') or [])} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
