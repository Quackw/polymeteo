#!/usr/bin/env python3
"""Raw quote-capture board for fresh weather market-inertia upper-NO rows.

This board sits before the stricter early-watch filter. It is intentionally
diagnostic-only: it makes fresh cheap upper-NO quote shapes visible even when
the paper simulator blocks them as after-fact/cancelled/late.
"""

from __future__ import annotations

import csv
import asyncio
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

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_quote_capture_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_quote_capture_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_quote_capture_board.csv"

UPPER_NO_STRATEGIES = {"pre_peak_stall_upper_NO", "post_peak_upper_NO"}
CHEAP_NO_MAX_PRICE = 0.02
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
    no_price = safe_float(row.get("preflip_candidate_market_no_price"))
    if no_price is not None:
        return no_price
    price = safe_float(row.get("entry_price_raw") or row.get("entry_price"))
    if price is not None:
        return price
    yes_price = safe_float(row.get("preflip_candidate_market_yes_price"))
    if yes_price is not None:
        return round(max(0.0, 1.0 - yes_price), 6)
    return None


def primary_bucket(row: Mapping[str, Any]) -> int | None:
    return bucket_int(row.get("brain_primary_bucket") or row.get("weather_primary_bucket") or row.get("primary_bucket"))


def capture_blocker(row: Mapping[str, Any]) -> tuple[str, str, str]:
    permission = str(row.get("paper_permission") or "")
    timing = str(row.get("paper_timing_label") or "")
    signal = str(row.get("preflip_signal_status") or "")
    diagnostic_class = str(row.get("diagnostic_blocker_class") or "")
    diagnostic_reason = str(row.get("diagnostic_blocker_reason_group") or "")
    if permission == "paper_blocked_after_fact_market_moved" or diagnostic_reason == "after_fact_market_already_moved":
        return "blocked_after_fact", "after_fact_market_moved", "quote shape exists but current simulator treats market move as too late"
    if timing == "late_hold":
        return "blocked_late_hold", f"late_hold:{signal or 'unknown'}", "run/capture before late_hold for this city/date"
    if signal in {"cancelled", "not_active", "weakened"}:
        return "blocked_signal_state", f"signal_{signal}", "quote is visible but preflip signal is not active"
    if diagnostic_class in {"bucket_alignment", "core_market", "brain"}:
        return f"blocked_{diagnostic_class}", diagnostic_reason or diagnostic_class, "repair upstream alignment/core/brain blocker before clean watch"
    return "raw_quote_visible", "clean_raw_quote", "eligible for stricter early-watch review if other gates pass"


def current_executable_proof(row: Mapping[str, Any]) -> dict[str, Any]:
    captured_at = row.get("liquidity_snapshot_at_utc")
    best_no_ask = safe_float(row.get("best_no_ask"))
    no_depth = safe_float(row.get("no_pool_size"))
    missing: list[str] = []
    if not captured_at:
        missing.append("signal_time")
    if not row.get("no_token_id"):
        missing.append("no_token_id")
    if best_no_ask is None:
        missing.append("best_no_ask")
    if no_depth is None:
        missing.append("no_depth")
    status = "complete_current_quote_proof" if not missing else "incomplete_current_quote_proof"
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
        "signal_status": row.get("preflip_signal_status"),
        "timing_label": row.get("paper_timing_label"),
        "paper_permission": row.get("paper_permission"),
        "best_no_ask": best_no_ask,
        "no_depth_usd": no_depth,
        "no_token_id": row.get("no_token_id"),
        "yes_token_id": row.get("yes_token_id"),
        "quote_status": row.get("liquidity_snapshot_status"),
        "quote_error": row.get("liquidity_snapshot_error"),
        "read_only": True,
    }


