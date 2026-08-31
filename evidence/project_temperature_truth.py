from __future__ import annotations

# ARCH_TAG: live
# ARCH_ROLE: Truth Keeper + Audit Sentinel for canonical temperature truth and settlement-alignment observability.

import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from project_paths import runtime_file
from gates.project_resolution_guard import resolve_resolution_mode
from sources.project_wu_history_confirm import build_market_reference_point


RUNTIME_SETTLEMENT_ALIGNMENT_JSON = runtime_file("settlement_alignment.json")
RUNTIME_SETTLEMENT_ALIGNMENT_CSV = runtime_file("settlement_alignment.csv")
RUNTIME_TEMPERATURE_SAFETY_JSON = runtime_file("temperature_safety_dashboard.json")
RUNTIME_TEMPERATURE_SAFETY_CSV = runtime_file("temperature_safety_dashboard.csv")


def _safe_float(value) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _iso_now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _confidence_band(confidence: Optional[float]) -> str:
    value = _safe_float(confidence)
    if value is None:
        return "unknown"
    if value >= 75:
        return "high"
    if value >= 55:
        return "medium"
    return "low"


def _settlement_bucket(temp_c: Optional[float]) -> Optional[int]:
    value = _safe_float(temp_c)
    if value is None:
        return None
    return int(value + 0.5)


def _fmt_temp_compact(value: Optional[float]) -> str:
    parsed = _safe_float(value)
    if parsed is None:
        return "—"
    return f"{parsed:.1f}°C"


def _status_symbol(status: Optional[str]) -> str:
    value = str(status or "").strip()
    return {
        "market_confirmed": "✅",
        "pending_confirmation": "🔒",
        "display_only": "🟦",
        "candidate": "🔥",
        "blocked_by_source_mismatch": "⛔",
        "watch": "⚠️",
        "manual_review": "🛑",
        "safe": "✅",
    }.get(value, "📍")


def temperature_truth_outcome_label(contract: Dict[str, object]) -> str:
    ladder = str(contract.get("decision_ladder") or "")
    if ladder == "market_confirmed":
        return "Исход"
    if ladder == "confirmed":
        return "Ориентир рынка"
    if ladder == "candidate":
        return "Кандидат"
    if ladder == "blocked_by_source_mismatch":
        return "Divergence"
    return "Сценарий"


def temperature_truth_status(contract: Dict[str, object]) -> str:
    ladder = str(contract.get("decision_ladder") or "")
    alert_status = str(contract.get("alert_status") or "")
    if ladder == "blocked_by_source_mismatch":
        return "blocked_by_source_mismatch"
    if alert_status == "market_confirmed_max" or ladder == "market_confirmed":
        return "market_confirmed"
    if alert_status == "pending_settlement_confirmation" or ladder == "confirmed":
        return "pending_confirmation"
    if alert_status == "proxy_observation_only" and ladder in {"candidate", "observed"}:
        return "display_only"
    if ladder == "candidate":
        return "candidate"
    return "display_only"


def build_temperature_truth_note(
    contract: Dict[str, object],
    *,
    proxy_max_c: Optional[float] = None,
) -> Optional[Dict[str, str]]:
    mode = str(contract.get("resolution_mode") or "")
    if mode != "wu_daily_history_finalized":
        return None

    ladder = str(contract.get("decision_ladder") or "")
    alert_status = str(contract.get("alert_status") or "")
    divergence_status = str(contract.get("source_divergence_status") or "")
    proxy_max = _safe_float(proxy_max_c if proxy_max_c is not None else contract.get("proxy_max_c"))
    settlement_max = _safe_float(contract.get("settlement_source_max_c"))
    canonical_max = _safe_float(contract.get("canonical_max_c"))

    if ladder == "blocked_by_source_mismatch":
        headline = "Proxy и settlement source сейчас расходятся."
        detail = (
            f"Proxy MAX {_fmt_temp_compact(proxy_max)} против settlement source {_fmt_temp_compact(settlement_max)}."
            if proxy_max is not None or settlement_max is not None
            else ""
        )
        status_line = "Новый максимум нельзя считать подтверждённым, пока источники не сойдутся."
        compact = f"⚠️ mismatch {_fmt_temp_compact(proxy_max)} / рынок {_fmt_temp_compact(settlement_max)}"
    elif alert_status == "pending_settlement_confirmation":
        headline = (
            f"Рынок уже смотрит на {_fmt_temp_compact(settlement_max)}, но день ещё открыт."
            if settlement_max is not None
            else "Settlement source уже дал ориентир, но день ещё открыт."
        )
        if divergence_status == "settlement_above_proxy" and proxy_max is not None and settlement_max is not None:
            detail = f"Settlement source выше proxy MAX на +{settlement_max - proxy_max:.1f}°C."
        elif divergence_status == "proxy_above_settlement" and proxy_max is not None and settlement_max is not None:
            detail = f"Proxy MAX выше settlement source на +{proxy_max - settlement_max:.1f}°C."
        else:
            detail = ""
        status_line = "Это market-aligned ориентир, но не финальный резолв."
        compact = f"🧭 рынок {_fmt_temp_compact(settlement_max)} (pending)"
    elif alert_status == "proxy_observation_only":
        headline = "Settlement source ещё не подтвердил usable max."
        detail = (
            f"Пока виден только proxy MAX {_fmt_temp_compact(proxy_max)}."
            if proxy_max is not None
            else ""
        )
        status_line = "Любой новый рост пока остаётся candidate-only."
        compact = "🧭 рынок ждёт confirm"
    elif alert_status == "market_confirmed_max":
        headline = (
            f"Settlement source подтверждает {_fmt_temp_compact(canonical_max)}."
            if canonical_max is not None
            else "Settlement source уже подтверждён."
        )
        detail = ""
        status_line = "Это уже market-confirmed MAX."
        compact = f"🧭 резолв {_fmt_temp_compact(canonical_max)}"
    else:
        return None

    return {
        "headline": headline,
        "detail": detail,
        "status_line": status_line,
        "compact": compact,
        "outcome_label": temperature_truth_outcome_label(contract),
    }


