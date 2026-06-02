#!/usr/bin/env python3
"""Join weather-core bucket probability with live market quotes.

This board is the first weather-to-market bridge in the temperature core. It is
strictly read-only: it does not approve money, place orders, change live flags,
or change risk limits. It only says whether the market price agrees with the
weather-first bucket probability surface.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402
from project_thermal_core import safe_float  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
BUCKET_PROBABILITY_JSON = ANALYSIS_DIR / "bucket_probability_core_board.json"
QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.json")

OUTPUT_JSON = ANALYSIS_DIR / "core_vs_market_board.json"
OUTPUT_MD = ANALYSIS_DIR / "core_vs_market_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "core_vs_market_board.csv"

MIN_ACTIONABLE_CORE_PROB = 0.25
EDGE_WATCH_MIN = 0.08
EDGE_STRONG_MIN = 0.16
CHEAP_YES_MAX = 0.25
AFTER_FACT_YES_MIN = 0.80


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


def parse_probabilities(value: Any) -> dict[int, float]:
    if not isinstance(value, Mapping):
        return {}
    out: dict[int, float] = {}
    for key, raw in value.items():
        bucket = safe_float(key)
        prob = safe_float(raw)
        if bucket is None or prob is None or prob <= 0:
            continue
        out[int(round(bucket))] = prob
    return out


def quote_price(row: Mapping[str, Any], side: str) -> float | None:
    side = side.upper()
    if side == "YES":
        return safe_float(row.get("yes_price") if row.get("yes_price") is not None else row.get("price"))
    if side == "NO":
        return safe_float(row.get("no_price") if row.get("no_price") is not None else row.get("price"))
    return None


def build_quote_index(payload: Mapping[str, Any]) -> dict[tuple[str, str, int], Mapping[str, Any]]:
    indexed: dict[tuple[str, str, int], dict[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "")
        bucket = safe_float(row.get("bucket_c") if row.get("bucket_c") is not None else row.get("bucket"))
        if not icao or not local_date or bucket is None:
            continue
        key = (icao, local_date, int(round(bucket)))
        current = indexed.setdefault(
            key,
            {
                "icao": icao,
                "local_date": local_date,
                "bucket": int(round(bucket)),
                "market_unit": row.get("market_unit"),
                "city": row.get("city"),
                "event_url": row.get("event_url"),
                "market_slug": row.get("market_slug"),
                "active": row.get("active"),
                "closed": row.get("closed"),
                "accepting_orders": row.get("accepting_orders"),
                "liquidity": row.get("liquidity"),
                "timestamp_utc": row.get("timestamp_utc") or row.get("observed_at_utc"),
                "yes_token_id": row.get("yes_token_id"),
                "no_token_id": row.get("no_token_id"),
            },
        )
        side = str(row.get("side") or "").upper()
        if side == "YES":
            current["yes_price"] = quote_price(row, "YES")
            current["yes_token_id"] = row.get("token_id") or row.get("yes_token_id") or current.get("yes_token_id")
        elif side == "NO":
            current["no_price"] = quote_price(row, "NO")
            current["no_token_id"] = row.get("token_id") or row.get("no_token_id") or current.get("no_token_id")
        current["active"] = row.get("active", current.get("active"))
        current["closed"] = row.get("closed", current.get("closed"))
        current["accepting_orders"] = row.get("accepting_orders", current.get("accepting_orders"))
        current["liquidity"] = row.get("liquidity", current.get("liquidity"))
        current["timestamp_utc"] = row.get("timestamp_utc") or row.get("observed_at_utc") or current.get("timestamp_utc")
        current["event_url"] = row.get("event_url") or current.get("event_url")
    return indexed


def target_buckets(core_row: Mapping[str, Any]) -> list[dict[str, Any]]:
    probabilities = parse_probabilities(core_row.get("probabilities"))
    targets: list[dict[str, Any]] = []
    best_bucket = safe_float(core_row.get("best_bucket"))
    next_bucket = safe_float(core_row.get("next_bucket"))
    if best_bucket is not None:
        bucket = int(round(best_bucket))
        targets.append({"target": "best", "bucket": bucket, "core_probability": probabilities.get(bucket, safe_float(core_row.get("best_probability")) or 0.0)})
    if next_bucket is not None:
        bucket = int(round(next_bucket))
        prob = probabilities.get(bucket, safe_float(core_row.get("next_bucket_probability")) or 0.0)
        if not any(target["bucket"] == bucket for target in targets):
            targets.append({"target": "next", "bucket": bucket, "core_probability": prob})
    return targets


def classify_row(core_row: Mapping[str, Any], target: Mapping[str, Any], quote: Mapping[str, Any] | None) -> tuple[str, list[str], float | None, float | None, float | None]:
    notes: list[str] = []
    core_prob = safe_float(target.get("core_probability")) or 0.0
    core_posture = str(core_row.get("bucket_posture") or "")
    core_conf = str(core_row.get("core_confidence") or "")
    if core_posture == "weather_context_only" or core_conf in {"core_blocked_late", "core_blocked_source"}:
        yes_price = safe_float((quote or {}).get("yes_price"))
        no_price = safe_float((quote or {}).get("no_price"))
        edge = None if yes_price is None else core_prob - yes_price
        quote_note = [] if quote is not None else ["missing_market_quote"]
        return "core_context_only", quote_note + [f"blocked_by_core:{core_conf or core_posture}"], yes_price, no_price, edge
    if quote is None:
        return "missing_market_quote", ["missing_market_quote"], None, None, None

    yes_price = safe_float(quote.get("yes_price"))
    no_price = safe_float(quote.get("no_price"))
    active = bool(quote.get("active"))
    closed = bool(quote.get("closed"))
    accepting = bool(quote.get("accepting_orders"))
    if closed or not active:
        notes.append("market_closed_or_inactive")
    if not accepting:
        notes.append("market_not_accepting_orders")
    if yes_price is None:
        notes.append("missing_yes_price")
    if no_price is None:
        notes.append("missing_no_price")
    if yes_price is None:
        return "missing_market_price", notes, None, no_price, None

    edge = core_prob - yes_price
    if yes_price >= AFTER_FACT_YES_MIN:
        return "after_fact_price", notes + [f"yes_after_fact:{yes_price:.3f}"], yes_price, no_price, edge
    if core_prob < MIN_ACTIONABLE_CORE_PROB:
        return "core_probability_too_low", notes + [f"core_probability_low:{core_prob:.3f}"], yes_price, no_price, edge
    if edge >= EDGE_STRONG_MIN and yes_price <= CHEAP_YES_MAX:
        return "core_market_edge_strong_watch", notes + [f"core_edge:{edge:.3f}"], yes_price, no_price, edge
    if edge >= EDGE_WATCH_MIN:
        return "core_market_edge_watch", notes + [f"core_edge:{edge:.3f}"], yes_price, no_price, edge
    if edge <= -EDGE_WATCH_MIN:
        return "market_richer_than_core", notes + [f"market_over_core:{-edge:.3f}"], yes_price, no_price, edge
    return "core_market_fair", notes + [f"edge_small:{edge:.3f}"], yes_price, no_price, edge


def build_payload(
    *,
    bucket_probability_json: Path = BUCKET_PROBABILITY_JSON,
    quote_cache_json: Path = QUOTE_CACHE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    core_payload = read_json(bucket_probability_json)
    quote_index = build_quote_index(read_json(quote_cache_json))
    out_rows: list[dict[str, Any]] = []
    for core_row in rows(core_payload):
        icao = str(core_row.get("icao") or "").strip().upper()
        local_date = str(core_row.get("local_date") or "")
        if not icao or not local_date:
            continue
        for target in target_buckets(core_row):
            bucket = int(target["bucket"])
            quote = quote_index.get((icao, local_date, bucket))
            verdict, notes, yes_price, no_price, edge = classify_row(core_row, target, quote)
            core_probability = safe_float(target.get("core_probability")) or 0.0
            out_rows.append(
                {
                    "icao": icao,
                    "city": core_row.get("city") or (quote or {}).get("city"),
                    "local_date": local_date,
                    "market_unit": core_row.get("market_unit") or (quote or {}).get("market_unit"),
                    "target": target.get("target"),
                    "bucket": bucket,
                    "core_probability": round(core_probability, 6),
                    "market_yes_price": None if yes_price is None else round(yes_price, 6),
                    "market_no_price": None if no_price is None else round(no_price, 6),
                    "core_minus_yes_edge": None if edge is None else round(edge, 6),
                    "market_verdict": verdict,
                    "core_bucket_posture": core_row.get("bucket_posture"),
                    "core_confidence": core_row.get("core_confidence"),
                    "heating_path": core_row.get("heating_path"),
                    "weather_trust_verdict": core_row.get("weather_trust_verdict"),
                    "probability_method": core_row.get("probability_method"),
                    "quote_active": (quote or {}).get("active"),
                    "quote_closed": (quote or {}).get("closed"),
                    "quote_accepting_orders": (quote or {}).get("accepting_orders"),
                    "liquidity": (quote or {}).get("liquidity"),
                    "quote_timestamp_utc": (quote or {}).get("timestamp_utc"),
                    "event_url": (quote or {}).get("event_url"),
                    "notes": notes,
                    "money_allowed_by_this_report": False,
                }
            )
    order = {
        "core_market_edge_strong_watch": 0,
        "core_market_edge_watch": 1,
        "core_market_fair": 2,
        "market_richer_than_core": 3,
        "core_probability_too_low": 4,
        "after_fact_price": 5,
        "missing_market_price": 6,
        "missing_market_quote": 7,
        "core_context_only": 8,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("market_verdict")), 99), -(safe_float(row.get("core_minus_yes_edge")) or -9.0), str(row.get("icao")), str(row.get("target"))))
    by_verdict = Counter(str(row.get("market_verdict")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "core_vs_market_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_market_verdict": dict(by_verdict),
            "edge_watch_icaos": sorted({row["icao"] for row in out_rows if str(row.get("market_verdict")).startswith("core_market_edge")}),
            "missing_quote_rows": by_verdict.get("missing_market_quote", 0),
            "context_only_rows": by_verdict.get("core_context_only", 0),
            "top_core_market_edges": [
                {
                    "icao": row.get("icao"),
                    "target": row.get("target"),
                    "bucket": row.get("bucket"),
                    "core_probability": row.get("core_probability"),
                    "market_yes_price": row.get("market_yes_price"),
                    "edge": row.get("core_minus_yes_edge"),
                    "verdict": row.get("market_verdict"),
                }
                for row in out_rows[:10]
            ],
        },
        "rows": out_rows,
        "source_paths": {
            "bucket_probability_json": str(bucket_probability_json),
            "quote_cache_json": str(quote_cache_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Core vs Market Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only weather-core vs market price**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By verdict: `{summary.get('by_market_verdict')}`",
        f"- Edge watch ICAOs: `{summary.get('edge_watch_icaos')}`",
        "",
        "| Verdict | ICAO | Target | Bucket | Core P | YES | Edge | Core | Path | Notes |",
        "|---|---:|---|---:|---:|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {verdict} | `{icao}` | {target} | {bucket} | {core_p} | {yes} | {edge} | {core} | {path} | {notes} |".format(
                verdict=row.get("market_verdict"),
                icao=row.get("icao"),
                target=row.get("target"),
                bucket=row.get("bucket"),
                core_p=row.get("core_probability"),
                yes=row.get("market_yes_price"),
                edge=row.get("core_minus_yes_edge"),
                core=row.get("core_confidence"),
                path=row.get("heating_path"),
                notes=";".join(str(item) for item in row.get("notes") or []),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "local_date",
    "market_unit",
    "target",
    "bucket",
    "core_probability",
    "market_yes_price",
    "market_no_price",
    "core_minus_yes_edge",
    "market_verdict",
    "core_bucket_posture",
    "core_confidence",
    "heating_path",
    "weather_trust_verdict",
    "probability_method",
    "quote_active",
    "quote_closed",
    "quote_accepting_orders",
    "liquidity",
    "quote_timestamp_utc",
    "event_url",
    "notes",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                flat = dict(row)
                flat["notes"] = ";".join(str(item) for item in row.get("notes") or [])
                writer.writerow(flat)


def run_core_vs_market_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_core_vs_market_board()
    print(json.dumps(payload.get("summary", {}), ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
