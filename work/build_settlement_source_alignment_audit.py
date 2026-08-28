#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import os
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path.cwd()))
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()
HKO_JSON = OUT / "hko_official_temperature_latest.json"
EVENT_SOURCE_CONTRACT_JSON = Path(
    os.environ.get(
        "WEATHER_SETTLEMENT_SOURCE_CONTRACT_PATH",
        "/opt/weather-hunt/state/server68/outputs/settlement_source_identity_runtime_v1/latest.json",
    )
)
OUT_CSV = OUT / f"settlement_source_alignment_audit_{RUN_DATE}.csv"
OUT_JSON = OUT / f"settlement_source_alignment_audit_{RUN_DATE}.json"
OUT_MD = OUT / f"settlement_source_alignment_audit_{RUN_DATE}.md"

FIELDS = [
    "station", "city", "date", "alignment_status", "severity", "official_provider",
    "official_station", "effective_observation_source", "effective_observation_station",
    "raw_live_source", "raw_live_station", "station_match", "provider_match",
    "settlement_product_match",
    "settlement_source_status", "settlement_source", "resolution_rule", "reason",
    "source_role_status", "settlement_role", "settlement_product", "settlement_field",
    "settlement_unit", "settlement_precision", "settlement_revision_cutoff",
    "trajectory_role", "trajectory_product", "trajectory_field", "trajectory_unit",
    "trajectory_precision", "forecast_role", "decision_permission",
    "event_slug", "event_contract_hash", "event_contract_identity_status",
]


