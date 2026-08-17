#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import sys
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zoneinfo import ZoneInfo


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
PM = Path("/Users/mac/Projects/polymeteo")
sys.path.insert(0, str(PM))

from project_config import WU_HISTORY_API_KEY  # noqa: E402
from project_runtime import fetch_text  # noqa: E402
from wu_registry import WU_META, observation_url  # noqa: E402


RADAR_CSV = ROOT / "outputs/weather_all_city_source_lag_radar_2026-07-02.csv"
OUT_CSV = ROOT / "outputs/weather_source_lag_suspects_wu_web_2026-07-02.csv"
OUT_MD = ROOT / "outputs/weather_source_lag_suspects_wu_web_2026-07-02.md"
RAW_DIR = ROOT / "outputs/source_lag_wu_raw_2026-07-02"

def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def safe_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def whole(value: Any) -> int | None:
    number = safe_float(value)
    return None if number is None else int(round(number))


def wu_url(station: str, local_date: str, *, redacted: bool = False) -> str:
    meta = WU_META[station]
    compact = local_date.replace("-", "")
    params = {
        "apiKey": "<redacted>" if redacted else WU_HISTORY_API_KEY,
        "units": meta["units"],
        "startDate": compact,
        "endDate": compact,
    }
    return (
        observation_url(meta, "historical") + "?"
        f"{urllib.parse.urlencode(params)}"
    )


def fetch_payload(station: str, local_date: str) -> dict[str, Any]:
    raw_path = RAW_DIR / f"{station}_{local_date}.json"
    if raw_path.exists():
        try:
            payload = json.loads(raw_path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                return payload
        except json.JSONDecodeError:
            pass
    if not WU_HISTORY_API_KEY:
        return {"error": "WU_HISTORY_API_KEY missing", "observations": []}
    raw = fetch_text(
        wu_url(station, local_date),
        timeout=20,
        user_agent="PolymeteoSourceLagSuspectWUProbe/1.0",
        accept="application/json,text/plain,*/*",
        retries=1,
        retry_delay=1,
        source="SourceLagSuspectWUProbe",
        log_failures=False,
    )
    if not raw:
        return {"error": "empty response", "observations": []}
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        payload = {"error": f"JSONDecodeError: {exc}", "observations": []}
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return payload


def observation_local_date(station: str, observation: dict[str, Any]) -> str:
    valid_time = safe_float(observation.get("valid_time_gmt"))
    if valid_time is None:
        return ""
    tz = ZoneInfo(WU_META[station]["timezone"])
    return datetime.fromtimestamp(valid_time, timezone.utc).astimezone(tz).date().isoformat()


def summarize(station: str, local_date: str, payload: dict[str, Any]) -> dict[str, Any]:
    observations = [item for item in payload.get("observations") or [] if isinstance(item, dict)]
    scoped = [item for item in observations if observation_local_date(station, item) in {"", local_date}]
    temps = [safe_float(item.get("temp")) for item in scoped]
    temps = [temp for temp in temps if temp is not None]
    max_temp = max(temps) if temps else None
    first_max = ""
    if max_temp is not None:
        for item in scoped:
            if safe_float(item.get("temp")) == max_temp:
                valid_time = safe_float(item.get("valid_time_gmt"))
                if valid_time is not None:
                    first_max = datetime.fromtimestamp(valid_time, timezone.utc).isoformat(timespec="minutes")
                break
    status_code = str((payload.get("metadata") or {}).get("status_code") or "")
    error = str(payload.get("error") or "")
    return {
        "wu_max": max_temp,
        "wu_bucket": whole(max_temp),
        "wu_observation_count": len(scoped),
        "wu_status": "OK" if max_temp is not None else (f"ERROR:{error}" if error else f"NO_DATA:{status_code}"),
        "wu_obs_name": next((str(item.get("obs_name") or "") for item in scoped if item.get("obs_name")), ""),
        "wu_first_max_utc": first_max,
    }


def verdict(row: dict[str, Any]) -> tuple[str, str]:
    wu_bucket = row.get("wu_bucket")
    live_bucket = whole(row.get("live_bucket"))
    market_bucket = whole(row.get("market_receiver_bucket"))
    if wu_bucket is None:
        return ("official_missing", "WU не дал usable максимум")
    if wu_bucket == market_bucket and wu_bucket != live_bucket:
        return ("source_lag_confirmed", "официальный WU совпал с рынком, наша база отстала")
    if wu_bucket == live_bucket and wu_bucket != market_bucket:
        return ("market_conflict", "официальный WU совпал с нашей базой, рынок выглядит спорно")
    if wu_bucket == market_bucket == live_bucket:
        return ("already_aligned", "после WU всё совпало")
    return ("three_way_conflict", "WU, рынок и live-база расходятся")


def main() -> None:
    suspects = [row for row in read_csv(RADAR_CSV) if row.get("source_lag_status") == "source_lag_suspect"]
    rows: list[dict[str, Any]] = []
    for row in suspects:
        station = row["station"]
        local_date = row["date"]
        if station not in WU_META:
            merged = {**row, "official_verdict": "missing_wu_meta", "official_reason": "нет WU mapping"}
            rows.append(merged)
            continue
        summary = summarize(station, local_date, fetch_payload(station, local_date))
        merged = {**row, **summary, "wu_url_redacted": wu_url(station, local_date, redacted=True)}
        status, reason = verdict(merged)
        merged["official_verdict"] = status
        merged["official_reason"] = reason
        rows.append(merged)

    fields = [
        "official_verdict",
        "station",
        "city",
        "date",
        "live_bucket",
        "market_receiver_bucket",
        "market_receiver_yes",
        "wu_bucket",
        "wu_max",
        "wu_observation_count",
        "wu_status",
        "wu_obs_name",
        "wu_first_max_utc",
        "source_quality_grade",
        "live_age_minutes",
        "official_reason",
        "wu_url_redacted",
        "event_url",
    ]
    write_csv(OUT_CSV, rows, fields)

    lines = [
        "# Source Lag Suspects WU-web Probe - 2026-07-02",
        "",
        "Проверка красного списка через официальный WU historical.",
        "",
        "| Город | Live | Рынок | WU | Вердикт | WU name |",
        "|---|---:|---:|---:|---|---|",
    ]
    for row in rows:
        lines.append(
            "| {city} | {live} | {market} | {wu} | {verdict} | {name} |".format(
                city=row.get("city", ""),
                live=row.get("live_bucket", ""),
                market=row.get("market_receiver_bucket", ""),
                wu=row.get("wu_bucket", ""),
                verdict=row.get("official_verdict", ""),
                name=row.get("wu_obs_name", ""),
            )
        )
    lines.extend(["", f"- CSV: `{OUT_CSV}`", f"- Raw: `{RAW_DIR}`"])
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(OUT_MD)
    print(OUT_CSV)


if __name__ == "__main__":
    main()
