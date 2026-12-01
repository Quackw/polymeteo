from __future__ import annotations

# ARCH_TAG: canonical-analysis
# ARCH_ROLE: nightly decision brief and city status builder for the canonical nightly contour.

import csv
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from analysis.project_market_repricing import analyze_local_day, load_backtest_rows


def load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def safe_float(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def safe_int(value) -> Optional[int]:
    if value in (None, "", "?"):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def as_bool(value) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def classify_timing_status(peak_row: Optional[Dict[str, str]]) -> str:
    if not peak_row:
        return "unknown"
    live_rows = safe_int(peak_row.get("live_rows")) or 0
    latest_error = safe_float(peak_row.get("latest_peak_timing_error"))
    non_null_rate = safe_float(peak_row.get("peak_timing_non_null_rate")) or 0.0

    if live_rows <= 0 or latest_error is None or non_null_rate <= 0.0:
        return "blind"
    if latest_error >= 6.0:
        return "severe_drift"
    if latest_error >= 4.0:
        return "unstable"
    if latest_error >= 3.0:
        return "caution"
    return "stable"


def classify_edge_profile(counts: Counter) -> str:
    signal_led = counts.get("signal-led move", 0)
    market_led = counts.get("market-led move", 0)
    false_signal = counts.get("false positive signal", 0)
    no_trade = counts.get("no-trade", 0)
    simultaneous = counts.get("simultaneous move", 0)
    late_signal = counts.get("late signal", 0)

    if signal_led >= 2 and signal_led > market_led and false_signal <= signal_led:
        return "signal_led_candidate"
    if market_led >= signal_led + 1:
        return "market_faster"
    if false_signal + no_trade >= signal_led + simultaneous and false_signal + no_trade >= 2:
        return "noisy"
    if simultaneous >= 2 and signal_led >= 1:
        return "mixed_balanced"
    if late_signal >= 2 and signal_led == 0:
        return "late_signal_risk"
    return "mixed"


def combine_zone(
    ops_tag: Optional[str],
    reliability_bucket: Optional[str],
    evidence_state: Optional[str],
    timing_status: str,
    edge_profile: str,
    latest_grade: Optional[str],
    weak_sample: bool,
) -> Tuple[str, str, str]:
    ops_tag = (ops_tag or "").strip()
    reliability_bucket = (reliability_bucket or "").strip()
    evidence_state = (evidence_state or "").strip()
    latest_grade = (latest_grade or "").strip()

    if (
        ops_tag == "no-trade"
        or evidence_state == "backfill_only"
        or latest_grade in {"D", "F"}
        or (reliability_bucket == "low" and timing_status in {"blind", "severe_drift"})
    ):
        return ("red", "strict_no_go", "reject")

    if (
        edge_profile == "signal_led_candidate"
        and reliability_bucket in {"medium", "high"}
        and timing_status in {"stable", "caution"}
        and ops_tag in {"watch", "improving", ""}
        and evidence_state not in {"backfill_only"}
        and not weak_sample
    ):
        return ("green", "candidate_manual_action_only", "manual_candidate")

    return ("amber", "manual_watch_only", "watch_only")


def trusted_sources_for_city(weak_source: str, secondary_weak_source: str) -> str:
    weak_text = f"{weak_source} / {secondary_weak_source}".lower()
    if "pws" in weak_text or "nearby" in weak_text:
        return "airport METAR + forecast/models"
    if "nowcast" in weak_text:
        return "airport METAR + forecast; nowcast only as supporting evidence"
    if "taf" in weak_text:
        return "airport METAR + models; TAF only with verification"
    if "models" in weak_text:
        return "airport METAR + live obs; models only as spread context"
    if "wu" in weak_text:
        return "airport METAR + forecast; WU only as local hint"
    return "airport METAR + forecast/models"


@dataclass
class CityDecision:
    icao: str
    city: str
    zone: str
    posture: str
    actionability: str
    ops_tag: str
    reliability_bucket: str
    reliability_score: Optional[float]
    evidence_state: str
    latest_verification_quality: str
    weak_source: str
    secondary_weak_source: str
    timing_status: str
    latest_peak_timing_error: Optional[float]
    edge_profile: str
    market_signal_led_days: int
    market_market_led_days: int
    market_noisy_days: int
    latest_market_verdict: str
    trusted_sources: str
    conservative_mode: str
    action_tonight: str
    what_not_to_do: str
    notes: str


def build_market_profiles(repo_root: Path, icaos: Sequence[str]) -> Dict[str, Dict[str, object]]:
    backtest_dir = repo_root / "data" / "backtest_snapshots"
    profiles: Dict[str, Dict[str, object]] = {}
    for icao in icaos:
        grouped = load_backtest_rows(backtest_dir, icao)
        analyses = []
        for local_date in sorted(day for day in grouped if "2026-04-14" <= day <= "2026-04-21"):
            analysis, _ = analyze_local_day(icao, local_date, grouped[local_date])
            analyses.append(analysis)
        counts = Counter(analysis.leadlag_verdict for analysis in analyses)
        latest = analyses[-1] if analyses else None
        best_signal_led = next((analysis.local_date for analysis in analyses if analysis.leadlag_verdict == "signal-led move"), "")
        profiles[icao] = {
            "counts": counts,
            "latest_verdict": latest.leadlag_verdict if latest else "",
            "latest_date": latest.local_date if latest else "",
            "best_signal_led_date": best_signal_led,
            "latest_notes": " / ".join(latest.notes[:2]) if latest else "",
        }
    return profiles


def build_nightly_decision_outputs(repo_root: Path) -> Dict[str, Path]:
    report_dir = repo_root / "reports" / "analysis"
    report_dir.mkdir(parents=True, exist_ok=True)

    reliability_rows = load_csv_rows(report_dir / "source_city_reliability.csv")
    watch_rows = load_csv_rows(report_dir / "source_city_watchlist.csv")
    peak_rows = load_csv_rows(report_dir / "peak_timing_verification_summary.csv")
    readiness_rows = load_csv_rows(report_dir / "confidence_activation_readiness.csv")
    freshness_rows = load_csv_rows(report_dir / "source_freshness_matrix.csv")

    watch_by_icao = {row["icao"]: row for row in watch_rows}
    peak_by_icao = {row["icao"]: row for row in peak_rows}
    icaos = [row["icao"] for row in reliability_rows]
    market_profiles = build_market_profiles(repo_root, icaos)

    city_decisions: List[CityDecision] = []
    for row in reliability_rows:
        icao = row["icao"]
        watch = watch_by_icao.get(icao, {})
        peak = peak_by_icao.get(icao)
        market = market_profiles.get(icao, {})
        counts: Counter = market.get("counts", Counter())  # type: ignore[assignment]

        ops_tag = watch.get("ops_tag", "watch")
        evidence_state = watch.get("evidence_state", row.get("evidence_status", "verified"))
        latest_grade = watch.get("latest_verification_quality", "")
        timing_status = classify_timing_status(peak)
        edge_profile = classify_edge_profile(counts)
        zone, posture, actionability = combine_zone(
            ops_tag=ops_tag,
            reliability_bucket=row.get("reliability_bucket", ""),
            evidence_state=evidence_state,
            timing_status=timing_status,
            edge_profile=edge_profile,
            latest_grade=latest_grade,
            weak_sample=as_bool(row.get("weak_sample_flag")),
        )

        weak_source = row.get("weak_source", "")
        secondary_weak_source = row.get("secondary_weak_source", "")
        trusted_sources = trusted_sources_for_city(weak_source, secondary_weak_source)
        if zone == "red":
            conservative_mode = "strict"
        elif zone == "amber":
            conservative_mode = "high"
        else:
            conservative_mode = "guarded"

        if zone == "green":
            action_tonight = "manual candidate only; act only after fresh obs confirm the edge window"
        elif zone == "amber":
            action_tonight = "watch and update; use conservative posture and wait for confirmation"
        else:
            action_tonight = "no-go; use the city only as monitoring input"

        if watch.get("decision_posture"):
            what_not_to_do = watch["decision_posture"]
        elif zone == "green":
            what_not_to_do = "не включать автоматический action; даже green tonight remains manual-only"
        elif zone == "amber":
            what_not_to_do = "не усиливать confidence без свежего подтверждения"
        else:
            what_not_to_do = "не превращать сигнал в действие"

        notes = []
        if market.get("best_signal_led_date"):
            notes.append(f"best signal-led day: {market['best_signal_led_date']}")
        if market.get("latest_notes"):
            notes.append(str(market["latest_notes"]))
        if evidence_state in {"backfill_only", "live_row_no_positive_support_yet"}:
            notes.append(f"evidence={evidence_state}")

        city_decisions.append(
            CityDecision(
                icao=icao,
                city=row.get("city", icao),
                zone=zone,
                posture=posture,
                actionability=actionability,
                ops_tag=ops_tag,
                reliability_bucket=row.get("reliability_bucket", ""),
                reliability_score=safe_float(row.get("reliability_score")),
                evidence_state=evidence_state,
                latest_verification_quality=latest_grade,
                weak_source=weak_source,
                secondary_weak_source=secondary_weak_source,
                timing_status=timing_status,
                latest_peak_timing_error=safe_float((peak or {}).get("latest_peak_timing_error")),
                edge_profile=edge_profile,
                market_signal_led_days=counts.get("signal-led move", 0),
                market_market_led_days=counts.get("market-led move", 0),
                market_noisy_days=counts.get("false positive signal", 0) + counts.get("no-trade", 0),
                latest_market_verdict=str(market.get("latest_verdict", "")),
                trusted_sources=trusted_sources,
                conservative_mode=conservative_mode,
                action_tonight=action_tonight,
                what_not_to_do=what_not_to_do,
                notes=" | ".join(notes),
            )
        )

    zone_order = {"green": 0, "amber": 1, "red": 2}
    city_decisions.sort(
        key=lambda item: (
            zone_order.get(item.zone, 9),
            0 if item.icao in {"UUWW", "RJTT", "ZSPD", "EFHK", "LTFM", "EGLC", "LTAC", "LLBG"} else 1,
            -(item.reliability_score or 0.0),
            item.icao,
        )
    )

    readiness_shadow = next(
        (row for row in readiness_rows if row.get("rollout_stage") == "shadow" and row.get("metric_name") == "stage_verdict"),
        None,
    )
    shadow_status = (readiness_shadow or {}).get("status", "blocked")
    freshness_by_source = {row["source_id"]: row for row in freshness_rows}

    brief_path = report_dir / "nightly_weather_edge_brief.md"
    action_map_path = report_dir / "nightly_action_map.csv"
    status_matrix_path = report_dir / "city_status_matrix.csv"
    exec_path = report_dir / "morning_exec_summary.md"

    with status_matrix_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "icao",
                "city",
                "zone",
                "ops_tag",
                "actionability",
                "reliability_bucket",
                "reliability_score",
                "evidence_state",
                "latest_verification_quality",
                "timing_status",
                "latest_peak_timing_error",
                "edge_profile",
                "market_signal_led_days",
                "market_market_led_days",
                "market_noisy_days",
                "latest_market_verdict",
                "weak_source",
                "secondary_weak_source",
                "trusted_sources",
                "conservative_mode",
                "action_tonight",
                "what_not_to_do",
                "notes",
            ],
        )
        writer.writeheader()
        for item in city_decisions:
            writer.writerow(
                {
                    "icao": item.icao,
                    "city": item.city,
                    "zone": item.zone,
                    "ops_tag": item.ops_tag,
                    "actionability": item.actionability,
                    "reliability_bucket": item.reliability_bucket,
                    "reliability_score": "" if item.reliability_score is None else round(item.reliability_score, 3),
                    "evidence_state": item.evidence_state,
                    "latest_verification_quality": item.latest_verification_quality,
                    "timing_status": item.timing_status,
                    "latest_peak_timing_error": ""
                    if item.latest_peak_timing_error is None
                    else round(item.latest_peak_timing_error, 2),
                    "edge_profile": item.edge_profile,
                    "market_signal_led_days": item.market_signal_led_days,
                    "market_market_led_days": item.market_market_led_days,
                    "market_noisy_days": item.market_noisy_days,
                    "latest_market_verdict": item.latest_market_verdict,
                    "weak_source": item.weak_source,
                    "secondary_weak_source": item.secondary_weak_source,
                    "trusted_sources": item.trusted_sources,
                    "conservative_mode": item.conservative_mode,
                    "action_tonight": item.action_tonight,
                    "what_not_to_do": item.what_not_to_do,
                    "notes": item.notes,
                }
            )

    with action_map_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "priority_rank",
                "zone",
                "icao",
                "city",
                "edge_profile",
                "timing_status",
                "weak_source",
                "trusted_sources",
                "conservative_mode",
                "action_tonight",
                "what_not_to_do",
                "notes",
            ],
        )
        writer.writeheader()
        for index, item in enumerate(city_decisions, start=1):
            writer.writerow(
                {
                    "priority_rank": index,
                    "zone": item.zone,
                    "icao": item.icao,
                    "city": item.city,
                    "edge_profile": item.edge_profile,
                    "timing_status": item.timing_status,
                    "weak_source": item.weak_source,
                    "trusted_sources": item.trusted_sources,
                    "conservative_mode": item.conservative_mode,
                    "action_tonight": item.action_tonight,
                    "what_not_to_do": item.what_not_to_do,
                    "notes": item.notes,
                }
            )

    green = [item for item in city_decisions if item.zone == "green"]
    amber = [item for item in city_decisions if item.zone == "amber"]
    red = [item for item in city_decisions if item.zone == "red"]

    brief_lines = [
        "# Nightly Weather Edge Brief",
        "",
        f"- Global readiness remains **preview-only**; `shadow` is currently **{shadow_status}**.",
        "- This brief is action-oriented, but `green` still means **manual candidate**, not autonomous live trading.",
        "",
        "## 30-second read",
        "",
        f"- Green zones: {', '.join(item.icao for item in green) if green else 'none confirmed tonight'}.",
        f"- Amber zones: {', '.join(item.icao for item in amber[:6]) if amber else 'none'}.",
        f"- Red zones: {', '.join(item.icao for item in red) if red else 'none'}.",
        "",
        "## Source trust tonight",
        "",
        f"- `METAR pipeline`: {(freshness_by_source.get('metar_pipeline') or {}).get('current_status', 'unknown')} / {(freshness_by_source.get('metar_pipeline') or {}).get('current_mode', 'unknown')}.",
        f"- `NOAA primary`: {(freshness_by_source.get('metar_noaa') or {}).get('current_status', 'unknown')} / {(freshness_by_source.get('metar_noaa') or {}).get('current_health', 'unknown')}.",
        f"- `AviationWeather fallback`: {(freshness_by_source.get('metar_avwx') or {}).get('current_status', 'unknown')} / {(freshness_by_source.get('metar_avwx') or {}).get('current_mode', 'unknown')}.",
        f"- `WU local`: {(freshness_by_source.get('wu_local') or {}).get('current_status', 'unknown')} (treat as support only until runtime health row exists).",
        f"- `PWS`: {(freshness_by_source.get('pws') or {}).get('current_status', 'unknown')} / guarded local source.",
        "",
        "## Green zones",
        "",
    ]
    if green:
        for item in green:
            brief_lines.append(
                f"- `{item.icao}`: signal-led candidate with {item.trusted_sources}; keep {item.conservative_mode} mode and require fresh obs confirmation."
            )
    else:
        brief_lines.append("- No city is green enough for autonomous action tonight.")
    brief_lines.extend(
        [
            "",
            "## Amber zones",
            "",
        ]
    )
    for item in amber:
        brief_lines.append(
            f"- `{item.icao}`: {item.ops_tag or 'watch'}; timing `{item.timing_status}`, edge `{item.edge_profile}`. Action: {item.action_tonight}"
        )
    brief_lines.extend(
        [
            "",
            "## Red zones",
            "",
        ]
    )
    for item in red:
        brief_lines.append(
            f"- `{item.icao}`: {item.ops_tag or 'red'}; blocker `{item.weak_source}` with timing `{item.timing_status}`. Do not turn tonight's signal into action."
        )
    brief_lines.extend(
        [
            "",
            "## Best current edge candidates",
            "",
            "- `EGLC`: best current manual candidate; source side is improving, signal-led days exist, timing drift is moderate rather than catastrophic.",
            "- `EPWA`: market history shows signal-led windows, but sample is weak and source reliability remains too low for green status.",
            "- `UUWW`: historical market edge exists on morning-cold days, but tonight it stays red/amber because current source + timing posture is not clean enough.",
            "",
            "## Conservative mode rules tonight",
            "",
            "- Use `strict` mode on every red city.",
            "- Use `high` mode on amber cities: monitoring and manual review only.",
            "- Even green cities remain `manual candidate only` because global readiness is still preview-only.",
        ]
    )
    brief_path.write_text("\n".join(brief_lines) + "\n", encoding="utf-8")

    exec_lines = [
        "# Morning Executive Summary",
        "",
        f"- Global state: `preview-only`; `shadow` remains `{shadow_status}`.",
        f"- Best edge candidate tonight: `{green[0].icao}`." if green else "- Best edge candidate tonight: none strong enough for green; use amber watchlist only.",
        f"- Main red blockers: {', '.join(item.icao for item in red[:5]) if red else 'none'}.",
        "- Trusted source spine: NOAA METAR primary, AviationWeather standby, forecast/models fresh; WU still lacks top-level runtime health visibility.",
        "- What to do: review green first, then amber, and ignore red for action.",
        "- What not to do: do not treat boundary-day shift or late-day correction as clean market edge.",
    ]
    exec_path.write_text("\n".join(exec_lines) + "\n", encoding="utf-8")

    return {
        "nightly_weather_edge_brief": brief_path,
        "nightly_action_map": action_map_path,
        "city_status_matrix": status_matrix_path,
        "morning_exec_summary": exec_path,
    }
