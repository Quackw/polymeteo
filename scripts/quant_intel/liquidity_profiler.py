#!/usr/bin/env python3
from __future__ import annotations

"""
Timezone and liquidity profiler for Polymeteo weather markets.

This script is read-only. It fetches current Polymarket Gamma snapshots for the
tracked ICAO universe and groups liquidity by Kyiv-relative trading timezone.
"""

import argparse
import asyncio
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from market.project_polymarket_client import (
    PolymarketOutcome,
    decode_gamma_events,
    extract_weather_snapshot,
    extract_visible_event_slugs_from_weather_page,
    make_weather_slug,
    normalize_temperature_outcome,
)
from project_runtime import fetch_text
try:
    from project_paths import LOGS_DIR, data_file
except Exception:  # pragma: no cover - keeps standalone execution resilient.
    LOGS_DIR = REPO_ROOT / "logs"

    def data_file(name: str) -> Path:
        return REPO_ROOT / "data" / name


KYIV_TZ = ZoneInfo("Europe/Kyiv")
GAMMA_API_BASE = "https://gamma-api.polymarket.com"
CLOB_API_BASE = "https://clob.polymarket.com"
WEATHER_HIGH_TEMPERATURE_PAGE = "https://polymarket.com/weather/high-temperature"
DEFAULT_MARKET_POLL_INTERVAL_SEC = 15.0
DEFAULT_MARKET_SNAPSHOT_INTERVAL_SEC = 600.0
DEFAULT_MARKET_QUOTE_POLL_TIMEOUT_SEC = 75.0
MARKET_SNAPSHOT_FILE = data_file("market_snapshots.jsonl")

TIMEZONE_GROUPS: Dict[str, Tuple[int, Tuple[str, ...]]] = {
    "ASIAN_MORNING": (6, ("RJTT", "RKSI", "RKPK", "ZSPD", "ZSQD", "ZGSZ", "ZUUU", "RCSS")),
    "SYNC_ZONE": (0, ("UUWW", "EFHK", "EPWA", "LLBG", "LTFM", "LTAC")),
    "EURO_LAG": (-2, ("EGLC", "LFPB", "EDDM", "EHAM", "LEMD")),
    "US_EAST": (-7, ("KLGA", "KATL", "KMIA")),
    "US_CENTRAL": (-8, ("KAUS", "KDAL", "KHOU", "KORD")),
    "US_PACIFIC": (-10, ("KLAX", "KSEA")),
    "SOUTHERN_AFRICA": (-1, ("FACT",)),
}

CITY_SLUGS: Dict[str, str] = {
    "UUWW": "moscow",
    "LLBG": "tel-aviv",
    "LTFM": "istanbul",
    "EGLC": "london",
    "ZSPD": "shanghai",
    "ZSQD": "qingdao",
    "ZGSZ": "shenzhen",
    "ZUUU": "chengdu",
    "RJTT": "tokyo",
    "RKSI": "seoul",
    "RKPK": "busan",
    "HKO": "hong-kong",
    "RCSS": "taipei",
    "KLGA": "new-york-city",
    "KLAX": "los-angeles",
    "KSEA": "seattle",
    "KAUS": "austin",
    "KDAL": "dallas",
    "KATL": "atlanta",
    "KHOU": "houston",
    "KORD": "chicago",
    "KMIA": "miami",
    "LIMC": "milan",
    "EDDM": "munich",
    "LFPB": "paris",
    "LFPG": "paris",
    "EPWA": "warsaw",
    "EHAM": "amsterdam",
    "LEMD": "madrid",
    "LTAC": "ankara",
    "EFHK": "helsinki",
    "NZWN": "wellington",
    "FACT": "cape-town",
}


@dataclass(frozen=True)
class QuantMarketSnapshot:
    icao: str
    city_slug: str
    slug: str
    event_url: str
    active: Optional[bool] = None
    closed: Optional[bool] = None
    liquidity: Optional[float] = None
    volume: Optional[float] = None
    volume_24h: Optional[float] = None
    outcomes: Dict[str, float] = field(default_factory=dict)
    outcome_rows: List[PolymarketOutcome] = field(default_factory=list)
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return not self.error and bool(self.outcomes)


@dataclass(frozen=True)
class LiveMarketQuote:
    market_kind: str
    icao: str
    city_slug: str
    target_local_date: str
    target_strike: float
    slug: str
    event_url: str
    condition_id: Optional[str] = None
    yes_token_id: Optional[str] = None
    no_token_id: Optional[str] = None
    yes_price: Optional[float] = None
    no_price: Optional[float] = None
    best_yes_ask: Optional[float] = None
    best_no_ask: Optional[float] = None
    pool_size: Optional[float] = None
    no_pool_size: Optional[float] = None
    liquidity: Optional[float] = None
    source: str = "gamma"
    status: str = "unavailable"
    error: Optional[str] = None
    updated_at_utc: str = ""

    @property
    def display_price(self) -> Optional[float]:
        return self.best_yes_ask if self.best_yes_ask is not None else self.yes_price

    @property
    def display_pool_size(self) -> Optional[float]:
        return self.pool_size if self.pool_size is not None else self.liquidity

    @property
    def ok(self) -> bool:
        return self.status == "ok" and self.display_price is not None


class PolymarketHttpError(Exception):
    def __init__(self, status_code: int, message: str = ""):
        super().__init__(message or f"HTTP {status_code}")
        self.status_code = status_code


_LIVE_MARKET_CACHE: Dict[str, LiveMarketQuote] = {}
_LIVE_MARKET_CACHE_LOCK = threading.Lock()
_BACKGROUND_POLLER_STARTED = False


