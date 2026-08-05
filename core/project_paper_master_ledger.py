"""Canonical, read-only accounting for Polymeteo paper positions.

The module normalizes independent paper ledgers without pretending that
different model versions are one additive portfolio.  Every normalized row
keeps both a model-position identity and an exchange-exposure identity.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping


SAFETY = {
    "paper_only": True,
    "decision_influence": False,
    "orders_sent": False,
    "telegram_sent": False,
    "live_changed": False,
    "risk_changed": False,
}


def fnum(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def file_manifest(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    return {
        "path": str(path),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def normalized_side(value: Any) -> str:
    side = str(value or "").strip().upper().removeprefix("BUY ")
    return side if side in {"YES", "NO", "PAIR"} else side or "UNKNOWN"


def exposure_key(
    station: Any,
    market_date: Any,
    token_id: Any,
    side: Any,
    bucket: Any,
) -> str:
    identity = str(token_id or "").strip() or f"bucket:{bucket}"
    return "|".join(
        [
            str(station or "UNKNOWN").strip().upper(),
            str(market_date or "unknown"),
            identity,
            normalized_side(side),
        ]
    )


def _outcome(pnl: float | None, *, closed: bool) -> str:
    if not closed or pnl is None:
        return "unscored"
    if pnl > 0:
        return "win"
    if pnl < 0:
        return "loss"
    return "flat"


def normalize_telegram_reconciliation(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for raw in payload.get("rows") or []:
        if not isinstance(raw, Mapping):
            continue
        result = str(raw.get("result") or "")
        executable = raw.get("executable_entry") is True
        closed = result.startswith(("realized_", "settlement_"))
        pnl = fnum(raw.get("pnl_usd")) if closed else None
        if closed:
            proof_tier = "execution_and_exit_or_settlement_proven"
        elif executable:
            proof_tier = "execution_proven_open_or_unpriced"
        else:
            proof_tier = "entry_not_executable"
        alert_key = str(raw.get("alert_key") or "")
        key = exposure_key(
            raw.get("station"), raw.get("market_date"), raw.get("token_id"),
            raw.get("side"), raw.get("bucket"),
        )
        output.append(
            {
                "model_position_key": f"telegram_scout|{alert_key or key}",
                "exposure_key": key,
                "lane": "telegram_early_repricing",
                "model_version": "telegram_closeout_v1",
                "source_record_id": alert_key or key,
                "station": str(raw.get("station") or "").upper(),
                "market_date": raw.get("market_date"),
                "city": raw.get("city"),
                "bucket": raw.get("bucket"),
                "side": normalized_side(raw.get("side")),
                "token_id": raw.get("token_id"),
                "entry_price": fnum(raw.get("entry_price")),
                "entry_cost_usd": fnum(raw.get("entry_cost_usd")),
                "opened_at_utc": raw.get("sent_at_utc"),
                "closed_at_utc": raw.get("closed_time"),
                "status": result or "unknown",
                "closed": closed,
                "outcome": _outcome(pnl, closed=closed),
                "pnl_after_costs_usd": pnl,
                "proof_tier": proof_tier,
                "evidence": raw.get("evidence"),
                "source_anomaly": None,
            }
        )
    return output


def _legacy_degree_pnl(raw: Mapping[str, Any]) -> float | None:
    pnl = raw.get("pnl")
    return fnum(pnl.get("hold")) if isinstance(pnl, Mapping) else None


def _v10_degree_pnl(raw: Mapping[str, Any]) -> float | None:
    selected = raw.get("selected_result")
    if isinstance(selected, Mapping):
        return fnum(selected.get("hold_pnl_after_entry_costs_usd"))
    return None


def normalize_degree_state(
    payload: Mapping[str, Any],
    *,
    model_version: str,
) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for section in ("closed", "active", "awaiting_settlement"):
        records = payload.get(section)
        if not isinstance(records, Mapping):
            continue
        for record_id, raw in records.items():
            if not isinstance(raw, Mapping) or raw.get("close_reason") == "replacement":
                continue
            v10 = isinstance(raw.get("selected_result"), Mapping)
            selected = raw.get("selected_result") if v10 else raw
            assert isinstance(selected, Mapping)
            station = raw.get("icao") or str(record_id).split("|", 1)[0]
            market_date = raw.get("market_date")
            token_id = raw.get("token_id") or selected.get("token_id")
            side = raw.get("side") or selected.get("side")
            bucket = raw.get("bucket") or selected.get("bucket")
            officially_closed = bool(
                section == "closed"
                and (
                    raw.get("official_result_confirmed") is True
                    or str(raw.get("status") or selected.get("status") or "")
                    == "officially_settled"
                )
            )
            pnl = _v10_degree_pnl(raw) if v10 else _legacy_degree_pnl(raw)
            if not officially_closed:
                pnl = None
            passport_status = str(raw.get("entry_passport_status") or "legacy_unavailable")
            proof_tier = (
                "entry_passport_and_official_settlement"
                if officially_closed and passport_status == "complete"
                else "official_settlement_legacy_entry"
                if officially_closed
                else "entry_passport_open"
                if passport_status == "complete"
                else "legacy_open_or_unscored"
            )
            anomaly = (
                "hko_source_day_epoch_unconfirmed"
                if str(station).upper() == "HKO" and model_version in {"v4", "v7", "v8", "v9"}
                else None
            )
            key = exposure_key(station, market_date, token_id, side, bucket)
            output.append(
                {
                    "model_position_key": f"degree_transition_{model_version}|{record_id}",
                    "exposure_key": key,
                    "lane": "degree_transition",
                    "model_version": model_version,
                    "source_record_id": str(record_id),
                    "station": str(station or "").upper(),
                    "market_date": market_date,
                    "city": raw.get("city"),
                    "bucket": bucket,
                    "side": normalized_side(side),
                    "token_id": token_id,
                    "entry_price": fnum(raw.get("entry_price") or selected.get("entry_price")),
                    "entry_cost_usd": fnum(raw.get("stake_usd") or selected.get("stake_usd")),
                    "opened_at_utc": raw.get("opened_at_utc"),
                    "closed_at_utc": raw.get("closed_at_utc"),
                    "status": "officially_settled" if officially_closed else section,
                    "closed": officially_closed,
                    "outcome": _outcome(pnl, closed=officially_closed),
                    "pnl_after_costs_usd": pnl,
                    "proof_tier": proof_tier,
                    "evidence": passport_status,
                    "source_anomaly": anomaly,
                }
            )
    return output


def normalize_post_peak_v11_state(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Normalize frozen v11 without merging it into degree-transition lanes."""

    output: list[dict[str, Any]] = []
    for section in ("closed", "active"):
        records = payload.get(section)
        if not isinstance(records, Mapping):
            continue
        for record_id, raw in records.items():
            if not isinstance(raw, Mapping):
                continue
            selected = raw.get("selected_result")
            selected = selected if isinstance(selected, Mapping) else {}
            station = raw.get("icao") or str(record_id).split("|", 1)[0]
            bucket = raw.get("bucket") or selected.get("bucket")
            side = raw.get("side") or selected.get("side")
            token_id = raw.get("token_id") or selected.get("token_id")
            officially_closed = bool(
                section == "closed"
                and (
                    raw.get("official_result_confirmed") is True
                    or str(raw.get("status") or selected.get("status") or "")
                    == "officially_settled"
                )
            )
            pnl = (
                fnum(selected.get("hold_pnl_after_entry_costs_usd"))
                if officially_closed
                else None
            )
            passport_status = str(raw.get("entry_passport_status") or "missing")
            weather_confirmed = raw.get("official_weather_result_confirmed") is True
            weather_status = str(
                raw.get("official_weather_closeout_status") or "NO_EVIDENCE"
            )
            proof_tier = (
                "entry_passport_exchange_settlement_and_official_weather"
                if officially_closed
                and passport_status == "complete"
                and weather_confirmed
                else "entry_passport_exchange_settlement_weather_unproven"
                if officially_closed and passport_status == "complete"
                else "exchange_settlement_partial_entry_passport_weather_proven"
                if officially_closed and weather_confirmed
                else "exchange_settlement_partial_entry_passport_weather_unproven"
                if officially_closed
                else "entry_passport_open"
                if passport_status == "complete"
                else "partial_entry_passport_open"
            )
            key = exposure_key(
                station, raw.get("market_date"), token_id, side, bucket
            )
            output.append(
                {
                    "model_position_key": f"post_peak_upper_no_v11|{record_id}",
                    "exposure_key": key,
                    "lane": "post_peak_upper_no",
                    "model_version": "v11",
                    "source_record_id": str(record_id),
                    "station": str(station or "").upper(),
                    "market_date": raw.get("market_date"),
                    "city": raw.get("city"),
                    "bucket": bucket,
                    "side": normalized_side(side),
                    "token_id": token_id,
                    "entry_price": fnum(raw.get("entry_price") or selected.get("entry_price")),
                    "entry_cost_usd": fnum(raw.get("stake_usd") or selected.get("stake_usd")),
                    "opened_at_utc": raw.get("opened_at_utc"),
                    "closed_at_utc": raw.get("closed_at_utc"),
                    "status": "officially_settled" if officially_closed else section,
                    "closed": officially_closed,
                    "outcome": _outcome(pnl, closed=officially_closed),
                    "pnl_after_costs_usd": pnl,
                    "proof_tier": proof_tier,
                    "evidence": {
                        "entry_passport_status": passport_status,
                        "settlement_evidence": raw.get("settlement_evidence"),
                        "official_weather_result_confirmed": weather_confirmed,
                        "official_weather_closeout_status": weather_status,
                        "official_weather_closeout_reason": raw.get(
                            "official_weather_closeout_reason"
                        ),
                        "official_daily_max_c": (
                            raw.get("official_weather_closeout_passport") or {}
                        ).get("official_daily_max_c"),
                    },
                    "source_anomaly": (
                        None
                        if not officially_closed or weather_confirmed
                        else "official_weather_closeout_unproven"
                    ),
                }
            )
    return output


