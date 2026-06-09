#!/usr/bin/env python3
"""Audit source freshness, temperature movement, and market linkage per city.

Read-only. This script does not touch live flags and never places orders.
It exists to catch quiet mismatches: stale state files, transport-fresh but
signal-stale observations, missing actual-bucket scans, and topology gaps.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.polymarket_weather_topology_watchdog import read_station_assignments  # noqa: E402
from scripts.source_brain_policy import (  # noqa: E402
    SETTLEMENT_ADAPTER_REGISTRY_JSON,
    SOURCE_CONFLICT_POLICY_JSON,
    SOURCE_REGISTRY_JSON,
    brain_gate_recommendation,
    effective_brain_grade,
    normalized_conflict_class,
    settlement_registry_entry,
    source_registry_entry,
)

REPORT_DIR = BASE_DIR / "reports" / "analysis"
CANONICAL_DAY_STATE = BASE_DIR / "data" / "day_state.json"
LEGACY_DAY_STATE = BASE_DIR / "day_state.json"
RUNTIME_STATE = BASE_DIR / "runtime" / "polymeteo_minute_state.json"
SOURCE_THERMAL_CSV = REPORT_DIR / "source_thermal_movement_audit.csv"
TOPOLOGY_CSV = REPORT_DIR / "polymarket_weather_topology_watchdog.csv"
PREVIEW_CSV = REPORT_DIR / "preview_gate_log.csv"
MATURITY_CSV = REPORT_DIR / "city_maturity_report.csv"

OUT_JSON = REPORT_DIR / "source_response_integrity_audit.json"
OUT_CSV = REPORT_DIR / "source_response_integrity_audit.csv"
OUT_MD = REPORT_DIR / "source_response_integrity_audit.md"

CITY_QC_STALE_WARNING_MIN = 45
CITY_QC_STALE_CRITICAL_MIN = 90
OBS_STALE_WARNING_MIN = 25
OBS_STALE_CRITICAL_MIN = 45
RUNTIME_STALE_WARNING_MIN = 20


def preview_fallback_from_maturity(maturity_row: Mapping[str, Any]) -> dict[str, str] | None:
    if not maturity_row:
        return None
    decision = str(maturity_row.get("decision") or "").strip()
    stage = str(maturity_row.get("maturity_stage") or "").strip()
    readiness = str(maturity_row.get("trade_readiness") or "").strip()
    remaining = str(maturity_row.get("remaining_forward_days") or "").strip()
    base_status = str(maturity_row.get("base_status") or "").strip()
    base_reason = str(maturity_row.get("blocking_reason") or "").strip()
    base_reason_lower = base_reason.lower()

    if base_status == "BASE_CONFIG_ERROR" or readiness == "blocked":
        reason = "preview gate blocked: city base/config/data contract is not ready"
        if base_reason:
            reason = f"{reason}: {base_reason}"
        return {"blocking_gates": "base_config_error", "blocking_reason": reason}
    if readiness == "live_micro_allowed_by_current_guardrails":
        return {
            "preview_verdict": "needs_review",
            "blocking_gates": "policy_artifact_gap",
            "blocking_reason": "preview gate needs review: city is live-micro mature, but nightly policy rows are missing",
        }
    if decision == "PROMOTION_REVIEW":
        return {
            "preview_verdict": "needs_review",
            "blocking_gates": "promotion_review_required",
            "blocking_reason": "preview gate needs review: city passed forward floor, but promotion review has not been applied to policy rows",
        }
    if remaining in {"0", "0.0"} and (
        "promotion review" in base_reason_lower
        or "promotion-review" in base_reason_lower
        or "нужен promotion review" in base_reason_lower
        or "forward-пол набран" in base_reason_lower
    ):
        return {
            "preview_verdict": "needs_review",
            "blocking_gates": "promotion_review_required",
            "blocking_reason": "preview gate needs review: forward collection floor is met, but promotion review has not been applied",
        }
    if "closeout" in stage or decision == "BLOCK_CLOSEOUT_REVIEW":
        return {
            "blocking_gates": "closeout_review_required",
            "blocking_reason": "preview gate blocked: settlement/source closeout review is still required for this city",
        }
    if remaining and remaining not in {"0", "0.0"}:
        return {
            "blocking_gates": "forward_collection_required",
            "blocking_reason": f"preview gate blocked: city needs {remaining} more forward snapshot day(s)",
        }
    if decision.startswith("HOLD_WEAK_EDGE"):
        return {
            "blocking_gates": "weak_edge_review_required",
            "blocking_reason": "preview gate blocked: forward floor is met but closed NO/avoid evidence is not yet strong enough",
        }
    if decision.startswith("HOLD_SUPPORT") or "support" in stage:
        return {
            "blocking_gates": "support_only_policy",
            "blocking_reason": "preview gate blocked: city is support-only and not a trading base",
        }
    return {
        "blocking_gates": "maturity_policy_block",
        "blocking_reason": "preview gate blocked: city has maturity coverage but is not approved for preview/live action",
    }


def observation_and_market_fresh(row: Mapping[str, Any]) -> bool:
    """City QC can lag while live obs and market topology are still usable."""
    fastest_obs_age = safe_float(row.get("fastest_obs_age_min"))
    return (
        fastest_obs_age is not None
        and fastest_obs_age < OBS_STALE_WARNING_MIN
        and row.get("actual_bucket_scanned") is not False
        and bool(str(row.get("scanned_strikes") or "").strip())
        and (row.get("topology_status") not in {"", None, "missing"})
    )


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except Exception:
        return None


def age_minutes(value: Any, *, now: datetime) -> float | None:
    dt = parse_dt(value)
    if dt is None:
        return None
    return round(max(0.0, (now - dt).total_seconds() / 60.0), 2)


def safe_float(value: Any) -> float | None:
    if value in (None, "", "n/a"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def effective_metar_age_from_state(
    qc: Mapping[str, Any],
    state: Mapping[str, Any],
    *,
    now: datetime,
) -> tuple[float | None, float | None, str]:
    """Prefer fresh observed METAR state over a stale QC age snapshot.

    The live runtime can refresh ``last_good_metar`` between source-QC cycles.
    When that happens, the QC contract may still carry a stale ``metar_age_min``
    even though the city state already has a fresh raw METAR. Keep the audit
    conservative, but do not page a false stale-observation critical.
    """

    qc_age = safe_float(qc.get("metar_age_min"))
    last_good = state.get("last_good_metar") if isinstance(state.get("last_good_metar"), Mapping) else {}
    last_good_age = safe_float(last_good.get("obs_age_min"))
    if last_good_age is None:
        last_good_age = age_minutes(
            last_good.get("obs_dt") or last_good.get("time_utc") or last_good.get("valid_time_utc"),
            now=now,
        )

    if last_good_age is not None and (qc_age is None or last_good_age + 5.0 < qc_age):
        return last_good_age, qc_age, "last_good_metar"
    return qc_age, qc_age, "source_qc"


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def join_flags(*values: Any) -> str:
    flags: list[str] = []
    for value in values:
        if isinstance(value, list):
            flags.extend(str(item) for item in value if str(item))
        elif isinstance(value, str):
            flags.extend(item for item in value.split("|") if item)
    return "|".join(sorted(dict.fromkeys(flags)))


def latest_topology_by_icao(rows: Iterable[Mapping[str, str]], local_date: str | None) -> dict[str, Mapping[str, str]]:
    out: dict[str, Mapping[str, str]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").upper()
        if not icao:
            continue
        if local_date and row.get("local_date") != local_date:
            continue
        previous = out.get(icao)
        if previous is None or int(row.get("open_child_market_count") or 0) > int(previous.get("open_child_market_count") or 0):
            out[icao] = row
    return out


def active_polymarket_icaos() -> set[str]:
    assignments = read_station_assignments().get("STATIONS")
    if not isinstance(assignments, Mapping):
        return set()
    return {
        str(icao or "").upper()
        for icao, cfg in assignments.items()
        if isinstance(cfg, Mapping) and cfg.get("polymarket_city")
    }


def row_status(issue_severity: Counter[str]) -> str:
    if issue_severity.get("critical"):
        return "critical"
    if issue_severity.get("warning"):
        return "warning"
    return "ok"


HARD_SOURCE_CONFLICT_FLAGS = {
    "source_conflict",
    "wu_metar_divergence",
    "pws_metar_divergence",
    "taf_conflict",
}

HARD_GRADE_PRESSURE_FLAGS = HARD_SOURCE_CONFLICT_FLAGS | {
    "wu_metar_divergence",
    "pws_metar_divergence",
    "consensus_mixed",
    "consensus_local_hotspot",
    "consensus_local_cool_bias",
    "stale_metar",
    "metar_age_unknown",
    "metar_temp_missing",
}

FORECAST_ABOVE_HARD_BLOCKER_FLAGS = {
    "source_conflict",
    "wu_metar_divergence",
    "pws_metar_divergence",
    "taf_conflict",
    "stale_metar",
    "metar_age_unknown",
}

SUPPORT_ONLY_NOWCAST_FLAGS = {
    "closeout_mode",
    "consensus_sparse_support",
    "forecast_above_daymax_after_peak",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "nowcast_conflict",
    "stale_metar",
}

LATE_CONTEXT_LOCAL_HOTSPOT_FLAGS = {
    "closeout_mode",
    "consensus_local_bias_detected",
    "consensus_local_hotspot",
    "consensus_sparse_support",
    "nowcast_conflict",
    "pws_metar_divergence",
}

LATE_CONTEXT_PWS_METAR_SUPPORT_FLAGS = {
    "closeout_mode",
    "consensus_mixed",
    "consensus_mixed_support",
    "nearby_all_stale",
    "nearby_partly_stale",
    "pws_duplicate",
    "pws_metar_divergence",
}

SUPPORTED_PWS_NOWCAST_ADVISORY_FLAGS = {
    "consensus_mixed",
    "consensus_mixed_support",
    "consensus_wide_consensus_spread",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "nowcast_conflict",
    "pws_duplicate",
    "pws_metar_divergence",
}

LATE_CONTEXT_WU_PRIMARY_SUPPORT_FLAGS = {
    "closeout_mode",
    "consensus_sparse_support",
    "forecast_above_daymax_after_peak",
    "metar_duplicate",
    "nearby_all_stale",
    "nowcast_conflict",
    "stale_metar",
    "taf_conflict",
    "wu_metar_divergence",
}

METAR_WU_SUPPORT_DIVERGENCE_FLAGS = {
    "closeout_mode",
    "consensus_sparse_support",
    "forecast_above_daymax_after_peak",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "stale_metar",
    "wu_metar_divergence",
}

WU_PRIMARY_TAF_SUPPORT_FLAGS = {
    "closeout_mode",
    "consensus_sparse_support",
    "forecast_above_daymax_after_peak",
    "metar_duplicate",
    "nearby_all_stale",
    "nowcast_conflict",
    "stale_metar",
    "taf_conflict",
}

WU_PRIMARY_TAF_MISSING_SUPPORT_FLAGS = {
    "consensus_sparse_support",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "nowcast_conflict",
    "stale_metar",
    "taf_missing",
    "wu_metar_soft_divergence",
}

LATE_CONTEXT_METAR_WU_SUPPORT_FLAGS = {
    "closeout_mode",
    "consensus_sparse_support",
    "forecast_above_daymax_after_peak",
    "metar_duplicate",
    "nearby_all_stale",
    "nowcast_conflict",
    "stale_metar",
    "taf_conflict",
    "wu_metar_divergence",
}

LATE_CONTEXT_WU_METAR_SUPPORT_FLAGS = {
    "closeout_mode",
    "consensus_sparse_support",
    "forecast_above_daymax_after_peak",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "nowcast_conflict",
    "stale_metar",
    "taf_conflict",
    "wu_metar_divergence",
}

SOFT_WU_METAR_SUPPORT_FLAGS = {
    "consensus_sparse_support",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "stale_metar",
    "wu_metar_divergence",
    "wu_metar_soft_divergence",
}

CLEAN_OBS_SUPPORT_DIVERGENCE_FLAGS = {
    "consensus_sparse_support",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "stale_metar",
    "wu_metar_divergence",
}

LATE_CONTEXT_CLEAN_METAR_WU_TAF_NOWCAST_FLAGS = {
    "closeout_mode",
    "consensus_sparse_support",
    "forecast_above_daymax_after_peak",
    "metar_duplicate",
    "nearby_all_stale",
    "nearby_partly_stale",
    "nowcast_conflict",
    "taf_conflict",
    "wu_metar_divergence",
}


def support_only_nowcast_conflict(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true when nowcast conflict is only a stale-support disagreement.

    These rows still carry a fresh WU/PWS fact and a visible actual bucket, but
    the slower METAR/nearby support layer is stale enough to trip the generic
    nowcast-conflict bit. That should be treated as advisory unless we also see
    an explicit source divergence or TAF disagreement.
    """

    if "nowcast_conflict" not in flag_set:
        return False
    if {"wu_metar_divergence", "pws_metar_divergence", "taf_conflict"} & flag_set:
        return False
    if "stale_metar" not in flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    if row.get("topology_status") in {"", None, "missing"}:
        return False
    fastest_source = str(row.get("fastest_obs_source") or "").lower()
    if fastest_source not in {"wu", "pws"}:
        return False
    obs_age = safe_float(row.get("fastest_obs_age_min"))
    if obs_age is None or obs_age >= OBS_STALE_WARNING_MIN:
        return False
    return flag_set <= SUPPORT_ONLY_NOWCAST_FLAGS


