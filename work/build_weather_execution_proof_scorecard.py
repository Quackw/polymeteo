#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

try:
    from wu_registry import WU_META
except Exception:  # pragma: no cover - defensive fallback for copied runtimes
    WU_META = {}


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

CASE_TRACKER_CSV = OUT / f"weather_case_outcome_tracker_{RUN_DATE}.csv"
PULT_CSV = OUT / f"weather_live_preprint_pult_{RUN_DATE}.csv"
PASSPORT_CSV = OUT / f"weather_city_passports_{RUN_DATE}.csv"
REPORT_CSV = OUT / f"weather_execution_proof_scorecard_{RUN_DATE}.csv"
REPORT_JSON = OUT / f"weather_execution_proof_scorecard_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_execution_proof_scorecard_{RUN_DATE}.md"
WATCH_REPORT_CSV = OUT / f"weather_watch_lesson_scorecard_{RUN_DATE}.csv"
WATCH_REPORT_JSON = OUT / f"weather_watch_lesson_scorecard_{RUN_DATE}.json"
WATCH_REPORT_MD = OUT / f"weather_watch_lesson_scorecard_{RUN_DATE}.md"
COUNTABLE_PROOF_LANES = {
    "manual_money_hunt",
    "source_lag_wu_shift",
}
WATCH_LESSON_LANES = {
    "fast_watch_money_hunt",
}

FIELDS = [
    "rank",
    "lane",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "entry_price",
    "entry_price_cents",
    "execution_price",
    "execution_price_cents",
    "price_basis",
    "latest_bucket",
    "outcome_status",
    "execution_proof",
    "status_group",
    "realistic_pnl_per_1usd",
    "outcome_source",
    "lesson",
    "event_url",
]
WATCH_FIELDS = [
    *FIELDS,
    "watch_lesson_status",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    # Historical proof rows can contain embedded causal snapshots larger than
    # Python's conservative 128 KiB CSV default.  They are valid evidence and
    # must not make the supervisor fail merely because the archive grew.
    csv.field_size_limit(10 * 1024 * 1024)
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})


def write_watch_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=WATCH_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in WATCH_FIELDS})


def fnum(value: Any) -> float | None:
    if value in (None, "", "None"):
        return None
    try:
        return float(str(value).replace("c", "").replace(",", "."))
    except (TypeError, ValueError):
        return None


def cents(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price * 100:.4f}".rstrip("0").rstrip(".") + "c"


def capture_key(row: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row.get("station", "")).strip().upper(),
        str(row.get("date", "")).strip(),
        str(row.get("side", "")).strip().upper(),
        str(row.get("bucket", "")).strip(),
    )


def normalized_price(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price:.8f}".rstrip("0").rstrip(".")


def capture_proof_key(row: dict[str, Any]) -> tuple[str, str, str, str, str]:
    return (*capture_key(row), normalized_price(row.get("entry_price") or row.get("price")))


def read_capture_index() -> dict[tuple[str, str, str, str, str], dict[str, str]]:
    out: dict[tuple[str, str, str, str, str], dict[str, str]] = {}
    paths = sorted(OUT.glob("weather_execution_proof_capture_*.csv"), key=lambda path: path.stat().st_mtime)
    for path in paths:
        for row in read_csv(path):
            key = capture_proof_key(row)
            if key != ("", "", "", "", ""):
                out[key] = row
    return out


def read_latest_index(pattern: str, key_fn) -> dict[Any, dict[str, str]]:
    out: dict[Any, dict[str, str]] = {}
    seen_at: dict[Any, str] = {}
    paths = sorted(OUT.glob(pattern), key=lambda path: path.stat().st_mtime)
    for path in paths:
        for row in read_csv(path):
            key = key_fn(row)
            if key not in {("", ""), ("", "", ""), ("", "", "", "")}:
                stamp = str(
                    row.get("generated_at_utc")
                    or row.get("captured_at_utc")
                    or row.get("updated_at_utc")
                    or row.get("first_seen_utc")
                    or ""
                )
                if stamp and seen_at.get(key, "") and stamp < seen_at[key]:
                    continue
                out[key] = row
                if stamp:
                    seen_at[key] = stamp
    return out


def row_stamp(row: dict[str, str] | None) -> str:
    if not row:
        return ""
    return str(
        row.get("generated_at_utc")
        or row.get("captured_at_utc")
        or row.get("updated_at_utc")
        or row.get("first_seen_utc")
        or ""
    )


