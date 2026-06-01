#!/usr/bin/env python3
"""Money-promotion audit for printed_bucket_market_lag_v2.

Read-only bridge from helicopter evidence to operator review. This report does
not enable live trading, change limits, or send orders. It answers which
printed bucket v2 pairs are clean enough to prepare for tiny manual-money
review, and which still need rehearsal/source repair.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PROMOTION_GATE_JSON = ANALYSIS_DIR / "weather_core_helicopter_promotion_gate.json"
SOURCE_PASSPORT_JSON = ANALYSIS_DIR / "source_passport_backfill.json"
HARD_SOURCE_JSON = ANALYSIS_DIR / "thermal_core_hard_source_drilldown.json"
OUTPUT_JSON = ANALYSIS_DIR / "printed_bucket_market_lag_v2_money_promotion_audit.json"
OUTPUT_MD = ANALYSIS_DIR / "printed_bucket_market_lag_v2_money_promotion_audit.md"
OUTPUT_CSV = ANALYSIS_DIR / "printed_bucket_market_lag_v2_money_promotion_audit.csv"

TARGET_STRATEGY = "printed_bucket_market_lag_v2"
TARGET_SIDE = "YES"
ALLOWED_SOURCE_GRADES = {"A", "B"}
MONEY_REVIEW_ENTRY_CAP = 0.18
EXTENDED_REVIEW_ENTRY_CAP = 0.25
MIN_PAIR_PNL_USD = 1.0
MIN_WIN_RATE = 1.0
MIN_PRIMARY_BUYABLE = 1


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def source_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icao") or "").upper()
        if icao:
            out[icao] = row
    return out


def hard_source_icaos(payload: Mapping[str, Any]) -> set[str]:
    summary = payload.get("summary")
    if isinstance(summary, Mapping):
        return {str(item).upper() for item in summary.get("hard_source_icaos") or [] if item}
    return set()


def row_blockers(row: Mapping[str, Any], source: Mapping[str, Any] | None, hard_icaos: set[str]) -> list[str]:
    blockers: list[str] = []
    icao = str(row.get("icao") or "").upper()
    strategy = str(row.get("strategy") or "")
    side = str(row.get("side") or "").upper()
    source_grade = str((source or {}).get("source_grade") or "").upper()
    settlement_status = str((source or {}).get("settlement_match_status") or "")
    source_status = str((source or {}).get("source_status") or "")
    best_entry = safe_float(row.get("best_entry"))
    win_rate = safe_float(row.get("win_rate"))
    pnl = safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0
    losses = safe_int(row.get("losses_or_flat"))
    primary = safe_int(row.get("primary_buyable"))

    if strategy != TARGET_STRATEGY:
        blockers.append("not_printed_bucket_market_lag_v2")
    if side != TARGET_SIDE:
        blockers.append(f"not_yes_side:{side or 'missing'}")
    if row.get("verdict") != "paper_live_rehearsal":
        blockers.append(f"not_paper_live_rehearsal:{row.get('verdict') or 'missing'}")
    if icao in hard_icaos:
        blockers.append("hard_source_live_blocked")
    if not source:
        blockers.append("missing_source_passport")
    else:
        if source_grade not in ALLOWED_SOURCE_GRADES:
            blockers.append(f"source_grade_not_allowed:{source_grade or 'missing'}")
        if settlement_status != "match":
            blockers.append(f"settlement_not_matched:{settlement_status or 'missing'}")
        if source_status != "contract_ok":
            blockers.append(f"source_contract_not_ok:{source_status or 'missing'}")
    if primary < MIN_PRIMARY_BUYABLE:
        blockers.append(f"primary_buyable_too_low:{primary}<{MIN_PRIMARY_BUYABLE}")
    if win_rate is None:
        blockers.append("missing_win_rate")
    elif win_rate < MIN_WIN_RATE:
        blockers.append(f"win_rate_below_1_0:{win_rate}")
    if losses > 0:
        blockers.append(f"has_losses_or_flat:{losses}")
    if pnl < MIN_PAIR_PNL_USD:
        blockers.append(f"paper_pnl_too_small:{pnl:.4f}<{MIN_PAIR_PNL_USD:.2f}")
    if best_entry is None:
        blockers.append("missing_best_entry")
    elif best_entry > EXTENDED_REVIEW_ENTRY_CAP:
        blockers.append(f"best_entry_above_extended_cap:{best_entry:.4f}>{EXTENDED_REVIEW_ENTRY_CAP:.2f}")
    return blockers


def classify(row: Mapping[str, Any], source: Mapping[str, Any] | None, hard_icaos: set[str]) -> dict[str, Any]:
    blockers = row_blockers(row, source, hard_icaos)
    best_entry = safe_float(row.get("best_entry"))

    if blockers:
        verdict = "blocked_for_money"
        next_action = "repair blockers before money review"
    elif best_entry is not None and best_entry <= MONEY_REVIEW_ENTRY_CAP:
        verdict = "manual_money_candidate"
        next_action = "prepare manual $1 review package; still no automatic real-money permission"
    elif best_entry is not None and best_entry <= EXTENDED_REVIEW_ENTRY_CAP:
        verdict = "extended_manual_review"
        next_action = "operator review only; price is wider than main money cap"
    else:
        verdict = "paper_live_rehearsal"
        next_action = "continue rehearsal evidence"

    return {
        "verdict": verdict,
        "next_action": next_action,
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "sample_bucket_c": row.get("sample_bucket_c"),
        "primary_buyable": row.get("primary_buyable"),
        "watch_buyable": row.get("watch_buyable"),
        "wins": row.get("wins"),
        "losses_or_flat": row.get("losses_or_flat"),
        "win_rate": row.get("win_rate"),
        "paper_pnl_usd": row.get("paper_pnl_usd"),
        "best_entry": row.get("best_entry"),
        "max_pnl_usd": row.get("max_pnl_usd"),
        "source_grade": (source or {}).get("source_grade"),
        "source_status": (source or {}).get("source_status"),
        "settlement_match_status": (source or {}).get("settlement_match_status"),
        "settlement_source_family": (source or {}).get("settlement_source_family"),
        "settlement_station": (source or {}).get("settlement_station"),
        "hard_source_live_blocked": str(row.get("icao") or "").upper() in hard_icaos,
        "blockers": blockers,
    }


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_verdict = Counter(str(row.get("verdict")) for row in rows)
    by_blocker = Counter(blocker for row in rows for blocker in row.get("blockers") or [])
    money = [row for row in rows if row.get("verdict") == "manual_money_candidate"]
    extended = [row for row in rows if row.get("verdict") == "extended_manual_review"]
    return {
        "rows": len(rows),
        "manual_money_candidates": len(money),
        "extended_manual_review": len(extended),
        "paper_live_rehearsal": by_verdict.get("paper_live_rehearsal", 0),
        "blocked_for_money": by_verdict.get("blocked_for_money", 0),
        "by_verdict": dict(by_verdict),
        "top_blockers": dict(by_blocker.most_common(12)),
        "money_candidate_icaos": [str(row.get("icao")) for row in money],
        "extended_review_icaos": [str(row.get("icao")) for row in extended],
    }


def build_payload(
    *,
    promotion_gate_json: Path = PROMOTION_GATE_JSON,
    source_passport_json: Path = SOURCE_PASSPORT_JSON,
    hard_source_json: Path = HARD_SOURCE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    promotion_gate = read_json(promotion_gate_json)
    source_map = source_by_icao(read_json(source_passport_json))
    hard_icaos = hard_source_icaos(read_json(hard_source_json))

    rows = []
    for row in promotion_gate.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("strategy") or "") != TARGET_STRATEGY:
            continue
        if str(row.get("side") or "").upper() != TARGET_SIDE:
            continue
        icao = str(row.get("icao") or "").upper()
        rows.append(classify(row, source_map.get(icao), hard_icaos))

    rows.sort(
        key=lambda row: (
            row.get("verdict") != "manual_money_candidate",
            row.get("verdict") != "extended_manual_review",
            -(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0),
            str(row.get("icao") or ""),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "printed_bucket_market_lag_v2_money_promotion_audit",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(rows),
        "thresholds": {
            "target_strategy": TARGET_STRATEGY,
            "target_side": TARGET_SIDE,
            "allowed_source_grades": sorted(ALLOWED_SOURCE_GRADES),
            "money_review_entry_cap": MONEY_REVIEW_ENTRY_CAP,
            "extended_review_entry_cap": EXTENDED_REVIEW_ENTRY_CAP,
            "min_pair_pnl_usd": MIN_PAIR_PNL_USD,
            "min_win_rate": MIN_WIN_RATE,
            "min_primary_buyable": MIN_PRIMARY_BUYABLE,
        },
        "rows": rows,
        "source_paths": {
            "promotion_gate_json": str(promotion_gate_json),
            "source_passport_json": str(source_passport_json),
            "hard_source_json": str(hard_source_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Printed Bucket Market Lag v2 Money Promotion Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only audit**. No real orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Manual money candidates: **{summary.get('manual_money_candidates')}**",
        f"- Extended manual review: **{summary.get('extended_manual_review')}**",
        f"- Blocked for money: **{summary.get('blocked_for_money')}**",
        f"- Top blockers: `{summary.get('top_blockers')}`",
        "",
        "| Verdict | ICAO | City | Bucket | Best entry | PnL | Win rate | Source | Blockers | Next action |",
        "|---|---:|---|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = ", ".join(str(item) for item in row.get("blockers") or []) or "—"
        lines.append(
            "| {verdict} | `{icao}` | {city} | {bucket} | {entry} | {pnl} | {win_rate} | {source} | {blockers} | {next_action} |".format(
                verdict=row.get("verdict"),
                icao=row.get("icao"),
                city=row.get("city") or "—",
                bucket=row.get("sample_bucket_c"),
                entry=row.get("best_entry"),
                pnl=row.get("paper_pnl_usd"),
                win_rate=row.get("win_rate"),
                source=row.get("source_grade") or "—",
                blockers=blockers,
                next_action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    rows = [row for row in payload.get("rows") or [] if isinstance(row, Mapping)]
    fields = [
        "verdict",
        "icao",
        "city",
        "strategy",
        "side",
        "sample_bucket_c",
        "best_entry",
        "paper_pnl_usd",
        "win_rate",
        "wins",
        "losses_or_flat",
        "source_grade",
        "source_status",
        "settlement_match_status",
        "hard_source_live_blocked",
        "blockers",
        "next_action",
    ]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) if field != "blockers" else ";".join(row.get("blockers") or []) for field in fields})


def run_printed_bucket_market_lag_v2_money_promotion_audit(
    *,
    promotion_gate_json: Path = PROMOTION_GATE_JSON,
    source_passport_json: Path = SOURCE_PASSPORT_JSON,
    hard_source_json: Path = HARD_SOURCE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        promotion_gate_json=promotion_gate_json,
        source_passport_json=source_passport_json,
        hard_source_json=hard_source_json,
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> None:
    payload = run_printed_bucket_market_lag_v2_money_promotion_audit()
    s = payload["summary"]
    print(
        "printed_bucket_market_lag_v2_money_promotion_audit "
        f"rows={s['rows']} manual_money={s['manual_money_candidates']} "
        f"extended={s['extended_manual_review']} blocked={s['blocked_for_money']}"
    )


if __name__ == "__main__":
    main()
