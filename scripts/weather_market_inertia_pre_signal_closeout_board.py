#!/usr/bin/env python3
"""Closeout scoreboard for market-inertia pre-signal radar watch rows.

This board scores only `pre_signal_radar_watch` observations. It is separate
from strict/soft/live and from raw after-fact watch closeout so the project can
measure whether early cheap-NO shapes are real edge or cheap traps.
"""

from __future__ import annotations

import csv
import json
import math
import re
import sys
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from core.project_thermal_core import infer_market_unit, market_bucket_for_c  # noqa: E402
from scripts.weather_brain_paper_trade_io import latest_truth_by_icao_date  # noqa: E402
from scripts.weather_brain_truth_audit import station_daily_truth_lookup  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EARLY_WATCH_JSON = ANALYSIS_DIR / "weather_market_inertia_early_watch_board.json"
TRUTH_JSON = ANALYSIS_DIR / "weather_brain_truth_audit.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_pre_signal_closeout_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_pre_signal_closeout_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_pre_signal_closeout_board.csv"

STAKE_USD = 1.0
SAMPLE_MILESTONES = (10, 25, 40)
PRE_SIGNAL_WATCH_STATUSES = {"pre_signal_radar_watch"}
MARKET_LABEL_UNKNOWN = "missing_market_label"
GAMMA_EVENTS_URL = "https://gamma-api.polymarket.com/events"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def case_key(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            "pre_signal",
            str(row.get("icao") or "").strip().upper(),
            str(row.get("local_date") or "").strip(),
            str(row.get("strategy") or "").strip(),
            "NO",
            str(bucket_int(row.get("strategy_bucket")) or ""),
        ]
    )


def pnl_for_no(*, win: bool | None, entry_no_price: float | None, stake_usd: float = STAKE_USD) -> float | None:
    if win is None or entry_no_price is None or entry_no_price <= 0:
        return None
    shares = stake_usd / entry_no_price
    exit_price = 1.0 if win else 0.0
    return round(shares * (exit_price - entry_no_price), 4)


def parsed_json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if not isinstance(value, str):
        return []
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


def event_slug(event_url: Any) -> str:
    value = str(event_url or "").strip()
    if not value:
        return ""
    parsed = urllib.parse.urlparse(value)
    parts = [part for part in parsed.path.split("/") if part]
    if "event" in parts:
        index = parts.index("event")
        if index + 1 < len(parts):
            return parts[index + 1]
    return parts[-1] if parts else value


