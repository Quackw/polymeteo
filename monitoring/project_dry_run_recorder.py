"""Dry-run signal and paper-trade recorder for Polymeteo.

This module only writes observability ledgers. It never places orders and it
does not relax preview, source, or settlement gates.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional

from project_config import (
    DRY_RUN_LEDGER_ENABLED,
    DRY_RUN_LEDGER_MIN_ABS_EDGE,
    DRY_RUN_LEDGER_RECORD_BLOCKED_PREVIEW,
    DRY_RUN_FEATURE_LOG_ENABLED,
    DRY_RUN_FEATURE_LOG_MIN_ABS_EDGE,
    DRY_RUN_OPERATOR_REPORT_ENABLED,
    DRY_RUN_SIGNAL_AUDIT_ENABLED,
    DRY_RUN_SIGNAL_AUDIT_MIN_ABS_EDGE,
)
from project_paths import data_file, runtime_file


SIGNAL_AUDIT_PATH = data_file("dry_run_signal_audit.jsonl")
FEATURE_LOG_PATH = data_file("dry_run_feature_log.jsonl")
RECORDER_STATE_PATH = runtime_file("dry_run_recorder_state.json")
OPERATOR_REPORT_PATH = runtime_file("dry_run_operator_report.md")


def _parse_contract_key(contract_label: Any) -> Optional[tuple[str, float]]:
    from trading.project_trading import parse_contract_key

    return parse_contract_key(contract_label)


def _classify_boundary_margin(boundary_margin: Any) -> str:
    from analysis.project_performance import classify_boundary_margin

    return classify_boundary_margin(boundary_margin)


def _load_normal_error_calibration(icao: str, *, target_local_date: Optional[str]) -> Any:
    from forecast.normal_bucket_probabilities import load_normal_error_calibration

    return load_normal_error_calibration(icao, target_local_date=target_local_date)


def _bucket_probabilities_for_exact_strike(*, forecast_tmax_c: float, strike_c: float, calibration: Any) -> Any:
    from forecast.normal_bucket_probabilities import bucket_probabilities_for_exact_strike

    return bucket_probabilities_for_exact_strike(
        forecast_tmax_c=forecast_tmax_c,
        strike_c=strike_c,
        calibration=calibration,
    )


def _default_virtual_risk_usd() -> float:
    from scripts.trade_ledger import DEFAULT_VIRTUAL_RISK_USD

    return DEFAULT_VIRTUAL_RISK_USD


def _append_virtual_trade(record: Mapping[str, Any], *, ledger_path: Optional[Path] = None) -> None:
    from scripts.trade_ledger import append_virtual_trade

    if ledger_path is None:
        append_virtual_trade(record)
    else:
        append_virtual_trade(record, ledger_path=ledger_path)


def _render_compact_dry_run_operator_report(*, generated_at_utc: str, feature_rows: Iterable[Mapping[str, Any]]) -> str:
    from analysis.project_operator_report import render_compact_dry_run_operator_report

    return render_compact_dry_run_operator_report(
        generated_at_utc=generated_at_utc,
        feature_rows=feature_rows,
    )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if result != result or result in (float("inf"), float("-inf")):
        return None
    return result


def _normalize_probability(value: Any) -> Optional[float]:
    prob = _safe_float(value)
    if prob is None:
        return None
    if 1.0 < prob <= 100.0:
        prob = prob / 100.0
    if 0.0 <= prob <= 1.0:
        return float(prob)
    return None


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def _append_jsonl(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n")


def _date_from_timestamp(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if len(text) >= 10:
        return text[:10]
    return None


def _target_local_date(city_row: Mapping[str, Any], generated_at_utc: Optional[str]) -> Optional[str]:
    return (
        str(city_row.get("target_local_date") or "").strip()
        or str(city_row.get("wu_history_target_local_date") or "").strip()
        or _date_from_timestamp(city_row.get("updated_at_utc"))
        or _date_from_timestamp(generated_at_utc)
    )


def _round_for_key(value: Any, digits: int = 2) -> str:
    parsed = _safe_float(value)
    if parsed is None:
        return ""
    return f"{parsed:.{digits}f}"


def _contract_strike(contract_label: Any) -> Optional[float]:
    parsed = _parse_contract_key(contract_label)
    if parsed is None:
        return None
    return float(parsed[1])


def _contract_bucket_values(contract_label: Any) -> list[int]:
    text = str(contract_label or "").strip()
    if not text:
        return []
    range_text = re.sub(r"(?<=\d)\s*[-–]\s*(?=\d)", " to ", text)
    numbers = [int(float(match)) for match in re.findall(r"(?<!\d)-?\d+(?:\.\d+)?", range_text)]
    if not numbers:
        return []
    if "-" in text and len(numbers) >= 2:
        lo, hi = sorted((numbers[0], numbers[1]))
        if hi - lo <= 5:
            return list(range(lo, hi + 1))
    return [numbers[0]]


def _market_unit_from_odds(live_odds: Mapping[str, Any]) -> str:
    labels = " ".join(str(label) for label in live_odds)
    return "F" if "°F" in labels or "F" in labels else "C"


def _market_bucket_for_temp_c(value: Any, unit: str) -> Optional[int]:
    temp_c = _safe_float(value)
    if temp_c is None:
        return None
    if unit == "F":
        return int(round(temp_c * 9.0 / 5.0 + 32.0))
    return int(round(temp_c))


def _relevant_market_buckets(city_row: Mapping[str, Any], live_odds: Mapping[str, Any]) -> set[int]:
    unit = _market_unit_from_odds(live_odds)
    targets: set[int] = set()
    for key in (
        "day_max",
        "current_temp",
        "predicted_max",
        "temperature_truth_max_c",
        "market_reference_max_c",
        "wu_history_summary_max_c",
        "next_level_target_c",
    ):
        bucket = _market_bucket_for_temp_c(city_row.get(key), unit)
        if bucket is None:
            continue
        targets.update({bucket - 1, bucket, bucket + 1})
    return targets


def _audit_row(city_row: Mapping[str, Any], generated_at_utc: Optional[str]) -> Dict[str, Any]:
    timestamp = str(city_row.get("updated_at_utc") or generated_at_utc or _utc_now_iso())
    edge = _safe_float(city_row.get("edge_pct"))
    market_prob = _normalize_probability(city_row.get("market_prob"))
    our_prob = _normalize_probability(city_row.get("our_prob"))
    return {
        "timestamp_utc": timestamp,
        "target_local_date": _target_local_date(city_row, generated_at_utc),
        "icao": str(city_row.get("icao") or "").upper(),
        "city": city_row.get("city") or city_row.get("name"),
        "decision": city_row.get("decision"),
        "decision_reason": city_row.get("decision_reason"),
        "decision_score": _safe_float(city_row.get("decision_score")),
        "contract_label": city_row.get("contract_label"),
        "edge_pct": edge,
        "market_prob": market_prob,
        "our_prob": our_prob,
        "current_temp": _safe_float(city_row.get("current_temp")),
        "day_max": _safe_float(city_row.get("day_max")),
        "predicted_max": _safe_float(city_row.get("predicted_max")),
        "confidence": _safe_float(city_row.get("confidence")),
        "source_quality_grade": city_row.get("source_quality_grade"),
        "source_quality_summary": city_row.get("source_quality_summary"),
        "source_conflict_flags": list(city_row.get("source_conflict_flags") or []),
        "source_reliability_score": _safe_float(city_row.get("source_reliability_score")),
        "preview_status": city_row.get("preview_status"),
        "preview_allowed_mode": city_row.get("preview_allowed_mode"),
        "preview_blocking_gates": city_row.get("preview_blocking_gates"),
        "temperature_truth_status": city_row.get("temperature_truth_status"),
        "temperature_decision_ladder": city_row.get("temperature_decision_ladder"),
        "resolution_guard_blocked": bool(city_row.get("resolution_guard_blocked")),
        "odds_status": city_row.get("odds_status"),
        "odds_live_quote_count": city_row.get("odds_live_quote_count"),
        "dry_run_source": "trade_feed",
    }


def _audit_interesting(row: Mapping[str, Any], min_abs_edge: float) -> bool:
    decision = str(row.get("decision") or "")
    edge = _safe_float(row.get("edge_pct")) or 0.0
    return (
        decision in {"BUY", "WAIT", "REDUCE"}
        or bool(row.get("contract_label"))
        or abs(edge) >= float(min_abs_edge)
    )


def _audit_key(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("target_local_date") or ""),
            str(row.get("icao") or ""),
            str(row.get("decision") or ""),
            str(row.get("contract_label") or ""),
            _round_for_key(row.get("edge_pct"), 2),
            _round_for_key(row.get("market_prob"), 2),
            str(row.get("source_quality_grade") or ""),
            str(row.get("preview_status") or ""),
        ]
    )


def _feature_row(city_row: Mapping[str, Any], generated_at_utc: Optional[str]) -> Dict[str, Any]:
    timestamp = str(city_row.get("updated_at_utc") or generated_at_utc or _utc_now_iso())
    target_date = _target_local_date(city_row, generated_at_utc)
    icao = str(city_row.get("icao") or "").upper()
    contract_label = city_row.get("contract_label")
    parsed = _parse_contract_key(contract_label) if contract_label else None
    contract_operator = parsed[0] if parsed else None
    strike = float(parsed[1]) if parsed else None
    predicted_max = _safe_float(city_row.get("predicted_max"))
    model_max_avg = _safe_float(city_row.get("model_max_avg"))
    forecast_max = predicted_max if predicted_max is not None else model_max_avg

    boundary_margin = _safe_float(city_row.get("boundary_margin"))
    boundary_bucket = _classify_boundary_margin(boundary_margin)

    bucket_probs = None
    if (
        contract_operator == "exact"
        and strike is not None
        and forecast_max is not None
        and icao
    ):
        calibration = _load_normal_error_calibration(icao, target_local_date=target_date)
        if calibration is not None:
            try:
                bucket_probs = _bucket_probabilities_for_exact_strike(
                    forecast_tmax_c=float(forecast_max),
                    strike_c=float(strike),
                    calibration=calibration,
                )
            except Exception:
                bucket_probs = None

    return {
        "timestamp_utc": timestamp,
        "generated_at_utc": generated_at_utc,
        "target_local_date": target_date,
        "icao": icao,
        "city": city_row.get("city") or city_row.get("name"),
        "decision": city_row.get("decision"),
        "decision_reason": city_row.get("decision_reason"),
        "decision_score": _safe_float(city_row.get("decision_score")),
        "contract_label": contract_label,
        "contract_operator": contract_operator,
        "strike_c": strike,
        "market_bucket_values": _contract_bucket_values(contract_label),
        "edge_pct": _safe_float(city_row.get("edge_pct")),
        "market_prob": _normalize_probability(city_row.get("market_prob")),
        "our_prob": _normalize_probability(city_row.get("our_prob")),
        "current_temp_c": _safe_float(city_row.get("current_temp")),
        "day_max_c": _safe_float(city_row.get("day_max")),
        "predicted_max_c": predicted_max,
        "forecast_max_c": forecast_max,
        "confidence": _safe_float(city_row.get("confidence")),
        "model_max_avg_c": model_max_avg,
        "model_spread_c": _safe_float(city_row.get("model_spread_c")),
        "model_agreement": city_row.get("model_agreement"),
        "model_divergence": city_row.get("model_divergence"),
        "range_state": city_row.get("range_state"),
        "range_hint": city_row.get("range_hint"),
        "temperature_truth_status": city_row.get("temperature_truth_status"),
        "temperature_truth_contract_status": city_row.get("temperature_truth_contract_status"),
        "temperature_decision_ladder": city_row.get("temperature_decision_ladder"),
        "market_reference_finalized": bool(city_row.get("market_reference_finalized")),
        "market_reference_status": city_row.get("market_reference_status"),
        "preview_status": city_row.get("preview_status"),
        "preview_allowed_mode": city_row.get("preview_allowed_mode"),
        "preview_blocking_gates": city_row.get("preview_blocking_gates"),
        "resolution_mode": city_row.get("resolution_mode"),
        "boundary_margin_c": boundary_margin,
        "boundary_bucket": boundary_bucket,
        "bucket_probs": bucket_probs,
        "dry_run_source": "trade_feed_features",
    }


def _market_coverage_feature_rows(city_row: Mapping[str, Any], generated_at_utc: Optional[str]) -> list[Dict[str, Any]]:
    live_odds = city_row.get("live_odds")
    if not isinstance(live_odds, Mapping) or not live_odds:
        return []
    relevant = _relevant_market_buckets(city_row, live_odds)
    if not relevant:
        return []

    base = _feature_row(city_row, generated_at_utc)
    rows: list[Dict[str, Any]] = []
    for label, raw_price in sorted(live_odds.items(), key=lambda item: str(item[0])):
        market_prob = _normalize_probability(raw_price)
        if market_prob is None:
            continue
        bucket_values = _contract_bucket_values(label)
        if not bucket_values or relevant.isdisjoint(bucket_values):
            continue
        row = dict(base)
        parsed = _parse_contract_key(label)
        row.update(
            {
                "contract_label": str(label),
                "contract_operator": parsed[0] if parsed else None,
                "strike_c": float(parsed[1]) if parsed else float(bucket_values[0]),
                "market_bucket_values": bucket_values,
                "market_prob": market_prob,
                "our_prob": None,
                "edge_pct": None,
                "decision": "MARKET_COVERAGE",
                "decision_reason": "actual/current/predicted bucket plus nearest neighbors quote coverage",
                "dry_run_source": "trade_feed_market_coverage",
            }
        )
        rows.append(row)
    return rows


def _feature_key(row: Mapping[str, Any]) -> str:
    probs = row.get("bucket_probs") if isinstance(row.get("bucket_probs"), Mapping) else {}
    return "|".join(
        [
            str(row.get("target_local_date") or ""),
            str(row.get("icao") or ""),
            str(row.get("decision") or ""),
            str(row.get("contract_label") or ""),
            ",".join(str(value) for value in row.get("market_bucket_values") or []),
            str(row.get("dry_run_source") or ""),
            _round_for_key(row.get("edge_pct"), 2),
            _round_for_key(row.get("forecast_max_c"), 2),
            _round_for_key(row.get("day_max_c"), 2),
            str(row.get("temperature_truth_contract_status") or row.get("temperature_truth_status") or ""),
            str(row.get("preview_status") or ""),
            _round_for_key(probs.get("p_bucket_current"), 3),
        ]
    )


def _ledger_key(row: Mapping[str, Any], position: str) -> str:
    return "|".join(
        [
            str(row.get("target_local_date") or ""),
            str(row.get("icao") or ""),
            str(row.get("contract_label") or ""),
            position,
            str(row.get("decision") or ""),
        ]
    )


def _ledger_record_from_audit_row(
    row: Mapping[str, Any],
    *,
    min_abs_edge: float,
    record_blocked_preview: bool,
) -> tuple[Optional[Dict[str, Any]], str]:
    decision = str(row.get("decision") or "").upper()
    if decision not in {"BUY", "REDUCE"}:
        return None, "decision_not_trade"

    contract_label = row.get("contract_label")
    strike = _contract_strike(contract_label)
    market_yes = _normalize_probability(row.get("market_prob"))
    bot_yes = _normalize_probability(row.get("our_prob"))
    edge = _safe_float(row.get("edge_pct"))
    if strike is None or market_yes is None or bot_yes is None or edge is None:
        return None, "missing_contract_or_probability"
    if abs(edge) < float(min_abs_edge):
        return None, "edge_below_minimum"
    if not record_blocked_preview and str(row.get("preview_status") or "").lower() == "blocked":
        return None, "preview_blocked"

    if edge >= 0:
        position = "YES"
        implied = market_yes
        bot_prob = bot_yes
    else:
        position = "NO"
        implied = 1.0 - market_yes
        bot_prob = 1.0 - bot_yes
    if implied <= 0.01 or implied >= 0.99:
        return None, "unexecutable_price"

    return {
        "timestamp": row.get("timestamp_utc") or _utc_now_iso(),
        "city": row.get("icao"),
        "strike": strike,
        "position": position,
        "implied_prob": implied,
        "bot_prob": bot_prob,
        "virtual_risk": _default_virtual_risk_usd(),
        "contract_label": contract_label,
        "target_local_date": row.get("target_local_date"),
        "source": "trade_feed_dry_run",
        "metadata": {
            "decision": decision,
            "decision_reason": row.get("decision_reason"),
            "decision_score": row.get("decision_score"),
            "edge_pct": edge,
            "source_quality_grade": row.get("source_quality_grade"),
            "source_conflict_flags": row.get("source_conflict_flags"),
            "source_reliability_score": row.get("source_reliability_score"),
            "preview_status": row.get("preview_status"),
            "preview_allowed_mode": row.get("preview_allowed_mode"),
            "preview_blocking_gates": row.get("preview_blocking_gates"),
            "resolution_guard_blocked": row.get("resolution_guard_blocked"),
        },
    }, "ok"


def record_trade_feed_dry_run(
    feed: Mapping[str, Any],
    *,
    signal_audit_enabled: bool = DRY_RUN_SIGNAL_AUDIT_ENABLED,
    ledger_enabled: bool = DRY_RUN_LEDGER_ENABLED,
    feature_log_enabled: bool = DRY_RUN_FEATURE_LOG_ENABLED,
    operator_report_enabled: bool = DRY_RUN_OPERATOR_REPORT_ENABLED,
    signal_min_abs_edge: float = DRY_RUN_SIGNAL_AUDIT_MIN_ABS_EDGE,
    ledger_min_abs_edge: float = DRY_RUN_LEDGER_MIN_ABS_EDGE,
    feature_min_abs_edge: float = DRY_RUN_FEATURE_LOG_MIN_ABS_EDGE,
    record_blocked_preview: bool = DRY_RUN_LEDGER_RECORD_BLOCKED_PREVIEW,
    state_path: Path = RECORDER_STATE_PATH,
    signal_audit_path: Path = SIGNAL_AUDIT_PATH,
    feature_log_path: Path = FEATURE_LOG_PATH,
    operator_report_path: Path = OPERATOR_REPORT_PATH,
    ledger_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Record changed dry-run signals and actionable paper trades from trade feed."""
    cities = feed.get("cities") if isinstance(feed, Mapping) else None
    if not isinstance(cities, list):
        return {"signal_audit_rows": 0, "ledger_rows": 0, "feature_log_rows": 0, "skipped": {"missing_feed": 1}}

    state = _read_json(state_path)
    last_audit_keys = dict(state.get("last_audit_keys") or {})
    last_feature_keys = dict(state.get("last_feature_keys") or {})
    ledger_keys = set(state.get("ledger_keys") or [])
    skipped: Dict[str, int] = {}
    signal_rows = 0
    ledger_rows = 0
    feature_rows = 0
    generated_at = str(feed.get("generated_at_utc") or "")
    latest_features_by_icao: Dict[str, Dict[str, Any]] = {}

    for city_row in cities:
        if not isinstance(city_row, Mapping):
            continue
        row = _audit_row(city_row, generated_at)
        icao = str(row.get("icao") or "")
        if not icao:
            skipped["missing_icao"] = skipped.get("missing_icao", 0) + 1
            continue

        if signal_audit_enabled and _audit_interesting(row, signal_min_abs_edge):
            key = _audit_key(row)
            if last_audit_keys.get(icao) != key:
                _append_jsonl(signal_audit_path, row)
                last_audit_keys[icao] = key
                signal_rows += 1

        if feature_log_enabled:
            feature_candidates = [_feature_row(city_row, generated_at)]
            feature_candidates.extend(_market_coverage_feature_rows(city_row, generated_at))
            latest_features_by_icao[icao] = feature_candidates[0]
            for feature_row in feature_candidates:
                edge = _safe_float(feature_row.get("edge_pct"))
                if edge is None and feature_row.get("dry_run_source") != "trade_feed_market_coverage":
                    edge = 0.0
                if (
                    feature_row.get("dry_run_source") != "trade_feed_market_coverage"
                    and abs(float(edge or 0.0)) < float(feature_min_abs_edge)
                ):
                    continue
                key = _feature_key(feature_row)
                state_key = f"{icao}|{feature_row.get('dry_run_source') or ''}|{feature_row.get('contract_label') or ''}"
                if last_feature_keys.get(state_key) != key:
                    _append_jsonl(feature_log_path, feature_row)
                    last_feature_keys[state_key] = key
                    feature_rows += 1

        if ledger_enabled:
            record, reason = _ledger_record_from_audit_row(
                row,
                min_abs_edge=ledger_min_abs_edge,
                record_blocked_preview=record_blocked_preview,
            )
            if record is None:
                skipped[reason] = skipped.get(reason, 0) + 1
                continue
            key = _ledger_key(row, str(record["position"]))
            if key in ledger_keys:
                skipped["duplicate_ledger_key"] = skipped.get("duplicate_ledger_key", 0) + 1
                continue
            _append_virtual_trade(record, ledger_path=ledger_path)
            ledger_keys.add(key)
            ledger_rows += 1

    operator_report_written = False
    if operator_report_enabled and latest_features_by_icao:
        try:
            report = _render_compact_dry_run_operator_report(
                generated_at_utc=generated_at,
                feature_rows=latest_features_by_icao.values(),
            )
            operator_report_path.parent.mkdir(parents=True, exist_ok=True)
            operator_report_path.write_text(report, encoding="utf-8")
            operator_report_written = True
        except Exception:
            operator_report_written = False

    state.update(
        {
            "last_updated_at_utc": _utc_now_iso(),
            "last_audit_keys": last_audit_keys,
            "last_feature_keys": last_feature_keys,
            "ledger_keys": sorted(ledger_keys),
        }
    )
    _write_json(state_path, state)
    return {
        "signal_audit_rows": signal_rows,
        "ledger_rows": ledger_rows,
        "feature_log_rows": feature_rows,
        "operator_report_written": operator_report_written,
        "skipped": skipped,
    }