def newest_row(*rows: dict[str, str] | None) -> dict[str, str]:
    best: dict[str, str] = {}
    best_stamp = ""
    for row in rows:
        if not row:
            continue
        stamp = row_stamp(row)
        if not best or (stamp and stamp >= best_stamp):
            best = row
            best_stamp = stamp
    return best


def pult_key(row: dict[str, Any]) -> tuple[str, str]:
    return (str(row.get("station", "")).strip(), str(row.get("date", "")).strip())


def pult_index() -> dict[tuple[str, str], dict[str, str]]:
    return read_latest_index("weather_live_preprint_pult_*.csv", pult_key)


def passport_index() -> dict[tuple[str, str], dict[str, str]]:
    return read_latest_index("weather_city_passports_*.csv", pult_key)


def case_index() -> dict[tuple[str, str, str, str], dict[str, str]]:
    return read_latest_index("weather_case_outcome_tracker_*.csv", capture_key)


def closeout_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("station", "")).strip().upper(),
        str(row.get("date", "")).strip(),
        str(row.get("target_bucket") or row.get("bucket") or "").strip(),
    )


def closeout_index() -> dict[tuple[str, str, str], dict[str, str]]:
    return read_latest_index("weather_live_preprint_closeout_*.csv", closeout_key)


def proof_candidates() -> list[dict[str, str]]:
    by_key: dict[tuple[str, str, str, str], dict[str, str]] = {}
    paths = sorted(OUT.glob("weather_profit_ops_board_*.csv"), key=lambda path: path.stat().st_mtime)
    for path in paths:
        for row in read_csv(path):
            if row.get("execution_proof") != "fill_depth_ok":
                continue
            key = capture_key(row)
            if key == ("", "", "", ""):
                continue
            by_key[key] = row
    return list(by_key.values())


def bucket_kind(raw: Any) -> str:
    text = str(raw or "").strip().replace(" ", "")
    if not text:
        return "unknown"
    low = text.lower()
    if text.startswith(("≤", "<=")) or "orbelow" in low:
        return "lte"
    if text.startswith(("≥", ">=")) or "orhigher" in low:
        return "gte"
    nums = re.findall(r"-?\d+(?:\.\d+)?", text)
    if "-" in text and len(nums) >= 2:
        return "range"
    return "exact"


def bucket_value(raw: Any) -> float | None:
    text = str(raw or "").strip().replace(" ", "")
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    return float(match.group(0)) if match else None


def market_is_live(pult: dict[str, str]) -> bool:
    timing = pult.get("market_timing_status", "")
    if timing in {"after_market_end", "after_local_day_end", "closed", "historical_or_closed"}:
        return False
    minutes_left = fnum(pult.get("minutes_to_local_day_end"))
    if minutes_left is not None and minutes_left <= 0:
        return False
    return timing == "open_window"


def pult_latest_bucket(pult: dict[str, str] | None) -> float | None:
    if not pult:
        return None
    for field in ("source_lag_official_bucket", "current_bucket", "observed_market"):
        value = fnum(pult.get(field))
        if value is not None:
            return value
    return None


def outcome_from_pult(candidate: dict[str, str], pult: dict[str, str] | None) -> tuple[str | None, str]:
    latest = pult_latest_bucket(pult)
    target = bucket_value(candidate.get("bucket"))
    if latest is None or target is None:
        return (None, "")

    side = str(candidate.get("side", "")).upper()
    kind = bucket_kind(candidate.get("bucket", ""))
    day_after = local_day_after(candidate.get("station", ""), candidate.get("date", ""))
    live = market_is_live(pult or {}) and not day_after
    final_enough = pult_final_enough(pult, candidate.get("station", ""), candidate.get("date", ""))

    if "BUY YES" in side and kind == "exact":
        if latest > target:
            return ("provisional_loss_overshot", f"официальный pult уже выше цели {target:g}; latest {latest:g}")
        if latest == target:
            if live or not final_enough:
                return ("target_printed_day_still_alive", f"{target:g} уже напечатан, но финальный официальный слой ещё не закрыт")
            return ("provisional_win", f"{target:g} напечатан и pult/локальный день закрывают кейс")
        if live:
            return ("open_not_printed", f"ждём печать {target:g}; сейчас {latest:g}")
        if day_after and not final_enough:
            return ("needs_weather_fact", f"нужен финальный официальный слой; старый pult видел {latest:g}")
        return ("provisional_loss_not_printed", f"цель {target:g} не напечаталась; latest {latest:g}")

    return (None, "")


