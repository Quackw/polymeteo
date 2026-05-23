#!/usr/bin/env python3
"""Read-only audit for expanding live coverage through conditional corridors.

The report does not change city policy, live flags, kill switches, or order
size.  It answers the operator question: which cities are already base-live,
which could be considered for conditional micro-live by thermal-core class, and
which must remain shadow-only.
"""

from __future__ import annotations

import argparse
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
CITY_PROMOTION_JSON = ANALYSIS_DIR / "city_promotion_review.json"
THERMAL_LIVE_CORRIDOR_JSON = ANALYSIS_DIR / "thermal_core_live_corridor.json"
SOURCE_RESPONSE_JSON = ANALYSIS_DIR / "source_response_integrity_audit.json"
NO_CANDIDATE_FEED_JSON = ANALYSIS_DIR / "no_candidate_feed_watchdog.json"
OUTPUT_JSON = ANALYSIS_DIR / "conditional_live_promotion_audit.json"
OUTPUT_CSV = ANALYSIS_DIR / "conditional_live_promotion_audit.csv"
OUTPUT_MD = ANALYSIS_DIR / "conditional_live_promotion_audit.md"

BASE_LIVE_READINESS = "live_micro_allowed_by_current_guardrails"
CONDITIONAL_CLASS_ORDER = (
    "post_peak_upper_NO",
    "confirmed_bucket_lag",
    "fast_warm_breakout",
)
LIVE_REVIEW_CLASS_ALLOWLIST = {
    "post_peak_upper_NO",
    "confirmed_bucket_lag",
}
SHADOW_ONLY_CLASS_ALLOWLIST = {
    "fast_warm_breakout",
}
OPERATOR_CLASS_POLICY: dict[str, dict[str, Any]] = {
    "EFHK": {
        "live_review_classes": [],
        "shadow_only_classes": ["confirmed_bucket_lag"],
        "reason": "Helsinki confirmed-bucket lag is too early while residual warming is still material; collect shadow outcomes first.",
        "next_action": "Keep shadow until day-spent/remaining-gain checks prove the printed bucket is stable.",
    },
    "EGLC": {
        "live_review_classes": [],
        "shadow_only_classes": ["post_peak_upper_NO", "confirmed_bucket_lag"],
        "reason": "London currently has late/too-expensive opportunities and lacks clean peak/stall proof.",
        "next_action": "Keep shadow; require cheap NO plus confirmed post-peak/stall before reconsidering.",
    },
    "EPWA": {
        "live_review_classes": ["post_peak_upper_NO"],
        "shadow_only_classes": [],
        "reason": "Warsaw has usable avoid/NO evidence, but only the post-peak upper-NO class is eligible for conditional review.",
        "next_action": "Review only post_peak_upper_NO after peak/stall proof, fresh source, clean quote, and price cap pass.",
    },
    "LEMD": {
        "live_review_classes": ["post_peak_upper_NO"],
        "shadow_only_classes": [],
        "reason": "Madrid has the strongest NO/avoid history in this batch; restrict it to post-peak upper-NO only.",
        "next_action": "Review only post_peak_upper_NO after peak/stall proof, fresh source, clean quote, and price cap pass.",
    },
    "LTAC": {
        "live_review_classes": ["confirmed_bucket_lag"],
        "shadow_only_classes": ["post_peak_upper_NO"],
        "reason": "Ankara's current useful setup is printed-bucket lag; upper-NO is too expensive/weak for live review.",
        "next_action": "Review only confirmed_bucket_lag after the active window and day-spent checks pass.",
    },
    "ZGSZ": {
        "live_review_classes": [],
        "shadow_only_classes": ["post_peak_upper_NO", "confirmed_bucket_lag", "fast_warm_breakout"],
        "reason": "Shenzhen is a source-scan/new-city case with thin forward evidence and source/market instability.",
        "next_action": "Keep shadow-only until source grade, token coverage, and forward closeouts mature.",
    },
}