def quote_capture_row(row: Mapping[str, Any], generated_at_utc: str | None) -> dict[str, Any] | None:
    strategy = str(row.get("strategy") or "")
    side = str(row.get("side") or "").upper()
    strategy_bucket = bucket_int(row.get("strategy_bucket"))
    primary = primary_bucket(row)
    no_price = entry_no_price(row)
    if strategy not in UPPER_NO_STRATEGIES or side != "NO":
        return None
    if not local_date_fresh(row, generated_at_utc):
        return None
    if strategy_bucket is None or primary is None or strategy_bucket <= primary:
        return None
    if no_price is None or no_price > CHEAP_NO_MAX_PRICE:
        return None
    capture_status, blocker_reason, next_action = capture_blocker(row)
    item = {
        "capture_status": capture_status,
        "capture_blocker_reason": blocker_reason,
        "next_action": next_action,
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": strategy,
        "side": side,
        "strategy_bucket": strategy_bucket,
        "weather_primary_bucket": primary,
        "bucket_gap_above_primary": strategy_bucket - primary,
        "entry_no_price": round(no_price, 6),
        "preflip_candidate_market_yes_price": safe_float(row.get("preflip_candidate_market_yes_price")),
        "preflip_candidate_market_no_price": safe_float(row.get("preflip_candidate_market_no_price")),
        "liquidity_snapshot_status": "not_requested",
        "liquidity_snapshot_error": None,
        "liquidity_snapshot_at_utc": None,
        "event_url": row.get("event_url") or row.get("polymarket_url"),
        "yes_token_id": row.get("yes_token_id"),
        "no_token_id": row.get("no_token_id"),
        "best_yes_ask": safe_float(row.get("best_yes_ask")),
        "best_no_ask": safe_float(row.get("best_no_ask")),
        "yes_pool_size": safe_float(row.get("pool_size")),
        "no_pool_size": safe_float(row.get("no_pool_size")),
        "paper_permission": row.get("paper_permission"),
        "paper_outcome": row.get("paper_outcome"),
        "paper_timing_label": row.get("paper_timing_label"),
        "preflip_signal_status": row.get("preflip_signal_status"),
        "preflip_bucket_link_status": row.get("preflip_bucket_link_status"),
        "price_context_candidate_bucket_source": row.get("price_context_candidate_bucket_source"),
        "diagnostic_blocker_class": row.get("diagnostic_blocker_class"),
        "diagnostic_blocker_reason_group": row.get("diagnostic_blocker_reason_group"),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "brain_verdict": row.get("brain_verdict"),
        "read_only": True,
    }
    proof = current_executable_proof(item)
    item["current_executable_proof"] = proof
    item["execution_proof_status"] = proof["proof_status"]
    item["execution_proof_missing_fields"] = proof["missing_fields"]
    item["execution_proof_captured_at_utc"] = proof["signal_time_utc"]
    return item


async def enrich_rows_with_liquidity(
    out_rows: Sequence[Mapping[str, Any]],
    *,
    quote_fetcher: QuoteFetcher = fetch_live_market_quote,
) -> list[dict[str, Any]]:
    enriched: list[dict[str, Any]] = []
    for row in out_rows:
        item = dict(row)
        icao = str(item.get("icao") or "").upper()
        city_slug = CITY_SLUGS.get(icao)
        if not city_slug:
            item["liquidity_snapshot_status"] = "blocked_unknown_city_slug"
            item["liquidity_snapshot_error"] = "unknown_city_slug"
            enriched.append(item)
            continue
        try:
            quote = await quote_fetcher(
                icao=icao,
                city_slug=city_slug,
                target_local_date=item.get("local_date"),
                target_strike=item.get("strategy_bucket"),
                market_kind="tmax",
            )
        except Exception as exc:  # pragma: no cover - network guard.
            item["liquidity_snapshot_status"] = "fetch_error"
            item["liquidity_snapshot_error"] = f"{type(exc).__name__}: {exc}"
            enriched.append(item)
            continue
        item.update(
            {
                "liquidity_snapshot_status": getattr(quote, "status", None) or "unavailable",
                "liquidity_snapshot_error": getattr(quote, "error", None),
                "liquidity_snapshot_at_utc": getattr(quote, "updated_at_utc", None),
                "event_url": getattr(quote, "event_url", None) or item.get("event_url"),
                "yes_token_id": getattr(quote, "yes_token_id", None),
                "no_token_id": getattr(quote, "no_token_id", None),
                "best_yes_ask": safe_float(getattr(quote, "best_yes_ask", None) or getattr(quote, "yes_price", None)),
                "best_no_ask": safe_float(getattr(quote, "best_no_ask", None) or getattr(quote, "no_price", None)),
                "yes_pool_size": safe_float(getattr(quote, "pool_size", None) or getattr(quote, "liquidity", None)),
                "no_pool_size": safe_float(getattr(quote, "no_pool_size", None)),
            }
        )
        proof = current_executable_proof(item)
        item["current_executable_proof"] = proof
        item["execution_proof_status"] = proof["proof_status"]
        item["execution_proof_missing_fields"] = proof["missing_fields"]
        item["execution_proof_captured_at_utc"] = proof["signal_time_utc"]
        enriched.append(item)
    return enriched


