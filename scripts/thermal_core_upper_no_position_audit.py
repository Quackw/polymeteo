#!/usr/bin/env python3
"""Audit upper-NO / NO micro-probe position history.

This is read-only. It reconstructs how candidate positions were recorded,
deduplicates repeated live-block/live-error attempts, and splits the journal by
side, entry cap, and upper-bucket relation to the observed/fact bucket.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR, data_file  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
DEFAULT_INPUTS = [
    ANALYSIS_DIR / "shadow_polymeteo_2_0_micro_live_replay_2026-05-25.json",
    data_file("shadow_auto_bot_orders_2026-05-25.jsonl"),
    data_file("auto_bot_orders.jsonl"),
    data_file("micro_live_entries.jsonl"),
    data_file("thermal_core_upper_no_early_orders_backfill.jsonl"),
]
OUTPUT_JSON = ANALYSIS_DIR / "thermal_core_upper_no_position_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "thermal_core_upper_no_position_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "thermal_core_upper_no_position_audit.csv"

CAP_NO_PRICE = 0.08


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def read_rows(path: Path) -> list[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[Dict[str, Any]] = []
    if path.suffix == ".json":
        try:
            payload = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        except json.JSONDecodeError:
            return []
        payload_rows = payload.get("rows") if isinstance(payload, Mapping) else None
        for row in payload_rows if isinstance(payload_rows, list) else []:
            if isinstance(row, dict):
                item = dict(row)
                item["_source_file"] = str(path)
                rows.append(item)
        return rows
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.strip():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                row = dict(row)
                row["_source_file"] = str(path)
                rows.append(row)
    return rows


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]], fieldnames: Sequence[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def nested_get(row: Mapping[str, Any], key: str) -> Any:
    current: Any = row
    for part in key.split("."):
        if not isinstance(current, Mapping):
            return None
        current = current.get(part)
    return current


def row_key(row: Mapping[str, Any]) -> str:
    return str(
        row.get("entry_key")
        or nested_get(row, "execution.entry_key")
        or row.get("auto_paper_signal_key")
        or "|".join(
            [
                str(row.get("timestamp_utc") or row.get("ledger_timestamp_utc") or ""),
                str(row.get("icao") or ""),
                str(row.get("local_date") or ""),
                str(row.get("bucket_c") or ""),
                str(row.get("side") or ""),
                str(row.get("price") or row.get("no_price") or row.get("yes_price") or ""),
            ]
        )
    )


def side(row: Mapping[str, Any]) -> str:
    return str(row.get("side") or row.get("order_side") or "").upper()


def entry_price(row: Mapping[str, Any]) -> Optional[float]:
    row_side = side(row)
    if row_side == "NO":
        return safe_float(row.get("price"), safe_float(row.get("no_price"), safe_float(row.get("market_no_price_at_log"))))
    if row_side == "YES":
        return safe_float(row.get("price"), safe_float(row.get("yes_price"), safe_float(row.get("market_yes_price_at_log"))))
    return safe_float(row.get("price"))


def fact_bucket(row: Mapping[str, Any]) -> Optional[float]:
    return safe_float(
        row.get("weather_fact_bucket_c"),
        safe_float(
            row.get("actual_market_bucket"),
            safe_float(row.get("current_market_bucket"), safe_float(row.get("day_max_c"))),
        ),
    )


def outcome(row: Mapping[str, Any]) -> str:
    explicit = str(row.get("micro_outcome") or row.get("outcome") or "").strip()
    if explicit:
        return explicit
    settlement_yes = row.get("settlement_yes")
    row_side = side(row)
    if settlement_yes is True and row_side == "YES":
        return "YES_win"
    if settlement_yes is False and row_side == "NO":
        return "NO_win"
    if settlement_yes is True and row_side == "NO":
        return "NO_lose"
    if settlement_yes is False and row_side == "YES":
        return "YES_lose"
    return "unknown"


def is_win(row: Mapping[str, Any]) -> Optional[bool]:
    out = outcome(row)
    if out.endswith("_win"):
        return True
    if out.endswith("_lose") or out in {"loss_flat", "flat", "NO_loss_flat"}:
        return False
    pnl = safe_float(row.get("pnl_usd"), safe_float(row.get("paper_pnl_usd")))
    if pnl is None:
        return None
    return pnl > 0


def normalize(row: Mapping[str, Any]) -> Dict[str, Any]:
    bucket = safe_float(row.get("bucket_c"))
    actual = fact_bucket(row)
    price = entry_price(row)
    row_side = side(row)
    out = outcome(row)
    win = is_win(row)
    execution_status = str(row.get("execution_status") or nested_get(row, "execution.status") or "")
    operator_action = str(row.get("operator_action") or "")
    rule_match = str(row.get("rule_match") or "")
    reason = str(row.get("reason") or "")
    source_file = str(row.get("_source_file") or "")
    upper_like = bool(bucket is not None and actual is not None and bucket > actual)
    cap_pass = bool(row_side == "NO" and price is not None and price <= CAP_NO_PRICE)
    return {
        "key": row_key(row),
        "timestamp_utc": row.get("timestamp_utc") or row.get("ledger_timestamp_utc"),
        "source_file": source_file,
        "source": row.get("source"),
        "mode": row.get("mode"),
        "execution_status": execution_status,
        "real_polymarket_order_sent": bool(row.get("real_polymarket_order_sent")),
        "paper_execution": bool(row.get("paper_execution")),
        "side": row_side,
        "price": price,
        "cap_no_price": CAP_NO_PRICE,
        "cap_pass": cap_pass,
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city") or row.get("icao"),
        "local_date": row.get("local_date"),
        "bucket_c": bucket,
        "fact_bucket": actual,
        "upper_like": upper_like,
        "outcome": out,
        "win": win,
        "pnl_usd": safe_float(row.get("pnl_usd"), safe_float(row.get("paper_pnl_usd"))),
        "edge_pct": safe_float(row.get("edge_pct")),
        "priority_score": safe_float(row.get("priority_score")),
        "confidence": row.get("confidence"),
        "trust_level": row.get("trust_level"),
        "operator_action": operator_action,
        "rule_match": rule_match,
        "auto_paper_reason": row.get("auto_paper_reason"),
        "reason": reason,
        "upper_no_label": (
            "named_upper_no"
            if any(token in " ".join([operator_action, rule_match, reason]) for token in ["post_peak_upper_NO", "pre_peak_stall_upper_NO"])
            else "upper_like_no_micro_probe"
            if row_side == "NO" and upper_like
            else "other"
        ),
    }


def dedupe(rows: Iterable[Mapping[str, Any]]) -> list[Dict[str, Any]]:
    by_key: dict[str, Dict[str, Any]] = {}
    rank = {"paper_recorded": 4, "": 3, "live_blocked": 2, "live_error": 1}
    for row in rows:
        item = normalize(row)
        key = item["key"]
        prev = by_key.get(key)
        item_rank = rank.get(str(item.get("execution_status")), 0) + (10 if item.get("win") is not None else 0)
        prev_rank = rank.get(str((prev or {}).get("execution_status")), 0) + (
            10 if prev and prev.get("win") is not None else 0
        )
        if prev is None or item_rank > prev_rank:
            by_key[key] = item
    return sorted(by_key.values(), key=lambda r: (str(r.get("timestamp_utc") or ""), str(r.get("icao")), str(r.get("bucket_c"))))


def summarize_group(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    wins = sum(1 for row in rows if row.get("win") is True)
    losses = sum(1 for row in rows if row.get("win") is False)
    pending = sum(1 for row in rows if row.get("win") is None)
    by_outcome = Counter(str(row.get("outcome") or "unknown") for row in rows)
    by_city = Counter(str(row.get("icao") or "UNKNOWN") for row in rows)
    prices = [safe_float(row.get("price")) for row in rows]
    prices = [price for price in prices if price is not None]
    return {
        "rows": len(rows),
        "wins": wins,
        "losses_or_flat": losses,
        "pending": pending,
        "win_rate_closed": round(wins / (wins + losses), 4) if wins + losses else None,
        "pnl_usd": round(sum(safe_float(row.get("pnl_usd"), 0.0) or 0.0 for row in rows), 4),
        "avg_entry_price": round(sum(prices) / len(prices), 4) if prices else None,
        "min_entry_price": min(prices) if prices else None,
        "max_entry_price": max(prices) if prices else None,
        "by_outcome": dict(sorted(by_outcome.items())),
        "by_icao": dict(sorted(by_city.items())),
    }


def build_payload(*, input_paths: Sequence[Path] = DEFAULT_INPUTS, generated_at_utc: str | None = None) -> Dict[str, Any]:
    generated = generated_at_utc or now_utc()
    raw_rows: list[Dict[str, Any]] = []
    for path in input_paths:
        raw_rows.extend(read_rows(path))
    rows = dedupe(raw_rows)

    groups = {
        "all": rows,
        "audited_with_outcome": [row for row in rows if row.get("win") is not None],
        "all_no": [row for row in rows if row.get("side") == "NO"],
        "all_yes": [row for row in rows if row.get("side") == "YES"],
        "no_with_outcome": [row for row in rows if row.get("side") == "NO" and row.get("win") is not None],
        "yes_with_outcome": [row for row in rows if row.get("side") == "YES" and row.get("win") is not None],
        "no_cap_008": [row for row in rows if row.get("side") == "NO" and row.get("cap_pass")],
        "no_cap_008_with_outcome": [
            row for row in rows if row.get("side") == "NO" and row.get("cap_pass") and row.get("win") is not None
        ],
        "upper_like_no": [row for row in rows if row.get("side") == "NO" and row.get("upper_like")],
        "upper_like_no_with_outcome": [
            row for row in rows if row.get("side") == "NO" and row.get("upper_like") and row.get("win") is not None
        ],
        "upper_like_no_cap_008": [
            row for row in rows if row.get("side") == "NO" and row.get("upper_like") and row.get("cap_pass")
        ],
        "upper_like_no_cap_008_with_outcome": [
            row
            for row in rows
            if row.get("side") == "NO" and row.get("upper_like") and row.get("cap_pass") and row.get("win") is not None
        ],
        "named_upper_no": [row for row in rows if row.get("upper_no_label") == "named_upper_no"],
    }
    by_label = defaultdict(list)
    for row in rows:
        by_label[str(row.get("upper_no_label") or "other")].append(row)

    summary = {name: summarize_group(group) for name, group in groups.items()}
    summary["by_upper_no_label"] = {name: summarize_group(group) for name, group in sorted(by_label.items())}
    strongest = sorted(
        ((name, data) for name, data in summary.items() if isinstance(data, Mapping) and data.get("rows")),
        key=lambda item: (
            safe_float(item[1].get("win_rate_closed"), -1.0) or -1.0,
            int(item[1].get("wins") or 0),
            safe_float(item[1].get("pnl_usd"), -999.0) or -999.0,
        ),
        reverse=True,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "thermal_core_upper_no_position_audit",
        "read_only": True,
        "cap_no_price": CAP_NO_PRICE,
        "source_paths": [str(path) for path in input_paths],
        "raw_rows_read": len(raw_rows),
        "deduped_rows": len(rows),
        "summary": summary,
        "strongest_groups": [{"group": name, **dict(data)} for name, data in strongest[:8]],
        "rows": rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Upper-NO Position Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only reconstruction from local/remote journals. Real money remains untouched.",
        "",
        "## Summary",
        "",
        "| Group | Rows | W/L/P | Win rate | PnL | Avg entry |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name in (
        "audited_with_outcome",
        "no_with_outcome",
        "yes_with_outcome",
        "no_cap_008_with_outcome",
        "upper_like_no_with_outcome",
        "upper_like_no_cap_008_with_outcome",
        "named_upper_no",
    ):
        data = summary.get(name) if isinstance(summary.get(name), Mapping) else {}
        lines.append(
            f"| `{name}` | {data.get('rows')} | {data.get('wins')}/{data.get('losses_or_flat')}/{data.get('pending')} | "
            f"{data.get('win_rate_closed')} | {data.get('pnl_usd')} | {data.get('avg_entry_price')} |"
        )
    lines.extend(["", "## Strongest Groups", ""])
    for item in payload.get("strongest_groups", []):
        lines.append(
            f"- `{item.get('group')}`: {item.get('rows')} rows, "
            f"{item.get('wins')}/{item.get('losses_or_flat')}/{item.get('pending')}, "
            f"win_rate={item.get('win_rate_closed')}, pnl={item.get('pnl_usd')}"
        )
    lines.extend(["", "## Rows", "", "| Side | Cap | Upper | Outcome | City | Date | Bucket | Fact | Price | Rule |", "|---|---|---|---|---|---|---:|---:|---:|---|"])
    for row in payload.get("rows", [])[:120]:
        lines.append(
            f"| {row.get('side')} | {row.get('cap_pass')} | {row.get('upper_like')} | {row.get('outcome')} | "
            f"`{row.get('icao')}` | {row.get('local_date')} | {row.get('bucket_c')} | {row.get('fact_bucket')} | "
            f"{row.get('price')} | {row.get('rule_match') or row.get('operator_action')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def persist_payload(
    payload: Mapping[str, Any],
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> None:
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(
        output_csv,
        payload.get("rows") or [],
        [
            "timestamp_utc",
            "source_file",
            "source",
            "mode",
            "execution_status",
            "side",
            "price",
            "cap_pass",
            "icao",
            "city",
            "local_date",
            "bucket_c",
            "fact_bucket",
            "upper_like",
            "outcome",
            "win",
            "pnl_usd",
            "edge_pct",
            "priority_score",
            "confidence",
            "trust_level",
            "operator_action",
            "rule_match",
            "auto_paper_reason",
            "upper_no_label",
            "reason",
        ],
    )


def run_thermal_core_upper_no_position_audit(
    *,
    input_paths: Sequence[Path] = DEFAULT_INPUTS,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> Dict[str, Any]:
    payload = build_payload(input_paths=input_paths)
    persist_payload(payload, output_json=output_json, output_md=output_md, output_csv=output_csv)
    return payload


def main() -> int:
    payload = run_thermal_core_upper_no_position_audit()
    strongest = payload.get("strongest_groups", [{}])[0]
    print(
        "thermal_core_upper_no_position_audit "
        f"deduped={payload.get('deduped_rows')} "
        f"strongest={strongest.get('group')} "
        f"wins={strongest.get('wins')} losses={strongest.get('losses_or_flat')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
