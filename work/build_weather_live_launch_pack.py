#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

MONEY_CSV = OUT / f"weather_money_hunt_board_{RUN_DATE}.csv"
CAPTURE_CSV = OUT / f"weather_execution_proof_capture_{RUN_DATE}.csv"
CONTROL_JSON = OUT / f"weather_system_control_board_{RUN_DATE}.json"
SAFETY_JSON = OUT / f"weather_outcome_safety_audit_{RUN_DATE}.json"
SOURCE_ALIGNMENT_CSV = OUT / f"settlement_source_alignment_audit_{RUN_DATE}.csv"

REPORT_CSV = OUT / f"weather_live_launch_pack_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_live_launch_pack_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_live_launch_pack_{RUN_DATE}.md"

MAX_STAKE_USD = float(os.environ.get("WEATHER_LIVE_MAX_STAKE_USD", "1.0"))
MAX_READY_PRICE = float(os.environ.get("WEATHER_LIVE_READY_MAX_PRICE", "0.10"))
MAX_REVIEW_PRICE = float(os.environ.get("WEATHER_LIVE_REVIEW_MAX_PRICE", "0.20"))
MAX_FACT_AGE_MIN = float(os.environ.get("WEATHER_LIVE_MAX_FACT_AGE_MIN", "10"))
MAX_QUOTE_AGE_MIN = float(os.environ.get("WEATHER_LIVE_MAX_QUOTE_AGE_MIN", "2.0"))
MAX_BOOK_AGE_MIN = float(os.environ.get("WEATHER_LIVE_MAX_BOOK_AGE_MIN", "2.5"))
MIN_BOOK_DEPTH_USD = float(os.environ.get("WEATHER_LIVE_MIN_BOOK_DEPTH_USD", "1.0"))

FIELDS = [
    "rank",
    "launch_status",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "signal_price",
    "signal_price_cents",
    "best_ask",
    "book_depth_usd",
    "token_id",
    "fact_age_min",
    "quote_age_min",
    "book_age_min",
    "weather_core",
    "weather_alignment",
    "settlement_source_status",
    "settlement_source",
    "source_alignment_status",
    "source_alignment_reason",
    "effective_observation_station",
    "hunt_type",
    "hunt_status",
    "blockers",
    "launch_blockers",
    "suggested_action",
    "event_url",
]


def now_dt() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def now_utc() -> str:
    return now_dt().isoformat()


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def age_minutes(value: Any, *, now: datetime | None = None) -> float | None:
    parsed = parse_dt(value)
    if parsed is None:
        return None
    current = now or now_dt()
    return round((current - parsed).total_seconds() / 60.0, 1)


def fnum(value: Any) -> float | None:
    if value in (None, "", "None"):
        return None
    try:
        return float(str(value).replace(",", ".").replace("c", ""))
    except (TypeError, ValueError):
        return None


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})


def capture_key(row: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row.get("station", "")).strip().upper(),
        str(row.get("date", "")).strip(),
        str(row.get("side", "")).strip().upper(),
        str(row.get("bucket", "")).strip(),
    )


def latest_captures(rows: list[dict[str, str]]) -> dict[tuple[str, str, str, str], dict[str, str]]:
    out: dict[tuple[str, str, str, str], dict[str, str]] = {}
    for row in rows:
        key = capture_key(row)
        if key == ("", "", "", ""):
            continue
        current_time = parse_dt(row.get("captured_at_utc"))
        previous_time = parse_dt(out.get(key, {}).get("captured_at_utc"))
        if key not in out or (current_time and (previous_time is None or current_time > previous_time)):
            out[key] = row
    return out


def safety_state(now: datetime) -> tuple[bool, str]:
    payload = read_json(SAFETY_JSON)
    summary = payload.get("summary", {}) if isinstance(payload.get("summary"), dict) else {}
    status = str(summary.get("status", "missing"))
    critical = str(summary.get("critical_count", "missing"))
    age = age_minutes(summary.get("generated_at_utc") or payload.get("generated_at_utc"), now=now)
    ok = status == "pass" and critical in {"0", "0.0"} and age is not None and age <= 5
    return ok, f"safety={status}, critical={critical}, age={age if age is not None else 'missing'}m"


def control_state() -> tuple[bool, list[str], str]:
    payload = read_json(CONTROL_JSON)
    blockers = payload.get("blockers", [])
    if not isinstance(blockers, list):
        blockers = []
    hard = [
        str(item)
        for item in blockers
        if any(token in str(item) for token in ["live pre-print loop", "hot city loop", "outcome safety", "day_state"])
    ]
    decision = str(payload.get("decision", "missing"))
    return not hard, hard, decision


