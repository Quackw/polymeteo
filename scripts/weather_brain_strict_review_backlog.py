"""Strict-review backlog diagnostics for strict paper signal board.

Diagnostic-only helpers. They classify paper/review backlog evidence and
closed-row quality, but they do not decide Telegram eligibility, send messages,
or touch live/risk/order state.
"""

from __future__ import annotations

from typing import Any, Mapping

from scripts.weather_brain_strict_price_context import price_diagnostic_class
from scripts.weather_brain_strict_signal_io import ratio, safe_float


CLOSED_OUTCOMES = {"paper_win", "paper_loss"}
PENDING_OUTCOME = "paper_pending_truth"
MONEY_LANE_STRATEGIES = {"confirmed_bucket_lag", "pre_peak_stall_upper_NO"}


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
