from __future__ import annotations

"""
ARCH_TAG: analysis
ARCH_ROLE: shadow-only market evidence, settlement evidence, anomaly guard,
and edge-score builder for weather markets.

This module is intentionally conservative. It records what the market believed,
what weather/settlement evidence later showed, and where anomalies may make an
edge unsafe. It does not place trades, retune thresholds, change live truth, or
alter alert routing.
"""

import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import Any, Dict, Iterable, List, Optional, Sequence

from project_paths import BASE_DIR

MARKET_EVIDENCE_LEDGER_PATH = BASE_DIR / "data" / "market_evidence_snapshots.jsonl"
MARKET_EVIDENCE_SNAPSHOT_PATH = BASE_DIR / "reports" / "analysis" / "market_evidence_snapshot.csv"
MARKET_EVIDENCE_FACTORY_DOC_PATH = BASE_DIR / "reports" / "analysis" / "market_evidence_factory.md"

SETTLEMENT_EVIDENCE_LEDGER_PATH = BASE_DIR / "reports" / "analysis" / "settlement_evidence_ledger.csv"
SETTLEMENT_EVIDENCE_DOC_PATH = BASE_DIR / "reports" / "analysis" / "settlement_evidence_factory.md"

ANOMALY_GUARD_CASES_PATH = BASE_DIR / "reports" / "analysis" / "anomaly_guard_cases.csv"
ANOMALY_GUARD_DOC_PATH = BASE_DIR / "reports" / "analysis" / "anomaly_manipulation_guard.md"

EDGE_SCORE_RANKING_PATH = BASE_DIR / "reports" / "analysis" / "edge_score_city_ranking.csv"
EDGE_SCORE_DOC_PATH = BASE_DIR / "reports" / "analysis" / "edge_score_v1.md"

EXTERNAL_BENCHMARK_BOARD_PATH = BASE_DIR / "reports" / "analysis" / "external_benchmark_board.md"
MARKET_EVIDENCE_AUDIT_PATH = BASE_DIR / "reports" / "analysis" / "market_evidence_factory_audit.md"


EXTERNAL_BENCHMARKS: List[Dict[str, str]] = [
    {
        "name": "PolyNimbus",
        "role": "weather-market dashboard benchmark",
        "use": "compare UI/market coverage and live odds ergonomics",
        "truth_status": "external_diagnostic_only",
    },
    {
        "name": "DEMFI",
        "role": "Polymarket weather model benchmark",
        "use": "compare model probability surfaces when manually reviewed",
        "truth_status": "external_diagnostic_only",
    },
    {
        "name": "Kalshi weather markets",
        "role": "settlement design benchmark",
        "use": "compare market-resolution discipline; Kalshi often uses NWS-style settlement",
        "truth_status": "not_same_contract",
    },
    {
        "name": "Professional weather desks",
        "role": "operator-workflow benchmark",
        "use": "compare risk, anomaly, and forecast-confidence workflow patterns",
        "truth_status": "not_market_truth",
    },
]