def build_temperature_divergence_alert(
    contract: Dict[str, object],
    *,
    proxy_max_c: Optional[float] = None,
) -> Optional[Dict[str, str]]:
    mode = str(contract.get("resolution_mode") or "")
    if mode != "wu_daily_history_finalized":
        return None

    divergence_status = str(contract.get("source_divergence_status") or "")
    if divergence_status not in {"proxy_above_settlement", "settlement_above_proxy"}:
        return None

    proxy_max = _safe_float(proxy_max_c if proxy_max_c is not None else contract.get("proxy_max_c"))
    settlement_max = _safe_float(contract.get("settlement_source_max_c"))
    proxy_bucket = _settlement_bucket(proxy_max)
    settlement_bucket = _settlement_bucket(settlement_max)
    alert_status = str(contract.get("alert_status") or "")
    decision_ladder = str(contract.get("decision_ladder") or "")

    if divergence_status == "proxy_above_settlement":
        headline = "Proxy MAX ушёл выше settlement source."
        detail = (
            f"Proxy {_fmt_temp_compact(proxy_max)} → {proxy_bucket}°C, "
            f"settlement source {_fmt_temp_compact(settlement_max)} → {settlement_bucket}°C."
            if proxy_bucket is not None and settlement_bucket is not None
            else ""
        )
        status_line = "Это divergence: новый максимум нельзя считать рыночно подтверждённым."
        severity = "high"
    else:
        headline = "Settlement source уже выше proxy MAX."
        detail = (
            f"Settlement source {_fmt_temp_compact(settlement_max)} → {settlement_bucket}°C, "
            f"proxy {_fmt_temp_compact(proxy_max)} → {proxy_bucket}°C."
            if proxy_bucket is not None and settlement_bucket is not None
            else ""
        )
        status_line = "Это divergence watchlist: рынок уже выше нашего proxy, но день ещё не финализирован."
        severity = "medium"

    signature = (
        f"{divergence_status}|{proxy_bucket if proxy_bucket is not None else 'na'}|"
        f"{settlement_bucket if settlement_bucket is not None else 'na'}|{alert_status}|{decision_ladder}"
    )
    compact = (
        f"⚠️ divergence {proxy_bucket if proxy_bucket is not None else '—'}→"
        f"{settlement_bucket if settlement_bucket is not None else '—'}"
    )

    return {
        "divergence_status": divergence_status,
        "severity": severity,
        "signature": signature,
        "headline": headline,
        "detail": detail,
        "status_line": status_line,
        "compact": compact,
    }


def should_emit_temperature_divergence_alert(
    previous_signature: Optional[str],
    previous_status: Optional[str],
    current_alert: Optional[Dict[str, str]],
) -> bool:
    if not current_alert:
        return False
    current_signature = str(current_alert.get("signature") or "")
    current_status = str(current_alert.get("divergence_status") or "")
    if not current_signature or not current_status:
        return False
    if not previous_signature and not previous_status:
        return False
    return current_signature != str(previous_signature or "") or current_status != str(previous_status or "")


