#!/usr/bin/env python3
"""Historical station prior for the weather brain.

The prior is a read-only memory layer. It asks whether the current primary and
runner buckets are historically common for this station/city near the same
season. It does not choose the bucket by itself and does not use market prices,
strategy state, Telegram state, live flags, risk limits, or orders.
"""

from __future__ import annotations

import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.quant_memory_core import STATION_PROFILES  # noqa: E402


DATA_DIR = BASE_DIR / "data"
ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"

BRAIN_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
CITY_PROFILE_JSON = ANALYSIS_DIR / "weather_brain_city_profile_board.json"
WEATHER_IMPACT_JSON = ANALYSIS_DIR / "weather_variable_impact_board.json"
WEATHER_CITY_DAYS = DATA_DIR / "weather_city_days.jsonl"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_historical_station_prior.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_historical_station_prior.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_historical_station_prior.csv"

MIN_STATION_SAMPLE = 8
MIN_CITY_SAMPLE = 12
SEASON_WINDOW_DAYS = 45


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def read_jsonl(path: Path) -> list[Mapping[str, Any]]:
    if not path.exists():
        return []
    out: list[Mapping[str, Any]] = []
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, Mapping):
                    out.append(row)
    except OSError:
        return []
    return out


def read_csv_rows(path: Path) -> list[Mapping[str, Any]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return [row for row in csv.DictReader(handle)]
    except OSError:
        return []


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def safe_float(value: Any) -> float | None:
    if value in (None, "", "—", "n/a"):
        return None
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def normalized_city(value: Any) -> str:
    text = str(value or "").split("/")[0]
    text = re.sub(r"[^\w\s-]", " ", text, flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text).strip().lower()
    aliases = {
        "new york": "nyc",
        "new york city": "nyc",
        "london city": "london",
        "austin bergstrom": "austin",
        "dallas love": "dallas",
        "chicago o hare": "chicago",
        "los angeles": "los angeles",
        "hong kong": "hong kong",
        "kuala lumpur": "kuala lumpur",
        "tel aviv": "tel aviv",
        "jeddah": "jeddah",
    }
    return aliases.get(text, text)


def parse_date(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def day_of_year(value: Any) -> int | None:
    parsed = parse_date(value)
    return parsed.timetuple().tm_yday if parsed else None


def season_distance(a: int | None, b: int | None) -> int | None:
    if a is None or b is None:
        return None
    diff = abs(a - b)
    return min(diff, 366 - diff)


def parse_bucket_label(label: Any) -> int | None:
    text = str(label or "")
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    return bucket_int(match.group(0)) if match else None


def runner_buckets(row: Mapping[str, Any]) -> list[int]:
    out: list[int] = []
    for item in row.get("runner_up_buckets") or []:
        if isinstance(item, Mapping):
            bucket = bucket_int(item.get("bucket"))
            if bucket is not None:
                out.append(bucket)
    return out


def iter_shadow_history(data_dir: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for path in sorted(data_dir.glob("*/*shadow_journal.jsonl")):
        for row in read_jsonl(path):
            station = str(row.get("station") or "").strip().upper()
            local_date = str(row.get("local_date") or "")
            if not station or not local_date:
                continue
            unit = str(row.get("daily_max_display_unit") or "").upper()
            bucket = bucket_int(row.get("daily_max_display_bucket"))
            if bucket is None:
                bucket = bucket_int(row.get("wu_web_v1_bucket_c") or row.get("iem_bucket_c"))
                if bucket is not None:
                    unit = "C"
            if bucket is None:
                bucket = parse_bucket_label(row.get("market_winning_bucket"))
            if bucket is None:
                continue
            out.append(
                {
                    "source": "station_shadow_journal",
                    "station": station,
                    "icao": station,
                    "city_key": normalized_city(row.get("city")),
                    "city": row.get("city"),
                    "local_date": local_date,
                    "day_of_year": day_of_year(local_date),
                    "bucket": bucket,
                    "unit": unit or ("F" if "°F" in str(row.get("market_winning_bucket") or "") else "C"),
                    "closeout_status": row.get("closeout_status"),
                    "settlement_source": row.get("settlement_source"),
                }
            )
    return out


def bucket_from_celsius(value: Any, market_unit: Any) -> tuple[int | None, str]:
    celsius = safe_float(value)
    if celsius is None:
        return None, ""
    unit = str(market_unit or "C").upper()
    if unit == "F":
        return int(round(celsius * 9.0 / 5.0 + 32.0)), "F"
    return int(round(celsius)), "C"


def iter_station_daily_archives() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for icao, profile in sorted(STATION_PROFILES.items()):
        for row in read_csv_rows(profile.daily_path):
            local_date = str(row.get(profile.daily_date_column) or row.get("local_date") or row.get("date") or "")
            if not local_date:
                continue
            tmax = row.get(profile.daily_tmax_column) or row.get("daily_max_c") or row.get("tmax_c")
            bucket_c, unit = bucket_from_celsius(tmax, "C")
            if bucket_c is None:
                continue
            out.append(
                {
                    "source": "station_daily_archive",
                    "station": profile.station_id,
                    "icao": icao,
                    "city_key": normalized_city(profile.city),
                    "city": profile.city,
                    "local_date": local_date[:10],
                    "day_of_year": day_of_year(local_date),
                    "bucket": bucket_c,
                    "bucket_c": bucket_c,
                    "unit": unit,
                    "closeout_status": "station_daily_archive",
                    "settlement_source": str(profile.daily_path),
                }
            )
    return out


def iter_city_day_history(path: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in read_jsonl(path):
        local_date = str(row.get("contract_date_iso") or "")
        bucket = parse_bucket_label(row.get("winning_bucket"))
        city_key = normalized_city(row.get("city"))
        if not local_date or bucket is None or not city_key:
            continue
        label = str(row.get("winning_bucket") or "")
        out.append(
            {
                "source": "city_market_history",
                "station": None,
                "icao": None,
                "city_key": city_key,
                "city": row.get("city"),
                "local_date": local_date,
                "day_of_year": day_of_year(local_date),
                "bucket": bucket,
                "unit": "F" if "°F" in label else "C",
                "closeout_status": "market_settled_history",
                "settlement_source": ",".join(str(item) for item in row.get("source_hints") or []),
            }
        )
    return out


def compatible_units(history_unit: str, market_unit: Any) -> bool:
    unit = str(market_unit or "").upper()
    hist = str(history_unit or "").upper()
    return not unit or not hist or hist == unit or hist == "C"


def history_bucket(row: Mapping[str, Any], market_unit: Any) -> int | None:
    unit = str(row.get("unit") or "").upper()
    bucket = bucket_int(row.get("bucket"))
    if bucket is None:
        return None
    if str(market_unit or "").upper() == "F" and unit == "C":
        return int(round(bucket * 9.0 / 5.0 + 32.0))
    return bucket


def select_samples(
    *,
    history: list[Mapping[str, Any]],
    icao: str,
    city_key: str,
    local_date: str,
    market_unit: Any,
) -> tuple[list[Mapping[str, Any]], str, int]:
    current_doy = day_of_year(local_date)

    def in_season(row: Mapping[str, Any]) -> bool:
        distance = season_distance(bucket_int(row.get("day_of_year")), current_doy)
        return distance is not None and distance <= SEASON_WINDOW_DAYS

    station_samples = [
        row
        for row in history
        if str(row.get("icao") or "").upper() == icao
        and compatible_units(str(row.get("unit") or ""), market_unit)
    ]
    station_season = [row for row in station_samples if in_season(row)]
    if len(station_season) >= MIN_STATION_SAMPLE:
        return station_season, "station_season", SEASON_WINDOW_DAYS
    if len(station_samples) >= MIN_STATION_SAMPLE:
        return station_samples, "station_all_dates", 366

    city_samples = [
        row
        for row in history
        if str(row.get("city_key") or "") == city_key
        and compatible_units(str(row.get("unit") or ""), market_unit)
    ]
    city_season = [row for row in city_samples if in_season(row)]
    if len(city_season) >= MIN_CITY_SAMPLE:
        return city_season, "city_season_fallback", SEASON_WINDOW_DAYS
    return city_samples, "city_all_dates_fallback", 366


def rate(count: int, total: int) -> float | None:
    return round(count / total, 4) if total else None


def classify_prior(primary_rate: float | None, neighbor_rate: float | None, directional_bias: str, sample_n: int, source_scope: str) -> tuple[str, str]:
    if source_scope == "city_all_dates_fallback" and sample_n < MIN_CITY_SAMPLE:
        return "insufficient_history", "P1"
    if source_scope.startswith("station") and sample_n < MIN_STATION_SAMPLE:
        return "insufficient_history", "P1"
    if primary_rate is not None and primary_rate >= 0.28:
        return "supports_primary", "clean"
    if neighbor_rate is not None and neighbor_rate >= 0.52:
        return "supports_primary_or_neighbor", "clean"
    if directional_bias in {"history_tends_above_primary", "history_tends_below_primary"}:
        if source_scope in {"station_season", "station_all_dates", "city_season_fallback"}:
            return "station_directional_context", "clean"
        return "weak_directional_context", "clean"
    return "neutral_history", "clean"


def build_prior_row(
    *,
    brain: Mapping[str, Any],
    profile: Mapping[str, Any],
    weather: Mapping[str, Any],
    history: list[Mapping[str, Any]],
) -> dict[str, Any]:
    icao = str(brain.get("icao") or "").strip().upper()
    city = brain.get("city")
    local_date = str(brain.get("local_date") or "")
    market_unit = brain.get("market_unit")
    primary = bucket_int(brain.get("primary_bucket"))
    runners = runner_buckets(brain)
    city_key = normalized_city(city)
    samples, source_scope, season_window = select_samples(
        history=history,
        icao=icao,
        city_key=city_key,
        local_date=local_date,
        market_unit=market_unit,
    )
    buckets = [history_bucket(row, market_unit) for row in samples if history_bucket(row, market_unit) is not None]
    counts = Counter(bucket for bucket in buckets if bucket is not None)
    sample_n = len(buckets)
    primary_hits = counts.get(primary, 0) if primary is not None else 0
    runner_hits = sum(counts.get(bucket, 0) for bucket in set(runners))
    neighbor_hits = sum(count for bucket, count in counts.items() if primary is not None and abs(bucket - primary) <= 1)
    above_hits = sum(count for bucket, count in counts.items() if primary is not None and bucket > primary)
    below_hits = sum(count for bucket, count in counts.items() if primary is not None and bucket < primary)
    if sample_n and above_hits >= max(4, below_hits + primary_hits + 2):
        directional_bias = "history_tends_above_primary"
    elif sample_n and below_hits >= max(4, above_hits + primary_hits + 2):
        directional_bias = "history_tends_below_primary"
    else:
        directional_bias = "history_balanced_or_mixed"
    primary_rate = rate(primary_hits, sample_n)
    runner_rate = rate(runner_hits, sample_n)
    neighbor_rate = rate(neighbor_hits, sample_n)
    prior_verdict, severity = classify_prior(primary_rate, neighbor_rate, directional_bias, sample_n, source_scope)
    top = [
        {"bucket": bucket, "count": count, "rate": rate(count, sample_n)}
        for bucket, count in counts.most_common(6)
    ]
    reasons = [
        f"source_scope:{source_scope}",
        f"sample_n:{sample_n}",
        f"primary_rate:{primary_rate}",
        f"neighbor_rate:{neighbor_rate}",
        f"directional_bias:{directional_bias}",
    ]
    if profile.get("moisture_profile"):
        reasons.append(f"city_moisture:{profile.get('moisture_profile')}")
    if profile.get("water_proximity"):
        reasons.append(f"water:{profile.get('water_proximity')}")
    for field in ("cloud_signal", "moisture_signal", "wind_signal", "precip_signal"):
        if weather.get(field):
            reasons.append(f"current_{field}:{weather.get(field)}")

    return {
        "icao": icao,
        "city": city,
        "city_key": city_key,
        "local_date": local_date,
        "market_unit": market_unit,
        "primary_bucket": primary,
        "runner_buckets": runners,
        "brain_verdict": brain.get("brain_verdict"),
        "brain_confidence": brain.get("confidence"),
        "source_scope": source_scope,
        "season_window_days": season_window,
        "sample_n": sample_n,
        "top_historical_buckets": top,
        "primary_bucket_hits": primary_hits,
        "primary_bucket_rate": primary_rate,
        "runner_bucket_hits": runner_hits,
        "runner_bucket_rate": runner_rate,
        "neighbor_bucket_hits": neighbor_hits,
        "neighbor_bucket_rate": neighbor_rate,
        "above_primary_hits": above_hits,
        "below_primary_hits": below_hits,
        "directional_bias": directional_bias,
        "prior_verdict": prior_verdict,
        "severity": severity,
        "prior_explanation": "; ".join(reasons),
        "weather_variable_conditioning": "current_weather_profile_context_only_v0",
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used_for_weather_brain": False,
        "strategy_inputs_used": False,
        "telegram_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
    }


def build_payload(
    *,
    brain_json: Path = BRAIN_JSON,
    city_profile_json: Path = CITY_PROFILE_JSON,
    weather_impact_json: Path = WEATHER_IMPACT_JSON,
    weather_city_days: Path = WEATHER_CITY_DAYS,
    data_dir: Path = DATA_DIR,
    include_station_daily_archives: bool = True,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    brain_rows = rows(read_json(brain_json))
    profile_map = by_icao(read_json(city_profile_json))
    weather_map = by_icao(read_json(weather_impact_json))
    station_daily = iter_station_daily_archives() if include_station_daily_archives else []
    history = station_daily + iter_shadow_history(data_dir) + iter_city_day_history(weather_city_days)
    out_rows = [
        build_prior_row(
            brain=brain,
            profile=profile_map.get(str(brain.get("icao") or "").strip().upper(), {}),
            weather=weather_map.get(str(brain.get("icao") or "").strip().upper(), {}),
            history=history,
        )
        for brain in brain_rows
        if str(brain.get("icao") or "").strip()
    ]
    out_rows.sort(key=lambda row: ({"P1": 0, "clean": 1}.get(str(row.get("severity")), 9), str(row.get("icao"))))
    by_verdict = Counter(str(row.get("prior_verdict")) for row in out_rows)
    by_scope = Counter(str(row.get("source_scope")) for row in out_rows)
    by_severity = Counter(str(row.get("severity")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_historical_station_prior",
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used_for_weather_brain": False,
        "strategy_inputs_used": False,
        "telegram_sent": 0,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "history_rows_loaded": len(history),
            "by_prior_verdict": dict(by_verdict),
            "by_source_scope": dict(by_scope),
            "by_severity": dict(by_severity),
            "active_p0": 0,
            "active_p1": by_severity.get("P1", 0),
            "insufficient_history_icaos": [row["icao"] for row in out_rows if row.get("prior_verdict") == "insufficient_history"],
            "directional_caution_icaos": [row["icao"] for row in out_rows if row.get("prior_verdict") == "caution_directional_bias"],
            "supports_primary_icaos": [row["icao"] for row in out_rows if row.get("prior_verdict") == "supports_primary"],
            "supports_primary_or_neighbor_icaos": [
                row["icao"] for row in out_rows if row.get("prior_verdict") == "supports_primary_or_neighbor"
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "brain_json": str(brain_json),
            "city_profile_json": str(city_profile_json),
            "weather_impact_json": str(weather_impact_json),
            "weather_city_days": str(weather_city_days),
            "data_dir": str(data_dir),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Historical Station Prior",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **station-history prior only**. It explains historical support/caution and does not choose a bucket by itself.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- History rows loaded: **{summary.get('history_rows_loaded')}**",
        f"- Active P0: **{summary.get('active_p0')}**",
        f"- Active P1: **{summary.get('active_p1')}**",
        f"- Prior verdicts: `{summary.get('by_prior_verdict')}`",
        f"- Source scopes: `{summary.get('by_source_scope')}`",
        "",
        "| Prior | ICAO | City | Primary | Runners | N | Primary rate | Neighbor rate | Bias | Scope |",
        "|---|---:|---|---:|---|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {prior} | `{icao}` | {city} | {primary} | {runners} | {n} | {pr} | {nr} | {bias} | {scope} |".format(
                prior=row.get("prior_verdict"),
                icao=row.get("icao"),
                city=row.get("city"),
                primary=row.get("primary_bucket"),
                runners=";".join(str(item) for item in row.get("runner_buckets") or []),
                n=row.get("sample_n"),
                pr=row.get("primary_bucket_rate"),
                nr=row.get("neighbor_bucket_rate"),
                bias=row.get("directional_bias"),
                scope=row.get("source_scope"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "severity",
    "prior_verdict",
    "icao",
    "city",
    "local_date",
    "market_unit",
    "primary_bucket",
    "runner_buckets",
    "brain_verdict",
    "brain_confidence",
    "source_scope",
    "season_window_days",
    "sample_n",
    "top_historical_buckets",
    "primary_bucket_hits",
    "primary_bucket_rate",
    "runner_bucket_hits",
    "runner_bucket_rate",
    "neighbor_bucket_hits",
    "neighbor_bucket_rate",
    "above_primary_hits",
    "below_primary_hits",
    "directional_bias",
    "weather_variable_conditioning",
    "prior_explanation",
]


def compact(value: Any) -> Any:
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return value


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow({field: compact(row.get(field)) for field in CSV_FIELDS})


def run_weather_brain_historical_station_prior() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_historical_station_prior()
    print(f"weather_brain_historical_station_prior {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
