#!/usr/bin/env python3
"""Fast read-only quote radar for weather market-inertia upper-NO targets.

The radar is a small sensor in front of the heavier paper simulator boards. It
polls only known upper-NO targets, records live NO ask/token/depth snapshots,
and never promotes rows, sends alerts, changes live flags, or places orders.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import math
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.quant_intel.liquidity_market_quotes import fetch_live_market_quote  # noqa: E402
from scripts.quant_intel.liquidity_universe import CITY_SLUGS  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
RAW_CLOSEOUT_JSON = ANALYSIS_DIR / "weather_market_inertia_raw_watch_closeout_board.json"
STRATEGY_ALIGNMENT_JSON = ANALYSIS_DIR / "weather_brain_strategy_alignment_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_fast_quote_radar.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_fast_quote_radar.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_fast_quote_radar.csv"
OUTPUT_JSONL = ANALYSIS_DIR / "weather_market_inertia_fast_quote_radar.jsonl"

UPPER_NO_STRATEGIES = {"pre_peak_stall_upper_NO", "post_peak_upper_NO"}
BUCKET_HOLD_VERDICT = "brain_bucket_hold_market_catchup"
BUCKET_HOLD_SUPPORTED_GATES = {"weather_brain_bucket_hold_supported", "weather_brain_runner_supported"}
DEFAULT_MAX_TARGETS = 16
DEFAULT_EXPENSIVE_PROBE_LIMIT = 4
DEFAULT_RAW_WATCH_REPLAY_LIMIT = 4
DEFAULT_BUCKET_HOLD_TARGET_LIMIT = 8
CHEAP_NO_MAX_PRICE = 0.02
SEED_NO_MAX_PRICE = 0.08
MAX_STALE_LOCAL_DATE_DAYS = 1
MAX_FUTURE_LOCAL_DATE_DAYS = 1

QuoteFetcher = Callable[..., Awaitable[Any]]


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


def parse_date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def generated_date(generated_at_utc: str | None) -> date:
    value = generated_at_utc or now_utc()
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return datetime.now(timezone.utc).date()


def local_date_fresh(row: Mapping[str, Any], generated_at_utc: str | None) -> bool:
    row_date = parse_date(row.get("local_date"))
    if row_date is None:
        return False
    delta = (row_date - generated_date(generated_at_utc)).days
    return -MAX_STALE_LOCAL_DATE_DAYS <= delta <= MAX_FUTURE_LOCAL_DATE_DAYS


def entry_no_price(row: Mapping[str, Any]) -> float | None:
    for field in ("preflip_candidate_market_no_price", "entry_no_price", "entry_price_raw"):
        price = safe_float(row.get(field))
        if price is not None:
            return price
    if not row.get("entry_price_defaulted") and row.get("entry_price_source") != "default_entry_price":
        price = safe_float(row.get("entry_price"))
        if price is not None:
            return price
    yes_price = safe_float(row.get("preflip_candidate_market_yes_price"))
    if yes_price is not None:
        return round(max(0.0, 1.0 - yes_price), 6)
    return None


def primary_bucket(row: Mapping[str, Any]) -> int | None:
    return bucket_int(row.get("brain_primary_bucket") or row.get("weather_primary_bucket") or row.get("primary_bucket"))


def target_key(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("icao") or "").strip().upper(),
            str(row.get("local_date") or "").strip(),
            str(row.get("strategy") or "").strip(),
            "NO",
            str(bucket_int(row.get("strategy_bucket")) or ""),
        ]
    )


def target_reject_reason(row: Mapping[str, Any], generated_at_utc: str | None) -> str | None:
    icao = str(row.get("icao") or "").strip().upper()
    strategy = str(row.get("strategy") or "")
    side = str(row.get("side") or "").upper()
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    primary = primary_bucket(row)
    no_price = entry_no_price(row)
    if strategy not in UPPER_NO_STRATEGIES or side != "NO":
        return "not_upper_no_strategy"
    if not icao or icao not in CITY_SLUGS:
        return "unknown_city_slug"
    if not local_date_fresh(row, generated_at_utc):
        return "local_date_not_fresh"
    if strategy_bucket is None:
        return "missing_strategy_bucket"
    if primary is None:
        return "missing_primary_bucket"
    if strategy_bucket <= primary:
        return "strategy_bucket_not_above_primary"
    if no_price is not None and no_price > SEED_NO_MAX_PRICE:
        return "seed_no_price_too_high"
    return None


def seed_target(
    row: Mapping[str, Any],
    generated_at_utc: str | None,
    *,
    target_source: str = "targetable_seed",
    allow_expensive_seed: bool = False,
) -> dict[str, Any] | None:
    reject_reason = target_reject_reason(row, generated_at_utc)
    if reject_reason is not None and not (allow_expensive_seed and reject_reason == "seed_no_price_too_high"):
        return None
    icao = str(row.get("icao") or "").strip().upper()
    strategy = str(row.get("strategy") or "")
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    primary = primary_bucket(row)
    no_price = entry_no_price(row)
    if no_price is None and target_source == "targetable_seed":
        target_source = "missing_seed_probe"
    row_date = parse_date(row.get("local_date"))
    run_date = generated_date(generated_at_utc)
    target_local_date = str(row.get("local_date") or "")
    date_adjustment = "seed_date"
    if row_date is not None and row_date < run_date:
        target_local_date = run_date.isoformat()
        date_adjustment = "rolled_forward_from_stale_seed"
    return {
        "radar_target_key": "|".join([icao, target_local_date, strategy, "NO", str(strategy_bucket)]),
        "icao": icao,
        "city": row.get("city"),
        "city_slug": CITY_SLUGS[icao],
        "local_date": target_local_date,
        "seed_local_date": row.get("local_date"),
        "radar_date_adjustment": date_adjustment,
        "strategy": strategy,
        "side": "NO",
        "strategy_bucket": strategy_bucket,
        "weather_primary_bucket": primary,
        "bucket_gap_above_primary": strategy_bucket - primary,
        "seed_no_price": None if no_price is None else round(no_price, 6),
        "seed_paper_permission": row.get("paper_permission"),
        "seed_timing_label": row.get("paper_timing_label") or row.get("timing_label"),
        "seed_signal_status": row.get("preflip_signal_status"),
        "seed_source": "weather_brain_paper_trade_simulator",
        "radar_target_source": target_source,
        "seed_reject_reason": reject_reason,
        "brain_verdict": row.get("brain_verdict"),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "brain_primary_bucket": bucket_int(row.get("brain_primary_bucket")),
    }


def raw_watch_replay_target(row: Mapping[str, Any], generated_at_utc: str | None) -> dict[str, Any] | None:
    closeout_status = str(row.get("closeout_status") or "")
    no_price = entry_no_price(row)
    if closeout_status == "pending_truth":
        if no_price is None or no_price > CHEAP_NO_MAX_PRICE or not local_date_fresh(row, generated_at_utc):
            return None
        target_source = "raw_watch_pending_recheck"
        date_adjustment = "raw_watch_pending_same_day_recheck"
        target_date = str(row.get("local_date") or generated_date(generated_at_utc).isoformat())
    elif closeout_status == "raw_watch_win":
        target_source = "raw_watch_win_replay"
        date_adjustment = "raw_watch_win_replayed_to_run_date"
        target_date = generated_date(generated_at_utc).isoformat()
    else:
        return None
    if str(row.get("strategy") or "") not in UPPER_NO_STRATEGIES or str(row.get("side") or "NO").upper() != "NO":
        return None
    icao = str(row.get("icao") or "").strip().upper()
    if not icao or icao not in CITY_SLUGS:
        return None
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    primary = primary_bucket(row)
    if strategy_bucket is None or primary is None or strategy_bucket <= primary:
        return None
    return {
        "radar_target_key": "|".join([icao, target_date, str(row.get("strategy") or ""), "NO", str(strategy_bucket)]),
        "icao": icao,
        "city": row.get("city"),
        "city_slug": CITY_SLUGS[icao],
        "local_date": target_date,
        "seed_local_date": row.get("local_date"),
        "radar_date_adjustment": date_adjustment,
        "strategy": row.get("strategy"),
        "side": "NO",
        "strategy_bucket": strategy_bucket,
        "weather_primary_bucket": primary,
        "bucket_gap_above_primary": strategy_bucket - primary,
        "seed_no_price": None if no_price is None else round(no_price, 6),
        "seed_paper_permission": row.get("paper_permission"),
        "seed_timing_label": row.get("paper_timing_label") or row.get("timing_label"),
        "seed_signal_status": row.get("preflip_signal_status"),
        "seed_source": "weather_market_inertia_raw_watch_closeout_board",
        "radar_target_source": target_source,
        "seed_reject_reason": None,
        "raw_watch_closeout_status": row.get("closeout_status"),
        "raw_watch_paper_pnl_usd": safe_float(row.get("paper_pnl_usd")),
        "brain_verdict": row.get("brain_verdict"),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "brain_primary_bucket": bucket_int(row.get("brain_primary_bucket")),
    }


def bucket_hold_target(row: Mapping[str, Any], generated_at_utc: str | None) -> dict[str, Any] | None:
    if str(row.get("brain_verdict") or "") != BUCKET_HOLD_VERDICT:
        return None
    if str(row.get("weather_brain_gate") or "") not in BUCKET_HOLD_SUPPORTED_GATES:
        return None
    if str(row.get("strategy") or "") not in UPPER_NO_STRATEGIES or str(row.get("side") or "").upper() != "NO":
        return None
    if not local_date_fresh(row, generated_at_utc):
        return None
    icao = str(row.get("icao") or "").strip().upper()
    if not icao or icao not in CITY_SLUGS:
        return None
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    primary = bucket_int(row.get("brain_primary_bucket") or row.get("weather_primary_bucket") or row.get("primary_bucket"))
    if strategy_bucket is None or primary is None or strategy_bucket <= primary:
        return None
    no_price = entry_no_price(row)
    return {
        "radar_target_key": "|".join([icao, str(row.get("local_date") or ""), str(row.get("strategy") or ""), "NO", str(strategy_bucket)]),
        "icao": icao,
        "city": row.get("city"),
        "city_slug": CITY_SLUGS[icao],
        "local_date": row.get("local_date"),
        "seed_local_date": row.get("local_date"),
        "radar_date_adjustment": "bucket_hold_same_day",
        "strategy": row.get("strategy"),
        "side": "NO",
        "strategy_bucket": strategy_bucket,
        "weather_primary_bucket": primary,
        "brain_primary_bucket": bucket_int(row.get("brain_primary_bucket")),
        "bucket_gap_above_primary": strategy_bucket - primary,
        "seed_no_price": None if no_price is None else round(no_price, 6),
        "seed_paper_permission": row.get("paper_permission"),
        "seed_timing_label": row.get("paper_timing_label") or row.get("timing_label"),
        "seed_signal_status": row.get("preflip_signal_status") or row.get("signal_status"),
        "seed_source": "weather_brain_strategy_alignment_board",
        "radar_target_source": "bucket_hold_upper_no",
        "seed_reject_reason": None,
        "brain_verdict": row.get("brain_verdict"),
        "weather_brain_gate": row.get("weather_brain_gate"),
    }


def raw_watch_replay_targets(
    raw_watch_payload: Mapping[str, Any],
    generated_at_utc: str | None,
    *,
    replay_limit: int = DEFAULT_RAW_WATCH_REPLAY_LIMIT,
) -> list[dict[str, Any]]:
    candidates: dict[str, dict[str, Any]] = {}
    for row in rows(raw_watch_payload):
        target = raw_watch_replay_target(row, generated_at_utc)
        if target is None:
            continue
        candidates.setdefault(str(target["radar_target_key"]), target)
    ordered = sorted(
        candidates.values(),
        key=lambda item: (
            0 if item.get("radar_target_source") == "raw_watch_pending_recheck" else 1,
            int(item.get("bucket_gap_above_primary") or 999),
            safe_float(item.get("seed_no_price"), 999.0) or 999.0,
            str(item.get("icao")),
        ),
    )
    return ordered[: max(replay_limit, 0)]


def build_targets(
    paper_payload: Mapping[str, Any],
    generated_at_utc: str | None,
    *,
    raw_watch_payload: Mapping[str, Any] | None = None,
    strategy_alignment_payload: Mapping[str, Any] | None = None,
    max_targets: int = DEFAULT_MAX_TARGETS,
    include_expensive_seed_probes: bool = False,
    expensive_probe_limit: int = DEFAULT_EXPENSIVE_PROBE_LIMIT,
    include_raw_watch_replay: bool = False,
    raw_watch_replay_limit: int = DEFAULT_RAW_WATCH_REPLAY_LIMIT,
    include_bucket_hold_targets: bool = False,
    bucket_hold_target_limit: int = DEFAULT_BUCKET_HOLD_TARGET_LIMIT,
) -> list[dict[str, Any]]:
    targets: dict[str, dict[str, Any]] = {}
    if include_bucket_hold_targets and strategy_alignment_payload:
        bucket_targets = [
            target
            for row in rows(strategy_alignment_payload)
            if (target := bucket_hold_target(row, generated_at_utc)) is not None
        ]
        ordered_bucket_targets = sorted(
            bucket_targets,
            key=lambda item: (
                int(item.get("bucket_gap_above_primary") or 999),
                safe_float(item.get("seed_no_price"), 999.0) or 999.0,
                str(item.get("icao")),
            ),
        )
        for target in ordered_bucket_targets[: max(bucket_hold_target_limit, 0)]:
            targets.setdefault(str(target["radar_target_key"]), target)
    if include_raw_watch_replay and raw_watch_payload:
        for target in raw_watch_replay_targets(
            raw_watch_payload,
            generated_at_utc,
            replay_limit=raw_watch_replay_limit,
        ):
            targets.setdefault(str(target["radar_target_key"]), target)
    for row in rows(paper_payload):
        target = seed_target(row, generated_at_utc)
        if target is None:
            continue
        targets.setdefault(str(target["radar_target_key"]), target)
    priced_targets = [
        target for target in targets.values() if safe_float(target.get("seed_no_price")) is not None
    ]
    missing_seed_targets = [
        target for target in targets.values() if safe_float(target.get("seed_no_price")) is None
    ]
    ordered = sorted(
        priced_targets if include_expensive_seed_probes else targets.values(),
        key=lambda item: (
            0 if item.get("radar_target_source") == "raw_watch_pending_recheck" else 1,
            safe_float(item.get("seed_no_price"), 999.0) or 999.0,
            int(item.get("bucket_gap_above_primary") or 999),
            str(item.get("icao")),
        ),
    )
    out = ordered[:max_targets]
    if not include_expensive_seed_probes or len(out) >= max_targets or expensive_probe_limit <= 0:
        return out

    existing_keys = {str(item.get("radar_target_key")) for item in out}
    probe_targets: dict[str, dict[str, Any]] = {}
    for row in rows(paper_payload):
        target = seed_target(
            row,
            generated_at_utc,
            target_source="expensive_seed_probe",
            allow_expensive_seed=True,
        )
        if target is None:
            continue
        key = str(target.get("radar_target_key"))
        if key in existing_keys:
            continue
        probe_targets.setdefault(key, target)
    for target in missing_seed_targets:
        key = str(target.get("radar_target_key"))
        if key in existing_keys:
            continue
        probe_targets.setdefault(key, target)
    ordered_probes = sorted(
        probe_targets.values(),
        key=lambda item: (
            int(item.get("bucket_gap_above_primary") or 999),
            safe_float(item.get("seed_no_price"), 999.0) or 999.0,
            str(item.get("icao")),
        ),
    )
    slots = min(expensive_probe_limit, max_targets - len(out))
    return out + ordered_probes[:slots]


def reject_example(row: Mapping[str, Any], reason: str) -> dict[str, Any]:
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    primary = primary_bucket(row)
    seed_no = entry_no_price(row)
    return {
        "reason": reason,
        "icao": str(row.get("icao") or "").strip().upper(),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "strategy_bucket": strategy_bucket,
        "weather_primary_bucket": primary,
        "bucket_gap_above_primary": strategy_bucket - primary if strategy_bucket is not None and primary is not None else None,
        "seed_no_price": None if seed_no is None else round(seed_no, 6),
        "paper_timing_label": row.get("paper_timing_label") or row.get("timing_label"),
        "preflip_signal_status": row.get("preflip_signal_status"),
        "paper_permission": row.get("paper_permission"),
    }


def target_diagnostics(paper_payload: Mapping[str, Any], generated_at_utc: str | None) -> dict[str, Any]:
    reject_reasons: Counter[str] = Counter()
    reject_examples: dict[str, list[dict[str, Any]]] = {}
    fresh_upper_no_rows = 0
    targetable_rows = 0
    for row in rows(paper_payload):
        strategy = str(row.get("strategy") or "")
        side = str(row.get("side") or "").upper()
        if strategy in UPPER_NO_STRATEGIES and side == "NO" and local_date_fresh(row, generated_at_utc):
            fresh_upper_no_rows += 1
        reason = target_reject_reason(row, generated_at_utc)
        if reason is None:
            targetable_rows += 1
        elif reason != "not_upper_no_strategy":
            reject_reasons[reason] += 1
            examples = reject_examples.setdefault(reason, [])
            if len(examples) < 3:
                examples.append(reject_example(row, reason))
    return {
        "fresh_upper_no_rows": fresh_upper_no_rows,
        "targetable_upper_no_rows": targetable_rows,
        "target_reject_reasons": dict(reject_reasons.most_common(12)),
        "target_reject_examples": {
            reason: reject_examples.get(reason, [])
            for reason, _count in reject_reasons.most_common(6)
        },
    }


def bucket_hold_target_diagnostics(
    strategy_alignment_payload: Mapping[str, Any],
    generated_at_utc: str | None,
) -> dict[str, Any]:
    seen = 0
    targetable = 0
    reject_reasons: Counter[str] = Counter()
    examples: list[dict[str, Any]] = []
    for row in rows(strategy_alignment_payload):
        if str(row.get("brain_verdict") or "") != BUCKET_HOLD_VERDICT:
            continue
        if str(row.get("strategy") or "") not in UPPER_NO_STRATEGIES or str(row.get("side") or "").upper() != "NO":
            continue
        seen += 1
        target = bucket_hold_target(row, generated_at_utc)
        if target is not None:
            targetable += 1
            if len(examples) < 5:
                examples.append(snapshot_example(target))
            continue
        if str(row.get("weather_brain_gate") or "") not in BUCKET_HOLD_SUPPORTED_GATES:
            reject_reasons["unsupported_weather_brain_gate"] += 1
        elif not local_date_fresh(row, generated_at_utc):
            reject_reasons["local_date_not_fresh"] += 1
        elif str(row.get("icao") or "").strip().upper() not in CITY_SLUGS:
            reject_reasons["unknown_city_slug"] += 1
        elif bucket_int(row.get("strategy_bucket")) is None or bucket_int(
            row.get("brain_primary_bucket") or row.get("weather_primary_bucket") or row.get("primary_bucket")
        ) is None:
            reject_reasons["missing_bucket"] += 1
        else:
            reject_reasons["strategy_bucket_not_above_primary"] += 1
    return {
        "bucket_hold_upper_no_rows_seen": seen,
        "bucket_hold_upper_no_targetable_rows": targetable,
        "bucket_hold_upper_no_reject_reasons": dict(reject_reasons.most_common(8)),
        "bucket_hold_upper_no_target_examples": examples,
    }


def quote_field(quote: Any, name: str) -> Any:
    return quote.get(name) if isinstance(quote, Mapping) else getattr(quote, name, None)


def quote_no_price(quote: Any) -> float | None:
    parsed = safe_float(quote_field(quote, "best_no_ask"))
    if parsed is not None and 0.0 < parsed < 1.0:
        return parsed
    return None


def radar_status(no_price: float | None, quote_status: Any, quote_error: Any) -> tuple[str, str]:
    if no_price is None:
        return "quote_missing", str(quote_error or quote_status or "no_price_unavailable")
    if no_price <= CHEAP_NO_MAX_PRICE:
        return "cheap_no_visible", "fresh cheap NO ask visible before closeout scoring"
    return "no_not_cheap_now", f"NO ask {no_price:.4f} above radar cheap threshold {CHEAP_NO_MAX_PRICE:.4f}"


def current_executable_proof(row: Mapping[str, Any]) -> dict[str, Any]:
    """Single-time quote proof for later realistic-fill review."""
    captured_at = row.get("snapshot_at_utc")
    best_no_ask = safe_float(row.get("best_no_ask"))
    no_depth = safe_float(row.get("no_pool_size"))
    no_token = row.get("no_token_id")
    missing: list[str] = []
    if not captured_at:
        missing.append("signal_time")
    if not no_token:
        missing.append("no_token_id")
    if best_no_ask is None:
        missing.append("best_no_ask")
    if no_depth is None:
        missing.append("no_depth")
    if missing:
        status = "incomplete_current_quote_proof"
    elif str(row.get("radar_status")) == "cheap_no_visible":
        status = "complete_cheap_current_quote_proof"
    else:
        status = "complete_current_book_not_cheap"
    return {
        "proof_status": status,
        "missing_fields": missing,
        "signal_time_utc": captured_at,
        "quote_time_utc": captured_at,
        "icao": row.get("icao"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": "NO",
        "strategy_bucket": row.get("strategy_bucket"),
        "weather_primary_bucket": row.get("weather_primary_bucket"),
        "signal_status": row.get("seed_signal_status"),
        "timing_label": row.get("seed_timing_label"),
        "paper_permission": row.get("seed_paper_permission"),
        "best_no_ask": best_no_ask,
        "no_depth_usd": no_depth,
        "no_token_id": no_token,
        "yes_token_id": row.get("yes_token_id"),
        "quote_status": row.get("quote_status"),
        "quote_error": row.get("quote_error"),
        "radar_status": row.get("radar_status"),
        "radar_reason": row.get("radar_reason"),
        "radar_target_key": row.get("radar_target_key"),
        "read_only": True,
    }


def snapshot_example(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "radar_status": row.get("radar_status"),
        "icao": row.get("icao"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "strategy_bucket": row.get("strategy_bucket"),
        "weather_primary_bucket": row.get("weather_primary_bucket"),
        "bucket_gap_above_primary": row.get("bucket_gap_above_primary"),
        "seed_no_price": row.get("seed_no_price"),
        "live_no_price": row.get("entry_no_price"),
        "best_no_ask": row.get("best_no_ask"),
        "no_depth_usd": row.get("no_pool_size"),
        "has_no_token": bool(row.get("no_token_id")),
        "seed_timing_label": row.get("seed_timing_label"),
        "seed_signal_status": row.get("seed_signal_status"),
        "radar_reason": row.get("radar_reason"),
        "radar_target_source": row.get("radar_target_source"),
    }


def repriced_probe_example(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "icao": row.get("icao"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "strategy_bucket": row.get("strategy_bucket"),
        "weather_primary_bucket": row.get("weather_primary_bucket"),
        "bucket_gap_above_primary": row.get("bucket_gap_above_primary"),
        "seed_no_price": row.get("seed_no_price"),
        "live_no_price": row.get("entry_no_price"),
        "no_depth_usd": row.get("no_pool_size"),
        "seed_timing_label": row.get("seed_timing_label"),
        "seed_signal_status": row.get("seed_signal_status"),
        "radar_target_source": row.get("radar_target_source"),
        "radar_reason": row.get("radar_reason"),
    }


async def snapshot_target(target: Mapping[str, Any], *, quote_fetcher: QuoteFetcher) -> dict[str, Any]:
    quote = None
    quote_error = None
    try:
        quote = await quote_fetcher(
            icao=target.get("icao"),
            city_slug=target.get("city_slug"),
            target_local_date=target.get("local_date"),
            target_strike=target.get("strategy_bucket"),
            market_kind="tmax",
        )
    except Exception as exc:  # pragma: no cover - network guard.
        quote_error = f"{type(exc).__name__}: {exc}"
    no_price = quote_no_price(quote) if quote is not None else None
    status, reason = radar_status(no_price, quote_field(quote, "status") if quote is not None else None, quote_error or (quote_field(quote, "error") if quote is not None else None))
    item = {
        **dict(target),
        "snapshot_at_utc": now_utc(),
        "radar_status": status,
        "radar_reason": reason,
        "entry_no_price": None if no_price is None else round(no_price, 6),
        "best_no_ask": safe_float(quote_field(quote, "best_no_ask")) if quote is not None else None,
        "no_price": safe_float(quote_field(quote, "no_price")) if quote is not None else None,
        "no_pool_size": safe_float(quote_field(quote, "no_pool_size")) if quote is not None else None,
        "no_token_id": quote_field(quote, "no_token_id") if quote is not None else None,
        "best_yes_ask": safe_float(quote_field(quote, "best_yes_ask")) if quote is not None else None,
        "yes_price": safe_float(quote_field(quote, "yes_price")) if quote is not None else None,
        "yes_pool_size": safe_float(quote_field(quote, "pool_size")) if quote is not None else None,
        "yes_token_id": quote_field(quote, "yes_token_id") if quote is not None else None,
        "event_url": quote_field(quote, "event_url") if quote is not None else None,
        "quote_status": quote_field(quote, "status") if quote is not None else None,
        "quote_error": quote_error or (quote_field(quote, "error") if quote is not None else None),
        "read_only": True,
    }
    proof = current_executable_proof(item)
    item["current_executable_proof"] = proof
    item["execution_proof_status"] = proof["proof_status"]
    item["execution_proof_missing_fields"] = proof["missing_fields"]
    item["execution_proof_captured_at_utc"] = proof["signal_time_utc"]
    return item


async def build_snapshots(
    targets: Sequence[Mapping[str, Any]],
    *,
    quote_fetcher: QuoteFetcher = fetch_live_market_quote,
) -> list[dict[str, Any]]:
    return [await snapshot_target(target, quote_fetcher=quote_fetcher) for target in targets]


def summarize(
    snapshots: Sequence[Mapping[str, Any]],
    targets: Sequence[Mapping[str, Any]],
    paper_payload: Mapping[str, Any],
    *,
    diagnostics: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    statuses = Counter(str(row.get("radar_status")) for row in snapshots)
    target_sources = Counter(str(row.get("radar_target_source") or "unknown") for row in snapshots)
    repriced_rows = [
        row
        for row in snapshots
        if row.get("radar_status") == "no_not_cheap_now"
        and row.get("no_token_id")
        and safe_float(row.get("no_pool_size")) is not None
    ]
    near_repriced_rows = [
        row for row in repriced_rows if (safe_float(row.get("bucket_gap_above_primary"), 999.0) or 999.0) <= 1
    ]
    top_repriced_rows = sorted(
        near_repriced_rows or repriced_rows,
        key=lambda row: (
            safe_float(row.get("entry_no_price"), 999.0) or 999.0,
            -(safe_float(row.get("no_pool_size"), 0.0) or 0.0),
            str(row.get("icao")),
        ),
    )
    return {
        "targets": len(targets),
        "rows": len(snapshots),
        "cheap_no_visible_rows": statuses["cheap_no_visible"],
        "quote_missing_rows": statuses["quote_missing"],
        "no_not_cheap_now_rows": statuses["no_not_cheap_now"],
        "rows_with_no_token": sum(1 for row in snapshots if row.get("no_token_id")),
        "rows_with_no_depth": sum(1 for row in snapshots if safe_float(row.get("no_pool_size")) is not None),
        "complete_cheap_current_quote_proof_rows": sum(
            1 for row in snapshots if row.get("execution_proof_status") == "complete_cheap_current_quote_proof"
        ),
        "complete_current_book_not_cheap_rows": sum(
            1 for row in snapshots if row.get("execution_proof_status") == "complete_current_book_not_cheap"
        ),
        "incomplete_current_quote_proof_rows": sum(
            1 for row in snapshots if row.get("execution_proof_status") == "incomplete_current_quote_proof"
        ),
        "by_execution_proof_status": dict(
            Counter(str(row.get("execution_proof_status") or "missing") for row in snapshots).most_common(8)
        ),
        "by_radar_status": dict(sorted(statuses.items())),
        "by_target_source": dict(sorted(target_sources.items())),
        "expensive_seed_probe_rows": target_sources["expensive_seed_probe"],
        "missing_seed_probe_rows": target_sources["missing_seed_probe"],
        "raw_watch_win_replay_rows": target_sources["raw_watch_win_replay"],
        "raw_watch_pending_recheck_rows": target_sources["raw_watch_pending_recheck"],
        "bucket_hold_upper_no_rows": target_sources["bucket_hold_upper_no"],
        "repriced_with_book_rows": len(repriced_rows),
        "near_bucket_repriced_with_book_rows": len(near_repriced_rows),
        "repriced_with_book_by_timing": dict(
            Counter(str(row.get("seed_timing_label") or "unknown") for row in repriced_rows).most_common(12)
        ),
        "repriced_with_book_by_signal_status": dict(
            Counter(str(row.get("seed_signal_status") or "unknown") for row in repriced_rows).most_common(12)
        ),
        "near_bucket_repriced_examples": [repriced_probe_example(row) for row in top_repriced_rows[:6]],
        "top_icaos": [icao for icao, _ in Counter(str(row.get("icao")) for row in snapshots).most_common(10)],
        "target_snapshot_examples": [snapshot_example(row) for row in snapshots[:6]],
        "paper_rows_seen": len(rows(paper_payload)),
        **dict(diagnostics or {}),
        "next_action": "feed cheap radar snapshots into raw-watch closeout; keep read-only and separate from live",
    }


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    raw_watch_json: Path = RAW_CLOSEOUT_JSON,
    strategy_alignment_json: Path = STRATEGY_ALIGNMENT_JSON,
    generated_at_utc: str | None = None,
    max_targets: int = DEFAULT_MAX_TARGETS,
    include_expensive_seed_probes: bool = False,
    expensive_probe_limit: int = DEFAULT_EXPENSIVE_PROBE_LIMIT,
    include_raw_watch_replay: bool = False,
    raw_watch_replay_limit: int = DEFAULT_RAW_WATCH_REPLAY_LIMIT,
    include_bucket_hold_targets: bool = False,
    bucket_hold_target_limit: int = DEFAULT_BUCKET_HOLD_TARGET_LIMIT,
    quote_fetcher: QuoteFetcher = fetch_live_market_quote,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    paper_payload = read_json(paper_json)
    raw_watch_payload = read_json(raw_watch_json) if include_raw_watch_replay else {}
    strategy_alignment_payload = read_json(strategy_alignment_json) if include_bucket_hold_targets else {}
    targets = build_targets(
        paper_payload,
        generated,
        raw_watch_payload=raw_watch_payload,
        strategy_alignment_payload=strategy_alignment_payload,
        max_targets=max_targets,
        include_expensive_seed_probes=include_expensive_seed_probes,
        expensive_probe_limit=expensive_probe_limit,
        include_raw_watch_replay=include_raw_watch_replay,
        raw_watch_replay_limit=raw_watch_replay_limit,
        include_bucket_hold_targets=include_bucket_hold_targets,
        bucket_hold_target_limit=bucket_hold_target_limit,
    )
    snapshots = asyncio.run(build_snapshots(targets, quote_fetcher=quote_fetcher)) if targets else []
    diagnostics = target_diagnostics(paper_payload, generated)
    if include_bucket_hold_targets:
        diagnostics.update(bucket_hold_target_diagnostics(strategy_alignment_payload, generated))
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_fast_quote_radar",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "thresholds": {
            "cheap_no_max_price": CHEAP_NO_MAX_PRICE,
            "seed_no_max_price": SEED_NO_MAX_PRICE,
            "max_targets": max_targets,
            "include_expensive_seed_probes": include_expensive_seed_probes,
            "expensive_probe_limit": expensive_probe_limit,
            "include_raw_watch_replay": include_raw_watch_replay,
            "raw_watch_replay_limit": raw_watch_replay_limit,
            "include_bucket_hold_targets": include_bucket_hold_targets,
            "bucket_hold_target_limit": bucket_hold_target_limit,
            "freshness_window_days": {"max_stale": MAX_STALE_LOCAL_DATE_DAYS, "max_future": MAX_FUTURE_LOCAL_DATE_DAYS},
        },
        "summary": summarize(snapshots, targets, paper_payload, diagnostics=diagnostics),
        "rows": snapshots,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_radar": False,
            "tg_eligible_by_this_radar": False,
            "money_lane_counter_changed": False,
            "orders_sent_by_quote_fetch": 0,
            "live_fetch_read_only": True,
        },
        "source_paths": {
            "paper_json": str(paper_json),
            "raw_watch_json": str(raw_watch_json),
            "strategy_alignment_json": str(strategy_alignment_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Fast Quote Radar",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only fast quote sensor**. No live flags, no TG, no risk changes, no orders.",
        "",
        f"- Targets / rows: **{s.get('targets')}/{s.get('rows')}**",
        f"- Cheap NO visible: **{s.get('cheap_no_visible_rows')}**",
        f"- Rows with NO token / depth: **{s.get('rows_with_no_token')}/{s.get('rows_with_no_depth')}**",
        f"- By status: `{s.get('by_radar_status')}`",
        f"- By target source: `{s.get('by_target_source')}`",
        f"- Expensive-seed probe rows: **{s.get('expensive_seed_probe_rows')}**",
        f"- Raw-watch pending recheck rows: **{s.get('raw_watch_pending_recheck_rows')}**",
        f"- Raw-watch win replay rows: **{s.get('raw_watch_win_replay_rows')}**",
        f"- Bucket-hold upper-NO rows: **{s.get('bucket_hold_upper_no_rows')}**",
        f"- Bucket-hold targetable/seen: **{s.get('bucket_hold_upper_no_targetable_rows')}/{s.get('bucket_hold_upper_no_rows_seen')}**",
        f"- Target reject reasons: `{s.get('target_reject_reasons')}`",
        f"- Bucket-hold reject reasons: `{s.get('bucket_hold_upper_no_reject_reasons')}`",
        f"- Target reject examples: `{s.get('target_reject_examples')}`",
        "",
        "| Status | ICAO | Date | Bucket | Primary | Seed NO | Live NO | NO depth | Token |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        token = "yes" if row.get("no_token_id") else ""
        lines.append(
            f"| {row.get('radar_status')} | `{row.get('icao')}` | {row.get('local_date')} | "
            f"{row.get('strategy_bucket')} | {row.get('weather_primary_bucket')} | {row.get('seed_no_price')} | "
            f"{row.get('entry_no_price')} | {row.get('no_pool_size')} | {token} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "radar_target_key",
    "snapshot_at_utc",
    "radar_status",
    "radar_reason",
    "icao",
    "city",
    "city_slug",
    "local_date",
    "seed_local_date",
    "radar_date_adjustment",
    "strategy",
    "side",
    "strategy_bucket",
    "weather_primary_bucket",
    "bucket_gap_above_primary",
    "seed_no_price",
    "entry_no_price",
    "best_no_ask",
    "no_price",
    "no_pool_size",
    "no_token_id",
    "best_yes_ask",
    "yes_price",
    "yes_pool_size",
    "yes_token_id",
    "event_url",
    "quote_status",
    "quote_error",
    "execution_proof_status",
    "execution_proof_captured_at_utc",
    "seed_paper_permission",
    "seed_timing_label",
    "seed_signal_status",
    "radar_target_source",
    "seed_reject_reason",
    "brain_verdict",
    "weather_brain_gate",
    "brain_primary_bucket",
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


def append_jsonl(path: Path, out_rows: Sequence[Mapping[str, Any]]) -> None:
    if not out_rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in out_rows:
            handle.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")


def run_weather_market_inertia_fast_quote_radar(
    *,
    paper_json: Path = PAPER_JSON,
    raw_watch_json: Path = RAW_CLOSEOUT_JSON,
    strategy_alignment_json: Path = STRATEGY_ALIGNMENT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    output_jsonl: Path = OUTPUT_JSONL,
    max_targets: int = DEFAULT_MAX_TARGETS,
    generated_at_utc: str | None = None,
    include_expensive_seed_probes: bool = False,
    expensive_probe_limit: int = DEFAULT_EXPENSIVE_PROBE_LIMIT,
    include_raw_watch_replay: bool = False,
    raw_watch_replay_limit: int = DEFAULT_RAW_WATCH_REPLAY_LIMIT,
    include_bucket_hold_targets: bool = False,
    bucket_hold_target_limit: int = DEFAULT_BUCKET_HOLD_TARGET_LIMIT,
    quote_fetcher: QuoteFetcher = fetch_live_market_quote,
) -> dict[str, Any]:
    payload = build_payload(
        paper_json=paper_json,
        raw_watch_json=raw_watch_json,
        strategy_alignment_json=strategy_alignment_json,
        generated_at_utc=generated_at_utc,
        max_targets=max_targets,
        include_expensive_seed_probes=include_expensive_seed_probes,
        expensive_probe_limit=expensive_probe_limit,
        include_raw_watch_replay=include_raw_watch_replay,
        raw_watch_replay_limit=raw_watch_replay_limit,
        include_bucket_hold_targets=include_bucket_hold_targets,
        bucket_hold_target_limit=bucket_hold_target_limit,
        quote_fetcher=quote_fetcher,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    out_rows = [row for row in payload.get("rows") or [] if isinstance(row, Mapping)]
    write_csv(output_csv, out_rows)
    append_jsonl(output_jsonl, out_rows)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run read-only market-inertia fast quote radar.")
    parser.add_argument("--max-targets", type=int, default=DEFAULT_MAX_TARGETS)
    parser.add_argument("--include-expensive-seed-probes", action="store_true")
    parser.add_argument("--expensive-probe-limit", type=int, default=DEFAULT_EXPENSIVE_PROBE_LIMIT)
    parser.add_argument("--include-raw-watch-replay", action="store_true")
    parser.add_argument("--raw-watch-replay-limit", type=int, default=DEFAULT_RAW_WATCH_REPLAY_LIMIT)
    parser.add_argument("--include-bucket-hold-targets", action="store_true")
    parser.add_argument("--bucket-hold-target-limit", type=int, default=DEFAULT_BUCKET_HOLD_TARGET_LIMIT)
    args = parser.parse_args()
    payload = run_weather_market_inertia_fast_quote_radar(
        max_targets=max(args.max_targets, 1),
        include_expensive_seed_probes=args.include_expensive_seed_probes,
        expensive_probe_limit=max(args.expensive_probe_limit, 0),
        include_raw_watch_replay=args.include_raw_watch_replay,
        raw_watch_replay_limit=max(args.raw_watch_replay_limit, 0),
        include_bucket_hold_targets=args.include_bucket_hold_targets,
        bucket_hold_target_limit=max(args.bucket_hold_target_limit, 0),
    )
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_fast_quote_radar "
        f"rows={s.get('rows')} cheap={s.get('cheap_no_visible_rows')} "
        f"token={s.get('rows_with_no_token')} depth={s.get('rows_with_no_depth')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
