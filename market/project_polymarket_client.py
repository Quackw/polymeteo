import json
import re
import urllib.parse
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence

from core.project_runtime import fetch_text


GAMMA_API_BASE = "https://gamma-api.polymarket.com"


@dataclass
class PolymarketOutcome:
    label: str
    yes_price: Optional[float]
    raw_title: str
    token_id: Optional[str] = None
    no_token_id: Optional[str] = None
    market_slug: Optional[str] = None
    condition_id: Optional[str] = None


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


@dataclass(frozen=True)
class PolymarketChildMarketTopology:
    label: str
    slug: str = ""
    question: str = ""
    condition_id: Optional[str] = None
    active: Optional[bool] = None
    closed: Optional[bool] = None
    archived: Optional[bool] = None
    accepting_orders: Optional[bool] = None
    yes_token_id: Optional[str] = None
    no_token_id: Optional[str] = None
    yes_price: Optional[float] = None
    no_price: Optional[float] = None
    liquidity: Optional[float] = None
    volume: Optional[float] = None
    min_tick: Optional[float] = None
    order_min_size: Optional[float] = None
    unit: str = "unknown"
    raw_title: str = ""

    @property
    def tokenized(self) -> bool:
        return bool(self.yes_token_id and self.no_token_id)

    @property
    def zero_liquidity_shell(self) -> bool:
        liquidity = self.liquidity if self.liquidity is not None else 0.0
        volume = self.volume if self.volume is not None else 0.0
        return liquidity <= 0.0 and volume <= 0.0

    @property
    def child_market_open(self) -> bool:
        if self.active is False or self.closed is True or self.archived is True:
            return False
        if self.accepting_orders is False:
            return False
        return self.tokenized


@dataclass(frozen=True)
class PolymarketWeatherEventTopology:
    slug: str
    event_url: str
    title: str = ""
    active: Optional[bool] = None
    closed: Optional[bool] = None
    volume: Optional[float] = None
    liquidity: Optional[float] = None
    description: str = ""
    resolution_source: str = ""
    rule_text: str = ""
    child_markets: List[PolymarketChildMarketTopology] = field(default_factory=list)
    source: str = "gamma_events_slug"
    error: Optional[str] = None

    @property
    def child_market_count(self) -> int:
        return len(self.child_markets)

    @property
    def tokenized_child_market_count(self) -> int:
        return sum(1 for market in self.child_markets if market.tokenized)

    @property
    def open_child_market_count(self) -> int:
        return sum(1 for market in self.child_markets if market.child_market_open)

    @property
    def zero_liquidity_shell_count(self) -> int:
        return sum(1 for market in self.child_markets if market.zero_liquidity_shell)

    @property
    def ok(self) -> bool:
        return not self.error and bool(self.child_markets)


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


def _safe_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if value is None or value == "":
        return None
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y", "on"}:
        return True
    if text in {"false", "0", "no", "n", "off"}:
        return False
    return None


def _first_present(mapping: Mapping[str, Any], keys: Sequence[str]) -> Any:
    for key in keys:
        if key in mapping and mapping.get(key) not in (None, ""):
            return mapping.get(key)
    return None


def infer_temperature_unit(*texts: str) -> str:
    haystack = " ".join(str(text or "") for text in texts).lower()
    if "°f" in haystack or "fahrenheit" in haystack:
        return "F"
    if "°c" in haystack or "celsius" in haystack:
        return "C"
    return "unknown"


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


def extract_visible_event_slugs_from_weather_page(html: str) -> List[str]:
    """Extract event slugs from the public high-temperature weather page."""
    if not html:
        return []
    slugs: List[str] = []
    patterns = [
        r'href=["\']/event/([^"\'?#]+)',
        r'polymarket\.com/event/([^"\'?#<>\s]+)',
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, html):
            slug = urllib.parse.unquote(str(match.group(1) or "").strip().strip("/"))
            if slug and slug not in slugs:
                slugs.append(slug)
    return slugs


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
                no_token_id=str(token_ids[outcomes.index("No")]) if "No" in outcomes and outcomes.index("No") < len(token_ids) else None,
                market_slug=str(market.get("slug") or "") or None,
                condition_id=str(market.get("conditionId") or market.get("condition_id") or market.get("id") or "") or None,
            )
        )

    if not snapshot.outcomes:
        snapshot.error = "prices_not_found"

    return snapshot


