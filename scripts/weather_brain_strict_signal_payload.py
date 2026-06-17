"""Pure payload helpers for the strict paper signal board."""

from __future__ import annotations

from typing import Any, Callable, Mapping

from scripts.weather_brain_strict_signal_context import local_hour, source_diagnostic_class
from scripts.weather_brain_strict_signal_io import signal_signature
from scripts.weather_brain_strict_price_context import (
    preflip_candidate_market,
    preflip_strategy_alignment_market,
    price_context_diagnostic_class,
    price_diagnostic_class,
    price_relevance_class,
    price_required_for_strict_watch,
)
from scripts.weather_brain_strict_review_backlog import strict_review_backlog_detail
from scripts.weather_brain_strict_repair_classes import (
    effective_flow_blocker_class,
    price_context_repair_class,
    source_repair_class,
    underlying_repair_class,
)
from scripts.weather_brain_strict_flow_repair_worklist import timing_masked_watch_repair_detail
from scripts.weather_brain_strict_signal_candidate_helpers import (
    bucket_delta,
    effective_flow_blocker_subclass,
    effective_next_action,
    timing_masked_post_window_blockers,
)


def normalized_telegram_blockers(
    blockers: list[str],
    *,
    source_runtime_resolution_class: str | None,
    source_hard_repair_required: bool = False,
) -> list[str]:
    normalized: list[str] = []
    for raw in blockers:
        blocker = str(raw).strip()
        if not blocker:
            continue
        if (
            not source_hard_repair_required
            and source_runtime_resolution_class == "source_preference_review_ready"
            and blocker in {
                "source_context_replay",
                "source_repair_required",
            }
        ):
            blocker = "source_preference_review_ready"
        if blocker in normalized:
            continue
        normalized.append(blocker)
    return normalized


def fallback_same_day_telegram_blocker(
    *,
    same_day_blockers: list[Mapping[str, Any]],
    preflip: Mapping[str, Any] | None,
    row: Mapping[str, Any],
) -> Mapping[str, Any]:
    if len(same_day_blockers) != 1:
        return {}
    only = same_day_blockers[0]
    if not isinstance(only, Mapping):
        return {}
    if not any(str(item.get("strategy") or "").strip() for item in same_day_blockers if isinstance(item, Mapping)):
        return only
    if not isinstance(preflip, Mapping):
        return {}
    candidate_bucket_source = str(preflip.get("candidate_bucket_source") or "").strip()
    candidate_next_bucket = preflip.get("candidate_next_bucket")
    primary_bucket = preflip.get("primary_bucket")
    row_strategy_bucket = row.get("strategy_bucket")
    weather_brain_gate = str(row.get("weather_brain_gate") or "").strip()
    signal_state = preflip.get("signal_state")
    signal_status = str(signal_state.get("status") or "").strip() if isinstance(signal_state, Mapping) else ""
    if candidate_bucket_source != "missing_candidate" and candidate_next_bucket not in (None, ""):
        return {}
    bucket_aligned = (
        primary_bucket not in (None, "")
        and row_strategy_bucket not in (None, "")
        and str(primary_bucket) == str(row_strategy_bucket)
    )
    strategy_without_bucket = weather_brain_gate == "strategy_without_bucket" or row_strategy_bucket in (None, "")
    if not bucket_aligned and not strategy_without_bucket:
        return {}
    if signal_status != "cancelled":
        return {}
    return only


