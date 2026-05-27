#!/usr/bin/env python3
"""Build controlled NO probe candidates across the full tracked city surface."""

from __future__ import annotations

import asyncio
import csv
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.time_oracle import TimeOracle  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402
from scripts.quant_intel.liquidity_profiler import CITY_SLUGS, fetch_live_market_quote  # noqa: E402


PREVIEW_GATE_CSV = BASE_DIR / "reports" / "analysis" / "preview_gate_log.csv"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "all_city_no_probe_scanner.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "all_city_no_probe_scanner.md"

DEFAULT_MIN_EDGE_PP = 40.0
DEFAULT_MIN_NO_PRICE = 0.01
DEFAULT_MAX_NO_PRICE = 0.22
DEFAULT_MAX_ROWS = 12

QuoteFetcher = Callable[..., Awaitable[Any]]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def safe_float(value: Any) -> Optional[float]:
    try:
        if value is None or value == "":
            return None
        parsed = float(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed == parsed else None


def edge_to_pp(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return parsed * 100.0 if abs(parsed) <= 1.0 else parsed


def parse_contract_bucket(label: Any) -> Optional[float]:
    text = str(label or "").strip()
    if not text:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    return float(match.group(0))


def current_market_local_date(icao: str, *, current: Optional[datetime] = None) -> Optional[str]:
    current = current or datetime.now(timezone.utc)
    try:
        return TimeOracle.get_local_time(icao, now_utc=current).date().isoformat()
    except Exception:
        return None


def quote_no_price(quote: Any) -> Optional[float]:
    for attr in ("best_no_ask", "no_price"):
        value = quote.get(attr) if isinstance(quote, Mapping) else getattr(quote, attr, None)
        parsed = safe_float(value)
        if parsed is not None and 0.0 < parsed < 1.0:
            return parsed
    return None


def quote_field(quote: Any, name: str) -> Any:
    return quote.get(name) if isinstance(quote, Mapping) else getattr(quote, name, None)


def timing_status_for_no_price(no_price: Optional[float], *, min_no_price: float, max_no_price: float) -> tuple[str, str]:
    if no_price is None:
        return "quote_missing", "quote_missing"
    if no_price < min_no_price:
        return "missed_repricing_too_late", "NO is already below tradable floor; keep only as learning/missed-opportunity row"
    if no_price > max_no_price:
        return "too_expensive_now", "NO is still too expensive for controlled live corridor"
    return "tradable_now", "NO price is inside controlled corridor"


async def build_candidates(
    *,
    preview_rows: Sequence[Mapping[str, Any]],
    min_edge_pp: float = DEFAULT_MIN_EDGE_PP,
    min_no_price: float = DEFAULT_MIN_NO_PRICE,
    max_no_price: float = DEFAULT_MAX_NO_PRICE,
    max_rows: int = DEFAULT_MAX_ROWS,
    quote_fetcher: QuoteFetcher = fetch_live_market_quote,
) -> List[Dict[str, Any]]:
    candidates: List[Dict[str, Any]] = []
    seen: set[tuple[str, str, float]] = set()
    current = datetime.now(timezone.utc)

    ranked = sorted(
        preview_rows,
        key=lambda row: abs(edge_to_pp(row.get("edge_pct")) or 0.0),
        reverse=True,
    )
    for row in ranked:
        icao = str(row.get("icao") or "").upper()
        if not icao or icao not in CITY_SLUGS:
            continue
        edge_pp = edge_to_pp(row.get("edge_pct"))
        if edge_pp is None or edge_pp > -min_edge_pp:
            continue
        bucket = parse_contract_bucket(row.get("contract_label"))
        if bucket is None:
            continue
        local_date = current_market_local_date(icao, current=current)
        if not local_date:
            continue
        key = (icao, local_date, bucket)
        if key in seen:
            continue
        seen.add(key)

        quote_error = None
        quote = None
        try:
            quote = await quote_fetcher(
                icao=icao,
                city_slug=CITY_SLUGS[icao],
                target_local_date=local_date,
                target_strike=bucket,
                market_kind="tmax",
            )
        except Exception as exc:  # pragma: no cover - network guard.
            quote_error = f"{type(exc).__name__}: {exc}"
        if quote is None:
            candidates.append(
                {
                    "icao": icao,
                    "city": row.get("city") or icao,
                    "local_date": local_date,
                    "bucket_c": bucket,
                    "side": "NO",
                    "operator_action": "NO all-city probe",
                    "priority_score": round(abs(edge_pp), 3),
                    "edge_pct": round(edge_pp, 3),
                    "price": None,
                    "no_price": None,
                    "strategy_code": "NO_ALL_CITY_PROBE",
                    "reason": f"all-city controlled NO probe blocked: preview edge {edge_pp:.1f}pp but quote unavailable",
                    "scanner_live_eligible": False,
                    "scanner_block_reason": quote_error or "quote_unavailable",
                    "quote_status": None,
                    "quote_error": quote_error or "quote_unavailable",
                }
            )
            if len(candidates) >= max_rows:
                break
            continue
        no_price = quote_no_price(quote)
        if no_price is None:
            candidates.append(
                {
                    "icao": icao,
                    "city": row.get("city") or icao,
                    "local_date": local_date,
                    "bucket_c": bucket,
                    "side": "NO",
                    "operator_action": "NO all-city probe",
                    "priority_score": round(abs(edge_pp), 3),
                    "edge_pct": round(edge_pp, 3),
                    "price": None,
                    "no_price": None,
                    "strategy_code": "NO_ALL_CITY_PROBE",
                    "polymarket_url": quote_field(quote, "event_url"),
                    "yes_token_id": quote_field(quote, "yes_token_id"),
                    "no_token_id": quote_field(quote, "no_token_id"),
                    "reason": f"all-city controlled NO probe blocked: preview edge {edge_pp:.1f}pp but NO ask unavailable",
                    "scanner_live_eligible": False,
                    "scanner_block_reason": "no_price_unavailable",
                    "quote_status": quote_field(quote, "status"),
                    "quote_error": quote_error or quote_field(quote, "error"),
                }
            )
            if len(candidates) >= max_rows:
                break
            continue

        live_ok = min_no_price <= no_price <= max_no_price
        opportunity_timing, opportunity_timing_reason = timing_status_for_no_price(
            no_price,
            min_no_price=min_no_price,
            max_no_price=max_no_price,
        )
        if no_price < min_no_price:
            scanner_block_reason = f"no_price_below_tick:{no_price:.3f}<{min_no_price:.3f}"
        elif no_price > max_no_price:
            scanner_block_reason = f"no_price_above_cap:{no_price:.3f}>{max_no_price:.3f}"
        else:
            scanner_block_reason = ""
        candidate = {
            "icao": icao,
            "city": row.get("city") or icao,
            "local_date": local_date,
            "bucket_c": bucket,
            "side": "NO",
            "operator_action": "NO all-city probe",
            "confidence": "medium",
            "priority": "medium",
            "priority_score": round(abs(edge_pp), 3),
            "rule_match": "dry_run_micro_probe",
            "rule_beneficial_rate": None,
            "memory_mode": None,
            "memory_confidence": None,
            "memory_saved": None,
            "memory_wrong": None,
            "memory_saved_rate": None,
            "window_type": None,
            "regime": None,
            "yes_probability": round(max(0.0, min(1.0, 1.0 - no_price)), 6),
            "no_price": round(no_price, 6),
            "price": round(no_price, 6),
            "edge_pct": round(edge_pp, 3),
            "opportunity_timing": opportunity_timing,
            "opportunity_timing_reason": opportunity_timing_reason,
            "learning_bucket": "missed_repricing" if opportunity_timing == "missed_repricing_too_late" else "live_review",
            "city_status": "all_city_no_probe",
            "trust_level": "medium",
            "strategy": "NO all-city controlled probe",
            "strategy_code": "NO_ALL_CITY_PROBE",
            "reason": (
                f"all-city controlled NO probe: preview edge {edge_pp:.1f}pp, "
                f"fresh NO ask {no_price:.3f}, contract {row.get('contract_label')}"
            ),
            "polymarket_url": quote_field(quote, "event_url"),
            "yes_token_id": quote_field(quote, "yes_token_id"),
            "no_token_id": quote_field(quote, "no_token_id"),
            "scanner_live_eligible": live_ok,
            "scanner_block_reason": scanner_block_reason,
            "quote_status": quote_field(quote, "status"),
            "quote_error": quote_error or quote_field(quote, "error"),
        }
        candidates.append(candidate)
        if len(candidates) >= max_rows:
            break
    return candidates


def render_markdown(payload: Mapping[str, Any]) -> str:
    lines = [
        "# All-City NO Probe Scanner",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        f"- Rows: **{payload.get('summary', {}).get('rows')}**",
        f"- Live eligible: **{payload.get('summary', {}).get('live_eligible')}**",
        f"- Tradable now: **{payload.get('summary', {}).get('tradable_now')}**",
        f"- Missed repricing / too late: **{payload.get('summary', {}).get('missed_repricing_too_late')}**",
        "",
        "| City | Bucket | NO | Edge | Timing | Eligible | Reason |",
        "|---|---:|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} | "
            f"{row.get('no_price')} | {row.get('edge_pct')} | "
            f"{row.get('opportunity_timing') or 'unknown'} | "
            f"{row.get('scanner_live_eligible')} | {row.get('scanner_block_reason') or row.get('reason')} |"
        )
    return "\n".join(lines) + "\n"


def build_payload(
    *,
    preview_csv: Path = PREVIEW_GATE_CSV,
    min_edge_pp: float = DEFAULT_MIN_EDGE_PP,
    min_no_price: float = DEFAULT_MIN_NO_PRICE,
    max_no_price: float = DEFAULT_MAX_NO_PRICE,
    max_rows: int = DEFAULT_MAX_ROWS,
) -> Dict[str, Any]:
    rows = asyncio.run(
        build_candidates(
            preview_rows=read_csv_rows(preview_csv),
            min_edge_pp=min_edge_pp,
            min_no_price=min_no_price,
            max_no_price=max_no_price,
            max_rows=max_rows,
        )
    )
    return {
        "generated_at_utc": now_utc(),
        "mode": "all_city_no_probe_scanner",
        "schema_version": 1,
        "config": {
            "min_edge_pp": min_edge_pp,
            "min_no_price": min_no_price,
            "max_no_price": max_no_price,
            "max_rows": max_rows,
        },
        "summary": {
            "rows": len(rows),
            "live_eligible": sum(1 for row in rows if row.get("scanner_live_eligible")),
            "blocked_by_price": sum(1 for row in rows if row.get("scanner_block_reason")),
            "tradable_now": sum(1 for row in rows if row.get("opportunity_timing") == "tradable_now"),
            "missed_repricing_too_late": sum(
                1 for row in rows if row.get("opportunity_timing") == "missed_repricing_too_late"
            ),
            "too_expensive_now": sum(1 for row in rows if row.get("opportunity_timing") == "too_expensive_now"),
        },
        "rows": rows,
    }


def run_all_city_no_probe_scanner() -> Dict[str, Any]:
    payload = build_payload()
    write_json(OUTPUT_JSON, payload)
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_all_city_no_probe_scanner()
    summary = payload.get("summary") or {}
    print(
        "all_city_no_probe_scanner "
        f"rows={summary.get('rows')} live_eligible={summary.get('live_eligible')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