def extract_weather_topology(events: Iterable[dict], slug: str) -> PolymarketWeatherEventTopology:
    topology = PolymarketWeatherEventTopology(
        slug=slug,
        event_url=f"https://polymarket.com/event/{slug}",
    )

    events = list(events or [])
    if not events:
        return PolymarketWeatherEventTopology(
            slug=slug,
            event_url=f"https://polymarket.com/event/{slug}",
            error="event_not_found",
        )

    event = events[0]
    markets = event.get("markets") or []
    if not isinstance(markets, list):
        markets = []

    rule_parts: List[str] = []
    resolution_sources: List[str] = []
    for key in ("description", "resolutionSource", "rules", "title", "question"):
        value = event.get(key)
        if value not in (None, ""):
            rule_parts.append(str(value))
        if key == "resolutionSource" and value not in (None, ""):
            resolution_sources.append(str(value))
    for market in markets:
        if not isinstance(market, Mapping):
            continue
        for key in ("resolutionSource", "description", "rules", "question"):
            value = market.get(key)
            if value not in (None, ""):
                rule_parts.append(str(value))
            if key == "resolutionSource" and value not in (None, ""):
                resolution_sources.append(str(value))
    rule_text = re.sub(r"\s+", " ", " ".join(rule_parts)).strip()
    resolution_source = " | ".join(dict.fromkeys(item.strip() for item in resolution_sources if item.strip()))

    child_markets: List[PolymarketChildMarketTopology] = []
    for market in markets:
        if not isinstance(market, Mapping):
            continue
        raw_title = str(
            market.get("groupItemTitle")
            or market.get("question")
            or market.get("title")
            or market.get("slug")
            or ""
        )
        outcomes = _json_list(market.get("outcomes"))
        prices = _json_list(market.get("outcomePrices"))
        token_ids = _json_list(market.get("clobTokenIds") or market.get("tokenIds"))
        yes_idx = outcomes.index("Yes") if "Yes" in outcomes else 0
        no_idx = outcomes.index("No") if "No" in outcomes else 1
        yes_price = _safe_float(prices[yes_idx] if yes_idx < len(prices) else market.get("lastTradePrice"))
        no_price = _safe_float(prices[no_idx] if no_idx < len(prices) else None)
        child_markets.append(
            PolymarketChildMarketTopology(
                label=normalize_temperature_outcome(raw_title),
                slug=str(market.get("slug") or ""),
                question=str(market.get("question") or market.get("title") or ""),
                condition_id=str(market.get("conditionId") or market.get("condition_id") or market.get("id") or "") or None,
                active=_safe_bool(market.get("active")),
                closed=_safe_bool(market.get("closed")),
                archived=_safe_bool(market.get("archived") or market.get("archivedFlag")),
                accepting_orders=_safe_bool(
                    _first_present(
                        market,
                        (
                            "acceptingOrders",
                            "accepting_orders",
                            "orderbookEnabled",
                            "enableOrderBook",
                            "enable_order_book",
                        ),
                    )
                ),
                yes_token_id=str(token_ids[yes_idx]) if yes_idx < len(token_ids) else None,
                no_token_id=str(token_ids[no_idx]) if no_idx < len(token_ids) else None,
                yes_price=max(0.0, min(1.0, yes_price)) if yes_price is not None else None,
                no_price=max(0.0, min(1.0, no_price)) if no_price is not None else None,
                liquidity=_safe_float(
                    _first_present(market, ("liquidity", "liquidityNum", "liquidityClob", "liquidityClobNum"))
                ),
                volume=_safe_float(_first_present(market, ("volume", "volumeNum", "volume24hr", "volume24h"))),
                min_tick=_safe_float(
                    _first_present(
                        market,
                        ("orderPriceMinTickSize", "minimumTickSize", "minTickSize", "tickSize", "min_tick"),
                    )
                ),
                order_min_size=_safe_float(
                    _first_present(market, ("orderMinSize", "minimumOrderSize", "minOrderSize", "min_size"))
                ),
                unit=infer_temperature_unit(raw_title, market.get("question"), event.get("title"), event.get("slug")),
                raw_title=raw_title,
            )
        )

    error = None if child_markets else "markets_not_found"
    return PolymarketWeatherEventTopology(
        slug=str(event.get("slug") or slug),
        event_url=f"https://polymarket.com/event/{event.get('slug') or slug}",
        title=str(event.get("title") or event.get("question") or ""),
        active=_safe_bool(event.get("active")),
        closed=_safe_bool(event.get("closed")),
        volume=_safe_float(event.get("volume") or event.get("volumeNum")),
        liquidity=_safe_float(event.get("liquidity") or event.get("liquidityNum")),
        description=str(event.get("description") or ""),
        resolution_source=resolution_source,
        rule_text=rule_text,
        child_markets=child_markets,
        error=error,
    )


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


def fetch_weather_topology_by_slug(
    slug: str,
    fetcher: Optional[Callable[[str], Optional[str]]] = None,
    timeout: int = 8,
) -> PolymarketWeatherEventTopology:
    """Validate an event slug and return child-market topology.

    The primary validation path is `/events/slug/{slug}`. The legacy
    `/events?slug=` endpoint remains a fallback because older snapshots and
    tests still use it. `event.closed` is preserved as metadata only; callers
    should decide tradability from child-market fields.
    """
    fetcher = fetcher or (
        lambda url: fetch_text(
            url,
            timeout=timeout,
            user_agent="PolymeteoPolymarketTopology/1.0",
            accept="application/json",
            retries=1,
            retry_delay=1,
            source="PolymarketTopology",
        )
    )

    encoded_slug = urllib.parse.quote(slug, safe="")
    urls = [
        f"{GAMMA_API_BASE}/events/slug/{encoded_slug}",
        f"{GAMMA_API_BASE}/events?slug={encoded_slug}",
    ]
    last_error = "event_not_found"
    for url in urls:
        raw = fetcher(url)
        if not raw:
            last_error = "fetch_failed"
            continue
        events = decode_gamma_events(raw)
        topology = extract_weather_topology(events, slug)
        if topology.ok or topology.error != "event_not_found":
            return topology
        last_error = topology.error or last_error
    return PolymarketWeatherEventTopology(
        slug=slug,
        event_url=f"https://polymarket.com/event/{slug}",
        error=last_error,
    )


def fetch_weather_event(city_slug: str, target_date: date, **kwargs) -> PolymarketWeatherSnapshot:
    return fetch_weather_event_by_slug(make_weather_slug(city_slug, target_date), **kwargs)
