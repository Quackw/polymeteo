#!/usr/bin/env python3
"""Select one overlap-aware paper opportunity per city.

This is a shadow portfolio layer. Strategy producers keep every hypothesis,
while this module admits only the strongest supported opportunity to a compact
paper portfolio. It never sends Telegram messages or places orders.
"""
from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
LEDGER_NAME = "STRATEGY_LEDGER.json"
NEXT_DEGREE_NAME = "next_degree_selector_shadow.json"
WEATHERBUCK_NAME = "WEATHERBUCK.json"
REPORT_NAME = "COMPACT_STRATEGY_PORTFOLIO_SHADOW.json"
REPORT_MD_NAME = "COMPACT_STRATEGY_PORTFOLIO_SHADOW.md"
MIN_SCORE = 65
ARBITRATION_WINDOW_SECONDS = 120

STRATEGY_NAMES = {
    "b06_wu_event_lag": "Задержка рынка после события WU",
    "b06_wu_only_lag": "Чистая задержка WU",
    "next_degree_selector": "Следующий градус после подтверждённого прогрева",
    "three_bucket_ladder": "Лесенка соседних корзин",
    "weatherbuck": "Модельная ценность корзины WeatherBuck",
}

BASE_SCORES = {
    "b06_wu_event_lag": 78,
    "b06_wu_only_lag": 72,
    "three_bucket_ladder": 62,
}

SOURCE_ROLE_CONTRACT = {
    "forecast": "forecast models estimate future Tmax and bucket probability only",
    "operational_observation": "live observations confirm trajectory or invalidate physically passed buckets only",
    "settlement": "the official source named by the market alone closes and scores a trade",
    "market": "order books determine executable entry and exit prices only",
    "roles_must_not_override_each_other": True,
}


def number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(content, encoding="utf-8")
    os.replace(incoming, path)


def is_closed(row: dict[str, Any]) -> bool:
    status = str(row.get("status") or "").lower()
    return bool(row.get("closed_at_utc")) or any(
        marker in status for marker in ("closed", "settled", "tp_proven", "depth_proven", "realized")
    )


def agreement_map(ledger: dict[str, Any]) -> dict[str, set[str]]:
    result: dict[str, set[str]] = defaultdict(set)
    for row in ledger.get("trade_groups", []):
        if not isinstance(row, dict):
            continue
        strategy = str(row.get("strategy_id") or "")
        for key in row.get("exposure_keys", []):
            if key:
                result[str(key)].add(strategy)
    return result


def price_points(price: float | None) -> int:
    if price is None:
        return 0
    if price <= 0.15:
        return 10
    if price <= 0.30:
        return 6
    if price <= 0.60:
        return 2
    return 0


def token_from_exposure_keys(keys: list[str]) -> str | None:
    for key in keys:
        parts = str(key).split("|")
        if len(parts) >= 4 and parts[-2]:
            return parts[-2]
    return None


def ledger_candidates(ledger: dict[str, Any], votes: dict[str, set[str]]) -> list[dict[str, Any]]:
    allowed = set(BASE_SCORES)
    result = []
    for source in ledger.get("trade_groups", []):
        if not isinstance(source, dict) or source.get("strategy_id") not in allowed:
            continue
        opened = parse_time(source.get("opened_at_utc"))
        if opened is None or not source.get("station") or not source.get("date"):
            continue
        strategy = str(source["strategy_id"])
        exposure_keys = [str(value) for value in source.get("exposure_keys", []) if value]
        supporters = sorted(set().union(*(votes.get(key, set()) for key in exposure_keys))) if exposure_keys else []
        agreement = min(15, max(0, len(supporters) - 1) * 5)
        entry_price = number(source.get("entry_price"))
        components = {
            "strategy_evidence": BASE_SCORES[strategy],
            "independent_agreement": agreement,
            "entry_value": price_points(entry_price),
            "entry_proof": 5 if number(source.get("entry_cash_usd")) else 0,
        }
        result.append({
            "candidate_id": str(source.get("trade_group_id")),
            "strategy_id": strategy,
            "strategy_name_ru": STRATEGY_NAMES[strategy],
            "station": source.get("station"),
            "city": source.get("city"),
            "date": source.get("date"),
            "bucket": source.get("bucket"),
            "side": source.get("side"),
            "token_id": source.get("token_id") or token_from_exposure_keys(exposure_keys),
            "opened_at_utc": opened.isoformat(),
            "closed_at_utc": source.get("closed_at_utc"),
            "status": source.get("status"),
            "closed": is_closed(source),
            "entry_cash_usd": number(source.get("entry_cash_usd")),
            "entry_price": entry_price,
            "latest_policy_pnl_usd": number(source.get("latest_policy_pnl_usd")),
            "tp25_hit": bool(source.get("tp25_hit")),
            "exposure_keys": exposure_keys,
            "supporting_strategies": supporters,
            "selector_components": components,
            "selector_score": min(100, sum(components.values())),
            "selector_uses_future_information": False,
            "entry_execution_mode": "source_strategy_depth_proven_entry",
            "exit_evidence_required": "real_bid_with_full_depth",
        })
    return result


