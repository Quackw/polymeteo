#!/usr/bin/env python3
from __future__ import annotations

import ast
import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from wu_registry import WU_META as CENTRAL_WU_META


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
OUT = ROOT / "outputs"
DATE = datetime.now().astimezone().date().isoformat()

OFFICIAL_CSV = OUT / f"polymarket_official_source_check_{DATE}.csv"
WU_WATCH_CSV = OUT / f"weather_peak_shift_wu_watch_{DATE}.csv"
SOURCE_LAG_CSV = OUT / f"weather_all_city_source_lag_radar_{DATE}.csv"

OUT_MD = OUT / f"weather_wu_system_audit_{DATE}.md"
OUT_CSV = OUT / f"weather_wu_system_audit_{DATE}.csv"
OUT_JSON = OUT / f"weather_wu_system_audit_{DATE}.json"

SCRIPTS = {
    "peak_shift_wu_watch": ROOT / "work/probe_peak_shift_wu_watch.py",
    "weekly_delay_backtest": ROOT / "work/build_weekly_delay_backtest.py",
    "source_lag_suspects_wu_web": ROOT / "work/probe_source_lag_suspects_wu_web.py",
}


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


def extract_wu_meta(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    if "from wu_registry import WU_META" in text:
        return CENTRAL_WU_META
    tree = ast.parse(text)
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "WU_META":
                    return ast.literal_eval(node.value)
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "WU_META":
            return ast.literal_eval(node.value)
    return {}


def row_index(rows: list[dict[str, str]], key: str = "station") -> dict[str, dict[str, str]]:
    return {row.get(key, ""): row for row in rows if row.get(key)}


def row_index_by_station_date(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    return {
        (row.get("station", ""), row.get("date", "")): row
        for row in rows
        if row.get("station") and row.get("date")
    }


def main() -> None:
    official_rows = read_csv(OFFICIAL_CSV)
    wu_official = {
        row.get("station", ""): row
        for row in official_rows
        if row.get("official_provider") == "Wunderground" and row.get("station")
    }
    watch_rows = read_csv(WU_WATCH_CSV)
    watch_by_key = row_index_by_station_date(watch_rows)
    watch_by_station = row_index(watch_rows)
    source_lag_by_key = row_index_by_station_date(read_csv(SOURCE_LAG_CSV))
    script_meta = {name: extract_wu_meta(path) for name, path in SCRIPTS.items()}

    audit_rows: list[dict[str, Any]] = []
    for station, official in sorted(wu_official.items()):
        key = (station, official.get("date", ""))
        exact_watch = watch_by_key.get(key, {})
        station_watch = watch_by_station.get(station, {})
        watch = exact_watch or station_watch
        lag = source_lag_by_key.get(key, {})
        official_date = official.get("date", "")
        watch_date = watch.get("date", "")
        official_date_match = "yes" if watch and watch_date == official_date else "no" if watch else ""
        script_coverage = {
            name: "yes" if station in meta else "no"
            for name, meta in script_meta.items()
        }
        risk = "ok"
        action = "keep"
        if script_coverage.get("peak_shift_wu_watch") == "no":
            risk = "coverage_gap"
            action = "add_or_route_to_wu_watch"
        if watch and official_date_match == "no":
            risk = "official_date_mismatch"
            action = "refresh_official_source_check"
        if lag.get("source_lag_status") in {"source_lag_suspect", "bucket_conflict_review"}:
            risk = "active_source_conflict"
            action = "check_wu_before_any_money"
        if lag.get("source_lag_status") == "possible_source_noise":
            risk = "possible_source_noise"
            action = "trust_market_leader_as_lesson_no_money"
        if watch.get("wu_watch_status") == "wu_missing":
            risk = "wu_pending_or_missing"
            action = "wait_or_check_wu_payload"
        if watch.get("wu_watch_status") in {"official_shift_early_gap", "official_shift_missed_locked"}:
            risk = "wu_shift_seen"
            action = "paper_or_lesson_only"

        audit_rows.append(
            {
                "station": station,
                "date": official.get("date", ""),
                "watch_date": watch_date,
                "official_date_match": official_date_match,
                "city": official.get("city", ""),
                "official_provider": official.get("official_provider", ""),
                "official_resolution_station": official.get("official_resolution_station", ""),
                "peak_shift_wu_watch_meta": script_coverage.get("peak_shift_wu_watch", "no"),
                "weekly_delay_backtest_meta": script_coverage.get("weekly_delay_backtest", "no"),
                "source_lag_suspects_wu_web_meta": script_coverage.get("source_lag_suspects_wu_web", "no"),
                "current_wu_watch_status": watch.get("wu_watch_status", "not_checked"),
                "live_bucket": watch.get("live_bucket", lag.get("live_bucket", "")),
                "wu_bucket": watch.get("wu_bucket", ""),
                "market_receiver_bucket": watch.get("market_receiver_bucket", lag.get("market_receiver_bucket", "")),
                "source_lag_status": lag.get("source_lag_status", ""),
                "source_lag_reason": lag.get("reason", ""),
                "risk": risk,
                "action": action,
            }
        )

    fields = [
        "station",
        "date",
        "watch_date",
        "official_date_match",
        "city",
        "official_provider",
        "official_resolution_station",
        "peak_shift_wu_watch_meta",
        "weekly_delay_backtest_meta",
        "source_lag_suspects_wu_web_meta",
        "current_wu_watch_status",
        "live_bucket",
        "wu_bucket",
        "market_receiver_bucket",
        "source_lag_status",
        "source_lag_reason",
        "risk",
        "action",
    ]
    write_csv(OUT_CSV, audit_rows, fields)

    script_summary = {}
    official_set = set(wu_official)
    for name, meta in script_meta.items():
        stations = set(meta)
        script_summary[name] = {
            "meta_count": len(stations),
            "missing_official_wu_count": len(official_set - stations),
            "missing_official_wu": sorted(official_set - stations),
            "extra_count": len(stations - official_set),
            "extra": sorted(stations - official_set),
        }

    payload = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "official_wu_count": len(wu_official),
        "current_wu_watch_checked_count": len({key for key in watch_by_key if key in {(s, r.get("date", "")) for s, r in wu_official.items()}}),
        "current_wu_watch_station_checked_count": len(set(wu_official) & set(watch_by_station)),
        "risk_counts": dict(Counter(row["risk"] for row in audit_rows)),
        "official_date_mismatch_count": sum(1 for row in audit_rows if row.get("official_date_match") == "no"),
        "watch_status_counts": dict(Counter(row["current_wu_watch_status"] for row in audit_rows)),
        "script_summary": script_summary,
        "rows": audit_rows,
    }
    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    coverage_gaps = [row for row in audit_rows if row["risk"] == "coverage_gap"]
    conflicts = [row for row in audit_rows if row["risk"] == "active_source_conflict"]
    shifts = [row for row in audit_rows if row["risk"] == "wu_shift_seen"]
    date_mismatches = [row for row in audit_rows if row.get("official_date_match") == "no"]

    lines = [
        f"# WU System Audit - {DATE}",
        "",
        "Смысл: проверить все места, где Wunderground влияет на решение.",
        "",
        f"- generated UTC: `{payload['generated_at_utc']}`",
        f"- WU markets from Polymarket source-check: `{payload['official_wu_count']}`",
        f"- exact date checked by current peak WU watch: `{payload['current_wu_watch_checked_count']}`",
        f"- station checked by current peak WU watch: `{payload['current_wu_watch_station_checked_count']}`",
        f"- official/live date mismatch: `{payload['official_date_mismatch_count']}`",
        "",
        "## Главный Итог",
        "",
        f"- Полный WU-реестр есть в `weekly_delay_backtest`: `{script_summary['weekly_delay_backtest']['meta_count']}` городов.",
        f"- Текущий WU-сторож берёт общий реестр: `{script_summary['peak_shift_wu_watch']['meta_count']}` городов.",
        f"- `source_lag_suspects_wu_web` тоже берёт общий реестр: `{script_summary['source_lag_suspects_wu_web']['meta_count']}` городов.",
        "",
        "## Риски",
        "",
    ]
    for risk, count in Counter(row["risk"] for row in audit_rows).most_common():
        lines.append(f"- `{risk}`: `{count}`")
    lines.extend(["", "## WU Shift Сейчас", ""])
    if not shifts:
        lines.append("Сейчас активных WU-shift строк нет.")
    else:
        lines.append("| Город | Live | WU | Рынок | Статус |")
        lines.append("|---|---:|---:|---:|---|")
        for row in shifts[:20]:
            lines.append(
                f"| {row['city']} | {row['live_bucket']} | {row['wu_bucket']} | "
                f"{row['market_receiver_bucket']} | {row['current_wu_watch_status']} |"
            )
    lines.extend(["", "## Active Source Conflicts", ""])
    if not conflicts:
        lines.append("Активных source-conflict по WU сейчас нет.")
    else:
        lines.append("| Город | Live | Рынок | Причина |")
        lines.append("|---|---:|---:|---|")
        for row in conflicts[:20]:
            lines.append(
                f"| {row['city']} | {row['live_bucket']} | {row['market_receiver_bucket']} | {row['source_lag_reason']} |"
            )
    lines.extend(["", "## Date Mismatch", ""])
    if not date_mismatches:
        lines.append("Официальная дата и живая дата совпадают.")
    else:
        lines.append("| Город | Official | Watch | Что делать |")
        lines.append("|---|---:|---:|---|")
        for row in date_mismatches[:30]:
            lines.append(f"| {row['city']} | {row['date']} | {row['watch_date']} | {row['action']} |")
    lines.extend(["", "## Coverage Gap", ""])
    if not coverage_gaps:
        lines.append("Покрытие WU-сторожа полное.")
    else:
        lines.append("| Город | Station | Что делать |")
        lines.append("|---|---|---|")
        for row in coverage_gaps[:60]:
            lines.append(f"| {row['city']} | `{row['station']}` | {row['action']} |")
    lines.extend(["", "Файлы:", "", f"- `{OUT_CSV}`", f"- `{OUT_JSON}`"])
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(OUT_MD)
    print(OUT_CSV)
    print(OUT_JSON)


if __name__ == "__main__":
    main()
