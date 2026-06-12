import math
from typing import Dict, Optional, Tuple, Union

from forecast.project_weather import clamp_probability, estimate_market_probability


Number = Union[int, float]


def classify_contract_position(
    contract_key: Union[str, Number],
    predicted_temp: Optional[Number] = None,
) -> str:
    parsed = parse_contract_key(contract_key)
    if parsed is None or predicted_temp is None:
        return "unknown"

    operator, threshold = parsed
    predicted_temp = float(predicted_temp)

    if operator == "exceed":
        return "upper_tail"
    if operator == "below":
        return "lower_tail"

    if threshold >= predicted_temp + 0.35:
        return "upper_tail"
    if threshold <= predicted_temp - 0.35:
        return "lower_tail"
    return "core"


def parse_contract_key(key: Union[str, Number]) -> Optional[Tuple[str, float]]:
    raw = str(key).strip().replace("°C", "")
    if not raw:
        return None

    try:
        if raw.startswith("≥"):
            return ("exceed", float(raw[1:]))
        if raw.startswith("≤"):
            return ("below", float(raw[1:]))
        return ("exact", float(raw))
    except (TypeError, ValueError):
        return None


def contract_anchor_temperature(key: Union[str, Number]) -> Optional[float]:
    parsed = parse_contract_key(key)
    if parsed is None:
        return None

    operator, threshold = parsed
    if operator == "exact":
        return float(threshold)
    if operator == "exceed":
        return float(threshold) + 0.5
    return float(threshold) - 0.5


def coerce_market_probability(price_or_odds: Optional[Number]) -> Optional[float]:
    if price_or_odds is None:
        return None

    try:
        value = float(price_or_odds)
    except (TypeError, ValueError):
        return None

    if value <= 0:
        return None

    # Gamma API обычно даёт YES-price в диапазоне 0..1, но поддержим и decimal odds.
    probability = value if value <= 1.0 else 1.0 / value
    return clamp_probability(probability)


def summarize_market_alignment(
    live_odds: Dict[Union[str, Number], Number],
    predicted_temp: Optional[Number],
    predicted_outcome: Optional[Union[str, Number]] = None,
) -> Optional[Dict[str, Union[str, float]]]:
    if not live_odds or predicted_temp is None:
        return None

    predicted_temp = float(predicted_temp)
    favorite_label = None
    favorite_prob = None
    implied_weighted = 0.0
    implied_total = 0.0

    for key, raw_price in live_odds.items():
        prob = coerce_market_probability(raw_price)
        anchor = contract_anchor_temperature(key)
        if prob is None or anchor is None:
            continue
        implied_weighted += prob * anchor
        implied_total += prob
        if favorite_prob is None or prob > favorite_prob:
            favorite_label = str(key)
            favorite_prob = float(prob)

    if favorite_label is None or favorite_prob is None or implied_total <= 0:
        return None

    implied_temp = implied_weighted / implied_total
    predicted_anchor = (
        contract_anchor_temperature(predicted_outcome) if predicted_outcome is not None else predicted_temp
    )
    favorite_anchor = contract_anchor_temperature(favorite_label)
    if predicted_anchor is None or favorite_anchor is None:
        return None

    diff_c = float(predicted_anchor) - float(favorite_anchor)
    if abs(diff_c) < 0.25:
        relation = "same"
    elif diff_c > 0:
        relation = "we_higher"
    else:
        relation = "market_higher"

    return {
        "favorite_label": favorite_label,
        "favorite_prob": round(float(favorite_prob), 4),
        "favorite_anchor_temp": round(float(favorite_anchor), 2),
        "implied_temp": round(float(implied_temp), 2),
        "predicted_anchor_temp": round(float(predicted_anchor), 2),
        "predicted_temp": round(float(predicted_temp), 2),
        "diff_c": round(float(diff_c), 2),
        "relation": relation,
    }


