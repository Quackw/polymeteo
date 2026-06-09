#!/usr/bin/env python3
"""Weather-brain alignment gate for strategy bucket candidates.

This board connects strategy bucket candidates to the weather brain. It is
strictly read-only: it does not place orders, change live flags, change risk
limits, or approve money. It answers one model-quality question: does the head
see this strategy bucket as weather-supported, runner-supported, uncertain, or
contradicted?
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
BRAIN_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
GAP_JSON = ANALYSIS_DIR / "weather_brain_gap_repair_board.json"
MONITOR_JSON = ANALYSIS_DIR / "weather_brain_settled_truth_monitor.json"
STRATEGY_DECISION_JSON = ANALYSIS_DIR / "strategy_decision_board.json"
STRATEGY_FOCUS_JSON = ANALYSIS_DIR / "strategy_focus_execution_board.json"
DAILY_SHORTLIST_JSON = ANALYSIS_DIR / "polymeteo_2_0_daily_shortlist.json"
PRE_HELICOPTER_JSON = ANALYSIS_DIR / "weather_core_pre_helicopter_detector.json"
EDGE_RADAR_JSON = ANALYSIS_DIR / "edge_radar_watchlist_candidates.json"
THERMAL_CORE_GENERATOR_JSON = ANALYSIS_DIR / "thermal_core_candidate_generator.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_strategy_alignment_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_strategy_alignment_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_strategy_alignment_board.csv"

ACTIVE_REPAIR_PRIORITIES = {"P0", "P1"}
SUPPORTIVE_BRAIN_VERDICTS = {"brain_primary_bucket_focus", "brain_primary_with_neighbor_watch", "brain_weather_watch"}
CONTEXT_BRAIN_VERDICTS = {"brain_uncertain", "brain_late_context", "brain_pre_peak_runner_watch"}
BUCKET_HOLD_BRAIN_VERDICTS = {"brain_bucket_hold_market_catchup"}
WEATHER_BRAIN_ICAO_ALIASES = {
    # Paris appears as LFPG in a few strategy/history boards, while the current
    # weather-brain universe is keyed by LFPB. Keep the strategy identity but
    # read the same Paris weather context.
    "LFPG": "LFPB",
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


def bucket_int(value: Any) -> int | None:
    parsed = safe_float(value)
    return int(round(parsed)) if parsed is not None else None


def listify(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    if value in (None, ""):
        return []
    return [part.strip() for part in str(value).replace(";", "|").split("|") if part.strip()]


def by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def brain_lookup_icao(icao: Any) -> str:
    code = str(icao or "").strip().upper()
    return WEATHER_BRAIN_ICAO_ALIASES.get(code, code)


def strategy_of(row: Mapping[str, Any], default_strategy: str = "") -> str:
    strategy = str(row.get("strategy") or "").strip()
    label = str(row.get("label") or "").strip()
    thermal_core_label = str(row.get("thermal_core_label") or "").strip()
    if strategy and strategy not in {"thermal_core_candidate_generator", "daily_shortlist"}:
        return strategy
    return thermal_core_label or label or strategy or default_strategy


def bucket_of(row: Mapping[str, Any]) -> int | None:
    return bucket_int(
        row.get("bucket")
        or row.get("bucket_c")
        or row.get("sample_bucket_c")
        or row.get("inferred_bucket")
        or row.get("manual_watch_bucket")
    )


def candidate_key(row: Mapping[str, Any]) -> tuple[str, str, str, int | None, str]:
    return (
        str(row.get("icao") or "").strip().upper(),
        str(row.get("strategy") or "").strip(),
        str(row.get("side") or "").strip().upper(),
        bucket_of(row),
        str(row.get("source_board") or "").strip(),
    )


def compact_candidate(raw: Mapping[str, Any], *, source_board: str, default_strategy: str = "") -> dict[str, Any] | None:
    icao = str(raw.get("icao") or "").strip().upper()
    if not icao:
        return None
    bucket = bucket_of(raw)
    side = str(raw.get("side") or "").strip().upper()
    if not side and bucket is None:
        side = "WAIT"
    strategy = strategy_of(raw, default_strategy=default_strategy)
    if not strategy:
        strategy = str(raw.get("city_status") or raw.get("priority") or "strategy_context")
    return {
        "icao": icao,
        "city": raw.get("city"),
        "local_date": raw.get("local_date") or raw.get("target_local_date") or raw.get("date_local") or raw.get("trade_local_date"),
        "strategy": strategy,
        "side": side,
        "strategy_bucket": bucket,
        "source_board": source_board,
        "strategy_decision": raw.get("decision") or raw.get("verdict") or raw.get("city_status") or raw.get("lane_status"),
        "strategy_score": raw.get("decision_score") or raw.get("score") or raw.get("priority_score"),
        "strategy_price": raw.get("price") or raw.get("current_price") or raw.get("pre_price") or raw.get("entry_reference"),
        "strategy_reason": raw.get("decision_reason") or raw.get("reason") or raw.get("next_action"),
        "strategy_blockers": listify(raw.get("blockers"))[:8],
        "raw_bucket": raw.get("bucket") or raw.get("bucket_c"),
    }


def collect_candidates(
    *,
    strategy_decision: Mapping[str, Any],
    daily_shortlist: Mapping[str, Any],
    pre_helicopter: Mapping[str, Any],
    edge_radar: Mapping[str, Any],
    thermal_core_generator: Mapping[str, Any],
    strategy_focus: Mapping[str, Any],
) -> list[dict[str, Any]]:
    candidates: dict[tuple[str, str, str, int | None, str], dict[str, Any]] = {}
    for source_board, payload, default_strategy in [
        ("strategy_decision_board", strategy_decision, ""),
        ("polymeteo_2_0_daily_shortlist", daily_shortlist, "daily_shortlist"),
        ("weather_core_pre_helicopter_detector", pre_helicopter, ""),
        ("edge_radar_watchlist_candidates", edge_radar, "edge_radar_watchlist"),
        ("thermal_core_candidate_generator", thermal_core_generator, ""),
    ]:
        for raw in rows(payload):
            candidate = compact_candidate(raw, source_board=source_board, default_strategy=default_strategy)
            if candidate is None:
                continue
            key = candidate_key(candidate)
            candidates[key] = candidate

    for lane in rows(strategy_focus):
        strategy = str(lane.get("strategy") or "")
        for raw in lane.get("top_decisions") or []:
            if isinstance(raw, Mapping):
                candidate = compact_candidate(raw, source_board="strategy_focus_execution_board", default_strategy=strategy)
                if candidate is not None:
                    candidates[candidate_key(candidate)] = candidate
        for raw in lane.get("current_pre_signals") or []:
            if isinstance(raw, Mapping):
                candidate = compact_candidate(raw, source_board="strategy_focus_execution_board", default_strategy=strategy)
                if candidate is not None:
                    candidates[candidate_key(candidate)] = candidate
    return sorted(candidates.values(), key=lambda row: (str(row.get("icao")), str(row.get("source_board")), str(row.get("strategy")), str(row.get("strategy_bucket"))))


def runner_buckets(brain: Mapping[str, Any]) -> set[int]:
    out: set[int] = set()
    for item in brain.get("runner_up_buckets") or []:
        if isinstance(item, Mapping):
            bucket = bucket_int(item.get("bucket"))
            if bucket is not None:
                out.add(bucket)
    return out


def upper_chase_profile_caution(brain: Mapping[str, Any], strategy_bucket: int | None) -> bool:
    primary = bucket_int(brain.get("primary_bucket"))
    if primary is None or strategy_bucket is None or strategy_bucket <= primary:
        return False
    profile = brain.get("city_profile")
    if not isinstance(profile, Mapping):
        return False
    return str(profile.get("head_bias") or "") == "be_skeptical_of_upper_bucket_chase_without_clear_dry_breakout"


def infer_pre_peak_upper_no_bucket(candidate: Mapping[str, Any], brain: Mapping[str, Any]) -> tuple[int | None, str | None]:
    if str(candidate.get("strategy") or "") != "pre_peak_stall_upper_NO":
        return None, None
    if str(candidate.get("side") or "").upper() != "NO":
        return None, None
    primary = bucket_int(brain.get("primary_bucket"))
    runners = brain.get("runner_up_buckets")
    if primary is None or not isinstance(runners, list):
        return None, None
    preferred: list[int] = []
    fallback: list[int] = []
    for item in runners:
        if not isinstance(item, Mapping):
            continue
        bucket = bucket_int(item.get("bucket"))
        if bucket is None or bucket <= primary:
            continue
        fallback.append(bucket)
        roles = set(listify(item.get("roles")))
        support = set(listify(item.get("support")))
        if "next_threshold" in roles or "heating_path_threshold" in support:
            preferred.append(bucket)
    if preferred:
        return min(preferred), "weather_brain_next_threshold_runner"
    if fallback:
        return min(fallback), "weather_brain_upper_runner_fallback"
    return None, None


def choose_gate(
    *,
    candidate: Mapping[str, Any],
    brain: Mapping[str, Any],
    gap: Mapping[str, Any],
    monitor: Mapping[str, Any],
) -> tuple[str, str, int, list[str]]:
    strategy_bucket = bucket_int(candidate.get("strategy_bucket"))
    if not brain:
        return "missing_weather_brain", "strategy city has no weather-brain row", 15, ["build_weather_brain_context_for_city"]
    strategy_bucket = bucket_int(candidate.get("strategy_bucket"))
    if strategy_bucket is None:
        return "strategy_without_bucket", "strategy row has no concrete bucket for weather-brain alignment", 25, ["require_strategy_bucket_before_bucket_decision"]
    gap_priority = str(gap.get("priority") or "P2")
    if gap_priority in ACTIVE_REPAIR_PRIORITIES:
        return (
            "blocked_by_weather_brain_repair",
            f"weather brain has active {gap_priority} repair",
            5,
            ["repair_weather_brain_before_strategy_bucket_use"],
        )
    if str(monitor.get("monitor_status") or "") in {"active_repair_after_truth", "truth_miss_review"}:
        return (
            "blocked_by_settled_truth_monitor",
            "settled truth monitor found a miss or active repair",
            5,
            ["open_truth_lesson_before_strategy_use"],
        )

    primary = bucket_int(brain.get("primary_bucket"))
    runners = runner_buckets(brain)
    brain_verdict = str(brain.get("brain_verdict") or "")
    side = str(candidate.get("side") or "").upper()
    if strategy_bucket == primary:
        if brain_verdict in BUCKET_HOLD_BRAIN_VERDICTS:
            return "weather_brain_bucket_hold_supported", "strategy bucket equals a weather-brain bucket-hold/catchup primary", 82, ["strategy_can_read_bucket_hold_market_catchup"]
        if brain_verdict in SUPPORTIVE_BRAIN_VERDICTS:
            return "weather_brain_primary_aligned", "strategy bucket equals weather-brain primary", 90, ["strategy_can_read_weather_supported_primary"]
        if brain_verdict in CONTEXT_BRAIN_VERDICTS:
            return "primary_visible_but_brain_uncertain", "bucket is primary but brain is uncertain/context-only", 45, ["keep_strategy_watch_until_brain_focus"]
        return "primary_visible_but_brain_blocked", "bucket is visible but brain verdict is blocked/repair", 25, ["repair_or_wait_for_brain_verdict"]
    if strategy_bucket in runners:
        if brain_verdict in CONTEXT_BRAIN_VERDICTS:
            return "runner_visible_but_brain_uncertain", "bucket is runner-up but brain is uncertain/context-only", 40, ["keep_runner_context_but_do_not_promote"]
        return "weather_brain_runner_supported", "strategy bucket is only a weather-brain runner-up", 65, ["strategy_must_keep_neighbor_watch"]
    if upper_chase_profile_caution(brain, strategy_bucket) and side == "YES":
        return (
            "blocked_by_city_profile_upper_chase_caution",
            "city profile says upper bucket needs clear/dry breakout before YES chase",
            20,
            ["require_clear_dry_breakout_or_keep_wait"],
        )
    if side == "NO" and primary is not None and strategy_bucket > primary and upper_chase_profile_caution(brain, strategy_bucket):
        return "profile_supports_upper_no_caution", "upper bucket is above primary and city profile warns against upper chase", 70, ["require_strategy_to_reference_profile_brake"]
    return "strategy_contradicts_weather_brain", "strategy bucket is not primary or runner in weather brain", 10, ["block_or_reprice_strategy_bucket_against_weather_brain"]


def build_row(candidate: Mapping[str, Any], brain: Mapping[str, Any], gap: Mapping[str, Any], monitor: Mapping[str, Any]) -> dict[str, Any]:
    candidate_local = dict(candidate)
    local_date_inferred_from = None
    if not candidate_local.get("local_date") and brain.get("local_date"):
        candidate_local["local_date"] = brain.get("local_date")
        local_date_inferred_from = "weather_brain_decision_board"
    inferred_bucket_from = None
    if bucket_int(candidate_local.get("strategy_bucket")) is None:
        inferred_bucket, inferred_bucket_from = infer_pre_peak_upper_no_bucket(candidate_local, brain)
        if inferred_bucket is not None:
            candidate_local["strategy_bucket"] = inferred_bucket
    gate, reason, score, fixes = choose_gate(candidate=candidate_local, brain=brain, gap=gap, monitor=monitor)
    candidate_icao = str(candidate.get("icao") or "").strip().upper()
    weather_brain_icao = brain_lookup_icao(candidate_icao)
    return {
        **candidate_local,
        "weather_brain_icao": weather_brain_icao,
        "weather_brain_icao_alias_used": bool(candidate_icao and candidate_icao != weather_brain_icao),
        "local_date_inferred_from": local_date_inferred_from,
        "bucket_inferred_from": inferred_bucket_from,
        "weather_brain_gate": gate,
        "alignment_reason": reason,
        "alignment_score": score,
        "brain_verdict": brain.get("brain_verdict"),
        "brain_primary_bucket": brain.get("primary_bucket"),
        "brain_runner_buckets": sorted(runner_buckets(brain)),
        "brain_confidence": brain.get("confidence"),
        "brain_bucket_risk": brain.get("bucket_risk"),
        "brain_source_trust": brain.get("source_trust"),
        "city_profile": brain.get("city_profile") or {},
        "city_profile_confidence": brain.get("city_profile_confidence"),
        "gap_priority": gap.get("priority"),
        "brain_gaps": gap.get("brain_gaps") or [],
        "truth_audit_verdict": gap.get("truth_audit_verdict"),
        "settled_monitor_status": monitor.get("monitor_status"),
        "required_strategy_fix": fixes,
        "strategy_bucket_weather_supported": gate in {"weather_brain_primary_aligned", "weather_brain_runner_supported", "profile_supports_upper_no_caution", "weather_brain_bucket_hold_supported"},
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used_for_weather_brain": False,
        "strategy_inputs_used_for_weather_brain": False,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
    }


def build_payload(
    *,
    brain_json: Path = BRAIN_JSON,
    gap_json: Path = GAP_JSON,
    monitor_json: Path = MONITOR_JSON,
    strategy_decision_json: Path = STRATEGY_DECISION_JSON,
    strategy_focus_json: Path = STRATEGY_FOCUS_JSON,
    daily_shortlist_json: Path = DAILY_SHORTLIST_JSON,
    pre_helicopter_json: Path = PRE_HELICOPTER_JSON,
    edge_radar_json: Path = EDGE_RADAR_JSON,
    thermal_core_generator_json: Path = THERMAL_CORE_GENERATOR_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    brain_by_icao = by_icao(read_json(brain_json))
    gap_by_icao = by_icao(read_json(gap_json))
    monitor_by_icao = by_icao(read_json(monitor_json))
    candidates = collect_candidates(
        strategy_decision=read_json(strategy_decision_json),
        daily_shortlist=read_json(daily_shortlist_json),
        pre_helicopter=read_json(pre_helicopter_json),
        edge_radar=read_json(edge_radar_json),
        thermal_core_generator=read_json(thermal_core_generator_json),
        strategy_focus=read_json(strategy_focus_json),
    )
    out_rows = [
        build_row(
            candidate,
            brain_by_icao.get(brain_lookup_icao(candidate.get("icao")), {}),
            gap_by_icao.get(brain_lookup_icao(candidate.get("icao")), {}),
            monitor_by_icao.get(brain_lookup_icao(candidate.get("icao")), {}),
        )
        for candidate in candidates
    ]
    out_rows.sort(key=lambda row: (-int(row.get("alignment_score") or 0), str(row.get("weather_brain_gate")), str(row.get("icao"))))
    by_gate = Counter(str(row.get("weather_brain_gate")) for row in out_rows)
    by_source = Counter(str(row.get("source_board")) for row in out_rows)
    by_strategy = Counter(str(row.get("strategy")) for row in out_rows)
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_strategy_alignment_board",
        "read_only": True,
        "model_quality_only": True,
        "market_inputs_used_for_weather_brain": False,
        "strategy_inputs_used_for_weather_brain": False,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "by_weather_brain_gate": dict(by_gate),
            "by_source_board": dict(by_source),
            "by_strategy": dict(by_strategy),
            "supported_rows": sum(1 for row in out_rows if row.get("strategy_bucket_weather_supported")),
            "blocked_or_contradicted_icaos": sorted(
                {
                    str(row.get("icao"))
                    for row in out_rows
                    if str(row.get("weather_brain_gate")) in {
                        "blocked_by_weather_brain_repair",
                        "blocked_by_settled_truth_monitor",
                        "blocked_by_city_profile_upper_chase_caution",
                        "strategy_contradicts_weather_brain",
                    }
                }
            ),
            "strategy_without_bucket_icaos": sorted({str(row.get("icao")) for row in out_rows if row.get("weather_brain_gate") == "strategy_without_bucket"}),
            "top_supported": [
                {
                    "icao": row.get("icao"),
                    "strategy": row.get("strategy"),
                    "bucket": row.get("strategy_bucket"),
                    "gate": row.get("weather_brain_gate"),
                    "brain_primary": row.get("brain_primary_bucket"),
                }
                for row in out_rows
                if row.get("strategy_bucket_weather_supported")
            ][:12],
        },
        "rows": out_rows,
        "source_paths": {
            "brain_json": str(brain_json),
            "gap_json": str(gap_json),
            "monitor_json": str(monitor_json),
            "strategy_decision_json": str(strategy_decision_json),
            "strategy_focus_json": str(strategy_focus_json),
            "daily_shortlist_json": str(daily_shortlist_json),
            "pre_helicopter_json": str(pre_helicopter_json),
            "edge_radar_json": str(edge_radar_json),
            "thermal_core_generator_json": str(thermal_core_generator_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Strategy Alignment Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only weather-brain strategy alignment**. No orders, no live flags, no risk-limit changes.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By gate: `{summary.get('by_weather_brain_gate')}`",
        f"- Supported rows: **{summary.get('supported_rows')}**",
        "",
        "| Gate | ICAO | Source | Strategy | Side | Bucket | Brain | Primary | Runners | Gap | Reason |",
        "|---|---:|---|---|---:|---:|---|---:|---|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {gate} | `{icao}` | {source} | {strategy} | {side} | {bucket} | {brain} | {primary} | {runners} | {gap} | {reason} |".format(
                gate=row.get("weather_brain_gate"),
                icao=row.get("icao"),
                source=row.get("source_board"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("strategy_bucket"),
                brain=row.get("brain_verdict"),
                primary=row.get("brain_primary_bucket"),
                runners=",".join(str(item) for item in row.get("brain_runner_buckets") or []),
                gap=row.get("gap_priority"),
                reason=row.get("alignment_reason"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "weather_brain_gate",
    "alignment_score",
    "icao",
    "city",
    "local_date",
    "local_date_inferred_from",
    "source_board",
    "strategy",
    "side",
    "strategy_bucket",
    "strategy_decision",
    "strategy_price",
    "brain_verdict",
    "brain_primary_bucket",
    "brain_runner_buckets",
    "brain_confidence",
    "city_profile",
    "gap_priority",
    "brain_gaps",
    "truth_audit_verdict",
    "settled_monitor_status",
    "required_strategy_fix",
    "alignment_reason",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if not isinstance(row, Mapping):
                continue
            flat = dict(row)
            flat["brain_runner_buckets"] = ";".join(str(item) for item in row.get("brain_runner_buckets") or [])
            flat["brain_gaps"] = ";".join(str(item) for item in row.get("brain_gaps") or [])
            flat["required_strategy_fix"] = ";".join(str(item) for item in row.get("required_strategy_fix") or [])
            flat["city_profile"] = json.dumps(row.get("city_profile") or {}, ensure_ascii=False, sort_keys=True)
            writer.writerow(flat)


def run_weather_brain_strategy_alignment_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_strategy_alignment_board()
    summary = payload["summary"]
    print(
        "weather_brain_strategy_alignment_board "
        f"rows={summary['rows']} gates={summary['by_weather_brain_gate']} "
        f"supported={summary['supported_rows']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
