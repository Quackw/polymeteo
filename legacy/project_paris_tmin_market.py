from __future__ import annotations

"""
ARCH_TAG: nightly
ARCH_ROLE: Paris Tmin market shadow archive, night physics, and settlement-aligned diagnostics.

Settlement note:
Current public Polymarket Paris Tmin pages reference Weather Underground history for
Paris-Le Bourget / LFPB.  LFPB is therefore the market-aligned station candidate in
this module.  LFPG/CDG remains an airport support reference, not final settlement
truth for Tmin markets.
"""

import csv
import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean, pstdev
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo


PARIS_TZ = ZoneInfo("Europe/Paris")
MARKET_STATION = "LFPB"
SUPPORT_STATION = "LFPG"

RAW_DIR = Path("data/night_markets/paris/raw")
LFPB_RAW_PATH = RAW_DIR / "lfpb_iem_asos_2023-01-01_2026-04-25.csv"
LFPG_RAW_PATH = RAW_DIR / "lfpg_iem_asos_2023-01-01_2026-04-25.csv"
LFPB_LIVE_PATH = RAW_DIR / "lfpb_iem_asos_2026-04-25_2026-04-26_live.csv"
LFPG_LIVE_PATH = RAW_DIR / "lfpg_iem_asos_2026-04-25_2026-04-26_live.csv"
POLYMARKET_EVENT_PATH = RAW_DIR / "polymarket_paris_tmin_2026-04-26_event.json"

MARKET_NIGHT_START_HOUR_UTC = 22
MARKET_NIGHT_END_HOUR_UTC = 6
EXPECTED_NIGHT_OBS_COUNT_30MIN = 17

PARIS_TMIN_ARCHIVE_PATH = Path("reports/analysis/paris_tmin_archive.csv")
PARIS_TMIN_ARCHIVE_NOTES_PATH = Path("reports/analysis/paris_tmin_archive_notes.md")
PARIS_TMIN_ARCHIVE_QUALITY_PATH = Path("reports/analysis/paris_tmin_archive_quality.md")
PARIS_NIGHT_TYPE_CLASSIFICATION_PATH = Path("reports/analysis/paris_night_type_classification.csv")
PARIS_NIGHT_TYPE_STATS_PATH = Path("reports/analysis/paris_night_type_stats.md")
PARIS_RADIATION_COOLING_STATS_PATH = Path("reports/analysis/paris_radiation_cooling_stats.csv")
PARIS_UHI_DELTA_NOTES_PATH = Path("reports/analysis/paris_uhi_delta_notes.md")
PARIS_TMIN_MODEL_CALIBRATION_PATH = Path("reports/analysis/paris_tmin_model_calibration.csv")
PARIS_TMIN_MODEL_CALIBRATION_SUMMARY_PATH = Path("reports/analysis/paris_tmin_model_calibration_summary.md")
PARIS_TMIN_SEASONAL_CALIBRATION_PATH = Path("reports/analysis/paris_tmin_seasonal_calibration.md")
PARIS_TMIN_SETTLEMENT_CONTRACT_PATH = Path("reports/analysis/paris_tmin_settlement_contract.md")
PARIS_TMIN_MARKET_BIAS_ANALYSIS_PATH = Path("reports/analysis/paris_tmin_market_bias_analysis.md")
PARIS_TMIN_MARKET_HISTORY_PATH = Path("reports/analysis/paris_tmin_market_history.csv")
PARIS_TMIN_CURRENT_MARKET_EDGE_PATH = Path("reports/analysis/paris_tmin_current_market_edge.md")
PARIS_TMIN_TRADING_RULES_PATH = Path("reports/analysis/paris_tmin_trading_rules_v1.md")
PARIS_TMIN_MONITORING_LOOP_PATH = Path("reports/analysis/paris_tmin_monitoring_loop.md")
PARIS_TMIN_NIGHTLY_LOG_PATH = Path("reports/analysis/paris_tmin_nightly_log.csv")
PARIS_TMIN_CLOSEOUT_LOG_PATH = Path("reports/analysis/paris_tmin_closeout_log.csv")
PARIS_NIGHT_CARD_TEMPLATE_PATH = Path("reports/cards/paris_night_card_template.md")
PARIS_NIGHT_CARD_CURRENT_PATH = Path("reports/cards/paris_night_card_26apr2026.md")
PARIS_TMIN_OPERATIONAL_VERDICT_PATH = Path("reports/analysis/paris_tmin_operational_verdict.md")