def build_rows(
    paper_payload: Mapping[str, Any],
    generated_at_utc: str | None,
    *,
    enrich_liquidity: bool = False,
    quote_fetcher: QuoteFetcher = fetch_live_market_quote,
) -> list[dict[str, Any]]:
    out = [capture for row in rows(paper_payload) if (capture := quote_capture_row(row, generated_at_utc))]
    if enrich_liquidity and out:
        out = asyncio.run(enrich_rows_with_liquidity(out, quote_fetcher=quote_fetcher))
    order = {"raw_quote_visible": 0, "blocked_signal_state": 1, "blocked_late_hold": 2, "blocked_after_fact": 3}
    out.sort(key=lambda row: (order.get(str(row.get("capture_status")), 9), str(row.get("icao")), str(row.get("local_date"))))
    return out


def summarize(out_rows: Sequence[Mapping[str, Any]], paper_payload: Mapping[str, Any]) -> dict[str, Any]:
    statuses = Counter(str(row.get("capture_status")) for row in out_rows)
    reasons = Counter(str(row.get("capture_blocker_reason")) for row in out_rows)
    liquidity_statuses = Counter(str(row.get("liquidity_snapshot_status")) for row in out_rows)
    rows_with_no_depth = sum(1 for row in out_rows if safe_float(row.get("no_pool_size")) is not None)
    return {
        "rows": len(out_rows),
        "raw_quote_visible_rows": statuses["raw_quote_visible"],
        "blocked_after_fact_rows": statuses["blocked_after_fact"],
        "blocked_late_hold_rows": statuses["blocked_late_hold"],
        "blocked_signal_state_rows": statuses["blocked_signal_state"],
        "by_capture_status": dict(sorted(statuses.items())),
        "by_blocker_reason": dict(reasons.most_common(12)),
        "by_liquidity_snapshot_status": dict(sorted(liquidity_statuses.items())),
        "liquidity_snapshot_rows": sum(1 for row in out_rows if str(row.get("liquidity_snapshot_status")) != "not_requested"),
        "rows_with_no_token": sum(1 for row in out_rows if row.get("no_token_id")),
        "rows_with_no_depth": rows_with_no_depth,
        "complete_current_execution_proof_rows": sum(
            1 for row in out_rows if row.get("execution_proof_status") == "complete_current_quote_proof"
        ),
        "incomplete_current_execution_proof_rows": sum(
            1 for row in out_rows if row.get("execution_proof_status") == "incomplete_current_quote_proof"
        ),
        "by_execution_proof_status": dict(
            Counter(str(row.get("execution_proof_status") or "missing") for row in out_rows).most_common(8)
        ),
        "top_icaos": [icao for icao, _ in Counter(str(row.get("icao")) for row in out_rows).most_common(10)],
        "paper_rows_seen": len(rows(paper_payload)),
        "next_action": "use raw quote rows and read-only liquidity snapshots to repair capture timing; do not promote permissions from this board",
    }


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    generated_at_utc: str | None = None,
    enrich_liquidity: bool = False,
    quote_fetcher: QuoteFetcher = fetch_live_market_quote,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    paper_payload = read_json(paper_json)
    out_rows = build_rows(
        paper_payload,
        generated,
        enrich_liquidity=enrich_liquidity,
        quote_fetcher=quote_fetcher,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_quote_capture_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "thresholds": {
            "cheap_no_max_price": CHEAP_NO_MAX_PRICE,
            "freshness_window_days": {"max_stale": MAX_STALE_LOCAL_DATE_DAYS, "max_future": MAX_FUTURE_LOCAL_DATE_DAYS},
            "liquidity_snapshot_enabled": enrich_liquidity,
        },
        "summary": summarize(out_rows, paper_payload),
        "rows": out_rows,
        "policy": {
            "diagnostic_only": True,
            "promotion_allowed_by_this_board": False,
            "tg_eligible_by_this_board": False,
            "money_lane_counter_changed": False,
            "orders_sent_by_liquidity_snapshot": 0,
            "live_fetch_read_only": bool(enrich_liquidity),
        },
        "source_paths": {"paper_json": str(paper_json)},
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Market Inertia Quote Capture Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only raw quote capture**. No promotion, no Telegram/live eligibility.",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Raw quote visible: **{s.get('raw_quote_visible_rows')}**",
        f"- Blocked after-fact / late / signal: **{s.get('blocked_after_fact_rows')}/{s.get('blocked_late_hold_rows')}/{s.get('blocked_signal_state_rows')}**",
        f"- By status: `{s.get('by_capture_status')}`",
        f"- Top reasons: `{s.get('by_blocker_reason')}`",
        f"- Liquidity snapshots / rows with NO depth: **{s.get('liquidity_snapshot_rows')}/{s.get('rows_with_no_depth')}**",
        f"- Complete current execution proof rows: **{s.get('complete_current_execution_proof_rows')}**",
        f"- By execution proof: `{s.get('by_execution_proof_status')}`",
        f"- Next action: **{s.get('next_action')}**",
        "",
        "| Status | Reason | ICAO | Date | Bucket | Primary | NO | Best NO | NO depth | Timing | Signal | Permission |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            f"| {row.get('capture_status')} | {row.get('capture_blocker_reason')} | `{row.get('icao')}` | "
            f"{row.get('local_date')} | {row.get('strategy_bucket')} | {row.get('weather_primary_bucket')} | "
            f"{row.get('entry_no_price')} | {row.get('best_no_ask')} | {row.get('no_pool_size')} | "
            f"{row.get('paper_timing_label')} | {row.get('preflip_signal_status')} | {row.get('paper_permission')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = [
    "capture_status",
    "capture_blocker_reason",
    "next_action",
    "icao",
    "city",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "weather_primary_bucket",
    "bucket_gap_above_primary",
    "entry_no_price",
    "preflip_candidate_market_yes_price",
    "preflip_candidate_market_no_price",
    "liquidity_snapshot_status",
    "liquidity_snapshot_error",
    "liquidity_snapshot_at_utc",
    "event_url",
    "yes_token_id",
    "no_token_id",
    "best_yes_ask",
    "best_no_ask",
    "yes_pool_size",
    "no_pool_size",
    "paper_permission",
    "paper_outcome",
    "paper_timing_label",
    "preflip_signal_status",
    "preflip_bucket_link_status",
    "price_context_candidate_bucket_source",
    "diagnostic_blocker_class",
    "diagnostic_blocker_reason_group",
    "weather_brain_gate",
    "brain_verdict",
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


def run_weather_market_inertia_quote_capture_board(
    *,
    paper_json: Path = PAPER_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
    enrich_liquidity: bool = False,
) -> dict[str, Any]:
    payload = build_payload(paper_json=paper_json, enrich_liquidity=enrich_liquidity)
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("rows") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_quote_capture_board()
    s = payload.get("summary") or {}
    print(
        "weather_market_inertia_quote_capture_board "
        f"rows={s.get('rows')} "
        f"raw={s.get('raw_quote_visible_rows')} "
        f"after_fact={s.get('blocked_after_fact_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
