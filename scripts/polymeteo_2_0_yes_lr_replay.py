#!/usr/bin/env python3
"""YES LR closeout and replay scoreboard.

This report closes the YES ladder history against weather facts and turns the
raw radar into learnable outcomes:

* YES_LR_win: a clean YES LR candidate won.
* YES_LR_late: the bucket won, but the setup was blocked/watch-only.
* YES_LR_trap: a clean YES LR candidate lost.
* YES_LR_source_conflict: the row had source-parity risk.
* YES_LR_no_trade_correct: a blocked/watch-only row lost.

It is shadow-only. It does not place orders and does not change live strength.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.strategy_row_normalization import normalize_bucket_c, normalize_icao, normalize_local_date  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402


HISTORY_JSONL = BASE_DIR / "data" / "polymeteo_2_0_yes_ladder_candidates_history.jsonl"
CLOSEOUT_JSONL = BASE_DIR / "data" / "source_closeout_audit.jsonl"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_yes_lr_replay.json"
OUTPUT_CSV = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_yes_lr_replay.csv"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_yes_lr_replay.md"

RISK_UNIT = 100.0
SOURCE_CONFLICT_FLAGS = {
    "source_conflict",
    "market_wu_conflict",
    "raw_wu_conflict",
    "major_source_or_bucket_block",
    "blocked_by_source_mismatch",
}
YES_ACTIONS = {"YES_ladder_hot", "YES_next_bucket_breakout", "YES_value_watch"}
BREAKOUT_ACTIONS = {"YES_ladder_hot", "YES_next_bucket_breakout"}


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
    if 1.0 < parsed <= 100.0:
        parsed /= 100.0
    if parsed < 0.0 or parsed > 1.0:
        return None
    return parsed


def round_half_up(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return int(math.floor(parsed + 0.5))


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


def flags_from(row: Mapping[str, Any]) -> set[str]:
    flags: set[str] = set()
    for key in ("flags", "blockers", "caution", "risk_flags", "warning_flags"):
        raw = row.get(key)
        if isinstance(raw, str):
            flags.update(part.strip() for part in raw.replace(";", ",").split(",") if part.strip())
        elif isinstance(raw, Iterable) and not isinstance(raw, (bytes, Mapping)):
            flags.update(str(part).strip() for part in raw if str(part).strip())
    return flags


def closeout_final(row: Mapping[str, Any]) -> bool:
    if row.get("has_day_max") is False or safe_float(row.get("day_max")) is None:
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


def infer_state(row: Mapping[str, Any]) -> str:
    state = str(row.get("yes_lr_state") or "").strip()
    if state:
        return state
    if row.get("future_micro_candidate") is True:
        return "YES_HOT"
    if str(row.get("operator_bucket") or "") == "YES_BLOCKED" or row.get("blockers"):
        return "YES_BLOCKED"
    action = str(row.get("action") or row.get("v2_action") or "")
    if action == "YES_ladder_hot":
        return "YES_HOT"
    if action == "YES_next_bucket_breakout":
        return "YES_NEXT"
    return "YES_WATCH"


def clean_trade_candidate(row: Mapping[str, Any]) -> bool:
    state = infer_state(row)
    action = str(row.get("action") or row.get("v2_action") or "")
    if flags_from(row) & SOURCE_CONFLICT_FLAGS:
        return False
    if row.get("blockers"):
        return False
    return state in {"YES_HOT", "YES_NEXT"} and action in BREAKOUT_ACTIONS


def setup_key(row: Mapping[str, Any]) -> tuple[str, str, str, str]:
    bucket = normalize_bucket_c(row)
    return (
        normalize_icao(row),
        normalize_local_date(row),
        str(bucket if bucket is not None else ""),
        str(row.get("action") or row.get("v2_action") or ""),
    )


def settlement_yes(row: Mapping[str, Any], closeout: Optional[Mapping[str, Any]]) -> Optional[bool]:
    if not closeout or not closeout_final(closeout):
        return None
    bucket = normalize_bucket_c(row)
    fact_bucket = round_half_up(closeout.get("day_max"))
    if bucket is None or fact_bucket is None:
        return None
    # YES LR rows currently describe exact-degree bucket candidates. Upper-tail
    # market labels are not reliably preserved in the history yet, so this
    # intentionally uses exact-bucket settlement and records the limitation in
    # the report metadata.
    return fact_bucket == bucket


def yes_pnl(price: Any, yes_won: bool, *, risk_unit: float = RISK_UNIT) -> Optional[float]:
    parsed = probability(price)
    if parsed is None or parsed <= 0.0 or parsed >= 1.0:
        return None
    if yes_won:
        return round((risk_unit / parsed) - risk_unit, 2)
    return -risk_unit


def classify(row: Mapping[str, Any], yes: Optional[bool]) -> str:
    if flags_from(row) & SOURCE_CONFLICT_FLAGS:
        return "YES_LR_source_conflict"
    if yes is None:
        return "YES_LR_pending"
    if yes:
        return "YES_LR_win" if clean_trade_candidate(row) else "YES_LR_late"
    return "YES_LR_trap" if clean_trade_candidate(row) else "YES_LR_no_trade_correct"


def enrich_rows(
    history_rows: Sequence[Mapping[str, Any]],
    closeouts: Mapping[tuple[str, str], Mapping[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    first_seen: set[tuple[str, str, str, str]] = set()
    sorted_history = sorted(history_rows, key=lambda row: str(row.get("generated_at_utc") or ""))
    for row in sorted_history:
        action = str(row.get("action") or row.get("v2_action") or "")
        if action not in YES_ACTIONS:
            continue
        key = setup_key(row)
        closeout = closeouts.get((key[0], key[1]))
        yes = settlement_yes(row, closeout)
        result = classify(row, yes)
        pnl = yes_pnl(row.get("market_probability"), bool(yes)) if yes is not None else None
        is_first = key not in first_seen
        first_seen.add(key)
        item = dict(row)
        item.update(
            {
                "setup_key": "|".join(key),
                "is_first_seen_setup": is_first,
                "closeout_available": bool(closeout and closeout_final(closeout)),
                "weather_fact_max_c": safe_float((closeout or {}).get("day_max")) if closeout else None,
                "weather_fact_bucket_c": round_half_up((closeout or {}).get("day_max")) if closeout else None,
                "settlement_yes": yes,
                "yes_lr_replay_result": result,
                "yes_lr_state_inferred": infer_state(row),
                "clean_trade_candidate": clean_trade_candidate(row),
                "fantasy_yes_pnl_per_100": pnl,
            }
        )
        rows.append(item)
    return rows


def _first_seen_rows(rows: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [row for row in rows if row.get("is_first_seen_setup")]


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    first_rows = _first_seen_rows(rows)
    closed_first = [row for row in first_rows if row.get("settlement_yes") is not None]
    trade_first = [row for row in closed_first if row.get("clean_trade_candidate")]
    no_trade_first = [row for row in closed_first if not row.get("clean_trade_candidate")]
    pnl_values = [safe_float(row.get("fantasy_yes_pnl_per_100")) or 0.0 for row in trade_first]
    no_trade_saved = sum(1 for row in no_trade_first if row.get("yes_lr_replay_result") == "YES_LR_no_trade_correct")
    missed_winners = sum(1 for row in no_trade_first if row.get("yes_lr_replay_result") == "YES_LR_late")
    return {
        "history_rows": len(rows),
        "unique_setups": len(first_rows),
        "closed_unique_setups": len(closed_first),
        "pending_unique_setups": len(first_rows) - len(closed_first),
        "result_counts_all_rows": dict(Counter(str(row.get("yes_lr_replay_result")) for row in rows)),
        "result_counts_unique_setups": dict(Counter(str(row.get("yes_lr_replay_result")) for row in first_rows)),
        "state_counts_unique_setups": dict(Counter(str(row.get("yes_lr_state_inferred")) for row in first_rows)),
        "action_counts_unique_setups": dict(Counter(str(row.get("action") or row.get("v2_action")) for row in first_rows)),
        "clean_trade_closed_setups": len(trade_first),
        "clean_trade_pnl_per_100_total": round(sum(pnl_values), 2),
        "clean_trade_wins": sum(1 for row in trade_first if row.get("settlement_yes") is True),
        "clean_trade_losses": sum(1 for row in trade_first if row.get("settlement_yes") is False),
        "no_trade_correct": no_trade_saved,
        "missed_winners": missed_winners,
        "by_city": summarize_by_city(first_rows)[:20],
    }


def summarize_by_city(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "unique_setups": 0,
            "closed": 0,
            "wins": 0,
            "traps": 0,
            "source_conflicts": 0,
            "no_trade_correct": 0,
            "missed_winners": 0,
            "clean_trade_pnl_per_100": 0.0,
        }
    )
    for row in rows:
        city = str(row.get("city") or row.get("icao") or "unknown")
        item = buckets[city]
        item["unique_setups"] += 1
        if row.get("settlement_yes") is not None:
            item["closed"] += 1
        result = str(row.get("yes_lr_replay_result") or "")
        if result == "YES_LR_win":
            item["wins"] += 1
        elif result == "YES_LR_trap":
            item["traps"] += 1
        elif result == "YES_LR_source_conflict":
            item["source_conflicts"] += 1
        elif result == "YES_LR_no_trade_correct":
            item["no_trade_correct"] += 1
        elif result == "YES_LR_late":
            item["missed_winners"] += 1
        if row.get("clean_trade_candidate") and row.get("settlement_yes") is not None:
            item["clean_trade_pnl_per_100"] += safe_float(row.get("fantasy_yes_pnl_per_100")) or 0.0
    output: list[dict[str, Any]] = []
    for city, values in buckets.items():
        values["city"] = city
        values["clean_trade_pnl_per_100"] = round(values["clean_trade_pnl_per_100"], 2)
        output.append(values)
    return sorted(output, key=lambda item: (item["closed"], item["unique_setups"]), reverse=True)


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    fields = [
        "generated_at_utc",
        "icao",
        "city",
        "local_date",
        "bucket_c",
        "action",
        "yes_lr_state_inferred",
        "market_probability",
        "model_probability",
        "edge_pp",
        "closeout_available",
        "weather_fact_max_c",
        "weather_fact_bucket_c",
        "settlement_yes",
        "yes_lr_replay_result",
        "clean_trade_candidate",
        "fantasy_yes_pnl_per_100",
        "is_first_seen_setup",
        "setup_key",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    first_closed = [
        row for row in rows if row.get("is_first_seen_setup") and row.get("settlement_yes") is not None
    ]
    lines = [
        "# Polymeteo 2.0 YES LR Replay",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Shadow-only replay. No live trades and no live decision changes.",
        "",
        "## Summary",
        "",
        f"- History rows: **{summary.get('history_rows')}**",
        f"- Unique setups: **{summary.get('unique_setups')}**",
        f"- Closed unique setups: **{summary.get('closed_unique_setups')}**",
        f"- Pending unique setups: **{summary.get('pending_unique_setups')}**",
        f"- Results: `{summary.get('result_counts_unique_setups')}`",
        f"- States: `{summary.get('state_counts_unique_setups')}`",
        f"- Clean trade closed setups: **{summary.get('clean_trade_closed_setups')}**",
        f"- Clean trade PnL per $100: **{summary.get('clean_trade_pnl_per_100_total')}**",
        f"- Correct no-trades: **{summary.get('no_trade_correct')}**",
        f"- Missed winners: **{summary.get('missed_winners')}**",
        "",
        "## City Summary",
        "",
        "| City | Closed | Setups | Wins | Traps | No-trade correct | Missed winners | Source conflicts | PnL/100 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in summary.get("by_city") or []:
        lines.append(
            f"| {row.get('city')} | {row.get('closed')} | {row.get('unique_setups')} | "
            f"{row.get('wins')} | {row.get('traps')} | {row.get('no_trade_correct')} | "
            f"{row.get('missed_winners')} | {row.get('source_conflicts')} | "
            f"{row.get('clean_trade_pnl_per_100')} |"
        )
    lines.extend(
        [
            "",
            "## Closed First-Seen Setups",
            "",
            "| Result | City | Date | Bucket | Action | State | Market | Fact | PnL/100 |",
            "|---|---|---:|---:|---|---|---:|---:|---:|",
        ]
    )
    for row in first_closed[:80]:
        price = probability(row.get("market_probability"))
        price_text = "n/a" if price is None else f"{price * 100.0:.1f}%"
        pnl = row.get("fantasy_yes_pnl_per_100")
        pnl_text = "n/a" if pnl is None else f"{float(pnl):.2f}"
        lines.append(
            f"| {row.get('yes_lr_replay_result')} | {row.get('city')} | {row.get('local_date')} | "
            f"{row.get('bucket_c')} | {row.get('action')} | {row.get('yes_lr_state_inferred')} | "
            f"{price_text} | {row.get('weather_fact_max_c')} | {pnl_text} |"
        )
    lines.extend(
        [
            "",
            "## Labels",
            "",
            "- `YES_LR_win`: clean breakout candidate won.",
            "- `YES_LR_late`: bucket won, but row was blocked/watch-only.",
            "- `YES_LR_trap`: clean breakout candidate lost.",
            "- `YES_LR_source_conflict`: source parity was unsafe.",
            "- `YES_LR_no_trade_correct`: blocked/watch-only row lost, so avoiding it was correct.",
            "",
            "Note: current history does not reliably preserve upper-tail market labels, so closeout is exact-bucket based.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def build_payload(
    *,
    history_jsonl: Path = HISTORY_JSONL,
    closeout_jsonl: Path = CLOSEOUT_JSONL,
) -> dict[str, Any]:
    history_rows = read_jsonl(history_jsonl)
    closeouts = closeout_index(read_jsonl(closeout_jsonl))
    rows = enrich_rows(history_rows, closeouts)
    return {
        "schema_version": "1.0",
        "mode": "shadow_only",
        "generated_at_utc": now_utc(),
        "source_paths": {
            "history_jsonl": str(history_jsonl),
            "closeout_jsonl": str(closeout_jsonl),
        },
        "method_notes": [
            "Deduplicated summary uses first seen row per icao/date/bucket/action.",
            "PnL is fantasy YES PnL per $100 risk at candidate market_probability.",
            "Upper-tail labels are not reliably preserved in current history; exact-bucket closeout is used.",
        ],
        "summary": summarize(rows),
        "rows": rows,
    }


def run_yes_lr_replay(
    *,
    history_jsonl: Path = HISTORY_JSONL,
    closeout_jsonl: Path = CLOSEOUT_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_csv: Path = OUTPUT_CSV,
    output_md: Path = OUTPUT_MD,
) -> dict[str, Any]:
    payload = build_payload(history_jsonl=history_jsonl, closeout_jsonl=closeout_jsonl)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    write_csv(output_csv, payload["rows"])
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_yes_lr_replay()
    summary = payload["summary"]
    print(
        "yes_lr_replay "
        f"unique={summary['unique_setups']} "
        f"closed={summary['closed_unique_setups']} "
        f"clean_trade_pnl_per_100={summary['clean_trade_pnl_per_100_total']} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