def next_degree_candidates(payload: dict[str, Any], votes: dict[str, set[str]]) -> list[dict[str, Any]]:
    result = []
    for source in payload.get("research_selected_rows", []):
        if not isinstance(source, dict):
            continue
        opened = parse_time(source.get("opened_at_utc"))
        date = source.get("date") or source.get("market_date")
        if opened is None or not source.get("station") or not date:
            continue
        key = source.get("exposure_key")
        if not key:
            token = source.get("token_id") or source.get("yes_token_id")
            side = str(source.get("side") or "YES").upper()
            if token:
                key = f"{date}|{source['station']}|{token}|{side}"
        exposure_keys = [str(key)] if key else []
        supporters = sorted(set().union(*(votes.get(value, set()) for value in exposure_keys))) if exposure_keys else []
        original_components = source.get("selector_components") if isinstance(source.get("selector_components"), dict) else {}
        base = int(number(source.get("selector_score")) or 0)
        agreement = min(15, len(supporters) * 5)
        components = {
            "next_degree_pre_entry_score": base,
            "independent_agreement": agreement,
        }
        result.append({
            "candidate_id": str(source.get("candidate_key") or source.get("signal_key")),
            "strategy_id": "next_degree_selector",
            "strategy_name_ru": STRATEGY_NAMES["next_degree_selector"],
            "station": source.get("station"),
            "city": source.get("city"),
            "date": date,
            "bucket": source.get("bucket") or source.get("target_bucket") or source.get("candidate_bucket"),
            "side": str(source.get("side") or "YES").upper(),
            "token_id": source.get("token_id") or source.get("yes_token_id"),
            "opened_at_utc": opened.isoformat(),
            "closed_at_utc": source.get("closed_at_utc"),
            "status": source.get("status"),
            "closed": is_closed(source),
            "entry_cash_usd": number(source.get("entry_total_cash_usd")) or 1.0,
            "entry_price": number(source.get("entry_best_ask")),
            "latest_policy_pnl_usd": number(source.get("realized_pnl_usd")) if is_closed(source) else number(source.get("latest_executable_pnl_usd")),
            "tp25_hit": bool(source.get("tp_25_hit") or source.get("tp25_hit")),
            "exposure_keys": exposure_keys,
            "supporting_strategies": supporters,
            "next_degree_components": original_components,
            "confirmed_wu_max": number(source.get("observed_max_c")),
            "confirmed_wu_source": source.get("wu_max_source"),
            "selector_components": components,
            "selector_score": min(100, sum(components.values())),
            "selector_uses_future_information": False,
            "entry_execution_mode": "hybrid_limit_then_market_shadow",
            "exit_evidence_required": "real_bid_with_full_depth",
        })
    return result


