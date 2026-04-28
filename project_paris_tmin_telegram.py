from __future__ import annotations

"""
ARCH_TAG: live-support
ARCH_ROLE: Telegram-only Paris Tmin night card formatter.

The card is read-only and TRADING-PILOT by design.  It reads shadow/nightly
Paris Tmin artifacts and must not affect /par, Tmax truth, alert routing, or
market execution.
"""

import csv
import json
from datetime import date, datetime, time, timedelta, timezone
from io import StringIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from project_paris_tmin_market import normalize_tmin_market_label


PARIS_TMIN_ARCHIVE_PATH = Path("reports/analysis/paris_tmin_archive.csv")
PARIS_TMIN_NIGHTLY_LOG_PATH = Path("reports/analysis/paris_tmin_nightly_log.csv")
PARIS_TMIN_SETTLEMENT_VERIFICATION_PATH = Path("reports/analysis/paris_tmin_settlement_verification.csv")
PARIS_TMIN_MARKET_ODDS_HISTORY_PATH = Path("reports/analysis/paris_tmin_market_odds_history.csv")
PARIS_TMIN_SERIES_EVENTS_PATH = Path("data/night_markets/paris/raw/polymarket_paris_tmin_series_events.json")
LFPB_RAW_ARCHIVE_PATH = Path("data/night_markets/paris/raw/lfpb_iem_asos_2023-01-01_2026-04-25.csv")
LFPB_LIVE_ARCHIVE_PATH = Path("data/night_markets/paris/raw/lfpb_iem_asos_2026-04-25_2026-04-26_live.csv")

FORECAST_CUTOFF_UTC = time(20, 45)
DAWN_CUTOFF_UTC = time(6, 20)
CLOSEOUT_CUTOFF_UTC = time(12, 0)
PARIS_TZ = ZoneInfo("Europe/Paris")
OPERATOR_TZ = ZoneInfo("Europe/Kiev")


def build_paris_tmin_telegram_card(
    repo_root: Optional[Path] = None,
    *,
    now_utc: Optional[datetime] = None,
    log_request: bool = False,
) -> str:
    root = repo_root or Path(".")
    now = _as_utc(now_utc or datetime.now(timezone.utc))
    archive_rows = _load_csv_rows(root / PARIS_TMIN_ARCHIVE_PATH)
    if not archive_rows:
        return "⚠️ Paris Tmin: данные временно недоступны. Попробуй позже."

    card_context, target_date = determine_paris_tmin_card_context(now)
    target_row = _row_by_date(archive_rows, target_date)
    latest_row = _latest_archive_row(archive_rows, target_date)
    row = target_row or latest_row or {}
    market_event = _event_for_date(_load_series_events(root / PARIS_TMIN_SERIES_EVENTS_PATH), target_date)
    settlement_count, settlement_target = _settlement_progress(root / PARIS_TMIN_SETTLEMENT_VERIFICATION_PATH)
    edge_count = _edge_progress(root / PARIS_TMIN_MARKET_ODDS_HISTORY_PATH)

    if log_request:
        append_paris_tmin_card_request_log(
            root,
            now_utc=now,
            card_context=card_context,
            target_date=target_date,
            row=row,
        )

    has_target_observation = bool(target_row and _safe_float(target_row.get("tmin_c")) is not None)
    if card_context == "closeout":
        return _build_paris_tmin_closeout_card_v2(
            root=root,
            target_date=target_date,
            row=row,
            market_event=market_event,
            settlement_count=settlement_count,
            settlement_target=settlement_target,
            edge_count=edge_count,
            has_target_observation=has_target_observation,
        )

    title_label = _night_label(target_date, card_context)
    phase_label = {"forecast": "ПРОГНОЗ", "in_progress": "В ПРОЦЕССЕ", "closeout": "CLOSEOUT"}[card_context]
    scene = _scene_tag(row, has_target_observation=has_target_observation)
    top_market = _top_market_buckets(market_event)
    top_market_text = _format_top_market(top_market)
    current_status_block = _current_status_block(
        root=root,
        now_utc=now,
        target_date=target_date,
        card_context=card_context,
        target_row=target_row,
        row=row,
        market_event=market_event,
    )

    fact_line = ""
    if card_context == "closeout" and has_target_observation:
        fact_line = f"\nTmin факт: {_fmt_temp(row.get('tmin_c'))} (bucket {row.get('tmin_bucket', 'н/д')})"

    card = [
        f"🌙 Paris Tmin — {title_label} [{phase_label}]",
        "⚠️ TRADING-PILOT",
        "",
        f"🌙 НОЧНАЯ СЦЕНА: {scene}",
        fact_line.strip(),
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "СЕЙЧАС И ДАННЫЕ",
        current_status_block,
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "ОБРАЗ НОЧИ",
        _night_image(row, card_context=card_context, has_target_observation=has_target_observation),
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "ЧТО ДВИГАЕТ НОЧЬ",
        f"☁️ Облака: {_cloud_role(row)}",
        f"💨 Ветер: {_wind_role(row)}",
        f"💧 Влага: {_moisture_role(row)}",
        f"🌆 UHI: LFPB — settlement, LFPG/CDG только support.",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "РАДИАЦИОННОЕ ОХЛАЖДЕНИЕ",
        f"Режим: {_radiation_mode(row)}",
        f"RCP: {_fmt_rcp(row.get('rcp_c'))} (от вечернего до Tmin)",
        f"Час пика холода: {_cold_peak_time(row)}",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "СЦЕНАРИЙ TMIN",
        f"🌡️ База: {_fmt_temp(row.get('tmin_c'))} | Риск вниз: {_downside_risk(row)}",
        f"Старт вечером: {_fmt_temp(row.get('temp_start_utc_c'))} → Tmin к рассвету.",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "ГЛАВНЫЙ КОНФЛИКТ",
        f"⚠️ {_main_conflict(row, card_context=card_context, has_target_observation=has_target_observation)}",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "МОДЕЛИ И РЫНОК",
        "📊 GFS: н/д live | ECMWF: shadow-primary по калибровке",
        "💹 Рынок (топ-3 корзины):",
        top_market_text,
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "HUMAN TAKE",
        f"🧊 {_human_weather_take(row, card_context=card_context, has_target_observation=has_target_observation)}",
        f"👀 {_human_edge_take(edge_count=edge_count)}",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        f"⚠️ TRADING-PILOT: не торговать агрессивно. Settlement: WU/LFPB — верификация {settlement_count}/{settlement_target}; edge gate {edge_count}/10.",
    ]
    return "\n".join(line for line in card if line != "") + "\n"