def local_day_after(station: str, date_text: str) -> bool:
    try:
        target = datetime.fromisoformat(date_text).date()
    except ValueError:
        return False
    tz_name = WU_META.get(str(station).strip().upper(), {}).get("timezone", "UTC")
    try:
        local_today = datetime.now(timezone.utc).astimezone(ZoneInfo(tz_name)).date()
    except Exception:
        local_today = datetime.now(timezone.utc).date()
    return local_today > target


def row_generated_after_local_day(row: dict[str, str] | None, station: str, date_text: str) -> bool:
    if not row:
        return False
    try:
        target = datetime.fromisoformat(date_text).date()
    except ValueError:
        return False
    stamp = row_stamp(row)
    if not stamp:
        return False
    try:
        generated = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return False
    tz_name = WU_META.get(str(station).strip().upper(), {}).get("timezone", "UTC")
    try:
        generated_local_date = generated.astimezone(ZoneInfo(tz_name)).date()
    except Exception:
        generated_local_date = generated.astimezone(timezone.utc).date()
    return generated_local_date > target


def pult_final_enough(pult: dict[str, str] | None, station: str, date_text: str) -> bool:
    if not pult:
        return False
    if row_generated_after_local_day(pult, station, date_text):
        return True
    text = " ".join(
        str(pult.get(field, ""))
        for field in (
            "market_timing_status",
            "observed_freshness_raw",
            "observed_freshness_corrected",
            "observed_freshness",
            "audit_status",
            "permission",
        )
    ).lower()
    return any(
        token in text
        for token in (
            "after_market_end",
            "after_local_day_end",
            "historical_or_closed",
            "not_live_day",
            "closed",
        )
    )


def premature_win(row: dict[str, str], pult: dict[str, str]) -> bool:
    if row.get("outcome_status") != "provisional_win" or not market_is_live(pult):
        return False
    if local_day_after(row.get("station", ""), row.get("date", "")):
        return False
    side = str(row.get("side", "")).upper()
    kind = bucket_kind(row.get("bucket", ""))
    return ("BUY YES" in side and kind in {"lte", "exact", "range"}) or ("BUY NO" in side and kind == "gte")


def status_group(row: dict[str, str], pult: dict[str, str]) -> str:
    if premature_win(row, pult):
        return "proof_open"
    outcome = row.get("outcome_status", "")
    if outcome == "provisional_win":
        return "proof_win"
    if outcome.startswith("provisional_loss"):
        return "proof_loss"
    if outcome.startswith("open") or outcome == "target_printed_day_still_alive":
        return "proof_open"
    return "proof_review"


def status_group_from_outcome(row: dict[str, str], pult: dict[str, str]) -> str:
    if premature_win(row, pult):
        return "proof_open"
    outcome = row.get("outcome_status", "")
    if outcome == "provisional_win":
        return "proof_win"
    if outcome.startswith("provisional_loss"):
        return "proof_loss"
    if outcome.startswith("open") or outcome == "target_printed_day_still_alive":
        return "proof_open"
    return "proof_review"


def realistic_pnl(price: float | None, group: str) -> float | None:
    if price is None or price <= 0:
        return None
    if group == "proof_win":
        return round((1.0 / price) - 1.0, 4)
    if group == "proof_loss":
        return -1.0
    return None


def is_watch_lesson(row: dict[str, Any]) -> bool:
    return str(row.get("lane", "")) in WATCH_LESSON_LANES


def watch_lesson_status(row: dict[str, Any]) -> str:
    outcome = str(row.get("outcome_status", ""))
    if outcome == "provisional_win":
        return "watch_win"
    if outcome.startswith("provisional_loss"):
        return "watch_loss"
    if outcome.startswith("open") or outcome == "target_printed_day_still_alive":
        return "watch_open"
    return "watch_review"


def unclean_profit_source(candidate: dict[str, str]) -> str:
    lane = str(candidate.get("lane", ""))
    reason = str(candidate.get("reason", ""))
    if "цена устарела" in reason or "стакан устарел" in reason or "stale_orderbook" in reason:
        return "stale signal/orderbook is review-only, not countable PnL"
    if lane not in COUNTABLE_PROOF_LANES:
        return f"lane {lane or 'missing'} is review-only, not countable PnL"
    if lane == "early_price_gap":
        return "old early_price_gap is lesson/review only, not clean earnings"
    if "пыльная цена" in reason:
        return "dust-price candidate is lesson/review only"
    return ""


