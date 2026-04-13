import json
import re
import urllib.parse
from dataclasses import dataclass, field
from datetime import date
from typing import Callable, Dict, Iterable, List, Optional

from project_runtime import fetch_text


GAMMA_API_BASE = "https://gamma-api.polymarket.com"


@dataclass
class PolymarketOutcome:
    label: str
    yes_price: Optional[float]
    raw_title: str
    token_id: Optional[str] = None


@dataclass
class PolymarketWeatherSnapshot:
    slug: str
    event_url: str
    title: str = ""
    active: Optional[bool] = None
    closed: Optional[bool] = None
    volume: Optional[float] = None
    liquidity: Optional[float] = None
    outcomes: Dict[str, float] = field(default_factory=dict)
    outcome_rows: List[PolymarketOutcome] = field(default_factory=list)
    source: str = "gamma"
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return not self.error and bool(self.outcomes)


def make_weather_slug(city_slug: str, target_date: date) -> str:
    month = target_date.strftime("%B").lower()
    return f"highest-temperature-in-{city_slug}-on-{month}-{target_date.day}-{target_date.year}"


def normalize_temperature_outcome(title: str) -> str:
    raw = str(title or "").strip()
    low = raw.lower().replace("°c", "").replace("degrees celsius", "").strip()
    match = re.search(r"-?\d+", low)

    if "or below" in low or "or lower" in low or "or less" in low:
        return f"≤{match.group(0)}" if match else raw
    if "or higher" in low or "or above" in low or "or more" in low:
        return f"≥{match.group(0)}" if match else raw
    if match and re.fullmatch(r"\s*-?\d+\s*", low):
        return match.group(0)
    if match and "c" not in low:
        return match.group(0)
    return raw


def _json_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []
    return []


def _safe_float(value) -> Optional[float]:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except Exception:
        return None


def decode_gamma_events(raw: str) -> List[dict]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except Exception:
        return []
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    if isinstance(data, dict):
        if isinstance(data.get("events"), list):
            return [item for item in data["events"] if isinstance(item, dict)]
        return [data]
    return []


def extract_weather_snapshot(events: Iterable[dict], slug: str) -> PolymarketWeatherSnapshot:
    snapshot = PolymarketWeatherSnapshot(
        slug=slug,
        event_url=f"https://polymarket.com/event/{slug}",
    )

    events = list(events or [])
    if not events:
        snapshot.error = "event_not_found"
        return snapshot

    event = events[0]
    snapshot.title = event.get("title") or event.get("question") or ""
    snapshot.active = event.get("active")
    snapshot.closed = event.get("closed")
    snapshot.volume = _safe_float(event.get("volume") or event.get("volumeNum"))
    snapshot.liquidity = _safe_float(event.get("liquidity") or event.get("liquidityNum"))

    markets = event.get("markets") or []
    if not isinstance(markets, list) or not markets:
        snapshot.error = "markets_not_found"
        return snapshot

    for market in markets:
        if not isinstance(market, dict):
            continue
        title = (
            market.get("groupItemTitle")
            or market.get("question")
            or market.get("title")
            or market.get("slug")
            or ""
        )
        label = normalize_temperature_outcome(title)
        outcomes = _json_list(market.get("outcomes"))
        prices = _json_list(market.get("outcomePrices"))
        token_ids = _json_list(market.get("clobTokenIds") or market.get("tokenIds"))

        yes_price = None
        if "Yes" in outcomes:
            yes_idx = outcomes.index("Yes")
            yes_price = _safe_float(prices[yes_idx] if yes_idx < len(prices) else None)
            token_id = str(token_ids[yes_idx]) if yes_idx < len(token_ids) else None
        else:
            yes_price = _safe_float(prices[0] if prices else market.get("lastTradePrice"))
            token_id = str(token_ids[0]) if token_ids else None

        if yes_price is None:
            continue

        yes_price = max(0.0, min(1.0, yes_price))
        snapshot.outcomes[label] = round(yes_price, 4)
        snapshot.outcome_rows.append(
            PolymarketOutcome(
                label=label,
                yes_price=round(yes_price, 4),
                raw_title=str(title),
                token_id=token_id,
            )
        )

    if not snapshot.outcomes:
        snapshot.error = "prices_not_found"

    return snapshot


def fetch_weather_event_by_slug(
    slug: str,
    fetcher: Optional[Callable[[str], Optional[str]]] = None,
    timeout: int = 8,
) -> PolymarketWeatherSnapshot:
    fetcher = fetcher or (
        lambda url: fetch_text(
            url,
            timeout=timeout,
            user_agent="PolymeteoPolymarketProbe/1.0",
            accept="application/json",
            retries=1,
            retry_delay=1,
            source="PolymarketClient",
        )
    )

    encoded_slug = urllib.parse.quote(slug, safe="")
    urls = [
        f"{GAMMA_API_BASE}/events?slug={encoded_slug}",
        f"{GAMMA_API_BASE}/events/slug/{encoded_slug}",
    ]

    last_error = "event_not_found"
    for url in urls:
        raw = fetcher(url)
        if not raw:
            last_error = "fetch_failed"
            continue
        events = decode_gamma_events(raw)
        snapshot = extract_weather_snapshot(events, slug)
        if snapshot.ok or snapshot.error != "event_not_found":
            return snapshot
        last_error = snapshot.error or last_error

    return PolymarketWeatherSnapshot(
        slug=slug,
        event_url=f"https://polymarket.com/event/{slug}",
        error=last_error,
    )


def fetch_weather_event(city_slug: str, target_date: date, **kwargs) -> PolymarketWeatherSnapshot:
    return fetch_weather_event_by_slug(make_weather_slug(city_slug, target_date), **kwargs)

