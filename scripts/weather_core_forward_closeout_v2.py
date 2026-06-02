#!/usr/bin/env python3
"""Forward-closeout v2 for weather-core money promotion.

This read-only audit explains whether a promotion candidate had a usable
forward signal before the helicopter move, or whether the signal was missing,
late/after-fact, or blocked by quote/source/ladder quality.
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
LADDER_JSON = ANALYSIS_DIR / "weather_core_money_promotion_ladder.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
PRE_SIGNAL_JOURNAL_JSON = ANALYSIS_DIR / "weather_core_pre_signal_evidence_journal.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_core_forward_closeout_v2.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_core_forward_closeout_v2.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_core_forward_closeout_v2.csv"

FORWARD_VERDICT = "pre_helicopter_rehearsal_candidate"
FORWARD_PRIORITY = "urgent"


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


def pair_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def pre_lookup(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        key = pair_key(row)
        current = out.get(key)
        if current is None or (safe_float(row.get("score"), 0.0) or 0.0) > (safe_float(current.get("score"), 0.0) or 0.0):
            out[key] = row
    return out


def proven_pre_signal_lookup(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        if str(row.get("outcome") or "") != "proven_pre_helicopter":
            continue
        key = pair_key(row)
        current = out.get(key)
        current_move = safe_float((current or {}).get("move_from_entry_to_max"), 0.0) or 0.0
        row_move = safe_float(row.get("move_from_entry_to_max"), 0.0) or 0.0
        if current is None or row_move > current_move:
            out[key] = row
    return out


def classify_forward(row: Mapping[str, Any], pre: Mapping[str, Any] | None) -> tuple[str, list[str], str]:
    blockers = list(row.get("evidence_blockers") or [])
    if blockers:
        return "evidence_blocked", blockers, "repair evidence/source/price before forward promotion"
    if not pre:
        return "missing_forward_signal", ["missing_current_pre_helicopter_signal"], "keep collecting live pre-signals before auto"

    pre_blockers = [str(item) for item in pre.get("blockers") or []]
    verdict = str(pre.get("verdict") or "")
    priority = str(pre.get("priority") or "")
    if any(item.startswith("after_fact_price") for item in pre_blockers):
        return "late_after_fact", pre_blockers, "signal arrived after price already repriced; use for learning only"
    if verdict == FORWARD_VERDICT and priority == FORWARD_PRIORITY and not pre_blockers:
        return "forward_clean", [], "candidate may be considered by auto_micro gate"
    if verdict == FORWARD_VERDICT:
        return "forward_blocked", pre_blockers, "pre-signal exists but blockers must clear first"
    return "not_forward_candidate", [f"pre_verdict:{verdict or 'missing'}", f"pre_priority:{priority or 'missing'}", *pre_blockers], "not a forward entry yet"


def build_row(row: Mapping[str, Any], pre: Mapping[str, Any] | None) -> dict[str, Any]:
    status, blockers, next_action = classify_forward(row, pre)
    return {
        "status": status,
        "next_action": next_action,
        "icao": row.get("icao"),
        "city": row.get("city"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "bucket": row.get("sample_bucket_c"),
        "ladder": row.get("ladder"),
        "score": row.get("score"),
        "best_entry": row.get("best_entry"),
        "paper_pnl_usd": row.get("paper_pnl_usd"),
        "source_grade": row.get("source_grade"),
        "pre_verdict": (pre or {}).get("verdict"),
        "pre_priority": (pre or {}).get("priority"),
        "pre_score": (pre or {}).get("score"),
        "pre_price": (pre or {}).get("current_price"),
        "pre_recent_move": (pre or {}).get("recent_move"),
        "pre_quote_age_minutes": (pre or {}).get("quote_age_minutes"),
        "blockers": blockers,
    }


def build_evidence_row(row: Mapping[str, Any], ladder_row: Mapping[str, Any] | None = None) -> dict[str, Any]:
    ladder_blockers = list((ladder_row or {}).get("blockers") or (ladder_row or {}).get("evidence_blockers") or [])
    return {
        "status": "forward_clean_evidence",
        "next_action": "counts for signal quality; money still requires ladder/source/price gates",
        "icao": row.get("icao"),
        "city": row.get("city") or (ladder_row or {}).get("city"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "bucket": row.get("bucket_c") or (ladder_row or {}).get("sample_bucket_c"),
        "ladder": (ladder_row or {}).get("ladder") or "signal_evidence_only",
        "score": row.get("score") or (ladder_row or {}).get("score"),
        "best_entry": row.get("entry_price_used") or row.get("entry_price") or (ladder_row or {}).get("best_entry"),
        "paper_pnl_usd": (ladder_row or {}).get("paper_pnl_usd"),
        "source_grade": row.get("source_grade") or (ladder_row or {}).get("source_grade"),
        "pre_verdict": row.get("verdict"),
        "pre_priority": row.get("priority"),
        "pre_score": row.get("score"),
        "pre_price": row.get("entry_price_used") or row.get("entry_price"),
        "pre_recent_move": row.get("recent_move"),
        "pre_quote_age_minutes": row.get("quote_age_minutes"),
        "pre_max_future_price": row.get("max_future_price"),
        "pre_move_from_entry_to_max": row.get("move_from_entry_to_max"),
        "proved_before_move": row.get("proved_before_move"),
        "blockers": ladder_blockers,
    }


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_status = Counter(str(row.get("status")) for row in rows)
    by_strategy = Counter(str(row.get("strategy")) for row in rows)
    by_blocker = Counter(blocker for row in rows for blocker in row.get("blockers") or [])
    clean = [row for row in rows if row.get("status") == "forward_clean"]
    evidence_clean = [row for row in rows if row.get("status") == "forward_clean_evidence"]
    late = [row for row in rows if row.get("status") == "late_after_fact"]
    return {
        "rows": len(rows),
        "forward_clean": len(clean),
        "forward_clean_evidence": len(evidence_clean),
        "forward_quality_total": len(clean) + len(evidence_clean),
        "late_after_fact": len(late),
        "missing_forward_signal": by_status.get("missing_forward_signal", 0),
        "evidence_blocked": by_status.get("evidence_blocked", 0),
        "by_status": dict(by_status),
        "by_strategy": dict(by_strategy),
        "top_blockers": dict(by_blocker.most_common(12)),
        "top_forward_clean": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "score": row.get("score"),
                "pre_price": row.get("pre_price"),
            }
            for row in sorted(clean, key=lambda item: -(safe_int(item.get("score"))))[:5]
        ],
        "top_forward_clean_evidence": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "entry": row.get("best_entry"),
                "max": row.get("pre_max_future_price"),
                "move": row.get("pre_move_from_entry_to_max"),
                "ladder": row.get("ladder"),
            }
            for row in sorted(evidence_clean, key=lambda item: -(safe_float(item.get("pre_move_from_entry_to_max"), 0.0) or 0.0))[:5]
        ],
        "top_late_after_fact": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("bucket"),
                "pre_price": row.get("pre_price"),
            }
            for row in sorted(late, key=lambda item: -(safe_float(item.get("pre_price"), 0.0) or 0.0))[:5]
        ],
    }


def build_payload(
    *,
    ladder_json: Path = LADDER_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    pre_signal_journal_json: Path = PRE_SIGNAL_JOURNAL_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    ladder = read_json(ladder_json)
    pre_by_pair = pre_lookup(read_json(pre_helicopter_json))
    proven_by_pair = proven_pre_signal_lookup(read_json(pre_signal_journal_json))
    selected_ladders = {"manual_micro_ready", "auto_micro_ready", "paper_live_rehearsal"}
    ladder_by_pair: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    rows = []
    for row in ladder.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        ladder_by_pair[pair_key(row)] = row
        if str(row.get("ladder") or "") not in selected_ladders:
            continue
        rows.append(build_row(row, pre_by_pair.get(pair_key(row))))
    existing_keys = {pair_key(row) for row in rows}
    for key, row in proven_by_pair.items():
        if key in existing_keys:
            continue
        rows.append(build_evidence_row(row, ladder_by_pair.get(key)))
    rows.sort(
        key=lambda row: (
            row.get("status") != "forward_clean",
            row.get("status") != "forward_clean_evidence",
            row.get("status") != "late_after_fact",
            -(safe_int(row.get("score"))),
            str(row.get("icao")),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_core_forward_closeout_v2",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(rows),
        "rows": rows,
        "source_paths": {
            "ladder_json": str(ladder_json),
            "pre_helicopter_json": str(pre_helicopter_json),
            "pre_signal_journal_json": str(pre_signal_journal_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Core Forward Closeout v2",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only forward audit**. No real orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Forward clean: **{s.get('forward_clean')}**",
        f"- Forward clean evidence: **{s.get('forward_clean_evidence')}**",
        f"- Late / after-fact: **{s.get('late_after_fact')}**",
        f"- Missing forward signal: **{s.get('missing_forward_signal')}**",
        f"- Evidence blocked: **{s.get('evidence_blocked')}**",
        f"- Top blockers: `{s.get('top_blockers')}`",
        "",
        "| Status | ICAO | Strategy | Side | Bucket | Ladder | Score | Entry | PnL | Pre price | Blockers | Next action |",
        "|---|---:|---|---:|---:|---|---:|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = ", ".join(str(item) for item in row.get("blockers") or []) or "—"
        lines.append(
            "| {status} | `{icao}` | {strategy} | {side} | {bucket} | {ladder} | {score} | {entry} | {pnl} | {pre_price} | {blockers} | {next_action} |".format(
                status=row.get("status"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("bucket"),
                ladder=row.get("ladder"),
                score=row.get("score"),
                entry=row.get("best_entry"),
                pnl=row.get("paper_pnl_usd"),
                pre_price=row.get("pre_price"),
                blockers=blockers,
                next_action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    fields = [
        "status",
        "icao",
        "city",
        "strategy",
        "side",
        "bucket",
        "ladder",
        "score",
        "best_entry",
        "paper_pnl_usd",
        "pre_price",
        "pre_recent_move",
        "pre_quote_age_minutes",
        "blockers",
        "next_action",
    ]
    rows = [row for row in payload.get("rows") or [] if isinstance(row, Mapping)]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) if field != "blockers" else ";".join(row.get("blockers") or []) for field in fields})


def run_weather_core_forward_closeout_v2(
    *,
    ladder_json: Path = LADDER_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    pre_signal_journal_json: Path = PRE_SIGNAL_JOURNAL_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        ladder_json=ladder_json,
        pre_helicopter_json=pre_helicopter_json,
        pre_signal_journal_json=pre_signal_journal_json,
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> None:
    payload = run_weather_core_forward_closeout_v2()
    s = payload["summary"]
    print(
        "weather_core_forward_closeout_v2 "
        f"rows={s['rows']} clean={s['forward_clean']} evidence={s['forward_clean_evidence']} late={s['late_after_fact']} "
        f"missing={s['missing_forward_signal']} evidence_blocked={s['evidence_blocked']}"
    )


if __name__ == "__main__":
    main()
