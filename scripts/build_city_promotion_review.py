#!/usr/bin/env python3
from __future__ import annotations

"""Build a read-only city promotion review from maturity and strategy evidence.

The report does not change alerts, execution flags, live permissions, or
station config. It only tells the operator which shadow cities are ready for a
manual promotion discussion and why.
"""

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from project_paths import BASE_DIR


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
MATURITY_JSON = ANALYSIS_DIR / "city_maturity_report.json"
TRUST_RADAR_JSON = ANALYSIS_DIR / "polymeteo_2_0_city_trust_radar.json"
MICRO_LIVE_REPLAY_JSON = ANALYSIS_DIR / "polymeteo_2_0_micro_live_replay.json"
SOURCE_THERMAL_CSV = ANALYSIS_DIR / "source_thermal_movement_audit.csv"
OUTPUT_JSON = ANALYSIS_DIR / "city_promotion_review.json"
OUTPUT_CSV = ANALYSIS_DIR / "city_promotion_review.csv"
OUTPUT_MD = ANALYSIS_DIR / "city_promotion_review.md"
FOCUS_PROMOTION_ICAOS = ("HKO", "KAUS", "KATL", "KDAL", "KHOU", "KLAX", "KLGA", "KMIA", "KORD", "KSEA", "LIMC", "NZWN", "RCSS", "RKPK", "RKSI", "ZGSZ", "ZUUU")
ICAO_ALIASES = {
    "LFPG": "LFPB",
}

CSV_FIELDS = [
    "icao",
    "city",
    "decision",
    "priority",
    "maturity_stage",
    "trade_readiness",
    "forward_snapshot_days",
    "remaining_forward_days",
    "no_wins",
    "no_losses",
    "no_candidates",
    "avoid_saved",
    "avoid_total",
    "missed_yes_winners",
    "real_live_pnl_usd",
    "reason",
    "next_action",
]


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def normalize_icao(value: Any) -> str:
    code = str(value or "").strip().upper()
    return ICAO_ALIASES.get(code, code)


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except OSError:
        return []


def rows_by_icao(payload: Any) -> Dict[str, Mapping[str, Any]]:
    rows = payload.get("rows") if isinstance(payload, Mapping) else []
    output: Dict[str, Mapping[str, Any]] = {}
    if not isinstance(rows, list):
        return output
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        icao = normalize_icao(row.get("icao"))
        if icao:
            output[icao] = row
    return output


def as_int(value: Any) -> int:
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def as_float(value: Any) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def real_live_by_city(payload: Any) -> Dict[str, Mapping[str, Any]]:
    summary = payload.get("summary") if isinstance(payload, Mapping) else {}
    real_live = summary.get("real_live") if isinstance(summary, Mapping) else {}
    by_city = real_live.get("by_city") if isinstance(real_live, Mapping) else {}
    return by_city if isinstance(by_city, dict) else {}


