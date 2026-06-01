#!/usr/bin/env python3
"""Read-only money-promotion ladder for helicopter/rehearsal pairs.

This is the operator-facing ladder after the helicopter entry simulator and
promotion gate. It does not enable live trading, change risk limits, or send
orders. It ranks every paper-live rehearsal pair into:

- paper_live_rehearsal: keep training, no money yet
- manual_micro_ready: clean enough to prepare a manual $1 review package
- auto_micro_ready: clean evidence plus a current forward signal
- blocked: do not use for money until blockers are repaired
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
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_core_money_promotion_ladder.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_core_money_promotion_ladder.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_core_money_promotion_ladder.csv"

ALLOWED_SOURCE_GRADES = {"A", "B"}
MANUAL_ENTRY_CAP = 0.18
EXTENDED_ENTRY_CAP = 0.25
MIN_WIN_RATE = 1.0
MIN_PAIR_PNL_USD = 1.0
MIN_PRIMARY_BUYABLE = 1
AUTO_ALLOWED_PRE_VERDICTS = {"pre_helicopter_rehearsal_candidate"}
AUTO_ALLOWED_PRE_PRIORITIES = {"urgent"}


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
        if isinstance(row, Mapping):
            icao = str(row.get("icao") or "").upper()
            if icao:
                out[icao] = row
    return out


def hard_source_icaos(payload: Mapping[str, Any]) -> set[str]:
    summary = payload.get("summary")
    if not isinstance(summary, Mapping):
        return set()
    return {str(item).upper() for item in summary.get("hard_source_icaos") or [] if item}


def pre_signal_lookup(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        key = (
            str(row.get("icao") or "").upper(),
            str(row.get("strategy") or ""),
            str(row.get("side") or "").upper(),
        )
        current = out.get(key)
        if not current or (safe_float(row.get("score"), 0.0) or 0.0) > (safe_float(current.get("score"), 0.0) or 0.0):
            out[key] = row
    return out


def evidence_blockers(row: Mapping[str, Any], source: Mapping[str, Any] | None, hard_icaos: set[str]) -> list[str]:
    blockers: list[str] = []
    icao = str(row.get("icao") or "").upper()
    source_grade = str((source or {}).get("source_grade") or "").upper()
    settlement_status = str((source or {}).get("settlement_match_status") or "")
    source_status = str((source or {}).get("source_status") or "")
    best_entry = safe_float(row.get("best_entry"))
    pnl = safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0
    win_rate = safe_float(row.get("win_rate"))
    losses = safe_int(row.get("losses_or_flat"))
    primary = safe_int(row.get("primary_buyable"))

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
    elif best_entry > EXTENDED_ENTRY_CAP:
        blockers.append(f"best_entry_above_cap:{best_entry:.4f}>{EXTENDED_ENTRY_CAP:.2f}")
    return blockers


def forward_blockers(pre: Mapping[str, Any] | None) -> list[str]:
    blockers: list[str] = []
    if not pre:
        return ["missing_current_pre_helicopter_signal"]
    verdict = str(pre.get("verdict") or "")
    priority = str(pre.get("priority") or "")
    if verdict not in AUTO_ALLOWED_PRE_VERDICTS:
        blockers.append(f"pre_signal_not_rehearsal:{verdict or 'missing'}")
    if priority not in AUTO_ALLOWED_PRE_PRIORITIES:
        blockers.append(f"pre_signal_priority_not_urgent:{priority or 'missing'}")
    for blocker in pre.get("blockers") or []:
        blockers.append(f"pre_signal_blocker:{blocker}")
    return blockers


def score_row(row: Mapping[str, Any], pre: Mapping[str, Any] | None, blockers: Sequence[str]) -> int:
    score = 0
    pnl = safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0
    best_entry = safe_float(row.get("best_entry"))
    if row.get("verdict") == "paper_live_rehearsal":
        score += 30
    if not blockers:
        score += 25
    if best_entry is not None:
        if best_entry <= MANUAL_ENTRY_CAP:
            score += 20
        elif best_entry <= EXTENDED_ENTRY_CAP:
            score += 10
    score += min(int(pnl), 20)
    if pre:
        score += min(safe_int(pre.get("score")), 15)
    return min(score, 100)


def classify(row: Mapping[str, Any], source: Mapping[str, Any] | None, hard_icaos: set[str], pre: Mapping[str, Any] | None) -> dict[str, Any]:
    evidence = evidence_blockers(row, source, hard_icaos)
    forward = forward_blockers(pre)
    best_entry = safe_float(row.get("best_entry"))
    blockers = list(evidence)

    if evidence:
        ladder = "blocked"
        next_action = "repair evidence/source/price blockers before money review"
    elif not forward and best_entry is not None and best_entry <= MANUAL_ENTRY_CAP:
        ladder = "auto_micro_ready"
        next_action = "eligible for future $1 auto gate review; still requires explicit live wiring"
    elif best_entry is not None and best_entry <= MANUAL_ENTRY_CAP:
        ladder = "manual_micro_ready"
        next_action = "prepare manual $1 package; forward signal still needed for auto"
    else:
        ladder = "paper_live_rehearsal"
        next_action = "continue rehearsal; entry is wider than manual micro cap"

    if ladder != "auto_micro_ready":
        blockers.extend(forward)

    score = score_row(row, pre, evidence)
    return {
        "ladder": ladder,
        "score": score,
        "next_action": next_action,
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "sample_bucket_c": row.get("sample_bucket_c"),
        "best_entry": row.get("best_entry"),
        "paper_pnl_usd": row.get("paper_pnl_usd"),
        "win_rate": row.get("win_rate"),
        "wins": row.get("wins"),
        "losses_or_flat": row.get("losses_or_flat"),
        "primary_buyable": row.get("primary_buyable"),
        "source_grade": (source or {}).get("source_grade"),
        "settlement_match_status": (source or {}).get("settlement_match_status"),
        "hard_source_live_blocked": str(row.get("icao") or "").upper() in hard_icaos,
        "pre_signal_verdict": (pre or {}).get("verdict"),
        "pre_signal_priority": (pre or {}).get("priority"),
        "pre_signal_score": (pre or {}).get("score"),
        "evidence_blockers": evidence,
        "forward_blockers": forward,
        "blockers": blockers,
    }


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_ladder = Counter(str(row.get("ladder")) for row in rows)
    by_strategy = Counter(str(row.get("strategy")) for row in rows)
    by_blocker = Counter(blocker for row in rows for blocker in row.get("blockers") or [])
    top3 = sorted(rows, key=lambda row: (-(safe_int(row.get("score"))), str(row.get("icao"))))[:3]
    return {
        "rows": len(rows),
        "auto_micro_ready": by_ladder.get("auto_micro_ready", 0),
        "manual_micro_ready": by_ladder.get("manual_micro_ready", 0),
        "paper_live_rehearsal": by_ladder.get("paper_live_rehearsal", 0),
        "blocked": by_ladder.get("blocked", 0),
        "by_ladder": dict(by_ladder),
        "by_strategy": dict(by_strategy),
        "top_blockers": dict(by_blocker.most_common(12)),
        "top3": [
            {
                "icao": row.get("icao"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "bucket": row.get("sample_bucket_c"),
                "score": row.get("score"),
                "ladder": row.get("ladder"),
                "best_entry": row.get("best_entry"),
                "pnl": row.get("paper_pnl_usd"),
            }
            for row in top3
        ],
    }


def build_payload(
    *,
    promotion_gate_json: Path = PROMOTION_GATE_JSON,
    source_passport_json: Path = SOURCE_PASSPORT_JSON,
    hard_source_json: Path = HARD_SOURCE_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    promotion_gate = read_json(promotion_gate_json)
    source_map = source_by_icao(read_json(source_passport_json))
    hard_icaos = hard_source_icaos(read_json(hard_source_json))
    pre_by_pair = pre_signal_lookup(read_json(pre_helicopter_json))
    rows = []
    for row in promotion_gate.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        key = (
            str(row.get("icao") or "").upper(),
            str(row.get("strategy") or ""),
            str(row.get("side") or "").upper(),
        )
        source = source_map.get(key[0])
        rows.append(classify(row, source, hard_icaos, pre_by_pair.get(key)))
    rows.sort(key=lambda row: (row.get("ladder") == "blocked", -(safe_int(row.get("score"))), str(row.get("icao"))))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_core_money_promotion_ladder",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(rows),
        "thresholds": {
            "allowed_source_grades": sorted(ALLOWED_SOURCE_GRADES),
            "manual_entry_cap": MANUAL_ENTRY_CAP,
            "extended_entry_cap": EXTENDED_ENTRY_CAP,
            "min_win_rate": MIN_WIN_RATE,
            "min_pair_pnl_usd": MIN_PAIR_PNL_USD,
            "min_primary_buyable": MIN_PRIMARY_BUYABLE,
            "auto_allowed_pre_verdicts": sorted(AUTO_ALLOWED_PRE_VERDICTS),
            "auto_allowed_pre_priorities": sorted(AUTO_ALLOWED_PRE_PRIORITIES),
        },
        "rows": rows,
        "source_paths": {
            "promotion_gate_json": str(promotion_gate_json),
            "source_passport_json": str(source_passport_json),
            "hard_source_json": str(hard_source_json),
            "pre_helicopter_json": str(pre_helicopter_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Core Money Promotion Ladder",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only ladder**. No real orders, no live flags, no risk-limit changes.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Auto micro ready: **{s.get('auto_micro_ready')}**",
        f"- Manual micro ready: **{s.get('manual_micro_ready')}**",
        f"- Paper-live rehearsal: **{s.get('paper_live_rehearsal')}**",
        f"- Blocked: **{s.get('blocked')}**",
        f"- Top 3: `{s.get('top3')}`",
        f"- Top blockers: `{s.get('top_blockers')}`",
        "",
        "| Ladder | Score | ICAO | Strategy | Side | Bucket | Entry | PnL | Source | Pre signal | Blockers | Next action |",
        "|---|---:|---:|---|---:|---:|---:|---:|---:|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        blockers = ", ".join(str(item) for item in row.get("blockers") or []) or "—"
        pre = "/".join(str(item) for item in [row.get("pre_signal_verdict"), row.get("pre_signal_priority")] if item) or "—"
        lines.append(
            "| {ladder} | {score} | `{icao}` | {strategy} | {side} | {bucket} | {entry} | {pnl} | {source} | {pre} | {blockers} | {next_action} |".format(
                ladder=row.get("ladder"),
                score=row.get("score"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("sample_bucket_c"),
                entry=row.get("best_entry"),
                pnl=row.get("paper_pnl_usd"),
                source=row.get("source_grade") or "—",
                pre=pre,
                blockers=blockers,
                next_action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    fields = [
        "ladder",
        "score",
        "icao",
        "city",
        "strategy",
        "side",
        "sample_bucket_c",
        "best_entry",
        "paper_pnl_usd",
        "win_rate",
        "source_grade",
        "pre_signal_verdict",
        "pre_signal_priority",
        "blockers",
        "next_action",
    ]
    rows = [row for row in payload.get("rows") or [] if isinstance(row, Mapping)]
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) if field != "blockers" else ";".join(row.get("blockers") or []) for field in fields})


def run_weather_core_money_promotion_ladder(
    *,
    promotion_gate_json: Path = PROMOTION_GATE_JSON,
    source_passport_json: Path = SOURCE_PASSPORT_JSON,
    hard_source_json: Path = HARD_SOURCE_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload(
        promotion_gate_json=promotion_gate_json,
        source_passport_json=source_passport_json,
        hard_source_json=hard_source_json,
        pre_helicopter_json=pre_helicopter_json,
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(payload, output_csv)
    return payload


def main() -> None:
    payload = run_weather_core_money_promotion_ladder()
    s = payload["summary"]
    print(
        "weather_core_money_promotion_ladder "
        f"rows={s['rows']} auto={s['auto_micro_ready']} "
        f"manual={s['manual_micro_ready']} rehearsal={s['paper_live_rehearsal']} blocked={s['blocked']}"
    )


if __name__ == "__main__":
    main()
