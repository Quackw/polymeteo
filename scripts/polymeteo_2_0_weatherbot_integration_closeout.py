#!/usr/bin/env python3
"""Close the weatherbot-integration shadow rows against confirmed facts.

This is the missing loop after a shadow signal appears:

signal -> final weather fact -> YES/NO outcome -> risk=100 fantasy PnL.

It is intentionally read/report only. It does not place orders and does not
change live BUY/WAIT/NO decisions.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.strategy_row_normalization import normalize_bucket_c, normalize_icao, normalize_local_date  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402


SOURCE_SIGNALS_JSON = (
    BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_weatherbot_integration_shadow.json"
)
SOURCE_CLOSEOUT_JSONL = BASE_DIR / "data" / "source_closeout_audit.jsonl"
OUTPUT_JSON = (
    BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_weatherbot_integration_closeout.json"
)
OUTPUT_MD = (
    BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_weatherbot_integration_closeout.md"
)
RISK_UNIT = 100.0


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def probability(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    if parsed > 1.0 and parsed <= 100.0:
        parsed /= 100.0
    if parsed < 0.0 or parsed > 1.0:
        return None
    return parsed


def round_half_up(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return int(math.floor(parsed + 0.5))


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def source_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, dict) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, dict)]
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    return []


def closeout_final(row: Mapping[str, Any]) -> bool:
    if row.get("has_day_max") is False:
        return False
    if safe_float(row.get("day_max")) is None:
        return False
    status = str(row.get("audit_status") or "").lower()
    consensus = str(row.get("consensus_status") or "").lower()
    if status == "finalized":
        return True
    if status.startswith("blocked"):
        return False
    return bool(row.get("closeout_mode")) and "confirmed" in consensus


def closeout_index(rows: Sequence[Mapping[str, Any]]) -> dict[tuple[str, str], Mapping[str, Any]]:
    grouped: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        icao = normalize_icao(row)
        local_date = normalize_local_date(row)
        if icao and local_date:
            grouped[(icao, local_date)].append(row)

    indexed: dict[tuple[str, str], Mapping[str, Any]] = {}
    for key, values in grouped.items():
        values = sorted(
            values,
            key=lambda item: (
                1 if closeout_final(item) else 0,
                str(item.get("timestamp_utc") or ""),
            ),
            reverse=True,
        )
        indexed[key] = values[0]
    return indexed


def is_upper_tail(label: Any) -> bool:
    text = str(label or "").lower()
    return "higher" in text or "or more" in text or "or higher" in text or "+" in text or "≥" in text


def reference_date_iso(reference_date: Optional[str] = None) -> str:
    if reference_date:
        return reference_date
    return datetime.now(timezone.utc).date().isoformat()


def closeout_eligible(row: Mapping[str, Any], *, reference_date: str) -> bool:
    local_date = normalize_local_date(row)
    if not local_date:
        return True
    return local_date < reference_date


def settlement_yes(row: Mapping[str, Any], closeout: Optional[Mapping[str, Any]]) -> Optional[bool]:
    if closeout and closeout_final(closeout):
        bucket = normalize_bucket_c(row)
        fact_bucket = round_half_up(closeout.get("day_max"))
        if bucket is None or fact_bucket is None:
            return None
        if is_upper_tail(row.get("market_label")):
            return fact_bucket >= bucket
        return fact_bucket == bucket
    if "confirmed" in str(row.get("truth_finality") or "").lower() and isinstance(row.get("yes_resolved"), bool):
        return bool(row.get("yes_resolved"))
    return None


def pnl_for_side(side: str, yes_price: Any, yes_won: bool, *, risk_unit: float = RISK_UNIT) -> Optional[float]:
    yes = probability(yes_price)
    if yes is None:
        return None
    if side == "YES":
        price = yes
        won = yes_won
    elif side == "NO":
        price = 1.0 - yes
        won = not yes_won
    else:
        return None
    if price <= 0.0 or price >= 1.0:
        return None
    if won:
        return round((risk_unit / price) - risk_unit, 2)
    return -risk_unit


def classify_outcome(row: Mapping[str, Any], yes: Optional[bool]) -> str:
    action = str(row.get("v2_action") or "")
    if yes is None:
        return "pending"
    if action in {"YES_value_watch", "YES_ladder_hot", "YES_next_bucket_breakout"}:
        return "YES_win" if yes else "YES_lose"
    if action == "NO_candidate_tail":
        return "NO_lose" if yes else "NO_win_real"
    if action == "avoid_yes_v2":
        return "avoid_wrong" if yes else "avoid_saved"
    return "closed_watch"


def close_signal_rows(
    signal_rows: Sequence[Mapping[str, Any]],
    *,
    closeouts: Mapping[Tuple[str, str], Mapping[str, Any]],
    reference_date: Optional[str] = None,
) -> list[dict[str, Any]]:
    ref = reference_date_iso(reference_date)
    rows: list[dict[str, Any]] = []
    for row in signal_rows:
        key = (normalize_icao(row), normalize_local_date(row))
        closeout = closeouts.get(key)
        yes = settlement_yes(row, closeout)
        eligible = closeout_eligible(row, reference_date=ref)
        closed = yes is not None
        action = str(row.get("v2_action") or "")
        side = str(row.get("side") or "NONE")
        trade_pnl = None
        avoided_yes_pnl = None
        if closed and action in {"YES_value_watch", "YES_ladder_hot", "NO_candidate_tail"}:
            trade_pnl = pnl_for_side(side, row.get("market_probability"), bool(yes))
        if closed and action == "avoid_yes_v2":
            avoided_yes_pnl = pnl_for_side("YES", row.get("market_probability"), bool(yes))
        item = dict(row)
        item.update(
            {
                "closeout_reference": "source_closeout_audit" if closeout and closeout_final(closeout) else None,
                "closeout_available": bool(closeout and closeout_final(closeout)),
                "closeout_status": (closeout or {}).get("audit_status") if closeout else None,
                "closeout_consensus_status": (closeout or {}).get("consensus_status") if closeout else None,
                "weather_fact_max_c": safe_float((closeout or {}).get("day_max")) if closeout else None,
                "weather_fact_bucket_c": round_half_up((closeout or {}).get("day_max")) if closeout else None,
                "settlement_yes": yes,
                "closeout_eligible": eligible,
                "closeout_result": classify_outcome(row, yes),
                "pnl_per_100": trade_pnl,
                "avoided_yes_pnl_per_100": avoided_yes_pnl,
                "avoided_loss_or_missed_profit_per_100": (
                    round(-(avoided_yes_pnl or 0.0), 2) if avoided_yes_pnl is not None else None
                ),
            }
        )
        rows.append(item)
    return rows


def _unique(rows: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    seen: set[tuple[str, str, str, str]] = set()
    output: list[Mapping[str, Any]] = []
    for row in rows:
        key = (
            normalize_icao(row),
            normalize_local_date(row),
            str(normalize_bucket_c(row)),
            str(row.get("v2_action") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        output.append(row)
    return output


def _city_summary(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "signals": 0,
            "closed": 0,
            "pnl_per_100": 0.0,
            "avoid_saved": 0,
            "avoid_wrong": 0,
            "no_wins": 0,
            "no_losses": 0,
            "yes_wins": 0,
            "yes_losses": 0,
        }
    )
    for row in rows:
        city = str(row.get("city") or row.get("icao") or "")
        item = buckets[city]
        item["signals"] += 1
        if row.get("settlement_yes") is not None:
            item["closed"] += 1
        item["pnl_per_100"] += safe_float(row.get("pnl_per_100")) or 0.0
        result = str(row.get("closeout_result") or "")
        if result == "avoid_saved":
            item["avoid_saved"] += 1
        elif result == "avoid_wrong":
            item["avoid_wrong"] += 1
        elif result == "NO_win_real":
            item["no_wins"] += 1
        elif result == "NO_lose":
            item["no_losses"] += 1
        elif result == "YES_win":
            item["yes_wins"] += 1
        elif result == "YES_lose":
            item["yes_losses"] += 1
    output = []
    for city, values in buckets.items():
        values["city"] = city
        values["pnl_per_100"] = round(values["pnl_per_100"], 2)
        output.append(values)
    return sorted(output, key=lambda item: (item["closed"], abs(item["pnl_per_100"]), item["signals"]), reverse=True)


def summarize(rows: Sequence[Mapping[str, Any]], *, reference_date: Optional[str] = None) -> dict[str, Any]:
    unique_rows = _unique(rows)
    closed = [row for row in unique_rows if row.get("settlement_yes") is not None]
    eligible = [row for row in unique_rows if row.get("closeout_eligible")]
    eligible_closed = [row for row in eligible if row.get("settlement_yes") is not None]
    pending_not_due = [row for row in unique_rows if not row.get("closeout_eligible")]
    trade_rows = [
        row
        for row in closed
        if row.get("v2_action") in {"YES_value_watch", "YES_ladder_hot", "YES_next_bucket_breakout", "NO_candidate_tail"}
    ]
    pnl = sum(safe_float(row.get("pnl_per_100")) or 0.0 for row in trade_rows)
    avoided = [row for row in closed if row.get("v2_action") == "avoid_yes_v2"]
    avoided_saved_value = sum(safe_float(row.get("avoided_loss_or_missed_profit_per_100")) or 0.0 for row in avoided)
    return {
        "reference_date": reference_date_iso(reference_date),
        "signals": len(rows),
        "unique_signals": len(unique_rows),
        "closed_unique": len(closed),
        "eligible_unique": len(eligible),
        "eligible_closeout_coverage": (
            round(len(eligible_closed) / len(eligible), 4) if eligible else None
        ),
        "pending_not_due": len(pending_not_due),
        "action_counts": dict(Counter(str(row.get("v2_action") or "") for row in unique_rows)),
        "result_counts": dict(Counter(str(row.get("closeout_result") or "") for row in unique_rows)),
        "trade_replay_rows": len(trade_rows),
        "trade_replay_pnl_per_100": round(pnl, 2),
        "avoid_rows": len(avoided),
        "avoid_saved_value_per_100": round(avoided_saved_value, 2),
        "city_summary": _city_summary(unique_rows)[:12],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary", {})
    rows = payload.get("rows", [])
    lines = [
        "# Polymeteo 2.0 Weatherbot Integration Closeout",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Shadow-only closeout. No live trades and no live decision changes.",
        "",
        "## Summary",
        "",
        f"- Unique signals: **{summary.get('unique_signals', 0)}**",
        f"- Closed unique: **{summary.get('closed_unique', 0)}**",
        f"- Pending/not due: **{summary.get('pending_not_due', 0)}**",
        f"- Eligible closeout coverage: **{summary.get('eligible_closeout_coverage')}**",
        f"- Trade replay PnL per 100-risk rows: **{summary.get('trade_replay_pnl_per_100')}**",
        f"- Avoid saved/missed value per 100-risk rows: **{summary.get('avoid_saved_value_per_100')}**",
        f"- Results: `{summary.get('result_counts', {})}`",
        "",
        "## Closed Rows",
        "",
        "| City | Date | Bucket | Action | Result | PnL/100 | Fact |",
        "|---|---:|---:|---|---|---:|---:|",
    ]
    closed_rows = [row for row in rows if row.get("settlement_yes") is not None]
    for row in closed_rows[:40]:
        pnl = row.get("pnl_per_100")
        if pnl is None and row.get("avoided_loss_or_missed_profit_per_100") is not None:
            pnl = row.get("avoided_loss_or_missed_profit_per_100")
        pnl_text = "n/a" if pnl is None else f"{float(pnl):.2f}"
        lines.append(
            f"| {row.get('city')} | {row.get('local_date')} | {row.get('bucket_c')} | "
            f"{row.get('v2_action')} | {row.get('closeout_result')} | {pnl_text} | "
            f"{row.get('weather_fact_max_c')} |"
        )
    if not closed_rows:
        lines.append("| n/a | n/a | n/a | n/a | pending | n/a | n/a |")
    return "\n".join(lines) + "\n"


def build_payload(
    *,
    signals_json: Path = SOURCE_SIGNALS_JSON,
    closeout_jsonl: Path = SOURCE_CLOSEOUT_JSONL,
    reference_date: Optional[str] = None,
) -> dict[str, Any]:
    signal_payload = read_json(signals_json, {})
    signal_rows = source_rows(signal_payload)
    closeouts = closeout_index(read_jsonl(closeout_jsonl))
    rows = close_signal_rows(signal_rows, closeouts=closeouts, reference_date=reference_date)
    return {
        "schema_version": "1.0",
        "mode": "shadow_only",
        "generated_at_utc": now_utc(),
        "source_paths": {
            "signals_json": str(signals_json),
            "closeout_jsonl": str(closeout_jsonl),
        },
        "summary": summarize(rows, reference_date=reference_date),
        "rows": rows,
    }


def run_weatherbot_integration_closeout(
    *,
    signals_json: Path = SOURCE_SIGNALS_JSON,
    closeout_jsonl: Path = SOURCE_CLOSEOUT_JSONL,
    reference_date: Optional[str] = None,
) -> dict[str, Any]:
    payload = build_payload(
        signals_json=signals_json,
        closeout_jsonl=closeout_jsonl,
        reference_date=reference_date,
    )
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_weatherbot_integration_closeout()
    summary = payload["summary"]
    print(
        "weatherbot_closeout "
        f"unique={summary['unique_signals']} closed={summary['closed_unique']} "
        f"pending_not_due={summary['pending_not_due']} json={OUTPUT_JSON}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
