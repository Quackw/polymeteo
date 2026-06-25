"""Persistent history helpers for weather brain paper simulator.

History helpers accumulate already-computed paper rows across snapshot rebuilds.
They do not assign permissions, change gates, publish Telegram, place orders,
or touch live/risk state.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

from scripts.weather_brain_paper_trade_io import bucket_int, now_utc, safe_float


def paper_case_key(row: Mapping[str, Any]) -> tuple[str, str, str, str, int | None]:
    return (
        str(row.get("icao") or "").strip().upper(),
        str(row.get("local_date") or "").strip(),
        str(row.get("strategy") or "").strip(),
        str(row.get("side") or "").strip().upper(),
        bucket_int(row.get("strategy_bucket")),
    )


def paper_case_key_text(row: Mapping[str, Any]) -> str:
    return "|".join("" if item is None else str(item) for item in paper_case_key(row))


def read_history_payload(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"rows": []}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"rows": []}
    return payload if isinstance(payload, dict) else {"rows": []}


def merge_seen_values(previous: Mapping[str, Any], current: Mapping[str, Any], key: str) -> list[str]:
    seen = set()
    for value in previous.get(key) or []:
        if str(value):
            seen.add(str(value))
    value = current.get(key)
    if value not in (None, ""):
        seen.add(str(value))
    return sorted(seen)


def has_closed_outcome(row: Mapping[str, Any]) -> bool:
    return str(row.get("paper_outcome") or "") in {"paper_win", "paper_loss"}


def merge_history_rows(
    *,
    current_rows: list[Mapping[str, Any]],
    previous_rows: list[Mapping[str, Any]],
    generated_at_utc: str,
) -> list[dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    for row in previous_rows:
        if not isinstance(row, Mapping):
            continue
        key = str(row.get("paper_case_history_key") or paper_case_key_text(row))
        if key:
            by_key[key] = dict(row)

    for current in current_rows:
        key = paper_case_key_text(current)
        previous = by_key.get(key, {})
        merged = dict(current)
        first_seen = previous.get("first_seen_at_utc") or generated_at_utc
        seen_count = int(safe_float(previous.get("history_seen_count"), 0) or 0) + 1
        permissions_seen = merge_seen_values(previous, current, "paper_permissions_seen_history")
        outcomes_seen = merge_seen_values(previous, current, "paper_outcomes_seen_history")

        current_permission = str(current.get("paper_permission") or "")
        current_outcome = str(current.get("paper_outcome") or "")
        if current_permission:
            permissions_seen = sorted(set(permissions_seen) | {current_permission})
        if current_outcome:
            outcomes_seen = sorted(set(outcomes_seen) | {current_outcome})

        previous_closed = bool(previous.get("ever_closed"))
        current_closed = has_closed_outcome(current)
        if current_closed:
            historical_outcome = current.get("paper_outcome")
            historical_win = current.get("paper_win")
            historical_pnl = current.get("paper_pnl_usd")
            historical_truth = current.get("truth_bucket")
            historical_closed_at = generated_at_utc
        else:
            historical_outcome = previous.get("historical_paper_outcome")
            historical_win = previous.get("historical_paper_win")
            historical_pnl = previous.get("historical_paper_pnl_usd")
            historical_truth = previous.get("historical_truth_bucket")
            historical_closed_at = previous.get("historical_closed_at_utc")

        merged.update(
            {
                "paper_case_history_key": key,
                "first_seen_at_utc": first_seen,
                "last_seen_at_utc": generated_at_utc,
                "history_seen_count": seen_count,
                "current_paper_permission": current_permission,
                "current_paper_outcome": current_outcome,
                "paper_permissions_seen_history": permissions_seen,
                "paper_outcomes_seen_history": outcomes_seen,
                "ever_strict_supported": previous.get("ever_strict_supported") is True or current_permission == "paper_sim_weather_supported",
                "ever_soft_supported": previous.get("ever_soft_supported") is True or current_permission == "paper_sim_weather_supported_soft",
                "ever_trial_supported": previous.get("ever_trial_supported") is True or current_permission == "paper_trial_weather_supported",
                "ever_observation_candidate": previous.get("ever_observation_candidate") is True
                or current_permission == "paper_observation_candidate",
                "ever_simulated": previous.get("ever_simulated") is True
                or current_permission
                in {
                    "paper_sim_weather_supported",
                    "paper_sim_weather_supported_soft",
                    "paper_trial_weather_supported",
                    "paper_observation_candidate",
                },
                "ever_closed": previous_closed or current_closed,
                "historical_paper_outcome": historical_outcome,
                "historical_paper_win": historical_win,
                "historical_paper_pnl_usd": historical_pnl,
                "historical_truth_bucket": historical_truth,
                "historical_closed_at_utc": historical_closed_at,
            }
        )
        by_key[key] = merged

    return sorted(
        by_key.values(),
        key=lambda row: (
            str(row.get("local_date") or ""),
            str(row.get("icao") or ""),
            str(row.get("strategy") or ""),
            str(row.get("side") or ""),
            str(row.get("strategy_bucket") or ""),
        ),
    )


def summarize_history(history_rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    closed = [row for row in history_rows if row.get("ever_closed") is True]
    strict = [row for row in history_rows if row.get("ever_strict_supported") is True]
    soft = [row for row in history_rows if row.get("ever_soft_supported") is True]
    trial = [row for row in history_rows if row.get("ever_trial_supported") is True]
    observation = [row for row in history_rows if row.get("ever_observation_candidate") is True]
    strict_closed = [row for row in strict if row.get("ever_closed") is True]
    soft_closed = [row for row in soft if row.get("ever_closed") is True]
    trial_closed = [row for row in trial if row.get("ever_closed") is True]
    observation_closed = [row for row in observation if row.get("ever_closed") is True]

    def perf(rows_in: list[Mapping[str, Any]]) -> dict[str, Any]:
        wins = sum(1 for row in rows_in if row.get("historical_paper_win") is True)
        losses = sum(1 for row in rows_in if row.get("historical_paper_win") is False)
        pnl = round(sum(safe_float(row.get("historical_paper_pnl_usd"), 0.0) or 0.0 for row in rows_in), 4)
        return {
            "closed_rows": len(rows_in),
            "wins": wins,
            "losses": losses,
            "win_rate": round(wins / len(rows_in), 4) if rows_in else None,
            "pnl_usd": pnl,
        }

    return {
        "history_rows": len(history_rows),
        "history_ever_simulated_rows": sum(1 for row in history_rows if row.get("ever_simulated") is True),
        "history_ever_strict_supported_rows": len(strict),
        "history_ever_soft_supported_rows": len(soft),
        "history_ever_trial_supported_rows": len(trial),
        "history_ever_observation_candidate_rows": len(observation),
        "history_ever_closed_rows": len(closed),
        "history_strict_performance": perf(strict_closed),
        "history_soft_performance": perf(soft_closed),
        "history_trial_performance": perf(trial_closed),
        "history_observation_performance": perf(observation_closed),
        "history_by_current_permission": dict(Counter(str(row.get("current_paper_permission")) for row in history_rows)),
        "history_by_permission_seen": dict(
            Counter(
                permission
                for row in history_rows
                for permission in (row.get("paper_permissions_seen_history") or [])
            )
        ),
    }


def build_history_payload(
    current_payload: Mapping[str, Any],
    previous_payload: Mapping[str, Any] | None = None,
    *,
    output_json: Path | None = None,
    history_json: Path | None = None,
) -> dict[str, Any]:
    generated = str(current_payload.get("generated_at_utc") or now_utc())
    current_rows = [row for row in current_payload.get("rows") or [] if isinstance(row, Mapping)]
    previous_rows = [row for row in (previous_payload or {}).get("rows") or [] if isinstance(row, Mapping)]
    history_rows = merge_history_rows(
        current_rows=current_rows,
        previous_rows=previous_rows,
        generated_at_utc=generated,
    )
    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_brain_paper_trade_simulator_history",
        "read_only": True,
        "paper_only": True,
        "summary": summarize_history(history_rows),
        "rows": history_rows,
        "source_paths": {
            "current_snapshot": str(output_json or ""),
            "previous_history": str(history_json or ""),
        },
    }
