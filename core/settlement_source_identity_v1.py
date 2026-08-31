"""Fail-closed, event-specific settlement source identity.

This module is evidence-only.  Operational weather availability is kept
separate from the contract which owns settlement and from finalized truth.
It has no trading, sizing, probability, owner, or PnL authority.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence
from urllib.parse import urlsplit, urlunsplit


SCHEMA_VERSION = "settlement_source_identity_v1"

SETTLEMENT_IDENTITY_MISSING = "SETTLEMENT_IDENTITY_MISSING"
DECLARED_STATION_MISMATCH = "DECLARED_STATION_MISMATCH"
RESOLUTION_URL_MISMATCH = "RESOLUTION_URL_MISMATCH"
BACKEND_PROXY_UNPROVEN = "BACKEND_PROXY_UNPROVEN"
OFFICIAL_SOURCE_CONTRADICTION = "OFFICIAL_SOURCE_CONTRADICTION"
EVENT_STATION_SWITCH_UNROUTED = "EVENT_STATION_SWITCH_UNROUTED"
FINALIZED_HISTORY_MISSING = "FINALIZED_HISTORY_MISSING"
OPERATIONAL_SOURCE_ONLY = "OPERATIONAL_SOURCE_ONLY"
OPERATIONAL_SETTLEMENT_PARITY_UNPROVEN = "OPERATIONAL_SETTLEMENT_PARITY_UNPROVEN"


# This is deliberately a tiny evidence registry, not a general airport-name
# resolver.  Entries are added only when the official contract can otherwise
# collapse two different physical stations into one identity.  Never infer a
# station from the city name.
PROVEN_STATION_IDENTITIES = {
    "JINNAH INTERNATIONAL AIRPORT": {
        "code": "OPKC",
        "name": "Jinnah International Airport",
    },
    "MASROOR AIRBASE": {
        "code": "OPMR",
        "name": "Masroor Airbase",
    },
    "MASROOR AIR BASE": {
        "code": "OPMR",
        "name": "Masroor Airbase",
    },
}


EXACT_WU_URLS = {
    "ZGSZ": "https://www.wunderground.com/history/daily/cn/shenzhen/ZGSZ",
    "CYYZ": "https://www.wunderground.com/history/daily/ca/mississauga/CYYZ",
    "FACT": "https://www.wunderground.com/history/daily/za/matroosfontein/FACT",
    "RKSI": "https://www.wunderground.com/history/daily/kr/incheon/RKSI",
    "SAEZ": "https://www.wunderground.com/history/daily/ar/ezeiza/SAEZ",
    "SBGR": "https://www.wunderground.com/history/daily/br/guarulhos/SBGR",
    "WMKK": "https://www.wunderground.com/history/daily/my/sepang-district/WMKK",
}

SOURCE_DIVERGENCE_GATES = frozenset({"EDDM", "EFHK", "EPWA", "ZSPD"})


def _clean_url(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    parsed = urlsplit(text)
    return urlunsplit(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path.rstrip("/"),
            parsed.query,
            "",
        )
    )


def _hash(payload: Mapping[str, Any]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _text(event: Mapping[str, Any]) -> str:
    values: list[str] = []
    for key in ("title", "question", "description", "rules"):
        if event.get(key):
            values.append(str(event[key]))
    for market in event.get("markets") or []:
        if not isinstance(market, Mapping):
            continue
        for key in ("question", "description", "rules"):
            if market.get(key):
                values.append(str(market[key]))
    return " ".join(values)


def _resolution_urls(event: Mapping[str, Any]) -> list[str]:
    values: list[str] = []
    if event.get("resolutionSource"):
        values.append(str(event["resolutionSource"]))
    for market in event.get("markets") or []:
        if isinstance(market, Mapping) and market.get("resolutionSource"):
            values.append(str(market["resolutionSource"]))
    # NOAA/HKO events sometimes publish the authoritative URL inside the
    # immutable rule text instead of the Gamma resolutionSource field.  Only
    # accept known settlement-source hosts; never collect the event page or a
    # nearby arbitrary link.
    if not values:
        for raw in re.findall(r"https?://[^\s<>'\"]+", _text(event)):
            candidate = raw.rstrip(".,);]")
            host = urlsplit(candidate).netloc.lower()
            if host in {"www.weather.gov", "weather.gov", "www.weather.gov.hk", "weather.gov.hk"}:
                values.append(candidate)
    return list(dict.fromkeys(_clean_url(value) for value in values if _clean_url(value)))


def _station_from_url(url: str) -> str:
    parsed = urlsplit(url)
    query_match = re.search(
        r"(?:^|&)site=([A-Z0-9]{3,5})(?:&|$)",
        parsed.query,
        flags=re.IGNORECASE,
    )
    if query_match:
        return query_match.group(1).upper()
    parts = [part for part in parsed.path.upper().split("/") if part]
    return parts[-1] if parts and re.fullmatch(r"[A-Z0-9]{3,5}", parts[-1]) else ""


def _canonical_station_from_name(name: str) -> tuple[str, str] | None:
    normalized = re.sub(r"\s+", " ", str(name or "").strip()).upper()
    normalized = re.sub(r"\s+STATION$", "", normalized)
    identity = PROVEN_STATION_IDENTITIES.get(normalized)
    if not identity:
        return None
    return str(identity["code"]), str(identity["name"])


def _declared_station(event: Mapping[str, Any], url: str) -> tuple[str, str]:
    explicit_code = str(event.get("declared_station_code") or "").strip().upper()
    explicit_name = str(event.get("declared_station_name") or "").strip()
    if explicit_code:
        named_identity = _canonical_station_from_name(explicit_name)
        if named_identity and named_identity[0] != explicit_code:
            # The upstream audit may have derived the code from the URL while
            # preserving a contradictory station name from the rules.  The
            # rule-side identity must remain rule-side; the URL-side code is
            # stored separately and compared below.
            return named_identity
        return explicit_code, explicit_name
    text = _text(event)
    if "HONG KONG OBSERVATORY" in text.upper() or "HKO DAILY EXTRACT" in text.upper():
        return "HKO", explicit_name or "Hong Kong Observatory"
    if not explicit_name:
        # Current weather-event rules use the stable phrase
        # "recorded at the <name> Station". Preserve the event text rather
        # than inventing a name from the ICAO or a local registry.
        match = re.search(
            r"recorded\s+at\s+the\s+(.+?)\s+Station\b",
            text,
            flags=re.IGNORECASE,
        )
        if match:
            explicit_name = f"{match.group(1).strip()} Station"
        else:
            noaa_match = re.search(
                r"recorded\s+by\s+NOAA\s+at\s+the\s+(.+?)(?:\s+Station)?\s+in\s+degrees\b",
                text,
                flags=re.IGNORECASE,
            )
            if noaa_match:
                explicit_name = noaa_match.group(1).strip()
                if not explicit_name.lower().endswith("station"):
                    explicit_name = f"{explicit_name} Station"
    # A rule-text station name has priority over the URL code for the declared
    # side of the contract.  The URL identity is preserved separately below.
    # This prevents a contradictory URL from silently relabelling the station
    # named by the rules.
    named_identity = _canonical_station_from_name(explicit_name)
    if named_identity:
        return named_identity
    return _station_from_url(url), explicit_name


def build_event_settlement_contract(
    *,
    market_station: str,
    market_date: str,
    event: Mapping[str, Any],
    fetched_at_utc: str | None = None,
) -> dict[str, Any]:
    """Build one immutable contract from the exact event, never a city URL."""

    station = str(market_station or "").strip().upper()
    urls = _resolution_urls(event)
    url = urls[0] if len(urls) == 1 else ""
    declared_code, declared_name = _declared_station(event, url)
    url_station_code = _station_from_url(url)
    rule_text = _text(event)
    reasons: list[str] = []
    contract_conflicts: list[dict[str, Any]] = []

    if len(urls) != 1:
        reasons.append(OFFICIAL_SOURCE_CONTRADICTION if urls else SETTLEMENT_IDENTITY_MISSING)
    if declared_code == "HONG":
        reasons.append(DECLARED_STATION_MISMATCH)
    if station == "HKO":
        if declared_code != "HKO":
            reasons.append(DECLARED_STATION_MISMATCH)
        settlement_source = "HKO Daily Extract / Absolute Daily Max"
        settlement_station = "HKO"
        table = "Absolute Daily Max"
        precision = "0.1C"
        finalization = "finalized HKO Daily Extract"
    else:
        if "wunderground.com" in url:
            settlement_source = "Weather Underground Daily Observations"
        elif "weather.gov" in url:
            settlement_source = "NOAA / NWS WRH Time Series"
        else:
            settlement_source = ""
        settlement_station = declared_code
        default_table = "Temp" if "weather.gov" in url else "Daily Observations"
        table = str(event.get("resolution_table_or_field") or default_table)
        precision = str(event.get("source_precision") or "reported source precision")
        finalization = str(event.get("finalization_rule") or "finalized daily history")

    if station in {"FACT", "ZSQD"} and not (
        url and declared_code == station and declared_name
    ):
        reasons.append(SETTLEMENT_IDENTITY_MISSING)
    if station == "ZGSZ" and "wunderground.com" in url:
        settlement_station = "ZGSZ"
        declared_name = declared_name or "Shenzhen Bao'an International Airport Station"
        table = "Daily Observations"
        if url != _clean_url(EXACT_WU_URLS["ZGSZ"]):
            reasons.append(RESOLUTION_URL_MISMATCH)
    if (
        station in EXACT_WU_URLS
        and "wunderground.com" in url
        and url != _clean_url(EXACT_WU_URLS[station])
    ):
        reasons.append(RESOLUTION_URL_MISMATCH)
    if station == "LFPB" and declared_code not in {"LFPG", "LFPB"}:
        reasons.append(EVENT_STATION_SWITCH_UNROUTED)
    if station == "LFPB" and declared_code in {"LFPG", "LFPB"}:
        settlement_station = declared_code
    if station == "OPKC" and "MASROOR" in rule_text.upper() and url_station_code == "OPKC":
        reasons.append(OFFICIAL_SOURCE_CONTRADICTION)
        contract_conflicts.append({
            "reason": OFFICIAL_SOURCE_CONTRADICTION,
            "conflict_type": "RULES_STATION_VS_RESOLUTION_URL_STATION",
            "rules_station_code": "OPMR",
            "rules_station_name": "Masroor Airbase",
            "resolution_url_station_code": url_station_code,
            "resolution_url_station_name": "Jinnah International Airport",
            "same_physical_station": False,
            "upstream_clarification_required": True,
            "automatic_resolution_forbidden": True,
            "nearest_station_fallback_forbidden": True,
        })
    if station and settlement_station and station not in {"LFPB"} and settlement_station != station:
        reasons.append(DECLARED_STATION_MISMATCH)
    reasons = list(dict.fromkeys(reasons))
    identity_ready = bool(
        url and settlement_source and settlement_station and declared_name and not reasons
    )
    status = "MATCH" if identity_ready else "MISMATCH" if any(
        reason in reasons for reason in (
            DECLARED_STATION_MISMATCH,
            RESOLUTION_URL_MISMATCH,
            OFFICIAL_SOURCE_CONTRADICTION,
            EVENT_STATION_SWITCH_UNROUTED,
        )
    ) else "UNPROVEN"
    contract = {
        "schema_version": SCHEMA_VERSION,
        "event_slug": str(event.get("slug") or event.get("event_slug") or ""),
        "event_id": str(event.get("id") or event.get("event_id") or ""),
        "market_date": str(market_date or ""),
        "market_station": station,
        "resolution_source_url": url,
        "declared_station_code": declared_code,
        "declared_station_name": declared_name,
        "resolution_url_station_code": url_station_code,
        "settlement_source": settlement_source,
        "settlement_station": settlement_station,
        "backend_proxy_identity": "45035 / Lau Fau Shan" if station == "ZGSZ" else None,
        "resolution_table_or_field": table,
        "source_precision": precision,
        "finalization_rule": finalization,
        "contract_fetched_at_utc": fetched_at_utc or datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "identity_status": status,
        "identity_reasons": reasons,
        "contract_conflicts": contract_conflicts,
        "settlement_identity_ready": identity_ready,
        "upstream_contract_clarification_required": bool(contract_conflicts),
        "automatic_outcome_attribution_allowed": not bool(contract_conflicts),
        "causal_training_eligible": not bool(contract_conflicts),
        "operational_settlement_parity_status": (
            "UNPROVEN" if station in SOURCE_DIVERGENCE_GATES else "NOT_REQUIRED_FOR_IDENTITY"
        ),
        "operational_parity_blocks_decision": station in SOURCE_DIVERGENCE_GATES,
        "decision_influence": False,
    }
    contract["contract_hash"] = _hash(contract)
    return contract


def classify_source_readiness(
    contract: Mapping[str, Any] | None,
    *,
    operational_live_status: str = "",
    finalized_settlement_value: Any = None,
) -> dict[str, Any]:
    operational_ready = str(operational_live_status or "").lower() in {"ok", "ready", "available"}
    identity_ready = bool(contract and contract.get("settlement_identity_ready") is True)
    finalization_ready = bool(identity_ready and finalized_settlement_value is not None)
    parity_blocked = bool(contract and contract.get("operational_parity_blocks_decision") is True)
    decision_ready = bool(identity_ready and not parity_blocked)
    reasons = list(contract.get("identity_reasons") or []) if contract else [SETTLEMENT_IDENTITY_MISSING]
    if operational_ready and not identity_ready:
        reasons.append(OPERATIONAL_SOURCE_ONLY)
    if identity_ready and finalized_settlement_value is None:
        reasons.append(FINALIZED_HISTORY_MISSING)
    if identity_ready and parity_blocked:
        reasons.append(OPERATIONAL_SETTLEMENT_PARITY_UNPROVEN)
    return {
        "operational_ready": operational_ready,
        "settlement_identity_ready": identity_ready,
        "operational_settlement_parity_status": (
            contract.get("operational_settlement_parity_status") if contract else "UNPROVEN"
        ),
        "settlement_finalization_ready": finalization_ready,
        "decision_ready": decision_ready,
        "source_readiness": "ready" if decision_ready else "not_ready",
        "settlement_status": "READY" if identity_ready else reasons[0],
        "reasons": list(dict.fromkeys(reasons)),
    }


def validate_shenzhen_backend_proxy(
    contract: Mapping[str, Any],
    *,
    page_observations: Sequence[Mapping[str, Any]],
    proxy_observations: Sequence[Mapping[str, Any]],
    receipt_fresh: bool,
) -> dict[str, Any]:
    """Prove parity without promoting 45035 to settlement-station identity."""

    page = [(row.get("timestamp"), row.get("temperature")) for row in page_observations]
    proxy = [(row.get("timestamp"), row.get("temperature")) for row in proxy_observations]
    page_max = max((float(value) for _, value in page if value is not None), default=None)
    proxy_max = max((float(value) for _, value in proxy if value is not None), default=None)
    proven = bool(
        contract.get("market_station") == "ZGSZ"
        and contract.get("settlement_station") == "ZGSZ"
        and receipt_fresh
        and page
        and page == proxy
        and page_max == proxy_max
    )
    proof = {
        "settlement_station": "ZGSZ",
        "settlement_station_name": "Shenzhen Bao'an International Airport Station",
        "backend_proxy_identity": "45035 / Lau Fau Shan",
        "page_observations": page,
        "proxy_observations": proxy,
        "page_running_final_max": page_max,
        "proxy_running_final_max": proxy_max,
        "receipt_fresh": bool(receipt_fresh),
        "status": "BACKEND_PROXY_PARITY_PROVEN" if proven else BACKEND_PROXY_UNPROVEN,
        "settlement_influence": proven,
    }
    proof["proof_hash"] = _hash(proof) if proven else None
    return proof


def finalized_value_precedence(*, finalized_value: Any, operational_running_max: Any) -> dict[str, Any]:
    return {
        "final_settlement_value": finalized_value,
        "operational_running_max": operational_running_max,
        "selected_value": finalized_value if finalized_value is not None else None,
        "selected_source": "finalized_official_history" if finalized_value is not None else FINALIZED_HISTORY_MISSING,
    }


__all__ = [
    "build_event_settlement_contract",
    "classify_source_readiness",
    "finalized_value_precedence",
    "validate_shenzhen_backend_proxy",
]
