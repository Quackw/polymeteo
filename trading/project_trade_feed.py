# ARCH_TAG: live
# ARCH_ROLE: canonical live export surface for trade-oriented downstream consumers; not the primary user-facing bot.

import json
import math
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from monitoring.project_monitoring import write_live_monitoring_outputs
from forecast.project_model_signal import build_model_signal_summary
from trading.project_hot_market_alerts import build_hot_market_signal
from project_paths import runtime_file
from forecast.project_range_hint import build_range_hint
from evidence.project_source_reliability import settlement_verification_snapshot
from gates.project_runtime_preview_gate import write_runtime_preview_gate_outputs
from sources.project_wu_history_confirm import build_market_reference_point, refresh_wu_history_confirm_cache
from legacy.project_fix_next_cities import build_fix_next_transition_diagnostic
from evidence.project_temperature_truth import (
    build_temperature_truth_contract_from_parts,
    write_runtime_temperature_safety_outputs,
    write_runtime_settlement_alignment_outputs,
)


TRADE_FEED_FILE = runtime_file("polytrade_signals.json")


def iso_now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_float(value) -> Optional[float]:
    if value is None:
        return None
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return value


def _json_safe(value):
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    return value


def _write_json_atomically(path: Path, payload: Dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_payload = _json_safe(payload)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as fh:
            json.dump(tmp_payload, fh, ensure_ascii=False, indent=2, allow_nan=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temporary_name, path)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def build_trade_feed_entry(icao: str, name: str, station_state: Dict, gate_row: Optional[Dict] = None) -> Dict:
    last_signal = station_state.get("last_signal_snapshot") or {}
    best_signal = station_state.get("best_signal_snapshot") or {}
    decision = station_state.get("last_decision_info") or {}
    edge_info = station_state.get("last_edge_info") or {}
    gate_row = gate_row or {}
    wu_history = station_state.get("last_wu_history_confirm") or {}
    market_reference = build_market_reference_point(
        station_state,
        resolution_mode=last_signal.get("resolution_mode"),
    )
    truth_contract = build_temperature_truth_contract_from_parts(
        resolution_mode=last_signal.get("resolution_mode"),
        proxy_max_c=station_state.get("day_max"),
        settlement_source_max_c=market_reference.get("market_reference_max_c"),
        settlement_source_source=market_reference.get("market_reference_source"),
        settlement_source_status=market_reference.get("market_reference_status"),
        settlement_source_finalized=bool(market_reference.get("market_reference_finalized")),
        current_temp_c=station_state.get("wu_temp") or station_state.get("pws_temp") or station_state.get("temp_c"),
        confidence=station_state.get("confidence"),
    )
    model_summary = build_model_signal_summary(
        station_state.get("model_maxes"),
        model_avg=station_state.get("model_max_avg"),
        model_range=station_state.get("model_max_range"),
    )
    parallel_consensus = station_state.get("last_parallel_consensus_info") or {}
    decision_engine_state = station_state.get("last_trading_decision_engine_state") or {}
    consensus_summary = station_state.get("last_consensus_summary") or {}
    alignment_metrics = station_state.get("last_alignment_metrics_info") or {}
    source_qc = station_state.get("last_source_qc_info") or {}
    source_reliability = station_state.get("last_source_reliability_info") or {}
    range_hint = build_range_hint(
        proxy_max_c=station_state.get("day_max"),
        forecast_max_c=station_state.get("last_display_forecast") or station_state.get("predicted_max") or station_state.get("model_max_avg"),
        market_reference_max_c=market_reference.get("market_reference_max_c"),
        next_level_c=station_state.get("next_level_target_c") or last_signal.get("next_level_target_c"),
        truth_status=truth_contract.get("truth_status"),
        alert_status=truth_contract.get("alert_status"),
        decision_ladder=truth_contract.get("decision_ladder"),
        confidence=station_state.get("confidence"),
        temperature_phase=station_state.get("temperature_phase") or last_signal.get("temperature_phase"),
    )
    model_range = station_state.get("model_max_range") or (None, None)
    model_low = _safe_float(model_range[0]) if isinstance(model_range, (tuple, list)) and len(model_range) >= 2 else None
    model_high = _safe_float(model_range[1]) if isinstance(model_range, (tuple, list)) and len(model_range) >= 2 else None
    settlement_verification = settlement_verification_snapshot(
        {
            "resolution_mode": last_signal.get("resolution_mode"),
            "temperature_truth_contract_status": truth_contract.get("truth_status"),
            "temperature_alert_status": truth_contract.get("alert_status"),
            "temperature_source_divergence_status": truth_contract.get("source_divergence_status"),
            "wu_history_confirm_status": wu_history.get("confirm_status"),
            "wu_history_finalized": wu_history.get("finalized"),
            "settlement_source_status": truth_contract.get("settlement_source_status"),
            "settlement_source_finalized": truth_contract.get("settlement_source_finalized"),
        }
    )
    hot_market = build_hot_market_signal(
        current_temp_c=station_state.get("wu_temp") or station_state.get("pws_temp") or station_state.get("temp_c"),
        day_max_c=station_state.get("day_max"),
        forecast_max_c=station_state.get("last_display_forecast") or station_state.get("predicted_max") or station_state.get("model_max_avg"),
        market_reference_max_c=market_reference.get("market_reference_max_c"),
        next_level_c=station_state.get("next_level_target_c") or last_signal.get("next_level_target_c"),
        boundary_margin=edge_info.get("boundary_margin") or last_signal.get("boundary_margin"),
        edge_pct=edge_info.get("edge_pct") or last_signal.get("edge_pct"),
        market_prob=edge_info.get("market_prob"),
        confidence=station_state.get("confidence"),
        truth_status=truth_contract.get("truth_status"),
        alert_status=truth_contract.get("alert_status"),
        decision_ladder=truth_contract.get("decision_ladder"),
        temperature_phase=station_state.get("temperature_phase") or last_signal.get("temperature_phase"),
        hours_to_peak=last_signal.get("hours_to_peak"),
        resolution_guard_blocked=last_signal.get("resolution_guard_blocked"),
        resolution_guard_reason=last_signal.get("resolution_guard_reason"),
        odds_status=station_state.get("odds_status"),
        temp_history=station_state.get("temp_history", []),
    )
    transition_trace = build_fix_next_transition_diagnostic(
        {
            "icao": icao,
            "temperature_truth_contract_status": truth_contract.get("truth_status"),
            "temperature_alert_status": truth_contract.get("alert_status"),
            "temperature_decision_ladder": truth_contract.get("decision_ladder"),
            "settlement_verification_state": settlement_verification.get("settlement_verification_state"),
            "settlement_mismatch_detected": settlement_verification.get("mismatch_detected"),
            "temperature_source_divergence_status": truth_contract.get("source_divergence_status"),
            "hot_alert_state": hot_market.get("routing_state"),
            "pre_alert_state": hot_market.get("pre_alert_state"),
            "hot_market_watch_window_active": hot_market.get("watch_window_active"),
            "pre_alert_next_gap_c": hot_market.get("next_gap_c"),
            "pre_alert_forecast_upside_c": hot_market.get("forecast_upside_c"),
            "resolution_guard_blocked": last_signal.get("resolution_guard_blocked"),
        }
    )

    return {
        "icao": icao,
        "city": name,
        "name": name,
        "current_temp": _safe_float(station_state.get("wu_temp") or station_state.get("pws_temp") or station_state.get("temp_c")),
        "day_max": _safe_float(station_state.get("day_max")),
        "predicted_max": _safe_float(
            station_state.get("last_display_forecast")
            or station_state.get("predicted_max")
            or station_state.get("model_max_avg")
        ),
        "next_level_target_c": _safe_float(
            station_state.get("next_level_target_c")
            or last_signal.get("next_level_target_c")
            or ((float(station_state.get("day_max")) // 1) + 1 if _safe_float(station_state.get("day_max")) is not None else None)
        ),
        "temperature_phase": station_state.get("temperature_phase") or last_signal.get("temperature_phase"),
        "model_max_avg": _safe_float(station_state.get("model_max_avg")),
        "model_range_low_c": model_low,
        "model_range_high_c": model_high,
        "model_maxes": {
            str(key): _safe_float(value)
            for key, value in (station_state.get("model_maxes") or {}).items()
            if _safe_float(value) is not None
        },
        "model_count": model_summary.get("model_count"),
        "model_spread_c": _safe_float(model_summary.get("model_spread_c")),
        "model_agreement": model_summary.get("model_agreement"),
        "model_divergence": model_summary.get("model_divergence"),
        "model_confidence_hint": model_summary.get("model_confidence_hint"),
        "model_summary_line": model_summary.get("summary_line"),
        "parallel_consensus_max_c": _safe_float(parallel_consensus.get("consensus_max")),
        "parallel_consensus_confidence": _safe_float(parallel_consensus.get("consensus_confidence")),
        "parallel_consensus_spread_c": _safe_float(parallel_consensus.get("consensus_spread")),
        "parallel_consensus_regime": parallel_consensus.get("consensus_regime"),
        "parallel_consensus_quality_flag": parallel_consensus.get("consensus_quality_flag"),
        "parallel_consensus_alignment": parallel_consensus.get("alignment_with_primary"),
        "parallel_consensus_delta_vs_primary_c": _safe_float(parallel_consensus.get("delta_vs_primary")),
        "parallel_consensus_reason_codes": list(parallel_consensus.get("reason_codes") or []),
        "decision_engine_state": _json_safe(decision_engine_state),
        "consensus_summary": _json_safe(consensus_summary),
        "alignment_metrics": _json_safe(alignment_metrics),
        "range_state": range_hint.get("range_state"),
        "range_hint": range_hint.get("range_hint"),
        "range_execution_hint": range_hint.get("execution_hint"),
        "range_current_max_c": _safe_float(range_hint.get("current_max_c")),
        "range_next_level_c": _safe_float(range_hint.get("next_level_c")),
        "range_ceiling_c": _safe_float(range_hint.get("range_ceiling_c")),
        "confidence": station_state.get("confidence"),
        "decision": decision.get("decision") or last_signal.get("decision"),
        "decision_reason": decision.get("reason") or last_signal.get("decision_reason"),
        "decision_score": _safe_float(decision.get("score") or last_signal.get("decision_score")),
        "source_quality_grade": source_qc.get("source_quality_grade") or last_signal.get("source_quality_grade"),
        "source_quality_summary": source_qc.get("quality_summary") or last_signal.get("source_quality_summary"),
        "source_conflict_flags": list(source_qc.get("source_conflict_flags") or last_signal.get("source_conflict_flags") or []),
        "source_reliability_score": _safe_float(source_reliability.get("reliability_score") or last_signal.get("source_reliability_score")),
        "contract_label": edge_info.get("contract_label") or last_signal.get("contract_label"),
        "edge_pct": _safe_float(edge_info.get("edge_pct") or last_signal.get("edge_pct")),
        "market_prob": _safe_float(edge_info.get("market_prob")),
        "our_prob": _safe_float(edge_info.get("our_prob")),
        "boundary_margin": _safe_float(edge_info.get("boundary_margin") or last_signal.get("boundary_margin")),
        "last_signal_time_utc": last_signal.get("timestamp_utc"),
        "best_signal_time_utc": best_signal.get("timestamp_utc"),
        "best_signal_decision": best_signal.get("decision"),
        "best_signal_edge_pct": _safe_float(best_signal.get("edge_pct")),
        "odds_status": station_state.get("odds_status"),
        "odds_context_status": station_state.get("odds_context_status"),
        "odds_last_checked_at": station_state.get("odds_last_checked_at").isoformat(timespec="seconds") if station_state.get("odds_last_checked_at") else None,
        "odds_last_error": station_state.get("odds_last_error"),
        "odds_updated_at": station_state.get("odds_updated_at").isoformat(timespec="seconds") if station_state.get("odds_updated_at") else None,
        "odds_context_updated_at": station_state.get("odds_context_updated_at").isoformat(timespec="seconds") if station_state.get("odds_context_updated_at") else None,
        "odds_live_quote_count": len(station_state.get("live_odds") or {}),
        "live_odds": {
            str(key): _safe_float(value)
            for key, value in (station_state.get("live_odds") or {}).items()
            if _safe_float(value) is not None
        },
        "odds_secondary_context_available": bool(station_state.get("odds_context_quotes")),
        "preview_verdict": gate_row.get("preview_verdict"),
        "preview_status": gate_row.get("preview_status"),
        "preview_allowed_mode": gate_row.get("allowed_mode"),
        "preview_blocking_gates": gate_row.get("blocking_gates"),
        "preview_reason": gate_row.get("blocking_reason"),
        "preview_pressure_class": gate_row.get("preview_pressure_class"),
        "preview_subset_candidate": gate_row.get("preview_subset_candidate"),
        "preview_subset_reason": gate_row.get("preview_subset_reason"),
        "preview_last_changed_at_utc": gate_row.get("preview_last_changed_at_utc"),
        "preview_last_seen_at_utc": gate_row.get("preview_last_seen_at_utc"),
        "preview_cycles_in_state": gate_row.get("preview_cycles_in_state"),
        "preview_transition_count": gate_row.get("preview_transition_count"),
        "resolution_mode": last_signal.get("resolution_mode"),
        "resolution_status": last_signal.get("resolution_status"),
        "resolution_guard_blocked": last_signal.get("resolution_guard_blocked"),
        "resolution_guard_reason": last_signal.get("resolution_guard_reason"),
        "wu_history_target_local_date": wu_history.get("target_local_date"),
        "wu_history_confirm_status": wu_history.get("confirm_status"),
        "wu_history_finalized": wu_history.get("finalized"),
        "wu_history_source_confirmed_intraday": wu_history.get("source_confirmed_intraday"),
        "wu_history_summary_max_c": _safe_float(wu_history.get("source_summary_max_c")),
        "wu_history_summary_bucket": wu_history.get("source_summary_bucket"),
        "wu_history_reason": wu_history.get("confirm_reason"),
        "market_reference_max_c": _safe_float(market_reference.get("market_reference_max_c")),
        "market_reference_bucket": market_reference.get("market_reference_bucket"),
        "market_reference_source": market_reference.get("market_reference_source"),
        "market_reference_status": market_reference.get("market_reference_status"),
        "market_reference_finalized": market_reference.get("market_reference_finalized"),
        "temperature_truth_max_c": _safe_float(truth_contract.get("canonical_max_c")),
        "temperature_truth_bucket": truth_contract.get("canonical_bucket"),
        "temperature_truth_source": truth_contract.get("canonical_source"),
        "temperature_truth_status": truth_contract.get("canonical_status"),
        "temperature_truth_contract_status": truth_contract.get("truth_status"),
        "temperature_decision_ladder": truth_contract.get("decision_ladder"),
        "temperature_alert_status": truth_contract.get("alert_status"),
        "temperature_hard_max_alert_allowed": truth_contract.get("hard_max_alert_allowed"),
        "temperature_source_divergence_c": _safe_float(truth_contract.get("source_divergence_c")),
        "temperature_source_divergence_status": truth_contract.get("source_divergence_status"),
        "temperature_truth_watchlist": truth_contract.get("watchlist"),
        "temperature_truth_reason": truth_contract.get("reason"),
        "temperature_truth_confidence_band": truth_contract.get("confidence_band"),
        "hot_market_tier": hot_market.get("hot_market_tier"),
        "hot_market_active": hot_market.get("hot_market_active"),
        "hot_market_poll_interval_sec": hot_market.get("poll_interval_sec"),
        "hot_market_priority_score": hot_market.get("priority_score"),
        "hot_market_summary": hot_market.get("summary_line"),
        "hot_market_reasons": hot_market.get("reasons"),
        "hot_market_near_threshold": hot_market.get("near_threshold"),
        "hot_market_near_close_window": hot_market.get("near_close_window"),
        "hot_market_watch_window_active": hot_market.get("watch_window_active"),
        "hot_market_watch_window_reason": hot_market.get("watch_window_reason"),
        "hot_market_threshold_pressure_score": _safe_float(hot_market.get("threshold_pressure_score")),
        "hot_market_threshold_pressure_band": hot_market.get("threshold_pressure_band"),
        "hot_market_short_temp_rate_c_per_h": _safe_float(hot_market.get("short_temp_rate_c_per_h")),
        "hot_alert_state": hot_market.get("routing_state"),
        "pre_alert_state": hot_market.get("pre_alert_state"),
        "pre_alert_line": hot_market.get("pre_alert_line"),
        "pre_alert_reason": hot_market.get("pre_alert_reason"),
        "pre_alert_signature": hot_market.get("pre_alert_signature"),
        "pre_alert_next_gap_c": _safe_float(hot_market.get("next_gap_c")),
        "pre_alert_forecast_upside_c": _safe_float(hot_market.get("forecast_upside_c")),
        "transition_trace_state": transition_trace.get("transition_trace_state"),
        "transition_loss_reason": transition_trace.get("transition_loss_reason"),
        "transition_expected_next_state": transition_trace.get("transition_expected_next_state"),
        "pending_alert_expected": transition_trace.get("pending_alert_expected"),
        "confirmed_alert_expected": transition_trace.get("confirmed_alert_expected"),
        "transition_trace_summary": transition_trace.get("transition_summary"),
        "settlement_verification_state": settlement_verification.get("settlement_verification_state"),
        "settlement_verification_label": settlement_verification.get("settlement_verification_label"),
        "settlement_truth_check": settlement_verification.get("city_truth_check"),
        "settlement_mismatch_detected": settlement_verification.get("mismatch_detected"),
        "settlement_stale_day_detected": settlement_verification.get("stale_day_detected"),
        "settlement_verification_reason": settlement_verification.get("reason"),
        "updated_at_utc": iso_now_utc(),
    }


def export_trade_feed(stations: Dict, state: Dict, *, refresh_settlement: bool = True) -> Dict:
    if refresh_settlement:
        try:
            refresh_wu_history_confirm_cache(stations=stations, state=state)
        except Exception:
            # Settlement-source confirmation must never break the canonical live export path.
            pass
    gate_outputs = write_runtime_preview_gate_outputs(stations=stations, state=state)
    preview_rows = gate_outputs.get("rows_by_icao") or {}
    cities: List[Dict] = []
    for icao, cfg in stations.items():
        if icao not in state:
            continue
        cities.append(build_trade_feed_entry(icao, cfg.get("name", icao), state[icao], preview_rows.get(icao)))

    cities.sort(key=lambda item: abs(item.get("edge_pct") or 0.0), reverse=True)
    payload = {
        "generated_at_utc": iso_now_utc(),
        "city_count": len(cities),
        "cities": cities,
    }
    _write_json_atomically(TRADE_FEED_FILE, payload)
    try:
        write_runtime_settlement_alignment_outputs(payload)
    except Exception:
        # Settlement alignment observability must not break the live export path.
        pass
    try:
        write_runtime_temperature_safety_outputs(payload)
    except Exception:
        # Temperature safety observability must never break the canonical live export path.
        pass
    try:
        write_live_monitoring_outputs(
            repo_root=Path(__file__).resolve().parents[1],
            preview_rows=list(preview_rows.values()),
            trade_feed_payload=payload,
        )
    except Exception:
        # Monitoring should never be allowed to break the canonical live export path.
        pass
    return payload


def load_trade_feed() -> Dict:
    if not TRADE_FEED_FILE.exists():
        return {"generated_at_utc": None, "city_count": 0, "cities": []}

    try:
        with open(TRADE_FEED_FILE, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {"generated_at_utc": None, "city_count": 0, "cities": []}

    cities = payload.get("cities")
    if not isinstance(cities, list):
        cities = []
    payload["cities"] = cities
    payload["city_count"] = int(payload.get("city_count") or len(cities))
    return payload


def top_trade_candidates(feed: Dict, limit: int = 5) -> List[Dict]:
    cities = list(feed.get("cities") or [])
    ranked = [
        city
        for city in cities
        if city.get("decision") in ("BUY", "WAIT", "REDUCE")
    ]
    ranked.sort(
        key=lambda item: (
            {"BUY": 3, "REDUCE": 2, "WAIT": 1}.get(item.get("decision"), 0),
            abs(item.get("edge_pct") or 0.0),
            item.get("decision_score") or 0.0,
        ),
        reverse=True,
    )
    return ranked[:limit]
