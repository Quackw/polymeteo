#!/usr/bin/env python3
"""Signal-only Telegram publisher for Polymeteo paper/shadow evidence.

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

from core.degree_transition_shadow_contract import taker_fee


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path.cwd()))
OUT = ROOT / "outputs"
STATE = OUT / "paper_operator_digest" / "state.json"
JOURNAL = OUT / "paper_operator_digest" / "delivery_journal.jsonl"
EVALUATION_JOURNAL = OUT / "paper_operator_digest" / "candidate_evaluations.jsonl"
DELIVERY_GUARD = OUT / "paper_operator_digest" / "delivery_guard.json"
ENV_FILE = Path(os.environ.get("POLYMETEO_EXECUTOR_ENV", "/opt/polymeteo_executor/.env"))
MAX_MESSAGE = 3900
MAX_NOTIFICATION_AGE_SECONDS = 360.0
MAX_CURRENT_QUOTE_AGE_SECONDS = 240.0
MAX_TOPOLOGY_AGE_SECONDS = 900.0
MAX_ATOMIC_BATCH_SPAN_SECONDS = 180.0
CANONICAL_V12_FEE_RATE = 0.05
FEE_RATE_TOLERANCE = 0.0001
REQUIRED_ROLES = {
    "current_yes",
    "current_no",
    "higher_step_1_yes",
    "higher_step_2_yes",
}
REQUIRED_SIGNAL_TOPOLOGY_SERVICES = {
    "weather-temperature-ladder-books.service",
    "weather-atomic-probability-passport.service",
    "weather-peak-timing-shadow.service",
    "weather-source-aligned-v12-shadow.service",
    "weather-source-aligned-v12-forward-score.service",
}
RETRYABLE_NOTIFICATION_REASONS = {
    "global_integrity_gate_not_proven",
    "current_atomic_snapshot_not_complete",
    "current_atomic_identity_or_time_missing",
    "current_atomic_snapshot_from_future",
    "current_atomic_snapshot_stale",
    "current_atomic_event_missing",
    "current_atomic_event_ambiguous",
    "current_atomic_event_generation_mismatch",
    "current_atomic_event_time_mismatch",
    "current_atomic_source_not_complete",
    "current_weather_date_not_aligned",
    "current_weather_source_stale",
    "current_weather_source_after_snapshot",
    "current_probability_surface_incomplete",
    "current_exact_token_missing",
    "current_exact_token_ambiguous",
    "current_quote_generation_mismatch",
    "current_quote_time_mismatch",
    "current_quote_stale",
    "current_token_contract_mismatch",
    "current_two_sided_book_not_executable",
    "current_entry_depth_not_fully_executable",
    "current_book_depth_missing",
    "current_ask_ladder_inconsistent",
    "current_bid_ladder_inconsistent",
    "current_entry_ladder_inconsistent",
    "current_exit_depth_not_fully_executable",
    "current_economics_inputs_incomplete",
    "current_probability_edge_not_positive",
    "current_after_cost_expected_pnl_not_positive",
    "current_edge_does_not_cover_all_costs",
    "current_maximum_profit_does_not_cover_reserve",
}
SIGNAL_HEADER = "📊 БУМАЖНЫЙ СИГНАЛ МОДЕЛИ — НЕ РЕАЛЬНАЯ СДЕЛКА"
FORBIDDEN_MAIN_CHAT_SECTIONS = (
    "КРИТИЧЕСКИЙ СБОЙ",
    "Официальные исходы",
    "Экспериментальный paper-портфель",
    "Изменился доказательный статус",
)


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
    data = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    fd = os.open(incoming, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o640)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(incoming, path)
    directory_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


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
    return (
        os.environ.get("POLYMETEO_OPERATOR_NOTIFICATIONS_ENABLED", "false").lower() == "true"
        and os.environ.get("POLYMETEO_OPERATOR_CHANNEL_MODE") == "paper_model_signals_only"
    )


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


def probe_telegram_route() -> None:
    """Prove credentials/network before arming the at-most-once delivery guard."""

    token, chat = load_credentials()
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/getChat",
        data=urllib.parse.urlencode({"chat_id": chat}).encode(),
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        payload = json.loads(response.read().decode("utf-8", errors="replace"))
    if payload.get("ok") is not True:
        raise RuntimeError("Telegram route preflight failed")


def seal_payload(value: dict[str, Any]) -> dict[str, Any]:
    result = dict(value)
    result.pop("integrity_sha256", None)
    result["integrity_sha256"] = stable_hash(result)
    return result


def seal_operator_state(value: dict[str, Any]) -> dict[str, Any]:
    return seal_payload(value)


def load_operator_state() -> dict[str, Any]:
    if not STATE.exists():
        return {}
    try:
        value = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("operator_state_integrity_failed") from exc
    if not isinstance(value, dict):
        raise RuntimeError("operator_state_integrity_failed")
    expected = str(value.get("integrity_sha256") or "")
    material = dict(value)
    material.pop("integrity_sha256", None)
    if (
        value.get("schema_version") != "paper_model_signal_state_v3"
        or expected != stable_hash(material)
        or value.get("notification_contract") != "PASSED_ACTIONABLE_PAPER_CANDIDATE_ONLY"
        or parse_time(value.get("activation_boundary_utc")) is None
        or not isinstance(value.get("processed_candidate_case_ids"), list)
        or not isinstance(value.get("sent_candidate_keys"), list)
    ):
        raise RuntimeError("operator_state_integrity_failed")
    return value


def write_operator_state(value: dict[str, Any]) -> dict[str, Any]:
    sealed = seal_operator_state(value)
    atomic_json(STATE, sealed)
    return sealed


def load_delivery_guard() -> dict[str, Any]:
    if not DELIVERY_GUARD.exists():
        return {}
    try:
        value = json.loads(DELIVERY_GUARD.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("delivery_guard_integrity_failed") from exc
    if not isinstance(value, dict):
        raise RuntimeError("delivery_guard_integrity_failed")
    expected = str(value.get("integrity_sha256") or "")
    material = dict(value)
    material.pop("integrity_sha256", None)
    if (
        value.get("schema_version") != "paper_model_signal_delivery_guard_v1"
        or expected != stable_hash(material)
        or value.get("status") not in {"attempting", "accepted", "delivery_unknown"}
        or not isinstance(value.get("candidate_keys"), list)
    ):
        raise RuntimeError("delivery_guard_integrity_failed")
    return value


def guarded_candidate_keys() -> set[str]:
    guard = load_delivery_guard()
    if guard.get("status") not in {"attempting", "accepted", "delivery_unknown"}:
        return set()
    keys = guard.get("candidate_keys")
    return {str(key) for key in keys if key} if isinstance(keys, list) else set()


def write_delivery_guard(status: str, text: str, candidate_keys: list[str], detail: str | None = None) -> None:
    atomic_json(
        DELIVERY_GUARD,
        seal_payload({
            "schema_version": "paper_model_signal_delivery_guard_v1",
            "updated_at_utc": now_utc(),
            "status": status,
            "message_sha256": stable_hash(text),
            "candidate_keys": sorted(set(candidate_keys)),
            "detail": detail,
            "paper_only": True,
            "orders_sent": False,
            "risk_changed": False,
            "live_changed": False,
        }),
    )


def case_id(case: dict[str, Any]) -> str:
    return "|".join(str(case.get(k) or "") for k in ("station", "market_date", "selected_at_utc", "capture_generation_id"))


def semantic_candidate_key(case: dict[str, Any], gate: dict[str, Any]) -> str:
    return "|".join(
        str(value or "")
        for value in (
            gate.get("station") or case.get("station"),
            gate.get("market_date") or case.get("market_date"),
            gate.get("side"),
            gate.get("bucket_label"),
            gate.get("event_slug") or case.get("event_slug"),
        )
    )


def delivered_candidate_keys() -> set[str]:
    try:
        lines = JOURNAL.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return set()
    result: set[str] = set()
    for line in lines:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict) or row.get("telegram_ok") is not True:
            continue
        keys = row.get("candidate_keys")
        if isinstance(keys, list):
            result.update(str(key) for key in keys if key)
    return result


def validate_signal_only_message(text: str) -> None:
    if len(text) > MAX_MESSAGE:
        raise RuntimeError("model signal payload exceeds Telegram safe length")
    if SIGNAL_HEADER not in text:
        raise RuntimeError("main Telegram payload is not a model entry signal")
    forbidden = [section for section in FORBIDDEN_MAIN_CHAT_SECTIONS if section in text]
    if forbidden:
        raise RuntimeError("non-signal section attempted in main Telegram payload")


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


def fill_bid_levels(levels: Any, shares: float) -> dict[str, Any]:
    """Price an immediate full exit from explicit current bid levels."""

    if not isinstance(levels, list) or shares <= 0:
        return {"fully_filled": False, "shares": 0.0, "proceeds_usd": 0.0, "average_bid": None}
    remaining = shares
    proceeds = 0.0
    sold = 0.0
    for raw in levels:
        if not isinstance(raw, dict):
            continue
        price = number(raw.get("price"))
        size = number(raw.get("size"))
        if price is None or size is None or not 0 < price < 1 or size <= 0:
            continue
        take = min(remaining, size)
        sold += take
        proceeds += take * price
        remaining -= take
        if remaining <= 1e-9:
            break
    fully_filled = remaining <= 1e-9
    return {
        "fully_filled": fully_filled,
        "shares": sold,
        "proceeds_usd": proceeds,
        "average_bid": proceeds / sold if fully_filled and sold > 0 else None,
    }


def fill_ask_levels(levels: Any, stake: float) -> dict[str, Any]:
    """Recompute a full market buy from explicit current ask levels."""

    if not isinstance(levels, list) or stake <= 0:
        return {"fully_filled": False, "shares": 0.0, "cost_usd": 0.0, "average_ask": None}
    remaining = stake
    shares = 0.0
    cost = 0.0
    for raw in levels:
        if not isinstance(raw, dict):
            continue
        price = number(raw.get("price"))
        size = number(raw.get("size"))
        if price is None or size is None or not 0 < price < 1 or size <= 0:
            continue
        take_cost = min(remaining, price * size)
        shares += take_cost / price
        cost += take_cost
        remaining -= take_cost
        if remaining <= 1e-9:
            break
    fully_filled = remaining <= 1e-9
    return {
        "fully_filled": fully_filled,
        "shares": shares,
        "cost_usd": cost,
        "average_ask": cost / shares if fully_filled and shares > 0 else None,
    }


def inferred_fee_rate(execution: dict[str, Any]) -> float | None:
    shares = number(execution.get("shares"))
    price = number(execution.get("average_executable_ask"))
    fee = number(execution.get("entry_fee_usd"))
    if shares is None or price is None or fee is None or shares <= 0 or not 0 < price < 1:
        return None
    basis = shares * price * (1.0 - price)
    if basis <= 0:
        return None
    rate = fee / basis
    return rate if 0 <= rate <= 0.20 else None


def market_unit_from_slug(value: Any) -> str | None:
    tail = str(value or "").strip().lower().rsplit("-", 1)[-1]
    if tail.endswith(("forbelow", "forhigher")) or tail.endswith("f"):
        return "F"
    if tail.endswith(("corbelow", "corhigher")) or tail.endswith("c"):
        return "C"
    return None


def current_atomic_quote(
    case: dict[str, Any],
    *,
    selected_quote: dict[str, Any],
    selected_execution: dict[str, Any],
    probability: float | None,
    frozen_running_max: float | None,
    evaluated_at: datetime,
    payload: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Re-price the exact selected token from the newest atomic generation.

    The frozen v12 observation remains the model decision.  This function has
    presentation authority only: it prevents a stale decision-time quote from
    being shown as an actionable current manual-entry reference.
    """

    atomic = payload if payload is not None else read_json(
        OUT / "atomic_probability_passport" / "latest.json"
    )
    reasons: list[str] = []
    if atomic.get("snapshot_status") != "complete":
        return {}, ["current_atomic_snapshot_not_complete"]
    generation = str(atomic.get("capture_generation_id") or "")
    captured_at = parse_time(atomic.get("captured_at_utc"))
    if not generation or captured_at is None:
        return {}, ["current_atomic_identity_or_time_missing"]
    snapshot_age_seconds = (evaluated_at - captured_at).total_seconds()
    if snapshot_age_seconds < 0:
        reasons.append("current_atomic_snapshot_from_future")
    elif snapshot_age_seconds > MAX_CURRENT_QUOTE_AGE_SECONDS:
        reasons.append("current_atomic_snapshot_stale")

    station = str(case.get("station") or "").upper()
    market_date = str(case.get("market_date") or "")
    event_slug = str(case.get("event_slug") or "")
    events = atomic.get("events") if isinstance(atomic.get("events"), list) else []
    matching_events = [
        event for event in events
        if isinstance(event, dict)
        and str(event.get("icao") or event.get("station") or "").upper() == station
        and str(event.get("local_date") or event.get("capture_local_date") or "") == market_date
        and (not event_slug or str(event.get("event_slug") or "") == event_slug)
    ]
    if len(matching_events) != 1:
        reasons.append(
            "current_atomic_event_missing" if not matching_events
            else "current_atomic_event_ambiguous"
        )
        return {}, sorted(set(reasons))
    event = matching_events[0]
    event_captured_at = parse_time(event.get("captured_at_utc"))
    if str(event.get("capture_generation_id") or "") != generation:
        reasons.append("current_atomic_event_generation_mismatch")
    if (
        event_captured_at is None
        or abs((event_captured_at - captured_at).total_seconds()) > 1.0
    ):
        reasons.append("current_atomic_event_time_mismatch")
    if (
        event.get("source_status") != "complete"
        or event.get("source_missing") not in (None, [], {})
        or event.get("all_observations_retained") is not True
    ):
        reasons.append("current_atomic_source_not_complete")
    weather = event.get("weather") if isinstance(event.get("weather"), dict) else {}
    source_observed_at = parse_time(weather.get("source_observed_at_utc"))
    source_age = (
        (evaluated_at - source_observed_at).total_seconds() / 60.0
        if source_observed_at is not None
        else None
    )
    max_source_age = number(weather.get("max_observation_age_minutes"))
    if weather.get("date_aligned") is not True:
        reasons.append("current_weather_date_not_aligned")
    if (
        source_age is None
        or max_source_age is None
        or source_age < 0
        or source_age > max_source_age
    ):
        reasons.append("current_weather_source_stale")
    if (
        source_observed_at is not None
        and event_captured_at is not None
        and source_observed_at > event_captured_at
    ):
        reasons.append("current_weather_source_after_snapshot")
    current_running_max = number(
        weather.get("hko_running_daily_max_c")
        if station == "HKO"
        else weather.get("operational_running_daily_max_c")
    )
    if (
        frozen_running_max is None
        or current_running_max is None
        or abs(frozen_running_max - current_running_max) > 1e-9
    ):
        reasons.append("weather_max_changed_after_selection")

    case_event = case.get("event") if isinstance(case.get("event"), dict) else {}
    selection = (
        case_event.get("single_monetary_shadow_selection")
        if isinstance(case_event.get("single_monetary_shadow_selection"), dict)
        else {}
    )
    decision_evidence = (
        case_event.get("decision_evidence")
        if isinstance(case_event.get("decision_evidence"), dict)
        else {}
    )
    alternatives = (
        decision_evidence.get("alternatives")
        if isinstance(decision_evidence.get("alternatives"), dict)
        else {}
    )
    selected_alternative = (
        alternatives.get(str(selection.get("role") or ""))
        if isinstance(alternatives.get(str(selection.get("role") or "")), dict)
        else {}
    )
    evidence_station = str(decision_evidence.get("station") or "").upper()
    evidence_date = str(decision_evidence.get("local_date") or "")
    evidence_slug = str(decision_evidence.get("event_slug") or "")
    selection_side = str(selection.get("side") or "")
    selection_bucket = str(selection.get("bucket_label") or "")
    selection_role = str(selection.get("role") or "")
    frozen_market_slug = str(
        (selected_alternative.get("quote") or {}).get("market_slug") or ""
    )
    frozen_market_unit = market_unit_from_slug(frozen_market_slug)
    if (
        evidence_station != station
        or evidence_date != market_date
        or evidence_slug != event_slug
        or str(selected_alternative.get("role") or "") != selection_role
        or str(selected_alternative.get("side") or "") != selection_side
        or str(selected_alternative.get("bucket_label") or "") != selection_bucket
        or selection_side not in {"YES", "NO"}
        or frozen_market_unit not in {"C", "F"}
    ):
        reasons.append("frozen_market_identity_mismatch")
    surface = event.get("probability_surface") if isinstance(event.get("probability_surface"), dict) else {}
    surface_rows = surface.get("rows") if isinstance(surface.get("rows"), list) else []
    matching_probability_rows = [
        item for item in surface_rows
        if isinstance(item, dict)
        and str(item.get("bucket_label") or "") == str(selection.get("bucket_label") or "")
        and item.get("bucket_market_unit") == selected_alternative.get("bucket_market_unit")
    ]
    current_bucket_probability = (
        number(matching_probability_rows[0].get("probability"))
        if len(matching_probability_rows) == 1
        else None
    )
    current_probability = (
        1.0 - current_bucket_probability
        if current_bucket_probability is not None and selection.get("side") == "NO"
        else current_bucket_probability
    )
    if (
        surface.get("status") != "available"
        or len(matching_probability_rows) != 1
        or current_probability is None
    ):
        reasons.append("current_probability_surface_incomplete")
    elif probability is None or abs(current_probability - probability) > 1e-6:
        reasons.append("current_probability_changed_after_selection")

    token_id = str(selected_quote.get("token_id") or "")
    if not token_id:
        reasons.append("selected_token_missing")
        return {}, sorted(set(reasons))
    ladder = event.get("market_ladder") if isinstance(event.get("market_ladder"), list) else []
    rows = [row for row in ladder if isinstance(row, dict) and str(row.get("token_id") or "") == token_id]
    if len(rows) != 1:
        reasons.append("current_exact_token_missing" if not rows else "current_exact_token_ambiguous")
        return {}, sorted(set(reasons))
    row = rows[0]
    event_market_unit = str(event.get("market_unit") or "").upper()
    event_bucket_rule = str(event.get("bucket_rule") or "")
    expected_bucket_rule = (
        "one_decimal_floor" if station == "HKO" else "nearest_integer"
    )
    frozen_quote = (
        selected_alternative.get("quote")
        if isinstance(selected_alternative.get("quote"), dict)
        else {}
    )
    if (
        str(row.get("side") or "") != str(selection.get("side") or "")
        or str(row.get("bucket_label") or "") != str(selection.get("bucket_label") or "")
        or row.get("bucket_market_unit") != selected_alternative.get("bucket_market_unit")
        or (event_slug and str(row.get("event_slug") or "") != event_slug)
        or str(row.get("market_slug") or "") != frozen_market_slug
        or row.get("bucket_interval_c") != frozen_quote.get("bucket_interval_c")
        or event_market_unit != frozen_market_unit
        or event_bucket_rule != expected_bucket_rule
    ):
        reasons.append("current_token_contract_mismatch")
    if str(row.get("capture_generation_id") or "") != generation:
        reasons.append("current_quote_generation_mismatch")
    row_time = parse_time(row.get("captured_at_utc"))
    if row_time is None:
        reasons.append("current_quote_time_mismatch")
        quote_age_seconds = None
    else:
        batch_delta = (captured_at - row_time).total_seconds()
        quote_age_seconds = (evaluated_at - row_time).total_seconds()
        if batch_delta < -1.0 or batch_delta > MAX_ATOMIC_BATCH_SPAN_SECONDS:
            reasons.append("current_quote_time_mismatch")
        if quote_age_seconds < 0 or quote_age_seconds > MAX_CURRENT_QUOTE_AGE_SECONDS:
            reasons.append("current_quote_stale")
    best_ask = number(row.get("best_ask"))
    best_bid = number(row.get("best_bid"))
    spread = number(row.get("spread"))
    computed_spread = (
        best_ask - best_bid
        if best_ask is not None and best_bid is not None
        else None
    )
    ask_depth = number(row.get("ask_depth_usd"))
    bid_depth = number(row.get("bid_depth_usd"))
    min_tick = number(row.get("min_tick"))
    order_min_size = number(row.get("order_min_size"))
    fill = row.get("fill_1usd") if isinstance(row.get("fill_1usd"), dict) else {}
    shares = number(fill.get("shares"))
    average_ask = number(fill.get("avg_price"))
    fill_cost = number(fill.get("cost_usd"))
    if (
        row.get("status") != "two_sided"
        or row.get("fetch_status") != "ok"
        or best_ask is None
        or best_bid is None
        or not 0 < best_bid <= best_ask < 1
        or spread is None
        or spread < 0
        or min_tick is None
        or min_tick <= 0
        or min_tick >= 1
        or computed_spread is None
        or abs(computed_spread - spread) > 1e-6
    ):
        reasons.append("current_two_sided_book_not_executable")
    if (
        fill.get("fully_filled") is not True
        or shares is None
        or average_ask is None
        or fill_cost is None
        or shares <= 0
        or not 0 < average_ask < 1
        or (best_ask is not None and average_ask + 1e-9 < best_ask)
        or abs(fill_cost - 1.0) > 0.01
        or abs(shares * average_ask - fill_cost) > 0.01
        or order_min_size is None
        or order_min_size <= 0
        or shares + 1e-9 < order_min_size
    ):
        reasons.append("current_entry_depth_not_fully_executable")
    if ask_depth is None or ask_depth <= 0 or bid_depth is None or bid_depth <= 0:
        reasons.append("current_book_depth_missing")
    if reasons:
        return {}, sorted(set(reasons))
    # Price arithmetic, not exchange tick size, defines the spread used by the
    # economic reserve.  A malformed tick contract must never hide a mismatch.
    spread = computed_spread

    asks_top = row.get("asks_top") if isinstance(row.get("asks_top"), list) else []
    valid_ask_prices = [
        number(level.get("price"))
        for level in asks_top
        if isinstance(level, dict) and number(level.get("price")) is not None
    ]
    if (
        not valid_ask_prices
        or abs(valid_ask_prices[0] - best_ask) > 1e-9
        or any(left > right for left, right in zip(valid_ask_prices, valid_ask_prices[1:]))
    ):
        return {}, ["current_ask_ladder_inconsistent"]
    recomputed_entry = fill_ask_levels(asks_top, fill_cost)
    if (
        recomputed_entry.get("fully_filled") is not True
        or abs((number(recomputed_entry.get("shares")) or 0.0) - shares) > 0.01
        or abs((number(recomputed_entry.get("average_ask")) or 0.0) - average_ask) > 1e-6
    ):
        return {}, ["current_entry_ladder_inconsistent"]

    bids_top = row.get("bids_top") if isinstance(row.get("bids_top"), list) else []
    valid_bid_prices = [
        number(level.get("price"))
        for level in bids_top
        if isinstance(level, dict) and number(level.get("price")) is not None
    ]
    if (
        not valid_bid_prices
        or abs(valid_bid_prices[0] - best_bid) > 1e-9
        or any(left < right for left, right in zip(valid_bid_prices, valid_bid_prices[1:]))
    ):
        return {}, ["current_bid_ladder_inconsistent"]
    exit_fill = fill_bid_levels(bids_top, shares)
    if exit_fill.get("fully_filled") is not True:
        return {}, ["current_exit_depth_not_fully_executable"]
    average_bid = number(exit_fill.get("average_bid"))
    proceeds = number(exit_fill.get("proceeds_usd"))
    observed_fee_rate = inferred_fee_rate(selected_execution)
    if (
        observed_fee_rate is None
        or abs(observed_fee_rate - CANONICAL_V12_FEE_RATE) > FEE_RATE_TOLERANCE
    ):
        return {}, ["current_fee_contract_mismatch"]
    fee_rate = CANONICAL_V12_FEE_RATE
    if average_bid is None or proceeds is None or probability is None:
        return {}, ["current_economics_inputs_incomplete"]
    stake = fill_cost
    entry_fee = taker_fee(shares, average_ask, fee_rate)
    exit_fee = taker_fee(shares, average_bid, fee_rate)
    expected_pnl = probability * shares - stake - entry_fee
    break_even = (stake + entry_fee) / shares
    immediate_pnl = proceeds - stake - entry_fee - exit_fee
    spread_cost = spread * shares
    direct_incremental_exit_cost = exit_fee + spread_cost
    implied_incremental_exit_cost = max(0.0, -immediate_pnl - entry_fee)
    switching_reserve = max(direct_incremental_exit_cost, implied_incremental_exit_cost)
    mandatory_margin = max(entry_fee + exit_fee, spread_cost)
    residual_costs = switching_reserve + mandatory_margin
    conservative_edge = expected_pnl - residual_costs
    profit_ceiling_after_costs = shares - stake - entry_fee - residual_costs
    if probability <= break_even:
        reasons.append("current_probability_edge_not_positive")
    if expected_pnl <= 0:
        reasons.append("current_after_cost_expected_pnl_not_positive")
    if conservative_edge <= 0:
        reasons.append("current_edge_does_not_cover_all_costs")
    if profit_ceiling_after_costs <= 0:
        reasons.append("current_maximum_profit_does_not_cover_reserve")
    if row_time is None or quote_age_seconds is None:
        return {}, ["current_quote_time_mismatch"]
    valid_until = row_time.timestamp() + MAX_CURRENT_QUOTE_AGE_SECONDS
    return {
        "city": event.get("city"),
        "market_unit": event_market_unit,
        "bucket_rule": event_bucket_rule,
        "capture_generation_id": generation,
        "captured_at_utc": row_time.isoformat(),
        "snapshot_captured_at_utc": captured_at.isoformat(),
        "quote_age_seconds": quote_age_seconds,
        "valid_until_utc": datetime.fromtimestamp(valid_until, tz=timezone.utc).isoformat(),
        "token_id": token_id,
        "best_ask": best_ask,
        "best_bid": best_bid,
        "average_executable_ask": average_ask,
        "average_executable_bid": average_bid,
        "shares": shares,
        "order_min_size": order_min_size,
        "stake_usd": stake,
        "ask_depth_usd": ask_depth,
        "bid_depth_usd": bid_depth,
        "spread": spread,
        "fee_rate": fee_rate,
        "entry_fee_usd": entry_fee,
        "exit_fee_usd": exit_fee,
        "expected_pnl_after_entry_costs_usd": expected_pnl,
        "break_even_probability": break_even,
        "switching_cost_reserve_usd": switching_reserve,
        "mandatory_margin_usd": mandatory_margin,
        "required_residual_costs_usd": residual_costs,
        "conservative_edge_after_all_costs_usd": conservative_edge,
        "profit_ceiling_after_all_costs_usd": profit_ceiling_after_costs,
        "source_name": weather.get("source"),
        "source_observed_at_utc": source_observed_at.isoformat() if source_observed_at else None,
        "source_age_minutes": source_age,
        "running_daily_max_c": current_running_max,
        "current_weather_probability": current_probability,
    }, sorted(set(reasons))