def outcome_from_closeout(candidate: dict[str, str], closeout: dict[str, str] | None) -> tuple[str | None, str]:
    if not closeout:
        return (None, "")
    if "BUY YES" not in str(candidate.get("side", "")).upper():
        return (None, "")

    raw = str(closeout.get("outcome_status", ""))
    station = candidate.get("station", "")
    date_text = candidate.get("date", "")
    day_after = local_day_after(station, date_text)
    latest = closeout.get("latest_observed_bucket", "")

    if raw in {"overshot_yes_loss", "overshot_yes_loss_no_helped"}:
        return ("provisional_loss_overshot", f"WU/closeout уже выше цели; latest {latest}")
    if raw == "provisional_exact_hit":
        return ("provisional_win", "цель напечатана и closeout считает день закрытым")
    if raw == "target_printed_day_still_alive":
        if day_after:
            return ("provisional_win", "цель напечатана, локальный день уже завершён")
        return ("target_printed_day_still_alive", "цель напечатана, но локальный день ещё живой")
    if raw == "open_not_printed":
        if day_after:
            return ("provisional_loss_not_printed", f"локальный день завершён, цель не напечаталась; latest {latest}")
        return ("open_not_printed", f"цель ещё не напечаталась; latest {latest}")
    if raw == "needs_weather_fact":
        return ("needs_weather_fact", "нет финального погодного факта")
    return (None, "")


