#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

PAPER_5 = OUT / "weather_5_paper_journal_2026-07-02.csv"
OPERATOR_REPORT = Path("/Users/mac/Documents/Погодный оператор/weather_autonomous_operator_report.json")
WATCHDOG_REPORT = Path("/Users/mac/Documents/Погодный оператор/weather_watchdog_report.json")

CSV_OUT = OUT / f"weather_decision_cockpit_{RUN_DATE}.csv"
MD_OUT = OUT / f"weather_decision_cockpit_{RUN_DATE}.md"
PAPER_JOURNAL_CSV = OUT / f"weather_decision_paper_journal_{RUN_DATE}.csv"
PAPER_JOURNAL_MD = OUT / f"weather_decision_paper_journal_{RUN_DATE}.md"
DECISION_FIELDNAMES = [
    "rank",
    "decision",
    "blocked_or_passed_layer",
    "action_now",
    "why",
    "station",
    "city",
    "date",
    "official_provider",
    "official_resolution_station",
    "official_source_status",
    "live_age_minutes",
    "live_freshness",
    "observed_max_c",
    "source_lag_override_status",
    "source_lag_original_observed_max_c",
    "source_lag_official_max_c",
    "source_lag_official_bucket",
    "source_lag_official_first_max_utc",
    "forecast_c",
    "weather_alignment",
    "conditions",
    "weather_core",
    "market_price_status",
    "strategy_lane",
    "adjacent_switch_status",
    "receiver_bucket",
    "receiver_yes_price",
    "dying_neighbor_bucket",
    "dying_neighbor_yes_price",
    "dying_neighbor_no_price",
    "adjacent_switch_reason",
    "best_contract",
    "best_price",
    "best_edge",
    "full_entry_status",
    "audit_status",
    "audit_issue",
    "paper_journal_link",
    "official_source_url",
    "shortlist_reason",
]


