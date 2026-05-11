#!/usr/bin/env python3
"""Build compact case studies for NO_candidate_shadow rows."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


CLOSEOUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_closeout.json"
NO_REPLAY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_strategy_replay.json"
BIAS_MATRIX_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bias_matrix.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_case_studies.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_case_studies.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def pct(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "n/a"
    if abs(number) <= 1:
        number *= 100
    return f"{number:.1f}%"


def money(value: Any) -> str:
    try:
        return f"${float(value):,.2f}"
    except (TypeError, ValueError):
        return "n/a"


def replay_index(rows: Sequence[Mapping[str, Any]]) -> Dict[Tuple[str, str, str], Mapping[str, Any]]:
    indexed: Dict[Tuple[str, str, str], Mapping[str, Any]] = {}
    for row in rows:
        key = (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""), str(row.get("bucket_c") or ""))
        indexed[key] = row
    return indexed


def city_bias_summary(rows: Sequence[Mapping[str, Any]], icao: str) -> str:
    city_rows = [row for row in rows if str(row.get("icao") or "").upper() == icao.upper()]
    if not city_rows:
        return "Herbie bias matrix: данных мало"
    usable = [row for row in city_rows if row.get("trust_use") != "reference_only"]
    under = sum(1 for row in city_rows if row.get("bias_label") == "under")
    ok = sum(1 for row in city_rows if row.get("bias_label") == "ok")
    return f"Herbie: usable {len(usable)}/{len(city_rows)}, under {under}, ok {ok}"


def build_case_studies(
    *,
    closeout_rows: Sequence[Mapping[str, Any]],
    replay_rows: Sequence[Mapping[str, Any]],
    bias_rows: Sequence[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    replays = replay_index(replay_rows)
    studies: List[Dict[str, Any]] = []
    for row in closeout_rows:
        if str(row.get("action") or "") != "NO_candidate_shadow":
            continue
        key = (str(row.get("icao") or "").upper(), str(row.get("local_date") or ""), str(row.get("bucket_c") or ""))
        replay = replays.get(key, {})
        outcome = row.get("no_outcome")
        if outcome == "NO_win_real":
            lesson = "NO был правильной стороной: рынок держал YES выше нашей weather/model оценки, факт не добрал бакет."
        elif outcome == "NO_lose":
            lesson = "NO был бы плохой сделкой: факт подтвердил YES, такой паттерн надо ослаблять."
        else:
            lesson = "Кейс ещё pending/neutral: использовать только для наблюдения."
        studies.append(
            {
                "city": row.get("city"),
                "icao": row.get("icao"),
                "local_date": row.get("local_date"),
                "bucket_c": row.get("bucket_c"),
                "status": "closed" if row.get("closeout_available") else "pending",
                "why_model_no": row.get("short_reason") or "risk filter marked YES as overpriced",
                "model_context": {
                    "bias_gate_status": row.get("bias_gate_status"),
                    "bma_status": row.get("bma_status"),
                    "model_disagreement_status": row.get("model_disagreement_status"),
                    "city_bias_summary": city_bias_summary(bias_rows, str(row.get("icao") or "")),
                },
                "what_market_said": {
                    "yes_probability": row.get("market_probability"),
                    "no_price": row.get("no_price"),
                    "edge_pct": row.get("edge_pct"),
                },
                "what_weather_did": {
                    "fact_max_c": row.get("weather_fact_max_c"),
                    "fact_bucket_c": row.get("weather_fact_bucket_c"),
                    "settlement_yes": row.get("settlement_yes"),
                    "closeout_timestamp_utc": row.get("closeout_timestamp_utc"),
                },
                "final_outcome": outcome,
                "replay": {
                    "entry_no_price": replay.get("entry_no_price"),
                    "pnl_per_100": replay.get("pnl_per_100"),
                    "window_type": replay.get("window_type"),
                    "regime": replay.get("regime"),
                    "liquidity_model": replay.get("liquidity_model"),
                },
                "lesson": lesson,
                "polymarket_url": row.get("polymarket_url"),
            }
        )
    return sorted(studies, key=lambda row: (row.get("status") != "closed", str(row.get("icao")), str(row.get("bucket_c"))))


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    closed = [row for row in rows if row.get("status") == "closed"]
    pending = [row for row in rows if row.get("status") != "closed"]
    wins = [row for row in closed if row.get("final_outcome") == "NO_win_real"]
    losses = [row for row in closed if row.get("final_outcome") == "NO_lose"]
    total_pnl = sum(float((row.get("replay") or {}).get("pnl_per_100") or 0.0) for row in closed)
    return {
        "rows": len(rows),
        "closed": len(closed),
        "pending": len(pending),
        "no_wins": len(wins),
        "no_losses": len(losses),
        "total_pnl_per_100": round(total_pnl, 2),
        "focus_cities": sorted({row.get("icao") for row in rows if row.get("icao")}),
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 NO Case Studies",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. Case studies explain NO candidates; they are not orders.",
        "",
        "## Summary",
        "",
        f"- Cases: **{summary.get('rows')}**",
        f"- Closed / pending: **{summary.get('closed')} / {summary.get('pending')}**",
        f"- NO wins / losses: **{summary.get('no_wins')} / {summary.get('no_losses')}**",
        f"- Replay PnL per risk=100: **{money(summary.get('total_pnl_per_100'))}**",
        f"- Focus cities: `{summary.get('focus_cities')}`",
        "",
        "## Cases",
        "",
    ]
    for row in payload.get("rows") or []:
        market = row.get("what_market_said") or {}
        weather = row.get("what_weather_did") or {}
        replay = row.get("replay") or {}
        model = row.get("model_context") or {}
        lines.extend(
            [
                f"### {row.get('city')} / {row.get('icao')} {row.get('local_date')} bucket {row.get('bucket_c')}C",
                "",
                f"- Status: **{row.get('status')}**, outcome: **{row.get('final_outcome')}**",
                f"- Why NO: {row.get('why_model_no')}",
                f"- Model context: {model.get('city_bias_summary')}; BMA `{model.get('bma_status')}`, gate `{model.get('bias_gate_status')}`",
                f"- Market: YES {pct(market.get('yes_probability'))}, NO {pct(market.get('no_price'))}, edge {market.get('edge_pct')}pp",
                f"- Weather: fact max {weather.get('fact_max_c')}C, bucket {weather.get('fact_bucket_c')}C, settlement_yes={weather.get('settlement_yes')}",
                f"- Replay: NO entry {pct(replay.get('entry_no_price'))}, PnL {money(replay.get('pnl_per_100'))}, {replay.get('window_type')}/{replay.get('regime')}",
                f"- Lesson: {row.get('lesson')}",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def run_no_case_studies(
    *,
    closeout_json: Path = CLOSEOUT_JSON,
    no_replay_json: Path = NO_REPLAY_JSON,
    bias_matrix_json: Path = BIAS_MATRIX_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    closeout_payload = read_json(closeout_json, {})
    replay_payload = read_json(no_replay_json, {})
    bias_payload = read_json(bias_matrix_json, {})
    rows = build_case_studies(
        closeout_rows=closeout_payload.get("rows") if isinstance(closeout_payload.get("rows"), list) else [],
        replay_rows=replay_payload.get("rows") if isinstance(replay_payload.get("rows"), list) else [],
        bias_rows=bias_payload.get("rows") if isinstance(bias_payload.get("rows"), list) else [],
    )
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "no_avoid_closeout": str(closeout_json),
            "no_strategy_replay": str(no_replay_json),
            "herbie_bias_matrix": str(bias_matrix_json),
        },
        "summary": summarize(rows),
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_no_case_studies()
    summary = payload.get("summary") or {}
    print(
        "no_case_studies "
        f"cases={summary.get('rows')} "
        f"closed={summary.get('closed')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