def _log_background_error(message: str) -> None:
    """Best-effort file logging for daemon errors; never raise into live loops."""
    try:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        with (LOGS_DIR / "bot_manual.log").open("a", encoding="utf-8") as handle:
            handle.write(f"{_utc_now_iso()} [MarketQuotePoller] {message}\n")
    except Exception:
        pass


def safe_float(value: Any) -> Optional[float]:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _json_list(value: Any) -> List[Any]:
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


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _target_date(value: Any) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    return datetime.strptime(str(value), "%Y-%m-%d").date()


def normalize_market_kind(value: Any) -> str:
    # Lowest-temperature markets are intentionally disabled in the live Oracle.
    # Keep every caller normalized to the Tmax-only path.
    return "tmax"


def make_weather_slug_for_kind(city_slug: str, target_date: date, market_kind: Any = "tmax") -> str:
    return make_weather_slug(city_slug, target_date)


def _env_file_value(key: str, env_path: Optional[Path] = None) -> str:
    path = env_path or (REPO_ROOT / ".env")
    if not path.exists():
        return ""
    try:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            if name.strip() == key:
                return value.strip().strip('"').strip("'")
    except Exception:
        return ""
    return ""


def load_polymarket_proxy() -> str:
    """Read optional proxy without ever hardcoding credentials."""
    proxy = str(os.environ.get("POLYMARKET_PROXY") or "").strip()
    if proxy:
        return proxy
    try:
        import project_config  # type: ignore

        proxy = str(getattr(project_config, "POLYMARKET_PROXY", "") or "").strip()
        if proxy:
            return proxy
    except Exception:
        pass
    return _env_file_value("POLYMARKET_PROXY")


def _blocking_get_text(url: str, *, timeout: float = 8.0, proxy: Optional[str] = None) -> Tuple[int, Optional[str]]:
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "PolymeteoQuantIntel/1.1",
            "Accept": "application/json",
        },
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            status = int(getattr(response, "status", 200) or 200)
            body = response.read().decode("utf-8", errors="replace")
            return status, body
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        return int(exc.code), body
    except Exception:
        return _curl_get_text(url, timeout=timeout, proxy=proxy)


def _curl_get_text(url: str, *, timeout: float = 8.0, proxy: Optional[str] = None) -> Tuple[int, Optional[str]]:
    """Best-effort fallback for environments where Python DNS fails but curl works."""
    try:
        cmd = [
            "curl",
            "-L",
            "-sS",
            "--max-time",
            str(max(1, int(timeout))),
            "-H",
            "User-Agent: PolymeteoQuantIntel/1.1",
            "-H",
            "Accept: application/json",
            "-w",
            "\n%{http_code}",
        ]
        if proxy:
            cmd.extend(["--proxy", proxy])
        cmd.append(url)
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=max(2.0, float(timeout) + 2.0),
            check=False,
        )
        output = result.stdout or ""
        if not output:
            return 0, None
        body, _, status_text = output.rpartition("\n")
        try:
            status = int(status_text.strip())
        except Exception:
            status = 200 if result.returncode == 0 else 0
            body = output
        return status, body or None
    except Exception:
        return 0, None


async def async_fetch_text_with_backoff(
    url: str,
    *,
    timeout: float = 8.0,
    proxy: Optional[str] = None,
    max_attempts: int = 4,
    fetcher: Optional[Callable[[str], Any]] = None,
) -> Tuple[Optional[str], int, Optional[str]]:
    """Fetch text in async flows, backing off on rate-limit / Cloudflare responses."""
    delay = 2.0
    last_status = 0
    last_error = None
    for attempt in range(max(1, max_attempts)):
        if fetcher is not None:
            result = fetcher(url)
            if asyncio.iscoroutine(result):
                result = await result
            if isinstance(result, tuple):
                status, text = result[0], result[1] if len(result) > 1 else None
            else:
                status, text = (200 if result else 0), result
        else:
            status, text = await asyncio.to_thread(_blocking_get_text, url, timeout=timeout, proxy=proxy)

        last_status = int(status or 0)
        if last_status == 200 and text:
            return str(text), last_status, None
        if last_status in {403, 429} and attempt < max_attempts - 1:
            last_error = f"http_{last_status}_backoff"
            await asyncio.sleep(delay)
            delay *= 2
            continue
        last_error = f"http_{last_status}" if last_status else "fetch_failed"
        break
    return None, last_status, last_error


def _first_float(mapping: Mapping[str, Any], keys: Sequence[str]) -> Optional[float]:
    for key in keys:
        value = safe_float(mapping.get(key))
        if value is not None:
            return value
    return None


def group_for_icao(icao: str) -> Tuple[str, int]:
    code = str(icao or "").strip().upper()
    for group_name, (offset, icaos) in TIMEZONE_GROUPS.items():
        if code in icaos:
            return group_name, offset
    return "UNKNOWN", 0


def local_time_for_offset(now_utc: datetime, offset_vs_kyiv_hours: int) -> datetime:
    kyiv_now = now_utc.astimezone(KYIV_TZ)
    return kyiv_now + timedelta(hours=offset_vs_kyiv_hours)


def classify_phase(local_dt: datetime) -> str:
    hour = local_dt.hour + (local_dt.minute / 60.0)
    if hour < 8:
        return "Night/Early Morning"
    if hour < 18:
        return "Day"
    if hour < 22:
        return "Evening"
    return "Night"


