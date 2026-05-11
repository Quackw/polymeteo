#!/usr/bin/env python3
"""Shadow replay for NO/avoid opportunities.

This separates three different ideas that were previously mixed together:

* avoid_yes: do not buy/strengthen YES.
* NO_candidate_shadow: a bucket where the other side may be worth studying.
* watch_only: informative risk, not a trade branch.

The report is deliberately shadow-only and uses market price only after the
weather/model risk row already exists.
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.strategy_row_normalization import normalized_contract_key  # noqa: E402
from project_paths import BASE_DIR  # noqa: E402


RISK_FILTER_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_risk_filter.json"
CANDIDATE_HISTORY_JSONL = BASE_DIR / "data" / "polymeteo2_no_avoid_candidates.jsonl"
CLOSEOUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_closeout.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_replay.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_replay.md"

STAKE_USD = 100.0


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def load_risk_rows(
    *,
    risk_json: Path,
    candidate_history_jsonl: Path,
    closeout_json: Path,
) -> Tuple[List[Dict[str, Any]], str]:
    closeout_payload = read_json(closeout_json, {})
    closeout_rows = closeout_payload.get("rows") if isinstance(closeout_payload.get("rows"), list) else []
    if closeout_rows:
        return list(closeout_rows), str(closeout_json)
    history_rows = read_jsonl(candidate_history_jsonl)
    if history_rows:
        return history_rows, str(candidate_history_jsonl)
    risk_payload = read_json(risk_json, {})
    raw_rows = risk_payload.get("rows") if isinstance(risk_payload.get("rows"), list) else []
    return list(raw_rows), str(risk_json)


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


def pct(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    if abs(parsed) <= 1.0:
        parsed *= 100.0
    return f"{parsed:.1f}%"


def money(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    return f"${parsed:,.2f}"


def is_confirmed_final(row: Mapping[str, Any]) -> bool:
    if "closeout_available" in row:
        return row.get("closeout_available") is True and isinstance(row.get("settlement_yes"), bool)
    if row.get("closeout_available") is True and isinstance(row.get("settlement_yes"), bool):
        return True
    finality = str(row.get("truth_finality") or "").lower()
    return "confirmed" in finality and isinstance(row.get("yes_resolved"), bool)


def contract_key(row: Mapping[str, Any]) -> Tuple[str, str, str]:
    return normalized_contract_key(row)


def no_tradeability(row: Mapping[str, Any]) -> str:
    """Classify whether a risk row is a real NO branch or only a guardrail."""

    action = str(row.get("action") or "")
    no_price = safe_float(row.get("no_price"))
    edge_pct = safe_float(row.get("edge_pct")) or 0.0
    if action == "NO_candidate_shadow":
        if no_price is None:
            return "no_price_missing"
        if no_price <= 0.02:
            return "lottery_no_only"
        if no_price >= 0.90:
            return "low_payout_no_only"
        if edge_pct <= -10.0:
            return "tradable_no_shadow"
        return "weak_no_shadow"
    if action == "avoid_yes":
        if edge_pct <= -10.0 and no_price is not None and 0.05 <= no_price <= 0.85:
            return "avoid_yes_possible_no_watch"
        return "avoid_yes_only"
    return "watch_only"


def profit_for_no(no_price: Any, no_won: bool, *, stake_usd: float = STAKE_USD) -> Optional[float]:
    price = safe_float(no_price)
    if price is None or price <= 0.0 or price >= 1.0:
        return None
    if no_won:
        shares = stake_usd / price
        return shares - stake_usd
    return -stake_usd


def enrich_rows(rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    enriched: List[Dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        klass = no_tradeability(row)
        confirmed = is_confirmed_final(row)
        if confirmed and isinstance(row.get("settlement_yes"), bool):
            yes_resolved = bool(row.get("settlement_yes"))
        elif "closeout_available" in row:
            yes_resolved = None
        else:
            yes_resolved = row.get("yes_resolved") if isinstance(row.get("yes_resolved"), bool) else None
        no_won = None if yes_resolved is None else not yes_resolved
        pnl = profit_for_no(row.get("no_price"), bool(no_won)) if confirmed and no_won is not None else None
        item.update(
            {
                "no_tradeability": klass,
                "confirmed_final": confirmed,
                "yes_resolved": yes_resolved,
                "no_won": no_won if confirmed else None,
                "no_pnl_usd_per_100": round(pnl, 2) if pnl is not None else None,
                "contract_key": "|".join(contract_key(row)),
            }
        )
        enriched.append(item)
    return enriched


def _unique_confirmed(rows: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    seen: set[Tuple[str, str, str]] = set()
    unique: List[Mapping[str, Any]] = []
    for row in rows:
        if not row.get("confirmed_final"):
            continue
        key = contract_key(row)
        if key in seen:
            continue
        seen.add(key)
        unique.append(row)
    return unique


def _summarize_no(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    candidates = [row for row in rows if str(row.get("action")) == "NO_candidate_shadow"]
    tradable = [row for row in candidates if row.get("no_tradeability") == "tradable_no_shadow"]
    unique_confirmed = _unique_confirmed(candidates)
    confirmed_tradable = _unique_confirmed(tradable)
    pnl_values = [safe_float(row.get("no_pnl_usd_per_100")) or 0.0 for row in unique_confirmed]
    tradable_pnl_values = [safe_float(row.get("no_pnl_usd_per_100")) or 0.0 for row in confirmed_tradable]
    wins = sum(1 for row in unique_confirmed if row.get("no_won") is True)
    losses = sum(1 for row in unique_confirmed if row.get("no_won") is False)
    tradable_wins = sum(1 for row in confirmed_tradable if row.get("no_won") is True)
    tradable_losses = sum(1 for row in confirmed_tradable if row.get("no_won") is False)
    return {
        "signals": len(candidates),
        "unique_contracts": len({contract_key(row) for row in candidates}),
        "confirmed_unique": len(unique_confirmed),
        "wins": wins,
        "losses": losses,
        "win_rate": round(wins / len(unique_confirmed), 4) if unique_confirmed else None,
        "fantasy_pnl_usd_per_100": round(sum(pnl_values), 2),
        "tradable_signals": len(tradable),
        "tradable_confirmed_unique": len(confirmed_tradable),
        "tradable_wins": tradable_wins,
        "tradable_losses": tradable_losses,
        "tradable_win_rate": round(tradable_wins / len(confirmed_tradable), 4) if confirmed_tradable else None,
        "tradable_fantasy_pnl_usd_per_100": round(sum(tradable_pnl_values), 2),
    }


def _summarize_avoid(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    avoid = [row for row in rows if str(row.get("action")) == "avoid_yes"]
    confirmed = _unique_confirmed(avoid)
    saved_yes_losses = sum(
        1
        for row in confirmed
        if row.get("avoid_effect") == "saved"
        or ("avoid_effect" not in row and row.get("yes_resolved") is False)
    )
    missed_yes_winners = sum(
        1
        for row in confirmed
        if row.get("avoid_effect") == "wrong"
        or ("avoid_effect" not in row and row.get("yes_resolved") is True)
    )
    neutral = sum(1 for row in confirmed if row.get("avoid_effect") == "neutral")
    return {
        "signals": len(avoid),
        "unique_contracts": len({contract_key(row) for row in avoid}),
        "confirmed_unique": len(confirmed),
        "saved_yes_losses": saved_yes_losses,
        "missed_yes_winners": missed_yes_winners,
        "neutral": neutral,
        "save_rate": round(saved_yes_losses / len(confirmed), 4) if confirmed else None,
    }


def _summarize_by_city(rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    bucket: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        bucket[str(row.get("icao") or "").upper()].append(row)

    result: List[Dict[str, Any]] = []
    for icao, city_rows in bucket.items():
        confirmed = _unique_confirmed(city_rows)
        no_candidates = [row for row in city_rows if row.get("action") == "NO_candidate_shadow"]
        no_confirmed = _unique_confirmed(no_candidates)
        avoid_rows = [row for row in city_rows if row.get("action") == "avoid_yes"]
        avoid_confirmed = _unique_confirmed(avoid_rows)
        no_wins = sum(1 for row in no_confirmed if row.get("no_won") is True)
        no_losses = sum(1 for row in no_confirmed if row.get("no_won") is False)
        saved = sum(
            1
            for row in avoid_confirmed
            if row.get("avoid_effect") == "saved"
            or ("avoid_effect" not in row and row.get("yes_resolved") is False)
        )
        missed = sum(
            1
            for row in avoid_confirmed
            if row.get("avoid_effect") == "wrong"
            or ("avoid_effect" not in row and row.get("yes_resolved") is True)
        )
        result.append(
            {
                "icao": icao,
                "city": city_rows[0].get("city") or icao,
                "rows": len(city_rows),
                "confirmed_unique": len(confirmed),
                "no_candidates": len(no_candidates),
                "no_confirmed_unique": len(no_confirmed),
                "no_wins": no_wins,
                "no_losses": no_losses,
                "avoid_yes": len(avoid_rows),
                "avoid_confirmed_unique": len(avoid_confirmed),
                "avoid_saved_yes_losses": saved,
                "avoid_missed_yes_winners": missed,
            }
        )
    return sorted(
        result,
        key=lambda item: (
            -int(item["no_candidates"]),
            -int(item["avoid_saved_yes_losses"]),
            -int(item["rows"]),
            str(item["icao"]),
        ),
    )


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    by_action = Counter(str(row.get("action") or "") for row in rows)
    by_tradeability = Counter(str(row.get("no_tradeability") or "") for row in rows)
    by_date = Counter(str(row.get("local_date") or "") for row in rows)
    quality = {
        "rows": len(rows),
        "confirmed_final_rows": sum(1 for row in rows if row.get("confirmed_final")),
        "pending_or_unconfirmed_rows": sum(1 for row in rows if not row.get("confirmed_final")),
        "no_price_missing_rows": sum(1 for row in rows if row.get("action") == "NO_candidate_shadow" and safe_float(row.get("no_price")) is None),
        "pnl_missing_rows": sum(1 for row in rows if row.get("action") == "NO_candidate_shadow" and row.get("confirmed_final") and safe_float(row.get("no_pnl_usd_per_100")) is None),
        "rows_missing_contract_key_part": sum(1 for row in rows if "" in contract_key(row)),
    }
    return {
        "rows": len(rows),
        "unique_contracts": len({contract_key(row) for row in rows}),
        "confirmed_unique_contracts": len(_unique_confirmed(rows)),
        "quality": quality,
        "by_action": dict(by_action),
        "by_tradeability": dict(by_tradeability),
        "by_date": dict(by_date),
        "no_branch": _summarize_no(rows),
        "avoid_branch": _summarize_avoid(rows),
        "by_city": _summarize_by_city(rows),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    no_branch = summary.get("no_branch") or {}
    avoid_branch = summary.get("avoid_branch") or {}
    lines = [
        "# Polymeteo 2.0 NO/Avoid Replay",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This does not place trades and does not change BUY/WAIT/NO.",
        "",
        "## Summary",
        "",
        f"- Risk rows: **{summary.get('rows')}**",
        f"- Unique buckets: **{summary.get('unique_contracts')}**",
        f"- Confirmed unique buckets: **{summary.get('confirmed_unique_contracts')}**",
        f"- By action: `{summary.get('by_action')}`",
        f"- By tradeability: `{summary.get('by_tradeability')}`",
        "",
        "## Data Quality",
        "",
    ]
    quality = summary.get("quality") if isinstance(summary.get("quality"), Mapping) else {}
    if quality:
        lines.extend(
            [
                f"- Confirmed rows: **{quality.get('confirmed_final_rows')}**",
                f"- Pending/unconfirmed rows: **{quality.get('pending_or_unconfirmed_rows')}**",
                f"- NO rows missing price: **{quality.get('no_price_missing_rows')}**",
                f"- Confirmed NO rows missing PnL: **{quality.get('pnl_missing_rows')}**",
                f"- Rows with incomplete contract key: **{quality.get('rows_missing_contract_key_part')}**",
                "",
            ]
        )
    lines.extend(
        [
        "## NO Branch",
        "",
        f"- NO candidates: **{no_branch.get('signals')}** rows / **{no_branch.get('unique_contracts')}** buckets",
        f"- Confirmed unique: **{no_branch.get('confirmed_unique')}**",
        f"- Wins / losses: **{no_branch.get('wins')} / {no_branch.get('losses')}**",
        f"- Win rate: **{pct(no_branch.get('win_rate'))}**",
        f"- Fantasy PnL per $100 signals: **{money(no_branch.get('fantasy_pnl_usd_per_100'))}**",
        f"- Tradable subset confirmed: **{no_branch.get('tradable_confirmed_unique')}**, "
        f"win rate **{pct(no_branch.get('tradable_win_rate'))}**, "
        f"PnL **{money(no_branch.get('tradable_fantasy_pnl_usd_per_100'))}**",
        "",
        "## Avoid-YES Branch",
        "",
        f"- avoid_yes rows: **{avoid_branch.get('signals')}** / **{avoid_branch.get('unique_contracts')}** buckets",
        f"- Confirmed unique: **{avoid_branch.get('confirmed_unique')}**",
        f"- Saved bad YES: **{avoid_branch.get('saved_yes_losses')}**",
        f"- Missed YES winners: **{avoid_branch.get('missed_yes_winners')}**",
        f"- Save rate: **{pct(avoid_branch.get('save_rate'))}**",
        "",
        "## City Radar Input",
        "",
        "| City | Rows | NO cand. | NO W/L | avoid_yes | Saved/Missed YES |",
        "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for row in summary.get("by_city") or []:
        lines.append(
            f"| {row.get('city')} / {row.get('icao')} | {row.get('rows')} | "
            f"{row.get('no_candidates')} | {row.get('no_wins')}/{row.get('no_losses')} | "
            f"{row.get('avoid_yes')} | {row.get('avoid_saved_yes_losses')}/{row.get('avoid_missed_yes_winners')} |"
        )
    lines.extend(
        [
            "",
            "## Top NO Candidates",
            "",
            "| Date | City | Bucket | YES | NO | Edge | Class | Confirmed | Result | PnL | Reason |",
            "|---|---|---:|---:|---:|---:|---|---|---|---:|---|",
        ]
    )
    candidates = [row for row in payload.get("rows") or [] if row.get("action") == "NO_candidate_shadow"]
    candidates = sorted(
        candidates,
        key=lambda row: (
            str(row.get("local_date") or ""),
            -abs(safe_float(row.get("edge_pct")) or 0.0),
            str(row.get("icao") or ""),
        ),
        reverse=True,
    )
    for row in candidates[:60]:
        result = "NO win" if row.get("no_won") is True else "NO loss" if row.get("no_won") is False else "pending"
        lines.append(
            f"| {row.get('local_date')} | {row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} | "
            f"{pct(row.get('market_probability'))} | {pct(row.get('no_price'))} | {row.get('edge_pct')}pp | "
            f"{row.get('no_tradeability')} | {row.get('confirmed_final')} | {result} | "
            f"{money(row.get('no_pnl_usd_per_100'))} | {row.get('short_reason')} |"
        )
    lines.extend(
        [
            "",
            "## Reading",
            "",
            "- `NO_candidate_shadow` is the only branch that can become a real NO idea.",
            "- `avoid_yes` is valuable when it saves us from a bad YES, but it is not automatically a NO trade.",
            "- `watch_only` stays informational.",
            "- Fantasy PnL assumes a flat $100 risk per signal and ignores liquidity/slippage/execution.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_no_avoid_replay(
    *,
    risk_json: Path = RISK_FILTER_JSON,
    candidate_history_jsonl: Path = CANDIDATE_HISTORY_JSONL,
    closeout_json: Path = CLOSEOUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    raw_rows, candidate_source = load_risk_rows(
        risk_json=risk_json,
        candidate_history_jsonl=candidate_history_jsonl,
        closeout_json=closeout_json,
    )
    rows = enrich_rows(raw_rows)
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "herbie_risk_filter": str(risk_json),
            "candidate_source": candidate_source,
            "candidate_history": str(candidate_history_jsonl),
            "no_avoid_closeout": str(closeout_json),
        },
        "assumptions": {
            "stake_usd": STAKE_USD,
            "market_price_used_after_weather_risk": True,
            "confirmed_only_for_score": True,
        },
        "summary": summarize(rows),
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_no_avoid_replay()
    summary = payload.get("summary") or {}
    no_branch = summary.get("no_branch") or {}
    print(
        "no_avoid_replay "
        f"rows={summary.get('rows')} "
        f"no_candidates={no_branch.get('signals')} "
        f"confirmed_no={no_branch.get('confirmed_unique')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
