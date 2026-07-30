#!/usr/bin/env python3
"""Fail-closed audit for the main, Regional Lab and WeatherBuck layers."""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from temperature_units import dimensional_integrity_reason, market_unit_for_station


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def age_minutes(value: Any, now: datetime) -> float | None:
    parsed = parse_time(value)
    return None if parsed is None else max(0.0, (now - parsed).total_seconds() / 60.0)


def latest_tail_jsonl_by_station(path: Path, max_bytes: int) -> dict[str, dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    try:
        with path.open("rb") as handle:
            size = handle.seek(0, os.SEEK_END)
            handle.seek(max(0, size - max_bytes))
            if size > max_bytes:
                handle.readline()
            for raw_line in handle:
                try:
                    value = json.loads(raw_line.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if not isinstance(value, dict):
                    continue
                station = str(value.get("icao") or value.get("station") or "").upper()
                if station and str(value.get("captured_at_utc") or "") >= str(latest.get(station, {}).get("captured_at_utc") or ""):
                    latest[station] = value
    except OSError:
        return {}
    return latest


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def active_stations(ladder: dict[str, Any]) -> set[str]:
    return {
        str(row.get("station") or row.get("icao") or "").upper()
        for row in ladder.get("rows", [])
        if row.get("station") or row.get("icao")
    }


def book_unit_errors(row: dict[str, Any]) -> list[str]:
    station = str(row.get("icao") or row.get("station") or "").upper()
    errors: list[str] = []
    explicit = str(row.get("market_unit") or "").upper()
    expected = market_unit_for_station(station)
    if explicit not in {"C", "F"}:
        errors.append("market_unit_missing_or_unsupported")
    elif explicit != expected:
        errors.append(f"market_unit_{explicit}_expected_{expected}")

    features = row.get("model_features") if isinstance(row.get("model_features"), dict) else {}
    interval = features.get("bucket_interval_c") if isinstance(features.get("bucket_interval_c"), dict) else {}
    for key in ("low", "high"):
        value = interval.get(key)
        if value is not None and not -90.0 <= float(value) <= 60.0:
            errors.append(f"bucket_{key}_not_canonical_celsius")
    low, high = interval.get("low"), interval.get("high")
    if low is not None and high is not None and float(low) >= float(high):
        errors.append("bucket_interval_not_increasing")

    weather = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    if weather.get("date_aligned") is True:
        reason = dimensional_integrity_reason(
            station=station,
            market_unit=explicit,
            current_c=weather.get("current_temp_c"),
            observed_c=weather.get("observed_max_c"),
            current_market=weather.get("current_temp_market_unit"),
            observed_market=weather.get("observed_max_market_unit"),
        )
        if reason:
            errors.append(reason)
    return errors


def build(
    *, root: Path, lab_latest: Path, date: str, now: datetime | None = None,
    main_max_age_min: float = 25.0, weatherbuck_max_age_min: float = 35.0,
    lab_max_age_min: float = 240.0, city_max_age_min: float = 25.0,
    tail_bytes: int = 96 * 1024 * 1024,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    out = root / "outputs"
    integrity = read_json(out / f"weather_core_data_integrity_audit_{date}.json")
    coverage = read_json(out / "ACTIVE_MARKET_COVERAGE_RECONCILIATION.json")
    ladder = read_json(out / f"polymarket_day_ladder_replay_{date}.json")
    weatherbuck = read_json(out / "WEATHERBUCK.json")
    lab = read_json(lab_latest)
    latest = latest_tail_jsonl_by_station(out / "temperature_ladder_books" / f"books_{date}.jsonl", tail_bytes)

    blockers: list[str] = []
    warnings: list[str] = []
    active = active_stations(ladder)
    integrity_age = age_minutes(integrity.get("generated_at_utc"), now)
    coverage_age = age_minutes(coverage.get("generated_at_utc"), now)
    wb_summary = weatherbuck.get("summary") if isinstance(weatherbuck.get("summary"), dict) else {}
    wb_age = age_minutes(wb_summary.get("generated_at_utc"), now)
    lab_age = age_minutes(lab.get("generated_at_utc"), now)
    for name, value, limit in (
        ("main_integrity", integrity_age, main_max_age_min),
        ("coverage", coverage_age, main_max_age_min),
        ("weatherbuck", wb_age, weatherbuck_max_age_min),
        ("regional_lab", lab_age, lab_max_age_min),
    ):
        if value is None:
            blockers.append(f"{name}_timestamp_missing")
        elif value > limit:
            blockers.append(f"{name}_stale:{value:.1f}m>{limit:.1f}m")

    if integrity.get("blockers"):
        blockers.append(f"main_integrity_blockers:{len(integrity['blockers'])}")
    if coverage.get("summary", {}).get("status") != "PASS":
        blockers.append("active_market_coverage_not_pass")

    lab_contract = {
        "lab_only": lab.get("lab_only") is True,
        "decision_influence_false": lab.get("decision_influence") is False,
        "telegram_false": lab.get("telegram_allowed") is False,
        "orders_false": lab.get("orders_allowed") is False,
        "shared_state_write_false": lab.get("shared_state_write_allowed") is False,
        "canonical_plan": lab.get("summary", {}).get("city_plan_matches_canonical") is True,
        "global_coverage_complete": lab.get("summary", {}).get("missing_city_count") == 0,
    }
    for name, passed in lab_contract.items():
        if not passed:
            blockers.append(f"regional_lab_contract_failed:{name}")

    wb_rows = weatherbuck.get("rows") if isinstance(weatherbuck.get("rows"), list) else []
    wb_contract = {
        "paper_only_declared": "paper" in str(wb_summary.get("safety") or "").lower(),
        "telegram_never_sent": all(row.get("telegram_sent") is not True for row in wb_rows),
        "live_never_allowed": all(row.get("live_order_allowed") is not True for row in wb_rows),
    }
    for name, passed in wb_contract.items():
        if not passed:
            blockers.append(f"weatherbuck_contract_failed:{name}")

    missing_books = sorted(active - set(latest))
    stale_books: list[str] = []
    unit_errors: dict[str, list[str]] = {}
    for station in sorted(active & set(latest)):
        row = latest[station]
        age = age_minutes(row.get("captured_at_utc"), now)
        if age is None or age > city_max_age_min:
            stale_books.append(station)
        reasons = book_unit_errors(row)
        if reasons:
            unit_errors[station] = reasons
    if missing_books:
        blockers.append(f"active_city_book_missing:{','.join(missing_books)}")
    if stale_books:
        blockers.append(f"active_city_book_stale:{','.join(stale_books)}")
    if unit_errors:
        blockers.append(f"temperature_unit_errors:{len(unit_errors)}")

    quarantines = coverage.get("quarantines") if isinstance(coverage.get("quarantines"), dict) else {}
    if quarantines:
        warnings.append(f"explicit_quarantines:{','.join(sorted(quarantines))}")
    provider_issues = int(lab.get("summary", {}).get("providers_with_issues") or 0)
    if provider_issues:
        warnings.append(f"regional_provider_partial_coverage:{provider_issues}")

    return {
        "schema_version": "three_weather_layers_audit_v1",
        "generated_at_utc": now.isoformat(),
        "date": date,
        "status": "PASS" if not blockers else "BLOCKED",
        "blockers": blockers,
        "warnings": warnings,
        "layers": {
            "polymeteo": {"freshness_minutes": integrity_age, "integrity_status": integrity.get("status"), "coverage_status": coverage.get("summary", {}).get("status")},
            "regional_model_lab": {"freshness_minutes": lab_age, "contract": lab_contract, "city_count": lab.get("summary", {}).get("city_count")},
            "weatherbuck": {"freshness_minutes": wb_age, "contract": wb_contract, "cases": wb_summary.get("cases")},
        },
        "cities": {
            "active": len(active), "fresh_books": len(active) - len(missing_books) - len(stale_books),
            "missing_books": missing_books, "stale_books": stale_books,
        },
        "temperature_units": {
            "checked_active_cities": len(active & set(latest)),
            "fahrenheit_stations": sorted(station for station in active if market_unit_for_station(station) == "F"),
            "celsius_stations": sorted(station for station in active if market_unit_for_station(station) == "C"),
            "errors": unit_errors,
            "model_math_unit": "C",
        },
        "separation_policy": "lab and WeatherBuck may read main observations but cannot write main state, send Telegram, or place orders",
    }


def write_markdown(path: Path, report: dict[str, Any]) -> None:
    cities = report["cities"]
    units = report["temperature_units"]
    lines = [
        "# Three Weather Layers Audit", "",
        f"- Status: **{report['status']}**",
        f"- Active cities: **{cities['active']}**",
        f"- Fresh city books: **{cities['fresh_books']}**",
        f"- Unit checks: **{units['checked_active_cities']}**, errors: **{len(units['errors'])}**",
        f"- Fahrenheit markets: **{len(units['fahrenheit_stations'])}**",
        f"- Celsius markets: **{len(units['celsius_stations'])}**", "",
        "## Blockers", "",
        *(f"- {value}" for value in report["blockers"]),
        "", "## Warnings", "",
        *(f"- {value}" for value in report["warnings"]),
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--lab-latest", type=Path, default=Path("/opt/regional-model-lab/public/latest.json"))
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--tail-mb", type=int, default=96)
    args = parser.parse_args()
    report = build(root=args.root, lab_latest=args.lab_latest, date=args.date, tail_bytes=args.tail_mb * 1024 * 1024)
    output_json = args.root / "outputs" / "THREE_WEATHER_LAYERS_AUDIT.json"
    output_md = args.root / "outputs" / "THREE_WEATHER_LAYERS_AUDIT.md"
    atomic_json(output_json, report)
    write_markdown(output_md, report)
    print(json.dumps({"status": report["status"], "blockers": report["blockers"], "warnings": report["warnings"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
