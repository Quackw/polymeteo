"""Pure Gamma weather event matching helpers for liquidity profiling."""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, List, Mapping, Tuple

from market.project_polymarket_client import decode_gamma_events, make_weather_slug


def normalize_market_kind(value: Any) -> str:
    # Lowest-temperature markets are intentionally disabled in the live Oracle.
    # Keep every caller normalized to the Tmax-only path.
    return "tmax"


def make_weather_slug_for_kind(city_slug: str, target_date: date, market_kind: Any = "tmax") -> str:
    return make_weather_slug(city_slug, target_date)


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


def event_matches_city_date(
    event: Mapping[str, Any],
    *,
    city_slug: str,
    target_date: date,
    market_kind: Any = "tmax",
) -> bool:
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
    return bool(re.search(rf"(?<!\d){int(day)}(?!\d)", haystack))


def _extract_events_from_raw(raw: str | None) -> List[dict]:
    return decode_gamma_events(raw or "")