def load_json_file(path: Path) -> Dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def load_jsonl_rows(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def build_market_evidence_snapshot_rows(signals_payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    generated_at = str(signals_payload.get("generated_at_utc") or _utc_now())
    rows: List[Dict[str, Any]] = []
    for city in signals_payload.get("cities") or []:
        if not isinstance(city, dict):
            continue
        if not _has_market_context(city):
            continue
        icao = str(city.get("icao") or "")
        contract_label = str(city.get("contract_label") or city.get("predicted_contract") or "")
        odds_updated_at = str(city.get("odds_updated_at") or city.get("odds_last_checked_at") or "")
        market_prob = _safe_float(city.get("market_prob"))
        our_prob = _safe_float(city.get("our_prob"))
        edge = _safe_float(city.get("edge_pct"))
        row = {
            "snapshot_id": _snapshot_id(generated_at, icao, contract_label, odds_updated_at, market_prob),
            "generated_at_utc": generated_at,
            "snapshot_date_utc": generated_at[:10],
            "icao": icao,
            "city": city.get("city") or city.get("name") or icao,
            "market_type": "tmax",
            "snapshot_phase": classify_snapshot_phase(city),
            "contract_label": contract_label,
            "market_prob": _fmt_float(market_prob),
            "our_prob": _fmt_float(our_prob),
            "edge_fraction": _fmt_float(edge),
            "edge_direction": edge_direction(edge),
            "decision": city.get("decision") or "",
            "decision_reason": city.get("decision_reason") or "",
            "day_max_c": _fmt_float(city.get("day_max")),
            "predicted_max_c": _fmt_float(city.get("predicted_max")),
            "next_level_target_c": _fmt_float(city.get("next_level_target_c")),
            "boundary_margin_c": _fmt_float(city.get("boundary_margin")),
            "odds_status": city.get("odds_status") or "",
            "odds_context_status": city.get("odds_context_status") or "",
            "odds_updated_at": odds_updated_at,
            "odds_live_quote_count": city.get("odds_live_quote_count") or "",
            "truth_status": city.get("temperature_truth_status") or "",
            "truth_contract_status": city.get("temperature_truth_contract_status") or "",
            "settlement_truth_check": city.get("settlement_truth_check") or "",
            "settlement_verification_state": city.get("settlement_verification_state") or "",
            "confidence": _fmt_float(city.get("confidence")),
            "model_agreement": city.get("model_agreement") or "",
            "model_spread_c": _fmt_float(city.get("model_spread_c")),
            "preview_status": city.get("preview_status") or "",
            "preview_allowed_mode": city.get("preview_allowed_mode") or "",
            "evidence_use": evidence_use_for_snapshot(city),
        }
        rows.append(row)
    rows.sort(key=lambda item: (str(item.get("snapshot_phase")), str(item.get("icao"))))
    return rows


def append_market_evidence_ledger(path: Path, rows: Sequence[Dict[str, Any]]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    if path.exists():
        for existing in load_jsonl_rows(path):
            snapshot_id = existing.get("snapshot_id")
            if snapshot_id:
                seen.add(str(snapshot_id))
    new_rows: List[Dict[str, Any]] = []
    for row in rows:
        snapshot_id = row.get("snapshot_id")
        if not snapshot_id:
            continue
        snapshot_id = str(snapshot_id)
        if snapshot_id in seen:
            continue
        seen.add(snapshot_id)
        new_rows.append(dict(row))
    if not new_rows:
        return 0
    with path.open("a", encoding="utf-8") as handle:
        for row in new_rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return len(new_rows)


def build_settlement_evidence_rows(source_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    evidence: List[Dict[str, Any]] = []
    for row in source_rows:
        icao = str(row.get("icao") or "")
        local_date = str(row.get("date_local") or "")
        if not icao or not local_date:
            continue
        actual = _safe_float(row.get("actual_daymax"))
        issued = _safe_float(row.get("issued_display_tmax"))
        error = _safe_float(row.get("tmax_absolute_error"))
        if error is None and actual is not None and issued is not None:
            error = issued - actual
        match = ""
        if actual is not None and issued is not None:
            match = "yes" if abs(actual - issued) <= 0.01 else "no"
        flags = _list_to_pipe(row.get("source_conflict_flags_at_issue") or row.get("conflict_flags_at_issue"))
        evidence.append(
            {
                "row_id": row.get("row_id") or "",
                "date_local": local_date,
                "icao": icao,
                "issued_at_utc": row.get("issued_at_utc") or "",
                "issued_phase": row.get("issued_phase") or "",
                "issued_display_tmax": _fmt_float(issued),
                "actual_daymax": _fmt_float(actual),
                "delta_issued_minus_actual": _fmt_float(error),
                "reconstruction_match": match,
                "verification_quality_grade": row.get("verification_quality_grade") or "",
                "settlement_truth_check": row.get("settlement_truth_check") or "",
                "source_conflict_flags": flags,
                "false_upside_after_closeout": str(bool(row.get("false_upside_after_closeout_flag"))).lower(),
                "settlement_use": settlement_use_label(match, flags, row),
            }
        )
    evidence.sort(key=lambda item: (str(item.get("date_local")), str(item.get("icao")), str(item.get("issued_at_utc"))))
    return evidence


def build_anomaly_guard_rows(source_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    anomaly_rows: List[Dict[str, Any]] = []
    for row in source_rows:
        icao = str(row.get("icao") or "")
        local_date = str(row.get("date_local") or "")
        if not icao or not local_date:
            continue
        flags = set(_extract_flags(row.get("source_conflict_flags_at_issue") or row.get("conflict_flags_at_issue")))
        error = _safe_float(row.get("tmax_absolute_error"))
        metar_age = _safe_float(row.get("metar_age_at_issue"))
        model_spread = _safe_float(row.get("model_spread_at_issue"))

        if error is not None and abs(error) >= 2.0:
            anomaly_rows.append(_anomaly(row, "settlement_reconstruction_gap", "high", f"issued vs actual gap {error:.1f}C"))
        if bool(row.get("false_upside_after_closeout_flag")):
            anomaly_rows.append(_anomaly(row, "false_upside_after_closeout", "medium", "forecast stayed above fact after closeout"))
        if {"wu_metar_divergence", "taf_conflict", "nowcast_conflict", "consensus_local_hotspot"} & flags:
            severity = "high" if "wu_metar_divergence" in flags else "medium"
            anomaly_rows.append(_anomaly(row, "source_divergence", severity, _list_to_pipe(sorted(flags))))
        if metar_age is not None and metar_age >= 60:
            anomaly_rows.append(_anomaly(row, "stale_observation", "medium", f"METAR age {metar_age:.0f}m"))
        if model_spread is not None and model_spread >= 3.0:
            anomaly_rows.append(_anomaly(row, "wide_model_spread", "low", f"model spread {model_spread:.1f}C"))
    anomaly_rows.sort(key=lambda item: (str(item.get("date_local")), str(item.get("icao")), str(item.get("severity"))))
    return anomaly_rows


def detect_temperature_jump(
    *,
    previous_temp_c: Any,
    next_temp_c: Any,
    minutes_between: Any,
    max_c_per_hour: float = 5.0,
) -> Dict[str, Any]:
    prev = _safe_float(previous_temp_c)
    nxt = _safe_float(next_temp_c)
    minutes = _safe_float(minutes_between)
    if prev is None or nxt is None or minutes is None or minutes <= 0:
        return {"anomaly": False, "type": "insufficient_data", "rate_c_per_hour": ""}
    rate = abs(nxt - prev) / minutes * 60.0
    return {
        "anomaly": rate >= max_c_per_hour,
        "type": "impossible_temperature_jump" if rate >= max_c_per_hour else "normal_temperature_change",
        "rate_c_per_hour": round(rate, 2),
    }


def detect_market_price_jump(
    *,
    previous_price: Any,
    next_price: Any,
    minutes_between: Any,
    min_jump: float = 0.35,
    max_minutes: float = 30.0,
) -> Dict[str, Any]:
    prev = _safe_float(previous_price)
    nxt = _safe_float(next_price)
    minutes = _safe_float(minutes_between)
    if prev is None or nxt is None or minutes is None or minutes < 0:
        return {"anomaly": False, "type": "insufficient_data", "jump": ""}
    jump = abs(nxt - prev)
    is_anomaly = jump >= min_jump and minutes <= max_minutes
    return {
        "anomaly": is_anomaly,
        "type": "rapid_market_reprice" if is_anomaly else "normal_market_move",
        "jump": round(jump, 4),
    }


def detect_neighbor_divergence(
    *,
    station_temp_c: Any,
    neighbor_temps_c: Sequence[Any],
    threshold_c: float = 2.5,
) -> Dict[str, Any]:
    station = _safe_float(station_temp_c)
    neighbors = [_safe_float(value) for value in neighbor_temps_c]
    neighbors = [value for value in neighbors if value is not None]
    if station is None or not neighbors:
        return {"anomaly": False, "type": "insufficient_data", "delta_c": ""}
    neighbor_median = median(neighbors)
    delta = station - neighbor_median
    return {
        "anomaly": abs(delta) >= threshold_c,
        "type": "neighbor_temperature_divergence" if abs(delta) >= threshold_c else "neighbor_cluster_ok",
        "delta_c": round(delta, 2),
    }


def build_edge_score_rows(
    market_rows: Sequence[Dict[str, Any]],
    anomaly_rows: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    anomalous_city_dates = {
        (str(row.get("icao")), str(row.get("date_local") or row.get("snapshot_date_utc") or ""))
        for row in anomaly_rows
        if str(row.get("severity")) in {"high", "critical"}
    }
    rows: List[Dict[str, Any]] = []
    for row in market_rows:
        edge = _safe_float(row.get("edge_fraction"))
        market_prob = _safe_float(row.get("market_prob"))
        our_prob = _safe_float(row.get("our_prob"))
        confidence = _safe_float(row.get("confidence")) or 0.0
        settlement_check = str(row.get("settlement_truth_check") or "").lower()
        odds_status = str(row.get("odds_status") or "").lower()
        icao = str(row.get("icao") or "")
        snapshot_date = str(row.get("snapshot_date_utc") or "")
        settlement_factor = settlement_factor_for(settlement_check, str(row.get("settlement_verification_state") or ""))
        edge_abs = abs(edge) if edge is not None else 0.0
        current_anomaly = (icao, snapshot_date) in anomalous_city_dates
        anomaly_penalty = 35.0 if current_anomaly else 0.0
        odds_penalty = 20.0 if odds_status and odds_status != "live_quotes" else 0.0
        score = edge_abs * 70.0 + min(confidence, 100.0) * 0.20 + settlement_factor * 25.0 - anomaly_penalty - odds_penalty
        score = max(0.0, min(100.0, round(score, 1)))
        rows.append(
            {
                "icao": icao,
                "city": row.get("city") or icao,
                "contract_label": row.get("contract_label") or "",
                "market_prob": _fmt_float(market_prob),
                "our_prob": _fmt_float(our_prob),
                "edge_fraction": _fmt_float(edge),
                "edge_direction": row.get("edge_direction") or edge_direction(edge),
                "settlement_truth_check": row.get("settlement_truth_check") or "",
                "odds_status": row.get("odds_status") or "",
                "anomaly_risk": "high" if current_anomaly else "normal",
                "edge_score_v1": score,
                "operator_bucket": operator_bucket_for_score(
                    score,
                    settlement_factor,
                    current_anomaly,
                    edge_abs,
                    row.get("edge_direction") or edge_direction(edge),
                ),
                "recommendation": recommendation_for_score(
                    score,
                    settlement_factor,
                    current_anomaly,
                    edge_abs,
                    row.get("edge_direction") or edge_direction(edge),
                ),
            }
        )
    rows.sort(key=lambda item: (-float(item["edge_score_v1"]), str(item.get("icao"))))
    return rows


def classify_snapshot_phase(city: Dict[str, Any]) -> str:
    phase = str(city.get("temperature_phase") or city.get("issued_phase") or "").lower()
    contract_status = str(city.get("temperature_truth_contract_status") or "").lower()
    if "closing" in phase or "closeout" in phase:
        return "closeout"
    if phase in {"past_peak", "post_peak"} or contract_status == "market_confirmed":
        return "post_peak"
    if phase in {"near_peak"}:
        return "near_peak"
    if phase in {"morning", "rising", "pre_peak"}:
        return "pre_peak"
    if phase in {"start", "early_day"}:
        return "start"
    return "unknown"


def edge_direction(edge: Optional[float]) -> str:
    if edge is None:
        return "unknown"
    if edge >= 0.05:
        return "our_yes_above_market"
    if edge <= -0.05:
        return "market_richer_than_our_yes"
    return "no_material_edge"


def evidence_use_for_snapshot(city: Dict[str, Any]) -> str:
    odds = str(city.get("odds_status") or "")
    settlement = str(city.get("settlement_truth_check") or "").lower()
    if odds != "live_quotes":
        return "audit_only_odds_not_live"
    if settlement == "pass":
        return "market_evidence_allowed"
    if settlement in {"watch", "pending"}:
        return "watch_only_no_execution"
    if settlement in {"fail", "blocked"}:
        return "blocked_by_settlement"
    return "audit_only_unknown_settlement"


def settlement_use_label(match: str, flags: str, row: Dict[str, Any]) -> str:
    if match == "no":
        return "mismatch_review"
    if "wu_metar_divergence" in flags or "taf_conflict" in flags:
        return "caution_conflicted_sources"
    if row.get("false_upside_after_closeout_flag"):
        return "caution_false_upside"
    if match == "yes":
        return "usable_evidence"
    return "shadow_incomplete"


def settlement_factor_for(settlement_check: str, verification_state: str) -> float:
    settlement = str(settlement_check or "").lower()
    verification = str(verification_state or "").lower()
    if settlement == "pass" or verification in {"verified_direct", "verified_finalized"}:
        return 1.0
    if settlement == "watch" or verification == "verified_open_day":
        return 0.45
    if settlement in {"fail", "blocked"}:
        return 0.0
    return 0.25


def operator_bucket_for_score(
    score: float,
    settlement_factor: float,
    anomaly: bool,
    edge_abs: float,
    direction: str = "",
) -> str:
    if anomaly:
        return "do_not_trade_anomaly"
    if settlement_factor < 0.75:
        return "watch_only_settlement_gate"
    if edge_abs < 0.08:
        return "low_edge"
    if score >= 70:
        return "high_potential_review_no_side" if direction == "market_richer_than_our_yes" else "high_potential_review_yes_side"
    if score >= 50:
        return "watch"
    return "low_confidence"


def recommendation_for_score(
    score: float,
    settlement_factor: float,
    anomaly: bool,
    edge_abs: float,
    direction: str = "",
) -> str:
    if anomaly:
        return "do not touch until anomaly is explained"
    if settlement_factor < 0.75:
        return "watch only; settlement evidence not strong enough"
    if edge_abs < 0.08:
        return "pass; edge too small"
    if score >= 70:
        if direction == "market_richer_than_our_yes":
            return "review NO-side manually with current market depth"
        if direction == "our_yes_above_market":
            return "review YES-side manually with current market depth"
        return "review manually with current market depth"
    if score >= 50:
        return "monitor; not automatic execution"
    return "no action"


def render_market_evidence_factory_doc(rows: Sequence[Dict[str, Any]], appended: int) -> str:
    active = len(rows)
    live = len([row for row in rows if row.get("odds_status") == "live_quotes"])
    return "\n".join(
        [
            "# Market Evidence Factory",
            "",
            "Status: shadow/operator evidence layer.",
            "",
            f"- Current market snapshot rows: {active}.",
            f"- Live-quote rows: {live}.",
            f"- New rows appended to ledger this run: {appended}.",
            "",
            "What it records:",
            "",
            "- market probability, our probability, edge, contract label;",
            "- snapshot phase: start / pre_peak / near_peak / post_peak / closeout / unknown;",
            "- odds freshness and live quote count;",
            "- truth and settlement state at the same moment.",
            "",
            "Rule: this is evidence capture, not execution. It does not change alerts, thresholds, or settlement truth.",
        ]
    ) + "\n"


def render_settlement_evidence_doc(rows: Sequence[Dict[str, Any]]) -> str:
    usable = len([row for row in rows if row.get("settlement_use") == "usable_evidence"])
    mismatch = len([row for row in rows if row.get("settlement_use") == "mismatch_review"])
    return "\n".join(
        [
            "# Settlement Evidence Factory",
            "",
            "Status: shadow/operator evidence layer.",
            "",
            f"- Settlement evidence rows: {len(rows)}.",
            f"- Usable evidence rows: {usable}.",
            f"- Mismatch review rows: {mismatch}.",
            "",
            "Purpose:",
            "",
            "For every closed or backfilled row, preserve what the system showed, what the actual max was, and whether reconstruction matched. This protects us from confusing proxy weather with market settlement truth.",
        ]
    ) + "\n"


def render_anomaly_guard_doc(rows: Sequence[Dict[str, Any]]) -> str:
    high = len([row for row in rows if row.get("severity") == "high"])
    return "\n".join(
        [
            "# Anomaly / Manipulation Guard",
            "",
            "Status: shadow/operator guard.",
            "",
            f"- Anomaly rows found from available evidence: {len(rows)}.",
            f"- High severity rows: {high}.",
            "",
            "Guards:",
            "",
            "- settlement reconstruction gap >= 2C;",
            "- false upside after closeout;",
            "- WU/METAR, TAF, nowcast, or local-hotspot divergence;",
            "- stale observations;",
            "- wide model spread;",
            "- utility functions for impossible temperature jumps, rapid market repricing, and neighbor divergence.",
            "",
            "Rule: anomaly flags lower actionability; they do not rewrite the weather fact by themselves.",
        ]
    ) + "\n"


def render_edge_score_doc(rows: Sequence[Dict[str, Any]]) -> str:
    top = rows[:5]
    lines = [
        "# Edge Score v1",
        "",
        "Status: operator ranking only. No automatic trades.",
        "",
        "Score ingredients:",
        "",
        "- absolute market-vs-our probability gap;",
        "- confidence;",
        "- settlement maturity;",
        "- odds live/stale status;",
        "- anomaly penalty.",
        "",
        "Top rows right now:",
        "",
    ]
    if not top:
        lines.append("- no market rows available")
    for row in top:
        lines.append(
            f"- {row['icao']} {row['contract_label']}: score {row['edge_score_v1']} -> {row['operator_bucket']} ({row['recommendation']})"
        )
    lines.extend(
        [
            "",
            "Rule: edge score ranks where to look. It is not a bet signal and cannot bypass settlement gates.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_external_benchmark_board() -> str:
    lines = [
        "# External Benchmark Board",
        "",
        "Status: diagnostic only.",
        "",
        "External products can be compared for coverage, UI, and market framing, but they are not truth sources for our settlement logic.",
        "",
    ]
    for benchmark in EXTERNAL_BENCHMARKS:
        lines.extend(
            [
                f"## {benchmark['name']}",
                "",
                f"- Role: {benchmark['role']}",
                f"- Use: {benchmark['use']}",
                f"- Truth status: `{benchmark['truth_status']}`",
                "",
            ]
        )
    return "\n".join(lines)


def render_market_evidence_audit_doc() -> str:
    return "\n".join(
        [
            "# Market Evidence Factory Audit",
            "",
            "Date: 2026-04-26",
            "",
            "Implemented blocks:",
            "",
            "- Market Evidence Factory: current snapshots plus JSONL ledger.",
            "- Settlement Evidence Factory: reconstruction-vs-actual ledger from source verification rows.",
            "- Anomaly / Manipulation Guard: flags suspicious evidence and utility detectors.",
            "- Edge Score v1: operator ranking, not execution.",
            "- External Benchmark Board: PolyNimbus/DEMFI/Kalshi/pro desks as diagnostic benchmarks only.",
            "",
            "Safety check:",
            "",
            "- No live max logic changed.",
            "- No settlement truth changed.",
            "- No alert thresholds changed.",
            "- No automatic trading added.",
            "- No external benchmark is used as primary truth.",
        ]
    ) + "\n"


def write_market_evidence_outputs(repo_root: Optional[Path] = None) -> Dict[str, Path]:
    root = repo_root or Path(".")
    signals = load_json_file(root / "runtime" / "polytrade_signals.json")
    source_rows = load_jsonl_rows(root / "data" / "source_verification.jsonl")

    market_rows = build_market_evidence_snapshot_rows(signals)
    appended = append_market_evidence_ledger(root / MARKET_EVIDENCE_LEDGER_PATH, market_rows)
    settlement_rows = build_settlement_evidence_rows(source_rows)
    anomaly_rows = build_anomaly_guard_rows(source_rows)
    edge_rows = build_edge_score_rows(market_rows, anomaly_rows)

    outputs = {
        "market_doc": root / MARKET_EVIDENCE_FACTORY_DOC_PATH,
        "market_snapshot": root / MARKET_EVIDENCE_SNAPSHOT_PATH,
        "market_ledger": root / MARKET_EVIDENCE_LEDGER_PATH,
        "settlement_doc": root / SETTLEMENT_EVIDENCE_DOC_PATH,
        "settlement_ledger": root / SETTLEMENT_EVIDENCE_LEDGER_PATH,
        "anomaly_doc": root / ANOMALY_GUARD_DOC_PATH,
        "anomaly_cases": root / ANOMALY_GUARD_CASES_PATH,
        "edge_doc": root / EDGE_SCORE_DOC_PATH,
        "edge_ranking": root / EDGE_SCORE_RANKING_PATH,
        "benchmark_board": root / EXTERNAL_BENCHMARK_BOARD_PATH,
        "audit": root / MARKET_EVIDENCE_AUDIT_PATH,
    }

    _write_csv(outputs["market_snapshot"], market_rows)
    _write_text(outputs["market_doc"], render_market_evidence_factory_doc(market_rows, appended))
    _write_csv(outputs["settlement_ledger"], settlement_rows)
    _write_text(outputs["settlement_doc"], render_settlement_evidence_doc(settlement_rows))
    _write_csv(outputs["anomaly_cases"], anomaly_rows)
    _write_text(outputs["anomaly_doc"], render_anomaly_guard_doc(anomaly_rows))
    _write_csv(outputs["edge_ranking"], edge_rows)
    _write_text(outputs["edge_doc"], render_edge_score_doc(edge_rows))
    _write_text(outputs["benchmark_board"], render_external_benchmark_board())
    _write_text(outputs["audit"], render_market_evidence_audit_doc())
    return outputs


def _has_market_context(city: Dict[str, Any]) -> bool:
    return any(
        city.get(key) not in (None, "")
        for key in ("market_prob", "our_prob", "edge_pct", "odds_status", "contract_label", "predicted_contract")
    )


def _snapshot_id(
    generated_at: str,
    icao: str,
    contract_label: str,
    odds_updated_at: str,
    market_prob: Optional[float],
) -> str:
    return "|".join([generated_at, icao, contract_label, odds_updated_at, "" if market_prob is None else f"{market_prob:.4f}"])


def _anomaly(row: Dict[str, Any], anomaly_type: str, severity: str, reason: str) -> Dict[str, Any]:
    return {
        "date_local": row.get("date_local") or "",
        "icao": row.get("icao") or "",
        "issued_at_utc": row.get("issued_at_utc") or "",
        "anomaly_type": anomaly_type,
        "severity": severity,
        "reason": reason,
        "row_id": row.get("row_id") or "",
    }


def _extract_flags(value: Any) -> List[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    if isinstance(value, str):
        if "|" in value:
            return [part.strip() for part in value.split("|") if part.strip()]
        return [value] if value else []
    return []


def _list_to_pipe(value: Any) -> str:
    return "|".join(_extract_flags(value))


def _safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _fmt_float(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    write_market_evidence_outputs(Path("."))