def forecast_uncertainty_c(
    confidence: Optional[Number],
    model_spread: Optional[Number] = None,
    hours_to_peak: Optional[Number] = None,
    locked: bool = False,
) -> float:
    confidence = float(confidence or 0.0)
    uncertainty = 2.25 - min(95.0, max(0.0, confidence)) / 48.0

    if model_spread is not None:
        uncertainty += min(2.2, max(0.0, float(model_spread))) * 0.45

    if hours_to_peak is not None:
        hours_to_peak = max(0.0, float(hours_to_peak))
        if hours_to_peak <= 1.0:
            uncertainty -= 0.15
        elif hours_to_peak >= 4.0:
            uncertainty += 0.2

    if locked:
        uncertainty *= 0.7

    return min(2.8, max(0.45, uncertainty))


def estimate_contract_yes_probability(
    predicted_temp: Number,
    contract_key: Union[str, Number],
    confidence: Optional[Number],
    model_spread: Optional[Number] = None,
    hours_to_peak: Optional[Number] = None,
    locked: bool = False,
) -> Optional[float]:
    parsed = parse_contract_key(contract_key)
    if parsed is None:
        return None

    operator, threshold = parsed
    uncertainty = forecast_uncertainty_c(
        confidence=confidence,
        model_spread=model_spread,
        hours_to_peak=hours_to_peak,
        locked=locked,
    )

    if operator == "exact":
        return estimate_market_probability(
            float(predicted_temp),
            "range",
            (threshold - 0.5, threshold + 0.5),
            uncertainty_c=uncertainty,
        )

    return estimate_market_probability(
        float(predicted_temp),
        operator,
        threshold,
        uncertainty_c=uncertainty,
    )


def contract_distance_to_boundary(predicted_temp: Number, contract_key: Union[str, Number]) -> Optional[float]:
    parsed = parse_contract_key(contract_key)
    if parsed is None:
        return None

    operator, threshold = parsed
    predicted_temp = float(predicted_temp)

    if operator == "exact":
        return 0.5 - abs(predicted_temp - threshold)
    if operator == "exceed":
        return predicted_temp - threshold
    return threshold - predicted_temp


def compute_market_edge_signal(
    live_odds: Dict[Union[str, Number], Number],
    predicted_temp: Number,
    confidence: Number,
    model_spread: Optional[Number] = None,
    hours_to_peak: Optional[Number] = None,
    locked: bool = False,
) -> Optional[Dict[str, float]]:
    if not live_odds or predicted_temp is None:
        return None

    base_min_edge = 0.06 if float(confidence) < 75 else 0.05
    best_signal = None

    for key, raw_price in live_odds.items():
        market_prob = coerce_market_probability(raw_price)
        parsed = parse_contract_key(key)
        our_prob = estimate_contract_yes_probability(
            predicted_temp=predicted_temp,
            contract_key=key,
            confidence=confidence,
            model_spread=model_spread,
            hours_to_peak=hours_to_peak,
            locked=locked,
        )
        if market_prob is None or our_prob is None or parsed is None:
            continue

        boundary_margin = contract_distance_to_boundary(predicted_temp, key)
        if boundary_margin is None:
            continue
        operator, _ = parsed

        min_edge = base_min_edge
        if abs(boundary_margin) < 0.2:
            min_edge += 0.03
        elif abs(boundary_margin) < 0.5:
            min_edge += 0.01

        if operator == "exact" and boundary_margin < 0.08 and float(confidence) < 85 and not locked:
            continue
        if operator != "exact" and abs(boundary_margin) < 0.15 and float(confidence) < 80 and not locked:
            continue

        edge_pct = our_prob - market_prob
        action = "BUY" if edge_pct > 0 else "SELL"
        signal_strength = abs(edge_pct)

        if signal_strength < min_edge:
            continue
        if float(confidence) < 58 and signal_strength < 0.12:
            continue

        candidate = {
            "contract_label": str(key),
            "threshold": str(key),
            "edge_pct": edge_pct,
            "action": action,
            "our_prob": our_prob,
            "market_prob": market_prob,
            "boundary_margin": boundary_margin,
        }

        if best_signal is None or signal_strength > abs(best_signal["edge_pct"]):
            best_signal = candidate

    return best_signal


