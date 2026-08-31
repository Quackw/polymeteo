#!/usr/bin/env python3
"""Canonical Wunderground settlement-station registry."""
from __future__ import annotations


WU_META: dict[str, dict[str, str]] = {
    "CYYZ": {"location_id": "CYYZ:9:CA", "timezone": "America/Toronto", "units": "m"},
    "EDDM": {"location_id": "EDDM:9:DE", "timezone": "Europe/Berlin", "units": "m"},
    "EFHK": {"location_id": "EFHK:9:FI", "timezone": "Europe/Helsinki", "units": "m"},
    "EGLC": {"location_id": "EGLC:9:GB", "timezone": "Europe/London", "units": "m"},
    "EHAM": {"location_id": "EHAM:9:NL", "timezone": "Europe/Amsterdam", "units": "m"},
    "EPWA": {"location_id": "EPWA:9:PL", "timezone": "Europe/Warsaw", "units": "m"},
    "FACT": {"location_id": "FACT:9:ZA", "timezone": "Africa/Johannesburg", "units": "m"},
    "KATL": {"location_id": "KATL:9:US", "timezone": "America/New_York", "units": "e"},
    "KAUS": {"location_id": "KAUS:9:US", "timezone": "America/Chicago", "units": "e"},
    "KBKF": {"location_id": "KBKF:9:US", "timezone": "America/Denver", "units": "e"},
    "KDAL": {"location_id": "KDAL:9:US", "timezone": "America/Chicago", "units": "e"},
    "KHOU": {"location_id": "KHOU:9:US", "timezone": "America/Chicago", "units": "e"},
    "KLAX": {"location_id": "KLAX:9:US", "timezone": "America/Los_Angeles", "units": "e"},
    "KLGA": {"location_id": "KLGA:9:US", "timezone": "America/New_York", "units": "e"},
    "KMIA": {"location_id": "KMIA:9:US", "timezone": "America/New_York", "units": "e"},
    "KORD": {"location_id": "KORD:9:US", "timezone": "America/Chicago", "units": "e"},
    "KSEA": {"location_id": "KSEA:9:US", "timezone": "America/Los_Angeles", "units": "e"},
    "KSFO": {"location_id": "KSFO:9:US", "timezone": "America/Los_Angeles", "units": "e"},
    "LEMD": {"location_id": "LEMD:9:ES", "timezone": "Europe/Madrid", "units": "m"},
    "LFPB": {"location_id": "LFPB:9:FR", "timezone": "Europe/Paris", "units": "m"},
    "LIMC": {"location_id": "LIMC:9:IT", "timezone": "Europe/Rome", "units": "m"},
    "LLBG": {"location_id": "LLBG:9:IL", "timezone": "Asia/Jerusalem", "units": "m"},
    "LTAC": {"location_id": "LTAC:9:TR", "timezone": "Europe/Istanbul", "units": "m"},
    "MMMX": {"location_id": "MMMX:9:MX", "timezone": "America/Mexico_City", "units": "m"},
    "MPMG": {
        "location_id": "MPMG:9:PA",
        "timezone": "America/Panama",
        "units": "m",
        "settlement_page_url": "https://www.wunderground.com/history/daily/pa/panama-city/MPMG",
        "nearby_reference_station": "MPTO",
        "nearby_reference_is_settlement_eligible": "false",
    },
    "NZWN": {"location_id": "NZWN:9:NZ", "timezone": "Pacific/Auckland", "units": "m"},
    "OEJN": {"location_id": "OEJN:9:SA", "timezone": "Asia/Riyadh", "units": "m"},
    "OPKC": {
        "location_id": "OPKC:9:PK",
        "timezone": "Asia/Karachi",
        "units": "m",
        # The current event rules name Masroor Airbase (OPMR), while the
        # linked WU history URL resolves to Jinnah (OPKC).  Keep collecting
        # the operational row, but never promote it to a causal reached event
        # until the event contract is unambiguous.
        "causal_reached_block_reason": "official_source_contradiction_opmr_vs_opkc",
    },
    "RCSS": {"location_id": "RCSS:9:TW", "timezone": "Asia/Taipei", "units": "m"},
    "RJTT": {"location_id": "RJTT:9:JP", "timezone": "Asia/Tokyo", "units": "m"},
    "RKPK": {"location_id": "RKPK:9:KR", "timezone": "Asia/Seoul", "units": "m"},
    "RKSI": {"location_id": "RKSI:9:KR", "timezone": "Asia/Seoul", "units": "m"},
    "RPLL": {"location_id": "RPLL:9:PH", "timezone": "Asia/Manila", "units": "m"},
    "SAEZ": {"location_id": "SAEZ:9:AR", "timezone": "America/Argentina/Buenos_Aires", "units": "m"},
    "SBGR": {"location_id": "SBGR:9:BR", "timezone": "America/Sao_Paulo", "units": "m"},
    "VILK": {"location_id": "VILK:9:IN", "timezone": "Asia/Kolkata", "units": "m"},
    "WMKK": {"location_id": "WMKK:9:MY", "timezone": "Asia/Kuala_Lumpur", "units": "m"},
    "WSSS": {"location_id": "WSSS:9:SG", "timezone": "Asia/Singapore", "units": "m"},
    "ZBAA": {"location_id": "ZBAA:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
    "ZGGG": {"location_id": "ZGGG:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
    # Polymarket names Shenzhen Bao'an International Airport but the linked WU
    # history page's backend settlement series resolves through location-id
    # ZGSZ:9:CN to Lau Fau Shan (45035).  Observed Polymarket payouts follow
    # that backend series.  Keep it strictly separate from the physical airport
    # geocode, which resolves to ZGSZ / Shenzhen/Bao'An and remains weather
    # context rather than official settlement truth.
    "ZGSZ": {
        "location_id": "ZGSZ:9:CN",
        "latitude": "22.639",
        "longitude": "113.811",
        "settlement_location_id": "ZGSZ:9:CN",
        "settlement_page_url": (
            "https://www.wunderground.com/history/daily/cn/shenzhen/ZGSZ"
        ),
        "settlement_expected_observation_id": "45035",
        "settlement_expected_observation_name": "Lau Fau Shan",
        "physical_expected_observation_id": "ZGSZ",
        "physical_expected_observation_name": "Shenzhen/Bao'An",
        "physical_settlement_role_divergence": "true",
        "timezone": "Asia/Shanghai",
        "units": "m",
    },
    "ZHHH": {"location_id": "ZHHH:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
    "ZSPD": {"location_id": "ZSPD:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
    "ZSJN": {"location_id": "ZSJN:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
    "ZSQD": {"location_id": "ZSQD:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
    "ZUCK": {"location_id": "ZUCK:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
    "ZUUU": {"location_id": "ZUUU:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
}


def wu_stations() -> set[str]:
    return set(WU_META)


def observation_url(meta: dict[str, str], observation_type: str) -> str:
    latitude = meta.get("latitude")
    longitude = meta.get("longitude")
    if latitude and longitude:
        target = f"geocode/{latitude}/{longitude}"
    else:
        target = f"location/{meta['location_id']}"
    return f"https://api.weather.com/v1/{target}/observations/{observation_type}.json"


def settlement_observation_url(
    meta: dict[str, str], observation_type: str,
) -> str:
    """Return the endpoint matching the market's declared WU history page.

    Most stations use the same identity for operations and settlement.  A
    station-specific ``settlement_location_id`` may override that identity,
    but only when the declared market page has been proved to follow the
    alternate observation series.
    """

    settlement_location_id = meta.get("settlement_location_id")
    if settlement_location_id:
        target = f"location/{settlement_location_id}"
    else:
        return observation_url(meta, observation_type)
    return (
        f"https://api.weather.com/v1/{target}/observations/"
        f"{observation_type}.json"
    )
