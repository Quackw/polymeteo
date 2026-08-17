#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any


def configure_csv_field_limit() -> int:
    limit = sys.maxsize
    while True:
        try:
            csv.field_size_limit(limit)
            return limit
        except OverflowError:
            limit //= 10


CSV_FIELD_LIMIT = configure_csv_field_limit()

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

OUT_CSV = OUT / f"weather_profit_ops_board_{RUN_DATE}.csv"
OUT_MD = OUT / f"weather_profit_ops_board_{RUN_DATE}.md"
OUT_JSON = OUT / f"weather_profit_ops_board_{RUN_DATE}.json"
MONEY_HUNT_CSV = OUT / f"weather_money_hunt_board_{RUN_DATE}.csv"
MAX_CAPTURE_AGE_MIN = 5.0
MAX_PRICE_DRIFT = 0.0025
MAX_CHEAP_RELATIVE_ASK_MULTIPLIER = 2.0
CHEAP_PRICE_FOR_RELATIVE_DRIFT = 0.01
CANONICAL_EXECUTION_PROOF_LANES = {
    "manual_money_hunt",
    "fast_watch_money_hunt",
    "source_lag_wu_shift",
    "upper_bucket_fade_no",
}


FIELDS = [
    "rank",
    "lane",
    "verdict",
    "city",
    "station",
    "date",
    "side",
    "bucket",
    "price",
    "price_cents",
    "weather",
    "source",
    "market",
    "execution_proof",
    "money_label",
    "action_now",
    "reason",
    "event_url",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def latest_file(pattern: str) -> Path | None:
    files = sorted(OUT.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    return files[0] if files else None


def read_csv(path: Path | None) -> list[dict[str, str]]:
    if path is None or not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path | None) -> dict[str, Any]:
    if path is None or not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def capture_key(row: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(row.get("station", "")).strip().upper(),
        str(row.get("date", "")).strip(),
        str(row.get("side", "")).strip().upper(),
        str(row.get("bucket", "")).strip(),
    )


def latest_capture_rows() -> dict[tuple[str, str, str, str], dict[str, str]]:
    out: dict[tuple[str, str, str, str], dict[str, str]] = {}
    paths = sorted(OUT.glob("weather_execution_proof_capture_*.csv"), key=lambda path: path.stat().st_mtime)
    for path in paths:
        for row in read_csv(path):
            key_value = capture_key(row)
            if key_value != ("", "", "", ""):
                out[key_value] = row
    return out


def fnum(value: Any) -> float | None:
    if value in (None, "", "None"):
        return None
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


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


def age_minutes(value: Any) -> float | None:
    parsed = parse_dt(value)
    if parsed is None:
        return None
    return round((datetime.now(timezone.utc) - parsed).total_seconds() / 60.0, 1)


def ask_still_matches_signal(entry_price: float | None, best_ask: float | None) -> bool:
    if entry_price is None or best_ask is None:
        return False
    absolute_ok = best_ask <= entry_price + MAX_PRICE_DRIFT
    relative_ok = entry_price > CHEAP_PRICE_FOR_RELATIVE_DRIFT or best_ask <= entry_price * MAX_CHEAP_RELATIVE_ASK_MULTIPLIER
    return absolute_ok and relative_ok


def cents(value: Any) -> str:
    price = fnum(value)
    if price is None:
        return ""
    return f"{price * 100:.2f}".rstrip("0").rstrip(".") + "c"


def bucket_number(value: Any) -> float | None:
    if value in (None, "", "None"):
        return None
    text = str(value).strip().replace("≤", "").replace(">=", "").replace("+", "")
    try:
        return float(text)
    except ValueError:
        return None


def exact_bucket_number(value: Any) -> float | None:
    text = str(value or "").strip()
    if not text or text.startswith(("≤", "<=", "≥", ">=")) or "-" in text:
        return None
    return fnum(text)


def pult_latest_bucket(pult: dict[str, str] | None) -> float | None:
    if not pult:
        return None
    for field in ("source_lag_official_bucket", "current_bucket", "observed_market"):
        value = fnum(pult.get(field))
        if value is not None:
            return value
    return None


def receiver_no_price(row: dict[str, Any], pult: dict[str, str] | None) -> float | None:
    for value in (
        row.get("market_receiver_yes"),
        (pult or {}).get("market_receiver_yes"),
    ):
        yes_price = fnum(value)
        if yes_price is not None and 0 <= yes_price <= 1:
            return round(1 - yes_price, 6)
    return None


def exact_yes_finality_guard(row: dict[str, Any], pult: dict[str, str] | None) -> str:
    if "BUY YES" not in str(row.get("side", "")).upper():
        return ""
    target = exact_bucket_number(row.get("bucket"))
    if target is None:
        return ""

    latest = pult_latest_bucket(pult)
    if latest is not None and latest > target:
        return f"OVERSHOT_GUARD: официальный bucket уже {latest:g}, выше цели {target:g}"

    timing = (pult or {}).get("market_timing_status", "")
    core = (pult or {}).get("weather_core_direction", "")
    remaining = fnum((pult or {}).get("remaining_gain_market"))
    forecast_gap = fnum((pult or {}).get("forecast_above_current"))
    receiver = fnum((pult or {}).get("market_receiver_bucket"))
    if receiver is not None and receiver > target:
        return f"OVERSHOT_GUARD: receiver уже выше цели {target:g} -> {receiver:g}"
    if latest is not None and latest >= target and timing == "open_window":
        still_heating = core == "heating_active" or (remaining is not None and remaining > 0.3) or (
            forecast_gap is not None and forecast_gap > 0.3
        )
        if still_heating:
            return f"FINALITY_GUARD: {target:g} уже напечатан, но день ещё способен уйти выше"
    return ""


def apply_exact_yes_guard(row: dict[str, Any], pult: dict[str, str] | None) -> dict[str, Any]:
    guard = exact_yes_finality_guard(row, pult)
    if not guard:
        return row
    row["verdict"] = "WATCH_NO_MONEY"
    row["execution_proof"] = "blocked_by_exact_yes_finality_guard"
    row["money_label"] = "NO_MONEY"
    row["action_now"] = "не считать сделкой; ждать финальный receiver или смотреть NO/следующий bucket отдельно"
    row["reason"] = f"{row.get('reason', '')}; {guard}".strip("; ")
    return row


def row_item(
    *,
    rank: int,
    lane: str,
    verdict: str,
    city: str,
    station: str,
    date: str,
    side: str,
    bucket: str,
    price: str,
    weather: str,
    source: str,
    market: str,
    action_now: str,
    reason: str,
    event_url: str,
    execution_proof: str = "",
    money_label: str = "",
) -> dict[str, Any]:
    return {
        "rank": rank,
        "lane": lane,
        "verdict": verdict,
        "city": city,
        "station": station,
        "date": date,
        "side": side,
        "bucket": bucket,
        "price": price,
        "price_cents": cents(price),
        "weather": weather,
        "source": source,
        "market": market,
        "execution_proof": execution_proof,
        "money_label": money_label,
        "action_now": action_now,
        "reason": reason,
        "event_url": event_url,
    }


def has_hard_no_stop(reason: str) -> bool:
    return any(
        marker in reason
        for marker in (
            "нельзя брать NO против winner",
            "рынок сам держит",
            "инверсия adjacent",
            "нижний bucket не умирает",
        )
    )


def build_rows() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    pult_path = latest_file("weather_live_preprint_pult_*.csv")
    money_hunt_path = latest_file("weather_money_hunt_board_*.csv")
    wu_path = latest_file("weather_peak_shift_wu_watch_*.csv")
    early_path = latest_file("weather_early_price_gap_watch_*.csv")
    repair_path = latest_file("weather_freshness_repair_board_*.csv")
    closeout_path = latest_file("weather_live_preprint_closeout_*.csv")
    control_path = latest_file("weather_system_control_board_*.json")

    pult = read_csv(pult_path)
    money_hunt_rows = read_csv(money_hunt_path or MONEY_HUNT_CSV)
    wu_rows = read_csv(wu_path)
    early_rows = read_csv(early_path)
    repair_rows = read_csv(repair_path)
    closeout_rows = read_csv(closeout_path)
    control = read_json(control_path)
    capture_rows = latest_capture_rows()
    pult_by_key = {
        (row.get("station", "").strip().upper(), row.get("date", "").strip()): row
        for row in pult
        if row.get("station") and row.get("date")
    }

    rows: list[dict[str, Any]] = []
    rank = 1
    seen_trade_keys: set[tuple[str, str, str, str]] = set()

    for row in money_hunt_rows:
        if row.get("hunt_status") != "MANUAL_$1_REVIEW":
            continue
        side = row.get("side", "")
        if "BUY YES" not in side.upper() and "BUY NO" not in side.upper():
            continue
        item = row_item(
            rank=rank,
            lane="manual_money_hunt",
            verdict="PAPER_REVIEW",
            city=row.get("city", ""),
            station=row.get("station", ""),
            date=row.get("date", ""),
            side=side,
            bucket=row.get("bucket", ""),
            price=row.get("price", ""),
            weather=f"{row.get('weather_alignment', '')}; {row.get('weather_core', '')}; age {row.get('fact_age_min', '')}m",
            source="MANUAL_$1_REVIEW; ручной source-check обязателен",
            market=f"цена {row.get('price_cents', '')}; quote age {row.get('quote_age_min', '')}m",
            action_now="вести paper/review, снять стакан, деньги только после ручного go/no-go",
            reason=row.get("reason", ""),
            event_url=row.get("event_url", ""),
        )
        item = apply_exact_yes_guard(item, pult_by_key.get((item["station"].strip().upper(), item["date"].strip())))
        rows.append(item)
        seen_trade_keys.add(capture_key(item))
        rank += 1

    for row in money_hunt_rows:
        if row.get("hunt_status") != "WATCH_FAST":
            continue
        side = row.get("side", "")
        if "BUY YES" not in side.upper() and "BUY NO" not in side.upper():
            continue
        dedupe_key = (
            row.get("station", "").strip().upper(),
            row.get("date", "").strip(),
            side.strip().upper(),
            row.get("bucket", "").strip(),
        )
        if dedupe_key in seen_trade_keys:
            continue
        item = row_item(
            rank=rank,
            lane="fast_watch_money_hunt",
            verdict="WATCH_NO_MONEY" if has_hard_no_stop(row.get("reason", "")) else "PAPER_REVIEW",
            city=row.get("city", ""),
            station=row.get("station", ""),
            date=row.get("date", ""),
            side=side,
            bucket=row.get("bucket", ""),
            price=row.get("price", ""),
            weather=f"{row.get('weather_alignment', '')}; {row.get('weather_core', '')}; age {row.get('fact_age_min', '')}m",
            source=f"WATCH_FAST; quote age {row.get('quote_age_min', '')}m",
            market=f"цена {row.get('price_cents', '')}",
            action_now=(
                "оставить как урок/отбраковку: hard NO stop, не считать paper"
                if has_hard_no_stop(row.get("reason", ""))
                else "держать на ручной проверке; свежий стакан решает, денег без go/no-go нет"
            ),
            reason=row.get("reason", ""),
            event_url=row.get("event_url", ""),
        )
        item = apply_exact_yes_guard(item, pult_by_key.get((item["station"].strip().upper(), item["date"].strip())))
        rows.append(item)
        seen_trade_keys.add(capture_key(item))
        rank += 1

    for row in early_rows:
        if not str(row.get("status", "")).startswith("early_"):
            continue
        if capture_key({"station": row.get("station", ""), "date": row.get("date", ""), "side": row.get("side", ""), "bucket": row.get("contract", "")}) in seen_trade_keys:
            continue
        rows.append(
            row_item(
                rank=rank,
                lane="early_price_gap",
                verdict="PAPER_ONLY",
                city=row.get("city", ""),
                station=row.get("station", ""),
                date=row.get("date", ""),
                side=row.get("side", ""),
                bucket=row.get("contract", ""),
                price=row.get("price", ""),
                weather=f"{row.get('weather_core', '')}; {row.get('weather_alignment', '')}",
                source="fresh-weather-check",
                market="цена есть, но нужен closeout",
                action_now="записать/вести paper, не деньги",
                reason=row.get("reason", ""),
                event_url=row.get("event_url", ""),
            )
        )
        rank += 1

    for row in wu_rows:
        if row.get("wu_watch_status") != "official_shift_early_gap":
            continue
        if capture_key({"station": row.get("station", ""), "date": row.get("date", ""), "side": "BUY YES", "bucket": row.get("wu_bucket", "")}) in seen_trade_keys:
            continue
        wu_bucket = bucket_number(row.get("wu_bucket"))
        live_max = fnum(row.get("live_max_c"))
        already_overshot = wu_bucket is not None and live_max is not None and live_max > wu_bucket
        verdict = "WATCH_NO_MONEY" if already_overshot else "PAPER_REVIEW"
        action_now = (
            "не покупать этот YES: live уже выше bucket; учить как overshot"
            if already_overshot
            else "проверить задержку и занести в evidence"
        )
        reason = row.get("reason", "")
        if already_overshot:
            reason = (
                f"OVERSHOT_GUARD: WU bucket {wu_bucket:g}, live уже {live_max:g}; "
                "для BUY YES exact это поздно, смотреть NO/следующий bucket только после review"
            )
        item = row_item(
            rank=rank,
            lane="source_lag_wu_shift",
            verdict=verdict,
            city=row.get("city", ""),
            station=row.get("station", ""),
            date=row.get("date", ""),
            side="BUY YES",
            bucket=row.get("wu_bucket", ""),
            price=row.get("wu_receiver_yes_price", ""),
            weather=f"WU max {row.get('wu_max', '')}; live {row.get('live_max_c', '')}",
            source=f"WU shift; live freshness {row.get('live_freshness', '')}",
            market="WU сдвинул bucket раньше рынка",
            action_now=action_now,
            reason=reason,
            event_url=row.get("event_url", ""),
        )
        item = apply_exact_yes_guard(item, pult_by_key.get((item["station"].strip().upper(), item["date"].strip())))
        rows.append(item)
        rank += 1

        pult_row = pult_by_key.get((row.get("station", "").strip().upper(), row.get("date", "").strip()))
        receiver_bucket = bucket_number(row.get("market_receiver_bucket") or (pult_row or {}).get("market_receiver_bucket"))
        no_price = receiver_no_price(row, pult_row)
        if (
            already_overshot
            and wu_bucket is not None
            and receiver_bucket is not None
            and receiver_bucket > wu_bucket
            and no_price is not None
        ):
            rows.append(
                row_item(
                    rank=rank,
                    lane="upper_bucket_fade_no",
                    verdict="PAPER_REVIEW",
                    city=row.get("city", ""),
                    station=row.get("station", ""),
                    date=row.get("date", ""),
                    side="BUY NO",
                    bucket=f"{receiver_bucket:g}",
                    price=f"{no_price:g}",
                    weather=f"WU max {row.get('wu_max', '')}; live {row.get('live_max_c', '')}",
                    source=f"WU lower than market receiver; live freshness {row.get('live_freshness', '')}",
                    market=f"upper bucket {receiver_bucket:g} still priced by market",
                    action_now="вести paper NO против умирающего верхнего bucket; деньги без ручного go/no-go нельзя",
                    reason=(
                        f"UPPER_BUCKET_FADE: WU bucket {wu_bucket:g} ниже market receiver {receiver_bucket:g}; "
                        "это не BUY YES снизу, а проверка NO против верхнего bucket"
                    ),
                    event_url=row.get("event_url", ""),
                )
            )
            rank += 1

    for row in pult:
        if row.get("preprint_status") in {"preprint_pair_watch", "preprint_yes_watch"}:
            rows.append(
                row_item(
                    rank=rank,
                    lane=row.get("preprint_status", ""),
                    verdict="PAPER_ONLY",
                    city=row.get("city", ""),
                    station=row.get("station", ""),
                    date=row.get("date", ""),
                    side="BUY YES watch",
                    bucket=row.get("next_bucket", ""),
                    price=row.get("next_yes_price", ""),
                    weather=f"{row.get('weather_alignment', '')}; {row.get('weather_core_direction', '')}; age {row.get('observed_age_minutes_corrected', '')}m",
                    source=f"official {row.get('official_source_status', '')}; freshness {row.get('observed_freshness_corrected', '')}",
                    market=f"current {row.get('current_bucket', '')}; next {row.get('next_bucket', '')}; pair {cents(row.get('paired_cost', ''))}",
                    action_now="вести paper/watch; ждать цены лучше или финала",
                    reason=row.get("reason", ""),
                    event_url=row.get("event_url", ""),
                )
            )
            rank += 1

    for row in pult:
        if row.get("preprint_status") == "source_review_conflict":
            rows.append(
                row_item(
                    rank=rank,
                    lane="source_review",
                    verdict="WATCH_NO_MONEY",
                    city=row.get("city", ""),
                    station=row.get("station", ""),
                    date=row.get("date", ""),
                    side="BUY YES watch",
                    bucket=row.get("next_bucket", ""),
                    price=row.get("next_yes_price", ""),
                    weather=f"{row.get('weather_alignment', '')}; {row.get('weather_core_direction', '')}",
                    source="источники спорят",
                    market="может быть edge через конфликт",
                    action_now="держать в source-review",
                    reason=row.get("reason", ""),
                    event_url=row.get("event_url", ""),
                )
            )
            rank += 1

    for row in repair_rows:
        if row.get("priority") == "1":
            rows.append(
                row_item(
                    rank=rank,
                    lane="repair_blocker",
                    verdict="FIX_FIRST",
                    city=row.get("city", ""),
                    station=row.get("station", ""),
                    date=row.get("date", ""),
                    side="",
                    bucket="",
                    price="",
                    weather=row.get("freshness", ""),
                    source=row.get("repair_bucket", ""),
                    market=row.get("market_timing_status", ""),
                    action_now=row.get("repair_action", ""),
                    reason=row.get("why_it_matters", ""),
                    event_url="",
                )
            )
            rank += 1

    open_closeouts = [
        row
        for row in closeout_rows
        if str(row.get("outcome_status", "")).startswith("open")
        or row.get("outcome_status") == "target_printed_day_still_alive"
    ]
    for row in rows:
        side_text = str(row.get("side", "")).upper()
        is_trade_side = ("BUY YES" in side_text or "BUY NO" in side_text) and "WATCH" not in side_text
        if not is_trade_side and row["verdict"] in {"PAPER_ONLY", "PAPER_REVIEW", "PAPER_MATH_ONLY"}:
            row["verdict"] = "WATCH_NO_MONEY"
            row["execution_proof"] = "watch_only"
            row["money_label"] = "NO_MONEY"
            row["action_now"] = "наблюдать, но не считать сделкой"
            row["reason"] = f"{row.get('reason', '')}; side={row.get('side', '')} не является входом".strip("; ")
            continue
        price = fnum(row.get("price"))
        if row["verdict"] in {"PAPER_ONLY", "PAPER_REVIEW"}:
            if price is None:
                row["execution_proof"] = "no_price"
                row["money_label"] = "NO_MONEY"
                continue
            row["execution_proof"] = "missing_fill_depth"
            row["money_label"] = "NO_MONEY"
            if row["verdict"] == "PAPER_ONLY":
                row["verdict"] = "PAPER_MATH_ONLY"
                row["market"] = f"{row.get('market', '')}; стакан/fill не доказан".strip("; ")
                row["action_now"] = "вести как урок/математику, не как вход"
                row["reason"] = f"{row.get('reason', '')}; без fill/depth это не сделка".strip("; ")
        elif row["verdict"] == "WATCH_NO_MONEY":
            row["execution_proof"] = "watch_only"
            row["money_label"] = "NO_MONEY"
        elif row["verdict"] == "FIX_FIRST":
            row["execution_proof"] = "repair_first"
            row["money_label"] = "NO_MONEY"

    for row in rows:
        side_text = str(row.get("side", "")).upper()
        is_trade_side = ("BUY YES" in side_text or "BUY NO" in side_text) and "WATCH" not in side_text
        if not is_trade_side:
            continue
        if row.get("lane") not in CANONICAL_EXECUTION_PROOF_LANES:
            row["execution_proof"] = "noncanonical_lane_review"
            row["money_label"] = "NO_MONEY"
            row["reason"] = (
                f"{row.get('reason', '')}; lane={row.get('lane', '')} не является чистым money-hunt входом"
            ).strip("; ")
            row["action_now"] = "оставить как урок/review, не считать сделкой"
            continue
        proof = capture_rows.get(capture_key(row))
        if not proof:
            continue
        if "OVERSHOT_GUARD" in str(row.get("reason", "")):
            row["execution_proof"] = "blocked_by_overshot_guard"
            row["money_label"] = "NO_MONEY"
            row["reason"] = (
                f"{row.get('reason', '')}; стакан может быть снят, но это не разрешает BUY YES после перескока"
            ).strip("; ")
            continue
        status = proof.get("capture_status", "")
        can_fill = proof.get("can_fill_1usd", "")
        capture_age = age_minutes(proof.get("captured_at_utc"))
        best_ask = fnum(proof.get("best_ask"))
        entry_price = fnum(row.get("price"))
        if capture_age is None or capture_age > MAX_CAPTURE_AGE_MIN:
            if row.get("execution_proof") == "missing_fill_depth":
                row["execution_proof"] = "stale_orderbook_proof"
            row["money_label"] = "NO_MONEY"
            row["reason"] = (
                f"{row.get('reason', '')}; стакан устарел: {capture_age if capture_age is not None else 'unknown'}m"
            ).strip("; ")
            continue
        if not ask_still_matches_signal(entry_price, best_ask):
            if row.get("execution_proof") == "missing_fill_depth":
                row["execution_proof"] = "ask_moved"
            row["money_label"] = "NO_MONEY"
            row["reason"] = (
                f"{row.get('reason', '')}; best ask уже не совпадает с ценой сигнала"
            ).strip("; ")
            continue
        if status == "execution_proof_present" and can_fill == "yes":
            row["verdict"] = "EXECUTION_PROOF_ONLY"
            row["execution_proof"] = "fill_depth_ok"
            row["money_label"] = "PAPER_EXECUTION_PROOF"
            row["market"] = (
                f"{row.get('market', '')}; best ask {proof.get('best_ask', '')}; "
                f"depth ${proof.get('book_depth_usd', '')}"
            ).strip("; ")
            row["action_now"] = "вести как доказанный paper; деньги всё ещё только после ручного go/no-go"
            row["reason"] = (
                f"{row.get('reason', '')}; стакан снят: {proof.get('reason', '')}"
            ).strip("; ")
        elif row.get("execution_proof") == "missing_fill_depth":
            row["execution_proof"] = status or row["execution_proof"]
            row["reason"] = (
                f"{row.get('reason', '')}; стакан: {proof.get('reason', '')}"
            ).strip("; ")

    micro_live_allowed = False
    proof_rows = [row for row in rows if row["verdict"] == "EXECUTION_PROOF_ONLY"]
    cheap_proof_rows = [
        row for row in proof_rows if (fnum(row.get("price")) is not None and fnum(row.get("price")) <= 0.001)
    ]
    if proof_rows and open_closeouts:
        micro_live_reason = (
            f"есть execution-proof кандидаты: {len(proof_rows)}, "
            f"но открытых paper исходов: {len(open_closeouts)}; real money остаётся OFF"
        )
    elif cheap_proof_rows:
        micro_live_reason = "есть дешёвый execution-proof кандидат, но нужен ручной go/no-go"
    elif proof_rows:
        micro_live_reason = "есть execution-proof кандидаты, но цена не micro-live; нужен ручной go/no-go"
    else:
        micro_live_reason = "нет execution-proof кандидата; real money остаётся OFF"

    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
            "input_files": {
                "pult": str(pult_path) if pult_path else "",
                "money_hunt": str(money_hunt_path or MONEY_HUNT_CSV),
                "wu_watch": str(wu_path) if wu_path else "",
            "early_price": str(early_path) if early_path else "",
            "repair": str(repair_path) if repair_path else "",
            "closeout": str(closeout_path) if closeout_path else "",
            "control": str(control_path) if control_path else "",
            "execution_capture": str(latest_file("weather_execution_proof_capture_*.csv") or ""),
        },
        "rows": len(rows),
        "verdict_counts": dict(Counter(str(row["verdict"]) for row in rows)),
        "lane_counts": dict(Counter(str(row["lane"]) for row in rows)),
        "open_closeouts": len(open_closeouts),
        "system_decision": control.get("decision", ""),
        "micro_live_allowed": micro_live_allowed,
        "micro_live_reason": micro_live_reason,
        "execution_policy": "only canonical money-hunt lanes can become EXECUTION_PROOF_ONLY; lesson/review lanes never count as trades",
    }
    return rows, summary


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})


