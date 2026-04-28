from typing import Callable, Dict, List


def get_live_odds_snapshot(state: Dict, icao: str, fetch_live_odds: Callable, force: bool = True) -> Dict:
    live_odds = (state.get(icao) or {}).get("live_odds") or {}
    if live_odds:
        return live_odds
    try:
        fetch_live_odds(icao, force=force)
    except Exception:
        return {}
    return (state.get(icao) or {}).get("live_odds") or {}


def build_market_scan_rows(
    stations: Dict,
    state: Dict,
    get_forecast_decision: Callable,
    get_trading_context: Callable,
    compute_temperature_market_opportunities: Callable,
    fetch_live_odds: Callable,
) -> List[Dict]:
    ranked_rows = []
    for icao in stations:
        st = state.get(icao, {})
        forecast_decision = get_forecast_decision(icao)
        predicted = (forecast_decision or {}).get("final_max")
        confidence = (forecast_decision or {}).get("confidence")
        if confidence is None:
            confidence = st.get("confidence")

        live_odds = get_live_odds_snapshot(state, icao, fetch_live_odds, force=True)
        if not live_odds or predicted is None or confidence is None:
            continue

        ctx = get_trading_context(icao) or {}
        opportunity_info = compute_temperature_market_opportunities(
            live_odds=live_odds,
            predicted_temp=predicted,
            confidence=confidence,
            model_spread=ctx.get("model_spread"),
            hours_to_peak=ctx.get("hours_to_peak"),
            locked=bool(ctx.get("locked")),
            safety_priority=int((st.get("last_safety_audit") or {}).get("max_priority") or 0),
        )
        items = opportunity_info.get("items") or []
        if not items:
            continue

        ranked_rows.append(
            {
                "icao": icao,
                "name": stations[icao].get("name", icao),
                "predicted": float(predicted),
                "confidence": float(confidence),
                "summary": opportunity_info.get("summary"),
                "top_item": items[0],
                "items": items,
            }
        )

    ranked_rows.sort(key=lambda row: float(row["top_item"].get("score", 0.0)), reverse=True)
    return ranked_rows