def _build_paris_tmin_closeout_card_v2(
    *,
    root: Path,
    target_date: str,
    row: Dict[str, Any],
    market_event: Dict[str, Any],
    settlement_count: int,
    settlement_target: int,
    edge_count: int,
    has_target_observation: bool,
) -> str:
    title_label = _night_label(target_date, "closeout")
    actual_bucket = str(row.get("tmin_bucket") or "").strip()
    actual_tmin = _fmt_temp(row.get("tmin_c")) if has_target_observation else "н/д"
    scene = _closeout_scene_tag(row, has_target_observation=has_target_observation)
    start_market = _start_market_buckets(root / PARIS_TMIN_MARKET_ODDS_HISTORY_PATH, target_date)
    final_bucket, final_price = _final_market_bucket(market_event, preferred_bucket=actual_bucket)
    settlement_row = _settlement_row_for_date(root / PARIS_TMIN_SETTLEMENT_VERIFICATION_PATH, target_date)
    winning_bucket = str(settlement_row.get("market_bucket_won") or final_bucket or actual_bucket or "н/д").strip()
    market_final_line = _format_final_market_line(final_bucket, final_price)

    card = [
        f"🌙 Paris Tmin — {title_label} [CLOSEOUT]",
        "⚠️ TRADING-PILOT",
        "",
        f"🌙 НОЧНАЯ СЦЕНА: {scene}",
        f"✅ Tmin факт: {actual_tmin} (bucket {actual_bucket or 'н/д'})",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "ОБРАЗ НОЧИ (факт)",
        _closeout_night_image(row, has_target_observation=has_target_observation),
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "ЧТО ДВИГАЛО НОЧЬ (факт)",
        f"☁️ Облака: {_closeout_cloud_role(row)}",
        f"💨 Ветер: {_wind_role(row)}",
        f"💧 Влага: {_moisture_role(row)}",
        "🌆 UHI: LFPB settlement, LFPG/CDG только support.",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "РАДИАЦИОННОЕ ОХЛАЖДЕНИЕ (факт)",
        f"Режим: {_radiation_mode(row)}",
        f"RCP факт: {_fmt_rcp(row.get('rcp_c'))} (от {_fmt_temp(row.get('temp_start_utc_c'))} вечером до {actual_tmin})",
        f"Час пика холода: {_cold_peak_time(row)}",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "ИТОГ КОНФЛИКТА",
        _closeout_conflict_result(row, has_target_observation=has_target_observation),
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "МОДЕЛИ И РЫНОК",
        "",
        "📊 Модели (прогноз был):",
        "GFS: н/д live | ECMWF: shadow-primary",
        f"Наша база: {actual_tmin} → факт: {actual_tmin if has_target_observation else 'н/д'}",
        "",
        "💹 Рынок на старте ночи (~22:00 UTC, CLOB):",
        _format_start_market_lines(start_market),
        "",
        "📌 Рынок финально (постфактум):",
        market_final_line,
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "SETTLEMENT",
        f"Наша реконструкция LFPB: {actual_tmin}",
        f"Winning bucket: {_bucket_label(winning_bucket)}",
        _settlement_match_line(
            row=row,
            settlement_row=settlement_row,
            actual_bucket=actual_bucket,
            final_bucket=final_bucket,
            final_price=final_price,
        ),
        f"Верификация: {settlement_count}/{settlement_target}",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        "HUMAN TAKE",
        f"🧊 {_closeout_human_weather_take(row, has_target_observation=has_target_observation)}",
        f"👀 {_closeout_human_edge_take(start_market=start_market, actual_bucket=actual_bucket, edge_count=edge_count)}",
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━",
        f"⚠️ TRADING-PILOT: settlement {settlement_count}/{settlement_target} | edge gate {edge_count}/10.",
    ]
    return "\n".join(card) + "\n"