def build_temperature_truth_contract_from_parts(
    *,
    resolution_mode: Optional[str],
    proxy_max_c: Optional[float],
    settlement_source_max_c: Optional[float],
    settlement_source_source: Optional[str],
    settlement_source_status: Optional[str],
    settlement_source_finalized: bool,
    current_temp_c: Optional[float] = None,
    confidence: Optional[float] = None,
) -> Dict[str, object]:
    mode = str(resolution_mode or "unspecified")
    proxy_max = _safe_float(proxy_max_c)
    settlement_max = _safe_float(settlement_source_max_c)
    current_temp = _safe_float(current_temp_c)
    source = str(settlement_source_source or "").strip() or "unknown"
    status = str(settlement_source_status or "").strip() or "unknown"
    confidence_value = _safe_float(confidence)
    confidence_band = _confidence_band(confidence_value)
    wu_settled = mode == "wu_daily_history_finalized"
    settlement_summary_available = source == "wu_daily_history_summary" and settlement_max is not None

    divergence_c = None
    divergence_status = "not_applicable"
    watchlist = False
    if wu_settled:
        if proxy_max is not None and settlement_max is not None:
            divergence_c = round(proxy_max - settlement_max, 1)
            if abs(divergence_c) >= 0.5:
                divergence_status = "proxy_above_settlement" if divergence_c > 0 else "settlement_above_proxy"
                watchlist = True
            else:
                divergence_status = "aligned"
        elif settlement_summary_available:
            divergence_status = "settlement_only"
        elif proxy_max is not None:
            divergence_status = "proxy_only"
            watchlist = True
        else:
            divergence_status = "no_observed_max"
    elif proxy_max is not None and settlement_max is not None:
        divergence_c = round(proxy_max - settlement_max, 1)
        divergence_status = "aligned" if abs(divergence_c) < 0.5 else "direct_source_delta"
        watchlist = abs(divergence_c) >= 0.5

    if wu_settled:
        if not settlement_summary_available:
            canonical_max_c = proxy_max if proxy_max is not None else current_temp
            canonical_source = "proxy_observation"
            canonical_status = "proxy_only_open_day"
            decision_ladder = "candidate" if canonical_max_c is not None else "observed"
            alert_status = "proxy_observation_only"
            hard_max_alert_allowed = False
            reason = "settlement source for this city has not confirmed a usable max yet"
        elif divergence_status == "proxy_above_settlement":
            canonical_max_c = settlement_max
            canonical_source = "wu_daily_history_summary"
            canonical_status = "source_divergence"
            decision_ladder = "blocked_by_source_mismatch"
            alert_status = "pending_settlement_confirmation"
            hard_max_alert_allowed = False
            reason = "proxy max is above settlement-source max; treat the newer proxy value as candidate only"
        elif settlement_source_finalized:
            canonical_max_c = settlement_max
            canonical_source = "wu_daily_history_summary"
            canonical_status = "settlement_finalized"
            decision_ladder = "market_confirmed"
            alert_status = "market_confirmed_max"
            hard_max_alert_allowed = True
            reason = "settlement source is finalized and can be used as final market truth"
        else:
            canonical_max_c = settlement_max
            canonical_source = "wu_daily_history_summary"
            canonical_status = status or "open_day_settlement_source"
            decision_ladder = "confirmed"
            alert_status = "pending_settlement_confirmation"
            hard_max_alert_allowed = False
            reason = "settlement source already shows the current open-day max, but the day is not finalized yet"
    else:
        canonical_max_c = settlement_max if settlement_max is not None else (proxy_max if proxy_max is not None else current_temp)
        canonical_source = source or ("observed_day_max" if proxy_max is not None else "current_temp")
        if canonical_max_c is None:
            canonical_status = "no_canonical_max"
            decision_ladder = "observed"
            alert_status = "proxy_observation_only"
            hard_max_alert_allowed = False
            reason = "no usable observed maximum is available yet"
        elif canonical_source in {"observed_day_max", "current_temp_fallback"} and proxy_max is not None:
            canonical_status = "direct_observation"
            decision_ladder = "market_confirmed"
            alert_status = "market_confirmed_max"
            hard_max_alert_allowed = True
            reason = "direct observation is the market truth for this city"
        else:
            canonical_status = status or "direct_observation"
            decision_ladder = "confirmed"
            alert_status = "market_confirmed_max"
            hard_max_alert_allowed = True
            reason = "observed source is already the market truth for this city"

    if divergence_status == "proxy_above_settlement":
        source_alignment_observation = "settlement_source_trailing_live_station"
        paper_comparison_lanes = [
            "winner_hold_from_settlement_source",
            "source_lag_short_trade_from_real_book",
        ]
    elif divergence_status == "settlement_above_proxy":
        source_alignment_observation = "live_station_trailing_settlement_source"
        paper_comparison_lanes = [
            "winner_hold_from_settlement_source",
            "source_alignment_watch",
        ]
    elif divergence_status == "aligned":
        source_alignment_observation = "sources_aligned"
        paper_comparison_lanes = ["winner_hold_from_settlement_source"]
    else:
        source_alignment_observation = "source_alignment_unknown"
        paper_comparison_lanes = ["winner_hold_from_settlement_source"]

    return {
        "resolution_mode": mode,
        "truth_status": temperature_truth_status(
            {
                "decision_ladder": decision_ladder,
                "alert_status": alert_status,
            }
        ),
        "proxy_max_c": proxy_max,
        "settlement_source_max_c": settlement_max,
        "settlement_source_bucket": _settlement_bucket(settlement_max),
        "settlement_source_source": source,
        "settlement_source_status": status,
        "settlement_source_finalized": bool(settlement_source_finalized),
        "canonical_max_c": canonical_max_c,
        "canonical_bucket": _settlement_bucket(canonical_max_c),
        "canonical_source": canonical_source,
        "canonical_status": canonical_status,
        "decision_ladder": decision_ladder,
        "alert_status": alert_status,
        "hard_max_alert_allowed": bool(hard_max_alert_allowed),
        "source_divergence_c": divergence_c,
        "source_divergence_status": divergence_status,
        "watchlist": bool(watchlist),
        # Observation-only management context. It never creates, blocks,
        # closes, or resizes a position.
        "source_alignment_observation": source_alignment_observation,
        "paper_comparison_lanes": paper_comparison_lanes,
        "source_lag_decision_influence": False,
        "physical_pass_is_final_settlement": bool(
            settlement_source_finalized
        ),
        "confidence": confidence_value,
        "confidence_band": confidence_band,
        "reason": reason,
    }