def compute_temperature_market_opportunities(
    live_odds: Dict[Union[str, Number], Number],
    predicted_temp: Number,
    confidence: Number,
    model_spread: Optional[Number] = None,
    hours_to_peak: Optional[Number] = None,
    locked: bool = False,
    safety_priority: int = 0,
    max_items: int = 4,
) -> Dict[str, object]:
    """Find underpriced exact-temperature buckets around the forecast distribution."""
    if not live_odds or predicted_temp is None or safety_priority >= 3:
        return {"items": [], "summary": "нет условий для поиска value"}

    predicted_temp = float(predicted_temp)
    confidence = float(confidence or 0.0)
    items = []
    exact_probs = []

    for key, raw_price in live_odds.items():
        parsed = parse_contract_key(key)
        market_prob = coerce_market_probability(raw_price)
        if parsed is None or market_prob is None:
            continue

        operator, threshold = parsed
        our_prob = estimate_contract_yes_probability(
            predicted_temp=predicted_temp,
            contract_key=key,
            confidence=confidence,
            model_spread=model_spread,
            hours_to_peak=hours_to_peak,
            locked=locked,
        )
        if our_prob is None:
            continue

        edge = our_prob - market_prob
        boundary_margin = contract_distance_to_boundary(predicted_temp, key)
        distance = abs(threshold - predicted_temp)

        if operator == "exact":
            exact_probs.append((str(key), market_prob, our_prob, edge, distance))

        # Tail/value mode is mostly useful for exact adjacent buckets.
        if operator != "exact":
            continue
        if market_prob >= 0.22:
            continue
        if market_prob < 0.003:
            continue
        if our_prob < 0.06:
            continue
        if edge < 0.055:
            continue
        if distance > 2.2 and not locked:
            continue
        if confidence < 62 and edge < 0.10:
            continue

        if distance <= 0.75:
            kind = "core_value"
            label = "рядом с базовым прогнозом"
        elif threshold > predicted_temp:
            kind = "upper_tail"
            label = "верхний хвост"
        else:
            kind = "lower_tail"
            label = "нижний хвост"

        strength = edge
        if market_prob <= 0.08 and edge >= 0.08:
            strength += 0.03
        if distance <= 1.4:
            strength += 0.02

        items.append(
            {
                "contract_label": str(key),
                "kind": kind,
                "label": label,
                "market_prob": market_prob,
                "our_prob": our_prob,
                "edge_pct": edge,
                "boundary_margin": boundary_margin,
                "distance": distance,
                "score": strength,
            }
        )

    items.sort(key=lambda item: item["score"], reverse=True)
    items = items[:max_items]

    favorites = sorted(exact_probs, key=lambda row: row[1], reverse=True)[:2]
    favorite_text = ", ".join(f"{label} {market_prob:.0%}" for label, market_prob, *_ in favorites)
    if items:
        summary = "есть недооценённые соседние исходы"
    elif favorite_text:
        summary = f"рынок сконцентрирован в фаворитах: {favorite_text}"
    else:
        summary = "нет явного value по соседним исходам"

    return {
        "items": items,
        "favorites": [
            {
                "contract_label": label,
                "market_prob": market_prob,
                "our_prob": our_prob,
                "edge_pct": edge,
            }
            for label, market_prob, our_prob, edge, _ in favorites
        ],
        "summary": summary,
    }


def format_market_opportunity_lines(opportunity_info: Optional[Dict], detailed: bool = False) -> list:
    if not opportunity_info:
        return []

    items = opportunity_info.get("items") or []
    favorites = opportunity_info.get("favorites") or []
    lines = []

    if favorites:
        fav_text = " | ".join(
            f"{item['contract_label']} {item['market_prob']:.0%}"
            for item in favorites[:2]
        )
        lines.append(f"🎯 Фавориты рынка: {fav_text}")

    if not items:
        if detailed and opportunity_info.get("summary"):
            lines.append(f"💎 Value по краям: {opportunity_info['summary']}")
        return lines

    lines.append("💎 Недооценённые исходы:")
    limit = 3 if detailed else 2
    for item in items[:limit]:
        edge_pct = int(round(float(item["edge_pct"]) * 100))
        market_pct = int(round(float(item["market_prob"]) * 100))
        our_pct = int(round(float(item["our_prob"]) * 100))
        tier = classify_market_opportunity_tier(item)
        lines.append(
            f"• {item['contract_label']}°C: рынок {market_pct}%, наш риск {our_pct}% "
            f"(edge {edge_pct:+d}%) — {item['label']} | {tier}"
        )
    return lines