def _fetch_gamma_raw(slug: str, fetcher: Optional[Callable[[str], Optional[str]]] = None) -> Optional[str]:
    fetcher = fetcher or (
        lambda url: fetch_text(
            url,
            timeout=8,
            user_agent="PolymeteoQuantIntel/1.0",
            accept="application/json",
            retries=1,
            retry_delay=1,
            source="QuantIntel",
        )
    )
    encoded = urllib.parse.quote(slug, safe="")
    return fetcher(f"{GAMMA_API_BASE}/events?slug={encoded}")


def fetch_gamma_market_snapshot(
    *,
    icao: str,
    city_slug: str,
    target_date: date,
    fetcher: Optional[Callable[[str], Optional[str]]] = None,
) -> QuantMarketSnapshot:
    slug = make_weather_slug(city_slug, target_date)
    raw = _fetch_gamma_raw(slug, fetcher=fetcher)
    if not raw:
        return QuantMarketSnapshot(
            icao=icao,
            city_slug=city_slug,
            slug=slug,
            event_url=f"https://polymarket.com/event/{slug}",
            error="fetch_failed",
        )

    events = decode_gamma_events(raw)
    snapshot = extract_weather_snapshot(events, slug)
    event = events[0] if events else {}
    if not snapshot.ok:
        return QuantMarketSnapshot(
            icao=icao,
            city_slug=city_slug,
            slug=slug,
            event_url=snapshot.event_url,
            active=snapshot.active,
            closed=snapshot.closed,
            liquidity=snapshot.liquidity,
            volume=snapshot.volume,
            volume_24h=_first_float(event, ("volume24hr", "volume24h", "volume1d", "oneDayVolume", "volumeNum24h")),
            error=snapshot.error or "snapshot_not_ok",
        )

    return QuantMarketSnapshot(
        icao=icao,
        city_slug=city_slug,
        slug=slug,
        event_url=snapshot.event_url,
        active=snapshot.active,
        closed=snapshot.closed,
        liquidity=snapshot.liquidity,
        volume=snapshot.volume,
        volume_24h=_first_float(event, ("volume24hr", "volume24h", "volume1d", "oneDayVolume", "volumeNum24h")),
        outcomes=dict(snapshot.outcomes),
        outcome_rows=list(snapshot.outcome_rows),
    )


def fetch_current_open_market(
    *,
    icao: str,
    city_slug: str,
    now_utc: Optional[datetime] = None,
    target_dates: Optional[Sequence[date]] = None,
    fetcher: Optional[Callable[[str], Optional[str]]] = None,
) -> QuantMarketSnapshot:
    now_utc = now_utc or datetime.now(timezone.utc)
    today = now_utc.date()
    candidates = tuple(target_dates) if target_dates else (today, today + timedelta(days=1))
    last_snapshot: Optional[QuantMarketSnapshot] = None
    for target_date in candidates:
        snapshot = fetch_gamma_market_snapshot(icao=icao, city_slug=city_slug, target_date=target_date, fetcher=fetcher)
        last_snapshot = snapshot
        # Event-level active/closed flags are no longer reliable enough to be
        # the final market blocker. Child-market/token gates are enforced when
        # resolving executable quotes.
        if snapshot.ok:
            return snapshot
    return last_snapshot or QuantMarketSnapshot(
        icao=icao,
        city_slug=city_slug,
        slug="",
        event_url="",
        error="no_candidate_market",
    )


def _date_match_tokens(target: date) -> Tuple[str, ...]:
    return (
        target.strftime("%B").lower(),
        str(target.day),
        str(target.year),
        f"{target.strftime('%B').lower()}-{target.day}-{target.year}",
        target.isoformat(),
    )


def _event_slug(event: Mapping[str, Any]) -> str:
    return str(event.get("slug") or event.get("eventSlug") or event.get("ticker") or "").strip()


def _slug_matches_city_date(slug: str, *, city_slug: str, target_date: date) -> bool:
    expected = make_weather_slug_for_kind(city_slug, target_date)
    if slug == expected:
        return True
    haystack = str(slug or "").lower()
    city_ok = city_slug.lower() in haystack or city_slug.lower().replace("-", " ") in haystack
    month_day_year = target_date.strftime("%B").lower(), str(target_date.day), str(target_date.year)
    return city_ok and all(token in haystack for token in month_day_year)


def _event_tag_slugs(event: Mapping[str, Any]) -> Tuple[str, ...]:
    raw_tags = event.get("tags") or event.get("tag") or event.get("eventTags") or []
    if isinstance(raw_tags, str):
        try:
            parsed = json.loads(raw_tags)
            raw_tags = parsed if isinstance(parsed, list) else [raw_tags]
        except Exception:
            raw_tags = [raw_tags]
    if isinstance(raw_tags, Mapping):
        raw_tags = [raw_tags]
    if not isinstance(raw_tags, list):
        return ()

    slugs: List[str] = []
    for tag in raw_tags:
        if isinstance(tag, Mapping):
            for key in ("slug", "tagSlug", "label", "name"):
                value = str(tag.get(key) or "").strip().lower()
                if value:
                    slugs.append(value)
        else:
            value = str(tag or "").strip().lower()
            if value:
                slugs.append(value)
    return tuple(dict.fromkeys(slugs))


def _event_haystack(event: Mapping[str, Any]) -> str:
    parts = [
        _event_slug(event),
        event.get("title"),
        event.get("question"),
        event.get("description"),
        " ".join(_event_tag_slugs(event)),
    ]
    return " ".join(str(part or "") for part in parts).lower()