def determine_paris_tmin_card_context(now_utc: datetime) -> Tuple[str, str]:
    now = _as_utc(now_utc)
    current_time = now.time().replace(tzinfo=None)
    if current_time < DAWN_CUTOFF_UTC:
        return "in_progress", now.date().isoformat()
    if current_time < CLOSEOUT_CUTOFF_UTC:
        return "closeout", now.date().isoformat()
    if current_time < FORECAST_CUTOFF_UTC:
        return "forecast", (now.date() + timedelta(days=1)).isoformat()
    return "in_progress", (now.date() + timedelta(days=1)).isoformat()


def append_paris_tmin_card_request_log(
    repo_root: Path,
    *,
    now_utc: datetime,
    card_context: str,
    target_date: str,
    row: Dict[str, Any],
) -> None:
    path = repo_root / PARIS_TMIN_NIGHTLY_LOG_PATH
    existing = _load_csv_rows(path)
    request_row = {
        "run_time_utc": _fmt_time(_as_utc(now_utc)),
        "target_date": target_date,
        "station": "LFPB",
        "phase": "telegram_card_request",
        "night_type": row.get("night_type", ""),
        "start_temp_c": row.get("temp_start_utc_c", ""),
        "observed_tmin_c": row.get("tmin_c", ""),
        "observed_tmin_time_local": row.get("tmin_time_local", ""),
        "rcp_c": row.get("rcp_c", ""),
        "bucket": row.get("tmin_bucket", ""),
        "settlement_contract_status": "identified_lfpb_trading_pilot",
        "model_calibration_status": "ecmwf_primary_shadow",
        "edge_action": "telegram_read_only_no_auto_trade",
        "card_requested_at": _fmt_time(_as_utc(now_utc)),
        "card_context": card_context,
    }
    rows = [*existing, request_row]
    _write_csv(path, rows)