def late_context_local_hotspot_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true for post-peak local-hotspot divergence that should stay advisory.

    Some closeout/post-peak cities can show a fresh, scanned actual bucket while
    PWS-vs-METAR disagrees because a local hotspot lingers after the peak. That
    is useful context, but once the observed bucket and market scan are clean it
    should not be promoted into the same hard source failure bucket as a live
    transport or broad-source divergence.
    """

    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if "pws_metar_divergence" not in flag_set or "nowcast_conflict" not in flag_set:
        return False
    if {"wu_metar_divergence", "taf_conflict", "stale_metar"} & flag_set:
        return False
    if not {"consensus_local_hotspot", "consensus_local_bias_detected"} & flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    if not late_context:
        return False
    return flag_set <= LATE_CONTEXT_LOCAL_HOTSPOT_FLAGS


def late_context_pws_metar_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true for supported PWS/METAR split in late/post-peak context.

    This is the EGLC-like case: WU/METAR agree, PWS is slightly warmer, source
    split sample is still tiny, and the city is already in post-peak/noisy
    market context. That should stay out of Telegram, but it should not look
    like the LLBG-style hard source bug where PWS has no support and diverges
    strongly from METAR.
    """

    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if "pws_metar_divergence" not in flag_set:
        return False
    if {"wu_metar_divergence", "taf_conflict", "stale_metar", "nowcast_conflict"} & flag_set:
        return False
    if not {"consensus_mixed", "consensus_mixed_support", "pws_duplicate"} & flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    if not late_context:
        return False
    pws_support = safe_float(row.get("pws_support_rate"))
    pws_divergence = safe_float(row.get("pws_metar_divergence_rate"))
    pws_delta = safe_float(row.get("pws_metar_delta_c"))
    wu_delta = safe_float(row.get("wu_metar_delta_c"))
    if pws_support is None or pws_support < 0.8:
        return False
    if pws_divergence is not None and pws_divergence > 0.1:
        return False
    if pws_delta is None or abs(pws_delta) > 2.0:
        return False
    if wu_delta is not None and abs(wu_delta) > 1.0:
        return False
    return flag_set <= LATE_CONTEXT_PWS_METAR_SUPPORT_FLAGS