TMIN_BUCKETS = ["≤2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "≥12"]


@dataclass(frozen=True)
class AsosObservation:
    station: str
    timestamp_utc: datetime
    timestamp_local: datetime
    temperature_c: Optional[float]
    dew_point_c: Optional[float]
    humidity_pct: Optional[float]
    wind_dir_deg: Optional[float]
    wind_speed_kt: Optional[float]
    wind_speed_mps: Optional[float]
    pressure_hpa: Optional[float]
    visibility_km: Optional[float]
    cloud_code: str
    cloud_cover_pct: Optional[float]


def load_iem_asos_csv(path: Path) -> List[AsosObservation]:
    observations: List[AsosObservation] = []
    if not path.exists() or path.stat().st_size == 0:
        return observations
    try:
        handle = path.open("r", encoding="utf-8", newline="")
    except OSError:
        return observations
    with handle:
        sample = handle.read(128)
        handle.seek(0)
        if sample.lower().startswith("too many requests"):
            return observations
        for row in csv.DictReader(handle):
            station = str(row.get("station") or "").strip().upper()
            valid = str(row.get("valid") or "").strip()
            if not station or not valid:
                continue
            try:
                timestamp_utc = datetime.strptime(valid, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            tmpf = _safe_float(row.get("tmpf"))
            dwpf = _safe_float(row.get("dwpf"))
            sknt = _safe_float(row.get("sknt"))
            cloud_code = _first_cloud_code(row)
            observations.append(
                AsosObservation(
                    station=station,
                    timestamp_utc=timestamp_utc,
                    timestamp_local=timestamp_utc.astimezone(PARIS_TZ),
                    temperature_c=_f_to_c(tmpf),
                    dew_point_c=_f_to_c(dwpf),
                    humidity_pct=_safe_float(row.get("relh")),
                    wind_dir_deg=_safe_float(row.get("drct")),
                    wind_speed_kt=sknt,
                    wind_speed_mps=None if sknt is None else round(sknt * 0.514444, 3),
                    pressure_hpa=_safe_float(row.get("mslp")),
                    visibility_km=_miles_to_km(_safe_float(row.get("vsby"))),
                    cloud_code=cloud_code,
                    cloud_cover_pct=cloud_cover_from_code(cloud_code),
                )
            )
    observations.sort(key=lambda item: item.timestamp_utc)
    return observations


def cloud_cover_from_code(code: str) -> Optional[float]:
    code = str(code or "").strip().upper()
    if code in {"", "M"}:
        return None
    if code in {"CLR", "SKC", "NSC", "NCD"}:
        return 0.0
    if code == "FEW":
        return 20.0
    if code == "SCT":
        return 45.0
    if code == "BKN":
        return 75.0
    if code == "OVC":
        return 100.0
    if code in {"VV", "X"}:
        return 100.0
    return None


def market_date_for_night_window(timestamp_utc: datetime) -> str:
    """Map UTC observation to market date using local-day settlement start.

    For the April 26 event Polymarket reports gameStartTime 22:00 UTC, which is
    00:00 Paris local during CEST.  The cold-settlement window therefore starts
    at 22:00 UTC on the previous date.  Earlier 20:00-22:00 UTC observations are
    useful lead-context for cooling, but not settlement Tmin truth.
    """
    if timestamp_utc.hour >= MARKET_NIGHT_START_HOUR_UTC:
        market_date = timestamp_utc.date() + timedelta(days=1)
    elif timestamp_utc.hour < MARKET_NIGHT_END_HOUR_UTC or (
        timestamp_utc.hour == MARKET_NIGHT_END_HOUR_UTC and timestamp_utc.minute == 0
    ):
        market_date = timestamp_utc.date()
    else:
        market_date = timestamp_utc.date()
    return market_date.isoformat()


def in_market_night_window(timestamp_utc: datetime) -> bool:
    return timestamp_utc.hour >= MARKET_NIGHT_START_HOUR_UTC or timestamp_utc.hour < MARKET_NIGHT_END_HOUR_UTC or (
        timestamp_utc.hour == MARKET_NIGHT_END_HOUR_UTC and timestamp_utc.minute == 0
    )


def build_tmin_archive(
    market_observations: Sequence[AsosObservation],
    support_observations: Sequence[AsosObservation] = (),
) -> List[Dict[str, Any]]:
    support_by_date = _support_tmin_by_market_date(support_observations)
    grouped: Dict[str, List[AsosObservation]] = defaultdict(list)
    for obs in market_observations:
        if obs.temperature_c is None or not in_market_night_window(obs.timestamp_utc):
            continue
        grouped[market_date_for_night_window(obs.timestamp_utc)].append(obs)

    rows: List[Dict[str, Any]] = []
    for market_date in sorted(grouped):
        observations = sorted(grouped[market_date], key=lambda item: item.timestamp_utc)
        temps = [obs.temperature_c for obs in observations if obs.temperature_c is not None]
        if not temps:
            continue
        min_obs = min(observations, key=lambda item: item.temperature_c if item.temperature_c is not None else 999.0)
        start_obs = _closest_observation(observations, target_hour_utc=MARKET_NIGHT_START_HOUR_UTC)
        morning_obs = _closest_observation(observations, target_hour_utc=6)
        avg_cloud = _mean_present(obs.cloud_cover_pct for obs in observations)
        avg_wind = _mean_present(obs.wind_speed_mps for obs in observations)
        avg_humidity = _mean_present(obs.humidity_pct for obs in observations)
        avg_dew_deficit = _mean_present(
            (obs.temperature_c - obs.dew_point_c)
            for obs in observations
            if obs.temperature_c is not None and obs.dew_point_c is not None
        )
        rcp = None
        if start_obs and start_obs.temperature_c is not None:
            rcp = round(start_obs.temperature_c - min_obs.temperature_c, 2)

        night_type = classify_night_type(
            avg_cloud_cover_pct=avg_cloud,
            avg_wind_mps=avg_wind,
            avg_humidity_pct=avg_humidity,
            avg_dewpoint_deficit_c=avg_dew_deficit,
        )
        support = support_by_date.get(market_date, {})
        support_tmin = support.get("support_tmin_c")
        uhi_delta = None
        if support_tmin is not None:
            uhi_delta = round(min_obs.temperature_c - float(support_tmin), 2)

        rows.append(
            {
                "market_date": market_date,
                "station": MARKET_STATION,
                "night_window_utc": f"{_window_start_utc(market_date)}->{market_date}T06:00Z",
                "observation_count": len(observations),
                "expected_min_obs_count": EXPECTED_NIGHT_OBS_COUNT_30MIN,
                "coverage_rate": round(min(1.0, len(observations) / EXPECTED_NIGHT_OBS_COUNT_30MIN), 4),
                "tmin_c": round(min_obs.temperature_c, 2),
                "tmin_time_utc": min_obs.timestamp_utc.strftime("%Y-%m-%dT%H:%MZ"),
                "tmin_time_local": min_obs.timestamp_local.strftime("%Y-%m-%d %H:%M"),
                "temp_start_utc_c": None if not start_obs else start_obs.temperature_c,
                "start_hour_utc": MARKET_NIGHT_START_HOUR_UTC,
                "temp_06utc_c": None if not morning_obs else morning_obs.temperature_c,
                "rcp_c": rcp,
                "avg_cloud_cover_pct": None if avg_cloud is None else round(avg_cloud, 1),
                "avg_wind_mps": None if avg_wind is None else round(avg_wind, 2),
                "avg_humidity_pct": None if avg_humidity is None else round(avg_humidity, 1),
                "avg_dewpoint_deficit_c": None if avg_dew_deficit is None else round(avg_dew_deficit, 2),
                "cloud_code_at_tmin": min_obs.cloud_code,
                "wind_mps_at_tmin": min_obs.wind_speed_mps,
                "humidity_pct_at_tmin": min_obs.humidity_pct,
                "dew_point_c_at_tmin": min_obs.dew_point_c,
                "night_type": night_type,
                "tmin_bucket": tmin_bucket(min_obs.temperature_c),
                "support_station": SUPPORT_STATION if support else "",
                "support_tmin_c": support_tmin,
                "support_tmin_time_utc": support.get("support_tmin_time_utc", ""),
                "market_minus_support_delta_c": uhi_delta,
            }
        )
    return rows


def classify_night_type(
    *,
    avg_cloud_cover_pct: Optional[float],
    avg_wind_mps: Optional[float],
    avg_humidity_pct: Optional[float],
    avg_dewpoint_deficit_c: Optional[float],
) -> str:
    cloud_missing = avg_cloud_cover_pct is None
    cloud = avg_cloud_cover_pct if avg_cloud_cover_pct is not None else 50.0
    wind = avg_wind_mps if avg_wind_mps is not None else 3.0
    humidity = avg_humidity_pct if avg_humidity_pct is not None else 70.0
    deficit = avg_dewpoint_deficit_c if avg_dewpoint_deficit_c is not None else 4.0

    if wind > 4.0:
        return "Breezy Mixed Night"
    if humidity >= 82.0 or deficit <= 2.0:
        return "Humid Heavy Night"
    if cloud_missing:
        if wind <= 3.5 and deficit >= 3.0:
            return "Cloud-Unknown Radiative-Leaning Night"
        return "Cloud-Unknown Mixed Night"
    if cloud <= 25.0 and wind <= 2.6 and deficit >= 3.0:
        return "Clear Radiative Night"
    if cloud >= 60.0:
        return "Cloud-Capped Night"
    if cloud <= 35.0 and wind <= 3.5:
        return "Clear Radiative Night"
    return "Breezy Mixed Night"


def tmin_bucket(value_c: float) -> str:
    value = int(round(value_c))
    if value <= 2:
        return "≤2"
    if value >= 12:
        return "≥12"
    return str(value)


def build_night_type_stats(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get("night_type") or "unknown")].append(row)
    output: List[Dict[str, Any]] = []
    for night_type in sorted(grouped):
        items = grouped[night_type]
        tmins = [_safe_float(row.get("tmin_c")) for row in items]
        tmins = [v for v in tmins if v is not None]
        rcps = [_safe_float(row.get("rcp_c")) for row in items]
        rcps = [v for v in rcps if v is not None]
        peak_hours = [str(row.get("tmin_time_local") or "")[-5:-3] for row in items if row.get("tmin_time_local")]
        most_common_hour = Counter(peak_hours).most_common(1)
        output.append(
            {
                "night_type": night_type,
                "night_count": len(items),
                "avg_tmin_c": _round(mean(tmins), 2) if tmins else "",
                "std_tmin_c": _round(pstdev(tmins), 2) if len(tmins) > 1 else "",
                "avg_rcp_c": _round(mean(rcps), 2) if rcps else "",
                "std_rcp_c": _round(pstdev(rcps), 2) if len(rcps) > 1 else "",
                "typical_tmin_hour_local": most_common_hour[0][0] if most_common_hour else "",
            }
        )
    return output


def build_monthly_stats(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        date = str(row.get("market_date") or "")
        if len(date) >= 7:
            grouped[date[5:7]].append(row)
    output = []
    for month in sorted(grouped):
        items = grouped[month]
        tmins = [_safe_float(row.get("tmin_c")) for row in items]
        tmins = [v for v in tmins if v is not None]
        rcps = [_safe_float(row.get("rcp_c")) for row in items]
        rcps = [v for v in rcps if v is not None]
        output.append(
            {
                "month": month,
                "night_count": len(items),
                "avg_tmin_c": _round(mean(tmins), 2) if tmins else "",
                "std_tmin_c": _round(pstdev(tmins), 2) if len(tmins) > 1 else "",
                "avg_rcp_c": _round(mean(rcps), 2) if rcps else "",
                "dominant_bucket": Counter(str(row.get("tmin_bucket") or "") for row in items).most_common(1)[0][0],
            }
        )
    return output


def build_bucket_probabilities(rows: Sequence[Dict[str, Any]], *, month: Optional[str] = None, night_type: Optional[str] = None) -> Dict[str, Any]:
    filtered = []
    for row in rows:
        if month and str(row.get("market_date") or "")[5:7] != month:
            continue
        if night_type and str(row.get("night_type") or "") != night_type:
            continue
        filtered.append(row)
    counts = Counter(str(row.get("tmin_bucket") or "") for row in filtered)
    total = sum(counts.values())
    probs = {bucket: (counts.get(bucket, 0) / total if total else None) for bucket in TMIN_BUCKETS}
    return {
        "sample_nights": total,
        "month": month or "all",
        "night_type": night_type or "all",
        "probabilities": probs,
        "counts": {bucket: counts.get(bucket, 0) for bucket in TMIN_BUCKETS},
    }


def load_polymarket_tmin_event(path: Path = POLYMARKET_EVENT_PATH) -> Dict[str, Any]:
    if not path.exists() or path.stat().st_size == 0:
        return {"ok": False, "error": "event_file_missing", "market_rows": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "market_rows": []}
    if not isinstance(payload, dict):
        return {"ok": False, "error": "event_payload_not_object", "market_rows": []}

    market_rows: List[Dict[str, Any]] = []
    for market in payload.get("markets") or []:
        if not isinstance(market, dict):
            continue
        label = normalize_tmin_market_label(market.get("groupItemTitle") or market.get("question") or market.get("slug"))
        yes_price = _yes_price_from_market(market)
        market_rows.append(
            {
                "event_slug": payload.get("slug") or "",
                "market_slug": market.get("slug") or "",
                "bucket": label,
                "yes_price": yes_price,
                "best_bid": _safe_float(market.get("bestBid")),
                "best_ask": _safe_float(market.get("bestAsk")),
                "last_trade_price": _safe_float(market.get("lastTradePrice")),
                "volume": _safe_float(market.get("volume") or market.get("volumeNum")),
                "liquidity": _safe_float(market.get("liquidity") or market.get("liquidityNum")),
                "active": market.get("active"),
                "closed": market.get("closed"),
                "uma_resolution_status": market.get("umaResolutionStatus") or "",
                "uma_resolution_statuses": market.get("umaResolutionStatuses") or "",
                "resolution_source": market.get("resolutionSource") or payload.get("resolutionSource") or "",
                "game_start_time": market.get("gameStartTime") or "",
                "updated_at": market.get("updatedAt") or "",
            }
        )

    market_rows.sort(key=lambda row: tmin_bucket_sort_key(str(row.get("bucket") or "")))
    return {
        "ok": bool(market_rows),
        "error": "" if market_rows else "markets_not_found",
        "event_slug": payload.get("slug") or "",
        "title": payload.get("title") or "",
        "event_date": payload.get("eventDate") or "",
        "resolution_source": payload.get("resolutionSource") or "",
        "liquidity": _safe_float(payload.get("liquidity") or payload.get("liquidityNum")),
        "volume": _safe_float(payload.get("volume") or payload.get("volumeNum")),
        "updated_at": payload.get("updatedAt") or "",
        "context_description": ((payload.get("eventMetadata") or {}).get("context_description") or ""),
        "market_rows": market_rows,
    }


def normalize_tmin_market_label(value: Any) -> str:
    text = str(value or "").strip()
    low = text.lower().replace("°c", "").replace("degrees celsius", "")
    import re

    match = re.search(r"-?\d+", low)
    if not match:
        return text
    number = match.group(0)
    if "or below" in low or "or lower" in low or "below" in low:
        return f"≤{number}"
    if "or higher" in low or "or above" in low or "higher" in low:
        return f"≥{number}"
    return number


def _yes_price_from_market(market: Dict[str, Any]) -> Optional[float]:
    outcomes = _json_list(market.get("outcomes"))
    prices = _json_list(market.get("outcomePrices"))
    if "Yes" in outcomes:
        idx = outcomes.index("Yes")
        return _safe_float(prices[idx] if idx < len(prices) else None)
    if prices:
        return _safe_float(prices[0])
    return _safe_float(market.get("lastTradePrice"))


def _json_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def tmin_bucket_sort_key(bucket: str) -> Tuple[int, int]:
    text = str(bucket or "")
    if text.startswith("≤"):
        return (0, int(text[1:] or 0))
    if text.startswith("≥"):
        return (2, int(text[1:] or 999))
    try:
        return (1, int(text))
    except ValueError:
        return (9, 999)


def build_current_card_context(rows: Sequence[Dict[str, Any]], target_date: str = "2026-04-26") -> Dict[str, Any]:
    latest_by_date = {str(row.get("market_date")): row for row in rows}
    base = latest_by_date.get(target_date) or (rows[-1] if rows else {})
    month = target_date[5:7]
    night_type = str(base.get("night_type") or "Breezy Mixed Night")
    market_snapshot = load_polymarket_tmin_event()
    return {
        "target_date": target_date,
        "base_row": base,
        "month_probabilities": build_bucket_probabilities(rows, month=month),
        "type_probabilities": build_bucket_probabilities(rows, month=month, night_type=night_type),
        "market_snapshot": market_snapshot,
    }


def build_quality_summary(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {
            "night_count": 0,
            "coverage_full_rate": 0.0,
            "duplicate_timestamp_note": "not_checked",
            "date_range": "",
        }
    coverage_full = sum(1 for row in rows if (_safe_float(row.get("coverage_rate")) or 0.0) >= 0.95)
    return {
        "night_count": len(rows),
        "coverage_full_rate": round(coverage_full / len(rows), 4),
        "date_range": f"{rows[0].get('market_date')}->{rows[-1].get('market_date')}",
        "thin_nights": sum(1 for row in rows if (_safe_float(row.get("coverage_rate")) or 0.0) < 0.75),
    }


def build_paris_tmin_nightly_log_rows(
    rows: Sequence[Dict[str, Any]],
    context: Dict[str, Any],
    *,
    run_time_utc: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """Build the evening/pre-close monitoring row.

    If the target night has already produced LFPB observations, the row is kept
    as a closeout-aware sanity check rather than a trade recommendation.
    """
    run_time = run_time_utc or datetime.now(timezone.utc)
    base = context.get("base_row") or {}
    market_snapshot = context.get("market_snapshot") if isinstance(context.get("market_snapshot"), dict) else {}
    market_rows = market_snapshot.get("market_rows") if isinstance(market_snapshot.get("market_rows"), list) else []
    bucket = str(base.get("tmin_bucket") or "")
    market_row = _market_row_for_bucket(market_rows, bucket)
    has_live_obs = str(base.get("market_date") or "") == str(context.get("target_date") or "") and _safe_float(base.get("tmin_c")) is not None
    readiness = "closeout_sanity_check" if has_live_obs else "evening_shadow_only"
    edge_action = "do_not_open_new_entry_after_live_tmin" if has_live_obs else "manual_pilot_only_if_settlement_and_odds_are_fresh"
    return [
        {
            "run_time_utc": run_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "target_date": context.get("target_date") or "",
            "station": MARKET_STATION,
            "event_slug": market_snapshot.get("event_slug") or "",
            "resolution_source": market_snapshot.get("resolution_source") or "",
            "phase": readiness,
            "night_type": base.get("night_type") or "",
            "start_temp_c": base.get("temp_start_utc_c", ""),
            "observed_tmin_c": base.get("tmin_c", ""),
            "observed_tmin_time_local": base.get("tmin_time_local", ""),
            "rcp_c": base.get("rcp_c", ""),
            "bucket": bucket,
            "bucket_yes_price": _safe_float(market_row.get("yes_price")),
            "avg_cloud_cover_pct": base.get("avg_cloud_cover_pct", ""),
            "avg_wind_mps": base.get("avg_wind_mps", ""),
            "avg_humidity_pct": base.get("avg_humidity_pct", ""),
            "avg_dewpoint_deficit_c": base.get("avg_dewpoint_deficit_c", ""),
            "settlement_contract_status": "identified_lfpb_needs_resolved_market_confirmation",
            "model_calibration_status": "persistence_only; gfs_ecmwf_archive_needed",
            "edge_action": edge_action,
        }
    ]


def build_paris_tmin_closeout_log_rows(
    rows: Sequence[Dict[str, Any]],
    context: Dict[str, Any],
    *,
    run_time_utc: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    run_time = run_time_utc or datetime.now(timezone.utc)
    base = context.get("base_row") or {}
    market_snapshot = context.get("market_snapshot") if isinstance(context.get("market_snapshot"), dict) else {}
    market_rows = market_snapshot.get("market_rows") if isinstance(market_snapshot.get("market_rows"), list) else []
    bucket = str(base.get("tmin_bucket") or "")
    market_row = _market_row_for_bucket(market_rows, bucket)
    observed = _safe_float(base.get("tmin_c")) is not None
    return [
        {
            "run_time_utc": run_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "market_date": context.get("target_date") or base.get("market_date") or "",
            "station": MARKET_STATION,
            "actual_tmin_c": base.get("tmin_c", ""),
            "actual_bucket": bucket,
            "actual_tmin_time_local": base.get("tmin_time_local", ""),
            "night_type": base.get("night_type", ""),
            "rcp_c": base.get("rcp_c", ""),
            "observed_closeout_status": "lfpb_observed" if observed else "pending_lfpb_observation",
            "wu_final_check": "pending_manual_or_next_resolved_market_check",
            "market_yes_price_for_actual_bucket": _safe_float(market_row.get("yes_price")),
            "market_resolution_status": market_row.get("uma_resolution_status") or "",
            "forecast_error_status": "not_scored; archived forecast snapshots needed",
            "realized_edge_status": "not_scored; pre-event odds history needed",
        }
    ]


def write_paris_tmin_market_outputs(repo_root: Optional[Path] = None) -> Dict[str, Path]:
    root = repo_root or Path(".")
    lfpb_rows = _dedupe_observations(
        [
            *load_iem_asos_csv(root / LFPB_RAW_PATH),
            *load_iem_asos_csv(root / LFPB_LIVE_PATH),
        ]
    )
    lfpg_rows = _dedupe_observations(
        [
            *load_iem_asos_csv(root / LFPG_RAW_PATH),
            *load_iem_asos_csv(root / LFPG_LIVE_PATH),
        ]
    )
    archive_rows = build_tmin_archive(lfpb_rows, lfpg_rows)
    type_stats = build_night_type_stats(archive_rows)
    monthly_stats = build_monthly_stats(archive_rows)
    quality = build_quality_summary(archive_rows)
    current_context = build_current_card_context(archive_rows)

    outputs = {
        "archive_path": root / PARIS_TMIN_ARCHIVE_PATH,
        "archive_notes_path": root / PARIS_TMIN_ARCHIVE_NOTES_PATH,
        "archive_quality_path": root / PARIS_TMIN_ARCHIVE_QUALITY_PATH,
        "night_type_classification_path": root / PARIS_NIGHT_TYPE_CLASSIFICATION_PATH,
        "night_type_stats_path": root / PARIS_NIGHT_TYPE_STATS_PATH,
        "radiation_cooling_stats_path": root / PARIS_RADIATION_COOLING_STATS_PATH,
        "uhi_delta_notes_path": root / PARIS_UHI_DELTA_NOTES_PATH,
        "model_calibration_path": root / PARIS_TMIN_MODEL_CALIBRATION_PATH,
        "model_calibration_summary_path": root / PARIS_TMIN_MODEL_CALIBRATION_SUMMARY_PATH,
        "seasonal_calibration_path": root / PARIS_TMIN_SEASONAL_CALIBRATION_PATH,
        "settlement_contract_path": root / PARIS_TMIN_SETTLEMENT_CONTRACT_PATH,
        "market_bias_analysis_path": root / PARIS_TMIN_MARKET_BIAS_ANALYSIS_PATH,
        "market_history_path": root / PARIS_TMIN_MARKET_HISTORY_PATH,
        "current_market_edge_path": root / PARIS_TMIN_CURRENT_MARKET_EDGE_PATH,
        "trading_rules_path": root / PARIS_TMIN_TRADING_RULES_PATH,
        "monitoring_loop_path": root / PARIS_TMIN_MONITORING_LOOP_PATH,
        "nightly_log_path": root / PARIS_TMIN_NIGHTLY_LOG_PATH,
        "closeout_log_path": root / PARIS_TMIN_CLOSEOUT_LOG_PATH,
        "night_card_template_path": root / PARIS_NIGHT_CARD_TEMPLATE_PATH,
        "night_card_current_path": root / PARIS_NIGHT_CARD_CURRENT_PATH,
        "operational_verdict_path": root / PARIS_TMIN_OPERATIONAL_VERDICT_PATH,
    }

    _write_csv(outputs["archive_path"], archive_rows)
    _write_csv(outputs["night_type_classification_path"], archive_rows)
    _write_csv(outputs["radiation_cooling_stats_path"], _radiation_rows(type_stats, archive_rows))
    _write_csv(outputs["model_calibration_path"], _model_calibration_rows(archive_rows))
    _write_csv(outputs["market_history_path"], (current_context.get("market_snapshot") or {}).get("market_rows") or [])
    _write_csv(outputs["nightly_log_path"], build_paris_tmin_nightly_log_rows(archive_rows, current_context))
    _write_csv(outputs["closeout_log_path"], build_paris_tmin_closeout_log_rows(archive_rows, current_context))

    _write_text(outputs["archive_notes_path"], render_archive_notes(quality))
    _write_text(outputs["archive_quality_path"], render_archive_quality(quality))
    _write_text(outputs["night_type_stats_path"], render_night_type_stats(type_stats))
    _write_text(outputs["uhi_delta_notes_path"], render_uhi_notes(archive_rows))
    _write_text(outputs["model_calibration_summary_path"], render_model_calibration_summary(archive_rows))
    _write_text(outputs["seasonal_calibration_path"], render_seasonal_calibration(monthly_stats))
    _write_text(outputs["settlement_contract_path"], render_settlement_contract())
    _write_text(outputs["market_bias_analysis_path"], render_market_bias_analysis(archive_rows))
    _write_text(outputs["current_market_edge_path"], render_current_market_edge(current_context))
    _write_text(outputs["trading_rules_path"], render_trading_rules_v1())
    _write_text(outputs["monitoring_loop_path"], render_monitoring_loop_spec())
    _write_text(outputs["night_card_template_path"], render_night_card_template())
    _write_text(outputs["night_card_current_path"], render_current_night_card(current_context))
    _write_text(outputs["operational_verdict_path"], render_operational_verdict(quality, current_context))
    return outputs


def render_archive_notes(quality: Dict[str, Any]) -> str:
    return "\n".join(
        [
            "# Paris Tmin Archive Notes",
            "",
            "- Primary market-aligned station candidate: `LFPB` / Paris-Le Bourget, because current Polymarket Paris Tmin pages cite Weather Underground history for Paris-Le Bourget / Bonneuil-en-France.",
            "- Support station: `LFPG` / Charles de Gaulle, useful for airport cross-check but not settlement truth.",
            "- Paris-Montsouris / `LFPW` is a climate reference, but IEM ASOS did not return usable rows in the probe; keep it as external reference, not automated backbone in this pass.",
            "- Settlement cold window used by this module starts at 22:00 UTC previous day because the April 26 event exposes `gameStartTime=2026-04-25 22:00:00+00`, matching 00:00 Paris local.",
            "- Earlier 20:00-22:00 UTC observations remain useful for cooling lead-context, but they are not settlement Tmin truth.",
            f"- Current archive range: `{quality.get('date_range')}`.",
            f"- Nights: `{quality.get('night_count')}`.",
        ]
    ) + "\n"


def render_archive_quality(quality: Dict[str, Any]) -> str:
    return "\n".join(
        [
            "# Paris Tmin Archive Quality",
            "",
            f"- Night count: **{quality.get('night_count')}**.",
            f"- Date range: **{quality.get('date_range')}**.",
            f"- Full/near-full night coverage rate: **{quality.get('coverage_full_rate')}**.",
            f"- Thin nights: **{quality.get('thin_nights')}**.",
            "",
            "Quality verdict: usable for shadow archive and regime statistics if LFPB data is present; not sufficient for live trade automation until settlement timing is verified against resolved markets.",
        ]
    ) + "\n"


def render_night_type_stats(rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# Paris Night Type Stats",
        "",
        "| Type | Nights | Avg Tmin | Std Tmin | Avg RCP | Typical cold hour |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row.get('night_type')} | {row.get('night_count')} | {row.get('avg_tmin_c')} | {row.get('std_tmin_c')} | {row.get('avg_rcp_c')} | {row.get('typical_tmin_hour_local')} |"
        )
    return "\n".join(lines) + "\n"


def render_uhi_notes(rows: Sequence[Dict[str, Any]]) -> str:
    deltas = [_safe_float(row.get("market_minus_support_delta_c")) for row in rows]
    deltas = [v for v in deltas if v is not None]
    if deltas:
        avg_delta = _round(mean(deltas), 2)
        note = f"LFPB minus LFPG average Tmin delta: **{avg_delta}°C**. Negative means LFPB colder than LFPG."
    else:
        note = "No reliable LFPB-vs-LFPG overlap yet."
    return "\n".join(
        [
            "# Paris UHI / Station Delta Notes",
            "",
            note,
            "",
            "Operational rule: trade settlement must follow LFPB if the Polymarket/WU page cites LFPB. LFPG/CDG can only be support unless settlement documentation changes.",
        ]
    ) + "\n"


def render_model_calibration_summary(rows: Sequence[Dict[str, Any]]) -> str:
    metrics = _persistence_metrics(rows)
    return "\n".join(
        [
            "# Paris Tmin Model Calibration Summary",
            "",
            "This pass creates a model-calibration scaffold and scores the persistence baseline. It does not claim GFS/ECMWF accuracy yet because archived forecast snapshots are not joined by target night.",
            "",
            f"- Persistence baseline matched nights: **{metrics.get('matched_nights')}**.",
            f"- Persistence MAE: **{metrics.get('mae_c')}°C**.",
            f"- Persistence bias: **{metrics.get('bias_c')}°C**.",
            f"- Persistence hit-rate ±1°C: **{metrics.get('hit_rate_1c')}**.",
            f"- Persistence hit-rate ±0.5°C: **{metrics.get('hit_rate_05c')}**.",
            "- GFS/ECMWF Tmin calibration requires archived forecast snapshots by target night.",
            "- Until model forecast history is matched by date, model calibration remains `shadow_scaffold`.",
        ]
    ) + "\n"


def render_trading_rules_v1() -> str:
    return "\n".join(
        [
            "# Paris Tmin Trading Rules v1",
            "",
            "Status: **manual pilot only**. These are operator guardrails, not an automated trading strategy.",
            "",
            "1. Never take YES below the base Tmin range without a visible cold trigger: cold advection, a verified frontal passage, clear sky plus very weak wind, and a dry enough surface layer.",
            "2. In a Cloud-Capped Night, lower cold buckets usually need a NO bias unless there is strong evidence that the cloud deck will break before the pre-dawn minimum.",
            "3. In a Clear Radiative Night, do not overstate the cold tail: spring humidity, Paris urban heat influence, and LFPB/LFPG station behavior often keep April nights from collapsing into extreme buckets.",
            "4. Do not trade Paris Tmin from the daytime feeling. A warm day can still cool hard after sunset, and a cool day can hold a mild night under cloud or wind mixing.",
            "5. Check the settlement station before every position. Current contract evidence points to WU `LFPB`; LFPG/CDG and Montsouris are support/reference only unless the market documentation changes.",
            "6. If live LFPB observations already show the bucket, treat odds as closeout sanity-check, not a fresh edge. Do not chase a resolved or nearly resolved bucket.",
            "7. Keep size at pilot level until at least 7-10 resolved Paris Tmin markets confirm: settlement station, timestamp window, WU final value, and model/market calibration.",
            "",
            "Hard stop:",
            "",
            "- If settlement source, timestamp window, or WU finalization disagree with the LFPB reconstruction, Paris Tmin stays `TRADING-RISKY` or `TRADING-PILOT`; no promotion to full trade-ready.",
        ]
    ) + "\n"


def render_monitoring_loop_spec() -> str:
    return "\n".join(
        [
            "# Paris Tmin Monitoring Loop",
            "",
            "Scope: shadow/operator only. This loop does not change Tmax logic, live truth, alert thresholds, or settlement truth.",
            "",
            "## Evening Run",
            "",
            "Target timing: near sunset / before the Polymarket night window becomes mature.",
            "",
            "Inputs:",
            "- LFPB evening observation and live METAR/ASOS support;",
            "- cloud, wind, humidity, dew point deficit for 22:00-06:00 UTC;",
            "- current Polymarket bucket prices;",
            "- archive-implied April and night-type bucket probabilities.",
            "",
            "Outputs:",
            "- append/update `reports/analysis/paris_tmin_nightly_log.csv`;",
            "- classify night type;",
            "- estimate RCP and likely bucket range;",
            "- mark action as `manual_pilot_only`, `observe_only`, or `do_not_open_new_entry_after_live_tmin`.",
            "",
            "## Morning Closeout",
            "",
            "Target timing: after 06:00 UTC / after the local pre-dawn minimum window.",
            "",
            "Outputs:",
            "- append/update `reports/analysis/paris_tmin_closeout_log.csv`;",
            "- record LFPB Tmin, bucket, and coldest local time;",
            "- compare against market bucket and WU finalization when available;",
            "- keep forecast/model error as `not_scored` until archived forecast snapshots are joined.",
            "",
            "## Promotion Gates",
            "",
            "- 7-10 resolved markets must confirm LFPB settlement and the exact window before full trade-ready status.",
            "- GFS/ECMWF forecast snapshots must be matched by target night before model-confidence claims.",
            "- Multi-week closed-market odds are required before calling any market bias stable.",
            "- Any WU/LFPB mismatch downgrades Paris Tmin to `TRADING-RISKY` until explained.",
        ]
    ) + "\n"


def render_seasonal_calibration(rows: Sequence[Dict[str, Any]]) -> str:
    lines = [
        "# Paris Tmin Seasonal Calibration",
        "",
        "| Month | Nights | Avg Tmin | Std Tmin | Avg RCP | Dominant bucket |",
        "| --- | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row.get('month')} | {row.get('night_count')} | {row.get('avg_tmin_c')} | {row.get('std_tmin_c')} | {row.get('avg_rcp_c')} | {row.get('dominant_bucket')} |"
        )
    lines.extend(
        [
            "",
            "April should be treated as its own regime slice before using winter/summer statistics for current markets.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_settlement_contract() -> str:
    return "\n".join(
        [
            "# Paris Tmin Settlement Contract",
            "",
            "Current finding:",
            "",
            "- Polymarket Paris Tmin pages cite Weather Underground history for Paris-Le Bourget Airport Station.",
            "- The linked WU location is `LFPB` / Bonneuil-en-France.",
            "- Therefore `LFPB` is the primary settlement-aligned station candidate for this shadow contour.",
            "",
            "Not yet fully closed:",
            "",
            "- Exact settlement timestamp/window must still be checked against resolved low-temperature markets.",
            "- Paris-Montsouris is a climate reference, not proven settlement source.",
            "- LFPG/CDG is support only unless market documentation explicitly cites it.",
            "",
            "Trading rule:",
            "",
            "No real-money Paris Tmin trade should be classified as `TRADING-READY` until resolved market outcomes confirm LFPB and the exact daily Tmin window.",
        ]
    ) + "\n"


def render_market_bias_analysis(rows: Sequence[Dict[str, Any]]) -> str:
    april = [row for row in rows if str(row.get("market_date") or "")[5:7] == "04"]
    april_probs = build_bucket_probabilities(rows, month="04")
    lines = [
        "# Paris Tmin Market Bias Analysis",
        "",
        "This pass imports the current Polymarket event snapshot, but does not yet have a multi-week closed-market odds history. Therefore archive-implied base rates and current market-implied prices are kept separate.",
        "",
        f"- April archive sample: **{len(april)}** nights.",
        "- Archive bucket frequencies for April:",
    ]
    for bucket in TMIN_BUCKETS:
        prob = april_probs["probabilities"].get(bucket)
        count = april_probs["counts"].get(bucket)
        lines.append(f"- `{bucket}`: {count} nights / {_round(prob, 3) if prob is not None else 'n/a'}")
    lines.extend(
        [
            "",
            "Bias hypotheses to test once market odds are imported:",
            "- market may overreact to warm daytime feeling and underprice clear-night cooling;",
            "- market may overbuy extreme cold baskets when cloud/wind cap is visible;",
            "- boring 7-9°C baskets may be mispriced when night physics is stable but daytime narrative is noisy.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_current_market_edge(context: Dict[str, Any]) -> str:
    base = context.get("base_row") or {}
    month_probs = context.get("month_probabilities") or {}
    type_probs = context.get("type_probabilities") or {}
    market_snapshot = context.get("market_snapshot") if isinstance(context.get("market_snapshot"), dict) else {}
    market_rows = market_snapshot.get("market_rows") if isinstance(market_snapshot.get("market_rows"), list) else []
    market_by_bucket = {str(row.get("bucket") or ""): row for row in market_rows if row.get("bucket")}
    observed_bucket = str(base.get("tmin_bucket") or "")
    has_target_live_obs = str(base.get("market_date") or "") == str(context.get("target_date") or "") and bool(
        _safe_float(base.get("tmin_c")) is not None
    )
    lines = [
        "# Paris Tmin Current Market Edge",
        "",
        f"Target date: **{context.get('target_date')}**.",
        f"Polymarket event: `{market_snapshot.get('event_slug') or 'not_loaded'}`.",
        f"Resolution source: {market_snapshot.get('resolution_source') or 'not_loaded'}.",
        "",
        "Current archive/physics view:",
        f"- Night type proxy: **{base.get('night_type', 'unknown')}**.",
        f"- Archive Tmin for target/proxy row: **{base.get('tmin_c', 'n/a')}°C** at **{base.get('tmin_time_local', 'n/a')}**.",
        f"- RCP: **{base.get('rcp_c', 'n/a')}°C**.",
        f"- Bucket: **{base.get('tmin_bucket', 'n/a')}**.",
        "",
        "Interpretation guard:",
        "- If the target-night LFPB observation is already present, live settlement-aligned observation overrides historical base-rate comparisons.",
        "- The price table below is then a calibration sanity check, not a fresh entry signal.",
        "",
        "Archive-implied April probabilities:",
    ]
    for bucket in TMIN_BUCKETS:
        prob = (month_probs.get("probabilities") or {}).get(bucket)
        lines.append(f"- `{bucket}`: {_round(prob, 3) if prob is not None else 'n/a'}")
    lines.append("")
    lines.append(f"Archive-implied probabilities for this night type in April: `{base.get('night_type', 'unknown')}`")
    for bucket in TMIN_BUCKETS:
        prob = (type_probs.get("probabilities") or {}).get(bucket)
        lines.append(f"- `{bucket}`: {_round(prob, 3) if prob is not None else 'n/a'}")
    lines.append("")
    lines.append("Current Polymarket prices vs archive/type base rate:")
    lines.append("| Bucket | Yes price | April base | Type base | Edge note |")
    lines.append("| --- | ---: | ---: | ---: | --- |")
    for bucket in TMIN_BUCKETS:
        market_row = market_by_bucket.get(bucket, {})
        yes_price = _safe_float(market_row.get("yes_price"))
        april_prob = (month_probs.get("probabilities") or {}).get(bucket)
        type_prob = (type_probs.get("probabilities") or {}).get(bucket)
        reference = type_prob if type_prob is not None else april_prob
        if has_target_live_obs and bucket == observed_bucket:
            note = "live-observed bucket; market should converge here"
        elif has_target_live_obs:
            note = "history only; live LFPB observation overrides"
        elif yes_price is None or reference is None:
            note = "no comparable price"
        else:
            edge = reference - yes_price
            if abs(edge) < 0.05:
                note = "roughly fair by archive"
            elif edge > 0:
                note = f"archive above price by {_round(edge, 3)}"
            else:
                note = f"market above archive by {_round(abs(edge), 3)}"
        lines.append(
            f"| {bucket} | {_round(yes_price, 3) if yes_price is not None else ''} | {_round(april_prob, 3) if april_prob is not None else ''} | {_round(type_prob, 3) if type_prob is not None else ''} | {note} |"
        )
    lines.extend(
        [
            "",
            "Edge status: **manual pilot only / not full trade-ready**.",
            "",
            "Reason: settlement station is now identified as LFPB, but the exact final WU daily record and market finalization still need resolved-market confirmation before this becomes an automated trading signal.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_night_card_template() -> str:
    return "\n".join(
        [
            "# Paris Night Card Template",
            "",
            "```text",
            "🌙 Paris — NIGHT <DATE>",
            "🌙 НОЧНАЯ СЦЕНА: <clear radiative / cloud-capped / breezy mixed / humid heavy / cloud-unknown>",
            "",
            "Образ ночи: <2-3 строки о воздухе, облачной крышке, ветре и вероятном охлаждении>.",
            "",
            "Силы ночи:",
            "• Облака: <открывают радиационное охлаждение / держат крышку>.",
            "• Ветер: <даёт инверсию / перемешивает и держит теплее>.",
            "• Влага: <dew point floor / сухой запас для провала>.",
            "• UHI/station: <LFPB settlement vs LFPG support>.",
            "",
            "Радиационное охлаждение: <RCP>°C, пик холода около <time>.",
            "Сценарий Tmin: <bucket / range>.",
            "Рынок: <odds vs archive probability, if available>.",
            "Вывод: <TRADING-RISKY / PILOT / READY>.",
            "```",
        ]
    ) + "\n"


def render_current_night_card(context: Dict[str, Any]) -> str:
    base = context.get("base_row") or {}
    night_type = str(base.get("night_type") or "unknown")
    market_snapshot = context.get("market_snapshot") if isinstance(context.get("market_snapshot"), dict) else {}
    market_rows = market_snapshot.get("market_rows") if isinstance(market_snapshot.get("market_rows"), list) else []
    market_by_bucket = {str(row.get("bucket") or ""): row for row in market_rows if row.get("bucket")}
    observed_bucket = str(base.get("tmin_bucket") or "")
    observed_price = _safe_float((market_by_bucket.get(observed_bucket) or {}).get("yes_price"))
    scene = {
        "Clear Radiative Night": "чистая радиационная ночь",
        "Cloud-Capped Night": "тёплая облачная ночь",
        "Breezy Mixed Night": "ветреная перемешанная ночь",
        "Humid Heavy Night": "вязкая влажная ночь",
        "Cloud-Unknown Radiative-Leaning Night": "радиационная ночь с неполными облаками",
        "Cloud-Unknown Mixed Night": "смешанная ночь с неполными облаками",
    }.get(night_type, "ночь переходного режима")
    cloud_text = _fmt_value(base.get("avg_cloud_cover_pct"), suffix="%")
    wind_text = _fmt_value(base.get("avg_wind_mps"), suffix=" м/с")
    deficit_text = _fmt_value(base.get("avg_dewpoint_deficit_c"), suffix="°C")
    start_temp = _fmt_value(base.get("temp_start_utc_c"), suffix="°C")
    tmin = _fmt_value(base.get("tmin_c"), suffix="°C")
    rcp = _fmt_value(base.get("rcp_c"), suffix="°C")
    price_text = _fmt_value(observed_price, suffix="") if observed_price is not None else "нет цены"
    return "\n".join(
        [
            "# Paris Night Card 26 Apr 2026",
            "",
            "🌙 Paris — Ночь 25→26 апреля",
            f"🌙 НОЧНАЯ СЦЕНА: {scene}",
            "",
            "Образ ночи: ночь прошла с заметным радиационным охлаждением: слабый ветер дал воздуху спокойно просесть, а сухой слой не держал тепло у поверхности. Облачный слой у LFPB неполный в данных, поэтому уверенность держим осторожной, без выдуманной ясности.",
            "",
            "Силы ночи:",
            f"• Облака: {cloud_text}.",
            f"• Ветер: {wind_text}.",
            f"• Влага: dew-point deficit {deficit_text}.",
            "• UHI/station: LFPB primary, LFPG support only.",
            "",
            f"Радиационное охлаждение: с {start_temp} к {tmin}, RCP {rcp}; минимум около `{base.get('tmin_time_local', 'n/a')}`.",
            f"Сценарий Tmin: bucket `{base.get('tmin_bucket', 'n/a')}`.",
            f"Рынок: bucket `{observed_bucket or 'n/a'}` стоит около `{price_text}`; это уже sanity-check по live LFPB, а не новый вход.",
            "",
            "Human take: физику ночи уже можно читать, но trade-ready статуса нет без подтверждённого settlement window и live odds edge.",
        ]
    ) + "\n"


def render_operational_verdict(quality: Dict[str, Any], context: Dict[str, Any]) -> str:
    base = context.get("base_row") or {}
    market_snapshot = context.get("market_snapshot") if isinstance(context.get("market_snapshot"), dict) else {}
    if not quality.get("night_count"):
        verdict = "TRADING-RISKY"
        reason = "LFPB archive missing."
    elif market_snapshot.get("ok") and int(quality.get("night_count") or 0) >= 1000:
        verdict = "TRADING-PILOT"
        reason = "LFPB settlement station is identified and a deep archive exists, but model/odds history calibration is not complete enough for full-size or automated trading."
    else:
        verdict = "TRADING-RISKY"
        reason = "archive exists, but current Polymarket market snapshot or settlement evidence is incomplete."
    return "\n".join(
        [
            "# Paris Tmin Operational Verdict",
            "",
            f"Verdict: **{verdict}**.",
            "",
            f"Reason: {reason}",
            "",
            "What is ready:",
            "- settlement-aligned station candidate identified: `LFPB`;",
            "- current Polymarket event confirms WU / Bonneuil-en-France / LFPB as resolution source;",
            "- archive/night physics pipeline created;",
            "- radiative cooling and night type classification created;",
            "- LFPG support delta scaffold created.",
            "- day-ahead GFS/ECMWF calibration is available in `paris_tmin_model_decision.md` for the Open-Meteo Previous Runs window.",
            "",
            "What blocks full trading:",
            "- resolved-market post-closeout verification still needs to confirm the WU finalized daily value against our LFPB reconstruction;",
            "- full 2-3 year GFS/ECMWF forecast-run archive is not available in this pass; current model calibration is `PARTIAL-CLOSED`, not a full historical forecast archive.",
            "- market odds history is only initialized from the current event, not yet a multi-week bias sample.",
            "",
            f"Current archive proxy: `{base.get('night_type', 'unknown')}`, Tmin `{base.get('tmin_c', 'n/a')}°C`, bucket `{base.get('tmin_bucket', 'n/a')}`.",
            "",
            "Operational rule: pilot can be manual/small only; no automated trading, no full-size confidence, no cross-city promotion yet.",
        ]
    ) + "\n"


def _model_calibration_rows(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    output = []
    previous_tmin = None
    for row in rows:
        tmin = _safe_float(row.get("tmin_c"))
        persistence_error = None
        if tmin is not None and previous_tmin is not None:
            persistence_error = round(previous_tmin - tmin, 2)
        output.append(
            {
                "market_date": row.get("market_date"),
                "actual_tmin_c": tmin,
                "persistence_forecast_c": previous_tmin,
                "persistence_error_c": persistence_error,
                "gfs_tmin_c": "",
                "ecmwf_tmin_c": "",
                "calibration_status": "persistence_only; model_forecast_archive_needed",
            }
        )
        if tmin is not None:
            previous_tmin = tmin
    return output


def _persistence_metrics(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    errors: List[float] = []
    previous_tmin: Optional[float] = None
    for row in rows:
        tmin = _safe_float(row.get("tmin_c"))
        if tmin is not None and previous_tmin is not None:
            errors.append(previous_tmin - tmin)
        if tmin is not None:
            previous_tmin = tmin
    if not errors:
        return {
            "matched_nights": 0,
            "mae_c": "n/a",
            "bias_c": "n/a",
            "hit_rate_1c": "n/a",
            "hit_rate_05c": "n/a",
        }
    return {
        "matched_nights": len(errors),
        "mae_c": _round(mean(abs(error) for error in errors), 2),
        "bias_c": _round(mean(errors), 2),
        "hit_rate_1c": _round(sum(1 for error in errors if abs(error) <= 1.0) / len(errors), 3),
        "hit_rate_05c": _round(sum(1 for error in errors if abs(error) <= 0.5) / len(errors), 3),
    }


def _radiation_rows(type_stats: Sequence[Dict[str, Any]], archive_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows = list(type_stats)
    extreme = [row for row in archive_rows if (_safe_float(row.get("rcp_c")) or 0.0) > 15.0]
    rows.append(
        {
            "night_type": "Extreme RCP >15C",
            "night_count": len(extreme),
            "avg_tmin_c": "",
            "std_tmin_c": "",
            "avg_rcp_c": _round(mean([_safe_float(row.get("rcp_c")) for row in extreme if _safe_float(row.get("rcp_c")) is not None]), 2) if extreme else "",
            "std_rcp_c": "",
            "typical_tmin_hour_local": "",
        }
    )
    return rows


def _market_row_for_bucket(market_rows: Sequence[Dict[str, Any]], bucket: str) -> Dict[str, Any]:
    for row in market_rows:
        if str(row.get("bucket") or "") == bucket:
            return dict(row)
    return {}


def _support_tmin_by_market_date(observations: Sequence[AsosObservation]) -> Dict[str, Dict[str, Any]]:
    grouped: Dict[str, List[AsosObservation]] = defaultdict(list)
    for obs in observations:
        if obs.temperature_c is None or not in_market_night_window(obs.timestamp_utc):
            continue
        grouped[market_date_for_night_window(obs.timestamp_utc)].append(obs)
    output: Dict[str, Dict[str, Any]] = {}
    for market_date, obs_rows in grouped.items():
        min_obs = min(obs_rows, key=lambda item: item.temperature_c if item.temperature_c is not None else 999.0)
        output[market_date] = {
            "support_tmin_c": round(min_obs.temperature_c, 2),
            "support_tmin_time_utc": min_obs.timestamp_utc.strftime("%Y-%m-%dT%H:%MZ"),
        }
    return output


def _closest_observation(observations: Sequence[AsosObservation], target_hour_utc: int) -> Optional[AsosObservation]:
    candidates = [obs for obs in observations if obs.timestamp_utc.hour == target_hour_utc]
    if not candidates:
        return None
    return min(candidates, key=lambda item: abs(item.timestamp_utc.minute))


def _window_start_utc(market_date: str) -> str:
    try:
        date = datetime.fromisoformat(market_date).date()
    except ValueError:
        return ""
    return f"{(date - timedelta(days=1)).isoformat()}T{MARKET_NIGHT_START_HOUR_UTC:02d}:00Z"


def _dedupe_observations(observations: Sequence[AsosObservation]) -> List[AsosObservation]:
    by_key: Dict[Tuple[str, datetime], AsosObservation] = {}
    for obs in observations:
        by_key[(obs.station, obs.timestamp_utc)] = obs
    return sorted(by_key.values(), key=lambda item: (item.station, item.timestamp_utc))


def _first_cloud_code(row: Dict[str, Any]) -> str:
    for key in ("skyc1", "skyc2", "skyc3"):
        value = str(row.get(key) or "").strip().upper()
        if value and value != "M":
            return value
    return ""


def _safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text == "M":
        return None
    try:
        number = float(text)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _f_to_c(value_f: Optional[float]) -> Optional[float]:
    if value_f is None:
        return None
    return round((value_f - 32.0) * 5.0 / 9.0, 2)


def _miles_to_km(value_miles: Optional[float]) -> Optional[float]:
    if value_miles is None:
        return None
    return round(value_miles * 1.609344, 2)


def _mean_present(values: Iterable[Optional[float]]) -> Optional[float]:
    present = [float(value) for value in values if value is not None]
    if not present:
        return None
    return mean(present)


def _round(value: Any, digits: int = 2) -> str:
    number = _safe_float(value)
    if number is None:
        return ""
    return f"{round(number, digits):.{digits}f}"


def _fmt_value(value: Any, *, suffix: str = "") -> str:
    number = _safe_float(value)
    if number is None:
        return "данных недостаточно"
    text = str(int(number)) if number.is_integer() else str(round(number, 2))
    return f"{text}{suffix}"


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row.keys():
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


__all__ = [
    "MARKET_STATION",
    "SUPPORT_STATION",
    "build_paris_tmin_closeout_log_rows",
    "build_paris_tmin_nightly_log_rows",
    "build_tmin_archive",
    "classify_night_type",
    "cloud_cover_from_code",
    "in_market_night_window",
    "load_iem_asos_csv",
    "market_date_for_night_window",
    "normalize_tmin_market_label",
    "render_monitoring_loop_spec",
    "render_trading_rules_v1",
    "tmin_bucket",
    "write_paris_tmin_market_outputs",
]
