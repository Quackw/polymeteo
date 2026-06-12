from __future__ import annotations

"""
ARCH_TAG: canonical-analysis
ARCH_ROLE: Source Reliability Auditor for odds-layer clarity, settlement verification observability, and support maturity labeling.
"""

from typing import Dict, Iterable, List, Optional, Sequence


PRIMARY_SOURCE_NAMES = {"metar_pipeline", "metar_noaa", "taf_fetch", "forecast", "models", "telegram_listener"}
SUPPORT_SOURCE_NAMES = {"metar_avwx", "metar_checkwx", "pws", "satellite", "odds", "ltac_published_surface"}


def classify_odds_fetch_result(
    *,
    had_network_error: bool,
    active_market_found: bool,
    extracted_quote_count: int,
    had_cached_context: bool,
) -> Dict[str, object]:
    if extracted_quote_count > 0:
        return {
            "city_odds_state": "live_quotes",
            "source_bucket": "updated",
            "reason": "live odds updated from Gamma API",
            "uses_cached_context": False,
        }
    if active_market_found:
        if had_cached_context:
            return {
                "city_odds_state": "cached_context_only",
                "source_bucket": "context_only",
                "reason": "market payload was reachable but usable prices were missing; last-known odds kept as context only",
                "uses_cached_context": True,
            }
        return {
            "city_odds_state": "needs_verification",
            "source_bucket": "failed",
            "reason": "market payload was reachable but usable prices were missing",
            "uses_cached_context": False,
        }
    if had_network_error:
        if had_cached_context:
            return {
                "city_odds_state": "cached_context_only",
                "source_bucket": "context_only",
                "reason": "live odds fetch failed; last-known odds kept as context only",
                "uses_cached_context": True,
            }
        return {
            "city_odds_state": "fetch_failed",
            "source_bucket": "failed",
            "reason": "live odds fetch failed and no cached context is available",
            "uses_cached_context": False,
        }
    return {
        "city_odds_state": "inactive_market",
        "source_bucket": "inactive_market",
        "reason": "no active market was found for today or tomorrow",
        "uses_cached_context": False,
    }


def summarize_odds_run(city_results: Sequence[Dict[str, object]]) -> Dict[str, object]:
    updated = sum(1 for row in city_results if row.get("source_bucket") == "updated")
    inactive = sum(1 for row in city_results if row.get("source_bucket") == "inactive_market")
    context_only = sum(1 for row in city_results if row.get("source_bucket") == "context_only")
    failed = sum(1 for row in city_results if row.get("source_bucket") == "failed")

    if updated and not context_only and not failed:
        status = "fresh"
        mode = "live_quotes"
        detail = f"updated={updated} inactive_market={inactive}"
    elif updated:
        status = "partial"
        mode = "mixed_live_and_context"
        detail = f"updated={updated} context_only={context_only} failed={failed} inactive_market={inactive}"
    elif inactive and not context_only and not failed:
        status = "standby"
        mode = "no_active_market_window"
        detail = f"inactive_market={inactive}"
    elif context_only and not failed:
        status = "partial"
        mode = "cached_context_only"
        detail = f"context_only={context_only} inactive_market={inactive}"
    elif context_only and failed:
        status = "partial"
        mode = "mixed_context_and_failures"
        detail = f"context_only={context_only} failed={failed} inactive_market={inactive}"
    else:
        status = "failed"
        mode = "live_quotes_unavailable"
        detail = f"failed={failed}"

    return {
        "status": status,
        "mode": mode,
        "detail": detail,
        "updated_count": updated,
        "inactive_market_count": inactive,
        "context_only_count": context_only,
        "failed_count": failed,
    }


