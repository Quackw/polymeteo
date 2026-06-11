"""Pure policy helpers for the YES-LP subtype audit.

This module keeps classification and aggregation logic separate from the
report entrypoint so the audit script can stay smaller without changing its
runtime contract.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from statistics import median
from typing import Any, Iterable, Mapping, Optional, Sequence

MIN_CLOSED_FOR_SUBTYPE_DECISION = 20
MIN_CITIES_FOR_SUBTYPE_DECISION = 3
MAX_MISSING_QUOTE_RATIO = 0.10
MIN_CANDIDATE_WIN_RATE = 0.55
MIN_CANDIDATE_MEDIAN_RETURN_PCT = 8.0
MAX_DEAD_WIN_RATE = 0.35
ENTRY_BAND_SIZE = 0.05
MIN_RESEARCH_BAND_CLOSED = 8
MIN_RESEARCH_BAND_WIN_RATE = 0.45
MIN_RESEARCH_BAND_MEDIAN_RETURN_PCT = 15.0
MIN_TINY_WATCH_WINS = 4
MIN_KILL_BAND_CLOSED = 20

CONFIRMED_LAG_V2_CITY_WHITELIST = {"EHAM", "LLBG", "LFPB"}
CONFIRMED_LAG_HARD_EXCLUDED_CITIES = {"EGLC", "EPWA", "LIMC", "RJTT"}
CONFIRMED_LAG_SOURCE_REPAIR_WATCH_CITIES = {"LTFM", "NZWN"}

CONFIRMED_LAG_STATION_SETTLEMENT_NOTES: dict[str, dict[str, str]] = {
    "EHAM": {
        "settlement_source_family": "WU_airport_daily_history",
        "station_settlement_status": "v2_allowed_low_sample",
        "station_settlement_reason": "Amsterdam slice is positive, but WU/TAF support is still low-sample.",
        "re_admission_requirement": "keep isolated v2 paper; require fresh closed exits before any promotion discussion",
    },
    "LLBG": {
        "settlement_source_family": "NOAA_airport_time_series",
        "station_settlement_status": "v2_allowed_with_coastal_cap_audit",
        "station_settlement_reason": "Tel Aviv has positive confirmed-lag evidence, but local/PWS consensus can distort heat stories.",
        "re_admission_requirement": "keep isolated v2 paper with coastal-cap and nearby-consensus notes on every entry",
    },
    "LFPB": {
        "settlement_source_family": "WU_airport_daily_history",
        "station_settlement_status": "v2_allowed_low_sample",
        "station_settlement_reason": "Paris LFPB receiver-bucket slice is positive, but the city still needs more WU closeout evidence.",
        "re_admission_requirement": "keep isolated v2 paper; require WU closeout support on fresh entries",
    },
    "NZWN": {
        "settlement_source_family": "WU_airport_daily_history",
        "station_settlement_status": "source_repair_watch",
        "station_settlement_reason": "Wellington improved after sequence closeout, but swingy anchor and stale-odds cases make bucket finality fragile.",
        "re_admission_requirement": "require WU/NZWN final daily history match, no stale-odds flag, and two fresh watch-only wins before v2 paper",
    },
    "LTFM": {
        "settlement_source_family": "NOAA_airport_time_series",
        "station_settlement_status": "source_repair_watch",
        "station_settlement_reason": "Istanbul improved after sequence closeout, but NOAA final can underread/overread the live proxy path.",
        "re_admission_requirement": "require resolved NOAA time-series closeout sample and direct max chronology before v2 paper",
    },
    "RJTT": {
        "settlement_source_family": "WU_airport_daily_history",
        "station_settlement_status": "hard_exclude_source_finality",
        "station_settlement_reason": "Tokyo still loses after sequence closeout and carries stale/proxy/open-day finality risk.",
        "re_admission_requirement": "require event-date WU finality proof plus fresh watch-only target before re-entry",
    },
    "EGLC": {
        "settlement_source_family": "WU_plus_PWS_airport_stack",
        "station_settlement_status": "hard_exclude_settlement_mismatch",
        "station_settlement_reason": "London settlement mismatch is unresolved and PWS/nearby conflicts can fake receiver-bucket confidence.",
        "re_admission_requirement": "resolve WU/EGLC closeout mismatch and validate PWS/nearby support before re-entry",
    },
    "LIMC": {
        "settlement_source_family": "WU_web_airport_daily_history",
        "station_settlement_status": "hard_exclude_negative_sample",
        "station_settlement_reason": "Milan has negative confirmed-lag closeouts and needs WU-web settlement verification before reuse.",
        "re_admission_requirement": "require WU-web LIMC closeout journal alignment and fresh watch-only proof before re-entry",
    },
    "EPWA": {
        "settlement_source_family": "WU_airport_daily_history",
        "station_settlement_status": "hard_exclude_open_day_wu_caution",
        "station_settlement_reason": "Warsaw has weak confirmed-lag evidence and known WU open-day divergence risk.",
        "re_admission_requirement": "require finalized WU daily-history confirmation and anti-upper-neighbor audit before re-entry",
    },
}

STRATEGY_TO_LABEL = {
    "yes_lp_confirmed_bucket_repricing": "confirmed_bucket_lag",
    "yes_lp_printed_bucket_market_lag_repricing": "printed_bucket_market_lag",
    "yes_lp_ladder_hot_repricing": "yes_ladder_hot",
    "yes_lp_touch_repricing": "fast_warm_breakout_touch",
}


def safe_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if value in (None, "", "n/a", "—"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def price_band(value: Any, *, band_size: float = ENTRY_BAND_SIZE) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None or parsed < 0:
        return None
    return round(math.floor((parsed + 1e-12) / band_size) * band_size, 3)


def classify_subtype(
    *,
    rows: int,
    closed: int,
    wins: int,
    pending: int,
    missing_quotes: int,
    city_count: int,
    paper_pnl_usd: float,
    median_return_pct: Optional[float],
) -> tuple[str, str]:
    if rows <= 0:
        return "quiet", "no YES-LP rows for this subtype"
    missing_ratio = missing_quotes / rows if rows else 0.0
    if missing_ratio > MAX_MISSING_QUOTE_RATIO:
        return "repair_quote_coverage", f"missing quote ratio too high: {missing_ratio:.3f}>{MAX_MISSING_QUOTE_RATIO:.3f}"
    if closed < MIN_CLOSED_FOR_SUBTYPE_DECISION:
        return "collect_more", f"closed sample too small: {closed}<{MIN_CLOSED_FOR_SUBTYPE_DECISION}"
    if city_count < MIN_CITIES_FOR_SUBTYPE_DECISION:
        return "collect_more", f"city coverage too narrow: {city_count}<{MIN_CITIES_FOR_SUBTYPE_DECISION}"
    win_rate = wins / closed if closed else 0.0
    if paper_pnl_usd < 0 or win_rate <= MAX_DEAD_WIN_RATE:
        return "dead_keep_shadow", f"negative/weak edge: win_rate={win_rate:.3f}, pnl={paper_pnl_usd:.4f}"
    if (
        win_rate >= MIN_CANDIDATE_WIN_RATE
        and paper_pnl_usd > 0
        and median_return_pct is not None
        and median_return_pct >= MIN_CANDIDATE_MEDIAN_RETURN_PCT
        and pending / rows <= 0.35
    ):
        return "candidate_shadow_review", "positive subtype; keep paper-only but investigate exact entry filters"
    return "weak_keep_shadow", f"not enough repricing edge: win_rate={win_rate:.3f}, pnl={paper_pnl_usd:.4f}"


def operator_action(verdict: str) -> str:
    if verdict == "candidate_shadow_review":
        return "inspect entry filters; do not promote live automatically"
    if verdict == "repair_quote_coverage":
        return "repair quote continuity before trusting this subtype"
    if verdict == "dead_keep_shadow":
        return "freeze as evidence-only; stop expanding this branch until filters change"
    if verdict == "collect_more":
        return "collect more closed exits before judging"
    if verdict == "weak_keep_shadow":
        return "keep shadow-only and tighten filters"
    return "no action"


def classify_band(summary: Mapping[str, Any]) -> tuple[str, str]:
    rows = safe_int(summary.get("rows"))
    closed = safe_int(summary.get("closed"))
    wins = safe_int(summary.get("wins"))
    losses = safe_int(summary.get("losses_or_flat"))
    pending = safe_int(summary.get("pending"))
    missing_quotes = safe_int(summary.get("missing_quotes"))
    paper_pnl = safe_float(summary.get("paper_pnl_usd"), 0.0) or 0.0
    win_rate = safe_float(summary.get("win_rate_closed"))
    median_return = safe_float(summary.get("median_return_pct"))
    if rows <= 0:
        return "quiet_band", "no rows"
    missing_ratio = missing_quotes / rows if rows else 0.0
    if missing_ratio > MAX_MISSING_QUOTE_RATIO:
        return "repair_quote_coverage", f"missing quote ratio too high: {missing_ratio:.3f}>{MAX_MISSING_QUOTE_RATIO:.3f}"
    if (
        closed >= MIN_RESEARCH_BAND_CLOSED
        and win_rate is not None
        and win_rate >= MIN_RESEARCH_BAND_WIN_RATE
        and paper_pnl > 0
        and median_return is not None
        and median_return >= MIN_RESEARCH_BAND_MEDIAN_RETURN_PCT
    ):
        return "research_candidate_band", "positive band; collect in isolated v2 shadow-lab only"
    if closed < MIN_RESEARCH_BAND_CLOSED and wins >= MIN_TINY_WATCH_WINS and losses == 0 and paper_pnl > 0:
        return "tiny_sample_watch", "perfect but tiny sample; watch only until sample is larger"
    if closed >= MIN_KILL_BAND_CLOSED and (paper_pnl < 0 or (win_rate is not None and win_rate <= MAX_DEAD_WIN_RATE)):
        return "kill_band", "large enough sample with weak/negative repricing edge"
    if pending and closed < MIN_RESEARCH_BAND_CLOSED:
        return "collect_more_band", "pending/tiny band; collect more exits before judging"
    return "collect_more_band", "not enough band-level evidence for v2 or kill decision"


def summarize_group(rows: Sequence[Mapping[str, Any]], *, strategy: str, duplicate_plan_keys: int = 0) -> dict[str, Any]:
    closed_rows = [row for row in rows if row.get("is_closed")]
    wins = [row for row in closed_rows if (safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0) > 0]
    losses = [row for row in closed_rows if (safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0) <= 0]
    missing_quotes = [
        row
        for row in rows
        if str(row.get("exit_status") or "") in {"pending_quote_missing", "pending_timeout_quote_missing"}
    ]
    returns = [
        safe_float(row.get("paper_return_pct"))
        for row in closed_rows
        if safe_float(row.get("paper_return_pct")) is not None
    ]
    returns = [value for value in returns if value is not None]
    entry_prices = [safe_float(row.get("entry_price")) for row in rows if safe_float(row.get("entry_price")) is not None]
    paper_pnl = round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in closed_rows), 4)
    verdict, reason = classify_subtype(
        rows=len(rows),
        closed=len(closed_rows),
        wins=len(wins),
        pending=len(rows) - len(closed_rows),
        missing_quotes=len(missing_quotes),
        city_count=len({str(row.get("icao") or "").upper() for row in rows if row.get("icao")}),
        paper_pnl_usd=paper_pnl,
        median_return_pct=round(median(returns), 4) if returns else None,
    )
    return {
        "strategy": strategy,
        "class": STRATEGY_TO_LABEL.get(strategy, strategy),
        "rows": len(rows),
        "closed": len(closed_rows),
        "wins": len(wins),
        "losses_or_flat": len(losses),
        "pending": len(rows) - len(closed_rows),
        "missing_quotes": len(missing_quotes),
        "city_count": len({str(row.get("icao") or "").upper() for row in rows if row.get("icao")}),
        "win_rate_closed": round(len(wins) / len(closed_rows), 4) if closed_rows else None,
        "paper_pnl_usd": paper_pnl,
        "median_return_pct": round(median(returns), 4) if returns else None,
        "avg_entry_price": round(sum(entry_prices) / len(entry_prices), 4) if entry_prices else None,
        "by_exit_status": dict(Counter(str(row.get("exit_status") or "unknown") for row in rows)),
        "duplicate_plan_key_rows": duplicate_plan_keys,
        "subtype_verdict": verdict,
        "subtype_reason": reason,
        "operator_action": operator_action(verdict),
    }


def band_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, Optional[float]], list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[(str(row.get("strategy") or "unknown"), price_band(row.get("entry_price")))].append(row)
    output: list[dict[str, Any]] = []
    for (strategy, band), selected in sorted(grouped.items(), key=lambda item: (item[0][0], -1.0 if item[0][1] is None else item[0][1])):
        summary = summarize_group(selected, strategy=strategy)
        band_verdict, band_reason = classify_band(summary)
        output.append(
            {
                "strategy": strategy,
                "class": summary["class"],
                "entry_price_band": band,
                "rows": summary["rows"],
                "closed": summary["closed"],
                "wins": summary["wins"],
                "losses_or_flat": summary["losses_or_flat"],
                "pending": summary["pending"],
                "win_rate_closed": summary["win_rate_closed"],
                "paper_pnl_usd": summary["paper_pnl_usd"],
                "median_return_pct": summary["median_return_pct"],
                "verdict": summary["subtype_verdict"],
                "band_verdict": band_verdict,
                "band_reason": band_reason,
            }
        )
    return output


def classify_v2_filter(summary: Mapping[str, Any]) -> tuple[str, str]:
    closed = safe_int(summary.get("closed"))
    wins = safe_int(summary.get("wins"))
    losses = safe_int(summary.get("losses_or_flat"))
    pending = safe_int(summary.get("pending"))
    paper_pnl = safe_float(summary.get("paper_pnl_usd"), 0.0) or 0.0
    if closed <= 0:
        return "collect_more_v2_filter", "no closed exits inside this filter yet"
    if closed >= 3 and wins == closed and losses == 0 and paper_pnl > 0:
        return "positive_tiny_v2_shadow_filter", "positive but small; collect only in isolated v2 shadow"
    if paper_pnl > 0 and wins > losses:
        return "promising_v2_shadow_filter", "positive filter; collect more closed exits before promotion discussion"
    if pending > 0 and closed < 8:
        return "collect_more_v2_filter", "too much pending/tiny evidence for this filter"
    return "weak_v2_filter", "filter is not positive enough"


def v2_filter_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    confirmed_whitelist = [
        row
        for row in rows
        if str(row.get("strategy") or "") == "yes_lp_confirmed_bucket_repricing"
        and str(row.get("icao") or "").upper() in CONFIRMED_LAG_V2_CITY_WHITELIST
    ]
    if not confirmed_whitelist:
        return []
    summary = summarize_group(confirmed_whitelist, strategy="yes_lp_confirmed_bucket_repricing")
    verdict, reason = classify_v2_filter(summary)
    return [
        {
            "filter_name": "confirmed_lag_positive_city_whitelist",
            "strategy": summary["strategy"],
            "class": summary["class"],
            "city_whitelist": sorted(CONFIRMED_LAG_V2_CITY_WHITELIST),
            "rows": summary["rows"],
            "closed": summary["closed"],
            "wins": summary["wins"],
            "losses_or_flat": summary["losses_or_flat"],
            "pending": summary["pending"],
            "missing_quotes": summary["missing_quotes"],
            "city_count": summary["city_count"],
            "win_rate_closed": summary["win_rate_closed"],
            "paper_pnl_usd": summary["paper_pnl_usd"],
            "median_return_pct": summary["median_return_pct"],
            "v2_filter_verdict": verdict,
            "v2_filter_reason": reason,
        }
    ]


def confirmed_lag_lane_for_city(icao: str) -> tuple[str, str, bool, str]:
    city = icao.upper()
    if city in CONFIRMED_LAG_V2_CITY_WHITELIST:
        return (
            "v2_forward_paper",
            "paper_only",
            True,
            "core confirmed-lag validation lane; only these rows count toward strategy PnL",
        )
    if city in CONFIRMED_LAG_SOURCE_REPAIR_WATCH_CITIES:
        return (
            "source_repair_watch",
            "watch_only",
            False,
            "source-repair proof lane; do not mix with core strategy PnL",
        )
    if city in CONFIRMED_LAG_HARD_EXCLUDED_CITIES:
        return (
            "hard_exclude_evidence_only",
            "evidence_only",
            False,
            "excluded lane; requires station/settlement proof before any re-entry",
        )
    return (
        "collect_watch_only",
        "watch_only",
        False,
        "unknown or low-sample city; collect watch-only settlement evidence first",
    )


def classify_validation_lane(summary: Mapping[str, Any], *, lane: str) -> tuple[str, str]:
    closed = safe_int(summary.get("closed"))
    wins = safe_int(summary.get("wins"))
    losses = safe_int(summary.get("losses_or_flat"))
    paper_pnl = safe_float(summary.get("paper_pnl_usd"), 0.0) or 0.0
    win_rate = safe_float(summary.get("win_rate_closed"))
    if lane == "v2_forward_paper":
        verdict, reason = classify_v2_filter(summary)
        return verdict.replace("_v2_filter", "_lane"), reason
    if lane == "source_repair_watch":
        if closed <= 0:
            return "collect_source_repair_watch", "no closed source-repair proof yet"
        if wins >= 2 and losses == 0 and paper_pnl > 0:
            return "source_repair_candidate", "watch proof is clean; verify station settlement before any paper re-admission"
        if paper_pnl > 0 and win_rate is not None and win_rate >= 0.55:
            return "source_repair_promising", "positive watch proof, but station settlement repair is still required"
        return "source_repair_unproven", "watch proof is mixed/weak; keep out of core paper"
    if lane == "hard_exclude_evidence_only":
        return "hard_exclude", "evidence-only; no paper collection until station/settlement proof changes"
    return "collect_watch_only", "not enough city/source evidence for paper"


def confirmed_lag_validation_lanes(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    lane_cities: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        if str(row.get("strategy") or "") != "yes_lp_confirmed_bucket_repricing":
            continue
        icao = str(row.get("icao") or "").upper()
        lane, _, _, _ = confirmed_lag_lane_for_city(icao)
        grouped[lane].append(row)
        if icao:
            lane_cities[lane].add(icao)
    output: list[dict[str, Any]] = []
    for lane in ("v2_forward_paper", "source_repair_watch", "hard_exclude_evidence_only", "collect_watch_only"):
        selected = grouped.get(lane, [])
        if not selected:
            continue
        summary = summarize_group(selected, strategy="yes_lp_confirmed_bucket_repricing")
        collection_mode = confirmed_lag_lane_for_city(next(iter(lane_cities[lane]), ""))[1]
        counts_toward_core = lane == "v2_forward_paper"
        lane_reason = confirmed_lag_lane_for_city(next(iter(lane_cities[lane]), ""))[3]
        verdict, reason = classify_validation_lane(summary, lane=lane)
        output.append(
            {
                "lane": lane,
                "collection_mode": collection_mode,
                "counts_toward_core_strategy_pnl": counts_toward_core,
                "cities": sorted(lane_cities[lane]),
                "city_count": len(lane_cities[lane]),
                "rows": summary["rows"],
                "closed": summary["closed"],
                "wins": summary["wins"],
                "losses_or_flat": summary["losses_or_flat"],
                "pending": summary["pending"],
                "missing_quotes": summary["missing_quotes"],
                "win_rate_closed": summary["win_rate_closed"],
                "paper_pnl_usd": summary["paper_pnl_usd"],
                "median_return_pct": summary["median_return_pct"],
                "avg_entry_price": summary["avg_entry_price"],
                "lane_verdict": verdict,
                "lane_reason": reason,
                "lane_policy": lane_reason,
            }
        )
    return output


def classify_confirmed_lag_city(summary: Mapping[str, Any]) -> tuple[str, str, bool]:
    icao = str(summary.get("icao") or "").upper()
    closed = safe_int(summary.get("closed"))
    wins = safe_int(summary.get("wins"))
    losses = safe_int(summary.get("losses_or_flat"))
    pending = safe_int(summary.get("pending"))
    paper_pnl = safe_float(summary.get("paper_pnl_usd"), 0.0) or 0.0
    win_rate = safe_float(summary.get("win_rate_closed"))
    if icao in CONFIRMED_LAG_V2_CITY_WHITELIST:
        return "v2_whitelist", "positive historical slice; allow isolated v2 paper only", True
    if icao in CONFIRMED_LAG_HARD_EXCLUDED_CITIES:
        return "hard_exclude", "weak/negative city after sequence closeout; require station-settlement repair before re-entry", False
    if icao in CONFIRMED_LAG_SOURCE_REPAIR_WATCH_CITIES:
        return "source_repair_watch", "sequence closeout improved this city, but prior repeated bucket failures require station-settlement audit first", False
    if closed >= 8 and paper_pnl > 0 and win_rate is not None and win_rate >= 0.55:
        return "source_repair_watch", "promising after sequence closeout; keep watch-only until station-settlement audit confirms bucket path", False
    if closed >= 8 and paper_pnl > 0 and win_rate is not None and win_rate >= 0.45:
        return "probation_watch", "positive but not strong enough for v2 paper; collect watch-only settlement evidence", False
    if closed >= 3 and (paper_pnl < 0 or (win_rate is not None and win_rate <= 0.35)):
        return "hard_exclude", "weak city sample; do not collect more confirmed-lag paper entries", False
    if closed < 3 and losses > wins and paper_pnl < 0:
        return "tiny_negative_exclude", "tiny but all/mostly negative; keep out until station-settlement evidence improves", False
    if pending > 0:
        return "collect_watch_only", "pending evidence; keep watch-only", False
    return "collect_watch_only", "not enough city-level evidence for v2 paper", False


def station_settlement_note(icao: str, city_tier: str) -> dict[str, str]:
    note = CONFIRMED_LAG_STATION_SETTLEMENT_NOTES.get(icao.upper())
    if note:
        return dict(note)
    if city_tier in {"hard_exclude", "tiny_negative_exclude"}:
        return {
            "settlement_source_family": "unknown_or_low_sample",
            "station_settlement_status": "hard_exclude_needs_source_audit",
            "station_settlement_reason": "Negative city sample without enough station-settlement proof.",
            "re_admission_requirement": "require finalized settlement proof and fresh watch-only win before re-entry",
        }
    if city_tier in {"source_repair_watch", "probation_watch"}:
        return {
            "settlement_source_family": "unknown_or_low_sample",
            "station_settlement_status": "source_repair_watch",
            "station_settlement_reason": "Positive or mixed city sample still lacks station-settlement proof.",
            "re_admission_requirement": "require finalized settlement proof plus watch-only closeouts before v2 paper",
        }
    return {
        "settlement_source_family": "unknown_or_low_sample",
        "station_settlement_status": "collect_watch_only",
        "station_settlement_reason": "Insufficient city-level settlement evidence.",
        "re_admission_requirement": "collect watch-only evidence before allowing paper",
    }


def confirmed_lag_city_tiers(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        if str(row.get("strategy") or "") != "yes_lp_confirmed_bucket_repricing":
            continue
        icao = str(row.get("icao") or "").upper()
        if icao:
            grouped[icao].append(row)
    output: list[dict[str, Any]] = []
    for icao, selected in sorted(grouped.items()):
        summary = summarize_group(selected, strategy="yes_lp_confirmed_bucket_repricing")
        verdict, reason, paper_allowed = classify_confirmed_lag_city({"icao": icao, **summary})
        settlement_note = station_settlement_note(icao, verdict)
        cities = Counter(str(row.get("city") or row.get("icao") or "") for row in selected)
        output.append(
            {
                "icao": icao,
                "city": cities.most_common(1)[0][0] if cities else icao,
                "city_tier": verdict,
                "city_tier_reason": reason,
                "v2_paper_allowed": paper_allowed,
                **settlement_note,
                "rows": summary["rows"],
                "closed": summary["closed"],
                "wins": summary["wins"],
                "losses_or_flat": summary["losses_or_flat"],
                "pending": summary["pending"],
                "missing_quotes": summary["missing_quotes"],
                "win_rate_closed": summary["win_rate_closed"],
                "paper_pnl_usd": summary["paper_pnl_usd"],
                "median_return_pct": summary["median_return_pct"],
                "avg_entry_price": summary["avg_entry_price"],
                "by_exit_status": summary["by_exit_status"],
                "next_action": (
                    "allow isolated v2 paper; keep live disabled"
                    if paper_allowed
                    else settlement_note["re_admission_requirement"]
                ),
            }
        )
    return sorted(
        output,
        key=lambda row: (
            0 if row.get("v2_paper_allowed") else 1,
            -(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0),
            str(row.get("icao") or ""),
        ),
    )
