#!/usr/bin/env python3
"""Board for Wellington-like strict paper signals.

This is read-only. It does not send Telegram messages, place orders, change
live flags, or change risk limits. The board identifies strict paper rows that
are clean enough to be shown as operator-watch Telegram candidates if a separate
sender is enabled later.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.time_oracle import ICAO_TIMEZONES  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
PAPER_JSON = ANALYSIS_DIR / "weather_brain_paper_trade_simulator.json"
SOURCE_CONFLICT_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
PRE_FLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
DECISION_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
CITY_TIMING_JSON = ANALYSIS_DIR / "weather_brain_city_entry_timing_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.csv"

STRICT_PERMISSION = "paper_sim_weather_supported"
PENDING_OUTCOME = "paper_pending_truth"
CLOSED_OUTCOMES = {"paper_win", "paper_loss"}
MONEY_LANE_STRATEGIES = {"confirmed_bucket_lag", "pre_peak_stall_upper_NO"}
ALLOWED_GATES = {"weather_brain_primary_aligned", "profile_supports_upper_no_caution"}
CURRENT_STRICT_READY_BRAIN_VERDICTS = {
    "brain_bucket_hold_market_catchup",
    "brain_weather_watch",
    "brain_pre_peak_runner_watch",
}
MAX_TG_WATCH_LOCAL_HOUR = 16.5
CANONICAL_TIMING_BLOCK_STATUSES = {
    "late_watch_only",
    "post_close_block",
    "preheat_wait",
    "preheat_watch_only",
}
LOCAL_TIMEZONE_FALLBACKS = {
    "LLBG": "Asia/Jerusalem",
    "LTFM": "Europe/Istanbul",
    "UUWW": "Europe/Moscow",
    "LTAC": "Europe/Istanbul",
    "EGLC": "Europe/London",
    "ZSPD": "Asia/Shanghai",
    "ZSQD": "Asia/Shanghai",
    "RJTT": "Asia/Tokyo",
    "EDDM": "Europe/Berlin",
    "LFPG": "Europe/Paris",
    "LFPB": "Europe/Paris",
    "EPWA": "Europe/Warsaw",
    "EHAM": "Europe/Amsterdam",
    "LEMD": "Europe/Madrid",
    "EFHK": "Europe/Helsinki",
    "NZWN": "Pacific/Auckland",
    "HKO": "Asia/Hong_Kong",
    "VHHH": "Asia/Hong_Kong",
    "KLGA": "America/New_York",
    "KLAX": "America/Los_Angeles",
    "KSEA": "America/Los_Angeles",
    "KAUS": "America/Chicago",
    "KDAL": "America/Chicago",
    "KATL": "America/New_York",
    "KHOU": "America/Chicago",
    "KORD": "America/Chicago",
    "KMIA": "America/New_York",
    "LIMC": "Europe/Rome",
    "RKSI": "Asia/Seoul",
    "RKPK": "Asia/Seoul",
    "RCSS": "Asia/Taipei",
    "ZGSZ": "Asia/Shanghai",
    "ZUUU": "Asia/Shanghai",
    "WSSS": "Asia/Singapore",
    "KDEN": "America/Denver",
    "KBKF": "America/Denver",
    "MMMX": "America/Mexico_City",
    "ZBAA": "Asia/Shanghai",
    "SAEZ": "America/Argentina/Buenos_Aires",
    "WMKK": "Asia/Kuala_Lumpur",
    "RPLL": "Asia/Manila",
    "OEJN": "Asia/Riyadh",
    "VILK": "Asia/Kolkata",
    "ZHHH": "Asia/Shanghai",
    "KSFO": "America/Los_Angeles",
    "ZUCK": "Asia/Shanghai",
    "SBGR": "America/Sao_Paulo",
    "FACT": "Africa/Johannesburg",
    "OPKC": "Asia/Karachi",
    "CYYZ": "America/Toronto",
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


def rows_by_icao(payload: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        if icao:
            out[icao] = row
    return out


def rows_by_icao_date(payload: Mapping[str, Any]) -> dict[tuple[str, str], Mapping[str, Any]]:
    out: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows(payload):
        icao = str(row.get("icao") or "").strip().upper()
        local_date = str(row.get("local_date") or "").strip()
        if icao and local_date:
            out[(icao, local_date)] = row
    return out


def timing_summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any) -> int | None:
    if value in (None, "", "—", "n/a"):
        return None
    try:
        return int(float(str(value).replace(",", ".")))
    except (TypeError, ValueError):
        return None


def ratio(num: int, den: int) -> float | None:
    if den <= 0:
        return None
    return round(num / den, 4)


def preflip_candidate_market(preflip: Mapping[str, Any]) -> Mapping[str, Any]:
    linked = preflip.get("candidate_bucket_market_comparison")
    if isinstance(linked, Mapping):
        return linked
    market = preflip.get("market_comparison")
    return market if isinstance(market, Mapping) else {}


def preflip_strategy_alignment_market(preflip: Mapping[str, Any]) -> Mapping[str, Any]:
    linked = preflip.get("strategy_alignment_market_comparison")
    if isinstance(linked, Mapping):
        return linked
    return preflip_candidate_market(preflip)


def price_diagnostic_class(row: Mapping[str, Any]) -> str:
    raw_price = safe_float(row.get("entry_price_raw"))
    if row.get("entry_price_defaulted") is True:
        return "defaulted_price"
    if raw_price is None:
        return "missing_raw_price"
    if raw_price <= 0 or raw_price >= 1:
        return "invalid_raw_price"
    return "ok"


def price_required_for_strict_watch(row: Mapping[str, Any]) -> bool:
    return (
        str(row.get("paper_permission") or "") == STRICT_PERMISSION
        and str(row.get("paper_outcome") or "") == PENDING_OUTCOME
        and str(row.get("diagnostic_blocker_class") or "") == "passed"
        and str(row.get("strategy") or "") in MONEY_LANE_STRATEGIES
        and str(row.get("side") or "").upper() in {"YES", "NO"}
        and row.get("strategy_bucket") not in (None, "")
        and str(row.get("weather_brain_gate") or "") in ALLOWED_GATES
    )


def price_relevance_class(row: Mapping[str, Any]) -> str:
    diagnostic = price_diagnostic_class(row)
    if diagnostic == "ok":
        return "ok"
    if price_required_for_strict_watch(row):
        return f"gate_relevant:{diagnostic}"
    return f"non_actionable:{diagnostic}"


def price_context_diagnostic_class(
    row: Mapping[str, Any],
    preflip_by_icao_date: Mapping[tuple[str, str], Mapping[str, Any]],
) -> str:
    if price_diagnostic_class(row) == "ok":
        return "ok"
    icao = str(row.get("icao") or "").strip().upper()
    local_date = str(row.get("local_date") or "").strip()
    preflip = preflip_by_icao_date.get((icao, local_date))
    if not isinstance(preflip, Mapping):
        return "missing_preflip_city_snapshot"
    candidate_bucket = preflip.get("candidate_next_bucket")
    primary_bucket = preflip.get("primary_bucket")
    strategy_bucket = row.get("strategy_bucket")
    bucket_source = str(preflip.get("candidate_bucket_source") or "")
    link_status = str(preflip.get("candidate_bucket_link_status") or "")
    alignment_bucket = preflip.get("strategy_alignment_bucket")
    link_matches_row = (
        alignment_bucket not in (None, "")
        and strategy_bucket not in (None, "")
        and str(alignment_bucket) == str(strategy_bucket)
    )
    if alignment_bucket not in (None, "") and strategy_bucket not in (None, "") and not link_matches_row:
        return "strategy_not_selected_by_preflip_alignment"
    if bucket_source == "directional_strategy_bucket":
        if (
            link_matches_row
            and candidate_bucket not in (None, "")
            and str(candidate_bucket) == str(strategy_bucket)
        ):
            return "directional_strategy_bucket_expected"
        return "candidate_bucket_mismatch"
    if link_status == "strategy_above_candidate" and link_matches_row:
        strategy_market = preflip_strategy_alignment_market(preflip)
        strategy_market_status = str(strategy_market.get("market_compare_status") or "")
        if strategy_market_status in {"", "no_candidate_bucket", "candidate_not_quoted", "candidate_quote_missing_price"}:
            return "strategy_above_candidate_quote_missing"
        return "strategy_above_candidate"
    if candidate_bucket in (None, ""):
        if link_status in {"primary_fallback_aligned", "primary_fallback_mismatch"} and link_matches_row:
            return link_status
        if link_status == "missing_strategy_bucket" and strategy_bucket in (None, ""):
            return "missing_strategy_bucket"
        if primary_bucket not in (None, ""):
            if strategy_bucket not in (None, "") and str(primary_bucket) == str(strategy_bucket):
                return "primary_fallback_aligned"
            return "primary_fallback_mismatch"
        return "true_missing_candidate"
    if str(candidate_bucket) != str(strategy_bucket):
        return "candidate_bucket_mismatch"
    market = preflip_candidate_market(preflip)
    market_status = str(market.get("market_compare_status") or "")
    if market_status == "candidate_quote_missing_price":
        return "candidate_quote_missing_price"
    side = str(row.get("side") or "").upper()
    yes = safe_float(market.get("candidate_market_yes_price"))
    no = safe_float(market.get("candidate_market_no_price"))
    if side == "NO" and yes is None and no is None:
        return "missing_candidate_market_price"
    if side == "YES" and yes is None:
        return "missing_candidate_market_price"
    return "unlinked_market_price"


def current_decision_source_trust(
    row: Mapping[str, Any],
    decision_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
) -> str:
    icao = str(row.get("icao") or "").strip().upper()
    current = (decision_by_icao or {}).get(icao)
    if not isinstance(current, Mapping):
        return ""
    return str(current.get("source_trust") or "")


def source_diagnostic_class(
    row: Mapping[str, Any],
    source_by_icao: Mapping[str, Mapping[str, Any]],
    decision_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
) -> str:
    icao = str(row.get("icao") or "").strip().upper()
    current_source = current_decision_source_trust(row, decision_by_icao)
    if current_source == "source_repair_required":
        return "source_repair_required"
    if not source_by_icao:
        return "source_check_unavailable"
    source_row = source_by_icao.get(icao)
    if not isinstance(source_row, Mapping):
        return "source_status_missing"
    recommendation = str(source_row.get("brain_gate_recommendation") or "")
    conflict_class = str(source_row.get("conflict_class") or "")
    text = "|".join(
        str(item or "")
        for item in (
            source_row.get("issues"),
            source_row.get("source_flags"),
            recommendation,
            conflict_class,
        )
    ).lower()
    if recommendation == "source_repair_required" or conflict_class == "hard_source_conflict":
        if current_source:
            return "source_advisory_conflict"
        return "source_repair_required"
    if any(token in text for token in ("taf_conflict", "taf_missing", "nowcast_conflict", "source_conflict")):
        return "source_advisory_conflict"
    return "clean_source"


def parse_dt(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def local_hour(row: Mapping[str, Any], generated_at_utc: str) -> float | None:
    icao = str(row.get("icao") or "").strip().upper()
    tz_name = LOCAL_TIMEZONE_FALLBACKS.get(icao) or ICAO_TIMEZONES.get(icao)
    generated = parse_dt(generated_at_utc)
    if not tz_name or generated is None:
        return None
    try:
        local_dt = generated.astimezone(ZoneInfo(tz_name))
    except Exception:
        return None
    return round(local_dt.hour + local_dt.minute / 60.0 + local_dt.second / 3600.0, 4)


def signal_blockers(
    row: Mapping[str, Any],
    *,
    generated_at_utc: str,
    source_by_icao: Mapping[str, Mapping[str, Any]],
    decision_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
) -> list[str]:
    blockers: list[str] = []
    if str(row.get("paper_permission") or "") != STRICT_PERMISSION:
        blockers.append("not_strict_paper")
    if str(row.get("paper_outcome") or "") != PENDING_OUTCOME:
        blockers.append("not_open_signal")
    if str(row.get("diagnostic_blocker_class") or "") != "passed":
        blockers.append("diagnostic_not_passed")
    if str(row.get("strategy") or "") not in MONEY_LANE_STRATEGIES:
        blockers.append("not_money_lane_strategy")
    if str(row.get("weather_brain_gate") or "") not in ALLOWED_GATES:
        blockers.append("gate_not_allowed_for_strict_signal")
    source_class = source_diagnostic_class(row, source_by_icao, decision_by_icao)
    if price_required_for_strict_watch(row) and source_class not in {"clean_source", "source_check_unavailable"}:
        blockers.append(f"source_not_clean_for_strict_signal:{source_class}")
    if price_required_for_strict_watch(row) and price_diagnostic_class(row) != "ok":
        blockers.append("price_defaulted_or_missing")
    timing = str(row.get("paper_timing_label") or "")
    if price_required_for_strict_watch(row) and timing != "entry_window":
        blockers.append(f"timing_not_entry_window:{timing or 'unknown'}")
    if price_required_for_strict_watch(row) and decision_by_icao:
        current = decision_by_icao.get(str(row.get("icao") or "").strip().upper())
        if isinstance(current, Mapping):
            current_verdict = str(current.get("brain_verdict") or "")
            current_source = str(current.get("source_trust") or "")
            if current_verdict and current_verdict not in CURRENT_STRICT_READY_BRAIN_VERDICTS:
                blockers.append(f"current_decision_not_strict_ready:{current_verdict}")
            if current_source == "source_repair_required":
                blockers.append("current_decision_source_repair_required")
    if timing in {"late_hold", "too_late_entry"}:
        blockers.append(f"late_timing:{timing}")
    hour = local_hour(row, generated_at_utc)
    if hour is not None and hour > MAX_TG_WATCH_LOCAL_HOUR:
        blockers.append("late_local_time_for_tg_watch")
    if str(row.get("operational_policy_reason") or "").strip():
        blockers.append("policy_override")
    if row.get("live_flags_changed") is True or row.get("risk_limits_changed") is True or row.get("real_orders_sent") not in (None, 0):
        blockers.append("safety_flag_changed")
    return blockers


def signal_signature(row: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(row.get("local_date") or ""),
            str(row.get("icao") or "").upper(),
            str(row.get("strategy") or ""),
            str(row.get("side") or ""),
            str(row.get("strategy_bucket") or ""),
            str(row.get("entry_price_raw") or row.get("entry_price") or ""),
        ]
    )


def top_counter_rows(counter: Counter[Any], *, limit: int = 12) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for key, count in counter.most_common(limit):
        if isinstance(key, tuple):
            item = {f"key_{idx + 1}": value for idx, value in enumerate(key)}
        else:
            item = {"key": key}
        item["rows"] = count
        out.append(item)
    return out


def price_default_operator_detail(
    *,
    price_default_bottleneck_status: str,
    defaulted_price_rows: int,
    gate_relevant_defaulted_price_rows: int,
    by_defaulted_price_context: Mapping[str, int],
    by_required_price_context_diagnostic_class: Mapping[str, int],
) -> dict[str, Any]:
    quote_contexts = {
        "candidate_quote_missing_price",
        "missing_candidate_market_price",
        "unlinked_market_price",
        "missing_raw_price",
        "invalid_raw_price",
    }
    if gate_relevant_defaulted_price_rows:
        status = "active_strict_price_bottleneck"
        interpretation = (
            "real strict-ready rows are blocked by missing/defaulted market price; repair quote linkage before TG"
        )
    elif defaulted_price_rows:
        status = "not_current_strict_bottleneck"
        interpretation = (
            "defaulted prices exist, but none are gate-relevant strict candidates; current blocker is bucket/timing/brain flow"
        )
    else:
        status = "clear"
        interpretation = "no defaulted price rows observed in strict paper surface"

    contexts = by_required_price_context_diagnostic_class if gate_relevant_defaulted_price_rows else by_defaulted_price_context
    actions: list[dict[str, Any]] = []
    for context, count in sorted(contexts.items()):
        if context in quote_contexts:
            action = "repair_market_quote_ingestion_or_candidate_price_link"
            severity = "P1" if gate_relevant_defaulted_price_rows else "P2"
        elif context == "no_candidate_bucket":
            action = "repair_candidate_bucket_generation_or_timing_before_price_ingest"
            severity = "P2"
        elif context == "primary_fallback_aligned":
            action = "candidate bucket missing; primary aligns but remains fallback-only for strict diagnostics"
            severity = "P2"
        elif context == "primary_fallback_mismatch":
            action = "repair candidate_next_bucket generation and inspect primary-vs-strategy bucket drift"
            severity = "P2"
        elif context == "primary_fallback_mismatch_current":
            action = "repair current candidate_next_bucket generation or strategy bucket linkage before strict review"
            severity = "P2"
        elif context == "primary_fallback_mismatch_late_or_historical":
            action = "keep as stale/timing-masked linkage evidence; inspect only if it recurs in current entry window"
            severity = "P3"
        elif context == "directional_strategy_bucket_expected":
            action = "confirm directional strategy bucket has matching market quote/evidence before strict review"
            severity = "P2"
        elif context == "directional_strategy_bucket_quote_missing_current":
            action = "restore market quote linkage for the current directional strategy bucket before strict review"
            severity = "P2"
        elif context == "directional_strategy_bucket_quote_missing_late_or_preheat":
            action = "keep as timing-masked quote gap; recheck when local entry window opens"
            severity = "P3"
        elif context == "directional_strategy_bucket_quote_confirmed_current":
            action = "quote exists for directional bucket; next repair is weather/brain confirmation, not price linkage"
            severity = "P2"
        elif context == "directional_strategy_bucket_quote_confirmed_late_or_preheat":
            action = "quote exists, but row is late/preheat; keep suppressed and wait for next entry window"
            severity = "P3"
        elif context == "strategy_above_candidate_current":
            action = "inspect strategy-above-runner bucket linkage in current entry window"
            severity = "P2"
        elif context == "strategy_above_candidate_late_or_historical":
            action = "treat strategy-above-runner mismatch as stale/late unless it recurs in current entry window"
            severity = "P3"
        elif context == "strategy_above_candidate_quote_missing_current":
            action = "restore quote coverage for selected strategy-above-runner bucket before strict review"
            severity = "P2"
        elif context == "strategy_above_candidate_quote_missing_late_or_historical":
            action = "keep as stale/late strategy-bucket quote gap; inspect only if it recurs in current entry window"
            severity = "P3"
        elif context == "strategy_not_selected_by_preflip_alignment":
            action = "do not repair this paper row first; preflip selected a different strategy bucket"
            severity = "INFO"
        elif context == "true_missing_candidate":
            action = "repair candidate bucket generation; no candidate or primary fallback is available"
            severity = "P2"
        elif context == "missing_strategy_bucket_current":
            action = "repair current strategy alignment row so paper bucket can link to preflip diagnostics"
            severity = "P2"
        elif context == "missing_strategy_bucket_late_or_historical":
            action = "keep as late/history strategy-link context; inspect only if current entry-window rows repeat it"
            severity = "P3"
        elif context == "strategy_bucket_absent_non_actionable":
            action = "do not treat WAIT/source-conflict rows with no concrete strategy bucket as bucket-linkage repairs"
            severity = "INFO"
        elif context == "missing_preflip_snapshot_current":
            action = "restore current preflip snapshot coverage for this city/date"
            severity = "P2"
        elif context == "missing_preflip_snapshot_late_or_historical":
            action = "keep as late/history snapshot coverage context; inspect only if current rows repeat it"
            severity = "P3"
        elif context == "missing_preflip_snapshot_non_actionable":
            action = "do not repair as entry snapshot; row has no concrete strategy bucket and is diagnostic-only"
            severity = "INFO"
        elif context == "candidate_bucket_mismatch_current":
            action = "repair current preflip-to-paper strategy bucket linkage"
            severity = "P2"
        elif context == "candidate_bucket_mismatch_late_or_historical":
            action = "treat as stale/late linkage context; inspect only if it recurs in current entry window"
            severity = "P3"
        elif context == "missing_preflip_city_snapshot":
            action = "restore_preflip_snapshot_coverage_for_city_date"
            severity = "P2"
        else:
            action = "inspect_price_context_before_promotion"
            severity = "P2"
        actions.append(
            {
                "context": context,
                "rows": count,
                "severity": severity,
                "next_action": action,
            }
        )

    return {
        "price_default_operator_status": status,
        "price_default_operator_interpretation": interpretation,
        "price_default_diagnostic_actions": actions,
        "price_default_bottleneck_status": price_default_bottleneck_status,
    }


def sample_icaos(
    rows_: list[Mapping[str, Any]],
    *,
    limit: int = 8,
) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for row in rows_:
        icao = str(row.get("icao") or "").strip().upper()
        if not icao or icao in seen:
            continue
        seen.add(icao)
        out.append(icao)
        if len(out) >= limit:
            break
    return out


def repair_worklist_item(
    *,
    priority: str,
    repair_class: str,
    rows_count: int,
    affected_icaos: list[str],
    gap: str,
    meaning: str,
    next_action: str,
) -> dict[str, Any]:
    return {
        "priority": priority,
        "repair_class": repair_class,
        "rows": rows_count,
        "affected_icaos": affected_icaos,
        "gap": gap,
        "meaning": meaning,
        "next_action": next_action,
        "tg_policy": "keep_suppressed_until_clean_strict_candidate",
    }


def strict_flow_repair_worklist(
    *,
    out_rows: list[Mapping[str, Any]],
    timing_allowed_non_candidate_rows: list[Mapping[str, Any]],
    candidates: list[Mapping[str, Any]],
    city_timing_summary: Mapping[str, Any],
    price_default_operator: Mapping[str, Any],
    defaulted_price_rows: list[Mapping[str, Any]],
    limit: int = 12,
) -> list[dict[str, Any]]:
    """Build a compact operator repair list without changing any gate.

    The board already exposes many counters. This list turns the counters into
    concrete repair classes so the operator can see whether the current flow is
    blocked by timing, brain/bucket alignment, source cleanliness, or price
    linkage.
    """

    worklist: list[dict[str, Any]] = []

    if timing_allowed_non_candidate_rows:
        by_failure = Counter(
            str(row.get("timing_allowed_failure_class") or "unknown")
            for row in timing_allowed_non_candidate_rows
        )
        for klass, count in by_failure.most_common():
            class_rows = [
                row
                for row in timing_allowed_non_candidate_rows
                if str(row.get("timing_allowed_failure_class") or "unknown") == klass
            ]
            action = str(class_rows[0].get("timing_allowed_next_repair") or "inspect timing-open row blockers")
            priority = "P1"
            if klass == "strategy_above_candidate_quote_missing":
                priority = "P2"
            elif klass == "strategy_not_selected_by_preflip_alignment":
                priority = "P3"
            worklist.append(
                repair_worklist_item(
                    priority=priority,
                    repair_class=f"timing_window_no_strict_candidate:{klass}",
                    rows_count=count,
                    affected_icaos=sample_icaos(class_rows),
                    gap=klass,
                    meaning="Local timing is usable, but the row still cannot become a strict paper signal.",
                    next_action=action,
                )
            )

    active_effective_rows = [
        row
        for row in out_rows
        if str(row.get("effective_flow_blocker_class") or "")
        not in {"passed", "timing", "historical_local_date"}
    ]
    by_effective = Counter(
        str(row.get("effective_flow_blocker_class") or "unknown")
        for row in active_effective_rows
    )
    for klass, count in by_effective.most_common():
        class_rows = [
            row
            for row in active_effective_rows
            if str(row.get("effective_flow_blocker_class") or "unknown") == klass
        ]
        worklist.append(
            repair_worklist_item(
                priority="P1",
                repair_class=f"active_effective_flow:{klass}",
                rows_count=count,
                affected_icaos=sample_icaos(class_rows),
                gap=klass,
                meaning="This is a current non-timing blocker after the board removes late/preheat/history noise.",
                next_action="repair this class before treating timing or price as the main bottleneck",
            )
        )

    underlying_rows = [
        row
        for row in out_rows
        if str(row.get("diagnostic_blocker_class") or "") not in {"", "passed", "timing"}
    ]
    by_underlying = Counter(
        str(row.get("underlying_repair_class") or "unknown")
        for row in underlying_rows
    )
    for klass, count in by_underlying.most_common():
        class_rows = [
            row
            for row in underlying_rows
            if str(row.get("underlying_repair_class") or "unknown") == klass
        ]
        if klass == "brain_active_current_confirmation":
            priority = "P1"
            next_action = "inspect brain/core confirmation and probability overconfidence before loosening any gate"
            meaning = "The model head is not confident enough or not aligned with current core confirmation."
        elif klass == "brain_shadow_historical_or_timing":
            priority = "P3"
            next_action = "keep as shadow context; wait for fresh entry-window rows before treating this as active brain repair"
            meaning = "Brain uncertainty exists only on historical, late, or timing-masked rows."
        elif klass == "bucket_alignment":
            priority = "P2"
            next_action = "repair preflip-to-paper bucket linkage and stale signal context"
            meaning = "Candidate bucket and strategy bucket disagree, so the signal cannot be trusted."
        else:
            priority = "P2"
            next_action = "inspect underlying diagnostic blocker before changing policy"
            meaning = "Underlying diagnostic still blocks some rows even if timing is also present."
        worklist.append(
            repair_worklist_item(
                priority=priority,
                repair_class=f"underlying_diagnostic:{klass}",
                rows_count=count,
                affected_icaos=sample_icaos(class_rows),
                gap=klass,
                meaning=meaning,
                next_action=next_action,
            )
        )

    by_source = Counter(str(row.get("source_repair_class") or "unknown") for row in out_rows)
    for klass, count in by_source.most_common():
        if klass in {"clean_source", "source_check_unavailable"} or not count:
            continue
        class_rows = [row for row in out_rows if str(row.get("source_repair_class") or "") == klass]
        if klass in {"source_gate_relevant_conflict", "source_gate_relevant_repair_required"}:
            priority = "P1"
            meaning = "Source state is actively blocking an otherwise strict/current paper candidate."
            next_action = "resolve source/TAF/nowcast root cause before strict/TG promotion"
        elif klass == "source_advisory_shadow":
            priority = "P3"
            meaning = "Source advisory exists only on late/history/non-strict/diagnostic-masked rows."
            next_action = "keep suppressed; do not spend active repair time until a current strict row depends on it"
        elif klass.endswith("_shadow"):
            priority = "P3"
            meaning = "Source diagnostic exists only on late/history/non-strict/diagnostic-masked rows."
            next_action = "keep suppressed; inspect only if a current strict row depends on this source"
        else:
            priority = "P2"
            meaning = "Source state is not clean enough for strict/TG promotion."
            next_action = "resolve source/TAF/nowcast advisory root cause before promotion"
        worklist.append(
            repair_worklist_item(
                priority=priority,
                repair_class=f"source_diagnostic:{klass}",
                rows_count=count,
                affected_icaos=sample_icaos(class_rows),
                gap=klass,
                meaning=meaning,
                next_action=next_action,
            )
        )

    for action in price_default_operator.get("price_default_diagnostic_actions") or []:
        if not isinstance(action, Mapping):
            continue
        context = str(action.get("context") or "unknown")
        rows_count = int(safe_float(action.get("rows"), 0.0) or 0)
        class_rows = [
            row
            for row in defaulted_price_rows
            if str(row.get("price_context_repair_class") or "unknown") == context
        ]
        worklist.append(
            repair_worklist_item(
                priority=str(action.get("severity") or "P2"),
                repair_class=f"price_context:{context}",
                rows_count=rows_count,
                affected_icaos=sample_icaos(class_rows),
                gap=context,
                meaning="Defaulted price exists; current board classifies whether it is gate-relevant or only diagnostic.",
                next_action=str(action.get("next_action") or "inspect price context before promotion"),
            )
        )

    if not candidates and not timing_allowed_non_candidate_rows:
        preheat = [
            str(icao).upper()
            for icao in (city_timing_summary.get("preheat_wait_icaos") or [])
            if str(icao).strip()
        ]
        post_close = [
            str(icao).upper()
            for icao in (city_timing_summary.get("post_close_block_icaos") or [])
            if str(icao).strip()
        ]
        if preheat:
            worklist.append(
                repair_worklist_item(
                    priority="INFO",
                    repair_class="waiting_condition:preheat_wait",
                    rows_count=len(preheat),
                    affected_icaos=preheat[:8],
                    gap="preheat_wait",
                    meaning="These cities are not in entry window yet; early rows should stay watch/paper only.",
                    next_action="rebuild timing and strict boards when local entry windows open",
                )
            )
        if post_close:
            worklist.append(
                repair_worklist_item(
                    priority="P3",
                    repair_class="timing:post_close_block",
                    rows_count=len(post_close),
                    affected_icaos=post_close[:8],
                    gap="post_close_block",
                    meaning="These cities are past the useful entry window; use them only for closeout/statistics.",
                    next_action="do not promote late rows; wait for next local trading day",
                )
            )

    priority_rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3, "INFO": 4}
    worklist.sort(
        key=lambda item: (
            priority_rank.get(str(item.get("priority")), 9),
            -int(item.get("rows") or 0),
            str(item.get("repair_class") or ""),
        )
    )
    return worklist[:limit]


def strict_review_backlog_detail(row: Mapping[str, Any], blockers: list[str]) -> dict[str, str | bool]:
    if not blockers:
        return {
            "strict_review_backlog_class": "strict_signal_candidate",
            "strict_review_backlog_candidate": False,
            "promotion_target": "operator_watch_only",
            "promotion_next_action": "already strict paper signal candidate; operator review only",
        }
    if str(row.get("diagnostic_blocker_class") or "") != "passed":
        return {
            "strict_review_backlog_class": "not_passed_diagnostic",
            "strict_review_backlog_candidate": False,
            "promotion_target": "none",
            "promotion_next_action": "repair diagnostic blocker before promotion review",
        }

    permission = str(row.get("paper_permission") or "")
    strategy = str(row.get("strategy") or "")
    side = str(row.get("side") or "").upper()
    price_ok = price_diagnostic_class(row) == "ok"
    money_strategy = strategy in MONEY_LANE_STRATEGIES

    if permission == "paper_sim_weather_supported_soft":
        if money_strategy and side == "NO" and price_ok:
            return {
                "strict_review_backlog_class": "soft_money_lane_evidence_wait_10_25_40",
                "strict_review_backlog_candidate": True,
                "promotion_target": "strict_review_only",
                "promotion_next_action": "keep soft-only until 10/25/40 closed rows prove this class; never direct TG/live",
            }
        return {
            "strict_review_backlog_class": "soft_research_only",
            "strict_review_backlog_candidate": False,
            "promotion_target": "none",
            "promotion_next_action": "keep soft-only; class is not a clean money-lane NO evidence row",
        }

    if permission == "paper_trial_weather_supported":
        if money_strategy and price_ok:
            return {
                "strict_review_backlog_class": "trial_money_lane_review_after_closeout",
                "strict_review_backlog_candidate": True,
                "promotion_target": "strict_review_only",
                "promotion_next_action": "review only after closed evidence; keep out of TG/live",
            }
        return {
            "strict_review_backlog_class": "trial_research_strategy_not_money_lane",
            "strict_review_backlog_candidate": False,
            "promotion_target": "none",
            "promotion_next_action": "keep as research/trial evidence; not a money-lane strict-review class",
        }

    return {
        "strict_review_backlog_class": "non_strict_no_promotion_path",
        "strict_review_backlog_candidate": False,
        "promotion_target": "none",
        "promotion_next_action": "no strict-review path from this permission class",
    }


def strict_review_backlog_quality_decisions(
    backlog_rows: list[Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    by_class: dict[str, list[Mapping[str, Any]]] = {}
    for row in backlog_rows:
        klass = str(row.get("strict_review_backlog_class") or "unknown")
        by_class.setdefault(klass, []).append(row)

    decisions: dict[str, dict[str, Any]] = {}
    for klass, class_rows in sorted(by_class.items()):
        closed = [row for row in class_rows if str(row.get("paper_outcome") or "") in CLOSED_OUTCOMES]
        pending = [row for row in class_rows if str(row.get("paper_outcome") or "") == PENDING_OUTCOME]
        wins = sum(1 for row in closed if str(row.get("paper_outcome") or "") == "paper_win")
        losses = sum(1 for row in closed if str(row.get("paper_outcome") or "") == "paper_loss")
        pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed), 4)
        win_rate = ratio(wins, len(closed))

        if not closed:
            decision = "collect_closeout_evidence"
            action = "wait for closed paper rows before any promotion review"
        elif len(closed) < 10 and (pnl <= 0 or losses > wins):
            decision = "negative_bootstrap_do_not_promote"
            action = "keep out of TG/live and strict promotion; inspect loss rows before adding more flow"
        elif len(closed) < 10:
            decision = "bootstrap_positive_collect_to_10"
            action = "keep paper-only until 10/25/40 closed rows confirm the class"
        elif pnl > 0 and (win_rate or 0.0) >= 0.55:
            decision = "candidate_for_strict_review_validation"
            action = "eligible for human review toward strict-review only; never direct TG/live"
        else:
            decision = "closed_evidence_do_not_promote"
            action = "keep paper/research only; closed evidence is not strong enough"

        decisions[klass] = {
            "rows": len(class_rows),
            "closed_rows": len(closed),
            "pending_rows": len(pending),
            "wins": wins,
            "losses": losses,
            "win_rate": win_rate,
            "pnl_usd": pnl,
            "decision": decision,
            "next_action": action,
            "icaos": sorted({str(row.get("icao") or "") for row in class_rows if row.get("icao")}),
        }
    return decisions


def strict_review_loss_details(rows_: list[Mapping[str, Any]], *, limit: int = 20) -> list[dict[str, Any]]:
    losses = [
        row
        for row in rows_
        if row.get("strict_review_backlog_candidate")
        and str(row.get("paper_outcome") or "") == "paper_loss"
    ]
    losses.sort(
        key=lambda row: (
            str(row.get("strict_review_backlog_class") or ""),
            str(row.get("icao") or ""),
            str(row.get("local_date") or ""),
            str(row.get("strategy") or ""),
        )
    )
    out: list[dict[str, Any]] = []
    for row in losses[:limit]:
        out.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": row.get("strategy_bucket"),
                "entry_price": row.get("entry_price"),
                "paper_permission": row.get("paper_permission"),
                "paper_pnl_usd": row.get("paper_pnl_usd"),
                "strict_review_backlog_class": row.get("strict_review_backlog_class"),
                "weather_brain_gate": row.get("weather_brain_gate"),
                "brain_verdict": row.get("brain_verdict"),
                "current_source_trust": row.get("current_source_trust"),
                "paper_timing_label": row.get("paper_timing_label"),
            }
        )
    return out


def timing_allowed_non_candidate_details(rows_: list[Mapping[str, Any]], *, limit: int = 20) -> list[dict[str, Any]]:
    items = [
        row
        for row in rows_
        if row.get("city_timing_tg_allowed") is True and not row.get("strict_paper_signal_candidate")
    ]
    items.sort(
        key=lambda row: (
            str(row.get("icao") or ""),
            str(row.get("strict_review_backlog_candidate") is not True),
            str(row.get("diagnostic_blocker_class") or ""),
            str(row.get("strategy") or ""),
        )
    )
    out: list[dict[str, Any]] = []
    for row in items[:limit]:
        out.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "strategy": row.get("strategy"),
                "side": row.get("side"),
                "strategy_bucket": row.get("strategy_bucket"),
                "entry_price_raw": row.get("entry_price_raw"),
                "paper_permission": row.get("paper_permission"),
                "paper_timing_label": row.get("paper_timing_label"),
                "diagnostic_blocker_class": row.get("diagnostic_blocker_class"),
                "diagnostic_blocker_subclass": row.get("diagnostic_blocker_subclass"),
                "weather_brain_gate": row.get("weather_brain_gate"),
                "brain_verdict": row.get("brain_verdict"),
                "current_brain_verdict": row.get("current_brain_verdict"),
                "current_source_trust": row.get("current_source_trust"),
                "source_diagnostic_class": row.get("source_diagnostic_class"),
                "source_repair_class": row.get("source_repair_class"),
                "preflip_candidate_next_bucket": row.get("preflip_candidate_next_bucket"),
                "preflip_primary_bucket": row.get("preflip_primary_bucket"),
                "price_context_repair_class": row.get("price_context_repair_class"),
                "price_context_bucket_delta": row.get("price_context_bucket_delta"),
                "price_context_primary_bucket_delta": row.get("price_context_primary_bucket_delta"),
                "preflip_candidate_core_probability": row.get("preflip_candidate_core_probability"),
                "preflip_candidate_market_verdict": row.get("preflip_candidate_market_verdict"),
                "preflip_candidate_market_yes_price": row.get("preflip_candidate_market_yes_price"),
                "preflip_candidate_market_no_price": row.get("preflip_candidate_market_no_price"),
                "timing_allowed_failure_class": row.get("timing_allowed_failure_class"),
                "timing_allowed_failure_factors": row.get("timing_allowed_failure_factors"),
                "timing_allowed_next_repair": row.get("timing_allowed_next_repair"),
                "timing_allowed_core_repair_class": row.get("timing_allowed_core_repair_class"),
                "timing_allowed_core_confirmation_gap": row.get("timing_allowed_core_confirmation_gap"),
                "timing_allowed_core_repair_next_action": row.get("timing_allowed_core_repair_next_action"),
                "underlying_repair_class": row.get("underlying_repair_class"),
                "strict_review_backlog_candidate": row.get("strict_review_backlog_candidate"),
                "promotion_next_action": row.get("promotion_next_action"),
                "blockers": row.get("blockers"),
            }
        )
    return out


def timing_allowed_failure_detail(row: Mapping[str, Any]) -> dict[str, Any]:
    if row.get("strict_paper_signal_candidate"):
        return {
            "timing_allowed_failure_class": "strict_candidate",
            "timing_allowed_failure_factors": [],
            "timing_allowed_next_repair": "none",
        }
    if row.get("city_timing_tg_allowed") is not True:
        return {
            "timing_allowed_failure_class": None,
            "timing_allowed_failure_factors": [],
            "timing_allowed_next_repair": None,
        }

    factors: list[str] = []
    blockers = {str(blocker) for blocker in row.get("blockers") or []}
    source_class = str(row.get("source_diagnostic_class") or "")
    source_repair = str(row.get("source_repair_class") or "")
    gate = str(row.get("weather_brain_gate") or "")
    brain = str(row.get("current_brain_verdict") or row.get("brain_verdict") or "")
    diagnostic_class = str(row.get("diagnostic_blocker_class") or "")
    strategy = str(row.get("strategy") or "")
    side = str(row.get("side") or "").upper()
    raw_price = safe_float(row.get("entry_price_raw"))
    candidate_bucket = row.get("preflip_candidate_next_bucket")
    strategy_bucket = row.get("strategy_bucket")
    price_repair = str(row.get("price_context_repair_class") or "")
    market_verdict = str(row.get("preflip_candidate_market_verdict") or "")
    core_probability = safe_float(row.get("preflip_candidate_core_probability"))
    yes_price = safe_float(row.get("preflip_candidate_market_yes_price"))
    no_price = safe_float(row.get("preflip_candidate_market_no_price"))
    source_actionable = (
        source_class
        and source_class not in {"clean_source", "source_check_unavailable"}
        and source_repair not in {"source_advisory_shadow", "source_repair_required_shadow"}
    )

    if source_actionable:
        factors.append(f"source:{source_class}")
    elif source_repair in {"source_advisory_shadow", "source_repair_required_shadow"}:
        factors.append(f"source_shadow:{source_class}")
    if brain and brain not in CURRENT_STRICT_READY_BRAIN_VERDICTS:
        factors.append(f"brain:{brain}")
    if gate not in ALLOWED_GATES:
        factors.append(f"gate:{gate or 'missing'}")
    if market_verdict:
        factors.append(f"market:{market_verdict}")
    if market_verdict == "core_probability_too_low" or (core_probability is not None and core_probability < 0.3):
        factors.append("core_probability_low")
    directional_alignment_context = price_repair in {
        "strategy_above_candidate_current",
        "strategy_above_candidate_late_or_historical",
        "strategy_above_candidate_quote_missing_current",
        "strategy_above_candidate_quote_missing_late_or_historical",
        "strategy_not_selected_by_preflip_alignment",
    }
    bucket_mismatch = (
        candidate_bucket not in (None, "")
        and strategy_bucket not in (None, "")
        and str(candidate_bucket) != str(strategy_bucket)
        and not directional_alignment_context
    )
    if bucket_mismatch:
        factors.append("candidate_bucket_mismatch")
    if diagnostic_class and diagnostic_class != "passed":
        factors.append(f"diagnostic:{diagnostic_class}")
    if "not_strict_paper" in blockers:
        factors.append("permission_not_strict")
    if raw_price is None:
        factors.append("missing_raw_price")
    if strategy == "pre_peak_stall_upper_NO" and side == "NO" and no_price is not None and no_price >= 0.5:
        factors.append("no_price_not_cheap")

    unique_factors = sorted(dict.fromkeys(factors))
    if row.get("strict_review_backlog_candidate") is True:
        failure_class = "soft_money_lane_wait_closeout"
        next_repair = "keep paper-only until 10/25/40 closed rows; inspect listed factors before strict-review promotion"
    elif source_actionable:
        failure_class = "source_not_clean_for_strict"
        next_repair = "repair or review source advisory before strict/TG promotion"
    elif price_repair == "strategy_above_candidate_quote_missing_current":
        failure_class = "strategy_above_candidate_quote_missing"
        next_repair = "restore quote coverage for selected strategy-above-runner bucket before strict review"
    elif price_repair == "strategy_not_selected_by_preflip_alignment":
        failure_class = "strategy_not_selected_by_preflip_alignment"
        next_repair = "do not repair this paper row first; preflip selected a different strategy bucket"
    elif "candidate_bucket_mismatch" in unique_factors or diagnostic_class == "bucket_alignment":
        failure_class = "candidate_bucket_mismatch"
        next_repair = "align paper strategy bucket with current preflip candidate bucket before strict review"
    elif market_verdict == "core_probability_too_low" or "core_probability_low" in unique_factors:
        failure_class = "core_probability_too_low"
        next_repair = "improve core/market confirmation before strict review; do not weaken TG gate"
    elif diagnostic_class == "price":
        failure_class = "price_missing_for_timing_allowed_row"
        next_repair = "repair candidate quote linkage only for this timing-allowed row"
    elif gate not in ALLOWED_GATES:
        failure_class = "brain_gate_not_allowed"
        next_repair = "repair weather-brain gate alignment before strict review"
    elif "not_strict_paper" in blockers:
        failure_class = "paper_permission_not_strict"
        next_repair = "collect paper closeout evidence before promotion; no TG/live promotion"
    else:
        failure_class = "other_strict_gate_block"
        next_repair = "inspect blockers before changing any gate"

    return {
        "timing_allowed_failure_class": failure_class,
        "timing_allowed_failure_factors": unique_factors,
        "timing_allowed_next_repair": next_repair,
    }


def timing_allowed_core_repair_detail(row: Mapping[str, Any]) -> dict[str, Any]:
    if row.get("strict_paper_signal_candidate"):
        return {
            "timing_allowed_core_repair_class": "strict_candidate",
            "timing_allowed_core_confirmation_gap": "none",
            "timing_allowed_core_repair_next_action": "none",
        }
    if row.get("city_timing_tg_allowed") is not True:
        return {
            "timing_allowed_core_repair_class": None,
            "timing_allowed_core_confirmation_gap": None,
            "timing_allowed_core_repair_next_action": None,
    }

    source_class = str(row.get("source_diagnostic_class") or "")
    source_repair = str(row.get("source_repair_class") or "")
    gate = str(row.get("weather_brain_gate") or "")
    brain = str(row.get("current_brain_verdict") or row.get("brain_verdict") or "")
    diagnostic_class = str(row.get("diagnostic_blocker_class") or "")
    strategy = str(row.get("strategy") or "")
    side = str(row.get("side") or "").upper()
    candidate_bucket = row.get("preflip_candidate_next_bucket")
    strategy_bucket = row.get("strategy_bucket")
    price_repair = str(row.get("price_context_repair_class") or "")
    market_verdict = str(row.get("preflip_candidate_market_verdict") or "")
    core_probability = safe_float(row.get("preflip_candidate_core_probability"))
    no_price = safe_float(row.get("preflip_candidate_market_no_price"))
    blockers = {str(blocker) for blocker in row.get("blockers") or []}

    bucket_mismatch = (
        candidate_bucket not in (None, "")
        and strategy_bucket not in (None, "")
        and str(candidate_bucket) != str(strategy_bucket)
        and price_repair
        not in {
            "strategy_above_candidate_current",
            "strategy_above_candidate_late_or_historical",
            "strategy_above_candidate_quote_missing_current",
            "strategy_above_candidate_quote_missing_late_or_historical",
            "strategy_not_selected_by_preflip_alignment",
        }
    )
    core_low = market_verdict == "core_probability_too_low" or (
        core_probability is not None and core_probability < 0.3
    )
    source_not_clean = (
        source_class
        and source_class not in {"clean_source", "source_check_unavailable"}
        and source_repair not in {"source_advisory_shadow", "source_repair_required_shadow"}
    )
    brain_not_ready = brain and brain not in CURRENT_STRICT_READY_BRAIN_VERDICTS
    no_price_not_cheap = strategy == "pre_peak_stall_upper_NO" and side == "NO" and no_price is not None and no_price >= 0.5

    if source_not_clean:
        klass = "repair_source_before_core_promotion"
        gap = f"source:{source_class}"
        action = "resolve source advisory/conflict before treating core probability as promotion evidence"
    elif price_repair == "strategy_above_candidate_quote_missing_current":
        klass = "repair_strategy_bucket_quote_before_core_confirmation"
        gap = "strategy_above_candidate_quote_missing"
        action = "restore quote coverage for selected strategy-above-runner bucket before judging core/market confirmation"
    elif bucket_mismatch or diagnostic_class == "bucket_alignment":
        klass = "repair_bucket_alignment_before_core_confirmation"
        gap = f"bucket_mismatch:paper={strategy_bucket}:preflip={candidate_bucket}"
        action = "align paper strategy bucket with current preflip candidate before reading core confirmation"
    elif core_low:
        klass = "core_probability_repair_needed"
        gap = f"core_probability_low:{core_probability}"
        action = "inspect core_vs_market probability surface and threshold fit; keep TG strict"
    elif market_verdict == "core_market_edge_unconfirmed":
        klass = "core_market_confirmation_watch"
        gap = "core_market_edge_unconfirmed"
        action = "collect market/core confirmation evidence before strict review"
    elif no_price_not_cheap:
        klass = "not_cheap_early_no_no_promotion"
        gap = f"no_price_not_cheap:{no_price}"
        action = "do not promote early NO when NO price is already rich; keep paper/review only"
    elif row.get("strict_review_backlog_candidate") is True:
        klass = "wait_soft_closeout_before_core_promotion"
        gap = "soft_supported_pending_closeout"
        action = "wait for 10/25/40 closed soft rows before any strict-review promotion"
    elif brain_not_ready or gate not in ALLOWED_GATES:
        klass = "brain_gate_repair_needed"
        gap = f"brain={brain or 'unknown'};gate={gate or 'missing'}"
        action = "repair weather-brain gate/runner confidence before core confirmation can matter"
    elif diagnostic_class == "price" or "price_defaulted_or_missing" in blockers:
        klass = "repair_price_link_for_timing_row"
        gap = "missing_or_defaulted_price"
        action = "repair quote linkage for timing-open row before promotion review"
    elif "not_strict_paper" in blockers:
        klass = "collect_paper_evidence_before_promotion"
        gap = "permission_not_strict"
        action = "keep paper-only until closed evidence supports strict-review promotion"
    else:
        klass = "inspect_other_core_gate_block"
        gap = "other"
        action = "inspect blockers before changing core/TG policy"

    return {
        "timing_allowed_core_repair_class": klass,
        "timing_allowed_core_confirmation_gap": gap,
        "timing_allowed_core_repair_next_action": action,
    }


def effective_flow_blocker_class(row: Mapping[str, Any]) -> str:
    if row.get("strict_paper_signal_candidate"):
        return "passed"
    local_date = str(row.get("local_date") or "").strip()
    city_timing_local_date = str(row.get("city_timing_local_date") or "").strip()
    if local_date and city_timing_local_date and local_date != city_timing_local_date:
        return "historical_local_date"
    city_timing_status = str(row.get("city_timing_status") or "")
    if row.get("city_timing_tg_allowed") is False and city_timing_status in CANONICAL_TIMING_BLOCK_STATUSES:
        return "timing"
    paper_timing = str(row.get("paper_timing_label") or "")
    if paper_timing in {
        "late_hold",
        "too_early_preheat",
        "too_late_entry",
        "waiting_near_peak_confirmation",
    }:
        return "timing"
    return str(row.get("diagnostic_blocker_class") or "unknown")


def price_context_repair_class(row: Mapping[str, Any]) -> str:
    diagnostic = str(row.get("price_context_diagnostic_class") or "unknown")
    timing_masked = (
        str(row.get("effective_flow_blocker_class") or "") in {"timing", "historical_local_date"}
        or str(row.get("paper_timing_label") or "") in {"late_hold", "too_late_entry"}
        or str(row.get("city_timing_status") or "") in {"late_watch_only", "post_close_block"}
    )
    if diagnostic == "strategy_above_candidate":
        return "strategy_above_candidate_late_or_historical" if timing_masked else "strategy_above_candidate_current"
    if diagnostic == "strategy_above_candidate_quote_missing":
        return (
            "strategy_above_candidate_quote_missing_late_or_historical"
            if timing_masked
            else "strategy_above_candidate_quote_missing_current"
        )
    if diagnostic == "strategy_not_selected_by_preflip_alignment":
        return "strategy_not_selected_by_preflip_alignment"
    if diagnostic == "directional_strategy_bucket_expected":
        market_status = str(row.get("price_context_market_status") or "")
        quote_missing = market_status in {"", "no_candidate_bucket", "candidate_not_quoted", "candidate_quote_missing_price"}
        if quote_missing:
            return (
                "directional_strategy_bucket_quote_missing_late_or_preheat"
                if timing_masked
                else "directional_strategy_bucket_quote_missing_current"
            )
        return (
            "directional_strategy_bucket_quote_confirmed_late_or_preheat"
            if timing_masked
            else "directional_strategy_bucket_quote_confirmed_current"
        )
    if diagnostic == "primary_fallback_mismatch":
        return "primary_fallback_mismatch_late_or_historical" if timing_masked else "primary_fallback_mismatch_current"
    if diagnostic == "missing_preflip_city_snapshot":
        if (
            row.get("strategy_bucket") in (None, "")
            and str(row.get("weather_brain_gate") or "") == "strategy_without_bucket"
        ):
            return "missing_preflip_snapshot_non_actionable"
        return "missing_preflip_snapshot_late_or_historical" if timing_masked else "missing_preflip_snapshot_current"
    if diagnostic == "missing_strategy_bucket":
        strategy = str(row.get("strategy") or "")
        side = str(row.get("side") or "").upper()
        gate = str(row.get("weather_brain_gate") or "")
        if (
            row.get("strategy_bucket") in (None, "")
            and (
                strategy in {"thermal_observation", "source_conflict_block"}
                or side in {"WAIT", "DO_NOT_TOUCH"}
                or gate == "strategy_without_bucket"
            )
        ):
            return "strategy_bucket_absent_non_actionable"
        return "missing_strategy_bucket_late_or_historical" if timing_masked else "missing_strategy_bucket_current"
    if diagnostic != "candidate_bucket_mismatch":
        return diagnostic
    if timing_masked:
        return "candidate_bucket_mismatch_late_or_historical"
    return "candidate_bucket_mismatch_current"


def source_repair_class(row: Mapping[str, Any]) -> str:
    source_class = str(row.get("source_diagnostic_class") or "unknown")
    if source_class in {"clean_source", "source_check_unavailable"}:
        return source_class

    blockers = [str(blocker) for blocker in row.get("blockers") or []]
    source_blocks_strict = any(
        blocker.startswith("source_not_clean_for_strict_signal:") for blocker in blockers
    )
    effective = str(row.get("effective_flow_blocker_class") or "")
    non_source_blockers = [
        blocker
        for blocker in blockers
        if not blocker.startswith("source_not_clean_for_strict_signal:")
        and blocker != "current_decision_source_repair_required"
    ]

    if source_class == "source_advisory_conflict":
        if source_blocks_strict and effective not in {"timing", "historical_local_date"} and not non_source_blockers:
            return "source_gate_relevant_conflict"
        return "source_advisory_shadow"

    if source_class == "source_repair_required":
        if source_blocks_strict and effective not in {"timing", "historical_local_date"}:
            return "source_gate_relevant_repair_required"
        return "source_repair_required_shadow"

    if source_blocks_strict and effective not in {"timing", "historical_local_date"}:
        return f"{source_class}_gate_relevant"
    return f"{source_class}_shadow"


def underlying_repair_class(row: Mapping[str, Any]) -> str:
    diagnostic = str(row.get("diagnostic_blocker_class") or "unknown")
    if diagnostic != "brain":
        return diagnostic
    effective = str(row.get("effective_flow_blocker_class") or "")
    if effective == "brain":
        return "brain_active_current_confirmation"
    return "brain_shadow_historical_or_timing"


def bucket_delta(left: Any, right: Any) -> int | None:
    left_int = safe_int(left)
    right_int = safe_int(right)
    if left_int is None or right_int is None:
        return None
    return left_int - right_int


def candidate_row(
    row: Mapping[str, Any],
    blockers: list[str],
    *,
    generated_at_utc: str,
    source_by_icao: Mapping[str, Mapping[str, Any]],
    preflip_by_icao_date: Mapping[tuple[str, str], Mapping[str, Any]],
    city_timing_by_icao: Mapping[str, Mapping[str, Any]],
    decision_by_icao: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    candidate = not blockers
    hour = local_hour(row, generated_at_utc)
    entry_price_raw = row.get("entry_price_raw")
    entry_price_effective = entry_price_raw if entry_price_raw is not None else row.get("entry_price")
    icao = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or "").strip()
    preflip = preflip_by_icao_date.get((icao, local_date), {})
    city_timing = city_timing_by_icao.get(icao, {})
    preflip_candidate_bucket = preflip.get("candidate_next_bucket") if isinstance(preflip, Mapping) else None
    preflip_primary_bucket = preflip.get("primary_bucket") if isinstance(preflip, Mapping) else None
    strategy_alignment_bucket = preflip.get("strategy_alignment_bucket") if isinstance(preflip, Mapping) else None
    row_strategy_bucket = row.get("strategy_bucket")
    alignment_matches_row = (
        strategy_alignment_bucket not in (None, "")
        and row_strategy_bucket not in (None, "")
        and str(strategy_alignment_bucket) == str(row_strategy_bucket)
    )
    preflip_market = (
        preflip_strategy_alignment_market(preflip)
        if isinstance(preflip, Mapping) and alignment_matches_row
        else (preflip_candidate_market(preflip) if isinstance(preflip, Mapping) else {})
    )
    price_context_class = price_context_diagnostic_class(row, preflip_by_icao_date)
    current_decision = (decision_by_icao or {}).get(icao, {})
    current_brain_verdict = current_decision.get("brain_verdict") if isinstance(current_decision, Mapping) else None
    current_source_trust = current_decision.get("source_trust") if isinstance(current_decision, Mapping) else None
    decision_snapshot_mismatch = bool(current_brain_verdict and current_brain_verdict != row.get("brain_verdict"))
    backlog = strict_review_backlog_detail(row, blockers)
    candidate_payload = {
        "strict_paper_signal_candidate": candidate,
        "telegram_policy": "operator_watch_only",
        "telegram_auto_send_allowed_by_this_board": False,
        "signal_signature": signal_signature(row),
        "blockers": blockers,
        "icao": icao,
        "city": row.get("city"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "side": row.get("side"),
        "strategy_bucket": row.get("strategy_bucket"),
        "entry_price": entry_price_effective,
        "entry_price_effective": entry_price_effective,
        "entry_price_raw": entry_price_raw,
        "entry_price_defaulted": row.get("entry_price_defaulted"),
        "entry_price_source": row.get("entry_price_source"),
        "price_diagnostic_class": price_diagnostic_class(row),
        "price_relevance_class": price_relevance_class(row),
        "price_context_diagnostic_class": price_context_class,
        "price_context_candidate_bucket": preflip_candidate_bucket,
        "price_context_primary_bucket": preflip_primary_bucket,
        "price_context_candidate_bucket_source": preflip.get("candidate_bucket_source") if isinstance(preflip, Mapping) else None,
        "price_context_candidate_bucket_link_status": preflip.get("candidate_bucket_link_status") if isinstance(preflip, Mapping) else None,
        "price_context_strategy_alignment_bucket": strategy_alignment_bucket,
        "price_context_bucket_delta": bucket_delta(preflip_candidate_bucket, row.get("strategy_bucket")),
        "price_context_primary_bucket_delta": bucket_delta(preflip_primary_bucket, row.get("strategy_bucket")),
        "price_context_entry_timing_state": preflip.get("entry_timing_state") if isinstance(preflip, Mapping) else None,
        "price_context_market_status": preflip_market.get("market_compare_status"),
        "preflip_candidate_next_bucket": preflip_candidate_bucket,
        "preflip_primary_bucket": preflip_primary_bucket,
        "preflip_strategy_core_gate": preflip.get("strategy_core_gate") if isinstance(preflip, Mapping) else None,
        "preflip_candidate_core_probability": preflip_market.get("candidate_core_probability"),
        "preflip_candidate_market_verdict": preflip_market.get("candidate_market_verdict"),
        "preflip_candidate_market_yes_price": preflip_market.get("candidate_market_yes_price"),
        "preflip_candidate_market_no_price": preflip_market.get("candidate_market_no_price"),
        "price_required_for_strict_watch": price_required_for_strict_watch(row),
        "source_diagnostic_class": source_diagnostic_class(row, source_by_icao, decision_by_icao),
        "weather_brain_gate": row.get("weather_brain_gate"),
        "brain_verdict": row.get("brain_verdict"),
        "current_brain_verdict": current_brain_verdict,
        "current_source_trust": current_source_trust,
        "decision_snapshot_mismatch": decision_snapshot_mismatch,
        "paper_outcome": row.get("paper_outcome"),
        "paper_win": row.get("paper_win"),
        "paper_pnl_usd": row.get("paper_pnl_usd"),
        "paper_permission": row.get("paper_permission"),
        "base_paper_permission": row.get("base_paper_permission"),
        "paper_soft_reason": row.get("paper_soft_reason"),
        "paper_timing_label": row.get("paper_timing_label"),
        "city_timing_status": city_timing.get("timing_status") if isinstance(city_timing, Mapping) else None,
        "city_timing_local_date": (
            str(city_timing.get("local_time") or "").split("T", 1)[0]
            if isinstance(city_timing, Mapping) and city_timing.get("local_time")
            else None
        ),
        "city_timing_recommended_action": (
            city_timing.get("recommended_action") if isinstance(city_timing, Mapping) else None
        ),
        "city_timing_tg_allowed": city_timing.get("tg_timing_allowed") if isinstance(city_timing, Mapping) else None,
        "local_hour_at_signal": hour,
        "max_tg_watch_local_hour": MAX_TG_WATCH_LOCAL_HOUR,
        "diagnostic_blocker_class": row.get("diagnostic_blocker_class"),
        "diagnostic_blocker_subclass": row.get("diagnostic_blocker_subclass"),
        "diagnostic_blocker_reason_group": row.get("diagnostic_blocker_reason_group"),
        "strict_review_backlog_class": backlog.get("strict_review_backlog_class"),
        "strict_review_backlog_candidate": backlog.get("strict_review_backlog_candidate"),
        "promotion_target": backlog.get("promotion_target"),
        "promotion_next_action": backlog.get("promotion_next_action"),
        "read_only": True,
        "paper_only": True,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
    }
    candidate_payload["effective_flow_blocker_class"] = effective_flow_blocker_class(candidate_payload)
    candidate_payload["price_context_repair_class"] = price_context_repair_class(candidate_payload)
    candidate_payload["source_repair_class"] = source_repair_class(candidate_payload)
    candidate_payload["underlying_repair_class"] = underlying_repair_class(candidate_payload)
    candidate_payload.update(timing_allowed_failure_detail(candidate_payload))
    candidate_payload.update(timing_allowed_core_repair_detail(candidate_payload))
    return candidate_payload


def build_payload(
    *,
    paper_json: Path = PAPER_JSON,
    source_conflict_json: Path = SOURCE_CONFLICT_JSON,
    pre_flip_json: Path = PRE_FLIP_JSON,
    decision_json: Path = DECISION_JSON,
    city_timing_json: Path = CITY_TIMING_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    paper_payload = read_json(paper_json)
    source_by_icao = rows_by_icao(read_json(source_conflict_json))
    preflip_by_icao_date = rows_by_icao_date(read_json(pre_flip_json))
    decision_by_icao = rows_by_icao(read_json(decision_json))
    city_timing_payload = read_json(city_timing_json)
    city_timing_by_icao = rows_by_icao(city_timing_payload)
    city_timing_summary = timing_summary(city_timing_payload)
    out_rows = [
        candidate_row(
            row,
            signal_blockers(
                row,
                generated_at_utc=generated,
                source_by_icao=source_by_icao,
                decision_by_icao=decision_by_icao,
            ),
            generated_at_utc=generated,
            source_by_icao=source_by_icao,
            preflip_by_icao_date=preflip_by_icao_date,
            city_timing_by_icao=city_timing_by_icao,
            decision_by_icao=decision_by_icao,
        )
        for row in rows(paper_payload)
    ]
    candidates = [row for row in out_rows if row.get("strict_paper_signal_candidate")]
    by_blocker = Counter(blocker for row in out_rows for blocker in row.get("blockers") or [])
    by_price_diagnostic_class = Counter(str(row.get("price_diagnostic_class") or "unknown") for row in out_rows)
    by_price_relevance_class = Counter(str(row.get("price_relevance_class") or "unknown") for row in out_rows)
    by_price_context_repair_class = Counter(
        str(row.get("price_context_repair_class") or "unknown") for row in out_rows
    )
    by_source_diagnostic_class = Counter(str(row.get("source_diagnostic_class") or "unknown") for row in out_rows)
    by_source_repair_class = Counter(str(row.get("source_repair_class") or "unknown") for row in out_rows)
    by_diagnostic_blocker_class = Counter(
        str(row.get("diagnostic_blocker_class") or "unknown") for row in out_rows
    )
    by_underlying_repair_class = Counter(
        str(row.get("underlying_repair_class") or "unknown") for row in out_rows
        if str(row.get("diagnostic_blocker_class") or "") not in {"", "passed", "timing"}
    )
    by_diagnostic_blocker_subclass = Counter(
        str(row.get("diagnostic_blocker_subclass") or "unknown") for row in out_rows
    )
    by_diagnostic_blocker_reason_group = Counter(
        str(row.get("diagnostic_blocker_reason_group") or "unknown") for row in out_rows
    )
    by_effective_flow_blocker_class = Counter(
        str(row.get("effective_flow_blocker_class") or "unknown") for row in out_rows
    )
    by_city_timing_status = Counter(str(row.get("city_timing_status") or "missing") for row in out_rows)
    by_paper_permission = Counter(str(row.get("paper_permission") or "unknown") for row in out_rows)
    passed_rows = [row for row in out_rows if str(row.get("diagnostic_blocker_class") or "") == "passed"]
    passed_non_strict_rows = [row for row in passed_rows if not row.get("strict_paper_signal_candidate")]
    passed_non_strict_by_permission = Counter(
        str(row.get("paper_permission") or "unknown") for row in passed_non_strict_rows
    )
    passed_non_strict_by_blocker = Counter(
        blocker for row in passed_non_strict_rows for blocker in row.get("blockers") or []
    )
    strict_review_backlog_rows = [row for row in out_rows if row.get("strict_review_backlog_candidate")]
    by_strict_review_backlog_class = Counter(
        str(row.get("strict_review_backlog_class") or "unknown") for row in out_rows
    )
    strict_review_backlog_by_icao = Counter(
        str(row.get("icao") or "unknown") for row in strict_review_backlog_rows
    )
    strict_review_backlog_by_permission = Counter(
        str(row.get("paper_permission") or "unknown") for row in strict_review_backlog_rows
    )
    strict_review_backlog_closed_rows = [
        row for row in strict_review_backlog_rows if str(row.get("paper_outcome") or "") in CLOSED_OUTCOMES
    ]
    strict_review_backlog_pending_rows = [
        row for row in strict_review_backlog_rows if str(row.get("paper_outcome") or "") == PENDING_OUTCOME
    ]
    strict_review_backlog_wins = sum(
        1 for row in strict_review_backlog_closed_rows if str(row.get("paper_outcome") or "") == "paper_win"
    )
    strict_review_backlog_losses = sum(
        1 for row in strict_review_backlog_closed_rows if str(row.get("paper_outcome") or "") == "paper_loss"
    )
    strict_review_backlog_pnl = round(
        sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in strict_review_backlog_closed_rows),
        4,
    )
    strict_review_backlog_closed_by_class = Counter(
        str(row.get("strict_review_backlog_class") or "unknown") for row in strict_review_backlog_closed_rows
    )
    strict_review_backlog_pnl_by_class: dict[str, float] = {}
    for row in strict_review_backlog_closed_rows:
        klass = str(row.get("strict_review_backlog_class") or "unknown")
        strict_review_backlog_pnl_by_class[klass] = round(
            strict_review_backlog_pnl_by_class.get(klass, 0.0)
            + (safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0),
            4,
        )
    strict_review_backlog_class_decisions = strict_review_backlog_quality_decisions(
        strict_review_backlog_rows
    )
    for row in strict_review_backlog_rows:
        klass = str(row.get("strict_review_backlog_class") or "unknown")
        decision = strict_review_backlog_class_decisions.get(klass, {})
        row["strict_review_backlog_class_decision"] = decision.get("decision")
        row["strict_review_backlog_class_next_action"] = decision.get("next_action")
    strict_review_backlog_loss_details = strict_review_loss_details(strict_review_backlog_rows)
    timing_allowed_non_candidate_rows = [
        row
        for row in out_rows
        if row.get("city_timing_tg_allowed") is True and not row.get("strict_paper_signal_candidate")
    ]
    timing_allowed_non_candidate_by_blocker_class = Counter(
        str(row.get("diagnostic_blocker_class") or "unknown") for row in timing_allowed_non_candidate_rows
    )
    timing_allowed_non_candidate_by_permission = Counter(
        str(row.get("paper_permission") or "unknown") for row in timing_allowed_non_candidate_rows
    )
    timing_allowed_non_candidate_by_gate = Counter(
        str(row.get("weather_brain_gate") or "unknown") for row in timing_allowed_non_candidate_rows
    )
    timing_allowed_non_candidate_by_failure_class = Counter(
        str(row.get("timing_allowed_failure_class") or "unknown")
        for row in timing_allowed_non_candidate_rows
    )
    timing_allowed_non_candidate_by_factor = Counter(
        str(factor)
        for row in timing_allowed_non_candidate_rows
        for factor in (row.get("timing_allowed_failure_factors") or [])
    )
    timing_allowed_core_confirmation_by_repair_class = Counter(
        str(row.get("timing_allowed_core_repair_class") or "unknown")
        for row in timing_allowed_non_candidate_rows
    )
    timing_allowed_core_confirmation_by_gap = Counter(
        str(row.get("timing_allowed_core_confirmation_gap") or "unknown")
        for row in timing_allowed_non_candidate_rows
    )
    timing_allowed_non_candidate_detail_rows = timing_allowed_non_candidate_details(
        timing_allowed_non_candidate_rows
    )
    top_city_reason = Counter(
        (
            str(row.get("icao") or "unknown"),
            str(row.get("diagnostic_blocker_reason_group") or "unknown"),
        )
        for row in out_rows
    )
    top_city_permission = Counter(
        (
            str(row.get("icao") or "unknown"),
            str(row.get("paper_permission") or "unknown"),
        )
        for row in out_rows
    )
    decision_snapshot_mismatch_icaos = sorted(
        {str(row.get("icao") or "") for row in out_rows if row.get("decision_snapshot_mismatch")}
    )
    gate_relevant_decision_mismatch_rows = [
        row
        for row in out_rows
        if row.get("decision_snapshot_mismatch") and row.get("price_required_for_strict_watch")
    ]
    decision_snapshot_mismatch_gate_relevant_icaos = sorted(
        {str(row.get("icao") or "") for row in gate_relevant_decision_mismatch_rows}
    )
    if gate_relevant_decision_mismatch_rows:
        decision_snapshot_mismatch_status = "gate_relevant_mismatch"
    elif decision_snapshot_mismatch_icaos:
        decision_snapshot_mismatch_status = "non_actionable_rows_only"
    else:
        decision_snapshot_mismatch_status = "clear"
    by_required_price_diagnostic_class = Counter(
        str(row.get("price_diagnostic_class") or "unknown")
        for row in out_rows
        if row.get("price_required_for_strict_watch")
    )
    by_required_price_context_diagnostic_class = Counter(
        str(row.get("price_context_diagnostic_class") or "unknown")
        for row in out_rows
        if "price_defaulted_or_missing" in (row.get("blockers") or [])
    )
    by_required_price_context_repair_class = Counter(
        str(row.get("price_context_repair_class") or "unknown")
        for row in out_rows
        if "price_defaulted_or_missing" in (row.get("blockers") or [])
    )
    defaulted_price_rows = [row for row in out_rows if row.get("price_diagnostic_class") == "defaulted_price"]
    gate_relevant_defaulted_price_rows = [
        row
        for row in defaulted_price_rows
        if str(row.get("price_relevance_class") or "").startswith("gate_relevant:")
    ]
    by_defaulted_price_context = Counter(
        str(row.get("price_context_diagnostic_class") or "unknown")
        for row in defaulted_price_rows
    )
    by_defaulted_price_repair_context = Counter(
        str(row.get("price_context_repair_class") or "unknown")
        for row in defaulted_price_rows
    )
    by_defaulted_price_non_actionable_reason = Counter(
        "|".join(
            [
                str(row.get("price_context_diagnostic_class") or "unknown"),
                str(row.get("diagnostic_blocker_class") or "unknown"),
                str(row.get("paper_timing_label") or "unknown"),
            ]
        )
        for row in defaulted_price_rows
        if not str(row.get("price_relevance_class") or "").startswith("gate_relevant:")
    )
    price_blocker_icaos = sorted(
        {
            str(row.get("icao") or "")
            for row in out_rows
            if "price_defaulted_or_missing" in (row.get("blockers") or [])
        }
    )
    currently_tg_timing_allowed_icaos = [
        str(icao)
        for icao in city_timing_summary.get("currently_tg_timing_allowed_icaos", [])
        if str(icao)
    ]
    strict_backlog_timing_allowed_icaos = sorted(
        {
            str(row.get("icao") or "")
            for row in strict_review_backlog_rows
            if row.get("city_timing_tg_allowed") is True
        }
    )
    if price_blocker_icaos:
        price_default_bottleneck_status = "active_gate_relevant_price_blocks"
    elif defaulted_price_rows:
        price_default_bottleneck_status = "clear_non_actionable_defaults_only"
    else:
        price_default_bottleneck_status = "clear_no_defaulted_prices"
    price_default_operator = price_default_operator_detail(
        price_default_bottleneck_status=price_default_bottleneck_status,
        defaulted_price_rows=len(defaulted_price_rows),
        gate_relevant_defaulted_price_rows=len(gate_relevant_defaulted_price_rows),
        by_defaulted_price_context=by_defaulted_price_repair_context,
        by_required_price_context_diagnostic_class=by_required_price_context_repair_class,
    )
    flow_repair_worklist = strict_flow_repair_worklist(
        out_rows=out_rows,
        timing_allowed_non_candidate_rows=timing_allowed_non_candidate_rows,
        candidates=candidates,
        city_timing_summary=city_timing_summary,
        price_default_operator=price_default_operator,
        defaulted_price_rows=defaulted_price_rows,
    )
    by_flow_repair_class = Counter(str(item.get("repair_class") or "unknown") for item in flow_repair_worklist)
    if candidates:
        timing_operator_status = "strict_candidate_available"
        timing_operator_next_action = "operator may review strict paper candidates; TG/live still require separate strict watcher"
    elif currently_tg_timing_allowed_icaos:
        timing_operator_status = "entry_window_exists_but_no_strict_candidate"
        timing_operator_next_action = "repair brain/core/source/strategy gates for timing-allowed cities; do not weaken TG timing gate"
    elif city_timing_summary.get("preheat_wait_icaos"):
        timing_operator_status = "waiting_for_next_entry_windows"
        timing_operator_next_action = "watch preheat cities and rebuild strict board when local entry window opens"
    elif city_timing_summary:
        timing_operator_status = "mostly_post_close_or_no_entry_window"
        timing_operator_next_action = "wait for next local city windows; late rows should remain paper/review only"
    else:
        timing_operator_status = "timing_board_missing"
        timing_operator_next_action = "rebuild weather_brain_city_entry_timing_board before interpreting timing bottlenecks"
    by_strategy = Counter(str(row.get("strategy") or "") for row in candidates)
    out_rows.sort(
        key=lambda row: (
            not bool(row.get("strict_paper_signal_candidate")),
            str(row.get("icao") or ""),
            str(row.get("strategy") or ""),
        )
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_brain_strict_paper_signal_board",
        "read_only": True,
        "paper_only": True,
        "telegram_auto_send_allowed_by_this_board": False,
        "real_orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "summary": {
            "rows": len(out_rows),
            "strict_paper_signal_candidates": len(candidates),
            "telegram_policy": "operator_watch_only",
            "telegram_auto_send_allowed_by_this_board": False,
            "by_blocker": dict(by_blocker),
            "by_price_diagnostic_class": dict(by_price_diagnostic_class),
            "by_price_relevance_class": dict(by_price_relevance_class),
            "by_price_context_repair_class": dict(by_price_context_repair_class),
            "by_source_diagnostic_class": dict(by_source_diagnostic_class),
            "by_source_repair_class": dict(by_source_repair_class),
            "by_diagnostic_blocker_class": dict(by_diagnostic_blocker_class),
            "by_underlying_repair_class": dict(by_underlying_repair_class),
            "by_diagnostic_blocker_subclass": dict(by_diagnostic_blocker_subclass),
            "by_diagnostic_blocker_reason_group": dict(by_diagnostic_blocker_reason_group),
            "by_effective_flow_blocker_class": dict(by_effective_flow_blocker_class),
            "by_city_timing_status": dict(by_city_timing_status),
            "city_entry_timing_by_status": city_timing_summary.get("by_timing_status"),
            "currently_tg_timing_allowed_icaos": currently_tg_timing_allowed_icaos,
            "post_close_block_icaos": city_timing_summary.get("post_close_block_icaos"),
            "preheat_wait_icaos": city_timing_summary.get("preheat_wait_icaos"),
            "strict_review_backlog_timing_allowed_icaos": strict_backlog_timing_allowed_icaos,
            "timing_allowed_non_candidate_rows": len(timing_allowed_non_candidate_rows),
            "timing_allowed_non_candidate_by_blocker_class": dict(
                timing_allowed_non_candidate_by_blocker_class
            ),
            "timing_allowed_non_candidate_by_permission": dict(timing_allowed_non_candidate_by_permission),
            "timing_allowed_non_candidate_by_gate": dict(timing_allowed_non_candidate_by_gate),
            "timing_allowed_non_candidate_by_failure_class": dict(
                timing_allowed_non_candidate_by_failure_class
            ),
            "timing_allowed_non_candidate_by_factor": dict(timing_allowed_non_candidate_by_factor),
            "timing_allowed_core_confirmation_by_repair_class": dict(
                timing_allowed_core_confirmation_by_repair_class
            ),
            "timing_allowed_core_confirmation_by_gap": dict(timing_allowed_core_confirmation_by_gap),
            "timing_allowed_non_candidate_details": timing_allowed_non_candidate_detail_rows,
            "strict_flow_repair_worklist": flow_repair_worklist,
            "by_strict_flow_repair_class": dict(by_flow_repair_class),
            "timing_operator_status": timing_operator_status,
            "timing_operator_next_action": timing_operator_next_action,
            "by_paper_permission": dict(by_paper_permission),
            "passed_rows": len(passed_rows),
            "passed_non_strict_rows": len(passed_non_strict_rows),
            "passed_non_strict_by_permission": dict(passed_non_strict_by_permission),
            "passed_non_strict_by_blocker": dict(passed_non_strict_by_blocker),
            "strict_review_backlog_rows": len(strict_review_backlog_rows),
            "strict_review_backlog_closed_rows": len(strict_review_backlog_closed_rows),
            "strict_review_backlog_pending_rows": len(strict_review_backlog_pending_rows),
            "strict_review_backlog_wins": strict_review_backlog_wins,
            "strict_review_backlog_losses": strict_review_backlog_losses,
            "strict_review_backlog_win_rate": ratio(
                strict_review_backlog_wins,
                len(strict_review_backlog_closed_rows),
            ),
            "strict_review_backlog_pnl_usd": strict_review_backlog_pnl,
            "by_strict_review_backlog_class": dict(by_strict_review_backlog_class),
            "strict_review_backlog_closed_by_class": dict(strict_review_backlog_closed_by_class),
            "strict_review_backlog_pnl_by_class": strict_review_backlog_pnl_by_class,
            "strict_review_backlog_class_decisions": strict_review_backlog_class_decisions,
            "strict_review_backlog_loss_details": strict_review_backlog_loss_details,
            "strict_review_backlog_by_icao": dict(strict_review_backlog_by_icao),
            "strict_review_backlog_by_permission": dict(strict_review_backlog_by_permission),
            "strict_review_backlog_icaos": sorted({row.get("icao") for row in strict_review_backlog_rows}),
            "promotion_target": "strict_review_only",
            "top_city_reason_groups": top_counter_rows(top_city_reason),
            "top_city_permissions": top_counter_rows(top_city_permission),
            "decision_snapshot_mismatch_icaos": decision_snapshot_mismatch_icaos,
            "decision_snapshot_mismatch_status": decision_snapshot_mismatch_status,
            "decision_snapshot_mismatch_gate_relevant_icaos": decision_snapshot_mismatch_gate_relevant_icaos,
            "decision_snapshot_mismatch_gate_relevant_rows": len(gate_relevant_decision_mismatch_rows),
            "by_required_price_diagnostic_class": dict(by_required_price_diagnostic_class),
            "by_required_price_context_diagnostic_class": dict(by_required_price_context_diagnostic_class),
            "by_required_price_context_repair_class": dict(by_required_price_context_repair_class),
            "price_default_bottleneck_status": price_default_bottleneck_status,
            "price_default_operator_status": price_default_operator["price_default_operator_status"],
            "price_default_operator_interpretation": price_default_operator[
                "price_default_operator_interpretation"
            ],
            "price_default_diagnostic_actions": price_default_operator["price_default_diagnostic_actions"],
            "price_defaulted_rows": len(defaulted_price_rows),
            "price_defaulted_gate_relevant_rows": len(gate_relevant_defaulted_price_rows),
            "by_defaulted_price_context": dict(by_defaulted_price_context),
            "by_defaulted_price_repair_context": dict(by_defaulted_price_repair_context),
            "by_defaulted_price_non_actionable_reason": dict(by_defaulted_price_non_actionable_reason),
            "price_blocker_icaos": price_blocker_icaos,
            "by_candidate_strategy": dict(by_strategy),
            "candidate_icaos": [row.get("icao") for row in candidates],
            "next_action": (
                "operator may review these strict paper candidates; do not auto-send as live/TG trading recommendation"
                if candidates
                else "wait for Wellington-like strict paper row with real price"
            ),
        },
        "rows": out_rows,
        "source_paths": {
            "paper_json": str(paper_json),
            "source_conflict_json": str(source_conflict_json),
            "pre_flip_json": str(pre_flip_json),
            "decision_json": str(decision_json),
            "city_timing_json": str(city_timing_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Strict Paper Signal Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only operator-watch candidate board**. No Telegram sends, no orders, no live flags, no risk-limit changes.",
        "",
        f"- Candidates: **{s.get('strict_paper_signal_candidates')}**",
        f"- Telegram policy: **{s.get('telegram_policy')}**",
        f"- Auto-send allowed by this board: **{s.get('telegram_auto_send_allowed_by_this_board')}**",
        f"- Candidate ICAOs: `{s.get('candidate_icaos')}`",
        f"- Blockers: `{s.get('by_blocker')}`",
        f"- Diagnostic blocker classes: `{s.get('by_diagnostic_blocker_class')}`",
        f"- Underlying repair classes: `{s.get('by_underlying_repair_class')}`",
        f"- Effective flow blocker classes: `{s.get('by_effective_flow_blocker_class')}`",
        f"- Strict flow repair worklist: `{s.get('strict_flow_repair_worklist')}`",
        f"- Paper permissions: `{s.get('by_paper_permission')}`",
        f"- Passed rows / passed non-strict: **{s.get('passed_rows')} / {s.get('passed_non_strict_rows')}**",
        f"- Passed non-strict by permission: `{s.get('passed_non_strict_by_permission')}`",
        f"- Passed non-strict blockers: `{s.get('passed_non_strict_by_blocker')}`",
        f"- Strict-review backlog rows: **{s.get('strict_review_backlog_rows')}**",
        f"- Strict-review backlog closed/pending: **{s.get('strict_review_backlog_closed_rows')} / {s.get('strict_review_backlog_pending_rows')}**",
        f"- Strict-review backlog PnL / win rate: **{s.get('strict_review_backlog_pnl_usd')} / {s.get('strict_review_backlog_win_rate')}**",
        f"- Strict-review backlog classes: `{s.get('by_strict_review_backlog_class')}`",
        f"- Strict-review backlog closed by class: `{s.get('strict_review_backlog_closed_by_class')}`",
        f"- Strict-review backlog class decisions: `{s.get('strict_review_backlog_class_decisions')}`",
        f"- Strict-review backlog loss details: `{s.get('strict_review_backlog_loss_details')}`",
        f"- Strict-review backlog ICAOs: `{s.get('strict_review_backlog_icaos')}`",
        f"- Top city/reason groups: `{s.get('top_city_reason_groups')}`",
        f"- Price diagnostics: `{s.get('by_price_diagnostic_class')}`",
        f"- Required price diagnostics: `{s.get('by_required_price_diagnostic_class')}`",
        f"- Required price context diagnostics: `{s.get('by_required_price_context_diagnostic_class')}`",
        f"- Required price context repair classes: `{s.get('by_required_price_context_repair_class')}`",
        f"- Price default bottleneck status: **{s.get('price_default_bottleneck_status')}**",
        f"- Defaulted price rows / gate-relevant: **{s.get('price_defaulted_rows')} / {s.get('price_defaulted_gate_relevant_rows')}**",
        f"- Defaulted price context: `{s.get('by_defaulted_price_context')}`",
        f"- Defaulted price repair context: `{s.get('by_defaulted_price_repair_context')}`",
        f"- Source diagnostics: `{s.get('by_source_diagnostic_class')}`",
        f"- Source repair classes: `{s.get('by_source_repair_class')}`",
        f"- Price blocker ICAOs: `{s.get('price_blocker_icaos')}`",
        "",
        "| Candidate | ICAO | Strategy | Side | Bucket | Price | Gate | Blockers |",
        "|---|---:|---|---:|---:|---:|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        if not row.get("strict_paper_signal_candidate"):
            continue
        lines.append(
            "| {candidate} | `{icao}` | {strategy} | {side} | {bucket} | {price} | {gate} | `{blockers}` |".format(
                candidate=row.get("strict_paper_signal_candidate"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                side=row.get("side"),
                bucket=row.get("strategy_bucket"),
                price=row.get("entry_price"),
                gate=row.get("weather_brain_gate"),
                blockers=row.get("blockers"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "strict_paper_signal_candidate",
    "telegram_policy",
    "signal_signature",
    "blockers",
    "icao",
    "city",
    "local_date",
    "strategy",
    "side",
    "strategy_bucket",
    "entry_price",
    "entry_price_effective",
    "entry_price_raw",
    "entry_price_defaulted",
    "entry_price_source",
    "price_diagnostic_class",
    "price_context_diagnostic_class",
    "price_context_repair_class",
    "price_context_candidate_bucket",
    "price_context_primary_bucket",
    "price_context_candidate_bucket_source",
    "price_context_candidate_bucket_link_status",
    "price_context_strategy_alignment_bucket",
    "price_context_bucket_delta",
    "price_context_primary_bucket_delta",
    "price_context_entry_timing_state",
    "price_context_market_status",
    "price_required_for_strict_watch",
    "source_diagnostic_class",
    "source_repair_class",
    "weather_brain_gate",
    "brain_verdict",
    "current_brain_verdict",
    "current_source_trust",
    "decision_snapshot_mismatch",
    "paper_outcome",
    "paper_win",
    "paper_pnl_usd",
    "paper_permission",
    "base_paper_permission",
    "paper_soft_reason",
    "paper_timing_label",
    "city_timing_status",
    "city_timing_local_date",
    "city_timing_recommended_action",
    "city_timing_tg_allowed",
    "local_hour_at_signal",
    "max_tg_watch_local_hour",
    "diagnostic_blocker_class",
    "diagnostic_blocker_subclass",
    "diagnostic_blocker_reason_group",
    "effective_flow_blocker_class",
    "underlying_repair_class",
    "timing_allowed_failure_class",
    "timing_allowed_next_repair",
    "timing_allowed_core_repair_class",
    "timing_allowed_core_confirmation_gap",
    "timing_allowed_core_repair_next_action",
    "strict_review_backlog_class",
    "strict_review_backlog_candidate",
    "strict_review_backlog_class_decision",
    "strict_review_backlog_class_next_action",
    "promotion_target",
    "promotion_next_action",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_weather_brain_strict_paper_signal_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_strict_paper_signal_board()
    s = payload["summary"]
    print(
        "weather_brain_strict_paper_signal_board "
        f"rows={s['rows']} candidates={s['strict_paper_signal_candidates']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
