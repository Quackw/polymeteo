#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import os
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
PM = Path("/Users/mac/Projects/polymeteo")
OUT = ROOT / "outputs"
DAY_STATE_JSON = PM / "data/day_state.json"
DAY_STATE_SHADOW_JSON = OUT / "weather_day_state_full_shadow.json"


def run_date() -> str:
    return datetime.now().astimezone().date().isoformat()


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def merge_station_state(base: Any, update: Any) -> dict[str, Any]:
    if not isinstance(base, dict):
        base = {}
    if not isinstance(update, dict):
        return dict(base)
    merged = dict(base)
    for key, value in update.items():
        if (value is None or value == "") and key in merged:
            continue
        if isinstance(value, dict) and not value and isinstance(merged.get(key), dict):
            continue
        merged[key] = value
    return merged


def merge_day_states(base: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    merged = {str(station): row for station, row in base.items() if isinstance(row, dict)}
    for station, row in update.items():
        station_key = str(station).strip().upper()
        if not station_key:
            continue
        merged[station_key] = merge_station_state(merged.get(station_key), row)
    return merged


def best_day_state_base() -> dict[str, Any]:
    current = read_json(DAY_STATE_JSON)
    shadow = read_json(DAY_STATE_SHADOW_JSON)
    if len(current) >= len(shadow) and len(current) >= 40:
        write_json(DAY_STATE_SHADOW_JSON, current)
        return current
    if shadow:
        return merge_day_states(shadow, current)
    return current


def as_float(value: Any) -> float | None:
    try:
        if value in {None, ""}:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def report_paths(date_str: str) -> dict[str, Path]:
    return {
        "hot_csv": OUT / f"weather_hot_city_watchlist_{date_str}.csv",
        "pult_csv": OUT / f"weather_live_preprint_pult_{date_str}.csv",
        "csv": OUT / f"weather_hot_weather_refresh_{date_str}.csv",
        "json": OUT / f"weather_hot_weather_refresh_{date_str}.json",
        "md": OUT / f"weather_hot_weather_refresh_{date_str}.md",
    }


def scout_score(row: dict[str, str]) -> tuple[int, str]:
    timing = row.get("market_timing_status", "")
    core = row.get("weather_core_direction", "")
    status = row.get("preprint_status", "")
    distance = as_float(row.get("distance_to_next_bucket"))
    forecast_gap = as_float(row.get("forecast_above_current"))
    remaining = as_float(row.get("remaining_gain_market"))
    next_yes = as_float(row.get("next_yes_price"))
    observed_age = as_float(row.get("observed_age_minutes_corrected"))
    quote_age = as_float(row.get("quote_age_minutes"))
    source_review = status.startswith("source_") or status == "source_lag_opportunity"

    if timing != "open_window":
        return (0, "рынок не live")
    if distance is None or next_yes is None:
        return (0, "нет расстояния или цены")
    if distance > 1.35:
        return (0, "далеко до следующего bucket")
    if next_yes > 0.45:
        return (0, "YES next уже дорогой")
    if quote_age is not None and quote_age > 5:
        return (0, "цена старая")
    if core not in {"heating_active", "stalling_watch", "stalling_avoid_upper", "unknown"}:
        return (0, "ядро не похоже на ранний прогрев")
    if forecast_gap is not None and forecast_gap < 0.25 and not source_review:
        return (0, "нет давления прогноза")
    if remaining is not None and remaining > 2.2:
        return (0, "слишком большой риск перескока")

    score = 30
    reasons: list[str] = []
    if status.startswith("preprint_"):
        score += 50
        reasons.append("уже pre-print")
    if source_review:
        score += 35
        reasons.append("source-review может быть задержкой источника")
    if observed_age is None or observed_age > 10:
        score += 25
        reasons.append("надо освежить погодный факт")
    if next_yes <= 0.02:
        score += 35
        reasons.append("YES очень дешёвый")
    elif next_yes <= 0.10:
        score += 25
        reasons.append("YES дешёвый")
    if distance <= 0.6:
        score += 25
        reasons.append("очень близко к bucket")
    elif distance <= 1.0:
        score += 15
        reasons.append("рядом с bucket")
    if forecast_gap is not None and forecast_gap >= 0.45:
        score += 15
        reasons.append("прогноз давит")
    if remaining is not None and 0.2 <= remaining <= 1.5:
        score += 10
        reasons.append("остаток прогрева рабочий")
    return (score, "; ".join(reasons) or "ранний погодный scout")


def load_refresh_rows(paths: dict[str, Path], limit: int) -> list[dict[str, str]]:
    rows = read_csv(paths["hot_csv"])
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for row in rows:
        station = str(row.get("station") or "").strip().upper()
        if not station or station in seen:
            continue
        seen.add(station)
        row = dict(row)
        row["refresh_reason"] = row.get("hot_reason", "hotlist")
        row["refresh_source"] = "hotlist"
        out.append(row)
        if len(out) >= limit:
            return out
    scout_rows: list[tuple[int, str, dict[str, str]]] = []
    for row in read_csv(paths["pult_csv"]):
        station = str(row.get("station") or "").strip().upper()
        if not station or station in seen:
            continue
        score, reason = scout_score(row)
        if score <= 0:
            continue
        scout_rows.append((score, reason, row))
    scout_rows.sort(key=lambda item: (-item[0], str(item[2].get("city", ""))))
    for score, reason, row in scout_rows:
        station = str(row.get("station") or "").strip().upper()
        if station in seen:
            continue
        seen.add(station)
        out.append(
            {
                "hot_rank": "",
                "hot_score": str(score),
                "station": station,
                "city": row.get("city", ""),
                "date": row.get("date", ""),
                "observed_age_minutes_corrected": row.get("observed_age_minutes_corrected", ""),
                "refresh_reason": reason,
                "refresh_source": "scout",
            }
        )
        if len(out) >= limit:
            break
    return out


def prepare_polymeteo() -> Any:
    os.environ.setdefault("POLYMETEO_AUTO_BOT_ENABLED", "false")
    os.environ.setdefault("POLYMETEO_LIVE_TRADING_ENABLED", "false")
    os.environ.setdefault("POLYMETEO_AUTO_BOT_NOTIFY_TELEGRAM", "false")
    os.environ.setdefault("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", "false")
    os.environ.setdefault("POLYMETEO_TELEGRAM_LISTENER_ENABLED", "false")
    os.environ.setdefault("POLYMETEO_SERVER_SAFE_MODE", "collector")
    if str(PM) not in sys.path:
        sys.path.insert(0, str(PM))
    import polymeteo_unified as p  # type: ignore

    def quiet_send(*_args: Any, **_kwargs: Any) -> None:
        return None

    # Hot refresh is a data update, not an alerting path.
    p.send_city_tg = quiet_send
    if hasattr(p, "send_tg"):
        p.send_tg = quiet_send
    return p


def hydrate_saved_state(p: Any) -> None:
    saved = p.load_day_state()
    if not isinstance(saved, dict):
        return
    for station, row in saved.items():
        if station not in p.state or not isinstance(row, dict):
            continue
        for key, value in row.items():
            p.state[station][key] = value
    p._saved_day_state = saved


class StationTimeout(Exception):
    pass


def poll_with_timeout(p: Any, station: str, timeout_sec: int) -> dict[str, Any]:
    def timeout_handler(_signum: int, _frame: Any) -> None:
        raise StationTimeout(f"{station} timed out after {timeout_sec}s")

    previous = signal.signal(signal.SIGALRM, timeout_handler)
    started = time.monotonic()
    try:
        signal.alarm(timeout_sec)
        result = p.poll_station(station) or {}
        signal.alarm(0)
        if not isinstance(result, dict):
            result = {"status": "unknown", "raw_result": str(result)}
        return {
            "status": result.get("status", "ok"),
            "stage": result.get("stage", ""),
            "reason": result.get("reason", ""),
            "duration_sec": round(time.monotonic() - started, 3),
        }
    except StationTimeout as exc:
        return {
            "status": "timeout",
            "stage": "timeout",
            "reason": str(exc),
            "duration_sec": round(time.monotonic() - started, 3),
        }
    except Exception as exc:
        return {
            "status": "error",
            "stage": type(exc).__name__,
            "reason": str(exc),
            "duration_sec": round(time.monotonic() - started, 3),
        }
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def station_snapshot(day_state: dict[str, Any], station: str) -> dict[str, Any]:
    row = day_state.get(station)
    if not isinstance(row, dict):
        return {}
    metar = row.get("last_good_metar") if isinstance(row.get("last_good_metar"), dict) else {}
    qc = row.get("last_source_qc_info") if isinstance(row.get("last_source_qc_info"), dict) else {}
    return {
        "day_state_date": row.get("date", ""),
        "day_max": row.get("day_max", ""),
        "day_max_time_local": row.get("day_max_time_local", ""),
        "metar_age_min": metar.get("obs_age_min", ""),
        "metar_source": row.get("last_good_metar_source") or metar.get("source", ""),
        "wu_age_min": qc.get("wu_age_min", ""),
        "wu_present": qc.get("wu_present", ""),
        "source_quality_grade": qc.get("source_quality_grade", ""),
    }


def write_md(payload: dict[str, Any], paths: dict[str, Path]) -> None:
    lines = [
        f"# Hot Weather Refresh - {payload.get('run_date')}",
        "",
        "Быстрый погодный слой для hot-режима: обновляет факт только по горячим городам перед пультом.",
        "",
        f"- status: `{payload.get('status')}`",
        f"- generated UTC: `{payload.get('generated_at_utc')}`",
        f"- checked stations: `{payload.get('checked_count')}`",
        f"- scout stations: `{payload.get('scout_count')}`",
        f"- max stations per run: `{payload.get('max_stations')}`",
        f"- per-station timeout: `{payload.get('station_timeout_sec')}s`",
        "",
        "| # | Тип | Город | Станция | Poll | Max | METAR age | WU age | Почему |",
        "|---:|---|---|---|---|---:|---:|---:|---|",
    ]
    for row in payload.get("rows", []):
        lines.append(
            f"| {row.get('hot_rank')} | {row.get('refresh_source')} | {row.get('city')} | `{row.get('station')}` | "
            f"{row.get('poll_status')} | {row.get('day_max')} | "
            f"{row.get('metar_age_min')} | {row.get('wu_age_min')} | {row.get('refresh_reason')} |"
        )
    if not payload.get("rows"):
        lines.append("|  | Сейчас hot-городов нет |  | idle |  |  |  |")
    lines.extend(
        [
            "",
            "## Правило",
            "",
            "Если город горячий или похож на ранний scout, мы больше не ждём общий медленный цикл погоды. Сначала обновляем погодный факт, потом рынок.",
        ]
    )
    paths["md"].write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh weather facts for hot cities only.")
    parser.add_argument("--max-stations", type=int, default=7)
    parser.add_argument("--station-timeout-sec", type=int, default=25)
    parser.add_argument(
        "--total-budget-sec",
        type=int,
        default=55,
        help="Stop refreshing before the hot loop gets stale.",
    )
    args = parser.parse_args()

    started = time.monotonic()
    date_str = run_date()
    paths = report_paths(date_str)
    hot_rows = load_refresh_rows(paths, max(1, args.max_stations))
    rows: list[dict[str, Any]] = []
    status = "idle" if not hot_rows else "ok"

    if hot_rows:
        saved_before = best_day_state_base()
        p = prepare_polymeteo()
        hydrate_saved_state(p)
        for hot in hot_rows:
            elapsed = time.monotonic() - started
            if elapsed >= max(10, args.total_budget_sec):
                status = "partial" if status == "ok" else status
                rows.append(
                    {
                        "generated_at_utc": now_utc(),
                        "hot_rank": hot.get("hot_rank", ""),
                        "hot_score": hot.get("hot_score", ""),
                        "station": str(hot.get("station") or "").strip().upper(),
                        "city": hot.get("city", ""),
                        "date": hot.get("date", ""),
                        "refresh_source": hot.get("refresh_source", "hotlist"),
                        "refresh_reason": hot.get("refresh_reason", ""),
                        "pre_observed_age_minutes": hot.get("observed_age_minutes_corrected", ""),
                        "poll_status": "skipped_budget",
                        "poll_stage": "total_budget",
                        "poll_reason": f"hot refresh stopped after {round(elapsed, 1)}s",
                        "poll_duration_sec": "",
                    }
                )
                break
            station = str(hot.get("station") or "").strip().upper()
            if station not in p.STATIONS:
                poll = {
                    "status": "error",
                    "stage": "station_lookup",
                    "reason": "station not in Polymeteo registry",
                    "duration_sec": 0,
                }
            else:
                poll = poll_with_timeout(p, station, max(5, args.station_timeout_sec))
            if poll["status"] in {"error", "timeout", "failed"}:
                status = "partial" if status == "ok" else status
            rows.append(
                {
                    "generated_at_utc": now_utc(),
                    "hot_rank": hot.get("hot_rank", ""),
                    "hot_score": hot.get("hot_score", ""),
                    "station": station,
                    "city": hot.get("city", ""),
                    "date": hot.get("date", ""),
                    "refresh_source": hot.get("refresh_source", "hotlist"),
                    "refresh_reason": hot.get("refresh_reason", ""),
                    "pre_observed_age_minutes": hot.get("observed_age_minutes_corrected", ""),
                    "poll_status": poll.get("status", ""),
                    "poll_stage": poll.get("stage", ""),
                    "poll_reason": poll.get("reason", ""),
                    "poll_duration_sec": poll.get("duration_sec", ""),
                }
            )

        # Save the partial hot update into a scratch file first. Polymeteo's
        # save_day_state() writes only stations touched by this short process;
        # writing that directly to the canonical file creates a brief bad read
        # window. The canonical day_state only receives the merged full snapshot.
        try:
            scratch_day_state = OUT / f".hot_day_state_partial_{os.getpid()}.json"
            write_json(scratch_day_state, saved_before)
            original_day_state_file = getattr(p, "DAY_STATE_FILE", None)
            p.DAY_STATE_FILE = scratch_day_state
            p.save_day_state()
            saved_after = read_json(scratch_day_state)
            if original_day_state_file is not None:
                p.DAY_STATE_FILE = original_day_state_file
            if isinstance(saved_before, dict) and isinstance(saved_after, dict):
                merged = merge_day_states(saved_before, saved_after)
                write_json(DAY_STATE_JSON, merged)
                if len(merged) >= 40:
                    write_json(DAY_STATE_SHADOW_JSON, merged)
            try:
                scratch_day_state.unlink(missing_ok=True)
            except Exception:
                pass
        except Exception as exc:
            if "original_day_state_file" in locals() and original_day_state_file is not None:
                p.DAY_STATE_FILE = original_day_state_file
            status = "partial"
            rows.append(
                {
                    "generated_at_utc": now_utc(),
                    "hot_rank": "",
                    "hot_score": "",
                    "station": "_save_day_state",
                    "city": "",
                    "date": date_str,
                    "pre_observed_age_minutes": "",
                    "poll_status": "error",
                    "poll_stage": type(exc).__name__,
                    "poll_reason": str(exc),
                    "poll_duration_sec": "",
                }
            )

    day_state = best_day_state_base()
    enriched: list[dict[str, Any]] = []
    for row in rows:
        snap = station_snapshot(day_state, str(row.get("station") or ""))
        combined = dict(row)
        combined.update(snap)
        post_age = as_float(snap.get("metar_age_min"))
        pre_age = as_float(row.get("pre_observed_age_minutes"))
        combined["age_improved"] = (
            "yes" if pre_age is not None and post_age is not None and post_age < pre_age else "no"
        )
        enriched.append(combined)

    fields = [
        "generated_at_utc",
        "hot_rank",
        "hot_score",
        "station",
        "city",
        "date",
        "refresh_source",
        "refresh_reason",
        "pre_observed_age_minutes",
        "poll_status",
        "poll_stage",
        "poll_reason",
        "poll_duration_sec",
        "day_state_date",
        "day_max",
        "day_max_time_local",
        "metar_age_min",
        "metar_source",
        "wu_age_min",
        "wu_present",
        "source_quality_grade",
        "age_improved",
    ]
    payload = {
        "schema_version": 1,
        "run_date": date_str,
        "generated_at_utc": now_utc(),
        "status": status,
        "checked_count": len(enriched),
        "scout_count": sum(1 for row in enriched if row.get("refresh_source") == "scout"),
        "max_stations": args.max_stations,
        "station_timeout_sec": args.station_timeout_sec,
        "total_budget_sec": args.total_budget_sec,
        "rows": enriched,
    }
    write_csv(paths["csv"], enriched, fields)
    write_json(paths["json"], payload)
    write_md(payload, paths)
    print(json.dumps(payload, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
