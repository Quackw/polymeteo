#!/usr/bin/env python3
"""Measure avoid_yes as an anti-bad-YES filter."""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


CLOSEOUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_closeout.json"
T_WINDOW_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_t_window_scoreboard.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_anti_bad_yes_performance.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_anti_bad_yes_performance.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def t_context(rows: Sequence[Mapping[str, Any]]) -> Dict[Tuple[str, str], Mapping[str, Any]]:
    priority = {"T_minus_6h": 0, "T_minus_12h": 1, "T_minus_18h": 2, "T_minus_30h": 3}
    grouped: Dict[Tuple[str, str], List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        key = (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""))
        if key[0] and key[1]:
            grouped[key].append(row)
    return {
        key: sorted(values, key=lambda row: (priority.get(str(row.get("window_type")), 9), str(row.get("cycle_utc") or "")))[0]
        for key, values in grouped.items()
    }


def confidence(saved: int, wrong: int, total: int) -> str:
    if total < 2:
        return "low"
    saved_rate = saved / total if total else 0.0
    decisive_rate = saved / max(1, saved + wrong)
    if saved >= 3 and wrong == 0 and saved_rate >= 0.5:
        return "high"
    if total >= 5 and saved >= 4 and saved_rate >= 0.45 and decisive_rate >= 0.8:
        return "high"
    if saved > wrong:
        return "medium"
    return "low"


def build_rows(closeout_rows: Sequence[Mapping[str, Any]], t_rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    ctx = t_context(t_rows)
    rows: List[Dict[str, Any]] = []
    for row in closeout_rows:
        if row.get("action") != "avoid_yes" or row.get("closeout_available") is not True:
            continue
        key = (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""))
        t_row = ctx.get(key, {})
        rows.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city"),
                "local_date": row.get("local_date"),
                "bucket_c": row.get("bucket_c"),
                "avoid_effect": row.get("avoid_effect"),
                "market_probability": row.get("market_probability"),
                "edge_pct": row.get("edge_pct"),
                "window_type": t_row.get("window_type"),
                "regime": t_row.get("regime"),
                "herbie_tmax_error_c": t_row.get("tmax_error_c"),
                "weather_fact_max_c": row.get("weather_fact_max_c"),
                "short_reason": row.get("short_reason"),
            }
        )
    return rows


def aggregate(rows: Sequence[Mapping[str, Any]], *keys: str) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[Any, ...], List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[tuple(row.get(key) or "unknown" for key in keys)].append(row)
    output: List[Dict[str, Any]] = []
    for group_key, values in grouped.items():
        saved = sum(1 for row in values if row.get("avoid_effect") == "saved")
        wrong = sum(1 for row in values if row.get("avoid_effect") == "wrong")
        neutral = sum(1 for row in values if row.get("avoid_effect") == "neutral")
        total = len(values)
        item = {key: value for key, value in zip(keys, group_key)}
        item.update(
            {
                "total": total,
                "saved": saved,
                "wrong": wrong,
                "neutral": neutral,
                "saved_rate": round(saved / total, 4) if total else None,
                "avoid_yes_confidence": confidence(saved, wrong, total),
            }
        )
        output.append(item)
    return sorted(output, key=lambda item: (-int(item["saved"]), int(item["wrong"]), str(item)))


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    saved = sum(1 for row in rows if row.get("avoid_effect") == "saved")
    wrong = sum(1 for row in rows if row.get("avoid_effect") == "wrong")
    neutral = sum(1 for row in rows if row.get("avoid_effect") == "neutral")
    return {
        "rows": len(rows),
        "saved": saved,
        "wrong": wrong,
        "neutral": neutral,
        "saved_rate": round(saved / len(rows), 4) if rows else None,
        "by_city": aggregate(rows, "icao"),
        "by_city_window": aggregate(rows, "icao", "window_type"),
        "by_city_regime": aggregate(rows, "icao", "regime"),
    }


def pct(value: Any) -> str:
    if value is None:
        return "n/a"
    parsed = float(value)
    if abs(parsed) <= 1:
        parsed *= 100
    return f"{parsed:.1f}%"


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 Anti-Bad-YES Performance",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. Measures avoid_yes usefulness only.",
        "",
        "## Summary",
        "",
        f"- Closed avoid_yes rows: **{summary.get('rows')}**",
        f"- Saved / wrong / neutral: **{summary.get('saved')} / {summary.get('wrong')} / {summary.get('neutral')}**",
        f"- Saved rate: **{pct(summary.get('saved_rate'))}**",
        "",
        "## By City",
        "",
        "| City | Total | Saved | Wrong | Neutral | Confidence |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for row in summary.get("by_city") or []:
        lines.append(
            f"| {row.get('icao')} | {row.get('total')} | {row.get('saved')} | {row.get('wrong')} | "
            f"{row.get('neutral')} | {row.get('avoid_yes_confidence')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_anti_bad_yes_performance(
    *,
    closeout_json: Path = CLOSEOUT_JSON,
    t_window_json: Path = T_WINDOW_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    closeout_payload = read_json(closeout_json, {})
    t_payload = read_json(t_window_json, {})
    closeout_rows = closeout_payload.get("rows") if isinstance(closeout_payload.get("rows"), list) else []
    t_rows = t_payload.get("rows") if isinstance(t_payload.get("rows"), list) else []
    rows = build_rows(closeout_rows, t_rows)
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {"no_avoid_closeout": str(closeout_json), "t_window_scoreboard": str(t_window_json)},
        "summary": summarize(rows),
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_anti_bad_yes_performance()
    summary = payload.get("summary") or {}
    print(
        "anti_bad_yes "
        f"rows={summary.get('rows')} "
        f"saved={summary.get('saved')} "
        f"wrong={summary.get('wrong')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
