#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
import json
import os
import sys
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("WEATHER_HUNT_ROOT", Path.cwd()))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.paper_decision_trace import build_decision_trace, weather_time

OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()
PACK_CSV = OUT / f"weather_live_launch_pack_{RUN_DATE}.csv"
TRIAGE_CSV = OUT / f"weather_watch_triage_board_{RUN_DATE}.csv"
EXECUTION_SNAPSHOT_CSV = OUT / f"weather_execution_snapshot_{RUN_DATE}.csv"
STATE_JSON = OUT / "weather_ready_telegram_notifier_state.json"
REPORT_JSON = OUT / f"weather_ready_telegram_notifier_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_ready_telegram_notifier_{RUN_DATE}.md"
PROOF_JOURNAL = OUT / "weather_telegram_signal_proof.jsonl"
OPERATOR_SHADOW_JOURNAL = (
    OUT / "telegram_operator_console" / "shadow_journal.jsonl"
)
FIFTH_LAYER_JOURNAL = Path(
    os.environ.get(
        "WEATHER_FIFTH_LAYER_JOURNAL",
        OUT / "aviation_weather_enriched_v1" / "journal.jsonl",
    )
)
LOCK_PATH = OUT / "weather_ready_telegram_notifier.lock"
SOURCE_ALIGNMENT_CSV = OUT / f"settlement_source_alignment_audit_{RUN_DATE}.csv"
HERBIE_EXPORT = Path(
    os.environ.get(
        "WEATHER_HERBIE_BUCKET_EXPORT",
        ROOT / "inputs" / "herbie" / "rolling_bucket_probabilities.jsonl",
    )
)
IFS_EXPORT = Path(
    os.environ.get("WEATHER_IFS_SHADOW_EXPORT", ROOT / "outputs" / "models" / "ifs_tmax_shadow.jsonl")
)
AIFS_EXPORT = Path(
    os.environ.get("WEATHER_AIFS_SHADOW_EXPORT", ROOT / "outputs" / "models" / "aifs_tmax_shadow.jsonl")
)
MAX_HERBIE_AGE_HOURS = float(os.environ.get("WEATHER_HERBIE_MAX_AGE_HOURS", "18"))
MAX_IFS_AGE_HOURS = float(os.environ.get("WEATHER_IFS_MAX_AGE_HOURS", "12"))
MAX_AIFS_AGE_HOURS = float(os.environ.get("WEATHER_AIFS_MAX_AGE_HOURS", "12"))

EXECUTOR_ENV = Path(os.environ.get("POLYMETEO_EXECUTOR_ENV", "/opt/polymeteo_executor/.env"))
FINAL_CONFIRM_TEXT = "РУЧНАЯ ПОКУПКА НА POLYMARKET"
MAX_READY_PRICE = float(os.environ.get("WEATHER_LIVE_READY_MAX_PRICE", "0.10"))
MAX_FACT_AGE_MIN = float(os.environ.get("WEATHER_LIVE_MAX_FACT_AGE_MIN", "10"))
MAX_QUOTE_AGE_MIN = float(os.environ.get("WEATHER_LIVE_MAX_QUOTE_AGE_MIN", "2.0"))
MAX_BOOK_AGE_MIN = float(os.environ.get("WEATHER_LIVE_MAX_BOOK_AGE_MIN", "2.5"))
MIN_BOOK_DEPTH_USD = float(os.environ.get("WEATHER_LIVE_MIN_BOOK_DEPTH_USD", "1.0"))
ALLOW_PREPRINT_TELEGRAM = os.environ.get("WEATHER_READY_ALLOW_PREPRINT_TELEGRAM", "false").lower() == "true"
# The channel is for two useful manual-review cards only: an early WeatherBuck
# hypothesis with a fresh re-check, or a separately proven fast paper event.
# READY rows remain observable in the internal report, but are not sent.
STRICT_TELEGRAM_ENABLED = False
# Quiet observations stay in the launch pack and proof journal, but never go
# to Telegram.  This is deliberately not an environment toggle: the channel
# is reserved for actionable manual-review signals.
SCOUT_TELEGRAM_ENABLED = False
MAX_SCOUT_PRICE = float(os.environ.get("WEATHER_SCOUT_MAX_PRICE", "0.35"))
MAX_SCOUT_FACT_AGE_MIN = float(os.environ.get("WEATHER_SCOUT_MAX_FACT_AGE_MIN", "15"))
MAX_SCOUT_QUOTE_AGE_MIN = float(os.environ.get("WEATHER_SCOUT_MAX_QUOTE_AGE_MIN", "5"))
MAX_SCOUT_BOOK_AGE_MIN = float(os.environ.get("WEATHER_SCOUT_MAX_BOOK_AGE_MIN", "4"))
PAPER_EDGE_TELEGRAM_ENABLED = os.environ.get("WEATHER_PAPER_EDGE_TELEGRAM_ENABLED", "true").lower() == "true"
MAX_PAPER_EDGE_CENTS = float(os.environ.get("WEATHER_PAPER_EDGE_MAX_CENTS", "20"))
WEATHERBUCK2_TELEGRAM_ENABLED = (
    os.environ.get("WEATHERBUCK2_TELEGRAM_ENABLED", "true").lower() == "true"
)
WEATHERBUCK2_REPORT = Path(
    os.environ.get(
        "WEATHERBUCK2_EARLY_VALUE_REPORT",
        OUT / "WEATHERBUCK_EARLY_VALUE.json",
    )
)
WEATHERBUCK2_MAX_REPORT_AGE_MIN = float(
    os.environ.get("WEATHERBUCK2_MAX_REPORT_AGE_MIN", "20")
)
WEATHERBUCK2_MAX_LATEST_MODEL_AGE_MIN = float(
    os.environ.get("WEATHERBUCK2_MAX_LATEST_MODEL_AGE_MIN", "20")
)
WEATHERBUCK2_MIN_MODEL_PROBABILITY = float(
    os.environ.get("WEATHERBUCK2_MIN_MODEL_PROBABILITY", "0.25")
)
WEATHERBUCK2_MIN_EDGE = float(os.environ.get("WEATHERBUCK2_MIN_EDGE", "0.15"))
WEATHERBUCK2_MIN_PRICE_RATIO = float(
    os.environ.get("WEATHERBUCK2_MIN_PRICE_RATIO", "2.0")
)
WEATHERBUCK2_MAX_ASK = float(os.environ.get("WEATHERBUCK2_MAX_ASK", "0.25"))
WEATHERBUCK2_MAX_MODEL_SPREAD_C = float(
    os.environ.get("WEATHERBUCK2_MAX_MODEL_SPREAD_C", "2.0")
)
TELEGRAM_OPERATOR_MODE = os.environ.get(
    "POLYMETEO_TELEGRAM_OPERATOR_MODE", "shadow"
).strip().lower()
SIGNAL_BOOK_BUDGET_USD = float(os.environ.get("WEATHER_SIGNAL_BOOK_BUDGET_USD", "5.0"))
SIGNAL_BOOK_TIMEOUT_SEC = float(os.environ.get("WEATHER_SIGNAL_BOOK_TIMEOUT_SEC", "8.0"))
FIFTH_LAYER_TAIL_BYTES = 4 * 1024 * 1024


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def telegram_outbound_enabled() -> bool:
    """Return true only for the single, explicit outbound contract.

    The notifier used to send directly whenever credentials existed, even while
    the parent service declared Telegram outbound disabled.  Shadow is the
    fail-closed default; real delivery requires both the global switch and the
    operator console live mode.
    """
    global_enabled = (
        os.environ.get("POLYMETEO_TELEGRAM_OUTBOUND_ENABLED", "false").lower()
        == "true"
    )
    return global_enabled and TELEGRAM_OPERATOR_MODE == "live"


def telegram_route_for_strategy(strategy: str) -> str:
    """Classify a retained observation without changing model eligibility."""
    normalized = str(strategy or "").strip().upper()
    if normalized == "CONFIRMED_FACT_LAG_YES":
        return "IMMEDIATE_MANUAL_REVIEW"
    if normalized in {
        "PRE_HIT_NEXT_YES",
        "DEGREE_TRANSITION_YES",
        "REHEAT_REVERSAL_YES",
        "POST_PEAK_UPPER_NO",
    }:
        return "OPERATOR_WATCH_EXPERIMENTAL"
    return "DIGEST_EXPERIMENTAL"


def load_env_file(path: Path = EXECUTOR_ENV) -> list[str]:
    loaded: list[str] = []
    if not path.exists():
        return loaded
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value and not os.environ.get(key):
            os.environ[key] = value
            loaded.append(key)
    return loaded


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


def latest_fifth_layer_rows(
    targets: set[tuple[str, str]],
    path: Path = FIFTH_LAYER_JOURNAL,
) -> dict[tuple[str, str], dict[str, Any]]:
    """Read a bounded tail of the paper-only fifth-layer journal.

    Telegram needs a brief explanation, not an extra source of authority.  The
    bounded tail keeps the notifier light and never changes an alert decision.
    """
    if not targets or not path.exists():
        return {}
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            handle.seek(max(0, size - FIFTH_LAYER_TAIL_BYTES))
            data = handle.read()
    except OSError:
        return {}
    if size > FIFTH_LAYER_TAIL_BYTES:
        data = data.split(b"\n", 1)[-1]
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for raw in data.splitlines():
        try:
            row = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if not isinstance(row, dict):
            continue
        key = (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""))
        if key not in targets:
            continue
        if str(row.get("recorded_at_utc") or "") >= str(
            latest.get(key, {}).get("recorded_at_utc") or ""
        ):
            latest[key] = row
    return latest


def fifth_layer_summary(row: dict[str, Any]) -> str:
    decision = row.get("decision") if isinstance(row.get("decision"), dict) else {}
    weather = (
        row.get("weather_snapshot")
        if isinstance(row.get("weather_snapshot"), dict)
        else {}
    )
    verdicts = {
        "HEATING_CONTINUES": "прогрев продолжается",
        "HEATING_LIMITED": "прогрев ограничен",
        "COOLING_STARTED": "началось охлаждение",
        "UNCERTAIN": "ситуация пока неясна",
    }
    verdict = verdicts.get(str(decision.get("verdict") or ""), "нет свежего вывода")
    current = fnum(weather.get("current_temp_c"))
    maximum = fnum(weather.get("observed_max_c"))
    temperatures = []
    if current is not None:
        temperatures.append(f"сейчас {current:g}°C")
    if maximum is not None:
        temperatures.append(f"максимум {maximum:g}°C")
    hard_blocks = decision.get("hard_blocks")
    raw_block = (
        str(hard_blocks[0])
        if isinstance(hard_blocks, list) and hard_blocks
        else ""
    )
    block_text = {
        "sustained cooling after the observed maximum": (
            "после достигнутого максимума держится охлаждение"
        ),
        "observed maximum has not been confirmed": (
            "достигнутый максимум ещё не подтверждён"
        ),
        "weather observations are stale": "погодные наблюдения устарели",
    }
    block = block_text.get(raw_block, raw_block)
    text = verdict
    if temperatures:
        text += "; " + ", ".join(temperatures)
    if block:
        text += "; " + block
    return text


