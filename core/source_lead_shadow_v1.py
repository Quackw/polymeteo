"""Forward-only official-reached versus leading-source paper shadow.

This layer intentionally owns no Transition V2 state.  It consumes an
immutable source-divergence event, freezes the already-existing FULL card and
tests the *leading degree itself*: official X -> operational/target X+1.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
from statistics import median
from typing import Any, Mapping

from core.operational_edge_shadow_v1 import evaluate_control_entry
from core.temperature_market_settlement_v1 import EXACT, temperature_bucket_wins
from core.transition_natural_paper_lifecycle_v1 import evaluate_book


CONTRACT_SCHEMA = "source_lead_shadow_contract_v1"
STATE_SCHEMA = "source_lead_shadow_state_v1"
SIGNAL_SCHEMA = "source_lead_shadow_signal_v1"
REPORT_SCHEMA = "source_lead_shadow_report_v1"
DIVERGENCE_SCHEMA = "source_divergence_shadow_event_v1"
CARD_SCHEMA = "transition_v2_canary1_card_v2"
CAUSAL_MODEL_CARD_SCHEMA = "source_lead_causal_model_card_v1"


def mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def instant(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def validate_contract(contract: Mapping[str, Any]) -> tuple[datetime, float, float]:
    safety = mapping(contract.get("safety"))
    boundary = instant(contract.get("activated_at_utc"))
    fee = number(contract.get("fee_rate"))
    threshold = number(contract.get("significant_reprice_absolute"))
    allowed = contract.get("allowed_leading_providers")
    if not (
        contract.get("schema_version") == CONTRACT_SCHEMA
        and contract.get("status") == "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE"
        and contract.get("mode") == "OFFICIAL_X_TO_LEADING_EXACT_X_PLUS_1"
        and boundary is not None and fee is not None and 0 <= fee <= 1
        and threshold is not None and 0 < threshold < 1
        and isinstance(allowed, list) and bool(allowed)
        and contract.get("paper_only") is True
        and all(safety.get(key) is False for key in (
            "transition_v2_influence", "official_reached_mutations",
            "main_owner_mutations", "main_position_mutations", "main_pnl_influence",
            "live_trading_enabled", "real_orders_enabled",
            "production_risk_enabled", "telegram_sent",
        ))
    ):
        raise ValueError("SOURCE_LEAD_SHADOW_CONTRACT_INVALID")
    return boundary, fee, threshold


def seal(state: Mapping[str, Any]) -> dict[str, Any]:
    result = deepcopy(dict(state))
    result["integrity_sha256"] = digest({k: v for k, v in result.items() if k != "integrity_sha256"})
    return result


def new_state(contract: Mapping[str, Any]) -> dict[str, Any]:
    boundary, _fee, _threshold = validate_contract(contract)
    return seal({
        "schema_version": STATE_SCHEMA,
        "contract_id": contract.get("contract_id"),
        "activated_at_utc": boundary.isoformat(),
        "processed_divergence_event_ids": [],
        "signals": {},
        "receipts": [],
    })


def validate_state(state: Mapping[str, Any], contract: Mapping[str, Any]) -> None:
    validate_contract(contract)
    expected = digest({k: v for k, v in state.items() if k != "integrity_sha256"})
    if not (
        state.get("schema_version") == STATE_SCHEMA
        and state.get("contract_id") == contract.get("contract_id")
        and isinstance(state.get("signals"), dict)
        and state.get("integrity_sha256") == expected
    ):
        raise ValueError("SOURCE_LEAD_SHADOW_STATE_INVALID")


def target_book(event: Mapping[str, Any], target: float) -> Mapping[str, Any]:
    snapshots = event.get("snapshots") if isinstance(event.get("snapshots"), list) else []
    opened = mapping(snapshots[0]) if snapshots else {}
    if opened.get("checkpoint") != "FAST_OPEN":
        return {}
    matches = [
        row for row in opened.get("books") or []
        if isinstance(row, Mapping) and number(row.get("bucket")) == target
    ]
    return mapping(matches[0]) if len(matches) == 1 else {}


def full_probability(card: Mapping[str, Any]) -> float | None:
    if card.get("schema_version") == CAUSAL_MODEL_CARD_SCHEMA:
        rows = [
            row for row in card.get("probability_outputs") or []
            if isinstance(row, Mapping) and row.get("model_role") == "FULL_CONTROL"
        ]
        return number(rows[0].get("calibrated_p_next")) if len(rows) == 1 else None
    value = mapping(mapping(mapping(card.get("stages")).get("value")).get("evidence"))
    rows = [
        row for row in value.get("observations") or []
        if isinstance(row, Mapping) and row.get("model_role") == "FULL_CONTROL"
    ]
    return number(rows[0].get("calibrated_p_next")) if len(rows) == 1 else None


def create_signal(event: Mapping[str, Any], card: Mapping[str, Any] | None,
                  state: Mapping[str, Any], contract: Mapping[str, Any], *,
                  recorded_at_utc: str, normal_overlap: bool = False) -> tuple[dict[str, Any], dict[str, Any]]:
    boundary, fee, _threshold = validate_contract(contract)
    validate_state(state, contract)
    updated = deepcopy(dict(state))
    event_id = str(event.get("event_id") or "")
    receipt = {
        "schema_version": "source_lead_shadow_receipt_v1",
        "source_divergence_event_id": event_id,
        "status": "OBSERVATION_ONLY", "reason_code": "LEADING_SIGNAL_INVALID",
        "signal_id": None, "trading_mutations": 0,
    }
    if event_id in set(updated.get("processed_divergence_event_ids") or []):
        receipt["reason_code"] = "IDEMPOTENT_DIVERGENCE_EVENT"
        return seal(updated), receipt

    official = number(event.get("authoritative_value_at_open"))
    leading = number(event.get("fast_value"))
    target = official + 1.0 if official is not None else None
    opened = instant(event.get("opened_at_utc"))
    fast_identity = mapping(mapping(event.get("source_identity")).get("fast"))
    provider = str(fast_identity.get("provider") or event.get("fast_provider") or "")
    book = target_book(event, target) if target is not None else {}
    token = str(book.get("token_id") or "")
    allowed = {str(row) for row in contract.get("allowed_leading_providers") or []}
    exact_lead = official is not None and leading is not None and leading == target
    valid = (
        event.get("schema_version") == DIVERGENCE_SCHEMA
        and event.get("proof_eligible") is True
        and event.get("evidence_scope") == "POST_BOUNDARY_FULL_IDENTITY"
        and event.get("status") in {"SOURCE_DIVERGENCE_OPEN", "SOURCE_DIVERGENCE_PENDING", "SOURCE_DIVERGENCE_CONFIRMED"}
        and opened is not None and opened > boundary
        and exact_lead and provider in allowed
        and str(fast_identity.get("station") or "").upper() == str(event.get("station") or "").upper()
        and str(fast_identity.get("local_date") or "") == str(event.get("local_date") or "")
        and str(fast_identity.get("unit") or "") == str(event.get("unit") or "")
        and token and str(book.get("asset_id") or "") == token
        and bool(book.get("book_hash")) and instant(book.get("captured_at_utc")) == opened
    )
    if not valid:
        if official is not None and leading is not None and leading > target:
            receipt["reason_code"] = "LEADING_JUMP_GREATER_THAN_ONE_DIAGNOSTIC_ONLY"
        elif target is not None and not token:
            receipt["reason_code"] = "EXACT_NEXT_MARKET_MISSING"
        updated["processed_divergence_event_ids"].append(event_id)
        updated["receipts"].append(receipt)
        return seal(updated), receipt

    card = mapping(card)
    probability = full_probability(card)
    stages = mapping(card.get("stages"))
    reached_evidence = mapping(mapping(stages.get("reached")).get("evidence"))
    exact = mapping(mapping(stages.get("exact_next")).get("evidence"))
    if card.get("schema_version") == CAUSAL_MODEL_CARD_SCHEMA:
        card_time = instant(card.get("model_recorded_at_utc"))
        decision_time = instant(card.get("model_decision_at_utc"))
        model_valid = (
            str(card.get("station") or "").upper() == str(event.get("station") or "").upper()
            and str(card.get("local_date") or "") == str(event.get("local_date") or "")
            and number(card.get("official_reached")) == official
            and number(card.get("target")) == target
            and str(card.get("exact_token_id") or "") == token
            and probability is not None and card_time is not None and card_time <= opened
            and decision_time is not None and decision_time <= opened
        )
        model_card_id = card.get("card_id")
        generation_id = card.get("capture_generation_id")
        atomic_capture_id = card.get("atomic_capture_id")
        transition_evaluation_id = card.get("transition_evaluation_id")
        model_source = CAUSAL_MODEL_CARD_SCHEMA
    else:
        card_time = instant(card.get("observer_recorded_at_utc"))
        model_valid = (
            card.get("schema_version") == CARD_SCHEMA
            and str(card.get("station") or "").upper() == str(event.get("station") or "").upper()
            and str(card.get("market_date") or "") == str(event.get("local_date") or "")
            and number(reached_evidence.get("reached_value")) == official
            and number(exact.get("expected_next_value")) == target
            and str(exact.get("token_id") or "") == token
            and probability is not None and card_time is not None and card_time <= opened
        )
        model_card_id = card.get("canary_card_id")
        generation_id = exact.get("capture_generation_id")
        atomic_capture_id = card.get("atomic_capture_id")
        transition_evaluation_id = card.get("transition_evaluation_id")
        model_source = CARD_SCHEMA
    if not model_valid:
        receipt["reason_code"] = "CAUSAL_FULL_CARD_FOR_OFFICIAL_REACHED_MISSING"
        updated["processed_divergence_event_ids"].append(event_id)
        updated["receipts"].append(receipt)
        return seal(updated), receipt

    evidence, reason = evaluate_control_entry(
        book, token_id=token, calibrated_p_next=float(probability), fee_rate=fee,
    )
    entry = None
    status = "NO_ENTRY"
    if evidence is not None and reason == "CONTROL_VALUE_PASS":
        signal_seed = {"contract": contract.get("contract_id"), "event": event_id, "token": token}
        entry = {
            "position_id": digest({**signal_seed, "kind": "paper-position"}),
            "shares": evidence["shares"], "average_ask": evidence["average_ask"],
            "gross_book_cost_usd": evidence["gross_book_cost_usd"],
            "entry_fee_usd": evidence["fee_usd"],
            "total_cost_usd": evidence["total_cost_usd"],
            "levels_used": evidence["levels_used"],
        }
        status = "PAPER_FILLED"
    signal_id = digest({"contract": contract.get("contract_id"), "event": event_id, "token": token})
    signal = {
        "schema_version": SIGNAL_SCHEMA, "signal_id": signal_id,
        "event_id": event_id, "station_day_id": f"{event.get('station')}|{event.get('local_date')}",
        "station": event.get("station"), "city": event.get("city"), "local_date": event.get("local_date"),
        "unit": event.get("unit"), "official_provider": event.get("authoritative_provider"),
        "leading_provider": provider, "official_reached": official,
        "leading_observation": leading, "target": target, "exact_token_id": token,
        "t_operational": event.get("fast_first_seen_at_utc"), "t_received": event.get("opened_at_utc"),
        "t_official": event.get("authoritative_confirmed_at_utc"), "t_market": None,
        "operational_to_official_seconds": event.get("fast_lead_seconds"),
        "operational_to_market_seconds": None, "official_to_market_seconds": None,
        "source_contract_hash": mapping(event.get("market_identity")).get("contract_hash"),
        "leading_source_identity": deepcopy(dict(fast_identity)),
        "full": {"calibrated_p_next": probability, "card_id": model_card_id,
                 "generation_id": generation_id, "atomic_capture_id": atomic_capture_id,
                 "transition_evaluation_id": transition_evaluation_id,
                 "model_source": model_source, "formula_changed": False},
        "entry_book": deepcopy(dict(book)), "status": status,
        "reason_code": "SOURCE_LEAD_VALUE_PASS" if entry else reason.replace("CONTROL_", "SOURCE_LEAD_"),
        "entry": entry, "realized_tp_usd": None, "open_mark_usd": None,
        "official_settlement": None, "lifecycle_event_ids": [],
        "market_checkpoints": [], "maximum_observed_ask": number(book.get("best_ask")),
        "normal_overlap": bool(normal_overlap), "eligible_for_main_pnl": False,
        "trading_mutations": 0,
    }
    updated["signals"][signal_id] = signal
    updated["processed_divergence_event_ids"].append(event_id)
    receipt.update(status="SIGNAL_CREATED", reason_code="LEADING_NEXT_DEGREE_SIGNAL", signal_id=signal_id)
    updated["receipts"].append(receipt)
    return seal(updated), receipt


def observe_market(signal: Mapping[str, Any], book: Mapping[str, Any], contract: Mapping[str, Any], *,
                   observed_at_utc: str, authoritative_confirmed_at_utc: str | None = None,
                   fast_lead_seconds: float | None = None) -> dict[str, Any]:
    _boundary, _fee, threshold = validate_contract(contract)
    result = deepcopy(dict(signal))
    if str(book.get("token_id") or "") != str(result.get("exact_token_id") or ""):
        return result
    current_ask = number(book.get("best_ask"))
    open_ask = number(mapping(result.get("entry_book")).get("best_ask"))
    if current_ask is not None:
        previous = number(result.get("maximum_observed_ask"))
        result["maximum_observed_ask"] = max(current_ask, previous or current_ask)
    result.setdefault("market_checkpoints", []).append({
        "captured_at_utc": observed_at_utc, "best_bid": book.get("best_bid"),
        "best_ask": current_ask, "book_hash": book.get("book_hash"),
    })
    if authoritative_confirmed_at_utc and not result.get("t_official"):
        result["t_official"] = authoritative_confirmed_at_utc
        result["operational_to_official_seconds"] = fast_lead_seconds
    if not result.get("t_market") and current_ask is not None and open_ask is not None and current_ask - open_ask >= threshold:
        result["t_market"] = observed_at_utc
    t_operational, t_official, t_market = map(instant, (
        result.get("t_operational"), result.get("t_official"), result.get("t_market"),
    ))
    if t_operational and t_market:
        result["operational_to_market_seconds"] = (t_market - t_operational).total_seconds()
    if t_official and t_market:
        result["official_to_market_seconds"] = (t_market - t_official).total_seconds()
    return result


def evaluate_lifecycle(signal: Mapping[str, Any], book: Mapping[str, Any], lifecycle_contract: Mapping[str, Any], *, observed_at_utc: str) -> tuple[dict[str, Any], dict[str, Any]]:
    result = deepcopy(dict(signal))
    entry = mapping(result.get("entry"))
    if result.get("status") not in {"PAPER_FILLED", "OPEN"} or not entry:
        return result, {"status": "OBSERVATION_ONLY"}
    position = {
        "position_id": entry.get("position_id"), "owner_id": "SOURCE_LEAD_SHADOW_V1",
        "status": result.get("status"), "station": result.get("station"),
        "local_date": result.get("local_date"), "generation_id": mapping(result.get("full")).get("generation_id"),
        "token_id": result.get("exact_token_id"), "shares": entry.get("shares"),
        "entry_total_cost_usd": entry.get("total_cost_usd"),
    }
    evaluation = evaluate_book(position, book, lifecycle_contract, observed_at_utc=observed_at_utc)
    event = mapping(evaluation.get("lifecycle_event"))
    event_id = str(event.get("event_id") or "")
    if evaluation.get("status") == "PROVEN" and event_id and event_id not in set(result.get("lifecycle_event_ids") or []):
        proceeds = number(event.get("net_executable_proceeds_usd"))
        cost = number(entry.get("total_cost_usd"))
        if proceeds is not None and cost is not None:
            result["lifecycle_event_ids"].append(event_id)
            pnl = proceeds - cost
            if event.get("event_type") == "TP_EXIT":
                result.update(status="CLOSED_TP", realized_tp_usd=pnl, open_mark_usd=None)
            elif event.get("event_type") == "MARK":
                result.update(status="OPEN", open_mark_usd=pnl)
    return result, dict(evaluation)


def apply_official_closeout(signal: Mapping[str, Any], passport: Mapping[str, Any]) -> dict[str, Any]:
    result = deepcopy(dict(signal))
    if not (
        passport.get("status") == "PROVEN" and passport.get("source_finalized") is True
        and passport.get("settlement_source_identity_status") == "PROVEN"
        and str(passport.get("station") or "").upper() == str(result.get("station") or "").upper()
        and str(passport.get("market_date") or "") == str(result.get("local_date") or "")
    ):
        return result
    official_max = number(passport.get("official_daily_max_native"))
    target = number(result.get("target"))
    if official_max is None or target is None:
        return result
    hit = temperature_bucket_wins(
        official_max, market_type=EXACT, exact_value=target,
    )
    entry = mapping(result.get("entry"))
    shares, cost = number(entry.get("shares")), number(entry.get("total_cost_usd"))
    previous = deepcopy(dict(mapping(result.get("official_settlement"))))
    corrected = {
        "official_daily_max_native": official_max, "target_hit": hit,
        "official_hold_result_usd": (shares if hit else 0.0) - cost if shares is not None and cost is not None else None,
        "passport_sha256": passport.get("passport_sha256"),
        "market_type": EXACT,
        "calculation_version": "temperature_market_settlement_v1",
    }
    if previous and previous != corrected:
        correction_id = digest({
            "signal_id": result.get("signal_id"),
            "reason_code": "EXACT_BUCKET_THRESHOLD_SETTLEMENT_CORRECTED_V1",
            "previous": previous,
            "corrected": corrected,
        })
        receipts = result.setdefault("settlement_audit_receipts", [])
        if not any(
            mapping(row).get("correction_id") == correction_id for row in receipts
        ):
            receipts.append({
                "schema_version": "source_lead_settlement_correction_receipt_v1",
                "correction_id": correction_id,
                "reason_code": "EXACT_BUCKET_THRESHOLD_SETTLEMENT_CORRECTED_V1",
                "previous_official_settlement": previous,
                "corrected_official_settlement": deepcopy(corrected),
                "main_pnl_influence": False,
                "trading_mutations": 0,
            })
    result["official_settlement"] = corrected
    if result.get("status") in {"PAPER_FILLED", "OPEN"}:
        result.update(status="CLOSED_OFFICIAL", open_mark_usd=None)
    return result


def build_report(state: Mapping[str, Any], contract: Mapping[str, Any], *, generated_at_utc: str) -> dict[str, Any]:
    validate_state(state, contract)
    signals = list(mapping(state.get("signals")).values())
    station_days = len({row.get("station_day_id") for row in signals})
    lags_official = [float(row["operational_to_official_seconds"]) for row in signals if number(row.get("operational_to_official_seconds")) is not None]
    lags_market = [float(row["operational_to_market_seconds"]) for row in signals if number(row.get("operational_to_market_seconds")) is not None]
    entries = [row for row in signals if mapping(row.get("entry"))]
    realized = [float(row["realized_tp_usd"]) for row in signals if number(row.get("realized_tp_usd")) is not None]
    settled = [number(mapping(row.get("official_settlement")).get("official_hold_result_usd")) for row in signals]
    settled = [float(row) for row in settled if row is not None]
    by_source: dict[str, dict[str, Any]] = {}
    for row in signals:
        item = by_source.setdefault(str(row.get("leading_provider") or "UNKNOWN"), {"signals": 0, "official_confirmed": 0, "entries": 0})
        item["signals"] += 1
        item["official_confirmed"] += int(bool(row.get("t_official")))
        item["entries"] += int(bool(row.get("entry")))
    return {
        "schema_version": REPORT_SCHEMA, "generated_at_utc": generated_at_utc,
        "status": "ACTIVE_FORWARD_RESULT_NEEDS_EVIDENCE",
        "display_status": "ACTIVE — FORWARD_RESULT_NEEDS_EVIDENCE",
        "station_days": station_days, "signal_count": len(signals), "paper_entries": len(entries),
        "tp_count": len(realized), "realized_paper_pnl_usd": sum(realized),
        "official_settled_count": len(settled), "official_settlement_pnl_usd": sum(settled),
        "unresolved": sum(row.get("official_settlement") is None for row in signals),
        "overlap_with_normal": sum(bool(row.get("normal_overlap")) for row in signals),
        "pnl_double_counted": 0,
        "median_operational_to_official_seconds": median(lags_official) if lags_official else None,
        "median_operational_to_market_seconds": median(lags_market) if lags_market else None,
        "by_leading_source": by_source, "latest_signals": signals[-30:],
        "health": {"state_integrity": "PROVEN", "forward_only": True, "trading_mutations": 0,
                   "main_pnl_mutations": 0, "live_order_mutations": 0, "telegram_mutations": 0},
    }


def render_daily_report(report: Mapping[str, Any]) -> str:
    return "\n".join([
        "# SOURCE_LEAD_SHADOW_V1 — ежедневный отчёт", "",
        f"Статус: **{report.get('display_status')}**", "",
        f"- Независимые station-day: **{report.get('station_days', 0)}**",
        f"- Leading-сигналы: **{report.get('signal_count', 0)}**",
        f"- Исполнимые paper-входы: **{report.get('paper_entries', 0)}**",
        f"- Realized paper TP: **${float(report.get('realized_paper_pnl_usd') or 0):.6f}**",
        f"- Official settlement PnL: **${float(report.get('official_settlement_pnl_usd') or 0):.6f}**",
        f"- Overlap с normal (PnL не удвоен): **{report.get('overlap_with_normal', 0)}**", "",
        "Слой forward-only и не влияет на Transition V2, owners, основной PnL или live-контур.", "",
    ])