def event_matches_city_date(event: Mapping[str, Any], *, city_slug: str, target_date: date, market_kind: Any = "tmax") -> bool:
    haystack = _event_haystack(event)
    tag_slugs = set(_event_tag_slugs(event))
    city_tokens = {city_slug.lower(), city_slug.lower().replace("-", " ")}
    if not any(token and token in haystack for token in city_tokens):
        return False
    weather_tagged = bool({"weather"} & tag_slugs)
    if "temperature" not in haystack and "weather" not in haystack and not weather_tagged:
        return False
    kind = normalize_market_kind(market_kind)
    if kind == "tmax" and "highest" not in haystack:
        return False
    tokens = _date_match_tokens(target_date)
    month_ok = tokens[0] in haystack
    day_ok = re_day_match(haystack, target_date.day)
    year_ok = str(target_date.year) in haystack
    slug_date_ok = tokens[3] in haystack or target_date.isoformat() in haystack
    return slug_date_ok or (month_ok and day_ok and year_ok)


def re_day_match(haystack: str, day: int) -> bool:
    import re

    return bool(re.search(rf"(?<!\d){int(day)}(?!\d)", haystack))


def _extract_events_from_raw(raw: Optional[str]) -> List[dict]:
    return decode_gamma_events(raw or "")


async def discover_gamma_weather_event(
    *,
    icao: str,
    city_slug: str,
    target_date: date,
    market_kind: Any = "tmax",
    proxy: Optional[str] = None,
    fetcher: Optional[Callable[[str], Any]] = None,
) -> Tuple[Optional[dict], str, Optional[str]]:
    """Discover active weather event dynamically via Gamma /events, then fallback by generated slug."""
    kind = normalize_market_kind(market_kind)
    raw, _, page_error = await async_fetch_text_with_backoff(
        WEATHER_HIGH_TEMPERATURE_PAGE,
        proxy=proxy,
        fetcher=fetcher,
        max_attempts=2,
    )
    if raw:
        visible_slugs = [
            slug
            for slug in extract_visible_event_slugs_from_weather_page(raw)
            if _slug_matches_city_date(slug, city_slug=city_slug, target_date=target_date)
        ]
        for visible_slug in visible_slugs:
            url = f"{GAMMA_API_BASE}/events/slug/{urllib.parse.quote(visible_slug, safe='')}"
            event_raw, _, error = await async_fetch_text_with_backoff(url, proxy=proxy, fetcher=fetcher)
            if error:
                continue
            for event in _extract_events_from_raw(event_raw):
                if event_matches_city_date(event, city_slug=city_slug, target_date=target_date, market_kind=kind):
                    return event, _event_slug(event) or visible_slug, None

    descriptor = "highest"
    query = urllib.parse.quote(f"{descriptor} temperature {city_slug.replace('-', ' ')}", safe="")
    urls = []
    urls.append(f"{GAMMA_API_BASE}/events?active=true&closed=false&limit=200&tag=weather")
    urls.extend(
        [
            f"{GAMMA_API_BASE}/events?active=true&closed=false&limit=200&search={query}",
            f"{GAMMA_API_BASE}/events?active=true&closed=false&limit=200&q={query}",
        ]
    )

    last_error = page_error
    for url in urls:
        raw, _, error = await async_fetch_text_with_backoff(url, proxy=proxy, fetcher=fetcher)
        if error:
            last_error = error
            continue
        matches = [
            event
            for event in _extract_events_from_raw(raw)
            if event_matches_city_date(event, city_slug=city_slug, target_date=target_date, market_kind=kind)
        ]
        if matches:
            return matches[0], _event_slug(matches[0]) or make_weather_slug_for_kind(city_slug, target_date, kind), None
    fallback_slug = make_weather_slug_for_kind(city_slug, target_date, kind)
    fallback_url = f"{GAMMA_API_BASE}/events/slug/{urllib.parse.quote(fallback_slug, safe='')}"
    raw, _, error = await async_fetch_text_with_backoff(fallback_url, proxy=proxy, fetcher=fetcher)
    if error:
        legacy_url = f"{GAMMA_API_BASE}/events?slug={urllib.parse.quote(fallback_slug, safe='')}"
        raw, _, error = await async_fetch_text_with_backoff(legacy_url, proxy=proxy, fetcher=fetcher)
    if error:
        return None, fallback_slug, error or last_error or "event_not_found"
    events = _extract_events_from_raw(raw)
    for event in events:
        if event_matches_city_date(event, city_slug=city_slug, target_date=target_date, market_kind=kind):
            return event, fallback_slug, None
    for event in events:
        haystack = _event_haystack(event)
        if "lowest-temperature" not in haystack and "low-temperature" not in haystack and "lowest" not in haystack:
            return event, fallback_slug, None
    return None, fallback_slug, "event_not_found"


def child_market_accepts_orders(market: Mapping[str, Any]) -> bool:
    """Use child-market state as the final topology gate, not event.closed."""
    for key in ("active",):
        if market.get(key) is False:
            return False
    for key in ("closed", "archived"):
        if market.get(key) is True:
            return False
    for key in ("acceptingOrders", "accepting_orders", "orderbookEnabled", "enableOrderBook", "enable_order_book"):
        if key in market and market.get(key) is False:
            return False
    return True


