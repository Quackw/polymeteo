from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from market.project_polymarket_client import PolymarketOutcome

KYIV_TZ = ZoneInfo("Europe/Kyiv")

TIMEZONE_GROUPS: Dict[str, Tuple[int, Tuple[str, ...]]] = {
    "ASIAN_MORNING": (6, ("RJTT", "RKSI", "RKPK", "ZSPD", "ZSQD", "ZGSZ", "ZUUU", "RCSS", "WSSS", "WMKK", "RPLL")),
    "SYNC_ZONE": (0, ("UUWW", "EFHK", "EPWA", "LLBG", "LTFM", "LTAC")),
    "EURO_LAG": (-2, ("EGLC", "LFPB", "EDDM", "EHAM", "LEMD")),
    "US_EAST": (-7, ("CYYZ", "KLGA", "KATL", "KMIA")),
    "US_CENTRAL": (-8, ("KAUS", "KDAL", "KHOU", "KORD")),
    "US_MOUNTAIN": (-9, ("KBKF",)),
    "US_PACIFIC": (-10, ("KLAX", "KSEA", "KSFO")),
    "LATAM_EAST": (-6, ("SAEZ", "SBGR")),
    "LATAM_CENTRAL": (-9, ("MMMX",)),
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
    "RPLL": "manila",
    "OPKC": "karachi",
    "RCSS": "taipei",
    "WMKK": "kuala-lumpur",
    "ZUCK": "chongqing",
    "ZBAA": "beijing",
    "ZHHH": "wuhan",
    "WSSS": "singapore",
    "KLGA": "new-york-city",
    "KLAX": "los-angeles",
    "KSEA": "seattle",
    "KSFO": "san-francisco",
    "KAUS": "austin",
    "KDAL": "dallas",
    "KATL": "atlanta",
    "KBKF": "denver",
    "KHOU": "houston",
    "KORD": "chicago",
    "KMIA": "miami",
    "CYYZ": "toronto",
    "LIMC": "milan",
    "EDDM": "munich",
    "LFPB": "paris",
    "LFPG": "paris",
    "EPWA": "warsaw",
    "EHAM": "amsterdam",
    "LEMD": "madrid",
    "LTAC": "ankara",
    "OEJN": "jeddah",
    "EFHK": "helsinki",
    "NZWN": "wellington",
    "FACT": "cape-town",
    "MMMX": "mexico-city",
    "SAEZ": "buenos-aires",
    "SBGR": "sao-paulo",
    "VILK": "lucknow",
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