def weatherbuck_candidates(payload: dict[str, Any], votes: dict[str, set[str]]) -> list[dict[str, Any]]:
    result = []
    for case in payload.get("rows", []):
        if not isinstance(case, dict) or case.get("cohort_mode") != "PROSPECTIVE":
            continue
        opened = parse_time(case.get("opened_at_utc"))
        legs = case.get("legs") if isinstance(case.get("legs"), list) else []
        if opened is None or not case.get("station") or not case.get("date") or not legs:
            continue
        # WeatherBuck may retain old multi-leg cases in history. The compact
        # portfolio considers only the strongest pre-entry leg.
        leg = max(legs, key=lambda value: number(value.get("selection_score")) or -1.0)
        token = str(leg.get("token_id") or "")
        if not token:
            continue
        exposure_key = str(leg.get("exposure_key") or f"{case['date']}|{case['station']}|{token}|YES")
        supporters = sorted(votes.get(exposure_key, set()))
        edge = max(0.0, number(leg.get("entry_model_edge")) or 0.0)
        probability = max(0.0, number(leg.get("entry_model_probability")) or 0.0)
        alignment = str(case.get("zone_alignment") or "DISAGREEMENT")
        components = {
            "model_probability": min(25, round(probability * 100)),
            "model_edge": min(25, round(edge * 100)),
            "entry_value": price_points(number(leg.get("entry_avg_ask"))),
            "market_zone_alignment": 8 if alignment == "STRONG" else 4 if alignment == "PARTIAL" else 0,
            "entry_depth_proof": 5 if number(leg.get("shares")) else 0,
            "independent_agreement": min(10, len(supporters) * 5),
            "research_base": 30,
        }
        entry_cost = 1.0 + (number(leg.get("entry_taker_fee_usd")) or 0.0)
        settlement_status = str(case.get("settlement_status") or "").upper()
        leg_status = str(leg.get("status") or "OPEN").upper()
        if settlement_status == "SETTLED":
            truth = number(case.get("settlement_truth_c"))
            low = number(leg.get("interval_low_c"))
            high = number(leg.get("interval_high_c"))
            won = truth is not None and (low is None or truth >= low) and (high is None or truth < high)
            payout = (number(leg.get("shares")) or 0.0) if won else 0.0
            status = "SETTLED"
            closed = True
            pnl = payout - entry_cost
            closed_at = case.get("settled_at_utc") or case.get("updated_at_utc")
        elif leg_status == "EXITED":
            status = "EXITED"
            closed = True
            proceeds = number(leg.get("exit_net_proceeds_usd"))
            pnl = None if proceeds is None else proceeds - entry_cost
            closed_at = leg.get("exit_at_utc")
        else:
            status = "OPEN"
            closed = False
            proceeds = number(leg.get("latest_net_proceeds_usd"))
            pnl = None if proceeds is None else proceeds - entry_cost
            closed_at = None
        result.append({
            "candidate_id": str(leg.get("trace_id") or f"weatherbuck|{case['date']}|{case['station']}|{token}"),
            "strategy_id": "weatherbuck",
            "strategy_name_ru": STRATEGY_NAMES["weatherbuck"],
            "station": case.get("station"), "city": case.get("city"), "date": case.get("date"),
            "bucket": leg.get("bucket"), "side": "YES", "token_id": token,
            "opened_at_utc": opened.isoformat(), "closed_at_utc": closed_at,
            "status": status, "closed": closed,
            "entry_cash_usd": 1.0, "entry_price": number(leg.get("entry_avg_ask")),
            "latest_policy_pnl_usd": pnl,
            "tp25_hit": bool((number(leg.get("peak_net_proceeds_usd")) or 0) - entry_cost >= 0.25),
            "exposure_keys": [exposure_key], "supporting_strategies": supporters,
            "selector_components": components, "selector_score": min(100, sum(components.values())),
            "selector_uses_future_information": False,
            "entry_execution_mode": "hybrid_limit_then_market_shadow",
            "exit_evidence_required": "real_bid_with_full_depth",
            "source_role_contract": case.get("source_role_contract"),
        })
    return result


