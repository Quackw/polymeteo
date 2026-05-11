#!/usr/bin/env python3
"""Append-only history for NO/avoid shadow candidates.

The Herbie risk filter is a current snapshot. This script turns each snapshot
into a durable shadow-only ledger so closeout/replay reports do not forget old
candidates after the next market day refresh.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from core.strategy_row_normalization import (  # noqa: E402
    normalize_bucket_c,
    normalize_icao,
    normalize_local_date,
    normalized_contract_key,
)
from project_paths import BASE_DIR  # noqa: E402


RISK_FILTER_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_risk_filter.json"
NO_REPLAY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_strategy_replay.json"
HISTORY_JSONL = BASE_DIR / "data" / "polymeteo2_no_avoid_candidates.jsonl"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_candidate_history.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_candidate_history.md"

TRACKED_ACTIONS = {"NO_candidate_shadow", "avoid_yes", "watch_only"}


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


def candidate_key(row: Mapping[str, Any]) -> Tuple[str, str, str, str]:
    return normalized_contract_key(row, include_action=True)


def candidate_key_text(row: Mapping[str, Any]) -> str:
    return "|".join(candidate_key(row))


def normalize_current_row(row: Mapping[str, Any], *, generated_at_utc: str, seen_at_utc: str) -> Dict[str, Any]:
    item = dict(row)
    item["candidate_key"] = candidate_key_text(item)
    item["candidate_source"] = "herbie_risk_filter_snapshot"
    item["source_generated_at_utc"] = generated_at_utc
    item.setdefault("first_seen_at_utc", seen_at_utc)
    item["last_seen_at_utc"] = seen_at_utc
    item["seen_count"] = int(item.get("seen_count") or 1)
    return item


def normalize_replay_bootstrap(row: Mapping[str, Any], *, generated_at_utc: str, seen_at_utc: str) -> Optional[Dict[str, Any]]:
    if str(row.get("no_outcome") or "") not in {"NO_win_real", "NO_lose", "NO_neutral"}:
        return None
    item: Dict[str, Any] = {
        "mode": "shadow_only",
        "action": "NO_candidate_shadow",
        "action_text": "смотреть NO/avoid",
        "candidate_source": "bootstrap_no_strategy_replay",
        "source_generated_at_utc": generated_at_utc,
        "first_seen_at_utc": generated_at_utc or seen_at_utc,
        "last_seen_at_utc": seen_at_utc,
        "seen_count": 1,
        "icao": normalize_icao(row),
        "city": row.get("city"),
        "local_date": normalize_local_date(row),
        "bucket_c": normalize_bucket_c(row),
        "market_label": str(row.get("bucket_c") or ""),
        "market_probability": row.get("entry_yes_price"),
        "no_price": row.get("entry_no_price"),
        "edge_pct": -10.0,
        "severity": "medium",
        "risk_score": None,
        "short_reason": row.get("short_reason") or "bootstrap from previous NO replay",
        "truth_finality": "confirmed",
        "yes_resolved": row.get("settlement_yes") if isinstance(row.get("settlement_yes"), bool) else None,
        "polymarket_url": row.get("polymarket_url"),
        "replay_bootstrap": True,
    }
    item["candidate_key"] = candidate_key_text(item)
    return item


def current_rows(payload: Mapping[str, Any], *, seen_at_utc: str) -> List[Dict[str, Any]]:
    generated_at_utc = str(payload.get("generated_at_utc") or seen_at_utc)
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    return [
        normalize_current_row(row, generated_at_utc=generated_at_utc, seen_at_utc=seen_at_utc)
        for row in rows
        if str(row.get("action") or "") in TRACKED_ACTIONS
    ]


def replay_bootstrap_rows(payload: Mapping[str, Any], *, seen_at_utc: str) -> List[Dict[str, Any]]:
    generated_at_utc = str(payload.get("generated_at_utc") or seen_at_utc)
    rows = payload.get("rows") if isinstance(payload.get("rows"), list) else []
    normalized = [
        normalize_replay_bootstrap(row, generated_at_utc=generated_at_utc, seen_at_utc=seen_at_utc)
        for row in rows
    ]
    return [row for row in normalized if row is not None]


def merge_history(
    existing_rows: Sequence[Mapping[str, Any]],
    new_rows: Sequence[Mapping[str, Any]],
    *,
    seen_at_utc: str,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    by_key: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {}
    for row in existing_rows:
        key = candidate_key(row)
        if not all(key):
            continue
        item = dict(row)
        item.setdefault("candidate_key", "|".join(key))
        item.setdefault("seen_count", 1)
        by_key[key] = item

    stats = {"inserted": 0, "updated": 0, "ignored": 0}
    mutable_fields = {
        "action_text",
        "bma_status",
        "bias_gate_status",
        "danger_flags",
        "edge_pct",
        "market_label",
        "market_probability",
        "model_disagreement_status",
        "no_price",
        "polymarket_url",
        "risk_score",
        "severity",
        "short_reason",
        "truth_finality",
        "warning_flags",
        "yes_resolved",
    }

    for row in new_rows:
        key = candidate_key(row)
        if not all(key):
            stats["ignored"] += 1
            continue
        if key not in by_key:
            item = dict(row)
            item.setdefault("first_seen_at_utc", seen_at_utc)
            item["last_seen_at_utc"] = seen_at_utc
            item["seen_count"] = int(item.get("seen_count") or 1)
            item["candidate_key"] = "|".join(key)
            by_key[key] = item
            stats["inserted"] += 1
            continue

        item = by_key[key]
        item["last_seen_at_utc"] = seen_at_utc
        item["seen_count"] = int(item.get("seen_count") or 1) + 1
        item["candidate_key"] = "|".join(key)
        for field in mutable_fields:
            if field in row:
                item[field] = row.get(field)
        if not item.get("candidate_source"):
            item["candidate_source"] = row.get("candidate_source")
        stats["updated"] += 1

    rows = sorted(
        by_key.values(),
        key=lambda row: (
            str(row.get("local_date") or ""),
            str(row.get("icao") or ""),
            float(row.get("bucket_c") or 0),
            str(row.get("action") or ""),
        ),
    )
    return rows, stats


def write_jsonl(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(dict(row), ensure_ascii=False, sort_keys=True) for row in rows) + ("\n" if rows else ""),
        encoding="utf-8",
    )


def summarize(rows: Sequence[Mapping[str, Any]], stats: Mapping[str, int]) -> Dict[str, Any]:
    by_action = Counter(str(row.get("action") or "") for row in rows)
    by_source = Counter(str(row.get("candidate_source") or "") for row in rows)
    by_date = Counter(str(row.get("local_date") or "") for row in rows)
    by_city = Counter(str(row.get("icao") or "") for row in rows)
    return {
        "rows": len(rows),
        "by_action": dict(by_action),
        "by_source": dict(by_source),
        "by_date": dict(by_date),
        "by_city": dict(sorted(by_city.items())),
        "merge_stats": dict(stats),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 NO/Avoid Candidate History",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This ledger preserves candidates across daily snapshot refreshes.",
        "",
        "## Summary",
        "",
        f"- History rows: **{summary.get('rows')}**",
        f"- Merge stats: `{summary.get('merge_stats')}`",
        f"- By action: `{summary.get('by_action')}`",
        f"- By source: `{summary.get('by_source')}`",
        f"- By date: `{summary.get('by_date')}`",
        "",
        "## Why This Matters",
        "",
        "- The risk filter is a moving snapshot.",
        "- Closeout and replay need old candidates after markets resolve.",
        "- This file is the durable shadow ledger used by the Strategy/Risk layer.",
    ]
    return "\n".join(lines).rstrip() + "\n"


def run_candidate_history(
    *,
    risk_json: Path = RISK_FILTER_JSON,
    no_replay_json: Path = NO_REPLAY_JSON,
    history_jsonl: Path = HISTORY_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    seen_at_utc = now_utc()
    risk_payload = read_json(risk_json, {})
    replay_payload = read_json(no_replay_json, {})
    existing = read_jsonl(history_jsonl)
    new_rows = current_rows(risk_payload if isinstance(risk_payload, dict) else {}, seen_at_utc=seen_at_utc)
    new_rows.extend(replay_bootstrap_rows(replay_payload if isinstance(replay_payload, dict) else {}, seen_at_utc=seen_at_utc))
    rows, stats = merge_history(existing, new_rows, seen_at_utc=seen_at_utc)
    write_jsonl(history_jsonl, rows)
    payload = {
        "generated_at_utc": seen_at_utc,
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "herbie_risk_filter": str(risk_json),
            "no_strategy_replay_bootstrap": str(no_replay_json),
            "candidate_history_jsonl": str(history_jsonl),
        },
        "summary": summarize(rows, stats),
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_candidate_history()
    summary = payload.get("summary") or {}
    stats = summary.get("merge_stats") or {}
    print(
        "no_avoid_candidate_history "
        f"rows={summary.get('rows')} "
        f"inserted={stats.get('inserted')} "
        f"updated={stats.get('updated')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
