#!/usr/bin/env python3
"""Build a paper-only learning board from compact causal position cards."""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any


def number(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def atomic_json(path: Path, value: Any) -> None:
    pending = path.with_suffix(path.suffix + ".next")
    with pending.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")
    os.replace(pending, path)


def atomic_text(path: Path, value: str) -> None:
    pending = path.with_suffix(path.suffix + ".next")
    pending.write_text(value, encoding="utf-8")
    os.replace(pending, path)


def scenario(weather: dict[str, Any]) -> str:
    cloud = str(weather.get("cloud_cover_category") or "unknown_cloud")
    phase = str(weather.get("temperature_phase") or "unknown_phase")
    phenomena = weather.get("phenomena") if isinstance(weather.get("phenomena"), list) else []
    rain = "rain" if any(
        "RA" in str(item).upper() or "SH" in str(item).upper()
        for item in phenomena
    ) else "dry"
    wind = number(weather.get("wind_speed_knots")) or 0.0
    wind_band = "calm" if wind < 6 else "breeze" if wind < 14 else "windy"
    return f"{phase} | {cloud} | {rain} | {wind_band}"


def best_visible_exit(position: dict[str, Any]) -> float | None:
    compact = number(position.get("best_visible_exit_net_proceeds_usd"))
    if compact is not None:
        return compact
    best = None
    for sample in position.get("execution_timeline") or []:
        exit_data = sample.get("executable_exit") if isinstance(sample, dict) else None
        if not isinstance(exit_data, dict) or exit_data.get("executable") is not True:
            continue
        net = number(exit_data.get("net_proceeds_usd"))
        if net is not None:
            best = net if best is None else max(best, net)
    return best


def new_bucket() -> dict[str, Any]:
    return {
        "positions": 0,
        "closed_official": 0,
        "open": 0,
        "wins": 0,
        "losses": 0,
        "hold_pnl_usd": 0.0,
        "fresh_weather": 0,
        "date_aligned_weather": 0,
        "entry_with_bid": 0,
        "visible_exit": 0,
        "learning_ready": 0,
        "scenarios": defaultdict(
            lambda: {"count": 0, "closed": 0, "hold_pnl_usd": 0.0}
        ),
    }


def add(bucket: dict[str, Any], position: dict[str, Any]) -> None:
    weather = position.get("weather_facts") if isinstance(position.get("weather_facts"), dict) else {}
    entry = position.get("entry") if isinstance(position.get("entry"), dict) else {}
    book = entry.get("book_evidence") if isinstance(entry.get("book_evidence"), dict) else {}
    hold = position.get("hold") if isinstance(position.get("hold"), dict) else {}
    status = str(position.get("status") or "")
    closed = status == "closed_official"
    pnl = number(hold.get("pnl_usd")) if closed else None
    visible_exit = best_visible_exit(position)
    fresh = weather.get("fresh") is True
    aligned = weather.get("date_aligned") is True
    executable = entry.get("executable") is True
    bid = number(book.get("best_bid"))

    bucket["positions"] += 1
    bucket["fresh_weather"] += int(fresh)
    bucket["date_aligned_weather"] += int(aligned)
    bucket["entry_with_bid"] += int(bid is not None and bid > 0)
    bucket["visible_exit"] += int(visible_exit is not None)
    bucket["learning_ready"] += int(closed and fresh and aligned and executable)
    bucket["closed_official"] += int(closed)
    bucket["open"] += int(not closed)
    if pnl is not None:
        bucket["hold_pnl_usd"] += pnl
        bucket["wins"] += int(pnl > 0)
        bucket["losses"] += int(pnl < 0)
    item = bucket["scenarios"][scenario(weather)]
    item["count"] += 1
    item["closed"] += int(closed)
    item["hold_pnl_usd"] += pnl or 0.0


def plain(bucket: dict[str, Any]) -> dict[str, Any]:
    result = {key: value for key, value in bucket.items() if key != "scenarios"}
    result["hold_pnl_usd"] = round(result["hold_pnl_usd"], 4)
    result["scenarios"] = [
        {
            "scenario": key,
            **value,
            "hold_pnl_usd": round(value["hold_pnl_usd"], 4),
        }
        for key, value in sorted(
            bucket["scenarios"].items(),
            key=lambda item: (-item[1]["count"], item[0]),
        )
    ]
    return result


def build(state: Path, outputs: Path) -> dict[str, Any]:
    payload_in = json.loads(state.read_text(encoding="utf-8"))
    cities: dict[str, dict[str, Any]] = defaultdict(new_bucket)
    total = new_bucket()
    for position in payload_in.get("positions") or []:
        if not isinstance(position, dict):
            continue
        city = str(position.get("city") or position.get("settlement_station") or "unknown")
        add(cities[city], position)
        add(total, position)

    payload = {
        "schema_version": "city_learning_board_v1",
        "paper_only": True,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "scope": "portfolio flip positions only; comparison positions excluded",
        "interpretation": (
            "A scenario is evidence, not a trading rule. Learning-ready requires "
            "official close, fresh same-date weather and an executable entry."
        ),
        "total": plain(total),
        "cities": {city: plain(bucket) for city, bucket in sorted(cities.items())},
    }
    outputs.mkdir(parents=True, exist_ok=True)
    atomic_json(outputs / "CITY_LEARNING_BOARD.json", payload)
    lines = [
        "# Учебная таблица по городам",
        "",
        "Только бумажные позиции переворотов. Сценарий — наблюдение, а не правило входа.",
        "",
        "| Город | Позиций | Официально закрыто | Победы / поражения | PnL удержания | Готово для обучения | Свежая погода | Вход с bid | Видимый выход |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for city, item in payload["cities"].items():
        lines.append(
            f"| {city} | {item['positions']} | {item['closed_official']} | "
            f"{item['wins']} / {item['losses']} | {item['hold_pnl_usd']:.2f} | "
            f"{item['learning_ready']} | {item['fresh_weather']} | "
            f"{item['entry_with_bid']} | {item['visible_exit']} |"
        )
    lines.extend(["", "## Сводка", "", json.dumps(payload["total"], ensure_ascii=False, indent=2)])
    atomic_text(outputs / "CITY_LEARNING_BOARD.md", "\n".join(lines) + "\n")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--outputs", type=Path, required=True)
    args = parser.parse_args()
    payload = build(args.state, args.outputs)
    print(json.dumps({
        "positions": payload["total"]["positions"],
        "learning_ready": payload["total"]["learning_ready"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
