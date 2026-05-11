from __future__ import annotations

# ARCH_TAG: canonical-analysis
# ARCH_ROLE: nightly threshold and positioning policy builder for preview-only decisions.

import csv
import json
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from core.time_oracle import TimeOracle


def safe_float(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def load_json(path: Path) -> Dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def load_latest_verification_by_city(path: Path) -> Dict[str, Dict]:
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    grouped: Dict[str, List[Dict]] = {}
    for row in rows:
        icao = str(row.get("icao") or "")
        if not icao:
            continue
        grouped.setdefault(icao, []).append(row)

    latest: Dict[str, Dict] = {}
    for icao, items in grouped.items():
        items.sort(
            key=lambda row: (
                1 if str(row.get("row_id") or "").startswith("live:") else 0,
                row.get("issued_at_utc") or "",
            )
        )
        latest[icao] = items[-1]
    return latest


def render_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    rows = list(rows)
    if not rows:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def normalize_confidence(value) -> Optional[float]:
    score = safe_float(value)
    if score is None:
        return None
    if score <= 1.5:
        score *= 100.0
    return round(score, 1)


def confidence_band(confidence: Optional[float]) -> str:
    if confidence is None:
        return "unknown"
    if confidence >= 80.0:
        return "strong"
    if confidence >= 68.0:
        return "workable"
    return "weak"


def spread_band(model_spread: Optional[float]) -> str:
    if model_spread is None:
        return "unknown"
    if model_spread < 1.5:
        return "low"
    if model_spread < 2.5:
        return "medium"
    return "high"


def freshness_band(obs_age_min: Optional[float]) -> str:
    if obs_age_min is None:
        return "unknown"
    if obs_age_min <= 10.0:
        return "fresh"
    if obs_age_min <= 20.0:
        return "aging"
    return "stale"


def temporal_trading_window_open(day_state_info: Optional[Dict] = None, *, icao: Optional[str] = None) -> bool:
    """Return whether automated trading alerts may fire for the station phase."""
    if icao:
        return bool(TimeOracle.temporal_gate(icao).get("passed"))
    if not isinstance(day_state_info, dict):
        return False
    if day_state_info.get("closeout_mode"):
        return False
    phase = str(day_state_info.get("temperature_phase") or day_state_info.get("time_of_day_phase") or "").lower()
    return phase not in {"overnight", "morning", "closeout", "post_peak"}


def timing_band(timing_status: str, peak_error_h: Optional[float]) -> str:
    timing_status = (timing_status or "").strip()
    if timing_status == "blind":
        return "blind"
    if timing_status == "severe_drift":
        return "severe"
    if peak_error_h is None:
        if timing_status in {"stable", "caution", "unstable"}:
            return timing_status
        return "unknown"
    if peak_error_h > 6.0:
        return "severe"
    if peak_error_h > 3.0:
        return "unstable"
    if peak_error_h > 2.0:
        return "caution"
    return "stable"


def late_day_bias_band(day_state_info: Dict) -> str:
    state = str(day_state_info.get("state") or "").strip().upper()
    closeout_mode = bool(day_state_info.get("closeout_mode"))
    temperature_phase = str(day_state_info.get("temperature_phase") or "").strip().lower()
    hours_to_peak = safe_float(day_state_info.get("hours_to_peak"))

    if closeout_mode or state in {"PEAK_LOCKED", "STALLING", "UNSTABLE"} or temperature_phase == "past_peak":
        return "closed"
    if hours_to_peak is not None and hours_to_peak <= 1.0:
        return "late_risk"
    return "open"


def market_window_band(
    *,
    signal_led_days: int,
    market_led_days: int,
    five_minute_windows: int,
    edge_profile: str,
) -> str:
    if five_minute_windows >= 12 and market_led_days >= signal_led_days:
        return "closed"
    if edge_profile == "market_faster" and five_minute_windows >= 8:
        return "closed"
    if five_minute_windows >= 8:
        return "tight"
    if edge_profile == "signal_led_candidate" and signal_led_days >= market_led_days:
        return "open"
    return "tight"


def current_activation_state(readiness_rows: Sequence[Dict[str, str]]) -> str:
    verdicts = {
        row.get("rollout_stage"): row.get("current_value")
        for row in readiness_rows
        if row.get("metric_name") == "stage_verdict"
    }
    if verdicts.get("broader_live") == "ready":
        return "broader_live"
    if verdicts.get("guarded_live") == "ready":
        return "guarded_live"
    if verdicts.get("shadow") == "ready":
        return "shadow"
    return "preview_only"


def determine_decision(
    *,
    confidence: Optional[float],
    model_spread: Optional[float],
    metar_age_min: Optional[float],
    timing_status: str,
    peak_timing_error_h: Optional[float],
    late_day_bias: str,
    ops_tag: str,
    evidence_state: str,
    latest_grade: str,
    edge_profile: str,
    signal_led_days: int,
    market_led_days: int,
    five_minute_windows: int,
) -> Tuple[str, str, str, List[str]]:
    conf_band = confidence_band(confidence)
    spread_state = spread_band(model_spread)
    freshness_state = freshness_band(metar_age_min)
    timing_state = timing_band(timing_status, peak_timing_error_h)
    market_window = market_window_band(
        signal_led_days=signal_led_days,
        market_led_days=market_led_days,
        five_minute_windows=five_minute_windows,
        edge_profile=edge_profile,
    )

    hard_reasons: List[str] = []
    if ops_tag == "no-trade":
        hard_reasons.append("ops_tag=no-trade")
    if latest_grade in {"D", "F"}:
        hard_reasons.append("verification grade D/F")
    if evidence_state in {"backfill_only", "live_row_no_positive_support_yet", "no_verified_rows"}:
        hard_reasons.append(f"evidence_state={evidence_state}")
    if freshness_state == "stale":
        hard_reasons.append("observation stale >20m")
    if timing_state in {"blind", "severe"}:
        hard_reasons.append(f"timing={timing_state}")
    if late_day_bias == "closed":
        hard_reasons.append("late-day closeout / past-peak lock")
    if conf_band == "weak":
        hard_reasons.append("confidence <68")
    if spread_state == "high":
        hard_reasons.append("model spread >=2.5C")
    if market_window == "closed":
        hard_reasons.append("market repricing window too tight / market faster")

    if hard_reasons:
        return ("NO TRADE", "strict", "reject", hard_reasons)

    buy_reasons: List[str] = []
    if conf_band == "strong":
        buy_reasons.append("confidence >=80")
    if spread_state == "low":
        buy_reasons.append("model spread <1.5C")
    if freshness_state == "fresh":
        buy_reasons.append("obs freshness <=10m")
    if timing_state in {"stable", "caution"}:
        buy_reasons.append("timing drift <=3h")
    if late_day_bias == "open":
        buy_reasons.append("not in closeout lock")
    if ops_tag in {"watch", "improving", ""}:
        buy_reasons.append("source posture is not low-trust")
    if edge_profile == "signal_led_candidate":
        buy_reasons.append("market history shows signal-led profile")
    if market_window in {"open", "tight"} and five_minute_windows < 8:
        buy_reasons.append("repricing window not dominated by 5m bursts")

    if len(buy_reasons) >= 7:
        return ("BUY", "guarded", "manual_only", buy_reasons)

    wait_reasons: List[str] = []
    if conf_band in {"strong", "workable"}:
        wait_reasons.append("confidence not weak")
    if spread_state in {"low", "medium"}:
        wait_reasons.append("spread not catastrophic")
    if freshness_state in {"fresh", "aging"}:
        wait_reasons.append("obs still usable")
    if timing_state in {"stable", "caution", "unstable"}:
        wait_reasons.append("timing still interpretable")
    if late_day_bias in {"open", "late_risk"}:
        wait_reasons.append("day not fully closed")

    return ("WAIT", "high", "monitor_only", wait_reasons)


def build_threshold_matrix_rows() -> List[Dict[str, object]]:
    return [
        {
            "decision": "BUY",
            "execution_mode": "manual_only_while_preview_only",
            "confidence_band": ">=80",
            "model_spread_c": "<1.5",
            "obs_signal_age_min": "<=10",
            "peak_timing_error_h": "<=3.0",
            "late_day_bias": "open_only",
            "evidence_state": "verified or live_support_seen",
            "edge_profile": "signal_led_candidate",
            "five_minute_reprice_windows": "<8",
            "ops_tag": "watch/improving",
            "notes": "strong manual candidate only; not autonomous while global stage remains preview-only",
        },
        {
            "decision": "WAIT",
            "execution_mode": "monitor_and_confirm",
            "confidence_band": "68-79 or mixed strong-with-risk",
            "model_spread_c": "1.5-2.5 or mixed low/medium",
            "obs_signal_age_min": "10-20",
            "peak_timing_error_h": "3.0-6.0",
            "late_day_bias": "open or late_risk",
            "evidence_state": "verified / live_support_seen / limited current support",
            "edge_profile": "mixed / market_faster / tentative signal-led",
            "five_minute_reprice_windows": "8-11 or execution-sensitive",
            "ops_tag": "watch/low-trust/improving",
            "notes": "wait for one more obs/market confirmation; do not force entry on mixed evidence",
        },
        {
            "decision": "NO TRADE",
            "execution_mode": "reject",
            "confidence_band": "<68 or unknown with other risks",
            "model_spread_c": ">=2.5",
            "obs_signal_age_min": ">20 or cache-bridge semantics",
            "peak_timing_error_h": ">6.0 or blind",
            "late_day_bias": "closed / closeout locked",
            "evidence_state": "backfill_only / live_row_no_positive_support_yet / no_verified_rows",
            "edge_profile": "noisy / late_signal_risk / market_faster closed window",
            "five_minute_reprice_windows": ">=12 with market not slower",
            "ops_tag": "no-trade or verification grade D/F",
            "notes": "ignore the signal for action; keep only for monitoring or post-analysis",
        },
    ]


def build_conservative_mode_rows() -> List[Dict[str, str]]:
    return [
        {
            "mode": "guarded",
            "when_to_use": "strong signal but still preview-only, or one moderate caution remains",
            "allowed_actions": "BUY as manual candidate only",
            "required_checks": "fresh obs, low spread, no closeout lock, no severe timing drift",
            "what_not_to_do": "do not automate or widen position size just because confidence is high",
        },
        {
            "mode": "high",
            "when_to_use": "mixed evidence, low-trust posture, market faster profile, or moderate timing/freshness risk",
            "allowed_actions": "WAIT / monitor only",
            "required_checks": "next obs update, source conflict review, check if edge survives repricing",
            "what_not_to_do": "do not convert mixed forecast or local-bias stories into action",
        },
        {
            "mode": "strict",
            "when_to_use": "backfill-only evidence, stale obs, severe timing drift, high spread, or closeout lock",
            "allowed_actions": "NO TRADE",
            "required_checks": "none for entry; only continue monitoring or debugging",
            "what_not_to_do": "do not override hard lockouts with narrative confidence",
        },
    ]


def build_current_positioning_rows(repo_root: Path) -> List[Dict[str, object]]:
    report_dir = repo_root / "reports" / "analysis"
    city_status_rows = load_csv_rows(report_dir / "city_status_matrix.csv")
    edge_rows = {
        row["icao"]: row
        for row in load_csv_rows(report_dir / "market_edge_city_regime_matrix.csv")
    }
    readiness_rows = load_csv_rows(report_dir / "confidence_activation_readiness.csv")
    activation_state = current_activation_state(readiness_rows)
    day_state = load_json(repo_root / "day_state.json")
    latest_verification_by_city = load_latest_verification_by_city(repo_root / "data" / "source_verification.jsonl")

    rows: List[Dict[str, object]] = []
    for city_row in city_status_rows:
        icao = city_row["icao"]
        state = day_state.get(icao) or {}
        day_state_info = state.get("last_day_state_info") or {}
        source_qc = state.get("last_source_qc_info") or {}
        edge_row = edge_rows.get(icao, {})
        latest_verification = latest_verification_by_city.get(icao) or {}

        confidence = normalize_confidence(day_state_info.get("confidence"))
        if confidence is None:
            confidence = normalize_confidence(latest_verification.get("confidence_at_issue"))
        model_spread = safe_float(source_qc.get("model_spread"))
        if model_spread is None:
            model_spread = safe_float(latest_verification.get("model_spread_at_issue"))
        metar_age = safe_float(source_qc.get("metar_age_min"))
        if metar_age is None:
            metar_age = safe_float(latest_verification.get("metar_age_at_issue"))
        peak_timing_error = safe_float(city_row.get("latest_peak_timing_error"))
        if peak_timing_error is None:
            peak_timing_error = safe_float(latest_verification.get("peak_timing_error"))
        signal_led_days = int(safe_float(edge_row.get("signal_led_days")) or 0)
        market_led_days = int(safe_float(edge_row.get("market_led_days")) or 0)
        five_minute_windows = int(safe_float(edge_row.get("five_minute_reprice_windows")) or 0)
        late_bias = late_day_bias_band(day_state_info)
        market_window = market_window_band(
            signal_led_days=signal_led_days,
            market_led_days=market_led_days,
            five_minute_windows=five_minute_windows,
            edge_profile=city_row.get("edge_profile", ""),
        )

        decision, conservative_mode, execution_mode, reasons = determine_decision(
            confidence=confidence,
            model_spread=model_spread,
            metar_age_min=metar_age,
            timing_status=city_row.get("timing_status", ""),
            peak_timing_error_h=peak_timing_error,
            late_day_bias=late_bias,
            ops_tag=city_row.get("ops_tag", ""),
            evidence_state=city_row.get("evidence_state", ""),
            latest_grade=city_row.get("latest_verification_quality", ""),
            edge_profile=city_row.get("edge_profile", ""),
            signal_led_days=signal_led_days,
            market_led_days=market_led_days,
            five_minute_windows=five_minute_windows,
        )
        if decision == "BUY" and activation_state == "preview_only":
            execution_mode = "manual_only_preview"

        live_window_status = "open_now"
        if late_bias == "closed":
            live_window_status = "closed_by_day_state"
        elif market_window == "closed":
            live_window_status = "closed_by_market_speed"
        elif market_window == "tight":
            live_window_status = "tight_execution_window"

        rows.append(
            {
                "icao": icao,
                "city": city_row.get("city", icao),
                "nightly_zone": city_row.get("zone"),
                "decision": decision,
                "execution_mode": execution_mode,
                "conservative_mode": conservative_mode,
                "confidence": confidence,
                "confidence_band": confidence_band(confidence),
                "model_spread": model_spread,
                "spread_band": spread_band(model_spread),
                "metar_age_min": metar_age,
                "freshness_band": freshness_band(metar_age),
                "timing_status": city_row.get("timing_status"),
                "peak_timing_error_h": peak_timing_error,
                "late_day_bias": late_bias,
                "day_state": day_state_info.get("state"),
                "edge_profile": city_row.get("edge_profile"),
                "signal_led_days": signal_led_days,
                "market_led_days": market_led_days,
                "five_minute_reprice_windows": five_minute_windows,
                "market_window_band": market_window,
                "live_window_status": live_window_status,
                "ops_tag": city_row.get("ops_tag"),
                "evidence_state": city_row.get("evidence_state"),
                "latest_verification_quality": city_row.get("latest_verification_quality"),
                "rationale": "; ".join(reasons[:4]),
                "what_not_to_do": city_row.get("what_not_to_do"),
            }
        )
    rows.sort(key=lambda item: ({"BUY": 0, "WAIT": 1, "NO TRADE": 2}.get(str(item.get("decision")), 9), str(item.get("icao"))))
    return rows


def build_threshold_positioning_report(
    *,
    activation_state: str,
    threshold_rows: Sequence[Dict[str, object]],
    current_rows: Sequence[Dict[str, object]],
) -> str:
    buy_cities = [row["icao"] for row in current_rows if row.get("decision") == "BUY"]
    wait_cities = [row["icao"] for row in current_rows if row.get("decision") == "WAIT"]
    no_trade_cities = [row["icao"] for row in current_rows if row.get("decision") == "NO TRADE"]
    nightly_green_now_closed = [
        row["icao"]
        for row in current_rows
        if row.get("nightly_zone") == "green" and row.get("decision") == "NO TRADE"
    ]
    return "\n".join(
        [
            "# Threshold and positioning policy",
            "",
            "## Principle",
            "- This policy decides when a weather signal is strong enough for action and when it should be ignored.",
            f"- Current activation state: **{activation_state}**.",
            "- While activation stays `preview_only`, any `BUY` means **manual candidate only**, not autonomous execution.",
            "- The `current positioning` section is stricter than the nightly brief: it answers `can we act right now?`, not `was this city a candidate earlier tonight?`.",
            "",
            "## Decision thresholds",
            render_table(
                [
                    "Decision",
                    "Execution mode",
                    "Confidence",
                    "Spread",
                    "Obs freshness",
                    "Peak timing",
                    "Late-day bias",
                    "Evidence",
                    "Edge profile",
                    "5m bursts",
                    "Ops tag",
                ],
                [
                    [
                        row["decision"],
                        row["execution_mode"],
                        row["confidence_band"],
                        row["model_spread_c"],
                        row["obs_signal_age_min"],
                        row["peak_timing_error_h"],
                        row["late_day_bias"],
                        row["evidence_state"],
                        row["edge_profile"],
                        row["five_minute_reprice_windows"],
                        row["ops_tag"],
                    ]
                    for row in threshold_rows
                ],
            ),
            "",
            "## Source-role policy",
            "- `obs_delta`: can help open a position only when freshness is truly fresh and the market has not already repriced.",
            "- `model_delta`: never enough by itself; only useful when spread is low and the day is not flip-flopping.",
            "- `peak_timing_delta`: downgrade / lockout signal first, not an opener.",
            "- `local_bias`: can confirm only with verified support; otherwise it is noise and should push the city into conservative mode.",
            "",
            "## Current city positioning snapshot",
            f"- BUY candidates now: **{', '.join(buy_cities) if buy_cities else 'none'}**.",
            f"- WAIT / monitor: **{', '.join(wait_cities) if wait_cities else 'none'}**.",
            f"- NO TRADE: **{', '.join(no_trade_cities) if no_trade_cities else 'none'}**.",
            f"- Nightly green but now closed: **{', '.join(nightly_green_now_closed) if nightly_green_now_closed else 'none'}**.",
            "",
            "## Hard no-trade conditions",
            "- backfill-only or live-without-positive-support evidence",
            "- stale observation age >20m or bridge-cache semantics",
            "- severe/blind peak timing",
            "- closeout/past-peak lock",
            "- model spread >=2.5C",
            "- market window already closed by fast repricing",
            "- ops tag `no-trade` or verification grade `D/F`",
            "",
            "## Policy intent",
            "- Good forecast edge is not enough. Entry must survive timing, freshness, spread, and execution-window checks.",
            "- Conservative mode exists to stop mixed or late signals from becoming expensive overtrading.",
        ]
    ) + "\n"


def build_conservative_mode_report(rows: Sequence[Dict[str, str]]) -> str:
    return "\n".join(
        [
            "# Conservative mode policy",
            "",
            "## Modes",
            render_table(
                ["Mode", "When to use", "Allowed actions", "Required checks", "What not to do"],
                [
                    [
                        row["mode"],
                        row["when_to_use"],
                        row["allowed_actions"],
                        row["required_checks"],
                        row["what_not_to_do"],
                    ]
                    for row in rows
                ],
            ),
            "",
            "## Reading",
            "- `guarded` is the highest actionability mode allowed while global activation remains preview-only.",
            "- `high` means the signal may still matter, but it is not clean enough for entry.",
            "- `strict` is a hard stop. Monitoring may continue, but the signal should not be turned into action.",
        ]
    ) + "\n"


def build_threshold_positioning_outputs(repo_root: Path) -> Dict[str, object]:
    report_dir = repo_root / "reports" / "analysis"
    report_dir.mkdir(parents=True, exist_ok=True)

    readiness_rows = load_csv_rows(report_dir / "confidence_activation_readiness.csv")
    activation_state = current_activation_state(readiness_rows)
    threshold_rows = build_threshold_matrix_rows()
    conservative_rows = build_conservative_mode_rows()
    current_rows = build_current_positioning_rows(repo_root)

    policy_path = report_dir / "threshold_positioning_policy.md"
    threshold_csv_path = report_dir / "threshold_positioning_matrix.csv"
    current_csv_path = report_dir / "current_positioning_matrix.csv"
    conservative_path = report_dir / "conservative_mode_policy.md"

    policy_path.write_text(
        build_threshold_positioning_report(
            activation_state=activation_state,
            threshold_rows=threshold_rows,
            current_rows=current_rows,
        ),
        encoding="utf-8",
    )
    conservative_path.write_text(build_conservative_mode_report(conservative_rows), encoding="utf-8")

    with threshold_csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(threshold_rows[0].keys()))
        writer.writeheader()
        writer.writerows(threshold_rows)

    with current_csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(current_rows[0].keys()))
        writer.writeheader()
        writer.writerows(current_rows)

    return {
        "activation_state": activation_state,
        "policy_path": policy_path,
        "threshold_matrix_path": threshold_csv_path,
        "current_positioning_path": current_csv_path,
        "conservative_mode_path": conservative_path,
    }
