#!/usr/bin/env python3
"""Read-only market intelligence audit for Polymarket weather markets.

This report is the "market radar" above the city dispatcher.  It compares
Gamma discovery, the local weather topology/hub cache, configured dispatcher
cities, and account positions.  It never places orders and never changes live
flags.
"""

from __future__ import annotations

import csv
import importlib.util
import json
import re
import sys
import urllib.parse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from market.project_polymarket_client import GAMMA_API_BASE  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from core.project_runtime import fetch_text  # noqa: E402
from scripts.polymarket_weather_topology_watchdog import read_station_assignments  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
TOPOLOGY_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
HUB_JSON = ANALYSIS_DIR / "polymarket_connection_hub.json"
POSITIONS_JSON = ANALYSIS_DIR / "polymarket_account_positions_import.json"
CITY_PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_market_intel_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_intel_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_intel_audit.csv"


CSV_FIELDS = [
    "source",
    "market_type",
    "event_slug",
    "city_slug",
    "icao",
    "local_date",
    "active",
    "closed",
    "archived",
    "open_child_markets",
    "tokenized_child_markets",
    "dispatcher_status",
    "lifecycle_status",
    "clob_status",
    "data_api_position_status",
    "recommendation",
    "risk_flags",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def payload_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def safe_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if value in (None, ""):
        return None
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "on"}:
        return True
    if text in {"0", "false", "no", "n", "off"}:
        return False
    return None


def decode_events(raw: str | None) -> list[Mapping[str, Any]]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if isinstance(data, list):
        return [item for item in data if isinstance(item, Mapping)]
    if isinstance(data, Mapping):
        if isinstance(data.get("events"), list):
            return [item for item in data["events"] if isinstance(item, Mapping)]
        return [data]
    return []


def default_fetcher(url: str) -> Optional[str]:
    return fetch_text(
        url,
        timeout=10,
        user_agent="PolymeteoWeatherMarketIntelAudit/1.0",
        accept="application/json",
        retries=1,
        retry_delay=1,
        source="WeatherMarketIntelAudit",
        log_failures=False,
    )


def market_type_from_slug(slug: str) -> str:
    text = str(slug or "").lower()
    if text.startswith("highest-temperature-in-"):
        return "highest_temperature"
    if text.startswith("lowest-temperature-in-"):
        return "lowest_temperature"
    if "highest-temperature" in text:
        return "highest_temperature"
    if "lowest-temperature" in text:
        return "lowest_temperature"
    return "other_weather"


def city_slug_from_event_slug(slug: str) -> str:
    text = str(slug or "").lower()
    match = re.match(r"(?:highest|lowest)-temperature-in-(.+)-on-[a-z]+-\d{1,2}-\d{4}$", text)
    return match.group(1) if match else ""


def local_date_from_event_slug(slug: str) -> str:
    text = str(slug or "").lower()
    match = re.search(r"-on-([a-z]+)-(\d{1,2})-(\d{4})$", text)
    if not match:
        return ""
    try:
        return datetime.strptime("-".join(match.groups()), "%B-%d-%Y").date().isoformat()
    except ValueError:
        return ""


def dispatcher_city_index(stations_payload: Mapping[str, Any]) -> dict[str, str]:
    stations = stations_payload.get("STATIONS") if isinstance(stations_payload.get("STATIONS"), Mapping) else {}
    index: dict[str, str] = {}
    for icao, cfg in stations.items():
        if not isinstance(cfg, Mapping):
            continue
        slug = str(cfg.get("polymarket_city") or "").strip().lower()
        if slug:
            index[slug] = str(icao).upper()
    return index


