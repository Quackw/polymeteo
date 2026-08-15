#!/usr/bin/env python3
"""Refresh settlement outcomes for completed paper pair markets."""
from __future__ import annotations

import argparse
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from pair_settlement import CACHE_NAME, event_slug
from build_weatherbuck_v2 import iter_json_array_field, iter_json_mapping_field


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
DEFAULT_CONTROL_MANIFEST = ROOT / "config" / "screenshot_control_official_closeouts.json"
SETTLEMENT_SCHEMA_VERSION = 2
CANONICAL = re.compile(r"weather_strategy_arbiter_\d{4}-\d{2}-\d{2}\.json")
WEATHERBUCK_STATE_FILES = (
    "weatherbuck_state.json",
    "weatherbuck_market_hybrid_state.json",
    "weatherbuck_market_first_state.json",
)
COMPACT_SOURCE_FILES = (
    ("COMPACT_STRATEGY_PORTFOLIO_SHADOW.json", "selected"),
    ("compact_portfolio_execution_shadow_state.json", "orders"),
)
DEGREE_TRANSITION_COHORT_DIRS = (
    Path("degree_transition_fee_v9"),
    Path("degree_transition_fee_v8"),
    Path("degree_transition_fee_v7"),
    Path("degree_transition_fee_v4"),
)
AIRPORT_TRANSITION_STATE = Path("airport_degree_transition_shadow_v1/state.json")
WEATHER_REPRICE_STRATEGY_LAB_STATE = Path(
    "weather_reprice_strategy_lab_v1/state.json"
)
EVENT_SLUG_DATE = re.compile(r"-on-([a-z]+)-(\d{1,2})-(\d{4})$")
LEGACY_EVENT_CITIES = {
    "EDDM": "munich",
    "EFHK": "helsinki",
    "EHAM": "amsterdam",
    "EPWA": "warsaw",
    "LFPB": "paris",
    "LIMC": "milan",
    "LTFM": "istanbul",
    "NZWN": "wellington",
    "OEJN": "jeddah",
    "OPKC": "karachi",
    "RCSS": "taipei",
    "RJTT": "tokyo",
    "RKPK": "busan",
    "RKSI": "seoul",
    "RPLL": "manila",
    "UUWW": "moscow",
    "VILK": "lucknow",
    "WMKK": "kuala-lumpur",
    "WSSS": "singapore",
    "ZBAA": "beijing",
    "ZGGG": "guangzhou",
    "ZGSZ": "shenzhen",
    "ZHHH": "wuhan",
    "ZSPD": "shanghai",
    "ZSQD": "qingdao",
    "ZUCK": "chongqing",
    "ZUUU": "chengdu",
}


def row_event_slug(row: dict[str, Any]) -> str:
    return event_slug(row.get("event_url")) or str(row.get("event_slug") or "").strip("/")


def weather_reprice_strategy_lab_slugs(out: Path, today: date) -> set[str]:
    """Return exact past-event slugs for unresolved strategy-lab positions.

    The strategy lab keeps each alternative exit policy as a separate active
    row.  Event discovery therefore deduplicates by slug, while settlement
    remains token-exact in ``load_token_settlements``.  Closed rows and future
    market dates must never expand the refresh surface.
    """

    state = read(out / WEATHER_REPRICE_STRATEGY_LAB_STATE)
    active = state.get("active_positions") or {}
    if not isinstance(active, dict):
        return set()
    slugs: set[str] = set()
    for row in active.values():
        if not isinstance(row, dict):
            continue
        try:
            market_day = date.fromisoformat(
                str(row.get("local_date") or row.get("market_date") or "")
            )
        except ValueError:
            continue
        slug = row_event_slug(row)
        if (
            market_day < today
            and slug
            and event_slug_market_date(slug) == market_day.isoformat()
        ):
            slugs.add(slug)
    return slugs


