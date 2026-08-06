#!/usr/bin/env python3
"""Build causal station/model forecast-error memory for paper/shadow research.

The builder joins day-ahead IFS/AIFS shadow forecasts with the airport history
surface named by the market.  It never changes a trading decision.  Missing or
identity-conflicted evidence is recorded in the manifest instead of being
silently converted into a calibration row.
"""

from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import importlib
import json
import math
import os
import re
import tempfile
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo

try:
    from core.wu_market_units import api_units_for_market_unit, native_to_c, wu_market_unit
    from project_paths import BASE_DIR
    from work.wu_registry import WU_META, settlement_observation_url
except ModuleNotFoundError:  # pragma: no cover - direct execution outside repo root.
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from core.wu_market_units import api_units_for_market_unit, native_to_c, wu_market_unit
    from project_paths import BASE_DIR
    from work.wu_registry import WU_META, settlement_observation_url


SCHEMA_VERSION = "station_model_calibration_v2"
ANCHOR_SOURCE = "ecmwf_shadow_histories_day_ahead_ensemble"
ANCHOR_RUN = "latest_available_before_station_midnight"
DEFAULT_MODELS = ("aifs", "ifs")
HKO_DAILY_EXTRACT_URL = (
    "https://www.weather.gov.hk/cis/dailyExtract/"
    "dailyExtract_{year}{month:02d}.xml"
)
POLYMARKET_GAMMA_EVENT_URL = "https://gamma-api.polymarket.com/events?slug={slug}"
POLYMARKET_RESOLVED_OUTCOME_STATIONS: Mapping[str, str] = {
    "LTFM": "istanbul",
    "UUWW": "moscow",
    "ZGSZ": "shenzhen",
}
SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "decision_influence": False,
    "telegram_sent": False,
    "orders_sent": False,
    "live_changed": False,
    "risk_changed": False,
}
CSV_FIELDS = (
    "icao",
    "local_date",
    "anchor_tmax_c",
    "actual_official_tmax_c",
    "actual_wu_tmax_c",
    "forecast_error_c",
    "anchor_source",
    "anchor_models",
    "anchor_run",
    "forecast_available_at_utc",
    "model_cycles_json",
    "model_values_json",
    "official_source_family",
    "official_available_at_utc",
    "official_availability_basis",
    "official_source_payload_sha256",
    "official_observation_ids",
    "official_observation_names",
    "official_observation_count",
    "station_timezone",
)