def deduplicate(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    best: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in candidates:
        identity = tuple(row.get("exposure_keys") or ()) or (row.get("candidate_id"),)
        current = best.get(identity)
        if current is None or (row["selector_score"], -parse_time(row["opened_at_utc"]).timestamp()) > (
            current["selector_score"], -parse_time(current["opened_at_utc"]).timestamp()
        ):
            best[identity] = row
    return list(best.values())


def select(candidates: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in candidates:
        grouped[(str(row["date"]), str(row["station"]))].append(row)
    selected, rejected = [], []
    window = timedelta(seconds=ARBITRATION_WINDOW_SECONDS)
    for rows in grouped.values():
        ordered = sorted(rows, key=lambda row: (parse_time(row["opened_at_utc"]), -row["selector_score"], row["candidate_id"]))
        active: dict[str, Any] | None = None
        index = 0
        while index < len(ordered):
            opened = parse_time(ordered[index]["opened_at_utc"])
            batch = []
            while index < len(ordered) and parse_time(ordered[index]["opened_at_utc"]) <= opened + window:
                batch.append(ordered[index])
                index += 1
            active_close = parse_time(active.get("closed_at_utc")) if active else None
            active_bucket = number(active.get("bucket")) if active else None
            confirmed_values = [
                number(row.get("confirmed_wu_max"))
                for row in batch
                if row.get("strategy_id") == "next_degree_selector"
            ]
            confirmed_max = max(value for value in confirmed_values if value is not None) if any(
                value is not None for value in confirmed_values
            ) else None
            stale_weatherbuck = bool(
                active
                and active.get("strategy_id") == "weatherbuck"
                and confirmed_max is not None
                and active_bucket is not None
                and confirmed_max > active_bucket
                and any(row.get("strategy_id") == "next_degree_selector" for row in batch)
            )
            if active is not None and (active_close is None or opened < active_close) and not stale_weatherbuck:
                for row in batch:
                    rejected.append({**row, "selector_decision": "blocked_existing_active_city_position", "selector_blocked_by": active["candidate_id"]})
                continue
            eligible = [row for row in batch if row["selector_score"] >= MIN_SCORE]
            if not eligible:
                for row in batch:
                    rejected.append({**row, "selector_decision": "below_compact_portfolio_threshold", "selector_blocked_by": None})
                continue
            winner = max(eligible, key=lambda row: (row["selector_score"], -parse_time(row["opened_at_utc"]).timestamp(), row["candidate_id"]))
            decision = "selected_after_physical_wu_rearm" if stale_weatherbuck else "selected_one_best_city_opportunity"
            accepted = {**winner, "selector_decision": decision, "selector_blocked_by": None}
            selected.append(accepted)
            active = accepted
            for row in batch:
                if row["candidate_id"] != winner["candidate_id"]:
                    rejected.append({**row, "selector_decision": "lower_score_same_city_window", "selector_blocked_by": winner["candidate_id"]})
    return selected, rejected


def metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    closed = [row for row in rows if row.get("closed")]
    opened = [row for row in rows if not row.get("closed")]
    closed_pnl = [number(row.get("latest_policy_pnl_usd")) for row in closed]
    closed_pnl = [value for value in closed_pnl if value is not None]
    open_marks = [number(row.get("latest_policy_pnl_usd")) for row in opened]
    open_marks = [value for value in open_marks if value is not None]
    marked = closed_pnl + open_marks
    return {
        "selected_opportunities": len(rows),
        "closed": len(closed),
        "open": len(rows) - len(closed),
        "tp25_hits": sum(bool(row.get("tp25_hit")) for row in rows),
        "marked_pnl_usd": round(sum(marked), 6),
        "marked_pnl_without_best_usd": round(sum(marked) - max(marked), 6) if marked else 0.0,
        "marked_positions": len(marked),
        "closed_realized_pnl_usd": round(sum(closed_pnl), 6),
        "closed_realized_pnl_without_best_usd": round(sum(closed_pnl) - max(closed_pnl), 6) if closed_pnl else 0.0,
        "closed_with_pnl": len(closed_pnl),
        "open_executable_mark_pnl_usd": round(sum(open_marks), 6),
        "open_with_mark": len(open_marks),
        "paper_stake_usd": round(sum(number(row.get("entry_cash_usd")) or 0 for row in rows), 6),
    }


def build(
    ledger: dict[str, Any], next_degree: dict[str, Any], generated_at: datetime,
    weatherbuck: dict[str, Any] | None = None,
) -> dict[str, Any]:
    votes = agreement_map(ledger)
    candidates = deduplicate(
        ledger_candidates(ledger, votes)
        + next_degree_candidates(next_degree, votes)
        + weatherbuck_candidates(weatherbuck or {}, votes)
    )
    for row in candidates:
        if not isinstance(row.get("source_role_contract"), dict):
            row["source_role_contract"] = dict(SOURCE_ROLE_CONTRACT)
    selected, rejected = select(candidates)
    by_strategy = {}
    for strategy in STRATEGY_NAMES:
        subset = [row for row in selected if row["strategy_id"] == strategy]
        by_strategy[strategy] = {"name_ru": STRATEGY_NAMES[strategy], **metrics(subset)}
    return {
        "schema_version": "compact_strategy_portfolio_shadow_v1",
        "generated_at_utc": generated_at.isoformat(),
        "name_ru": "Компактный портфель: одна лучшая возможность на город",
        "policy": (
            "Исходные стратегии продолжают наблюдение. В компактный бумажный портфель допускаются только задержка WU, "
            "следующий градус, WeatherBuck и лесенка. Один город держит одну активную позицию; выбор использует только доступные до входа данные."
        ),
        "execution_policy": (
            "Следующий градус использует отдельное теневое сравнение hybrid limit-then-market; остальные входы принимаются "
            "только с сохранённым исполнением источника. Любой выход учитывается только по реальному bid с полной глубиной."
        ),
        "minimum_score": MIN_SCORE,
        "arbitration_window_seconds": ARBITRATION_WINDOW_SECONDS,
        "source_candidates": len(candidates),
        "summary": metrics(selected),
        "by_strategy": by_strategy,
        "selected": selected,
        "rejected": rejected,
        "paper_only": True,
        "telegram_permission": False,
        "order_permission": False,
        "live_permission": False,
    }


def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "# Компактный портфель стратегий", "",
        "Только теневой бумажный учёт. Telegram, реальные ордера и рабочие стратегии не изменяются.", "",
        f"- кандидатов: `{report['source_candidates']}`",
        f"- выбрано: `{summary['selected_opportunities']}`",
        f"- закрыто / открыто: `{summary['closed']} / {summary['open']}`",
        f"- текущий подтверждённый/исполнимый результат: `${summary['marked_pnl_usd']}`",
        f"- результат закрытых позиций: `${summary['closed_realized_pnl_usd']}`",
        f"- текущая оценка открытых позиций: `${summary['open_executable_mark_pnl_usd']}`",
        f"- без крупнейшего результата: `${summary['marked_pnl_without_best_usd']}`", "",
        "| Направление | Выбрано | Закрыто | TP25 | Результат |", "|---|---:|---:|---:|---:|",
    ]
    for row in report["by_strategy"].values():
        lines.append(f"| {row['name_ru']} | {row['selected_opportunities']} | {row['closed']} | {row['tp25_hits']} | ${row['marked_pnl_usd']} |")
    lines += ["", "Отказанные кандидаты не удаляются: они остаются контрольной группой для проверки пропущенных победителей.", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--now")
    args = parser.parse_args()
    generated = parse_time(args.now) if args.now else datetime.now(timezone.utc).replace(microsecond=0)
    if generated is None:
        raise SystemExit("invalid --now")
    ledger = read_json(args.outputs / LEDGER_NAME)
    next_degree = read_json(args.outputs / NEXT_DEGREE_NAME)
    weatherbuck = read_json(args.outputs / WEATHERBUCK_NAME)
    if not ledger:
        raise SystemExit(f"missing or invalid {LEDGER_NAME}")
    report = build(ledger, next_degree, generated, weatherbuck)
    atomic_json(args.outputs / REPORT_NAME, report)
    atomic_text(args.outputs / REPORT_MD_NAME, render_markdown(report))
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

