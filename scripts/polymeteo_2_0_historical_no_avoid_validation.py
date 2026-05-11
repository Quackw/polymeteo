#!/usr/bin/env python3
"""Validate synthetic historical NO/avoid candidates with walk-forward splits.

The historical miner intentionally casts a wide net. This validator turns that
wide synthetic backfill into a conservative rulebook: which window/regime
contexts repeated in the past, which survived a newest-date test split, and
which contexts should stay research-only. It is shadow-only and never writes to
live ledgers or trading controls.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402
from scripts.polymeteo_2_0_no_strategy_replay import safe_float  # noqa: E402


INPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_no_avoid_miner.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_no_avoid_validation.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_no_avoid_validation.md"

DEFAULT_MIN_CONTEXT_SIGNALS = 20
DEFAULT_MIN_CITY_CONTEXT_SIGNALS = 5
DEFAULT_MIN_BENEFICIAL_RATE = 0.70
DEFAULT_TEST_FRACTION = 0.30


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def outcome_class(row: Mapping[str, Any]) -> str:
    if row.get("action") == "NO_candidate_shadow":
        return "beneficial" if row.get("no_outcome") == "NO_win_real" else "harmful"
    if row.get("action") == "avoid_yes":
        return "beneficial" if row.get("avoid_effect") == "saved" else "harmful"
    return "ignored"


def context_key(row: Mapping[str, Any]) -> Tuple[str, str, str]:
    return (
        str(row.get("action") or "unknown"),
        str(row.get("window_type") or "unknown"),
        str(row.get("regime") or "unknown"),
    )


def city_context_key(row: Mapping[str, Any]) -> Tuple[str, str, str, str]:
    action, window, regime = context_key(row)
    return (str(row.get("icao") or "unknown"), action, window, regime)


def has_known_context(row: Mapping[str, Any]) -> bool:
    window = str(row.get("window_type") or "").lower()
    regime = str(row.get("regime") or "").lower()
    return bool(window and regime and window != "unknown" and regime != "unknown")


def split_rows_by_date(
    rows: Sequence[Mapping[str, Any]],
    *,
    test_fraction: float = DEFAULT_TEST_FRACTION,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    dates = sorted({str(row.get("local_date") or "") for row in rows if row.get("local_date")})
    if len(dates) <= 1:
        copied = [dict(row) for row in rows]
        return copied, [], {"dates": dates, "train_dates": dates, "test_dates": []}
    test_count = max(1, int(round(len(dates) * test_fraction)))
    test_count = min(test_count, len(dates) - 1)
    train_dates = set(dates[:-test_count])
    test_dates = set(dates[-test_count:])
    train = [dict(row) for row in rows if str(row.get("local_date") or "") in train_dates]
    test = [dict(row) for row in rows if str(row.get("local_date") or "") in test_dates]
    return train, test, {
        "dates": dates,
        "train_dates": sorted(train_dates),
        "test_dates": sorted(test_dates),
        "test_fraction": test_fraction,
    }


def aggregate(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    total = len(rows)
    beneficial = sum(1 for row in rows if outcome_class(row) == "beneficial")
    harmful = sum(1 for row in rows if outcome_class(row) == "harmful")
    no_rows = [row for row in rows if row.get("action") == "NO_candidate_shadow"]
    pnl = round(sum(safe_float(row.get("pnl_per_100")) or 0.0 for row in no_rows), 2)
    return {
        "signals": total,
        "beneficial": beneficial,
        "harmful": harmful,
        "beneficial_rate": round(beneficial / total, 3) if total else None,
        "harmful_rate": round(harmful / total, 3) if total else None,
        "no_signals": len(no_rows),
        "avoid_signals": total - len(no_rows),
        "synthetic_no_pnl_per_100": pnl,
    }


def grouped_stats(
    rows: Sequence[Mapping[str, Any]],
    *,
    key_fn,
    key_names: Sequence[str],
) -> List[Dict[str, Any]]:
    groups: Dict[Tuple[str, ...], List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[tuple(str(part) for part in key_fn(row))].append(row)
    output: List[Dict[str, Any]] = []
    for key, group in groups.items():
        item = aggregate(group)
        for name, value in zip(key_names, key):
            item[name] = value
        item["known_context"] = all(str(value).lower() != "unknown" for value in key[-2:])
        output.append(item)
    return sorted(
        output,
        key=lambda item: (
            -int(item.get("beneficial") or 0),
            int(item.get("harmful") or 0),
            -int(item.get("signals") or 0),
            str(item.get("icao") or ""),
            str(item.get("action") or ""),
            str(item.get("window_type") or ""),
            str(item.get("regime") or ""),
        ),
    )


def build_rulebook(
    train_rows: Sequence[Mapping[str, Any]],
    *,
    min_context_signals: int = DEFAULT_MIN_CONTEXT_SIGNALS,
    min_city_context_signals: int = DEFAULT_MIN_CITY_CONTEXT_SIGNALS,
    min_beneficial_rate: float = DEFAULT_MIN_BENEFICIAL_RATE,
) -> Dict[str, Any]:
    context_stats = grouped_stats(
        [row for row in train_rows if has_known_context(row)],
        key_fn=context_key,
        key_names=("action", "window_type", "regime"),
    )
    city_context_stats = grouped_stats(
        [row for row in train_rows if has_known_context(row)],
        key_fn=city_context_key,
        key_names=("icao", "action", "window_type", "regime"),
    )

    context_rules = [
        row
        for row in context_stats
        if int(row.get("signals") or 0) >= min_context_signals
        and float(row.get("beneficial_rate") or 0.0) >= min_beneficial_rate
    ]
    city_rules = [
        row
        for row in city_context_stats
        if int(row.get("signals") or 0) >= min_city_context_signals
        and float(row.get("beneficial_rate") or 0.0) >= min_beneficial_rate
    ]
    noisy_contexts = [
        row
        for row in context_stats
        if int(row.get("signals") or 0) >= min_context_signals
        and float(row.get("beneficial_rate") or 0.0) < min_beneficial_rate
    ]
    return {
        "parameters": {
            "min_context_signals": min_context_signals,
            "min_city_context_signals": min_city_context_signals,
            "min_beneficial_rate": min_beneficial_rate,
        },
        "context_rules": context_rules,
        "city_context_rules": city_rules,
        "noisy_contexts": noisy_contexts,
        "context_stats": context_stats,
        "city_context_stats": city_context_stats,
    }


def apply_context_rules(
    rows: Sequence[Mapping[str, Any]],
    rules: Sequence[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    allowed = {
        (
            str(rule.get("action") or "unknown"),
            str(rule.get("window_type") or "unknown"),
            str(rule.get("regime") or "unknown"),
        )
        for rule in rules
    }
    return [dict(row) for row in rows if context_key(row) in allowed]


def apply_city_context_rules(
    rows: Sequence[Mapping[str, Any]],
    rules: Sequence[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    allowed = {
        (
            str(rule.get("icao") or "unknown"),
            str(rule.get("action") or "unknown"),
            str(rule.get("window_type") or "unknown"),
            str(rule.get("regime") or "unknown"),
        )
        for rule in rules
    }
    return [dict(row) for row in rows if city_context_key(row) in allowed]


def summarize_validation(
    *,
    rows: Sequence[Mapping[str, Any]],
    train_rows: Sequence[Mapping[str, Any]],
    test_rows: Sequence[Mapping[str, Any]],
    rulebook: Mapping[str, Any],
) -> Dict[str, Any]:
    context_rules = rulebook.get("context_rules") if isinstance(rulebook.get("context_rules"), list) else []
    city_rules = rulebook.get("city_context_rules") if isinstance(rulebook.get("city_context_rules"), list) else []
    train_context_matches = apply_context_rules(train_rows, context_rules)
    test_context_matches = apply_context_rules(test_rows, context_rules)
    test_city_matches = apply_city_context_rules(test_rows, city_rules)
    unknown_rows = [row for row in rows if not has_known_context(row)]
    known_rows = [row for row in rows if has_known_context(row)]
    return {
        "source_rows": len(rows),
        "known_context_rows": len(known_rows),
        "unknown_context_rows": len(unknown_rows),
        "overall": aggregate(rows),
        "known_context_overall": aggregate(known_rows),
        "unknown_context_overall": aggregate(unknown_rows),
        "train": aggregate(train_rows),
        "test": aggregate(test_rows),
        "context_rules_count": len(context_rules),
        "city_context_rules_count": len(city_rules),
        "train_context_rule_matches": aggregate(train_context_matches),
        "test_context_rule_matches": aggregate(test_context_matches),
        "test_city_rule_matches": aggregate(test_city_matches),
        "strong_no_context_rules": sum(1 for row in context_rules if row.get("action") == "NO_candidate_shadow"),
        "strong_avoid_context_rules": sum(1 for row in context_rules if row.get("action") == "avoid_yes"),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    split = payload.get("split") if isinstance(payload.get("split"), Mapping) else {}
    rulebook = payload.get("rulebook") if isinstance(payload.get("rulebook"), Mapping) else {}
    lines = [
        "# Polymeteo 2.0 Historical NO/Avoid Validation",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only validation**. This report filters synthetic historical candidates; it does not trade.",
        "",
        "## Summary",
        "",
        f"- Source rows: **{summary.get('source_rows')}**",
        f"- Known / unknown context rows: **{summary.get('known_context_rows')} / {summary.get('unknown_context_rows')}**",
        f"- Train dates: **{len(split.get('train_dates') or [])}**, test dates: **{len(split.get('test_dates') or [])}**",
        f"- Strong context rules: **{summary.get('context_rules_count')}** "
        f"(NO `{summary.get('strong_no_context_rules')}`, avoid `{summary.get('strong_avoid_context_rules')}`)",
        f"- Strong city-context rules: **{summary.get('city_context_rules_count')}**",
        f"- Test all rows: `{summary.get('test')}`",
        f"- Test strong context matches: `{summary.get('test_context_rule_matches')}`",
        f"- Test city-context matches: `{summary.get('test_city_rule_matches')}`",
        "",
        "## Strong Context Rules",
        "",
        "| Action | Window | Regime | Train signals | Beneficial | Harmful | Rate | NO PnL |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in (rulebook.get("context_rules") or [])[:30]:
        lines.append(
            f"| {row.get('action')} | {row.get('window_type')} | {row.get('regime')} | "
            f"{row.get('signals')} | {row.get('beneficial')} | {row.get('harmful')} | "
            f"{row.get('beneficial_rate')} | ${float(row.get('synthetic_no_pnl_per_100') or 0.0):,.2f} |"
        )
    lines.extend(
        [
            "",
            "## Noisy / Do Not Promote Contexts",
            "",
            "| Action | Window | Regime | Train signals | Beneficial | Harmful | Rate |",
            "|---|---|---|---:|---:|---:|---:|",
        ]
    )
    for row in (rulebook.get("noisy_contexts") or [])[:30]:
        lines.append(
            f"| {row.get('action')} | {row.get('window_type')} | {row.get('regime')} | "
            f"{row.get('signals')} | {row.get('beneficial')} | {row.get('harmful')} | "
            f"{row.get('beneficial_rate')} |"
        )
    lines.extend(
        [
            "",
            "## Usage Notes",
            "",
            "- Prefer context-rule hit rates over synthetic PnL; historical liquidity is unknown.",
            "- Unknown window/regime rows stay research-only until T-window context improves.",
            "- A strong rule is still shadow-only: it may enter a daily NO shortlist, not live execution.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_historical_no_avoid_validation(
    *,
    input_json: Path = INPUT_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    min_context_signals: int = DEFAULT_MIN_CONTEXT_SIGNALS,
    min_city_context_signals: int = DEFAULT_MIN_CITY_CONTEXT_SIGNALS,
    min_beneficial_rate: float = DEFAULT_MIN_BENEFICIAL_RATE,
    test_fraction: float = DEFAULT_TEST_FRACTION,
) -> Dict[str, Any]:
    source = read_json(input_json)
    rows = source.get("rows") if isinstance(source.get("rows"), list) else []
    train_rows, test_rows, split = split_rows_by_date(rows, test_fraction=test_fraction)
    rulebook = build_rulebook(
        train_rows,
        min_context_signals=min_context_signals,
        min_city_context_signals=min_city_context_signals,
        min_beneficial_rate=min_beneficial_rate,
    )
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "historical_no_avoid_miner": str(input_json),
        },
        "split": split,
        "summary": summarize_validation(rows=rows, train_rows=train_rows, test_rows=test_rows, rulebook=rulebook),
        "rulebook": {
            "parameters": rulebook.get("parameters"),
            "context_rules": (rulebook.get("context_rules") or [])[:80],
            "city_context_rules": (rulebook.get("city_context_rules") or [])[:120],
            "noisy_contexts": (rulebook.get("noisy_contexts") or [])[:80],
        },
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-json", type=Path, default=INPUT_JSON)
    parser.add_argument("--json", type=Path, default=OUTPUT_JSON)
    parser.add_argument("--md", type=Path, default=OUTPUT_MD)
    parser.add_argument("--min-context-signals", type=int, default=DEFAULT_MIN_CONTEXT_SIGNALS)
    parser.add_argument("--min-city-context-signals", type=int, default=DEFAULT_MIN_CITY_CONTEXT_SIGNALS)
    parser.add_argument("--min-beneficial-rate", type=float, default=DEFAULT_MIN_BENEFICIAL_RATE)
    parser.add_argument("--test-fraction", type=float, default=DEFAULT_TEST_FRACTION)
    args = parser.parse_args()
    payload = run_historical_no_avoid_validation(
        input_json=args.input_json,
        output_json=args.json,
        output_md=args.md,
        min_context_signals=args.min_context_signals,
        min_city_context_signals=args.min_city_context_signals,
        min_beneficial_rate=args.min_beneficial_rate,
        test_fraction=args.test_fraction,
    )
    summary = payload.get("summary") or {}
    test = summary.get("test_context_rule_matches") if isinstance(summary.get("test_context_rule_matches"), Mapping) else {}
    print(
        "historical_no_avoid_validation "
        f"rules={summary.get('context_rules_count')} "
        f"test_signals={test.get('signals')} "
        f"test_rate={test.get('beneficial_rate')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