def _market_matches_target_strike(market: Mapping[str, Any], target_strike: float) -> Tuple[bool, str]:
    title = str(
        market.get("groupItemTitle")
        or market.get("question")
        or market.get("title")
        or market.get("slug")
        or ""
    )
    label = normalize_temperature_outcome(title)
    target = float(target_strike)
    text = str(title or label or "").lower()
    compact = (
        text.replace("°c", "")
        .replace("°f", "")
        .replace("degrees celsius", "")
        .replace("degrees fahrenheit", "")
        .replace("fahrenheit", "")
        .replace("celsius", "")
        .replace(" ", "")
    )
    range_match = re.search(r"(-?\d+(?:\.\d+)?)\s*-\s*(-?\d+(?:\.\d+)?)", compact)
    if range_match:
        low = safe_float(range_match.group(1))
        high = safe_float(range_match.group(2))
        if low is not None and high is not None:
            return min(low, high) <= target <= max(low, high), label
    numbers = [safe_float(item) for item in re.findall(r"-?\d+(?:\.\d+)?", compact)]
    numbers = [item for item in numbers if item is not None]
    if not numbers:
        return False, label
    if compact.startswith(("≥", ">=")) or "orhigher" in compact or "orabove" in compact or "ormore" in compact:
        return target >= float(numbers[0]), label
    if compact.startswith(("≤", "<=")) or "orbelow" in compact or "orlower" in compact or "orless" in compact:
        return target <= float(numbers[0]), label
    return round(float(numbers[0]), 1) == round(target, 1), label


def extract_target_quote_from_event(
    event: Mapping[str, Any],
    *,
    market_kind: Any = "tmax",
    icao: str,
    city_slug: str,
    target_local_date: str,
    target_strike: float,
    slug: str,
) -> LiveMarketQuote:
    markets = event.get("markets") or []
    if not isinstance(markets, list):
        markets = []
    for market in markets:
        if not isinstance(market, dict):
            continue
        if not child_market_accepts_orders(market):
            continue
        matches, _ = _market_matches_target_strike(market, target_strike)
        if not matches:
            continue

        outcomes = _json_list(market.get("outcomes"))
        prices = _json_list(market.get("outcomePrices"))
        token_ids = _json_list(market.get("clobTokenIds") or market.get("tokenIds"))
        yes_idx = outcomes.index("Yes") if "Yes" in outcomes else 0
        no_idx = outcomes.index("No") if "No" in outcomes else 1
        yes_price = safe_float(prices[yes_idx] if yes_idx < len(prices) else market.get("lastTradePrice"))
        no_price = safe_float(prices[no_idx] if no_idx < len(prices) else None)
        yes_token = str(token_ids[yes_idx]) if yes_idx < len(token_ids) else None
        no_token = str(token_ids[no_idx]) if no_idx < len(token_ids) else None
        liquidity = _first_float(market, ("liquidity", "liquidityNum", "liquidityClob", "volumeNum"))
        if liquidity is None:
            liquidity = _first_float(event, ("liquidity", "liquidityNum"))
        return LiveMarketQuote(
            market_kind=normalize_market_kind(market_kind),
            icao=icao,
            city_slug=city_slug,
            target_local_date=target_local_date,
            target_strike=float(target_strike),
            slug=slug,
            event_url=f"https://polymarket.com/event/{slug}",
            condition_id=str(market.get("conditionId") or market.get("condition_id") or market.get("id") or "") or None,
            yes_token_id=yes_token,
            no_token_id=no_token,
            yes_price=max(0.0, min(1.0, yes_price)) if yes_price is not None else None,
            no_price=max(0.0, min(1.0, no_price)) if no_price is not None else None,
            liquidity=liquidity,
            source="gamma",
            status="ok" if yes_price is not None else "unavailable",
            error=None if yes_price is not None else "price_not_found",
            updated_at_utc=_utc_now_iso(),
        )
    return LiveMarketQuote(
        market_kind=normalize_market_kind(market_kind),
        icao=icao,
        city_slug=city_slug,
        target_local_date=target_local_date,
        target_strike=float(target_strike),
        slug=slug,
        event_url=f"https://polymarket.com/event/{slug}",
        status="unavailable",
        error="target_strike_market_not_found",
        updated_at_utc=_utc_now_iso(),
    )


def _parse_clob_book(raw: Optional[str]) -> Tuple[Optional[float], Optional[float]]:
    if not raw:
        return None, None
    try:
        data = json.loads(raw)
    except Exception:
        return None, None
    asks = data.get("asks") or (data.get("book") or {}).get("asks") or []
    if not isinstance(asks, list) or not asks:
        return None, None
    parsed = []
    for ask in asks:
        if not isinstance(ask, dict):
            continue
        price = safe_float(ask.get("price") or ask.get("p"))
        size = safe_float(ask.get("size") or ask.get("s"))
        if price is not None and size is not None:
            parsed.append((price, size))
    if not parsed:
        return None, None
    best_ask = min(price for price, _ in parsed)
    depth = sum(price * size for price, size in parsed)
    return best_ask, depth


async def fetch_clob_book_for_token(
    token_id: str,
    *,
    proxy: Optional[str] = None,
    fetcher: Optional[Callable[[str], Any]] = None,
) -> Tuple[Optional[float], Optional[float], Optional[str]]:
    url = f"{CLOB_API_BASE}/book?token_id={urllib.parse.quote(str(token_id), safe='')}"
    raw, _, error = await async_fetch_text_with_backoff(url, proxy=proxy, fetcher=fetcher)
    if error:
        return None, None, error
    best_ask, depth = _parse_clob_book(raw)
    return best_ask, depth, None