def strategy_signal(trust: Mapping[str, Any]) -> Dict[str, Any]:
    no_wins = as_int(trust.get("no_wins"))
    no_losses = as_int(trust.get("no_losses"))
    no_candidates = as_int(trust.get("no_candidates"))
    avoid_total = as_int(trust.get("avoid_yes"))
    avoid_saved = as_int(trust.get("saved_yes_losses"))
    missed_yes = as_int(trust.get("missed_yes_winners"))
    no_positive = no_candidates > 0 and no_wins > no_losses
    avoid_rate = avoid_saved / avoid_total if avoid_total else 0.0
    avoid_positive = avoid_total >= 5 and avoid_rate >= 0.70 and missed_yes <= max(1, avoid_total // 4)
    return {
        "no_wins": no_wins,
        "no_losses": no_losses,
        "no_candidates": no_candidates,
        "avoid_total": avoid_total,
        "avoid_saved": avoid_saved,
        "missed_yes_winners": missed_yes,
        "avoid_rate": round(avoid_rate, 4) if avoid_total else None,
        "no_positive": no_positive,
        "avoid_positive": avoid_positive,
        "has_positive_signal": no_positive or avoid_positive,
    }


def review_city(
    maturity: Mapping[str, Any],
    *,
    trust: Mapping[str, Any],
    live_city: Mapping[str, Any],
) -> Dict[str, Any]:
    icao = normalize_icao(maturity.get("icao"))
    city = str(maturity.get("name") or maturity.get("city") or icao)
    stage = str(maturity.get("maturity_stage") or "")
    readiness = str(maturity.get("trade_readiness") or "")
    forward_days = as_int(maturity.get("forward_snapshot_days"))
    remaining = as_int(maturity.get("remaining_forward_days"))
    signal = strategy_signal(trust)
    live_pnl = as_float(live_city.get("pnl_usd")) if live_city else 0.0

    decision = "HOLD"
    priority = 5
    reason = ""
    next_action = str(maturity.get("next_action") or "")

    if readiness == "live_micro_allowed_by_current_guardrails":
        decision = "KEEP_LIVE_BASE"
        priority = 9
        reason = "already trade-alert base; monitor live/paper closeout and PnL"
        next_action = "Keep current guardrails; do not widen size without separate PnL review."
    elif stage == "shadow_collecting_forward":
        if remaining > 0:
            decision = "HOLD_FORWARD"
            priority = 6 if signal["has_positive_signal"] else 4
            reason = f"needs {remaining} more forward snapshot day(s)"
            next_action = "Keep collecting runtime snapshots, then rerun promotion review."
        elif signal["has_positive_signal"]:
            decision = "PROMOTION_REVIEW"
            priority = 8
            reason = "forward floor is met and shadow strategy evidence is positive"
            next_action = "Manual review: settlement proof, recent misses, market liquidity, then decide whether to enable trade-alert base."
        else:
            decision = "HOLD_WEAK_EDGE"
            priority = 5
            reason = "forward floor is met but strategy evidence is not yet positive enough"
            next_action = "Keep shadow-only; collect more closed NO/avoid outcomes."
    elif stage == "shadow_closeout_review":
        decision = "BLOCK_CLOSEOUT_REVIEW"
        priority = 7
        reason = "settlement/source alignment still needs review"
        next_action = "Resolve closeout proof before any promotion discussion."
    elif stage == "shadow_needs_closeout_proof":
        decision = "BLOCK_SOURCE_PROOF"
        priority = 7
        reason = "closeout/source proof is insufficient"
        next_action = "Build or repair closeout journal and market-vs-source match-rate."
    elif stage == "support_only":
        decision = "HOLD_SUPPORT_ONLY"
        priority = 2
        reason = "city is configured as support-only, not a trading base"
        next_action = "Separate product/config decision required before promotion review."
    else:
        decision = "BLOCK_UNKNOWN"
        priority = 1
        reason = "unknown or blocked maturity state"
        next_action = "Fix maturity/audit inputs first."

    return {
        "icao": icao,
        "city": city,
        "decision": decision,
        "priority": priority,
        "maturity_stage": stage,
        "trade_readiness": readiness,
        "forward_snapshot_days": forward_days,
        "remaining_forward_days": remaining,
        "no_wins": signal["no_wins"],
        "no_losses": signal["no_losses"],
        "no_candidates": signal["no_candidates"],
        "avoid_saved": signal["avoid_saved"],
        "avoid_total": signal["avoid_total"],
        "missed_yes_winners": signal["missed_yes_winners"],
        "avoid_rate": signal["avoid_rate"],
        "no_positive": signal["no_positive"],
        "avoid_positive": signal["avoid_positive"],
        "real_live_pnl_usd": round(live_pnl, 2),
        "reason": reason,
        "next_action": next_action,
    }


def source_scan_shadow_maturity_rows(path: Path = SOURCE_THERMAL_CSV) -> Dict[str, Mapping[str, Any]]:
    rows: Dict[str, Mapping[str, Any]] = {}
    for row in read_csv(path):
        icao = normalize_icao(row.get("icao"))
        if not icao:
            continue
        rows[icao] = {
            "icao": icao,
            "city": row.get("city") or icao,
            "maturity_stage": "shadow_collecting_forward",
            "trade_readiness": "shadow_only_source_scan",
            "forward_snapshot_days": 0,
            "remaining_forward_days": 7,
            "next_action": "Keep source/market scans in shadow until maturity report has enough forward days and closeout proof.",
        }
    return rows


def build_review_rows(
    *,
    maturity_json: Path = MATURITY_JSON,
    trust_json: Path = TRUST_RADAR_JSON,
    micro_live_json: Path = MICRO_LIVE_REPLAY_JSON,
    source_thermal_csv: Path = SOURCE_THERMAL_CSV,
) -> list[Dict[str, Any]]:
    maturity_rows = rows_by_icao(read_json(maturity_json, {}))
    include_source_scan_rows = maturity_json == MATURITY_JSON or source_thermal_csv != SOURCE_THERMAL_CSV
    if include_source_scan_rows:
        for icao, row in source_scan_shadow_maturity_rows(source_thermal_csv).items():
            maturity_rows.setdefault(icao, row)
    trust_rows = rows_by_icao(read_json(trust_json, {}))
    live_rows = real_live_by_city(read_json(micro_live_json, {}))
    rows = [
        review_city(
            maturity,
            trust=trust_rows.get(icao, {}),
            live_city=live_rows.get(icao, {}),
        )
        for icao, maturity in sorted(maturity_rows.items())
    ]
    return sorted(rows, key=lambda row: (-int(row["priority"]), str(row["decision"]), str(row["icao"])))


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in CSV_FIELDS})