CSV_FIELDS = [
    "icao",
    "city",
    "promotion_bucket",
    "base_live_allowed",
    "conditional_allowed_classes",
    "shadow_only_classes",
    "operator_policy_live_classes",
    "operator_policy_shadow_classes",
    "operator_policy_reason",
    "best_class",
    "best_score",
    "source_status",
    "source_grade",
    "actual_bucket_scanned",
    "quote_token_ready",
    "fresh_for_live",
    "top_blockers",
    "decision",
    "next_action",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def rows_from(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [dict(row) for row in payload["rows"] if isinstance(row, Mapping)]
    if isinstance(payload, list):
        return [dict(row) for row in payload if isinstance(row, Mapping)]
    return []


def safe_float(value: Any) -> float | None:
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None


def as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def by_icao(rows: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    output: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            output[icao] = row
    return output


def grouped_by_icao(rows: Sequence[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            grouped[icao].append(row)
    return grouped


def token_ready(row: Mapping[str, Any]) -> bool:
    side = str(row.get("side") or "").strip().upper()
    if side == "NO":
        return bool(row.get("no_token_id"))
    if side == "YES":
        return bool(row.get("yes_token_id"))
    return bool(row.get("yes_token_id") or row.get("no_token_id"))


def class_from_row(row: Mapping[str, Any]) -> str:
    return str(row.get("thermal_core_label") or row.get("thermal_core_class") or "").strip()


def score_row(row: Mapping[str, Any]) -> float:
    score = safe_float(row.get("thermal_core_corridor_score")) or safe_float(row.get("priority_score")) or 0.0
    timing = str(row.get("opportunity_timing") or "")
    if timing == "tradable_now":
        score += 10.0
    elif timing == "too_expensive_now":
        score += 2.0
    elif timing == "missed_repricing_too_late":
        score -= 25.0
    if str(row.get("model_spread_gate_status") or "") == "pass":
        score += 3.0
    if token_ready(row):
        score += 3.0
    if as_bool(row.get("thermal_core_fresh_for_live")):
        score += 3.0
    return round(score, 3)


def summarize_blockers(rows: Sequence[Mapping[str, Any]], limit: int = 4) -> list[str]:
    counts: Counter[str] = Counter()
    for row in rows:
        blockers = row.get("thermal_core_corridor_blockers")
        if isinstance(blockers, list):
            for blocker in blockers:
                if blocker:
                    counts[str(blocker)] += 1
        elif blockers:
            counts[str(blockers)] += 1
        reason = str(row.get("scanner_block_reason") or "").strip()
        if reason:
            counts[reason] += 1
    return [item for item, _ in counts.most_common(limit)]


def source_ok(row: Mapping[str, Any] | None) -> bool:
    if not row:
        return False
    if str(row.get("status") or "") == "critical":
        return False
    if not as_bool(row.get("actual_bucket_scanned")):
        return False
    if str(row.get("topology_status") or "") not in {"quote_rows_present", "child_market_open", "available", ""}:
        return False
    return True


def eligible_classes(rows: Sequence[Mapping[str, Any]]) -> tuple[list[str], list[str], list[str]]:
    live_review: set[str] = set()
    shadow_only: set[str] = set()
    hard_blockers: list[str] = []
    for row in rows:
        label = class_from_row(row)
        if not label:
            continue
        quote_ok = str(row.get("quote_status") or "") in {"ok", "runtime_live_odds"}
        fresh = as_bool(row.get("thermal_core_fresh_for_live")) or str(row.get("thermal_core_freshness_status") or "") == "fresh"
        has_token = token_ready(row)
        spread_ok = str(row.get("model_spread_gate_status") or "") in {"pass", "", "unknown"}
        timing = str(row.get("opportunity_timing") or "")
        if not quote_ok:
            hard_blockers.append("quote_not_ok")
            continue
        if not fresh:
            hard_blockers.append("actual_temp_not_fresh")
            continue
        if not has_token:
            hard_blockers.append("missing_token_id")
            continue
        if not spread_ok:
            hard_blockers.append("model_spread_block")
            continue
        if timing == "missed_repricing_too_late":
            hard_blockers.append("repricing_already_missed")
            continue
        if label in LIVE_REVIEW_CLASS_ALLOWLIST:
            live_review.add(label)
        elif label in SHADOW_ONLY_CLASS_ALLOWLIST:
            shadow_only.add(label)
    return (
        [label for label in CONDITIONAL_CLASS_ORDER if label in live_review],
        [label for label in CONDITIONAL_CLASS_ORDER if label in shadow_only],
        sorted(set(hard_blockers)),
    )


def apply_operator_policy(
    icao: str,
    live_classes: Sequence[str],
    shadow_classes: Sequence[str],
) -> tuple[list[str], list[str], Mapping[str, Any] | None]:
    policy = OPERATOR_CLASS_POLICY.get(icao)
    if not policy:
        return list(live_classes), list(shadow_classes), None
    allowed_live = {str(label) for label in policy.get("live_review_classes") or []}
    forced_shadow = {str(label) for label in policy.get("shadow_only_classes") or []}
    live_set = set(live_classes)
    shadow_set = set(shadow_classes)
    shadow_set.update(label for label in live_set if label not in allowed_live)
    shadow_set.update(forced_shadow)
    filtered_live = live_set & allowed_live
    return (
        [label for label in CONDITIONAL_CLASS_ORDER if label in filtered_live],
        [label for label in CONDITIONAL_CLASS_ORDER if label in shadow_set],
        policy,
    )


def build_city_row(
    *,
    icao: str,
    promotion: Mapping[str, Any] | None,
    source: Mapping[str, Any] | None,
    corridor_rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    promotion = promotion or {}
    city = str(promotion.get("city") or (source or {}).get("city") or icao)
    base_live = promotion.get("trade_readiness") == BASE_LIVE_READINESS
    source_good = source_ok(source)
    live_classes, shadow_classes, hard_blockers = eligible_classes(corridor_rows)
    live_classes, shadow_classes, operator_policy = apply_operator_policy(icao, live_classes, shadow_classes)
    best = max(corridor_rows, key=score_row) if corridor_rows else {}
    best_label = class_from_row(best) if best else ""
    best_score = score_row(best) if best else 0.0
    source_status = str((source or {}).get("status") or "missing")
    source_grade = str((source or {}).get("source_grade") or "")
    actual_scanned = as_bool((source or {}).get("actual_bucket_scanned"))
    quote_token_ready = any(token_ready(row) for row in corridor_rows)
    fresh_for_live = any(as_bool(row.get("thermal_core_fresh_for_live")) for row in corridor_rows)

    if base_live:
        bucket = "base_live"
        decision = "already_live_micro_allowed"
        next_action = "Keep current guardrails; only buy when thermal-core live corridor passes."
    elif not source_good:
        bucket = "blocked_source_or_scan"
        decision = "do_not_promote"
        next_action = "Repair source scan/freshness/actual bucket coverage before any live discussion."
    elif live_classes:
        bucket = "conditional_live_candidate"
        decision = "manual_review_for_conditional_micro_live"
        next_action = str(
            (operator_policy or {}).get("next_action")
            or "Consider conditional micro-live for listed classes only, with $1/min-order sizing and hard freshness."
        )
    elif shadow_classes:
        bucket = "shadow_only_candidate"
        decision = "keep_shadow_until_exit_logic"
        next_action = str(
            (operator_policy or {}).get("next_action")
            or "Collect touch/repricing outcomes; do not live trade as hold-to-settlement."
        )
    elif promotion.get("decision") == "PROMOTION_REVIEW":
        bucket = "promotion_review_no_current_class"
        decision = "review_but_wait_for_clean_class"
        next_action = "City has promotion evidence, but no clean current thermal-core class is ready."
    else:
        bucket = "shadow_or_blocked"
        decision = "keep_shadow"
        next_action = "Keep collecting paper/source evidence."

    blockers = hard_blockers or summarize_blockers(corridor_rows)
    return {
        "icao": icao,
        "city": city,
        "promotion_bucket": bucket,
        "base_live_allowed": base_live,
        "conditional_allowed_classes": live_classes,
        "shadow_only_classes": shadow_classes,
        "operator_policy_live_classes": list((operator_policy or {}).get("live_review_classes") or []),
        "operator_policy_shadow_classes": list((operator_policy or {}).get("shadow_only_classes") or []),
        "operator_policy_reason": str((operator_policy or {}).get("reason") or ""),
        "best_class": best_label,
        "best_score": best_score,
        "source_status": source_status,
        "source_grade": source_grade,
        "actual_bucket_scanned": actual_scanned,
        "quote_token_ready": quote_token_ready,
        "fresh_for_live": fresh_for_live,
        "top_blockers": blockers[:5],
        "promotion_decision": promotion.get("decision"),
        "trade_readiness": promotion.get("trade_readiness"),
        "thermal_rows": len(corridor_rows),
        "decision": decision,
        "next_action": next_action,
    }


def build_payload(
    *,
    promotion_json: Path = CITY_PROMOTION_JSON,
    corridor_json: Path = THERMAL_LIVE_CORRIDOR_JSON,
    source_json: Path = SOURCE_RESPONSE_JSON,
    feed_json: Path = NO_CANDIDATE_FEED_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    promotion_payload = read_json(promotion_json, {})
    corridor_payload = read_json(corridor_json, {})
    source_payload = read_json(source_json, {})
    feed_payload = read_json(feed_json, {})
    promotion_by = by_icao(rows_from(promotion_payload))
    source_by = by_icao(rows_from(source_payload))
    corridor_by = grouped_by_icao(rows_from(corridor_payload))
    feed_summary = feed_payload.get("summary") if isinstance(feed_payload, Mapping) else {}
    icaos = sorted(set(promotion_by) | set(source_by) | set(corridor_by))
    rows = [
        build_city_row(
            icao=icao,
            promotion=promotion_by.get(icao),
            source=source_by.get(icao),
            corridor_rows=corridor_by.get(icao, []),
        )
        for icao in icaos
    ]
    bucket_counts = Counter(str(row["promotion_bucket"]) for row in rows)
    base_live = [row["icao"] for row in rows if row["promotion_bucket"] == "base_live"]
    conditional = [row["icao"] for row in rows if row["promotion_bucket"] == "conditional_live_candidate"]
    conditional_by_class: Counter[str] = Counter()
    shadow_by_class: Counter[str] = Counter()
    for row in rows:
        if row["promotion_bucket"] == "conditional_live_candidate":
            for label in row["conditional_allowed_classes"]:
                conditional_by_class[label] += 1
        if row["promotion_bucket"] == "shadow_only_candidate":
            for label in row["shadow_only_classes"]:
                shadow_by_class[label] += 1
    payload = {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "read_only_conditional_live_promotion_audit",
        "source_paths": {
            "city_promotion_review": str(promotion_json),
            "thermal_core_live_corridor": str(corridor_json),
            "source_response_integrity_audit": str(source_json),
            "no_candidate_feed_watchdog": str(feed_json),
        },
        "policy": {
            "base_live_readiness": BASE_LIVE_READINESS,
            "conditional_live_review_classes": sorted(LIVE_REVIEW_CLASS_ALLOWLIST),
            "shadow_only_classes": sorted(SHADOW_ONLY_CLASS_ALLOWLIST),
            "operator_city_class_policy": OPERATOR_CLASS_POLICY,
            "does_not_change_live_flags": True,
            "does_not_place_orders": True,
        },
        "summary": {
            "cities": len(rows),
            "base_live_count": len(base_live),
            "base_live_icaos": base_live,
            "conditional_live_candidate_count": len(conditional),
            "conditional_live_candidate_icaos": conditional,
            "conditional_by_class": dict(conditional_by_class),
            "shadow_only_candidate_count": bucket_counts.get("shadow_only_candidate", 0),
            "shadow_by_class": dict(shadow_by_class),
            "blocked_source_or_scan": bucket_counts.get("blocked_source_or_scan", 0),
            "by_bucket": dict(bucket_counts),
            "feed_ready_to_trade": (feed_summary or {}).get("ready_to_trade"),
            "feed_topology_status": (feed_summary or {}).get("topology_status"),
        },
        "rows": sorted(
            rows,
            key=lambda row: (
                {
                    "base_live": 0,
                    "conditional_live_candidate": 1,
                    "promotion_review_no_current_class": 2,
                    "shadow_only_candidate": 3,
                    "shadow_or_blocked": 4,
                    "blocked_source_or_scan": 5,
                }.get(str(row["promotion_bucket"]), 9),
                str(row["icao"]),
            ),
        ),
    }
    return payload


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Conditional Live Promotion Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: no order placement, no live flag changes, no kill-switch changes.",
        "",
        "## Summary",
        "",
        f"- Cities covered: **{summary.get('cities')}**",
        f"- Base live-micro allowed: **{summary.get('base_live_count')}** `{summary.get('base_live_icaos')}`",
        f"- Conditional live candidates: **{summary.get('conditional_live_candidate_count')}** `{summary.get('conditional_live_candidate_icaos')}`",
        f"- Conditional by class: `{summary.get('conditional_by_class')}`",
        f"- Shadow-only candidates: **{summary.get('shadow_only_candidate_count')}** `{summary.get('shadow_by_class')}`",
        f"- Blocked by source/scan: **{summary.get('blocked_source_or_scan')}**",
        f"- Feed ready-to-trade now: **{summary.get('feed_ready_to_trade')}**",
        f"- Feed topology: **{summary.get('feed_topology_status')}**",
        "",
        "## City Decisions",
        "",
        "| ICAO | City | Bucket | Conditional classes | Shadow classes | Best | Source | Tokens | Fresh | Decision | Next |",
        "|---|---|---|---|---|---:|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            "| {icao} | {city} | `{bucket}` | `{classes}` | `{shadow}` | {best} {score:.1f} | {source}/{grade} scan={scan} | {token} | {fresh} | `{decision}` | {next_action} |".format(
                icao=row.get("icao"),
                city=str(row.get("city") or "").replace("|", "/"),
                bucket=row.get("promotion_bucket"),
                classes=",".join(row.get("conditional_allowed_classes") or []),
                shadow=",".join(row.get("shadow_only_classes") or []),
                best=row.get("best_class") or "-",
                score=float(row.get("best_score") or 0.0),
                source=row.get("source_status"),
                grade=row.get("source_grade") or "-",
                scan=row.get("actual_bucket_scanned"),
                token=row.get("quote_token_ready"),
                fresh=row.get("fresh_for_live"),
                decision=row.get("decision"),
                next_action=str(row.get("next_action") or "").replace("|", "/"),
            )
        )
        reason = str(row.get("operator_policy_reason") or "").strip()
        if reason:
            lines.append(
                f"<!-- operator_policy {row.get('icao')}: {reason.replace('--', '- -')} -->"
            )
    return "\n".join(lines).rstrip() + "\n"


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    **{field: row.get(field, "") for field in CSV_FIELDS},
                    "conditional_allowed_classes": ",".join(row.get("conditional_allowed_classes") or []),
                    "shadow_only_classes": ",".join(row.get("shadow_only_classes") or []),
                    "operator_policy_live_classes": ",".join(row.get("operator_policy_live_classes") or []),
                    "operator_policy_shadow_classes": ",".join(row.get("operator_policy_shadow_classes") or []),
                    "top_blockers": "; ".join(row.get("top_blockers") or []),
                }
            )


def run_conditional_live_promotion_audit(
    *,
    output_json: Path = OUTPUT_JSON,
    output_csv: Path = OUTPUT_CSV,
    output_md: Path = OUTPUT_MD,
    **kwargs: Any,
) -> dict[str, Any]:
    payload = build_payload(**kwargs)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_csv(output_csv, payload["rows"])
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Build read-only conditional live promotion audit.")
    parser.add_argument("--json", action="store_true", help="Print generated JSON.")
    args = parser.parse_args()
    payload = run_conditional_live_promotion_audit()
    summary = payload.get("summary") or {}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(
            "conditional_live_promotion_audit "
            f"cities={summary.get('cities')} base_live={summary.get('base_live_count')} "
            f"conditional={summary.get('conditional_live_candidate_count')} "
            f"shadow_only={summary.get('shadow_only_candidate_count')} "
            f"report={OUTPUT_MD}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