def candidate_gate(
    case: dict[str, Any],
    *,
    evaluated_at: datetime | None = None,
    global_health: dict[str, Any] | None = None,
    current_atomic: dict[str, Any] | None = None,
    activation_boundary: datetime | None = None,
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
        if activation_boundary is not None and selected_at < activation_boundary:
            reasons.append("selection_before_notification_activation")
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

    health = global_health or health_snapshot(evaluated_at=evaluated_at)
    if (
        health.get("topology_global") == "BROKEN"
        or health.get("signal_topology") != "PROVEN"
        or health.get("identity") != "PROVEN"
        or health.get("paper") == "BROKEN"
        or health.get("broken_checks")
    ):
        reasons.append("global_integrity_gate_not_proven")

    weather = evidence.get("weather") if isinstance(evidence.get("weather"), dict) else {}
    frozen_running_max = number(
        weather.get("hko_running_daily_max_c")
        if str(case.get("station") or "").upper() == "HKO"
        else weather.get("operational_running_daily_max_c")
    )
    current_quote, current_quote_reasons = current_atomic_quote(
        case,
        selected_quote=quote,
        selected_execution=execution,
        probability=probability,
        frozen_running_max=frozen_running_max,
        evaluated_at=evaluated_at,
        payload=current_atomic,
    )
    reasons.extend(current_quote_reasons)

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
        "current_atomic_snapshot_not_complete",
        "current_atomic_identity_or_time_missing",
        "current_atomic_snapshot_from_future",
        "current_atomic_snapshot_stale",
        "current_atomic_event_missing",
        "current_atomic_event_ambiguous",
        "current_atomic_event_generation_mismatch",
        "current_atomic_event_time_mismatch",
        "current_atomic_source_not_complete",
        "current_weather_date_not_aligned",
        "current_weather_source_stale",
        "current_weather_source_after_snapshot",
        "frozen_market_identity_mismatch",
        "weather_max_changed_after_selection",
        "current_probability_surface_incomplete",
        "current_probability_changed_after_selection",
        "selected_token_missing",
        "current_exact_token_missing",
        "current_exact_token_ambiguous",
        "current_quote_generation_mismatch",
        "current_quote_time_mismatch",
        "current_quote_stale",
        "current_two_sided_book_not_executable",
        "current_entry_depth_not_fully_executable",
        "current_book_depth_missing",
        "current_ask_ladder_inconsistent",
        "current_bid_ladder_inconsistent",
        "current_entry_ladder_inconsistent",
        "current_token_contract_mismatch",
        "current_exit_depth_not_fully_executable",
        "current_economics_inputs_incomplete",
        "current_fee_contract_mismatch",
    }
    operator_status = (
        "ПРОШЁЛ" if not reasons else
        "НАБЛЮДЕНИЕ" if evidence_reasons.intersection(reasons) else
        "ОТКЛОНЁН"
    )
    display_quote = current_quote if current_quote else {}
    return {
        "status": "PROVEN" if not reasons else "SUPPRESSED",
        "operator_status": operator_status,
        "reasons": sorted(set(reasons)),
        "station": case.get("station"),
        "market_date": case.get("market_date"),
        "side": selection.get("side"),
        "bucket_label": selection.get("bucket_label"),
        "weather_probability": display_quote.get("current_weather_probability", probability),
        "break_even_probability": display_quote.get("break_even_probability", break_even),
        "conservative_edge_probability": (
            probability - number(display_quote.get("break_even_probability", break_even))
            if probability is not None
            and number(display_quote.get("break_even_probability", break_even)) is not None
            else None
        ),
        "expected_pnl_after_entry_costs_usd": display_quote.get("expected_pnl_after_entry_costs_usd", expected_pnl),
        "average_executable_ask": display_quote.get("average_executable_ask", average_ask),
        "best_ask": display_quote.get("best_ask"),
        "best_bid": display_quote.get("best_bid", best_bid),
        "ask_depth_usd": display_quote.get("ask_depth_usd", ask_depth),
        "bid_depth_usd": display_quote.get("bid_depth_usd", bid_depth),
        "spread": display_quote.get("spread", spread),
        "entry_fee_usd": display_quote.get("entry_fee_usd", entry_fee),
        "exit_fee_usd": display_quote.get("exit_fee_usd", exit_fee),
        "spread_cost_usd": spread_cost,
        "switching_cost_reserve_usd": display_quote.get("switching_cost_reserve_usd", switching_cost_reserve),
        "direct_incremental_exit_cost_usd": direct_incremental_exit_cost,
        "implied_incremental_exit_cost_usd": implied_incremental_exit_cost,
        "mandatory_margin_usd": display_quote.get("mandatory_margin_usd", mandatory_margin),
        "required_residual_costs_usd": display_quote.get("required_residual_costs_usd", residual_costs),
        "cost_accounting_version": "single_count_execution_costs_v2",
        "profit_ceiling_after_all_costs_usd": display_quote.get("profit_ceiling_after_all_costs_usd", profit_ceiling_after_all_costs),
        "conservative_edge_after_all_costs_usd": display_quote.get("conservative_edge_after_all_costs_usd", conservative_expected_after_all_costs),
        "source_age_minutes": display_quote.get("source_age_minutes", source_age),
        "source_name": display_quote.get("source_name", weather.get("source")),
        "source_observed_at_utc": display_quote.get("source_observed_at_utc", weather.get("source_observed_at_utc")),
        "running_daily_max_c": display_quote.get("running_daily_max_c", frozen_running_max),
        "selection_capture_generation_id": capture_generation,
        "capture_generation_id": display_quote.get("capture_generation_id"),
        "current_quote_captured_at_utc": display_quote.get("captured_at_utc"),
        "current_quote_age_seconds": display_quote.get("quote_age_seconds"),
        "valid_until_utc": display_quote.get("valid_until_utc"),
        "city": display_quote.get("city"),
        "market_unit": display_quote.get("market_unit"),
        "bucket_rule": display_quote.get("bucket_rule"),
        "stake_usd": display_quote.get("stake_usd", stake),
        "shares": display_quote.get("shares", shares),
        "order_min_size": display_quote.get("order_min_size"),
        "selected_at_utc": selected_at.isoformat() if selected_at else None,
        "event_slug": case.get("event_slug") or evidence.get("event_slug"),
    }