def classify_market_opportunity_tier(item: Dict) -> str:
    """Classify how aggressive an opportunity is for quick decisioning."""
    edge = float(item.get("edge_pct") or 0.0)
    our_prob = float(item.get("our_prob") or 0.0)
    kind = str(item.get("kind") or "")

    if (kind == "core_value" and edge >= 0.08 and our_prob >= 0.24) or (edge >= 0.10 and our_prob >= 0.30):
        return "CORE"
    if edge >= 0.07 and our_prob >= 0.14:
        return "MODERATE"
    return "AGGRESSIVE"


def compute_contract_edge(
    contract_key: Union[str, Number],
    market_price: Number,
    predicted_temp: Number,
    confidence: Number,
    model_spread: Optional[Number] = None,
    hours_to_peak: Optional[Number] = None,
    locked: bool = False,
) -> Optional[Dict[str, float]]:
    market_prob = coerce_market_probability(market_price)
    our_prob = estimate_contract_yes_probability(
        predicted_temp=predicted_temp,
        contract_key=contract_key,
        confidence=confidence,
        model_spread=model_spread,
        hours_to_peak=hours_to_peak,
        locked=locked,
    )
    boundary_margin = contract_distance_to_boundary(predicted_temp, contract_key)

    if market_prob is None or our_prob is None or boundary_margin is None:
        return None

    return {
        "contract_label": str(contract_key),
        "market_prob": market_prob,
        "our_prob": our_prob,
        "edge_pct": our_prob - market_prob,
        "boundary_margin": boundary_margin,
        "action": "BUY" if our_prob >= market_prob else "SELL",
    }


