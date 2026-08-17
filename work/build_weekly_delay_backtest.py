#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from zoneinfo import ZoneInfo


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
PM = Path("/Users/mac/Projects/polymeteo")
sys.path.insert(0, str(PM))

from project_config import WU_HISTORY_API_KEY  # noqa: E402
from project_runtime import fetch_text  # noqa: E402


OUT = ROOT / "outputs"
RAW = OUT / "weekly_delay_backtest_raw"
DATE = "2026-07-02"

CITY_CSV = OUT / f"weather_city_passports_{DATE}.csv"
OUT_CSV = OUT / f"weather_weekly_delay_backtest_{DATE}.csv"
OUT_MD = OUT / f"weather_weekly_delay_backtest_{DATE}.md"
OUT_JSON = OUT / f"weather_weekly_delay_backtest_{DATE}.json"


WU_META: dict[str, dict[str, str]] = {
    "EHAM": {"location_id": "EHAM:9:NL", "timezone": "Europe/Amsterdam", "units": "m"},
    "LTAC": {"location_id": "LTAC:9:TR", "timezone": "Europe/Istanbul", "units": "m"},
    "KATL": {"location_id": "KATL:9:US", "timezone": "America/New_York", "units": "e"},
    "KAUS": {"location_id": "KAUS:9:US", "timezone": "America/Chicago", "units": "e"},
    "ZBAA": {"location_id": "ZBAA:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
    "SAEZ": {"location_id": "SAEZ:9:AR", "timezone": "America/Argentina/Buenos_Aires", "units": "m"},
    "RKPK": {"location_id": "RKPK:9:KR", "timezone": "Asia/Seoul", "units": "m"},
    "FACT": {"location_id": "FACT:9:ZA", "timezone": "Africa/Johannesburg", "units": "m"},
    "ZUUU": {"location_id": "ZUUU:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
    "KORD": {"location_id": "KORD:9:US", "timezone": "America/Chicago", "units": "e"},
    "ZUCK": {"location_id": "ZUCK:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
    "KDAL": {"location_id": "KDAL:9:US", "timezone": "America/Chicago", "units": "e"},
    "KBKF": {"location_id": "KBKF:9:US", "timezone": "America/Denver", "units": "e"},
    "EFHK": {"location_id": "EFHK:9:FI", "timezone": "Europe/Helsinki", "units": "m"},
    "KHOU": {"location_id": "KHOU:9:US", "timezone": "America/Chicago", "units": "e"},
    "OEJN": {"location_id": "OEJN:9:SA", "timezone": "Asia/Riyadh", "units": "m"},
    "OPKC": {"location_id": "OPKC:9:PK", "timezone": "Asia/Karachi", "units": "m"},
    "WMKK": {"location_id": "WMKK:9:MY", "timezone": "Asia/Kuala_Lumpur", "units": "m"},
    "EGLC": {"location_id": "EGLC:9:GB", "timezone": "Europe/London", "units": "m"},
    "KLAX": {"location_id": "KLAX:9:US", "timezone": "America/Los_Angeles", "units": "e"},
    "VILK": {"location_id": "VILK:9:IN", "timezone": "Asia/Kolkata", "units": "m"},
    "LEMD": {"location_id": "LEMD:9:ES", "timezone": "Europe/Madrid", "units": "m"},
    "RPLL": {"location_id": "RPLL:9:PH", "timezone": "Asia/Manila", "units": "m"},
    "MMMX": {"location_id": "MMMX:9:MX", "timezone": "America/Mexico_City", "units": "m"},
    "KMIA": {"location_id": "KMIA:9:US", "timezone": "America/New_York", "units": "e"},
    "LIMC": {"location_id": "LIMC:9:IT", "timezone": "Europe/Rome", "units": "m"},
    "EDDM": {"location_id": "EDDM:9:DE", "timezone": "Europe/Berlin", "units": "m"},
    "KLGA": {"location_id": "KLGA:9:US", "timezone": "America/New_York", "units": "e"},
    "LFPB": {"location_id": "LFPB:9:FR", "timezone": "Europe/Paris", "units": "m"},
    "ZSQD": {"location_id": "ZSQD:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
    "KSFO": {"location_id": "KSFO:9:US", "timezone": "America/Los_Angeles", "units": "e"},
    "SBGR": {"location_id": "SBGR:9:BR", "timezone": "America/Sao_Paulo", "units": "m"},
    "KSEA": {"location_id": "KSEA:9:US", "timezone": "America/Los_Angeles", "units": "e"},
    "RKSI": {"location_id": "RKSI:9:KR", "timezone": "Asia/Seoul", "units": "m"},
    "ZSPD": {"location_id": "ZSPD:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
    "ZGSZ": {"location_id": "ZGSZ:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
    "WSSS": {"location_id": "WSSS:9:SG", "timezone": "Asia/Singapore", "units": "m"},
    "RCSS": {"location_id": "RCSS:9:TW", "timezone": "Asia/Taipei", "units": "m"},
    "RJTT": {"location_id": "RJTT:9:JP", "timezone": "Asia/Tokyo", "units": "m"},
    "CYYZ": {"location_id": "CYYZ:9:CA", "timezone": "America/Toronto", "units": "m"},
    "EPWA": {"location_id": "EPWA:9:PL", "timezone": "Europe/Warsaw", "units": "m"},
    "NZWN": {"location_id": "NZWN:9:NZ", "timezone": "Pacific/Auckland", "units": "m"},
    "ZHHH": {"location_id": "ZHHH:9:CN", "timezone": "Asia/Shanghai", "units": "m"},
}


EXTRA_CASES = [
    {
        "station": "EHAM",
        "city": "Amsterdam",
        "date": "2026-07-01",
        "slug": "highest-temperature-in-amsterdam-on-july-1-2026",
    },
    {
        "station": "EPWA",
        "city": "Warsaw",
        "date": "2026-07-01",
        "slug": "highest-temperature-in-warsaw-on-july-1-2026",
    },
    {
        "station": "EFHK",
        "city": "Helsinki",
        "date": "2026-07-01",
        "slug": "highest-temperature-in-helsinki-on-july-1-2026",
    },
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def fnum(value: Any) -> float | None:
    if value in (None, "", "null"):
        return None
    try:
        parsed = float(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def cents_text(value: Any) -> str:
    number = fnum(value)
    if number is None:
        return ""
    return f"{number * 100:.2f}".rstrip("0").rstrip(".") + "c"


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def fetch_json(url: str, raw_path: Path, *, refresh: bool = False) -> Any:
    if raw_path.exists() and not refresh:
        payload = read_json(raw_path)
        if payload is not None:
            return payload
    raw = fetch_text(url, timeout=25, user_agent="WeeklyWeatherDelayBacktest/1.0", retries=1, retry_delay=1)
    if not raw:
        return None
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        payload = {"error": "JSONDecodeError", "raw_prefix": raw[:500]}
    write_json(raw_path, payload)
    time.sleep(0.08)
    return payload


def event_slug(url: str) -> str:
    return str(url or "").rstrip("/").split("/")[-1]


def cases_for_week(week_start: date, week_end: date) -> list[dict[str, str]]:
    out: dict[tuple[str, str], dict[str, str]] = {}
    for row in read_csv(CITY_CSV):
        station = row.get("station", "")
        local_date = row.get("date", "")
        if not station or not local_date or station not in WU_META:
            continue
        try:
            parsed = date.fromisoformat(local_date)
        except ValueError:
            continue
        if not (week_start <= parsed <= week_end):
            continue
        slug = event_slug(row.get("official_source_url", ""))
        if not slug:
            continue
        out[(station, local_date)] = {
            "station": station,
            "city": row.get("city", ""),
            "date": local_date,
            "slug": slug,
        }
    for row in EXTRA_CASES:
        try:
            parsed = date.fromisoformat(row["date"])
        except ValueError:
            continue
        if week_start <= parsed <= week_end and row["station"] in WU_META:
            out[(row["station"], row["date"])] = dict(row)
    return sorted(out.values(), key=lambda item: (item["date"], item["city"]))


def wu_url(case: dict[str, str]) -> str:
    station = case["station"]
    meta = WU_META[station]
    compact = case["date"].replace("-", "")
    return (
        "https://api.weather.com/v1/location/"
        f"{meta['location_id']}/observations/historical.json?"
        f"apiKey={WU_HISTORY_API_KEY or ''}&units={meta['units']}&startDate={compact}&endDate={compact}"
    )


def obs_local_date(case: dict[str, str], obs: dict[str, Any]) -> str:
    ts = fnum(obs.get("valid_time_gmt"))
    if ts is None:
        return ""
    tz = ZoneInfo(WU_META[case["station"]]["timezone"])
    return datetime.fromtimestamp(ts, timezone.utc).astimezone(tz).date().isoformat()


def summarize_wu(case: dict[str, str], *, refresh: bool) -> dict[str, Any]:
    raw_path = RAW / "wu" / f"{case['station']}_{case['date']}.json"
    payload = fetch_json(wu_url(case), raw_path, refresh=refresh)
    observations = []
    if isinstance(payload, dict):
        observations = [item for item in payload.get("observations") or [] if isinstance(item, dict)]
    scoped = [item for item in observations if obs_local_date(case, item) in {"", case["date"]}]
    temps = [fnum(item.get("temp")) for item in scoped]
    temps = [temp for temp in temps if temp is not None]
    if not temps:
        return {"wu_status": "NO_DATA", "wu_max": "", "wu_first_max_utc": "", "wu_obs_count": len(scoped)}

    max_temp = max(temps)
    first_max = ""
    for item in scoped:
        temp = fnum(item.get("temp"))
        ts = fnum(item.get("valid_time_gmt"))
        if temp == max_temp and ts is not None:
            first_max = datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")
            break
    return {
        "wu_status": "OK",
        "wu_max": max_temp,
        "wu_first_max_utc": first_max,
        "wu_obs_count": len(scoped),
        "wu_units": WU_META[case["station"]]["units"],
        "wu_obs_name": next((str(item.get("obs_name") or "") for item in scoped if item.get("obs_name")), ""),
    }


def gamma_event(slug: str, *, refresh: bool) -> dict[str, Any] | None:
    url = f"https://gamma-api.polymarket.com/events?slug={quote(slug)}"
    raw_path = RAW / "gamma" / f"{slug}.json"
    payload = fetch_json(url, raw_path, refresh=refresh)
    if isinstance(payload, list) and payload and isinstance(payload[0], dict):
        return payload[0]
    return None


def token_pair(market: dict[str, Any]) -> tuple[str, str]:
    value = market.get("clobTokenIds")
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            value = []
    if isinstance(value, list) and len(value) >= 2:
        return str(value[0]), str(value[1])
    return "", ""


def parse_market_range(label: str) -> tuple[float | None, float | None, str]:
    text = label.replace("°", "").replace(",", " ").strip()
    text = re.sub(r"(?<=\d)\s*[-–—]\s*(?=\d)", " ", text)
    lower = text.lower()
    numbers = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", text)]
    if not numbers:
        return None, None, "unknown"
    if "below" in lower or "or less" in lower or "≤" in text:
        return None, numbers[0], "below"
    if "higher" in lower or "or more" in lower or "≥" in text:
        return numbers[0], None, "higher"
    if len(numbers) >= 2:
        return numbers[0], numbers[1], "range"
    return numbers[0], numbers[0], "exact"


def temp_in_range(temp: float, low: float | None, high: float | None) -> bool:
    if low is None and high is not None:
        return temp <= high
    if low is not None and high is None:
        return temp >= low
    if low is not None and high is not None:
        if low == high:
            return int(round(temp)) == int(round(low))
        return low <= temp <= high
    return False


def winner_market(event: dict[str, Any] | None, temp: float | None) -> dict[str, Any]:
    if event is None:
        return {"market_status": "NO_EVENT"}
    if temp is None:
        return {"market_status": "NO_TEMP"}
    matches = []
    for market in event.get("markets") or []:
        if not isinstance(market, dict):
            continue
        label = str(market.get("groupItemTitle") or market.get("question") or "")
        low, high, kind = parse_market_range(label)
        if temp_in_range(float(temp), low, high):
            yes, no = token_pair(market)
            matches.append(
                {
                    "market_status": "OK",
                    "winner_label": label,
                    "winner_low": low if low is not None else "",
                    "winner_high": high if high is not None else "",
                    "winner_kind": kind,
                    "winner_yes_token": yes,
                    "winner_no_token": no,
                }
            )
    if not matches:
        return {"market_status": "NO_WINNER_MARKET"}
    exact = [row for row in matches if row.get("winner_kind") in {"exact", "range"}]
    return exact[0] if exact else matches[0]


def price_history(token: str, start: datetime, end: datetime, *, refresh: bool) -> list[dict[str, Any]]:
    if not token:
        return []
    url = (
        "https://clob.polymarket.com/prices-history?"
        f"market={quote(token)}&startTs={int(start.timestamp())}&endTs={int(end.timestamp())}&fidelity=1"
    )
    raw_path = RAW / "price_history" / f"{token[:18]}_{int(start.timestamp())}_{int(end.timestamp())}.json"
    payload = fetch_json(url, raw_path, refresh=refresh)
    if isinstance(payload, dict) and isinstance(payload.get("history"), list):
        rows = [row for row in payload["history"] if isinstance(row, dict)]
        return sorted(rows, key=lambda row: int(row.get("t") or 0))
    return []


def price_at_or_after(rows: list[dict[str, Any]], when: datetime) -> dict[str, Any] | None:
    target = int(when.timestamp())
    after = [row for row in rows if int(row.get("t") or 0) >= target and fnum(row.get("p")) is not None]
    if after:
        return after[0]
    before = [row for row in rows if int(row.get("t") or 0) < target and fnum(row.get("p")) is not None]
    return before[-1] if before else None


def first_cross(rows: list[dict[str, Any]], *, after: datetime, threshold: float) -> dict[str, Any] | None:
    after_ts = int(after.timestamp())
    for row in rows:
        ts = int(row.get("t") or 0)
        price = fnum(row.get("p"))
        if ts < after_ts or price is None:
            continue
        if price >= threshold:
            return row
    return None


def fmt_ts(ts: Any) -> str:
    number = fnum(ts)
    if number is None:
        return ""
    return datetime.fromtimestamp(number, timezone.utc).isoformat(timespec="seconds")


def local_time(case: dict[str, str], iso_value: str) -> str:
    if not iso_value:
        return ""
    dt = datetime.fromisoformat(iso_value)
    return dt.astimezone(ZoneInfo(WU_META[case["station"]]["timezone"])).isoformat(timespec="seconds")


def delay_minutes(start_iso: str, end_iso: str) -> float | None:
    if not start_iso or not end_iso:
        return None
    start = datetime.fromisoformat(start_iso)
    end = datetime.fromisoformat(end_iso)
    return round((end - start).total_seconds() / 60.0, 2)


def classify_delay(lag: float | None, price_at_print: float | None) -> str:
    if lag is None:
        return "no_lock_seen"
    if price_at_print is not None and price_at_print >= 0.90:
        return "market_already_locked"
    if lag <= 2.5:
        return "very_short_lag"
    if lag <= 10:
        return "tradable_if_automated"
    if lag <= 60:
        return "visible_lag"
    return "long_visible_lag"


def build_case(case: dict[str, str], *, refresh: bool) -> dict[str, Any]:
    wu = summarize_wu(case, refresh=refresh)
    event = gamma_event(case["slug"], refresh=refresh)
    winner = winner_market(event, fnum(wu.get("wu_max")))
    anchor_iso = str(wu.get("wu_first_max_utc") or "")
    if not anchor_iso or winner.get("market_status") != "OK":
        return {
            **case,
            **wu,
            **winner,
            "status": winner.get("market_status") or wu.get("wu_status") or "NO_DATA",
        }
    anchor = datetime.fromisoformat(anchor_iso)
    start = anchor - timedelta(hours=8)
    end = anchor + timedelta(hours=10)
    rows = price_history(str(winner.get("winner_yes_token") or ""), start, end, refresh=refresh)
    at_print = price_at_or_after(rows, anchor)
    lock = first_cross(rows, after=anchor, threshold=0.90)
    lock_iso = fmt_ts(lock.get("t")) if lock else ""
    lag = delay_minutes(anchor_iso, lock_iso)
    price_print = fnum(at_print.get("p")) if at_print else None
    return {
        **case,
        **wu,
        **winner,
        "wu_first_max_local": local_time(case, anchor_iso),
        "winner_price_at_wu": price_print if price_print is not None else "",
        "winner_lock_utc": lock_iso,
        "winner_lock_local": local_time(case, lock_iso),
        "market_lag_min": lag if lag is not None else "",
        "status": classify_delay(lag, price_print),
        "price_points": len(rows),
    }


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "city",
        "station",
        "date",
        "slug",
        "wu_status",
        "wu_max",
        "wu_units",
        "wu_first_max_utc",
        "wu_first_max_local",
        "winner_label",
        "winner_kind",
        "winner_price_at_wu",
        "winner_lock_utc",
        "winner_lock_local",
        "market_lag_min",
        "status",
        "price_points",
        "wu_obs_count",
        "wu_obs_name",
        "market_status",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def render_md(rows: list[dict[str, Any]], week_start: date, week_end: date) -> str:
    verified = [row for row in rows if row.get("status") not in {"NO_EVENT", "NO_TEMP", "NO_WINNER_MARKET", "NO_DATA"}]
    counts = Counter(str(row.get("status", "")) for row in rows)
    lagged = [row for row in verified if fnum(row.get("market_lag_min")) is not None]
    cheap = [row for row in verified if (fnum(row.get("winner_price_at_wu")) or 999) <= 0.20]
    lines = [
        f"# Weekly Weather Delay Backtest - {DATE}",
        "",
        f"Период: `{week_start.isoformat()}` - `{week_end.isoformat()}`.",
        "",
        "Смысл: без скринов сопоставить официальный WU-максимум и историю цены Polymarket.",
        "",
        f"- generated UTC: `{now_utc()}`",
        f"- рынков проверено: `{len(rows)}`",
        f"- с рассчитанной задержкой: `{len(lagged)}`",
        f"- winner стоил до 20c в момент WU: `{len(cheap)}`",
        "",
        "## Статусы",
        "",
    ]
    for status, count in counts.most_common():
        lines.append(f"- `{status}`: `{count}`")

    lines.extend(["", "## Таблица", ""])
    if not rows:
        lines.append("Нет рынков для проверки.")
    else:
        lines.append("| Город | Дата | WU max | Winner | Цена в момент WU | Рынок догнал | Задержка | Вывод |")
        lines.append("|---|---|---:|---|---:|---|---:|---|")
        for row in rows:
            lag = row.get("market_lag_min")
            lag_text = "" if lag == "" else f"{lag} мин"
            lines.append(
                "| {city} | {date} | {max_temp} | {winner} | {price} | {lock} | {lag} | {status} |".format(
                    city=row.get("city", ""),
                    date=row.get("date", ""),
                    max_temp=row.get("wu_max", ""),
                    winner=row.get("winner_label", ""),
                    price=cents_text(row.get("winner_price_at_wu", "")),
                    lock=row.get("winner_lock_local", "") or row.get("winner_lock_utc", ""),
                    lag=lag_text,
                    status=row.get("status", ""),
                )
            )

    lines.extend(
        [
            "",
            "## Что Это Значит",
            "",
            "- `very_short_lag`: руками почти не взять, нужен сторож 30-60 секунд.",
            "- `tradable_if_automated`: можно ловить автоматикой, руками риск опоздать.",
            "- `visible_lag` / `long_visible_lag`: лучшая зона для обучения и paper.",
            "- `market_already_locked`: рынок всё понял до или почти в момент WU, edge нет.",
            "- `no_lock_seen`: не хватило истории цены или рынок не закрылся в окне.",
            "",
            "Файлы:",
            "",
            f"- `{OUT_CSV}`",
            f"- `{OUT_JSON}`",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Backtest WU-to-Polymarket market delays for this week.")
    parser.add_argument("--week-start", default="2026-06-29")
    parser.add_argument("--week-end", default="2026-07-02")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    week_start = date.fromisoformat(args.week_start)
    week_end = date.fromisoformat(args.week_end)
    cases = cases_for_week(week_start, week_end)
    rows = [build_case(case, refresh=bool(args.refresh)) for case in cases]
    write_csv(OUT_CSV, rows)
    write_json(
        OUT_JSON,
        {
            "generated_at_utc": now_utc(),
            "week_start": week_start.isoformat(),
            "week_end": week_end.isoformat(),
            "rows": rows,
        },
    )
    OUT_MD.write_text(render_md(rows, week_start, week_end), encoding="utf-8")
    print(OUT_CSV)
    print(OUT_MD)
    print(OUT_JSON)


if __name__ == "__main__":
    main()