def legacy_transition_event_slug(position: dict[str, Any]) -> str:
    """Build an untrusted event candidate for a pre-identity position.

    The exact position token must still appear in the fetched official event
    before the settlement adapter can close anything.
    """

    station_contract = (
        (position.get("entry_passport") or {}).get("station_contract") or {}
        if isinstance(position.get("entry_passport"), dict)
        else {}
    )
    icao = str(
        position.get("icao")
        or position.get("settlement_station")
        or position.get("market_station")
        or station_contract.get("settlement_station")
        or station_contract.get("market_station")
        or ""
    ).upper()
    city_slug = LEGACY_EVENT_CITIES.get(icao)
    if not city_slug:
        # The oldest rows stored only the display label, for example
        # ``Munich 🇩🇪`` or ``Chengdu / Shuangliu 🇨🇳``.  The market city is
        # the part before the optional station suffix.
        city_label = str(position.get("city") or "").split("/", 1)[0]
        city_slug = re.sub(r"[^a-z0-9]+", "-", city_label.lower()).strip("-")
    try:
        market_day = date.fromisoformat(str(position.get("market_date") or ""))
    except ValueError:
        return ""
    if not city_slug:
        return ""
    month = market_day.strftime("%B").lower()
    return (
        f"highest-temperature-in-{city_slug}-on-"
        f"{month}-{market_day.day}-{market_day.year}"
    )


def nested_rows(value: Any):
    """Yield dictionaries from a paper position without changing its state."""

    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from nested_rows(child)
    elif isinstance(value, list):
        for child in value:
            yield from nested_rows(child)


def event_slug_market_date(slug: str) -> str | None:
    """Return the civil market date encoded by a canonical event slug."""

    match = EVENT_SLUG_DATE.search(str(slug or "").strip("/").lower())
    if not match:
        return None
    try:
        return datetime.strptime("-".join(match.groups()), "%B-%d-%Y").date().isoformat()
    except ValueError:
        return None


def cached_event_token_ids(record: Any) -> set[str] | None:
    """Return the exact fetched event token roster when it is available.

    ``None`` means the cache predates the roster contract or the fetch did not
    produce any usable identity evidence.  Resolved legacy records remain
    provable through their exact payout map.
    """

    if not isinstance(record, dict):
        return None
    roster_present = False
    tokens = {
        str(token)
        for token in (record.get("event_token_ids") or [])
        if str(token)
    }
    roster_present = bool(tokens)
    market_rows = record.get("market_token_ids") or []
    if isinstance(market_rows, list):
        for row in market_rows:
            if not isinstance(row, dict):
                continue
            market_tokens = {
                str(token)
                for token in (row.get("token_ids") or [])
                if str(token)
            }
            roster_present = roster_present or bool(market_tokens)
            tokens.update(market_tokens)
    settlements = record.get("token_settlements")
    if isinstance(settlements, dict) and settlements:
        roster_present = True
        tokens.update(str(token) for token in settlements if str(token))
    return tokens if roster_present else None