def signal_blockers(
    row: Mapping[str, Any],
    *,
    generated_at_utc: str,
    source_by_icao: Mapping[str, Mapping[str, Any]],
    decision_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
    source_reliability_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
    strict_permission: str,
    pending_outcome: str,
    money_lane_strategies: set[str],
    allowed_gates: set[str],
    current_strict_ready_brain_verdicts: set[str],
    max_tg_watch_local_hour: float,
) -> list[str]:
    blockers: list[str] = []
    if str(row.get("paper_permission") or "") != strict_permission:
        blockers.append("not_strict_paper")
    if str(row.get("paper_outcome") or "") != pending_outcome:
        blockers.append("not_open_signal")
    if str(row.get("diagnostic_blocker_class") or "") != "passed":
        blockers.append("diagnostic_not_passed")
    if str(row.get("strategy") or "") not in money_lane_strategies:
        blockers.append("not_money_lane_strategy")
    if str(row.get("weather_brain_gate") or "") not in allowed_gates:
        blockers.append("gate_not_allowed_for_strict_signal")
    source_class = source_diagnostic_class(
        row,
        source_by_icao,
        decision_by_icao,
        source_reliability_by_icao,
    )
    if price_required_for_strict_watch(row) and source_class not in {"clean_source", "source_check_unavailable"}:
        blockers.append(f"source_not_clean_for_strict_signal:{source_class}")
    if price_required_for_strict_watch(row) and price_diagnostic_class(row) != "ok":
        blockers.append("price_defaulted_or_missing")
    timing = str(row.get("paper_timing_label") or "")
    if price_required_for_strict_watch(row) and timing != "entry_window":
        blockers.append(f"timing_not_entry_window:{timing or 'unknown'}")
    if price_required_for_strict_watch(row) and decision_by_icao:
        current = decision_by_icao.get(str(row.get("icao") or "").strip().upper())
        if isinstance(current, Mapping):
            current_verdict = str(current.get("brain_verdict") or "")
            current_source = str(current.get("source_trust") or "")
            if current_verdict and current_verdict not in current_strict_ready_brain_verdicts:
                blockers.append(f"current_decision_not_strict_ready:{current_verdict}")
            if current_source == "source_repair_required":
                blockers.append("current_decision_source_repair_required")
    if timing in {"late_hold", "too_late_entry"}:
        blockers.append(f"late_timing:{timing}")
    hour = local_hour(row, generated_at_utc)
    if hour is not None and hour > max_tg_watch_local_hour:
        blockers.append("late_local_time_for_tg_watch")
    if str(row.get("operational_policy_reason") or "").strip():
        blockers.append("policy_override")
    if (
        row.get("live_flags_changed") is True
        or row.get("risk_limits_changed") is True
        or row.get("real_orders_sent") not in (None, 0)
    ):
        blockers.append("safety_flag_changed")
    return blockers


