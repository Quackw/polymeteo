#!/usr/bin/env python3
"""Noise filter board for printed_bucket_market_lag_v2.

The strategy is powerful, but it also creates many dead learning signals. This
board does not trade or block live directly. It splits the v2 evidence by city
into clean allowlist candidates, noisy manual-review cases, and shapes that
should be tightened before any money discussion.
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
SURVIVAL_JSON = ANALYSIS_DIR / "weather_core_signal_survival_board.json"
MONEY_LADDER_JSON = ANALYSIS_DIR / "weather_core_money_promotion_ladder.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
MONEY_ACTION_JSON = ANALYSIS_DIR / "money_promotion_action_board.json"
PRINTED_AUDIT_JSON = ANALYSIS_DIR / "printed_bucket_market_lag_v2_money_promotion_audit.json"
OUTPUT_JSON = ANALYSIS_DIR / "printed_bucket_market_lag_v2_noise_filter_board.json"
OUTPUT_MD = ANALYSIS_DIR / "printed_bucket_market_lag_v2_noise_filter_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "printed_bucket_market_lag_v2_noise_filter_board.csv"

TARGET_STRATEGY = "printed_bucket_market_lag_v2"
TARGET_SIDE = "YES"
ALLOWLIST_MIN_HELICOPTERS = 3
ALLOWLIST_MIN_SURVIVAL = 0.45
TIGHTEN_MIN_RESOLVED = 3
TIGHTEN_DEAD_RATE = 0.60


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


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def is_target(row: Mapping[str, Any]) -> bool:
    return str(row.get("strategy") or "") == TARGET_STRATEGY and str(row.get("side") or "").upper() == TARGET_SIDE


def row_icao(row: Mapping[str, Any]) -> str:
    return str(row.get("icao") or "").upper()


def map_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        if is_target(row):
            icao = row_icao(row)
            if icao:
                out[icao] = row
    return out


def ladder_counts(payload: Mapping[str, Any]) -> dict[str, Counter]:
    out: dict[str, Counter] = {}
    for row in rows(payload):
        if not is_target(row):
            continue
        icao = row_icao(row)
        if not icao:
            continue
        out.setdefault(icao, Counter())[str(row.get("ladder") or "unknown")] += 1
    return out


def action_counts(payload: Mapping[str, Any]) -> dict[str, Counter]:
    out: dict[str, Counter] = {}
    for row in rows(payload):
        if not is_target(row):
            continue
        icao = row_icao(row)
        if not icao:
            continue
        out.setdefault(icao, Counter())[str(row.get("action") or "unknown")] += 1
    return out


def audit_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out = {}
    for row in rows(payload):
        if not is_target(row):
            continue
        icao = row_icao(row)
        if icao and icao not in out:
            out[icao] = row
    return out


def current_pre_signal_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out = {}
    for row in rows(payload):
        if not is_target(row):
            continue
        icao = row_icao(row)
        if icao:
            out[icao] = row
    return out


def classify(row: Mapping[str, Any]) -> tuple[str, str, list[str]]:
    helicopters = safe_int(row.get("helicopters"))
    forward_clean = safe_int(row.get("forward_clean"))
    died = safe_int(row.get("died"))
    pending = safe_int(row.get("pending_or_developing"))
    resolved = safe_int(row.get("resolved"))
    survival_rate = safe_float(row.get("survival_rate"), 0.0) or 0.0
    dead_rate = safe_float(row.get("dead_rate"), 0.0) or 0.0
    source_grade = str(row.get("source_grade") or "unknown").upper()
    current_pre = bool(row.get("current_pre_signal"))
    manual_ready = safe_int(row.get("manual_micro_ready"))
    auto_ready = safe_int(row.get("auto_micro_ready"))
    blockers: list[str] = []

    if source_grade in {"D", "U", "UNKNOWN", ""}:
        blockers.append(f"weak_source_grade:{source_grade or 'unknown'}")
    if dead_rate >= TIGHTEN_DEAD_RATE and resolved >= TIGHTEN_MIN_RESOLVED:
        blockers.append("too_many_dead_signals")
    if forward_clean <= 0 and not current_pre:
        blockers.append("missing_current_or_proven_forward_signal")
    if pending > 0 and helicopters + forward_clean == 0:
        blockers.append("pending_without_survival_yet")
    if manual_ready <= 0 and auto_ready <= 0:
        blockers.append("no_ladder_money_readiness")

    if forward_clean > 0 or (current_pre and helicopters > 0 and survival_rate >= ALLOWLIST_MIN_SURVIVAL):
        if "too_many_dead_signals" in blockers or source_grade in {"D", "U", "UNKNOWN", ""}:
            return "manual_review_with_noise", "has forward/pre-signal evidence, but noise/source still needs operator review", blockers
        return "candidate_filter_allowlist", "has current or proven forward signal; prioritize strict follow-through", blockers

    if current_pre:
        return "watch_learning", "current pre-signal exists, but it still needs surviving quote-path confirmation", blockers

    if helicopters >= ALLOWLIST_MIN_HELICOPTERS and survival_rate >= ALLOWLIST_MIN_SURVIVAL and source_grade not in {"D", "U", "UNKNOWN", ""}:
        if blockers:
            return "manual_review_with_noise", "strong helicopter history, but not clean enough for money without current forward proof", blockers
        return "candidate_filter_allowlist", "repeated surviving shape; prioritize forward tracking", blockers

    if dead_rate >= TIGHTEN_DEAD_RATE and resolved >= TIGHTEN_MIN_RESOLVED:
        return "tighten_or_deprioritize", "resolved sample dies too often; tighten ladder/lift/weather confirmation", blockers

    if pending or helicopters:
        return "watch_learning", "not decisive yet; keep learning and quote-path capture", blockers

    return "noisy_or_empty", "no useful surviving evidence for this strategy/city yet", blockers


def quality_score(row: Mapping[str, Any]) -> int:
    survival_rate = safe_float(row.get("survival_rate"), 0.0) or 0.0
    dead_rate = safe_float(row.get("dead_rate"), 0.0) or 0.0
    avg_move = safe_float(row.get("avg_move"), 0.0) or 0.0
    score = 0
    score += safe_int(row.get("helicopters")) * 7
    score += safe_int(row.get("forward_clean")) * 25
    score += safe_int(row.get("manual_micro_ready")) * 18
    score += safe_int(row.get("auto_micro_ready")) * 30
    score += int(round(survival_rate * 80.0))
    score += int(round(avg_move * 35.0))
    score -= safe_int(row.get("died")) * 5
    score -= int(round(dead_rate * 20.0))
    if row.get("current_pre_signal"):
        score += 20
    return max(score, 0)


def build_payload(
    *,
    survival_json: Path = SURVIVAL_JSON,
    money_ladder_json: Path = MONEY_LADDER_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    money_action_json: Path = MONEY_ACTION_JSON,
    printed_audit_json: Path = PRINTED_AUDIT_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    survival = map_by_icao(read_json(survival_json))
    ladder = ladder_counts(read_json(money_ladder_json))
    actions = action_counts(read_json(money_action_json))
    current_pre = current_pre_signal_by_icao(read_json(pre_helicopter_json))
    audit = audit_by_icao(read_json(printed_audit_json))
    icaos = sorted(set(survival) | set(ladder) | set(actions) | set(current_pre) | set(audit))

    out_rows: list[dict[str, Any]] = []
    for icao in icaos:
        surv = survival.get(icao, {})
        counts = ladder.get(icao, Counter())
        action = actions.get(icao, Counter())
        audit_row = audit.get(icao, {})
        pre_row = current_pre.get(icao)
        row = {
            "icao": icao,
            "city": surv.get("city") or audit_row.get("city") or (pre_row or {}).get("city"),
            "strategy": TARGET_STRATEGY,
            "side": TARGET_SIDE,
            "source_grade": surv.get("source_grade") or audit_row.get("source_grade"),
            "total": surv.get("total", 0),
            "resolved": surv.get("resolved", 0),
            "helicopters": surv.get("helicopters", 0),
            "forward_clean": surv.get("forward_clean", 0),
            "died": surv.get("died", 0),
            "pending_or_developing": surv.get("pending_or_developing", 0),
            "survival_rate": surv.get("survival_rate", 0.0),
            "dead_rate": surv.get("dead_rate", 0.0),
            "avg_move": surv.get("avg_move"),
            "best_entry": surv.get("best_entry") if surv.get("best_entry") is not None else audit_row.get("best_entry"),
            "survival_action": surv.get("quality_action"),
            "survival_reason": surv.get("quality_reason"),
            "manual_micro_ready": counts.get("manual_micro_ready", 0),
            "auto_micro_ready": counts.get("auto_micro_ready", 0),
            "paper_live_rehearsal": counts.get("paper_live_rehearsal", 0),
            "blocked_ladder": counts.get("blocked", 0),
            "manual_package_review": action.get("manual_package_review", 0),
            "wait_forward_signal": action.get("wait_forward_signal", 0),
            "current_pre_signal": bool(pre_row),
            "current_pre_verdict": (pre_row or {}).get("verdict"),
            "current_pre_priority": (pre_row or {}).get("priority"),
            "current_pre_score": (pre_row or {}).get("score"),
            "promotion_audit_verdict": audit_row.get("verdict"),
            "audit_blockers": audit_row.get("blockers") or [],
            "money_allowed_by_this_report": False,
        }
        status, reason, blockers = classify(row)
        row["noise_filter_status"] = status
        row["noise_filter_reason"] = reason
        row["noise_filter_blockers"] = blockers
        row["noise_filter_score"] = quality_score(row)
        out_rows.append(row)

    order = {
        "candidate_filter_allowlist": 0,
        "manual_review_with_noise": 1,
        "watch_learning": 2,
        "tighten_or_deprioritize": 3,
        "noisy_or_empty": 4,
    }
    out_rows.sort(key=lambda row: (order.get(str(row.get("noise_filter_status")), 9), -safe_int(row.get("noise_filter_score")), str(row.get("icao"))))
    by_status = Counter(str(row.get("noise_filter_status")) for row in out_rows)
    by_blocker = Counter(blocker for row in out_rows for blocker in row.get("noise_filter_blockers") or [])
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "printed_bucket_market_lag_v2_noise_filter_board",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_noise_filter_status": dict(by_status),
            "allowlist_icaos": [row["icao"] for row in out_rows if row.get("noise_filter_status") == "candidate_filter_allowlist"],
            "manual_review_with_noise_icaos": [row["icao"] for row in out_rows if row.get("noise_filter_status") == "manual_review_with_noise"],
            "tighten_icaos": [row["icao"] for row in out_rows if row.get("noise_filter_status") == "tighten_or_deprioritize"],
            "current_pre_signal_icaos": [row["icao"] for row in out_rows if row.get("current_pre_signal")],
            "top_blockers": dict(by_blocker.most_common(10)),
            "top_segments": [
                {
                    "icao": row.get("icao"),
                    "status": row.get("noise_filter_status"),
                    "score": row.get("noise_filter_score"),
                    "helicopters": row.get("helicopters"),
                    "forward_clean": row.get("forward_clean"),
                    "died": row.get("died"),
                    "survival_rate": row.get("survival_rate"),
                    "blockers": row.get("noise_filter_blockers"),
                }
                for row in out_rows[:8]
            ],
            "money_allowed_by_this_report": False,
        },
        "thresholds": {
            "target_strategy": TARGET_STRATEGY,
            "target_side": TARGET_SIDE,
            "allowlist_min_helicopters": ALLOWLIST_MIN_HELICOPTERS,
            "allowlist_min_survival": ALLOWLIST_MIN_SURVIVAL,
            "tighten_min_resolved": TIGHTEN_MIN_RESOLVED,
            "tighten_dead_rate": TIGHTEN_DEAD_RATE,
        },
        "rows": out_rows,
        "source_paths": {
            "survival_json": str(survival_json),
            "money_ladder_json": str(money_ladder_json),
            "pre_helicopter_json": str(pre_helicopter_json),
            "money_action_json": str(money_action_json),
            "printed_audit_json": str(printed_audit_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Printed Bucket Market Lag v2 Noise Filter Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only strategy quality filter**. No orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Statuses: `{summary.get('by_noise_filter_status')}`",
        f"- Allowlist: `{summary.get('allowlist_icaos')}`",
        f"- Manual review with noise: `{summary.get('manual_review_with_noise_icaos')}`",
        f"- Tighten: `{summary.get('tighten_icaos')}`",
        f"- Current pre-signal: `{summary.get('current_pre_signal_icaos')}`",
        "",
        "| Status | Score | ICAO | Heli | Forward | Died | Survival | Manual | Current pre | Blockers |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {status} | {score} | `{icao}` | {heli} | {forward} | {died} | {survival:.1f}% | {manual} | {pre} | {blockers} |".format(
                status=row.get("noise_filter_status"),
                score=row.get("noise_filter_score"),
                icao=row.get("icao"),
                heli=row.get("helicopters"),
                forward=row.get("forward_clean"),
                died=row.get("died"),
                survival=(safe_float(row.get("survival_rate"), 0.0) or 0.0) * 100.0,
                manual=row.get("manual_micro_ready"),
                pre="yes" if row.get("current_pre_signal") else "no",
                blockers=", ".join(row.get("noise_filter_blockers") or []),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "noise_filter_status",
    "noise_filter_score",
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
    "manual_micro_ready",
    "auto_micro_ready",
    "paper_live_rehearsal",
    "blocked_ladder",
    "current_pre_signal",
    "current_pre_priority",
    "promotion_audit_verdict",
    "noise_filter_reason",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_printed_bucket_market_lag_v2_noise_filter_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> None:
    payload = run_printed_bucket_market_lag_v2_noise_filter_board()
    s = payload["summary"]
    print(
        "printed_bucket_market_lag_v2_noise_filter_board "
        f"rows={s['rows']} "
        f"statuses={s['by_noise_filter_status']} "
        f"allowlist={s['allowlist_icaos']} "
        f"tighten={s['tighten_icaos']}"
    )


if __name__ == "__main__":
    main()