def compute_trade_decision(
    edge_info: Optional[Dict],
    confidence: Optional[Number],
    predicted_temp: Optional[Number] = None,
    anomaly_info: Optional[Dict] = None,
    consensus_info: Optional[Dict] = None,
    nowcast_info: Optional[Dict] = None,
    factors: Optional[Dict] = None,
    boundary_risk_info: Optional[Dict] = None,
    day_state_info: Optional[Dict] = None,
) -> Dict[str, object]:
    confidence = float(confidence or 0.0)
    factors = factors or {}

    if not edge_info:
        return {
            "decision": "NO_TRADE",
            "label": "NO TRADE",
            "reason": "рынок сейчас не даёт явного перевеса",
            "score": 0.0,
        }

    edge = float(edge_info.get("edge_pct", 0.0))
    boundary_margin = abs(float(edge_info.get("boundary_margin", 0.0)))
    anomaly_rarity = (anomaly_info or {}).get("rarity")
    consensus_status = (consensus_info or {}).get("status")
    consensus_score = float((consensus_info or {}).get("score", 0.5))
    nowcast_status = (nowcast_info or {}).get("status")
    nowcast_reasons = list((nowcast_info or {}).get("reasons") or [])
    external_nowcast_confirmed = any("внешн" in str(reason).lower() for reason in nowcast_reasons)
    boundary_risk_status = (boundary_risk_info or {}).get("status")
    day_state = str((day_state_info or {}).get("state") or "")
    trading_bias = str((day_state_info or {}).get("trading_bias") or "")
    contract_position = classify_contract_position(
        (edge_info or {}).get("contract_label") or (edge_info or {}).get("threshold") or "",
        predicted_temp=predicted_temp,
    )
    upper_tail_buy = edge_info.get("action") == "BUY" and contract_position == "upper_tail"

    fragility = 0
    if confidence < 70:
        fragility += 1
    if boundary_margin < 0.2:
        fragility += 2
    elif boundary_margin < 0.5:
        fragility += 1
    if consensus_status in ("local_hotspot", "local_cool_bias", "mixed"):
        fragility += 2
    if factors.get("ts_penalty", 0) < -1.0:
        fragility += 2
    if factors.get("rain_penalty", 0) < -0.5:
        fragility += 1
    if abs(factors.get("sea_breeze_penalty", 0.0)) >= 1.0:
        fragility += 1
    if nowcast_status == "high":
        fragility += 3
    elif nowcast_status == "medium":
        fragility += 1
    if boundary_risk_status == "high":
        fragility += 3
    elif boundary_risk_status == "medium":
        fragility += 2
    if upper_tail_buy and trading_bias == "avoid_upper_tail":
        fragility += 2
    elif upper_tail_buy and trading_bias == "cancel_upper_tail":
        fragility += 4

    support = 0
    if confidence >= 85:
        support += 2
    elif confidence >= 75:
        support += 1
    if edge >= 0.12:
        support += 2
    elif edge >= 0.07:
        support += 1
    if consensus_score >= 0.8:
        support += 2
    elif consensus_score >= 0.65:
        support += 1
    if anomaly_rarity in ("very_warm", "very_cold"):
        support += 1
    if upper_tail_buy and trading_bias == "support_upper_tail":
        support += 2
    elif upper_tail_buy and trading_bias == "wait":
        support -= 1

    score = support - fragility
    anti_upper_neighbor_guard_active = False
    anti_upper_neighbor_guard_level = "none"
    anti_upper_neighbor_guard_reason = ""
    if upper_tail_buy:
        if day_state in {"PEAK_LOCKED", "PAST_PEAK"}:
            anti_upper_neighbor_guard_active = True
            anti_upper_neighbor_guard_level = "hard"
            anti_upper_neighbor_guard_reason = "пик уже выбран, верхний хвост/сосед без нового raw/WU подтверждения запрещён"
        elif day_state in {"STALLING", "UNSTABLE"} and boundary_risk_status in {"high", "medium"}:
            anti_upper_neighbor_guard_active = True
            anti_upper_neighbor_guard_level = "hard"
            anti_upper_neighbor_guard_reason = "день тормозится у границы, верхний сосед должен сначала подтвердиться raw/WU"
        elif boundary_risk_status == "high" and trading_bias in {"avoid_upper_tail", "cancel_upper_tail", "wait"}:
            anti_upper_neighbor_guard_active = True
            anti_upper_neighbor_guard_level = "hard"
            anti_upper_neighbor_guard_reason = "верхний сосед рядом с границей и не поддержан режимом дня"
        elif boundary_risk_status == "high" or trading_bias in {"avoid_upper_tail", "cancel_upper_tail"}:
            anti_upper_neighbor_guard_active = True
            anti_upper_neighbor_guard_level = "soft"
            anti_upper_neighbor_guard_reason = "верхний сосед требует дополнительного подтверждения"

    if edge < 0.05:
        decision = "NO_TRADE"
        reason = "эдж слишком маленький"
    elif score >= 3:
        decision = "BUY"
        reason = "есть перевес и сценарий выглядит достаточно устойчивым"
    elif score >= 1:
        decision = "WAIT"
        reason = "перевес есть, но сценарий пока лучше перепроверить"
    else:
        decision = "NO_TRADE"
        reason = "сценарий слишком хрупкий для входа"

    if decision == "BUY" and nowcast_status == "high" and external_nowcast_confirmed:
        decision = "NO_TRADE"
        reason = "внешний nowcast подтверждает высокий риск поломки сценария"
        score = min(score, 0)
    elif anti_upper_neighbor_guard_active and anti_upper_neighbor_guard_level == "hard":
        decision = "NO_TRADE"
        reason = anti_upper_neighbor_guard_reason
        score = min(score, 0)
    elif upper_tail_buy and day_state == "UNSTABLE":
        decision = "NO_TRADE"
        reason = (day_state_info or {}).get("summary") or "день нестабилен, верхний хвост слишком легко ломается"
        score = min(score, 0)
    elif upper_tail_buy and day_state == "PEAK_LOCKED":
        decision = "NO_TRADE"
        reason = "день уже почти закрыт, брать верхний хвост поздно"
        score = min(score, 0)
    elif upper_tail_buy and day_state == "STALLING" and decision == "BUY":
        decision = "WAIT"
        reason = "день замедляется, верхний хвост лучше подтвердить ещё одним апдейтом"
        score = min(score, 1)
    elif upper_tail_buy and day_state == "ACCELERATING" and decision == "WAIT" and edge >= 0.07 and confidence >= 72:
        decision = "BUY"
        reason = "день ещё разгоняется, верхний хвост пока остаётся живым"
        score = max(score, 3)
    elif decision == "BUY" and boundary_risk_status == "high":
        decision = "WAIT"
        reason = (boundary_risk_info or {}).get("summary") or "поздний пограничный сценарий слишком хрупкий для агрессивного входа"
        score = min(score, 1)
    elif decision == "WAIT" and boundary_risk_status == "high":
        reason = (boundary_risk_info or {}).get("summary") or "поздний пограничный сценарий остаётся хрупким"

    if edge_info.get("action") == "SELL" and decision == "BUY":
        decision = "REDUCE"
        reason = "рынок скорее переоценён, агрессивный вход не нужен"

    return {
        "decision": decision,
        "label": decision.replace("_", " "),
        "reason": reason,
        "score": score,
        "contract_position": contract_position,
        "day_state": day_state or None,
        "anti_upper_neighbor_guard_active": bool(anti_upper_neighbor_guard_active),
        "anti_upper_neighbor_guard_level": anti_upper_neighbor_guard_level,
        "anti_upper_neighbor_guard_reason": anti_upper_neighbor_guard_reason,
    }