def settlement_verification_snapshot(row: Dict[str, object]) -> Dict[str, object]:
    resolution_mode = str(
        row.get("resolution_mode")
        or row.get("temperature_resolution_mode")
        or ""
    ).strip()
    truth_status = str(
        row.get("temperature_truth_contract_status")
        or row.get("truth_status")
        or ""
    ).strip()
    alert_status = str(
        row.get("temperature_alert_status")
        or row.get("alert_status")
        or ""
    ).strip()
    divergence_status = str(
        row.get("temperature_source_divergence_status")
        or row.get("source_divergence_status")
        or ""
    ).strip()
    confirm_status = str(
        row.get("wu_history_confirm_status")
        or row.get("settlement_source_status")
        or ""
    ).strip()
    finalized = bool(
        row.get("wu_history_finalized")
        or row.get("settlement_source_finalized")
    )

    stale_day_detected = confirm_status in {
        "previous_day_partial",
        "previous_day_missing_summary",
        "inactive_stale_day",
    }
    mismatch_detected = truth_status == "blocked_by_source_mismatch" or divergence_status in {
        "proxy_above_settlement",
        "settlement_above_proxy",
    }

    if resolution_mode != "wu_daily_history_finalized":
        return {
            "settlement_verification_state": "verified_direct",
            "settlement_verification_label": "primary-ready",
            "verified": True,
            "mismatch_detected": False,
            "stale_day_detected": False,
            "city_truth_check": "pass",
            "reason": "direct-observation city; live source is already the market truth",
        }
    if mismatch_detected:
        return {
            "settlement_verification_state": "mismatch_detected",
            "settlement_verification_label": "needs verification",
            "verified": False,
            "mismatch_detected": True,
            "stale_day_detected": stale_day_detected,
            "city_truth_check": "fail",
            "reason": "proxy and settlement source diverge; do not promote to market-confirmed",
        }
    if finalized:
        return {
            "settlement_verification_state": "verified_finalized",
            "settlement_verification_label": "primary-ready",
            "verified": True,
            "mismatch_detected": False,
            "stale_day_detected": stale_day_detected,
            "city_truth_check": "pass",
            "reason": "settlement source is finalized and can be treated as final market truth",
        }
    if alert_status == "pending_settlement_confirmation" or confirm_status == "current_day_summary_open":
        return {
            "settlement_verification_state": "verified_open_day",
            "settlement_verification_label": "support-only",
            "verified": True,
            "mismatch_detected": False,
            "stale_day_detected": stale_day_detected,
            "city_truth_check": "watch",
            "reason": "settlement source already shows the open-day max, but the day is not finalized",
        }
    if stale_day_detected:
        return {
            "settlement_verification_state": "stale_day",
            "settlement_verification_label": "inactive-stale-day",
            "verified": False,
            "mismatch_detected": False,
            "stale_day_detected": True,
            "city_truth_check": "fail",
            "reason": "available settlement row belongs to a previous or stale local day",
        }
    if confirm_status in {"row_missing", "fetch_failed", "current_day_summary_pending", "wu_history_unconfirmed"}:
        return {
            "settlement_verification_state": "needs_verification",
            "settlement_verification_label": "needs verification",
            "verified": False,
            "mismatch_detected": False,
            "stale_day_detected": False,
            "city_truth_check": "watch",
            "reason": "settlement source has not produced a usable daily max yet",
        }
    return {
        "settlement_verification_state": "display_only",
        "settlement_verification_label": "support-only",
        "verified": False,
        "mismatch_detected": False,
        "stale_day_detected": False,
        "city_truth_check": "watch",
        "reason": "proxy/display path exists, but settlement verification is not complete",
    }


def source_maturity_label(source_name: str, source_row: Dict[str, object]) -> str:
    name = str(source_name or "")
    status = str(source_row.get("status") or "")
    current_mode = str(source_row.get("current_mode") or "")

    if current_mode == "inactive_stale_day":
        return "inactive-stale-day"
    if name in PRIMARY_SOURCE_NAMES and status == "fresh":
        return "primary-ready"
    if name in PRIMARY_SOURCE_NAMES and status in {"partial", "stale", "failed", "blocked"}:
        return "needs verification"
    if name in SUPPORT_SOURCE_NAMES and status in {"partial", "stale", "failed", "blocked"}:
        return "needs verification"
    if name in SUPPORT_SOURCE_NAMES:
        return "support-only"
    return "needs verification"


def evidence_maturity_label(evidence_state: Optional[str]) -> str:
    normalized = str(evidence_state or "").strip()
    if normalized == "backfill_only":
        return "backfill-only"
    if normalized == "live_support_seen":
        return "support-only"
    if normalized in {"live_row_no_positive_support_yet", "no_verified_rows", ""}:
        return "needs verification"
    if normalized == "verified":
        return "primary-ready"
    return "needs verification"


def build_odds_reliability_rows(trade_feed_payload: Dict[str, object]) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    for city_row in list(trade_feed_payload.get("cities") or []):
        rows.append(
            {
                "icao": city_row.get("icao"),
                "city": city_row.get("city") or city_row.get("name"),
                "odds_status": city_row.get("odds_status"),
                "odds_context_status": city_row.get("odds_context_status"),
                "odds_live_quote_count": city_row.get("odds_live_quote_count"),
                "odds_updated_at": city_row.get("odds_updated_at"),
                "odds_last_checked_at": city_row.get("odds_last_checked_at"),
                "odds_last_error": city_row.get("odds_last_error"),
                "odds_context_updated_at": city_row.get("odds_context_updated_at"),
                "odds_secondary_context_available": city_row.get("odds_secondary_context_available"),
                "decision": city_row.get("decision"),
            }
        )
    rows.sort(key=lambda row: str(row.get("icao") or ""))
    return rows