def build_temperature_truth_contract(
    cfg: Dict,
    station_state: Dict,
    *,
    resolution_guard: Optional[Dict] = None,
    market_reference: Optional[Dict] = None,
    current_temp: Optional[float] = None,
) -> Dict[str, object]:
    resolution_guard = resolution_guard or {}
    market_reference = market_reference or build_market_reference_point(
        station_state,
        resolution_mode=resolution_guard.get("resolution_mode") or resolve_resolution_mode(cfg),
    )
    return build_temperature_truth_contract_from_parts(
        resolution_mode=resolution_guard.get("resolution_mode") or resolve_resolution_mode(cfg),
        proxy_max_c=station_state.get("day_max"),
        settlement_source_max_c=market_reference.get("market_reference_max_c"),
        settlement_source_source=market_reference.get("market_reference_source"),
        settlement_source_status=market_reference.get("market_reference_status"),
        settlement_source_finalized=bool(market_reference.get("market_reference_finalized")),
        current_temp_c=current_temp,
        confidence=station_state.get("confidence"),
    )


def _truth_row_from_city_entry(city_row: Dict[str, object]) -> Dict[str, object]:
    contract = build_temperature_truth_contract_from_parts(
        resolution_mode=city_row.get("resolution_mode"),
        proxy_max_c=city_row.get("day_max"),
        settlement_source_max_c=city_row.get("market_reference_max_c"),
        settlement_source_source=city_row.get("market_reference_source"),
        settlement_source_status=city_row.get("market_reference_status"),
        settlement_source_finalized=bool(city_row.get("market_reference_finalized")),
        current_temp_c=city_row.get("current_temp"),
        confidence=city_row.get("confidence"),
    )
    return {
        "icao": city_row.get("icao"),
        "city": city_row.get("name"),
        "resolution_mode": contract.get("resolution_mode"),
        "truth_status": contract.get("truth_status"),
        "current_temp_c": _safe_float(city_row.get("current_temp")),
        "proxy_max_c": contract.get("proxy_max_c"),
        "market_reference_max_c": contract.get("settlement_source_max_c"),
        "settlement_source_max_c": contract.get("settlement_source_max_c"),
        "settlement_source_bucket": contract.get("settlement_source_bucket"),
        "settlement_source_source": contract.get("settlement_source_source"),
        "settlement_source_status": contract.get("settlement_source_status"),
        "settlement_source_finalized": contract.get("settlement_source_finalized"),
        "canonical_max_c": contract.get("canonical_max_c"),
        "canonical_bucket": contract.get("canonical_bucket"),
        "canonical_source": contract.get("canonical_source"),
        "canonical_status": contract.get("canonical_status"),
        "decision_ladder": contract.get("decision_ladder"),
        "alert_status": contract.get("alert_status"),
        "hard_max_alert_allowed": contract.get("hard_max_alert_allowed"),
        "source_divergence_c": contract.get("source_divergence_c"),
        "source_divergence_status": contract.get("source_divergence_status"),
        "watchlist": contract.get("watchlist"),
        "confidence": contract.get("confidence"),
        "confidence_band": contract.get("confidence_band"),
        "reason": contract.get("reason"),
    }


def build_temperature_truth_rows(trade_feed_payload: Dict[str, object]) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    for city_row in list(trade_feed_payload.get("cities") or []):
        rows.append(_truth_row_from_city_entry(city_row))
    rows.sort(key=lambda row: (not bool(row.get("watchlist")), str(row.get("icao") or "")))
    return rows