def cohort_transition_state_slugs(
    out: Path,
    today: date,
    cohort_dir: Path,
) -> set[str]:
    """Discover completed markets owned by the degree-transition shadow.

    New positions carry the event slug directly.  Older positions are
    recoverable by matching their token ids against the immutable prefilter
    census, so a deployment upgrade cannot strand them forever.
    """

    state = read(out / cohort_dir / "state.json")
    positions = []
    for collection in ("active", "awaiting_settlement"):
        values = state.get(collection, {})
        if isinstance(values, dict):
            positions.extend(
                row for row in values.values() if isinstance(row, dict)
            )

    identity_path = out / cohort_dir / "settlement_identity_cache.json"
    identity_cache = read(identity_path)
    cache_changed = False
    slugs: set[str] = set()
    missing_tokens: set[str] = set()
    for position in positions:
        try:
            market_day = date.fromisoformat(
                str(position.get("market_date") or "")
            )
        except ValueError:
            continue
        if market_day >= today:
            continue
        position_has_slug = False
        position_tokens: set[str] = set()
        for row in nested_rows(position):
            slug = row_event_slug(row)
            if slug:
                slugs.add(slug)
                position_has_slug = True
            token = str(row.get("token_id") or "").strip()
            if token:
                position_tokens.add(token)
                cached_slug = str(identity_cache.get(token) or "").strip("/")
                if cached_slug:
                    slugs.add(cached_slug)
                    position_has_slug = True
            if slug and token and identity_cache.get(token) != slug:
                identity_cache[token] = slug
                cache_changed = True
        if position_has_slug:
            # The event resolves all token legs together.  No census fallback
            # is necessary when at least one nested record identifies it.
            continue
        candidate_slug = legacy_transition_event_slug(position)
        if candidate_slug:
            # Discovery only: do not persist an assumed identity.  A fetched
            # event remains harmless unless it contains the exact token.
            slugs.add(candidate_slug)
            continue
        missing_tokens.update(position_tokens)

    if not missing_tokens:
        if cache_changed:
            incoming = identity_path.with_name(identity_path.name + ".incoming")
            incoming.write_text(
                json.dumps(
                    identity_cache,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
            os.replace(incoming, identity_path)
        return slugs

    # The canonical settlement cache may already know old token outcomes even
    # when the entry census has rotated away.  Reverse that authoritative map
    # before touching large historical JSONL files.
    settlement_cache = read(out / CACHE_NAME)
    for slug, payload in settlement_cache.items():
        if not isinstance(payload, dict):
            continue
        tokens = payload.get("token_settlements") or {}
        if not isinstance(tokens, dict):
            continue
        matches = missing_tokens.intersection(str(token) for token in tokens)
        if not matches:
            continue
        clean_slug = str(slug or "").strip("/")
        if not clean_slug:
            continue
        slugs.add(clean_slug)
        for token in matches:
            if identity_cache.get(token) != clean_slug:
                identity_cache[token] = clean_slug
                cache_changed = True
            missing_tokens.discard(token)

    if not missing_tokens:
        if cache_changed:
            incoming = identity_path.with_name(identity_path.name + ".incoming")
            incoming.write_text(
                json.dumps(
                    identity_cache,
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
            os.replace(incoming, identity_path)
        return slugs

    census_paths = [out / cohort_dir / "prefilter_signals.jsonl"]
    census_paths.extend(
        sorted((out / cohort_dir / "census_archive").glob("*.jsonl"))
    )
    for path in census_paths:
        try:
            stream = path.open(encoding="utf-8")
        except OSError:
            continue
        with stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(row, dict):
                    continue
                if str(row.get("token_id") or "").strip() not in missing_tokens:
                    continue
                slug = row_event_slug(row)
                if slug:
                    slugs.add(slug)
                    token = str(row.get("token_id") or "").strip()
                    if token and identity_cache.get(token) != slug:
                        identity_cache[token] = slug
                        cache_changed = True
                    missing_tokens.discard(token)
                    if not missing_tokens:
                        break
        if not missing_tokens:
            break
    if cache_changed:
        incoming = identity_path.with_name(identity_path.name + ".incoming")
        incoming.write_text(
            json.dumps(
                identity_cache,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        os.replace(incoming, identity_path)
    return slugs


def transition_state_slugs(out: Path, today: date) -> set[str]:
    """Discover both the current evidence cohort and recoverable legacy rows."""

    slugs: set[str] = set()
    for cohort_dir in DEGREE_TRANSITION_COHORT_DIRS:
        slugs.update(
            cohort_transition_state_slugs(out, today, cohort_dir)
        )
    return slugs


def airport_transition_state_slugs(out: Path) -> set[str]:
    """Discover every still-open airport-transition event.

    Unlike the legacy cohorts, these positions are queried even on the same
    UTC date.  The market API remains the authority for whether the event is
    resolved, while Asian station days can legitimately finish before UTC
    rollover.
    """

    state = read(out / AIRPORT_TRANSITION_STATE)
    positions = state.get("active_positions") or {}
    slugs: set[str] = set()
    if not isinstance(positions, dict):
        return slugs
    for position in positions.values():
        if not isinstance(position, dict):
            continue
        position_slugs = {
            slug
            for row in nested_rows(position)
            if (slug := row_event_slug(row))
        }
        if not position_slugs:
            fallback = legacy_transition_event_slug(position)
            if fallback:
                position_slugs.add(fallback)
        slugs.update(position_slugs)
    return slugs


def airport_transition_settlement_readiness(
    out: Path,
    *,
    settlement_cache: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Prove active position token identity without gating observation.

    A city/date slug is only a discovery address.  Readiness additionally
    requires that the fetched event roster contains the exact active token and
    that the slug encodes the same market date.  Missing pre-resolution proof
    is explicit ``NO_EVIDENCE``; a fetched contradictory roster is ``BROKEN``.
    Neither status blocks continued paper/shadow collection.
    """

    state = read(out / AIRPORT_TRANSITION_STATE)
    cache = settlement_cache if settlement_cache is not None else read(out / CACHE_NAME)
    positions = state.get("active_positions") or {}
    if not isinstance(positions, dict):
        positions = {}
    missing: list[str] = []
    no_evidence: list[str] = []
    broken: list[str] = []
    exact_identity: list[str] = []
    discoverable = 0
    for key, position in positions.items():
        key_text = str(key)
        if not isinstance(position, dict):
            missing.append(key_text)
            no_evidence.append(f"{key}:position_not_mapping")
            continue
        key_parts = key_text.split("|")
        if len(key_parts) != 2 or not all(key_parts):
            missing.append(key_text)
            broken.append(f"{key}:state_key_invalid")
            continue
        key_station, key_market_date = key_parts
        position_station = str(
            position.get("settlement_station") or ""
        ).strip().upper()
        token = str(position.get("token_id") or "").strip()
        market_date = str(position.get("market_date") or "").strip()
        if not position_station:
            missing.append(key_text)
            broken.append(f"{key}:settlement_station_missing")
            continue
        if key_station.upper() != position_station:
            missing.append(key_text)
            broken.append(f"{key}:state_key_settlement_station_mismatch")
            continue
        if key_market_date != market_date:
            missing.append(key_text)
            broken.append(f"{key}:state_key_market_date_mismatch")
            continue
        slugs = {
            slug
            for row in nested_rows(position)
            if (slug := row_event_slug(row))
        }
        if not slugs and legacy_transition_event_slug(position):
            slugs.add(legacy_transition_event_slug(position))
        if slugs:
            discoverable += 1
        else:
            missing.append(str(key))
            no_evidence.append(f"{key}:event_slug_missing")
            continue
        try:
            date.fromisoformat(market_date)
        except ValueError:
            missing.append(str(key))
            broken.append(f"{key}:market_date_invalid")
            continue
        if not token:
            missing.append(str(key))
            broken.append(f"{key}:active_token_missing")
            continue

        exact_match = False
        explicit_token_mismatch = False
        date_mismatch = False
        identity_missing = False
        cache_slug_mismatch = False
        for slug in sorted(slugs):
            slug_date = event_slug_market_date(slug)
            if slug_date is None:
                identity_missing = True
                continue
            if slug_date != market_date:
                date_mismatch = True
                continue
            record = cache.get(slug)
            if not isinstance(record, dict):
                identity_missing = True
                continue
            cached_slug = str(record.get("event_slug") or slug).strip("/")
            if cached_slug != slug:
                cache_slug_mismatch = True
                continue
            roster = cached_event_token_ids(record)
            if roster is None:
                identity_missing = True
                continue
            if token in roster:
                exact_match = True
                break
            explicit_token_mismatch = True
        if exact_match:
            exact_identity.append(str(key))
            continue
        missing.append(str(key))
        if date_mismatch:
            broken.append(f"{key}:event_slug_market_date_mismatch")
        elif cache_slug_mismatch:
            broken.append(f"{key}:cached_event_slug_mismatch")
        elif explicit_token_mismatch:
            broken.append(f"{key}:active_token_not_in_fetched_event")
        elif identity_missing:
            no_evidence.append(f"{key}:exact_token_membership_not_yet_proven")
        else:
            no_evidence.append(f"{key}:settlement_identity_unproven")

    if broken:
        status = "BROKEN"
        reason = "active_settlement_identity_contradicted"
    elif no_evidence:
        status = "NO_EVIDENCE"
        reason = "active_settlement_identity_not_yet_proven"
    else:
        status = "PROVEN"
        reason = "all_active_tokens_match_fetched_event_slug_and_date"
    return {
        "state_path": str(AIRPORT_TRANSITION_STATE),
        "active_positions": len(positions),
        "discoverable_positions": discoverable,
        "exact_identity_positions": len(exact_identity),
        "exact_identity_position_keys": sorted(exact_identity),
        "missing_positions": sorted(missing),
        "no_evidence_positions": sorted(no_evidence),
        "broken_positions": sorted(broken),
        "status": status,
        "reason": reason,
        "ready": status == "PROVEN",
        "observation_collection_blocked": False,
    }


def cohort_settlement_readiness(
    out: Path,
    today: date,
    cohort_dir: Path = Path("degree_transition_fee_v9"),
) -> dict[str, Any]:
    """Report whether every completed cohort position has a discoverable event.

    This is deliberately an accounting check, not a trading gate.  Current-day
    positions are not eligible yet because the refresh loop only asks for an
    official outcome after the UTC day boundary.
    """

    state = read(out / cohort_dir / "state.json")
    discovered_slugs = cohort_transition_state_slugs(
        out,
        today,
        cohort_dir,
    )
    identity_cache = read(
        out / cohort_dir / "settlement_identity_cache.json"
    )
    considered = 0
    eligible = 0
    discoverable = 0
    not_yet_eligible = 0
    invalid_market_dates: list[str] = []
    missing: list[str] = []
    for lifecycle in ("active", "awaiting_settlement"):
        collection = state.get(lifecycle, {})
        if not isinstance(collection, dict):
            continue
        for key, position in collection.items():
            if not isinstance(position, dict):
                continue
            considered += 1
            try:
                market_day = date.fromisoformat(
                    str(position.get("market_date") or "")
                )
            except ValueError:
                invalid_market_dates.append(f"{lifecycle}:{key}")
                continue
            if market_day >= today:
                not_yet_eligible += 1
                continue
            eligible += 1
            position_slugs = {
                slug
                for row in nested_rows(position)
                if (slug := row_event_slug(row))
            }
            for row in nested_rows(position):
                token = str(row.get("token_id") or "").strip()
                cached_slug = str(
                    identity_cache.get(token) or ""
                ).strip("/")
                if cached_slug:
                    position_slugs.add(cached_slug)
            if not position_slugs:
                fallback = legacy_transition_event_slug(position)
                if fallback:
                    position_slugs.add(fallback)
            if position_slugs & discovered_slugs:
                discoverable += 1
            else:
                missing.append(f"{lifecycle}:{key}")
    return {
        "cohort_dir": str(cohort_dir),
        "positions_considered": considered,
        "eligible_positions": eligible,
        "not_yet_eligible_positions": not_yet_eligible,
        "discoverable_positions": discoverable,
        "invalid_market_date_positions": sorted(invalid_market_dates),
        "missing_positions": sorted(missing),
        "ready": not missing and not invalid_market_dates,
    }


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def fetch(slug: str) -> dict[str, Any]:
    url = "https://gamma-api.polymarket.com/events?" + urllib.parse.urlencode({"slug": slug})
    request = urllib.request.Request(url, headers={"User-Agent": "polymeteo-pair-settlement/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return {"resolution_status": "fetch_error", "error": str(exc), "checked_at_utc": now_utc()}
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
        return {"resolution_status": "event_unavailable", "checked_at_utc": now_utc()}
    requested_slug = str(slug or "").strip().strip("/")
    response_slug = str(payload[0].get("slug") or "").strip().strip("/")
    if response_slug != requested_slug:
        return {
            "settlement_schema_version": SETTLEMENT_SCHEMA_VERSION,
            "resolution_status": "event_slug_mismatch",
            "reason": "gamma_response_slug_mismatch",
            "checked_at_utc": now_utc(),
            "requested_event_slug": requested_slug or None,
            "event_slug": response_slug or None,
            "token_settlements": {},
            "event_token_ids": [],
            "market_token_ids": [],
            "winning_yes_markets": [],
        }
    token_settlements: dict[str, float] = {}
    event_token_ids: set[str] = set()
    market_token_ids: list[dict[str, Any]] = []
    winning_yes_markets: list[dict[str, Any]] = []
    closed_times = []
    unresolved = False
    for market in payload[0].get("markets") or []:
        if not isinstance(market, dict):
            continue
        tokens = [
            str(value).strip()
            for value in json_list(market.get("clobTokenIds"))
            if value is not None and str(value).strip()
        ]
        if not tokens:
            continue
        event_token_ids.update(tokens)
        market_token_ids.append({
            "market_slug": market.get("slug"),
            "label": market.get("groupItemTitle") or market.get("question"),
            "token_ids": tokens,
        })
        prices = json_list(market.get("outcomePrices"))
        market_resolved = (
            market.get("closed") is True
            and str(market.get("umaResolutionStatus") or "").lower() == "resolved"
        )
        if not market_resolved:
            unresolved = True
        for index, token in enumerate(tokens):
            try:
                price = float(prices[index])
            except (IndexError, TypeError, ValueError):
                continue
            if price in {0.0, 1.0}:
                token_settlements[token] = price
        yes_price: float | None = None
        if prices:
            try:
                yes_price = float(prices[0])
            except (TypeError, ValueError):
                pass
        if (
            market_resolved
            and prices
            and tokens
            and str((json_list(market.get("outcomes")) or [""])[0]).lower() == "yes"
            and yes_price == 1.0
        ):
            winning_yes_markets.append({
                "market_slug": market.get("slug"),
                "label": market.get("groupItemTitle") or market.get("question"),
                "question": market.get("question"),
                "yes_token_id": tokens[0],
                "closed_time": market.get("closedTime"),
            })
        if market.get("closedTime"):
            closed_times.append(str(market["closedTime"]))
    if not event_token_ids or not market_token_ids:
        return {
            "settlement_schema_version": SETTLEMENT_SCHEMA_VERSION,
            "resolution_status": "event_roster_unavailable",
            "reason": "gamma_event_has_no_usable_market_token_roster",
            "checked_at_utc": now_utc(),
            "event_slug": response_slug,
            "token_settlements": {},
            "event_token_ids": [],
            "market_token_ids": [],
            "winning_yes_markets": [],
        }
    return {
        "settlement_schema_version": SETTLEMENT_SCHEMA_VERSION,
        "resolution_status": "open_or_unconfirmed" if unresolved else "resolved",
        "checked_at_utc": now_utc(),
        "closed_time": max(closed_times) if closed_times else None,
        "token_settlements": token_settlements,
        "event_token_ids": sorted(event_token_ids),
        "market_token_ids": market_token_ids,
        "event_slug": response_slug,
        "winning_yes_markets": winning_yes_markets,
    }


def control_manifest_slugs(path: Path, today: date) -> set[str]:
    payload = read(path)
    result: set[str] = set()
    for row in payload.get("requests", []) if isinstance(payload, dict) else []:
        if not isinstance(row, dict):
            continue
        try:
            market_day = date.fromisoformat(str(row.get("market_date") or ""))
        except ValueError:
            continue
        slug = str(row.get("event_slug") or "").strip().strip("/")
        if market_day < today and re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
            result.add(slug)
    return result


def candidate_slugs(
    out: Path,
    today: date,
    *,
    control_manifest: Path | None = None,
) -> set[str]:
    slugs = transition_state_slugs(out, today)
    slugs.update(airport_transition_state_slugs(out))
    slugs.update(weather_reprice_strategy_lab_slugs(out, today))
    if control_manifest is not None:
        slugs.update(control_manifest_slugs(control_manifest, today))
    for path in sorted(out.glob("weather_strategy_arbiter_*.json")):
        if not CANONICAL.fullmatch(path.name):
            continue
        for row in read(path).get("rows", []):
            if not isinstance(row, dict) or row.get("mode") not in {"ADJACENT_EXCLUSION_PAIR", "FACT_CONFIRMED_PAIR"}:
                continue
            if row.get("shadow_permission") != "SHADOW_PAPER_ONLY" or row.get("status") == "paper_tp_closed":
                continue
            try:
                market_day = date.fromisoformat(str(row.get("date")))
            except ValueError:
                continue
            slug = row_event_slug(row)
            if slug and market_day < today:
                slugs.add(slug)
    for filename in WEATHERBUCK_STATE_FILES:
        path = out / filename
        if not path.exists():
            continue
        for _, row in iter_json_mapping_field(path, "cases"):
            if not isinstance(row, dict):
                continue
            try:
                market_day = date.fromisoformat(str(row.get("date")))
            except ValueError:
                continue
            slug = row_event_slug(row)
            if slug and market_day < today:
                slugs.add(slug)
    for filename, rows_key in COMPACT_SOURCE_FILES:
        path = out / filename
        if not path.exists():
            continue
        for row in iter_json_array_field(path, rows_key):
            if not isinstance(row, dict):
                continue
            try:
                market_day = date.fromisoformat(str(row.get("date") or row.get("market_date")))
            except ValueError:
                continue
            slug = row_event_slug(row)
            if slug and market_day < today:
                slugs.add(slug)
    return slugs


def refresh(
    out: Path,
    *,
    max_fetch: int = 50,
    control_manifest: Path | None = None,
) -> dict[str, Any]:
    cache_path = out / CACHE_NAME
    cache = read(cache_path)
    today = datetime.now(timezone.utc).date()
    control_slugs = (
        control_manifest_slugs(control_manifest, today)
        if control_manifest is not None else set()
    )
    slugs = sorted(candidate_slugs(
        out, today, control_manifest=control_manifest,
    ))
    cohort_readiness = cohort_settlement_readiness(out, today)
    unresolved = [
        slug for slug in slugs
        if (
            (cache.get(slug) or {}).get("resolution_status") != "resolved"
            or (
                slug in control_slugs
                and (cache.get(slug) or {}).get("settlement_schema_version")
                != SETTLEMENT_SCHEMA_VERSION
            )
        )
    ]
    fetched = unresolved[:max(0, max_fetch)]
    for slug in fetched:
        cache[slug] = fetch(slug)
    airport_readiness = airport_transition_settlement_readiness(
        out, settlement_cache=cache,
    )
    incoming = cache_path.with_name(cache_path.name + ".incoming")
    incoming.write_text(json.dumps(cache, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, cache_path)
    summary = {
        "generated_at_utc": now_utc(),
        "candidate_events": len(slugs),
        "resolved_events": sum((cache.get(slug) or {}).get("resolution_status") == "resolved" for slug in slugs),
        "open_or_unconfirmed_events": sum((cache.get(slug) or {}).get("resolution_status") != "resolved" for slug in slugs),
        "fetched_this_run": len(fetched),
        "deferred_fetches": max(0, len(unresolved) - len(fetched)),
        "degree_transition_v9": cohort_readiness,
        "airport_transition_shadow_v1": airport_readiness,
    }
    health_path = out / "PAIR_SETTLEMENT_HEALTH.json"
    health_incoming = health_path.with_name(health_path.name + ".incoming")
    health_incoming.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(health_incoming, health_path)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--max-fetch", type=int, default=50)
    parser.add_argument(
        "--control-manifest",
        type=Path,
        default=DEFAULT_CONTROL_MANIFEST,
    )
    args = parser.parse_args()
    print(json.dumps(refresh(
        args.outputs,
        max_fetch=args.max_fetch,
        control_manifest=args.control_manifest,
    ), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
