#!/usr/bin/env python3
"""City tail-risk board for weather-brain follow-up work.

This board aggregates existing tail flags from the 2.0 edge/tail surfaces into
one city-level quality view: which cities are tail-heavy, which tail error
dominates, and why they must stay blocked or study-only for now.

Read-only: no trading, no auto-trading, no live-state changes, no threshold
promotion, and no release from blocked/study_only states.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
EDGE_SCOREBOARD_JSON = ANALYSIS_DIR / "polymeteo_2_0_edge_scoreboard.json"
YES_LADDER_JSON = ANALYSIS_DIR / "polymeteo_2_0_yes_ladder_candidates.json"
HERBIE_RISK_JSON = ANALYSIS_DIR / "polymeteo_2_0_herbie_risk_filter.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_tail_risk_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_tail_risk_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_tail_risk_board.csv"

TAIL_FLAGS = {
    "thin_tail_contract",
    "far_above_market_leader",
    "far_above_observed_max",
    "against_strong_market_leader",
}

REPAIR_BY_FLAG = {
    "thin_tail_contract": "tighten_thin_tail_probability_floor",
    "far_above_market_leader": "tighten_market_leader_distance_gate",
    "far_above_observed_max": "tighten_observed_max_tail_gate",
    "against_strong_market_leader": "require_stronger_weather_vs_market_override",
}


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def split_flags(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if str(item)]
    text = str(value or "").strip()
    if not text:
        return []
    return [part.strip() for part in text.split(";") if part.strip()]


def tail_flags_from_row(row: Mapping[str, Any]) -> list[str]:
    raw = set(split_flags(row.get("warning_flags")))
    raw.update(split_flags(row.get("flags")))
    raw.update(split_flags(row.get("danger_flags")))
    raw.update(split_flags(row.get("caution")))
    return sorted(raw & TAIL_FLAGS)


def row_finality_bucket(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text == "confirmed":
        return "confirmed"
    if text == "provisional":
        return "provisional"
    return "pending"


def dominant_flag(counter: Counter[str]) -> str | None:
    if not counter:
        return None
    return sorted(counter.items(), key=lambda item: (-item[1], item[0]))[0][0]


def risk_state(*, confirmed_rows: int, confirmed_misses: int, confirmed_hits: int, provisional_rows: int, pending_rows: int, yes_blocked_rows: int, herbie_tail_rows: int) -> str:
    if confirmed_misses >= 2:
        return "confirmed_tail_heavy_keep_blocked"
    if confirmed_rows > 0 and confirmed_misses >= confirmed_hits:
        return "confirmed_tail_risk_keep_blocked"
    if provisional_rows + pending_rows >= 3 or yes_blocked_rows >= 3 or herbie_tail_rows >= 3:
        return "provisional_tail_risk_keep_study_only"
    if provisional_rows + pending_rows > 0 or yes_blocked_rows > 0 or herbie_tail_rows > 0:
        return "tail_watch_keep_study_only"
    return "tail_noise_low"


def release_state(state: str) -> str:
    if state == "tail_noise_low":
        return "no_tail_block_signal"
    if state == "confirmed_tail_heavy_keep_blocked":
        return "stay_blocked_confirmed_tail_heavy"
    if state == "confirmed_tail_risk_keep_blocked":
        return "stay_blocked_confirmed_tail_risk"
    return "stay_study_only_until_better_confirmed_hit_rate"


def build_payload(
    *,
    edge_scoreboard_json: Path = EDGE_SCOREBOARD_JSON,
    yes_ladder_json: Path = YES_LADDER_JSON,
    herbie_risk_json: Path = HERBIE_RISK_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    edge_rows = rows(read_json(edge_scoreboard_json))
    yes_rows = rows(read_json(yes_ladder_json))
    herbie_rows = rows(read_json(herbie_risk_json))

    cities: dict[str, dict[str, Any]] = {}

    def city_entry(icao: str, city: Any) -> dict[str, Any]:
        entry = cities.get(icao)
        if entry is None:
            entry = {
                "icao": icao,
                "city": city,
                "flag_counts": Counter(),
                "confirmed_tail_rows": 0,
                "confirmed_tail_hits": 0,
                "confirmed_tail_misses": 0,
                "provisional_tail_rows": 0,
                "provisional_tail_hits": 0,
                "provisional_tail_misses": 0,
                "pending_tail_rows": 0,
                "pending_tail_hits": 0,
                "pending_tail_misses": 0,
                "yes_blocked_tail_rows": 0,
                "herbie_tail_rows": 0,
                "herbie_high_risk_rows": 0,
                "max_tail_edge_pp": None,
                "sample_flags": [],
            }
            cities[icao] = entry
        if not entry.get("city") and city:
            entry["city"] = city
        return entry

    for row in edge_rows:
        icao = str(row.get("icao") or "").strip().upper()
        if not icao or str(row.get("edge_status") or "") != "study_only":
            continue
        flags = tail_flags_from_row(row)
        if not flags:
            continue
        entry = city_entry(icao, row.get("city"))
        finality = row_finality_bucket(row.get("truth_finality"))
        resolved = bool(row.get("yes_resolved"))
        if finality == "confirmed":
            entry["confirmed_tail_rows"] += 1
            if resolved:
                entry["confirmed_tail_hits"] += 1
            else:
                entry["confirmed_tail_misses"] += 1
        elif finality == "provisional":
            entry["provisional_tail_rows"] += 1
            if resolved:
                entry["provisional_tail_hits"] += 1
            else:
                entry["provisional_tail_misses"] += 1
        else:
            entry["pending_tail_rows"] += 1
            if resolved:
                entry["pending_tail_hits"] += 1
            else:
                entry["pending_tail_misses"] += 1
        entry["flag_counts"].update(flags)
        edge_pp = safe_float(row.get("edge_pct"))
        if edge_pp is not None and (entry["max_tail_edge_pp"] is None or edge_pp > entry["max_tail_edge_pp"]):
            entry["max_tail_edge_pp"] = edge_pp
        if len(entry["sample_flags"]) < 5:
            entry["sample_flags"].append(
                {
                    "local_date": row.get("local_date"),
                    "bucket_c": row.get("bucket_c"),
                    "flags": flags,
                    "truth_finality": row.get("truth_finality"),
                    "yes_resolved": row.get("yes_resolved"),
                }
            )

    for row in yes_rows:
        icao = str(row.get("icao") or "").strip().upper()
        if not icao or str(row.get("yes_lr_state") or "") != "YES_BLOCKED":
            continue
        flags = tail_flags_from_row(row)
        if not flags:
            continue
        entry = city_entry(icao, row.get("city"))
        entry["yes_blocked_tail_rows"] += 1
        entry["flag_counts"].update(flags)

    for row in herbie_rows:
        icao = str(row.get("icao") or "").strip().upper()
        if not icao:
            continue
        flags = tail_flags_from_row(row)
        if not flags:
            continue
        entry = city_entry(icao, row.get("city"))
        entry["herbie_tail_rows"] += 1
        if str(row.get("severity") or "").lower() == "high":
            entry["herbie_high_risk_rows"] += 1
        entry["flag_counts"].update(flags)

    out_rows: list[dict[str, Any]] = []
    for icao, entry in cities.items():
        flag_counter = entry["flag_counts"]
        main_flag = dominant_flag(flag_counter)
        state = risk_state(
            confirmed_rows=entry["confirmed_tail_rows"],
            confirmed_misses=entry["confirmed_tail_misses"],
            confirmed_hits=entry["confirmed_tail_hits"],
            provisional_rows=entry["provisional_tail_rows"],
            pending_rows=entry["pending_tail_rows"],
            yes_blocked_rows=entry["yes_blocked_tail_rows"],
            herbie_tail_rows=entry["herbie_tail_rows"],
        )
        out_rows.append(
            {
                "icao": icao,
                "city": entry["city"],
                "risk_state": state,
                "release_state": release_state(state),
                "dominant_tail_flag": main_flag,
                "repair_action": REPAIR_BY_FLAG.get(main_flag, "collect_more_confirmed_tail_truth"),
                "tail_flag_counts": dict(sorted(flag_counter.items())),
                "confirmed_tail_rows": entry["confirmed_tail_rows"],
                "confirmed_tail_hits": entry["confirmed_tail_hits"],
                "confirmed_tail_misses": entry["confirmed_tail_misses"],
                "provisional_tail_rows": entry["provisional_tail_rows"],
                "provisional_tail_hits": entry["provisional_tail_hits"],
                "provisional_tail_misses": entry["provisional_tail_misses"],
                "pending_tail_rows": entry["pending_tail_rows"],
                "pending_tail_hits": entry["pending_tail_hits"],
                "pending_tail_misses": entry["pending_tail_misses"],
                "yes_blocked_tail_rows": entry["yes_blocked_tail_rows"],
                "herbie_tail_rows": entry["herbie_tail_rows"],
                "herbie_high_risk_rows": entry["herbie_high_risk_rows"],
                "max_tail_edge_pp": entry["max_tail_edge_pp"],
                "sample_flags": entry["sample_flags"],
                "keep_blocked": state in {"confirmed_tail_heavy_keep_blocked", "confirmed_tail_risk_keep_blocked"},
                "keep_study_only": state in {"provisional_tail_risk_keep_study_only", "tail_watch_keep_study_only"},
                "no_auto_trading": True,
                "do_not_raise_thresholds": True,
                "do_not_promote_provisional_rows": True,
                "requires_better_confirmed_only_hit_rate": state != "tail_noise_low",
            }
        )

    state_rank = {
        "confirmed_tail_heavy_keep_blocked": 0,
        "confirmed_tail_risk_keep_blocked": 1,
        "provisional_tail_risk_keep_study_only": 2,
        "tail_watch_keep_study_only": 3,
        "tail_noise_low": 4,
    }
    out_rows.sort(
        key=lambda row: (
            state_rank.get(str(row.get("risk_state")), 9),
            -(row.get("confirmed_tail_misses") or 0),
            -((row.get("provisional_tail_rows") or 0) + (row.get("pending_tail_rows") or 0)),
            str(row.get("icao")),
        )
    )

    by_state = Counter(str(row.get("risk_state")) for row in out_rows)
    top_noisy = [
        {
            "icao": row["icao"],
            "confirmed_tail_misses": row["confirmed_tail_misses"],
            "provisional_tail_rows": row["provisional_tail_rows"],
            "pending_tail_rows": row["pending_tail_rows"],
            "dominant_tail_flag": row["dominant_tail_flag"],
        }
        for row in out_rows[:10]
    ]
    return {
        "schema_version": 1,
        "generated_at_utc": generated_at_utc or now_utc(),
        "mode": "weather_brain_tail_risk_board",
        "read_only": True,
        "model_quality_only": True,
        "no_auto_trading": True,
        "no_live_state_changes": True,
        "summary": {
            "rows": len(out_rows),
            "by_risk_state": dict(by_state),
            "tail_heavy_icaos": [row["icao"] for row in out_rows if row.get("risk_state") in {"confirmed_tail_heavy_keep_blocked", "confirmed_tail_risk_keep_blocked", "provisional_tail_risk_keep_study_only"}],
            "confirmed_tail_heavy_icaos": [row["icao"] for row in out_rows if row.get("risk_state") in {"confirmed_tail_heavy_keep_blocked", "confirmed_tail_risk_keep_blocked"}],
            "study_only_tail_icaos": [row["icao"] for row in out_rows if row.get("keep_study_only")],
            "must_remain_blocked_icaos": [row["icao"] for row in out_rows if row.get("keep_blocked") or row.get("keep_study_only")],
            "top_noisy_cities": top_noisy,
        },
        "rows": out_rows,
        "source_paths": {
            "edge_scoreboard_json": str(edge_scoreboard_json),
            "yes_ladder_json": str(yes_ladder_json),
            "herbie_risk_json": str(herbie_risk_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Tail Risk Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **city tail-risk audit**. Keep tail-heavy cities blocked/study-only until confirmed-only quality improves.",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- By risk state: `{summary.get('by_risk_state')}`",
        f"- Must remain blocked/study-only: `{summary.get('must_remain_blocked_icaos')}`",
        "",
        "| Risk state | ICAO | City | Dominant flag | Confirmed misses | Prov rows | YES blocked | Repair |",
        "|---|---:|---|---|---:|---:|---:|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {state} | `{icao}` | {city} | {flag} | {cmiss} | {prov} | {blocked} | {repair} |".format(
                state=row.get("risk_state"),
                icao=row.get("icao"),
                city=row.get("city"),
                flag=row.get("dominant_tail_flag"),
                cmiss=row.get("confirmed_tail_misses"),
                prov=row.get("provisional_tail_rows"),
                blocked=row.get("yes_blocked_tail_rows"),
                repair=row.get("repair_action"),
            )
        )
    return "\n".join(lines) + "\n"


CSV_FIELDS = [
    "risk_state",
    "release_state",
    "icao",
    "city",
    "dominant_tail_flag",
    "repair_action",
    "confirmed_tail_rows",
    "confirmed_tail_hits",
    "confirmed_tail_misses",
    "provisional_tail_rows",
    "provisional_tail_hits",
    "provisional_tail_misses",
    "pending_tail_rows",
    "pending_tail_hits",
    "pending_tail_misses",
    "yes_blocked_tail_rows",
    "herbie_tail_rows",
    "herbie_high_risk_rows",
    "max_tail_edge_pp",
    "keep_blocked",
    "keep_study_only",
    "requires_better_confirmed_only_hit_rate",
]


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def run_weather_brain_tail_risk_board() -> dict[str, Any]:
    payload = build_payload()
    write_outputs(payload)
    return payload


def main() -> int:
    payload = run_weather_brain_tail_risk_board()
    print(f"weather_brain_tail_risk_board {json.dumps(payload.get('summary', {}), ensure_ascii=False, sort_keys=True)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