def write_runtime_settlement_alignment_outputs(trade_feed_payload: Dict[str, object]) -> List[Dict[str, object]]:
    rows = build_temperature_truth_rows(trade_feed_payload)
    payload = {
        "generated_at_utc": _iso_now_utc(),
        "city_count": len(rows),
        "watchlist_count": sum(1 for row in rows if row.get("watchlist")),
        "cities": rows,
    }
    RUNTIME_SETTLEMENT_ALIGNMENT_JSON.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with RUNTIME_SETTLEMENT_ALIGNMENT_CSV.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "icao",
                "city",
                "resolution_mode",
                "truth_status",
                "current_temp_c",
                "proxy_max_c",
                "market_reference_max_c",
                "settlement_source_max_c",
                "settlement_source_bucket",
                "settlement_source_source",
                "settlement_source_status",
                "settlement_source_finalized",
                "canonical_max_c",
                "canonical_bucket",
                "canonical_source",
                "canonical_status",
                "decision_ladder",
                "alert_status",
                "hard_max_alert_allowed",
                "source_divergence_c",
                "source_divergence_status",
                "watchlist",
                "confidence",
                "confidence_band",
                "reason",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)
    return rows


def _temperature_safety_status(row: Dict[str, object]) -> Dict[str, str]:
    ladder = str(row.get("decision_ladder") or "")
    alert_status = str(row.get("alert_status") or "")
    divergence_status = str(row.get("source_divergence_status") or "")
    watchlist = bool(row.get("watchlist"))

    if ladder == "blocked_by_source_mismatch":
        return {
            "safety_status": "blocked",
            "operator_action": "Не считать это final max; ждать схождения proxy и settlement source.",
            "reason_short": "proxy и settlement source расходятся",
        }
    if watchlist or divergence_status in {"proxy_above_settlement", "settlement_above_proxy"}:
        return {
            "safety_status": "watch",
            "operator_action": "Смотреть settlement source и не опираться на proxy как на финал.",
            "reason_short": "есть divergence watchlist",
        }
    if alert_status == "pending_settlement_confirmation" or ladder == "confirmed":
        return {
            "safety_status": "watch",
            "operator_action": "Settlement source уже дал ориентир, но день ещё открыт.",
            "reason_short": "нужна settlement confirmation",
        }
    if alert_status == "proxy_observation_only" or ladder == "candidate":
        return {
            "safety_status": "manual_review",
            "operator_action": "Использовать только как candidate/display и проверять вручную.",
            "reason_short": "есть только proxy/candidate path",
        }
    if ladder == "market_confirmed":
        return {
            "safety_status": "safe",
            "operator_action": "Можно опираться на canonical truth path.",
            "reason_short": "market truth подтверждён",
        }
    return {
        "safety_status": "manual_review",
        "operator_action": "Нужна ручная проверка перед любым market-sensitive выводом.",
        "reason_short": "статус температуры не до конца определён",
    }


def _card_narrative_state(row: Dict[str, object]) -> str:
    truth_status = str(row.get("truth_status") or "")
    safety_status = str(row.get("safety_status") or "")
    if truth_status == "blocked_by_source_mismatch":
        return "blocked_mismatch"
    if truth_status == "market_confirmed":
        return "market_confirmed_clean"
    if truth_status == "pending_confirmation":
        return "cautious_pending_confirmation"
    if safety_status == "manual_review":
        return "proxy_only_caution"
    if safety_status == "watch":
        return "watch_settlement_alignment"
    return "display_only_caution"


def build_temperature_safety_rows(rows: List[Dict[str, object]]) -> List[Dict[str, object]]:
    safety_rows: List[Dict[str, object]] = []
    for row in rows:
        safety = _temperature_safety_status(row)
        truth_status = str(row.get("truth_status") or "")
        safety_rows.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "status": truth_status,
                "truth_status": truth_status,
                "safety_status": safety["safety_status"],
                "current_temp_c": row.get("current_temp_c"),
                "proxy_max_c": row.get("proxy_max_c"),
                "market_reference_max_c": row.get("market_reference_max_c"),
                "settlement_source_max_c": row.get("settlement_source_max_c"),
                "confidence": row.get("confidence"),
                "confidence_band": row.get("confidence_band"),
                "decision": row.get("decision_ladder"),
                "risk_note": safety["reason_short"],
                "card_narrative_state": "",
                "action_taken": safety["operator_action"],
                "operator_action": safety["operator_action"],
                "reason_short": safety["reason_short"],
                "resolution_mode": row.get("resolution_mode"),
                "source_divergence_c": row.get("source_divergence_c"),
                "source_divergence_status": row.get("source_divergence_status"),
                "decision_ladder": row.get("decision_ladder"),
                "alert_status": row.get("alert_status"),
                "watchlist": row.get("watchlist"),
                "reason": row.get("reason"),
            }
        )
        safety_rows[-1]["card_narrative_state"] = _card_narrative_state(safety_rows[-1])
    order = {"blocked": 0, "watch": 1, "manual_review": 2, "safe": 3}
    safety_rows.sort(key=lambda row: (order.get(str(row.get("safety_status")), 9), str(row.get("icao") or "")))
    return safety_rows


