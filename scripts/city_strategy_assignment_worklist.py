#!/usr/bin/env python3
"""Strategy assignment worklist for active cities with router_strategy=none.

Read-only. This turns the P1 "strategy_assignment" lane into concrete
recommendations: which strategy should watch the city first, why, and what
evidence is still missing before any money promotion.
"""

from __future__ import annotations

import csv
import json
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
PASSPORT_JSON = ANALYSIS_DIR / "city_passport_matrix.json"
MONEY_JSON = ANALYSIS_DIR / "city_money_readiness_board.json"
PROMOTION_JSON = ANALYSIS_DIR / "weather_core_helicopter_promotion_matrix.json"
PRE_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
QUEUE_JSON = ANALYSIS_DIR / "weather_core_watch_evidence_queue.json"

OUTPUT_JSON = ANALYSIS_DIR / "city_strategy_assignment_worklist.json"
OUTPUT_MD = ANALYSIS_DIR / "city_strategy_assignment_worklist.md"
OUTPUT_CSV = ANALYSIS_DIR / "city_strategy_assignment_worklist.csv"

PROMOTION_SCORE = {
    "paper_first_candidate": 500,
    "watch_priority": 300,
    "watch_learning": 120,
    "do_not_promote_yet": 0,
}
MONEY_SCORE = {
    "auto_micro_ready": 300,
    "manual_micro_ready": 240,
    "paper_live_rehearsal": 170,
    "watch_only": 30,
    "blocked_repair": -200,
}
STRATEGY_SCORE = {
    "printed_bucket_market_lag_v2": 90,
    "post_peak_upper_NO": 80,
    "pre_peak_stall_upper_NO": 75,
    "printed_bucket_market_lag": 65,
    "yes_ladder_hot": 45,
    "confirmed_bucket_lag": 20,
}
PROFILE_DEFAULT = {
    "US/Fahrenheit airport": "post_peak_upper_NO",
    "Asia settlement-airport": "printed_bucket_market_lag_v2",
    "marine/coastal brake": "pre_peak_stall_upper_NO",
    "continental fast-warm": "printed_bucket_market_lag_v2",
    "continental mixed": "pre_peak_stall_upper_NO",
    "generic": "printed_bucket_market_lag_v2",
}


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
    raw = payload.get("rows")
    return [row for row in raw if isinstance(row, Mapping)] if isinstance(raw, list) else []


def norm_icao(row: Mapping[str, Any]) -> str:
    return str(row.get("icao") or row.get("ICAO") or "").strip().upper()


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return default


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if icao:
            out[icao] = row
    return out


