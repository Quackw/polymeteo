#!/usr/bin/env python3
"""Build the all-city YES ladder candidate report.

This layer is deliberately shadow-only. It extracts YES-side ideas from the
weatherbot integration layer, separates real breakout setups from noisy value
watches, and appends the candidates to a training history. It never places an
order and never changes live BUY/WAIT/NO strength.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


SOURCE_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_weatherbot_integration_shadow.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_yes_ladder_candidates.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_yes_ladder_candidates.md"
RADAR_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_yes_lr_radar.json"
RADAR_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_yes_lr_radar.md"
HISTORY_JSONL = BASE_DIR / "data" / "polymeteo_2_0_yes_ladder_candidates_history.jsonl"

STRATEGY_CODE = "YES_LR"
STRATEGY_NAME = "YES LR"
YES_ACTIONS = {"YES_ladder_hot", "YES_next_bucket_breakout", "YES_value_watch"}
BREAKOUT_ACTIONS = {"YES_ladder_hot", "YES_next_bucket_breakout"}
PEAK_RISK_STATES = {"PEAK_LOCKED", "STALLING", "PAST_PEAK"}
STRONG_MARKET_LEADER_FLAG = "against_strong_market_leader"
MAJOR_BLOCK_FLAGS = {
    "contract_below_observed_max",
    "lte_breached_by_observed_max",
    "market_wu_conflict",
    "raw_wu_conflict",
    "source_conflict",
}
CAUTION_FLAGS = {
    "against_strong_market_leader",
    "far_above_market_leader",
    "far_above_observed_max",
    "thin_tail_contract",
    "bias_gate_block",
    "herbie_dangerous",
    "weak_calibration",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def rows_from(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, dict)]
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    return []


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
    if parsed > 1.0 and parsed <= 100.0:
        parsed /= 100.0
    if parsed < 0.0 or parsed > 1.0:
        return None
    return parsed


def pct(value: Any) -> str:
    parsed = probability(value)
    if parsed is None:
        return "n/a"
    return f"{parsed * 100.0:.1f}%"


def bucket(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return int(round(parsed))


def bucket_touched(row: Mapping[str, Any]) -> bool:
    current_bucket = bucket(row.get("bucket_c"))
    observed_max = safe_float(row.get("observed_max_c"))
    if current_bucket is None or observed_max is None:
        return False
    return int(round(observed_max)) == current_bucket and observed_max >= current_bucket - 0.05


def strong_market_leader_override(row: Mapping[str, Any], *, row_flags: set[str]) -> bool:
    if STRONG_MARKET_LEADER_FLAG not in row_flags:
        return True
    action = str(row.get("v2_action") or "")
    market_price = probability(row.get("market_probability"))
    model_prob = probability(row.get("model_probability"))
    forecast_tmax = safe_float(row.get("forecast_tmax_c"))
    mean_true_tmax = safe_float(row.get("mean_true_tmax_c"))
    target_bucket = bucket(row.get("bucket_c"))

    if action != "YES_ladder_hot" or not bucket_touched(row):
        return False
    if target_bucket is None or market_price is None or model_prob is None:
        return False
    if market_price > 0.35 or model_prob < 0.74:
        return False
    if forecast_tmax is not None and forecast_tmax > target_bucket + 0.4:
        return False
    if mean_true_tmax is not None and mean_true_tmax > target_bucket + 0.4:
        return False
    return True


def flags_from(row: Mapping[str, Any]) -> tuple[str, ...]:
    raw = row.get("flags") or row.get("warning_flags") or row.get("risk_flags") or []
    if isinstance(raw, str):
        return tuple(part.strip() for part in raw.replace(";", ",").split(",") if part.strip())
    if isinstance(raw, Iterable) and not isinstance(raw, (bytes, Mapping)):
        return tuple(str(part).strip() for part in raw if str(part).strip())
    return tuple()


def first_ladder_leg(row: Mapping[str, Any]) -> Mapping[str, Any]:
    legs = row.get("ladder_legs")
    if isinstance(legs, list) and legs and isinstance(legs[0], Mapping):
        return legs[0]
    return {}


def yes_category(action: str) -> str:
    if action == "YES_ladder_hot":
        return "touched_bucket"
    if action == "YES_next_bucket_breakout":
        return "next_bucket"
    return "value_watch"


def blockers_for(row: Mapping[str, Any], *, reference_date: str) -> list[str]:
    action = str(row.get("v2_action") or "")
    market_price = probability(row.get("market_probability"))
    row_flags = set(flags_from(row))
    blockers: list[str] = []
    local_date = str(row.get("local_date") or "").strip()

    if row_flags & MAJOR_BLOCK_FLAGS:
        blockers.append("major_source_or_bucket_block")
    if not strong_market_leader_override(row, row_flags=row_flags):
        blockers.append("strong_market_leader_not_overridden")
    if action == "YES_value_watch":
        blockers.append("value_watch_not_breakout")
    if market_price is None:
        blockers.append("missing_market_price")
    elif market_price < 0.005:
        blockers.append("price_too_low_to_verify_liquidity")
    elif market_price > 0.65:
        blockers.append("price_too_mature")
    if str(row.get("truth_finality") or "").lower() == "confirmed":
        blockers.append("historical_confirmed_not_current_trade")
    if local_date and local_date < reference_date:
        blockers.append("historical_date_not_current_trade")
    if str(row.get("day_state") or "").upper() == "PEAK_LOCKED" and action == "YES_value_watch":
        blockers.append("peak_locked_value_watch")
    return blockers


def caution_for(row: Mapping[str, Any]) -> list[str]:
    row_flags = set(flags_from(row))
    caution = sorted(row_flags & CAUTION_FLAGS)
    if str(row.get("source_quality_grade") or "").upper() == "C":
        caution.append("source_quality_C")
    return caution


def operator_bucket(row: Mapping[str, Any], blockers: Sequence[str], caution: Sequence[str]) -> str:
    action = str(row.get("v2_action") or "")
    if blockers:
        return "YES_BLOCKED"
    if action in BREAKOUT_ACTIONS and not caution:
        return "YES_BREAKOUT_CLEAN"
    if action in BREAKOUT_ACTIONS:
        return "YES_BREAKOUT_WATCH"
    return "YES_VALUE_WATCH"


def yes_lr_state(row: Mapping[str, Any], blockers: Sequence[str], caution: Sequence[str]) -> str:
    action = str(row.get("v2_action") or "")
    if blockers:
        return "YES_BLOCKED"
    if action == "YES_value_watch":
        return "YES_WATCH"
    if action == "YES_next_bucket_breakout":
        return "YES_NEXT"
    if action != "YES_ladder_hot":
        return "YES_WATCH"

    market_price = probability(row.get("market_probability"))
    edge_pp = safe_float(row.get("edge_pp")) or 0.0
    day_state = str(row.get("day_state") or "").upper()
    source_grade = str(row.get("source_quality_grade") or "").upper()
    if caution:
        return "YES_NEXT"
    if market_price is None or not (0.005 <= market_price <= 0.35):
        return "YES_NEXT"
    if edge_pp < 12.0:
        return "YES_NEXT"
    if source_grade == "C" or day_state in PEAK_RISK_STATES:
        return "YES_NEXT"
    return "YES_HOT"


def yes_lr_stake_usd(state: str, edge_pp: Optional[float]) -> float:
    if state != "YES_HOT":
        return 0.0
    return 2.0 if (edge_pp or 0.0) >= 20.0 else 1.0


def row_key(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("generated_at_utc") or ""),
            str(row.get("icao") or ""),
            str(row.get("local_date") or ""),
            str(row.get("bucket_c") or ""),
            str(row.get("action") or ""),
        ]
    )


def normalize_yes_row(
    row: Mapping[str, Any], *, generated_at_utc: str, reference_date: str
) -> Optional[dict[str, Any]]:
    action = str(row.get("v2_action") or "")
    if action not in YES_ACTIONS and str(row.get("side") or "").upper() != "YES":
        return None

    leg = first_ladder_leg(row)
    model_probability = probability(row.get("model_probability"))
    market_probability = probability(row.get("market_probability"))
    edge_pp = safe_float(row.get("edge_pp"))
    row_flags = flags_from(row)
    blockers = blockers_for(row, reference_date=reference_date)
    caution = caution_for(row)
    category = yes_category(action)
    bucket_label = operator_bucket(row, blockers, caution)
    state = yes_lr_state(row, blockers, caution)
    future_micro_candidate = state == "YES_HOT"
    suggested_shadow_stake = yes_lr_stake_usd(state, edge_pp)

    item = {
        "generated_at_utc": generated_at_utc,
        "strategy": STRATEGY_NAME,
        "strategy_code": STRATEGY_CODE,
        "mode": "shadow_only",
        "live_enabled": False,
        "future_micro_candidate": future_micro_candidate,
        "yes_lr_state": state,
        "yes_lr_micro_allowed": state == "YES_HOT",
        "yes_lr_collection_mode": "micro_candidate" if state == "YES_HOT" else "shadow_closeout",
        "micro_live_policy": "YES_HOT_ONLY",
        "operator_bucket": bucket_label,
        "category": category,
        "action": action,
        "side": "YES",
        "icao": str(row.get("icao") or "").upper(),
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "bucket_c": bucket(row.get("bucket_c")),
        "model_probability": model_probability,
        "market_probability": market_probability,
        "edge_pp": edge_pp,
        "confidence": row.get("confidence"),
        "reason": row.get("reason"),
        "day_state": row.get("day_state"),
        "truth_finality": row.get("truth_finality"),
        "source_quality_grade": row.get("source_quality_grade"),
        "flags": list(row_flags),
        "blockers": blockers,
        "caution": caution,
        "ladder_status": row.get("ladder_status"),
        "ladder_shape": row.get("ladder_shape"),
        "shadow_stake_usd": suggested_shadow_stake,
        "ladder_leg": dict(leg),
        "polymarket_url": row.get("polymarket_url"),
    }
    item["candidate_key"] = row_key(item)
    return item


def build_yes_candidates(
    rows: Sequence[Mapping[str, Any]], *, generated_at_utc: str, reference_date: str
) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row in rows:
        item = normalize_yes_row(row, generated_at_utc=generated_at_utc, reference_date=reference_date)
        if item is not None:
            output.append(item)
    rank = {
        "YES_HOT": 0,
        "YES_NEXT": 1,
        "YES_WATCH": 2,
        "YES_BLOCKED": 3,
        "YES_BREAKOUT_CLEAN": 0,
        "YES_BREAKOUT_WATCH": 1,
        "YES_VALUE_WATCH": 2,
    }
    action_rank = {"YES_ladder_hot": 0, "YES_next_bucket_breakout": 1, "YES_value_watch": 2}
    return sorted(
        output,
        key=lambda item: (
            rank.get(str(item.get("yes_lr_state")), 9),
            rank.get(str(item.get("operator_bucket")), 9),
            action_rank.get(str(item.get("action")), 9),
            -float(item.get("edge_pp") or 0.0),
            str(item.get("icao") or ""),
            float(item.get("bucket_c") or -999),
        ),
    )


def summarize(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    by_yes_lr_state = Counter(str(row.get("yes_lr_state") or "unknown") for row in rows)
    by_operator_bucket = Counter(str(row.get("operator_bucket") or "unknown") for row in rows)
    by_action = Counter(str(row.get("action") or "unknown") for row in rows)
    by_city: dict[str, Counter[str]] = defaultdict(Counter)
    blocker_counts: Counter[str] = Counter()
    for row in rows:
        by_city[str(row.get("icao") or row.get("city") or "unknown")][str(row.get("operator_bucket"))] += 1
        blocker_counts.update(str(item) for item in row.get("blockers") or [])
    top = [
        {
            "yes_lr_state": row.get("yes_lr_state"),
            "operator_bucket": row.get("operator_bucket"),
            "action": row.get("action"),
            "icao": row.get("icao"),
            "city": row.get("city"),
            "bucket_c": row.get("bucket_c"),
            "edge_pp": row.get("edge_pp"),
            "market_probability": row.get("market_probability"),
            "model_probability": row.get("model_probability"),
            "shadow_stake_usd": row.get("shadow_stake_usd"),
            "blockers": row.get("blockers"),
            "caution": row.get("caution"),
        }
        for row in rows[:12]
    ]
    return {
        "strategy": STRATEGY_NAME,
        "strategy_code": STRATEGY_CODE,
        "rows": len(rows),
        "future_micro_candidates": sum(1 for row in rows if row.get("future_micro_candidate")),
        "micro_live_policy": "YES_HOT_ONLY",
        "yes_hot_count": by_yes_lr_state.get("YES_HOT", 0),
        "yes_next_count": by_yes_lr_state.get("YES_NEXT", 0),
        "yes_watch_count": by_yes_lr_state.get("YES_WATCH", 0),
        "yes_blocked_count": by_yes_lr_state.get("YES_BLOCKED", 0),
        "by_yes_lr_state": dict(sorted(by_yes_lr_state.items())),
        "by_operator_bucket": dict(sorted(by_operator_bucket.items())),
        "by_action": dict(sorted(by_action.items())),
        "by_city": {
            city: dict(counter)
            for city, counter in sorted(
                by_city.items(), key=lambda item: sum(item[1].values()), reverse=True
            )
        },
        "blockers": dict(blocker_counts.most_common()),
        "top": top,
    }


def append_history(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Polymeteo 2.0 YES LR Radar",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Strategy: **YES LR**. Mode: **shadow-first**. Only `YES_HOT` is allowed to become a micro-live candidate; `YES_NEXT` stays in closeout collection.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- YES LR states: `{summary.get('by_yes_lr_state')}`",
        f"- Future micro candidates: **{summary.get('future_micro_candidates')}**",
        f"- Micro-live policy: **{summary.get('micro_live_policy')}**",
        f"- By bucket: `{summary.get('by_operator_bucket')}`",
        f"- By action: `{summary.get('by_action')}`",
        f"- Blockers: `{summary.get('blockers')}`",
        "",
        "## Candidates",
        "",
        "| YES LR | Bucket | City | T | Action | Model | Market | Edge | Stake | Blockers | Caution |",
        "|---|---|---|---:|---|---:|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('yes_lr_state')} | {row.get('operator_bucket')} | {row.get('city')} / {row.get('icao')} | "
            f"{row.get('bucket_c')} | {row.get('action')} | {pct(row.get('model_probability'))} | "
            f"{pct(row.get('market_probability'))} | {row.get('edge_pp')}pp | "
            f"${row.get('shadow_stake_usd')} | `{row.get('blockers')}` | `{row.get('caution')}` |"
        )
    lines.extend(
        [
            "",
            "## Reading",
            "",
            "- `YES_HOT`: touched/current breakout, price still cheap, no blockers/caution; the only $1-$2 micro-live candidate.",
            "- `YES_NEXT`: next-bucket breakout shape exists, but still needs 1-2 days closeout before live use.",
            "- `YES_WATCH`: model says market is cheap, but no breakout confirmation.",
            "- `YES_BLOCKED`: useful training sample, not a trade candidate.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_yes_ladder_candidates(
    *,
    source_json: Path = SOURCE_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    radar_json: Path = RADAR_JSON,
    radar_md: Path = RADAR_MD,
    history_jsonl: Path = HISTORY_JSONL,
    append_to_history: bool = True,
    reference_date: Optional[str] = None,
) -> Dict[str, Any]:
    generated_at = now_utc()
    ref_date = reference_date or datetime.now(timezone.utc).date().isoformat()
    source_payload = read_json(source_json, {})
    source_rows = rows_from(source_payload)
    rows = build_yes_candidates(source_rows, generated_at_utc=generated_at, reference_date=ref_date)
    payload: Dict[str, Any] = {
        "generated_at_utc": generated_at,
        "strategy": STRATEGY_NAME,
        "strategy_code": STRATEGY_CODE,
        "mode": "shadow_only",
        "schema_version": 2,
        "reference_date": ref_date,
        "source_path": str(source_json),
        "output_aliases": {"yes_ladder": str(output_json), "yes_lr_radar": str(radar_json)},
        "summary": summarize(rows),
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    radar_json.parent.mkdir(parents=True, exist_ok=True)
    radar_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    radar_md.write_text(render_markdown(payload), encoding="utf-8")
    if append_to_history:
        append_history(history_jsonl, rows)
    return payload


def main() -> int:
    payload = run_yes_ladder_candidates()
    summary = payload.get("summary") or {}
    print(
        "yes_ladder_candidates "
        f"rows={summary.get('rows')} "
        f"future_micro={summary.get('future_micro_candidates')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