def passport_by_icao(passport_payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    rows = payload_rows(passport_payload)
    return {str(row.get("icao") or "").upper(): row for row in rows if row.get("icao")}


def summarize_markets(markets: Any) -> dict[str, int]:
    if not isinstance(markets, list):
        return {"child": 0, "tokenized": 0, "open": 0}
    child = 0
    tokenized = 0
    open_count = 0
    for market in markets:
        if not isinstance(market, Mapping):
            continue
        child += 1
        token_ids = market.get("clobTokenIds") or market.get("tokenIds")
        if isinstance(token_ids, str):
            try:
                token_ids = json.loads(token_ids)
            except json.JSONDecodeError:
                token_ids = []
        has_tokens = isinstance(token_ids, list) and len([x for x in token_ids if x]) >= 2
        if has_tokens:
            tokenized += 1
        active = safe_bool(market.get("active"))
        closed = safe_bool(market.get("closed"))
        archived = safe_bool(market.get("archived"))
        accepting_orders = safe_bool(market.get("acceptingOrders") or market.get("accepting_orders"))
        if has_tokens and active is not False and closed is not True and archived is not True and accepting_orders is not False:
            open_count += 1
    return {"child": child, "tokenized": tokenized, "open": open_count}


def gamma_search_urls(limit: int = 200) -> list[tuple[str, str]]:
    queries = [
        ("highest_temperature", "highest temperature"),
        ("lowest_temperature", "lowest temperature"),
    ]
    urls: list[tuple[str, str]] = []
    for market_type, query in queries:
        encoded = urllib.parse.quote(query)
        urls.extend(
            [
                (market_type, f"{GAMMA_API_BASE}/events?active=true&closed=false&limit={limit}&search={encoded}"),
                (market_type, f"{GAMMA_API_BASE}/events?limit={limit}&search={encoded}"),
                (market_type, f"{GAMMA_API_BASE}/events?limit={limit}&tag=weather&search={encoded}"),
            ]
        )
    return urls


def discover_gamma_rows(fetcher: Callable[[str], Optional[str]] = default_fetcher) -> tuple[list[Dict[str, Any]], list[str]]:
    rows_by_slug: dict[str, Dict[str, Any]] = {}
    errors: list[str] = []
    for requested_type, url in gamma_search_urls():
        raw = fetcher(url)
        if not raw:
            errors.append(f"{requested_type}:fetch_failed")
            continue
        events = decode_events(raw)
        if not events:
            errors.append(f"{requested_type}:no_events")
            continue
        for event in events:
            slug = str(event.get("slug") or "").strip()
            haystack = " ".join(str(event.get(k) or "") for k in ("slug", "title", "question", "description")).lower()
            if not slug or "temperature" not in haystack:
                continue
            market_type = market_type_from_slug(slug)
            if market_type not in {"highest_temperature", "lowest_temperature"}:
                market_type = requested_type
            markets = summarize_markets(event.get("markets"))
            rows_by_slug[slug] = {
                "source": "gamma_direct",
                "market_type": market_type,
                "event_slug": slug,
                "city_slug": city_slug_from_event_slug(slug),
                "local_date": local_date_from_event_slug(slug),
                "active": safe_bool(event.get("active")),
                "closed": safe_bool(event.get("closed")),
                "archived": safe_bool(event.get("archived")),
                "open_child_markets": markets["open"],
                "tokenized_child_markets": markets["tokenized"],
                "child_market_count": markets["child"],
            }
    if not rows_by_slug and not errors:
        errors.append("gamma_no_matching_weather_temperature_events")
    return sorted(rows_by_slug.values(), key=lambda r: (str(r.get("market_type")), str(r.get("event_slug")))), errors


def topology_rows(topology_payload: Mapping[str, Any]) -> list[Dict[str, Any]]:
    rows: list[Dict[str, Any]] = []
    for row in payload_rows(topology_payload):
        slug = str(row.get("event_slug") or row.get("slug") or "")
        rows.append(
            {
                "source": "local_topology",
                "market_type": market_type_from_slug(slug),
                "event_slug": slug,
                "city_slug": str(row.get("city_slug") or city_slug_from_event_slug(slug)),
                "icao": str(row.get("icao") or "").upper(),
                "local_date": str(row.get("local_date") or local_date_from_event_slug(slug)),
                "active": safe_bool(row.get("event_active")),
                "closed": safe_bool(row.get("event_closed")),
                "archived": safe_bool(row.get("archived")),
                "open_child_markets": int(row.get("open_child_market_count") or 0),
                "tokenized_child_markets": int(row.get("tokenized_child_market_count") or 0),
                "child_market_count": int(row.get("child_market_count") or 0),
                "topology_status": row.get("topology_status"),
                "recommended_mode": row.get("recommended_mode"),
            }
        )
    return rows


def position_rows(position_payload: Mapping[str, Any]) -> list[Dict[str, Any]]:
    rows: list[Dict[str, Any]] = []
    positions = position_payload.get("positions")
    if not isinstance(positions, list):
        return rows
    for position in positions:
        if not isinstance(position, Mapping):
            continue
        slug = str(position.get("event_slug") or "")
        if not slug:
            continue
        rows.append(
            {
                "source": "data_api_position",
                "market_type": market_type_from_slug(slug),
                "event_slug": slug,
                "city_slug": city_slug_from_event_slug(slug),
                "icao": str(position.get("icao") or "").upper(),
                "local_date": local_date_from_event_slug(slug),
                "active": None,
                "closed": None,
                "archived": None,
                "open_child_markets": 0,
                "tokenized_child_markets": 1 if position.get("token_id") else 0,
                "position_side": position.get("side"),
                "position_shares": position.get("shares"),
                "position_value_usd": position.get("current_value_usd"),
                "position_attribution": position.get("attribution"),
            }
        )
    return rows


def merge_rows(*sources: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    merged: dict[str, Dict[str, Any]] = {}
    source_names: dict[str, set[str]] = defaultdict(set)
    for group in sources:
        for item in group:
            slug = str(item.get("event_slug") or "").strip()
            if not slug:
                continue
            row = merged.setdefault(
                slug,
                {
                    "event_slug": slug,
                    "market_type": item.get("market_type") or market_type_from_slug(slug),
                    "city_slug": item.get("city_slug") or city_slug_from_event_slug(slug),
                    "local_date": item.get("local_date") or local_date_from_event_slug(slug),
                    "open_child_markets": 0,
                    "tokenized_child_markets": 0,
                    "child_market_count": 0,
                },
            )
            source_names[slug].add(str(item.get("source") or "unknown"))
            for key in ("icao", "active", "closed", "archived", "topology_status", "recommended_mode"):
                if row.get(key) in (None, "") and item.get(key) not in (None, ""):
                    row[key] = item.get(key)
            for key in ("open_child_markets", "tokenized_child_markets", "child_market_count"):
                try:
                    row[key] = max(int(row.get(key) or 0), int(item.get(key) or 0))
                except (TypeError, ValueError):
                    pass
            if item.get("source") == "data_api_position":
                row["has_data_api_position"] = True
                row["position_attribution"] = item.get("position_attribution")
                row["position_side"] = item.get("position_side")
                row["position_shares"] = item.get("position_shares")
                row["position_value_usd"] = item.get("position_value_usd")
    for slug, row in merged.items():
        row["source"] = "+".join(sorted(source_names[slug]))
    return sorted(merged.values(), key=lambda r: (str(r.get("market_type")), str(r.get("local_date")), str(r.get("city_slug"))))


def lifecycle_status(row: Mapping[str, Any]) -> str:
    if row.get("archived") is True:
        return "archived"
    if row.get("closed") is True:
        return "closed"
    if int(row.get("open_child_markets") or 0) > 0:
        return "active_open_child"
    if int(row.get("tokenized_child_markets") or 0) > 0:
        return "tokenized_but_not_open"
    if row.get("has_data_api_position"):
        return "data_api_position_without_open_topology"
    return "discovered_without_tradeable_child"


def clob_status(row: Mapping[str, Any], sdk: Mapping[str, Any]) -> str:
    if int(row.get("open_child_markets") or 0) <= 0:
        return "not_tradeable_now"
    if not sdk.get("available"):
        return "sdk_missing"
    return "tradeable_quote_layer_visible"


def classify_recommendation(row: Mapping[str, Any], dispatcher_known: bool, passport: Mapping[str, Any] | None) -> str:
    life = str(row.get("lifecycle_status") or "")
    market_type = str(row.get("market_type") or "")
    if row.get("has_data_api_position") and life != "active_open_child":
        return "position_watch_data_api"
    if market_type == "lowest_temperature":
        return "watch_only_new_market_type"
    if not dispatcher_known and life == "active_open_child":
        return "add_to_dispatcher_shadow"
    if dispatcher_known and life == "active_open_child":
        readiness = str((passport or {}).get("readiness") or "")
        if readiness == "degraded_or_blocked":
            return "avoid_live_until_source_repaired"
        return "watch_only_existing_dispatcher"
    if life in {"archived", "closed", "tokenized_but_not_open"}:
        return "watch_only_lifecycle"
    return "avoid_live"


def risk_flags(row: Mapping[str, Any], dispatcher_known: bool, passport: Mapping[str, Any] | None) -> list[str]:
    flags: list[str] = []
    if not dispatcher_known:
        flags.append("not_in_dispatcher")
    if row.get("has_data_api_position") and int(row.get("open_child_markets") or 0) <= 0:
        flags.append("position_not_visible_as_open_topology")
    if row.get("market_type") == "lowest_temperature":
        flags.append("new_market_type_lowest_temperature")
    if row.get("archived") is True:
        flags.append("archived_market")
    if row.get("closed") is True:
        flags.append("closed_market")
    if passport and str(passport.get("readiness") or "") == "degraded_or_blocked":
        flags.append("dispatcher_source_or_mechanics_blocked")
    if int(row.get("open_child_markets") or 0) <= 0:
        flags.append("no_open_child_market")
    return flags


def sdk_status() -> Dict[str, Any]:
    v2 = importlib.util.find_spec("py_clob_client_v2") is not None
    legacy = importlib.util.find_spec("py_clob_client") is not None
    selected = "py_clob_client_v2" if v2 else "py_clob_client" if legacy else None
    return {"v2_available": v2, "legacy_available": legacy, "selected": selected, "available": bool(selected)}


def build_payload(
    *,
    topology_json: Path = TOPOLOGY_JSON,
    hub_json: Path = HUB_JSON,
    positions_json: Path = POSITIONS_JSON,
    city_passport_json: Path = CITY_PASSPORT_JSON,
    generated_at_utc: Optional[str] = None,
    fetch_gamma: bool = True,
    fetcher: Callable[[str], Optional[str]] = default_fetcher,
) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    station_payload = read_station_assignments()
    dispatcher_by_city = dispatcher_city_index(station_payload)
    passport_payload = read_json(city_passport_json, {})
    passport_index = passport_by_icao(passport_payload if isinstance(passport_payload, Mapping) else {})
    topology_payload = read_json(topology_json, {})
    hub_payload = read_json(hub_json, {})
    position_payload = read_json(positions_json, {})

    gamma_rows: list[Dict[str, Any]] = []
    gamma_errors: list[str] = []
    if fetch_gamma:
        gamma_rows, gamma_errors = discover_gamma_rows(fetcher=fetcher)

    rows = merge_rows(
        gamma_rows,
        topology_rows(topology_payload if isinstance(topology_payload, Mapping) else {}),
        position_rows(position_payload if isinstance(position_payload, Mapping) else {}),
    )
    sdk = sdk_status()
    for row in rows:
        city_slug = str(row.get("city_slug") or "")
        icao = str(row.get("icao") or dispatcher_by_city.get(city_slug) or "").upper()
        row["icao"] = icao
        dispatcher_known = bool(icao or city_slug in dispatcher_by_city)
        row["dispatcher_status"] = "known" if dispatcher_known else "new_or_unmapped"
        passport = passport_index.get(icao) if icao else None
        row["lifecycle_status"] = lifecycle_status(row)
        row["clob_status"] = clob_status(row, sdk)
        row["data_api_position_status"] = "position_seen" if row.get("has_data_api_position") else "no_position"
        row["recommendation"] = classify_recommendation(row, dispatcher_known, passport)
        row["risk_flags"] = ",".join(risk_flags(row, dispatcher_known, passport))

    summary = {
        "rows": len(rows),
        "gamma_direct_rows": len(gamma_rows),
        "gamma_errors": gamma_errors,
        "dispatcher_cities": len(dispatcher_by_city),
        "known_dispatcher_rows": sum(1 for row in rows if row.get("dispatcher_status") == "known"),
        "new_or_unmapped_rows": sum(1 for row in rows if row.get("dispatcher_status") == "new_or_unmapped"),
        "highest_temperature_rows": sum(1 for row in rows if row.get("market_type") == "highest_temperature"),
        "lowest_temperature_rows": sum(1 for row in rows if row.get("market_type") == "lowest_temperature"),
        "active_open_child_rows": sum(1 for row in rows if row.get("lifecycle_status") == "active_open_child"),
        "data_api_position_rows": sum(1 for row in rows if row.get("has_data_api_position")),
        "recommendations": dict(Counter(str(row.get("recommendation") or "unknown") for row in rows)),
        "lifecycle": dict(Counter(str(row.get("lifecycle_status") or "unknown") for row in rows)),
        "hub_status": (hub_payload.get("summary") or {}).get("status") if isinstance(hub_payload, Mapping) else None,
        "hub_quote_rows": (hub_payload.get("summary") or {}).get("quote_rows") if isinstance(hub_payload, Mapping) else None,
        "hub_open_child_markets": (hub_payload.get("summary") or {}).get("open_child_markets") if isinstance(hub_payload, Mapping) else None,
        "clob_sdk": sdk,
    }
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_intel_audit",
        "read_only": True,
        "live_flags_changed": False,
        "real_polymarket_order_sent": False,
        "source_paths": {
            "topology": str(topology_json),
            "hub": str(hub_json),
            "positions": str(positions_json),
            "city_passport": str(city_passport_json),
        },
        "summary": summary,
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Intel Audit",
        "",
        f"- Generated: `{payload.get('generated_at_utc')}`",
        "- Read-only: no orders, no live flag changes.",
        f"- Rows: **{summary.get('rows', 0)}**",
        f"- Gamma direct rows: **{summary.get('gamma_direct_rows', 0)}**",
        f"- Dispatcher cities: **{summary.get('dispatcher_cities', 0)}**",
        f"- Active/open rows: **{summary.get('active_open_child_rows', 0)}**",
        f"- Data API position rows: **{summary.get('data_api_position_rows', 0)}**",
        f"- Hub: `{summary.get('hub_status')}` quotes={summary.get('hub_quote_rows')} open_child={summary.get('hub_open_child_markets')}",
        f"- CLOB SDK: `{(summary.get('clob_sdk') or {}).get('selected') or 'missing'}`",
    ]
    gamma_errors = summary.get("gamma_errors") if isinstance(summary.get("gamma_errors"), list) else []
    if gamma_errors:
        lines.extend(["", "## Gamma Discovery Issues"])
        for err in gamma_errors[:12]:
            lines.append(f"- `{err}`")
    lines.extend(["", "## Recommendations"])
    recs = summary.get("recommendations") if isinstance(summary.get("recommendations"), Mapping) else {}
    if recs:
        for key, value in sorted(recs.items()):
            lines.append(f"- `{key}`: **{value}**")
    else:
        lines.append("- No rows.")

    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    focus = [
        row
        for row in rows
        if row.get("recommendation") in {"add_to_dispatcher_shadow", "position_watch_data_api", "avoid_live_until_source_repaired", "watch_only_new_market_type"}
    ]
    lines.extend(["", "## Focus Rows"])
    if focus:
        lines.append("| Rec | Type | City | ICAO | Date | Lifecycle | CLOB | Risk | Slug |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for row in focus[:80]:
            lines.append(
                "| {rec} | {typ} | {city} | `{icao}` | {date} | `{life}` | `{clob}` | {risk} | `{slug}` |".format(
                    rec=row.get("recommendation"),
                    typ=row.get("market_type"),
                    city=row.get("city_slug") or "?",
                    icao=row.get("icao") or "",
                    date=row.get("local_date") or "",
                    life=row.get("lifecycle_status"),
                    clob=row.get("clob_status"),
                    risk=row.get("risk_flags") or "",
                    slug=row.get("event_slug"),
                )
            )
    else:
        lines.append("- No focus rows.")

    lines.extend(
        [
            "",
            "## Next Use",
            "- `add_to_dispatcher_shadow`: candidate city-market to onboard as watch/shadow first.",
            "- `position_watch_data_api`: account has/knows a position but current topology is not open; keep in closeout/account tracking.",
            "- `watch_only_new_market_type`: lowest-temperature or new format; collect history before live.",
            "- `avoid_live_until_source_repaired`: dispatcher knows it, but passport/source/mechanics are not live-safe.",
            "",
        ]
    )
    return "\n".join(lines)


def run_weather_market_intel_audit(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    fetch_gamma: bool = True,
    fetcher: Callable[[str], Optional[str]] = default_fetcher,
) -> Dict[str, Any]:
    payload = build_payload(fetch_gamma=fetch_gamma, fetcher=fetcher)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_weather_market_intel_audit()
    summary = payload.get("summary", {})
    print(
        "weather_market_intel_audit "
        f"rows={summary.get('rows', 0)} "
        f"gamma={summary.get('gamma_direct_rows', 0)} "
        f"active_open={summary.get('active_open_child_rows', 0)} "
        f"new_or_unmapped={summary.get('new_or_unmapped_rows', 0)} "
        f"lowest={summary.get('lowest_temperature_rows', 0)} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
