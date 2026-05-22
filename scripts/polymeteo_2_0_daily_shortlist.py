#!/usr/bin/env python3
"""Build the daily YES/NO/WAIT/do-not-touch shortlist.

This is the human-facing Strategy/Risk shortlist. It condenses today's shadow
desk, city radar, and historical validation rulebook into a compact operator
queue. It does not place orders, size trades, or alter live BUY/WAIT/NO.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from core.time_oracle import TimeOracle  # noqa: E402
from project_thermal_core import DAY_STATE_JSON, DRY_RUN_FEATURE_LOG_JSONL, annotate_rows  # noqa: E402
from scripts.polymeteo_2_0_no_strategy_replay import safe_float  # noqa: E402


TODAY_DESK_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_today_strategy_desk.json"
CITY_RADAR_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_city_trust_radar.json"
VALIDATION_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_no_avoid_validation.json"
ANTI_BAD_YES_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_anti_bad_yes_performance.json"
YES_LR_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_yes_lr_radar.json"
ALL_CITY_NO_PROBE_JSON = BASE_DIR / "reports" / "analysis" / "all_city_no_probe_scanner.json"
EDGE_RADAR_REGIME_JSON = BASE_DIR / "reports" / "analysis" / "edge_radar_regime_miner.json"
EDGE_RADAR_WATCHLIST_JSON = BASE_DIR / "reports" / "analysis" / "edge_radar_watchlist_candidates.json"
THERMAL_CORE_CANDIDATES_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_candidate_generator.json"
THERMAL_CORE_LIVE_REVIEW_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_live_review.json"
THERMAL_CORE_LIVE_CORRIDOR_JSON = BASE_DIR / "reports" / "analysis" / "thermal_core_live_corridor.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_daily_shortlist.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_daily_shortlist.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default
    return payload if isinstance(payload, type(default)) else default


def current_market_local_date(icao: Any, *, now: Optional[datetime] = None) -> Optional[str]:
    code = str(icao or "").strip().upper()
    if not code:
        return None
    current = now or datetime.now(timezone.utc)
    try:
        return TimeOracle.get_local_time(code, now_utc=current).date().isoformat()
    except Exception:
        return None


def is_current_market_day(row: Mapping[str, Any], *, now: Optional[datetime] = None) -> bool:
    local_date = str(row.get("local_date") or "").strip()
    current_date = current_market_local_date(row.get("icao"), now=now)
    return bool(local_date and current_date and local_date == current_date)


def pct(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    if abs(parsed) <= 1.0:
        parsed *= 100.0
    return f"{parsed:.0f}%"


def format_entry_command(row: Mapping[str, Any]) -> Optional[str]:
    side = str(row.get("side") or "").upper()
    if side not in {"YES", "NO"}:
        return None
    bucket = row.get("bucket_c")
    if bucket is None:
        return None
    price = safe_float(row.get("no_price") if side == "NO" else row.get("yes_probability"))
    if price is None:
        return None
    local_date = str(row.get("local_date") or "").strip()
    date_part = f" {local_date}" if local_date else ""
    return f"/entry {row.get('icao')} {bucket} {side} {price:.3f} 1{date_part}"


def edge_radar_watchlist_index(payload: Mapping[str, Any]) -> Dict[str, List[Mapping[str, Any]]]:
    rows = payload.get("regime_rows") if isinstance(payload.get("regime_rows"), list) else []
    output: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        if row.get("recommendation") != "shadow_watchlist":
            continue
        icao = str(row.get("icao") or "").upper()
        if not icao or icao == "ALL":
            continue
        output[icao].append(row)
    return output


def apply_edge_radar_watchlist(row: Dict[str, Any], index: Mapping[str, Sequence[Mapping[str, Any]]]) -> Dict[str, Any]:
    matches = list(index.get(str(row.get("icao") or "").upper(), []))
    if not matches:
        row.setdefault("edge_radar_watchlist", False)
        row.setdefault("edge_radar_labels", [])
        return row
    labels = []
    for match in matches[:6]:
        labels.append(
            "|".join(
                [
                    str(match.get("strategy") or ""),
                    str(match.get("scope") or ""),
                    str(match.get("edge_band") or ""),
                    str(match.get("market_prob_band") or ""),
                    str(match.get("boundary_band") or ""),
                    str(match.get("confidence_band") or ""),
                ]
            )
        )
    row["edge_radar_watchlist"] = True
    row["edge_radar_labels"] = labels
    row["edge_radar_recommendation"] = "shadow_watchlist"
    row["edge_radar_best_win_rate"] = max(
        [safe_float(match.get("win_rate")) or 0.0 for match in matches],
        default=0.0,
    )
    row["edge_radar_best_closed"] = max(
        [int(match.get("closed") or 0) for match in matches],
        default=0,
    )
    return row


def yes_lr_shortlist_row(row: Mapping[str, Any], *, current_only: bool = True) -> Optional[Dict[str, Any]]:
    state = str(row.get("yes_lr_state") or "")
    if state not in {"YES_HOT", "YES_NEXT"}:
        return None
    if current_only and not is_current_market_day(row):
        return None
    bucket = row.get("bucket_c")
    price = safe_float(row.get("market_probability"))
    if bucket is None or price is None:
        return None

    edge = safe_float(row.get("edge_pp")) or 0.0
    is_hot = state == "YES_HOT"
    output = {
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city") or row.get("icao"),
        "local_date": row.get("local_date"),
        "bucket_c": bucket,
        "side": "YES" if is_hot else "WAIT",
        "operator_action": "YES LR HOT" if is_hot else "YES LR NEXT: сбор фактов",
        "confidence": "high" if is_hot else "medium",
        "priority": "high" if is_hot else "medium",
        "priority_score": edge,
        "rule_match": "YES_LR_HOT" if is_hot else "YES_LR_NEXT",
        "rule_beneficial_rate": None,
        "memory_mode": None,
        "memory_confidence": None,
        "memory_saved": None,
        "memory_wrong": None,
        "memory_saved_rate": None,
        "window_type": row.get("window_type"),
        "regime": row.get("regime") or row.get("day_state"),
        "yes_probability": price,
        "no_price": None,
        "edge_pct": edge,
        "city_status": "search_yes" if is_hot else "wait",
        "trust_level": "medium",
        "strategy": "YES LR",
        "strategy_code": "YES_LR",
        "yes_lr_state": state,
        "yes_lr_micro_allowed": bool(row.get("yes_lr_micro_allowed")) and is_hot,
        "reason": (
            f"YES LR breakout: model {pct(row.get('model_probability'))}, "
            f"market {pct(row.get('market_probability'))}, edge {edge:.1f}pp"
            if is_hot
            else "YES LR next-bucket setup: копим closeout, не live"
        ),
        "polymarket_url": row.get("polymarket_url"),
    }
    output["entry_command"] = format_entry_command(output)
    return output


def radar_index(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Mapping[str, Any]]:
    return {str(row.get("icao") or "").upper(): row for row in rows if row.get("icao")}


def context_key(row: Mapping[str, Any]) -> Tuple[str, str, str]:
    return (
        str(row.get("action") or row.get("desk_action") or "").strip(),
        str(row.get("window_type") or "").strip(),
        str(row.get("regime") or "").strip(),
    )


def rule_contexts(validation_payload: Mapping[str, Any]) -> Dict[Tuple[str, str, str], Mapping[str, Any]]:
    rulebook = validation_payload.get("rulebook") if isinstance(validation_payload.get("rulebook"), Mapping) else {}
    rules = rulebook.get("context_rules") if isinstance(rulebook.get("context_rules"), list) else []
    output: Dict[Tuple[str, str, str], Mapping[str, Any]] = {}
    for rule in rules:
        if not isinstance(rule, Mapping):
            continue
        key = (
            str(rule.get("action") or ""),
            str(rule.get("window_type") or ""),
            str(rule.get("regime") or ""),
        )
        output[key] = rule
    return output


def city_anti_bad_yes_memory(anti_bad_yes_payload: Mapping[str, Any]) -> Dict[str, Mapping[str, Any]]:
    summary = anti_bad_yes_payload.get("summary") if isinstance(anti_bad_yes_payload.get("summary"), Mapping) else {}
    rows = summary.get("by_city") if isinstance(summary.get("by_city"), list) else []
    return {
        str(row.get("icao") or "").upper(): row
        for row in rows
        if isinstance(row, Mapping) and row.get("icao")
    }


def usable_city_memory(row: Mapping[str, Any], memory_by_city: Mapping[str, Mapping[str, Any]]) -> Optional[Mapping[str, Any]]:
    """Return a conservative city-memory rule for anti-bad-YES -> NO review.

    This is intentionally stricter than the report label. `avoid_yes` can be a
    useful warning without being a tradable NO, so we only promote when the city
    has repeated saved cases, low harm, and a valid current NO price.
    """
    icao = str(row.get("icao") or "").upper()
    memory = memory_by_city.get(icao)
    if not memory:
        return None

    confidence = str(memory.get("avoid_yes_confidence") or "").lower()
    saved = int(memory.get("saved") or 0)
    wrong = int(memory.get("wrong") or 0)
    total = int(memory.get("total") or 0)
    saved_rate = safe_float(memory.get("saved_rate")) or 0.0
    if confidence != "high":
        return None
    if total < 7 or saved < 5:
        return None
    if saved_rate < 0.50:
        return None
    if wrong > max(1, saved // 4):
        return None
    no_price = safe_float(row.get("no_price"))
    if no_price is None or not (0.20 <= no_price <= 0.85):
        return None
    return memory


def row_window_regime(row: Mapping[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    model = row.get("model_context") if isinstance(row.get("model_context"), Mapping) else {}
    replay = row.get("replay") if isinstance(row.get("replay"), Mapping) else {}
    window = row.get("window_type") or replay.get("window_type") or model.get("window_type")
    regime = row.get("regime") or replay.get("regime") or model.get("regime")
    return (str(window) if window else None, str(regime) if regime else None)


def no_rule_match(row: Mapping[str, Any], rules: Mapping[Tuple[str, str, str], Mapping[str, Any]]) -> Optional[Mapping[str, Any]]:
    window, regime = row_window_regime(row)
    if not window or not regime:
        return None
    return rules.get(("NO_candidate_shadow", window, regime))


def avoid_rule_match(row: Mapping[str, Any], rules: Mapping[Tuple[str, str, str], Mapping[str, Any]]) -> Optional[Mapping[str, Any]]:
    window, regime = row_window_regime(row)
    if not window or not regime:
        return None
    return rules.get(("avoid_yes", window, regime))


def classify_desk_row(
    row: Mapping[str, Any],
    *,
    city_radar: Mapping[str, Any],
    rules: Mapping[Tuple[str, str, str], Mapping[str, Any]],
    memory_by_city: Mapping[str, Mapping[str, Any]],
) -> Dict[str, Any]:
    priority = str(row.get("priority") or "low")
    edge = safe_float(row.get("edge_pct")) or 0.0
    no_price = safe_float(row.get("no_price"))
    yes_probability = safe_float(row.get("yes_probability"))
    desk_action = str(row.get("desk_action") or row.get("operator_action") or "")
    model = row.get("model_context") if isinstance(row.get("model_context"), Mapping) else {}
    model_disagreement = str(model.get("model_disagreement_status") or "")
    city_status = str(city_radar.get("city_status") or row.get("city_status") or "")
    no_rule = no_rule_match(row, rules)
    avoid_rule = avoid_rule_match(row, rules)
    city_memory = usable_city_memory(row, memory_by_city)

    if desk_action in {"NO micro-probe", "YES LR micro-probe"}:
        is_yes = desk_action.startswith("YES")
        side = "YES" if is_yes else "NO"
        confidence = "high" if priority == "high" else "medium"
        price_note = yes_probability if is_yes else no_price
        return {
            "side": side,
            "operator_action": desk_action,
            "confidence": confidence,
            "rule_match": "dry_run_micro_probe",
            "rule_beneficial_rate": None,
            "memory_mode": None,
            "memory_confidence": None,
            "memory_saved": None,
            "memory_wrong": None,
            "memory_saved_rate": None,
            "reason": (
                f"current live quote micro-probe: edge {edge:.1f}pp; "
                f"entry {pct(price_note)}; trust {row.get('trust_level') or 'n/a'}"
            ),
            "yes_probability": yes_probability,
            "no_price": no_price,
        }

    reason_parts: List[str] = []
    if edge:
        reason_parts.append(f"edge {edge:.1f}pp против YES")
    if no_price is not None:
        reason_parts.append(f"NO цена {pct(no_price)}")
    if model_disagreement:
        reason_parts.append(f"модели: {model_disagreement}")
    if no_rule:
        reason_parts.append(f"историческое NO правило {no_rule.get('beneficial_rate')}")
    elif avoid_rule:
        reason_parts.append(f"историческое avoid правило {avoid_rule.get('beneficial_rate')}")
    elif city_memory:
        reason_parts.append(
            "память города: avoid спасал "
            f"{city_memory.get('saved')}/{int(city_memory.get('saved') or 0) + int(city_memory.get('wrong') or 0)}"
        )
    else:
        reason_parts.append("нет сильного T-window правила")

    if no_rule and priority in {"high", "medium"}:
        side = "NO"
        action = "NO review first"
        confidence = "high"
    elif city_memory and priority == "high" and edge <= -15.0:
        side = "NO"
        action = "NO review: city memory"
        confidence = "high"
    elif priority == "high" and city_status == "search_no" and edge <= -20 and no_price is not None and 0.2 <= no_price <= 0.85:
        side = "NO"
        action = "NO review"
        confidence = "medium"
    elif avoid_rule or (priority in {"high", "medium"} and edge <= -10):
        side = "WAIT"
        action = "WAIT / avoid bad YES"
        confidence = "medium"
    elif priority == "low":
        side = "DO_NOT_TOUCH"
        action = "не трогать"
        confidence = "low"
    else:
        side = "WAIT"
        action = "ждать подтверждения"
        confidence = "low"

    if model_disagreement == "major_disagreement" and not no_rule:
        side = "WAIT" if side == "NO" else side
        action = "WAIT: конфликт моделей"
        confidence = "low"

    return {
        "side": side,
        "operator_action": action,
        "confidence": confidence,
        "rule_match": "NO" if no_rule else "city_avoid_memory" if city_memory else "avoid_yes" if avoid_rule else "none",
        "rule_beneficial_rate": (no_rule or avoid_rule or city_memory or {}).get("beneficial_rate")
        or (city_memory or {}).get("saved_rate"),
        "memory_mode": "anti_bad_yes_city_memory" if city_memory else None,
        "memory_confidence": (city_memory or {}).get("avoid_yes_confidence"),
        "memory_saved": (city_memory or {}).get("saved"),
        "memory_wrong": (city_memory or {}).get("wrong"),
        "memory_saved_rate": (city_memory or {}).get("saved_rate"),
        "reason": "; ".join(reason_parts[:4]),
        "yes_probability": yes_probability,
        "no_price": no_price,
    }


def build_rows(
    *,
    desk_rows: Sequence[Mapping[str, Any]],
    radar_rows: Sequence[Mapping[str, Any]],
    validation_payload: Mapping[str, Any],
    anti_bad_yes_payload: Optional[Mapping[str, Any]] = None,
    yes_lr_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    all_city_no_probe_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    edge_radar_watchlist_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    thermal_core_candidate_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    thermal_core_live_review_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    thermal_core_live_corridor_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    edge_radar_regime_payload: Optional[Mapping[str, Any]] = None,
    current_only: bool = False,
) -> List[Dict[str, Any]]:
    radar = radar_index(radar_rows)
    rules = rule_contexts(validation_payload)
    memory_by_city = city_anti_bad_yes_memory(anti_bad_yes_payload or {})
    edge_radar_index = edge_radar_watchlist_index(edge_radar_regime_payload or {})
    output: List[Dict[str, Any]] = []
    seen_cities = set()
    seen_trade_keys = set()
    for row in desk_rows:
        if current_only and not is_current_market_day(row):
            continue
        icao = str(row.get("icao") or "").upper()
        city_radar = radar.get(icao, {})
        klass = classify_desk_row(row, city_radar=city_radar, rules=rules, memory_by_city=memory_by_city)
        window, regime = row_window_regime(row)
        is_micro_probe = str(row.get("desk_action") or row.get("operator_action") or "") in {
            "NO micro-probe",
            "YES LR micro-probe",
        }
        seen_cities.add(icao)
        if klass["side"] in {"NO", "YES", "WAIT"}:
            seen_trade_keys.add((icao, row.get("local_date"), row.get("bucket_c"), klass["side"]))
        item = {
                "icao": icao,
                "city": row.get("city") or city_radar.get("city") or icao,
                "local_date": row.get("local_date"),
                "bucket_c": row.get("bucket_c"),
                "side": klass["side"],
                "operator_action": klass["operator_action"],
                "confidence": klass["confidence"],
                "priority": row.get("priority"),
                "priority_score": row.get("priority_score"),
                "rule_match": klass["rule_match"],
                "rule_beneficial_rate": klass["rule_beneficial_rate"],
                "memory_mode": klass["memory_mode"],
                "memory_confidence": klass["memory_confidence"],
                "memory_saved": klass["memory_saved"],
                "memory_wrong": klass["memory_wrong"],
                "memory_saved_rate": klass["memory_saved_rate"],
                "window_type": window,
                "regime": regime,
                "yes_probability": klass["yes_probability"],
                "no_price": klass["no_price"],
                "edge_pct": row.get("edge_pct"),
                "city_status": city_radar.get("city_status") or row.get("city_status"),
                "trust_level": (
                    row.get("trust_level")
                    if is_micro_probe and row.get("trust_level")
                    else city_radar.get("trust_level") or row.get("trust_level")
                ),
                "strategy": row.get("strategy"),
                "strategy_code": row.get("strategy_code"),
                "yes_lr_state": row.get("yes_lr_state"),
                "yes_lr_micro_allowed": row.get("yes_lr_micro_allowed"),
                "reason": klass["reason"],
                "polymarket_url": row.get("polymarket_url"),
            }
        item["entry_command"] = format_entry_command(item)
        output.append(apply_edge_radar_watchlist(item, edge_radar_index))

    for row in yes_lr_rows or []:
        if current_only and not is_current_market_day(row):
            continue
        item = yes_lr_shortlist_row(row, current_only=current_only)
        if item is None:
            continue
        trade_key = (
            item.get("icao"),
            item.get("local_date"),
            item.get("bucket_c"),
            item.get("side"),
        )
        if trade_key in seen_trade_keys:
            continue
        seen_trade_keys.add(trade_key)
        seen_cities.add(str(item.get("icao") or "").upper())
        output.append(item)

    for row in all_city_no_probe_rows or []:
        if not row.get("scanner_live_eligible"):
            continue
        trade_key = (
            str(row.get("icao") or "").upper(),
            row.get("local_date"),
            row.get("bucket_c"),
            "NO",
        )
        if trade_key in seen_trade_keys:
            continue
        seen_trade_keys.add(trade_key)
        seen_cities.add(str(row.get("icao") or "").upper())
        item = dict(row)
        item["source"] = "all_city_no_probe_scanner"
        item["entry_command"] = format_entry_command(item)
        output.append(apply_edge_radar_watchlist(item, edge_radar_index))

    for row in thermal_core_candidate_rows or []:
        if current_only and not is_current_market_day(row):
            continue
        side = str(row.get("side") or "").upper()
        if side not in {"YES", "NO", "WAIT"}:
            continue
        trade_key = (
            str(row.get("icao") or "").upper(),
            row.get("local_date"),
            row.get("bucket_c"),
            side,
        )
        if trade_key in seen_trade_keys:
            continue
        seen_trade_keys.add(trade_key)
        seen_cities.add(str(row.get("icao") or "").upper())
        item = dict(row)
        item["source"] = "thermal_core_candidate_generator"
        item.setdefault("no_auto_execution", True)
        item["entry_command"] = format_entry_command(item)
        output.append(apply_edge_radar_watchlist(item, edge_radar_index))

    for row in thermal_core_live_review_rows or []:
        if current_only and not is_current_market_day(row):
            continue
        if row.get("thermal_core_live_review_verdict") != "operator_review":
            continue
        side = str(row.get("side") or "").upper()
        trade_key = (
            str(row.get("icao") or "").upper(),
            row.get("local_date"),
            row.get("bucket_c"),
            side,
        )
        previous_index = next(
            (
                index
                for index, existing in enumerate(output)
                if (
                    str(existing.get("icao") or "").upper(),
                    existing.get("local_date"),
                    existing.get("bucket_c"),
                    str(existing.get("side") or "").upper(),
                )
                == trade_key
            ),
            None,
        )
        item = dict(row)
        item["source"] = "thermal_core_live_review"
        item["confidence"] = "high"
        item["priority"] = "high"
        item["operator_action"] = "THERMAL CORE OPERATOR REVIEW"
        item.setdefault("no_auto_execution", True)
        item["entry_command"] = format_entry_command(item)
        item = apply_edge_radar_watchlist(item, edge_radar_index)
        if previous_index is not None:
            output[previous_index] = item
        elif trade_key not in seen_trade_keys:
            seen_trade_keys.add(trade_key)
            seen_cities.add(str(row.get("icao") or "").upper())
            output.append(item)

    for row in thermal_core_live_corridor_rows or []:
        if current_only and not is_current_market_day(row):
            continue
        if row.get("thermal_core_corridor_decision") != "pass_live_corridor":
            continue
        if not row.get("scanner_live_eligible"):
            continue
        side = str(row.get("side") or "").upper()
        if side not in {"NO", "YES"}:
            continue
        trade_key = (
            str(row.get("icao") or "").upper(),
            row.get("local_date"),
            row.get("bucket_c"),
            side,
        )
        previous_index = next(
            (
                index
                for index, existing in enumerate(output)
                if (
                    str(existing.get("icao") or "").upper(),
                    existing.get("local_date"),
                    existing.get("bucket_c"),
                    str(existing.get("side") or "").upper(),
                )
                == trade_key
            ),
            None,
        )
        item = dict(row)
        label = str(item.get("thermal_core_label") or "")
        item["source"] = "thermal_core_live_corridor"
        item["confidence"] = "high"
        item["priority"] = "high"
        if label == "confirmed_bucket_lag" and side == "YES":
            item["operator_action"] = "THERMAL CORE live corridor: printed bucket lag YES"
            item["rule_match"] = "thermal_core_live_corridor_confirmed_bucket_lag"
        else:
            item["operator_action"] = "THERMAL CORE live corridor: post-peak upper NO"
            item["rule_match"] = "thermal_core_live_corridor_post_peak_upper_NO"
        item["city_status"] = item.get("city_status") or "thermal_core_live_corridor"
        item["trust_level"] = item.get("trust_level") or "medium"
        item["reason"] = item.get("thermal_core_corridor_reason") or item.get("reason")
        item["no_price"] = item.get("no_price") or item.get("thermal_core_corridor_price")
        item["yes_price"] = item.get("yes_price") or item.get("thermal_core_corridor_price")
        item["price"] = item.get("price") or item.get("thermal_core_corridor_price")
        item["entry_command"] = format_entry_command(item)
        item = apply_edge_radar_watchlist(item, edge_radar_index)
        if previous_index is not None:
            output[previous_index] = item
        elif trade_key not in seen_trade_keys:
            seen_trade_keys.add(trade_key)
            seen_cities.add(str(row.get("icao") or "").upper())
            output.append(item)

    for row in edge_radar_watchlist_rows or []:
        if current_only and not is_current_market_day(row):
            continue
        trade_key = (
            str(row.get("icao") or "").upper(),
            row.get("local_date"),
            row.get("bucket_c"),
            "WAIT",
        )
        if trade_key in seen_trade_keys:
            continue
        seen_trade_keys.add(trade_key)
        seen_cities.add(str(row.get("icao") or "").upper())
        item = dict(row)
        item["side"] = "WAIT"
        item["operator_action"] = item.get("operator_action") or "EDGE RADAR bucket watch"
        item["entry_command"] = None
        output.append(apply_edge_radar_watchlist(item, edge_radar_index))

    for row in radar_rows:
        icao = str(row.get("icao") or "").upper()
        if not icao or icao in seen_cities:
            continue
        if row.get("city_status") == "search_yes":
            side = "YES"
            action = "YES watch"
        elif row.get("city_status") == "herbie_dangerous":
            side = "DO_NOT_TOUCH"
            action = "не трогать: Herbie опасен"
        else:
            side = "WAIT"
            action = "ждать"
        item = {
                "icao": icao,
                "city": row.get("city") or icao,
                "local_date": None,
                "bucket_c": None,
                "side": side,
                "operator_action": action,
                "confidence": row.get("trust_level") or "low",
                "priority": "radar",
                "priority_score": None,
                "rule_match": "none",
                "rule_beneficial_rate": None,
                "window_type": None,
                "regime": None,
                "yes_probability": None,
                "no_price": None,
                "edge_pct": None,
                "city_status": row.get("city_status"),
                "trust_level": row.get("trust_level"),
                "reason": row.get("comment") or "нет текущего desk-кандидата",
                "polymarket_url": None,
                "entry_command": None,
            }
        output.append(apply_edge_radar_watchlist(item, edge_radar_index))

    side_rank = {"NO": 0, "YES": 1, "WAIT": 2, "DO_NOT_TOUCH": 3}
    confidence_rank = {"high": 0, "medium": 1, "low": 2}
    priority_rank = {"high": 0, "medium": 1, "low": 2, "radar": 3}
    return sorted(
        output,
        key=lambda item: (
            side_rank.get(str(item.get("side")), 9),
            confidence_rank.get(str(item.get("confidence")), 9),
            priority_rank.get(str(item.get("priority")), 9),
            -float(item.get("priority_score") or 0.0),
            str(item.get("icao") or ""),
            float(item.get("bucket_c") or -999),
        ),
    )


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    by_side = {
        side: sum(1 for row in rows if row.get("side") == side)
        for side in ["NO", "YES", "WAIT", "DO_NOT_TOUCH"]
    }
    top = [
        {
            "side": row.get("side"),
            "icao": row.get("icao"),
            "bucket_c": row.get("bucket_c"),
            "confidence": row.get("confidence"),
            "action": row.get("operator_action"),
            "entry_command": row.get("entry_command"),
        }
        for row in rows[:8]
    ]
    return {
        "rows": len(rows),
        "by_side": by_side,
        "edge_radar_watchlist": sum(1 for row in rows if row.get("edge_radar_watchlist")),
        "thermal_core_labels": {
            label: sum(1 for row in rows if row.get("thermal_core_label") == label)
            for label in sorted({str(row.get("thermal_core_label") or "unknown") for row in rows})
        },
        "thermal_core_permissions": {
            permission: sum(1 for row in rows if row.get("thermal_core_trade_permission") == permission)
            for permission in sorted(
                {str(row.get("thermal_core_trade_permission") or "unknown") for row in rows}
            )
        },
        "no_count": by_side.get("NO", 0),
        "yes_count": by_side.get("YES", 0),
        "wait_count": by_side.get("WAIT", 0),
        "do_not_touch_count": by_side.get("DO_NOT_TOUCH", 0),
        "top": top,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 Daily Shortlist",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This is a daily operator shortlist, not execution.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By side: `{summary.get('by_side')}`",
        f"- Thermal core labels: `{summary.get('thermal_core_labels')}`",
        "",
        "## Shortlist",
        "",
        "| Side | City | Bucket | Action | Conf | Rule | Thermal | YES | NO | Edge | Entry | Why |",
        "|---|---|---:|---|---|---|---|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        bucket = "" if row.get("bucket_c") is None else row.get("bucket_c")
        lines.append(
            f"| {row.get('side')} | {row.get('city')} / {row.get('icao')} | {bucket} | "
            f"{row.get('operator_action')} | {row.get('confidence')} | {row.get('rule_match')} | "
            f"{row.get('thermal_core_label') or ''} | "
            f"{pct(row.get('yes_probability'))} | {pct(row.get('no_price'))} | {row.get('edge_pct')} | "
            f"`{row.get('entry_command') or ''}` | "
            f"{row.get('reason')} |"
        )
    lines.extend(
        [
            "",
            "## Reading",
            "",
            "- `NO`: first manual inspection queue; still needs live market/weather check.",
            "- `YES`: only watch-list unless future reports prove a strong YES branch.",
            "- `WAIT`: monitor, do not force a trade.",
            "- `DO_NOT_TOUCH`: training/noise, skip unless the setup materially changes.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_daily_shortlist(
    *,
    today_desk_json: Path = TODAY_DESK_JSON,
    city_radar_json: Path = CITY_RADAR_JSON,
    validation_json: Path = VALIDATION_JSON,
    anti_bad_yes_json: Path = ANTI_BAD_YES_JSON,
    yes_lr_json: Path = YES_LR_JSON,
    all_city_no_probe_json: Path = ALL_CITY_NO_PROBE_JSON,
    edge_radar_regime_json: Path = EDGE_RADAR_REGIME_JSON,
    edge_radar_watchlist_json: Path = EDGE_RADAR_WATCHLIST_JSON,
    thermal_core_candidates_json: Path = THERMAL_CORE_CANDIDATES_JSON,
    thermal_core_live_review_json: Path = THERMAL_CORE_LIVE_REVIEW_JSON,
    thermal_core_live_corridor_json: Path = THERMAL_CORE_LIVE_CORRIDOR_JSON,
    feature_log_jsonl: Path = DRY_RUN_FEATURE_LOG_JSONL,
    day_state_json: Path = DAY_STATE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    desk_payload = read_json(today_desk_json, {})
    radar_payload = read_json(city_radar_json, {})
    validation_payload = read_json(validation_json, {})
    anti_bad_yes_payload = read_json(anti_bad_yes_json, {})
    yes_lr_payload = read_json(yes_lr_json, {})
    all_city_no_probe_payload = read_json(all_city_no_probe_json, {})
    edge_radar_regime_payload = read_json(edge_radar_regime_json, {})
    edge_radar_watchlist_payload = read_json(edge_radar_watchlist_json, {})
    thermal_core_candidates_payload = read_json(thermal_core_candidates_json, {})
    thermal_core_live_review_payload = read_json(thermal_core_live_review_json, {})
    thermal_core_live_corridor_payload = read_json(thermal_core_live_corridor_json, {})
    rows = build_rows(
        desk_rows=desk_payload.get("rows") if isinstance(desk_payload.get("rows"), list) else [],
        radar_rows=radar_payload.get("rows") if isinstance(radar_payload.get("rows"), list) else [],
        validation_payload=validation_payload,
        anti_bad_yes_payload=anti_bad_yes_payload,
        yes_lr_rows=yes_lr_payload.get("rows") if isinstance(yes_lr_payload.get("rows"), list) else [],
        all_city_no_probe_rows=(
            all_city_no_probe_payload.get("rows")
            if isinstance(all_city_no_probe_payload.get("rows"), list)
            else []
        ),
        edge_radar_watchlist_rows=(
            edge_radar_watchlist_payload.get("rows")
            if isinstance(edge_radar_watchlist_payload.get("rows"), list)
            else []
        ),
        thermal_core_candidate_rows=(
            thermal_core_candidates_payload.get("rows")
            if isinstance(thermal_core_candidates_payload.get("rows"), list)
            else []
        ),
        thermal_core_live_review_rows=(
            thermal_core_live_review_payload.get("rows")
            if isinstance(thermal_core_live_review_payload.get("rows"), list)
            else []
        ),
        thermal_core_live_corridor_rows=(
            thermal_core_live_corridor_payload.get("rows")
            if isinstance(thermal_core_live_corridor_payload.get("rows"), list)
            else []
        ),
        edge_radar_regime_payload=edge_radar_regime_payload,
        current_only=True,
    )
    rows = annotate_rows(rows, feature_log_jsonl=feature_log_jsonl, day_state_json=day_state_json)
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "today_strategy_desk": str(today_desk_json),
            "city_trust_radar": str(city_radar_json),
            "historical_no_avoid_validation": str(validation_json),
            "anti_bad_yes_performance": str(anti_bad_yes_json),
            "yes_lr_radar": str(yes_lr_json),
            "all_city_no_probe_scanner": str(all_city_no_probe_json),
            "edge_radar_regime_miner": str(edge_radar_regime_json),
            "edge_radar_watchlist_candidates": str(edge_radar_watchlist_json),
            "thermal_core_candidate_generator": str(thermal_core_candidates_json),
            "thermal_core_live_review": str(thermal_core_live_review_json),
            "thermal_core_live_corridor": str(thermal_core_live_corridor_json),
            "thermal_core_feature_log": str(feature_log_jsonl),
            "thermal_core_day_state": str(day_state_json),
        },
        "summary": summarize(rows),
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_daily_shortlist()
    summary = payload.get("summary") or {}
    print(
        "daily_shortlist "
        f"rows={summary.get('rows')} "
        f"sides={summary.get('by_side')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
