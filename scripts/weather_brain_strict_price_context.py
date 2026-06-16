"""Price and bucket-link diagnostics for strict paper signal board.

Pure helpers extracted from the strict paper signal board. They classify
already-loaded row/preflip mappings for diagnostics only; they do not change
paper permissions, Telegram readiness, live gates, or source policy.
"""

from __future__ import annotations

import math
from typing import Any, Mapping


STRICT_PERMISSION = "paper_sim_weather_supported"
PENDING_OUTCOME = "paper_pending_truth"
MONEY_LANE_STRATEGIES = {"confirmed_bucket_lag", "pre_peak_stall_upper_NO"}
ALLOWED_GATES = {"weather_brain_primary_aligned", "profile_supports_upper_no_caution"}
QUOTE_MISSING_MARKET_STATUSES = {
    "",
    "no_candidate_bucket",
    "candidate_not_quoted",
    "candidate_quote_missing_price",
    "market_not_pricing_candidate_yet",
}


def _safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def _market_has_signal_context(market: Mapping[str, Any]) -> bool:
    return any(
        market.get(key) not in (None, "", "—", "n/a")
        for key in (
            "candidate_core_probability",
            "candidate_probability_method",
            "candidate_market_verdict",
            "candidate_market_yes_price",
            "candidate_market_no_price",
            "candidate_core_confidence",
        )
    )


def preflip_candidate_market(preflip: Mapping[str, Any]) -> Mapping[str, Any]:
    linked = preflip.get("candidate_bucket_market_comparison")
    if isinstance(linked, Mapping):
        return linked
    market = preflip.get("market_comparison")
    return market if isinstance(market, Mapping) else {}


def preflip_strategy_alignment_market(preflip: Mapping[str, Any]) -> Mapping[str, Any]:
    linked = preflip.get("strategy_alignment_market_comparison")
    candidate = preflip_candidate_market(preflip)
    if isinstance(linked, Mapping):
        if _market_has_signal_context(linked) or not _market_has_signal_context(candidate):
            return linked
        merged = dict(candidate)
        for key, value in linked.items():
            if key == "market_compare_status" or value not in (None, "", "—", "n/a"):
                merged[key] = value
        return merged
    return candidate


def price_diagnostic_class(row: Mapping[str, Any]) -> str:
    raw_price = _safe_float(row.get("entry_price_raw"))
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
    price_diag = price_diagnostic_class(row)
    icao = str(row.get("icao") or "").strip().upper()
    local_date = str(row.get("local_date") or "").strip()
    preflip = preflip_by_icao_date.get((icao, local_date))
    if not isinstance(preflip, Mapping):
        if price_diag == "ok":
            return "ok"
        return "missing_preflip_city_snapshot"
    candidate_bucket = preflip.get("candidate_next_bucket")
    primary_bucket = preflip.get("primary_bucket")
    strategy_bucket = row.get("strategy_bucket")
    strategy = str(row.get("strategy") or "")
    side = str(row.get("side") or "").upper()
    raw_price = _safe_float(row.get("entry_price_raw"))
    bucket_source = str(preflip.get("candidate_bucket_source") or "")
    link_status = str(preflip.get("candidate_bucket_link_status") or "")
    alignment_bucket = preflip.get("strategy_alignment_bucket")
    strategy_market = preflip_strategy_alignment_market(preflip)
    strategy_market_status = str(strategy_market.get("market_compare_status") or "")
    link_matches_row = (
        alignment_bucket not in (None, "")
        and strategy_bucket not in (None, "")
        and str(alignment_bucket) == str(strategy_bucket)
    )
    if alignment_bucket not in (None, "") and strategy_bucket not in (None, "") and not link_matches_row:
        return "strategy_not_selected_by_preflip_alignment"
    if link_status == "missing_strategy_bucket" and candidate_bucket not in (None, "") and strategy_bucket not in (None, ""):
        if strategy == "pre_peak_stall_upper_NO" and side == "NO" and raw_price is None:
            try:
                if int(strategy_bucket) > int(candidate_bucket):
                    return "strategy_above_candidate_quote_missing"
            except (TypeError, ValueError):
                pass
            return "strategy_not_selected_by_preflip_alignment"
        if raw_price is not None:
            return "strategy_not_selected_by_preflip_alignment"
    if (
        candidate_bucket in (None, "")
        and link_matches_row
        and strategy == "pre_peak_stall_upper_NO"
        and side == "NO"
        and raw_price is None
        and strategy_market_status in QUOTE_MISSING_MARKET_STATUSES
    ):
        return "strategy_above_candidate_quote_missing"
    if price_diag == "ok":
        return "ok"
    if bucket_source == "directional_strategy_bucket":
        if (
            link_matches_row
            and candidate_bucket not in (None, "")
            and str(candidate_bucket) == str(strategy_bucket)
        ):
            return "directional_strategy_bucket_expected"
        return "candidate_bucket_mismatch"
    if link_status == "strategy_above_candidate" and link_matches_row:
        if strategy_market_status in QUOTE_MISSING_MARKET_STATUSES:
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
    yes = _safe_float(market.get("candidate_market_yes_price"))
    no = _safe_float(market.get("candidate_market_no_price"))
    if side == "NO" and yes is None and no is None:
        return "missing_candidate_market_price"
    if side == "YES" and yes is None:
        return "missing_candidate_market_price"
    return "unlinked_market_price"
