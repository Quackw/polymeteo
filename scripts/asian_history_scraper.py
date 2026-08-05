#!/usr/bin/env python3
"""Slow, resumable hourly-history backfill for Quant Memory.

Targets started as the Asian Tier-1 queue and now also support surgical
portfolio add-ons such as EPWA and the Euro/Mid-East mass backfill.  The script
writes raw monthly aviation observations, then compiles Quant-Memory-ready
hourly and daily Tmax CSVs.  It is intentionally decoupled from the live bot.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


IEM_ASOS_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
USER_AGENT = "Polymeteo-Asian-History-Backfill/1.0"
RAW_ROOT = BASE_DIR / "data" / "asian_history" / "raw"
STATE_PATH = BASE_DIR / "data" / "asian_history" / "scraper_state.json"
OUTPUT_DIR = BASE_DIR / "reports" / "analysis"
LOG_PATH = BASE_DIR / "logs" / "asian_history_scraper.log"
MISSING = {"", "M", "NULL", "None", "none", "nan", "NaN"}


@dataclass(frozen=True)
class Target:
    icao: str
    city: str
    tz_name: str
    networks: Tuple[str, ...]


TARGETS: Dict[str, Target] = {
    "RJTT": Target("RJTT", "Tokyo Haneda", "Asia/Tokyo", ("JP__ASOS", "JP_ASOS")),
    "RKSI": Target("RKSI", "Seoul Incheon", "Asia/Seoul", ("KR__ASOS", "KR_ASOS")),
    "RKPK": Target("RKPK", "Busan Gimhae", "Asia/Seoul", ("KR__ASOS", "KR_ASOS")),
    "ZSPD": Target("ZSPD", "Shanghai Pudong", "Asia/Shanghai", ("CN__ASOS", "CN_ASOS")),
    "ZSQD": Target("ZSQD", "Qingdao Jiaodong", "Asia/Shanghai", ("CN__ASOS", "CN_ASOS")),
    "ZGSZ": Target("ZGSZ", "Shenzhen Bao'an", "Asia/Shanghai", ("CN__ASOS", "CN_ASOS")),
    "ZGGG": Target("ZGGG", "Guangzhou Baiyun", "Asia/Shanghai", ("CN__ASOS", "CN_ASOS")),
    "ZBAA": Target("ZBAA", "Beijing Capital", "Asia/Shanghai", ("CN__ASOS", "CN_ASOS")),
    "ZUUU": Target("ZUUU", "Chengdu Shuangliu", "Asia/Shanghai", ("CN__ASOS", "CN_ASOS")),
    "RCSS": Target("RCSS", "Taipei Songshan", "Asia/Taipei", ("TW__ASOS", "TW_ASOS")),
    "EPWA": Target("EPWA", "Warsaw Chopin", "Europe/Warsaw", ("PL__ASOS", "PL_ASOS")),
    "EDDM": Target("EDDM", "Munich", "Europe/Berlin", ("DE__ASOS", "DE_ASOS")),
    "EHAM": Target("EHAM", "Amsterdam Schiphol", "Europe/Amsterdam", ("NL__ASOS", "NL_ASOS")),
    "LEMD": Target("LEMD", "Madrid Barajas", "Europe/Madrid", ("ES__ASOS", "ES_ASOS")),
    "LTAC": Target("LTAC", "Ankara Esenboga", "Europe/Istanbul", ("TR__ASOS", "TR_ASOS")),
    "EFHK": Target("EFHK", "Helsinki Vantaa", "Europe/Helsinki", ("FI__ASOS", "FI_ASOS")),
    "LLBG": Target("LLBG", "Tel Aviv Ben Gurion", "Asia/Jerusalem", ("IL__ASOS", "IL_ASOS", "IS__ASOS", "IS_ASOS")),
    "NZWN": Target("NZWN", "Wellington", "Pacific/Auckland", ("NZ__ASOS", "NZ_ASOS")),
    "VHHH": Target("VHHH", "Hong Kong International Airport", "Asia/Hong_Kong", ("HK__ASOS", "HK_ASOS")),
    "KLGA": Target("KLGA", "New York LaGuardia", "America/New_York", ("NY_ASOS", "US__ASOS", "US_ASOS")),
    "KLAX": Target("KLAX", "Los Angeles International", "America/Los_Angeles", ("CA_ASOS", "US__ASOS", "US_ASOS")),
    "KSEA": Target("KSEA", "Seattle-Tacoma International", "America/Los_Angeles", ("WA_ASOS", "US__ASOS", "US_ASOS")),
    "CYYZ": Target("CYYZ", "Toronto Pearson", "America/Toronto", ("ON_ASOS", "CA__ASOS", "CA_ASOS")),
    "KAUS": Target("KAUS", "Austin-Bergstrom International", "America/Chicago", ("TX_ASOS", "US__ASOS", "US_ASOS")),
    "KDAL": Target("KDAL", "Dallas Love Field", "America/Chicago", ("TX_ASOS", "US__ASOS", "US_ASOS")),
    "KBKF": Target("KBKF", "Denver Buckley Space Force Base", "America/Denver", ("CO_ASOS", "US__ASOS", "US_ASOS")),
    "KSFO": Target("KSFO", "San Francisco International", "America/Los_Angeles", ("CA_ASOS", "US__ASOS", "US_ASOS")),
    "KATL": Target("KATL", "Atlanta Hartsfield-Jackson", "America/New_York", ("GA_ASOS", "US__ASOS", "US_ASOS")),
    "KHOU": Target("KHOU", "Houston Hobby", "America/Chicago", ("TX_ASOS", "US__ASOS", "US_ASOS")),
    "KORD": Target("KORD", "Chicago O'Hare", "America/Chicago", ("IL_ASOS", "US__ASOS", "US_ASOS")),
    "KMIA": Target("KMIA", "Miami International", "America/New_York", ("FL_ASOS", "US__ASOS", "US_ASOS")),
    "LIMC": Target("LIMC", "Milan Malpensa", "Europe/Rome", ("IT__ASOS", "IT_ASOS")),
    "MMMX": Target("MMMX", "Mexico City Benito Juarez", "America/Mexico_City", ("MX__ASOS", "MX_ASOS")),
    "SAEZ": Target("SAEZ", "Buenos Aires Ezeiza", "America/Argentina/Buenos_Aires", ("AR__ASOS", "AR_ASOS")),
    "OEJN": Target("OEJN", "Jeddah King Abdulaziz", "Asia/Riyadh", ("SA__ASOS", "SA_ASOS")),
    "VILK": Target("VILK", "Lucknow Chaudhary Charan Singh", "Asia/Kolkata", ("IN__ASOS", "IN_ASOS")),
    "ZHHH": Target("ZHHH", "Wuhan Tianhe", "Asia/Shanghai", ("CN__ASOS", "CN_ASOS")),
    "ZUCK": Target("ZUCK", "Chongqing Jiangbei", "Asia/Shanghai", ("CN__ASOS", "CN_ASOS")),
    "SBGR": Target("SBGR", "Sao Paulo Guarulhos", "America/Sao_Paulo", ("BR__ASOS", "BR_ASOS")),
    "FACT": Target("FACT", "Cape Town International", "Africa/Johannesburg", ("ZA__ASOS", "ZA_ASOS")),
    "WMKK": Target("WMKK", "Kuala Lumpur International", "Asia/Kuala_Lumpur", ("MY__ASOS", "MY_ASOS")),
    "WSSS": Target("WSSS", "Singapore Changi", "Asia/Singapore", ("SG__ASOS", "SG_ASOS")),
    "OPKC": Target("OPKC", "Karachi Masroor", "Asia/Karachi", ("PK__ASOS", "PK_ASOS")),
    "RPLL": Target("RPLL", "Manila Ninoy Aquino", "Asia/Manila", ("PH__ASOS", "PH_ASOS")),
}


HOURLY_FIELDS = [
    "icao",
    "city",
    "timestamp_utc",
    "timestamp_local",
    "temp_c",
    "dewpoint_c",
    "wind_speed_kt",
    "wind_dir_deg",
    "pressure_hpa",
    "visibility_m",
    "cloud_cover_category",
    "weather_codes",
    "raw_metar",
    "source",
]
DAILY_FIELDS = [
    "icao",
    "city",
    "local_date",
    "daily_max_c",
    "daily_max_time_local",
    "observation_count",
    "source",
]


def log(message: str) -> None:
    line = f"{datetime.now(timezone.utc).isoformat()} {message}"
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        pass
    print(line, flush=True)


def safe_float(value: Any) -> Optional[float]:
    text = str(value or "").strip()
    if not text or text in MISSING:
        return None
    try:
        val = float(text)
    except (TypeError, ValueError):
        return None
    return val if math.isfinite(val) else None


def fahrenheit_to_c(value: Any) -> Optional[float]:
    f_val = safe_float(value)
    if f_val is None:
        return None
    return round((f_val - 32.0) * 5.0 / 9.0, 2)


def miles_to_meters(value: Any) -> Optional[int]:
    miles = safe_float(value)
    if miles is None:
        return None
    return int(round(miles * 1609.344))


def pressure_hpa(row: Dict[str, Any]) -> Optional[float]:
    mslp = safe_float(row.get("mslp"))
    if mslp is not None:
        return round(mslp, 1)
    alti = safe_float(row.get("alti"))
    if alti is not None:
        return round(alti * 33.8638866667, 1)
    return None


def fmt(value: Any, digits: int = 1) -> str:
    val = safe_float(value)
    if val is None:
        return ""
    if digits == 0:
        return str(int(round(val)))
    return f"{val:.{digits}f}"


def parse_utc(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = datetime.strptime(text[:16], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def utc_key(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def dominant_cloud(row: Dict[str, Any]) -> str:
    for key in ("skyc1", "skyc2", "skyc3", "skyc4"):
        val = str(row.get(key) or "").strip().upper()
        if val and val not in MISSING:
            return val
    metar = str(row.get("metar") or "").upper()
    for token in ("OVC", "BKN", "SCT", "FEW", "CLR", "SKC", "CAVOK"):
        if token in metar:
            return token
    return ""


def month_start(value: date) -> date:
    return date(value.year, value.month, 1)


def next_month(value: date) -> date:
    if value.month == 12:
        return date(value.year + 1, 1, 1)
    return date(value.year, value.month + 1, 1)


def month_ranges(start: date, end: date) -> Iterable[Tuple[date, date]]:
    cursor = month_start(start)
    while cursor <= end:
        chunk_start = max(cursor, start)
        chunk_end = min(next_month(cursor), end + timedelta(days=1))
        yield chunk_start, chunk_end
        cursor = next_month(cursor)


def state_load() -> Dict[str, Any]:
    if not STATE_PATH.exists():
        return {"version": 1, "targets": {}}
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "targets": {}}


def state_save(state: Dict[str, Any]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_PATH)


def month_token(start: date) -> str:
    return start.strftime("%Y-%m")


def raw_month_path(target: Target, start: date) -> Path:
    return RAW_ROOT / target.icao / f"{target.icao}_{month_token(start)}.csv"


def fetch_iem_month(target: Target, start: date, end_exclusive: date, timeout: int = 180) -> Tuple[str, str]:
    last_error = ""
    for network in target.networks:
        params = {
            "station": target.icao,
            "network": network,
            "data": "all",
            "format": "onlycomma",
            "latlon": "yes",
            "elev": "yes",
            "missing": "M",
            "trace": "T",
            "direct": "no",
            "tz": "UTC",
            "sts": f"{start.isoformat()}T00:00:00Z",
            "ets": f"{end_exclusive.isoformat()}T00:00:00Z",
        }
        url = f"{IEM_ASOS_URL}?{urllib.parse.urlencode(params)}"
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed trusted archive URL.
                text = response.read().decode(response.headers.get_content_charset() or "utf-8", errors="replace")
        except Exception as exc:
            last_error = f"{network}: {exc}"
            continue
        lines = [line for line in text.splitlines() if line.strip()]
        header = lines[0].lower() if lines else ""
        if "valid" in header:
            return network, text
        last_error = f"{network}: unexpected_header={header[:120]}"
    raise RuntimeError(last_error or f"{target.icao}: no IEM network returned CSV")


def read_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def write_csv(path: Path, rows: Sequence[Dict[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def parse_raw_iem_rows(target: Target) -> List[Dict[str, Any]]:
    tz = ZoneInfo(target.tz_name) if ZoneInfo is not None else timezone.utc
    seen: set[str] = set()
    parsed: List[Dict[str, Any]] = []
    for path in sorted((RAW_ROOT / target.icao).glob(f"{target.icao}_*.csv")):
        source = f"IEM_ASOS:{path.name}"
        for row in read_csv_rows(path):
            dt_utc = parse_utc(row.get("valid") or row.get("utc_valid"))
            temp_c = fahrenheit_to_c(row.get("tmpf"))
            if dt_utc is None or temp_c is None:
                continue
            key = utc_key(dt_utc)
            if key in seen:
                continue
            seen.add(key)
            local_dt = dt_utc.astimezone(tz)
            parsed.append(
                {
                    "icao": target.icao,
                    "city": target.city,
                    "timestamp_utc": key,
                    "timestamp_local": local_dt.strftime("%Y-%m-%d %H:%M %Z"),
                    "temp_c": fmt(temp_c, 1),
                    "dewpoint_c": fmt(fahrenheit_to_c(row.get("dwpf")), 1),
                    "wind_speed_kt": fmt(row.get("sknt"), 1),
                    "wind_dir_deg": fmt(row.get("drct"), 0),
                    "pressure_hpa": fmt(pressure_hpa(row), 1),
                    "visibility_m": str(miles_to_meters(row.get("vsby")) or ""),
                    "cloud_cover_category": dominant_cloud(row),
                    "weather_codes": str(row.get("wxcodes") or "").strip(),
                    "raw_metar": str(row.get("metar") or "").strip(),
                    "source": source,
                }
            )
    return sorted(parsed, key=lambda item: item["timestamp_utc"])


def build_daily_max(target: Target, hourly_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    best: Dict[str, Dict[str, Any]] = {}
    counts: Dict[str, int] = {}
    for row in hourly_rows:
        temp = safe_float(row.get("temp_c"))
        local_stamp = str(row.get("timestamp_local") or "")
        local_date = local_stamp[:10]
        if not local_date or temp is None:
            continue
        counts[local_date] = counts.get(local_date, 0) + 1
        current = best.get(local_date)
        if current is None or temp > float(current["daily_max_c"]):
            best[local_date] = {
                "icao": target.icao,
                "city": target.city,
                "local_date": local_date,
                "daily_max_c": f"{temp:.1f}",
                "daily_max_time_local": local_stamp,
                "source": "IEM_ASOS_METAR",
            }
    rows: List[Dict[str, Any]] = []
    for local_date in sorted(best):
        row = dict(best[local_date])
        row["observation_count"] = counts.get(local_date, 0)
        rows.append(row)
    return rows


def compile_outputs(target: Target) -> Tuple[int, int]:
    hourly_rows = parse_raw_iem_rows(target)
    daily_rows = build_daily_max(target, hourly_rows)
    write_csv(OUTPUT_DIR / f"{target.icao}_hourly_archive.csv", hourly_rows, HOURLY_FIELDS)
    write_csv(OUTPUT_DIR / f"{target.icao}_daily_max_series.csv", daily_rows, DAILY_FIELDS)
    return len(hourly_rows), len(daily_rows)


def run_backfill(
    targets: Sequence[str],
    start: date,
    end: date,
    delay_sec: float,
    jitter_sec: float,
    once: bool,
    *,
    refresh_current_month: bool = False,
) -> None:
    state = state_load()
    state.setdefault("targets", {})
    request_count = 0
    for icao in targets:
        target = TARGETS[icao]
        target_state = state["targets"].setdefault(icao, {"months": {}})
        log(f"[{icao}] start {start.isoformat()}->{end.isoformat()} tz={target.tz_name}")
        for chunk_start, chunk_end in month_ranges(start, end):
            token = month_token(chunk_start)
            month_state = target_state["months"].get(token) or {}
            path = raw_month_path(target, chunk_start)
            should_refresh = bool(refresh_current_month and token == month_token(month_start(end)))
            if month_state.get("status") == "done" and path.exists() and not should_refresh:
                continue
            try:
                network, text = fetch_iem_month(target, chunk_start, chunk_end)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
                rows = max(0, len([line for line in text.splitlines() if line.strip()]) - 1)
                target_state["months"][token] = {
                    "status": "done",
                    "source": f"IEM_ASOS:{network}",
                    "raw_path": str(path.relative_to(BASE_DIR)),
                    "rows": rows,
                    "completed_at_utc": datetime.now(timezone.utc).isoformat(),
                }
                log(f"[{icao}] {token} done rows={rows} source={network}")
            except Exception as exc:
                target_state["months"][token] = {
                    "status": "error",
                    "error": str(exc)[:500],
                    "attempted_at_utc": datetime.now(timezone.utc).isoformat(),
                }
                log(f"[{icao}] {token} error: {exc}")
            state_save(state)
            compile_outputs(target)
            request_count += 1
            if once:
                log("once mode complete")
                return
            if delay_sec > 0 or jitter_sec > 0:
                sleep_for = max(30.0, min(60.0, float(delay_sec) + random.uniform(0.0, float(jitter_sec))))
                log(f"[rate-limit] sleeping {sleep_for:.1f}s before next monthly request")
                time.sleep(sleep_for)
        hourly_count, daily_count = compile_outputs(target)
        target_state["compiled_at_utc"] = datetime.now(timezone.utc).isoformat()
        target_state["hourly_rows"] = hourly_count
        target_state["daily_rows"] = daily_count
        state_save(state)
        log(f"[{icao}] compiled hourly={hourly_count} daily={daily_count}")
    log(f"complete requests={request_count}")


def parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def main() -> int:
    global STATE_PATH

    parser = argparse.ArgumentParser(description="Slow aviation-history backfill for Quant Memory.")
    parser.add_argument("--targets", default="RJTT,RKSI,RKPK,ZGSZ,ZSPD,ZSQD,EPWA", help="Comma-separated ICAO list.")
    parser.add_argument("--start-date", default=None)
    parser.add_argument("--end-date", default=None)
    parser.add_argument("--delay-sec", type=float, default=35.0, help="Seconds between monthly requests; 0 disables the pause for supervised backfills.")
    parser.add_argument("--jitter-sec", type=float, default=10.0)
    parser.add_argument("--state-path", default=None, help="Optional manifest path relative to project root.")
    parser.add_argument("--once", action="store_true", help="Fetch one pending month and exit.")
    parser.add_argument("--refresh-current-month", action="store_true", help="Refetch the month containing --end-date even if state says it is done.")
    args = parser.parse_args()

    if args.state_path:
        state_path = Path(args.state_path)
        STATE_PATH = state_path if state_path.is_absolute() else BASE_DIR / state_path

    end = parse_date(args.end_date) if args.end_date else datetime.now(timezone.utc).date()
    start = parse_date(args.start_date) if args.start_date else end - timedelta(days=365 * 3)
    targets = [item.strip().upper() for item in args.targets.split(",") if item.strip()]
    unknown = [icao for icao in targets if icao not in TARGETS]
    if unknown:
        raise SystemExit(f"Unsupported targets: {', '.join(unknown)}")
    RAW_ROOT.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    run_backfill(targets, start, end, args.delay_sec, args.jitter_sec, args.once, refresh_current_month=bool(args.refresh_current_month))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