def canonical_hash(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def parse_utc(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def safe_number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def station_midnight_utc(local_date: str, timezone_name: str) -> datetime:
    day = date.fromisoformat(local_date)
    return datetime.combine(day, time.min, ZoneInfo(timezone_name)).astimezone(
        timezone.utc
    )


def conservative_daily_final_availability(
    local_date: str, timezone_name: str,
) -> datetime:
    """Return a safe fallback when a history page omits publication time."""

    next_day = date.fromisoformat(local_date) + timedelta(days=1)
    local_noon = datetime.combine(next_day, time(hour=12), ZoneInfo(timezone_name))
    return local_noon.astimezone(timezone.utc)


def read_model_histories(paths: Iterable[Path]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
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
                if isinstance(row, dict):
                    rows.append(row)
    return rows


def select_causal_model_rows(
    rows: Iterable[Mapping[str, Any]],
    *,
    allowed_models: Sequence[str] = DEFAULT_MODELS,
) -> dict[tuple[str, str], dict[str, dict[str, Any]]]:
    """Select each model's latest fully available run before local midnight."""

    allowed = {str(model).strip().lower() for model in allowed_models}
    selected: dict[tuple[str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
    for raw in rows:
        station = str(raw.get("icao") or "").strip().upper()
        local_date = str(raw.get("local_date") or "").strip()
        model = str(raw.get("model") or "").strip().lower()
        timezone_name = str(raw.get("tz") or "").strip()
        generated = parse_utc(raw.get("generated_at_utc"))
        value = safe_number(raw.get("tmax_c"))
        if (
            not station
            or len(local_date) != 10
            or model not in allowed
            or not timezone_name
            or generated is None
            or value is None
            or raw.get("full_day_coverage") is not True
            or str(raw.get("coverage_status") or "") != "full_day"
        ):
            continue
        try:
            cutoff = station_midnight_utc(local_date, timezone_name)
        except (ValueError, KeyError):
            continue
        if generated >= cutoff:
            continue
        key = (station, local_date)
        current = selected[key].get(model)
        current_generated = parse_utc(current.get("generated_at_utc")) if current else None
        if current_generated is None or generated > current_generated:
            selected[key][model] = dict(raw)
    return dict(selected)


def settlement_identity(
    station: str,
    observations: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    meta = WU_META[station]
    names = sorted({
        str(row.get("obs_name") or "").strip()
        for row in observations
        if str(row.get("obs_name") or "").strip()
    })
    identifiers = sorted({
        str(row.get("obs_id") or row.get("key") or "").strip()
        for row in observations
        if str(row.get("obs_id") or row.get("key") or "").strip()
    })
    expected_name = str(meta.get("settlement_expected_observation_name") or "").strip()
    expected_id = str(meta.get("settlement_expected_observation_id") or station).strip()
    declared_conflict = (
        str(meta.get("settlement_source_identity_conflict") or "").lower() == "true"
    )
    matches = bool(
        (not expected_name or expected_name in names)
        and (not expected_id or expected_id in identifiers)
    )
    return {
        "status": "BROKEN" if declared_conflict else "PROVEN" if matches else "NO_EVIDENCE",
        "reason": (
            "declared_wu_history_page_resolves_to_non_airport_observation"
            if declared_conflict
            else "settlement_observation_identity_matched"
            if matches
            else "settlement_observation_identity_unproven"
        ),
        "observation_ids": identifiers,
        "observation_names": names,
    }


def group_wu_truth(
    station: str,
    payload: Mapping[str, Any],
    *,
    market_unit: str,
    start_date: str,
    end_date: str,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    meta = WU_META.get(station)
    if not isinstance(meta, dict):
        return {}, {"status": "NO_EVIDENCE", "reason": "wu_station_registry_missing"}
    timezone_name = str(meta.get("timezone") or "")
    observations = payload.get("observations") if isinstance(payload, Mapping) else None
    if not isinstance(observations, list):
        return {}, {"status": "NO_EVIDENCE", "reason": "wu_observations_missing"}
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for observation in observations:
        if not isinstance(observation, dict):
            continue
        timestamp = safe_number(observation.get("valid_time_gmt"))
        temperature = safe_number(observation.get("temp"))
        if timestamp is None or temperature is None:
            continue
        local_day = datetime.fromtimestamp(timestamp, timezone.utc).astimezone(
            ZoneInfo(timezone_name)
        ).date().isoformat()
        if start_date <= local_day <= end_date:
            grouped[local_day].append(observation)

    truth: dict[str, dict[str, Any]] = {}
    rejected: dict[str, str] = {}
    for local_day, day_rows in sorted(grouped.items()):
        identity = settlement_identity(station, day_rows)
        if identity["status"] != "PROVEN":
            rejected[local_day] = str(identity["reason"])
            continue
        native_max = max(float(row["temp"]) for row in day_rows)
        value_c = native_to_c(native_max, market_unit)
        if value_c is None:
            rejected[local_day] = "wu_daily_max_not_numeric"
            continue
        truth[local_day] = {
            "value_c": float(value_c),
            "official_available_at_utc": conservative_daily_final_availability(
                local_day, timezone_name
            ).isoformat(),
            "official_availability_basis": (
                "conservative_next_station_day_noon_no_publication_timestamp"
            ),
            "source_payload_sha256": canonical_hash(day_rows),
            "observation_count": len(day_rows),
            **identity,
        }
    return truth, {
        "status": "PROVEN" if truth else "NO_EVIDENCE",
        "reason": "wu_station_days_grouped" if truth else "wu_station_days_empty",
        "truth_days": len(truth),
        "rejected_days": rejected,
        "station_timezone": timezone_name,
    }


def fetch_wu_range(
    station: str,
    *,
    start_date: str,
    end_date: str,
    api_key: str,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    meta = WU_META.get(station)
    if not isinstance(meta, dict):
        return {}, {"status": "NO_EVIDENCE", "reason": "wu_station_registry_missing"}
    if not str(api_key or "").strip():
        return {}, {"status": "NO_EVIDENCE", "reason": "wu_api_key_missing"}
    market_unit = wu_market_unit(station)
    params = {
        "apiKey": api_key,
        "units": api_units_for_market_unit(market_unit),
        "startDate": start_date.replace("-", ""),
        "endDate": end_date.replace("-", ""),
    }
    base_url = settlement_observation_url(meta, "historical")
    url = f"{base_url}?{urllib.parse.urlencode(params)}"
    public_url = f"{base_url}?{urllib.parse.urlencode({**params, 'apiKey': '<redacted>'})}"
    try:
        with opener(url, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        return {}, {
            "status": "NO_EVIDENCE",
            "reason": "wu_range_fetch_failed",
            "source_error": f"{type(exc).__name__}:{exc}",
            "source_url": public_url,
        }
    truth, status = group_wu_truth(
        station,
        payload,
        market_unit=market_unit,
        start_date=start_date,
        end_date=end_date,
    )
    status["source_url"] = public_url
    status["query_units"] = params["units"]
    return truth, status


def month_sequence(start_date: str, end_date: str) -> list[tuple[int, int]]:
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    if end < start:
        raise ValueError("end_date_precedes_start_date")
    months: list[tuple[int, int]] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append((year, month))
        if month == 12:
            year, month = year + 1, 1
        else:
            month += 1
    return months


def _json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if not isinstance(value, str):
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError, json.JSONDecodeError):
        return []
    return parsed if isinstance(parsed, list) else []


def exact_resolved_degree(event: Mapping[str, Any]) -> tuple[float | None, dict[str, Any]]:
    """Return the single paid exact-degree outcome, never a tail bucket."""

    winners: list[tuple[float, Mapping[str, Any]]] = []
    rejected_winners: list[str] = []
    for market in event.get("markets", []) if isinstance(event, Mapping) else []:
        if not isinstance(market, Mapping) or market.get("closed") is not True:
            continue
        if str(market.get("umaResolutionStatus") or "").lower() != "resolved":
            continue
        prices = [safe_number(value) for value in _json_list(market.get("outcomePrices"))]
        if len(prices) != 2 or prices[0] is None or prices[1] is None:
            continue
        if prices[0] < 0.999 or prices[1] > 0.001:
            continue
        label = str(market.get("groupItemTitle") or "").strip()
        match = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*°C", label)
        if match is None:
            rejected_winners.append(label or "missing_group_item_title")
            continue
        winners.append((float(match.group(1)), market))

    if len(winners) != 1:
        return None, {
            "status": "NO_EVIDENCE",
            "reason": (
                "resolved_winner_is_tail_not_exact_degree"
                if rejected_winners and not winners
                else "single_exact_resolved_winner_not_proven"
            ),
            "rejected_winners": rejected_winners,
            "exact_winner_count": len(winners),
        }
    value, market = winners[0]
    resolved_at = parse_utc(market.get("closedTime") or market.get("umaEndDate"))
    if resolved_at is None:
        return None, {
            "status": "NO_EVIDENCE",
            "reason": "resolved_winner_publication_time_missing",
            "rejected_winners": [],
            "exact_winner_count": 1,
        }
    return value, {
        "status": "PROVEN",
        "reason": "single_exact_resolved_polymarket_degree",
        "winning_market_id": str(market.get("id") or ""),
        "winning_condition_id": str(market.get("conditionId") or ""),
        "winning_label": str(market.get("groupItemTitle") or ""),
        "resolved_at_utc": resolved_at.isoformat(),
    }


def fetch_polymarket_resolved_range(
    station: str,
    *,
    start_date: str,
    end_date: str,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Collect already-paid exact-degree outcomes for source-aligned calibration.

    This is not an intraday weather source and cannot finalize an open event.  It
    only supplies immutable prior-day truth to the shadow calibration.  A paid
    tail bucket is deliberately rejected because it does not reveal an exact
    temperature.
    """

    city_slug = POLYMARKET_RESOLVED_OUTCOME_STATIONS.get(station)
    if not city_slug:
        return {}, {
            "status": "NO_EVIDENCE",
            "reason": "polymarket_resolved_outcome_station_missing",
        }
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    if end < start:
        raise ValueError("end_date_precedes_start_date")

    truth: dict[str, dict[str, Any]] = {}
    rejected: dict[str, str] = {}
    source_urls: list[str] = []
    current = start
    while current <= end:
        month = calendar.month_name[current.month].lower()
        slug = (
            f"highest-temperature-in-{city_slug}-on-"
            f"{month}-{current.day}-{current.year}"
        )
        source_url = POLYMARKET_GAMMA_EVENT_URL.format(
            slug=urllib.parse.quote(slug, safe="")
        )
        source_urls.append(source_url)
        request = urllib.request.Request(
            source_url,
            headers={"User-Agent": "polymeteo-station-calibration-shadow/2.0"},
        )
        local_day = current.isoformat()
        try:
            with opener(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            rejected[local_day] = f"polymarket_event_fetch_failed:{type(exc).__name__}"
            current += timedelta(days=1)
            continue
        events = payload if isinstance(payload, list) else []
        event = events[0] if len(events) == 1 and isinstance(events[0], Mapping) else None
        if event is None or event.get("closed") is not True:
            rejected[local_day] = "single_closed_polymarket_event_not_proven"
            current += timedelta(days=1)
            continue
        value, winner_status = exact_resolved_degree(event)
        if value is None:
            rejected[local_day] = str(winner_status["reason"])
            current += timedelta(days=1)
            continue
        truth[local_day] = {
            "value_c": value,
            "official_available_at_utc": winner_status["resolved_at_utc"],
            "official_availability_basis": "polymarket_winning_market_closed_time",
            "source_payload_sha256": canonical_hash(event),
            "observation_count": 1,
            "observation_ids": [
                str(event.get("id") or ""),
                str(winner_status.get("winning_market_id") or ""),
            ],
            "observation_names": [
                f"Polymarket paid outcome: {winner_status.get('winning_label')}"
            ],
            "official_source_family": "polymarket_resolved_exact_degree_outcome",
        }
        current += timedelta(days=1)

    identity_conflict_retained = station == "ZGSZ"
    return truth, {
        "status": "PROVEN" if truth else "NO_EVIDENCE",
        "reason": (
            "polymarket_exact_resolved_outcomes_grouped"
            if truth else "polymarket_exact_resolved_outcomes_empty"
        ),
        "truth_days": len(truth),
        "rejected_days": rejected,
        "source_urls": source_urls,
        "station_timezone": {
            "LTFM": "Europe/Istanbul",
            "UUWW": "Europe/Moscow",
            "ZGSZ": "Asia/Shanghai",
        }[station],
        "intraday_weather_source": False,
        "open_event_finalizer": False,
        "declared_settlement_source_identity_status": (
            "BROKEN" if identity_conflict_retained else "PROVEN"
        ),
        "declared_settlement_source_identity_reason": (
            "wu_zgsz_page_resolves_to_lau_fau_shan_conflict_retained"
            if identity_conflict_retained else "market_station_and_declared_source_match"
        ),
    }


def fetch_hko_range(
    *,
    start_date: str,
    end_date: str,
    opener: Callable[..., Any] = urllib.request.urlopen,
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Collect HKO Absolute Daily Max without routing HKO through WU/METAR."""

    truth: dict[str, dict[str, Any]] = {}
    source_urls: list[str] = []
    source_errors: list[str] = []
    for year, month in month_sequence(start_date, end_date):
        source_url = HKO_DAILY_EXTRACT_URL.format(year=year, month=month)
        source_urls.append(source_url)
        request = urllib.request.Request(
            source_url,
            headers={"User-Agent": "polymeteo-station-calibration-shadow/1.0"},
        )
        try:
            with opener(request, timeout=30) as response:
                raw = json.loads(response.read().decode("utf-8", errors="replace"))
        except Exception as exc:
            source_errors.append(f"{year}-{month:02d}:{type(exc).__name__}:{exc}")
            continue
        payload_hash = canonical_hash(raw)
        for month_row in (raw.get("stn", {}).get("data", []) if isinstance(raw, Mapping) else []):
            if not isinstance(month_row, Mapping) or int(month_row.get("month", -1)) != month:
                continue
            for day_row in month_row.get("dayData", []):
                if not isinstance(day_row, list) or len(day_row) < 3:
                    continue
                try:
                    day_number = int(str(day_row[0]).strip())
                    local_day = date(year, month, day_number).isoformat()
                except (TypeError, ValueError):
                    continue
                value = safe_number(day_row[2])
                if value is None or not start_date <= local_day <= end_date:
                    continue
                truth[local_day] = {
                    "value_c": float(value),
                    "official_available_at_utc": conservative_daily_final_availability(
                        local_day, "Asia/Hong_Kong"
                    ).isoformat(),
                    "official_availability_basis": (
                        "conservative_next_station_day_noon_no_publication_timestamp"
                    ),
                    "source_payload_sha256": payload_hash,
                    "observation_count": 1,
                    "observation_ids": ["HKO"],
                    "observation_names": ["Hong Kong Observatory"],
                    "official_source_family": "hko_daily_extract_absolute_daily_max",
                }
    return truth, {
        "status": "PROVEN" if truth else "NO_EVIDENCE",
        "reason": "hko_daily_extract_days_grouped" if truth else "hko_daily_extract_empty",
        "truth_days": len(truth),
        "source_urls": source_urls,
        "source_errors": source_errors,
        "station_timezone": "Asia/Hong_Kong",
    }


def build_station_rows(
    station: str,
    forecasts: Mapping[tuple[str, str], Mapping[str, Mapping[str, Any]]],
    truth: Mapping[str, Mapping[str, Any]],
    *,
    required_models: Sequence[str] = DEFAULT_MODELS,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    required = tuple(sorted({str(model).lower() for model in required_models}))
    output: list[dict[str, Any]] = []
    counts = {"forecast_days": 0, "truth_days": len(truth), "joined_days": 0, "insufficient_models": 0}
    for (forecast_station, local_day), model_rows in sorted(forecasts.items()):
        if forecast_station != station:
            continue
        counts["forecast_days"] += 1
        selected_models = tuple(sorted(model_rows))
        if any(model not in model_rows for model in required):
            counts["insufficient_models"] += 1
            continue
        official = truth.get(local_day)
        if not isinstance(official, Mapping):
            continue
        model_values = {
            model: float(model_rows[model]["tmax_c"])
            for model in required
        }
        anchor = sum(model_values.values()) / len(model_values)
        actual = float(official["value_c"])
        availability = max(
            parse_utc(model_rows[model]["generated_at_utc"])
            for model in required
        )
        assert availability is not None
        cycles = {
            model: model_rows[model].get("cycle_utc")
            for model in required
        }
        timezone_name = str(model_rows[required[0]].get("tz") or "")
        output.append({
            "icao": station,
            "local_date": local_day,
            "anchor_tmax_c": round(anchor, 4),
            "actual_official_tmax_c": round(actual, 4),
            "actual_wu_tmax_c": (
                round(actual, 4)
                if official.get("official_source_family")
                == "wu_web_history_station_observations"
                else ""
            ),
            "forecast_error_c": round(actual - anchor, 4),
            "anchor_source": ANCHOR_SOURCE,
            "anchor_models": "|".join(required),
            "anchor_run": ANCHOR_RUN,
            "forecast_available_at_utc": availability.isoformat(),
            "model_cycles_json": json.dumps(cycles, sort_keys=True, separators=(",", ":")),
            "model_values_json": json.dumps(model_values, sort_keys=True, separators=(",", ":")),
            "official_source_family": official.get("official_source_family")
            or "wu_web_history_station_observations",
            "official_available_at_utc": official.get("official_available_at_utc"),
            "official_availability_basis": official.get("official_availability_basis"),
            "official_source_payload_sha256": official.get("source_payload_sha256"),
            "official_observation_ids": "|".join(official.get("observation_ids") or ()),
            "official_observation_names": "|".join(official.get("observation_names") or ()),
            "official_observation_count": official.get("observation_count"),
            "station_timezone": timezone_name,
        })
        counts["joined_days"] += 1
    return output, counts


def atomic_write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(
                stream,
                fieldnames=CSV_FIELDS,
                lineterminator="\n",
            )
            writer.writeheader()
            writer.writerows(rows)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def atomic_write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def api_key_from_module(module_name: str | None) -> str:
    if not module_name:
        return str(os.environ.get("WU_HISTORY_API_KEY") or "")
    module = importlib.import_module(module_name)
    return str(getattr(module, "WU_HISTORY_API_KEY", "") or "")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-history", action="append", required=True, type=Path)
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--station", action="append", default=[])
    parser.add_argument("--output-dir", type=Path, default=BASE_DIR / "config" / "station_model_calibration_v2")
    parser.add_argument("--api-key-module")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    histories = read_model_histories(args.model_history)
    selected = select_causal_model_rows(histories)
    stations = sorted({str(value).upper() for value in args.station} or {key[0] for key in selected})
    api_key = api_key_from_module(args.api_key_module)
    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "start_date": args.start_date,
        "end_date": args.end_date,
        "required_models": list(DEFAULT_MODELS),
        "safety": SAFETY,
        "stations": {},
    }
    for station in stations:
        if station == "HKO":
            truth, source_status = fetch_hko_range(
                start_date=args.start_date,
                end_date=args.end_date,
            )
        elif station in POLYMARKET_RESOLVED_OUTCOME_STATIONS:
            truth, source_status = fetch_polymarket_resolved_range(
                station,
                start_date=args.start_date,
                end_date=args.end_date,
            )
        else:
            truth, source_status = fetch_wu_range(
                station,
                start_date=args.start_date,
                end_date=args.end_date,
                api_key=api_key,
            )
        rows, counts = build_station_rows(station, selected, truth)
        if rows:
            atomic_write_csv(
                args.output_dir / f"{station}_forecast_error_memory.csv",
                rows,
            )
        manifest["stations"][station] = {
            "status": "PROVEN" if rows else "NO_EVIDENCE",
            "reason": "causal_model_truth_rows_written" if rows else "causal_model_truth_join_empty",
            "rows_written": len(rows),
            "source_status": source_status,
            **counts,
        }
    atomic_write_json(args.output_dir / "manifest.json", manifest)
    print(json.dumps({
        "status": "PROVEN" if any(value.get("rows_written") for value in manifest["stations"].values()) else "NO_EVIDENCE",
        "stations": len(stations),
        "rows": sum(value.get("rows_written", 0) for value in manifest["stations"].values()),
        "output_dir": str(args.output_dir),
        "safety": SAFETY,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
