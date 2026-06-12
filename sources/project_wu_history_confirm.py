from __future__ import annotations

# ARCH_TAG: live
# ARCH_ROLE: Market Resolver for Weather Underground daily-history settlement-source confirmation on WU-resolved markets.

import csv
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from project_config import WU_HISTORY_API_KEY
from project_paths import runtime_file

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None


WU_HISTORY_CONFIRM_CACHE_PATH = runtime_file("wu_daily_history_confirm.json")
WU_HISTORY_API_URL = "https://api.weather.com/v3/wx/conditions/historical/dailysummary/30day"


def _iso_now_utc(now_utc: Optional[datetime] = None) -> str:
    return (now_utc or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_float(value) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _safe_int(value) -> Optional[int]:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_iso_utc(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _cfg_local_now(cfg: Dict, now_utc: Optional[datetime] = None) -> datetime:
    now_utc = now_utc or datetime.now(timezone.utc)
    tz_name = str(cfg.get("tz") or "").strip()
    if tz_name and ZoneInfo is not None:
        try:
            return now_utc.astimezone(ZoneInfo(tz_name))
        except Exception:
            pass
    return now_utc + timedelta(hours=float(cfg.get("utc_offset") or 0))


def local_date_for_cfg(cfg: Dict, now_utc: Optional[datetime] = None) -> str:
    return _cfg_local_now(cfg, now_utc).strftime("%Y-%m-%d")


def settlement_bucket(temp_c: Optional[float]) -> Optional[int]:
    if temp_c is None:
        return None
    return int(math.floor(float(temp_c) + 0.5))


def build_market_reference_point(
    station_state: Dict,
    *,
    resolution_mode: Optional[str] = None,
) -> Dict[str, object]:
    confirm_entry = station_state.get("last_wu_history_confirm") or {}
    day_max = _safe_float(station_state.get("day_max"))
    current_temp = _safe_float(
        station_state.get("wu_temp")
        or station_state.get("pws_temp")
        or station_state.get("temp_c")
    )

    if (
        str(resolution_mode or "") == "wu_daily_history_finalized"
        and bool(confirm_entry.get("source_confirmed_intraday"))
        and confirm_entry.get("source_summary_max_c") is not None
    ):
        market_max = _safe_float(confirm_entry.get("source_summary_max_c"))
        return {
            "market_reference_max_c": market_max,
            "market_reference_bucket": settlement_bucket(market_max),
            "market_reference_source": "wu_daily_history_summary",
            "market_reference_status": (
                "wu_source_finalized"
                if confirm_entry.get("finalized")
                else "wu_source_open_day"
            ),
            "market_reference_finalized": bool(confirm_entry.get("finalized")),
        }

    if day_max is not None:
        return {
            "market_reference_max_c": day_max,
            "market_reference_bucket": settlement_bucket(day_max),
            "market_reference_source": "observed_day_max",
            "market_reference_status": "observed_day_max",
            "market_reference_finalized": str(resolution_mode or "") != "wu_daily_history_finalized",
        }

    return {
        "market_reference_max_c": current_temp,
        "market_reference_bucket": settlement_bucket(current_temp),
        "market_reference_source": "current_temp_fallback",
        "market_reference_status": "current_temp_fallback",
        "market_reference_finalized": False,
    }


def should_emit_wu_source_update_alert(
    previous_bucket: Optional[int],
    previous_status: Optional[str],
    confirm_entry: Dict,
) -> bool:
    if not bool(confirm_entry.get("source_confirmed_intraday")):
        return False
    if str(confirm_entry.get("confirm_status") or "") != "current_day_summary_open":
        return False
    current_bucket = _safe_int(confirm_entry.get("source_summary_bucket"))
    current_status = str(confirm_entry.get("confirm_status") or "")
    if current_bucket is None:
        return False
    if previous_bucket is None and not previous_status:
        return False
    return current_bucket != previous_bucket or current_status != str(previous_status or "")


def build_market_reference_display(
    *,
    market_reference_max_c: Optional[float],
    market_reference_bucket: Optional[int],
    market_reference_source: Optional[str],
    market_reference_status: Optional[str],
    market_reference_finalized: bool,
    proxy_day_max_c: Optional[float] = None,
) -> Optional[Dict[str, str]]:
    if str(market_reference_source or "") != "wu_daily_history_summary":
        return None
    if market_reference_max_c is None or market_reference_bucket is None:
        return None

    summary = (
        f"Рынок смотрит на WU daily summary: сейчас там {float(market_reference_max_c):.1f}°C → "
        f"{int(market_reference_bucket)}°C."
    )

    detail = ""
    if proxy_day_max_c is not None and abs(float(proxy_day_max_c) - float(market_reference_max_c)) >= 0.5:
        delta = float(market_reference_max_c) - float(proxy_day_max_c)
        if delta > 0:
            detail = f"Это выше proxy MAX аэропорта на +{delta:.1f}°C."
        else:
            detail = f"Это ниже proxy MAX аэропорта на {delta:.1f}°C."

    if market_reference_finalized:
        status_line = "Источник уже финализирован и совпадает с settlement source."
    elif str(market_reference_status or "") == "wu_source_open_day":
        status_line = "Источник уже market-aligned, но строка дня ещё open-day и не финализирована."
    else:
        status_line = "Источник ещё не финализирован; это ориентир для рынка, а не окончательный резолв."

    return {
        "summary": summary,
        "detail": detail,
        "status_line": status_line,
    }


def requires_wu_history_confirm(cfg: Dict) -> bool:
    source_url = str(cfg.get("source_url") or "").strip().lower()
    return "wunderground.com/history/daily" in source_url


def load_wu_history_confirm_cache() -> Dict[str, Dict]:
    if not WU_HISTORY_CONFIRM_CACHE_PATH.exists():
        return {}
    try:
        payload = json.loads(WU_HISTORY_CONFIRM_CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    cache = payload.get("cities") if isinstance(payload, dict) else None
    if not isinstance(cache, dict):
        return {}
    return cache


def _write_wu_history_confirm_cache(cache: Dict[str, Dict], now_utc: Optional[datetime] = None) -> None:
    payload = {
        "generated_at_utc": _iso_now_utc(now_utc),
        "city_count": len(cache),
        "cities": cache,
    }
    WU_HISTORY_CONFIRM_CACHE_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _build_history_query_url(icao: str) -> str:
    params = {
        "apiKey": WU_HISTORY_API_KEY,
        "icaoCode": icao,
        "units": "m",
        "language": "en-US",
        "format": "json",
    }
    return f"{WU_HISTORY_API_URL}?{urlencode(params)}"


def fetch_wu_daily_history_summary(
    icao: str,
    *,
    timeout: float = 12.0,
) -> Dict:
    url = _build_history_query_url(icao)
    with urlopen(url, timeout=timeout) as response:
        raw = response.read()
    return json.loads(raw.decode("utf-8"))


def _status_reason(
    *,
    target_local_date: str,
    current_local_date: str,
    row_found: bool,
    summary_max_c: Optional[float],
    summary_min_c: Optional[float],
) -> tuple[str, str, bool, bool]:
    if not row_found:
        return (
            "row_missing",
            "в Weather Underground daily summary не найдена строка для нужной локальной даты",
            False,
            False,
        )

    if target_local_date > current_local_date:
        return (
            "future_date_unavailable",
            "локальная дата рынка ещё не открыта для settlement-source summary",
            False,
            False,
        )

    if target_local_date == current_local_date:
        if summary_max_c is None:
            return (
                "current_day_summary_pending",
                "день ещё открыт, settlement-source summary пока не показывает max",
                False,
                False,
            )
        return (
            "current_day_summary_open",
            "день ещё открыт: источник резолюции уже показывает текущий daily max, но строка ещё не финализирована",
            True,
            False,
        )

    if summary_max_c is not None and summary_min_c is not None:
        return (
            "finalized_confirmed",
            "строка предыдущей локальной даты выглядит финализированной и пригодной как settlement confirm",
            True,
            True,
        )

    if summary_max_c is not None:
        return (
            "previous_day_partial",
            "строка предыдущей локальной даты есть, но выглядит неполной; использовать как окончательный settlement confirm нельзя",
            True,
            False,
        )

    return (
        "previous_day_missing_summary",
        "строка предыдущей локальной даты не даёт usable daily max",
        False,
        False,
    )


def build_wu_history_confirm_entry(
    icao: str,
    cfg: Dict,
    payload: Dict,
    *,
    target_local_date: str,
    now_utc: Optional[datetime] = None,
) -> Dict[str, object]:
    now_utc = now_utc or datetime.now(timezone.utc)
    valid_local = list(payload.get("validTimeLocal") or [])
    valid_utc = list(payload.get("validTimeUtc") or [])
    temperature_max = list(payload.get("temperatureMax") or [])
    temperature_min = list(payload.get("temperatureMin") or [])

    row_index = None
    row_local = None
    for idx, local_value in enumerate(valid_local):
        local_text = str(local_value or "")
        if local_text[:10] == target_local_date:
            row_index = idx
            row_local = local_text
            break

    summary_max_c = None
    summary_min_c = None
    row_utc = None
    if row_index is not None:
        if row_index < len(temperature_max):
            summary_max_c = _safe_float(temperature_max[row_index])
        if row_index < len(temperature_min):
            summary_min_c = _safe_float(temperature_min[row_index])
        if row_index < len(valid_utc):
            row_utc = _safe_int(valid_utc[row_index])

    current_local_date = local_date_for_cfg(cfg, now_utc)
    confirm_status, confirm_reason, source_confirmed_intraday, finalized = _status_reason(
        target_local_date=target_local_date,
        current_local_date=current_local_date,
        row_found=row_index is not None,
        summary_max_c=summary_max_c,
        summary_min_c=summary_min_c,
    )

    return {
        "icao": icao,
        "name": cfg.get("name", icao),
        "target_local_date": target_local_date,
        "current_local_date": current_local_date,
        "row_found": row_index is not None,
        "source_row_valid_local": row_local,
        "source_row_valid_utc": row_utc,
        "source_summary_max_c": summary_max_c,
        "source_summary_min_c": summary_min_c,
        "source_summary_bucket": settlement_bucket(summary_max_c),
        "source_confirmed_intraday": bool(source_confirmed_intraday),
        "finalized": bool(finalized),
        "confirm_status": confirm_status,
        "confirm_reason": confirm_reason,
        "source_url": str(cfg.get("source_url") or ""),
        "fetched_at_utc": _iso_now_utc(now_utc),
    }


def _fetch_failure_entry(
    icao: str,
    cfg: Dict,
    *,
    target_local_date: str,
    reason: str,
    now_utc: Optional[datetime] = None,
) -> Dict[str, object]:
    now_utc = now_utc or datetime.now(timezone.utc)
    return {
        "icao": icao,
        "name": cfg.get("name", icao),
        "target_local_date": target_local_date,
        "current_local_date": local_date_for_cfg(cfg, now_utc),
        "row_found": False,
        "source_row_valid_local": None,
        "source_row_valid_utc": None,
        "source_summary_max_c": None,
        "source_summary_min_c": None,
        "source_summary_bucket": None,
        "source_confirmed_intraday": False,
        "finalized": False,
        "confirm_status": "fetch_failed",
        "confirm_reason": reason,
        "source_url": str(cfg.get("source_url") or ""),
        "fetched_at_utc": _iso_now_utc(now_utc),
    }


def _should_refresh(
    entry: Optional[Dict],
    *,
    target_local_date: str,
    now_utc: Optional[datetime] = None,
    cache_ttl_minutes: int = 15,
) -> bool:
    if not entry:
        return True
    if str(entry.get("target_local_date") or "") != str(target_local_date):
        return True
    fetched_at = _parse_iso_utc(entry.get("fetched_at_utc"))
    if fetched_at is None:
        return True
    now_utc = now_utc or datetime.now(timezone.utc)
    return (now_utc - fetched_at) > timedelta(minutes=cache_ttl_minutes)


def refresh_wu_history_confirm_cache(
    stations: Dict[str, Dict],
    state: Optional[Dict[str, Dict]] = None,
    *,
    target_date_by_icao: Optional[Dict[str, str]] = None,
    now_utc: Optional[datetime] = None,
    force_refresh: bool = False,
    cache_ttl_minutes: int = 15,
    icaos: Optional[Iterable[str]] = None,
) -> Dict[str, Dict]:
    now_utc = now_utc or datetime.now(timezone.utc)
    state = state if state is not None else {}
    cache = load_wu_history_confirm_cache()
    allowed = set(icaos) if icaos is not None else None

    for icao, cfg in stations.items():
        if allowed is not None and icao not in allowed:
            continue
        if not requires_wu_history_confirm(cfg):
            continue

        target_local_date = (
            str((target_date_by_icao or {}).get(icao) or "").strip()
            or local_date_for_cfg(cfg, now_utc)
        )
        current_entry = cache.get(icao)
        if not force_refresh and not _should_refresh(
            current_entry,
            target_local_date=target_local_date,
            now_utc=now_utc,
            cache_ttl_minutes=cache_ttl_minutes,
        ):
            if icao in state:
                state[icao]["last_wu_history_confirm"] = current_entry
            continue

        try:
            payload = fetch_wu_daily_history_summary(icao)
            entry = build_wu_history_confirm_entry(
                icao,
                cfg,
                payload,
                target_local_date=target_local_date,
                now_utc=now_utc,
            )
        except (OSError, URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
            entry = _fetch_failure_entry(
                icao,
                cfg,
                target_local_date=target_local_date,
                reason=f"WU history fetch failed: {exc}",
                now_utc=now_utc,
            )

        cache[icao] = entry
        if icao in state:
            state[icao]["last_wu_history_confirm"] = entry

    _write_wu_history_confirm_cache(cache, now_utc)
    return cache


def build_wu_resolution_audit_rows(
    stations: Dict[str, Dict],
    trade_feed_payload: Dict,
    *,
    confirm_cache: Optional[Dict[str, Dict]] = None,
    target_date_by_icao: Optional[Dict[str, str]] = None,
) -> List[Dict[str, object]]:
    confirm_cache = confirm_cache or load_wu_history_confirm_cache()
    trade_rows = {
        str(row.get("icao") or ""): row
        for row in list(trade_feed_payload.get("cities") or [])
        if row.get("icao")
    }

    rows: List[Dict[str, object]] = []
    for icao, cfg in stations.items():
        trade_row = trade_rows.get(icao, {})
        confirm_entry = confirm_cache.get(icao) or {}
        bot_day_max = _safe_float(trade_row.get("day_max"))
        bot_bucket = settlement_bucket(bot_day_max)
        source_max = _safe_float(confirm_entry.get("source_summary_max_c"))
        source_bucket = settlement_bucket(source_max)
        delta_c = None
        if bot_day_max is not None and source_max is not None:
            delta_c = round(bot_day_max - source_max, 1)

        rows.append(
            {
                "icao": icao,
                "city": cfg.get("name", icao),
                "resolution_mode": trade_row.get("resolution_mode"),
                "target_local_date": str((target_date_by_icao or {}).get(icao) or confirm_entry.get("target_local_date") or ""),
                "bot_day_max_c": bot_day_max,
                "bot_bucket": bot_bucket,
                "wu_summary_max_c": source_max,
                "wu_bucket": source_bucket,
                "delta_c": delta_c,
                "comparison_available": bool(source_max is not None),
                "bucket_mismatch": bool(
                    bot_bucket is not None and source_bucket is not None and bot_bucket != source_bucket
                ),
                "temperature_mismatch": bool(
                    bot_day_max is not None and source_max is not None and abs(bot_day_max - source_max) >= 0.5
                ),
                "wu_confirm_status": confirm_entry.get("confirm_status"),
                "wu_finalized": bool(confirm_entry.get("finalized")),
                "wu_source_confirmed_intraday": bool(confirm_entry.get("source_confirmed_intraday")),
                "resolution_guard_blocked": trade_row.get("resolution_guard_blocked"),
                "resolution_status": trade_row.get("resolution_status"),
                "resolution_guard_reason": trade_row.get("resolution_guard_reason"),
                "wu_confirm_reason": confirm_entry.get("confirm_reason"),
            }
        )

    rows.sort(key=lambda row: (not row.get("bucket_mismatch"), not row.get("temperature_mismatch"), row.get("icao")))
    return rows


def write_wu_resolution_audit_outputs(
    rows: List[Dict[str, object]],
    *,
    csv_path: Path,
    report_path: Path,
    target_label: str,
) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "icao",
        "city",
        "resolution_mode",
        "target_local_date",
        "bot_day_max_c",
        "bot_bucket",
        "wu_summary_max_c",
        "wu_bucket",
        "delta_c",
        "comparison_available",
        "bucket_mismatch",
        "temperature_mismatch",
        "wu_confirm_status",
        "wu_finalized",
        "wu_source_confirmed_intraday",
        "resolution_guard_blocked",
        "resolution_status",
        "resolution_guard_reason",
        "wu_confirm_reason",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    total = len(rows)
    wu_rows = [row for row in rows if str(row.get("resolution_mode") or "") == "wu_daily_history_finalized"]
    unavailable_rows = [row for row in wu_rows if not row.get("comparison_available")]
    bucket_mismatch = [row for row in wu_rows if row.get("bucket_mismatch")]
    temp_mismatch = [row for row in wu_rows if row.get("temperature_mismatch")]

    lines = [
        "# WU Resolution Audit",
        "",
        f"- Target market date: `{target_label}`",
        f"- Total cities: `{total}`",
        f"- WU-settled cities: `{len(wu_rows)}`",
        f"- WU comparisons available: `{len(wu_rows) - len(unavailable_rows)}`",
        f"- WU comparisons unavailable / fetch-failed: `{len(unavailable_rows)}`",
        f"- Bucket mismatches vs WU daily summary: `{len(bucket_mismatch)}`",
        f"- Temperature mismatches >= 0.5C vs WU daily summary: `{len(temp_mismatch)}`",
        "",
        "## Bucket mismatches",
    ]
    if not bucket_mismatch:
        lines.append("")
        lines.append("- None.")
    else:
        lines.append("")
        for row in bucket_mismatch:
            lines.append(
                f"- `{row['icao']}` {row['city']}: bot `{row['bot_day_max_c']}C` -> `{row['bot_bucket']}`, "
                f"WU summary `{row['wu_summary_max_c']}C` -> `{row['wu_bucket']}`; status `{row['wu_confirm_status']}`"
            )

    lines.extend(
        [
            "",
            "## WU cities with non-finalized / open-day source rows",
            "",
        ]
    )
    open_day = [row for row in wu_rows if row.get("wu_confirm_status") == "current_day_summary_open"]
    if not open_day:
        lines.append("- None.")
    else:
        for row in open_day:
            lines.append(
                f"- `{row['icao']}` {row['city']}: settlement source already shows `{row['wu_summary_max_c']}C`, "
                "but the row is still open-day and not final."
            )

    lines.extend(
        [
            "",
            "## Unavailable comparisons",
            "",
        ]
    )
    if not unavailable_rows:
        lines.append("- None.")
    else:
        for row in unavailable_rows:
            lines.append(
                f"- `{row['icao']}` {row['city']}: WU confirm unavailable (`{row['wu_confirm_status']}`) — {row['wu_confirm_reason']}"
            )

    lines.extend(
        [
            "",
            "## Safety note",
            "",
            "- Hard max / new-degree alerts for WU-settled cities should stay blocked until they are driven by this settlement-source layer, not by proxy current-temp updates.",
            "- Current-day WU summary rows are useful as source-aligned evidence, but they should not be mislabeled as finalized settlement facts.",
            "",
        ]
    )
    report_path.write_text("\n".join(lines), encoding="utf-8")
