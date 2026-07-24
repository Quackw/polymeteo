"""Grouped, order-invariant counterfactual accounting for paper episodes."""

from __future__ import annotations

import json
import math
from collections import defaultdict
from typing import Any, Iterable, Mapping


def _canonical(row: Mapping[str, Any]) -> str:
    return json.dumps(
        dict(row),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def _episode_id(row: Mapping[str, Any]) -> str:
    explicit = str(row.get("exposure_episode_id") or "").strip()
    if explicit:
        return explicit
    city = str(row.get("city") or row.get("icao") or "").strip()
    local_date = str(row.get("local_date") or "").strip()
    if not city or not local_date:
        raise ValueError("row requires exposure_episode_id or city and local_date")
    return f"{city}|{local_date}"


def _is_atomic_executable(row: Mapping[str, Any]) -> bool:
    if row.get("executable") is not True:
        return False
    if str(row.get("position_type") or "single") != "pair":
        return True
    legs = row.get("legs")
    if not isinstance(legs, list) or len(legs) < 2:
        return False
    return all(
        isinstance(leg, Mapping) and leg.get("executable") is True
        for leg in legs
    )


def _pnl(row: Mapping[str, Any]) -> float | None:
    value = row.get("normalized_pnl_usd")
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def grouped_counterfactual(
    rows: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Compare actual choice with the best feasible alternative per episode.

    Exact duplicate ``signal_id`` rows count once. The no-trade alternative
    with PnL zero is always feasible. A selected but non-executable/unscored
    actual makes its episode unscored rather than fabricating an outcome.
    """

    unique: dict[str, dict[str, Any]] = {}
    duplicate_rows = 0
    for source in rows:
        row = dict(source)
        signal_id = str(row.get("signal_id") or "").strip()
        if not signal_id:
            raise ValueError("every row requires signal_id")
        previous = unique.get(signal_id)
        if previous is not None:
            if _canonical(previous) != _canonical(row):
                raise ValueError(f"conflicting duplicate signal_id: {signal_id}")
            duplicate_rows += 1
            continue
        unique[signal_id] = row

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in unique.values():
        grouped[_episode_id(row)].append(row)

    episodes: list[dict[str, Any]] = []
    for episode_id in sorted(grouped):
        candidates = grouped[episode_id]
        selected = [row for row in candidates if row.get("actual_selected") is True]
        if len(selected) > 1:
            raise ValueError(
                f"multiple actual selections in episode: {episode_id}"
            )
        feasible = [
            row
            for row in candidates
            if _is_atomic_executable(row) and _pnl(row) is not None
        ]
        actual_row = selected[0] if selected else None
        if actual_row is None:
            actual_pnl = 0.0
            actual_signal_id = None
            actual_status = "no_trade"
        elif actual_row not in feasible:
            actual_pnl = None
            actual_signal_id = str(actual_row["signal_id"])
            actual_status = "unscored_actual"
        else:
            actual_pnl = _pnl(actual_row)
            actual_signal_id = str(actual_row["signal_id"])
            actual_status = "scored"

        alternatives = [
            row
            for row in feasible
            if actual_row is None or row["signal_id"] != actual_row["signal_id"]
        ]
        best = max(
            alternatives,
            key=lambda row: (_pnl(row), str(row["signal_id"])),
            default=None,
        )
        best_pnl = max(0.0, _pnl(best) if best is not None else 0.0)
        best_signal_id = (
            str(best["signal_id"])
            if best is not None and (_pnl(best) or 0.0) > 0.0
            else None
        )
        if actual_pnl is None:
            missed = None
            prevented = None
            delta = None
        else:
            delta = best_pnl - actual_pnl
            missed = max(delta, 0.0)
            # "Prevented" means a no-trade decision avoided the best
            # otherwise feasible losing candidate. It is not a synonym for
            # an actual trade outperforming cash.
            losing_alternatives = [
                float(_pnl(row))
                for row in alternatives
                if (_pnl(row) or 0.0) < 0.0
            ]
            prevented = (
                abs(max(losing_alternatives))
                if actual_row is None
                and best_pnl == 0.0
                and losing_alternatives
                else 0.0
            )
        episodes.append(
            {
                "exposure_episode_id": episode_id,
                "unique_candidates": len(candidates),
                "feasible_scored_candidates": len(feasible),
                "unscored_candidates": len(candidates) - len(feasible),
                "actual_status": actual_status,
                "actual_signal_id": actual_signal_id,
                "actual_pnl_usd": actual_pnl,
                "best_feasible_alternative_signal_id": best_signal_id,
                "best_feasible_alternative_pnl_usd": best_pnl,
                "counterfactual_minus_actual_usd": delta,
                "missed_usd": missed,
                "prevented_usd": prevented,
            }
        )

    scored = [row for row in episodes if row["actual_pnl_usd"] is not None]
    return {
        "schema_version": "paper_grouped_counterfactual_v1",
        "input_rows": len(unique) + duplicate_rows,
        "unique_signals": len(unique),
        "duplicate_rows_ignored": duplicate_rows,
        "episodes": episodes,
        "episodes_total": len(episodes),
        "episodes_scored": len(scored),
        "episodes_unscored": len(episodes) - len(scored),
        "actual_pnl_usd": round(
            sum(float(row["actual_pnl_usd"]) for row in scored), 8
        ),
        "best_feasible_alternative_pnl_usd": round(
            sum(float(row["best_feasible_alternative_pnl_usd"]) for row in scored),
            8,
        ),
        "missed_usd": round(sum(float(row["missed_usd"]) for row in scored), 8),
        "prevented_usd": round(
            sum(float(row["prevented_usd"]) for row in scored), 8
        ),
    }