def candidate_row(
    row: Mapping[str, Any],
    blockers: list[str],
    *,
    generated_at_utc: str,
    source_by_icao: Mapping[str, Mapping[str, Any]],
    preflip_by_icao_date: Mapping[tuple[str, str], Mapping[str, Any]],
    city_timing_by_icao: Mapping[str, Mapping[str, Any]],
    telegram_blocker_by_icao_date_strategy: Mapping[tuple[str, str, str], Mapping[str, Any]],
    telegram_blockers_by_icao_date: Mapping[tuple[str, str], list[Mapping[str, Any]]],
    decision_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
    source_reliability_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
    max_tg_watch_local_hour: float,
    timing_allowed_failure_detail_fn: Callable[[Mapping[str, Any]], dict[str, Any]],
    timing_allowed_core_repair_detail_fn: Callable[[Mapping[str, Any]], dict[str, Any]],
) -> dict[str, Any]:
    candidate = not blockers
    hour = local_hour(row, generated_at_utc)
    entry_price_raw = row.get("entry_price_raw")
    entry_price_effective = entry_price_raw if entry_price_raw is not None else row.get("entry_price")
    icao = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or "").strip()
    strategy = str(row.get("strategy") or "").strip()
    preflip = preflip_by_icao_date.get((icao, local_date), {})
    city_timing = city_timing_by_icao.get(icao, {})
    telegram_blocker = telegram_blocker_by_icao_date_strategy.get((icao, local_date, strategy), {})
    if not telegram_blocker:
        same_day_blockers = telegram_blockers_by_icao_date.get((icao, local_date), [])
        telegram_blocker = fallback_same_day_telegram_blocker(
            same_day_blockers=same_day_blockers,
            preflip=preflip if isinstance(preflip, Mapping) else None,
            row=row,
        )
    preflip_candidate_bucket = preflip.get("candidate_next_bucket") if isinstance(preflip, Mapping) else None
    preflip_primary_bucket = preflip.get("primary_bucket") if isinstance(preflip, Mapping) else None
    strategy_alignment_bucket = preflip.get("strategy_alignment_bucket") if isinstance(preflip, Mapping) else None
    row_strategy_bucket = row.get("strategy_bucket")
    alignment_matches_row = (
        strategy_alignment_bucket not in (None, "")
        and row_strategy_bucket not in (None, "")
        and str(strategy_alignment_bucket) == str(row_strategy_bucket)
    )
    preflip_market = (
        preflip_strategy_alignment_market(preflip)
        if isinstance(preflip, Mapping) and alignment_matches_row
        else (preflip_candidate_market(preflip) if isinstance(preflip, Mapping) else {})
    )
    price_context_class = price_context_diagnostic_class(row, preflip_by_icao_date)
    candidate_market = preflip_candidate_market(preflip) if isinstance(preflip, Mapping) else {}
    strategy_market = preflip_strategy_alignment_market(preflip) if isinstance(preflip, Mapping) else {}
    candidate_yes = candidate_market.get("candidate_market_yes_price")
    candidate_no = candidate_market.get("candidate_market_no_price")
    strategy_yes = strategy_market.get("candidate_market_yes_price")
    strategy_no = strategy_market.get("candidate_market_no_price")
    candidate_quote_available = candidate_yes not in (None, "", "—", "n/a") or candidate_no not in (
        None,
        "",
        "—",
        "n/a",
    )
    strategy_quote_missing = (
        price_context_class == "strategy_above_candidate_quote_missing"
        and strategy_market.get("market_compare_status")
        in {
            "",
            None,
            "no_candidate_bucket",
            "candidate_not_quoted",
            "candidate_quote_missing_price",
            "market_not_pricing_candidate_yet",
        }
    )
    quote_gap_type = (
        "strategy_bucket_quote_missing_candidate_bucket_quoted"
        if strategy_quote_missing and candidate_quote_available
        else (
            "strategy_bucket_quote_missing"
            if price_context_class == "strategy_above_candidate_quote_missing"
            else None
        )
    )
    current_decision = (decision_by_icao or {}).get(icao, {})
    source_reliability = (source_reliability_by_icao or {}).get(icao, {})
    source_runtime_resolution_class = (
        source_reliability.get("resolution_class") if isinstance(source_reliability, Mapping) else None
    )
    source_hard_repair_required = (
        bool(source_reliability.get("source_hard_repair_required"))
        if isinstance(source_reliability, Mapping)
        else False
    )
    raw_telegram_blockers = (
        [
            str(item.get("blocker"))
            for item in (telegram_blocker.get("blockers") or [])
            if isinstance(item, Mapping) and str(item.get("blocker") or "").strip()
        ]
        if isinstance(telegram_blocker, Mapping)
        else []
    )
    telegram_blockers = normalized_telegram_blockers(
        raw_telegram_blockers,
        source_runtime_resolution_class=(
            str(source_runtime_resolution_class) if source_runtime_resolution_class is not None else None
        ),
        source_hard_repair_required=source_hard_repair_required,
    )
    current_brain_verdict = current_decision.get("brain_verdict") if isinstance(current_decision, Mapping) else None
    current_source_trust = current_decision.get("source_trust") if isinstance(current_decision, Mapping) else None
    decision_snapshot_mismatch = bool(current_brain_verdict and current_brain_verdict != row.get("brain_verdict"))
    backlog = strict_review_backlog_detail(row, blockers)
    city_timing_status = city_timing.get("timing_status") if isinstance(city_timing, Mapping) else None
    city_timing_recommended_action = city_timing.get("recommended_action") if isinstance(city_timing, Mapping) else None
    city_timing_tg_allowed = city_timing.get("tg_timing_allowed") if isinstance(city_timing, Mapping) else None
    candidate_payload = {
        "strict_paper_signal_candidate": candidate,
        "telegram_policy": "operator_watch_only",
        "telegram_auto_send_allowed_by_this_board": False,
        "signal_signature": signal_signature(row),
        "blockers": blockers,
        "icao": icao,
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "strategy_decision": row.get("strategy_decision"),
        "strategy_decision_reason": row.get("strategy_decision_reason"),
        "strategy_score": row.get("strategy_score"),
        "strategy_blockers": row.get("strategy_blockers") or [],
        "side": row.get("side"),
        "strategy_bucket": row.get("strategy_bucket"),
        "entry_price": entry_price_effective,
        "entry_price_effective": entry_price_effective,
        "entry_price_raw": entry_price_raw,
        "entry_price_defaulted": row.get("entry_price_defaulted"),
        "entry_price_source": row.get("entry_price_source"),
        "price_diagnostic_class": price_diagnostic_class(row),
        "price_relevance_class": price_relevance_class(row),
        "price_context_diagnostic_class": price_context_class,
        "price_context_candidate_bucket": preflip_candidate_bucket,
        "price_context_primary_bucket": preflip_primary_bucket,
        "price_context_candidate_bucket_source": preflip.get("candidate_bucket_source")
        if isinstance(preflip, Mapping)
        else None,
        "price_context_candidate_bucket_link_status": preflip.get("candidate_bucket_link_status")
        if isinstance(preflip, Mapping)
        else None,
        "price_context_strategy_alignment_bucket": strategy_alignment_bucket,
        "price_context_bucket_delta": bucket_delta(preflip_candidate_bucket, row.get("strategy_bucket")),
        "price_context_primary_bucket_delta": bucket_delta(preflip_primary_bucket, row.get("strategy_bucket")),
        "price_context_entry_timing_state": preflip.get("entry_timing_state") if isinstance(preflip, Mapping) else None,
        "price_context_market_status": preflip_market.get("market_compare_status"),
        "price_context_candidate_market_status": candidate_market.get("market_compare_status"),
        "price_context_strategy_market_status": strategy_market.get("market_compare_status"),
        "price_context_quote_gap_type": quote_gap_type,
        "price_context_missing_quote_bucket": (
            strategy_alignment_bucket
            if price_context_class == "strategy_above_candidate_quote_missing"
            and strategy_alignment_bucket not in (None, "")
            else (
                row_strategy_bucket
                if price_context_class == "strategy_above_candidate_quote_missing"
                else None
            )
        ),
        "price_context_quoted_candidate_bucket": (
            preflip_candidate_bucket
            if price_context_class == "strategy_above_candidate_quote_missing"
            and candidate_quote_available
            else None
        ),
        "price_context_candidate_quote_available": candidate_quote_available,
        "price_context_strategy_quote_missing": strategy_quote_missing,
        "preflip_candidate_next_bucket": preflip_candidate_bucket,
        "preflip_primary_bucket": preflip_primary_bucket,
        "preflip_strategy_core_gate": preflip.get("strategy_core_gate") if isinstance(preflip, Mapping) else None,
        "preflip_candidate_core_probability": preflip_market.get("candidate_core_probability"),
        "preflip_candidate_probability_method": preflip_market.get("candidate_probability_method"),
        "preflip_candidate_core_confidence": preflip_market.get("candidate_core_confidence"),
        "preflip_candidate_market_verdict": preflip_market.get("candidate_market_verdict"),
        "preflip_candidate_market_yes_price": preflip_market.get("candidate_market_yes_price"),
        "preflip_candidate_market_no_price": preflip_market.get("candidate_market_no_price"),
        "preflip_model_quality_only": preflip.get("model_quality_only") if isinstance(preflip, Mapping) else None,
        "price_required_for_strict_watch": price_required_for_strict_watch(row),
        "source_diagnostic_class": source_diagnostic_class(
            row,
            source_by_icao,
            decision_by_icao,
            source_reliability_by_icao,
        ),
        "source_runtime_flow_block_type": (
            source_reliability.get("current_flow_block_type") if isinstance(source_reliability, Mapping) else None
        ),
        "source_runtime_resolution_class": source_runtime_resolution_class,
        "source_runtime_recommended_action": (
            source_reliability.get("recommended_action") if isinstance(source_reliability, Mapping) else None
        ),
        "source_runtime_alert_scope": (
            source_reliability.get("source_alert_scope") if isinstance(source_reliability, Mapping) else None
        ),
        "source_runtime_replay_priority": (
            source_reliability.get("source_replay_priority") if isinstance(source_reliability, Mapping) else None
        ),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "brain_verdict": row.get("brain_verdict"),
        "current_brain_verdict": current_brain_verdict,
        "current_source_trust": current_source_trust,
        "decision_snapshot_mismatch": decision_snapshot_mismatch,
        "paper_outcome": row.get("paper_outcome"),
        "paper_win": row.get("paper_win"),
        "paper_pnl_usd": row.get("paper_pnl_usd"),
        "paper_permission": row.get("paper_permission"),
        "base_paper_permission": row.get("base_paper_permission"),
        "paper_soft_reason": row.get("paper_soft_reason"),
        "paper_timing_label": row.get("paper_timing_label"),
        "city_timing_status": city_timing_status,
        "city_timing_local_date": (
            str(city_timing.get("local_time") or "").split("T", 1)[0]
            if isinstance(city_timing, Mapping) and city_timing.get("local_time")
            else None
        ),
        "city_timing_recommended_action": city_timing_recommended_action,
        "city_timing_tg_allowed": city_timing_tg_allowed,
        "city_timing_paper_watch_allowed": (
            city_timing.get("paper_watch_allowed") if isinstance(city_timing, Mapping) else None
        ),
        "timing_allowed_now": city_timing_tg_allowed,
        "entry_window_open_now": city_timing_status == "entry_window",
        "post_close_block": city_timing_status == "post_close_block",
        "preheat_wait": city_timing_status == "preheat_wait",
        "local_hour": city_timing.get("local_hour") if isinstance(city_timing, Mapping) else None,
        "minutes_until_entry_open": (
            city_timing.get("minutes_until_entry_open") if isinstance(city_timing, Mapping) else None
        ),
        "minutes_until_entry_close": (
            city_timing.get("minutes_until_entry_close") if isinstance(city_timing, Mapping) else None
        ),
        "local_hour_at_signal": hour,
        "max_tg_watch_local_hour": max_tg_watch_local_hour,
        "diagnostic_blocker_class": row.get("diagnostic_blocker_class"),
        "diagnostic_blocker_subclass": row.get("diagnostic_blocker_subclass"),
        "diagnostic_blocker_reason_group": row.get("diagnostic_blocker_reason_group"),
        "strict_review_backlog_class": backlog.get("strict_review_backlog_class"),
        "strict_review_backlog_candidate": backlog.get("strict_review_backlog_candidate"),
        "promotion_target": backlog.get("promotion_target"),
        "promotion_next_action": backlog.get("promotion_next_action"),
        "telegram_row_state": telegram_blocker.get("row_state") if isinstance(telegram_blocker, Mapping) else None,
        "telegram_primary_next_action": (
            telegram_blocker.get("primary_next_action") if isinstance(telegram_blocker, Mapping) else None
        ),
        "telegram_blockers": telegram_blockers,
        "telegram_blockers_raw": raw_telegram_blockers,
        "telegram_fragile_weather_context": (
            "fragile_weather_context"
            in {
                str(item.get("blocker"))
                for item in (telegram_blocker.get("blockers") or [])
                if isinstance(item, Mapping)
            }
            if isinstance(telegram_blocker, Mapping)
            else False
        ),
        "telegram_fallback_probability_surface": (
            "fallback_probability_surface"
            in {
                str(item.get("blocker"))
                for item in (telegram_blocker.get("blockers") or [])
                if isinstance(item, Mapping)
            }
            if isinstance(telegram_blocker, Mapping)
            else False
        ),
        "telegram_model_quality_only_upstream": (
            telegram_blocker.get("model_quality_only") if isinstance(telegram_blocker, Mapping) else None
        ),
        "telegram_preflip_model_quality_only": (
            telegram_blocker.get("preflip_model_quality_only") if isinstance(telegram_blocker, Mapping) else None
        ),
        "read_only": True,
        "paper_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
    }
    candidate_payload["effective_flow_blocker_class"] = effective_flow_blocker_class(candidate_payload)
    candidate_payload["price_context_repair_class"] = price_context_repair_class(candidate_payload)
    telegram_model_quality_only = candidate_payload.get("telegram_model_quality_only_upstream")
    telegram_model_quality_only_override_reason: str | None = None
    if telegram_model_quality_only and (
        price_context_class == "strategy_above_candidate_quote_missing"
        or candidate_payload["price_context_repair_class"]
        in {
            "strategy_above_candidate_quote_missing_current",
            "strategy_above_candidate_quote_missing_late_or_historical",
            "strategy_not_selected_by_preflip_alignment",
        }
    ):
        telegram_model_quality_only = False
        telegram_model_quality_only_override_reason = (
            f"price_context_override:{candidate_payload['price_context_repair_class'] or price_context_class}"
        )
    candidate_payload["telegram_model_quality_only_override_reason"] = telegram_model_quality_only_override_reason
    candidate_payload["telegram_model_quality_only"] = telegram_model_quality_only
    candidate_payload["source_repair_class"] = source_repair_class(candidate_payload)
    candidate_payload["underlying_repair_class"] = underlying_repair_class(candidate_payload)
    candidate_payload.update(timing_allowed_failure_detail_fn(candidate_payload))
    candidate_payload.update(timing_allowed_core_repair_detail_fn(candidate_payload))
    candidate_payload["effective_flow_blocker_subclass"] = effective_flow_blocker_subclass(candidate_payload)
    candidate_payload["effective_next_action"] = effective_next_action(candidate_payload)
    candidate_payload["timing_masked_post_window_blockers"] = timing_masked_post_window_blockers(candidate_payload)
    timing_masked_detail = timing_masked_watch_repair_detail(candidate_payload)
    candidate_payload["timing_masked_repair_class"] = timing_masked_detail.get("repair_class") if timing_masked_detail else None
    candidate_payload["timing_masked_repair_gap"] = timing_masked_detail.get("gap") if timing_masked_detail else None
    candidate_payload["timing_masked_repair_detail"] = timing_masked_detail.get("meaning") if timing_masked_detail else None
    candidate_payload["timing_masked_repair_next_action"] = (
        timing_masked_detail.get("next_action") if timing_masked_detail else None
    )
    return candidate_payload
