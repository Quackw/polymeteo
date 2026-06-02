#!/usr/bin/env python3
"""Survival board for pre-helicopter and watch evidence.

This is the "learn from misses" layer. It joins:

- weather_core_watch_evidence_queue: after-the-fact watch outcomes
- weather_core_pre_signal_evidence_journal: true pre-signal outcomes

and groups them by city + strategy + side. The goal is not to block trades
directly. The goal is to tell the rest of the system which shapes are learning,
which are promising, and which are producing too many dead signals.

Read-only: no orders, no live flags, no risk-limit changes.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
WATCH_QUEUE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"
PRE_SIGNAL_JSON = ANALYSIS_DIR / "weather_core_pre_signal_evidence_journal.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_core_signal_survival_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_core_signal_survival_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_core_signal_survival_board.csv"

PROMISING_MIN_TOTAL = 3
PROMISING_MIN_SURVIVAL = 0.45
TIGHTEN_MIN_TOTAL = 3
TIGHTEN_MAX_SURVIVAL = 0.20
TIGHTEN_MIN_DEAD_RATE = 0.60
FORWARD_BONUS = 25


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


def payload_rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("rows")
    return [row for row in rows if isinstance(row, Mapping)] if isinstance(rows, list) else []


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def group_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(row.get("icao") or "").upper(),
        str(row.get("strategy") or ""),
        str(row.get("side") or "").upper(),
    )


def normalize_watch_outcome(outcome: Any) -> str:
    text = str(outcome or "")
    if text == "helicopter":
        return "helicopter"
    if text == "died":
        return "died"
    if text in {"developing_or_partial", "pending_quote_path"}:
        return text
    return "unknown"


def normalize_pre_outcome(outcome: Any) -> str:
    text = str(outcome or "")
    if text == "proven_pre_helicopter":
        return "proven_pre_helicopter"
    if text == "died":
        return "died"
    if text in {"developing_or_partial", "pending_quote_path"}:
        return text
    return "unknown"


def best_source_grade(items: Sequence[Mapping[str, Any]]) -> str:
    grades = [str(row.get("source_grade") or "unknown").upper() for row in items]
    if not grades:
        return "unknown"
    rank = {"A": 0, "B": 1, "C": 2, "D": 3, "U": 4, "UNKNOWN": 5, "": 6}
    return sorted(grades, key=lambda grade: rank.get(grade, 9))[0]


def avg(values: Sequence[float]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def decision_for(row: Mapping[str, Any]) -> tuple[str, str]:
    total = int(row.get("total") or 0)
    survival_rate = safe_float(row.get("survival_rate"), 0.0) or 0.0
    dead_rate = safe_float(row.get("dead_rate"), 0.0) or 0.0
    forward_clean = int(row.get("forward_clean") or 0)
    source_grade = str(row.get("source_grade") or "unknown").upper()

    if forward_clean > 0:
        return "forward_quality_candidate", "has proven pre-signal evidence before repricing"
    if source_grade in {"D", "U", "UNKNOWN", ""}:
        return "shadow_learning_only", f"source grade {source_grade or 'unknown'} blocks money; keep simulation"
    if total >= PROMISING_MIN_TOTAL and survival_rate >= PROMISING_MIN_SURVIVAL:
        return "promote_watch_shape", "watch shape survives often enough to prioritize forward tracking"
    if total >= TIGHTEN_MIN_TOTAL and survival_rate <= TIGHTEN_MAX_SURVIVAL and dead_rate >= TIGHTEN_MIN_DEAD_RATE:
        return "tighten_or_deprioritize_shape", "too many dead signals versus helicopters"
    if total:
        return "keep_learning", "sample exists but is not decisive yet"
    return "no_evidence", "no scored evidence"


def score_for(row: Mapping[str, Any]) -> int:
    survival_rate = safe_float(row.get("survival_rate"), 0.0) or 0.0
    avg_move = safe_float(row.get("avg_move"), 0.0) or 0.0
    forward_clean = int(row.get("forward_clean") or 0)
    helicopters = int(row.get("helicopters") or 0)
    died = int(row.get("died") or 0)
    score = int(round(survival_rate * 100.0 + avg_move * 35.0 + helicopters * 4.0 - died * 3.0))
    if forward_clean:
        score += FORWARD_BONUS
    return max(score, 0)


def pair_label(row: Mapping[str, Any]) -> str:
    return "{icao}:{strategy}:{side}".format(
        icao=row.get("icao"),
        strategy=row.get("strategy"),
        side=row.get("side"),
    )


def build_payload(
    *,
    watch_queue_json: Path = WATCH_QUEUE_JSON,
    pre_signal_json: Path = PRE_SIGNAL_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    watch_rows = payload_rows(read_json(watch_queue_json))
    pre_rows = payload_rows(read_json(pre_signal_json))
    grouped: dict[tuple[str, str, str], dict[str, Any]] = defaultdict(
        lambda: {
            "watch_items": [],
            "pre_items": [],
            "watch_counts": Counter(),
            "pre_counts": Counter(),
        }
    )

    for row in watch_rows:
        key = group_key(row)
        if not key[0] or not key[1] or not key[2]:
            continue
        bucket = grouped[key]
        bucket["watch_items"].append(row)
        bucket["watch_counts"][normalize_watch_outcome(row.get("outcome"))] += 1

    for row in pre_rows:
        key = group_key(row)
        if not key[0] or not key[1] or not key[2]:
            continue
        bucket = grouped[key]
        bucket["pre_items"].append(row)
        bucket["pre_counts"][normalize_pre_outcome(row.get("outcome"))] += 1

    rows: list[dict[str, Any]] = []
    for (icao, strategy, side), data in sorted(grouped.items()):
        watch_counts: Counter[str] = data["watch_counts"]
        pre_counts: Counter[str] = data["pre_counts"]
        items = list(data["watch_items"]) + list(data["pre_items"])
        helicopters = int(watch_counts.get("helicopter", 0))
        forward_clean = int(pre_counts.get("proven_pre_helicopter", 0))
        died = int(watch_counts.get("died", 0) + pre_counts.get("died", 0))
        pending_or_developing = int(
            watch_counts.get("pending_quote_path", 0)
            + watch_counts.get("developing_or_partial", 0)
            + pre_counts.get("pending_quote_path", 0)
            + pre_counts.get("developing_or_partial", 0)
        )
        total = helicopters + forward_clean + died + pending_or_developing
        resolved = helicopters + forward_clean + died
        moves = [
            safe_float(row.get("move_from_entry_to_max"))
            for row in items
            if safe_float(row.get("move_from_entry_to_max")) is not None
        ]
        entries = [
            safe_float(row.get("entry_price_used"), safe_float(row.get("entry_price")))
            for row in items
            if safe_float(row.get("entry_price_used"), safe_float(row.get("entry_price"))) is not None
        ]
        payload = {
            "icao": icao,
            "city": next((row.get("city") for row in items if row.get("city")), None),
            "strategy": strategy,
            "side": side,
            "source_grade": best_source_grade(items),
            "total": total,
            "resolved": resolved,
            "helicopters": helicopters,
            "forward_clean": forward_clean,
            "died": died,
            "pending_or_developing": pending_or_developing,
            "survival_rate": round((helicopters + forward_clean) / resolved, 4) if resolved else 0.0,
            "dead_rate": round(died / resolved, 4) if resolved else 0.0,
            "avg_move": avg([float(item) for item in moves if item is not None]),
            "best_entry": min([float(item) for item in entries if item is not None], default=None),
            "watch_outcomes": dict(watch_counts),
            "pre_signal_outcomes": dict(pre_counts),
        }
        decision, reason = decision_for(payload)
        payload["quality_action"] = decision
        payload["quality_reason"] = reason
        payload["quality_score"] = score_for(payload)
        rows.append(payload)

    priority = {
        "forward_quality_candidate": 0,
        "promote_watch_shape": 1,
        "keep_learning": 2,
        "tighten_or_deprioritize_shape": 3,
        "shadow_learning_only": 4,
        "no_evidence": 5,
    }
    rows.sort(
        key=lambda row: (
            priority.get(str(row.get("quality_action")), 99),
            -int(row.get("quality_score") or 0),
            str(row.get("icao") or ""),
        )
    )
    by_action = Counter(str(row.get("quality_action")) for row in rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_core_signal_survival_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(rows),
            "by_quality_action": dict(by_action),
            "forward_quality_candidates": [pair_label(row) for row in rows if row.get("quality_action") == "forward_quality_candidate"],
            "promote_watch_shapes": [pair_label(row) for row in rows if row.get("quality_action") == "promote_watch_shape"],
            "tighten_shapes": [pair_label(row) for row in rows if row.get("quality_action") == "tighten_or_deprioritize_shape"],
            "forward_quality_candidate_icaos": sorted({str(row.get("icao")) for row in rows if row.get("quality_action") == "forward_quality_candidate"}),
            "promote_watch_shape_icaos": sorted({str(row.get("icao")) for row in rows if row.get("quality_action") == "promote_watch_shape"}),
            "tighten_shape_icaos": sorted({str(row.get("icao")) for row in rows if row.get("quality_action") == "tighten_or_deprioritize_shape"}),
            "top_learning": [
                {
                    "icao": row.get("icao"),
                    "strategy": row.get("strategy"),
                    "side": row.get("side"),
                    "score": row.get("quality_score"),
                    "action": row.get("quality_action"),
                    "survival_rate": row.get("survival_rate"),
                    "died": row.get("died"),
                    "helicopters": row.get("helicopters"),
                    "forward_clean": row.get("forward_clean"),
                }
                for row in rows[:10]
            ],
        },
        "rows": rows,
        "thresholds": {
            "promising_min_total": PROMISING_MIN_TOTAL,
            "promising_min_survival": PROMISING_MIN_SURVIVAL,
            "tighten_min_total": TIGHTEN_MIN_TOTAL,
            "tighten_max_survival": TIGHTEN_MAX_SURVIVAL,
            "tighten_min_dead_rate": TIGHTEN_MIN_DEAD_RATE,
        },
        "source_paths": {
            "watch_queue_json": str(watch_queue_json),
            "pre_signal_json": str(pre_signal_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Core Signal Survival Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only learning board**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Actions: `{s.get('by_quality_action')}`",
        f"- Forward candidates: `{s.get('forward_quality_candidates')}`",
        f"- Promote watch shapes: `{s.get('promote_watch_shapes')}`",
        f"- Tighten shapes: `{s.get('tighten_shapes')}`",
        "",
        "| Action | Score | ICAO | Strategy | Side | Survival | Dead | Heli | Forward | Pending | Reason |",
        "|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {action} | {score} | `{icao}` | {strategy} | {side} | {survival:.1f}% | {dead:.1f}% | {heli} | {forward} | {pending} | {reason} |".format(
                action=row.get("quality_action"),
                score=row.get("quality_score"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                survival=(safe_float(row.get("survival_rate"), 0.0) or 0.0) * 100.0,
                dead=(safe_float(row.get("dead_rate"), 0.0) or 0.0) * 100.0,
                heli=row.get("helicopters"),
                forward=row.get("forward_clean"),
                pending=row.get("pending_or_developing"),
                reason=row.get("quality_reason"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "quality_action",
    "quality_score",
    "icao",
    "city",
    "strategy",
    "side",
    "source_grade",
    "total",
    "resolved",
    "helicopters",
    "forward_clean",
    "died",
    "pending_or_developing",
    "survival_rate",
    "dead_rate",
    "avg_move",
    "best_entry",
    "quality_reason",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_weather_core_signal_survival_board(
    *,
    watch_queue_json: Path = WATCH_QUEUE_JSON,
    pre_signal_json: Path = PRE_SIGNAL_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(watch_queue_json=watch_queue_json, pre_signal_json=pre_signal_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> None:
    payload = run_weather_core_signal_survival_board()
    s = payload["summary"]
    print(
        "weather_core_signal_survival_board "
        f"rows={s['rows']} "
        f"forward={s['forward_quality_candidates']} "
        f"promote={s['promote_watch_shapes']} "
        f"tighten={s['tighten_shapes']}"
    )


if __name__ == "__main__":
    main()