def build_settlement_verification_rows(trade_feed_payload: Dict[str, object]) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    for city_row in list(trade_feed_payload.get("cities") or []):
        verification = settlement_verification_snapshot(city_row)
        rows.append(
            {
                "icao": city_row.get("icao"),
                "city": city_row.get("city") or city_row.get("name"),
                "resolution_mode": city_row.get("resolution_mode"),
                "proxy_max_c": city_row.get("day_max"),
                "market_reference_max_c": city_row.get("market_reference_max_c"),
                "settlement_source_max_c": city_row.get("wu_history_summary_max_c") or city_row.get("market_reference_max_c"),
                "truth_status": city_row.get("temperature_truth_contract_status"),
                "alert_status": city_row.get("temperature_alert_status"),
                "wu_history_confirm_status": city_row.get("wu_history_confirm_status"),
                "wu_history_finalized": city_row.get("wu_history_finalized"),
                "source_divergence_status": city_row.get("temperature_source_divergence_status"),
                "source_divergence_c": city_row.get("temperature_source_divergence_c"),
                "settlement_verification_state": verification["settlement_verification_state"],
                "settlement_verification_label": verification["settlement_verification_label"],
                "city_truth_check": verification["city_truth_check"],
                "mismatch_detected": verification["mismatch_detected"],
                "stale_day_detected": verification["stale_day_detected"],
                "reason": verification["reason"],
            }
        )
    rows.sort(key=lambda row: (str(row.get("city_truth_check") or ""), str(row.get("icao") or "")))
    return rows


def build_support_maturity_rows(
    *,
    runtime_snapshot: Dict[str, object],
    watchlist_rows: Sequence[Dict[str, object]],
) -> List[Dict[str, object]]:
    rows: List[Dict[str, object]] = []
    for source_name, source_row in sorted((runtime_snapshot.get("sources") or {}).items()):
        rows.append(
            {
                "scope": "source",
                "name": source_name,
                "status": source_row.get("status"),
                "current_mode": source_row.get("current_mode"),
                "maturity_label": source_maturity_label(source_name, source_row),
                "reason": source_row.get("last_error") or source_row.get("last_detail") or "",
            }
        )
    for row in watchlist_rows:
        rows.append(
            {
                "scope": "city_evidence",
                "name": row.get("icao"),
                "status": row.get("evidence_state"),
                "current_mode": row.get("ops_tag"),
                "maturity_label": evidence_maturity_label(row.get("evidence_state")),
                "reason": row.get("operator_summary") or row.get("source_cause") or "",
            }
        )
    rows.sort(key=lambda item: (str(item.get("scope") or ""), str(item.get("name") or "")))
    return rows