def compact_signal(case: dict[str, Any], gate: dict[str, Any]) -> list[str]:
    event = case.get("event") if isinstance(case.get("event"), dict) else {}
    selected = event.get("single_monetary_shadow_selection") if isinstance(event.get("single_monetary_shadow_selection"), dict) else {}
    side = selected.get("side") or "?"
    bucket = selected.get("bucket_label") or "?"
    best_ask = gate.get("best_ask")
    average_ask = gate.get("average_executable_ask")
    bid = gate.get("best_bid")
    probability = gate.get("weather_probability")
    edge = gate.get("conservative_edge_probability")
    source_time = str(gate.get("source_observed_at_utc") or "NO_EVIDENCE")
    source = str(gate.get("source_name") or "NO_EVIDENCE")
    source_max = gate.get("running_daily_max_c")
    source_max_text = f"{source_max}°C" if isinstance(source_max, (int, float)) else "NO_EVIDENCE"
    identifier = str(gate.get("capture_generation_id") or "")[:8]
    selected_at = str(gate.get("selected_at_utc") or "NO_EVIDENCE")
    quote_at = str(gate.get("current_quote_captured_at_utc") or "NO_EVIDENCE")
    valid_until = str(gate.get("valid_until_utc") or "NO_EVIDENCE")
    quote_age = gate.get("current_quote_age_seconds")
    quote_age_text = f"{quote_age:.0f} сек" if isinstance(quote_age, (int, float)) else "NO_EVIDENCE"
    city = gate.get("city") or case.get("station")
    stake = gate.get("stake_usd")
    market_unit = str(gate.get("market_unit") or "?")
    bucket_display = (
        f"{bucket}°{market_unit}"
        if str(bucket).replace(".", "", 1).isdigit()
        else f"{bucket} ({market_unit})"
    )
    profit_ceiling = gate.get("profit_ceiling_after_all_costs_usd")
    residual = gate.get("required_residual_costs_usd")
    return [
        SIGNAL_HEADER,
        "Статус: ПРОШЁЛ ВСЕ ПРОВЕРКИ",
        f"ДЕЙСТВИЕ МОДЕЛИ: бумажно КУПИТЬ {side} {bucket_display}",
        f"Рынок: {city} · станция {case.get('station')} · дата {case.get('market_date')}",
        f"Корзина: {bucket_display} · правило {gate.get('bucket_rule')}",
        f"Цена: лучший ask {100*best_ask:.2f}¢ · средняя покупка на ${stake:.2f}: {100*average_ask:.2f}¢ · bid {100*bid:.2f}¢",
        f"Стакан: {quote_at} · возраст {quote_age_text} · действительно до {valid_until}",
        f"Глубина: ask ${gate['ask_depth_usd']:.2f} / bid ${gate['bid_depth_usd']:.2f} · spread {100*gate['spread']:.2f}¢ · min {gate['order_min_size']:.2f} shares",
        f"Расчёт: stake ${stake:.2f} · прогноз {100*probability:.1f}% · break-even {100*gate['break_even_probability']:.1f}%",
        f"Консервативный edge после ВСЕХ затрат: ${gate['conservative_edge_after_all_costs_usd']:+.3f}",
        f"Запас на fees+spread+switch: ${residual:.3f} · максимум после запаса ${profit_ceiling:+.3f}",
        f"Погода: {source} · max {source_max_text} · наблюдение {source_time}",
        f"Почему прошёл: паспорт и цепочка v12 PROVEN; свежий exact-token вход и выход на ${stake:.2f} исполнимы.",
        f"Модель выбрала сигнал: {selected_at}. Если средняя цена на ${stake:.2f} выше указанной, max или источник изменились — карточка недействительна.",
        "Риски: paper/shadow-модель; устойчивая прибыль не доказана; результат не гарантирован.",
        "Дальше: вручную проверяем цену до входа; система следит за max, bid/ask, глубиной и сменой корзины.",
        f"ID: {case.get('station')}|{case.get('market_date')}|{identifier}",
        "Реальный вход — только ваше решение и ваш риск. Автоматических ордеров нет.",
    ]