def settlement_source_problem(row: dict[str, str]) -> str:
    """Keep source-sensitive markets blocked until their resolution source is verified."""
    alignment_status = str(row.get("source_alignment_status", "") or "").strip().lower()
    if alignment_status.startswith("critical_"):
        reason = str(row.get("source_alignment_reason", "") or alignment_status)
        return f"settlement source alignment failed: {reason}"

    station = str(row.get("station", "") or "").strip().upper()
    if station != "HKO":
        return ""

    status = str(row.get("settlement_source_status", "") or "").strip().lower()
    source = str(row.get("settlement_source", "") or "").strip().lower()
    source_verified = status in {"verified", "verified_match", "verified_final"}
    official_source = "hong kong observatory" in source and "daily extract" in source
    if source_verified and official_source:
        return ""
    if status == "verified_live_provisional" and official_source:
        return "HKO official live maximum is connected but remains paper-only until Daily Extract validation"
    return "HKO requires verified Hong Kong Observatory Daily Extract; VHHH METAR is not settlement proof"


def source_alignment_lookup(rows: list[dict[str, str]]) -> dict[tuple[str, str], dict[str, str]]:
    return {
        (str(row.get("station", "")).upper(), str(row.get("date", ""))): row
        for row in rows
        if row.get("station") and row.get("date")
    }


