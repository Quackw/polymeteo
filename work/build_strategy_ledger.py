#!/usr/bin/env python3
"""Unify paper strategy decisions without double-counting overlapping markets."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
LEGACY_B06_CONFIG = ROOT / "config" / "b06_legacy_retirement_v1.json"

# This is a measurement policy, not a trading policy. It makes the combined
# view reproducible when several research lanes observe the same token.
STRATEGY_PRIORITY = {
    # A delivered Telegram signal with a simulated entry fill is the most
    # concrete representation of an exposure observed by several lanes.
    "telegram_scout": 500,
    "b06_wu_only_lag": 420,
    "b06_wu_event_lag": 415,
    "b06_source_lag": 410,
    "source_lag": 400,
    "fact_confirmed_pair": 350,
    "causal_candidate": 300,
    "asia_fast_flip": 280,
    "us_false_leader_no": 270,
    "false_leader_reentry": 260,
    "trajectory_edge": 220,
    "cheap_exact_yes": 210,
    "three_bucket_ladder": 200,
}


def fnum(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "", "None") else None
    except (TypeError, ValueError):
        return None


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = path.with_name(path.name + ".incoming")
    incoming.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, path)


def exposure_key(date: Any, station: Any, token: Any, side: Any) -> str | None:
    if not date or not station or not token or not side:
        return None
    return "|".join((str(date), str(station), str(token), str(side).upper()))


def first(row: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if row.get(key) not in (None, ""):
            return row[key]
    return None


def individual_group(strategy: str, row: dict[str, Any], source: str) -> dict[str, Any] | None:
    side = str(first(row, "side", "direction") or "YES").upper()
    if side in {"UP", "DOWN"}:
        side = "YES"
    key = exposure_key(row.get("date"), first(row, "station", "icao"), row.get("token_id"), side)
    if key is None:
        return None
    entry = fnum(first(row, "entry_fill", "entry_fill_1usd", "entry_price"))
    realized = fnum(first(
        row, "realized_pnl_usd", "proven_exit_pnl_usd", "paper_realized_pnl_usd",
        "policy_pnl_usd", "tp25_pnl_usd", "tp_25_pnl_usd",
    ))
    latest = realized if realized is not None else fnum(first(
        row, "latest_pnl_usd", "latest_depth_pnl_usd", "latest_executable_pnl_usd",
        "marked_net_pnl_usd",
    ))
    peak = fnum(first(row, "max_pnl_usd", "peak_depth_pnl_usd", "max_executable_pnl_usd"))
    tp25 = bool(first(row, "tp_25_hit", "tp25_hit")) or "tp_25" in (row.get("tp_hits") or [])
    if tp25:
        fixed_tp = fnum(first(row, "tp25_pnl_usd", "tp_25_pnl_usd"))
        if fixed_tp is not None:
            latest = fixed_tp
        elif realized is None:
            # A price touch without a timestamped, depth-proven fill is not a
            # realized paper exit and must not float with the latest mark.
            latest = None
    strategy_key = str(first(row, "candidate_key", "signal_key", "case_key") or key)
    return {
        "trade_group_id": f"{strategy}|{strategy_key}",
        "strategy_id": strategy,
        "source_file": source,
        "date": row.get("date"),
        "station": first(row, "station", "icao"),
        "city": row.get("city"),
        "opened_at_utc": first(row, "opened_at_utc", "first_seen_at_utc", "evaluated_at_utc"),
        "closed_at_utc": first(
            row, "closed_at_utc", "settled_at_utc", "exit_at_utc",
            "tp25_exit_at_utc", "tp_25_exit_at_utc", "tp25_at_utc", "tp_25_at_utc",
        ),
        "status": ("TP_TOUCH_UNPROVEN" if tp25 and realized is None else row.get("status")) or row.get("action") or "OPEN",
        "entry_cash_usd": 1.0 if entry is not None else None,
        "entry_price": entry,
        "latest_policy_pnl_usd": latest,
        "peak_executable_pnl_usd": peak,
        "tp25_hit": tp25,
        "exposure_keys": [key],
        "bucket": first(row, "bucket", "candidate_bucket"),
        "side": side,
        "paper_only": True,
        "priority": STRATEGY_PRIORITY.get(strategy, 100),
    }


def fact_pair_group(row: dict[str, Any], source: str) -> dict[str, Any] | None:
    yes_token = row.get("yes_token_id")
    no_token = row.get("no_token_id")
    if not row.get("date") or not row.get("station") or not yes_token or not no_token:
        return None
    pnl = fnum(row.get("policy_pnl_usd"))
    if pnl is None:
        return None
    return {
        "trade_group_id": f"fact_confirmed_pair|{row.get('date')}|{row.get('station')}|{row.get('opened_at_utc')}",
        "strategy_id": "fact_confirmed_pair",
        "source_file": source,
        "date": row.get("date"), "station": row.get("station"), "city": row.get("city"),
        "opened_at_utc": row.get("opened_at_utc"),
        "closed_at_utc": first(row, "closed_at_utc", "settled_at_utc", "tp25_exit_at_utc", "tp_25_exit_at_utc"),
        "status": row.get("status") or "OPEN",
        "entry_cash_usd": fnum(row.get("entry_cost_usd")), "entry_price": fnum(row.get("pair_unit_cost")),
        "latest_policy_pnl_usd": pnl, "peak_executable_pnl_usd": fnum(row.get("max_exit_pnl_usd")),
        "tp25_hit": row.get("status") == "TP_PROVEN",
        "exposure_keys": [
            exposure_key(row.get("date"), row.get("station"), yes_token, "YES"),
            exposure_key(row.get("date"), row.get("station"), no_token, "NO"),
        ],
        "bucket": f"NO {row.get('base_bucket')} + YES {row.get('next_bucket')}",
        "side": "PAIR", "paper_only": True,
        "priority": STRATEGY_PRIORITY["fact_confirmed_pair"],
    }


def ladder_group(row: dict[str, Any], source: str) -> dict[str, Any] | None:
    exposures = [
        exposure_key(row.get("date"), row.get("station"), leg.get("token_id"), "YES")
        for leg in row.get("legs", []) if isinstance(leg, dict)
    ]
    exposures = [value for value in exposures if value]
    if not exposures:
        return None
    if row.get("settlement_status") == "SETTLED":
        latest = fnum(row.get("settlement_pnl_usd"))
    elif row.get("portfolio_tp25_hit"):
        latest = fnum(row.get("portfolio_tp25_pnl_usd"))
    else:
        latest = fnum(row.get("latest_portfolio_exit_pnl_usd"))
    return {
        "trade_group_id": f"three_bucket_ladder|{row.get('case_key')}",
        "strategy_id": "three_bucket_ladder",
        "source_file": source,
        "date": row.get("date"), "station": row.get("station"), "city": row.get("city"),
        "opened_at_utc": row.get("opened_at_utc"),
        "closed_at_utc": first(
            row, "closed_at_utc", "settled_at_utc", "portfolio_tp25_at_utc",
            "single_leg_cover_tp25_at_utc",
        ) if (row.get("settlement_status") == "SETTLED" or row.get("portfolio_tp25_hit")) else None,
        "status": row.get("status") or "OPEN",
        "entry_cash_usd": fnum(row.get("entry_total_cost_usd")), "entry_price": None,
        "latest_policy_pnl_usd": latest,
        "peak_executable_pnl_usd": fnum(row.get("peak_portfolio_exit_pnl_usd")),
        "tp25_hit": bool(row.get("portfolio_tp25_hit")), "exposure_keys": exposures,
        "bucket": "/".join(str(leg.get("bucket")) for leg in row.get("legs", [])),
        "side": "YES_LADDER", "paper_only": True,
    }


def b06_group(
    row: dict[str, Any], source: str, strategy: str = "b06_source_lag"
) -> dict[str, Any] | None:
    fill = row.get("entry_fill") if isinstance(row.get("entry_fill"), dict) else {}
    token = str(row.get("token_id") or "")
    side = str(row.get("side") or "YES").upper()
    key = exposure_key(row.get("date"), row.get("station"), token, side)
    if key is None or not fill.get("fully_filled") or not row.get("opened_at_utc"):
        return None
    exit_fill = row.get("tp25_exit_fill") if isinstance(row.get("tp25_exit_fill"), dict) else {}
    exit_proven = bool(
        row.get("status") == "closed_tp25_depth_proven"
        and row.get("tp25_exit_at_utc")
        and exit_fill.get("fully_filled")
        and fnum(row.get("realized_pnl_usd")) is not None
    )
    return {
        "trade_group_id": f"{strategy}|{first(row, 'signal_key', 'candidate_key')}",
        "strategy_id": strategy,
        "source_file": source,
        "date": row.get("date"), "station": row.get("station"), "city": row.get("city"),
        "opened_at_utc": row.get("opened_at_utc"),
        "closed_at_utc": row.get("tp25_exit_at_utc") if exit_proven else None,
        "status": row.get("status") or "OPEN",
        "entry_cash_usd": fnum(row.get("entry_total_cash_usd")) or fnum(fill.get("cost_usd")),
        "entry_price": fnum(fill.get("avg_price")),
        "latest_policy_pnl_usd": fnum(row.get("realized_pnl_usd")) if exit_proven else None,
        "peak_executable_pnl_usd": fnum(first(row, "best_executable_pnl_usd", "max_executable_pnl_usd")),
        "tp25_hit": exit_proven, "exposure_keys": [key],
        "bucket": first(row, "bucket", "invalidated_bucket"), "side": side, "paper_only": True,
        "priority": STRATEGY_PRIORITY[strategy],
        "causal_boundary_at_utc": first(
            row, "causal_boundary_at_utc", "wu_seen_at_utc", "evidence_available_at_utc"
        ),
        "exit_proven": exit_proven,
    }


def telegram_scout_group(row: dict[str, Any], source: str) -> dict[str, Any] | None:
    """Register delivered scout signals using only depth-proven executions."""
    if row.get("signal_fill_fully_filled") is not True:
        return None
    date = row.get("market_date")
    station = row.get("station")
    token = row.get("token_id")
    raw_side = str(row.get("side") or "").upper()
    side = "YES" if raw_side in {"YES", "BUY YES"} else "NO" if raw_side in {"NO", "BUY NO"} else ""
    key = exposure_key(date, station, token, side)
    opened_at = row.get("sent_at_utc")
    entry_price = fnum(first(row, "signal_fill_avg_price", "entry_price_used"))
    entry_cash = fnum(row.get("signal_fill_cost_usd"))
    if key is None or not opened_at or entry_price is None or entry_cash is None:
        return None

    status = str(row.get("status") or "OPEN")
    exit_proven = bool(
        status.startswith("closed_")
        and row.get("exit_depth_proven") is True
        and row.get("exit_fill_fully_filled") is True
        and row.get("exit_book_captured_at_utc")
        and fnum(row.get("pnl_per_1usd")) is not None
    )
    realized = round(fnum(row.get("pnl_per_1usd")) * entry_cash, 8) if exit_proven else None
    alert_key = str(row.get("alert_key") or key)
    return {
        "trade_group_id": f"telegram_scout|{alert_key}",
        "strategy_id": "telegram_scout",
        "source_file": source,
        "date": date,
        "station": station,
        "city": row.get("city"),
        "opened_at_utc": opened_at,
        "closed_at_utc": row.get("exit_book_captured_at_utc") if exit_proven else None,
        "status": status,
        "entry_cash_usd": entry_cash,
        "entry_price": entry_price,
        "latest_policy_pnl_usd": realized,
        "peak_executable_pnl_usd": None,
        "tp25_hit": exit_proven and status == "closed_take_profit_depth_proven",
        "exposure_keys": [key],
        "bucket": row.get("bucket"),
        "side": side,
        "paper_only": True,
        "priority": STRATEGY_PRIORITY["telegram_scout"],
        "exit_proven": exit_proven,
        "proof_quality": row.get("proof_quality"),
    }


def load_rows(path: Path) -> list[dict[str, Any]]:
    rows = read_json(path).get("rows", [])
    return [row for row in rows if isinstance(row, dict)]


def canonical_sha256(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def load_legacy_b06_sources(
    out: Path, date: str, config_path: Path = LEGACY_B06_CONFIG,
) -> list[tuple[str, str, list[dict[str, Any]]]] | None:
    """Return sealed B06 rows, or None when retirement is not configured.

    A configured-but-missing receipt is a hard failure.  Falling back to live
    B06 producers after the retirement boundary would silently reopen the old
    experiment and make historical PnL mutable again.
    """
    if not config_path.exists():
        return None
    config = read_json(config_path)
    if config.get("schema_version") != "b06_legacy_retirement_v1":
        raise ValueError("B06 retirement config schema mismatch")
    relative = Path(str(config.get("receipt_relative_path") or ""))
    if not relative.parts or relative.is_absolute() or ".." in relative.parts:
        raise ValueError("B06 receipt path is unsafe")
    path = out / relative
    if not path.exists():
        if config.get("receipt_required") is True:
            raise FileNotFoundError(f"required B06 legacy receipt missing: {path}")
        return None
    receipt = read_json(path)
    if receipt.get("schema_version") != "b06_legacy_receipt_v1":
        raise ValueError("B06 legacy receipt schema mismatch")
    if receipt.get("generation_id") != config.get("generation_id"):
        raise ValueError("B06 legacy receipt generation mismatch")
    sources = receipt.get("sources")
    if not isinstance(sources, list):
        raise ValueError("B06 legacy receipt sources missing")
    body = {
        key: value for key, value in receipt.items()
        if key not in {"receipt_payload_sha256", "sealed_at_utc"}
    }
    if canonical_sha256(body) != receipt.get("receipt_payload_sha256"):
        raise ValueError("B06 legacy receipt payload hash mismatch")
    result: list[tuple[str, str, list[dict[str, Any]]]] = []
    for source in sources:
        if not isinstance(source, dict) or source.get("date") != date:
            continue
        rows = [dict(row) for row in source.get("rows", []) if isinstance(row, dict)]
        if canonical_sha256(rows) != source.get("rows_sha256"):
            raise ValueError("B06 legacy receipt rows hash mismatch")
        result.append((
            str(source.get("cohort") or ""),
            str(source.get("source_file") or ""),
            rows,
        ))
    return result


def collect(
    out: Path, date: str, legacy_b06_config: Path | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    sources = [
        ("causal_candidate", f"weather_causal_candidates_{date}.json", None),
        ("source_lag", f"weather_source_lag_causal_{date}.json", None),
        ("cheap_exact_yes", f"weather_cheap_exact_yes_cohort_{date}.json", None),
        ("low_entry_discovery", "LOW_ENTRY_RADAR.json", "watch"),
        ("trajectory_edge", "TRAJECTORY_EDGE_RADAR.json", None),
        ("asia_fast_flip", f"asia_fast_flip_radar_{date}.json", "shadow_permission"),
        ("us_false_leader_no", f"us_false_leader_no_radar_{date}.json", "shadow_permission"),
        ("false_leader_reentry", f"false_leader_reentry_cohort_{date}.json", None),
        ("blocked_control", f"blocked_candidate_journal_{date}.json", "watch"),
    ]
    groups: list[dict[str, Any]] = []
    watches: list[dict[str, Any]] = []
    telegram_name = "weather_telegram_paper_pnl.json"
    for row in load_rows(out / telegram_name):
        if row.get("market_date") != date:
            continue
        group = telegram_scout_group(row, telegram_name)
        if group:
            groups.append(group)
    for strategy, name, gate in sources:
        for row in load_rows(out / name):
            if gate == "watch":
                watches.append({
                    "strategy_id": strategy, "source_file": name,
                    "candidate_key": first(row, "candidate_key", "signal_key"),
                    "date": row.get("date"), "station": row.get("station"), "city": row.get("city"),
                    "bucket": row.get("bucket"), "side": row.get("side"), "action": row.get("action"),
                })
                continue
            if gate == "shadow_permission" and row.get("shadow_permission") != "SHADOW_ENTRY":
                watches.append({
                    "strategy_id": strategy, "source_file": name,
                    "candidate_key": first(row, "candidate_key", "signal_key"),
                    "date": row.get("date"), "station": row.get("station"), "city": row.get("city"),
                    "bucket": first(row, "bucket", "candidate_bucket"), "side": first(row, "side", "direction"),
                    "action": row.get("shadow_permission") or "WATCH_ONLY",
                })
                continue
            group = individual_group(strategy, row, name)
            if group:
                groups.append(group)
    for row in load_rows(out / "fact_confirmed_pair_replay.json"):
        if row.get("date") == date:
            group = fact_pair_group(row, "fact_confirmed_pair_replay.json")
            if group:
                groups.append(group)
    retirement_config = legacy_b06_config
    if retirement_config is None and out.resolve() == OUT.resolve():
        retirement_config = LEGACY_B06_CONFIG
    legacy_sources = (
        load_legacy_b06_sources(out, date, retirement_config)
        if retirement_config is not None else None
    )
    if legacy_sources is None:
        legacy_sources = [
            ("b06_source_lag", f"b06_source_lag_recovery_{date}.json", load_rows(out / f"b06_source_lag_recovery_{date}.json")),
            ("b06_wu_only_lag", f"wu_only_lag_shadow_{date}.json", load_rows(out / f"wu_only_lag_shadow_{date}.json")),
        ]
    for cohort, source_name, rows in legacy_sources:
        strategy = "b06_wu_only_lag" if cohort == "b06_wu_only_lag" else "b06_source_lag"
        for row in rows:
            group = b06_group(row, source_name, strategy)
            if group:
                groups.append(group)
    event_name = f"wu_event_lag_shadow_{date}.json"
    for row in load_rows(out / event_name):
        if row.get("evidence_invalidated") or str(row.get("status") or "").startswith("invalidated_"):
            continue
        group = b06_group(row, event_name, "b06_wu_event_lag")
        if group:
            groups.append(group)
    ladder_name = "THREE_BUCKET_LADDER.json"
    for row in load_rows(out / ladder_name):
        group = ladder_group(row, ladder_name)
        if group:
            groups.append(group)
    unique = {row["trade_group_id"]: row for row in groups}
    return sorted(unique.values(), key=lambda row: (str(row.get("opened_at_utc")), row["trade_group_id"])), watches


def build(out: Path, date: str) -> dict[str, Any]:
    groups, watches = collect(out, date)
    opportunities: dict[str, dict[str, Any]] = {}
    for group in groups:
        for key in group["exposure_keys"]:
            item = opportunities.setdefault(key, {
                "exposure_key": key, "date": group["date"], "station": group["station"],
                "city": group["city"], "strategy_ids": [], "trade_group_ids": [],
            })
            item["strategy_ids"].append(group["strategy_id"])
            item["trade_group_ids"].append(group["trade_group_id"])
    for item in opportunities.values():
        item["strategy_ids"] = sorted(set(item["strategy_ids"]))
        item["trade_group_ids"] = sorted(set(item["trade_group_ids"]))
        item["overlap"] = len(item["strategy_ids"]) > 1

    by_strategy: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for group in groups:
        by_strategy[group["strategy_id"]].append(group)

    # Resolve overlaps using only predeclared strategy priority. The PnL value
    # is never consulted, so a lucky outcome cannot select its own strategy.
    remaining = list(groups)
    selected: list[dict[str, Any]] = []
    exclusions: list[dict[str, Any]] = []
    while remaining:
        component = [remaining.pop(0)]
        keys = set(component[0]["exposure_keys"])
        changed = True
        while changed:
            changed = False
            keep = []
            for candidate in remaining:
                if keys.intersection(candidate["exposure_keys"]):
                    component.append(candidate)
                    keys.update(candidate["exposure_keys"])
                    changed = True
                else:
                    keep.append(candidate)
            remaining = keep
        choice = sorted(
            component,
            key=lambda row: (-int(row.get("priority") or 0), str(row.get("opened_at_utc") or ""), row["trade_group_id"]),
        )[0]
        selected.append(choice)
        for candidate in component:
            if candidate is not choice:
                exclusions.append({
                    "excluded_trade_group_id": candidate["trade_group_id"],
                    "selected_trade_group_id": choice["trade_group_id"],
                    "excluded_strategy_id": candidate["strategy_id"],
                    "selected_strategy_id": choice["strategy_id"],
                    "shared_exposure_keys": sorted(set(candidate["exposure_keys"]).intersection(choice["exposure_keys"])),
                    "reason": "shared_token_predeclared_priority",
                })

    selected_marks = [fnum(row.get("latest_policy_pnl_usd")) for row in selected]
    all_selected_marked = bool(selected_marks) and all(value is not None for value in selected_marks)
    combined_marks = [value for value in selected_marks if value is not None]
    combined_pnl = round(sum(combined_marks), 6) if all_selected_marked else None
    combined_without_best = (
        round(combined_pnl - max(combined_marks), 6)
        if combined_pnl is not None and combined_marks else None
    )
    combined_summary = {
        "selected_trade_groups": len(selected),
        "marked_selected_trade_groups": len(combined_marks),
        "excluded_overlapping_trade_groups": len(exclusions),
        "unique_market_exposures": len({key for row in selected for key in row["exposure_keys"]}),
        "combined_system_pnl_usd": combined_pnl,
        "combined_system_pnl_without_best_usd": combined_without_best,
        "basis": (
            "sum of one group per connected token exposure; predeclared priority; "
            "reported only when every selected group has an executable/settlement mark"
        ),
    }
    strategy_summary = {}
    for strategy, rows in sorted(by_strategy.items()):
        marks = [fnum(row.get("latest_policy_pnl_usd")) for row in rows]
        marks = [value for value in marks if value is not None]
        strategy_summary[strategy] = {
            "paper_trade_groups": len(rows),
            "unique_exposures": len({key for row in rows for key in row["exposure_keys"]}),
            "marked_trade_groups": len(marks),
            "latest_policy_pnl_usd": round(sum(marks), 6),
            "tp25_hits": sum(bool(row.get("tp25_hit")) for row in rows),
        }
    overlap_count = sum(bool(item["overlap"]) for item in opportunities.values())
    return {
        "summary": {
            "schema_version": "strategy_ledger_v1", "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "date": date, "paper_trade_groups": len(groups), "unique_market_exposures": len(opportunities),
            "overlapping_market_exposures": overlap_count, "watch_only_decisions": len(watches),
            "combined_system_pnl_usd": combined_summary["combined_system_pnl_usd"],
            "combined_system_pnl_without_best_usd": combined_summary["combined_system_pnl_without_best_usd"],
            "combined_pnl_status": "COMPUTED_OVERLAP_FREE" if exclusions else "COMPUTED_NO_OVERLAP",
            "combined_pnl_basis": combined_summary["basis"],
            "selected_trade_groups": combined_summary["selected_trade_groups"],
            "excluded_overlapping_trade_groups": combined_summary["excluded_overlapping_trade_groups"],
            "strategy_summary": strategy_summary,
            "safety": "measurement only; no strategy, Telegram, live, risk, or order changes",
        },
        "trade_groups": groups,
        "combined_trade_groups": selected,
        "overlap_exclusions": exclusions,
        "opportunities": sorted(opportunities.values(), key=lambda row: row["exposure_key"]),
        "watch_only": watches,
    }


def fingerprint(value: dict[str, Any]) -> str:
    stable = {key: value.get(key) for key in (
        "trade_group_id", "status", "closed_at_utc", "latest_policy_pnl_usd",
        "peak_executable_pnl_usd", "tp25_hit", "exposure_keys"
    )}
    return hashlib.sha256(json.dumps(stable, sort_keys=True).encode()).hexdigest()


def write(out: Path, payload: dict[str, Any]) -> None:
    state_path = out / "strategy_ledger_state.json"
    previous = read_json(state_path).get("fingerprints", {})
    current = {row["trade_group_id"]: fingerprint(row) for row in payload["trade_groups"]}
    changed = [row for row in payload["trade_groups"] if previous.get(row["trade_group_id"]) != current[row["trade_group_id"]]]
    atomic_json(out / "STRATEGY_LEDGER.json", payload)
    atomic_json(state_path, {"schema_version": 1, "fingerprints": current, "updated_at_utc": payload["summary"]["generated_at_utc"]})
    if changed:
        with (out / "strategy_ledger_events.jsonl").open("a", encoding="utf-8") as handle:
            for row in changed:
                event = {
                    "event": "POSITION_OPENED" if row["trade_group_id"] not in previous else "POSITION_UPDATED",
                    "recorded_at_utc": payload["summary"]["generated_at_utc"], "trade_group": row,
                }
                handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")

    fields = ["trade_group_id", "strategy_id", "date", "station", "city", "bucket", "side", "status", "entry_cash_usd", "latest_policy_pnl_usd", "peak_executable_pnl_usd", "tp25_hit"]
    with (out / "STRATEGY_LEDGER.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader()
        writer.writerows({key: row.get(key) for key in fields} for row in payload["trade_groups"])
    summary = payload["summary"]
    lines = [
        "# Strategy Ledger", "", f"- paper trade groups: `{summary['paper_trade_groups']}`",
        f"- unique market exposures: `{summary['unique_market_exposures']}`",
        f"- overlapping exposures: `{summary['overlapping_market_exposures']}`",
        f"- combined PnL: `${summary['combined_system_pnl_usd']}` (overlap-free by predeclared priority)",
        f"- combined PnL without best: `${summary['combined_system_pnl_without_best_usd']}`", "",
        "| Strategy | Trades | Exposures | TP25 | Marked PnL |", "|---|---:|---:|---:|---:|",
    ]
    for strategy, row in summary["strategy_summary"].items():
        lines.append(f"| {strategy} | {row['paper_trade_groups']} | {row['unique_exposures']} | {row['tp25_hits']} | {row['latest_policy_pnl_usd']} |")
    (out / "STRATEGY_LEDGER.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    parser.add_argument("--outputs", type=Path, default=OUT)
    args = parser.parse_args()
    payload = build(args.outputs, args.date)
    write(args.outputs, payload)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