def enrich_fifth_layer_context(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    targets = {
        (str(row.get("station") or "").upper(), str(row.get("date") or ""))
        for row in rows
        if row.get("station") and row.get("date")
    }
    latest = latest_fifth_layer_rows(targets)
    enriched: list[dict[str, Any]] = []
    for row in rows:
        key = (str(row.get("station") or "").upper(), str(row.get("date") or ""))
        fifth = latest.get(key)
        enriched.append(
            {
                **row,
                "fifth_layer_summary": fifth_layer_summary(fifth) if fifth else "",
                "fifth_layer_recorded_at_utc": (
                    fifth.get("recorded_at_utc", "") if fifth else ""
                ),
                "fifth_layer_verdict": (
                    (fifth.get("decision") or {}).get("verdict", "") if fifth else ""
                ),
            }
        )
    return enriched


def sent_key_times_from_proof(path: Path, max_lines: int = 5000) -> dict[str, float]:
    """Recover every successful Telegram action after a stale state write."""
    if not path.exists():
        return {}
    recovered: dict[str, float] = {}
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        recent_lines = deque(handle, maxlen=max_lines)
    for line in recent_lines:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if (
            not isinstance(row, dict)
            or row.get("event") not in {"telegram_sent", "telegram_signal_cancelled"}
            or row.get("telegram_ok") is not True
        ):
            continue
        key = str(row.get("alert_key") or "").strip()
        if not key:
            continue
        try:
            captured_at = datetime.fromisoformat(str(row.get("captured_at_utc") or "").replace("Z", "+00:00"))
            timestamp = captured_at.timestamp()
        except (TypeError, ValueError):
            timestamp = 0.0
        recovered[key] = max(timestamp, recovered.get(key, 0.0))
    return recovered


def shadow_key_times_from_journal(
    path: Path, max_lines: int = 5000
) -> dict[str, float]:
    """Recover dry-run deduplication without treating it as real delivery."""
    if not path.exists():
        return {}
    recovered: dict[str, float] = {}
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        recent_lines = deque(handle, maxlen=max_lines)
    for line in recent_lines:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict) or row.get("real_send") is not False:
            continue
        key = str(row.get("key") or "").strip()
        if not key:
            continue
        try:
            recorded_at = datetime.fromisoformat(
                str(row.get("recorded_at_utc") or "").replace("Z", "+00:00")
            )
            timestamp = recorded_at.timestamp()
        except (TypeError, ValueError):
            timestamp = 0.0
        recovered[key] = max(timestamp, recovered.get(key, 0.0))
    return recovered


def fnum(value: Any) -> float | None:
    if value in (None, "", "None"):
        return None
    try:
        return float(str(value).replace(",", ".").replace("c", ""))
    except (TypeError, ValueError):
        return None


def age_minutes(value: Any) -> float | None:
    try:
        captured = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if captured.tzinfo is None:
        captured = captured.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - captured).total_seconds() / 60.0)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + f".incoming.{os.getpid()}")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def single_process_notifier(function):
    """Serialize state read/send/write so two observer loops cannot double-send."""
    def wrapped(*args, **kwargs):
        LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        handle = LOCK_PATH.open("a+", encoding="utf-8")
        try:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print(json.dumps({"status": "skipped_locked", "sent": 0}, sort_keys=True))
                return 0
            handle.seek(0)
            handle.truncate()
            handle.write(f"{os.getpid()} {now_utc()}\n")
            handle.flush()
            return function(*args, **kwargs)
        finally:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            finally:
                handle.close()

    return wrapped


