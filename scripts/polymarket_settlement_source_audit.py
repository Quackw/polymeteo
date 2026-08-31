#!/usr/bin/env python3
"""Audit Polymarket weather settlement sources against dispatcher stations.

Read-only.  This script fetches Gamma event rules/descriptions for dispatcher
weather markets and records the actual resolution source text that Polymarket
publishes.  It does not place orders and does not change live flags.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from market.project_polymarket_client import (  # noqa: E402
    GAMMA_API_BASE,
    extract_visible_event_slugs_from_weather_page,
    make_weather_slug,
)
from core.market_source_passports import market_source_passport  # noqa: E402
from core.settlement_source_identity_v1 import build_event_settlement_contract  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from core.project_runtime import fetch_text  # noqa: E402
from scripts.polymarket_weather_topology_watchdog import read_station_assignments  # noqa: E402
from work.temperature_units import market_unit_for_station  # noqa: E402
from work.wu_registry import WU_META  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "polymarket_settlement_source_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "polymarket_settlement_source_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "polymarket_settlement_source_audit.csv"
WEATHER_TEMPERATURE_PAGE_URLS = (
    "https://polymarket.com/weather/temperature",
    "https://polymarket.com/ru/weather/temperature",
)

CSV_FIELDS = [
    "icao",
    "city",
    "city_slug",
    "local_date",
    "event_slug",
    "event_found",
    "event_active",
    "event_closed",
    "market_unit",
    "configured_market_unit",
    "configured_timezone",
    "timezone_status",
    "passport_strict_source_identity",
    "passport_settlement_source",
    "passport_bucket_rule",
    "polymarket_resolution_family",
    "polymarket_station_hint",
    "configured_source_family",
    "configured_station_hint",
    "source_match_status",
    "hard_override_required",
    "rule_excerpt",
    "configured_source_url",
    "resolution_source_url",
    "declared_station_code",
    "declared_station_name",
    "resolution_table_or_field",
    "source_precision",
    "finalization_rule",
    "contract_fetched_at_utc",
    "contract_hash",
    "settlement_identity_status",
    "settlement_identity_ready",
    "settlement_identity_reasons",
    "event_url",
    "issues",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_gamma_event(raw: str | None) -> Optional[Mapping[str, Any]]:
    if not raw:
        return None
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if isinstance(payload, Mapping):
        return payload
    if isinstance(payload, list) and payload and isinstance(payload[0], Mapping):
        return payload[0]
    if isinstance(payload, Mapping) and isinstance(payload.get("events"), list):
        events = payload.get("events")
        return events[0] if events and isinstance(events[0], Mapping) else None
    return None


def default_fetcher(url: str) -> Optional[str]:
    return fetch_text(
        url,
        timeout=10,
        user_agent="PolymeteoSettlementSourceAudit/1.0",
        accept="application/json",
        retries=1,
        retry_delay=1,
        source="SettlementSourceAudit",
        log_failures=False,
    )


def default_page_fetcher(url: str) -> Optional[str]:
    return fetch_text(
        url,
        timeout=10,
        user_agent="PolymeteoSettlementSourceDiscovery/1.0",
        accept="text/html",
        retries=1,
        retry_delay=1,
        source="SettlementSourceDiscovery",
        log_failures=False,
    )


def local_date_from_event_slug(slug: str) -> Optional[date]:
    match = re.search(r"-on-([a-z]+)-(\d{1,2})-(\d{4})$", str(slug or "").lower())
    if not match:
        return None
    try:
        return datetime.strptime("-".join(match.groups()), "%B-%d-%Y").date()
    except ValueError:
        return None


def city_slug_from_event_slug(slug: str) -> str:
    match = re.match(
        r"highest-temperature-in-(.+)-on-[a-z]+-\d{1,2}-\d{4}$",
        str(slug or "").lower(),
    )
    return match.group(1) if match else ""


def discover_temperature_event_slugs(
    *,
    target_dates: Sequence[date],
    page_fetcher: Callable[[str], Optional[str]] = default_page_fetcher,
) -> list[str]:
    """Discover exact events without granting them strategy authority."""

    wanted = set(target_dates)
    slugs: set[str] = set()
    for url in WEATHER_TEMPERATURE_PAGE_URLS:
        raw = page_fetcher(url)
        if not raw:
            continue
        for slug in extract_visible_event_slugs_from_weather_page(raw):
            event_date = local_date_from_event_slug(slug)
            if (
                slug.startswith("highest-temperature-in-")
                and "/" not in slug
                and event_date in wanted
            ):
                slugs.add(slug)
    return sorted(slugs)


def fetch_event(slug: str, fetcher: Callable[[str], Optional[str]] = default_fetcher) -> Optional[Mapping[str, Any]]:
    encoded = urllib.parse.quote(slug, safe="")
    for url in (
        f"{GAMMA_API_BASE}/events/slug/{encoded}",
        f"{GAMMA_API_BASE}/events?slug={encoded}",
    ):
        event = read_gamma_event(fetcher(url))
        if event:
            return event
    return None


def normalize_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def event_rule_text(event: Mapping[str, Any]) -> str:
    parts: list[str] = []
    for key in ("description", "resolutionSource", "rules", "title", "question"):
        value = event.get(key)
        if value:
            parts.append(str(value))
    markets = event.get("markets")
    if isinstance(markets, list):
        for market in markets:
            if not isinstance(market, Mapping):
                continue
            for key in ("resolutionSource", "description", "rules", "question"):
                value = market.get(key)
                if value:
                    parts.append(str(value))
    return normalize_text(" ".join(parts))


def infer_family(text: str) -> str:
    low = text.lower()
    # Check HKO first: weather.gov.hk contains the weather.gov substring but
    # is not the US NOAA/WRH source family.
    if "weather.gov.hk" in low or "hong kong observatory" in low or "hko daily extract" in low:
        return "HKO"
    if "weather.gov" in low or "noaa" in low or "national weather service" in low:
        return "NOAA_WRH"
    if "wunderground" in low or "weather underground" in low:
        return "WU"
    if "aviationweather" in low or "metar" in low:
        return "METAR"
    return "UNKNOWN"


def station_hint(text: str, fallback: str = "") -> str:
    raw = str(text or "")
    fallback = fallback.upper()
    url_tail = re.findall(r"(?:SITE=|/)([A-Z0-9]{4})(?:[/?#.\s]|$)", raw.upper())
    if url_tail:
        if fallback and fallback in url_tail:
            return fallback
        return url_tail[-1]
    up = raw.upper()
    candidates = re.findall(r"\b[A-Z]{4}\b", up)
    blocked = {
        "NOAA",
        "TEMP",
        "HIGH",
        "RULE",
        "THIS",
        "WILL",
        "FROM",
        "DAILY",
        "DATE",
        "TIME",
        "THAT",
        "ONLY",
        "CITY",
        "SITE",
        "HERE",
        "YORK",
        "WITH",
        "MORE",
        "LESS",
    }
    for candidate in candidates:
        if candidate not in blocked:
            return candidate
    return fallback.upper()


def first_sentence_with_resolution(text: str) -> str:
    if not text:
        return ""
    # Preserve the complete normalized rule block.  Sentence splitting is not
    # safe evidence handling here: periods in names such as ``William P.`` and
    # ``Marcos A.`` previously truncated KHOU/MPMG before the station identity.
    return normalize_text(text)[:4000]


def _safe_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if value in (None, ""):
        return None
    text = str(value).lower().strip()
    if text in {"true", "1", "yes"}:
        return True
    if text in {"false", "0", "no"}:
        return False
    return None


def infer_unit(event: Mapping[str, Any], cfg: Mapping[str, Any], rule_text: str) -> str:
    low = " ".join(
        [
            str(event.get("title") or ""),
            str(event.get("question") or ""),
            str(rule_text or ""),
            str(cfg.get("resolution_note") or ""),
        ]
    ).lower()
    # Resolution rules often mention both units in a UI instruction such as
    # "toggle between Fahrenheit and Celsius".  Prefer the explicit unit of
    # the temperature being resolved, not any later help text.
    explicit = re.search(
        r"(?:highest|max(?:imum)?)\s+temperature.{0,160}?\b(degrees?\s+)?(celsius|fahrenheit)\b",
        low,
    )
    if explicit:
        return "C" if explicit.group(2) == "celsius" else "F"
    if re.search(r"(?:recorded|temperature|range).{0,80}?°\s*c\b", low):
        return "C"
    if re.search(r"(?:recorded|temperature|range).{0,80}?°\s*f\b", low):
        return "F"
    return "unknown"


def build_row(icao: str, cfg: Mapping[str, Any], local_date: date, event: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    city_slug = str(cfg.get("polymarket_city") or "").strip().lower()
    slug = make_weather_slug(city_slug, local_date)
    source_url = str(cfg.get("source_url") or "")
    configured_text = " ".join([source_url, str(cfg.get("resolution_note") or ""), str(cfg.get("source") or "")])
    configured_family = infer_family(configured_text)
    configured_station = station_hint(configured_text, icao)
    if configured_family == "HKO":
        configured_station = "HKO"
    configured_unit = market_unit_for_station(icao)
    configured_timezone = str(cfg.get("tz") or "")
    passport = market_source_passport(icao, city=cfg.get("name"), event_url=f"https://polymarket.com/event/{slug}")
    timezone_issues: list[str] = []
    try:
        ZoneInfo(configured_timezone)
    except (ZoneInfoNotFoundError, ValueError):
        timezone_issues.append(f"timezone_invalid:{configured_timezone or 'missing'}")
    wu_meta = WU_META.get(icao)
    if wu_meta and configured_timezone != wu_meta.get("timezone"):
        timezone_issues.append(f"wu_timezone_mismatch:{configured_timezone}!={wu_meta.get('timezone')}")
    timezone_status = "match" if not timezone_issues else "mismatch"
    passport_fields = {
        "configured_market_unit": configured_unit,
        "configured_timezone": configured_timezone,
        "timezone_status": timezone_status,
        "passport_strict_source_identity": passport.strict_source_identity,
        "passport_settlement_source": passport.settlement_source,
        "passport_bucket_rule": passport.bucket_rule,
    }

    if not event:
        return {
            "icao": icao,
            "city": cfg.get("name") or icao,
            "city_slug": city_slug,
            "local_date": local_date.isoformat(),
            "event_slug": slug,
            "event_found": False,
            "event_url": f"https://polymarket.com/event/{slug}",
            "configured_source_family": configured_family,
            "configured_station_hint": configured_station,
            "configured_source_url": source_url,
            **passport_fields,
            "source_match_status": "event_missing",
            "hard_override_required": True,
            "strategy_runtime_station_configured": True,
            "decision_influence": False,
            "issues": ["event_missing", *timezone_issues],
        }

    rules = event_rule_text(event)
    identity_contract = build_event_settlement_contract(
        market_station=icao,
        market_date=local_date.isoformat(),
        event=event,
        fetched_at_utc=now_utc(),
    )
    poly_family = infer_family(rules)
    poly_station = station_hint(rules, "")
    if poly_family == "HKO":
        poly_station = "HKO"
    poly_unit = infer_unit(event, cfg, rules)
    issues: list[str] = list(timezone_issues)
    warnings: list[str] = []
    if poly_family == "UNKNOWN":
        issues.append("polymarket_resolution_family_unknown")
    if configured_family == "UNKNOWN":
        warnings.append("configured_source_family_unknown")
    if poly_family != "UNKNOWN" and configured_family != "UNKNOWN" and poly_family != configured_family:
        # Source authority is event-date specific. A stale static family is
        # retained as migration evidence, but cannot override a proven exact
        # Polymarket contract or make the dynamic contract unhealthy.
        warnings.append(
            f"configured_source_family_drift:{configured_family}!={poly_family}"
        )
    if poly_station and configured_station and poly_station != configured_station:
        issues.append(f"station_mismatch:{configured_station}!={poly_station}")
    if poly_unit != "unknown" and configured_unit != poly_unit:
        issues.append(f"unit_mismatch:{configured_unit}!={poly_unit}")
    if not passport.strict_source_identity:
        issues.append("passport_source_identity_not_strict")
    if not passport.settlement_source:
        issues.append("passport_settlement_source_missing")
    if identity_contract.get("identity_status") != "MATCH":
        issues.append(
            "settlement_identity_"
            + str(identity_contract.get("identity_status") or "UNPROVEN").lower()
        )
    if identity_contract.get("settlement_identity_ready") is not True:
        issues.append("settlement_identity_not_ready")

    if not issues:
        match = "match"
    elif any(
        item.startswith(("station_mismatch", "source_family_mismatch", "unit_mismatch"))
        for item in issues
    ):
        match = "mismatch"
    else:
        match = "needs_manual_review"

    return {
        "icao": icao,
        "city": cfg.get("name") or icao,
        "city_slug": city_slug,
        "local_date": local_date.isoformat(),
        "event_slug": slug,
        "event_found": True,
        "event_active": _safe_bool(event.get("active")),
        "event_closed": _safe_bool(event.get("closed")),
        "market_unit": poly_unit,
        **passport_fields,
        "polymarket_resolution_family": poly_family,
        "polymarket_station_hint": poly_station,
        "configured_source_family": configured_family,
        "configured_station_hint": configured_station,
        "source_match_status": match,
        "hard_override_required": poly_family in {"NOAA_WRH", "WU", "HKO"},
        "rule_excerpt": first_sentence_with_resolution(rules),
        "configured_source_url": source_url,
        "resolution_source_url": identity_contract.get("resolution_source_url"),
        "declared_station_code": identity_contract.get("declared_station_code"),
        "declared_station_name": identity_contract.get("declared_station_name"),
        "resolution_table_or_field": identity_contract.get("resolution_table_or_field"),
        "source_precision": identity_contract.get("source_precision"),
        "finalization_rule": identity_contract.get("finalization_rule"),
        "contract_fetched_at_utc": identity_contract.get("contract_fetched_at_utc"),
        "contract_hash": identity_contract.get("contract_hash"),
        "settlement_identity_status": identity_contract.get("identity_status"),
        "settlement_identity_ready": identity_contract.get("settlement_identity_ready"),
        "settlement_identity_reasons": identity_contract.get("identity_reasons"),
        "event_url": f"https://polymarket.com/event/{slug}",
        "strategy_runtime_station_configured": True,
        "decision_influence": False,
        "warnings": warnings,
        "issues": issues,
    }


def build_discovered_row(
    *,
    slug: str,
    event: Mapping[str, Any],
    fetched_at_utc: str,
) -> dict[str, Any]:
    """Build a source-only contract for a city not yet in strategy runtime."""

    event_date = local_date_from_event_slug(slug)
    if event_date is None:
        raise ValueError(f"event slug has no local date: {slug}")
    rules = event_rule_text(event)
    family = infer_family(rules)
    station = "HKO" if family == "HKO" else station_hint(rules, "")
    unit = infer_unit(event, {}, rules)
    identity = build_event_settlement_contract(
        market_station=station,
        market_date=event_date.isoformat(),
        event=event,
        fetched_at_utc=fetched_at_utc,
    )
    issues: list[str] = ["strategy_runtime_station_not_configured"]
    if not station:
        issues.append("polymarket_station_unproven")
    if family == "UNKNOWN":
        issues.append("polymarket_resolution_family_unknown")
    return {
        "icao": station,
        "city": event.get("title") or event.get("question") or city_slug_from_event_slug(slug),
        "city_slug": city_slug_from_event_slug(slug),
        "local_date": event_date.isoformat(),
        "event_slug": slug,
        "event_found": True,
        "event_active": _safe_bool(event.get("active")),
        "event_closed": _safe_bool(event.get("closed")),
        "market_unit": unit,
        "configured_market_unit": None,
        "configured_timezone": None,
        "timezone_status": "not_configured",
        "passport_strict_source_identity": None,
        "passport_settlement_source": None,
        "passport_bucket_rule": None,
        "polymarket_resolution_family": family,
        "polymarket_station_hint": station,
        "configured_source_family": None,
        "configured_station_hint": None,
        "source_match_status": "source_contract_discovered_strategy_unconfigured",
        "hard_override_required": family in {"NOAA_WRH", "WU", "HKO"},
        "rule_excerpt": first_sentence_with_resolution(rules),
        "configured_source_url": None,
        "resolution_source_url": identity.get("resolution_source_url"),
        "declared_station_code": identity.get("declared_station_code"),
        "declared_station_name": identity.get("declared_station_name"),
        "resolution_table_or_field": identity.get("resolution_table_or_field"),
        "source_precision": identity.get("source_precision"),
        "finalization_rule": identity.get("finalization_rule"),
        "contract_fetched_at_utc": identity.get("contract_fetched_at_utc"),
        "contract_hash": identity.get("contract_hash"),
        "settlement_identity_status": identity.get("identity_status"),
        "settlement_identity_ready": identity.get("settlement_identity_ready"),
        "settlement_identity_reasons": identity.get("identity_reasons"),
        "event_url": f"https://polymarket.com/event/{slug}",
        "strategy_runtime_station_configured": False,
        "paper_entry_allowed": False,
        "decision_influence": False,
        "issues": issues,
    }


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    _atomic_write_text(
        path,
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    handle = io.StringIO(newline="")
    writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        payload = dict(row)
        payload["issues"] = ";".join(str(x) for x in row.get("issues") or [])
        payload["settlement_identity_reasons"] = ";".join(
            str(x) for x in row.get("settlement_identity_reasons") or []
        )
        writer.writerow(payload)
    _atomic_write_text(path, handle.getvalue())


def publication_rejection_reason(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    rows = int(summary.get("rows") or 0)
    missing = int(summary.get("event_missing") or 0)
    if rows <= 0:
        return "EMPTY_AUDIT"
    if missing == rows:
        return "ALL_EVENTS_MISSING"
    return ""


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    lines = [
        "# Polymarket Settlement Source Audit",
        "",
        f"- Generated: `{payload.get('generated_at_utc')}`.",
        f"- Rows: `{summary.get('rows')}`.",
        f"- Matches: `{summary.get('matches')}`.",
        f"- Mismatches: `{summary.get('mismatches')}`.",
        f"- Needs review: `{summary.get('needs_manual_review')}`.",
        f"- Missing events: `{summary.get('event_missing')}`.",
        f"- Temperature page events discovered: `{summary.get('discovered_event_count')}`.",
        f"- Discovered events covered by an exact contract: `{summary.get('discovered_event_covered_count')}`.",
        f"- Discovered events missing an exact contract: `{summary.get('discovered_event_missing_count')}`.",
        f"- Source-contract coverage: `{summary.get('source_contract_coverage_status')}`.",
        f"- Markets observed but not enabled in strategy runtime: `{summary.get('strategy_runtime_unconfigured_count')}`.",
        "",
        "| City / ICAO | Date | Polymarket source | Station | Config source | Config station | Status |",
        "|---|---:|---|---|---|---|---|",
    ]
    for row in rows:
        status = row.get("source_match_status")
        issues = row.get("issues") or []
        suffix = f" ({', '.join(str(x) for x in issues[:2])})" if issues else ""
        lines.append(
            f"| {row.get('city')} / `{row.get('icao')}` | {row.get('local_date')} | "
            f"`{row.get('polymarket_resolution_family') or ''}` | `{row.get('polymarket_station_hint') or ''}` | "
            f"`{row.get('configured_source_family') or ''}` | `{row.get('configured_station_hint') or ''}` | "
            f"`{status}`{suffix} |"
        )
    lines.extend(
        [
            "",
            "## Rule Excerpts",
            "",
        ]
    )
    for row in rows:
        excerpt = str(row.get("rule_excerpt") or "")
        if not excerpt:
            continue
        lines.append(f"### {row.get('city')} / `{row.get('icao')}`")
        lines.append(excerpt)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_audit(
    *,
    target_dates: Sequence[date],
    fetcher: Callable[[str], Optional[str]] = default_fetcher,
    discovered_event_slugs: Sequence[str] = (),
) -> dict[str, Any]:
    stations = read_station_assignments().get("STATIONS")
    if not isinstance(stations, Mapping):
        stations = {}
    requests: list[tuple[str, Mapping[str, Any], date, str]] = []
    for icao, cfg in stations.items():
        if not isinstance(cfg, Mapping) or not cfg.get("polymarket_city"):
            continue
        for target_date in target_dates:
            slug = make_weather_slug(str(cfg.get("polymarket_city")), target_date)
            requests.append((str(icao).upper(), cfg, target_date, slug))
    # Each event is independent. A bounded pool keeps the 48-city audit short
    # enough to run every cycle instead of leaving a stale green report behind.
    # Keep requests serialized: Gamma can temporarily refuse even small bursts,
    # and a slow truthful audit is better than a fast all-missing false green.
    with ThreadPoolExecutor(max_workers=1) as pool:
        events = list(pool.map(lambda item: fetch_event(item[3], fetcher), requests))
    rows = [
        build_row(icao, cfg, target_date, event)
        for (icao, cfg, target_date, _slug), event in zip(requests, events)
    ]
    discovered_slugs = {
        str(slug or "").strip() for slug in discovered_event_slugs
        if str(slug or "").strip()
    }
    configured_slugs = {item[3] for item in requests}
    discovered_only = sorted(discovered_slugs - configured_slugs)
    discovered_events = [fetch_event(slug, fetcher) for slug in discovered_only]
    fetched_at = now_utc()
    for slug, event in zip(discovered_only, discovered_events):
        if event:
            rows.append(
                build_discovered_row(
                    slug=slug,
                    event=event,
                    fetched_at_utc=fetched_at,
                )
            )
    rows.sort(key=lambda row: (str(row.get("local_date") or ""), str(row.get("city_slug") or "")))
    summary = {
        "rows": len(rows),
        "matches": sum(1 for row in rows if row.get("source_match_status") == "match"),
        "mismatches": sum(1 for row in rows if row.get("source_match_status") == "mismatch"),
        "needs_manual_review": sum(1 for row in rows if row.get("source_match_status") == "needs_manual_review"),
        "event_missing": sum(1 for row in rows if row.get("source_match_status") == "event_missing"),
        "hard_override_required": sum(1 for row in rows if row.get("hard_override_required")),
        "discovered_event_count": len(discovered_slugs),
        "source_contract_row_count": len(rows),
        "strategy_runtime_unconfigured_count": sum(
            row.get("strategy_runtime_station_configured") is False for row in rows
        ),
        "strategy_runtime_unconfigured_events": sorted(
            str(row.get("event_slug") or "")
            for row in rows
            if row.get("strategy_runtime_station_configured") is False
        ),
        "settlement_identity_matches": sum(
            row.get("settlement_identity_status") == "MATCH" for row in rows
        ),
        "settlement_identity_mismatches": sum(
            row.get("settlement_identity_status") == "MISMATCH" for row in rows
        ),
        "settlement_identity_unproven": sum(
            row.get("settlement_identity_status") not in {"MATCH", "MISMATCH"}
            for row in rows
        ),
        "configured_source_family_drift_count": sum(
            any(
                str(item).startswith("configured_source_family_drift:")
                for item in (row.get("warnings") or [])
            )
            for row in rows
        ),
    }
    covered_event_slugs = {
        str(row.get("event_slug") or "")
        for row in rows
        if row.get("event_found") is True and row.get("contract_hash")
    }
    missing_discovered_events = sorted(discovered_slugs - covered_event_slugs)
    summary["discovered_event_covered_count"] = len(
        discovered_slugs & covered_event_slugs
    )
    summary["discovered_event_missing_count"] = len(missing_discovered_events)
    summary["discovered_event_missing_events"] = missing_discovered_events
    summary["source_contract_coverage_status"] = (
        "NO_EVIDENCE"
        if not discovered_slugs
        else "BROKEN"
        if missing_discovered_events
        else "PROVEN"
    )
    return {
        "generated_at_utc": now_utc(),
        "mode": "read_only_polymarket_settlement_source_audit",
        "schema_version": 1,
        "target_dates": [item.isoformat() for item in target_dates],
        "summary": summary,
        "rows": rows,
    }


def run_polymarket_settlement_source_audit(
    *,
    target_dates: Optional[Sequence[date]] = None,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    fetcher: Callable[[str], Optional[str]] = default_fetcher,
    page_fetcher: Callable[[str], Optional[str]] = default_page_fetcher,
) -> dict[str, Any]:
    dates = list(target_dates or [date.today(), date.today() + timedelta(days=1)])
    discovered = discover_temperature_event_slugs(
        target_dates=dates,
        page_fetcher=page_fetcher,
    )
    payload = build_audit(
        target_dates=dates,
        fetcher=fetcher,
        discovered_event_slugs=discovered,
    )
    rejection = publication_rejection_reason(payload)
    if rejection:
        payload["publication_status"] = "REJECTED"
        payload["publication_rejection_reason"] = rejection
        rejected_path = output_json.with_name(f"{output_json.stem}.rejected.json")
        write_json(rejected_path, payload)
        return payload
    payload["publication_status"] = "PUBLISHED"
    if output_json.exists():
        previous_path = output_json.with_name(f"{output_json.stem}.previous.json")
        _atomic_write_text(previous_path, output_json.read_text(encoding="utf-8"))
    write_json(output_json, payload)
    write_csv(output_csv, payload["rows"])
    _atomic_write_text(output_md, render_markdown(payload))
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", default=date.today().isoformat(), help="Base market date YYYY-MM-DD.")
    parser.add_argument("--day-offsets", default="0,1", help="Comma-separated date offsets from --date.")
    parser.add_argument("--output-json", type=Path, default=OUTPUT_JSON)
    parser.add_argument("--output-md", type=Path, default=OUTPUT_MD)
    parser.add_argument("--output-csv", type=Path, default=OUTPUT_CSV)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    base = datetime.strptime(args.date, "%Y-%m-%d").date()
    offsets = [int(item.strip()) for item in str(args.day_offsets).split(",") if item.strip()]
    target_dates = [base + timedelta(days=offset) for offset in offsets]
    payload = run_polymarket_settlement_source_audit(
        target_dates=target_dates,
        output_json=args.output_json,
        output_md=args.output_md,
        output_csv=args.output_csv,
    )
    summary = payload["summary"]
    print(
        "polymarket_settlement_source_audit "
        f"rows={summary['rows']} matches={summary['matches']} mismatches={summary['mismatches']} "
        f"needs_review={summary['needs_manual_review']} missing={summary['event_missing']} "
        f"publication={payload.get('publication_status')}"
    )


if __name__ == "__main__":
    main()