def render_odds_reliability_audit(rows: Sequence[Dict[str, object]], live_status_payload: Optional[Dict[str, object]] = None) -> str:
    live_status_payload = live_status_payload or {}
    live_odds_rows = [row for row in rows if row.get("odds_status") == "live_quotes"]
    context_rows = [row for row in rows if row.get("odds_status") == "cached_context_only"]
    inactive_rows = [row for row in rows if row.get("odds_status") == "inactive_market"]
    failed_rows = [row for row in rows if row.get("odds_status") in {"fetch_failed", "needs_verification"}]
    source_odds = ((live_status_payload.get("sources") or {}).get("odds") or {})
    lines = [
        "# Odds Reliability Audit",
        "",
        f"- Live quotes now: **{len(live_odds_rows)}**",
        f"- Cached context only: **{len(context_rows)}**",
        f"- Inactive market window: **{len(inactive_rows)}**",
        f"- Failed / needs verification: **{len(failed_rows)}**",
        "",
        f"- Runtime odds source status: `{source_odds.get('status') or 'unknown'}` / mode `{source_odds.get('current_mode') or 'unknown'}`.",
        "",
        "## City matrix",
    ]
    for row in rows:
        lines.append(
            f"- `{row['icao']}` {row['city']}: odds `{row.get('odds_status')}`, "
            f"context `{row.get('odds_context_status')}`, live quotes `{row.get('odds_live_quote_count') or 0}`, "
            f"secondary context `{'yes' if row.get('odds_secondary_context_available') else 'no'}`."
        )
    lines.extend(
        [
            "",
            "## Reading",
            "- `live_quotes` means current Gamma prices are usable.",
            "- `cached_context_only` means live pull failed, but the last-known odds snapshot remains visible as context only.",
            "- `inactive_market` means the check worked and found no active market; this is not the same as a fetch failure.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_settlement_verification_audit(rows: Sequence[Dict[str, object]]) -> str:
    mismatch_rows = [row for row in rows if row.get("mismatch_detected")]
    stale_rows = [row for row in rows if row.get("stale_day_detected")]
    pass_rows = [row for row in rows if row.get("city_truth_check") == "pass"]
    lines = [
        "# Settlement Verification Audit",
        "",
        f"- City truth checks passing: **{len(pass_rows)}**",
        f"- Mismatch cases: **{len(mismatch_rows)}**",
        f"- Stale-day cases: **{len(stale_rows)}**",
        "",
        "## City matrix",
    ]
    for row in rows:
        lines.append(
            f"- `{row['icao']}` {row['city']}: verification `{row.get('settlement_verification_state')}`, "
            f"label `{row.get('settlement_verification_label')}`, truth-check `{row.get('city_truth_check')}`, "
            f"confirm `{row.get('wu_history_confirm_status')}`, divergence `{row.get('source_divergence_status')}`."
        )
    lines.extend(
        [
            "",
            "## Rules",
            "- `verified_finalized` may support market-confirmed wording.",
            "- `verified_open_day` is settlement-aware but not final.",
            "- `mismatch_detected` blocks promotion to market-confirmed.",
            "- `stale_day` means the settlement-aware layer belongs to the wrong local day and must not be promoted.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_support_maturity_map(rows: Sequence[Dict[str, object]]) -> str:
    lines = [
        "# Support Maturity Map",
        "",
        "## Runtime sources",
    ]
    source_rows = [row for row in rows if row.get("scope") == "source"]
    for row in source_rows:
        lines.append(
            f"- `{row['name']}`: `{row.get('maturity_label')}` "
            f"(status `{row.get('status')}`, mode `{row.get('current_mode') or '—'}`)."
        )
    lines.extend(
        [
            "",
            "## City evidence states",
        ]
    )
    evidence_rows = [row for row in rows if row.get("scope") == "city_evidence"]
    for row in evidence_rows:
        lines.append(
            f"- `{row['name']}`: `{row.get('maturity_label')}` "
            f"(evidence `{row.get('status')}`, ops `{row.get('current_mode')}`)."
        )
    lines.extend(
        [
            "",
            "## Label semantics",
            "- `primary-ready`: safe to treat as mature for the role it already has.",
            "- `support-only`: useful for context or support, but not a primary truth path.",
            "- `backfill-only`: archival evidence exists, but no live maturity yet.",
            "- `inactive-stale-day`: source exists but currently belongs to an older day/state.",
            "- `needs verification`: keep it visible, but do not overstate readiness.",
        ]
    )
    return "\n".join(lines) + "\n"


def render_source_health_upgrade_plan(
    *,
    odds_rows: Sequence[Dict[str, object]],
    settlement_rows: Sequence[Dict[str, object]],
    maturity_rows: Sequence[Dict[str, object]],
) -> str:
    mismatch_rows = [row for row in settlement_rows if row.get("mismatch_detected")]
    weak_odds_rows = [row for row in odds_rows if row.get("odds_status") in {"cached_context_only", "fetch_failed", "needs_verification"}]
    weak_maturity_rows = [row for row in maturity_rows if row.get("maturity_label") == "needs verification"]
    lines = [
        "# Source Health Upgrade Plan",
        "",
        "## Safe rollout review",
        "- Weather core stays untouched: no changes to METAR / TAF / forecast decision authority.",
        "- Settlement truth remains canonical; new logic only strengthens labels and observability.",
        "- Odds changes affect a non-critical source and only clarify live/context/failure states.",
        "",
        "## What improved",
        "- Odds can now distinguish `live_quotes`, `inactive_market`, `cached_context_only`, and `fetch_failed`.",
        "- Settlement verification has explicit state, mismatch detection, and stale-day labeling.",
        "- Support layers now carry honest maturity labels instead of implied readiness.",
        "",
        "## What is still blocked",
        f"- Odds weak/context-only cities: **{len(weak_odds_rows)}**",
        f"- Settlement mismatch cities: **{len(mismatch_rows)}**",
        f"- Sources/evidence still needing verification: **{len(weak_maturity_rows)}**",
        "",
        "## Next steps",
        "- Keep odds fallback as context-only until a reliable secondary live market path exists.",
        "- Keep settlement mismatch cases blocked from market-confirmed promotion.",
        "- Promote support layers only after verified live evidence, never by wording alone.",
    ]
    return "\n".join(lines) + "\n"
