#!/usr/bin/env python3
"""Detect thermal-core bucket flips against live Polymarket bucket prices.

Read-only: no orders and no live flags.  This layer catches the moment where
the thermal core already knows the printed bucket, but Polymarket has not fully
repriced the matching YES bucket or the upper-neighbor NO opportunity yet.
"""

from __future__ import annotations

import csv
import json
import math
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file, runtime_file  # noqa: E402
from core.project_thermal_core import market_bucket_for_c  # noqa: E402
from scripts.thermal_core_bucket_flip_reporting import counter_dict, region_for_icao  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
RUNTIME_JSON = runtime_file("polytrade_signals.json")
TOPOLOGY_JSON = ANALYSIS_DIR / "polymarket_weather_topology_watchdog.json"
CONNECTION_QUOTE_CACHE_JSON = data_file("polymarket_connection_quote_cache.json")
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_bucket_flip_watch.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_bucket_flip_watch.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_bucket_flip_watch.csv"

PRINTED_ENTRY_MAX_YES = 0.85
PRINTED_COMPLETED_MIN_YES = 0.95
NEIGHBOR_COLLAPSED_MAX_YES = 0.01
UPPER_NO_WATCH_MIN_YES = 0.08


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default
    return payload if isinstance(payload, type(default)) else default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def runtime_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("cities") or payload.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


def topology_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


def quote_cache_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    if isinstance(rows, list):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


def local_date(row: Mapping[str, Any]) -> Optional[str]:
    alignment = row.get("alignment_metrics")
    if isinstance(alignment, Mapping) and alignment.get("local_date"):
        return str(alignment.get("local_date"))
    for key in ("local_date", "wu_history_target_local_date", "target_local_date"):
        if row.get(key):
            return str(row.get(key))
    return None


def is_locked(row: Mapping[str, Any]) -> bool:
    alignment = row.get("alignment_metrics")
    alignment_regime = ""
    if isinstance(alignment, Mapping):
        alignment_regime = str(alignment.get("primary_regime") or alignment.get("consensus_regime") or "")
    flags = {
        str(row.get("parallel_consensus_regime") or ""),
        str(row.get("parallel_consensus_quality_flag") or ""),
        str(row.get("primary_regime") or ""),
        alignment_regime,
    }
    return bool(flags & {"peak_locked", "locked_actual", "post_peak_lock"})


def parse_bucket_label(label: Any) -> Optional[Dict[str, Any]]:
    text = str(label or "").strip()
    if not text:
        return None
    numbers = [int(match.group(0)) for match in re.finditer(r"-?\d+", text)]
    if not numbers:
        return None
    if text.startswith(("≤", "<=")):
        return {"low": None, "high": numbers[0], "kind": "lte"}
    if text.startswith(("≥", ">=")):
        return {"low": numbers[0], "high": None, "kind": "gte"}
    if len(numbers) >= 2 and ("-" in text or "to" in text.lower()):
        low, high = sorted(numbers[:2])
        return {"low": low, "high": high, "kind": "range"}
    return {"low": numbers[0], "high": numbers[0], "kind": "exact"}


def contains_bucket(parsed: Mapping[str, Any], bucket: int) -> bool:
    low = parsed.get("low")
    high = parsed.get("high")
    if low is None:
        return bucket <= int(high)
    if high is None:
        return bucket >= int(low)
    return int(low) <= bucket <= int(high)


def starts_above_bucket(parsed: Mapping[str, Any], bucket: int) -> bool:
    low = parsed.get("low")
    if low is None:
        return False
    return int(low) > bucket


def indexed_topology(rows: Sequence[Mapping[str, Any]]) -> Dict[tuple[str, str], Mapping[str, Any]]:
    index: Dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").upper()
        date = str(row.get("local_date") or "")
        if icao and date:
            index[(icao, date)] = row
    return index