def outcome_from_case(candidate: dict[str, str], case: dict[str, str] | None, pult: dict[str, str]) -> tuple[str, str, str]:
    if not case:
        return ("proof_review", "proof_review", "нет case-tracker строки")

    outcome = case.get("outcome_status", "")
    station = candidate.get("station", "")
    date_text = candidate.get("date", "")
    side = str(candidate.get("side", "")).upper()
    if "BUY YES" in side and local_day_after(station, date_text):
        if outcome in {"open_not_printed", "open_inside_range"}:
            outcome = "provisional_loss_not_printed"
            lesson = f"локальный день завершён: {case.get('lesson', '')}".strip()
        elif outcome == "target_printed_day_still_alive":
            outcome = "provisional_win"
            lesson = "цель была напечатана, локальный день уже завершён"
        else:
            lesson = case.get("lesson", "")
    else:
        lesson = case.get("lesson", "")

    row = {**case, "outcome_status": outcome}
    group = status_group_from_outcome(row, pult)
    return (outcome, group, lesson)


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    captures = read_capture_index()
    pults = pult_index()
    passports = passport_index()
    cases = case_index()
    closeouts = closeout_index()

    for row in proof_candidates():
        key = pult_key(row)
        pult = newest_row(pults.get(key), passports.get(key))
        case = cases.get(capture_key(row), {})
        closeout = closeouts.get((row.get("station", "").strip().upper(), row.get("date", "").strip(), row.get("bucket", "").strip()))
        case_outcome, case_group, case_lesson = outcome_from_case(row, case, pult)
        closeout_outcome, closeout_lesson = outcome_from_closeout(row, closeout)
        pult_outcome, pult_lesson = outcome_from_pult(row, pult)
        if case and case_outcome != "proof_review":
            outcome = case_outcome
            group = case_group
            lesson = case_lesson
            outcome_source = "case_tracker"
        elif closeout_outcome:
            outcome = closeout_outcome
            group = status_group_from_outcome({**row, "outcome_status": outcome}, pult)
            lesson = closeout_lesson
            outcome_source = "rolling_closeout"
        elif pult_outcome:
            outcome = pult_outcome
            group = status_group_from_outcome({**row, "outcome_status": outcome}, pult)
            lesson = pult_lesson
            outcome_source = "pult_official_override"
        else:
            outcome, group, lesson = case_outcome, case_group, case_lesson
            outcome_source = "case_tracker"

        capture = captures.get(capture_proof_key(row), {})
        capture_ok = capture.get("capture_status") == "execution_proof_present" and capture.get("can_fill_1usd") == "yes"
        if not capture:
            group = "proof_review"
            lesson = f"{lesson}; no exact orderbook proof for this signal price".strip("; ")
            outcome_source = f"{outcome_source}_capture_missing"
        elif not capture_ok:
            group = "proof_review"
            lesson = f"{lesson}; latest orderbook proof is not fillable: {capture.get('capture_status', '')}".strip("; ")
            outcome_source = f"{outcome_source}_capture_review"

        unclean_reason = unclean_profit_source(row)
        if unclean_reason:
            group = "proof_review"
            lesson = f"{lesson}; {unclean_reason}".strip("; ")
            outcome_source = f"{outcome_source}_unclean"

        captured_price = fnum(capture.get("best_ask"))
        signal_price = fnum(row.get("entry_price"))
        if signal_price is None:
            signal_price = fnum(row.get("price"))
        execution_price = captured_price if captured_price is not None else signal_price
        pnl = realistic_pnl(execution_price, group)
        latest_pult = pult_latest_bucket(pult)
        latest_bucket = (
            case.get("latest_bucket")
            or ("" if latest_pult is None else f"{latest_pult:g}")
            or (closeout or {}).get("latest_observed_bucket")
            or (closeout or {}).get("latest_bucket", "")
        )
        if group == "proof_open" and outcome == "provisional_win":
            lesson = f"{lesson}; safety: локальный день ещё открыт, PnL заблокирован".strip("; ")
        rows.append(
            {
                "rank": row.get("rank", ""),
                "lane": row.get("lane", ""),
                "city": row.get("city", ""),
                "station": row.get("station", ""),
                "date": row.get("date", ""),
                "side": row.get("side", ""),
                "bucket": row.get("bucket", ""),
                "entry_price": row.get("entry_price") or row.get("price", ""),
                "entry_price_cents": row.get("entry_price_cents") or row.get("price_cents", ""),
                "execution_price": "" if execution_price is None else execution_price,
                "execution_price_cents": cents(execution_price),
                "price_basis": "captured_best_ask" if captured_price is not None else "signal_price",
                "latest_bucket": latest_bucket,
                "outcome_status": outcome,
                "execution_proof": row.get("execution_proof", ""),
                "status_group": group,
                "realistic_pnl_per_1usd": "" if pnl is None else pnl,
                "outcome_source": outcome_source,
                "lesson": lesson,
                "event_url": row.get("event_url", ""),
            }
        )

    order = {"proof_loss": 0, "proof_win": 1, "proof_open": 2, "proof_review": 3}
    rows.sort(key=lambda item: (order.get(str(item.get("status_group")), 9), str(item.get("date")), str(item.get("city"))))
    watch_rows = [{**row, "watch_lesson_status": watch_lesson_status(row)} for row in rows if is_watch_lesson(row)]
    rows = [row for row in rows if not is_watch_lesson(row)]
    watch_counts = Counter(row["watch_lesson_status"] for row in watch_rows)

    counts = Counter(row["status_group"] for row in rows)
    closed = [row for row in rows if row["status_group"] in {"proof_win", "proof_loss"}]
    pnl_values = [fnum(row["realistic_pnl_per_1usd"]) for row in closed]
    pnl_values = [value for value in pnl_values if value is not None]
    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "total_execution_proof": len(rows),
        "closed_execution_proof": len(closed),
        "counts": dict(counts),
        "watch_lessons_total": len(watch_rows),
        "watch_lesson_counts": dict(watch_counts),
        "watch_lesson_report": str(WATCH_REPORT_CSV),
        "realistic_pnl_per_1usd_closed_sum": round(sum(pnl_values), 4) if pnl_values else 0,
        "money_allowed": False,
        "rule": "count only canonical money-hunt rows with fill_depth_ok; WATCH_FAST is split into weather_watch_lesson_scorecard; old lesson lanes stay proof_review; PnL uses captured best ask when present; real money still requires manual go/no-go",
    }
    watch_summary = {
        "schema_version": 1,
        "generated_at_utc": summary["generated_at_utc"],
        "run_date": RUN_DATE,
        "total_watch_lessons": len(watch_rows),
        "counts": dict(watch_counts),
        "real_money": "OFF",
        "rule": "WATCH_FAST is learning only: count win/loss/open/review, never count PnL or READY.",
        "source_scorecard": str(REPORT_CSV),
    }
    return rows, summary, watch_rows, watch_summary


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Execution-Proof Scorecard - {RUN_DATE}",
        "",
        "Это маленькая честная доска: только те paper-кейсы, где был снят стакан, есть `fill_depth_ok`, и вход пришёл из чистой money-hunt дорожки.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- execution-proof кейсов: `{summary['total_execution_proof']}`",
        f"- закрытых execution-proof: `{summary['closed_execution_proof']}`",
        f"- статусы: `{summary['counts']}`",
        f"- realistic PnL/$1 по закрытым: `{summary['realistic_pnl_per_1usd_closed_sum']}`",
        "- цена для PnL: `captured best ask`, если стакан был снят",
        "- real money: `OFF`",
        "",
        "## Кейсы",
        "",
        "| # | Lane | City | Bucket | Signal | Exec | Latest | Outcome | PnL/$1 | Lesson |",
        "|---:|---|---|---:|---:|---:|---:|---|---:|---|",
    ]
    for row in rows:
        lines.append(
            "| {rank} | {lane} | {city} | {bucket} | {signal} | {exec_price} | {latest} | `{outcome}` | {pnl} | {lesson} |".format(
                rank=row.get("rank", ""),
                lane=row.get("lane", ""),
                city=row.get("city", ""),
                bucket=row.get("bucket", ""),
                signal=row.get("entry_price_cents") or row.get("entry_price", ""),
                exec_price=row.get("execution_price_cents") or row.get("execution_price", ""),
                latest=row.get("latest_bucket", ""),
                outcome=row.get("outcome_status", ""),
                pnl=row.get("realistic_pnl_per_1usd", ""),
                lesson=row.get("lesson", ""),
            )
        )
    lines.extend(
        [
            "",
            "## Решение",
            "",
            "- если эта доска набирает повторяемые закрытые win без перескоков, готовим micro-live;",
            "- если win держится только на 1-2 случаях, продолжаем paper;",
            "- если появляется overshot у execution-proof, режем правило входа.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_watch_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather WATCH Lesson Scorecard - {RUN_DATE}",
        "",
        "Это отдельная учебная доска для `WATCH_FAST`. Она не считается PnL и не является доказанной paper-сделкой.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- WATCH-уроков: `{summary['total_watch_lessons']}`",
        f"- статусы: `{summary['counts']}`",
        "- real money: `OFF`",
        "- правило: WATCH показывает, что надо изучить; proof/PnL живут отдельно.",
        "",
        "## Уроки",
        "",
        "| # | Status | City | Side | Bucket | Signal | Exec | Latest | Outcome | Lesson |",
        "|---:|---|---|---|---:|---:|---:|---:|---|---|",
    ]
    for row in rows:
        lines.append(
            "| {rank} | `{status}` | {city} | {side} | {bucket} | {signal} | {exec_price} | {latest} | `{outcome}` | {lesson} |".format(
                rank=row.get("rank", ""),
                status=row.get("watch_lesson_status", ""),
                city=row.get("city", ""),
                side=row.get("side", ""),
                bucket=row.get("bucket", ""),
                signal=row.get("entry_price_cents") or row.get("entry_price", ""),
                exec_price=row.get("execution_price_cents") or row.get("execution_price", ""),
                latest=row.get("latest_bucket", ""),
                outcome=row.get("outcome_status", ""),
                lesson=row.get("lesson", ""),
            )
        )
    lines.extend(
        [
            "",
            "## Как читать",
            "",
            "- `watch_win`: идея была правильной по исходу, но это не доказанный вход;",
            "- `watch_loss`: идея была неправильной или слишком ранней/высокой;",
            "- `watch_open`: исход ещё живой;",
            "- `watch_review`: цена, стакан или источник слишком грязные для вывода.",
        ]
    )
    WATCH_REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary, watch_rows, watch_summary = build_rows()
    write_csv(REPORT_CSV, rows)
    REPORT_JSON.write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_md(rows, summary)
    write_watch_csv(WATCH_REPORT_CSV, watch_rows)
    WATCH_REPORT_JSON.write_text(
        json.dumps({"summary": watch_summary, "rows": watch_rows}, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_watch_md(watch_rows, watch_summary)
    print(REPORT_MD)
    print(REPORT_CSV)
    print(REPORT_JSON)
    print(WATCH_REPORT_MD)
    print(WATCH_REPORT_CSV)
    print(WATCH_REPORT_JSON)


if __name__ == "__main__":
    main()