def write_runtime_temperature_safety_outputs(trade_feed_payload: Dict[str, object]) -> List[Dict[str, object]]:
    truth_rows = build_temperature_truth_rows(trade_feed_payload)
    rows = build_temperature_safety_rows(truth_rows)
    counts: Dict[str, int] = {}
    for row in rows:
        key = str(row.get("safety_status") or "unknown")
        counts[key] = counts.get(key, 0) + 1
    payload = {
        "generated_at_utc": _iso_now_utc(),
        "city_count": len(rows),
        "counts": counts,
        "cities": rows,
    }
    RUNTIME_TEMPERATURE_SAFETY_JSON.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with RUNTIME_TEMPERATURE_SAFETY_CSV.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "icao",
                "city",
                "status",
                "truth_status",
                "safety_status",
                "current_temp_c",
                "proxy_max_c",
                "market_reference_max_c",
                "settlement_source_max_c",
                "confidence",
                "decision",
                "risk_note",
                "card_narrative_state",
                "action_taken",
                "operator_action",
                "reason_short",
                "resolution_mode",
                "source_divergence_c",
                "source_divergence_status",
                "decision_ladder",
                "alert_status",
                "confidence_band",
                "watchlist",
                "reason",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)
    return rows


def render_temperature_truth_contract_report(rows: List[Dict[str, object]]) -> str:
    wu_rows = [row for row in rows if row.get("resolution_mode") == "wu_daily_history_finalized"]
    watch_rows = [row for row in rows if row.get("watchlist")]
    direct_rows = [row for row in rows if row.get("resolution_mode") != "wu_daily_history_finalized"]
    lines = [
        "# Temperature Truth Contract",
        "",
        "Canonical priority:",
        "- `settlement-source max` is the source of truth for market-sensitive logic.",
        "- `proxy max` is display/support only when a separate settlement source exists.",
        "- Divergence between proxy and settlement source must be surfaced explicitly, not silently treated as a hard max update.",
        "",
        f"- Cities in scope: **{len(rows)}**",
        f"- WU-settled cities: **{len(wu_rows)}**",
        f"- Direct-observation cities: **{len(direct_rows)}**",
        f"- Watchlist divergences: **{len(watch_rows)}**",
        "",
        "## Watchlist",
    ]
    if watch_rows:
        for row in watch_rows:
            lines.append(
                f"- `{row['icao']}` {row['city']}: proxy `{row['proxy_max_c']}` vs settlement "
                f"`{row['settlement_source_max_c']}` ({row['source_divergence_status']}, ladder `{row['decision_ladder']}`)."
            )
    else:
        lines.append("- No material proxy/settlement divergence on the current snapshot.")
    lines.extend(
        [
            "",
            "## Contract fields",
            "- `canonical_max_c`: max that market-facing logic must treat as current truth.",
            "- `decision_ladder`: `observed / candidate / confirmed / market_confirmed / blocked_by_source_mismatch`.",
            "- `alert_status`: `market_confirmed_max / proxy_observation_only / pending_settlement_confirmation`.",
            "- `source_divergence_status`: alignment state between proxy max and settlement source.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_settlement_alignment_report(rows: List[Dict[str, object]]) -> str:
    watch_rows = [row for row in rows if row.get("watchlist")]
    safe_rows = [row for row in rows if not row.get("watchlist") and row.get("decision_ladder") in {"confirmed", "market_confirmed"}]
    pending_rows = [row for row in rows if str(row.get("alert_status")) == "pending_settlement_confirmation"]
    lines = [
        "# Settlement Alignment Report",
        "",
        f"- Safe aligned cities: **{len(safe_rows)}**",
        f"- Pending settlement confirmation: **{len(pending_rows)}**",
        f"- Watchlist cities: **{len(watch_rows)}**",
        "",
        "## Current watchlist",
    ]
    if watch_rows:
        for row in watch_rows:
            lines.append(
                f"- {_status_symbol('watch')} `{row['icao']}` {row['city']}: delta `{row['source_divergence_c']}`C, "
                f"status `{row['source_divergence_status']}`, alert `{row['alert_status']}`."
            )
    else:
        lines.append("- No cities currently exceed the divergence threshold.")
    lines.extend(
        [
            "",
            "## City matrix",
        ]
    )
    for row in rows:
        lines.append(
            f"- {_status_symbol(row.get('truth_status'))} `{row['icao']}` {row['city']}: proxy `{_fmt_temp_compact(row.get('proxy_max_c'))}`, "
            f"settlement `{_fmt_temp_compact(row.get('settlement_source_max_c'))}`, "
            f"delta `{row.get('source_divergence_c')}`, ladder `{row.get('decision_ladder')}`, "
            f"alert `{row.get('alert_status')}`, conf `{row.get('confidence_band')}`."
        )
    return "\n".join(lines) + "\n"


def render_hard_max_alert_alignment_report(rows: List[Dict[str, object]]) -> str:
    blocked_rows = [row for row in rows if not row.get("hard_max_alert_allowed")]
    confirmed_rows = [row for row in rows if row.get("hard_max_alert_allowed")]
    lines = [
        "# Hard Max Alert Alignment",
        "",
        "- `market_confirmed_max` means hard max alerts may be treated as canonical.",
        "- `pending_settlement_confirmation` means proxy/source movement is visible, but hard confirm alerts stay blocked.",
        "- `proxy_observation_only` means the city still has only display/support evidence, not market truth.",
        "",
        f"- Hard-max eligible now: **{len(confirmed_rows)}**",
        f"- Hard-max blocked now: **{len(blocked_rows)}**",
        "",
        "## Blocked cases",
    ]
    if blocked_rows:
        for row in blocked_rows:
            lines.append(
                f"- `{row['icao']}` {row['city']}: alert `{row['alert_status']}` because {row['reason']}."
            )
    else:
        lines.append("- No blocked cases on the current snapshot.")
    return "\n".join(lines) + "\n"


def render_temperature_decision_ladder_report(rows: List[Dict[str, object]]) -> str:
    counts: Dict[str, int] = {}
    for row in rows:
        key = str(row.get("decision_ladder") or "unknown")
        counts[key] = counts.get(key, 0) + 1
    lines = [
        "# Temperature Decision Ladder",
        "",
        "Ladder semantics:",
        "- `observed`: only raw observation/current temp exists; no usable max yet.",
        "- `candidate`: proxy max exists but settlement source has not confirmed it.",
        "- `confirmed`: settlement source already shows the current max, but the day is still open.",
        "- `market_confirmed`: final market-truth source is confirmed and can drive hard max logic.",
        "- `blocked_by_source_mismatch`: proxy says one thing, settlement source another; do not treat proxy as final.",
        "",
        "## Current distribution",
    ]
    for key in sorted(counts):
        lines.append(f"- `{key}`: **{counts[key]}**")
    return "\n".join(lines) + "\n"


def build_temperature_regression_rows(rows: List[Dict[str, object]]) -> List[Dict[str, object]]:
    audit_rows: List[Dict[str, object]] = []
    for row in rows:
        resolution_mode = str(row.get("resolution_mode") or "")
        ladder = str(row.get("decision_ladder") or "")
        divergence_status = str(row.get("source_divergence_status") or "")
        alert_status = str(row.get("alert_status") or "")
        settlement_status = str(row.get("settlement_source_status") or "")
        watchlist = bool(row.get("watchlist"))
        if resolution_mode == "wu_daily_history_finalized":
            if ladder == "blocked_by_source_mismatch":
                classification = "broken"
            elif watchlist or divergence_status in {"proxy_above_settlement", "settlement_above_proxy"}:
                classification = "watch"
            elif settlement_status in {"row_missing", "fetch_failed", "unknown"}:
                classification = "needs manual review"
            elif alert_status == "proxy_observation_only":
                classification = "needs manual review"
            elif ladder in {"confirmed", "market_confirmed"}:
                classification = "safe"
            else:
                classification = "needs manual review"
        else:
            classification = "safe"
        audit_rows.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "classification": classification,
                "resolution_mode": resolution_mode,
                "proxy_max_c": row.get("proxy_max_c"),
                "settlement_source_max_c": row.get("settlement_source_max_c"),
                "decision_ladder": ladder,
                "source_divergence_status": divergence_status,
                "reason": row.get("reason"),
            }
        )
    return audit_rows