def compute_late_day_boundary_risk(
    predicted_temp: Optional[Number],
    current_temp: Optional[Number],
    day_max: Optional[Number],
    hours_to_peak: Optional[Number],
    confidence: Optional[Number],
    factors: Optional[Dict] = None,
    edge_info: Optional[Dict] = None,
) -> Dict[str, object]:
    factors = factors or {}
    if predicted_temp is None or day_max is None:
        return {"status": "low", "score": 0.0, "summary": "", "reasons": []}

    predicted_temp = float(predicted_temp)
    day_max = float(day_max)
    current_temp = float(current_temp) if current_temp is not None else None
    confidence = float(confidence or 0.0)
    hours_to_peak = float(hours_to_peak) if hours_to_peak is not None else None

    upper_boundary = math.floor(day_max) + 0.5
    if day_max >= upper_boundary:
        upper_boundary += 1.0
    gap_to_next_bucket = round(max(0.0, upper_boundary - day_max), 2)

    reasons = []
    score = 0.0
    late_window = hours_to_peak is not None and hours_to_peak <= 1.5
    post_peak = hours_to_peak is not None and hours_to_peak <= 0.0
    precip_drag = float(factors.get("rain_penalty", 0.0)) <= -0.5 or float(factors.get("ts_penalty", 0.0)) <= -1.0
    cooling_from_max = current_temp is not None and (day_max - current_temp) >= 0.5
    raw_boundary_margin = (edge_info or {}).get("boundary_margin")
    boundary_margin = abs(float(raw_boundary_margin)) if raw_boundary_margin is not None else None
    soft_boundary = boundary_margin is not None and boundary_margin <= 0.6

    if gap_to_next_bucket <= 0.5:
        score += 1.0
        reasons.append(f"до следующего верхнего бакета всего {gap_to_next_bucket:.1f}°C")
    if late_window:
        score += 1.0
        reasons.append("день в поздней фазе и сценарий может сломаться одним поздним апдейтом")
    if precip_drag:
        score += 1.0
        reasons.append("осадки/конвективный штраф делают late-day сценарий рваным")
    if cooling_from_max:
        score += 1.0
        reasons.append(f"текущая T уже ниже day_max на {day_max - current_temp:.1f}°C")
    if soft_boundary:
        score += 1.0
        reasons.append("торговый контракт сам по себе близок к границе исхода")
    if post_peak and confidence < 85:
        score += 0.5
        reasons.append("после расчётного пика уверенность уже не должна быть агрессивной")

    if score >= 3.0:
        status = "high"
    elif score >= 2.0:
        status = "medium"
    else:
        status = "low"

    summary = ""
    if status == "high":
        summary = "поздний пограничный сценарий: соседний верхний бакет всё ещё жив, лучше не входить агрессивно"
    elif status == "medium":
        summary = "поздний пограничный сценарий остаётся хрупким, нужен запас по бакету"

    return {
        "status": status,
        "score": round(score, 2),
        "summary": summary,
        "gap_to_next_bucket": gap_to_next_bucket,
        "reasons": reasons[:4],
    }