def supported_pws_nowcast_conflict_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true when PWS/nowcast friction is support noise, not source failure.

    EGLC-like rows can have fresh WU/METAR agreement while a warmer PWS support
    trace and stale nearby layer trip generic nowcast/source conflict. Keep that
    out of Telegram, but classify it as source advisory so the real blocker can
    remain weather-variable or surface quality.
    """

    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if not {"nowcast_conflict", "pws_metar_divergence"} <= flag_set:
        return False
    if {"wu_metar_divergence", "taf_conflict", "stale_metar"} & flag_set:
        return False
    if not {"consensus_mixed", "consensus_mixed_support", "pws_duplicate"} & flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    fastest_source = str(row.get("fastest_obs_source") or "").lower()
    if fastest_source not in {"metar", "wu"}:
        return False
    pws_support = safe_float(row.get("pws_support_rate"))
    pws_divergence = safe_float(row.get("pws_metar_divergence_rate"))
    pws_delta = safe_float(row.get("pws_metar_delta_c"))
    wu_delta = safe_float(row.get("wu_metar_delta_c"))
    trust = safe_float(row.get("observation_trust_score"))
    consistency = safe_float(row.get("source_consistency_score"))
    if pws_support is None or pws_support < 0.8:
        return False
    if pws_divergence is not None and pws_divergence > 0.1:
        return False
    if pws_delta is None or abs(pws_delta) > 3.0:
        return False
    if wu_delta is not None and abs(wu_delta) > 1.0:
        return False
    if trust is not None and trust < 0.6:
        clean_primary_observation = (
            trust >= 0.4
            and fastest_source == "wu"
            and wu_delta is not None
            and abs(wu_delta) <= 0.5
            and consistency is not None
            and consistency >= 0.5
            and pws_support >= 0.9
            and (pws_divergence is None or pws_divergence <= 0.05)
            and abs(pws_delta) <= 2.0
        )
        if not clean_primary_observation:
            return False
    if consistency is not None and consistency < 0.5:
        return False
    return flag_set <= SUPPORTED_PWS_NOWCAST_ADVISORY_FLAGS


def clean_observed_support_divergence_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true when divergence flags are stale but observed sources agree.

    OEJN-like rows can carry old support flags such as ``wu_metar_divergence``
    while the current observed evidence is clean: fresh METAR, WU agrees with
    METAR, nearby support is high, and source consistency/trust are strong.
    Those rows still should not jump into Telegram if preview/closeout gates
    block them, but they should not be represented as source repair required.
    """

    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"A", "B", "C"}:
        return False
    if "wu_metar_divergence" not in flag_set:
        return False
    if {"pws_metar_divergence", "taf_conflict", "nowcast_conflict"} & flag_set:
        return False
    if not fact_and_market_scan_clean(row, max_obs_age_min=12.0):
        return False
    wu_delta = safe_float(row.get("wu_metar_delta_c"))
    if wu_delta is None or abs(wu_delta) > 1.0:
        return False
    consistency = safe_float(row.get("source_consistency_score"))
    trust = safe_float(row.get("observation_trust_score"))
    nearby_support = safe_float(row.get("nearby_support_rate"))
    pws_divergence = safe_float(row.get("pws_metar_divergence_rate"))
    if consistency is None or consistency < 0.9:
        return False
    if trust is None or trust < 0.8:
        return False
    if nearby_support is not None and nearby_support < 0.8:
        return False
    if pws_divergence is not None and pws_divergence > 0.1:
        return False
    return flag_set <= CLEAN_OBS_SUPPORT_DIVERGENCE_FLAGS


def late_context_clean_metar_wu_taf_nowcast_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true for late TAF/nowcast friction when observed truth is clean.

    This is the ZBAA-like closeout case: TAF/nowcast/support flags still look
    noisy, but the actual bucket is scanned, WU is fresh, WU agrees with METAR,
    and observation trust is good. That should stay out of Telegram, but it is
    not the same as a live source divergence where observed truth is unreliable.
    """

    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"B", "C"}:
        return False
    if not {"nowcast_conflict", "taf_conflict", "wu_metar_divergence"} <= flag_set:
        return False
    if "forecast_above_daymax_after_peak" not in flag_set:
        return False
    if "pws_metar_divergence" in flag_set:
        return False
    primary_source = str(row.get("primary_observed_source") or "").lower()
    fastest_source = str(row.get("fastest_obs_source") or "").lower()
    if primary_source not in {"metar", "wu"} or fastest_source not in {"metar", "wu"}:
        return False
    if not fact_and_market_scan_clean(row, max_obs_age_min=12.0):
        return False
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT", "UNSTABLE"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    if not late_context:
        return False
    wu_delta = safe_float(row.get("wu_metar_delta_c"))
    consistency = safe_float(row.get("source_consistency_score"))
    trust = safe_float(row.get("observation_trust_score"))
    if wu_delta is None or abs(wu_delta) > 0.5:
        return False
    if consistency is None or consistency < 0.5:
        return False
    if trust is None:
        return False
    if trust < 0.75:
        metar_age = safe_float(row.get("metar_age_min"))
        fresh_wu_confirms_recent_metar = (
            trust >= 0.55
            and fastest_source == "wu"
            and metar_age is not None
            and metar_age <= 30.0
            and abs(wu_delta) <= 0.25
            and consistency >= 0.55
        )
        if not fresh_wu_confirms_recent_metar:
            return False
    return flag_set <= LATE_CONTEXT_CLEAN_METAR_WU_TAF_NOWCAST_FLAGS


def late_context_wu_primary_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true for WU-primary closeout rows where stale METAR support is the only drag.

    Chengdu-like rows can be physically clean on the observed WU bucket while
    the slower METAR/nearby support layer and late TAF disagreement keep the
    generic grade at D. In closeout/post-peak context that should be tracked as
    late-context evidence, not as a fresh hard source transport failure.
    """

    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if str(row.get("primary_observed_source") or "").lower() != "wu":
        return False
    if str(row.get("fastest_obs_source") or "").lower() != "wu":
        return False
    if "wu_metar_divergence" not in flag_set:
        return False
    if "forecast_above_daymax_after_peak" not in flag_set:
        return False
    if not {"nowcast_conflict", "taf_conflict"} & flag_set:
        return False
    if "stale_metar" not in flag_set:
        return False
    if "pws_metar_divergence" in flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    if not late_context:
        return False
    return flag_set <= LATE_CONTEXT_WU_PRIMARY_SUPPORT_FLAGS


def metar_wu_support_divergence_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true when METAR-vs-WU divergence is only sparse/stale support noise.

    These rows still have a fresh observed actual bucket and full scan coverage,
    but one of the observation sources lags enough to trip a generic
    ``wu_metar_divergence`` flag. Treat that as advisory unless we also see
    TAF/nowcast/PWS conflict.
    """

    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if "wu_metar_divergence" not in flag_set:
        return False
    if {"pws_metar_divergence", "taf_conflict", "nowcast_conflict"} & flag_set:
        return False
    primary_source = str(row.get("primary_observed_source") or "").lower()
    fastest_source = str(row.get("fastest_obs_source") or "").lower()
    if primary_source not in {"metar", "wu"}:
        return False
    if fastest_source not in {"metar", "wu"}:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    if source_grade == "D":
        metar_age = safe_float(row.get("metar_age_min"))
        if metar_age is None or metar_age > OBS_STALE_WARNING_MIN:
            return False
    return flag_set <= METAR_WU_SUPPORT_DIVERGENCE_FLAGS


def soft_wu_metar_divergence_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true when wu/metar divergence is explicitly marked soft support-only.

    This covers fast-heating intraday rows where the observed bucket and market
    scan are already clean, the only drag is a stale/duplicate METAR support
    layer, and the source feed explicitly labels the divergence as soft rather
    than a real live nowcast split.
    """

    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if "wu_metar_divergence" not in flag_set:
        return False
    if {"nowcast_conflict", "taf_conflict", "pws_metar_divergence"} & flag_set:
        return False
    primary_source = str(row.get("primary_observed_source") or "").lower()
    fastest_source = str(row.get("fastest_obs_source") or "").lower()
    if primary_source not in {"metar", "wu"}:
        return False
    if fastest_source not in {"metar", "wu"}:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    if "stale_metar" not in flag_set:
        return False
    metar_age = safe_float(row.get("metar_age_min"))
    if metar_age is None or metar_age <= OBS_STALE_WARNING_MIN:
        return False
    if "wu_metar_soft_divergence" in flag_set:
        return flag_set <= SOFT_WU_METAR_SUPPORT_FLAGS
    return (
        source_grade == "D"
        and primary_source == "metar"
        and fastest_source == "wu"
        and flag_set <= METAR_WU_SUPPORT_DIVERGENCE_FLAGS
    )