def render_temperature_regression_audit_report(audit_rows: List[Dict[str, object]]) -> str:
    counts: Dict[str, int] = {}
    for row in audit_rows:
        key = str(row.get("classification") or "unknown")
        counts[key] = counts.get(key, 0) + 1
    lines = [
        "# Temperature Regression Audit",
        "",
        "Current classification:",
    ]
    for key in sorted(counts):
        lines.append(f"- `{key}`: **{counts[key]}**")
    lines.append("")
    lines.append("## Non-safe cities")
    non_safe = [row for row in audit_rows if row.get("classification") != "safe"]
    if non_safe:
        for row in non_safe:
            lines.append(
                f"- `{row['icao']}` {row['city']}: `{row['classification']}` because {row['reason']}."
            )
    else:
        lines.append("- No non-safe cities on the current snapshot.")
    return "\n".join(lines) + "\n"


def render_temperature_safety_dashboard(rows: List[Dict[str, object]]) -> str:
    counts: Dict[str, int] = {}
    for row in rows:
        key = str(row.get("safety_status") or "unknown")
        counts[key] = counts.get(key, 0) + 1

    lines = [
        "# Temperature Safety Dashboard",
        "",
        "Operator statuses:",
        f"- `blocked`: **{counts.get('blocked', 0)}**",
        f"- `watch`: **{counts.get('watch', 0)}**",
        f"- `manual_review`: **{counts.get('manual_review', 0)}**",
        f"- `safe`: **{counts.get('safe', 0)}**",
        "",
        "## Cities requiring attention",
    ]
    risky_rows = [row for row in rows if row.get("safety_status") != "safe"]
    if risky_rows:
        for row in risky_rows:
            lines.append(
                f"- {_status_symbol(row.get('truth_status'))} `{row['icao']}` {row['city']}: status `{row['truth_status']}`, safety `{row['safety_status']}` — {row['reason_short']}. "
                f"Proxy `{_fmt_temp_compact(row.get('proxy_max_c'))}`, market ref `{_fmt_temp_compact(row.get('market_reference_max_c'))}`, "
                f"settlement `{_fmt_temp_compact(row.get('settlement_source_max_c'))}`, decision `{row.get('decision')}`, "
                f"narrative `{row.get('card_narrative_state')}`."
            )
    else:
        lines.append("- No risky cities on the current snapshot.")

    lines.extend(
        [
            "",
            "## Safe cities",
        ]
    )
    safe_rows = [row for row in rows if row.get("safety_status") == "safe"]
    if safe_rows:
        for row in safe_rows:
            lines.append(
                f"- {_status_symbol(row.get('truth_status'))} `{row['icao']}` {row['city']}: canonical truth path is stable "
                f"(`{row.get('truth_status')}`, `{row.get('decision_ladder')}`)."
            )
    else:
        lines.append("- No fully safe cities on the current snapshot.")
    lines.extend(
        [
            "",
            "## Per-city matrix",
        ]
    )
    for row in rows:
        lines.append(
            f"- {_status_symbol(row.get('truth_status'))} `{row['icao']}` {row['city']}: "
            f"proxy `{_fmt_temp_compact(row.get('proxy_max_c'))}`, "
            f"market ref `{_fmt_temp_compact(row.get('market_reference_max_c'))}`, "
            f"settlement `{_fmt_temp_compact(row.get('settlement_source_max_c'))}`, "
            f"status `{row.get('truth_status')}`, safety `{row.get('safety_status')}`, "
            f"conf `{row.get('confidence_band')}`, decision `{row.get('decision')}`, "
            f"risk `{row.get('risk_note')}`, action `{row.get('action_taken')}`."
        )
    return "\n".join(lines) + "\n"


