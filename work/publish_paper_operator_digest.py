#!/usr/bin/env python3
"""Low-noise Telegram operator digest for Polymeteo paper/shadow evidence.

This process has presentation authority only.  It cannot place orders, change
risk, or alter any model decision.  Existing evidence files are read-only and
all delivery state is kept in a dedicated append-only operator directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path.cwd()))
OUT = ROOT / "outputs"
STATE = OUT / "paper_operator_digest" / "state.json"
JOURNAL = OUT / "paper_operator_digest" / "delivery_journal.jsonl"
EVALUATION_JOURNAL = OUT / "paper_operator_digest" / "candidate_evaluations.jsonl"
ENV_FILE = Path(os.environ.get("POLYMETEO_EXECUTOR_ENV", "/opt/polymeteo_executor/.env"))
MAX_MESSAGE = 3900
MAX_NOTIFICATION_AGE_SECONDS = 360.0
REQUIRED_ROLES = {
    "current_yes",
    "current_no",
    "higher_step_1_yes",
    "higher_step_2_yes",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def stable_hash(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def parse_time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        text = str(value).strip().replace("Z", "+00:00")
        parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed == parsed and abs(parsed) != float("inf") else None


def atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + f".incoming.{os.getpid()}")
    incoming.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    os.replace(incoming, path)


def append_jsonl(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n").encode()
    fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o640)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


def load_credentials() -> tuple[str, str]:
    values: dict[str, str] = {}
    if ENV_FILE.exists():
        for raw in ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
    token = os.environ.get("TELEGRAM_BOT_TOKEN") or values.get("TELEGRAM_BOT_TOKEN") or values.get("POLYMETEO_TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID") or values.get("TELEGRAM_CHAT_ID") or values.get("POLYMETEO_TELEGRAM_CHAT_ID")
    if not token or not chat:
        raise RuntimeError("configured project Telegram credentials are unavailable")
    return token, chat


def notifications_enabled() -> bool:
    return os.environ.get("POLYMETEO_OPERATOR_NOTIFICATIONS_ENABLED", "false").lower() == "true"


def send_telegram(text: str) -> dict[str, Any]:
    if not notifications_enabled():
        raise RuntimeError("operator notifications are disabled")
    token, chat = load_credentials()
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=urllib.parse.urlencode({"chat_id": chat, "text": text, "disable_web_page_preview": "true"}).encode(),
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        payload = json.loads(response.read().decode("utf-8", errors="replace"))
    if not payload.get("ok"):
        raise RuntimeError("Telegram rejected the operator digest")
    return payload


def case_id(case: dict[str, Any]) -> str:
    return "|".join(str(case.get(k) or "") for k in ("station", "market_date", "selected_at_utc", "capture_generation_id"))


def v12_cases() -> list[dict[str, Any]]:
    payload = read_json(OUT / "source_aligned_v12_forward_score" / "latest.json")
    forward = payload.get("forward") if isinstance(payload.get("forward"), dict) else {}
    cases = forward.get("cases") if isinstance(forward.get("cases"), list) else []
    return [row for row in cases if isinstance(row, dict)]


def decision_evidence_valid(case: dict[str, Any]) -> bool:
    event = case.get("event") if isinstance(case.get("event"), dict) else {}
    evidence = event.get("decision_evidence") if isinstance(event.get("decision_evidence"), dict) else {}
    alternatives = evidence.get("alternatives") if isinstance(evidence.get("alternatives"), dict) else {}
    if (
        evidence.get("all_observations_retained") is not True
        or not isinstance(evidence.get("weather"), dict)
        or not isinstance(evidence.get("timing_passport"), dict)
        or not REQUIRED_ROLES.issubset(alternatives)
        or any(not isinstance(alternatives.get(role), dict) for role in REQUIRED_ROLES)
    ):
        return False
    expected = str(evidence.get("evidence_sha256") or "")
    material = dict(evidence)
    material.pop("evidence_sha256", None)
    return bool(expected) and expected == stable_hash(material)


def candidate_gate(
    case: dict[str, Any],
    *,
    evaluated_at: datetime | None = None,
    global_health: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Re-prove a rare Telegram candidate without granting money authority."""

    evaluated_at = (evaluated_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    event = case.get("event") if isinstance(case.get("event"), dict) else {}
    selection = event.get("single_monetary_shadow_selection") if isinstance(event.get("single_monetary_shadow_selection"), dict) else {}
    evidence = event.get("decision_evidence") if isinstance(event.get("decision_evidence"), dict) else {}
    alternatives = evidence.get("alternatives") if isinstance(evidence.get("alternatives"), dict) else {}
    role = str(selection.get("role") or "")
    alternative = alternatives.get(role) if isinstance(alternatives.get(role), dict) else {}
    execution = alternative.get("execution") if isinstance(alternative.get("execution"), dict) else {}
    quote = alternative.get("quote") if isinstance(alternative.get("quote"), dict) else {}
    source = evidence.get("source_integrity") if isinstance(evidence.get("source_integrity"), dict) else {}
    timing = evidence.get("timing_passport") if isinstance(evidence.get("timing_passport"), dict) else {}
    promotion = evidence.get("promotion_gate") if isinstance(evidence.get("promotion_gate"), dict) else {}
    reasons: list[str] = []

    selected_at = parse_time(case.get("selected_at_utc"))
    quote_at = parse_time(quote.get("captured_at_utc"))
    if selected_at is None:
        reasons.append("selected_at_missing")
    else:
        notification_age = (evaluated_at - selected_at).total_seconds()
        if notification_age < 0:
            reasons.append("selection_from_future")
        elif notification_age > MAX_NOTIFICATION_AGE_SECONDS:
            reasons.append("selection_not_fresh_for_notification")
    if quote_at is None or selected_at is None:
        reasons.append("quote_time_missing")
    else:
        quote_age = (selected_at - quote_at).total_seconds()
        if quote_age < -1.0:
            reasons.append("quote_after_selection")
        elif quote_age > 300.0:
            reasons.append("quote_stale_at_selection")

    capture_generation = str(case.get("capture_generation_id") or "")
    if not capture_generation:
        reasons.append("capture_generation_missing")
    if str(evidence.get("capture_generation_id") or "") != capture_generation:
        reasons.append("evidence_generation_mismatch")
    if str(quote.get("capture_generation_id") or "") != capture_generation:
        reasons.append("quote_generation_mismatch")
    if not decision_evidence_valid(case):
        reasons.append("decision_evidence_hash_or_completeness_failed")

    source_age = number(source.get("source_age_minutes"))
    max_source_age = number(source.get("max_source_age_minutes"))
    if evidence.get("source_status") != "complete" or source.get("source_status") != "complete":
        reasons.append("source_or_passport_incomplete")
    if source.get("status") != "PROVEN" or source.get("monetary_status") != "PROVEN":
        reasons.append("source_integrity_not_proven")
    if source.get("all_observations_retained") is not True:
        reasons.append("source_observations_not_retained")
    if source_age is None or max_source_age is None or source_age < 0 or source_age > max_source_age:
        reasons.append("source_not_fresh_at_selection")
    if timing.get("status") != "causal_available":
        reasons.append("timing_passport_not_causal")
    if promotion.get("status") != "replay_ready" or promotion.get("reasons"):
        reasons.append("promotion_integrity_gate_not_ready")
    if selection.get("selection_formula") != "normalized_source_weather_then_executable_economics":
        reasons.append("unexpected_selection_formula")

    if execution.get("entry_execution_status") != "executable" or execution.get("entry_rejection") is not None:
        reasons.append("entry_not_executable")
    if execution.get("two_sided_book_status") != "executable" or quote.get("status") != "two_sided":
        reasons.append("necessary_book_sides_not_executable")
    fill = quote.get("fill_1usd") if isinstance(quote.get("fill_1usd"), dict) else {}
    immediate_exit = execution.get("immediate_bid_exit") if isinstance(execution.get("immediate_bid_exit"), dict) else {}
    if fill.get("fully_filled") is not True:
        reasons.append("entry_depth_not_fully_executable")
    if immediate_exit.get("fully_filled") is not True:
        reasons.append("exit_depth_not_fully_executable")

    average_ask = number(execution.get("average_executable_ask"))
    best_bid = number(execution.get("best_bid"))
    ask_depth = number(execution.get("ask_depth_usd"))
    bid_depth = number(execution.get("bid_depth_usd"))
    spread = number(execution.get("spread"))
    entry_fee = number(execution.get("entry_fee_usd"))
    exit_fee = number(execution.get("exit_fee_usd"))
    probability = number(alternative.get("weather_probability"))
    break_even = number(execution.get("break_even_win_probability"))
    expected_pnl = number(alternative.get("expected_settlement_pnl_usd"))
    selected_pnl = number(selection.get("expected_settlement_pnl_usd"))
    shares = number(execution.get("shares"))
    stake = number(execution.get("stake_usd"))
    immediate_pnl = number(execution.get("immediate_exit_pnl_usd"))
    immediate_proceeds = number(immediate_exit.get("proceeds_usd"))
    if (
        exit_fee is None
        and immediate_proceeds is not None
        and stake is not None
        and entry_fee is not None
        and immediate_pnl is not None
    ):
        exit_fee = max(0.0, immediate_proceeds - stake - entry_fee - immediate_pnl)
    if break_even is None and shares and stake is not None and entry_fee is not None:
        break_even = (stake + entry_fee) / shares
    if average_ask is None or not 0 < average_ask < 1:
        reasons.append("executable_ask_missing")
    if best_bid is None or not 0 < best_bid < 1:
        reasons.append("executable_bid_missing")
    if ask_depth is None or ask_depth <= 0 or bid_depth is None or bid_depth <= 0:
        reasons.append("book_depth_missing")
    if spread is None or spread < 0:
        reasons.append("spread_missing")
    if entry_fee is None or entry_fee < 0 or exit_fee is None or exit_fee < 0:
        reasons.append("cost_calculation_incomplete")
    if probability is None or break_even is None or probability <= break_even:
        reasons.append("conservative_probability_edge_not_positive")
    if expected_pnl is None or selected_pnl is None or expected_pnl <= 0 or selected_pnl <= 0:
        reasons.append("after_cost_expected_pnl_not_positive")
    elif abs(expected_pnl - selected_pnl) > 1e-6:
        reasons.append("selection_economics_mismatch")

    spread_cost = spread * shares if spread is not None and shares is not None else None
    round_trip_friction = max(0.0, -immediate_pnl) if immediate_pnl is not None else None
    fee_cost = entry_fee + exit_fee if entry_fee is not None and exit_fee is not None else None
    # expected_pnl already includes stake and entry fee.  Count the possible
    # unwind exactly once: use the larger of direct exit+spread components and
    # the observed round-trip loss net of the already-counted entry fee.  The
    # mandatory margin remains a separate reserve, not another execution cost.
    direct_incremental_exit_cost = (
        exit_fee + spread_cost
        if exit_fee is not None and spread_cost is not None else None
    )
    implied_incremental_exit_cost = (
        max(0.0, round_trip_friction - entry_fee)
        if round_trip_friction is not None and entry_fee is not None else None
    )
    switching_cost_reserve = (
        max(direct_incremental_exit_cost, implied_incremental_exit_cost)
        if direct_incremental_exit_cost is not None
        and implied_incremental_exit_cost is not None
        else None
    )
    mandatory_margin = (
        max(fee_cost, spread_cost)
        if fee_cost is not None and spread_cost is not None else None
    )
    profit_ceiling = (
        shares - stake - entry_fee
        if shares is not None and stake is not None and entry_fee is not None else None
    )
    residual_costs = (
        switching_cost_reserve + mandatory_margin
        if switching_cost_reserve is not None and mandatory_margin is not None
        else None
    )
    conservative_expected_after_all_costs = (
        expected_pnl - residual_costs
        if expected_pnl is not None and residual_costs is not None else None
    )
    profit_ceiling_after_all_costs = (
        profit_ceiling - residual_costs
        if profit_ceiling is not None and residual_costs is not None else None
    )
    if (
        conservative_expected_after_all_costs is None
        or conservative_expected_after_all_costs <= 0
    ):
        reasons.append("edge_does_not_cover_fees_spread_switch_and_margin")
    if profit_ceiling_after_all_costs is None or profit_ceiling_after_all_costs <= 0:
        reasons.append("maximum_profit_does_not_cover_required_cost_reserve")

    health = global_health or health_snapshot()
    if (
        health.get("topology") != "PROVEN"
        or health.get("identity") != "PROVEN"
        or health.get("paper") == "BROKEN"
        or health.get("broken_checks")
    ):
        reasons.append("global_integrity_gate_not_proven")

    evidence_reasons = {
        "selected_at_missing",
        "quote_time_missing",
        "capture_generation_missing",
        "evidence_generation_mismatch",
        "quote_generation_mismatch",
        "decision_evidence_hash_or_completeness_failed",
        "source_or_passport_incomplete",
        "source_integrity_not_proven",
        "source_observations_not_retained",
        "source_not_fresh_at_selection",
        "timing_passport_not_causal",
        "global_integrity_gate_not_proven",
    }
    operator_status = (
        "ПРОШЁЛ" if not reasons else
        "НАБЛЮДЕНИЕ" if evidence_reasons.intersection(reasons) else
        "ОТКЛОНЁН"
    )
    weather = evidence.get("weather") if isinstance(evidence.get("weather"), dict) else {}
    return {
        "status": "PROVEN" if not reasons else "SUPPRESSED",
        "operator_status": operator_status,
        "reasons": sorted(set(reasons)),
        "station": case.get("station"),
        "market_date": case.get("market_date"),
        "side": selection.get("side"),
        "bucket_label": selection.get("bucket_label"),
        "weather_probability": probability,
        "break_even_probability": break_even,
        "conservative_edge_probability": (
            probability - break_even
            if probability is not None and break_even is not None else None
        ),
        "expected_pnl_after_entry_costs_usd": expected_pnl,
        "average_executable_ask": average_ask,
        "best_bid": best_bid,
        "ask_depth_usd": ask_depth,
        "bid_depth_usd": bid_depth,
        "spread": spread,
        "entry_fee_usd": entry_fee,
        "exit_fee_usd": exit_fee,
        "spread_cost_usd": spread_cost,
        "switching_cost_reserve_usd": switching_cost_reserve,
        "direct_incremental_exit_cost_usd": direct_incremental_exit_cost,
        "implied_incremental_exit_cost_usd": implied_incremental_exit_cost,
        "mandatory_margin_usd": mandatory_margin,
        "required_residual_costs_usd": residual_costs,
        "cost_accounting_version": "single_count_execution_costs_v2",
        "profit_ceiling_after_all_costs_usd": profit_ceiling_after_all_costs,
        "conservative_edge_after_all_costs_usd": conservative_expected_after_all_costs,
        "source_age_minutes": source_age,
        "source_name": weather.get("source"),
        "source_observed_at_utc": weather.get("source_observed_at_utc"),
        "running_daily_max_c": (
            weather.get("hko_running_daily_max_c")
            if str(case.get("station") or "").upper() == "HKO"
            else weather.get("operational_running_daily_max_c")
        ),
        "capture_generation_id": capture_generation,
        "event_slug": case.get("event_slug") or evidence.get("event_slug"),
    }


def compact_signal(case: dict[str, Any], gate: dict[str, Any]) -> list[str]:
    event = case.get("event") if isinstance(case.get("event"), dict) else {}
    selected = event.get("single_monetary_shadow_selection") if isinstance(event.get("single_monetary_shadow_selection"), dict) else {}
    side = selected.get("side") or "?"
    bucket = selected.get("bucket_label") or "?"
    ask = gate.get("average_executable_ask")
    bid = gate.get("best_bid")
    probability = gate.get("weather_probability")
    edge = gate.get("conservative_edge_probability")
    pnl = gate.get("expected_pnl_after_entry_costs_usd")
    source_time = str(gate.get("source_observed_at_utc") or "NO_EVIDENCE")
    source = str(gate.get("source_name") or "NO_EVIDENCE")
    source_max = gate.get("running_daily_max_c")
    source_max_text = f"{source_max}°C" if isinstance(source_max, (int, float)) else "NO_EVIDENCE"
    identifier = str(gate.get("capture_generation_id") or "")[:8]
    return [
        "🧪 БУМАЖНЫЙ КАНДИДАТ — НЕ РЕАЛЬНАЯ СДЕЛКА",
        "Статус: ПРОШЁЛ",
        f"Рынок: {case.get('station')} · {case.get('market_date')} · {side} {bucket}",
        f"Цена: bid {100*bid:.1f}¢ / ask {100*ask:.1f}¢ · срез свежий",
        f"Погода: {source} · max {source_max_text} · срез {source_time}",
        f"Прогноз: {100*probability:.1f}% · break-even {100*gate['break_even_probability']:.1f}%",
        f"Edge после fees+spread+switch+запаса: ${gate['conservative_edge_after_all_costs_usd']:.3f}",
        f"Стакан: depth ask ${gate['ask_depth_usd']:.2f} / bid ${gate['bid_depth_usd']:.2f} · spread {100*gate['spread']:.1f}¢",
        "Почему прошёл: источник/паспорт, 4 роли, integrity, вход и выход PROVEN; cost reserve покрыт.",
        "Риски: shadow-формула; прибыль не доказана; погода и стакан могут измениться.",
        "Дальше: следим за max, bid/ask/depth, replacement/exit и официальным исходом.",
        f"ID: {case.get('station')}|{case.get('market_date')}|{identifier}",
        "Автоматических реальных ордеров нет.",
    ]


def active_positions() -> dict[str, dict[str, Any]]:
    payload = read_json(OUT / "airport_degree_transition_shadow_v1" / "state.json")
    rows = payload.get("active_positions")
    return rows if isinstance(rows, dict) else {}


def closed_positions() -> dict[str, dict[str, Any]]:
    payload = read_json(OUT / "airport_degree_transition_shadow_v1" / "state.json")
    rows = payload.get("closed_positions")
    return rows if isinstance(rows, dict) else {}


def experimental_positions() -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Read the isolated visible experiment; never infer it from strict state."""

    payload = read_json(OUT / "operator_paper_portfolio_v1" / "state.json")
    active = payload.get("active_positions")
    closed = payload.get("closed_positions")
    return (
        active if isinstance(active, dict) else {},
        closed if isinstance(closed, dict) else {},
    )


def official_finals() -> dict[str, dict[str, Any]]:
    payload = read_json(OUT / "official_weather_closeouts" / "latest.json")
    rows = payload.get("passports")
    if not isinstance(rows, dict):
        return {}
    return {str(k): v for k, v in rows.items() if isinstance(v, dict) and v.get("status") == "PROVEN" and v.get("source_finalized") is True}


def health_snapshot() -> dict[str, Any]:
    paper = read_json(OUT / "PAPER_EVIDENCE_HEALTH.json")
    topology = read_json(OUT / "runtime_topology_audit" / "latest.json")
    identity = read_json(OUT / "runtime_code_identity" / "latest.json")
    checks = paper.get("checks") if isinstance(paper.get("checks"), list) else []
    broken = [
        str(row.get("name") or row.get("check") or row.get("invariant") or "unknown")
        for row in checks
        if isinstance(row, dict)
        and (row.get("status") == "BROKEN" or row.get("state") == "BROKEN")
    ]
    return {
        "paper": paper.get("overall_status") or "NO_EVIDENCE",
        "topology": topology.get("status") or "NO_EVIDENCE",
        "identity": identity.get("status") or "NO_EVIDENCE",
        "broken_checks": sorted(broken),
    }


def accounting_snapshot() -> dict[str, Any]:
    payload = read_json(OUT / "project_paper_accounting" / "master.json")
    summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
    airport = (summary.get("by_lane") or {}).get("airport_degree_transition", {}) if isinstance(summary.get("by_lane"), dict) else {}
    return {
        "positions": airport.get("positions", 0),
        "closed": airport.get("closed", 0),
        "open": airport.get("open_or_unscored", 0),
        "wins": airport.get("wins", 0),
        "losses": airport.get("losses", 0),
        "pnl": airport.get("pnl_after_costs_usd", 0),
    }


def baseline(previous: dict[str, Any] | None = None) -> dict[str, Any]:
    previous = previous or {}
    cases = v12_cases()
    active = active_positions()
    closed = closed_positions()
    experimental_active, experimental_closed = experimental_positions()
    finals = official_finals()
    health = health_snapshot()
    return {
        "schema_version": "paper_operator_digest_state_v2",
        "updated_at_utc": now_utc(),
        "seen_v12_cases": sorted(case_id(row) for row in cases),
        "processed_candidate_case_ids": sorted(case_id(row) for row in cases),
        "active_position_hash": stable_hash(active),
        "active_position_keys": sorted(active),
        "closed_position_keys": sorted(closed),
        "experimental_active_position_keys": sorted(experimental_active),
        "experimental_closed_position_keys": sorted(experimental_closed),
        "official_final_keys": sorted(finals),
        "health_hash": stable_hash(health),
        "last_health_status": health,
        "passed_candidate_count": int(previous.get("passed_candidate_count") or 0),
        "suppressed_candidate_count": int(previous.get("suppressed_candidate_count") or 0),
        "test_sent": previous.get("test_sent") is True,
    }


def build_changes(
    state: dict[str, Any],
    *,
    evaluated_at: datetime | None = None,
) -> tuple[list[str], dict[str, Any], list[dict[str, Any]]]:
    lines: list[str] = []
    evaluations: list[dict[str, Any]] = []
    new_state = dict(state)
    cases = v12_cases()
    processed = set(
        state.get("processed_candidate_case_ids")
        or state.get("seen_v12_cases")
        or []
    )
    fresh = [row for row in cases if case_id(row) not in processed]
    health = health_snapshot()
    passed = 0
    suppressed = 0
    for row in fresh:
        identity = case_id(row)
        gate = candidate_gate(
            row,
            evaluated_at=evaluated_at,
            global_health=health,
        )
        evaluation = {
            "evaluated_at_utc": now_utc(),
            "case_id": identity,
            "operator_status": gate["operator_status"],
            "telegram_allowed": gate["status"] == "PROVEN",
            "reasons": gate["reasons"],
            "station": gate["station"],
            "market_date": gate["market_date"],
            "side": gate["side"],
            "bucket_label": gate["bucket_label"],
            "capture_generation_id": gate["capture_generation_id"],
            "conservative_edge_after_all_costs_usd": gate.get(
                "conservative_edge_after_all_costs_usd"
            ),
            "paper_only": True,
            "orders_sent": False,
            "risk_changed": False,
            "live_changed": False,
        }
        evaluations.append(evaluation)
        if gate["status"] == "PROVEN":
            if lines:
                lines.append("—")
            lines.extend(compact_signal(row, gate))
            passed += 1
        else:
            suppressed += 1
    new_state["seen_v12_cases"] = sorted(case_id(row) for row in cases)
    new_state["processed_candidate_case_ids"] = sorted(
        processed | {case_id(row) for row in fresh}
    )
    new_state["passed_candidate_count"] = int(
        state.get("passed_candidate_count") or 0
    ) + passed
    new_state["suppressed_candidate_count"] = int(
        state.get("suppressed_candidate_count") or 0
    ) + suppressed

    # Position churn and routine mark-to-market remain in their authoritative
    # journals.  They are intentionally not an operator-channel event.
    active, closed = active_positions(), closed_positions()
    new_state.update(
        active_position_hash=stable_hash(active),
        active_position_keys=sorted(active),
        closed_position_keys=sorted(closed),
    )

    experimental_active, experimental_closed = experimental_positions()
    previous_experimental_active = state.get("experimental_active_position_keys")
    previous_experimental_closed = state.get("experimental_closed_position_keys")
    # Schema migration is a baseline, not a backlog notification.  Only later
    # genuine changes are eligible for one aggregate operator line.
    if isinstance(previous_experimental_active, list) and isinstance(
        previous_experimental_closed, list
    ):
        opened = sorted(
            set(experimental_active) - set(previous_experimental_active)
        )
        settled = sorted(
            set(experimental_closed) - set(previous_experimental_closed)
        )
        # Experimental opens are visible on the unified operator screen, not
        # pushed into the main Telegram chat.  They deliberately retain a
        # strategy-proof gap and therefore are not rare fully-passed cards.
        if settled:
            pnl = sum(
                number(experimental_closed[key].get("realized_pnl_usd")) or 0.0
                for key in settled
                if isinstance(experimental_closed.get(key), dict)
            )
            lines.append(
                "📘 Экспериментальный paper-портфель: "
                f"официально закрыто {len(settled)}, PnL ${pnl:+.4f}. "
                "Не складывать со строгим портфелем."
            )
    new_state["experimental_active_position_keys"] = sorted(experimental_active)
    new_state["experimental_closed_position_keys"] = sorted(experimental_closed)

    finals = official_finals()
    new_finals = sorted(set(finals) - set(state.get("official_final_keys") or []))
    if new_finals:
        lines.append("🌡 Официальные исходы")
        for key in new_finals[-8:]:
            value = finals[key].get("official_daily_max_market_unit")
            lines.append(f"• {key}: {value}°{finals[key].get('market_temperature_unit') or 'C'} · PROVEN")
    new_state["official_final_keys"] = sorted(finals)

    previous_health = state.get("last_health_status") if isinstance(state.get("last_health_status"), dict) else {}
    health_changed = stable_hash(health) != stable_hash(previous_health)
    critical = (
        health.get("paper") == "BROKEN"
        or health.get("topology") == "BROKEN"
        or health.get("identity") == "BROKEN"
        or bool(health.get("broken_checks"))
    )
    if health_changed and critical:
        lines.append(
            f"🚨 КРИТИЧЕСКИЙ СБОЙ: paper={health['paper']}, "
            f"topology={health['topology']}, identity={health['identity']}"
        )
        if health["broken_checks"]:
            lines.append("• причины: " + ", ".join(health["broken_checks"][:8]))
        lines.append("• Реальные ордера и risk не включены.")
    elif health_changed and previous_health:
        previous_status = tuple(
            previous_health.get(key) for key in ("paper", "topology", "identity")
        )
        current_status = tuple(
            health.get(key) for key in ("paper", "topology", "identity")
        )
        if previous_status != current_status:
            lines.append(
                f"ℹ️ Изменился доказательный статус: paper={health['paper']}, "
                f"topology={health['topology']}, identity={health['identity']}"
            )
    new_state["health_hash"] = stable_hash(health)
    new_state["last_health_status"] = health
    new_state["updated_at_utc"] = now_utc()
    return lines, new_state, evaluations


def deliver(text: str, kind: str, sender: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
    response = sender(text[:MAX_MESSAGE])
    result = response.get("result") if isinstance(response.get("result"), dict) else {}
    append_jsonl(JOURNAL, {"recorded_at_utc": now_utc(), "kind": kind, "message_sha256": stable_hash(text), "telegram_ok": response.get("ok") is True, "message_id": result.get("message_id"), "paper_only": True, "orders_sent": False, "risk_changed": False, "live_changed": False})
    return response


def main() -> int:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--initialize", action="store_true")
    group.add_argument("--test", action="store_true")
    group.add_argument("--send", action="store_true")
    group.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.initialize:
        state = baseline(read_json(STATE))
        atomic_json(STATE, state)
        print(json.dumps({"status": "initialized", "real_send": False}, sort_keys=True))
        return 0
    if not notifications_enabled():
        raise RuntimeError("POLYMETEO_OPERATOR_NOTIFICATIONS_ENABLED is not true")
    state = read_json(STATE)
    if not state:
        raise RuntimeError("operator digest must be initialized before delivery")
    if args.test:
        if state.get("test_sent") is True:
            print(json.dumps({"status": "test_already_sent", "sent": 0}, sort_keys=True))
            return 0
        text = "✅ Polymeteo: операторские Telegram-уведомления включены. Только paper/shadow, сервисы, источники, официальные исходы и PnL. Каждый сигнал помечается «НЕ СДЕЛКА». Live, orders и risk выключены."
        deliver(text, "activation_test", send_telegram)
        state["test_sent"] = True
        state["updated_at_utc"] = now_utc()
        atomic_json(STATE, state)
        print(json.dumps({"status": "test_sent", "sent": 1}, sort_keys=True))
        return 0
    lines, new_state, evaluations = build_changes(state)
    if args.dry_run:
        print(json.dumps({
            "status": "dry_run",
            "real_send": False,
            "telegram_sections": len(lines),
            "evaluated_candidates": len(evaluations),
            "passed": sum(row["operator_status"] == "ПРОШЁЛ" for row in evaluations),
            "observations": sum(row["operator_status"] == "НАБЛЮДЕНИЕ" for row in evaluations),
            "rejected": sum(row["operator_status"] == "ОТКЛОНЁН" for row in evaluations),
        }, ensure_ascii=False, sort_keys=True))
        return 0
    for evaluation in evaluations:
        append_jsonl(EVALUATION_JOURNAL, evaluation)
    if not lines:
        atomic_json(STATE, new_state)
        print(json.dumps({"status": "no_change", "sent": 0}, sort_keys=True))
        return 0
    text = "Polymeteo operator\n\n" + "\n".join(lines)
    deliver(text, "operator_digest", send_telegram)
    atomic_json(STATE, new_state)
    print(json.dumps({"status": "digest_sent", "sent": 1, "sections": len(lines)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
