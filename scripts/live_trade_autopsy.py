#!/usr/bin/env python3
"""Autopsy live/micro trade outcomes into repeatable no-go lessons."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Optional, Sequence, Tuple


BASE_DIR = Path(__file__).resolve().parents[1]
ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
MICRO_LIVE_REPLAY_JSON = ANALYSIS_DIR / "polymeteo_2_0_micro_live_replay.json"
OUTPUT_JSON = ANALYSIS_DIR / "live_trade_autopsy.json"
OUTPUT_MD = ANALYSIS_DIR / "live_trade_autopsy.md"
ACCOUNT_POSITION_IMPORT_JSON = ANALYSIS_DIR / "polymarket_account_positions_import.json"
MANUAL_POSITION_SNAPSHOT_GLOB = "manual_position_snapshot_*.json"

LOSS_OUTCOMES = {"NO_lose", "YES_lose"}
WIN_OUTCOMES = {"NO_win", "NO_win_real", "YES_win"}
OPEN_OUTCOMES = {"pending", "missing_closeout"}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def parse_local_date(value: Any) -> Optional[datetime.date]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        return None


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def latest_manual_position_snapshot(analysis_dir: Path = ANALYSIS_DIR) -> Optional[Path]:
    snapshots = sorted(analysis_dir.glob(MANUAL_POSITION_SNAPSHOT_GLOB))
    return snapshots[-1] if snapshots else None


def latest_account_position_snapshot(analysis_dir: Path = ANALYSIS_DIR) -> Optional[Path]:
    account_import = analysis_dir / ACCOUNT_POSITION_IMPORT_JSON.name
    payload = read_json(account_import, {})
    if (
        isinstance(payload, Mapping)
        and payload.get("status") in {"ok", "partial"}
        and isinstance(payload.get("positions"), list)
    ):
        return account_import
    return latest_manual_position_snapshot(analysis_dir)


def account_positions_from_snapshot(snapshot_payload: Mapping[str, Any]) -> List[Dict[str, Any]]:
    positions = snapshot_payload.get("positions")
    if not isinstance(positions, list):
        return []
    rows: List[Dict[str, Any]] = []
    for pos in positions:
        if not isinstance(pos, Mapping):
            continue
        pnl = safe_float(pos.get("unrealized_pnl_usd"))
        attribution = str(pos.get("attribution") or "unknown")
        flags = []
        if attribution == "bot_live_order":
            flags.append("bot_live_order")
        elif attribution == "manual_operator_entered":
            flags.append("manual_operator_entered")
        elif attribution == "account_position_not_in_local_ledger":
            flags.append("account_position_not_in_local_ledger")
        else:
            flags.append("account_position_attribution_unknown")
        if pnl < 0:
            flags.append("account_unrealized_loss")
        rows.append(
            {
                "city": pos.get("city"),
                "icao": pos.get("icao"),
                "side": pos.get("side"),
                "contract_label": pos.get("contract_label"),
                "shares": pos.get("shares"),
                "entry_price": pos.get("entry_price"),
                "mark_price": pos.get("mark_price"),
                "cost_basis_usd": pos.get("cost_basis_usd"),
                "current_value_usd": pos.get("current_value_usd"),
                "unrealized_pnl_usd": pos.get("unrealized_pnl_usd"),
                "attribution": attribution,
                "risk_flags": flags,
            }
        )
    return rows


def account_position_summary(positions: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    bot_positions = sum(1 for row in positions if row.get("attribution") == "bot_live_order")
    manual_positions = sum(1 for row in positions if row.get("attribution") == "manual_operator_entered")
    return {
        "positions": len(positions),
        "cost_basis_usd": round(sum(safe_float(row.get("cost_basis_usd")) for row in positions), 6),
        "current_value_usd": round(sum(safe_float(row.get("current_value_usd")) for row in positions), 6),
        "unrealized_pnl_usd": round(sum(safe_float(row.get("unrealized_pnl_usd")) for row in positions), 6),
        "bot_live_positions": bot_positions,
        "manual_positions": manual_positions,
        "unattributed_or_external_positions": sum(
            1 for row in positions if row.get("attribution") not in {"bot_live_order", "manual_operator_entered"}
        ),
        "unrealized_loss_positions": sum(1 for row in positions if safe_float(row.get("unrealized_pnl_usd")) < 0),
    }


def risk_flags_for_row(
    row: Mapping[str, Any],
    *,
    previous_city_side_loss_dates: Optional[Mapping[Tuple[str, str], Sequence[datetime.date]]] = None,
) -> List[str]:
    flags: List[str] = []
    side = str(row.get("side") or "").upper()
    icao = str(row.get("icao") or "").upper()
    priority = str(row.get("priority") or "").lower()
    confidence = str(row.get("confidence") or "").lower()
    trust = str(row.get("trust_level") or "").lower()
    rule_match = str(row.get("rule_match") or "")
    operator_action = str(row.get("operator_action") or "").lower()
    city_status = str(row.get("city_status") or "").lower()
    outcome = str(row.get("micro_outcome") or "")
    price = safe_float(row.get("price") if row.get("price") is not None else row.get("no_price"))
    edge = abs(safe_float(row.get("edge_pct")))
    local_date = parse_local_date(row.get("local_date"))

    if rule_match == "dry_run_micro_probe" or "micro-probe" in operator_action:
        flags.append("research_micro_probe")
    if priority == "medium":
        flags.append("medium_priority")
    if confidence in {"", "low", "medium"}:
        flags.append(f"confidence_{confidence or 'missing'}")
    if trust in {"", "low"}:
        flags.append(f"trust_{trust or 'missing'}")
    if city_status in {"wait", "micro_probe", "shadow_collecting", "shadow_collecting_forward"}:
        flags.append(f"city_status_{city_status}")
    if side == "NO" and price >= 0.75:
        flags.append("very_expensive_no_price")
    elif side == "NO" and price >= 0.60:
        flags.append("expensive_no_price")
    if edge and edge < 25.0:
        flags.append("edge_under_25pp")
    if row.get("rule_beneficial_rate") is not None and safe_float(row.get("rule_beneficial_rate")) <= 0.50:
        flags.append("rule_beneficial_rate_weak")

    herbie = row.get("herbie_risk") if isinstance(row.get("herbie_risk"), Mapping) else {}
    if side == "NO" and herbie.get("action") == "avoid_yes":
        flags.append("avoid_yes_is_not_no_permission")
        if safe_float(herbie.get("risk_score")) >= 100.0:
            flags.append("hard_disagreement_manual_no")

    if outcome in OPEN_OUTCOMES:
        flags.append(f"closeout_{outcome}")

    previous_losses = previous_city_side_loss_dates or {}
    if icao and side and local_date:
        for loss_date in previous_losses.get((icao, side), []):
            age_days = (local_date - loss_date).days
            if 0 < age_days <= 2:
                flags.append(f"same_city_side_recent_loss_{age_days}d")
                break

    return sorted(set(flags))


def no_go_rules_from_flags(flags: Iterable[str]) -> List[str]:
    flag_set = set(flags)
    rules: List[str] = []
    if "research_micro_probe" in flag_set:
        rules.append("micro_probe_shadow_only")
    if "same_city_side_recent_loss_1d" in flag_set or "same_city_side_recent_loss_2d" in flag_set:
        rules.append("cooldown_after_city_side_loss")
    if "very_expensive_no_price" in flag_set or (
        "expensive_no_price" in flag_set and ("trust_low" in flag_set or "medium_priority" in flag_set)
    ):
        rules.append("expensive_no_needs_high_trust_and_strong_branch")
    if "avoid_yes_is_not_no_permission" in flag_set:
        rules.append("avoid_yes_does_not_authorize_no")
    if "rule_beneficial_rate_weak" in flag_set:
        rules.append("city_memory_rate_must_exceed_half")
    if "closeout_missing_closeout" in flag_set:
        rules.append("missing_closeout_blocks_promotion")
    return sorted(set(rules))


def sanitize_row(row: Mapping[str, Any]) -> Dict[str, Any]:
    keys = (
        "timestamp_utc",
        "local_date",
        "city",
        "icao",
        "bucket_c",
        "side",
        "price",
        "micro_outcome",
        "pnl_usd",
        "priority",
        "confidence",
        "trust_level",
        "edge_pct",
        "rule_match",
        "operator_action",
        "city_status",
        "rule_beneficial_rate",
        "weather_fact_bucket_c",
        "weather_fact_max_c",
        "real_polymarket_order_sent",
        "execution_status",
    )
    return {key: row.get(key) for key in keys if key in row}


def build_previous_loss_dates(rows: Sequence[Mapping[str, Any]], current_index: int) -> Dict[Tuple[str, str], List[datetime.date]]:
    previous: Dict[Tuple[str, str], List[datetime.date]] = defaultdict(list)
    for row in rows[:current_index]:
        if str(row.get("micro_outcome") or "") not in LOSS_OUTCOMES:
            continue
        local_date = parse_local_date(row.get("local_date"))
        icao = str(row.get("icao") or "").upper()
        side = str(row.get("side") or "").upper()
        if local_date and icao and side:
            previous[(icao, side)].append(local_date)
    return previous


def build_autopsy_payload(
    replay_payload: Mapping[str, Any],
    *,
    generated_at_utc: Optional[str] = None,
    manual_position_snapshot_payload: Optional[Mapping[str, Any]] = None,
    manual_position_snapshot_path: Optional[Path] = None,
) -> Dict[str, Any]:
    rows = [row for row in replay_payload.get("rows", []) if isinstance(row, Mapping)]
    rows = sorted(rows, key=lambda row: str(row.get("timestamp_utc") or row.get("local_date") or ""))
    account_positions = account_positions_from_snapshot(manual_position_snapshot_payload or {})
    account_summary = account_position_summary(account_positions)

    annotated: List[Dict[str, Any]] = []
    flag_counter: Counter[str] = Counter()
    no_go_counter: Counter[str] = Counter()
    by_city: MutableMapping[str, Dict[str, Any]] = defaultdict(
        lambda: {"entries": 0, "closed": 0, "losses": 0, "wins": 0, "pnl_usd": 0.0, "flags": Counter()}
    )
    by_rule_match: MutableMapping[str, Dict[str, Any]] = defaultdict(
        lambda: {"entries": 0, "closed": 0, "losses": 0, "wins": 0, "pnl_usd": 0.0}
    )

    for index, row in enumerate(rows):
        flags = risk_flags_for_row(row, previous_city_side_loss_dates=build_previous_loss_dates(rows, index))
        no_go_rules = no_go_rules_from_flags(flags)
        outcome = str(row.get("micro_outcome") or "")
        pnl = safe_float(row.get("pnl_usd"))
        city_key = str(row.get("icao") or "UNKNOWN").upper()
        rule_key = str(row.get("rule_match") or "none")

        city = by_city[city_key]
        rule = by_rule_match[rule_key]
        for bucket in (city, rule):
            bucket["entries"] += 1
            if outcome in LOSS_OUTCOMES | WIN_OUTCOMES:
                bucket["closed"] += 1
                bucket["pnl_usd"] = round(float(bucket["pnl_usd"]) + pnl, 6)
            if outcome in LOSS_OUTCOMES:
                bucket["losses"] += 1
            elif outcome in WIN_OUTCOMES:
                bucket["wins"] += 1

        for flag in flags:
            city["flags"][flag] += 1
            if outcome in LOSS_OUTCOMES or outcome in OPEN_OUTCOMES:
                flag_counter[flag] += 1
        for rule_name in no_go_rules:
            if outcome in LOSS_OUTCOMES or outcome in OPEN_OUTCOMES:
                no_go_counter[rule_name] += 1

        annotated.append(
            {
                **sanitize_row(row),
                "risk_flags": flags,
                "no_go_rules": no_go_rules,
            }
        )

    closed = [row for row in rows if str(row.get("micro_outcome") or "") in LOSS_OUTCOMES | WIN_OUTCOMES]
    losses = [row for row in annotated if str(row.get("micro_outcome") or "") in LOSS_OUTCOMES]
    open_rows = [row for row in annotated if str(row.get("micro_outcome") or "") in OPEN_OUTCOMES]
    real_live = [row for row in rows if row.get("real_polymarket_order_sent")]
    total_pnl = round(sum(safe_float(row.get("pnl_usd")) for row in closed), 6)

    city_summary = {}
    for city_key, value in by_city.items():
        city_summary[city_key] = {
            "entries": value["entries"],
            "closed": value["closed"],
            "wins": value["wins"],
            "losses": value["losses"],
            "pnl_usd": round(float(value["pnl_usd"]), 6),
            "top_flags": dict(value["flags"].most_common(6)),
        }

    return {
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "live_trade_autopsy",
        "schema_version": 1,
        "source_paths": {
            "micro_live_replay": str(MICRO_LIVE_REPLAY_JSON),
            "account_position_snapshot": str(manual_position_snapshot_path) if manual_position_snapshot_path else None,
        },
        "summary": {
            "entries": len(rows),
            "closed": len(closed),
            "wins": sum(1 for row in closed if str(row.get("micro_outcome") or "") in WIN_OUTCOMES),
            "losses": len(losses),
            "open": len(open_rows),
            "total_pnl_usd": total_pnl,
            "real_live_entries": len(real_live),
            "account_positions": account_summary,
            "top_loss_or_open_flags": dict(flag_counter.most_common(12)),
            "top_no_go_rules": dict(no_go_counter.most_common(10)),
        },
        "account_positions": account_positions,
        "by_city": dict(sorted(city_summary.items())),
        "by_rule_match": dict(sorted(by_rule_match.items())),
        "losses": losses,
        "open_entries": open_rows,
        "no_go_rules": [
            {
                "rule": "micro_probe_shadow_only",
                "action": "Keep dry_run_micro_probe / operator NO micro-probe out of real live until promoted by closed replay.",
            },
            {
                "rule": "cooldown_after_city_side_loss",
                "action": "After a same-city same-side loss, pause that side for 48h or until a fresh closeout review clears it.",
            },
            {
                "rule": "expensive_no_needs_high_trust_and_strong_branch",
                "action": "NO at 60%+ needs high trust plus proven branch/city evidence; 75%+ is high-risk by default.",
            },
            {
                "rule": "avoid_yes_does_not_authorize_no",
                "action": "An avoid-YES risk flag means do not buy YES; it is not enough evidence to buy NO.",
            },
            {
                "rule": "city_memory_rate_must_exceed_half",
                "action": "City memory with beneficial rate <= 50% stays paper-only even when the headline avoid count looks good.",
            },
            {
                "rule": "missing_closeout_blocks_promotion",
                "action": "Cities/buckets with unresolved closeouts cannot graduate from paper/shadow to live.",
            },
        ],
        "annotated_rows": annotated,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Live Trade Autopsy",
        "",
        f"- Generated: `{payload.get('generated_at_utc')}`",
        f"- Entries: **{summary.get('entries', 0)}**, closed: **{summary.get('closed', 0)}**, wins: **{summary.get('wins', 0)}**, losses: **{summary.get('losses', 0)}**, open: **{summary.get('open', 0)}**",
        f"- PnL closed: **${safe_float(summary.get('total_pnl_usd')):.2f}**",
        f"- Real live entries in replay: **{summary.get('real_live_entries', 0)}**",
        "",
        "## Main Weak Spots",
    ]
    no_go = summary.get("top_no_go_rules") if isinstance(summary.get("top_no_go_rules"), Mapping) else {}
    if no_go:
        for name, count in no_go.items():
            lines.append(f"- `{name}`: {count} loss/open hits")
    else:
        lines.append("- No repeated no-go pattern found.")

    account_summary = summary.get("account_positions") if isinstance(summary.get("account_positions"), Mapping) else {}
    if account_summary:
        lines.extend(
            [
                "",
                "## Account Position Snapshot",
                "",
                f"- Positions: **{account_summary.get('positions', 0)}**",
                f"- Cost basis: **${safe_float(account_summary.get('cost_basis_usd')):.2f}**",
                f"- Current value: **${safe_float(account_summary.get('current_value_usd')):.2f}**",
                f"- Unrealized PnL: **${safe_float(account_summary.get('unrealized_pnl_usd')):.2f}**",
                f"- Bot live positions: **{account_summary.get('bot_live_positions', 0)}**",
                f"- Manual positions: **{account_summary.get('manual_positions', 0)}**",
                f"- External/unattributed positions: **{account_summary.get('unattributed_or_external_positions', 0)}**",
                "",
            ]
        )
        positions = payload.get("account_positions") if isinstance(payload.get("account_positions"), list) else []
        if positions:
            lines.append("| City | Side | Contract | Entry | Mark | Cost | Value | PnL | Attribution |")
            lines.append("|---|---|---:|---:|---:|---:|---:|---:|---|")
            for row in positions:
                city = f"{row.get('city')} / {row.get('icao')}" if row.get("icao") else str(row.get("city"))
                lines.append(
                    "| {city} | {side} | {contract} | {entry:.1%} | {mark:.1%} | ${cost:.2f} | ${value:.2f} | ${pnl:.2f} | `{attr}` |".format(
                        city=city,
                        side=row.get("side"),
                        contract=row.get("contract_label"),
                        entry=safe_float(row.get("entry_price")),
                        mark=safe_float(row.get("mark_price")),
                        cost=safe_float(row.get("cost_basis_usd")),
                        value=safe_float(row.get("current_value_usd")),
                        pnl=safe_float(row.get("unrealized_pnl_usd")),
                        attr=row.get("attribution"),
                    )
                )
            lines.append("")

    lines.extend(["", "## Losses"])
    losses = payload.get("losses") if isinstance(payload.get("losses"), list) else []
    if losses:
        lines.append("| Date | City | Bucket | Side | Price | Outcome | PnL | Flags |")
        lines.append("|---|---|---:|---|---:|---|---:|---|")
        for row in losses:
            flags = ", ".join(f"`{flag}`" for flag in row.get("risk_flags", [])[:6])
            lines.append(
                "| {date} | {city} / {icao} | {bucket} | {side} | {price:.1%} | {outcome} | ${pnl:.2f} | {flags} |".format(
                    date=row.get("local_date"),
                    city=row.get("city"),
                    icao=row.get("icao"),
                    bucket=row.get("bucket_c"),
                    side=row.get("side"),
                    price=safe_float(row.get("price")),
                    outcome=row.get("micro_outcome"),
                    pnl=safe_float(row.get("pnl_usd")),
                    flags=flags or "n/a",
                )
            )
    else:
        lines.append("- No losses in current replay.")

    lines.extend(["", "## Open / Missing Closeout"])
    open_rows = payload.get("open_entries") if isinstance(payload.get("open_entries"), list) else []
    if open_rows:
        lines.append("| Date | City | Bucket | Side | Price | Status | Flags |")
        lines.append("|---|---|---:|---|---:|---|---|")
        for row in open_rows:
            flags = ", ".join(f"`{flag}`" for flag in row.get("risk_flags", [])[:6])
            lines.append(
                "| {date} | {city} / {icao} | {bucket} | {side} | {price:.1%} | {outcome} | {flags} |".format(
                    date=row.get("local_date"),
                    city=row.get("city"),
                    icao=row.get("icao"),
                    bucket=row.get("bucket_c"),
                    side=row.get("side"),
                    price=safe_float(row.get("price")),
                    outcome=row.get("micro_outcome"),
                    flags=flags or "n/a",
                )
            )
    else:
        lines.append("- No open or missing-closeout entries.")

    lines.extend(["", "## City Summary"])
    by_city = payload.get("by_city") if isinstance(payload.get("by_city"), Mapping) else {}
    lines.append("| City | Entries | Closed | Wins | Losses | PnL | Top flags |")
    lines.append("|---|---:|---:|---:|---:|---:|---|")
    for icao, value in sorted(by_city.items(), key=lambda item: (safe_float(item[1].get("pnl_usd")), item[0])):
        top_flags = value.get("top_flags") if isinstance(value.get("top_flags"), Mapping) else {}
        flag_text = ", ".join(f"`{name}`:{count}" for name, count in list(top_flags.items())[:4]) or "n/a"
        lines.append(
            f"| {icao} | {value.get('entries', 0)} | {value.get('closed', 0)} | {value.get('wins', 0)} | "
            f"{value.get('losses', 0)} | ${safe_float(value.get('pnl_usd')):.2f} | {flag_text} |"
        )

    lines.extend(["", "## Proposed No-Go Rules"])
    for rule in payload.get("no_go_rules", []):
        if not isinstance(rule, Mapping):
            continue
        lines.append(f"- `{rule.get('rule')}`: {rule.get('action')}")

    lines.append("")
    return "\n".join(lines)


def run_live_trade_autopsy(
    *,
    replay_json: Path = MICRO_LIVE_REPLAY_JSON,
    manual_position_snapshot_json: Optional[Path] = None,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    replay_payload = read_json(replay_json, {})
    snapshot_path = manual_position_snapshot_json or latest_account_position_snapshot()
    snapshot_payload = read_json(snapshot_path, {}) if snapshot_path else {}
    payload = build_autopsy_payload(
        replay_payload if isinstance(replay_payload, Mapping) else {},
        manual_position_snapshot_payload=snapshot_payload if isinstance(snapshot_payload, Mapping) else {},
        manual_position_snapshot_path=snapshot_path,
    )
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


if __name__ == "__main__":
    result = run_live_trade_autopsy()
    summary = result.get("summary", {})
    print(
        "live_trade_autopsy "
        f"entries={summary.get('entries')} "
        f"losses={summary.get('losses')} "
        f"open={summary.get('open')} "
        f"pnl=${safe_float(summary.get('total_pnl_usd')):.2f}"
    )
