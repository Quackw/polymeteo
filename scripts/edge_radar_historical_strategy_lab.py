#!/usr/bin/env python3
"""EDGE RADAR historical strategy lab.

This script is intentionally read-only for trading. It mines already collected
Polymeteo artifacts and turns them into strategy cards: what is proven, what is
shadow-only, and what still needs data before live exposure.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
OUTPUT_JSON = ANALYSIS_DIR / "edge_radar_historical_strategy_lab.json"
OUTPUT_MD = ANALYSIS_DIR / "edge_radar_historical_strategy_lab.md"
OUTPUT_CITY_CSV = ANALYSIS_DIR / "edge_radar_strategy_city_closeout.csv"

STRATEGY_SCOREBOARD_JSON = ANALYSIS_DIR / "polymeteo_2_0_strategy_scoreboard.json"
NO_AVOID_CLOSEOUT_JSON = ANALYSIS_DIR / "polymeteo_2_0_no_avoid_closeout.json"
YES_LR_REPLAY_JSON = ANALYSIS_DIR / "polymeteo_2_0_yes_lr_replay.json"
MICRO_LIVE_REPLAY_JSON = ANALYSIS_DIR / "polymeteo_2_0_micro_live_replay.json"
LIVE_TRADE_AUTOPSY_JSON = ANALYSIS_DIR / "live_trade_autopsy.json"
PREVIEW_GATE_HISTORY_CSV = ANALYSIS_DIR / "preview_gate_history.csv"
DRY_RUN_FEATURE_LOG = BASE_DIR / "data" / "dry_run_feature_log.jsonl"
DRY_RUN_SIGNAL_AUDIT = BASE_DIR / "data" / "dry_run_signal_audit.jsonl"
SHADOW_FIREHOSE = BASE_DIR / "data" / "shadow_learning_firehose.jsonl"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def safe_float(value: Any) -> Optional[float]:
    if value in (None, "", "—"):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def probability(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    if 1.0 < parsed <= 100.0:
        parsed /= 100.0
    if 0.0 <= parsed <= 1.0:
        return parsed
    return None


def parse_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"true", "yes", "1"}:
            return True
        if text in {"false", "no", "0"}:
            return False
    return None


def edge_to_pp(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return parsed * 100.0 if abs(parsed) <= 1.0 else parsed


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def iter_jsonl(path: Path) -> Iterable[dict[str, Any]]:
    if not path.exists():
        return
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                yield obj


def rows_from(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, Mapping) and isinstance(payload.get("rows"), list):
        return [row for row in payload["rows"] if isinstance(row, dict)]
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    return []


def normalize_bucket(value: Any) -> Optional[float]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return float(int(parsed)) if parsed == int(parsed) else round(parsed, 3)


def fmt_pct(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    return f"{parsed * 100:.1f}%" if abs(parsed) <= 1 else f"{parsed:.1f}%"


def closeout_key(row: Mapping[str, Any]) -> Optional[tuple[str, str, float]]:
    icao = str(row.get("icao") or "").upper()
    local_date = str(row.get("local_date") or row.get("target_local_date") or "")
    bucket = normalize_bucket(row.get("bucket_c") or row.get("strike_c") or row.get("contract_label"))
    if not icao or not local_date or bucket is None:
        return None
    return (icao, local_date, bucket)


def no_outcome_from_closeout(row: Mapping[str, Any]) -> Optional[str]:
    explicit = str(row.get("no_outcome") or "").strip()
    if explicit in {"NO_win_real", "NO_lose", "pending"}:
        return explicit
    settlement_yes = parse_bool(row.get("settlement_yes"))
    if settlement_yes is True:
        return "NO_lose"
    if settlement_yes is False:
        return "NO_win_real"
    return None


def closeout_map_from_no_avoid(payload: Mapping[str, Any]) -> dict[tuple[str, str, float], dict[str, Any]]:
    output: dict[tuple[str, str, float], dict[str, Any]] = {}
    for row in rows_from(payload):
        key = closeout_key(row)
        if key is None:
            continue
        outcome = no_outcome_from_closeout(row)
        if outcome:
            output[key] = {
                "outcome": outcome,
                "source_action": row.get("action"),
                "city": row.get("city"),
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "bucket_c": row.get("bucket_c"),
                "weather_fact_bucket_c": row.get("weather_fact_bucket_c"),
                "weather_fact_max_c": row.get("weather_fact_max_c"),
                "closeout_status": row.get("closeout_status"),
            }
    return output


def summarize_unique_strategy_candidates(
    candidates: Mapping[tuple[str, str, float], Any],
) -> dict[str, Any]:
    by_outcome: Counter[str] = Counter()
    by_city: dict[str, dict[str, Any]] = {}
    for key, value in candidates.items():
        if isinstance(value, Mapping):
            outcome = str(value.get("outcome") or "unjoined")
            icao = str(value.get("icao") or key[0])
            city = str(value.get("city") or icao)
        else:
            outcome = str(value or "unjoined")
            icao = key[0]
            city = icao
        by_outcome[outcome] += 1
        city_row = by_city.setdefault(
            icao,
            {
                "icao": icao,
                "city": city,
                "unique_candidates": 0,
                "closed": 0,
                "wins": 0,
                "losses": 0,
                "pending_or_unjoined": 0,
            },
        )
        city_row["unique_candidates"] += 1
        if outcome == "NO_win_real":
            city_row["closed"] += 1
            city_row["wins"] += 1
        elif outcome == "NO_lose":
            city_row["closed"] += 1
            city_row["losses"] += 1
        else:
            city_row["pending_or_unjoined"] += 1
    wins = by_outcome.get("NO_win_real", 0)
    losses = by_outcome.get("NO_lose", 0)
    closed = wins + losses
    city_rows = []
    for city_row in by_city.values():
        closed_city = city_row["closed"]
        city_row["win_rate"] = round(city_row["wins"] / closed_city, 4) if closed_city else None
        city_rows.append(city_row)
    city_rows.sort(
        key=lambda row: (
            -(row.get("closed") or 0),
            -(row.get("win_rate") or 0.0),
            -(row.get("unique_candidates") or 0),
        )
    )
    return {
        "unique_candidates": len(candidates),
        "closed": closed,
        "wins": wins,
        "losses": losses,
        "pending_or_unjoined": len(candidates) - closed,
        "win_rate": round(wins / closed, 4) if closed else None,
        "by_outcome": dict(by_outcome.most_common()),
        "by_city": city_rows,
    }


def readiness_for_card(
    *,
    code: str,
    side: str,
    signals: int,
    closed: int,
    win_rate: Optional[float],
    pnl_per_closed: Optional[float],
    data_quality: str = "ok",
) -> str:
    if data_quality == "blocked":
        return "blocked"
    if code == "avoid_bad_yes":
        if closed >= 50 and win_rate is not None and win_rate >= 0.65:
            return "filter_live_ready"
        return "filter_collect_more"
    if code in {"YES_LR_breakout", "convert_neg_risk"}:
        return "shadow_only"
    if side == "NO" and closed >= 25 and win_rate is not None and win_rate >= 0.65:
        if pnl_per_closed is None or pnl_per_closed > 0:
            return "micro_live_candidate"
    if signals >= 10:
        return "shadow_expand"
    return "collect_more"


def card_from_scoreboard_branch(branch: str, stats: Mapping[str, Any]) -> dict[str, Any]:
    closed = int(stats.get("closed") or 0)
    signals = int(stats.get("signals") or 0)
    win_rate = safe_float(stats.get("win_rate"))
    avg_pnl = safe_float(stats.get("avg_sanity_pnl_per_closed"))
    side = "NO" if branch == "no_tail_overpriced" else "FILTER" if branch == "avoid_bad_yes" else "YES"
    code = {
        "no_tail_overpriced": "NO_upper_neighbor_overpriced",
        "avoid_bad_yes": "avoid_bad_yes",
        "yes_next_bucket_breakout": "YES_LR_breakout",
        "yes_touched_bucket": "YES_touched_bucket",
    }.get(branch, branch)
    readiness = readiness_for_card(
        code=branch if branch == "avoid_bad_yes" else code,
        side=side,
        signals=signals,
        closed=closed,
        win_rate=win_rate,
        pnl_per_closed=avg_pnl,
    )
    return {
        "code": code,
        "source": "strategy_scoreboard",
        "side": side,
        "signals": signals,
        "closed": closed,
        "pending": int(stats.get("pending") or 0),
        "wins": int(stats.get("wins") or 0),
        "losses": int(stats.get("losses") or 0),
        "win_rate": win_rate,
        "avg_sanity_pnl_per_closed": avg_pnl,
        "top_cities": stats.get("top_cities") or [],
        "readiness": readiness,
        "note": stats.get("label") or branch,
    }


def mine_dry_run_features(path: Path, closeouts: Mapping[tuple[str, str, float], Mapping[str, Any]]) -> dict[str, Any]:
    counters: dict[str, Any] = {
        "rows": 0,
        "cheap_tail_no_candidates": 0,
        "boundary_trap_candidates": 0,
        "post_peak_decay_candidates": 0,
        "stale_favorite_candidates": 0,
        "cheap_tail_unique": {},
        "boundary_unique": {},
        "post_peak_unique": {},
        "by_city": Counter(),
        "cheap_tail_by_city": Counter(),
        "boundary_by_city": Counter(),
        "post_peak_by_city": Counter(),
    }
    for row in iter_jsonl(path):
        counters["rows"] += 1
        icao = str(row.get("icao") or "").upper() or "UNKNOWN"
        counters["by_city"][icao] += 1
        edge_pp = edge_to_pp(row.get("edge_pct"))
        market_prob = probability(row.get("market_prob"))
        candidate_key = closeout_key(row)
        closeout = closeouts.get(candidate_key) if candidate_key is not None else None
        candidate_meta = {
            "outcome": closeout.get("outcome") if closeout else "unjoined",
            "icao": icao,
            "city": row.get("city") or (closeout.get("city") if closeout else None) or icao,
            "local_date": row.get("target_local_date") or row.get("local_date"),
            "bucket_c": row.get("strike_c") or row.get("bucket_c") or row.get("contract_label"),
        }
        if edge_pp is not None and edge_pp <= -40.0 and market_prob is not None and 0.45 <= market_prob <= 0.99:
            counters["cheap_tail_no_candidates"] += 1
            counters["cheap_tail_by_city"][icao] += 1
            if candidate_key is not None:
                counters["cheap_tail_unique"].setdefault(candidate_key, candidate_meta)
        boundary_margin = safe_float(row.get("boundary_margin_c"))
        boundary_bucket = str(row.get("boundary_bucket") or "").lower()
        if (
            edge_pp is not None
            and edge_pp <= -20.0
            and boundary_margin is not None
            and abs(boundary_margin) <= 0.6
            and "boundary" in boundary_bucket
        ):
            counters["boundary_trap_candidates"] += 1
            counters["boundary_by_city"][icao] += 1
            if candidate_key is not None:
                counters["boundary_unique"].setdefault(candidate_key, candidate_meta)
        range_state = str(row.get("range_state") or "").upper()
        if edge_pp is not None and edge_pp <= -25.0 and range_state in {"PEAK_LOCKED", "ABOVE_RANGE", "TOPPING"}:
            counters["post_peak_decay_candidates"] += 1
            counters["post_peak_by_city"][icao] += 1
            if candidate_key is not None:
                counters["post_peak_unique"].setdefault(candidate_key, candidate_meta)
        gates = str(row.get("preview_blocking_gates") or "").lower()
        if edge_pp is not None and edge_pp <= -30.0 and "market_sanity" in gates:
            counters["stale_favorite_candidates"] += 1
    for key in ("by_city", "cheap_tail_by_city", "boundary_by_city", "post_peak_by_city"):
        counters[key] = [
            {"icao": icao, "rows": rows}
            for icao, rows in counters[key].most_common(12)
        ]
    counters["cheap_tail_closeout"] = summarize_unique_strategy_candidates(counters.pop("cheap_tail_unique"))
    counters["boundary_closeout"] = summarize_unique_strategy_candidates(counters.pop("boundary_unique"))
    counters["post_peak_closeout"] = summarize_unique_strategy_candidates(counters.pop("post_peak_unique"))
    return counters


def summarize_jsonl(path: Path) -> dict[str, Any]:
    rows = 0
    by_side: Counter[str] = Counter()
    by_class: Counter[str] = Counter()
    by_status: Counter[str] = Counter()
    first_ts = None
    last_ts = None
    for row in iter_jsonl(path):
        rows += 1
        ts = row.get("timestamp_utc") or row.get("generated_at_utc")
        if ts:
            first_ts = ts if first_ts is None or str(ts) < str(first_ts) else first_ts
            last_ts = ts if last_ts is None or str(ts) > str(last_ts) else last_ts
        by_side[str(row.get("side") or "UNKNOWN")] += 1
        by_class[str(row.get("learning_class") or row.get("decision") or "UNKNOWN")] += 1
        by_status[str(row.get("good_trade_status") or row.get("preview_status") or "UNKNOWN")] += 1
    return {
        "path": str(path),
        "rows": rows,
        "first_timestamp": first_ts,
        "last_timestamp": last_ts,
        "by_side": dict(by_side.most_common(12)),
        "by_class": dict(by_class.most_common(12)),
        "by_status": dict(by_status.most_common(12)),
    }


def summarize_preview_history(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "rows": 0}
    rows = 0
    by_decision: Counter[str] = Counter()
    by_verdict: Counter[str] = Counter()
    by_city: Counter[str] = Counter()
    max_abs_edge = 0.0
    first_ts = None
    last_ts = None
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            rows += 1
            ts = row.get("cycle_at_utc") or row.get("updated_at_utc")
            if ts:
                first_ts = ts if first_ts is None or ts < first_ts else first_ts
                last_ts = ts if last_ts is None or ts > last_ts else last_ts
            by_decision[str(row.get("decision") or "UNKNOWN")] += 1
            by_verdict[str(row.get("preview_verdict") or "UNKNOWN")] += 1
            by_city[str(row.get("icao") or "UNKNOWN")] += 1
            edge = edge_to_pp(row.get("edge_pct"))
            if edge is not None:
                max_abs_edge = max(max_abs_edge, abs(edge))
    return {
        "path": str(path),
        "rows": rows,
        "first_timestamp": first_ts,
        "last_timestamp": last_ts,
        "by_decision": dict(by_decision.most_common(12)),
        "by_verdict": dict(by_verdict.most_common(12)),
        "by_city": dict(by_city.most_common(12)),
        "max_abs_edge_pp": round(max_abs_edge, 3),
    }


def build_promotion_candidates(cards: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for card in cards:
        code = str(card.get("code") or "")
        for city in card.get("top_cities") or []:
            closed = int(city.get("closed") or 0)
            win_rate = safe_float(city.get("win_rate"))
            if win_rate is None:
                continue
            if code == "NO_upper_neighbor_overpriced" and closed >= 3 and win_rate >= 0.65:
                action = "keep_micro_live_candidate"
            elif code in {"cheap_tail_NO", "boundary_rounding_trap"} and closed >= 5 and win_rate >= 0.70:
                action = "shadow_priority_city_regime"
            else:
                continue
            candidates.append(
                {
                    "strategy": code,
                    "icao": city.get("icao"),
                    "city": city.get("city"),
                    "closed": closed,
                    "wins": city.get("wins") or 0,
                    "losses": city.get("losses") or 0,
                    "win_rate": win_rate,
                    "recommended_action": action,
                }
            )
    candidates.sort(
        key=lambda row: (
            0 if row["recommended_action"] == "keep_micro_live_candidate" else 1,
            -row["win_rate"],
            -row["closed"],
        )
    )
    return candidates


def build_payload() -> dict[str, Any]:
    scoreboard = read_json(STRATEGY_SCOREBOARD_JSON, {})
    no_avoid = read_json(NO_AVOID_CLOSEOUT_JSON, {})
    no_avoid_closeouts = closeout_map_from_no_avoid(no_avoid if isinstance(no_avoid, Mapping) else {})
    by_branch = ((scoreboard.get("summary") or {}).get("by_branch") or {}) if isinstance(scoreboard, Mapping) else {}
    cards = [card_from_scoreboard_branch(branch, stats) for branch, stats in by_branch.items()]

    dry_run_mining = mine_dry_run_features(DRY_RUN_FEATURE_LOG, no_avoid_closeouts)
    cheap_closeout = dry_run_mining["cheap_tail_closeout"]
    boundary_closeout = dry_run_mining["boundary_closeout"]
    post_peak_closeout = dry_run_mining["post_peak_closeout"]
    cards.extend(
        [
            {
                "code": "cheap_tail_NO",
                "source": "dry_run_feature_log",
                "side": "NO",
                "signals": cheap_closeout["unique_candidates"],
                "raw_rows": dry_run_mining["cheap_tail_no_candidates"],
                "closed": cheap_closeout["closed"],
                "wins": cheap_closeout["wins"],
                "losses": cheap_closeout["losses"],
                "win_rate": cheap_closeout["win_rate"],
                "readiness": readiness_for_card(
                    code="cheap_tail_NO",
                    side="NO",
                    signals=int(cheap_closeout["unique_candidates"]),
                    closed=int(cheap_closeout["closed"]),
                    win_rate=cheap_closeout["win_rate"],
                    pnl_per_closed=None,
                ),
                "top_cities": cheap_closeout["by_city"][:12],
                "raw_top_cities": dry_run_mining["cheap_tail_by_city"],
                "note": "Market YES probability is high while model edge is strongly negative.",
            },
            {
                "code": "boundary_rounding_trap",
                "source": "dry_run_feature_log",
                "side": "NO/FILTER",
                "signals": boundary_closeout["unique_candidates"],
                "raw_rows": dry_run_mining["boundary_trap_candidates"],
                "closed": boundary_closeout["closed"],
                "wins": boundary_closeout["wins"],
                "losses": boundary_closeout["losses"],
                "win_rate": boundary_closeout["win_rate"],
                "readiness": readiness_for_card(
                    code="boundary_rounding_trap",
                    side="NO",
                    signals=int(boundary_closeout["unique_candidates"]),
                    closed=int(boundary_closeout["closed"]),
                    win_rate=boundary_closeout["win_rate"],
                    pnl_per_closed=None,
                ),
                "top_cities": boundary_closeout["by_city"][:12],
                "raw_top_cities": dry_run_mining["boundary_by_city"],
                "note": "Near-boundary cases where exact bucket/rounding/finality can trap YES.",
            },
            {
                "code": "post_peak_decay_NO",
                "source": "dry_run_feature_log",
                "side": "NO",
                "signals": post_peak_closeout["unique_candidates"],
                "raw_rows": dry_run_mining["post_peak_decay_candidates"],
                "closed": post_peak_closeout["closed"],
                "wins": post_peak_closeout["wins"],
                "losses": post_peak_closeout["losses"],
                "win_rate": post_peak_closeout["win_rate"],
                "readiness": readiness_for_card(
                    code="post_peak_decay_NO",
                    side="NO",
                    signals=int(post_peak_closeout["unique_candidates"]),
                    closed=int(post_peak_closeout["closed"]),
                    win_rate=post_peak_closeout["win_rate"],
                    pnl_per_closed=None,
                ),
                "top_cities": post_peak_closeout["by_city"][:12],
                "raw_top_cities": dry_run_mining["post_peak_by_city"],
                "note": "Post-peak or peak-locked cases with negative edge against higher bucket.",
            },
            {
                "code": "stale_favorite_fade",
                "source": "dry_run_feature_log",
                "side": "NO/FILTER",
                "signals": dry_run_mining["stale_favorite_candidates"],
                "closed": 0,
                "win_rate": None,
                "readiness": "collect_more",
                "top_cities": [],
                "note": "Potential market sanity gate cases. Needs price path/favorite-change join.",
            },
            {
                "code": "market_lag_after_new_max",
                "source": "market_history_required",
                "side": "YES/NO",
                "signals": 0,
                "closed": 0,
                "win_rate": None,
                "readiness": "needs_market_path_join",
                "top_cities": [],
                "note": "Requires child-market price path around confirmed/pre-alert max changes.",
            },
            {
                "code": "convert_neg_risk",
                "source": "positions_required",
                "side": "PORTFOLIO",
                "signals": 0,
                "closed": 0,
                "win_rate": None,
                "readiness": "dry_run_only",
                "top_cities": [],
                "note": "Requires token balances plus event child-market topology. No live convert until dry-run math is verified.",
            },
        ]
    )

    yes_lr = read_json(YES_LR_REPLAY_JSON, {})
    micro = read_json(MICRO_LIVE_REPLAY_JSON, {})
    live_autopsy = read_json(LIVE_TRADE_AUTOPSY_JSON, {})

    priority = sorted(
        cards,
        key=lambda card: (
            {
                "micro_live_candidate": 0,
                "filter_live_ready": 1,
                "shadow_expand": 2,
                "shadow_only": 3,
                "collect_more": 4,
            }.get(str(card.get("readiness")), 9),
            -(safe_float(card.get("signals")) or 0),
        ),
    )
    promotion_candidates = build_promotion_candidates(cards)

    return {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "mode": "analysis_only_no_live_changes",
        "source_paths": {
            "strategy_scoreboard": str(STRATEGY_SCOREBOARD_JSON),
            "no_avoid_closeout": str(NO_AVOID_CLOSEOUT_JSON),
            "yes_lr_replay": str(YES_LR_REPLAY_JSON),
            "micro_live_replay": str(MICRO_LIVE_REPLAY_JSON),
            "live_trade_autopsy": str(LIVE_TRADE_AUTOPSY_JSON),
            "dry_run_feature_log": str(DRY_RUN_FEATURE_LOG),
            "dry_run_signal_audit": str(DRY_RUN_SIGNAL_AUDIT),
            "shadow_firehose": str(SHADOW_FIREHOSE),
            "preview_gate_history": str(PREVIEW_GATE_HISTORY_CSV),
        },
        "coverage": {
            "dry_run_feature_mining": dry_run_mining,
            "dry_run_signal_audit": summarize_jsonl(DRY_RUN_SIGNAL_AUDIT),
            "shadow_firehose": summarize_jsonl(SHADOW_FIREHOSE),
            "preview_gate_history": summarize_preview_history(PREVIEW_GATE_HISTORY_CSV),
        },
        "strategy_cards": cards,
        "priority": priority,
        "promotion_candidates": promotion_candidates,
        "reference_summaries": {
            "strategy_scoreboard": scoreboard.get("summary") if isinstance(scoreboard, Mapping) else {},
            "no_avoid_closeout": no_avoid.get("summary") if isinstance(no_avoid, Mapping) else {},
            "yes_lr_replay": yes_lr.get("summary") if isinstance(yes_lr, Mapping) else {},
            "micro_live_replay": micro.get("summary") if isinstance(micro, Mapping) else {},
            "live_trade_autopsy": live_autopsy.get("summary") if isinstance(live_autopsy, Mapping) else {},
        },
        "next_actions": [
            "Keep NO_upper_neighbor_overpriced as the only proven micro-live class.",
            "Do not promote broad cheap_tail_NO or boundary_rounding_trap yet; split them by city/regime first.",
            "Run shadow priority on high-signal city pockets such as Paris boundary/cheap-tail before any live promotion.",
            "Keep YES_LR_breakout in shadow until clean closed setups are positive by city/regime.",
            "Add price-path join for market_lag_after_new_max and stale_favorite_fade.",
            "Build convert_neg_risk dry-run only after token balances and child markets are validated.",
        ],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    lines = [
        "# EDGE RADAR Historical Strategy Lab",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        f"Mode: `{payload.get('mode')}`",
        "",
        "## Priority",
        "",
        "| Strategy | Side | Signals | Closed | Win rate | Readiness | Note |",
        "|---|---|---:|---:|---:|---|---|",
    ]
    for card in payload.get("priority") or []:
        lines.append(
            "| {code} | {side} | {signals} | {closed} | {win_rate} | {readiness} | {note} |".format(
                code=card.get("code"),
                side=card.get("side"),
                signals=card.get("signals") or 0,
                closed=card.get("closed") or 0,
                win_rate=fmt_pct(card.get("win_rate")),
                readiness=card.get("readiness"),
                note=str(card.get("note") or "").replace("|", "/"),
            )
        )
    lines.extend(["", "## City Closeout Leaders", ""])
    for code in ("cheap_tail_NO", "boundary_rounding_trap", "NO_upper_neighbor_overpriced"):
        card = next((item for item in payload.get("strategy_cards") or [] if item.get("code") == code), None)
        if not card:
            continue
        lines.extend(
            [
                f"### {code}",
                "",
                "| City | Unique | Closed | Wins | Losses | Win rate |",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        for city in (card.get("top_cities") or [])[:10]:
            lines.append(
                "| {city} / {icao} | {unique} | {closed} | {wins} | {losses} | {win_rate} |".format(
                    city=city.get("city") or "",
                    icao=city.get("icao") or "",
                    unique=city.get("unique_candidates") or city.get("signals") or 0,
                    closed=city.get("closed") or 0,
                    wins=city.get("wins") or 0,
                    losses=city.get("losses") or 0,
                    win_rate=fmt_pct(city.get("win_rate")),
                )
            )
        lines.append("")
    lines.extend(
        [
            "## Promotion Candidates",
            "",
            "| Strategy | City | Closed | Wins | Losses | Win rate | Action |",
            "|---|---|---:|---:|---:|---:|---|",
        ]
    )
    for row in payload.get("promotion_candidates") or []:
        lines.append(
            "| {strategy} | {city} / {icao} | {closed} | {wins} | {losses} | {win_rate} | {action} |".format(
                strategy=row.get("strategy"),
                city=row.get("city"),
                icao=row.get("icao"),
                closed=row.get("closed"),
                wins=row.get("wins"),
                losses=row.get("losses"),
                win_rate=fmt_pct(row.get("win_rate")),
                action=row.get("recommended_action"),
            )
        )
    lines.append("")
    coverage = payload.get("coverage") or {}
    dry = coverage.get("dry_run_feature_mining") or {}
    preview = coverage.get("preview_gate_history") or {}
    firehose = coverage.get("shadow_firehose") or {}
    lines.extend(
        [
            "",
            "## Coverage",
            "",
            f"- Dry-run feature rows: **{dry.get('rows', 0)}**",
            f"- Cheap-tail NO raw candidates: **{dry.get('cheap_tail_no_candidates', 0)}**",
            f"- Boundary trap raw candidates: **{dry.get('boundary_trap_candidates', 0)}**",
            f"- Post-peak decay raw candidates: **{dry.get('post_peak_decay_candidates', 0)}**",
            f"- Preview gate history rows: **{preview.get('rows', 0)}**",
            f"- Shadow firehose rows: **{firehose.get('rows', 0)}**",
            "",
            "## Next Actions",
            "",
        ]
    )
    for item in payload.get("next_actions") or []:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def write_city_csv(path: Path, payload: Mapping[str, Any]) -> None:
    rows: list[dict[str, Any]] = []
    for card in payload.get("strategy_cards") or []:
        for city in card.get("top_cities") or []:
            rows.append(
                {
                    "strategy": card.get("code"),
                    "readiness": card.get("readiness"),
                    "icao": city.get("icao"),
                    "city": city.get("city"),
                    "unique_candidates": city.get("unique_candidates") or city.get("signals") or "",
                    "closed": city.get("closed") or 0,
                    "wins": city.get("wins") or 0,
                    "losses": city.get("losses") or 0,
                    "pending_or_unjoined": city.get("pending_or_unjoined") or "",
                    "win_rate": city.get("win_rate"),
                }
            )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "strategy",
                "readiness",
                "icao",
                "city",
                "unique_candidates",
                "closed",
                "wins",
                "losses",
                "pending_or_unjoined",
                "win_rate",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    payload = build_payload()
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    write_city_csv(OUTPUT_CITY_CSV, payload)
    print(f"wrote {OUTPUT_JSON}")
    print(f"wrote {OUTPUT_MD}")
    print(f"wrote {OUTPUT_CITY_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