def latest_file(pattern: str) -> Path:
    files = sorted(OUT.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    if not files:
        raise SystemExit(f"missing input file: {pattern}")
    return files[0]


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def fnum(value: object, default: float | None = None) -> float | None:
    try:
        if value in {"", None, "None"}:
            return default
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def key(row: dict[str, str]) -> tuple[str, str]:
    return row.get("station", ""), row.get("date", "")


def index_rows(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    return {key(row): row for row in rows if key(row) != ("", "")}


def paper_index(rows: list[dict[str, str]]) -> dict[tuple[str, str], list[dict[str, str]]]:
    out: dict[tuple[str, str], list[dict[str, str]]] = {}
    for row in rows:
        out.setdefault(key(row), []).append(row)
    return out


def live_age(row: dict[str, str]) -> float | None:
    return fnum(row.get("observed_age_minutes"))


def condition_text(audit: dict[str, str]) -> str:
    pieces = []
    desc = audit.get("weather_description", "")
    cloud = audit.get("cloud_cover", "")
    wind = audit.get("wind_kt", "")
    dew = audit.get("dewpoint_c", "")
    phenomena = audit.get("phenomena", "")
    if desc or cloud:
        pieces.append(f"{desc} / {cloud}".strip(" /"))
    if wind:
        pieces.append(f"ветер {wind} kt")
    if dew:
        pieces.append(f"точка росы {dew}C")
    if phenomena:
        pieces.append(f"явления {phenomena}")
    return "; ".join(pieces)


def core_text(row: dict[str, str]) -> str:
    direction = row.get("weather_core_direction", "")
    state = row.get("weather_core_state", "")
    phase = row.get("temperature_phase", "")
    gain = row.get("remaining_gain_c", "")
    bias = row.get("heating_bias", "")
    parts = [x for x in [direction, state, phase] if x]
    tail = []
    if gain:
        tail.append(f"остаток {gain}C")
    if bias:
        tail.append(f"прогрев {bias}")
    return " / ".join(parts) + (f" ({', '.join(tail)})" if tail else "")


def paper_note(items: list[dict[str, str]]) -> str:
    if not items:
        return ""
    open_items = [r for r in items if r.get("status") == "open_pending_outcome"]
    if open_items:
        return ", ".join(f"{r.get('paper_id')} {r.get('contract')} @{r.get('candidate_price')}" for r in open_items)
    return ", ".join(f"{r.get('paper_id')} {r.get('status')}" for r in items[:3])


def decide(row: dict[str, str], audit: dict[str, str], guard_status: str = "") -> tuple[str, str, str, str, int]:
    official = row.get("official_source_status", "")
    source_conflict = row.get("source_conflict", "")
    freshness = row.get("observed_freshness", "")
    age = live_age(row)
    grade = row.get("source_quality_grade", "")
    alignment = row.get("weather_alignment", "")
    audit_status = audit.get("audit_status", "")
    full_entry = row.get("full_entry_status", "")
    source_override = freshness == "source_lag_override"

    if official != "confirmed" or source_conflict == "yes":
        return (
            "STOP_SOURCE",
            "official_source",
            "не трогать",
            "сначала подтвердить источник и станцию Polymarket",
            0,
        )
    if guard_status == "blocked" and not source_override:
        return (
            "STOP_GLOBAL_WEATHER",
            "live_weather",
            "не трогать",
            "общая погодная база blocked; сначала восстановить live-факт",
            1,
        )
    if not source_override and (freshness != "fresh" or age is None):
        return (
            "STOP_LIVE_FACT",
            "live_weather",
            "не трогать",
            "нет свежего live-факта по городу",
            2,
        )
    if not source_override and age is not None and age > 35:
        return (
            "STOP_STALE_FACT",
            "live_weather",
            "не трогать",
            "live-факт старше 35 минут",
            3,
        )
    if not source_override and (alignment == "conflict" or grade == "D"):
        return (
            "STOP_WEATHER_TRUTH",
            "weather_conditions",
            "не трогать",
            "факт и прогноз спорят или качество источника низкое",
            4,
        )
    if not source_override and audit_status == "red":
        return (
            "STOP_REPAIR",
            "weather_conditions",
            "чинить/разбирать",
            audit.get("main_issue", "погодная основа красная"),
            5,
        )
    if source_override and full_entry == "paper_entry_candidate":
        return (
            "PAPER_REVIEW",
            "official_source_override",
            "paper/разбор, не деньги",
            "WU historical заменил отставший live-факт; нужен разбор цены и bucket",
            7,
        )
    if audit_status == "green_paper" and full_entry == "paper_entry_candidate":
        return (
            "PAPER_READY",
            "paper_journal",
            "записать в paper",
            "погода прошла, рынок ещё даёт paper-цену",
            8,
        )
    if full_entry == "paper_entry_candidate":
        return (
            "PAPER_REVIEW",
            "paper_journal",
            "paper только после ручной проверки",
            audit.get("main_issue", "есть paper-кандидат, но город не зелёный"),
            7,
        )
    if audit_status == "green_watch":
        return (
            "WATCH_PRICE",
            "market_price",
            "ждать цену",
            "погода нормальная, но входа по цене нет",
            10,
        )
    if audit_status == "yellow":
        return (
            "WATCH_MANUAL",
            "weather_conditions",
            "наблюдать руками",
            audit.get("main_issue", "есть погодные оговорки"),
            6,
        )
    return (
        "WATCH_ONLY",
        "market_price",
        "наблюдать",
        "нет полного paper-допуска",
        9,
    )


def operator_guard() -> dict[str, str]:
    watchdog = read_json(WATCHDOG_REPORT)
    snapshot = watchdog.get("snapshot") if isinstance(watchdog, dict) else {}
    watchdog_guard = snapshot.get("weather_base_guard") if isinstance(snapshot, dict) else {}
    if isinstance(watchdog_guard, dict) and watchdog_guard.get("status"):
        return {
            "status": str(watchdog_guard.get("status", "")),
            "fresh": str(watchdog_guard.get("fresh_count", "")),
            "degraded": str(watchdog_guard.get("degraded_count", "")),
            "stale": str(watchdog_guard.get("stale_count", "")),
            "missing": str(watchdog_guard.get("missing_count", "")),
            "cycle_age": str(watchdog_guard.get("latest_cycle_age_minutes", "")),
        }

    report = read_json(OPERATOR_REPORT)
    final = report.get("final_decision") if isinstance(report, dict) else {}
    guard = final.get("weather_guard") if isinstance(final, dict) else {}
    if not isinstance(guard, dict):
        return {}
    return {
        "status": str(guard.get("status", "")),
        "fresh": str(guard.get("fresh_count", "")),
        "degraded": str(guard.get("degraded_count", "")),
        "stale": str(guard.get("stale_count", "")),
        "missing": str(guard.get("missing_count", "")),
        "cycle_age": str(guard.get("latest_cycle_age_minutes", "")),
    }


def build_rows() -> list[dict[str, str]]:
    passports = read_csv(latest_file("weather_signal_passport_*.csv"))
    audits = index_rows(read_csv(latest_file("weather_all_cities_conditions_audit_*.csv")))
    shortlist = index_rows(read_csv(latest_file("weather_core_entry_shortlist_*.csv")))
    papers = paper_index(read_csv(PAPER_5))
    guard = operator_guard()
    guard_status = guard.get("status", "")
    rows: list[dict[str, str]] = []

    for row in passports:
        audit = audits.get(key(row), {})
        short = shortlist.get(key(row), {})
        paper_items = papers.get(key(row), [])
        decision, layer, action, why, rank = decide(row, audit, guard_status=guard_status)
        rows.append(
            {
                "rank": str(rank),
                "decision": decision,
                "blocked_or_passed_layer": layer,
                "action_now": action,
                "why": why,
                "station": row.get("station", ""),
                "city": row.get("city", ""),
                "date": row.get("date", ""),
                "official_provider": row.get("official_provider", ""),
                "official_resolution_station": row.get("official_resolution_station", ""),
                "official_source_status": row.get("official_source_status", ""),
                "live_age_minutes": row.get("observed_age_minutes", ""),
                "live_freshness": row.get("observed_freshness", ""),
                "observed_max_c": row.get("observed_max_c", ""),
                "source_lag_override_status": row.get("source_lag_override_status", ""),
                "source_lag_original_observed_max_c": row.get("source_lag_original_observed_max_c", ""),
                "source_lag_official_max_c": row.get("source_lag_official_max_c", ""),
                "source_lag_official_bucket": row.get("source_lag_official_bucket", ""),
                "source_lag_official_first_max_utc": row.get("source_lag_official_first_max_utc", ""),
                "forecast_c": row.get("forecast_c", ""),
                "weather_alignment": row.get("weather_alignment", ""),
                "conditions": condition_text(audit),
                "weather_core": core_text(row),
                "market_price_status": row.get("market_price_status", ""),
                "strategy_lane": row.get("strategy_lane", ""),
                "adjacent_switch_status": row.get("adjacent_switch_status", ""),
                "receiver_bucket": row.get("receiver_bucket", ""),
                "receiver_yes_price": row.get("receiver_yes_price", ""),
                "dying_neighbor_bucket": row.get("dying_neighbor_bucket", ""),
                "dying_neighbor_yes_price": row.get("dying_neighbor_yes_price", ""),
                "dying_neighbor_no_price": row.get("dying_neighbor_no_price", ""),
                "adjacent_switch_reason": row.get("adjacent_switch_reason", ""),
                "best_contract": row.get("best_contract_seen", ""),
                "best_price": row.get("best_market_p_seen", ""),
                "best_edge": row.get("best_edge_seen", ""),
                "full_entry_status": row.get("full_entry_status", ""),
                "audit_status": audit.get("audit_status", ""),
                "audit_issue": audit.get("main_issue", ""),
                "paper_journal_link": paper_note(paper_items),
                "official_source_url": row.get("official_source_url", ""),
                "shortlist_reason": short.get("full_entry_reason", ""),
            }
        )

    rows.sort(key=lambda r: (int(r["rank"]), r["city"]))
    return rows


def write_csv(rows: list[dict[str, str]]) -> None:
    with CSV_OUT.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else DECISION_FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


def infer_side(row: dict[str, str]) -> str:
    lane = row.get("strategy_lane", "")
    if "no" in lane:
        return "NO"
    if lane == "watch":
        return "REVIEW"
    return "YES"


def write_paper_journal(rows: list[dict[str, str]]) -> None:
    candidates = [r for r in rows if r["decision"] in {"PAPER_READY", "PAPER_REVIEW"}]
    fieldnames = [
        "paper_id",
        "created_at_utc",
        "status",
        "real_order_sent",
        "stake_usd",
        "station",
        "city",
        "date",
        "side",
        "contract",
        "price",
        "strategy_lane",
        "decision",
        "observed_max_c",
        "forecast_c",
        "live_age_minutes",
        "weather_core",
        "conditions",
        "official_provider",
        "official_resolution_station",
        "why",
        "manual_check_needed",
        "settlement_status",
        "paper_pnl_usd",
        "closed_at_utc",
    ]
    now = now_utc()
    out_rows: list[dict[str, str]] = []
    for idx, row in enumerate(candidates, start=1):
        manual = "yes" if row["decision"] == "PAPER_REVIEW" or infer_side(row) == "REVIEW" else "no"
        status = "manual_review_before_open" if manual == "yes" else "open_pending_outcome"
        out_rows.append(
            {
                "paper_id": f"WDC-{idx:02d}",
                "created_at_utc": now,
                "status": status,
                "real_order_sent": "no",
                "stake_usd": "1.00",
                "station": row["station"],
                "city": row["city"],
                "date": row["date"],
                "side": infer_side(row),
                "contract": row["best_contract"],
                "price": row["best_price"],
                "strategy_lane": row["strategy_lane"],
                "decision": row["decision"],
                "observed_max_c": row["observed_max_c"],
                "forecast_c": row["forecast_c"],
                "live_age_minutes": row["live_age_minutes"],
                "weather_core": row["weather_core"],
                "conditions": row["conditions"],
                "official_provider": row["official_provider"],
                "official_resolution_station": row["official_resolution_station"],
                "why": row["why"],
                "manual_check_needed": manual,
                "settlement_status": "pending",
                "paper_pnl_usd": "",
                "closed_at_utc": "",
            }
        )

    with PAPER_JOURNAL_CSV.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(out_rows)

    lines: list[str] = []
    lines.append(f"# Weather Decision Paper Journal - {RUN_DATE}")
    lines.append("")
    lines.append("Это не реальные сделки. Это paper-журнал из нового погодного пульта.")
    lines.append("")
    lines.append(f"- всего строк: `{len(out_rows)}`")
    lines.append(f"- можно открыть как paper: `{sum(1 for r in out_rows if r['status'] == 'open_pending_outcome')}`")
    lines.append(f"- сначала ручная проверка: `{sum(1 for r in out_rows if r['manual_check_needed'] == 'yes')}`")
    lines.append("- real orders: `OFF`")
    lines.append("")
    lines.append("| ID | Город | Side | Bucket | Цена | Статус | Почему |")
    lines.append("|---|---|---|---:|---:|---|---|")
    for row in out_rows:
        lines.append(
            "| {paper_id} | {city} | {side} | {contract} | {price} | {status} | {why} |".format(**row)
        )
    lines.append("")
    lines.append("Файлы:")
    lines.append("")
    lines.append(f"- `{PAPER_JOURNAL_CSV}`")
    lines.append(f"- `{PAPER_JOURNAL_MD}`")
    lines.append("")
    PAPER_JOURNAL_MD.write_text("\n".join(lines), encoding="utf-8")


def table(lines: list[str], title: str, rows: list[dict[str, str]], limit: int = 14) -> None:
    lines.append(f"## {title}")
    lines.append("")
    if not rows:
        lines.append("Пусто.")
        lines.append("")
        return
    lines.append("| Город | Решение | Факт/прогноз | Возраст | Ядро | Цена | Действие | Почему |")
    lines.append("|---|---|---:|---:|---|---:|---|---|")
    for r in rows[:limit]:
        fact = f"{r['observed_max_c']} / {r['forecast_c']}"
        price = f"{r['best_contract']} @{r['best_price']}".strip(" @")
        lines.append(
            "| {city} | {decision} | {fact} | {live_age_minutes} | {weather_core} | {price} | {action_now} | {why} |".format(
                **r,
                fact=fact,
                price=price,
            )
        )
    if len(rows) > limit:
        lines.append(f"\nПоказано {limit} из {len(rows)}.")
    lines.append("")


def write_md(rows: list[dict[str, str]]) -> None:
    counts = Counter(r["decision"] for r in rows)
    layers = Counter(r["blocked_or_passed_layer"] for r in rows)
    guard = operator_guard()
    paper_ready = [r for r in rows if r["decision"] == "PAPER_READY"]
    paper_review = [r for r in rows if r["decision"] == "PAPER_REVIEW"]
    watch = [r for r in rows if r["decision"] in {"WATCH_PRICE", "WATCH_MANUAL", "WATCH_ONLY"}]
    stop = [r for r in rows if r["decision"].startswith("STOP")]
    adjacent = [
        r for r in rows
        if r.get("adjacent_switch_status") not in {"", "none", "not_ready"}
    ]
    source_overrides = [r for r in rows if r.get("source_lag_override_status") == "source_lag_override"]

    lines: list[str] = []
    lines.append(f"# Weather Decision Cockpit - {RUN_DATE}")
    lines.append("")
    lines.append("Главный смысл: это один порядок допуска. Сначала погода и источник, потом ядро дня, и только потом цена рынка.")
    lines.append("")
    lines.append("## Состояние базы")
    lines.append("")
    lines.append(f"- generated UTC: `{now_utc()}`")
    if guard:
        lines.append(f"- weather guard: `{guard['status']}`")
        lines.append(f"- fresh/degraded/stale/missing: `{guard['fresh']}/{guard['degraded']}/{guard['stale']}/{guard['missing']}`")
        lines.append(f"- last collector cycle age min: `{guard['cycle_age']}`")
    lines.append(f"- всего городов: `{len(rows)}`")
    lines.append(f"- paper ready: `{counts['PAPER_READY']}`")
    lines.append(f"- paper review: `{counts['PAPER_REVIEW']}`")
    lines.append(f"- watch: `{len(watch)}`")
    lines.append(f"- stop/repair: `{len(stop)}`")
    lines.append(f"- adjacent receiver switch: `{len(adjacent)}`")
    lines.append(f"- official WU source-lag overrides: `{len(source_overrides)}`")
    lines.append("")
    lines.append("## Порядок допуска")
    lines.append("")
    lines.append("1. Official source Polymarket.")
    lines.append("2. Fresh live weather fact.")
    lines.append("3. Weather conditions: cloud, rain, wind, humidity/dewpoint.")
    lines.append("4. Day core: heating, stalling, peak locked.")
    lines.append("5. Market price.")
    lines.append("6. Paper journal.")
    lines.append("7. Micro-live только после доказанного edge.")
    lines.append("")
    lines.append("## Где чаще ломается")
    lines.append("")
    for layer, count in layers.most_common():
        lines.append(f"- `{count}`: {layer}")
    lines.append("")

    table(lines, "Можно писать в paper", paper_ready, 20)
    table(lines, "Paper только после ручной проверки", paper_review, 20)
    lines.append("## Official WU Source-Lag Overrides")
    lines.append("")
    if source_overrides:
        lines.append("| Город | Старый live | WU official | Bucket | Решение | Почему |")
        lines.append("|---|---:|---:|---:|---|---|")
        for r in source_overrides[:20]:
            lines.append(
                "| {city} | {old} | {wu} | {bucket} | {decision} | {why} |".format(
                    city=r.get("city", ""),
                    old=r.get("source_lag_original_observed_max_c", ""),
                    wu=r.get("source_lag_official_max_c", ""),
                    bucket=r.get("source_lag_official_bucket", ""),
                    decision=r.get("decision", ""),
                    why=r.get("why", ""),
                )
            )
    else:
        lines.append("Нет официальных source-lag override.")
    lines.append("")
    lines.append("## Adjacent receiver switch")
    lines.append("")
    if adjacent:
        lines.append("| Город | Статус | Receiver | YES | Нижний сосед | YES соседа | NO соседа | Почему |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---|")
        for r in adjacent[:20]:
            lines.append(
                "| {city} | {status} | {receiver} | {ryes} | {dying} | {dyes} | {dno} | {why} |".format(
                    city=r["city"],
                    status=r["adjacent_switch_status"],
                    receiver=r["receiver_bucket"],
                    ryes=r["receiver_yes_price"],
                    dying=r["dying_neighbor_bucket"],
                    dyes=r["dying_neighbor_yes_price"],
                    dno=r["dying_neighbor_no_price"],
                    why=r["adjacent_switch_reason"],
                )
            )
    else:
        lines.append("Пока нет соседних переключений.")
    lines.append("")
    table(lines, "Наблюдать", watch, 20)
    table(lines, "Не трогать / чинить", stop, 20)

    lines.append("## Денежный вывод")
    lines.append("")
    lines.append("Реальные деньги сейчас выключены. Этот пульт нужен, чтобы перестать спорить с рынком и каждый раз видеть, что говорит погода.")
    lines.append("")
    lines.append("Файлы:")
    lines.append("")
    lines.append(f"- `{CSV_OUT}`")
    lines.append(f"- `{MD_OUT}`")
    lines.append("")
    MD_OUT.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    rows = build_rows()
    write_csv(rows)
    write_md(rows)
    write_paper_journal(rows)
    print(f"wrote {CSV_OUT}")
    print(f"wrote {MD_OUT}")
    print(f"wrote {PAPER_JOURNAL_CSV}")
    print(f"wrote {PAPER_JOURNAL_MD}")


if __name__ == "__main__":
    main()