def render_markdown(rows: Sequence[Mapping[str, Any]], *, generated_at: str) -> str:
    counts: Dict[str, int] = {}
    for row in rows:
        counts[str(row.get("decision") or "UNKNOWN")] = counts.get(str(row.get("decision") or "UNKNOWN"), 0) + 1
    lines = [
        "# City Promotion Review",
        "",
        f"Generated: `{generated_at}`",
        "",
        "Read-only report: no alert, execution, or live permission changes.",
        "",
        f"- Decisions: `{json.dumps(dict(sorted(counts.items())), ensure_ascii=False, sort_keys=True)}`.",
        "- Current live-micro base: `{}`.".format(
            ", ".join(
                str(row.get("icao"))
                for row in rows
                if row.get("trade_readiness") == "live_micro_allowed_by_current_guardrails"
            )
            or "none"
        ),
        "- Focus review set: `{}`.".format(", ".join(FOCUS_PROMOTION_ICAOS)),
        "",
        "## Promotion Candidates",
        "",
        "| ICAO | City | Decision | Forward | NO | Avoid | Reason |",
        "|---|---|---|---:|---:|---:|---|",
    ]
    candidates = [row for row in rows if row.get("decision") == "PROMOTION_REVIEW"]
    if not candidates:
        lines.append("| - | - | none | - | - | - | No city has both forward floor and positive evidence yet. |")
    for row in candidates:
        lines.append(
            "| {icao} | {city} | `{decision}` | {forward} | {no_wins}/{no_candidates} | {avoid_saved}/{avoid_total} | {reason} |".format(
                icao=row.get("icao"),
                city=row.get("city"),
                decision=row.get("decision"),
                forward=row.get("forward_snapshot_days"),
                no_wins=row.get("no_wins"),
                no_candidates=row.get("no_candidates"),
                avoid_saved=row.get("avoid_saved"),
                avoid_total=row.get("avoid_total"),
                reason=str(row.get("reason") or "").replace("|", "/"),
            )
        )
    lines.extend(
        [
            "",
            "## All Cities",
            "",
            "| ICAO | City | Decision | Priority | Stage | Forward | Remaining | NO W/L | Avoid saved/total | Next action |",
            "|---|---|---|---:|---|---:|---:|---:|---:|---|",
        ]
    )
    for row in rows:
        lines.append(
            "| {icao} | {city} | `{decision}` | {priority} | `{stage}` | {forward} | {remaining} | {no_wins}/{no_losses} | {avoid_saved}/{avoid_total} | {next_action} |".format(
                icao=row.get("icao"),
                city=row.get("city"),
                decision=row.get("decision"),
                priority=row.get("priority"),
                stage=row.get("maturity_stage"),
                forward=row.get("forward_snapshot_days"),
                remaining=row.get("remaining_forward_days"),
                no_wins=row.get("no_wins"),
                no_losses=row.get("no_losses"),
                avoid_saved=row.get("avoid_saved"),
                avoid_total=row.get("avoid_total"),
                next_action=str(row.get("next_action") or "").replace("|", "/"),
            )
        )
    return "\n".join(lines).rstrip() + "\n"


def build_outputs(
    *,
    output_json: Path = OUTPUT_JSON,
    output_csv: Path = OUTPUT_CSV,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    rows = build_review_rows()
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    live_micro_allowed = [
        str(row.get("icao"))
        for row in rows
        if row.get("trade_readiness") == "live_micro_allowed_by_current_guardrails"
    ]
    focus_rows = [row for row in rows if str(row.get("icao") or "") in FOCUS_PROMOTION_ICAOS]
    payload = {
        "generated_at_utc": generated_at,
        "mode": "read_only_city_promotion_review",
        "schema_version": 1,
        "source_paths": {
            "maturity": str(MATURITY_JSON),
            "trust_radar": str(TRUST_RADAR_JSON),
            "micro_live_replay": str(MICRO_LIVE_REPLAY_JSON),
        },
        "summary": {
            "rows": len(rows),
            "promotion_review": sum(1 for row in rows if row.get("decision") == "PROMOTION_REVIEW"),
            "hold_forward": sum(1 for row in rows if row.get("decision") == "HOLD_FORWARD"),
            "blocked": sum(1 for row in rows if str(row.get("decision") or "").startswith("BLOCK")),
            "live_micro_allowed_icaos": live_micro_allowed,
            "focus_promotion_icaos": list(FOCUS_PROMOTION_ICAOS),
            "focus_promotion_review": [
                row.get("icao") for row in focus_rows if row.get("decision") == "PROMOTION_REVIEW"
            ],
            "focus_blocked": [
                row.get("icao") for row in focus_rows if str(row.get("decision") or "").startswith("BLOCK")
            ],
        },
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_csv(output_csv, rows)
    output_md.write_text(render_markdown(rows, generated_at=generated_at), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Build read-only city promotion review.")
    parser.add_argument("--json", action="store_true", help="Print generated JSON.")
    args = parser.parse_args()
    payload = build_outputs()
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        summary = payload.get("summary") or {}
        print(
            "city_promotion_review "
            f"rows={summary.get('rows')} "
            f"promotion_review={summary.get('promotion_review')} "
            f"hold_forward={summary.get('hold_forward')} "
            f"blocked={summary.get('blocked')} "
            f"report={OUTPUT_MD}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
