#!/usr/bin/env python3
"""Read-only pre-signal quote radar for market-inertia upper-NO shapes.

This sensor runs before the paper/preflip signal path. It looks for core-vs-
market rows where the market makes an upper bucket NO cheap while the weather
probability surface has not yet promoted a paper signal. It only records quote,
token, and depth evidence; it never promotes rows or changes live/risk/TG.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any, Awaitable, Callable, Mapping, Sequence

from project_paths import BASE_DIR  # noqa: E402
from scripts.quant_intel.liquidity_market_quotes import fetch_live_market_quote  # noqa: E402
from scripts.quant_intel.liquidity_universe import CITY_SLUGS  # noqa: E402
from scripts.weather_market_inertia_fast_quote_radar import (  # noqa: E402
    CHEAP_NO_MAX_PRICE,
    quote_field,
    quote_no_price,
    radar_status,
    safe_float,
    bucket_int,
    now_utc,
    generated_date,
    parse_date,
    read_json,
    rows,
    current_executable_proof,
)


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CORE_VS_MARKET_JSON = ANALYSIS_DIR / "core_vs_market_board.json"
BUCKET_PROBABILITY_JSON = ANALYSIS_DIR / "bucket_probability_core_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_pre_signal_radar.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_pre_signal_radar.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_pre_signal_radar.csv"
OUTPUT_JSONL = ANALYSIS_DIR / "weather_market_inertia_pre_signal_radar.jsonl"

DEFAULT_MAX_TARGETS = 16
PRE_SIGNAL_NO_MAX_PRICE = 0.08
MIN_NO_EDGE = 0.08
MAX_CORE_PROBABILITY = 0.75
MAX_STALE_LOCAL_DATE_DAYS = 1
MAX_FUTURE_LOCAL_DATE_DAYS = 1

QuoteFetcher = Callable[..., Awaitable[Any]]


def local_date_fresh(row: Mapping[str, Any], generated_at_utc: str | None) -> bool:
    row_date = parse_date(row.get("local_date"))
    if row_date is None:
        return False
    delta = (row_date - generated_date(generated_at_utc)).days
    return -MAX_STALE_LOCAL_DATE_DAYS <= delta <= MAX_FUTURE_LOCAL_DATE_DAYS


def build_bucket_index(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    indexed: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "")
        if icao and local_date:
            indexed[(icao, local_date)] = row
    return indexed


def implied_no_price(row: Mapping[str, Any]) -> float | None:
    market_no = safe_float(row.get("market_no_price"))
    if market_no is not None:
        return market_no
    yes = safe_float(row.get("market_yes_price"))
    if yes is None:
        return None
    return round(max(0.0, 1.0 - yes), 6)


def target_reject_reason(
    row: Mapping[str, Any],
    bucket_row: Mapping[str, Any] | None,
    generated_at_utc: str | None,
) -> str | None:
    icao = str(row.get("icao") or "").strip().upper()
    bucket = bucket_int(row.get("bucket"))
    core_probability = safe_float(row.get("core_probability"))
    no_price = implied_no_price(row)
    best_bucket = bucket_int((bucket_row or {}).get("best_bucket"))
    if not icao or icao not in CITY_SLUGS:
        return "unknown_city_slug"
    if not local_date_fresh(row, generated_at_utc):
        return "local_date_not_fresh"
    if bucket is None:
        return "missing_bucket"
    if best_bucket is None:
        return "missing_core_best_bucket"
    if bucket <= best_bucket:
        return "bucket_not_above_core_best"
    if core_probability is None:
        return "missing_core_probability"
    if core_probability > MAX_CORE_PROBABILITY:
        return "core_probability_too_high_for_upper_no"
    if no_price is None:
        return "missing_market_no_price"
    if no_price > PRE_SIGNAL_NO_MAX_PRICE:
        return "market_no_not_cheap_enough_for_pre_signal"
    no_edge = (1.0 - core_probability) - no_price
    if no_edge < MIN_NO_EDGE:
        return "model_no_edge_too_small"
    return None


def pre_signal_target(
    row: Mapping[str, Any],
    bucket_row: Mapping[str, Any],
    generated_at_utc: str | None,
) -> dict[str, Any]:
    icao = str(row.get("icao") or "").strip().upper()
    bucket = bucket_int(row.get("bucket"))
    best_bucket = bucket_int(bucket_row.get("best_bucket"))
    core_probability = safe_float(row.get("core_probability")) or 0.0
    market_yes = safe_float(row.get("market_yes_price"))
    market_no = implied_no_price(row)
    no_edge = None if market_no is None else round((1.0 - core_probability) - market_no, 6)
    local_date = str(row.get("local_date") or "")
    return {
        "radar_target_key": "|".join([icao, local_date, "pre_signal_upper_NO", "NO", str(bucket)]),
        "icao": icao,
        "city": row.get("city") or bucket_row.get("city"),
        "city_slug": CITY_SLUGS[icao],
        "local_date": local_date,
        "seed_local_date": local_date,
        "radar_date_adjustment": "core_vs_market_date",
        "strategy": "pre_signal_upper_NO",
        "side": "NO",
        "strategy_bucket": bucket,
        "weather_primary_bucket": best_bucket,
        "bucket_gap_above_primary": None if best_bucket is None or bucket is None else bucket - best_bucket,
        "seed_no_price": None if market_no is None else round(market_no, 6),
        "seed_yes_price": None if market_yes is None else round(market_yes, 6),
        "core_probability": round(core_probability, 6),
        "model_implied_no_probability": round(1.0 - core_probability, 6),
        "model_no_edge": no_edge,
        "core_market_verdict": row.get("market_verdict"),
        "core_market_target": row.get("target"),
        "probability_method": row.get("probability_method") or bucket_row.get("probability_method"),
        "core_confidence": row.get("core_confidence") or bucket_row.get("core_confidence"),
        "bucket_posture": row.get("core_bucket_posture") or bucket_row.get("bucket_posture"),
        "seed_paper_permission": "not_requested_pre_signal",
        "seed_timing_label": "pre_signal_candidate_forming",
        "seed_signal_status": "candidate_forming",
        "seed_source": "core_vs_market_board",
        "radar_target_source": "core_vs_market_pre_signal",
        "seed_reject_reason": None,
        "read_only": True,
    }


def target_reject_example(row: Mapping[str, Any], reason: str, bucket_row: Mapping[str, Any] | None) -> dict[str, Any]:
    return {
        "reason": reason,
        "icao": str(row.get("icao") or "").strip().upper(),
        "local_date": row.get("local_date"),
        "bucket": bucket_int(row.get("bucket")),
        "core_best_bucket": bucket_int((bucket_row or {}).get("best_bucket")),
        "core_probability": safe_float(row.get("core_probability")),
        "market_yes_price": safe_float(row.get("market_yes_price")),
        "market_no_price": implied_no_price(row),
        "market_verdict": row.get("market_verdict"),
    }


def build_targets(
    core_vs_market_payload: Mapping[str, Any],
    bucket_probability_payload: Mapping[str, Any],
    generated_at_utc: str | None,
    *,
    max_targets: int = DEFAULT_MAX_TARGETS,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    bucket_index = build_bucket_index(bucket_probability_payload)
    targets: list[dict[str, Any]] = []
    reject_reasons: Counter[str] = Counter()
    reject_examples: dict[str, list[dict[str, Any]]] = {}
    seen: set[str] = set()
    for row in rows(core_vs_market_payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "")
        bucket_row = bucket_index.get((icao, local_date))
        reason = target_reject_reason(row, bucket_row, generated_at_utc)
        if reason is not None:
            reject_reasons[reason] += 1
            reject_examples.setdefault(reason, [])
            if len(reject_examples[reason]) < 3:
                reject_examples[reason].append(target_reject_example(row, reason, bucket_row))
            continue
        assert bucket_row is not None
        target = pre_signal_target(row, bucket_row, generated_at_utc)
        key = str(target.get("radar_target_key") or "")
        if key in seen:
            continue
        seen.add(key)
        targets.append(target)
    targets.sort(
        key=lambda target: (
            safe_float(target.get("seed_no_price"), 999.0) or 999.0,
            -(safe_float(target.get("model_no_edge"), 0.0) or 0.0),
            str(target.get("icao")),
        )
    )
    diagnostics = {
        "core_vs_market_rows_seen": len(rows(core_vs_market_payload)),
        "bucket_probability_rows_seen": len(rows(bucket_probability_payload)),
        "pre_signal_target_reject_reasons": dict(reject_reasons.most_common(12)),
        "pre_signal_target_reject_examples": reject_examples,
        "pre_signal_targetable_rows": len(targets),
    }
    return targets[: max(max_targets, 0)], diagnostics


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
    status, reason = radar_status(
        no_price,
        quote_field(quote, "status") if quote is not None else None,
        quote_error or (quote_field(quote, "error") if quote is not None else None),
    )
    item = {
        **dict(target),
        "snapshot_at_utc": now_utc(),
        "pre_signal_status": "cheap_no_before_signal" if status == "cheap_no_visible" else status,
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


def snapshot_example(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "pre_signal_status": row.get("pre_signal_status"),
        "icao": row.get("icao"),
        "local_date": row.get("local_date"),
        "bucket": row.get("strategy_bucket"),
        "core_best_bucket": row.get("weather_primary_bucket"),
        "seed_no_price": row.get("seed_no_price"),
        "live_no_price": row.get("entry_no_price"),
        "no_depth": row.get("no_pool_size"),
        "model_no_edge": row.get("model_no_edge"),
        "has_no_token": bool(row.get("no_token_id")),
    }


def summarize(
    snapshots: Sequence[Mapping[str, Any]],
    targets: Sequence[Mapping[str, Any]],
    diagnostics: Mapping[str, Any],
) -> dict[str, Any]:
    statuses = Counter(str(row.get("radar_status")) for row in snapshots)
    pre_statuses = Counter(str(row.get("pre_signal_status")) for row in snapshots)
    return {
        "targets": len(targets),
        "rows": len(snapshots),
        "candidate_forming_rows": len(targets),
        "cheap_no_before_signal_rows": pre_statuses["cheap_no_before_signal"],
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
        "by_pre_signal_status": dict(sorted(pre_statuses.items())),
        "by_radar_status": dict(sorted(statuses.items())),
        "by_execution_proof_status": dict(
            Counter(str(row.get("execution_proof_status") or "missing") for row in snapshots).most_common(8)
        ),
        "top_icaos": [icao for icao, _ in Counter(str(row.get("icao")) for row in snapshots).most_common(10)],
        "target_snapshot_examples": [snapshot_example(row) for row in snapshots[:8]],
        **dict(diagnostics),
        "next_action": "join pre-signal radar rows into watch/closeout; keep separate from paper/live gates",
    }


def build_payload(
    *,
    core_vs_market_json: Path = CORE_VS_MARKET_JSON,
    bucket_probability_json: Path = BUCKET_PROBABILITY_JSON,
    generated_at_utc: str | None = None,
    max_targets: int = DEFAULT_MAX_TARGETS,
    quote_fetcher: QuoteFetcher = fetch_live_market_quote,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    core_vs_market_payload = read_json(core_vs_market_json)
    bucket_probability_payload = read_json(bucket_probability_json)
    targets, diagnostics = build_targets(
        core_vs_market_payload,
        bucket_probability_payload,
        generated,
        max_targets=max_targets,
    )
    snapshots = asyncio.run(build_snapshots(targets, quote_fetcher=quote_fetcher)) if targets else []
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_pre_signal_radar",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "thresholds": {
            "cheap_no_max_price": CHEAP_NO_MAX_PRICE,
            "pre_signal_no_max_price": PRE_SIGNAL_NO_MAX_PRICE,
            "min_no_edge": MIN_NO_EDGE,
            "max_core_probability": MAX_CORE_PROBABILITY,
            "max_targets": max_targets,
            "freshness_window_days": {"max_stale": MAX_STALE_LOCAL_DATE_DAYS, "max_future": MAX_FUTURE_LOCAL_DATE_DAYS},
        },
        "summary": summarize(snapshots, targets, diagnostics),
        "rows": snapshots,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_radar": False,
            "tg_eligible_by_this_radar": False,
            "paper_permission_changed_by_this_radar": False,
            "orders_sent_by_quote_fetch": 0,
            "live_fetch_read_only": True,
        },
        "source_paths": {
            "core_vs_market_json": str(core_vs_market_json),
            "bucket_probability_json": str(bucket_probability_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Pre-Signal Radar",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only pre-signal quote sensor**. No live flags, no TG, no risk changes, no orders.",
        "",
        f"- Targets / rows: **{s.get('targets')}/{s.get('rows')}**",
        f"- Cheap NO before signal: **{s.get('cheap_no_before_signal_rows')}**",
        f"- Quote missing / not cheap: **{s.get('quote_missing_rows')}/{s.get('no_not_cheap_now_rows')}**",
        f"- Rows with NO token / depth: **{s.get('rows_with_no_token')}/{s.get('rows_with_no_depth')}**",
        f"- By pre-signal status: `{s.get('by_pre_signal_status')}`",
        f"- By execution proof: `{s.get('by_execution_proof_status')}`",
        f"- Target reject reasons: `{s.get('pre_signal_target_reject_reasons')}`",
        f"- Target snapshots: `{s.get('target_snapshot_examples')}`",
        "",
        "| Status | ICAO | Date | Bucket | Core best | Core P | Seed NO | Live NO | NO depth | Token |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        token = "yes" if row.get("no_token_id") else ""
        lines.append(
            f"| {row.get('pre_signal_status')} | `{row.get('icao')}` | {row.get('local_date')} | "
            f"{row.get('strategy_bucket')} | {row.get('weather_primary_bucket')} | "
            f"{row.get('core_probability')} | {row.get('seed_no_price')} | {row.get('entry_no_price')} | "
            f"{row.get('no_pool_size')} | {token} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "radar_target_key",
    "snapshot_at_utc",
    "pre_signal_status",
    "radar_status",
    "radar_reason",
    "icao",
    "city",
    "city_slug",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "weather_primary_bucket",
    "bucket_gap_above_primary",
    "core_probability",
    "model_implied_no_probability",
    "model_no_edge",
    "seed_no_price",
    "seed_yes_price",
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
    "core_market_verdict",
    "core_market_target",
    "probability_method",
    "core_confidence",
    "bucket_posture",
    "seed_paper_permission",
    "seed_timing_label",
    "seed_signal_status",
    "radar_target_source",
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


def run_weather_market_inertia_pre_signal_radar(
    *,
    core_vs_market_json: Path = CORE_VS_MARKET_JSON,
    bucket_probability_json: Path = BUCKET_PROBABILITY_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    output_jsonl: Path = OUTPUT_JSONL,
    max_targets: int = DEFAULT_MAX_TARGETS,
    generated_at_utc: str | None = None,
    quote_fetcher: QuoteFetcher = fetch_live_market_quote,
) -> dict[str, Any]:
    payload = build_payload(
        core_vs_market_json=core_vs_market_json,
        bucket_probability_json=bucket_probability_json,
        generated_at_utc=generated_at_utc,
        max_targets=max_targets,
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
    parser = argparse.ArgumentParser(description="Run read-only market-inertia pre-signal radar.")
    parser.add_argument("--max-targets", type=int, default=DEFAULT_MAX_TARGETS)
    args = parser.parse_args()
    payload = run_weather_market_inertia_pre_signal_radar(max_targets=max(args.max_targets, 1))
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_pre_signal_radar "
        f"rows={s.get('rows')} cheap_before_signal={s.get('cheap_no_before_signal_rows')} "
        f"token={s.get('rows_with_no_token')} depth={s.get('rows_with_no_depth')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