async def fetch_live_market_quote(
    *,
    icao: str,
    city_slug: str,
    target_local_date: Any,
    target_strike: Any,
    market_kind: Any = "tmax",
    proxy: Optional[str] = None,
    fetcher: Optional[Callable[[str], Any]] = None,
    clob_fetcher: Optional[Callable[[str], Any]] = None,
) -> LiveMarketQuote:
    target = _target_date(target_local_date)
    strike = float(target_strike)
    kind = normalize_market_kind(market_kind)
    event, slug, error = await discover_gamma_weather_event(
        icao=icao,
        city_slug=city_slug,
        target_date=target,
        market_kind=kind,
        proxy=proxy,
        fetcher=fetcher,
    )
    if not event:
        return LiveMarketQuote(
            market_kind=kind,
            icao=icao,
            city_slug=city_slug,
            target_local_date=target.isoformat(),
            target_strike=strike,
            slug=slug,
            event_url=f"https://polymarket.com/event/{slug}",
            status="unavailable",
            error=error or "event_not_found",
            updated_at_utc=_utc_now_iso(),
        )

    quote = extract_target_quote_from_event(
        event,
        market_kind=kind,
        icao=icao,
        city_slug=city_slug,
        target_local_date=target.isoformat(),
        target_strike=strike,
        slug=slug,
    )
    if quote.yes_token_id:
        best_ask, depth, book_error = await fetch_clob_book_for_token(
            quote.yes_token_id,
            proxy=proxy,
            fetcher=clob_fetcher,
        )
        best_no_ask = None
        no_depth = None
        if quote.no_token_id:
            best_no_ask, no_depth, _ = await fetch_clob_book_for_token(
                quote.no_token_id,
                proxy=proxy,
                fetcher=clob_fetcher,
            )
        if best_ask is not None or depth is not None:
            quote = LiveMarketQuote(
                **{
                    **quote.__dict__,
                    "best_yes_ask": best_ask,
                    "best_no_ask": best_no_ask,
                    "pool_size": depth,
                    "no_pool_size": no_depth,
                    "source": "gamma+clob",
                    "status": "ok",
                    "error": None,
                    "updated_at_utc": _utc_now_iso(),
                }
            )
        elif quote.ok and book_error:
            quote = LiveMarketQuote(**{**quote.__dict__, "error": f"clob_{book_error}"})
    return quote


def quote_cache_key(icao: str, target_strike: Any, target_local_date: Any = "", market_kind: Any = "tmax") -> str:
    strike = safe_float(target_strike)
    strike_text = f"{strike:.1f}" if strike is not None else str(target_strike)
    return f"{normalize_market_kind(market_kind)}:{str(icao or '').upper()}:{str(target_local_date or '')}:{strike_text}"


def update_market_quote_cache(quote: LiveMarketQuote) -> None:
    with _LIVE_MARKET_CACHE_LOCK:
        _LIVE_MARKET_CACHE[
            quote_cache_key(quote.icao, quote.target_strike, quote.target_local_date, quote.market_kind)
        ] = quote


def get_cached_market_quote(
    icao: str,
    target_strike: Any,
    target_local_date: Any = "",
    *,
    market_kind: Any = "tmax",
    max_age_sec: float = 90.0,
) -> Optional[LiveMarketQuote]:
    now = datetime.now(timezone.utc)
    kind = normalize_market_kind(market_kind)
    exact_key = quote_cache_key(icao, target_strike, target_local_date, kind)
    with _LIVE_MARKET_CACHE_LOCK:
        candidates = []
        if exact_key in _LIVE_MARKET_CACHE:
            candidates.append(_LIVE_MARKET_CACHE[exact_key])
        if not candidates:
            prefix = f"{kind}:{str(icao or '').upper()}:"
            strike = safe_float(target_strike)
            for key, quote in _LIVE_MARKET_CACHE.items():
                if not key.startswith(prefix):
                    continue
                if normalize_market_kind(getattr(quote, "market_kind", kind)) != kind:
                    continue
                if strike is not None and round(float(quote.target_strike), 1) != round(strike, 1):
                    continue
                candidates.append(quote)

    fresh_candidates = []
    for quote in candidates:
        try:
            updated = datetime.fromisoformat(str(quote.updated_at_utc).replace("Z", "+00:00"))
            age = (now - updated.astimezone(timezone.utc)).total_seconds()
        except Exception:
            age = max_age_sec + 1
        if age <= max_age_sec and quote.ok:
            fresh_candidates.append((age, quote))
    if not fresh_candidates:
        return None
    return sorted(fresh_candidates, key=lambda item: item[0])[0][1]


def _empty_quote_from_context(context: Mapping[str, Any], *, error: str = "quote_unavailable") -> LiveMarketQuote:
    return LiveMarketQuote(
        market_kind=normalize_market_kind(context.get("market_kind")),
        icao=str(context.get("icao") or "").upper(),
        city_slug=str(context.get("city_slug") or ""),
        target_local_date=str(context.get("target_local_date") or ""),
        target_strike=float(safe_float(context.get("target_strike")) or 0.0),
        slug="",
        event_url="",
        status="unavailable",
        error=error[:120],
        updated_at_utc=_utc_now_iso(),
    )


def cached_quotes_for_snapshot(contexts: Sequence[Mapping[str, Any]]) -> List[LiveMarketQuote]:
    quotes: List[LiveMarketQuote] = []
    for context in contexts:
        try:
            cached = get_cached_market_quote(
                str(context.get("icao") or "").upper(),
                context.get("target_strike"),
                context.get("target_local_date"),
                market_kind=context.get("market_kind"),
                max_age_sec=3600.0,
            )
        except Exception:
            cached = None
        quotes.append(cached or _empty_quote_from_context(context))
    return quotes


def _price_to_cents(value: Any) -> Optional[float]:
    number = safe_float(value)
    if number is None:
        return None
    cents = number * 100.0 if 0.0 <= number <= 1.0 else number
    return round(cents, 2)


