#!/usr/bin/env python3
"""Record shadow near-miss trade lessons from the current shortlist.

This layer is intentionally read-only with respect to trading. It does not
place orders, does not touch live flags, and does not write micro-live entries.
It turns every current shortlist row into a durable learning observation so the
operator/model can later study why a trade was accepted, rejected, or ignored.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from trading.project_auto_paper_executor import DAILY_SHORTLIST_JSON, read_json, shortlist_rows, write_json  # noqa: E402
from trading.project_auto_trading_bot import AUTO_BOT_REPORT_JSON, good_trade_detector  # noqa: E402
from project_paths import BASE_DIR, data_file  # noqa: E402
from trading.project_trade_tickets import safe_float  # noqa: E402


PREVIEW_GATE_LOG_CSV = BASE_DIR / "reports" / "analysis" / "preview_gate_log.csv"
SHADOW_LEARNING_JSONL = data_file("shadow_learning_firehose.jsonl")
SHADOW_LEARNING_STATE_JSON = data_file("shadow_learning_firehose_state.json")
SHADOW_LEARNING_REPORT_JSON = BASE_DIR / "reports" / "analysis" / "shadow_learning_firehose.json"
SHADOW_LEARNING_REPORT_MD = BASE_DIR / "reports" / "analysis" / "shadow_learning_firehose.md"
SCHEMA_VERSION = 1


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def append_jsonl(path: Path, row: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) + "\n")


def read_preview_rows(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except OSError:
        return []


def latest_preview_by_icao(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Mapping[str, Any]]:
    latest: Dict[str, Mapping[str, Any]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        previous = latest.get(icao)
        if previous is None:
            latest[icao] = row
            continue
        row_time = str(row.get("updated_at_utc") or row.get("preview_last_seen_at_utc") or "")
        prev_time = str(previous.get("updated_at_utc") or previous.get("preview_last_seen_at_utc") or "")
        if row_time >= prev_time:
            latest[icao] = row
    return latest


def auto_bot_skips_by_key(payload: Mapping[str, Any]) -> Dict[str, Mapping[str, Any]]:
    output: Dict[str, Mapping[str, Any]] = {}
    skipped = payload.get("skipped") if isinstance(payload, Mapping) else []
    if not isinstance(skipped, list):
        return output
    for row in skipped:
        if not isinstance(row, Mapping):
            continue
        key = identity_key(row)
        if key:
            output[key] = row
    return output


def normalize_side(value: Any) -> str:
    return str(value or "").strip().upper()


def bucket_token(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return str(value or "").strip()
    if abs(parsed - round(parsed)) < 1e-9:
        return str(int(round(parsed)))
    return f"{parsed:.1f}"


def identity_key(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("local_date") or ""),
            str(row.get("icao") or "").strip().upper(),
            bucket_token(row.get("bucket_c")),
            normalize_side(row.get("side")),
        ]
    )


def state_key(row: Mapping[str, Any]) -> str:
    parts = [
        identity_key(row),
        str(row.get("operator_action") or row.get("desk_action") or ""),
        str(row.get("polymarket_url") or ""),
    ]
    digest = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]
    return f"{identity_key(row)}|{digest}"


def text_blob(row: Mapping[str, Any]) -> str:
    return " ".join(
        str(row.get(key) or "").lower()
        for key in (
            "rule_match",
            "operator_action",
            "desk_action",
            "strategy_code",
            "strategy",
            "reason",
            "edge_radar_recommendation",
            "edge_radar_labels",
        )
    )


def learning_class(row: Mapping[str, Any]) -> str:
    thermal_label = str(row.get("thermal_core_label") or "").strip()
    if thermal_label == "confirmed_bucket_lag":
        return "THERMAL_CORE_confirmed_bucket_lag"
    if thermal_label == "post_peak_upper_NO":
        return "THERMAL_CORE_post_peak_upper_NO"
    if thermal_label == "fast_warm_breakout":
        return "THERMAL_CORE_fast_warm_breakout"
    if thermal_label == "yes_ladder_hot":
        return "THERMAL_CORE_yes_ladder_hot"
    if thermal_label == "source_conflict_block":
        return "THERMAL_CORE_source_conflict_block"
    if row.get("edge_radar_watchlist"):
        return "EDGE_RADAR_shadow_watchlist"
    side = normalize_side(row.get("side"))
    text = text_blob(row)
    edge = safe_float(row.get("edge_pct")) or 0.0
    action = str(row.get("operator_action") or row.get("desk_action") or "").strip().upper()
    city_status = str(row.get("city_status") or "").strip().lower()
    if side == "DO_NOT_TOUCH":
        return "avoid_bad_yes_or_do_not_touch_observation"
    if side == "WAIT":
        return "wait_observation"
    if side == "NO":
        if "upper_neighbor" in text or "upper-neighbor" in text or "tail" in text:
            return "NO_upper_neighbor_overpriced"
        if "no review" in text or city_status == "search_no" or edge <= -12.0:
            return "NO_market_overpriced_review"
        return "NO_shadow_candidate"
    if side == "YES":
        if "yes_lr" in text or "yes ladder" in text or "breakout" in text or "next" in text:
            return "YES_LR_breakout_shadow"
        if "touched" in text or "hot" in text:
            return "YES_touched_bucket_shadow"
        return "YES_unproven_shadow"
    if action in {"DO_NOT_TOUCH", "WAIT"}:
        return "avoid_bad_yes_or_wait_observation"
    return "market_observation"


def preview_learning_class(row: Mapping[str, Any]) -> str:
    action = str(row.get("action_candidate") or "").strip().lower()
    ops_tag = str(row.get("ops_tag") or "").strip().lower()
    verdict = str(row.get("preview_verdict") or "").strip().lower()
    if "promotion" in action or "promotion" in ops_tag:
        return "promotion_review_candidate"
    if action.startswith("hold_") or "maturity" in ops_tag:
        return "maturity_or_policy_block"
    if action in {"watch_only", "watch"}:
        return "market_watch_observation"
    if verdict == "needs_review":
        return "preview_needs_review_candidate"
    return "preview_gate_observation"


def non_trade_reason(
    row: Mapping[str, Any],
    *,
    auto_skip: Optional[Mapping[str, Any]],
    preview: Optional[Mapping[str, Any]],
) -> str:
    if auto_skip and auto_skip.get("reason"):
        return f"auto_bot:{auto_skip.get('reason')}"
    if preview:
        reason = str(preview.get("blocking_reason") or preview.get("decision_reason") or "").strip()
        verdict = str(preview.get("preview_verdict") or "").strip()
        if reason:
            return f"preview_gate:{reason}"
        if verdict and verdict not in {"pass", "allow"}:
            return f"preview_gate:{verdict}"
    side = normalize_side(row.get("side"))
    if side not in {"YES", "NO"}:
        return f"side:{side or 'missing'}"
    return "not_selected_by_strict_trade_gate"


def pressure_class(row: Mapping[str, Any], preview: Optional[Mapping[str, Any]]) -> str:
    priority = str(row.get("priority") or "").strip().lower()
    confidence = str(row.get("confidence") or "").strip().lower()
    edge = abs(safe_float(row.get("edge_pct")) or 0.0)
    side = normalize_side(row.get("side"))
    if side in {"YES", "NO"} and priority == "high" and confidence in {"high", "medium"} and edge >= 15.0:
        return "near_miss_high_value"
    if side in {"YES", "NO"} and priority in {"high", "medium"} and edge >= 8.0:
        return "near_miss_medium_value"
    if preview and str(preview.get("preview_verdict") or "").strip() in {"needs_review", "block_preview"}:
        return "blocked_preview_learning"
    return "background_learning"


def compact_good_trade(row: Mapping[str, Any]) -> Dict[str, Any]:
    side = normalize_side(row.get("side"))
    if side not in {"YES", "NO"}:
        return {"status": "not_applicable", "branch": None, "blockers": []}
    verdict = good_trade_detector(row)
    return {
        "status": verdict.get("status"),
        "branch": verdict.get("branch"),
        "operator_trade_class": verdict.get("operator_trade_class"),
        "blockers": list(verdict.get("blockers") or []),
        "warnings": list(verdict.get("warnings") or []),
    }


def fingerprint(row: Mapping[str, Any]) -> str:
    payload = {
        key: row.get(key)
        for key in (
            "side",
            "edge_pct",
            "confidence",
            "priority",
            "priority_score",
            "operator_action",
            "learning_class",
            "non_trade_reason",
            "pressure_class",
            "preview_verdict",
            "preview_status",
            "preview_blocking_reason",
            "good_trade_status",
            "good_trade_branch",
            "good_trade_blockers",
            "strategy",
            "strategy_code",
            "shadow_closeout_side",
            "edge_radar_watchlist",
            "edge_radar_labels",
            "edge_radar_recommendation",
            "market_unit",
            "actual_market_bucket",
            "current_market_bucket",
            "thermal_core_label",
            "thermal_core_trade_permission",
            "thermal_core_class",
            "thermal_core_reason",
        )
    }
    return hashlib.sha1(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def build_learning_rows(
    shortlist: Sequence[Mapping[str, Any]],
    *,
    preview_by_icao: Mapping[str, Mapping[str, Any]],
    auto_skips: Mapping[str, Mapping[str, Any]],
    timestamp_utc: str,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for source in shortlist:
        icao = str(source.get("icao") or "").strip().upper()
        preview = preview_by_icao.get(icao)
        skip = auto_skips.get(identity_key(source))
        good_trade = compact_good_trade(source)
        row: Dict[str, Any] = {
            "timestamp_utc": timestamp_utc,
            "schema_version": SCHEMA_VERSION,
            "mode": "shadow_learning",
            "record_source": "daily_shortlist",
            "source": "shadow_learning_firehose",
            "execution_logged_only": True,
            "no_auto_execution": True,
            "real_polymarket_order_sent": False,
            "paper_execution": False,
            "state_key": state_key(source),
            "identity_key": identity_key(source),
            "icao": icao,
            "city": source.get("city") or source.get("icao"),
            "local_date": source.get("local_date"),
            "bucket_c": source.get("bucket_c"),
            "side": source.get("side"),
            "price": source.get("no_price") if normalize_side(source.get("side")) == "NO" else source.get("yes_probability"),
            "yes_probability": source.get("yes_probability"),
            "no_price": source.get("no_price"),
            "edge_pct": source.get("edge_pct"),
            "confidence": source.get("confidence"),
            "priority": source.get("priority"),
            "priority_score": source.get("priority_score"),
            "city_status": source.get("city_status"),
            "trust_level": source.get("trust_level"),
            "operator_action": source.get("operator_action") or source.get("desk_action"),
            "strategy": source.get("strategy"),
            "strategy_code": source.get("strategy_code"),
            "shadow_closeout_side": source.get("shadow_closeout_side"),
            "rule_match": source.get("rule_match"),
            "rule_beneficial_rate": source.get("rule_beneficial_rate"),
            "window_type": source.get("window_type"),
            "regime": source.get("regime"),
            "reason": source.get("reason"),
            "polymarket_url": source.get("polymarket_url"),
            "edge_radar_watchlist": source.get("edge_radar_watchlist"),
            "edge_radar_labels": source.get("edge_radar_labels"),
            "edge_radar_recommendation": source.get("edge_radar_recommendation"),
            "edge_radar_best_win_rate": source.get("edge_radar_best_win_rate"),
            "edge_radar_best_closed": source.get("edge_radar_best_closed"),
            "market_unit": source.get("market_unit"),
            "actual_market_bucket": source.get("actual_market_bucket"),
            "current_market_bucket": source.get("current_market_bucket"),
            "thermal_core_available": source.get("thermal_core_available"),
            "thermal_core_label": source.get("thermal_core_label"),
            "thermal_core_trade_permission": source.get("thermal_core_trade_permission"),
            "thermal_core_class": source.get("thermal_core_class"),
            "thermal_core_reason": source.get("thermal_core_reason"),
            "thermal_core_points": source.get("thermal_core_points"),
            "thermal_core_current_c": source.get("thermal_core_current_c"),
            "thermal_core_day_max_c": source.get("thermal_core_day_max_c"),
            "thermal_core_peak_local": source.get("thermal_core_peak_local"),
            "thermal_core_warm_rate_30m_c_h": source.get("thermal_core_warm_rate_30m_c_h"),
            "thermal_core_warm_rate_60m_c_h": source.get("thermal_core_warm_rate_60m_c_h"),
            "thermal_core_warm_rate_120m_c_h": source.get("thermal_core_warm_rate_120m_c_h"),
            "thermal_core_expected_remaining_gain_c": source.get("thermal_core_expected_remaining_gain_c"),
            "learning_class": learning_class(source),
            "preview_verdict": preview.get("preview_verdict") if preview else None,
            "preview_status": preview.get("preview_status") if preview else None,
            "preview_blocking_reason": preview.get("blocking_reason") if preview else None,
            "preview_cycles_in_state": preview.get("preview_cycles_in_state") if preview else None,
            "preview_transition_count": preview.get("preview_transition_count") if preview else None,
            "good_trade_status": good_trade.get("status"),
            "good_trade_branch": good_trade.get("branch"),
            "good_trade_operator_trade_class": good_trade.get("operator_trade_class"),
            "good_trade_blockers": good_trade.get("blockers"),
            "good_trade_warnings": good_trade.get("warnings"),
        }
        row["non_trade_reason"] = non_trade_reason(source, auto_skip=skip, preview=preview)
        row["pressure_class"] = pressure_class(source, preview)
        row["state_fingerprint"] = fingerprint(row)
        rows.append(row)
    return rows


def build_preview_learning_rows(
    preview_rows: Sequence[Mapping[str, Any]],
    *,
    timestamp_utc: str,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for source in preview_rows:
        icao = str(source.get("icao") or "").strip().upper()
        contract_label = str(source.get("contract_label") or "").strip()
        action = str(source.get("action_candidate") or "").strip()
        key_base = "|".join(["preview", icao, contract_label, action])
        state_digest = hashlib.sha1(key_base.encode("utf-8")).hexdigest()[:16]
        row: Dict[str, Any] = {
            "timestamp_utc": timestamp_utc,
            "schema_version": SCHEMA_VERSION,
            "mode": "shadow_learning",
            "record_source": "preview_gate",
            "source": "shadow_learning_firehose",
            "execution_logged_only": True,
            "no_auto_execution": True,
            "real_polymarket_order_sent": False,
            "paper_execution": False,
            "state_key": f"{key_base}|{state_digest}",
            "identity_key": key_base,
            "icao": icao,
            "city": source.get("city") or icao,
            "local_date": None,
            "bucket_c": None,
            "side": "PREVIEW",
            "contract_label": contract_label,
            "decision": source.get("decision"),
            "decision_reason": source.get("decision_reason"),
            "edge_pct": source.get("edge_pct"),
            "confidence": source.get("confidence"),
            "operator_action": action,
            "ops_tag": source.get("ops_tag"),
            "learning_class": preview_learning_class(source),
            "preview_verdict": source.get("preview_verdict"),
            "preview_status": source.get("preview_status"),
            "preview_blocking_reason": source.get("blocking_reason"),
            "preview_cycles_in_state": source.get("preview_cycles_in_state"),
            "preview_transition_count": source.get("preview_transition_count"),
            "good_trade_status": "not_applicable",
            "good_trade_branch": None,
            "good_trade_operator_trade_class": None,
            "good_trade_blockers": [],
            "good_trade_warnings": [],
            "non_trade_reason": (
                f"preview_gate:{source.get('blocking_reason')}"
                if source.get("blocking_reason")
                else f"preview_gate:{source.get('preview_verdict') or 'unknown'}"
            ),
            "pressure_class": (
                "near_miss_policy_review"
                if str(source.get("preview_verdict") or "").strip() == "needs_review"
                else "blocked_preview_learning"
            ),
        }
        row["state_fingerprint"] = fingerprint(row)
        rows.append(row)
    return rows


def load_state(path: Path) -> Dict[str, Any]:
    payload = read_json(path, {})
    if isinstance(payload, dict):
        payload.setdefault("seen", {})
        return payload
    return {"seen": {}}


def rows_to_append(rows: Sequence[Mapping[str, Any]], state: Mapping[str, Any]) -> Tuple[List[Dict[str, Any]], int]:
    seen = state.get("seen") if isinstance(state, Mapping) else {}
    if not isinstance(seen, Mapping):
        seen = {}
    changed: List[Dict[str, Any]] = []
    unchanged = 0
    for row in rows:
        key = str(row.get("state_key") or "")
        current = str(row.get("state_fingerprint") or "")
        previous = seen.get(key) if isinstance(seen.get(key), Mapping) else {}
        if previous.get("fingerprint") == current:
            unchanged += 1
            continue
        changed.append(dict(row))
    return changed, unchanged


def update_state(path: Path, state: Dict[str, Any], rows: Sequence[Mapping[str, Any]], timestamp_utc: str) -> None:
    seen = state.get("seen")
    if not isinstance(seen, dict):
        seen = {}
        state["seen"] = seen
    for row in rows:
        key = str(row.get("state_key") or "")
        if not key:
            continue
        old = seen.get(key) if isinstance(seen.get(key), Mapping) else {}
        seen[key] = {
            "first_seen_utc": old.get("first_seen_utc") or timestamp_utc,
            "last_seen_utc": timestamp_utc,
            "fingerprint": row.get("state_fingerprint"),
            "identity_key": row.get("identity_key"),
            "learning_class": row.get("learning_class"),
            "non_trade_reason": row.get("non_trade_reason"),
            "pressure_class": row.get("pressure_class"),
        }
    state["updated_at_utc"] = timestamp_utc
    write_json(path, state)


def count_by(rows: Iterable[Mapping[str, Any]], key: str) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for row in rows:
        value = str(row.get(key) or "unknown")
        counts[value] = counts.get(value, 0) + 1
    return dict(sorted(counts.items()))


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Shadow Learning Firehose",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only learning ledger. No Polymarket orders, no live flags, no micro-live entry writes.",
        "",
        "## Summary",
        "",
        f"- Observed rows: **{summary.get('observed_rows')}**",
        f"- Appended new/changed lessons: **{summary.get('appended_rows')}**",
        f"- Unchanged rows: **{summary.get('unchanged_rows')}**",
        "",
        "## Classes",
        "",
    ]
    for key, value in (summary.get("by_learning_class") or {}).items():
        lines.append(f"- `{key}`: {value}")
    lines.extend(["", "## Reasons", ""])
    for key, value in (summary.get("by_non_trade_reason") or {}).items():
        lines.append(f"- `{key}`: {value}")
    return "\n".join(lines).rstrip() + "\n"


def run_shadow_learning_firehose(
    *,
    shortlist_json: Path = DAILY_SHORTLIST_JSON,
    preview_gate_csv: Path = PREVIEW_GATE_LOG_CSV,
    auto_bot_report_json: Path = AUTO_BOT_REPORT_JSON,
    ledger_jsonl: Path = SHADOW_LEARNING_JSONL,
    state_json: Path = SHADOW_LEARNING_STATE_JSON,
    report_json: Path = SHADOW_LEARNING_REPORT_JSON,
    report_md: Path = SHADOW_LEARNING_REPORT_MD,
) -> Dict[str, Any]:
    timestamp = now_utc()
    shortlist_payload = read_json(shortlist_json, {})
    rows = shortlist_rows(shortlist_payload if isinstance(shortlist_payload, Mapping) else {})
    preview_by_icao = latest_preview_by_icao(read_preview_rows(preview_gate_csv))
    auto_bot_payload = read_json(auto_bot_report_json, {})
    auto_skips = auto_bot_skips_by_key(auto_bot_payload if isinstance(auto_bot_payload, Mapping) else {})
    preview_rows = read_preview_rows(preview_gate_csv)
    learning_rows = build_learning_rows(
        rows,
        preview_by_icao=preview_by_icao,
        auto_skips=auto_skips,
        timestamp_utc=timestamp,
    )
    learning_rows.extend(build_preview_learning_rows(preview_rows, timestamp_utc=timestamp))
    state = load_state(state_json)
    changed, unchanged = rows_to_append(learning_rows, state)
    for row in changed:
        append_jsonl(ledger_jsonl, row)
    update_state(state_json, state, learning_rows, timestamp)

    summary = {
        "observed_rows": len(learning_rows),
        "appended_rows": len(changed),
        "unchanged_rows": unchanged,
        "by_learning_class": count_by(learning_rows, "learning_class"),
        "by_non_trade_reason": count_by(learning_rows, "non_trade_reason"),
        "by_pressure_class": count_by(learning_rows, "pressure_class"),
        "by_preview_verdict": count_by(learning_rows, "preview_verdict"),
        "by_record_source": count_by(learning_rows, "record_source"),
    }
    payload: Dict[str, Any] = {
        "generated_at_utc": timestamp,
        "schema_version": SCHEMA_VERSION,
        "mode": "shadow_learning",
        "summary": summary,
        "source_paths": {
            "shortlist": str(shortlist_json),
            "preview_gate": str(preview_gate_csv),
            "auto_bot_report": str(auto_bot_report_json),
            "ledger": str(ledger_jsonl),
            "state": str(state_json),
        },
        "appended_rows": changed[:50],
        "observed_rows": learning_rows[:100],
    }
    write_json(report_json, payload)
    report_md.parent.mkdir(parents=True, exist_ok=True)
    report_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_shadow_learning_firehose()
    summary = payload.get("summary") or {}
    print(
        "shadow_learning_firehose "
        f"observed={summary.get('observed_rows')} "
        f"appended={summary.get('appended_rows')} "
        f"unchanged={summary.get('unchanged_rows')} "
        f"report={SHADOW_LEARNING_REPORT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