def indexed_quote_cache(rows: Sequence[Mapping[str, Any]]) -> Dict[tuple[str, str], Mapping[str, Any]]:
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    buckets: dict[tuple[str, str, int], dict[str, Any]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").upper()
        date = str(row.get("local_date") or "")
        bucket_value = safe_float(row.get("bucket_c"))
        side = str(row.get("side") or "").upper()
        if not icao or not date or bucket_value is None or side not in {"YES", "NO"}:
            continue
        key = (icao, date)
        bucket_key = (icao, date, int(round(bucket_value)))
        event = grouped.setdefault(
            key,
            {
                "icao": icao,
                "city": row.get("city") or icao,
                "local_date": date,
                "unit": row.get("market_unit") or "C",
                "event_url": row.get("event_url"),
                "child_markets": [],
                "quote_source": "polymarket_connection_hub",
            },
        )
        child = buckets.setdefault(
            bucket_key,
            {
                "label": row.get("bucket_label") or str(int(round(bucket_value))),
                "bucket_c": int(round(bucket_value)),
                "slug": row.get("market_slug"),
                "condition_id": row.get("condition_id"),
                "unit": row.get("market_unit") or event.get("unit"),
                "liquidity": row.get("liquidity"),
                "volume": row.get("volume"),
                "accepting_orders": row.get("accepting_orders"),
                "active": row.get("active"),
                "closed": row.get("closed"),
                "quote_source": "polymarket_connection_hub",
            },
        )
        if side == "YES":
            child["yes_price"] = row.get("price")
            child["yes_token_id"] = row.get("token_id") or row.get("yes_token_id")
        else:
            child["no_price"] = row.get("price")
            child["no_token_id"] = row.get("token_id") or row.get("no_token_id")
    for (icao, date, _bucket), child in buckets.items():
        grouped[(icao, date)]["child_markets"].append(child)
    return grouped


def child_markets(row: Mapping[str, Any]) -> list[Dict[str, Any]]:
    output: list[Dict[str, Any]] = []
    children = row.get("child_markets")
    if not isinstance(children, list):
        return output
    for child in children:
        if not isinstance(child, Mapping):
            continue
        parsed = parse_bucket_label(child.get("label") or child.get("bucket_c") or child.get("raw_title") or child.get("question"))
        if parsed is None:
            continue
        output.append(
            {
                "label": child.get("label") or child.get("raw_title"),
                "bucket": parsed,
                "yes_price": safe_float(child.get("yes_price")),
                "no_price": safe_float(child.get("no_price")),
                "yes_token_id": child.get("yes_token_id"),
                "no_token_id": child.get("no_token_id"),
                "question": child.get("question"),
                "slug": child.get("slug"),
                "accepting_orders": child.get("accepting_orders"),
                "active": child.get("active"),
                "closed": child.get("closed"),
                "volume": safe_float(child.get("volume")),
                "liquidity": safe_float(child.get("liquidity")),
            }
        )
    return output


def best_upper(children: Sequence[Mapping[str, Any]], actual_bucket: int) -> Optional[Mapping[str, Any]]:
    uppers = [
        child
        for child in children
        if starts_above_bucket(child.get("bucket") if isinstance(child.get("bucket"), Mapping) else {}, actual_bucket)
    ]
    if not uppers:
        return None
    return max(uppers, key=lambda child: safe_float(child.get("yes_price"), -1.0) or -1.0)


def build_rows(runtime: Sequence[Mapping[str, Any]], topology: Sequence[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    topology_by_key = indexed_topology(topology)
    quote_cache_by_key: Dict[tuple[str, str], Mapping[str, Any]] = {}
    if topology and any(str(row.get("quote_source") or "") == "polymarket_connection_hub" for row in topology):
        quote_cache_by_key = indexed_quote_cache(topology)
        topology_by_key = {}
    rows: list[Dict[str, Any]] = []
    for signal in runtime:
        icao = str(signal.get("icao") or "").upper()
        date = local_date(signal)
        if not icao or not date or not is_locked(signal):
            continue
        topo = quote_cache_by_key.get((icao, date)) or topology_by_key.get((icao, date))
        if topo is None:
            continue
        unit = str(topo.get("unit") or signal.get("market_unit") or "C")
        actual_c = safe_float(signal.get("day_max"), safe_float(signal.get("actual_max_c")))
        actual_bucket = market_bucket_for_c(actual_c, unit) if actual_c is not None else None
        if actual_bucket is None:
            continue
        children = child_markets(topo)
        printed = next(
            (
                child
                for child in children
                if contains_bucket(child.get("bucket") if isinstance(child.get("bucket"), Mapping) else {}, actual_bucket)
            ),
            None,
        )
        if printed is None:
            continue
        upper = best_upper(children, actual_bucket)
        printed_yes = safe_float(printed.get("yes_price"))
        upper_yes = safe_float(upper.get("yes_price")) if upper else None
        upper_label = upper.get("label") if upper else None
        base = {
            "icao": icao,
            "city": signal.get("city") or topo.get("city") or icao,
            "region": region_for_icao(icao),
            "local_date": date,
            "market_unit": unit,
            "actual_temp_c": actual_c,
            "actual_market_bucket": actual_bucket,
            "printed_bucket_label": printed.get("label"),
            "printed_yes": printed_yes,
            "printed_no": safe_float(printed.get("no_price")),
            "upper_bucket_label": upper_label,
            "upper_yes": upper_yes,
            "upper_no": safe_float(upper.get("no_price")) if upper else None,
            "consensus_regime": signal.get("parallel_consensus_regime"),
            "quality_flag": signal.get("parallel_consensus_quality_flag"),
            "confidence": signal.get("parallel_consensus_confidence"),
            "model_spread_c": signal.get("model_spread_c"),
            "source_quality_grade": signal.get("source_quality_grade"),
            "event_url": topo.get("event_url"),
            "printed_slug": printed.get("slug"),
            "upper_slug": upper.get("slug") if upper else None,
            "read_only": True,
        }
        if printed_yes is not None and 0.0 < printed_yes <= PRINTED_ENTRY_MAX_YES:
            rows.append(
                {
                    **base,
                    "action": "printed_bucket_yes_entry_watch",
                    "side": "YES",
                    "watch_price": printed_yes,
                    "reason": "thermal core locked printed bucket before YES fully repriced",
                }
            )
        if upper_yes is not None and upper_yes >= UPPER_NO_WATCH_MIN_YES:
            rows.append(
                {
                    **base,
                    "action": "upper_bucket_no_entry_watch",
                    "side": "NO",
                    "watch_price": safe_float(upper.get("no_price")) if upper else None,
                    "reason": "upper neighbor still carries YES premium after printed bucket lock",
                }
            )
        if (
            printed_yes is not None
            and printed_yes >= PRINTED_COMPLETED_MIN_YES
            and (upper_yes is None or upper_yes <= NEIGHBOR_COLLAPSED_MAX_YES)
        ):
            rows.append(
                {
                    **base,
                    "action": "completed_bucket_flip_learn",
                    "side": "LEARN",
                    "watch_price": printed_yes,
                    "reason": "market already completed the printed-bucket repricing",
                }
            )
    rank = {"printed_bucket_yes_entry_watch": 0, "upper_bucket_no_entry_watch": 1, "completed_bucket_flip_learn": 2}
    rows.sort(key=lambda row: (rank.get(str(row.get("action")), 9), str(row.get("city") or "")))
    return rows


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    by_action = Counter(str(row.get("action")) for row in rows)
    asia_rows = [row for row in rows if row.get("region") == "Asia"]
    asia_by_action = Counter(str(row.get("action")) for row in asia_rows)
    return {
        "rows": len(rows),
        "by_action": dict(by_action),
        "by_region": counter_dict(rows, "region"),
        "actionable_watch_rows": by_action.get("printed_bucket_yes_entry_watch", 0)
        + by_action.get("upper_bucket_no_entry_watch", 0),
        "completed_flip_learn_rows": by_action.get("completed_bucket_flip_learn", 0),
        "asia_rows": len(asia_rows),
        "asia_actionable_watch_rows": asia_by_action.get("printed_bucket_yes_entry_watch", 0)
        + asia_by_action.get("upper_bucket_no_entry_watch", 0),
        "asia_by_action": dict(asia_by_action),
    }


def build_payload(
    *,
    runtime_json: Path = RUNTIME_JSON,
    topology_json: Path = TOPOLOGY_JSON,
    connection_quote_cache_json: Path = CONNECTION_QUOTE_CACHE_JSON,
    generated_at_utc: Optional[str] = None,
) -> Dict[str, Any]:
    runtime_payload = read_json(runtime_json, {})
    topology_payload = read_json(topology_json, {})
    use_connection_cache = connection_quote_cache_json != CONNECTION_QUOTE_CACHE_JSON or topology_json == TOPOLOGY_JSON
    quote_cache_payload = read_json(connection_quote_cache_json, {}) if use_connection_cache else {}
    quotes = quote_cache_rows(quote_cache_payload if isinstance(quote_cache_payload, Mapping) else {})
    topology_source_rows: Sequence[Mapping[str, Any]]
    source_name: str
    if quotes:
        topology_source_rows = quotes
        source_name = "polymarket_connection_quote_cache"
    else:
        topology_source_rows = topology_rows(topology_payload if isinstance(topology_payload, Mapping) else {})
        source_name = "polymarket_weather_topology_watchdog"
    rows = build_rows(
        runtime_rows(runtime_payload if isinstance(runtime_payload, Mapping) else {}),
        topology_source_rows,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "thermal_core_bucket_flip_watch",
        "read_only": True,
        "thresholds": {
            "printed_entry_max_yes": PRINTED_ENTRY_MAX_YES,
            "printed_completed_min_yes": PRINTED_COMPLETED_MIN_YES,
            "neighbor_collapsed_max_yes": NEIGHBOR_COLLAPSED_MAX_YES,
            "upper_no_watch_min_yes": UPPER_NO_WATCH_MIN_YES,
        },
        "source_paths": {
            "polytrade_signals": str(runtime_json),
            "polymarket_connection_quote_cache": str(connection_quote_cache_json),
            "polymarket_weather_topology_watchdog": str(topology_json),
        },
        "quote_source": source_name,
        "summary": summarize(rows),
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Thermal Core Bucket Flip Watch",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only bucket-flip detector**. No orders, no live flags.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Actionable watch rows: **{summary.get('actionable_watch_rows')}**",
        f"- Completed flip learn rows: **{summary.get('completed_flip_learn_rows')}**",
        f"- By action: `{summary.get('by_action')}`",
        f"- By region: `{summary.get('by_region')}`",
        f"- Asia rows/actionable: **{summary.get('asia_rows')}** / **{summary.get('asia_actionable_watch_rows')}**",
        "",
        "| Action | Region | City | Bucket | Printed YES | Upper | Upper YES | Side | Reason |",
        "|---|---|---|---:|---:|---|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('action')} | {row.get('region')} | {row.get('city')}/{row.get('icao')} | "
            f"{row.get('actual_market_bucket')} {row.get('market_unit') or ''} | {row.get('printed_yes')} | "
            f"{row.get('upper_bucket_label')} | {row.get('upper_yes')} | {row.get('side')} | "
            f"{row.get('reason')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "action",
        "region",
        "icao",
        "city",
        "local_date",
        "market_unit",
        "actual_temp_c",
        "actual_market_bucket",
        "printed_bucket_label",
        "printed_yes",
        "upper_bucket_label",
        "upper_yes",
        "side",
        "watch_price",
        "model_spread_c",
        "source_quality_grade",
        "reason",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def run_thermal_core_bucket_flip_watch(
    *,
    runtime_json: Path = RUNTIME_JSON,
    topology_json: Path = TOPOLOGY_JSON,
    connection_quote_cache_json: Path = CONNECTION_QUOTE_CACHE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(
        runtime_json=runtime_json,
        topology_json=topology_json,
        connection_quote_cache_json=connection_quote_cache_json,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, payload.get("rows") if isinstance(payload.get("rows"), list) else [])
    return payload


def main() -> int:
    payload = run_thermal_core_bucket_flip_watch()
    summary = payload.get("summary") or {}
    print(
        "thermal_core_bucket_flip_watch "
        f"rows={summary.get('rows')} "
        f"actionable={summary.get('actionable_watch_rows')} "
        f"completed={summary.get('completed_flip_learn_rows')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