def status_for_row(
    row: dict[str, str],
    capture: dict[str, str] | None,
    *,
    now: datetime,
    safety_ok: bool,
    safety_reason: str,
    control_ok: bool,
    control_blockers: list[str],
) -> tuple[str, list[str], str, dict[str, Any]]:
    problems: list[str] = []
    soft: list[str] = []

    price = fnum(row.get("price"))
    fact_age = fnum(row.get("fact_age_min"))
    quote_age = fnum(row.get("quote_age_min"))
    blockers = str(row.get("blockers", "") or "").strip()
    alignment = str(row.get("weather_alignment", "") or "").strip()
    core = str(row.get("weather_core", "") or "").strip()
    hunt_status = str(row.get("hunt_status", "") or "").strip()
    hunt_type = str(row.get("hunt_type", "") or "").strip()
    reason_text = " ".join(
        str(row.get(key, "") or "")
        for key in ("reason", "action", "blockers")
    ).lower()

    source_problem = settlement_source_problem(row)
    if source_problem:
        problems.append(source_problem)
    if not control_ok:
        problems.extend(control_blockers)
    if not safety_ok:
        problems.append(safety_reason)
    if hunt_status != "MANUAL_$1_REVIEW":
        problems.append("signal is watch, not manual review")
    if hunt_type.startswith("source_review"):
        problems.append("source-review is paper only")
    if hunt_type == "preprint_next_yes":
        problems.append("pre-print is paper/watch only until proven")
    if any(
        token in reason_text
        for token in [
            "конфликт источников",
            "source-review",
            "нужен review",
            "погодные оговорки",
            "рынок не live",
            "факт не fresh",
            "нет сильного pre-print",
        ]
    ):
        problems.append("dirty/watch reason cannot become live READY")
    if price is None:
        problems.append("missing signal price")
    elif price > MAX_REVIEW_PRICE:
        problems.append(f"price above review cap {MAX_REVIEW_PRICE:.2f}")
    elif price > MAX_READY_PRICE:
        soft.append(f"price above ready cap {MAX_READY_PRICE:.2f}")
    if fact_age is None:
        problems.append("missing weather fact age")
    elif fact_age > MAX_FACT_AGE_MIN:
        problems.append(f"weather fact stale {fact_age:g}m")
    if quote_age is None:
        problems.append("missing quote age")
    elif quote_age > MAX_QUOTE_AGE_MIN:
        soft.append(f"quote stale {quote_age:g}m")
    if alignment == "conflict":
        problems.append("weather/source conflict")
    elif alignment not in {"strong", "aligned"}:
        soft.append(f"weather alignment {alignment or 'missing'}")
    if blockers:
        soft.append("weather blockers: " + blockers)
    if core == "heating_active":
        soft.append("day still heating")

    book_age: float | None = None
    fresh_executable_book = False
    if not capture:
        problems.append("missing orderbook capture")
        capture_extra = {
            "best_ask": "",
            "book_depth_usd": "",
            "token_id": "",
            "book_age_min": "",
        }
    else:
        book_age = age_minutes(capture.get("captured_at_utc"), now=now)
        best_ask = fnum(capture.get("best_ask"))
        depth = fnum(capture.get("book_depth_usd"))
        capture_ok = capture.get("capture_status") == "execution_proof_present" and capture.get("can_fill_1usd") == "yes"
        if book_age is None or book_age > MAX_BOOK_AGE_MIN:
            soft.append(f"orderbook stale {book_age if book_age is not None else 'missing'}m")
        if not capture_ok:
            problems.append(capture.get("reason") or capture.get("capture_status") or "book not executable")
        if not capture.get("token_id"):
            problems.append("missing token id")
        if depth is None or depth < MIN_BOOK_DEPTH_USD:
            problems.append("not enough $1 depth")
        if best_ask is not None and price is not None and best_ask > price + 0.0025:
            soft.append("best ask moved above signal")
        fresh_executable_book = bool(capture_ok and book_age is not None and book_age <= MAX_BOOK_AGE_MIN)
        capture_extra = {
            "best_ask": capture.get("best_ask", ""),
            "book_depth_usd": capture.get("book_depth_usd", ""),
            "token_id": capture.get("token_id", ""),
            "book_age_min": book_age if book_age is not None else "",
        }

    hard_problems = list(dict.fromkeys(problem for problem in problems if problem))
    soft_problems = list(dict.fromkeys(problem for problem in soft if problem))
    if fresh_executable_book and row.get("hunt_type") == "wu_official_receiver_yes":
        # A fresh book can forgive stale quotes, but never upgrade WATCH_FAST to live-ready.
        soft_problems = [item for item in soft_problems if not item.startswith("quote stale")]

    if hard_problems:
        status = "BLOCKED_FOR_LIVE"
        action = "не трогать деньги; сначала убрать красную причину"
    elif soft_problems:
        if any("stale" in item for item in soft_problems):
            status = "REFRESH_NOW_CANDIDATE"
            action = "срочно освежить цену/стакан/погоду; после refresh снова оценить"
        else:
            status = "OPERATOR_REVIEW_ONLY"
            action = f"можно смотреть руками, но не запускать одним словом; максимум ${MAX_STAKE_USD:g} только после отдельного подтверждения"
    else:
        status = "READY_FOR_$1_CONFIRM"
        action = f"готово к ручному запуску: лимитно, максимум ${MAX_STAKE_USD:g}, без повторов и усреднения"

    return status, hard_problems + soft_problems, action, capture_extra


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    now = now_dt()
    safety_ok, safety_reason = safety_state(now)
    control_ok, control_blockers, control_decision = control_state()
    captures = latest_captures(read_csv(CAPTURE_CSV))
    source_alignments = source_alignment_lookup(read_csv(SOURCE_ALIGNMENT_CSV))
    money_rows = [
        row
        for row in read_csv(MONEY_CSV)
        if row.get("hunt_status") in {"MANUAL_$1_REVIEW", "WATCH_FAST"}
        and (fnum(row.get("price")) is None or fnum(row.get("price")) <= MAX_REVIEW_PRICE)
    ]

    rows: list[dict[str, Any]] = []
    for row in money_rows:
        source_alignment = source_alignments.get(capture_key(row)[:2], {})
        enriched_row = {
            **row,
            "settlement_source_status": source_alignment.get("settlement_source_status", ""),
            "settlement_source": source_alignment.get("settlement_source", ""),
            "source_alignment_status": source_alignment.get("alignment_status", ""),
            "source_alignment_reason": source_alignment.get("reason", ""),
            "effective_observation_station": source_alignment.get("effective_observation_station", ""),
        }
        capture = captures.get(capture_key(row))
        status, launch_blockers, action, capture_extra = status_for_row(
            enriched_row,
            capture,
            now=now,
            safety_ok=safety_ok,
            safety_reason=safety_reason,
            control_ok=control_ok,
            control_blockers=control_blockers,
        )
        rows.append(
            {
                "rank": row.get("rank", ""),
                "launch_status": status,
                "city": row.get("city", ""),
                "station": row.get("station", ""),
                "date": row.get("date", ""),
                "side": row.get("side", ""),
                "bucket": row.get("bucket", ""),
                "signal_price": row.get("price", ""),
                "signal_price_cents": row.get("price_cents", ""),
                "fact_age_min": row.get("fact_age_min", ""),
                "quote_age_min": row.get("quote_age_min", ""),
                "weather_core": row.get("weather_core", ""),
                "weather_alignment": row.get("weather_alignment", ""),
                "settlement_source_status": enriched_row.get("settlement_source_status", ""),
                "settlement_source": enriched_row.get("settlement_source", ""),
                "source_alignment_status": enriched_row.get("source_alignment_status", ""),
                "source_alignment_reason": enriched_row.get("source_alignment_reason", ""),
                "effective_observation_station": enriched_row.get("effective_observation_station", ""),
                "hunt_type": row.get("hunt_type", ""),
                "hunt_status": row.get("hunt_status", ""),
                "blockers": row.get("blockers", ""),
                "launch_blockers": "; ".join(launch_blockers),
                "suggested_action": action,
                "event_url": row.get("event_url", ""),
                **capture_extra,
            }
        )

    priority = {
        "READY_FOR_$1_CONFIRM": 0,
        "REFRESH_NOW_CANDIDATE": 1,
        "OPERATOR_REVIEW_ONLY": 2,
        "BLOCKED_FOR_LIVE": 3,
    }
    rows.sort(
        key=lambda item: (
            priority.get(str(item.get("launch_status")), 9),
            fnum(item.get("signal_price")) if fnum(item.get("signal_price")) is not None else 999,
            int(str(item.get("rank") or "999") if str(item.get("rank") or "").isdigit() else 999),
        )
    )
    counts: dict[str, int] = {}
    for row in rows:
        key = str(row.get("launch_status", ""))
        counts[key] = counts.get(key, 0) + 1
    summary = {
        "schema_version": 1,
        "generated_at_utc": now.isoformat(),
        "run_date": RUN_DATE,
        "policy": "read-only live launch pack; no orders are sent",
        "max_stake_usd": MAX_STAKE_USD,
        "max_ready_price": MAX_READY_PRICE,
        "safety": safety_reason,
        "control_decision": control_decision,
        "control_blockers": control_blockers,
        "candidate_rows": len(rows),
        "counts": counts,
        "ready_count": counts.get("READY_FOR_$1_CONFIRM", 0),
        "refresh_now_count": counts.get("REFRESH_NOW_CANDIDATE", 0),
        "one_sentence_launch_rule": (
            f"ЗАПУСКАЕМ ${MAX_STAKE_USD:g}: только первый READY_FOR_$1_CONFIRM, лимитно, без повторов, без усреднения."
        ),
    }
    return rows, summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    ready = summary.get("ready_count", 0)
    refresh = summary.get("refresh_now_count", 0)
    lines = [
        f"# Weather Live Launch Pack - {RUN_DATE}",
        "",
        "Это боевая витрина. Она не отправляет ордера. Она говорит, можно ли по твоей команде готовить ручной $1-вход.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- деньги сейчас: `OFF until manual command`",
        f"- готово к твоему $1 confirm: `{ready}`",
        f"- надо срочно освежить: `{refresh}`",
        f"- максимум на один вход: `${summary['max_stake_usd']:g}`",
        f"- правило запуска: `{summary['one_sentence_launch_rule']}`",
        f"- safety: `{summary['safety']}`",
        f"- control: `{summary['control_decision']}`",
        "",
        "## Кандидаты",
        "",
        "| Status | City | Bucket | Price | Ask | Depth | Fact | Quote | Book | Why |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in rows[:30]:
        lines.append(
            "| {status} | {city} | {bucket} | {price} | {ask} | {depth} | {fact} | {quote} | {book} | {why} |".format(
                status=row.get("launch_status", ""),
                city=row.get("city", ""),
                bucket=row.get("bucket", ""),
                price=row.get("signal_price_cents", ""),
                ask=row.get("best_ask", ""),
                depth=row.get("book_depth_usd", ""),
                fact=row.get("fact_age_min", ""),
                quote=row.get("quote_age_min", ""),
                book=row.get("book_age_min", ""),
                why=str(row.get("launch_blockers", ""))[:140],
            )
        )
    lines.extend(
        [
            "",
            "## Правило",
            "",
            "- `READY_FOR_$1_CONFIRM` значит: погода, цена и стакан прошли guard; можно просить финальное ручное подтверждение.",
            "- `REFRESH_NOW_CANDIDATE` значит: идея живая, но цена/стакан/факт уже старые; сначала refresh.",
            "- `OPERATOR_REVIEW_ONLY` значит: смотреть руками, но не запускать одной командой.",
            "- `BLOCKED_FOR_LIVE` значит: деньги нельзя.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build_rows()
    write_csv(REPORT_CSV, rows)
    REPORT_JSON.write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_md(rows, summary)
    print(REPORT_MD)
    print(REPORT_CSV)
    print(REPORT_JSON)


if __name__ == "__main__":
    main()
