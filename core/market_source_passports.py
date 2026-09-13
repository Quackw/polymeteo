from __future__ import annotations

"""Settlement/observation roles for markets where nearby stations diverge."""

from dataclasses import asdict, dataclass
from typing import Any, Mapping

from work.wu_registry import wu_stations


@dataclass(frozen=True)
class MarketSourcePassport:
    market_station: str
    settlement_station: str
    physical_pass_station: str
    nearby_aviation_references: tuple[str, ...] = ()
    strict_source_identity: bool = True
    live_temperature_station: str | None = None
    settlement_source: str | None = None
    settlement_backend_observation_id: str | None = None
    settlement_backend_observation_name: str | None = None
    physical_settlement_role_divergence: bool = False
    # ``bucket_rule`` is retained as the legacy source/reporting label.  Do
    # not use it to validate the Polymarket interval topology: WU can report
    # whole degrees while the corresponding exact-degree market is still
    # represented by a [n-0.5, n+0.5) interval.
    bucket_rule: str = "centered_whole_degree"
    source_reporting_rule: str = "source_rule_unknown"
    market_bucket_rule: str = "nearest_integer"

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["nearby_aviation_references"] = list(self.nearby_aviation_references)
        return payload


MARKET_SOURCE_PASSPORTS: Mapping[str, MarketSourcePassport] = {
    "HKO": MarketSourcePassport(
        market_station="HKO",
        settlement_station="HKO",
        physical_pass_station="HKO",
        nearby_aviation_references=("VHHH",),
        live_temperature_station="HKO",
        settlement_source="HKO Daily Extract / Absolute Daily Max",
        bucket_rule="one_decimal_floor",
        source_reporting_rule="one_decimal_observation",
        market_bucket_rule="one_decimal_floor",
    ),
    "ZGGG": MarketSourcePassport(
        market_station="ZGGG",
        settlement_station="ZGGG",
        physical_pass_station="ZGGG",
        live_temperature_station="ZGGG",
        settlement_source="Weather Underground daily history / ZGGG",
        bucket_rule="reported_whole_degree",
        source_reporting_rule="reported_whole_degree",
        market_bucket_rule="nearest_integer",
    ),
    "ZGSZ": MarketSourcePassport(
        market_station="ZGSZ",
        settlement_station="ZGSZ",
        physical_pass_station="ZGSZ",
        nearby_aviation_references=("VHHH", "HKO", "ZGGG"),
        live_temperature_station="ZGSZ",
        settlement_source="Weather Underground daily history / ZGSZ",
        settlement_backend_observation_id="45035",
        settlement_backend_observation_name="Lau Fau Shan",
        physical_settlement_role_divergence=True,
        bucket_rule="reported_whole_degree",
        source_reporting_rule="reported_whole_degree",
        market_bucket_rule="nearest_integer",
    ),
    "MPMG": MarketSourcePassport(
        market_station="MPMG",
        settlement_station="MPMG",
        physical_pass_station="MPMG",
        nearby_aviation_references=("MPTO",),
        live_temperature_station="MPMG",
        settlement_source="Weather Underground daily history / MPMG",
        bucket_rule="reported_whole_degree",
        source_reporting_rule="reported_whole_degree",
        market_bucket_rule="nearest_integer",
    ),
}

NOAA_WRH_SETTLEMENT_STATIONS = frozenset({"UUWW", "LLBG", "LTFM", "ZHCC", "KATL", "KAUS", "KHOU", "KORD", "KSEA", "WSSS", "EFHK", "EHAM"})
WU_SETTLEMENT_STATIONS = frozenset(wu_stations())

_CITY_TO_MARKET_STATION: Mapping[str, str] = {
    "hong kong": "HKO",
    "hongkong": "HKO",
    "гонконг": "HKO",
    "guangzhou": "ZGGG",
    "гуанчжоу": "ZGGG",
    "shenzhen": "ZGSZ",
    "шэньчжэнь": "ZGSZ",
    "шеньчжень": "ZGSZ",
    "panama city": "MPMG",
    "panamá city": "MPMG",
    "panama": "MPMG",
    "панама": "MPMG",
}


def _clean(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().replace("-", " ").split())


def market_source_passport(
    station: Any,
    *,
    city: Any = "",
    event_url: Any = "",
) -> MarketSourcePassport:
    haystack = f"{_clean(city)} {_clean(event_url)}"
    market_station = ""
    for alias, candidate in _CITY_TO_MARKET_STATION.items():
        if alias in haystack:
            market_station = candidate
            break

    station_code = str(station or "").strip().upper()
    if not market_station:
        market_station = "HKO" if station_code == "VHHH" else station_code

    passport = MARKET_SOURCE_PASSPORTS.get(market_station)
    if passport is not None:
        return passport
    if market_station in WU_SETTLEMENT_STATIONS and market_station not in {"KATL", "KAUS", "KHOU", "KORD", "KSEA", "WSSS", "EFHK", "EHAM"}:
        return MarketSourcePassport(
            market_station=market_station,
            settlement_station=market_station,
            physical_pass_station=market_station,
            strict_source_identity=True,
            live_temperature_station=market_station,
            settlement_source=f"Weather Underground daily history / {market_station}",
            bucket_rule="reported_whole_degree",
            source_reporting_rule="reported_whole_degree",
            market_bucket_rule="nearest_integer",
        )
    if market_station in NOAA_WRH_SETTLEMENT_STATIONS:
        return MarketSourcePassport(
            market_station=market_station,
            settlement_station=market_station,
            physical_pass_station=market_station,
            strict_source_identity=True,
            live_temperature_station=market_station,
            settlement_source=f"NOAA WRH timeseries Temp / {market_station}",
            bucket_rule="reported_whole_degree",
            source_reporting_rule="reported_whole_degree",
            market_bucket_rule="nearest_integer",
        )
    return MarketSourcePassport(
        market_station=market_station,
        settlement_station=market_station,
        physical_pass_station=market_station,
        strict_source_identity=True,
    )


def observation_source_station(row: Mapping[str, Any]) -> str:
    weather = row.get("weather_facts")
    facts = weather if isinstance(weather, Mapping) else {}
    for key in (
        "observation_source_station",
        "source_station",
        "actual_station",
        "weather_station",
        "station",
        "icao",
    ):
        value = str(facts.get(key) or "").strip().upper()
        if value:
            return value
    for key in ("observation_source_station", "source_station", "actual_station", "icao", "station"):
        value = str(row.get(key) or "").strip().upper()
        if value:
            return value
    return ""


def physical_pass_source_check(
    row: Mapping[str, Any],
    *,
    market_station: Any = "",
    city: Any = "",
    event_url: Any = "",
) -> dict[str, Any]:
    passport = market_source_passport(
        market_station or row.get("icao") or row.get("station"),
        city=city or row.get("city"),
        event_url=event_url or row.get("event_url"),
    )
    observed_station = observation_source_station(row)
    allowed = bool(observed_station and observed_station == passport.physical_pass_station)
    if not passport.strict_source_identity and not observed_station:
        allowed = True
    if allowed:
        role = "exclusive_physical_pass_source"
    elif observed_station in passport.nearby_aviation_references:
        role = "nearby_aviation_reference"
    else:
        role = "unverified_observation_source"
    return {
        **passport.to_dict(),
        "observation_source_station": observed_station or None,
        "observation_source_role": role,
        "physical_pass_allowed": allowed,
    }


__all__ = [
    "MARKET_SOURCE_PASSPORTS",
    "MarketSourcePassport",
    "market_source_passport",
    "observation_source_station",
    "physical_pass_source_check",
]
