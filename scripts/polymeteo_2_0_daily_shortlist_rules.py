"""Pure row classification helpers for ``polymeteo_2_0_daily_shortlist``.

These helpers classify and annotate shortlist rows. They do not read/write
files, alter runner paths, or touch live/order state.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from scripts.polymeteo_2_0_daily_shortlist_io import is_current_market_day
from scripts.polymeteo_2_0_daily_shortlist_outputs import pct
from scripts.polymeteo_2_0_no_strategy_replay import safe_float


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