def queue_counts(payload: Mapping[str, Any]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = defaultdict(lambda: {"helicopters": 0, "died": 0, "pending_or_developing": 0})
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        outcome = str(row.get("outcome") or "")
        if outcome == "helicopter":
            out[icao]["helicopters"] += 1
        elif outcome == "died":
            out[icao]["died"] += 1
        else:
            out[icao]["pending_or_developing"] += 1
    return dict(out)


def promotion_options(payload: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    out: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows(payload):
        icao = norm_icao(row)
        if icao:
            out[icao].append(row)
    return dict(out)


def best_pre(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = norm_icao(row)
        if not icao:
            continue
        if icao not in out or safe_int(row.get("score")) > safe_int(out[icao].get("score")):
            out[icao] = row
    return out


def score_option(option: Mapping[str, Any], money: Mapping[str, Any] | None, queue: Mapping[str, int]) -> int:
    strategy = str(option.get("strategy") or "")
    promotion = str(option.get("promotion_bucket") or "")
    return (
        PROMOTION_SCORE.get(promotion, 0)
        + STRATEGY_SCORE.get(strategy, 0)
        + safe_int(option.get("helicopters")) * 35
        + safe_int((money or {}).get("money_score")) // 2
        + MONEY_SCORE.get(str((money or {}).get("money_status") or ""), 0)
        + queue.get("helicopters", 0) * 10
        - queue.get("died", 0) * 4
    )


def fallback_strategy(profile: str, thermal_phase: str) -> str:
    if thermal_phase == "past_peak":
        return "post_peak_upper_NO"
    if thermal_phase in {"morning_build", "afternoon_build", "near_peak"}:
        return PROFILE_DEFAULT.get(profile, "pre_peak_stall_upper_NO")
    return PROFILE_DEFAULT.get(profile, "printed_bucket_market_lag_v2")


def build_row(
    passport: Mapping[str, Any],
    money: Mapping[str, Any] | None,
    options: Sequence[Mapping[str, Any]],
    pre: Mapping[str, Any] | None,
    queue: Mapping[str, int],
) -> dict[str, Any]:
    profile = str(passport.get("profile") or "generic")
    thermal_phase = str(passport.get("thermal_phase") or "")
    ranked = sorted(options, key=lambda row: score_option(row, money, queue), reverse=True)
    best = ranked[0] if ranked else {}
    current_strategy = str(passport.get("router_strategy") or "")
    current_permission = str(passport.get("router_permission") or "")
    retained_strategy = current_strategy if current_permission == "watch_strategy" and current_strategy not in {"", "none"} else ""
    suggested = str(best.get("strategy") or retained_strategy or fallback_strategy(profile, thermal_phase))
    promotion = str(best.get("promotion_bucket") or "profile_default")
    score = score_option(best, money, queue) if best else STRATEGY_SCORE.get(suggested, 0)
    confidence = "high" if promotion in {"paper_first_candidate", "watch_priority"} else "medium" if queue.get("helicopters", 0) else "low"
    next_action = (
        "assign strategy in passport/router as watch-only, then collect forward closeout"
        if confidence != "low"
        else "keep watch-only and collect first clean quote-path case before assignment"
    )
    return {
        "icao": norm_icao(passport),
        "city": passport.get("city") or norm_icao(passport),
        "rating": passport.get("rating"),
        "profile": profile,
        "thermal_phase": thermal_phase,
        "current_router_strategy": passport.get("router_strategy"),
        "suggested_strategy": suggested,
        "assignment_confidence": confidence,
        "assignment_score": score,
        "promotion_bucket": promotion,
        "money_status": (money or {}).get("money_status"),
        "money_score": (money or {}).get("money_score"),
        "pre_signal_verdict": (pre or {}).get("verdict"),
        "pre_signal_score": (pre or {}).get("score"),
        "helicopters": queue.get("helicopters", 0),
        "died": queue.get("died", 0),
        "pending_or_developing": queue.get("pending_or_developing", 0),
        "alternatives": [
            {
                "strategy": row.get("strategy"),
                "promotion_bucket": row.get("promotion_bucket"),
                "helicopters": row.get("helicopters"),
                "score": score_option(row, money, queue),
            }
            for row in ranked[:3]
        ],
        "next_action": next_action,
        "promotion_rule": "router_strategy no longer none; city remains watch/shadow until money gate passes",
    }


def summarize(out_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {
        "rows": len(out_rows),
        "target": "assign/retain watch strategy for active B/C/D cities without a real router strategy",
        "by_suggested_strategy": dict(Counter(str(row.get("suggested_strategy")) for row in out_rows)),
        "by_confidence": dict(Counter(str(row.get("assignment_confidence")) for row in out_rows)),
        "high_confidence_icaos": [row.get("icao") for row in out_rows if row.get("assignment_confidence") == "high"],
        "manual_or_paper_icaos": [
            row.get("icao")
            for row in out_rows
            if row.get("money_status") in {"manual_micro_ready", "paper_live_rehearsal"}
        ],
    }


def build_payload(
    *,
    passport_json: Path = PASSPORT_JSON,
    money_json: Path = MONEY_JSON,
    promotion_json: Path = PROMOTION_JSON,
    pre_json: Path = PRE_JSON,
    queue_json: Path = QUEUE_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    passports = by_icao(read_json(passport_json))
    money_map = by_icao(read_json(money_json))
    option_map = promotion_options(read_json(promotion_json))
    pre_map = best_pre(read_json(pre_json))
    queue_map = queue_counts(read_json(queue_json))
    def needs_assignment(row: Mapping[str, Any]) -> bool:
        rating = str(row.get("rating") or "")
        if rating not in {"B", "C", "D"}:
            return False
        strategy = str(row.get("router_strategy") or "none")
        permission = str(row.get("router_permission") or "")
        if strategy == "none":
            return True
        if permission == "watch_strategy" or row.get("strategy_assignment_confidence"):
            return True
        return False

    out_rows = [
        build_row(row, money_map.get(icao), option_map.get(icao, []), pre_map.get(icao), queue_map.get(icao, {}))
        for icao, row in sorted(passports.items())
        if needs_assignment(row)
    ]
    out_rows.sort(key=lambda row: ({"high": 0, "medium": 1, "low": 2}.get(str(row.get("assignment_confidence")), 9), -safe_int(row.get("assignment_score")), row.get("icao")))
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "city_strategy_assignment_worklist",
        "read_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "summary": summarize(out_rows),
        "rows": out_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# City Strategy Assignment Worklist",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only strategy assignment queue**. This assigns watch strategy, not live money.",
        "",
        "## Summary",
        "",
        f"- Rows: **{s.get('rows')}**",
        f"- Suggested strategies: `{s.get('by_suggested_strategy')}`",
        f"- Confidence: `{s.get('by_confidence')}`",
        f"- High confidence: `{s.get('high_confidence_icaos')}`",
        f"- Manual/paper money status: `{s.get('manual_or_paper_icaos')}`",
        "",
        "| Confidence | ICAO | City | Suggested | Profile | Phase | Money | Helicopters | Pre | Next Action |",
        "|---|---:|---|---|---|---|---|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        money = "/".join(str(item) for item in [row.get("money_status"), row.get("money_score")] if item) or "—"
        pre = "/".join(str(item) for item in [row.get("pre_signal_verdict"), row.get("pre_signal_score")] if item) or "—"
        lines.append(
            "| {confidence} | `{icao}` | {city} | `{strategy}` | {profile} | {phase} | {money} | {helicopters} | {pre} | {next_action} |".format(
                confidence=row.get("assignment_confidence"),
                icao=row.get("icao"),
                city=row.get("city"),
                strategy=row.get("suggested_strategy"),
                profile=row.get("profile"),
                phase=row.get("thermal_phase"),
                money=money,
                helicopters=row.get("helicopters"),
                pre=pre,
                next_action=row.get("next_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "icao",
    "city",
    "rating",
    "profile",
    "thermal_phase",
    "current_router_strategy",
    "suggested_strategy",
    "assignment_confidence",
    "assignment_score",
    "promotion_bucket",
    "money_status",
    "money_score",
    "pre_signal_verdict",
    "pre_signal_score",
    "helicopters",
    "died",
    "pending_or_developing",
    "next_action",
    "promotion_rule",
]


def write_csv(payload: Mapping[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(row)


def run_city_strategy_assignment_worklist(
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
    payload = run_city_strategy_assignment_worklist()
    s = payload["summary"]
    print(
        "city_strategy_assignment_worklist "
        f"rows={s['rows']} strategies={s['by_suggested_strategy']} high={s['high_confidence_icaos']}"
    )


if __name__ == "__main__":
    main()