def normalize_airport_transition_shadow_state(
    payload: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Normalize Airport Degree Transition Shadow v1 without mixing its PnL."""

    output: list[dict[str, Any]] = []
    for section in ("closed_positions", "active_positions"):
        records = payload.get(section)
        if not isinstance(records, Mapping):
            continue
        for record_id, raw in records.items():
            if not isinstance(raw, Mapping):
                continue
            station, _, market_date = str(record_id).partition("|")
            closed = bool(
                section == "closed_positions"
                and raw.get("official_result_confirmed") is True
                and raw.get("final_value_per_share") in {0.0, 1.0}
            )
            pnl = fnum(raw.get("current_leg_pnl_after_costs_usd")) if closed else None
            if closed and pnl is None:
                total = fnum(raw.get("position_pnl_after_costs_usd"))
                prior = fnum(raw.get("prior_realized_pnl_usd")) or 0.0
                pnl = total - prior if total is not None else None
            weather_confirmed = raw.get("official_weather_result_confirmed") is True
            proof_tier = (
                "airport_transition_entry_exchange_settlement_and_official_weather"
                if closed and weather_confirmed else
                "airport_transition_entry_exchange_settlement_weather_unproven"
                if closed else
                "airport_transition_shadow_open"
            )
            key = exposure_key(
                station, market_date, raw.get("token_id"), raw.get("side"),
                raw.get("bucket_label"),
            )
            output.append({
                "model_position_key": f"airport_degree_transition_shadow_v1|{record_id}",
                "exposure_key": key,
                "lane": "airport_degree_transition",
                "model_version": "airport_transition_shadow_v1",
                "source_record_id": str(record_id),
                "accounting_component": "position_current_leg",
                "station": station.upper(),
                "market_date": market_date,
                "city": raw.get("city"),
                "bucket": raw.get("bucket_label"),
                "side": normalized_side(raw.get("side")),
                "token_id": raw.get("token_id"),
                "entry_price": fnum(raw.get("entry_average_ask")),
                "entry_cost_usd": (
                    (fnum(raw.get("stake_usd")) or 0.0)
                    + (fnum(raw.get("entry_fee_usd")) or 0.0)
                ),
                "opened_at_utc": raw.get("opened_at_utc"),
                "closed_at_utc": raw.get("closed_at_utc"),
                "status": "officially_settled" if closed else "active",
                "closed": closed,
                "outcome": _outcome(pnl, closed=closed),
                "pnl_after_costs_usd": pnl,
                "proof_tier": proof_tier,
                "evidence": {
                    "settlement_evidence": raw.get("settlement_evidence"),
                    "official_weather_result_confirmed": weather_confirmed,
                    "official_weather_final_c": raw.get("official_weather_final_c"),
                    "capture_generation_id": raw.get("capture_generation_id"),
                },
                "source_anomaly": (
                    None if not closed or weather_confirmed
                    else "official_weather_closeout_unproven"
                ),
            })
            replacement_history = raw.get("replacement_history")
            replacement_history = (
                replacement_history if isinstance(replacement_history, list) else []
            )
            recorded_prior = 0.0
            for index, replacement in enumerate(replacement_history):
                if not isinstance(replacement, Mapping):
                    continue
                replacement_pnl = fnum(
                    replacement.get("replacement_realized_pnl_usd")
                )
                if replacement_pnl is None:
                    continue
                recorded_prior += replacement_pnl
                replacement_id = str(
                    replacement.get("replacement_id")
                    or f"{record_id}|replacement|{index}"
                )
                sold_token = replacement.get("sold_token_id")
                replacement_side = replacement.get("side") or raw.get("side")
                output.append({
                    "model_position_key": (
                        "airport_degree_transition_shadow_v1|replacement|"
                        f"{replacement_id}"
                    ),
                    "exposure_key": exposure_key(
                        station, market_date, sold_token, replacement_side,
                        replacement.get("sold_bucket_label"),
                    ),
                    "lane": "airport_degree_transition",
                    "model_version": "airport_transition_shadow_v1",
                    "source_record_id": replacement_id,
                    "accounting_component": "replacement_realized_leg",
                    "station": station.upper(),
                    "market_date": market_date,
                    "city": raw.get("city"),
                    "bucket": replacement.get("sold_bucket_label"),
                    "side": normalized_side(replacement_side),
                    "token_id": sold_token,
                    "entry_price": None,
                    "entry_cost_usd": (
                        fnum((replacement.get("replacement_economics") or {}).get(
                            "old_entry_cost_usd"
                        ))
                    ),
                    "opened_at_utc": None,
                    "closed_at_utc": replacement.get("closed_at_utc"),
                    "status": "replacement_realized",
                    "closed": True,
                    "outcome": _outcome(replacement_pnl, closed=True),
                    "pnl_after_costs_usd": replacement_pnl,
                    "proof_tier": "airport_transition_replacement_execution_proven",
                    "evidence": dict(replacement),
                    "source_anomaly": None,
                })
            prior_realized = fnum(raw.get("prior_realized_pnl_usd")) or 0.0
            legacy_carry = round(prior_realized - recorded_prior, 8)
            if abs(legacy_carry) > 1e-8:
                carry_id = f"{record_id}|legacy_replacement_carry"
                output.append({
                    "model_position_key": (
                        "airport_degree_transition_shadow_v1|replacement_carry|"
                        f"{record_id}"
                    ),
                    "exposure_key": exposure_key(
                        station, market_date, carry_id, "PAIR", "legacy",
                    ),
                    "lane": "airport_degree_transition",
                    "model_version": "airport_transition_shadow_v1",
                    "source_record_id": carry_id,
                    "accounting_component": "legacy_replacement_carry",
                    "station": station.upper(),
                    "market_date": market_date,
                    "city": raw.get("city"),
                    "bucket": None,
                    "side": "PAIR",
                    "token_id": None,
                    "entry_price": None,
                    "entry_cost_usd": None,
                    "opened_at_utc": None,
                    "closed_at_utc": raw.get("opened_at_utc"),
                    "status": "legacy_replacement_carry",
                    "closed": True,
                    "outcome": _outcome(legacy_carry, closed=True),
                    "pnl_after_costs_usd": legacy_carry,
                    "proof_tier": "airport_transition_replacement_legacy_carry",
                    "evidence": {
                        "reason": "pre_history_replacement_pnl_preserved",
                        "prior_realized_pnl_usd": prior_realized,
                        "history_realized_pnl_usd": round(recorded_prior, 8),
                    },
                    "source_anomaly": "replacement_leg_detail_unavailable",
                })
    return output


def normalize_full_passports(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for raw in payload.get("rows") or []:
        if not isinstance(raw, Mapping) or raw.get("assessment_lane") != "main_assessment_ready":
            continue
        pnl = fnum(raw.get("paper_pnl_usd"))
        closed = pnl is not None and str(raw.get("closeout_status") or "") not in {"", "pending"}
        station = raw.get("icao")
        market_date = raw.get("local_date")
        token_id = raw.get("no_token_id")
        side = raw.get("side")
        bucket = raw.get("strategy_bucket")
        key = exposure_key(station, market_date, token_id, side, bucket)
        case_key = str(raw.get("passport_case_key") or key)
        output.append(
            {
                "model_position_key": f"full_passport|{case_key}",
                "exposure_key": key,
                "lane": "post_peak_upper_no_legacy",
                "model_version": "full_passport_v1",
                "source_record_id": case_key,
                "station": str(station or "").upper(),
                "market_date": market_date,
                "city": raw.get("city"),
                "bucket": bucket,
                "side": normalized_side(side),
                "token_id": token_id,
                "entry_price": fnum(raw.get("entry_no_price")),
                "entry_cost_usd": 1.0,
                "opened_at_utc": raw.get("signal_time_utc"),
                "closed_at_utc": raw.get("truth_detected_at_utc"),
                "status": str(raw.get("closeout_status") or "unknown"),
                "closed": closed,
                "outcome": _outcome(pnl, closed=closed),
                "pnl_after_costs_usd": pnl,
                "proof_tier": "full_entry_passport_and_closeout",
                "evidence": raw.get("truth_source"),
                "source_anomaly": None,
            }
        )
    return output


def summarize_rows(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    values = list(rows)
    closed = [row for row in values if row.get("closed") is True]
    scored = [row for row in closed if fnum(row.get("pnl_after_costs_usd")) is not None]
    pnls = [fnum(row.get("pnl_after_costs_usd")) or 0.0 for row in scored]
    return {
        "positions": len(values),
        "closed": len(closed),
        "open_or_unscored": len(values) - len(closed),
        "wins": sum(value > 0 for value in pnls),
        "losses": sum(value < 0 for value in pnls),
        "flat": sum(value == 0 for value in pnls),
        "pnl_after_costs_usd": round(sum(pnls), 6),
    }


def build_master(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    deduped: dict[str, dict[str, Any]] = {}
    duplicates: Counter[str] = Counter()
    for row in rows:
        key = str(row["model_position_key"])
        if key in deduped:
            duplicates[key] += 1
            continue
        deduped[key] = row
    normalized = sorted(
        deduped.values(),
        key=lambda row: (str(row.get("market_date")), str(row.get("station")), str(row.get("model_position_key"))),
    )
    by_lane: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_version: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_proof: Counter[str] = Counter()
    exposures: dict[str, list[str]] = defaultdict(list)
    for row in normalized:
        by_lane[str(row.get("lane"))].append(row)
        by_version[str(row.get("model_version"))].append(row)
        by_proof[str(row.get("proof_tier"))] += 1
        exposures[str(row.get("exposure_key"))].append(str(row.get("model_position_key")))
    clean = [
        row for row in normalized
        if row.get("proof_tier")
        in {
            "execution_and_exit_or_settlement_proven",
            "entry_passport_and_official_settlement",
            "entry_passport_exchange_settlement_and_official_weather",
            "full_entry_passport_and_closeout",
            "airport_transition_entry_exchange_settlement_and_official_weather",
            "airport_transition_replacement_execution_proven",
        }
        and row.get("source_anomaly") is None
    ]
    return {
        "schema_version": "polymeteo_project_paper_master_v1",
        "accounting_policy": {
            "cross_version_pnl_is_not_additive": True,
            "all_observations_retained": True,
            "model_position_identity": "lane+version+source_record_id",
            "exchange_exposure_identity": "station+date+token_or_bucket+side",
            "open_positions_never_count_as_zero_pnl": True,
        },
        "summary": {
            "all_versioned_positions": summarize_rows(normalized),
            "clean_evidence_positions": summarize_rows(clean),
            "unique_exchange_exposures": len(exposures),
            "overlapping_exchange_exposures": sum(len(items) > 1 for items in exposures.values()),
            "duplicate_model_position_rows_removed": sum(duplicates.values()),
            "by_lane": {key: summarize_rows(value) for key, value in sorted(by_lane.items())},
            "by_version": {key: summarize_rows(value) for key, value in sorted(by_version.items())},
            "proof_tiers": dict(sorted(by_proof.items())),
            "source_anomalies": dict(sorted(Counter(str(row["source_anomaly"]) for row in normalized if row.get("source_anomaly")).items())),
        },
        "overlap_groups": [
            {"exposure_key": key, "model_position_keys": items}
            for key, items in sorted(exposures.items()) if len(items) > 1
        ],
        "rows": normalized,
        "safety": dict(SAFETY),
    }