def latest(pattern: str) -> Path | None:
    files = sorted(OUT.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    return files[0] if files else None


def read_csv(path: Path | None) -> list[dict[str, str]]:
    if path is None or not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def provider_name(family: Any) -> str:
    normalized = str(family or "").upper()
    if normalized == "NOAA_WRH":
        return "NOAA"
    if normalized in {"WU", "WUNDERGROUND"}:
        return "Wunderground"
    if normalized in {"HKO", "HONG_KONG_OBSERVATORY"}:
        return "Hong Kong Observatory"
    return normalized


def officials_from_event_contract(
    payload: dict[str, Any], run_date: str,
) -> list[dict[str, str]]:
    """Project the exact published event contract into the legacy report shape.

    No station-level or B11 fallback is allowed: a missing/ambiguous contract
    must remain visible as missing evidence instead of changing provider.
    """
    if payload.get("publication_status") != "PUBLISHED":
        raise ValueError("event source contract is not published")
    rows = payload.get("rows")
    if not isinstance(rows, list):
        raise ValueError("event source contract rows missing")
    result: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for raw in rows:
        if not isinstance(raw, dict) or str(raw.get("local_date") or "") != run_date:
            continue
        station = str(raw.get("icao") or "").upper()
        event_slug = str(raw.get("event_slug") or "")
        key = (station, run_date, event_slug)
        if not station or not event_slug or key in seen:
            continue
        seen.add(key)
        identity_status = str(raw.get("settlement_identity_status") or "")
        ready = raw.get("settlement_identity_ready") is True and identity_status == "MATCH"
        result.append({
            "station": station,
            "city": str(raw.get("city") or station),
            "date": run_date,
            "official_source_status": "confirmed" if ready else "unproven",
            "official_source_reason": "exact published event source contract",
            "official_provider": provider_name(raw.get("polymarket_resolution_family")),
            "official_resolution_station": str(
                raw.get("declared_station_code")
                or raw.get("configured_station_hint") or ""
            ).upper(),
            "official_resolution_source": str(raw.get("resolution_source_url") or ""),
            "official_resolution_rule": " | ".join(
                value for value in (
                    str(raw.get("resolution_table_or_field") or ""),
                    str(raw.get("finalization_rule") or ""),
                ) if value
            ),
            "official_source_checked_at_utc": str(raw.get("contract_fetched_at_utc") or ""),
            "official_source_url": str(raw.get("event_url") or ""),
            "event_slug": event_slug,
            "event_contract_hash": str(raw.get("contract_hash") or ""),
            "event_contract_identity_status": identity_status,
        })
    return result


def day_state_candidates() -> list[Path]:
    return [
        Path("/Users/mac/Projects/polymeteo/data/day_state.json"),
        Path("/opt/polymeteo_executor/data/day_state.json"),
        OUT / "weather_day_state_full_shadow.json",
    ]


def state_provenance_score(states: dict[str, Any], run_date: str) -> tuple[int, int]:
    current = 0
    proven = 0
    for state in states.values():
        if not isinstance(state, dict) or state.get("date") != run_date:
            continue
        current += 1
        metar = state.get("last_good_metar") if isinstance(state.get("last_good_metar"), dict) else {}
        raw = metar.get("raw") or metar.get("_source_raw") or state.get("last_good_metar_raw")
        source = metar.get("source") or state.get("last_good_metar_source")
        if raw and source:
            proven += 1
    return proven, current


def read_best_day_state() -> dict[str, Any]:
    snapshots = []
    for path in day_state_candidates():
        states = read_json(path)
        if states:
            snapshots.append((state_provenance_score(states, RUN_DATE), path.stat().st_mtime, states))
    if not snapshots:
        return {}
    # A refresh may briefly publish temperatures before source provenance. Prefer
    # the most complete current snapshot, then the newest one.
    return max(snapshots, key=lambda row: (row[0], row[1]))[2]


def raw_metar_station(raw: str) -> str:
    tokens = re.findall(r"[A-Z0-9]{3,6}", str(raw or "").upper())
    for token in tokens:
        if token in {"METAR", "SPECI", "AUTO", "COR"}:
            continue
        if re.fullmatch(r"[A-Z][A-Z0-9]{3}", token):
            return token
        break
    return ""


def native_unit(*values: str) -> str:
    text = " ".join(str(value or "") for value in values).lower()
    if "fahrenheit" in text or "°f" in text or re.search(r"\btemp(?:erature)?\s*\(f\)", text):
        return "F"
    if "celsius" in text or "°c" in text or re.search(r"\btemp(?:erature)?\s*\(c\)", text):
        return "C"
    return "market_native"


def source_roles(
    official_provider: str,
    official_station: str,
    settlement_source: str,
    resolution_rule: str,
    effective_source: str,
    alignment_status: str,
    settlement_status: str,
) -> dict[str, str]:
    provider = official_provider.lower()
    source_text = f"{settlement_source} {resolution_rule}".lower()
    unit = native_unit(settlement_source, resolution_rule)
    if unit == "market_native":
        if "wunderground" in provider:
            unit = "F" if "/us/" in settlement_source.lower() else "C"
        elif "hong kong observatory" in provider or "noaa" in provider:
            unit = "C"

    if "hong kong observatory" in provider:
        settlement_product = "HKO Daily Extract"
        settlement_field = "daily maximum air temperature"
        settlement_precision = "0.1 C as published"
        cutoff = "verified_final Daily Extract publication"
    elif "wunderground" in provider:
        settlement_product = "Wunderground station daily history"
        settlement_field = "daily maximum temperature"
        settlement_precision = "whole market degree after native-source parsing"
        cutoff = "first complete next-day daily-history record; preserve later revisions"
    elif "noaa" in provider:
        settlement_product = "NOAA WRH Timeseries" if "timeseries" in source_text else "NOAA official station daily product"
        settlement_field = "Temp column daily maximum" if "timeseries" in source_text else "published daily maximum temperature"
        settlement_precision = "native published precision"
        cutoff = "first complete next-day official record; preserve later revisions"
    else:
        settlement_product = "unknown official product"
        settlement_field = "daily maximum temperature"
        settlement_precision = "unknown"
        cutoff = "unknown"

    live_lower = effective_source.lower()
    if "metar" in live_lower or "aviation" in live_lower or "noaa" in live_lower:
        trajectory_product = "same-station METAR/NOAA live observations"
        trajectory_field = "instantaneous air temperature"
        trajectory_precision = "native report precision; never infer settlement rounding"
    elif "hong kong observatory" in live_lower:
        trajectory_product = "HKO official live observations"
        trajectory_field = "observed temperature / provisional daily maximum"
        trajectory_precision = "native HKO precision"
    else:
        trajectory_product = effective_source or "unknown live trajectory source"
        trajectory_field = "observed temperature trajectory"
        trajectory_precision = "unknown"

    if alignment_status.startswith("critical_"):
        role_status = "blocked_station_or_source_identity"
        permission = "blocked_from_strategy_and_settlement_override"
    elif alignment_status == "verified_official_source" and settlement_status == "verified_final":
        role_status = "verified_final_settlement_source"
        permission = "may_settle_and_confirm_trajectory"
    elif alignment_status == "verified_official_source":
        role_status = "verified_official_live_or_provisional"
        permission = "may_confirm_trajectory; settlement waits for final product"
    else:
        role_status = "same_station_trajectory_proxy_only"
        permission = "may_time heating/stalling only; cannot settle or override official result"

    return {
        "source_role_status": role_status,
        "settlement_role": "exclusive settlement truth",
        "settlement_product": settlement_product,
        "settlement_field": settlement_field,
        "settlement_unit": unit,
        "settlement_precision": settlement_precision,
        "settlement_revision_cutoff": cutoff,
        "trajectory_role": "intraday trajectory evidence only",
        "trajectory_product": trajectory_product,
        "trajectory_field": trajectory_field,
        "trajectory_unit": "C (canonical internal; raw precision retained)",
        "trajectory_precision": trajectory_precision,
        "forecast_role": "IFS/AIFS/Herbie forecast evidence; never settlement truth",
        "decision_permission": permission,
    }


def classify(
    official: dict[str, str], passport: dict[str, str], state: dict[str, Any], hko: dict[str, Any],
) -> dict[str, str]:
    station = str(official.get("station", "") or passport.get("station", "")).upper()
    official_station = str(official.get("official_resolution_station", "") or "").upper()
    official_provider = str(official.get("official_provider", "") or "")
    observed_source = str(passport.get("observed_source", "") or "")
    metar = state.get("last_good_metar") if isinstance(state.get("last_good_metar"), dict) else {}
    raw_source = str(metar.get("source", "") or "")
    raw_station = raw_metar_station(str(metar.get("raw", "") or metar.get("_source_raw", "") or ""))

    hko_verified = (
        station == "HKO"
        and hko.get("date") == official.get("date")
        and hko.get("settlement_source_status") in {"verified_live_provisional", "verified_final"}
    )
    official_observation = (
        hko_verified
        or "historical override" in observed_source.lower()
        or "official" in observed_source.lower()
    )
    effective_station = official_station if official_observation else raw_station
    effective_source = (
        str(hko.get("live_source") or hko.get("settlement_source") or "")
        if hko_verified
        else observed_source or raw_source
    )
    station_match = bool(official_station and effective_station == official_station)
    provider_match = (
        (official_provider.lower() == "wunderground" and "wu" in effective_source.lower())
        or (official_provider.lower() == "noaa" and "noaa" in effective_source.lower())
        or (official_provider.lower() == "hong kong observatory" and hko_verified)
    )
    settlement_source = str(hko.get("settlement_source", "")) if station == "HKO" else official.get("official_resolution_source", "")
    resolution_rule = official.get("official_resolution_rule", "")
    settlement_text = f"{settlement_source} {resolution_rule}".lower()
    requires_noaa_timeseries = official_provider.lower() == "noaa" and "timeseries" in settlement_text
    effective_text = effective_source.lower()
    product_match = not requires_noaa_timeseries or (
        "timeseries" in effective_text and "metar" not in effective_text
    )

    if official.get("event_contract_identity_status") != "MATCH":
        status, severity, reason = (
            "critical_event_source_contract_unproven", "critical",
            "exact event source contract identity is not MATCH",
        )
    elif not official_station:
        status, severity, reason = "critical_missing_official_station", "critical", "нет official station в правилах"
    elif not effective_station and passport.get("observed_max_c") not in {None, ""}:
        status, severity, reason = (
            "critical_unpersisted_live_provenance", "critical",
            "температура сохранена, но источник и станция live-наблюдения потеряны при публикации состояния",
        )
    elif not effective_station:
        status, severity, reason = "critical_unknown_actual_station", "critical", "не удалось определить фактическую станцию"
    elif not station_match:
        status, severity, reason = (
            "critical_station_mismatch", "critical",
            f"рынок={official_station}, фактическое наблюдение={effective_station}",
        )
    elif provider_match and not product_match:
        status, severity, reason = (
            "same_station_wrong_product", "warning",
            "станция NOAA совпадает, но сырой METAR не является расчётным продуктом WRH Timeseries",
        )
    elif provider_match:
        status, severity, reason = "verified_official_source", "ok", "станция и официальный провайдер совпадают"
    else:
        status, severity, reason = (
            "same_station_proxy_provider", "warning",
            "физическая станция совпадает, но live-факт приходит через прокси-провайдер",
        )

    settlement_status = str(hko.get("settlement_source_status", "")) if station == "HKO" else official.get("official_source_status", "")
    roles = source_roles(
        official_provider, official_station, settlement_source, resolution_rule, effective_source, status, settlement_status,
    )

    return {
        "station": station,
        "city": official.get("city", "") or passport.get("city", ""),
        "date": official.get("date", "") or passport.get("date", ""),
        "alignment_status": status,
        "severity": severity,
        "official_provider": official_provider,
        "official_station": official_station,
        "effective_observation_source": effective_source,
        "effective_observation_station": effective_station,
        "raw_live_source": raw_source,
        "raw_live_station": raw_station,
        "station_match": "yes" if station_match else "no",
        "provider_match": "yes" if provider_match else "no",
        "settlement_product_match": "yes" if product_match else "no",
        "settlement_source_status": settlement_status,
        "settlement_source": settlement_source,
        "resolution_rule": resolution_rule,
        "reason": reason,
        "event_slug": official.get("event_slug", ""),
        "event_contract_hash": official.get("event_contract_hash", ""),
        "event_contract_identity_status": official.get(
            "event_contract_identity_status", ""
        ),
        **roles,
    }


def build(
    event_source_contract_path: Path = EVENT_SOURCE_CONTRACT_JSON,
    run_date: str = RUN_DATE,
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    event_contract = read_json(event_source_contract_path)
    officials = officials_from_event_contract(event_contract, run_date)
    passports = {
        (row.get("station", ""), row.get("date", "")): row
        for row in read_csv(latest("weather_signal_passport_*.csv"))
    }
    states = read_best_day_state()
    hko = read_json(HKO_JSON)
    rows = [
        classify(
            row,
            passports.get((row.get("station", ""), row.get("date", "")), {}),
            states.get(row.get("station", ""), {}),
            hko,
        )
        for row in officials
    ]
    counts = Counter(row["alignment_status"] for row in rows)
    role_counts = Counter(row["source_role_status"] for row in rows)
    summary = {
        "schema_version": 2,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "date": run_date,
        "city_count": len(rows),
        "counts": dict(sorted(counts.items())),
        "source_role_counts": dict(sorted(role_counts.items())),
        "unknown_settlement_product_count": sum(row["settlement_product"].startswith("unknown") for row in rows),
        "critical_count": sum(row["severity"] == "critical" for row in rows),
        "warning_count": sum(row["severity"] == "warning" for row in rows),
        "ok_count": sum(row["severity"] == "ok" for row in rows),
        "policy": "settlement truth, live trajectory and forecast evidence have separate permissions; critical station mismatches are quarantined",
        "event_source_contract_path": str(event_source_contract_path),
        "event_source_contract_publication_status": event_contract.get(
            "publication_status"
        ),
        "b11_dependency": False,
    }
    return rows, summary


def write_outputs(rows: list[dict[str, str]], summary: dict[str, Any]) -> None:
    with OUT_CSV.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    OUT_JSON.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    critical = [row for row in rows if row["severity"] == "critical"]
    warnings = [row for row in rows if row["severity"] == "warning"]
    lines = [
        f"# Settlement Source Alignment Audit - {RUN_DATE}", "",
        f"- Города: `{summary['city_count']}`",
        f"- Критические несовпадения станции: `{summary['critical_count']}`",
        f"- Та же станция, но прокси-провайдер: `{summary['warning_count']}`",
        f"- Полное совпадение: `{summary['ok_count']}`", "",
        "## Критические", "",
        "| Город | Рынок | Наблюдение | Причина |", "|---|---|---|---|",
    ]
    lines.extend(
        f"| {row['city']} | `{row['official_station']}` | `{row['effective_observation_station']}` | {row['reason']} |"
        for row in critical
    )
    if not critical:
        lines.append("Критических несовпадений нет.")
    lines.extend(["", "## Прокси той же станции", "", "| Город | Станция | Official | Live |", "|---|---|---|---|"])
    lines.extend(
        f"| {row['city']} | `{row['official_station']}` | {row['official_provider']} | {row['effective_observation_source']} |"
        for row in warnings
    )
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    rows, summary = build()
    write_outputs(rows, summary)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