def stale_metar_wu_support_divergence_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true when stale METAR support lags a fresh WU fact.

    LEMD-like rows can show a visible actual bucket and fresh WU observation
    while the METAR support layer is old enough to create a WU/METAR split.
    That is source caution, not a fresh hard transport/source failure. Keep it
    out of Telegram, but do not require a source repair before normal late
    context handling.
    """

    if str(row.get("source_grade") or "").upper() != "D":
        return False
    if "wu_metar_divergence" not in flag_set:
        return False
    if {"nowcast_conflict", "taf_conflict", "pws_metar_divergence"} & flag_set:
        return False
    if str(row.get("primary_observed_source") or "").lower() != "metar":
        return False
    if str(row.get("fastest_obs_source") or "").lower() != "wu":
        return False
    if not fact_and_market_scan_clean(row):
        return False
    metar_age = safe_float(row.get("metar_age_min"))
    if metar_age is None or metar_age <= OBS_STALE_WARNING_MIN:
        return False
    wu_delta = safe_float(row.get("wu_metar_delta_c"))
    if wu_delta is None or abs(wu_delta) > 2.0:
        return False
    consistency = safe_float(row.get("source_consistency_score"))
    if consistency is not None and consistency < 0.65:
        return False
    nearby_support = safe_float(row.get("nearby_support_rate"))
    if nearby_support is not None and nearby_support < 0.75:
        return False
    return flag_set <= METAR_WU_SUPPORT_DIVERGENCE_FLAGS - {"stale_metar"}


def wu_primary_taf_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true when WU-primary fact is clean and TAF conflict is support-only.

    Mexico-City-like rows can have a fresh WU fact plus scanned actual bucket
    while slower METAR support and TAF disagreement keep the generic runtime
    source grade at D. That should stay advisory unless we also see a direct
    source divergence such as WU-vs-METAR or PWS conflict.
    """

    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if str(row.get("primary_observed_source") or "").lower() != "wu":
        return False
    if str(row.get("fastest_obs_source") or "").lower() != "wu":
        return False
    if "taf_conflict" not in flag_set:
        return False
    if "stale_metar" not in flag_set:
        return False
    if {"wu_metar_divergence", "pws_metar_divergence"} & flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    return flag_set <= WU_PRIMARY_TAF_SUPPORT_FLAGS


def wu_primary_taf_missing_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true when missing TAF is only support friction for a fresh WU fact.

    Some market stations settle from a WU station while METAR/TAF context is
    supporting evidence. If the WU observation is fresh, the actual bucket is
    visible, and market scan coverage is present, missing TAF context should
    stay advisory until it combines with a real source divergence.
    """

    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if str(row.get("primary_observed_source") or "").lower() != "wu":
        return False
    if str(row.get("fastest_obs_source") or "").lower() != "wu":
        return False
    if "taf_missing" not in flag_set or "nowcast_conflict" not in flag_set:
        return False
    if "stale_metar" not in flag_set:
        return False
    if {"taf_conflict", "wu_metar_divergence", "pws_metar_divergence"} & flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    return flag_set <= WU_PRIMARY_TAF_MISSING_SUPPORT_FLAGS


def late_context_metar_wu_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true for metar-primary late rows where WU is fresher but only support is stale.

    These rows are already in late/closeout context, the actual bucket is
    visible, and the disagreement comes from stale METAR support versus a
    fresher WU trace. That should remain a late-context advisory, not a fresh
    hard runtime source failure.
    """

    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"C", "D"}:
        return False
    if str(row.get("primary_observed_source") or "").lower() != "metar":
        return False
    if str(row.get("fastest_obs_source") or "").lower() != "wu":
        return False
    if "stale_metar" not in flag_set:
        return False
    if not ({"nowcast_conflict", "taf_conflict", "wu_metar_divergence"} & flag_set):
        return False
    if "pws_metar_divergence" in flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    if not late_context:
        return False
    return flag_set <= LATE_CONTEXT_METAR_WU_SUPPORT_FLAGS