def _load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _load_series_events(path: Path) -> List[Dict[str, Any]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(payload, list):
        return [event for event in payload if isinstance(event, dict)]
    if isinstance(payload, dict) and isinstance(payload.get("events"), list):
        return [event for event in payload["events"] if isinstance(event, dict)]
    return []


def _row_by_date(rows: Sequence[Dict[str, Any]], market_date: str) -> Dict[str, Any]:
    for row in rows:
        if str(row.get("market_date") or "") == market_date:
            return dict(row)
    return {}


def _latest_archive_row(rows: Sequence[Dict[str, Any]], target_date: str) -> Dict[str, Any]:
    dated = [row for row in rows if str(row.get("market_date") or "") <= target_date]
    if not dated:
        return dict(rows[-1]) if rows else {}
    return dict(max(dated, key=lambda row: str(row.get("market_date") or "")))


def _event_for_date(events: Sequence[Dict[str, Any]], target_date: str) -> Dict[str, Any]:
    for event in events:
        if str(event.get("eventDate") or "")[:10] == target_date:
            return dict(event)
    return {}


def _current_status_block(
    *,
    root: Path,
    now_utc: datetime,
    target_date: str,
    card_context: str,
    target_row: Dict[str, Any],
    row: Dict[str, Any],
    market_event: Dict[str, Any],
) -> str:
    now = _as_utc(now_utc)
    paris_now = now.astimezone(PARIS_TZ)
    operator_now = now.astimezone(OPERATOR_TZ)
    obs = _latest_lfpb_observation(root, now)
    window_start, window_end = _night_window_utc(target_date)
    target_tmin = _safe_float(target_row.get("tmin_c")) if target_row else None
    fallback_date = str(row.get("market_date") or "").strip()
    lines = [
        f"🕒 Сейчас: {operator_now:%H:%M} Kyiv / {paris_now:%H:%M} Paris / {now:%H:%M} UTC.",
    ]

    if obs:
        obs_age = _safe_float(obs.get("age_min"))
        obs_time = obs.get("timestamp_local") or "н/д"
        stale_note = ""
        if obs_age is not None and obs_age > 180:
            stale_note = " — устарело для текущей ночи"
        lines.append(
            f"🌡️ LFPB последнее: {_fmt_temp(obs.get('temp_c'))} в {obs_time}"
            f" ({_fmt_age(obs_age)}){stale_note}."
        )
    else:
        lines.append("🌡️ LFPB последнее: н/д — свежего airport observation в локальном архиве нет.")

    if card_context == "in_progress":
        if now < window_end:
            lines.append("📉 Tmin сейчас: ночь ещё не закрыта; минимум может обновиться до рассветного окна.")
        elif target_tmin is None:
            lines.append("📉 Tmin сейчас: ночное окно уже почти/полностью прошло, но LFPB closeout ещё не собран в архив.")
        else:
            lines.append(f"📉 Tmin сейчас: предварительно {_fmt_temp(target_tmin)}, но WU final ещё нужен для settlement.")
    elif card_context == "forecast":
        lines.append("📉 Tmin сейчас: это прогноз будущей ночи, фактического LFPB минимума ещё нет.")
    else:
        if target_tmin is None:
            lines.append("📉 Tmin факт: closeout-режим включён, но фактическая строка LFPB ещё не найдена.")
        else:
            lines.append(f"📉 Tmin факт: {_fmt_temp(target_tmin)} по LFPB-реконструкции.")

    missing = _missing_data_reasons(
        now_utc=now,
        target_date=target_date,
        target_row=target_row,
        market_event=market_event,
        latest_obs=obs,
    )
    if missing:
        lines.append("🧩 Почему не всё видно: " + "; ".join(missing) + ".")
    if fallback_date and fallback_date != target_date:
        lines.append(f"🗂️ Сценарий ниже shadow: опирается на последнюю закрытую ночь {fallback_date}, не на полный факт {target_date}.")
    return "\n".join(lines)


def _night_window_utc(target_date: str) -> Tuple[datetime, datetime]:
    try:
        end_date = date.fromisoformat(target_date)
    except ValueError:
        end_date = datetime.now(timezone.utc).date()
    start = datetime.combine(end_date - timedelta(days=1), time(22, 0), tzinfo=timezone.utc)
    end = datetime.combine(end_date, time(6, 0), tzinfo=timezone.utc)
    return start, end


def _missing_data_reasons(
    *,
    now_utc: datetime,
    target_date: str,
    target_row: Dict[str, Any],
    market_event: Dict[str, Any],
    latest_obs: Dict[str, Any],
) -> List[str]:
    window_start, window_end = _night_window_utc(target_date)
    missing: List[str] = []
    obs_time = latest_obs.get("timestamp_utc_dt") if latest_obs else None
    if not isinstance(obs_time, datetime) or obs_time < window_start:
        missing.append("нет свежего LFPB observation внутри текущего ночного окна")
    if now_utc < window_end:
        missing.append("ночное окно ещё не завершилось")
    if not target_row or _safe_float(target_row.get("tmin_c")) is None:
        missing.append("нет финальной LFPB Tmin-строки для этой даты")
    if not market_event:
        missing.append("нет текущего market event/odds среза")
    missing.append("WU final нужен для settlement-подтверждения")
    return missing


def _latest_lfpb_observation(root: Path, now_utc: datetime) -> Dict[str, Any]:
    best: Dict[str, Any] = {}
    for rel_path in (LFPB_LIVE_ARCHIVE_PATH, LFPB_RAW_ARCHIVE_PATH):
        for row in _load_recent_csv_rows(root / rel_path):
            obs = _parse_lfpb_observation_row(row, now_utc=now_utc)
            if obs:
                if not best or obs["timestamp_utc_dt"] > best["timestamp_utc_dt"]:
                    best = obs
    return best


def _load_recent_csv_rows(path: Path, *, tail_bytes: int = 2_000_000) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("rb") as handle:
        header_bytes = handle.readline()
        if not header_bytes:
            return []
        header = header_bytes.decode("utf-8", errors="replace").strip()
        handle.seek(0, 2)
        size = handle.tell()
        start = max(0, size - tail_bytes)
        handle.seek(start)
        tail = handle.read().decode("utf-8", errors="replace")
    tail_lines = tail.splitlines()
    if not tail_lines:
        return []
    # If the tail starts mid-row, discard the partial row. If it starts at the
    # file beginning, discard the duplicate header instead.
    tail_lines = tail_lines[1:]
    if not tail_lines:
        return []
    return list(csv.DictReader(StringIO(header + "\n" + "\n".join(tail_lines))))


def _parse_lfpb_observation_row(row: Dict[str, Any], *, now_utc: datetime) -> Dict[str, Any]:
    if str(row.get("station") or "").strip().upper() != "LFPB":
        return {}
    valid = str(row.get("valid") or "").strip()
    try:
        timestamp_utc = datetime.strptime(valid, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    except ValueError:
        return {}
    now = _as_utc(now_utc)
    if timestamp_utc > now:
        return {}
    temp_c = _f_to_c(row.get("tmpf"))
    if temp_c is None:
        return {}
    dew_c = _f_to_c(row.get("dwpf"))
    wind_mps = _kt_to_mps(row.get("sknt"))
    age_min = max(0.0, (now - timestamp_utc).total_seconds() / 60.0)
    return {
        "timestamp_utc_dt": timestamp_utc,
        "timestamp_utc": timestamp_utc.isoformat().replace("+00:00", "Z"),
        "timestamp_local": timestamp_utc.astimezone(PARIS_TZ).strftime("%H:%M Paris"),
        "temp_c": temp_c,
        "dewpoint_c": dew_c,
        "wind_mps": wind_mps,
        "humidity_pct": _safe_float(row.get("relh")),
        "age_min": age_min,
    }


def _top_market_buckets(event: Dict[str, Any]) -> List[Tuple[str, float]]:
    markets = event.get("markets") if isinstance(event.get("markets"), list) else []
    rows: List[Tuple[str, float]] = []
    for market in markets:
        price = _yes_price_from_market(market)
        bucket = normalize_tmin_market_label(market.get("groupItemTitle") or market.get("question") or market.get("slug"))
        if price is None or not bucket:
            continue
        rows.append((bucket, price))
    rows.sort(key=lambda item: item[1], reverse=True)
    return rows[:3]


def _format_top_market(rows: Sequence[Tuple[str, float]]) -> str:
    if not rows:
        return "  данных по рынку сейчас нет"
    return "\n".join(f"  {bucket}°C → {price * 100:.1f}%" for bucket, price in rows)


def _start_market_buckets(path: Path, target_date: str, limit: int = 3) -> List[Tuple[str, float]]:
    rows = _load_csv_rows(path)
    market_rows: List[Tuple[str, float]] = []
    for row in rows:
        if str(row.get("date") or "") != target_date:
            continue
        price = _safe_float(row.get("decision_yes_price") or row.get("night_start_yes_price"))
        bucket = str(row.get("bucket") or "").strip()
        if price is None or not bucket:
            continue
        market_rows.append((bucket, price))
    market_rows.sort(key=lambda item: item[1], reverse=True)
    return market_rows[:limit]


def _format_start_market_lines(rows: Sequence[Tuple[str, float]]) -> str:
    if not rows:
        return "  CLOB на старте: н/д"
    return "\n".join(f"  {_bucket_label(bucket)} → {price * 100:.1f}%" for bucket, price in rows)


def _final_market_bucket(event: Dict[str, Any], *, preferred_bucket: str = "") -> Tuple[str, Optional[float]]:
    markets = event.get("markets") if isinstance(event.get("markets"), list) else []
    all_rows: List[Tuple[str, float]] = []
    for market in markets:
        price = _yes_price_from_market(market)
        bucket = normalize_tmin_market_label(market.get("groupItemTitle") or market.get("question") or market.get("slug"))
        if price is None or not bucket:
            continue
        if preferred_bucket and bucket == preferred_bucket:
            return bucket, price
        all_rows.append((bucket, price))
    if not all_rows:
        return preferred_bucket, None
    all_rows.sort(key=lambda item: item[1], reverse=True)
    return all_rows[0]


def _format_final_market_line(bucket: str, price: Optional[float]) -> str:
    if not bucket or price is None:
        return "  постфактум: н/д"
    return f"  {_bucket_label(bucket)} → {price * 100:.1f}% ✅"


def _settlement_row_for_date(path: Path, target_date: str) -> Dict[str, str]:
    for row in _load_csv_rows(path):
        if str(row.get("date") or "") == target_date:
            return row
    return {}


def _settlement_match_line(
    *,
    row: Dict[str, Any],
    settlement_row: Dict[str, str],
    actual_bucket: str,
    final_bucket: str,
    final_price: Optional[float],
) -> str:
    match = str(settlement_row.get("match") or "").strip().lower()
    if match == "yes":
        delta = str(settlement_row.get("delta") or "0.0").strip() or "0.0"
        return f"Совпадение: ✅ да (delta {delta}°C)"
    if match == "no":
        delta = str(settlement_row.get("delta") or "н/д").strip() or "н/д"
        return f"Совпадение: ⚠️ дельта {delta}°C"
    if actual_bucket and final_bucket and actual_bucket == final_bucket and final_price is not None and final_price >= 0.85:
        return "Совпадение: ✅ bucket совпал по market/postfactum; WU final pending"
    if actual_bucket and final_bucket and actual_bucket != final_bucket:
        return f"Совпадение: ⚠️ LFPB bucket {actual_bucket}, рынок сейчас {final_bucket}"
    if _safe_float(row.get("tmin_c")) is not None:
        return f"Совпадение: ⏳ WU final pending; LFPB bucket {actual_bucket or 'н/д'}"
    return "Совпадение: ⏳ данных для settlement closeout пока недостаточно"


def _bucket_label(bucket: str) -> str:
    text = str(bucket or "").strip()
    if not text or text == "н/д":
        return "н/д"
    return f"{text}°C"


def _settlement_progress(path: Path) -> Tuple[int, int]:
    rows = _load_csv_rows(path)
    count = sum(1 for row in rows if row.get("match") == "yes" and str(row.get("status", "")).startswith("closed"))
    return count, 10


def _edge_progress(path: Path) -> int:
    rows = _load_csv_rows(path)
    return len({row.get("date") for row in rows if row.get("date") and row.get("usable_for_bias") == "yes"})


def _night_label(target_date: str, card_context: str) -> str:
    try:
        end_date = date.fromisoformat(target_date)
    except ValueError:
        return target_date
    start_date = end_date - timedelta(days=1)
    month = _ru_month_genitive(end_date.month)
    if start_date.month == end_date.month:
        core = f"Ночь {start_date.day}→{end_date.day} {month}"
    else:
        core = f"Ночь {start_date.day} {_ru_month_genitive(start_date.month)}→{end_date.day} {month}"
    return core


def _ru_month_genitive(month: int) -> str:
    months = {
        1: "января",
        2: "февраля",
        3: "марта",
        4: "апреля",
        5: "мая",
        6: "июня",
        7: "июля",
        8: "августа",
        9: "сентября",
        10: "октября",
        11: "ноября",
        12: "декабря",
    }
    return months.get(month, "")


def _scene_tag(row: Dict[str, Any], *, has_target_observation: bool) -> str:
    if not row:
        return "данных недостаточно"
    night_type = str(row.get("night_type") or "").lower()
    prefix = "" if has_target_observation else "shadow по последней закрытой ночи: "
    if "cloud-unknown" in night_type:
        return prefix + "радиационное охлаждение, облачность не подтверждена"
    if "cloud" in night_type:
        return prefix + "облачная крышка"
    if "clear" in night_type or "radiative" in night_type:
        return prefix + "чистое радиационное охлаждение"
    if "breezy" in night_type:
        return prefix + "ветреное перемешивание"
    if "humid" in night_type:
        return prefix + "влажная вязкая ночь"
    return prefix + "нейтральная ночь"


def _closeout_scene_tag(row: Dict[str, Any], *, has_target_observation: bool) -> str:
    if not has_target_observation:
        return "данных по факту недостаточно"
    mode = _radiation_mode(row)
    if mode == "Strong":
        return "сильное радиационное охлаждение"
    if mode == "Normal":
        return "нормальное радиационное охлаждение"
    if mode == "Limited":
        return "ограниченное охлаждение"
    if mode == "Suppressed":
        return "подавленное охлаждение"
    return _scene_tag(row, has_target_observation=has_target_observation)


def _night_image(row: Dict[str, Any], *, card_context: str, has_target_observation: bool) -> str:
    if not row:
        return "Данных по LFPB сейчас не хватает: карточка не подменяет это дневным /par."
    if card_context == "forecast" and not has_target_observation:
        return "Рынок уже можно смотреть, но фактическая LFPB-ночь ещё не закрыта. Поэтому сцена ниже — осторожная опора по последней закрытой ночи и текущему market context, без торгового подтверждения."
    if card_context == "in_progress" and not has_target_observation:
        return "Ночь уже идёт, но settlement Tmin ещё не собран. Важно дождаться LFPB closeout, чтобы не торговать по неполному холоду."
    return "Ночь читается через LFPB: температура уже дала нижнюю точку, а главный вопрос теперь — совпадёт ли WU final с нашей реконструкцией."


def _closeout_night_image(row: Dict[str, Any], *, has_target_observation: bool) -> str:
    if not row or not has_target_observation:
        return "Ночь ещё не дала достаточно LFPB-факта: описывать её как завершённую нельзя."
    rcp = _safe_float(row.get("rcp_c"))
    tmin = _fmt_temp(row.get("tmin_c"))
    start = _fmt_temp(row.get("temp_start_utc_c"))
    peak = _cold_peak_time(row).replace("~", "")
    if rcp is not None and rcp >= 8:
        return (
            f"Ночь заметно выхолаживалась: температура уверенно сползала от {start} вечером "
            f"к {tmin} ближе к рассвету. Провал был выраженным, но не рваным: холод собирался "
            f"постепенно и дошёл до нижней точки около {peak}."
        )
    if rcp is not None and rcp >= 5:
        return (
            f"Ночь прошла спокойно: воздух методично остывал от {start} вечером до {tmin}. "
            f"Нижняя точка получилась плавной, без ощущения одного резкого провала; обычная "
            f"апрельская ночь с нормальным радиационным ходом около {peak}."
        )
    if rcp is not None and rcp >= 2:
        return (
            f"Ночь остужалась с ограничением: от {start} до {tmin} воздух спустился, но глубоко "
            f"не провалился. Минимум был скорее мягкой нижней полкой, чем острым холодным ударом."
        )
    return (
        f"Ночь почти не смогла глубоко остыть: температура держалась близко к вечернему уровню "
        f"и закрылась около {tmin}. Такой closeout больше похож на удержание тепла, чем на "
        "чистый ночной провал."
    )


def _cloud_role(row: Dict[str, Any]) -> str:
    cloud = _safe_float(row.get("avg_cloud_cover_pct"))
    if cloud is None:
        return "данных недостаточно, не придумываем ясность."
    if cloud >= 70:
        return "крышка держит тепло и режет провал."
    if cloud >= 35:
        return "частично прикрывают небо, охлаждение неровное."
    return "не мешают сильному ночному выхолаживанию."


def _closeout_cloud_role(row: Dict[str, Any]) -> str:
    cloud = _safe_float(row.get("avg_cloud_cover_pct"))
    if cloud is None:
        return "данных недостаточно — не придумываем ясность."
    if cloud >= 70:
        return "по факту держали тепло и ограничили глубину провала."
    if cloud >= 35:
        return "местами прикрывали небо, поэтому охлаждение шло неровнее."
    return "серьёзной крышки не дали, ночь могла спокойно выхолаживаться."


def _wind_role(row: Dict[str, Any]) -> str:
    wind = _safe_float(row.get("avg_wind_mps"))
    if wind is None:
        return "данных недостаточно."
    if wind >= 4:
        return "перемешивает слой и не даёт воздуху резко просесть."
    if wind >= 2:
        return "умеренный, часть инверсии ломает."
    return "слабый, даёт воздуху спокойно остывать."


def _moisture_role(row: Dict[str, Any]) -> str:
    deficit = _safe_float(row.get("avg_dewpoint_deficit_c"))
    humidity = _safe_float(row.get("avg_humidity_pct"))
    if deficit is None and humidity is None:
        return "данных недостаточно."
    if deficit is not None and deficit <= 2:
        return "воздух влажный, охлаждение вязкое."
    if humidity is not None and humidity >= 90:
        return "влажность высокая, низ держится мягче."
    return "запас сухости есть, провал легче."


def _radiation_mode(row: Dict[str, Any]) -> str:
    rcp = _safe_float(row.get("rcp_c"))
    if rcp is None:
        return "данных недостаточно"
    if rcp >= 8:
        return "Strong"
    if rcp >= 5:
        return "Normal"
    if rcp >= 2:
        return "Limited"
    return "Suppressed"


def _fmt_rcp(value: Any) -> str:
    rcp = _safe_float(value)
    if rcp is None:
        return "н/д"
    return f"~{rcp:.1f}°C"


def _cold_peak_time(row: Dict[str, Any]) -> str:
    text = str(row.get("tmin_time_local") or "").strip()
    if not text:
        return "н/д"
    return f"~{text[-5:]} местного"


def _downside_risk(row: Dict[str, Any]) -> str:
    tmin = _safe_float(row.get("tmin_c"))
    if tmin is None:
        return "н/д"
    return f"{tmin - 1:.1f}°C"


def _main_conflict(row: Dict[str, Any], *, card_context: str, has_target_observation: bool) -> str:
    if not row:
        return "нет достаточных LFPB-данных, поэтому карточка остаётся read-only."
    if not has_target_observation:
        return "рынок может уже двигаться, но settlement Tmin ещё не подтверждён LFPB/WU."
    wind = _safe_float(row.get("avg_wind_mps"))
    cloud = _safe_float(row.get("avg_cloud_cover_pct"))
    if cloud is None:
        return "главный риск — неполная облачность в данных: нельзя делать вид, что ночь была идеально ясной."
    if cloud >= 60:
        return "облака держат тепло; глубокий холодный хвост без нового триггера выглядит слабее."
    if wind is not None and wind >= 4:
        return "ветер перемешивает приземный слой и ограничивает радиационный провал."
    return "если WU final совпадёт с LFPB-реконструкцией, сценарий чистый; если нет — остаёмся в pilot."


def _closeout_conflict_result(row: Dict[str, Any], *, has_target_observation: bool) -> str:
    if not row or not has_target_observation:
        return "Факт ночи ещё слабый: конфликт нельзя закрывать красивой формулировкой без LFPB closeout."
    cloud = _safe_float(row.get("avg_cloud_cover_pct"))
    wind = _safe_float(row.get("avg_wind_mps"))
    rcp = _safe_float(row.get("rcp_c"))
    rcp_text = _fmt_rcp(rcp)
    if cloud is None:
        return (
            f"Облачность ночью осталась неопределённой по данным, но итоговый RCP {rcp_text} "
            "показывает, что главный сценарий не сломался. Решали слабый ветер, сухость воздуха "
            "и фактический спуск температуры к утреннему минимуму."
        )
    if cloud >= 60:
        return (
            f"Облачная крышка по факту сработала: ночь остыла, но без глубокого хвоста. "
            f"RCP {rcp_text} выглядит как ограниченный результат, а не чистый радиационный провал."
        )
    if wind is not None and wind >= 4:
        return (
            f"Ветер по факту не дал собрать глубокую инверсию: охлаждение было, но перемешивание "
            f"срезало нижний хвост. Итоговый RCP {rcp_text} подтверждает ограниченный сценарий."
        )
    return (
        f"Главный риск не реализовался как поломка сценария: ночь спокойно дошла до своего Tmin. "
        f"Решающими стали слабый ветер, сухой запас и нормальный RCP {rcp_text}."
    )


def _human_weather_take(row: Dict[str, Any], *, card_context: str, has_target_observation: bool) -> str:
    if not row:
        return "сейчас это не погодный сигнал, а ожидание данных."
    if card_context == "closeout" and has_target_observation:
        return f"ночь закрылась около {row.get('tmin_bucket', 'н/д')}°C; это уже факт LFPB, не прогноз."
    if card_context == "in_progress":
        return "ночь ещё собирает минимум; финальный bucket нельзя объявлять заранее."
    return "предстоящую ночь читаем осторожно: сначала физика и LFPB, потом рынок."


def _human_edge_take(*, edge_count: int) -> str:
    if edge_count < 10:
        return f"edge пока только наблюдаем: market-bias history {edge_count}/10."
    return "edge можно разбирать вручную, но без автоисполнения."


def _closeout_human_weather_take(row: Dict[str, Any], *, has_target_observation: bool) -> str:
    if not row or not has_target_observation:
        return "ночь ещё не дала чистый closeout, поэтому вывод остаётся осторожным."
    bucket = row.get("tmin_bucket", "н/д")
    mode = _radiation_mode(row)
    if mode == "Strong":
        return f"ночь выжала холод заметно глубже обычного и закрылась около {bucket}°C."
    if mode == "Normal":
        return f"ночь сделала своё дело: спокойное охлаждение до {bucket}°C, без сюрпризов в обе стороны."
    if mode == "Limited":
        return f"ночь остыла, но без глубокого хвоста: {bucket}°C вышли скорее мягким низом, чем провалом."
    return f"ночь удержала тепло и закрылась около {bucket}°C без настоящего холодного хода."


def _closeout_human_edge_take(
    *,
    start_market: Sequence[Tuple[str, float]],
    actual_bucket: str,
    edge_count: int,
) -> str:
    if not start_market:
        return f"стартовый CLOB-срез для bias пока н/д; edge gate {edge_count}/10, торговать рано."
    actual_price = next((price for bucket, price in start_market if bucket == actual_bucket), None)
    if actual_price is None:
        top_bucket, top_price = start_market[0]
        return (
            f"рынок на старте сильнее держал {_bucket_label(top_bucket)} (~{top_price * 100:.0f}%), "
            f"а факт ушёл в {_bucket_label(actual_bucket)}; это полезно для bias, но gate ещё {edge_count}/10."
        )
    return (
        f"рынок на старте давал {_bucket_label(actual_bucket)} ~{actual_price * 100:.0f}% — факт совпал; "
        f"паттерн накапливается, но edge gate ещё {edge_count}/10."
    )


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


def _fmt_temp(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return "н/д"
    return f"{number:.1f}°C"


def _fmt_age(value: Any) -> str:
    minutes = _safe_float(value)
    if minutes is None:
        return "age н/д"
    if minutes < 60:
        return f"{minutes:.0f}m назад"
    hours = int(minutes // 60)
    mins = int(round(minutes % 60))
    return f"{hours}h {mins:02d}m назад"


def _f_to_c(value: Any) -> Optional[float]:
    fahrenheit = _safe_float(value)
    if fahrenheit is None:
        return None
    return (fahrenheit - 32.0) * 5.0 / 9.0


def _kt_to_mps(value: Any) -> Optional[float]:
    knots = _safe_float(value)
    if knots is None:
        return None
    return knots * 0.514444


def _fmt_time(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


__all__ = [
    "append_paris_tmin_card_request_log",
    "build_paris_tmin_telegram_card",
    "determine_paris_tmin_card_context",
]