def append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    """Append one complete record with O_APPEND so concurrent notifier runs cannot seek over each other."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    descriptor = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o640)
    try:
        os.write(descriptor, data)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def append_operator_shadow_record(
    row: dict[str, Any],
    *,
    key: str,
    route: str,
    action: str,
    message: str,
) -> None:
    """Persist a non-secret description of a would-be Telegram action."""
    append_jsonl(
        OPERATOR_SHADOW_JOURNAL,
        {
            "schema_version": "telegram_operator_shadow_v1",
            "recorded_at_utc": now_utc(),
            "operator_mode": TELEGRAM_OPERATOR_MODE,
            "paper_only": True,
            "real_send": False,
            "key": key,
            "route": route,
            "action": action,
            "station": row.get("station") or row.get("icao"),
            "market_date": row.get("date") or row.get("market_date"),
            "bucket": row.get("bucket"),
            "side": row.get("side"),
            "city": row.get("city"),
            "strategy": row.get("strategy") or row.get("strategy_mode"),
            "best_ask": fnum(row.get("best_ask")),
            "best_bid": fnum(row.get("best_bid")),
            "book_depth_usd": fnum(row.get("book_depth_usd")),
            "book_age_min": fnum(row.get("book_age_min")),
            "fact_age_min": fnum(row.get("fact_age_min")),
            "model_probability": fnum(row.get("model_probability")),
            "net_probability_edge": fnum(row.get("net_probability_edge")),
            "fifth_layer_verdict": row.get("fifth_layer_verdict"),
            "rendered_message": message,
            "message_sha256": hashlib.sha256(message.encode("utf-8")).hexdigest(),
        },
    )


def normalized_entry_price(row: dict[str, str], lane: str) -> float | None:
    if lane == "paper_edge":
        value = fnum(row.get("price_cents"))
        return None if value is None else round(value / 100.0, 6)
    if lane == "weatherbuck2":
        return fnum(row.get("best_ask"))
    return fnum(row.get("best_ask")) or fnum(row.get("signal_price"))


def market_key(row: dict[str, str]) -> tuple[str, str, str, str]:
    return (
        str(row.get("station") or "").strip().upper(),
        str(row.get("date") or "").strip(),
        str(row.get("side") or "").strip().upper().replace("_", " "),
        str(row.get("bucket") or "").strip(),
    )


def enrich_market_identity(
    rows: list[dict[str, str]], execution_rows: list[dict[str, str]]
) -> list[dict[str, str]]:
    """Attach token/book identity without changing the triage decision or its quoted price."""
    index: dict[tuple[str, str, str, str], dict[str, str]] = {}
    ambiguous: set[tuple[str, str, str, str]] = set()
    for candidate in execution_rows:
        key = market_key(candidate)
        token = str(candidate.get("token_id") or "").strip()
        if not all(key) or not token:
            continue
        previous = index.get(key)
        if previous and str(previous.get("token_id") or "") != token:
            ambiguous.add(key)
        if not previous or str(candidate.get("generated_at_utc") or "") >= str(previous.get("generated_at_utc") or ""):
            index[key] = candidate
    enriched: list[dict[str, str]] = []
    for source in rows:
        row = dict(source)
        key = market_key(row)
        match = index.get(key)
        if key in ambiguous:
            row["market_identity_status"] = "ambiguous_token"
        elif match:
            row["market_identity_status"] = "execution_snapshot_match"
            for field in ("token_id", "best_ask", "book_depth_usd", "event_url"):
                if not row.get(field) and match.get(field):
                    row[field] = match[field]
            row["market_identity_snapshot_utc"] = str(match.get("generated_at_utc") or "")
        else:
            row["market_identity_status"] = "missing_execution_snapshot_match"
        enriched.append(row)
    return enriched


def strategy_mode(row: dict[str, str], lane: str) -> tuple[str, str]:
    """Classify evidence only; this must never change alert eligibility."""
    text = " ".join(
        str(row.get(key, "") or "")
        for key in (
            "source",
            "hunt_type",
            "hunt_status",
            "triage_status",
            "signal_reason",
            "suggested_action",
            "why",
            "next_action",
        )
    ).lower()
    if any(token in text for token in ("source_lag", "wu сдвинул", "confirmed_lag")):
        return "confirmed_lag", "weather source already changed before market repriced"
    if any(token in text for token in ("preprint", "pre-hit", "pre_hit", "edge_acceleration")):
        return "pre_hit", "observed trajectory approached the bucket before confirmation"
    if any(token in text for token in ("forecast_early", "forecast early", "herbie early")):
        return "forecast_early", "forecast moved before the observed bucket was confirmed"
    if lane == "paper_edge" and "upper_bucket_fade" in text:
        return "pre_hit", "upper-bucket transition pattern before final confirmation"
    return "unclassified", "source row does not contain a deterministic mode marker"


def book_timestamp_utc(payload: dict[str, Any]) -> tuple[str | None, float | None]:
    raw = payload.get("timestamp") or payload.get("last_update") or payload.get("updated_at")
    if raw in (None, ""):
        return None, None
    try:
        if isinstance(raw, (int, float)) or str(raw).replace(".", "", 1).isdigit():
            number = float(raw)
            if number > 10_000_000_000:
                number /= 1000.0
            stamp = datetime.fromtimestamp(number, tz=timezone.utc)
        else:
            stamp = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
        age = max(0.0, (datetime.now(timezone.utc) - stamp.astimezone(timezone.utc)).total_seconds() / 60.0)
        return stamp.astimezone(timezone.utc).isoformat(), round(age, 4)
    except (ValueError, TypeError, OSError):
        return None, None


def normalized_levels(payload: dict[str, Any], name: str, reverse: bool = False) -> list[dict[str, float]]:
    rows = payload.get(name)
    levels: list[dict[str, float]] = []
    if not isinstance(rows, list):
        return levels
    for row in rows:
        if not isinstance(row, dict):
            continue
        price, size = fnum(row.get("price")), fnum(row.get("size"))
        if price is None or size is None or not 0 < price <= 1 or size <= 0:
            continue
        levels.append({"price": price, "size": size})
    return sorted(levels, key=lambda level: level["price"], reverse=reverse)


def simulated_buy_fill(asks: list[dict[str, float]], budget_usd: float) -> dict[str, Any]:
    remaining = max(0.0, budget_usd)
    shares = cost = 0.0
    levels_used = 0
    for level in asks:
        if remaining <= 1e-12:
            break
        level_cost = level["price"] * level["size"]
        used_cost = min(remaining, level_cost)
        shares += used_cost / level["price"]
        cost += used_cost
        remaining -= used_cost
        levels_used += 1
    return {
        "budget_usd": round(budget_usd, 6),
        "filled_usd": round(cost, 6),
        "unfilled_usd": round(remaining, 6),
        "shares": round(shares, 6),
        "avg_price": None if shares <= 0 else round(cost / shares, 6),
        "levels_used": levels_used,
        "fully_filled": remaining <= 1e-9,
    }


def fetch_signal_book(
    token_id: str,
    timeout: float = SIGNAL_BOOK_TIMEOUT_SEC,
    budget_usd: float = SIGNAL_BOOK_BUDGET_USD,
) -> dict[str, Any]:
    captured = now_utc()
    base: dict[str, Any] = {
        "signal_book_fetch_status": "missing_token",
        "signal_book_captured_at_utc": captured,
        "signal_book_source": "read_only_clob",
        "signal_book_budget_usd": budget_usd,
    }
    if not token_id:
        return base
    url = "https://clob.polymarket.com/book?token_id=" + urllib.parse.quote(token_id, safe="")
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "PolymeteoSignalProof/2.0"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
        if not isinstance(payload, dict):
            raise ValueError("book response is not an object")
        asks = normalized_levels(payload, "asks")
        bids = normalized_levels(payload, "bids", reverse=True)
        fill = simulated_buy_fill(asks, budget_usd)
        source_time, age_min = book_timestamp_utc(payload)
        return {
            **base,
            "signal_book_fetch_status": "ok",
            "signal_book_source_timestamp_utc": source_time,
            "signal_book_age_min": age_min,
            "signal_book_best_ask": asks[0]["price"] if asks else None,
            "signal_book_best_bid": bids[0]["price"] if bids else None,
            "signal_book_spread": (
                round(asks[0]["price"] - bids[0]["price"], 6) if asks and bids else None
            ),
            "signal_book_ask_depth_usd": round(sum(x["price"] * x["size"] for x in asks), 6),
            "signal_book_bid_depth_usd": round(sum(x["price"] * x["size"] for x in bids), 6),
            "signal_book_ask_levels": len(asks),
            "signal_book_bid_levels": len(bids),
            "signal_book_simulated_fill": fill,
            "signal_book_hash": hashlib.sha256(
                json.dumps({"asks": asks, "bids": bids}, sort_keys=True).encode("utf-8")
            ).hexdigest(),
        }
    except Exception as exc:
        return {
            **base,
            "signal_book_fetch_status": "error",
            "signal_book_error": f"{type(exc).__name__}: {exc}",
        }


def herbie_index(path: Path = HERBIE_EXPORT) -> dict[tuple[str, str], dict[str, Any]]:
    result: dict[tuple[str, str], dict[str, Any]] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return result
    for line in lines:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict):
            continue
        key = (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""))
        if not all(key):
            continue
        previous = result.get(key, {})
        if str(row.get("generated_at_utc") or "") >= str(previous.get("generated_at_utc") or ""):
            result[key] = row
    return result


def herbie_features(row: dict[str, str], entry_price: float | None, path: Path = HERBIE_EXPORT) -> dict[str, Any]:
    station = str(row.get("station") or "").upper()
    market_date = str(row.get("date") or "")
    source = herbie_index(path).get((station, market_date))
    generated = str((source or {}).get("generated_at_utc") or "")
    try:
        generated_dt = datetime.fromisoformat(generated.replace("Z", "+00:00"))
        age_hours = max(0.0, (datetime.now(timezone.utc) - generated_dt).total_seconds() / 3600.0)
    except ValueError:
        age_hours = None
    fresh = bool(source) and age_hours is not None and age_hours <= MAX_HERBIE_AGE_HOURS
    base: dict[str, Any] = {
        "herbie_match_found": bool(source),
        "herbie_available": fresh,
        "herbie_status": "missing",
        "herbie_source_path": str(path),
        "herbie_age_hours": None if age_hours is None else round(age_hours, 3),
    }
    if not source:
        return base
    if not fresh:
        return {**base, "herbie_status": "stale"}
    bucket_text = str(row.get("bucket") or "").strip()
    try:
        bucket = int(float(bucket_text))
    except ValueError:
        return {**base, "herbie_status": "unsupported_bucket_kind"}
    if bucket >= 60:
        return {**base, "herbie_status": "unsupported_fahrenheit_bucket"}
    probabilities = source.get("probabilities") if isinstance(source.get("probabilities"), dict) else {}
    yes_probability = fnum(probabilities.get(str(bucket)))
    if yes_probability is None:
        return {**base, "herbie_status": "bucket_probability_missing"}
    side = str(row.get("side") or "").upper()
    side_probability = 1.0 - yes_probability if "NO" in side else yes_probability
    edge = None if entry_price is None else side_probability - entry_price
    if edge is None:
        support = "unpriced"
    elif edge >= 0.03:
        support = "supports"
    elif edge < 0:
        support = "against"
    else:
        support = "neutral"
    return {
        **base,
        "herbie_status": support,
        "herbie_generated_at_utc": source.get("generated_at_utc"),
        "herbie_cycle_utc": source.get("cycle_utc"),
        "herbie_forecast_tmax_c": fnum(source.get("forecast_tmax_c")),
        "herbie_best_bucket_c": fnum(source.get("best_bucket_c")),
        "herbie_best_probability": fnum(source.get("best_probability")),
        "herbie_bucket_probability_yes": yes_probability,
        "herbie_side_probability": round(side_probability, 6),
        "herbie_edge_vs_entry": None if edge is None else round(edge, 6),
        "herbie_ensemble_count": fnum(source.get("ensemble_count")),
        "herbie_ensemble_spread_c": fnum(source.get("ensemble_spread_c")),
        "herbie_calibration_sample_size": fnum(source.get("calibration_sample_size")),
        "herbie_calibration_method": source.get("calibration_method"),
    }


def ifs_index(path: Path = IFS_EXPORT) -> dict[tuple[str, str], dict[str, Any]]:
    result: dict[tuple[str, str], dict[str, Any]] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return result
    for line in lines:
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(item, dict):
            continue
        key = (str(item.get("icao") or "").upper(), str(item.get("local_date") or ""))
        if all(key):
            result[key] = item
    return result


def ifs_features(row: dict[str, str], path: Path = IFS_EXPORT) -> dict[str, Any]:
    station = str(row.get("station") or "").upper()
    market_date = str(row.get("date") or "")
    source = ifs_index(path).get((station, market_date))
    base: dict[str, Any] = {
        "ifs_match_found": bool(source),
        "ifs_available": False,
        "ifs_status": "missing",
        "ifs_source_path": str(path),
    }
    if not source:
        return base
    generated = str(source.get("generated_at_utc") or "")
    try:
        stamp = datetime.fromisoformat(generated.replace("Z", "+00:00"))
        age_hours = max(0.0, (datetime.now(timezone.utc) - stamp).total_seconds() / 3600.0)
    except ValueError:
        age_hours = None
    base["ifs_age_hours"] = None if age_hours is None else round(age_hours, 3)
    if source.get("full_day_coverage") is not True:
        return {**base, "ifs_status": "partial_day_coverage"}
    if age_hours is None or age_hours > MAX_IFS_AGE_HOURS:
        return {**base, "ifs_status": "stale"}
    try:
        target = int(float(str(row.get("bucket") or "")))
        predicted = int(source.get("nearest_bucket_c"))
    except (TypeError, ValueError):
        return {**base, "ifs_status": "unsupported_bucket_kind"}
    if target >= 60:
        return {**base, "ifs_status": "unsupported_fahrenheit_bucket"}
    distance = abs(predicted - target)
    relation = "exact" if distance == 0 else ("adjacent" if distance == 1 else "different")
    side = str(row.get("side") or "").upper()
    if "NO" in side:
        support = "against" if relation == "exact" else ("neutral" if relation == "adjacent" else "supports")
    else:
        support = "supports" if relation == "exact" else ("neutral" if relation == "adjacent" else "against")
    return {
        **base,
        "ifs_available": True,
        "ifs_status": support,
        "ifs_bucket_relation": relation,
        "ifs_bucket_distance": distance,
        "ifs_forecast_tmax_c": fnum(source.get("tmax_c")),
        "ifs_nearest_bucket_c": predicted,
        "ifs_cycle_utc": source.get("cycle_utc"),
        "ifs_tmax_local_time": source.get("tmax_local_time"),
        "ifs_full_day_coverage": True,
    }


def aifs_features(row: dict[str, str], path: Path = AIFS_EXPORT) -> dict[str, Any]:
    station = str(row.get("station") or "").upper()
    market_date = str(row.get("date") or "")
    source = ifs_index(path).get((station, market_date))
    base: dict[str, Any] = {
        "aifs_match_found": bool(source),
        "aifs_available": False,
        "aifs_status": "missing",
        "aifs_source_path": str(path),
    }
    if not source:
        return base
    generated = str(source.get("generated_at_utc") or "")
    try:
        stamp = datetime.fromisoformat(generated.replace("Z", "+00:00"))
        age_hours = max(0.0, (datetime.now(timezone.utc) - stamp).total_seconds() / 3600.0)
    except ValueError:
        age_hours = None
    base["aifs_age_hours"] = None if age_hours is None else round(age_hours, 3)
    if source.get("full_day_coverage") is not True:
        return {**base, "aifs_status": "partial_day_coverage"}
    if age_hours is None or age_hours > MAX_AIFS_AGE_HOURS:
        return {**base, "aifs_status": "stale"}
    try:
        target = int(float(str(row.get("bucket") or "")))
        predicted = int(source.get("nearest_bucket_c"))
    except (TypeError, ValueError):
        return {**base, "aifs_status": "unsupported_bucket_kind"}
    if target >= 60:
        return {**base, "aifs_status": "unsupported_fahrenheit_bucket"}
    distance = abs(predicted - target)
    relation = "exact" if distance == 0 else ("adjacent" if distance == 1 else "different")
    side = str(row.get("side") or "").upper()
    if "NO" in side:
        support = "against" if relation == "exact" else ("neutral" if relation == "adjacent" else "supports")
    else:
        support = "supports" if relation == "exact" else ("neutral" if relation == "adjacent" else "against")
    return {
        **base,
        "aifs_available": True,
        "aifs_status": support,
        "aifs_bucket_relation": relation,
        "aifs_bucket_distance": distance,
        "aifs_forecast_tmax_c": fnum(source.get("tmax_c")),
        "aifs_nearest_bucket_c": predicted,
        "aifs_cycle_utc": source.get("cycle_utc"),
        "aifs_tmax_local_time": source.get("tmax_local_time"),
        "aifs_full_day_coverage": True,
    }


def telegram_result_fields(response: dict[str, Any] | None) -> dict[str, Any]:
    result = response.get("result", {}) if isinstance(response, dict) else {}
    chat = result.get("chat", {}) if isinstance(result, dict) else {}
    return {
        "telegram_ok": response.get("ok") if isinstance(response, dict) else None,
        "telegram_message_id": result.get("message_id") if isinstance(result, dict) else None,
        "telegram_message_date_unix": result.get("date") if isinstance(result, dict) else None,
        "telegram_chat_id": chat.get("id") if isinstance(chat, dict) else None,
    }


def proof_record(
    row: dict[str, str], *, key: str, lane: str, event: str, response: dict[str, Any] | None = None,
    signal_book: dict[str, Any] | None = None,
) -> dict[str, Any]:
    captured_at_utc = now_utc()
    entry = normalized_entry_price(row, lane)
    best_bid = fnum(row.get("best_bid")) or fnum(row.get("exit_bid"))
    mode, mode_reason = strategy_mode(row, lane)
    record: dict[str, Any] = {
        "schema_version": "weather_telegram_signal_proof_v2",
        "captured_at_utc": captured_at_utc,
        "event": event,
        "alert_key": key,
        "lane": lane,
        "station": row.get("station", ""),
        "city": row.get("city", ""),
        "market_date": row.get("date", ""),
        "side": row.get("side", ""),
        "bucket": row.get("bucket", ""),
        "market_label": row.get("market_label", "") or row.get("question", ""),
        "token_id": row.get("token_id", ""),
        "event_url": row.get("event_url", ""),
        "entry_ask": entry,
        "best_bid": best_bid,
        "spread": None if entry is None or best_bid is None else round(entry - best_bid, 6),
        "book_depth_usd": fnum(row.get("book_depth_usd")),
        "fact_age_min": fnum(row.get("fact_age_min")),
        "quote_age_min": fnum(row.get("quote_age_min")),
        "book_age_min": fnum(row.get("book_age_min")),
        "execution_proof": row.get("execution_proof", ""),
        "market_identity_status": row.get("market_identity_status", ""),
        "market_identity_snapshot_utc": row.get("market_identity_snapshot_utc", ""),
        "hunt_type": row.get("hunt_type", ""),
        "hunt_status": row.get("hunt_status", ""),
        "triage_status": row.get("triage_status", ""),
        "weather_core": row.get("weather_core", ""),
        "weather_alignment": row.get("weather_alignment", ""),
        "signal_reason": row.get("signal_reason", "") or row.get("suggested_action", "") or row.get("why", ""),
        "fifth_layer_summary": row.get("fifth_layer_summary", ""),
        "fifth_layer_verdict": row.get("fifth_layer_verdict", ""),
        "fifth_layer_recorded_at_utc": row.get("fifth_layer_recorded_at_utc", ""),
        "paper_only": lane != "ready",
        "strategy_mode": mode,
        "strategy_mode_reason": mode_reason,
    }
    record.update(telegram_result_fields(response))
    record.update(herbie_features(row, entry))
    record.update(ifs_features(row))
    record.update(aifs_features(row))
    if signal_book is not None:
        record.update(signal_book)
    existing_trace = row.get("_decision_trace")
    existing_trace = existing_trace if isinstance(existing_trace, dict) else {}
    stages = existing_trace.get("stages")
    stages = stages if isinstance(stages, dict) else {}
    record["decision_trace"] = build_decision_trace(
        city=row.get("city"),
        market_date=row.get("date"),
        token_id=row.get("token_id"),
        bucket=row.get("bucket"),
        weather_at_utc=stages.get("weather_at_utc"),
        model_at_utc=stages.get("model_at_utc"),
        book_source_at_utc=(
            (signal_book or {}).get("signal_book_source_timestamp_utc")
            or stages.get("book_source_at_utc")
        ),
        book_captured_at_utc=(
            (signal_book or {}).get("signal_book_captured_at_utc")
            or stages.get("book_captured_at_utc")
        ),
        paper_at_utc=stages.get("paper_at_utc"),
        telegram_at_utc=captured_at_utc,
        telegram_status=event,
    )
    return record


def capture_followup_snapshots(
    groups: list[tuple[str, list[dict[str, str]], Any]], sent_keys: set[str], state: dict[str, Any]
) -> int:
    previous = state.get("proof_snapshot_hashes", {})
    hashes = dict(previous) if isinstance(previous, dict) else {}
    written = 0
    for lane, rows, key_builder in groups:
        for row in rows:
            key = key_builder(row)
            if key not in sent_keys:
                continue
            record = proof_record(row, key=key, lane=lane, event="market_snapshot")
            signature = hashlib.sha256(
                json.dumps(
                    {name: record.get(name) for name in ("entry_ask", "best_bid", "book_depth_usd")},
                    sort_keys=True,
                ).encode("utf-8")
            ).hexdigest()
            if hashes.get(key) == signature:
                continue
            append_jsonl(PROOF_JOURNAL, record)
            hashes[key] = signature
            written += 1
    state["proof_snapshot_hashes"] = dict(sorted(hashes.items())[-200:])
    return written


def settlement_source_blocker(row: dict[str, str]) -> str:
    """Require the market's official settlement source for source-sensitive cities."""
    alignment_status = str(row.get("source_alignment_status", "") or "").strip().lower()
    if alignment_status.startswith("critical_"):
        reason = str(row.get("source_alignment_reason", "") or alignment_status)
        return f"settlement source alignment failed: {reason}"
    if "wrong_product" in alignment_status:
        reason = str(
            row.get("source_alignment_reason", "")
            or "достигнутый максимум ещё не подтверждён расчётным продуктом рынка"
        )
        return (
            "расчётный источник рынка ещё не подтвердил максимум: "
            f"{reason}"
        )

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


