"""Adaptive, starvation-free scheduling for cheap all-city source checks.

This module has no network, model, market or trading dependencies.  The
runtime supplies one cheap batch fetch and records which source identities
changed; heavy station enrichment remains on its existing independent loop.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Iterable


def utc_time(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def latest_rows_by_station(rows: object) -> dict[str, dict[str, object]]:
    latest: dict[str, dict[str, object]] = {}
    if not isinstance(rows, list):
        return latest
    for value in rows:
        if not isinstance(value, dict):
            continue
        station = str(value.get("icaoId") or "").upper()
        observed = utc_time(value.get("reportTime"))
        if not station or observed is None:
            continue
        previous = latest.get(station)
        previous_observed = utc_time(previous.get("reportTime")) if previous else None
        if previous_observed is None or observed > previous_observed:
            latest[station] = value
    return latest


def canonical_noaa_raw(value: object) -> str:
    """Match AWC ``METAR/SPECI ICAO`` rows to NOAA TXT ``ICAO`` rows."""

    raw = " ".join(str(value or "").strip().split())
    for prefix in ("METAR ", "SPECI "):
        if raw.startswith(prefix):
            return raw[len(prefix):]
    return raw


@dataclass
class StationSchedule:
    last_checked_at: datetime | None = None
    last_observed_at: datetime | None = None
    expected_interval_seconds: float = 1800.0
    boosted_until: datetime | None = None


@dataclass
class AdaptiveAllCityScheduler:
    stations: tuple[str, ...]
    full_sweep_seconds: float = 15.0
    hot_check_seconds: float = 5.0
    hot_window_seconds: float = 180.0
    update_boost_seconds: float = 120.0
    rows: dict[str, StationSchedule] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.stations = tuple(dict.fromkeys(
            str(station).upper() for station in self.stations if station
        ))
        for station in self.stations:
            self.rows.setdefault(station, StationSchedule())

    def _is_hot(self, row: StationSchedule, now: datetime) -> bool:
        if row.boosted_until is not None and now <= row.boosted_until:
            return True
        if row.last_observed_at is None:
            return False
        expected = row.last_observed_at + timedelta(
            seconds=row.expected_interval_seconds,
        )
        return abs((now - expected).total_seconds()) <= self.hot_window_seconds

    def interval_for(self, station: str, now: datetime) -> float:
        row = self.rows[station]
        return self.hot_check_seconds if self._is_hot(row, now) else self.full_sweep_seconds

    def due(self, now: datetime) -> list[str]:
        due: list[tuple[float, str]] = []
        for station in self.stations:
            row = self.rows[station]
            age = (
                float("inf") if row.last_checked_at is None
                else (now - row.last_checked_at).total_seconds()
            )
            interval = self.interval_for(station, now)
            if age >= interval:
                # Oldest relative deadline first; every station remains
                # bounded by full_sweep_seconds and therefore cannot starve.
                due.append((age - interval, station))
        return [station for _, station in sorted(due, reverse=True)]

    def mark_checked(self, stations: Iterable[str], now: datetime) -> None:
        for station in stations:
            if station in self.rows:
                self.rows[station].last_checked_at = now

    def mark_observation(
        self,
        station: str,
        observed_at: datetime | None,
        now: datetime,
        *,
        changed: bool = True,
    ) -> None:
        row = self.rows[station]
        previous = row.last_observed_at
        if observed_at is not None and (
            previous is None or observed_at > previous
        ):
            if previous is not None:
                cadence = (observed_at - previous).total_seconds()
                if 300.0 <= cadence <= 7200.0:
                    row.expected_interval_seconds = cadence
            row.last_observed_at = observed_at
        if changed:
            row.boosted_until = now + timedelta(seconds=self.update_boost_seconds)