def health_snapshot(*, evaluated_at: datetime | None = None) -> dict[str, Any]:
    evaluated_at = (evaluated_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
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
    units = topology.get("units") if isinstance(topology.get("units"), list) else []
    by_service = {
        str(row.get("service") or ""): row
        for row in units
        if isinstance(row, dict) and row.get("service")
    }
    signal_topology_reasons: list[str] = []
    paper_generated_at = parse_time(paper.get("generated_at_utc"))
    if paper_generated_at is None:
        signal_topology_reasons.append("paper_health:generated_at_missing")
    else:
        paper_age = (evaluated_at - paper_generated_at).total_seconds()
        if paper_age < -30.0 or paper_age > MAX_TOPOLOGY_AGE_SECONDS:
            signal_topology_reasons.append("paper_health:stale_or_future")
    topology_generated_at = parse_time(topology.get("generated_at_utc"))
    if topology_generated_at is None:
        signal_topology_reasons.append("topology:generated_at_missing")
    else:
        topology_age = (evaluated_at - topology_generated_at).total_seconds()
        if topology_age < -30.0 or topology_age > MAX_TOPOLOGY_AGE_SECONDS:
            signal_topology_reasons.append("topology:stale_or_future")
    for service in sorted(REQUIRED_SIGNAL_TOPOLOGY_SERVICES):
        row = by_service.get(service)
        if row is None:
            signal_topology_reasons.append(f"{service}:missing")
            continue
        if row.get("evidence_state") != "PROVEN":
            signal_topology_reasons.append(f"{service}:not_proven")
        if row.get("last_result") != "success":
            signal_topology_reasons.append(f"{service}:last_result_not_success")
        if int(number(row.get("recent_kernel_oom_events_24h")) or 0) > 0:
            signal_topology_reasons.append(f"{service}:recent_oom")
        identities = row.get("entrypoint_identities")
        if not isinstance(identities, list) or not identities or any(
            not isinstance(item, dict) or item.get("canonical_state") != "MATCH"
            for item in identities
        ):
            signal_topology_reasons.append(f"{service}:identity_not_matched")
    return {
        "paper": paper.get("overall_status") or "NO_EVIDENCE",
        "topology_global": topology.get("status") or "NO_EVIDENCE",
        "signal_topology": (
            "PROVEN" if not signal_topology_reasons else "NO_EVIDENCE"
        ),
        "signal_topology_reasons": signal_topology_reasons,
        "identity": identity.get("status") or "NO_EVIDENCE",
        "broken_checks": sorted(broken),
    }


def baseline(previous: dict[str, Any] | None = None) -> dict[str, Any]:
    previous = previous or {}
    cases = v12_cases()
    previously_sent = {
        str(key) for key in previous.get("sent_candidate_keys") or [] if key
    }
    previously_sent.update(delivered_candidate_keys())
    previously_sent.update(guarded_candidate_keys())
    return seal_operator_state({
        "schema_version": "paper_model_signal_state_v3",
        "notification_contract": "PASSED_ACTIONABLE_PAPER_CANDIDATE_ONLY",
        "activation_boundary_utc": now_utc(),
        "updated_at_utc": now_utc(),
        "seen_v12_cases": sorted(case_id(row) for row in cases),
        "processed_candidate_case_ids": sorted(case_id(row) for row in cases),
        "sent_candidate_keys": sorted(previously_sent),
        "last_cycle_candidate_keys": [],
        "passed_candidate_count": int(previous.get("passed_candidate_count") or 0),
        "suppressed_candidate_count": int(previous.get("suppressed_candidate_count") or 0),
        "non_candidate_sections_sent": 0,
        "paper_only": True,
        "orders_sent": False,
        "risk_changed": False,
        "live_changed": False,
    })


def gate_is_retryable(gate: dict[str, Any]) -> bool:
    reasons = {str(reason) for reason in gate.get("reasons") or []}
    return bool(reasons) and reasons.issubset(RETRYABLE_NOTIFICATION_REASONS)


def build_changes(
    state: dict[str, Any],
    *,
    evaluated_at: datetime | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    evaluated_at = (evaluated_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cards: list[dict[str, Any]] = []
    evaluations: list[dict[str, Any]] = []
    new_state = dict(state)
    new_state.pop("integrity_sha256", None)
    cases = v12_cases()
    processed_value = state.get("processed_candidate_case_ids")
    processed = set(
        processed_value
        if isinstance(processed_value, list)
        else state.get("seen_v12_cases") or []
    )
    fresh = [row for row in cases if case_id(row) not in processed]
    health = health_snapshot(evaluated_at=evaluated_at)
    current_atomic = read_json(OUT / "atomic_probability_passport" / "latest.json")
    activation_boundary = parse_time(state.get("activation_boundary_utc"))
    sent_keys = {
        str(key) for key in state.get("sent_candidate_keys") or [] if key
    }
    sent_keys.update(delivered_candidate_keys())
    sent_keys.update(guarded_candidate_keys())
    cycle_candidate_keys: list[str] = []
    terminal_case_ids = set(processed)
    pending_case_ids: set[str] = set()
    suppressed = 0
    for row in fresh:
        identity = case_id(row)
        gate = candidate_gate(
            row,
            evaluated_at=evaluated_at,
            global_health=health,
            current_atomic=current_atomic,
            activation_boundary=activation_boundary,
        )
        semantic_key = semantic_candidate_key(row, gate)
        telegram_allowed = gate["status"] == "PROVEN" and semantic_key not in sent_keys
        evaluation_reasons = list(gate["reasons"])
        if gate["status"] == "PROVEN" and semantic_key in sent_keys:
            evaluation_reasons.append("semantic_candidate_already_notified")
        retry_pending = gate["status"] != "PROVEN" and gate_is_retryable(gate)
        evaluation = {
            "evaluated_at_utc": now_utc(),
            "case_id": identity,
            "operator_status": gate["operator_status"],
            "notification_class": "PASSED_ACTIONABLE_PAPER_CANDIDATE",
            "semantic_candidate_key": semantic_key,
            "telegram_allowed": telegram_allowed,
            "reasons": sorted(set(evaluation_reasons)),
            "retry_pending": retry_pending,
            "station": gate["station"],
            "market_date": gate["market_date"],
            "side": gate["side"],
            "bucket_label": gate["bucket_label"],
            "capture_generation_id": gate["capture_generation_id"],
            "selection_capture_generation_id": gate.get(
                "selection_capture_generation_id"
            ),
            "current_quote_captured_at_utc": gate.get(
                "current_quote_captured_at_utc"
            ),
            "valid_until_utc": gate.get("valid_until_utc"),
            "conservative_edge_after_all_costs_usd": gate.get(
                "conservative_edge_after_all_costs_usd"
            ),
            "paper_only": True,
            "orders_sent": False,
            "risk_changed": False,
            "live_changed": False,
        }
        evaluations.append(evaluation)
        if telegram_allowed:
            text = "Polymeteo model signal\n\n" + "\n".join(compact_signal(row, gate))
            validate_signal_only_message(text)
            cards.append({
                "candidate_key": semantic_key,
                "case_id": identity,
                "case": row,
                "text": text,
            })
            cycle_candidate_keys.append(semantic_key)
            pending_case_ids.add(identity)
        else:
            suppressed += 1
            if retry_pending:
                pending_case_ids.add(identity)
            else:
                terminal_case_ids.add(identity)
    new_state["seen_v12_cases"] = sorted(case_id(row) for row in cases)
    new_state["processed_candidate_case_ids"] = sorted(terminal_case_ids)
    new_state["pending_candidate_case_ids"] = sorted(pending_case_ids)
    new_state["passed_candidate_count"] = int(state.get("passed_candidate_count") or 0)
    new_state["suppressed_candidate_count"] = int(
        state.get("suppressed_candidate_count") or 0
    ) + suppressed
    new_state["sent_candidate_keys"] = sorted(sent_keys)
    new_state["last_cycle_candidate_keys"] = cycle_candidate_keys
    new_state["notification_contract"] = "PASSED_ACTIONABLE_PAPER_CANDIDATE_ONLY"
    new_state["non_candidate_sections_sent"] = 0
    new_state["updated_at_utc"] = now_utc()
    return cards, seal_operator_state(new_state), evaluations


def consume_candidate_state(
    state: dict[str, Any],
    *,
    candidate_key: str,
    identity: str,
) -> dict[str, Any]:
    result = dict(state)
    result.pop("integrity_sha256", None)
    sent = {str(key) for key in result.get("sent_candidate_keys") or [] if key}
    sent.add(candidate_key)
    processed = {
        str(key) for key in result.get("processed_candidate_case_ids") or [] if key
    }
    processed.add(identity)
    pending = {
        str(key) for key in result.get("pending_candidate_case_ids") or [] if key
    }
    pending.discard(identity)
    result["sent_candidate_keys"] = sorted(sent)
    result["processed_candidate_case_ids"] = sorted(processed)
    result["pending_candidate_case_ids"] = sorted(pending)
    result["passed_candidate_count"] = int(result.get("passed_candidate_count") or 0) + 1
    result["updated_at_utc"] = now_utc()
    return seal_operator_state(result)


def refresh_signal_card(
    card: dict[str, Any],
    *,
    state: dict[str, Any],
    evaluated_at: datetime | None = None,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    evaluated_at = (evaluated_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    case = card["case"]
    gate = candidate_gate(
        case,
        evaluated_at=evaluated_at,
        global_health=health_snapshot(evaluated_at=evaluated_at),
        current_atomic=read_json(OUT / "atomic_probability_passport" / "latest.json"),
        activation_boundary=parse_time(state.get("activation_boundary_utc")),
    )
    candidate_key = semantic_candidate_key(case, gate)
    if (
        gate.get("status") != "PROVEN"
        or candidate_key != card.get("candidate_key")
        or candidate_key in delivered_candidate_keys()
        or candidate_key in guarded_candidate_keys()
    ):
        return None, gate
    text = "Polymeteo model signal\n\n" + "\n".join(compact_signal(case, gate))
    validate_signal_only_message(text)
    return {
        "candidate_key": candidate_key,
        "case_id": card["case_id"],
        "case": case,
        "text": text,
    }, gate


def deliver(
    text: str,
    kind: str,
    sender: Callable[[str], dict[str, Any]],
    *,
    candidate_keys: list[str],
) -> dict[str, Any]:
    validate_signal_only_message(text)
    response = sender(text[:MAX_MESSAGE])
    result = response.get("result") if isinstance(response.get("result"), dict) else {}
    append_jsonl(JOURNAL, {"recorded_at_utc": now_utc(), "kind": kind, "notification_class": "PASSED_ACTIONABLE_PAPER_CANDIDATE", "candidate_keys": sorted(set(candidate_keys)), "message_sha256": stable_hash(text), "telegram_ok": response.get("ok") is True, "message_id": result.get("message_id"), "paper_only": True, "orders_sent": False, "risk_changed": False, "live_changed": False})
    return response


def guarded_deliver(
    text: str,
    *,
    candidate_keys: list[str],
    sender: Callable[[str], dict[str, Any]] = send_telegram,
    preflight: Callable[[], None] = probe_telegram_route,
) -> dict[str, Any]:
    """Deliver at most once after a definite, message-free route preflight."""

    validate_signal_only_message(text)
    preflight()
    write_delivery_guard("attempting", text, candidate_keys)
    try:
        response = deliver(
            text,
            "paper_model_entry_signal",
            sender,
            candidate_keys=candidate_keys,
        )
    except Exception as exc:
        write_delivery_guard(
            "delivery_unknown",
            text,
            candidate_keys,
            f"{type(exc).__name__}:delivery_not_retried",
        )
        raise
    write_delivery_guard("accepted", text, candidate_keys)
    return response


def main() -> int:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--initialize", action="store_true")
    group.add_argument("--test", action="store_true")
    group.add_argument("--send", action="store_true")
    group.add_argument("--dry-run", action="store_true")
    group.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    if args.initialize:
        state = baseline(read_json(STATE))
        write_operator_state(state)
        print(json.dumps({"status": "initialized", "real_send": False}, sort_keys=True))
        return 0
    if not notifications_enabled():
        raise RuntimeError("POLYMETEO_OPERATOR_NOTIFICATIONS_ENABLED is not true")
    state = load_operator_state()
    if not state:
        raise RuntimeError("operator digest must be initialized before delivery")
    if args.test:
        print(json.dumps({"status": "test_send_disabled_signal_only", "sent": 0, "real_send": False}, sort_keys=True))
        return 0
    cards, new_state, evaluations = build_changes(state)
    if args.dry_run or args.preview:
        print(json.dumps({
            "status": "preview" if args.preview else "dry_run",
            "real_send": False,
            "notification_contract": "PASSED_ACTIONABLE_PAPER_CANDIDATE_ONLY",
            "telegram_candidate_cards": len(cards),
            "evaluated_candidates": len(evaluations),
            "passed_and_allowed": sum(row["telegram_allowed"] is True for row in evaluations),
            "observations": sum(row["operator_status"] == "НАБЛЮДЕНИЕ" for row in evaluations),
            "rejected": sum(row["operator_status"] == "ОТКЛОНЁН" for row in evaluations),
            "rendered_preview": ([card["text"] for card in cards] if args.preview and cards else None),
        }, ensure_ascii=False, sort_keys=True))
        return 0
    for evaluation in evaluations:
        append_jsonl(EVALUATION_JOURNAL, evaluation)
    write_operator_state(new_state)
    if not cards:
        print(json.dumps({"status": "no_change", "sent": 0}, sort_keys=True))
        return 0
    sent = 0
    current_state = new_state
    for card in cards:
        # getChat proves the exact configured recipient without emitting a
        # message.  Re-price only after that network round trip so the card
        # cannot cross the boundary with an already-expired quote.
        probe_telegram_route()
        refreshed, gate = refresh_signal_card(card, state=current_state)
        if refreshed is None:
            append_jsonl(EVALUATION_JOURNAL, {
                "evaluated_at_utc": now_utc(),
                "case_id": card["case_id"],
                "phase": "pre_send_revalidation",
                "telegram_allowed": False,
                "reasons": gate.get("reasons") or ["candidate_already_delivered_or_guarded"],
                "paper_only": True,
                "orders_sent": False,
                "risk_changed": False,
                "live_changed": False,
            })
            if not gate_is_retryable(gate):
                processed = set(current_state.get("processed_candidate_case_ids") or [])
                processed.add(card["case_id"])
                pending = set(current_state.get("pending_candidate_case_ids") or [])
                pending.discard(card["case_id"])
                current_state = dict(current_state)
                current_state.pop("integrity_sha256", None)
                current_state["processed_candidate_case_ids"] = sorted(processed)
                current_state["pending_candidate_case_ids"] = sorted(pending)
                current_state = write_operator_state(current_state)
            continue
        try:
            guarded_deliver(
                refreshed["text"],
                candidate_keys=[refreshed["candidate_key"]],
                preflight=lambda: None,
            )
        except Exception:
            # Once the durable attempt record exists, the Telegram outcome may
            # be ambiguous.  Consume only this card; later cards remain pending.
            if refreshed["candidate_key"] in guarded_candidate_keys():
                current_state = consume_candidate_state(
                    current_state,
                    candidate_key=refreshed["candidate_key"],
                    identity=refreshed["case_id"],
                )
                write_operator_state(current_state)
            raise
        current_state = consume_candidate_state(
            current_state,
            candidate_key=refreshed["candidate_key"],
            identity=refreshed["case_id"],
        )
        write_operator_state(current_state)
        sent += 1
    print(json.dumps({"status": "model_signals_processed", "sent": sent, "candidate_cards": len(cards)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