def render_nightly_temperature_quality_report(rows: List[Dict[str, object]], audit_rows: List[Dict[str, object]]) -> str:
    watch_rows = [row for row in rows if row.get("watchlist")]
    safe_rows = [row for row in audit_rows if row.get("classification") == "safe"]
    risky_rows = [row for row in audit_rows if row.get("classification") != "safe"]
    lines = [
        "# Nightly Temperature Quality Report",
        "",
        "## What is already safe",
    ]
    if safe_rows:
        lines.extend(f"- {_status_symbol('market_confirmed')} `{row['icao']}` {row['city']}" for row in safe_rows[:10])
    else:
        lines.append("- No fully safe cities yet on this snapshot.")
    lines.extend(
        [
            "",
            "## What is still risky",
        ]
    )
    if risky_rows:
        for row in risky_rows:
            lines.append(
                f"- {_status_symbol('manual_review' if row['classification'] == 'needs manual review' else row['classification'])} "
                f"`{row['icao']}` {row['city']}: {row['classification']} ({row['reason']})."
            )
    else:
        lines.append("- No risky cities on this snapshot.")
    lines.extend(
        [
            "",
            "## What to fix next",
        ]
    )
    if watch_rows:
        for row in watch_rows:
            lines.append(
                f"- `{row['icao']}` {row['city']}: keep proxy/display separate from settlement source "
                f"until `{row['source_divergence_status']}` clears."
            )
    else:
        lines.append("- Keep monitoring settlement alignment and hard max status for new drifts.")
    return "\n".join(lines) + "\n"


def render_temperature_role_split_report() -> str:
    lines = [
        "# Temperature Role Split",
        "",
        "Canonical roles:",
        "- `Truth Keeper`: `project_temperature_truth.py` keeps canonical temperature state, ladder, divergence and alert status.",
        "- `Market Resolver`: `project_wu_history_confirm.py` and `project_resolution_guard.py` resolve settlement-source state and open-day/finalized semantics.",
        "- `Forecast Observer`: `polymeteo_unified.py` builds weather snapshots, forecast context and proxy observation state.",
        "- `Alert Governor`: `polymeteo_unified.py` + `project_resolution_guard.py` decide whether a temperature update may be spoken as hard confirmation.",
        "- `Card Narrator`: `telegram_weather_card.py` turns snapshot + truth state into user-facing wording.",
        "- `Audit Sentinel`: `project_temperature_truth.py` nightly/runtime reports surface divergence, blocked confirmations and regression status.",
        "",
        "Contract rule:",
        "- settlement-source max may drive market-facing truth;",
        "- proxy max may drive display/support only unless settlement-source agrees or the city resolves directly on observation.",
    ]
    return "\n".join(lines) + "\n"