def build_market_snapshot_rows(
    contexts: Sequence[Mapping[str, Any]],
    quotes: Sequence[LiveMarketQuote],
    *,
    timestamp_utc: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Build exact-schema JSONL rows for Polymarket orderbook time-series storage."""
    timestamp = timestamp_utc or _utc_now_iso()
    quotes_by_key = {
        quote_cache_key(quote.icao, quote.target_strike, quote.target_local_date, quote.market_kind): quote
        for quote in quotes
    }
    rows: List[Dict[str, Any]] = []
    for context in contexts:
        icao = str(context.get("icao") or "").upper()
        market_kind = normalize_market_kind(context.get("market_kind"))
        local_date = str(context.get("target_local_date") or "")
        target_strike = safe_float(context.get("target_strike"))
        quote = quotes_by_key.get(quote_cache_key(icao, target_strike, local_date, market_kind))
        yes_source = getattr(quote, "best_yes_ask", None) if quote else None
        if yes_source is None and quote:
            yes_source = getattr(quote, "yes_price", None)
        no_source = getattr(quote, "best_no_ask", None) if quote else None
        if no_source is None and quote:
            no_source = getattr(quote, "no_price", None)
        pool_source = getattr(quote, "display_pool_size", None) if quote else None

        rows.append(
            {
                "timestamp": timestamp,
                "market_kind": market_kind,
                "icao": icao,
                "local_date": local_date,
                "current_temp": safe_float(context.get("current_temp")),
                "expected_peak": safe_float(context.get("expected_peak")),
                "wind_speed_knots": safe_float(context.get("wind_speed_knots")),
                "cloud_cover_category": context.get("cloud_cover_category"),
                "target_strike": target_strike,
                "yes_price": _price_to_cents(yes_source),
                "no_price": _price_to_cents(no_source),
                "pool_size": safe_float(pool_source),
            }
        )
    return rows


def _append_market_snapshot_rows_sync(rows: Sequence[Mapping[str, Any]], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(dict(row), ensure_ascii=False, separators=(",", ":")) + "\n")
    return len(rows)


async def append_market_snapshot_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    path: Optional[Path] = None,
) -> int:
    if not rows:
        return 0
    target_path = path or MARKET_SNAPSHOT_FILE
    try:
        return await asyncio.to_thread(_append_market_snapshot_rows_sync, rows, target_path)
    except Exception as exc:
        _log_background_error(f"snapshot_write_failed: {exc}")
        return 0


async def write_market_snapshot_from_quotes(
    contexts: Sequence[Mapping[str, Any]],
    quotes: Sequence[LiveMarketQuote],
    *,
    path: Optional[Path] = None,
) -> int:
    try:
        rows = build_market_snapshot_rows(contexts, quotes)
        return await append_market_snapshot_rows(rows, path=path)
    except Exception as exc:
        _log_background_error(f"snapshot_build_failed: {exc}")
        return 0


async def poll_market_quotes_once(
    contexts: Sequence[Mapping[str, Any]],
    *,
    proxy: Optional[str] = None,
    per_market_delay_sec: float = 0.1,
    max_concurrency: int = 3,
    fetcher: Optional[Callable[[str], Any]] = None,
    clob_fetcher: Optional[Callable[[str], Any]] = None,
) -> List[LiveMarketQuote]:
    async def fetch_context(index: int, context: Mapping[str, Any]) -> LiveMarketQuote:
        if per_market_delay_sec and index:
            await asyncio.sleep(max(0.0, per_market_delay_sec) * index)
        try:
            quote = await fetch_live_market_quote(
                icao=str(context.get("icao") or "").upper(),
                city_slug=str(context.get("city_slug") or ""),
                target_local_date=context.get("target_local_date"),
                target_strike=context.get("target_strike"),
                market_kind=context.get("market_kind"),
                proxy=proxy,
                fetcher=fetcher,
                clob_fetcher=clob_fetcher,
            )
            update_market_quote_cache(quote)
            return quote
        except Exception as exc:
            quote = _empty_quote_from_context(context, error=str(exc))
            update_market_quote_cache(quote)
            return quote

    semaphore = asyncio.Semaphore(max(1, int(max_concurrency or 1)))

    async def guarded(index: int, context: Mapping[str, Any]) -> LiveMarketQuote:
        async with semaphore:
            return await fetch_context(index, context)

    return list(await asyncio.gather(*(guarded(index, context) for index, context in enumerate(contexts))))


async def poll_market_quotes_forever(
    context_provider: Callable[[], Sequence[Mapping[str, Any]]],
    *,
    interval_sec: float = DEFAULT_MARKET_POLL_INTERVAL_SEC,
    snapshot_interval_sec: float = DEFAULT_MARKET_SNAPSHOT_INTERVAL_SEC,
    quote_poll_timeout_sec: float = DEFAULT_MARKET_QUOTE_POLL_TIMEOUT_SEC,
    proxy: Optional[str] = None,
    stop_event: Optional[threading.Event] = None,
) -> None:
    proxy = proxy if proxy is not None else load_polymarket_proxy()
    next_snapshot_at = 0.0
    while not (stop_event and stop_event.is_set()):
        try:
            contexts = list(context_provider() or [])
            if contexts:
                try:
                    quotes = await asyncio.wait_for(
                        poll_market_quotes_once(contexts, proxy=proxy),
                        timeout=max(5.0, float(quote_poll_timeout_sec or 5.0)),
                    )
                except asyncio.TimeoutError:
                    _log_background_error("quote_poll_timeout; snapshot will use cached rows")
                    quotes = cached_quotes_for_snapshot(contexts)
                now_monotonic = time.monotonic()
                if snapshot_interval_sec > 0 and now_monotonic >= next_snapshot_at:
                    written = await write_market_snapshot_from_quotes(contexts, quotes)
                    retry_delay = min(60.0, max(5.0, float(snapshot_interval_sec)))
                    next_snapshot_at = now_monotonic + (float(snapshot_interval_sec) if written else retry_delay)
        except Exception as exc:
            _log_background_error(f"poll_loop_error: {exc}")
        await asyncio.sleep(max(1.0, interval_sec))


def start_market_quote_background_poller(
    context_provider: Callable[[], Sequence[Mapping[str, Any]]],
    *,
    interval_sec: float = DEFAULT_MARKET_POLL_INTERVAL_SEC,
    snapshot_interval_sec: float = DEFAULT_MARKET_SNAPSHOT_INTERVAL_SEC,
    quote_poll_timeout_sec: float = DEFAULT_MARKET_QUOTE_POLL_TIMEOUT_SEC,
    proxy: Optional[str] = None,
) -> bool:
    global _BACKGROUND_POLLER_STARTED
    if _BACKGROUND_POLLER_STARTED:
        return False
    _BACKGROUND_POLLER_STARTED = True

    def runner() -> None:
        try:
            asyncio.run(
                poll_market_quotes_forever(
                    context_provider,
                    interval_sec=interval_sec,
                    snapshot_interval_sec=snapshot_interval_sec,
                    quote_poll_timeout_sec=quote_poll_timeout_sec,
                    proxy=proxy,
                )
            )
        except Exception as exc:
            _log_background_error(f"stopped: {exc}")

    threading.Thread(target=runner, daemon=True, name="polymarket-quote-poller").start()
    return True


def profile_liquidity(
    *,
    now_utc: Optional[datetime] = None,
    sleep_sec: float = 0.25,
    fetcher: Optional[Callable[[str], Optional[str]]] = None,
) -> Dict[str, Any]:
    now_utc = now_utc or datetime.now(timezone.utc)
    rows: List[Dict[str, Any]] = []
    totals: Dict[str, Dict[str, float]] = {
        group_name: {"liquidity": 0.0, "volume_24h": 0.0, "markets": 0.0}
        for group_name in TIMEZONE_GROUPS
    }

    ordered_icaos: List[str] = []
    for _, icaos in TIMEZONE_GROUPS.values():
        ordered_icaos.extend(icaos)

    for index, icao in enumerate(ordered_icaos):
        city_slug = CITY_SLUGS[icao]
        group_name, offset = group_for_icao(icao)
        local_dt = local_time_for_offset(now_utc, offset)
        local_target_date = local_dt.date()
        snapshot = fetch_current_open_market(
            icao=icao,
            city_slug=city_slug,
            now_utc=now_utc,
            target_dates=(local_target_date, local_target_date + timedelta(days=1)),
            fetcher=fetcher,
        )
        liquidity = snapshot.liquidity
        volume_24h = snapshot.volume_24h
        if group_name in totals and snapshot.ok:
            totals[group_name]["liquidity"] += float(liquidity or 0.0)
            totals[group_name]["volume_24h"] += float(volume_24h or 0.0)
            totals[group_name]["markets"] += 1.0
        rows.append(
            {
                "city": f"{city_slug} ({icao})",
                "icao": icao,
                "group": group_name,
                "offset_vs_kyiv": offset,
                "local_time": local_dt.strftime("%Y-%m-%d %H:%M"),
                "phase": classify_phase(local_dt),
                "liquidity": liquidity,
                "volume_24h": volume_24h,
                "status": "OK" if snapshot.ok else f"ERR:{snapshot.error}",
                "event_url": snapshot.event_url,
            }
        )
        if sleep_sec and index < len(ordered_icaos) - 1:
            time.sleep(max(0.0, sleep_sec))

    return {
        "generated_at_utc": now_utc.isoformat(),
        "operator_timezone": "Europe/Kyiv",
        "rows": rows,
        "totals": totals,
    }


def _fmt_money(value: Any) -> str:
    number = safe_float(value)
    if number is None:
        return "n/a"
    return f"{number:,.0f}"


def _print_table(report: Mapping[str, Any]) -> None:
    rows = list(report.get("rows") or [])
    print("=" * 104)
    print("TIMEZONE & LIQUIDITY PROFILER | Polymeteo tracked weather markets | READ ONLY")
    print("=" * 104)
    print(f"{'City':<22} {'Group':<15} {'Offset':<8} {'Local Time':<17} {'Liquidity $':>13} {'24h Vol $':>11} {'Phase':<20} {'Status'}")
    print("-" * 104)
    for row in rows:
        print(
            f"{row['city']:<22} {row['group']:<15} {row['offset_vs_kyiv']:+d}h{'':<5} "
            f"{row['local_time']:<17} {_fmt_money(row.get('liquidity')):>13} "
            f"{_fmt_money(row.get('volume_24h')):>11} {row['phase']:<20} {row['status']}"
        )
    print("-" * 104)
    print(f"{'Gradation totals':<22} {'Liquidity $':>15} {'24h Volume $':>16} {'Markets':>10}")
    for group_name, totals in (report.get("totals") or {}).items():
        print(
            f"{group_name:<22} {_fmt_money(totals.get('liquidity')):>15} "
            f"{_fmt_money(totals.get('volume_24h')):>16} {int(totals.get('markets') or 0):>10}"
        )


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Profile Polymarket liquidity by Kyiv-relative timezone group.")
    parser.add_argument("--sleep-sec", type=float, default=0.25, help="Delay between market fetches to avoid API spam.")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of ASCII table.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    report = profile_liquidity(sleep_sec=args.sleep_sec)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        _print_table(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