def enrich_source_alignment(
    rows: list[dict[str, str]], alignment_rows: list[dict[str, str]]
) -> list[dict[str, str]]:
    lookup = {
        (str(row.get("station", "")).upper(), str(row.get("date", ""))): row
        for row in alignment_rows
        if row.get("station") and row.get("date")
    }
    enriched: list[dict[str, str]] = []
    for row in rows:
        alignment = lookup.get((str(row.get("station", "")).upper(), str(row.get("date", ""))), {})
        enriched.append(
            {
                **row,
                "source_alignment_status": alignment.get("alignment_status", row.get("source_alignment_status", "")),
                "source_alignment_reason": alignment.get("reason", row.get("source_alignment_reason", "")),
                "settlement_source_status": alignment.get(
                    "settlement_source_status", row.get("settlement_source_status", "")
                ),
                "settlement_source": alignment.get("settlement_source", row.get("settlement_source", "")),
                "settlement_product_match": alignment.get(
                    "settlement_product_match", row.get("settlement_product_match", "")
                ),
                "decision_permission": alignment.get(
                    "decision_permission", row.get("decision_permission", "")
                ),
            }
        )
    return enriched


def enrich_ready_model_context(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Attach existing model evidence before assigning the strong READY label."""
    enriched: list[dict[str, Any]] = []
    for row in rows:
        entry = normalized_entry_price(row, "ready")
        enriched.append(
            {
                **row,
                **herbie_features(row, entry),
                **ifs_features(row),
                **aifs_features(row),
            }
        )
    return enriched


def ready_execution_blockers(
    row: dict[str, Any], signal_book: dict[str, Any]
) -> list[str]:
    """Verify the actual $1 fill and exit path immediately before Telegram."""
    blockers: list[str] = []
    if signal_book.get("signal_book_fetch_status") != "ok":
        return ["не удалось перечитать стакан перед отправкой"]
    age = fnum(signal_book.get("signal_book_age_min"))
    if age is None or age > MAX_BOOK_AGE_MIN:
        blockers.append("стакан перед отправкой устарел")
    fill = signal_book.get("signal_book_simulated_fill")
    if not isinstance(fill, dict) or fill.get("fully_filled") is not True:
        blockers.append("нет полного исполнения на $1")
    best_ask = fnum(row.get("best_ask"))
    average = fnum(fill.get("avg_price")) if isinstance(fill, dict) else None
    if best_ask is None or average is None or average > best_ask * 1.05:
        blockers.append("цена полного $1-исполнения хуже заявленной")
    bid = fnum(signal_book.get("signal_book_best_bid"))
    if bid is None:
        blockers.append("нет bid для выхода")
    elif fnum(signal_book.get("signal_book_bid_depth_usd")) is None or float(
        signal_book["signal_book_bid_depth_usd"]
    ) < 1.0:
        blockers.append("недостаточная глубина bid для выхода")
    return blockers


def preflight_ready_rows(
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Keep READY strict without hiding a rejected observation from the report."""
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for row in rows:
        signal_book = fetch_signal_book(
            str(row.get("token_id") or ""), budget_usd=1.0
        )
        blockers = ready_execution_blockers(row, signal_book)
        if blockers:
            rejected.append(
                {
                    "city": row.get("city", ""),
                    "bucket": row.get("bucket", ""),
                    "side": row.get("side", ""),
                    "blockers": blockers,
                }
            )
            continue
        accepted.append({**row, "_signal_book": signal_book})
    return accepted, rejected


def strict_ready_blockers(row: dict[str, str]) -> list[str]:
    blockers: list[str] = []
    source_blocker = settlement_source_blocker(row)
    if source_blocker:
        blockers.append(source_blocker)
    hunt_type = str(row.get("hunt_type", "") or "").strip()
    joined_text = " ".join(
        str(row.get(key, "") or "")
        for key in ("hunt_type", "hunt_status", "blockers", "launch_blockers", "suggested_action")
    ).lower()
    if row.get("launch_status") != "READY_FOR_$1_CONFIRM":
        blockers.append("not launch READY")
    if row.get("hunt_status") != "MANUAL_$1_REVIEW":
        blockers.append("not manual review")
    if hunt_type.startswith("source_review"):
        blockers.append("source-review is paper only")
    if hunt_type == "preprint_next_yes" and not ALLOW_PREPRINT_TELEGRAM:
        blockers.append("pre-print Telegram disabled until proven")
    if any(
        token in joined_text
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
        blockers.append("dirty/watch reason cannot send Telegram")
    if (row.get("launch_blockers") or "").strip():
        blockers.append("launch blockers present")
    if (row.get("blockers") or "").strip():
        blockers.append("weather blockers present")
    if row.get("weather_alignment") not in {"aligned", "strong"}:
        blockers.append("weather is not aligned/strong")
    # READY is a strong human-facing label.  A cheap tail is still recorded as
    # an observation, but it cannot be READY while an available deterministic
    # model is materially against that bucket.
    if row.get("ifs_available") is True and row.get("ifs_status") == "against":
        blockers.append("IFS против этой корзины")
    if row.get("aifs_available") is True and row.get("aifs_status") == "against":
        blockers.append("AIFS против этой корзины")
    if row.get("herbie_available") is True:
        target = fnum(row.get("bucket"))
        best = fnum(row.get("herbie_best_bucket_c"))
        if target is not None and best is not None and abs(target - best) > 1:
            blockers.append("основная модель слишком далеко от корзины")
    if not (row.get("token_id") or "").strip():
        blockers.append("missing token id")

    best_ask = fnum(row.get("best_ask"))
    if best_ask is None:
        blockers.append("missing best ask")
    elif best_ask > MAX_READY_PRICE:
        blockers.append("best ask above ready cap")

    depth = fnum(row.get("book_depth_usd"))
    if depth is None or depth < MIN_BOOK_DEPTH_USD:
        blockers.append("not enough orderbook depth")

    fact_age = fnum(row.get("fact_age_min"))
    if fact_age is None or fact_age > MAX_FACT_AGE_MIN:
        blockers.append("weather fact is stale")

    quote_age = fnum(row.get("quote_age_min"))
    if quote_age is None or quote_age > MAX_QUOTE_AGE_MIN:
        blockers.append("quote is stale")

    book_age = fnum(row.get("book_age_min"))
    if book_age is None or book_age > MAX_BOOK_AGE_MIN:
        blockers.append("orderbook is stale")

    return blockers


def ready_rows(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], int, list[dict[str, Any]]]:
    raw = [row for row in rows if row.get("launch_status") == "READY_FOR_$1_CONFIRM"]
    rejected: list[dict[str, Any]] = []
    out: list[dict[str, str]] = []
    for row in raw:
        blockers = strict_ready_blockers(row)
        if blockers:
            rejected.append(
                {
                    "city": row.get("city", ""),
                    "bucket": row.get("bucket", ""),
                    "side": row.get("side", ""),
                    "blockers": blockers,
                }
            )
        else:
            out.append(row)
    out.sort(key=lambda row: (float(row.get("best_ask") or 999), int(row.get("rank") or 999)))
    return out, len(raw), rejected


def scout_blockers(row: dict[str, str]) -> list[str]:
    blockers: list[str] = []
    source_blocker = settlement_source_blocker(row)
    if source_blocker:
        blockers.append(source_blocker)
    status = str(row.get("launch_status", "") or "")
    hunt_type = str(row.get("hunt_type", "") or "").strip()
    joined_text = " ".join(
        str(row.get(key, "") or "")
        for key in ("hunt_type", "hunt_status", "blockers", "launch_blockers", "suggested_action")
    ).lower()
    if status not in {"OPERATOR_REVIEW_ONLY", "REFRESH_NOW_CANDIDATE", "BLOCKED_FOR_LIVE"}:
        blockers.append("not scout status")
    if hunt_type.startswith("source_review"):
        blockers.append("source-review is not scout")
    if any(
        token in joined_text
        for token in [
            "конфликт источников",
            "source-review",
            "нужен review",
            "погодные оговорки",
            "рынок не live",
            "факт не fresh",
            "fetch_failed",
            "missing token",
            "not enough",
            "weather/source conflict",
        ]
    ):
        blockers.append("dirty scout reason")
    if "нет сильного pre-print" in joined_text and "edge_acceleration" not in joined_text:
        blockers.append("no strong pre-print")
    if row.get("weather_alignment") == "conflict":
        blockers.append("weather conflict")
    if row.get("weather_alignment") not in {"aligned", "strong", "unknown", ""}:
        blockers.append("weather alignment too weak")
    if not (row.get("token_id") or "").strip():
        blockers.append("missing token id")

    best_ask = fnum(row.get("best_ask"))
    signal_price = fnum(row.get("signal_price"))
    effective_price = best_ask if best_ask is not None else signal_price
    if effective_price is None:
        blockers.append("missing scout price")
    elif effective_price > MAX_SCOUT_PRICE:
        blockers.append("scout price above cap")

    depth = fnum(row.get("book_depth_usd"))
    if depth is None or depth < MIN_BOOK_DEPTH_USD:
        blockers.append("not enough orderbook depth")

    fact_age = fnum(row.get("fact_age_min"))
    if fact_age is None or fact_age > MAX_SCOUT_FACT_AGE_MIN:
        blockers.append("weather fact stale for scout")

    quote_age = fnum(row.get("quote_age_min"))
    if quote_age is None or quote_age > MAX_SCOUT_QUOTE_AGE_MIN:
        blockers.append("quote stale for scout")

    book_age = fnum(row.get("book_age_min"))
    if book_age is None or book_age > MAX_SCOUT_BOOK_AGE_MIN:
        blockers.append("orderbook stale for scout")

    return blockers


def scout_rows(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    rejected: list[dict[str, Any]] = []
    out: list[dict[str, str]] = []
    for row in rows:
        blockers = scout_blockers(row)
        if blockers:
            if row.get("launch_status") in {"OPERATOR_REVIEW_ONLY", "REFRESH_NOW_CANDIDATE"}:
                rejected.append(
                    {
                        "city": row.get("city", ""),
                        "bucket": row.get("bucket", ""),
                        "side": row.get("side", ""),
                        "blockers": blockers,
                    }
                )
            continue
        out.append(row)
    out.sort(
        key=lambda row: (
            0 if row.get("launch_status") == "REFRESH_NOW_CANDIDATE" else 1,
            float(row.get("best_ask") or row.get("signal_price") or 999),
            int(row.get("rank") or 999),
        )
    )
    return out, rejected


def alert_key(row: dict[str, str]) -> str:
    return "|".join(
        [
            str(row.get("station", "")).strip().upper(),
            str(row.get("date", "")).strip(),
            str(row.get("side", "")).strip().upper(),
            str(row.get("bucket", "")).strip(),
        ]
    )


def legacy_alert_prefix(row: dict[str, str]) -> str:
    return alert_key(row) + "|"


def scout_alert_key(row: dict[str, str]) -> str:
    return "|".join(
        [
            "SCOUT",
            str(row.get("station", "")).strip().upper(),
            str(row.get("date", "")).strip(),
            str(row.get("side", "")).strip().upper(),
            str(row.get("bucket", "")).strip(),
        ]
    )


def legacy_scout_alert_prefix(row: dict[str, str]) -> str:
    return "|".join(
        [
            "SCOUT",
            str(row.get("station", "")).strip().upper(),
            str(row.get("date", "")).strip(),
            str(row.get("side", "")).strip().upper(),
            str(row.get("bucket", "")).strip(),
            "",
        ]
    )


def paper_edge_alert_key(row: dict[str, str]) -> str:
    return "|".join(
        [
            "PAPER_EDGE",
            str(row.get("station", "")).strip().upper(),
            str(row.get("date", "")).strip(),
            str(row.get("side", "")).strip().upper(),
            str(row.get("bucket", "")).strip(),
            str(row.get("triage_status", "")).strip(),
        ]
    )


def legacy_paper_edge_alert_prefix(row: dict[str, str]) -> str:
    return "|".join(
        [
            "PAPER_EDGE",
            str(row.get("station", "")).strip().upper(),
            str(row.get("date", "")).strip(),
            str(row.get("side", "")).strip().upper(),
            str(row.get("bucket", "")).strip(),
            "",
        ]
    )


def cents(value: str) -> str:
    if not value:
        return "?"
    try:
        return f"{float(value) * 100:.2f}c"
    except ValueError:
        return value


def build_message(row: dict[str, str], *, total_ready: int) -> str:
    city = row.get("city") or "Unknown city"
    side = row.get("side") or "?"
    bucket = row.get("bucket") or "?"
    best_ask = cents(row.get("best_ask", ""))
    depth = row.get("book_depth_usd") or "?"
    fact_age = row.get("fact_age_min") or "?"
    book_age = row.get("book_age_min") or "?"
    url = row.get("event_url") or ""
    why = row.get("suggested_action") or "пройдены проверки цены, стакана и погоды"
    why = str(why).replace("READY", "проверку").replace("ready", "проверку")
    fifth_layer = row.get("fifth_layer_summary") or ""
    lines = [
        "🚨 ПОГОДНЫЙ СИГНАЛ",
        f"{city} · {side} {bucket}",
        f"Цена {best_ask} · стакан ${depth}",
        f"Погода {fact_age} мин · стакан {book_age} мин",
        f"Основание: {why}",
        "Только ручная покупка. Перед кликом сверь цену.",
    ]
    if fifth_layer:
        lines.extend(["", f"Погода: {fifth_layer}"])
    if url:
        lines.extend(["", url])
    return "\n".join(lines)


def build_scout_message(row: dict[str, str], *, total_scout: int) -> str:
    city = row.get("city") or "Unknown city"
    side = row.get("side") or "?"
    bucket = row.get("bucket") or "?"
    best_ask = cents(row.get("best_ask", "") or row.get("signal_price", ""))
    depth = row.get("book_depth_usd") or "?"
    fact_age = row.get("fact_age_min") or "?"
    book_age = row.get("book_age_min") or "?"
    status = row.get("launch_status") or "SCOUT"
    why = row.get("suggested_action") or row.get("launch_blockers") or "интересный scout"
    if str(why).lower().startswith("не трогать деньги"):
        why = "дешёвая цена + свежий стакан + погодный watch; это разведка, не чистый READY"
    url = row.get("event_url") or ""
    lines = [
        "👀 Weather SCOUT, не READY",
        "",
        f"{city}",
        f"{side} {bucket}",
        f"Цена/ask: {best_ask}",
        f"Стакан: ${depth}",
        f"Свежесть погоды: {fact_age} мин",
        f"Свежесть стакана: {book_age} мин",
        f"Статус: {status}",
        f"SCOUT всего: {total_scout}",
        "",
        f"Почему смотреть: {why}",
        "",
        "Это НЕ команда покупать. Это окно для быстрого ручного просмотра.",
        "Если открываешь Polymarket, сначала сверь цену и картинку. Сервер ордер не отправляет.",
    ]
    if url:
        lines.extend(["", url])
    return "\n".join(lines)


def paper_edge_rows(rows: list[dict[str, str]]) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    out: list[dict[str, str]] = []
    rejected: list[dict[str, Any]] = []
    for row in rows:
        text = " ".join(str(value or "") for value in row.values()).lower()
        status = row.get("triage_status", "")
        source = row.get("source", "")
        execution_proof = row.get("execution_proof", "")
        blockers: list[str] = []
        source_blocker = settlement_source_blocker(row)
        if source_blocker:
            blockers.append(source_blocker)
        price_cents = fnum(row.get("price_cents"))
        if status not in {"EXECUTION_PROOF_WATCH", "SOURCE_REVIEW_PRICE_CHECK", "WATCH_NO_MONEY"}:
            blockers.append("not paper-edge status")
        if price_cents is None:
            blockers.append("missing price")
        elif price_cents > MAX_PAPER_EDGE_CENTS:
            blockers.append("paper edge price above cap")
        if not any(
            token in text
            for token in (
                "source_lag",
                "wu сдвинул",
                "edge_acceleration",
                "upper_bucket_fade",
            )
        ):
            blockers.append("no edge pattern")
        if "рынок не live" in text:
            blockers.append("market not live")
        if "нет сильного pre-print" in text and not any(
            token in text for token in ("source_lag", "wu сдвинул", "edge_acceleration", "upper_bucket_fade")
        ):
            blockers.append("no strong pre-print")
        if "fetch_failed" in text or "нет живой цены" in text:
            blockers.append("no usable orderbook")
        if row.get("side") == "BUY YES" and ("overshot_guard" in text or execution_proof == "blocked_by_overshot_guard"):
            blockers.append("overshot BUY YES is lesson-only")
        if execution_proof and execution_proof not in {"fill_depth_ok", "watch_only", "blocked_by_overshot_guard"}:
            blockers.append("weak execution proof")
        if source.startswith("repair:"):
            blockers.append("repair row")
        if blockers:
            if status in {"EXECUTION_PROOF_WATCH", "SOURCE_REVIEW_PRICE_CHECK", "WATCH_NO_MONEY"}:
                rejected.append(
                    {
                        "city": row.get("city", ""),
                        "bucket": row.get("bucket", ""),
                        "side": row.get("side", ""),
                        "blockers": blockers,
                    }
                )
            continue
        out.append(row)

    out.sort(
        key=lambda row: (
            0 if row.get("execution_proof") == "fill_depth_ok" else 1,
            fnum(row.get("price_cents")) or 999,
            int(row.get("priority") or 999),
        )
    )
    return out, rejected


def build_paper_edge_message(row: dict[str, str], *, total_edges: int) -> str:
    city = row.get("city") or "Unknown city"
    side = row.get("side") or "?"
    bucket = row.get("bucket") or "?"
    price = row.get("price_cents") or "?"
    signal_book = row.get("_signal_book")
    signal_book = signal_book if isinstance(signal_book, dict) else {}
    fill = signal_book.get("signal_book_simulated_fill")
    fill = fill if isinstance(fill, dict) else {}
    verified_ask = fnum(fill.get("avg_price"))
    verified_ask_text = (
        f"{verified_ask * 100:.2f}c"
        if verified_ask is not None
        else "не подтверждена свежим стаканом"
    )
    why = row.get("why") or row.get("next_action") or "paper edge"
    url = row.get("event_url") or ""
    lines = [
        "⚡ FAST PAPER",
        f"{city} · {side} {bucket}",
        f"Сейчас {verified_ask_text} · идея была {price}",
        f"Основание: {why}",
        "Исполнение на $1 проверено. Покупка только вручную.",
    ]
    if url:
        lines.extend(["", url])
    return "\n".join(lines)


def weatherbuck2_alert_key(row: dict[str, Any]) -> str:
    return "|".join(
        [
            "WEATHERBUCK2",
            str(row.get("station") or "").upper(),
            str(row.get("date") or ""),
            str(row.get("bucket") or ""),
            str(row.get("token_id") or ""),
        ]
    )


def selected_weatherbuck2_basket(row: dict[str, Any]) -> dict[str, Any]:
    ladder = row.get("current_plus_1_plus_2_ladder")
    ladder = ladder if isinstance(ladder, dict) else {}
    baskets = ladder.get("baskets")
    baskets = baskets if isinstance(baskets, list) else []
    for basket in baskets:
        if isinstance(basket, dict) and basket.get("selected_entry_token") is True:
            return basket
    return {}


def bucket_aliases(value: Any) -> set[str]:
    """Return stable text aliases for native temperature bucket labels."""
    text = str(value or "").strip()
    aliases = {text} if text else set()
    parsed = fnum(value)
    if parsed is not None:
        aliases.add(str(parsed))
        if parsed.is_integer():
            aliases.add(str(int(parsed)))
    return aliases


def weatherbuck2_basket_for_bucket(
    row: dict[str, Any], bucket: Any
) -> dict[str, Any]:
    ladder = row.get("current_plus_1_plus_2_ladder")
    ladder = ladder if isinstance(ladder, dict) else {}
    baskets = ladder.get("baskets")
    baskets = baskets if isinstance(baskets, list) else []
    wanted = bucket_aliases(bucket)
    for basket in baskets:
        if not isinstance(basket, dict):
            continue
        aliases = bucket_aliases(basket.get("bucket_label"))
        aliases.update(bucket_aliases(basket.get("bucket_center_native")))
        if wanted & aliases:
            return basket
    return {}


def weatherbuck2_probability_for_bucket(
    revision: dict[str, Any], bucket: Any
) -> float | None:
    wanted = bucket_aliases(bucket)
    for candidate in revision.get("candidates") or []:
        if not isinstance(candidate, dict):
            continue
        aliases = bucket_aliases(candidate.get("bucket_label"))
        aliases.update(bucket_aliases(candidate.get("bucket_center_native")))
        if wanted & aliases:
            return fnum(candidate.get("model_probability_proxy"))
    return None


def canonical_weatherbuck2_revisions(
    rows: list[dict[str, Any]],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Choose one fresh model conclusion for every station and market date.

    The early board can contain overlapping three-basket windows for the same
    market (for example 28/29/30 and 29/30/31).  Treating those windows as
    independent model conclusions can incorrectly call the upper edge of the
    lower window the fresh leader.  Prefer the newest revision, then the
    revision whose available candidate set contains the strongest leader.
    Observations remain separate; only their shared current model conclusion
    is canonicalised.
    """
    selected: dict[tuple[str, str], tuple[tuple[str, float, int], dict[str, Any]]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        revision = row.get("early_vs_latest_model")
        if not isinstance(revision, dict):
            continue
        station = str(row.get("station") or "").strip()
        market_date = str(row.get("market_date") or row.get("date") or "").strip()
        if not station or not market_date:
            continue
        candidates = revision.get("candidates")
        candidates = candidates if isinstance(candidates, list) else []
        choice_probability = fnum(revision.get("choice_probability"))
        if choice_probability is None:
            choice_probability = max(
                (
                    fnum(candidate.get("model_probability_proxy")) or 0.0
                    for candidate in candidates
                    if isinstance(candidate, dict)
                ),
                default=0.0,
            )
        score = (
            str(revision.get("latest_snapshot_at_utc") or ""),
            choice_probability,
            len(candidates),
        )
        key = (station, market_date)
        previous = selected.get(key)
        if previous is None or score > previous[0]:
            selected[key] = (score, revision)
    return {key: revision for key, (_, revision) in selected.items()}


def prepare_weatherbuck2_rows(
    report: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    report_age = age_minutes(report.get("generated_at_utc"))
    rows = report.get("rows")
    rows = rows if isinstance(rows, list) else []
    rows = enrich_fifth_layer_context(
        [
            {**row, "date": row.get("market_date", "")}
            for row in rows
            if isinstance(row, dict)
        ]
    )
    canonical_revisions = canonical_weatherbuck2_revisions(rows)
    for source in rows:
        if not isinstance(source, dict) or source.get("priority") != "strong_early_value":
            continue
        blockers: list[str] = []
        explanation = source.get("model_explanation")
        explanation = explanation if isinstance(explanation, dict) else {}
        comparison = source.get("old_vs_three_step_comparison")
        comparison = comparison if isinstance(comparison, dict) else {}
        source_revision = source.get("early_vs_latest_model")
        source_revision = source_revision if isinstance(source_revision, dict) else {}
        revision = canonical_revisions.get(
            (
                str(source.get("station") or "").strip(),
                str(source.get("market_date") or source.get("date") or "").strip(),
            ),
            source_revision,
        )
        basket = selected_weatherbuck2_basket(source)
        early_probability = fnum(explanation.get("bucket_probability"))
        probability = fnum(revision.get("selected_bucket_latest_probability"))
        if probability is None:
            probability = early_probability
        spread = fnum(revision.get("model_spread_c"))
        if spread is None:
            spread = fnum(explanation.get("model_spread_c"))
        model_values = revision.get("model_values_c")
        if not isinstance(model_values, list):
            model_values = explanation.get("model_values_c")
        model_values = model_values if isinstance(model_values, list) else []
        original_bucket = str(source.get("bucket") or "")
        bucket = original_bucket
        choice = str(
            revision.get("latest_choice_bucket")
            or comparison.get("new_model_choice_bucket")
            or ""
        )
        changed_leader = bool(
            choice
            and not (bucket_aliases(choice) & bucket_aliases(original_bucket))
        )
        if changed_leader:
            rejected.append(
                {
                    "station": source.get("station", ""),
                    "city": source.get("city", ""),
                    "date": source.get("market_date", ""),
                    "bucket": original_bucket,
                    "token_id": str(basket.get("token_id") or ""),
                    "latest_choice_bucket": choice,
                    "latest_snapshot_at_utc": revision.get(
                        "latest_snapshot_at_utc"
                    ),
                    "blockers": [
                        f"свежий прогноз сменил лидера: {original_bucket} → {choice}"
                    ],
                }
            )
            bucket = choice
            basket = weatherbuck2_basket_for_bucket(source, bucket)
            probability = weatherbuck2_probability_for_bucket(revision, bucket)
            if probability is None:
                probability = fnum(revision.get("choice_probability"))
        token = str(basket.get("token_id") or "")
        latest_model_age = age_minutes(revision.get("latest_snapshot_at_utc"))
        if report_age is None or report_age > WEATHERBUCK2_MAX_REPORT_AGE_MIN:
            blockers.append("отчёт WeatherBuck 2 устарел")
        if latest_model_age is None or latest_model_age > WEATHERBUCK2_MAX_LATEST_MODEL_AGE_MIN:
            blockers.append("нет свежей повторной проверки прогноза")
        if str(source.get("market_date") or "") < datetime.now().astimezone().date().isoformat():
            blockers.append("рынок уже относится к прошлой дате")
        if probability is None or probability < WEATHERBUCK2_MIN_MODEL_PROBABILITY:
            blockers.append("недостаточная вероятность модели")
        if len(model_values) < 2:
            blockers.append("недостаточно независимых моделей")
        if spread is None or spread > WEATHERBUCK2_MAX_MODEL_SPREAD_C:
            blockers.append("модели слишком расходятся")
        if source.get("fifth_layer_verdict") == "COOLING_STARTED":
            blockers.append("пятый слой видит устойчивое охлаждение")
        if not token:
            blockers.append("нет токена выбранной корзины")
        if blockers:
            rejected.append(
                {
                    "station": source.get("station", ""),
                    "city": source.get("city", ""),
                    "date": source.get("market_date", ""),
                    "bucket": bucket,
                    "token_id": token,
                    "latest_choice_bucket": choice,
                    "latest_snapshot_at_utc": revision.get(
                        "latest_snapshot_at_utc"
                    ),
                    "blockers": blockers,
                }
            )
            continue
        signal_book = fetch_signal_book(token, budget_usd=1.0)
        fill = signal_book.get("signal_book_simulated_fill")
        fill = fill if isinstance(fill, dict) else {}
        ask = fnum(fill.get("avg_price"))
        bid = fnum(signal_book.get("signal_book_best_bid"))
        bid_depth = fnum(signal_book.get("signal_book_bid_depth_usd"))
        book_age = fnum(signal_book.get("signal_book_age_min"))
        effective_ask = None if ask is None else ask * 1.05
        edge = (
            None
            if probability is None or effective_ask is None
            else probability - effective_ask
        )
        ratio = (
            None
            if probability is None or effective_ask in (None, 0.0)
            else probability / effective_ask
        )
        if signal_book.get("signal_book_fetch_status") != "ok":
            blockers.append("не удалось проверить свежий стакан")
        if fill.get("fully_filled") is not True:
            blockers.append("нет полного исполнения на $1")
        if ask is None or ask > WEATHERBUCK2_MAX_ASK:
            blockers.append("цена выше лимита раннего входа")
        if edge is None or edge < WEATHERBUCK2_MIN_EDGE:
            blockers.append("преимущество после расходов недостаточно")
        if ratio is None or ratio < WEATHERBUCK2_MIN_PRICE_RATIO:
            blockers.append("отношение вероятности к цене недостаточно")
        if bid is None or bid_depth is None or bid_depth < 1.0:
            blockers.append("нет исполнимого выхода на $1")
        if book_age is None or book_age > MAX_BOOK_AGE_MIN:
            blockers.append("стакан устарел")
        prepared = {
            **source,
            "date": source.get("market_date", ""),
            "bucket": bucket,
            "side": "BUY YES",
            "token_id": token,
            "best_ask": ask,
            "best_bid": bid,
            "book_depth_usd": signal_book.get("signal_book_ask_depth_usd"),
            "book_age_min": book_age,
            "model_probability": probability,
            "early_model_probability": early_probability,
            "latest_model_probability": probability,
            "early_vs_latest_model": revision,
            "replaces_bucket": original_bucket if changed_leader else None,
            "net_probability_edge": edge,
            "probability_to_price_ratio": ratio,
            "event_url": (
                source.get("event_url")
                or (
                    "https://polymarket.com/event/"
                    + str((basket.get("latest_quote") or {}).get("event_slug") or "")
                    if isinstance(basket.get("latest_quote"), dict)
                    and (basket.get("latest_quote") or {}).get("event_slug")
                    else ""
                )
            ),
            "_signal_book": signal_book,
            "_decision_trace": build_decision_trace(
                city=source.get("city"),
                market_date=source.get("market_date"),
                token_id=token,
                bucket=bucket,
                weather_at_utc=weather_time(
                    explanation.get("entry_weather_evidence")
                ),
                model_at_utc=(
                    revision.get("latest_snapshot_at_utc")
                    or explanation.get("snapshot_at_utc")
                    or source.get("opened_at_utc")
                ),
                book_source_at_utc=signal_book.get(
                    "signal_book_source_timestamp_utc"
                ),
                book_captured_at_utc=signal_book.get(
                    "signal_book_captured_at_utc"
                ),
            ),
        }
        if blockers:
            rejected.append(
                {
                    "station": source.get("station", ""),
                    "city": source.get("city", ""),
                    "date": source.get("market_date", ""),
                    "bucket": bucket,
                    "token_id": token,
                    "latest_choice_bucket": choice,
                    "latest_snapshot_at_utc": revision.get(
                        "latest_snapshot_at_utc"
                    ),
                    "blockers": blockers,
                }
            )
        else:
            accepted.append(prepared)
    accepted.sort(
        key=lambda row: (
            -(fnum(row.get("net_probability_edge")) or -9.0),
            fnum(row.get("best_ask")) or 9.0,
        )
    )
    return accepted, rejected


def prioritized_weatherbuck2_rows(
    signals: list[dict[str, Any]],
    cancellations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Send the fresh actionable basket before explaining an obsolete one."""
    return [*signals, *cancellations]


def build_weatherbuck2_message(row: dict[str, Any]) -> str:
    probability = (fnum(row.get("model_probability")) or 0.0) * 100
    ask = (fnum(row.get("best_ask")) or 0.0) * 100
    edge = (fnum(row.get("net_probability_edge")) or 0.0) * 100
    depth = fnum(row.get("book_depth_usd")) or 0.0
    fifth = str(row.get("fifth_layer_summary") or "")
    explanation = row.get("model_explanation")
    explanation = explanation if isinstance(explanation, dict) else {}
    forecast_stage = str(explanation.get("forecast_stage") or "")
    model_values = explanation.get("model_values_c")
    model_count = len(model_values) if isinstance(model_values, list) else 0
    spread = fnum(explanation.get("model_spread_c"))
    revision = row.get("early_vs_latest_model")
    revision = revision if isinstance(revision, dict) else {}
    early_probability = (fnum(row.get("early_model_probability")) or 0.0) * 100
    latest_choice = str(revision.get("latest_choice_bucket") or row.get("bucket") or "?")
    latest_choice_probability = (fnum(revision.get("choice_probability")) or 0.0) * 100
    center_shift = fnum(revision.get("center_shift_c"))
    candidates = revision.get("candidates")
    candidates = candidates if isinstance(candidates, list) else []
    lines = [
        "🚨 WEATHERBUCK 2",
        (
            f"{row.get('city') or '?'} · {row.get('date') or '?'}"
            f" · BUY YES {row.get('bucket') or '?'}"
        ),
        (
            f"Сейчас {row.get('bucket') or '?'}: модель {probability:.0f}%"
            f" · рынок {ask:.1f}% · запас +{edge:.1f} п.п."
        ),
        f"Исполнимо на $1 · глубина ${depth:.0f}",
    ]
    if row.get("replaces_bucket"):
        lines.append(
            f"Свежая замена: {row.get('replaces_bucket')} → {row.get('bucket')}"
        )
    if revision:
        lines.append(
            f"Рано было {early_probability:.0f}% · свежий лидер "
            f"{latest_choice}: {latest_choice_probability:.0f}%"
        )
        if candidates:
            lines.append(
                "Соседи: "
                + " · ".join(
                    (
                        f"{candidate.get('bucket_label') or '?'} "
                        f"{(fnum(candidate.get('model_probability_proxy')) or 0.0) * 100:.0f}%"
                    )
                    for candidate in candidates
                )
            )
        if center_shift is not None and abs(center_shift) >= 0.05:
            sign = "+" if center_shift > 0 else ""
            lines.append(f"Сдвиг прогноза: {sign}{center_shift:.1f}°C")
    if forecast_stage == "day_of_weather_confirmed" and fifth:
        lines.append(f"Погода: {fifth}")
    elif model_count:
        spread_text = "?" if spread is None else f"{spread:.1f}°C"
        lines.append(f"Ранний прогноз: {model_count} модели · разброс {spread_text}")
    lines.append("Ранний сигнал. Решение и покупка только вручную.")
    if row.get("event_url"):
        lines.append(str(row["event_url"]))
    return "\n".join(lines)


def weatherbuck2_cancellation_key(row: dict[str, Any]) -> str:
    # A cancellation is a state transition of the original idea, not a new
    # event for every model revision.  Keeping snapshot time out of the key
    # prevents the same card from being cancelled dozens of times.
    return "|".join([weatherbuck2_alert_key(row), "CANCEL"])


def weatherbuck2_cancellation_is_current(row: dict[str, Any]) -> bool:
    """Never send a late cancellation for an already historical idea.

    A cancelled manual card is useful only while the market date and the
    repeated model check are current.  Historical rows remain in the report
    with their blockers, but must not create Telegram noise when the notifier
    is restarted or its sent-key journal is rebuilt.
    """
    blockers = row.get("blockers")
    blockers = blockers if isinstance(blockers, list) else []
    if str(row.get("date") or "") < datetime.now().astimezone().date().isoformat():
        return False
    return not any(
        reason in {
            "отчёт WeatherBuck 2 устарел",
            "нет свежей повторной проверки прогноза",
        }
        for reason in blockers
    )


def build_weatherbuck2_cancellation_message(row: dict[str, Any]) -> str:
    return "\n".join(
        [
            "⚠️ WEATHERBUCK 2 — СИГНАЛ СНЯТ",
            (
                f"{row.get('city') or '?'} · {row.get('date') or '?'}"
                f" · прежний YES {row.get('bucket') or '?'}"
            ),
            (
                "Свежий прогноз сменил лидирующую корзину на "
                f"{row.get('latest_choice_bucket') or '?'}."
            ),
            "Предыдущую карточку больше не считать актуальной.",
        ]
    )


def prepare_paper_edge_execution(row: dict[str, Any]) -> dict[str, Any]:
    """Attach a contemporaneous book without hiding an unverified observation."""
    prepared = dict(row)
    signal_book = fetch_signal_book(str(row.get("token_id") or ""), budget_usd=1.0)
    fill = signal_book.get("signal_book_simulated_fill")
    fill = fill if isinstance(fill, dict) else {}
    age = fnum(signal_book.get("signal_book_age_min"))
    verified = bool(
        signal_book.get("signal_book_fetch_status") == "ok"
        and fill.get("fully_filled") is True
        and fnum(fill.get("avg_price")) is not None
        and fnum(signal_book.get("signal_book_best_bid")) is not None
        and (fnum(signal_book.get("signal_book_bid_depth_usd")) or 0.0) >= 1.0
        and age is not None
        and age <= MAX_BOOK_AGE_MIN
    )
    prepared["_signal_book"] = signal_book
    prepared["_paper_edge_execution_verified"] = verified
    prepared["_paper_edge_execution_status"] = (
        "verified_fresh_book" if verified else "unverified_observation_only"
    )
    return prepared


def telegram_credentials() -> tuple[str, str]:
    token = os.environ.get("TELEGRAM_BOT_TOKEN") or os.environ.get("POLYMETEO_TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID") or os.environ.get("POLYMETEO_TELEGRAM_CHAT_ID", "")
    if not token or not chat_id:
        raise RuntimeError("telegram credentials are missing")
    return token, chat_id


def send_telegram(text: str) -> dict[str, Any]:
    if not telegram_outbound_enabled():
        raise RuntimeError(
            "telegram outbound is disabled by the operator console contract"
        )
    token, chat_id = telegram_credentials()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode(
        {
            "chat_id": chat_id,
            "text": text,
            "disable_web_page_preview": "true",
        }
    ).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST")
    with urllib.request.urlopen(request, timeout=15) as response:
        body = response.read().decode("utf-8", errors="replace")
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return {"raw": body}


def write_md(payload: dict[str, Any]) -> None:
    lines = [
        f"# Weather Telegram Notifier - {RUN_DATE}",
        "",
        f"- generated UTC: `{payload.get('generated_at_utc')}`",
        f"- status: `{payload.get('status')}`",
        f"- strict signals: `{payload.get('ready_rows')}`",
        f"- WeatherBuck 2 signals: `{payload.get('weatherbuck2_rows')}`",
        f"- Fast Paper signals: `{payload.get('paper_edge_rows')}`",
        f"- quiet observations: `{payload.get('scout_rows')}`",
        f"- sent: `{payload.get('sent')}`",
        f"- dry run: `{payload.get('dry_run')}`",
        f"- operator mode: `{payload.get('operator_mode')}`",
        f"- outbound enabled: `{payload.get('outbound_enabled')}`",
        f"- would send: `{payload.get('would_send')}`",
        f"- shadow records written: `{payload.get('shadow_records_written')}`",
        "",
        "## Last Alert",
        "",
        f"- city: `{payload.get('alert_city', '')}`",
        f"- bucket: `{payload.get('alert_bucket', '')}`",
        f"- side: `{payload.get('alert_side', '')}`",
        f"- ask: `{payload.get('alert_best_ask', '')}`",
    ]
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


@single_process_notifier
def main() -> int:
    parser = argparse.ArgumentParser(description="Send concise, executable weather Telegram signals.")
    parser.add_argument("--pack", default=str(PACK_CSV))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--test", action="store_true", help="Send or print a one-time Telegram test message.")
    args = parser.parse_args()

    loaded = load_env_file()
    state = read_json(STATE_JSON)
    sent_keys = set(state.get("sent_keys", [])) if isinstance(state.get("sent_keys"), list) else set()
    raw_sent_key_times = state.get("sent_key_times")
    sent_key_times = dict(raw_sent_key_times) if isinstance(raw_sent_key_times, dict) else {}
    for key, timestamp in sent_key_times_from_proof(PROOF_JOURNAL).items():
        sent_keys.add(key)
        sent_key_times[key] = max(float(sent_key_times.get(key, 0.0)), timestamp)
    initial_sent_keys = set(sent_keys)
    shadow_keys = (
        set(state.get("shadow_keys", []))
        if isinstance(state.get("shadow_keys"), list)
        else set()
    )
    raw_shadow_key_times = state.get("shadow_key_times")
    shadow_key_times = (
        dict(raw_shadow_key_times) if isinstance(raw_shadow_key_times, dict) else {}
    )
    for key, timestamp in shadow_key_times_from_journal(
        OPERATOR_SHADOW_JOURNAL
    ).items():
        shadow_keys.add(key)
        shadow_key_times[key] = max(
            float(shadow_key_times.get(key, 0.0)), timestamp
        )
    initial_shadow_keys = set(shadow_keys)
    outbound_enabled = telegram_outbound_enabled()
    effective_dry_run = args.dry_run or not outbound_enabled

    def seen_keys() -> set[str]:
        return sent_keys | shadow_keys if effective_dry_run else sent_keys

    def record_delivery_key(key: str) -> None:
        if effective_dry_run:
            shadow_keys.add(key)
        else:
            sent_keys.add(key)

    payload: dict[str, Any] = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "pack": args.pack,
        "dry_run": effective_dry_run,
        "requested_dry_run": args.dry_run,
        "operator_mode": TELEGRAM_OPERATOR_MODE,
        "outbound_enabled": outbound_enabled,
        "real_send_allowed": not effective_dry_run,
        "would_send": 0,
        "shadow_records_written": 0,
        "env_loaded_keys": sorted(loaded),
        "status": "ok",
        "ready_rows": 0,
        "sent": 0,
    }

    try:
        if args.test:
            text = "✅ Погодные сигналы подключены. В Telegram придут только 🚨 и ⚡."
            if effective_dry_run:
                payload.update({"status": "test_dry_run", "message": text})
                payload["would_send"] = 1
                append_operator_shadow_record(
                    {},
                    key="OPERATOR_TEST",
                    route="SYSTEM_TEST",
                    action="CARD_CREATE",
                    message=text,
                )
                payload["shadow_records_written"] += 1
            else:
                payload.update({"status": "test_sent", "telegram_response": send_telegram(text), "sent": 1})
        else:
            alignment_rows = read_csv(SOURCE_ALIGNMENT_CSV)
            all_pack_rows = enrich_fifth_layer_context(enrich_ready_model_context(
                enrich_source_alignment(read_csv(Path(args.pack)), alignment_rows)
            ))
            strict_rows, raw_ready_rows, strict_rejected = ready_rows(all_pack_rows)
            strict_rows, preflight_rejected = preflight_ready_rows(strict_rows)
            # Preserve the complete internal census, but do not let a READY
            # row consume the channel ahead of the two agreed card types.
            rows = strict_rows if STRICT_TELEGRAM_ENABLED else []
            all_triage_rows = enrich_source_alignment(
                enrich_market_identity(read_csv(TRIAGE_CSV), read_csv(EXECUTION_SNAPSHOT_CSV)),
                alignment_rows,
            )
            paper_edges, paper_edge_rejected = (
                paper_edge_rows(all_triage_rows) if PAPER_EDGE_TELEGRAM_ENABLED else ([], [])
            )
            scouts, scout_rejected = scout_rows(all_pack_rows)
            weatherbuck2, weatherbuck2_rejected = (
                prepare_weatherbuck2_rows(read_json(WEATHERBUCK2_REPORT))
                if WEATHERBUCK2_TELEGRAM_ENABLED
                else ([], [])
            )
            weatherbuck2_cancellations: list[dict[str, Any]] = []
            for rejected_row in weatherbuck2_rejected:
                blockers = rejected_row.get("blockers")
                blockers = blockers if isinstance(blockers, list) else []
                original_key = weatherbuck2_alert_key(rejected_row)
                cancellation_key = weatherbuck2_cancellation_key(rejected_row)
                if (
                    weatherbuck2_cancellation_is_current(rejected_row)
                    and
                    any(
                        str(reason).startswith("свежий прогноз сменил лидера:")
                        for reason in blockers
                    )
                    and original_key in (sent_keys | shadow_keys)
                    and cancellation_key not in seen_keys()
                ):
                    weatherbuck2_cancellations.append(
                        {
                            **rejected_row,
                            "_cancellation": True,
                            "_cancellation_key": cancellation_key,
                        }
                    )
            payload["ready_rows"] = len(strict_rows)
            payload["ready_telegram_enabled"] = STRICT_TELEGRAM_ENABLED
            payload["raw_ready_rows"] = raw_ready_rows
            payload["strict_rejected"] = strict_rejected[:10]
            payload["preflight_rejected"] = preflight_rejected[:10]
            payload["paper_edge_rows"] = len(paper_edges)
            payload["paper_edge_rejected"] = paper_edge_rejected[:10]
            payload["scout_rows"] = len(scouts)
            payload["scout_rejected"] = scout_rejected[:10]
            payload["scout_telegram_enabled"] = SCOUT_TELEGRAM_ENABLED
            payload["weatherbuck2_rows"] = len(weatherbuck2)
            payload["weatherbuck2_rejected"] = weatherbuck2_rejected[:20]
            payload["proof_snapshots_written"] = capture_followup_snapshots(
                [
                    ("ready", all_pack_rows, alert_key),
                    ("paper_edge", all_triage_rows, paper_edge_alert_key),
                    ("scout", all_pack_rows, scout_alert_key),
                ],
                seen_keys(),
                state,
            )
            for row in rows:
                key = alert_key(row)
                legacy_prefix = legacy_alert_prefix(row)
                if key in seen_keys():
                    continue
                if any(old_key.startswith(legacy_prefix) for old_key in seen_keys()):
                    record_delivery_key(key)
                    continue
                text = build_message(row, total_ready=len(rows))
                payload.update(
                    {
                        "alert_key": key,
                        "alert_city": row.get("city", ""),
                        "alert_bucket": row.get("bucket", ""),
                        "alert_side": row.get("side", ""),
                        "alert_best_ask": row.get("best_ask", ""),
                    }
                )
                payload["operator_route"] = telegram_route_for_strategy(
                    str(row.get("strategy") or "READY")
                )
                if effective_dry_run:
                    payload.update({"status": "signal_dry_run", "message": text})
                    payload["would_send"] = 1
                    append_operator_shadow_record(
                        row,
                        key=key,
                        route=payload["operator_route"],
                        action="CARD_CREATE",
                        message=text,
                    )
                    payload["shadow_records_written"] += 1
                    record_delivery_key(key)
                else:
                    signal_book = row.get("_signal_book")
                    response = send_telegram(text)
                    append_jsonl(
                        PROOF_JOURNAL,
                        proof_record(
                            row, key=key, lane="ready", event="telegram_sent", response=response,
                            signal_book=signal_book,
                        ),
                    )
                    payload.update({"status": "signal_sent", "telegram_response": response, "sent": 1})
                    record_delivery_key(key)
                break
            else:
                for row in prioritized_weatherbuck2_rows(
                    weatherbuck2, weatherbuck2_cancellations
                ):
                    is_cancellation = row.get("_cancellation") is True
                    key = (
                        str(row.get("_cancellation_key") or "")
                        if is_cancellation
                        else weatherbuck2_alert_key(row)
                    )
                    if key in seen_keys():
                        continue
                    text = (
                        build_weatherbuck2_cancellation_message(row)
                        if is_cancellation
                        else build_weatherbuck2_message(row)
                    )
                    payload.update(
                        {
                            "alert_key": key,
                            "alert_city": row.get("city", ""),
                            "alert_bucket": row.get("bucket", ""),
                            "alert_side": (
                                "SIGNAL CANCELLED"
                                if is_cancellation
                                else "BUY YES"
                            ),
                            "alert_best_ask": row.get("best_ask", ""),
                        }
                    )
                    payload["operator_route"] = telegram_route_for_strategy(
                        "EARLY_FORECAST_VALUE"
                    )
                    if effective_dry_run:
                        payload.update(
                            {
                                "status": (
                                    "weatherbuck2_cancellation_dry_run"
                                    if is_cancellation
                                    else "weatherbuck2_dry_run"
                                ),
                                "message": text,
                            }
                        )
                        payload["would_send"] = 1
                        append_operator_shadow_record(
                            row,
                            key=key,
                            route=payload["operator_route"],
                            action=("CARD_CANCEL" if is_cancellation else "CARD_CREATE"),
                            message=text,
                        )
                        payload["shadow_records_written"] += 1
                        record_delivery_key(key)
                    else:
                        signal_book = row.get("_signal_book")
                        response = send_telegram(text)
                        append_jsonl(
                            PROOF_JOURNAL,
                            proof_record(
                                row,
                                key=key,
                                lane="weatherbuck2",
                                event=(
                                    "telegram_signal_cancelled"
                                    if is_cancellation
                                    else "telegram_sent"
                                ),
                                response=response,
                                signal_book=signal_book,
                            ),
                        )
                        payload.update(
                            {
                                "status": (
                                    "weatherbuck2_cancellation_sent"
                                    if is_cancellation
                                    else "weatherbuck2_sent"
                                ),
                                "telegram_response": response,
                                "sent": 1,
                            }
                        )
                        record_delivery_key(key)
                    break
                else:
                    for row in paper_edges:
                        key = paper_edge_alert_key(row)
                        legacy_prefix = legacy_paper_edge_alert_prefix(row)
                        if key in seen_keys():
                            continue
                        if any(old_key.startswith(legacy_prefix) for old_key in seen_keys()):
                            record_delivery_key(key)
                            continue
                        row = prepare_paper_edge_execution(row)
                        if row.get("_paper_edge_execution_verified") is not True:
                            paper_edge_rejected.append(
                                {
                                    "city": row.get("city", ""),
                                    "bucket": row.get("bucket", ""),
                                    "blockers": [
                                        "нет свежего подтверждённого исполнения на $1"
                                    ],
                                }
                            )
                            continue
                        text = build_paper_edge_message(row, total_edges=len(paper_edges))
                        payload.update(
                            {
                                "alert_key": key,
                                "alert_city": row.get("city", ""),
                                "alert_bucket": row.get("bucket", ""),
                                "alert_side": row.get("side", ""),
                                "alert_best_ask": (
                                    (row.get("_signal_book") or {})
                                    .get("signal_book_simulated_fill", {})
                                    .get("avg_price", "")
                                ),
                            }
                        )
                        payload["operator_route"] = telegram_route_for_strategy(
                            str(row.get("strategy") or "PAPER_EDGE")
                        )
                        if effective_dry_run:
                            payload.update({"status": "fast_paper_dry_run", "message": text})
                            payload["would_send"] = 1
                            append_operator_shadow_record(
                                row,
                                key=key,
                                route=payload["operator_route"],
                                action="CARD_CREATE",
                                message=text,
                            )
                            payload["shadow_records_written"] += 1
                            record_delivery_key(key)
                        else:
                            signal_book = row.get("_signal_book")
                            response = send_telegram(text)
                            append_jsonl(
                                PROOF_JOURNAL,
                                proof_record(
                                    row, key=key, lane="paper_edge", event="telegram_sent", response=response,
                                    signal_book=signal_book,
                                ),
                            )
                            payload.update({"status": "fast_paper_sent", "telegram_response": response, "sent": 1})
                            record_delivery_key(key)
                        break
                    else:
                        payload["paper_edge_rejected"] = paper_edge_rejected[:20]
                        payload["status"] = (
                            "no_new_signal"
                            if rows
                            else (
                                "no_new_weatherbuck2"
                                if weatherbuck2
                                else (
                                    "no_new_fast_paper"
                                    if paper_edges
                                    else "quiet_observation_only"
                                )
                            )
                        )
    except Exception as exc:
        payload["status"] = "error"
        payload["error"] = f"{type(exc).__name__}: {exc}"

    recorded_at = datetime.now(timezone.utc).timestamp()
    for key in sent_keys:
        sent_key_times.setdefault(key, 0.0)
    for key in sent_keys - initial_sent_keys:
        sent_key_times[key] = recorded_at
    retained_keys = sorted(sent_keys, key=lambda key: (float(sent_key_times.get(key, 0.0)), key))[-5000:]
    state["sent_keys"] = retained_keys
    state["sent_key_times"] = {key: sent_key_times.get(key, 0.0) for key in retained_keys}
    for key in shadow_keys:
        shadow_key_times.setdefault(key, 0.0)
    for key in shadow_keys - initial_shadow_keys:
        shadow_key_times[key] = recorded_at
    retained_shadow_keys = sorted(
        shadow_keys,
        key=lambda key: (float(shadow_key_times.get(key, 0.0)), key),
    )[-5000:]
    state["shadow_keys"] = retained_shadow_keys
    state["shadow_key_times"] = {
        key: shadow_key_times.get(key, 0.0) for key in retained_shadow_keys
    }
    state["updated_at_utc"] = payload["generated_at_utc"]
    write_json(STATE_JSON, state)
    write_json(REPORT_JSON, payload)
    write_md(payload)
    print(json.dumps({k: payload.get(k) for k in ["status", "operator_mode", "outbound_enabled", "would_send", "shadow_records_written", "ready_rows", "weatherbuck2_rows", "paper_edge_rows", "scout_rows", "sent", "error"]}, ensure_ascii=False))
    return 0 if payload["status"] != "error" else 2


if __name__ == "__main__":
    raise SystemExit(main())
