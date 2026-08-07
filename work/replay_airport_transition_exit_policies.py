#!/usr/bin/env python3
"""Causal, observation-only replay of Airport Transition exit policies.

The replay consumes append-only decision journals.  It never calls a market,
changes a position, or promotes a policy.  Individual fills and official
outcomes may be proven while the policy comparison remains NO_EVIDENCE until
it spans the configured number of independent station-local dates.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import tempfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping


POLICIES = (
    "hold_to_official",
    "first_executable_exit",
    "first_provisional_weather_adverse_exit",
    "stop_loss_10pct",
    "stop_loss_25pct",
    "take_profit_10pct",
    "partial_25_then_hold",
)


def _time(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _atomic_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with open(descriptor, "w", encoding="utf-8", closefd=True) as stream:
            json.dump(payload, stream, ensure_ascii=True, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
        Path(temporary).replace(path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _event_key(event: Mapping[str, Any]) -> str:
    return f"{str(event.get('icao') or '').upper()}|{event.get('local_date') or ''}"


def _candidate(event: Mapping[str, Any], token_id: str) -> Mapping[str, Any] | None:
    for row in event.get("strategy_candidates") or []:
        if isinstance(row, Mapping) and str(row.get("token_id") or "") == token_id:
            return row
    selected = event.get("single_monetary_shadow_selection")
    if isinstance(selected, Mapping) and str(selected.get("token_id") or "") == token_id:
        return selected
    return None


def _bucket_relation(
    value_c: Any, *, label: Any, unit: Any, rule: Any,
) -> str | None:
    if not str(unit or "").strip():
        return None
    try:
        value = float(value_c)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    market_unit = str(unit).upper()
    value_market = value * 9.0 / 5.0 + 32.0 if market_unit == "F" else value
    text = str(label or "").replace("°F", "").replace("°C", "").strip()
    try:
        if market_unit == "F" and "-" in text:
            low_text, high_text = text.split("-", 1)
            low, high = float(low_text), float(high_text)
            observed = math.floor(value_market + 0.5)
            return "below" if observed < low else "above" if observed > high else "contains"
        target = float(text)
        if str(rule or "") == "one_decimal_floor":
            observed_bucket, target_bucket = math.floor(value_market), math.floor(target)
        else:
            observed_bucket = math.floor(value_market + 0.5)
            target_bucket = math.floor(target + 0.5)
        return (
            "below" if observed_bucket < target_bucket
            else "above" if observed_bucket > target_bucket
            else "contains"
        )
    except (TypeError, ValueError):
        return None


def _official_win(episode: Mapping[str, Any], closeout: Mapping[str, Any]) -> bool | None:
    if closeout.get("status") != "PROVEN" or closeout.get("source_finalized") is not True:
        return None
    relation = _bucket_relation(
        closeout.get("official_daily_max_c"),
        label=episode.get("bucket_label"),
        unit=episode.get("market_unit") or closeout.get("market_temperature_unit"),
        rule=episode.get("bucket_rule") or closeout.get("bucket_rule"),
    )
    if relation is None:
        return None
    side = str(episode.get("side") or "").upper()
    if side == "YES":
        return relation == "contains"
    if side == "NO":
        return relation != "contains"
    return None


def _open_episode(
    event: Mapping[str, Any], action: Mapping[str, Any], sequence: int,
) -> dict[str, Any]:
    token = str(action.get("token_id") or action.get("bought_token_id") or "")
    candidate = _candidate(event, token) or {}
    economics = candidate.get("economics") or {}
    fill = economics.get("fill") or {}
    entry_cost = float(fill.get("cost_usd") or 0.0) + float(
        economics.get("entry_fee_usd") or 0.0
    )
    contract = candidate.get("monetary_shadow_contract") or {}
    return {
        "episode_id": hashlib.sha256(
            f"{_event_key(event)}|{token}|{sequence}".encode()
        ).hexdigest(),
        "exposure_key": _event_key(event),
        "token_id": token,
        "strategy": action.get("strategy") or candidate.get("strategy"),
        "side": candidate.get("side"),
        "bucket_label": candidate.get("bucket_label"),
        "bucket_rule": event.get("bucket_rule"),
        "market_unit": event.get("market_unit"),
        "entry_capture_utc": event.get("captured_at_utc"),
        "entry_decision_utc": event.get("decision_at_utc"),
        "entry_cost_usd": round(entry_cost, 8),
        "shares": float(fill.get("shares") or 0.0),
        "entry_status": economics.get("entry_status"),
        "entry_fully_filled": fill.get("fully_filled") is True,
        "entry_contract_status": contract.get("status"),
        "entry_contract_version": contract.get("contract_version"),
        "observations": [],
        "actual_actions": [],
    }


def _observation(event: Mapping[str, Any], episode: Mapping[str, Any]) -> dict[str, Any]:
    lifecycle = event.get("lifecycle_scenarios") or {}
    quick = lifecycle.get("quick_exit") or {}
    partial = lifecycle.get("partial_25_percent") or {}
    weather = event.get("weather") or {}
    operational = weather.get("operational_running_daily_max_c")
    if operational is None:
        operational = weather.get("hko_running_daily_max_c")
    relation = _bucket_relation(
        operational,
        label=episode.get("bucket_label"),
        unit=episode.get("market_unit"),
        rule=episode.get("bucket_rule"),
    )
    side = str(episode.get("side") or "").upper()
    provisional_adverse = (
        (side == "NO" and relation == "contains")
        or (side == "YES" and relation == "above")
    )
    return {
        "captured_at_utc": event.get("captured_at_utc"),
        "decision_at_utc": event.get("decision_at_utc"),
        "operational_running_daily_max_c": operational,
        "official_history_running_daily_max_c": weather.get(
            "official_history_running_daily_max_c"
        ),
        "source_integrity_code": (event.get("source_integrity") or {}).get("code"),
        "bucket_relation": relation,
        "provisional_weather_adverse": provisional_adverse,
        "quick_exit_status": quick.get("status"),
        "quick_exit_pnl_usd": quick.get("realized_pnl_usd"),
        "partial_25_status": partial.get("status"),
        "partial_25_net_proceeds_usd": partial.get("net_proceeds_usd"),
        "partial_25_shares_retained": partial.get("shares_retained"),
        "quote_freshness": lifecycle.get("quote_freshness"),
    }


def _first(rows: Iterable[Mapping[str, Any]], predicate) -> Mapping[str, Any] | None:
    return next((row for row in rows if predicate(row)), None)


def _journal_lines(path: Path) -> Iterable[str]:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        yield from stream


def _policy_receipt(
    episode: Mapping[str, Any], closeout: Mapping[str, Any] | None,
) -> dict[str, Any]:
    observations = episode.get("observations") or []
    executable = [
        row for row in observations
        if row.get("quick_exit_status") == "executable"
        and row.get("quick_exit_pnl_usd") is not None
    ]
    entry_cost = float(episode.get("entry_cost_usd") or 0.0)
    win = _official_win(episode, closeout or {})
    shares = float(episode.get("shares") or 0.0)
    hold_pnl = None if win is None else shares * (1.0 if win else 0.0) - entry_cost
    effective_unit = episode.get("market_unit") or (closeout or {}).get(
        "market_temperature_unit"
    )
    effective_rule = episode.get("bucket_rule") or (closeout or {}).get("bucket_rule")

    def weather_adverse(row: Mapping[str, Any]) -> bool:
        relation = _bucket_relation(
            row.get("operational_running_daily_max_c"),
            label=episode.get("bucket_label"),
            unit=effective_unit,
            rule=effective_rule,
        )
        side = str(episode.get("side") or "").upper()
        return (
            (side == "NO" and relation == "contains")
            or (side == "YES" and relation == "above")
        )

    selections = {
        "first_executable_exit": executable[0] if executable else None,
        "first_provisional_weather_adverse_exit": _first(
            executable, weather_adverse
        ),
        "stop_loss_10pct": _first(
            executable,
            lambda row: float(row["quick_exit_pnl_usd"]) <= -0.10 * entry_cost,
        ),
        "stop_loss_25pct": _first(
            executable,
            lambda row: float(row["quick_exit_pnl_usd"]) <= -0.25 * entry_cost,
        ),
        "take_profit_10pct": _first(
            executable,
            lambda row: float(row["quick_exit_pnl_usd"]) >= 0.10 * entry_cost,
        ),
    }
    policies: dict[str, Any] = {
        "hold_to_official": {
            "status": "PROVEN" if hold_pnl is not None else "NO_EVIDENCE",
            "pnl_usd": None if hold_pnl is None else round(hold_pnl, 8),
            "official_win": win,
        }
    }
    for name, selected in selections.items():
        fallback_to_official = selected is None and hold_pnl is not None
        policy_pnl = (
            float(selected["quick_exit_pnl_usd"])
            if selected is not None
            else hold_pnl
        )
        policies[name] = {
            "status": "PROVEN" if policy_pnl is not None else "NO_EVIDENCE",
            "pnl_usd": None if policy_pnl is None else round(policy_pnl, 8),
            "triggered_at_utc": None if not selected else selected.get("captured_at_utc"),
            "fallback_to_official": fallback_to_official,
        }

    partial = _first(
        observations,
        lambda row: row.get("partial_25_status") == "executable"
        and row.get("partial_25_net_proceeds_usd") is not None,
    )
    partial_pnl = hold_pnl
    partial_triggered = False
    if partial and win is not None:
        partial_triggered = True
        retained = float(partial.get("partial_25_shares_retained") or 0.0)
        retained_payout = retained * (1.0 if win else 0.0)
        partial_pnl = (
            float(partial["partial_25_net_proceeds_usd"])
            + retained_payout
            - entry_cost
        )
    policies["partial_25_then_hold"] = {
        "status": "PROVEN" if partial_pnl is not None else "NO_EVIDENCE",
        "pnl_usd": None if partial_pnl is None else round(partial_pnl, 8),
        "triggered_at_utc": None if not partial else partial.get("captured_at_utc"),
        "fallback_to_official": not partial_triggered and hold_pnl is not None,
    }
    best = max(executable, key=lambda row: float(row["quick_exit_pnl_usd"])) if executable else None
    return {
        "policies": policies,
        "diagnostic_hindsight_only": {
            "best_executable_exit_pnl_usd": None if not best else best.get(
                "quick_exit_pnl_usd"
            ),
            "best_executable_exit_at_utc": None if not best else best.get(
                "captured_at_utc"
            ),
            "decision_influence": False,
        },
    }


def build_report(
    journals: Iterable[Path], closeouts: Mapping[str, Any], *, required_days: int = 3,
    required_official_closures: int = 20,
) -> dict[str, Any]:
    episodes: list[dict[str, Any]] = []
    active: dict[str, dict[str, Any]] = {}
    record_ids: set[str] = set()
    sequence = 0
    for journal in sorted(journals):
        for line in _journal_lines(journal):
            try:
                record = json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            record_id = str(record.get("record_id") or "")
            if record_id and record_id in record_ids:
                continue
            if record_id:
                record_ids.add(record_id)
            events = {
                _event_key(event): event
                for event in record.get("events") or []
                if isinstance(event, Mapping)
            }
            for key, episode in list(active.items()):
                event = events.get(key)
                if event is not None:
                    episode["observations"].append(_observation(event, episode))
            for action in record.get("portfolio_actions") or []:
                if not isinstance(action, Mapping):
                    continue
                key = str(action.get("exposure_key") or "")
                kind = str(action.get("action") or "")
                event = events.get(key)
                if kind in {"REPLACE", "SETTLE", "CLOSE"} and key in active:
                    active[key]["actual_actions"].append(dict(action))
                    active[key]["actual_closed_by"] = kind
                    episodes.append(active.pop(key))
                if kind in {"OPEN", "REPLACE"} and event is not None:
                    if kind == "OPEN" and key in active:
                        active[key]["actual_actions"].append({
                            "action": "REOPEN_WITHOUT_CLOSE",
                            "reason": "later OPEN observed for the same exposure",
                        })
                        active[key]["actual_closed_by"] = "REOPEN_WITHOUT_CLOSE"
                        active[key]["cohort_integrity"] = "NO_EVIDENCE"
                        episodes.append(active.pop(key))
                    sequence += 1
                    open_action = dict(action)
                    if kind == "REPLACE":
                        open_action["token_id"] = action.get("bought_token_id")
                    active[key] = _open_episode(event, open_action, sequence)
    episodes.extend(active.values())

    scored: list[dict[str, Any]] = []
    for episode in episodes:
        closeout = closeouts.get(episode["exposure_key"])
        receipt = _policy_receipt(episode, closeout if isinstance(closeout, Mapping) else None)
        row = {key: value for key, value in episode.items() if key != "observations"}
        row["observation_count"] = len(episode.get("observations") or [])
        row.update(receipt)
        scored.append(row)

    by_exposure: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in scored:
        by_exposure[row["exposure_key"]].append(row)
    primary_cohort: list[dict[str, Any]] = []
    for rows in by_exposure.values():
        rows.sort(key=lambda row: _time(row.get("entry_capture_utc")) or datetime.min.replace(tzinfo=timezone.utc))
        primary = rows[0]
        primary["included_in_primary_cohort"] = True
        primary_cohort.append(primary)
        for row in rows[1:]:
            row["included_in_primary_cohort"] = False

    aggregates: dict[str, Any] = {}
    for policy in POLICIES:
        values = [
            float((row["policies"][policy]).get("pnl_usd"))
            for row in primary_cohort
            if (row["policies"][policy]).get("status") == "PROVEN"
        ]
        aggregates[policy] = {
            "cases": len(values),
            "pnl_usd": round(sum(values), 8),
            "wins": sum(value > 0 for value in values),
            "losses": sum(value < 0 for value in values),
        }
    officially_scored_rows = [
        row for row in primary_cohort
        if row["policies"]["hold_to_official"]["status"] == "PROVEN"
    ]
    independent_dates = sorted({
        row["exposure_key"].split("|", 1)[1] for row in officially_scored_rows
    })
    official_scored = sum(
        1 for _row in officially_scored_rows
    )
    matched_official_aggregates: dict[str, Any] = {}
    for policy in POLICIES:
        values = [
            float(row["policies"][policy]["pnl_usd"])
            for row in officially_scored_rows
            if row["policies"][policy]["status"] == "PROVEN"
        ]
        matched_official_aggregates[policy] = {
            "cases": len(values),
            "complete_matched_cohort": len(values) == official_scored,
            "pnl_usd": round(sum(values), 8),
            "wins": sum(value > 0 for value in values),
            "losses": sum(value < 0 for value in values),
        }
    historical_sample_gate_met = (
        official_scored >= required_official_closures
        and len(independent_dates) >= required_days
    )
    return {
        "schema_version": "airport_transition_exit_policy_replay_v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "NO_EVIDENCE",
        "reason": "historical diagnostic only; policy promotion requires a frozen forward cohort",
        "summary": {
            "episodes": len(scored),
            "primary_exposures": len(primary_cohort),
            "officially_scored": official_scored,
            "independent_dates": len(independent_dates),
            "required_independent_dates": required_days,
            "required_official_closures": required_official_closures,
            "historical_sample_gate_met": historical_sample_gate_met,
            "promotion_ready": False,
        },
        "policy_aggregates_scope": (
            "first_entry_per_station_date_historical_diagnostic_not_portfolio_pnl"
        ),
        "policy_aggregates": aggregates,
        "matched_official_policy_aggregates": matched_official_aggregates,
        "episodes": scored,
        "safety": {
            "decision_influence": False,
            "paper_only": True,
            "live_changed": False,
            "telegram_sent": False,
            "risk_changed": False,
            "orders_sent": False,
            "hindsight_best_exit_excluded_from_policy_comparison": True,
            "historical_results_cannot_promote_policy": True,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--journal", action="append", type=Path, required=True)
    parser.add_argument("--official-closeouts", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--required-independent-dates", type=int, default=3)
    parser.add_argument("--required-official-closures", type=int, default=20)
    args = parser.parse_args()
    board = json.loads(args.official_closeouts.read_text(encoding="utf-8"))
    report = build_report(
        args.journal,
        board.get("passports") or {},
        required_days=max(1, args.required_independent_dates),
        required_official_closures=max(1, args.required_official_closures),
    )
    _atomic_json(args.output, report)
    print(json.dumps({"status": report["status"], **report["summary"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