def write_md(rows: list[dict[str, Any]], summary: dict[str, Any]) -> None:
    lines = [
        f"# Weather Profit Ops Board - {RUN_DATE}",
        "",
        "Операционный пульт: что делать сейчас, чтобы двигаться к плюсу без хаоса.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- system decision: `{summary.get('system_decision')}`",
        f"- micro-live allowed: `{summary.get('micro_live_allowed')}`",
        f"- причина: {summary.get('micro_live_reason')}",
        f"- open paper closeouts: `{summary.get('open_closeouts')}`",
        f"- verdicts: `{summary.get('verdict_counts')}`",
        "",
        "## Сейчас",
        "",
        "| # | Вердикт | Lane | Город | Side | Bucket | Цена | Исполнение | Что делать |",
        "|---:|---|---|---|---|---:|---:|---|---|",
    ]
    for row in rows[:25]:
        lines.append(
            "| {rank} | {verdict} | {lane} | {city} | {side} | {bucket} | {price_cents} | {execution} | {action} |".format(
                rank=row.get("rank", ""),
                verdict=row.get("verdict", ""),
                lane=row.get("lane", ""),
                city=row.get("city", ""),
                side=row.get("side", ""),
                bucket=row.get("bucket", ""),
                price_cents=row.get("price_cents", ""),
                execution=row.get("execution_proof", ""),
                action=row.get("action_now", ""),
            )
        )

    lines.extend(
        [
            "",
            "## Жёсткие Правила",
            "",
            "1. Деньги не включаются, если источник missing/stale.",
            "2. Деньги не включаются, если source-review не разобран.",
            "3. Деньги не включаются, если рынок уже догнал цену.",
            "4. Деньги не включаются, если нет fill/depth доказательства.",
            "5. Micro-live возможен только после ручного go/no-go и только минимальной суммой.",
            "6. Каждый вход сначала должен оставить след: погода, цена, bucket, причина, стакан.",
            "",
            "## Следующий рабочий порядок",
            "",
            "- чинить `FIX_FIRST` первым;",
            "- paper-кандидаты вести до исхода;",
            "- source-review не выбрасывать, но не трогать деньгами;",
            "- если есть только цена без стакана/fill, это `PAPER_MATH_ONLY`, не вход;",
            "- старые lesson/review дорожки не становятся сделкой даже при наличии стакана;",
            "- к micro-live обсуждаем только `EXECUTION_PROOF_ONLY`.",
        ]
    )
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    rows, summary = build_rows()
    write_csv(OUT_CSV, rows)
    OUT_JSON.write_text(
        json.dumps({**summary, "items": rows}, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_md(rows, summary)
    print(OUT_MD)
    print(OUT_CSV)
    print(OUT_JSON)


if __name__ == "__main__":
    main()