def fetch_gamma_event(slug: str) -> Mapping[str, Any] | None:
    if not slug:
        return None
    urls = [
        f"{GAMMA_EVENTS_URL}/slug/{urllib.parse.quote(slug)}",
        f"{GAMMA_EVENTS_URL}?{urllib.parse.urlencode({'slug': slug})}",
    ]
    for url in urls:
        request = urllib.request.Request(url, headers={"User-Agent": "polymeteo-readonly-scoring-audit/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=12) as response:  # noqa: S310 - read-only public market metadata.
                payload = json.loads(response.read().decode("utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, list) and payload and isinstance(payload[0], Mapping):
            return payload[0]
        if isinstance(payload, Mapping):
            return payload
    return None


def build_market_lookup_from_events(scored_source_rows: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    slugs = sorted({event_slug(row.get("event_url")) for row in scored_source_rows if token_id(row)})
    for slug in slugs:
        event = fetch_gamma_event(slug)
        markets = event.get("markets") if isinstance(event, Mapping) else None
        if not isinstance(markets, list):
            continue
        for market in markets:
            if not isinstance(market, Mapping):
                continue
            tokens = [str(token).strip() for token in parsed_json_list(market.get("clobTokenIds"))]
            if len(tokens) < 2 or not tokens[1]:
                continue
            label = str(market.get("groupItemTitle") or market.get("question") or market.get("slug") or "").strip()
            lookup[tokens[1]] = {
                "market_label": label,
                "market_question": market.get("question"),
                "market_slug": market.get("slug"),
                "event_slug": slug,
            }
    return lookup


def token_id(row: Mapping[str, Any]) -> str:
    return str(row.get("no_token_id") or "").strip()


def market_label_from_row(row: Mapping[str, Any], market_lookup: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    label = str(row.get("market_label") or row.get("market_outcome_label") or row.get("outcome_label") or "").strip()
    question = str(row.get("market_question") or row.get("question") or "").strip()
    market_slug = str(row.get("market_slug") or "").strip()
    lookup = market_lookup.get(token_id(row), {}) if token_id(row) else {}
    if not label:
        label = str(lookup.get("market_label") or lookup.get("label") or lookup.get("groupItemTitle") or "").strip()
    if not question:
        question = str(lookup.get("market_question") or lookup.get("question") or "").strip()
    if not market_slug:
        market_slug = str(lookup.get("market_slug") or lookup.get("slug") or "").strip()
    return {
        "market_label": label,
        "market_question": question,
        "market_slug": market_slug,
        "market_label_source": "row_or_lookup" if label else MARKET_LABEL_UNKNOWN,
    }


def parse_market_label(label: Any) -> dict[str, Any]:
    text = str(label or "").strip()
    normalized = (
        text.lower()
        .replace("°", "")
        .replace("degrees", "")
        .replace("degree", "")
        .replace("celsius", "")
        .replace("fahrenheit", "")
        .replace("–", "-")
        .replace("—", "-")
    )
    numbers = [int(value) for value in re.findall(r"\d+", normalized)]
    if not text or not numbers:
        return {"market_label_type": MARKET_LABEL_UNKNOWN}
    if re.search(r"\bor\s+(higher|above|more)\b|\b(higher|above)\b", normalized):
        return {"market_label_type": "or_higher", "market_label_bucket": numbers[0]}
    if re.search(r"\bor\s+(below|lower|less)\b|\b(below|lower)\b", normalized):
        return {"market_label_type": "or_below", "market_label_bucket": numbers[0]}
    if len(numbers) >= 2 and re.search(r"\b(to|through|thru|between)\b|-", normalized):
        low = min(numbers[0], numbers[1])
        high = max(numbers[0], numbers[1])
        return {"market_label_type": "range", "market_label_low": low, "market_label_high": high}
    return {"market_label_type": "exact", "market_label_bucket": numbers[0]}


def corrected_no_outcome(*, truth_bucket: int | None, parsed_label: Mapping[str, Any]) -> tuple[str, bool | None]:
    if truth_bucket is None:
        return "pending_truth", None
    label_type = str(parsed_label.get("market_label_type") or MARKET_LABEL_UNKNOWN)
    if label_type == "or_higher":
        bound = bucket_int(parsed_label.get("market_label_bucket"))
        if bound is None:
            return "not_scored_bad_market_label", None
        win = truth_bucket < bound
    elif label_type == "or_below":
        bound = bucket_int(parsed_label.get("market_label_bucket"))
        if bound is None:
            return "not_scored_bad_market_label", None
        win = truth_bucket > bound
    elif label_type == "range":
        low = bucket_int(parsed_label.get("market_label_low"))
        high = bucket_int(parsed_label.get("market_label_high"))
        if low is None or high is None:
            return "not_scored_bad_market_label", None
        win = truth_bucket < low or truth_bucket > high
    elif label_type == "exact":
        bucket = bucket_int(parsed_label.get("market_label_bucket"))
        if bucket is None:
            return "not_scored_bad_market_label", None
        win = truth_bucket != bucket
    else:
        return "not_scored_missing_market_label", None
    return ("pre_signal_win" if win else "pre_signal_loss"), win


def pre_signal_seed(row: Mapping[str, Any], generated_at_utc: str) -> dict[str, Any] | None:
    if str(row.get("watch_status") or "") not in PRE_SIGNAL_WATCH_STATUSES:
        return None
    key = case_key(row)
    if not key.strip("|"):
        return None
    entry = safe_float(row.get("entry_no_price"))
    return {
        "pre_signal_case_key": key,
        "first_seen_at_utc": generated_at_utc,
        "last_seen_at_utc": generated_at_utc,
        "closeout_status": "pending_truth",
        "icao": str(row.get("icao") or "").strip().upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": "NO",
        "strategy_bucket": bucket_int(row.get("strategy_bucket")),
        "weather_primary_bucket": bucket_int(row.get("weather_primary_bucket")),
        "bucket_gap_above_primary": bucket_int(row.get("bucket_gap_above_primary")),
        "entry_no_price": None if entry is None else round(entry, 6),
        "liquidity_snapshot_status": row.get("liquidity_snapshot_status"),
        "liquidity_snapshot_error": row.get("liquidity_snapshot_error"),
        "liquidity_snapshot_at_utc": row.get("liquidity_snapshot_at_utc"),
        "event_url": row.get("event_url"),
        "market_label": row.get("market_label") or row.get("market_outcome_label") or row.get("outcome_label"),
        "market_question": row.get("market_question") or row.get("question"),
        "market_slug": row.get("market_slug"),
        "yes_token_id": row.get("yes_token_id"),
        "no_token_id": row.get("no_token_id"),
        "best_yes_ask": safe_float(row.get("best_yes_ask")),
        "best_no_ask": safe_float(row.get("best_no_ask")),
        "yes_pool_size": safe_float(row.get("yes_pool_size")),
        "no_pool_size": safe_float(row.get("no_pool_size")),
        "paper_permission": row.get("paper_permission"),
        "timing_label": row.get("timing_label"),
        "preflip_signal_status": row.get("preflip_signal_status"),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "watch_reason": row.get("watch_reason"),
        "watch_status": row.get("watch_status"),
        "lane": row.get("lane"),
        "quote_capture_status": row.get("quote_capture_status"),
        "quote_capture_blocker_reason": row.get("quote_capture_blocker_reason"),
        "pre_signal_radar_target_key": row.get("fast_quote_radar_target_key"),
        "execution_proof_status": row.get("execution_proof_status"),
        "execution_proof_captured_at_utc": row.get("execution_proof_captured_at_utc"),
        "read_only": True,
    }


def merge_history(current_rows: Sequence[Mapping[str, Any]], previous_payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    current_keys = {
        str(row.get("pre_signal_case_key") or case_key(row))
        for row in current_rows
        if str(row.get("pre_signal_case_key") or case_key(row))
    }
    for row in rows(previous_payload):
        key = str(row.get("pre_signal_case_key") or case_key(row))
        if key:
            merged[key] = dict(row)
    for row in current_rows:
        key = str(row.get("pre_signal_case_key") or case_key(row))
        if not key:
            continue
        if key in merged:
            merged[key]["last_seen_at_utc"] = row.get("last_seen_at_utc") or merged[key].get("last_seen_at_utc")
            for field in (
                "paper_permission",
                "timing_label",
                "preflip_signal_status",
                "quote_capture_status",
                "quote_capture_blocker_reason",
                "watch_status",
                "lane",
                "pre_signal_radar_target_key",
                "liquidity_snapshot_status",
                "liquidity_snapshot_error",
                "liquidity_snapshot_at_utc",
                "event_url",
                "market_label",
                "market_question",
                "market_slug",
                "yes_token_id",
                "no_token_id",
                "best_yes_ask",
                "best_no_ask",
                "yes_pool_size",
                "no_pool_size",
                "execution_proof_status",
                "execution_proof_captured_at_utc",
            ):
                if row.get(field) not in (None, ""):
                    merged[key][field] = row.get(field)
        else:
            merged[key] = dict(row)
    for key, row in merged.items():
        is_pre_signal = row.get("watch_status") == "pre_signal_radar_watch" or row.get("lane") == "pre_signal_radar"
        if (
            is_pre_signal
            and key not in current_keys
            and row.get("closeout_status") == "pending_truth"
            and row.get("quote_capture_status") == "cheap_no_before_signal"
        ):
            row["quote_capture_status"] = "stale_pre_signal_radar_watch"
            row["quote_capture_blocker_reason"] = "current pre-signal radar no longer confirms live best NO ask"
    return list(merged.values())


def score_row(row: Mapping[str, Any], truth: Mapping[str, Any], market_lookup: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    out = dict(row)
    truth_bucket = bucket_int(truth.get("truth_bucket"))
    if truth_bucket is None:
        truth_max_c = safe_float(truth.get("truth_max_c"))
        unit = str(row.get("market_unit") or "").strip().upper()
        if unit not in {"C", "F"}:
            unit = infer_market_unit(row.get("icao"), row.get("strategy_bucket"))
        truth_bucket = market_bucket_for_c(truth_max_c, unit) if truth_max_c is not None else None
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    entry_price = safe_float(row.get("entry_no_price"))
    if not truth or truth_bucket is None or str(truth.get("audit_verdict") or "") == "pending_truth":
        old_outcome = "pending_truth"
        old_win = None
    elif strategy_bucket is None:
        old_outcome = "not_scored_no_bucket"
        old_win = None
    else:
        old_win = truth_bucket != strategy_bucket
        old_outcome = "pre_signal_win" if old_win else "pre_signal_loss"

    label_info = market_label_from_row(row, market_lookup)
    parsed_label = parse_market_label(label_info.get("market_label"))
    if old_outcome == "pending_truth":
        corrected_outcome, corrected_win = "pending_truth", None
    elif old_outcome == "not_scored_no_bucket":
        corrected_outcome, corrected_win = "not_scored_no_bucket", None
    else:
        corrected_outcome, corrected_win = corrected_no_outcome(truth_bucket=truth_bucket, parsed_label=parsed_label)

    old_pnl = pnl_for_no(win=old_win, entry_no_price=entry_price)
    corrected_pnl = pnl_for_no(win=corrected_win, entry_no_price=entry_price)
    out.update(
        {
            "closeout_status": corrected_outcome,
            "old_closeout_status": old_outcome,
            "corrected_closeout_status": corrected_outcome,
            "truth_bucket": truth_bucket,
            "truth_max_c": safe_float(truth.get("truth_max_c")),
            "truth_source": truth.get("truth_source"),
            "truth_audit_verdict": truth.get("audit_verdict"),
            "truth_detected_at_utc": truth.get("detected_at_utc") or truth.get("snapshot_hour_utc"),
            "old_pre_signal_win": old_win,
            "corrected_pre_signal_win": corrected_win,
            "pre_signal_win": corrected_win,
            "old_pnl_usd": old_pnl,
            "corrected_pnl_usd": corrected_pnl,
            "paper_pnl_usd": corrected_pnl,
            "token_id": token_id(row),
            "market_label": label_info.get("market_label"),
            "market_question": label_info.get("market_question"),
            "market_slug": label_info.get("market_slug"),
            "market_label_source": label_info.get("market_label_source"),
            "market_label_type": parsed_label.get("market_label_type"),
            "market_label_bucket": parsed_label.get("market_label_bucket"),
            "market_label_low": parsed_label.get("market_label_low"),
            "market_label_high": parsed_label.get("market_label_high"),
            "synthetic_bucket": strategy_bucket,
            "old_result_validity": "valid" if old_outcome == corrected_outcome else "overstated_or_invalid_synthetic_bucket_scoring",
        }
    )
    return out


def apply_no_token_dedup(scored_rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in scored_rows:
        out = dict(row)
        group = token_id(out) or str(out.get("pre_signal_case_key") or case_key(out))
        out["dedup_group"] = group
        grouped.setdefault(group, []).append(out)

    deduped: list[dict[str, Any]] = []
    for group, group_rows in grouped.items():
        ordered = sorted(
            group_rows,
            key=lambda row: (
                str(row.get("first_seen_at_utc") or ""),
                safe_float(row.get("entry_no_price"), 999.0) or 999.0,
                str(row.get("pre_signal_case_key") or ""),
            ),
        )
        for index, row in enumerate(ordered, start=1):
            excluded = index > 1 and bool(token_id(row))
            counted_pnl = None if excluded else row.get("corrected_pnl_usd")
            row.update(
                {
                    "dedup_group": group,
                    "dedup_rank": index,
                    "dedup_count": len(ordered),
                    "dedup_excluded_from_corrected_pnl": excluded,
                    "corrected_pnl_usd_counted": counted_pnl,
                    "paper_pnl_usd": counted_pnl,
                }
            )
            if excluded and row.get("old_result_validity") == "valid":
                row["old_result_validity"] = "overstated_or_invalid_duplicate_no_token"
            deduped.append(row)
    return deduped


def build_scored_rows(
    *,
    early_watch_payload: Mapping[str, Any],
    truth_payload: Mapping[str, Any],
    previous_payload: Mapping[str, Any],
    generated_at_utc: str,
    market_lookup: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    seeds = [
        seed
        for row in rows(early_watch_payload)
        if (seed := pre_signal_seed(row, generated_at_utc)) is not None
    ]
    merged = merge_history(seeds, previous_payload)
    truth_by_key = latest_truth_by_icao_date(truth_payload)
    for key, fact in station_daily_truth_lookup().items():
        current = truth_by_key.get(key)
        current_verdict = str((current or {}).get("audit_verdict") or "")
        if not current or current_verdict == "pending_truth":
            truth_by_key[key] = fact
    if market_lookup is None:
        missing_label_rows = [
            row
            for row in merged
            if token_id(row)
            and not (row.get("market_label") or row.get("market_outcome_label") or row.get("outcome_label"))
            and row.get("event_url")
        ]
        lookup = build_market_lookup_from_events(missing_label_rows)
    else:
        lookup = market_lookup
    scored = [
        score_row(
            row,
            truth_by_key.get((str(row.get("icao") or "").upper(), str(row.get("local_date") or "")), {}),
            lookup,
        )
        for row in merged
    ]
    deduped = apply_no_token_dedup(scored)
    order = {
        "pending_truth": 0,
        "pre_signal_win": 1,
        "pre_signal_loss": 2,
        "not_scored_missing_market_label": 3,
        "not_scored_bad_market_label": 4,
        "not_scored_no_bucket": 5,
    }
    deduped.sort(
        key=lambda row: (
            order.get(str(row.get("closeout_status")), 9),
            str(row.get("icao")),
            str(row.get("local_date")),
            str(row.get("dedup_group")),
            int(row.get("dedup_rank") or 0),
        )
    )
    return deduped


def sample_stage(closed: int) -> str:
    if closed >= 40:
        return "review_40_closed"
    if closed >= 25:
        return "collect_to_40"
    if closed >= 10:
        return "collect_to_25"
    return "collect_to_10"


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    statuses = Counter(str(row.get("closeout_status")) for row in out_rows)
    old_statuses = Counter(str(row.get("old_closeout_status")) for row in out_rows)
    lanes = Counter(str(row.get("watch_status") or row.get("lane") or "unknown") for row in out_rows)
    counted_rows = [row for row in out_rows if not row.get("dedup_excluded_from_corrected_pnl")]
    corrected_statuses = Counter(str(row.get("corrected_closeout_status")) for row in counted_rows)
    closed = corrected_statuses["pre_signal_win"] + corrected_statuses["pre_signal_loss"]
    old_closed = old_statuses["pre_signal_win"] + old_statuses["pre_signal_loss"]
    corrected_pnl = round(sum(safe_float(row.get("corrected_pnl_usd_counted"), 0.0) or 0.0 for row in counted_rows), 4)
    old_pnl = round(sum(safe_float(row.get("old_pnl_usd"), 0.0) or 0.0 for row in out_rows), 4)
    valid_prices = [price for row in out_rows if (price := safe_float(row.get("entry_no_price"))) is not None]
    duplicate_token_rows = sum(1 for row in out_rows if row.get("dedup_excluded_from_corrected_pnl"))
    duplicate_token_groups = sum(1 for row in counted_rows if int(row.get("dedup_count") or 0) > 1 and row.get("no_token_id"))
    return {
        "rows": len(out_rows),
        "corrected_positions": len(counted_rows),
        "closed_rows": closed,
        "pending_truth_rows": corrected_statuses["pending_truth"],
        "wins": corrected_statuses["pre_signal_win"],
        "losses": corrected_statuses["pre_signal_loss"],
        "win_rate": round(corrected_statuses["pre_signal_win"] / closed, 4) if closed else None,
        "paper_pnl_usd": corrected_pnl,
        "corrected_pnl_usd": corrected_pnl,
        "old_closed_rows": old_closed,
        "old_wins": old_statuses["pre_signal_win"],
        "old_losses": old_statuses["pre_signal_loss"],
        "old_win_rate": round(old_statuses["pre_signal_win"] / old_closed, 4) if old_closed else None,
        "old_pnl_usd": old_pnl,
        "pnl_overstatement_usd": round(old_pnl - corrected_pnl, 4),
        "old_result_overstated_or_invalid": bool(round(old_pnl - corrected_pnl, 4)),
        "duplicate_token_rows_excluded": duplicate_token_rows,
        "duplicate_token_groups": duplicate_token_groups,
        "sample_stage": sample_stage(closed),
        "rows_to_10": max(10 - closed, 0),
        "rows_to_25": max(25 - closed, 0),
        "rows_to_40": max(40 - closed, 0),
        "sample_milestones": list(SAMPLE_MILESTONES),
        "avg_entry_no_price": round(sum(valid_prices) / len(valid_prices), 6) if valid_prices else None,
        "rows_with_no_token": sum(1 for row in out_rows if row.get("no_token_id")),
        "rows_with_no_depth": sum(1 for row in out_rows if safe_float(row.get("no_pool_size")) is not None),
        "complete_execution_proof_rows": sum(
            1 for row in out_rows if str(row.get("execution_proof_status") or "").startswith("complete_")
        ),
        "incomplete_execution_proof_rows": sum(
            1 for row in out_rows if row.get("execution_proof_status") == "incomplete_current_quote_proof"
        ),
        "by_closeout_status": dict(sorted(statuses.items())),
        "by_old_closeout_status": dict(sorted(old_statuses.items())),
        "by_corrected_counted_status": dict(sorted(corrected_statuses.items())),
        "by_market_label_type": dict(sorted(Counter(str(row.get("market_label_type")) for row in out_rows).items())),
        "by_watch_status": dict(sorted(lanes.items())),
        "top_icaos": [icao for icao, _ in Counter(str(row.get("icao")) for row in out_rows).most_common(10)],
        "next_action": "use corrected market-label/token-dedup scoring only; keep entry/model logic unchanged",
    }


def build_payload(
    *,
    early_watch_json: Path = EARLY_WATCH_JSON,
    truth_json: Path = TRUTH_JSON,
    previous_json: Path = OUTPUT_JSON,
    generated_at_utc: str | None = None,
    market_lookup: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    early_payload = read_json(early_watch_json)
    truth_payload = read_json(truth_json)
    previous_payload = read_json(previous_json)
    out_rows = build_scored_rows(
        early_watch_payload=early_payload,
        truth_payload=truth_payload,
        previous_payload=previous_payload,
        generated_at_utc=generated,
        market_lookup=market_lookup,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_pre_signal_closeout_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "stake_usd": STAKE_USD,
        "summary": summarize(out_rows),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "tg_eligible_by_this_board": False,
            "money_lane_counter_changed": False,
        },
        "source_paths": {
            "early_watch_json": str(early_watch_json),
            "truth_json": str(truth_json),
            "previous_json": str(previous_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Pre-Signal Closeout",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only pre-signal closeout**. Separate from strict/soft/live and raw-watch.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Corrected positions: **{s.get('corrected_positions')}**",
        f"- Corrected closed / pending: **{s.get('closed_rows')}/{s.get('pending_truth_rows')}**",
        f"- Corrected wins / losses: **{s.get('wins')}/{s.get('losses')}**",
        f"- Corrected win rate: **{s.get('win_rate')}**",
        f"- Corrected paper PnL: **{s.get('paper_pnl_usd')}**",
        f"- Old synthetic PnL: **{s.get('old_pnl_usd')}**",
        f"- PnL overstatement: **{s.get('pnl_overstatement_usd')}**",
        f"- Old result overstated/invalid: **{s.get('old_result_overstated_or_invalid')}**",
        f"- Duplicate token rows excluded: **{s.get('duplicate_token_rows_excluded')}**",
        f"- Sample stage: **{s.get('sample_stage')}**",
        f"- Rows to 10/25/40: **{s.get('rows_to_10')}/{s.get('rows_to_25')}/{s.get('rows_to_40')}**",
        f"- Avg entry NO: **{s.get('avg_entry_no_price')}**",
        f"- Token/depth rows: **{s.get('rows_with_no_token')}/{s.get('rows_with_no_depth')}**",
        f"- Execution proof complete/incomplete: **{s.get('complete_execution_proof_rows')}/{s.get('incomplete_execution_proof_rows')}**",
        f"- By status: `{s.get('by_closeout_status')}`",
        f"- By market label type: `{s.get('by_market_label_type')}`",
        "",
        "| Corrected | Old | ICAO | Date | Label | Token | Synthetic bucket | Truth | Old PnL | Corrected PnL | Dedup |",
        "|---|---|---:|---:|---|---|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"| {row.get('corrected_closeout_status')} | {row.get('old_closeout_status')} | `{row.get('icao')}` | "
            f"{row.get('local_date')} | {row.get('market_label')} | `{str(row.get('token_id') or '')[:10]}` | "
            f"{row.get('synthetic_bucket')} | {row.get('truth_bucket')} | {row.get('old_pnl_usd')} | "
            f"{row.get('corrected_pnl_usd_counted')} | {row.get('dedup_rank')}/{row.get('dedup_count')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "pre_signal_case_key",
    "first_seen_at_utc",
    "last_seen_at_utc",
    "closeout_status",
    "old_closeout_status",
    "corrected_closeout_status",
    "icao",
    "city",
    "local_date",
    "market_label",
    "market_question",
    "market_slug",
    "market_label_type",
    "market_label_bucket",
    "market_label_low",
    "market_label_high",
    "strategy",
    "side",
    "synthetic_bucket",
    "strategy_bucket",
    "weather_primary_bucket",
    "bucket_gap_above_primary",
    "entry_no_price",
    "liquidity_snapshot_status",
    "liquidity_snapshot_error",
    "liquidity_snapshot_at_utc",
    "event_url",
    "token_id",
    "yes_token_id",
    "no_token_id",
    "best_yes_ask",
    "best_no_ask",
    "yes_pool_size",
    "no_pool_size",
    "truth_bucket",
    "truth_max_c",
    "truth_source",
    "truth_audit_verdict",
    "truth_detected_at_utc",
    "pre_signal_win",
    "old_pre_signal_win",
    "corrected_pre_signal_win",
    "old_pnl_usd",
    "corrected_pnl_usd",
    "corrected_pnl_usd_counted",
    "paper_pnl_usd",
    "dedup_group",
    "dedup_rank",
    "dedup_count",
    "dedup_excluded_from_corrected_pnl",
    "old_result_validity",
    "paper_permission",
    "timing_label",
    "preflip_signal_status",
    "weather_brain_gate",
    "watch_reason",
    "watch_status",
    "lane",
    "quote_capture_status",
    "quote_capture_blocker_reason",
    "pre_signal_radar_target_key",
    "execution_proof_status",
    "execution_proof_captured_at_utc",
]


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, out_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in out_rows:
            writer.writerow(dict(row))


def run_weather_market_inertia_pre_signal_closeout_board(
    *,
    early_watch_json: Path = EARLY_WATCH_JSON,
    truth_json: Path = TRUTH_JSON,
    previous_json: Path = OUTPUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(early_watch_json=early_watch_json, truth_json=truth_json, previous_json=previous_json)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_pre_signal_closeout_board()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_pre_signal_closeout_board "
        f"rows={s.get('rows')} closed={s.get('closed_rows')} "
        f"wins={s.get('wins')} losses={s.get('losses')} pnl={s.get('paper_pnl_usd')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