def late_context_wu_metar_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true for wu-primary late rows where fresher METAR is only support friction."""

    source_grade = str(row.get("source_grade") or "").upper()
    if source_grade not in {"B", "C", "D"}:
        return False
    if str(row.get("primary_observed_source") or "").lower() != "wu":
        return False
    if str(row.get("fastest_obs_source") or "").lower() != "metar":
        return False
    if "wu_metar_divergence" not in flag_set:
        return False
    if not ({"nowcast_conflict", "taf_conflict"} & flag_set):
        return False
    if "pws_metar_divergence" in flag_set:
        return False
    if not fact_and_market_scan_clean(row):
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    if not late_context:
        return False
    return flag_set <= LATE_CONTEXT_WU_METAR_SUPPORT_FLAGS


def grade_d_obs_support_advisory(row: Mapping[str, Any], flag_set: set[str]) -> bool:
    """Return true when grade D is caused by stale support, not stale fact.

    Some hourly-METAR cities carry ``stale_metar`` while a fresher WU/PWS fact,
    the actual bucket, and market scan coverage are already present. For the
    weather brain this is a source-quality note, not a reason to pretend the
    observed bucket is invisible. Hard divergence/nowcast/TAF conflicts still
    stay blocking.
    """

    if str(row.get("source_grade") or "").upper() != "D":
        return False
    if late_context_wu_primary_support_advisory(row, flag_set):
        return True
    if late_context_metar_wu_support_advisory(row, flag_set):
        return True
    if late_context_wu_metar_support_advisory(row, flag_set):
        return True
    if soft_wu_metar_divergence_advisory(row, flag_set):
        return True
    if stale_metar_wu_support_divergence_advisory(row, flag_set):
        return True
    if metar_wu_support_divergence_advisory(row, flag_set):
        return True
    if late_context_clean_metar_wu_taf_nowcast_advisory(row, flag_set):
        return True
    if wu_primary_taf_support_advisory(row, flag_set):
        return True
    if wu_primary_taf_missing_support_advisory(row, flag_set):
        return True
    if late_context_local_hotspot_advisory(row, flag_set):
        return True
    if late_context_pws_metar_support_advisory(row, flag_set):
        return True
    if supported_pws_nowcast_conflict_advisory(row, flag_set):
        return True
    if clean_observed_support_divergence_advisory(row, flag_set):
        return True
    if support_only_nowcast_conflict(row, flag_set):
        return True
    if "stale_metar" not in flag_set:
        return False
    if HARD_SOURCE_CONFLICT_FLAGS & flag_set or "nowcast_conflict" in flag_set:
        return False
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    fastest_source = str(row.get("fastest_obs_source") or "").lower()
    if fastest_source not in {"wu", "pws"}:
        return False
    obs_age = safe_float(row.get("fastest_obs_age_min"))
    return obs_age is not None and obs_age < OBS_STALE_WARNING_MIN


def classify_source_conflict(row: Mapping[str, Any], flag_set: set[str]) -> str:
    """Split real source conflicts from conservative nowcast-only advisories.

    A fresh observed actual bucket with scan/topology coverage can still carry
    nowcast conflict when the forecast/model side is stale. That should stay
    visible, but it should not be treated as the same source failure as hard
    source divergence.
    """

    source_grade = str(row.get("source_grade") or "").upper()
    grade_d_obs_advisory = grade_d_obs_support_advisory(row, flag_set)
    hard_source_flags = HARD_SOURCE_CONFLICT_FLAGS & flag_set
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    taf_post_peak_clean = (
        hard_source_flags == {"taf_conflict"}
        and "forecast_above_daymax_after_peak" in flag_set
        and source_grade in {"A", "B", "C"}
        and fact_and_market_scan_clean(row)
        and late_context
    )
    if (
        hard_source_flags == {"taf_conflict"}
        and (
            ("forecast_above_daymax_after_peak" not in flag_set and source_grade in {"A", "B", "C"} and fact_and_market_scan_clean(row))
            or taf_post_peak_clean
        )
    ):
        return "taf_advisory"
    if late_context_wu_primary_support_advisory(row, flag_set):
        return "late_advisory"
    if late_context_metar_wu_support_advisory(row, flag_set):
        return "late_advisory"
    if late_context_wu_metar_support_advisory(row, flag_set):
        return "late_advisory"
    if soft_wu_metar_divergence_advisory(row, flag_set):
        return "late_advisory" if late_context else "advisory"
    if stale_metar_wu_support_divergence_advisory(row, flag_set):
        return "late_advisory" if late_context else "advisory"
    if metar_wu_support_divergence_advisory(row, flag_set):
        return "late_advisory" if late_context else "advisory"
    if late_context_clean_metar_wu_taf_nowcast_advisory(row, flag_set):
        return "late_advisory"
    if wu_primary_taf_support_advisory(row, flag_set):
        return "taf_advisory"
    if wu_primary_taf_missing_support_advisory(row, flag_set):
        return "advisory"
    if late_context_local_hotspot_advisory(row, flag_set):
        return "late_advisory"
    if late_context_pws_metar_support_advisory(row, flag_set):
        return "late_advisory"
    if supported_pws_nowcast_conflict_advisory(row, flag_set):
        return "advisory"
    if clean_observed_support_divergence_advisory(row, flag_set):
        return "late_advisory" if late_context else "advisory"
    if actual_bucket_pending_intraday(row):
        if "taf_conflict" in flag_set and source_grade in {"A", "B", "C"}:
            return "taf_advisory"
        if "nowcast_conflict" in flag_set and source_grade in {"A", "B", "C"} and not hard_source_flags:
            return "advisory"
    if late_context and (source_grade in {"A", "B", "C"} or grade_d_obs_advisory) and fact_and_market_scan_clean(row):
        conflict_bits = {"nowcast_conflict", "taf_conflict", "wu_metar_divergence", "pws_metar_divergence"} & flag_set
        if conflict_bits and "taf_conflict" not in conflict_bits:
            return "late_advisory"
    if support_only_nowcast_conflict(row, flag_set):
        return "advisory"
    if hard_source_flags:
        return "hard"
    if (
        "forecast_above_daymax_after_peak" in flag_set
        and classify_forecast_above_daymax(row, flag_set) != "post_peak_edge"
    ):
        return "hard"
    if "nowcast_conflict" not in flag_set:
        return ""
    if source_grade not in {"A", "B"}:
        if not (
            source_grade == "C"
            and fact_and_market_scan_clean(row)
            and not (HARD_GRADE_PRESSURE_FLAGS & flag_set)
        ):
            return "hard"
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return "hard"
    if not str(row.get("scanned_strikes") or "").strip():
        return "hard"
    obs_age = row.get("fastest_obs_age_min")
    if obs_age is None:
        return "hard"
    try:
        if float(obs_age) > 20.0:
            return "hard"
    except (TypeError, ValueError):
        return "hard"
    return "advisory"


def fact_and_market_scan_clean(row: Mapping[str, Any], *, max_obs_age_min: float = 20.0) -> bool:
    if row.get("actual_bucket") in (None, "") or row.get("actual_bucket_scanned") is False:
        return False
    if not str(row.get("scanned_strikes") or "").strip():
        return False
    obs_age = row.get("fastest_obs_age_min")
    if obs_age is None:
        return False
    try:
        return float(obs_age) <= max_obs_age_min
    except (TypeError, ValueError):
        return False


def actual_bucket_pending_intraday(row: Mapping[str, Any], *, max_obs_age_min: float = 20.0) -> bool:
    """Return true when the actual bucket is not due yet for a fresh intraday city.

    Early in a local day, US city cards can have fresh METAR/market coverage but
    no accumulated day max yet. That is still a no-trade state, but it should not
    page as a source critical until the city is actually in a closeout/post-peak
    state or observations are missing/stale.
    """

    if row.get("actual_bucket") not in (None, ""):
        return False
    if str(row.get("scanned_strikes") or "").strip() == "":
        return False
    try:
        if int(row.get("open_child_market_count") or 0) <= 0:
            return False
    except (TypeError, ValueError):
        return False
    obs_age = row.get("fastest_obs_age_min")
    if obs_age is None:
        return False
    try:
        if float(obs_age) > max_obs_age_min:
            return False
    except (TypeError, ValueError):
        return False
    phase = str(row.get("temperature_phase") or "").lower()
    day_state = str(row.get("day_state") or "").lower()
    movement = str(row.get("thermal_movement") or "").lower()
    if row.get("day_max_c") is not None:
        day_max_time_local = str(row.get("day_max_time_local") or "")
        rollover_carry = (
            day_max_time_local.startswith(("00:", "01:"))
            and phase in {"morning_build", "pre_sunrise"}
            and day_state in {"pre_sunrise", "preheat"}
            and movement in {"", "normal", "insufficient_trace"}
        )
        if not rollover_carry:
            return False
    if phase in {"past_peak", "closing_day"} or day_state in {"stalled", "peak_locked", "closeout"}:
        return False
    if movement == "post_peak_or_stalling":
        return False
    return True


def classify_forecast_above_daymax(row: Mapping[str, Any], flag_set: set[str]) -> str:
    """Classify forecast-above-daymax after peak as edge candidate or hard risk."""

    if "forecast_above_daymax_after_peak" not in flag_set:
        return ""
    if "closeout_mode" not in flag_set:
        return "hard"
    if late_context_wu_primary_support_advisory(row, flag_set):
        return "post_peak_edge"
    if late_context_metar_wu_support_advisory(row, flag_set) and "forecast_above_daymax_after_peak" in flag_set:
        return "post_peak_edge"
    if metar_wu_support_divergence_advisory(row, flag_set) and "forecast_above_daymax_after_peak" in flag_set:
        return "post_peak_edge"
    if late_context_clean_metar_wu_taf_nowcast_advisory(row, flag_set):
        return "post_peak_edge"
    if wu_primary_taf_support_advisory(row, flag_set) and "forecast_above_daymax_after_peak" in flag_set:
        return "post_peak_edge"
    if wu_primary_taf_missing_support_advisory(row, flag_set) and "forecast_above_daymax_after_peak" in flag_set:
        return "post_peak_edge"
    grade_d_obs_advisory = grade_d_obs_support_advisory(row, flag_set)
    late_context = (
        "closeout_mode" in flag_set
        or str(row.get("temperature_phase") or "").lower() in {"past_peak", "closing_day"}
        or str(row.get("day_state") or "").upper() in {"STALLING", "PEAK_LOCKED", "CLOSEOUT"}
        or str(row.get("thermal_movement") or "").lower() == "post_peak_or_stalling"
    )
    hard_flags = FORECAST_ABOVE_HARD_BLOCKER_FLAGS & flag_set
    if (
        "taf_conflict" in hard_flags
        and hard_flags <= {"taf_conflict", "stale_metar"}
        and str(row.get("source_grade") or "").upper() in {"A", "B", "C"}
        and fact_and_market_scan_clean(row)
        and late_context
    ):
        return "post_peak_edge"
    if hard_flags and not (grade_d_obs_advisory and hard_flags <= {"stale_metar"}):
        return "hard"
    if (
        str(row.get("source_grade") or "").upper() not in {"A", "B", "C"}
        and not grade_d_obs_advisory
    ):
        return "hard"
    if not fact_and_market_scan_clean(row):
        return "hard"
    return "post_peak_edge"


def classify_grade_pressure(row: Mapping[str, Any], flag_set: set[str]) -> str:
    """Return advisory when C grade comes from stale model/closeout pressure.

    Grade C is still important, but if the current observed bucket and market
    scan are clean, and there is no hard source divergence, it should be tracked
    as source-grade pressure instead of a source failure.
    """

    if str(row.get("source_grade") or "").upper() != "C":
        return ""
    if late_context_wu_primary_support_advisory(row, flag_set):
        return "advisory"
    if late_context_metar_wu_support_advisory(row, flag_set):
        return "advisory"
    if late_context_wu_metar_support_advisory(row, flag_set):
        return "advisory"
    if soft_wu_metar_divergence_advisory(row, flag_set):
        return "advisory"
    if stale_metar_wu_support_divergence_advisory(row, flag_set):
        return "advisory"
    if metar_wu_support_divergence_advisory(row, flag_set):
        return "advisory"
    if late_context_clean_metar_wu_taf_nowcast_advisory(row, flag_set):
        return "advisory"
    if wu_primary_taf_support_advisory(row, flag_set):
        return "advisory"
    if wu_primary_taf_missing_support_advisory(row, flag_set):
        return "advisory"
    if supported_pws_nowcast_conflict_advisory(row, flag_set):
        return "advisory"
    if not fact_and_market_scan_clean(row):
        return "hard"
    if "forecast_above_daymax_after_peak" in flag_set and classify_forecast_above_daymax(row, flag_set) != "post_peak_edge":
        return "hard"
    if (HARD_GRADE_PRESSURE_FLAGS & flag_set) == {"taf_conflict"}:
        return "advisory"
    if (HARD_GRADE_PRESSURE_FLAGS - {"forecast_above_daymax_after_peak"}) & flag_set:
        return "hard"
    return "advisory"


def classify_row(row: dict[str, Any]) -> tuple[str, list[str]]:
    issues: list[tuple[str, str]] = []

    if not row.get("canonical_present"):
        issues.append(("critical", "missing_canonical_day_state"))
    if row.get("legacy_state_conflict"):
        issues.append(("warning", "legacy_root_day_state_is_stale_or_divergent"))
    if (row.get("runtime_age_min") or 0) >= RUNTIME_STALE_WARNING_MIN:
        issues.append(("critical", "runtime_snapshot_stale"))
    if row.get("city_qc_age_min") is None:
        issues.append(("critical", "missing_city_qc_cycle"))
    elif row["city_qc_age_min"] >= CITY_QC_STALE_CRITICAL_MIN:
        issues.append(("critical", "city_qc_stale_over_90m"))
    elif row["city_qc_age_min"] >= CITY_QC_STALE_WARNING_MIN:
        if observation_and_market_fresh(row):
            issues.append(("warning", "city_qc_stale_advisory_obs_fresh"))
        else:
            issues.append(("warning", "city_qc_stale_over_45m"))

    if row.get("fastest_obs_age_min") is None:
        issues.append(("warning", "missing_obs_age"))
    elif row["fastest_obs_age_min"] >= OBS_STALE_CRITICAL_MIN:
        issues.append(("critical", "obs_signal_stale_over_45m"))
    elif row["fastest_obs_age_min"] >= OBS_STALE_WARNING_MIN:
        issues.append(("warning", "obs_signal_stale_over_25m"))
    if row.get("metar_age_source") == "last_good_metar":
        issues.append(("warning", "qc_metar_age_stale_vs_last_good_metar"))

    quote_scan_coverage_present = bool(str(row.get("scanned_strikes") or "").strip())
    actual_bucket_scanned = row.get("actual_bucket_scanned") is not False
    flag_set = {item for item in str(row.get("source_flags") or "").split("|") if item}
    if row.get("source_grade") in {"D", "F"}:
        # A weak source grade with fresh runtime and complete quote coverage is
        # a live-trading block, not necessarily a broken system. Keep it visible
        # without drowning out true transport/linkage failures such as stale
        # observations or an unscanned actual bucket.
        if row.get("source_grade") == "D" and actual_bucket_pending_intraday(row):
            issues.append(("warning", "weak_source_grade_D_intraday_pending"))
        elif grade_d_obs_support_advisory(row, flag_set):
            issues.append(("warning", "weak_source_grade_D_obs_support_advisory"))
        elif (
            row.get("source_grade") == "D"
            and quote_scan_coverage_present
            and actual_bucket_scanned
            and (row.get("fastest_obs_age_min") is None or row["fastest_obs_age_min"] < OBS_STALE_CRITICAL_MIN)
        ):
            issues.append(("warning", "weak_source_grade_D_live_block"))
        else:
            issues.append(("critical", f"weak_source_grade_{row.get('source_grade')}"))
    elif row.get("source_grade") == "C":
        if classify_grade_pressure(row, flag_set) == "advisory":
            issues.append(("warning", "medium_source_grade_C_advisory"))
        else:
            issues.append(("warning", "medium_source_grade_C"))

    source_conflict_class = classify_source_conflict(row, flag_set)
    if source_conflict_class == "hard":
        issues.append(("warning", "source_conflict"))
    elif source_conflict_class == "taf_advisory":
        issues.append(("warning", "taf_conflict_advisory"))
    elif source_conflict_class == "late_advisory":
        issues.append(("warning", "late_context_conflict_advisory"))
    elif source_conflict_class == "advisory":
        issues.append(("warning", "nowcast_conflict_advisory"))
    if classify_forecast_above_daymax(row, flag_set) == "post_peak_edge":
        issues.append(("warning", "forecast_above_daymax_post_peak_edge"))
    if "closeout_mode" in flag_set:
        issues.append(("warning", "closeout_mode_active"))

    if row.get("topology_status") in {"", None, "missing"} and not quote_scan_coverage_present:
        issues.append(("critical", "missing_market_topology"))
    if int(row.get("open_child_market_count") or 0) == 0 and not quote_scan_coverage_present:
        issues.append(("warning", "no_open_child_markets"))

    if row.get("actual_bucket") in (None, "") and row.get("thermal_opportunity") == "no_actual_bucket":
        if actual_bucket_pending_intraday(row):
            issues.append(("warning", "actual_bucket_pending_intraday"))
        else:
            issues.append(("critical", "actual_bucket_missing"))
    elif row.get("actual_bucket_scanned") is False:
        issues.append(("critical", "actual_bucket_not_scanned"))

    if row.get("preview_verdict") == "needs_review":
        issues.append(("warning", "preview_needs_review"))
    elif row.get("preview_verdict") == "block_preview":
        issues.append(("warning", "preview_blocked"))

    severity = Counter(level for level, _ in issues)
    return row_status(severity), [name for _, name in issues]


def build_payload(
    now: datetime | None = None,
    *,
    source_registry_json: Path = SOURCE_REGISTRY_JSON,
    source_policy_json: Path = SOURCE_CONFLICT_POLICY_JSON,
    settlement_adapter_json: Path = SETTLEMENT_ADAPTER_REGISTRY_JSON,
) -> dict[str, Any]:
    now = now or utc_now()
    canonical = read_json(CANONICAL_DAY_STATE, {})
    legacy = read_json(LEGACY_DAY_STATE, {})
    runtime = read_json(RUNTIME_STATE, {})
    thermal_rows = {str(row.get("icao") or "").upper(): row for row in read_csv(SOURCE_THERMAL_CSV)}
    preview_rows = {str(row.get("icao") or "").upper(): row for row in read_csv(PREVIEW_CSV)}
    maturity_rows = {str(row.get("icao") or "").upper(): row for row in read_csv(MATURITY_CSV)}
    local_date = None
    for station in canonical.values():
        if isinstance(station, Mapping) and station.get("date"):
            local_date = str(station.get("date"))
            break
    topology_rows = latest_topology_by_icao(read_csv(TOPOLOGY_CSV), local_date)

    runtime_generated_at = runtime.get("generated_at")
    runtime_age = age_minutes(runtime_generated_at, now=now)
    runtime_cycle = runtime.get("cycle") if isinstance(runtime.get("cycle"), Mapping) else {}

    rows: list[dict[str, Any]] = []
    active_icaos = active_polymarket_icaos()
    all_icaos = sorted(
        {
            *[str(key).upper() for key in canonical.keys()],
            *[str(key).upper() for key in thermal_rows.keys()],
            *[str(key).upper() for key in topology_rows.keys()],
            *[str(key).upper() for key in preview_rows.keys()],
        }
    )
    if active_icaos:
        all_icaos = [icao for icao in all_icaos if icao in active_icaos]

    for icao in all_icaos:
        state = canonical.get(icao) if isinstance(canonical, Mapping) else {}
        state = state if isinstance(state, Mapping) else {}
        legacy_state = legacy.get(icao) if isinstance(legacy, Mapping) else {}
        legacy_state = legacy_state if isinstance(legacy_state, Mapping) else {}
        qc = state.get("last_source_qc_info") if isinstance(state.get("last_source_qc_info"), Mapping) else {}
        day_info = state.get("last_day_state_info") if isinstance(state.get("last_day_state_info"), Mapping) else {}
        thermal = thermal_rows.get(icao, {})
        topology = topology_rows.get(icao, {})
        preview = dict(preview_rows.get(icao, {}))
        preview_text = " ".join(
            [
                str(preview.get("blocking_gates") or ""),
                str(preview.get("blocking_reason") or ""),
            ]
        ).lower()
        if (
            "policy_missing" in preview_text
            or "nightly policy rows are missing" in preview_text
            or "base_config_error" in preview_text
            or "base/config/data contract" in preview_text
            or "forward_collection_required" in preview_text
            or "forward snapshot" in preview_text
        ):
            maturity_preview = preview_fallback_from_maturity(maturity_rows.get(icao, {}))
            if maturity_preview:
                preview.update(maturity_preview)
        scanned_strikes_text = str(thermal.get("scanned_strikes") or "")
        quote_scan_count = len([item for item in scanned_strikes_text.split("|") if item])
        topology_status_raw = str(topology.get("topology_status") or "missing")
        open_child_market_count_raw = int(topology.get("open_child_market_count") or 0)
        if quote_scan_count and topology_status_raw in {"missing", "vanished_or_404", "fetch_failed"}:
            topology_status = "quote_rows_present"
            open_child_market_count = quote_scan_count
        else:
            topology_status = topology_status_raw
            open_child_market_count = open_child_market_count_raw

        metar_age, qc_metar_age, metar_age_source = effective_metar_age_from_state(qc, state, now=now)
        wu_age = safe_float(qc.get("wu_age_min")) if qc.get("wu_present") else None
        pws_age = safe_float(qc.get("pws_age_min")) if qc.get("pws_present") else None
        reliability = state.get("last_source_reliability_info") if isinstance(
            state.get("last_source_reliability_info"), Mapping
        ) else {}
        obs_candidates = [value for value in (metar_age, wu_age, pws_age) if value is not None]
        fastest_obs_age = min(obs_candidates) if obs_candidates else None
        fastest_obs_source = ""
        if fastest_obs_age is not None:
            if wu_age == fastest_obs_age:
                fastest_obs_source = "wu"
            elif pws_age == fastest_obs_age:
                fastest_obs_source = "pws"
            else:
                fastest_obs_source = "metar"

        legacy_conflict = False
        if legacy_state:
            legacy_conflict = (
                str(legacy_state.get("date") or "") != str(state.get("date") or "")
                or safe_float(legacy_state.get("day_max")) != safe_float(state.get("day_max"))
            )

        registry = source_registry_entry(icao, source_registry_json)
        settlement = settlement_registry_entry(icao, settlement_adapter_json)

        row: dict[str, Any] = {
            "icao": icao,
            "city": thermal.get("city") or preview.get("city") or topology.get("city") or icao,
            "canonical_present": bool(state),
            "canonical_date": state.get("date"),
            "legacy_date": legacy_state.get("date"),
            "legacy_state_conflict": legacy_conflict,
            "runtime_generated_at": runtime_generated_at,
            "runtime_age_min": runtime_age,
            "runtime_cycle_status": runtime_cycle.get("cycle_status"),
            "runtime_updated_this_cycle": icao in set(runtime_cycle.get("updated_cities") or []),
            "city_qc_cycle_utc": qc.get("cycle_utc"),
            "city_qc_age_min": age_minutes(qc.get("cycle_utc"), now=now),
            "source_grade": qc.get("source_quality_grade") or thermal.get("source_grade"),
            "source_flags": join_flags(qc.get("source_conflict_flags"), qc.get("stale_flags"), thermal.get("source_flags")),
            "metar_age_min": metar_age,
            "qc_metar_age_min": qc_metar_age,
            "metar_age_source": metar_age_source,
            "wu_age_min": wu_age,
            "pws_age_min": pws_age,
            "metar_observation_key": qc.get("metar_observation_key"),
            "wu_observation_key": qc.get("wu_observation_key"),
            "pws_observation_key": qc.get("pws_observation_key"),
            "wu_metar_delta_c": safe_float(qc.get("wu_metar_delta")),
            "pws_metar_delta_c": safe_float(qc.get("pws_metar_delta")),
            "source_consistency_score": safe_float(qc.get("source_consistency_score")),
            "observation_trust_score": safe_float(qc.get("observation_trust_score")),
            "pws_support_rate": safe_float(reliability.get("pws_support_rate")),
            "pws_metar_divergence_rate": safe_float(reliability.get("pws_metar_divergence_rate")),
            "nearby_support_rate": safe_float(reliability.get("nearby_support_rate")),
            "source_reliability_score": safe_float(reliability.get("reliability_score")),
            "source_reliability_sample_size": reliability.get("sample_size"),
            "fastest_obs_source": fastest_obs_source,
            "fastest_obs_age_min": fastest_obs_age,
            "day_max_c": safe_float(state.get("day_max")) if state else safe_float(thermal.get("day_max_c")),
            "day_max_time_local": state.get("day_max_time_local") or thermal.get("peak_local"),
            "day_state": day_info.get("state") or thermal.get("day_state"),
            "temperature_phase": day_info.get("temperature_phase") or thermal.get("temperature_phase"),
            "trading_bias": day_info.get("trading_bias") or thermal.get("trading_bias"),
            "thermal_movement": thermal.get("movement_status"),
            "warm60_c_h": safe_float(thermal.get("warm60_c_h")),
            "stall_h": safe_float(thermal.get("stall_h")),
            "actual_bucket": thermal.get("actual_bucket"),
            "scanned_strikes": scanned_strikes_text,
            "actual_bucket_scanned": str(thermal.get("actual_bucket_scanned") or "").lower() == "true"
            if thermal
            else None,
            "thermal_opportunity": thermal.get("opportunity_class"),
            "thermal_issues": thermal.get("issues"),
            "thermal_next_action": thermal.get("next_action"),
            "topology_status": topology_status,
            "open_child_market_count": open_child_market_count,
            "event_closed": topology.get("event_closed"),
            "unit": topology.get("unit"),
            "preview_verdict": preview.get("preview_verdict"),
            "preview_action_candidate": preview.get("action_candidate"),
            "preview_blocking_gates": preview.get("blocking_gates"),
            "preview_blocking_reason": preview.get("blocking_reason"),
            "source_role": registry.get("source_role"),
            "primary_observed_source": registry.get("primary_observed_source"),
            "backup_observed_sources": registry.get("backup_observed_sources") or [],
            "settlement_reference_source": registry.get("settlement_reference_source"),
            "settlement_station_hint": registry.get("settlement_station_hint"),
            "bucket_rounding_mode": registry.get("bucket_rounding_mode"),
            "expected_peak_window_local": registry.get("expected_peak_window_local"),
            "known_failure_modes": registry.get("known_failure_modes") or [],
            "brain_truth_domain": registry.get("brain_truth_domain"),
            "settlement_detached": bool(registry.get("settlement_detached", True)),
            "settlement_rounding_rule": settlement.get("rounding_rule"),
            "settlement_day_window": settlement.get("official_day_window"),
            "settlement_note": settlement.get("settlement_note"),
        }
        status, issues = classify_row(row)
        conflict_class = normalized_conflict_class(issues)
        gate_grade = effective_brain_grade(
            raw_source_grade=row.get("source_grade"),
            issues=issues,
            policy_json=source_policy_json,
        )
        gate, confidence_cap, gate_reason = brain_gate_recommendation(
            effective_grade=gate_grade,
            conflict_class=conflict_class,
            issues=issues,
            policy_json=source_policy_json,
        )
        row["status"] = status
        row["issues"] = "|".join(issues)
        row["source_conflict_class"] = conflict_class
        row["effective_brain_grade"] = gate_grade
        row["brain_gate_recommendation"] = gate
        row["brain_gate_confidence_cap"] = confidence_cap
        row["brain_gate_reason"] = gate_reason
        if "actual_bucket_pending_intraday" in issues:
            row["next_action"] = "wait for first usable intraday day_max/actual bucket; keep no-trade"
        elif "actual_bucket_missing" in issues:
            row["next_action"] = "restore actual bucket/temperature trace before any trade decision"
        elif "actual_bucket_not_scanned" in issues:
            row["next_action"] = "scan actual bucket plus nearest upper/lower before any trade decision"
        elif "runtime_snapshot_stale" in issues:
            row["next_action"] = "restart or repair main runtime loop; keep live disabled"
        elif "weak_source_grade_D" in issues or "weak_source_grade_F" in issues:
            row["next_action"] = "block live; resolve source quality/conflict first"
        elif "source_conflict" in issues:
            row["next_action"] = "keep live blocked until source/nowcast conflict clears"
        elif "forecast_above_daymax_post_peak_edge" in issues:
            row["next_action"] = "treat forecast-above-daymax as post-peak edge candidate; require corridor price/source gates"
        elif "closeout_mode_active" in issues and len(issues) == 1:
            row["next_action"] = "closeout mode only; keep collecting settlement/exit evidence"
        elif issues:
            row["next_action"] = "review source and scan coverage before promotion"
        else:
            row["next_action"] = "ok"
        rows.append(row)

    status_counts = Counter(row["status"] for row in rows)
    gate_counts = Counter(str(row.get("brain_gate_recommendation") or "") for row in rows)
    conflict_counts = Counter(str(row.get("source_conflict_class") or "") for row in rows)
    issue_counts: Counter[str] = Counter()
    for row in rows:
        for issue in str(row.get("issues") or "").split("|"):
            if issue:
                issue_counts[issue] += 1

    return {
        "generated_at_utc": now.isoformat(),
        "mode": "source_response_integrity_audit_read_only",
        "source_paths": {
            "canonical_day_state": str(CANONICAL_DAY_STATE),
            "legacy_day_state": str(LEGACY_DAY_STATE),
            "runtime_state": str(RUNTIME_STATE),
            "source_thermal": str(SOURCE_THERMAL_CSV),
            "topology": str(TOPOLOGY_CSV),
            "preview": str(PREVIEW_CSV),
            "maturity": str(MATURITY_CSV),
            "source_registry_json": str(source_registry_json),
            "source_policy_json": str(source_policy_json),
            "settlement_adapter_json": str(settlement_adapter_json),
        },
        "summary": {
            "cities": len(rows),
            "active_polymarket_cities": len(active_icaos),
            "status_counts": dict(status_counts),
            "issue_counts": dict(issue_counts),
            "runtime_age_min": runtime_age,
            "runtime_cycle_status": runtime_cycle.get("cycle_status"),
            "legacy_state_conflicts": sum(1 for row in rows if row.get("legacy_state_conflict")),
            "actual_bucket_not_scanned": issue_counts.get("actual_bucket_not_scanned", 0),
            "weak_source_rows": issue_counts.get("weak_source_grade_D", 0) + issue_counts.get("weak_source_grade_F", 0),
            "brain_gate_counts": dict(gate_counts),
            "source_conflict_class_counts": dict(conflict_counts),
        },
        "rows": rows,
        "brain_truth_principle": "temperature_equals_heating_equals_time_of_day",
    }


def write_csv(path: Path, rows: list[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "status",
        "icao",
        "city",
        "canonical_date",
        "source_grade",
        "fastest_obs_source",
        "fastest_obs_age_min",
        "metar_age_min",
        "qc_metar_age_min",
        "metar_age_source",
        "wu_age_min",
        "pws_age_min",
        "wu_metar_delta_c",
        "pws_metar_delta_c",
        "source_consistency_score",
        "observation_trust_score",
        "pws_support_rate",
        "pws_metar_divergence_rate",
        "nearby_support_rate",
        "source_reliability_score",
        "source_reliability_sample_size",
        "city_qc_age_min",
        "day_max_c",
        "day_state",
        "temperature_phase",
        "thermal_movement",
        "actual_bucket",
        "scanned_strikes",
        "actual_bucket_scanned",
        "topology_status",
        "open_child_market_count",
        "preview_verdict",
        "preview_blocking_gates",
        "source_role",
        "primary_observed_source",
        "settlement_reference_source",
        "source_conflict_class",
        "effective_brain_grade",
        "brain_gate_recommendation",
        "brain_gate_confidence_cap",
        "brain_gate_reason",
        "issues",
        "next_action",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: row.get(key, "") for key in fieldnames})


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    rows = payload.get("rows") or []
    lines = [
        "# Source Response Integrity Audit",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only audit: source quality, signal age, temperature movement, market topology, and scan coverage.",
        "",
        "## Summary",
        "",
        f"- Cities: **{summary.get('cities')}**",
        f"- Status counts: `{summary.get('status_counts')}`",
        f"- Runtime age: **{summary.get('runtime_age_min')} min** (`{summary.get('runtime_cycle_status')}`)",
        f"- Legacy root day_state conflicts: **{summary.get('legacy_state_conflicts')}**",
        f"- Actual bucket not scanned: **{summary.get('actual_bucket_not_scanned')}**",
        f"- Brain gates: `{summary.get('brain_gate_counts')}`",
        f"- Conflict classes: `{summary.get('source_conflict_class_counts')}`",
        f"- Issue counts: `{summary.get('issue_counts')}`",
        "",
        "## City Rows",
        "",
        "| Status | City | Source | Obs age | QC age | Move | Max | Conflict | Gate | Preview | Issues | Next action |",
        "|---|---|---|---:|---:|---|---:|---|---|---|---|---|",
    ]
    def sort_key(row: Mapping[str, Any]) -> tuple[int, str]:
        rank = {"critical": 0, "warning": 1, "ok": 2}.get(str(row.get("status")), 3)
        return (rank, str(row.get("icao") or ""))

    for row in sorted(rows, key=sort_key):
        lines.append(
            f"| `{row.get('status')}` | {row.get('city')} `{row.get('icao')}` | "
            f"{row.get('source_grade') or ''}/{row.get('fastest_obs_source') or ''} | "
            f"{row.get('fastest_obs_age_min') if row.get('fastest_obs_age_min') is not None else ''} | "
            f"{row.get('city_qc_age_min') if row.get('city_qc_age_min') is not None else ''} | "
            f"{row.get('thermal_movement') or row.get('day_state') or ''} | "
            f"{row.get('day_max_c') if row.get('day_max_c') is not None else ''} | "
            f"{row.get('source_conflict_class') or ''} | "
            f"{row.get('brain_gate_recommendation') or ''} | "
            f"{row.get('preview_verdict') or ''} | "
            f"{row.get('issues') or ''} | "
            f"{row.get('next_action') or ''} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_source_response_integrity_audit(
    *,
    output_json: Path = OUT_JSON,
    output_csv: Path = OUT_CSV,
    output_md: Path = OUT_MD,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    write_csv(output_csv, payload["rows"])
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_source_response_integrity_audit()
    summary = payload["summary"]
    print(
        "source_response_integrity_audit "
        f"cities={summary['cities']} "
        f"status_counts={summary['status_counts']} "
        f"actual_bucket_not_scanned={summary['actual_bucket_not_scanned']} "
        f"report={OUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
