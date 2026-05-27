#!/usr/bin/env python3
"""City-level trading radar from Herbie/BMA/risk replay.

The radar is a human working table, not an execution system. It answers:
where do we look for YES, where do we look for NO, and where do we only watch?
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


NO_AVOID_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_replay.json"
BMA_WEIGHTS_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_bma_lite_weights.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_city_trust_radar.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_city_trust_radar.md"
TODAY_JSON = BASE_DIR / "reports" / "analysis" / "city_radar_today.json"
TODAY_MD = BASE_DIR / "reports" / "analysis" / "city_radar_today.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return default


def safe_float(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def pct(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    if abs(parsed) <= 1.0:
        parsed *= 100.0
    return f"{parsed:.0f}%"


def bma_city_index(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Mapping[str, Any]]:
    indexed: Dict[str, Mapping[str, Any]] = {}
    for row in rows:
        if str(row.get("window_type") or "") != "all_cycles":
            continue
        if str(row.get("regime") or "") != "all_regimes":
            continue
        city_id = str(row.get("city_id") or "").upper()
        if city_id:
            indexed[city_id] = row
    return indexed


def classify_city(
    *,
    no_candidates: int,
    no_wins: int,
    no_losses: int,
    avoid_yes: int,
    saved_yes_losses: int,
    missed_yes_winners: int,
    bma_status: str,
    recommended_weight: Optional[float],
) -> Dict[str, str]:
    no_signal = "нет"
    yes_signal = "не усиливать"
    default = "WAIT"
    herbie = "справочно"
    reason_parts: List[str] = []

    if no_candidates > 0:
        no_signal = "смотреть NO"
        default = "NO/WAIT"
        reason_parts.append(f"есть NO-кандидаты: {no_candidates}")
    if no_wins > 0:
        no_signal = "приоритет NO shadow"
        reason_parts.append(f"NO уже выигрывал {no_wins}/{no_wins + no_losses}")
    if avoid_yes > 0 and no_candidates == 0:
        no_signal = "только avoid"
        default = "WAIT"
        reason_parts.append(f"avoid_yes: {avoid_yes}")
    if saved_yes_losses > missed_yes_winners and saved_yes_losses > 0:
        reason_parts.append(f"avoid спасал YES {saved_yes_losses}/{saved_yes_losses + missed_yes_winners}")

    if bma_status == "observe_only_bias_gate":
        herbie = "опасен: bias-gate"
        reason_parts.append("bias-gate не даёт усиливать")
    elif bma_status == "reference_only":
        herbie = "мало фактов"
        reason_parts.append("Herbie только справочно")
    elif bma_status == "low_weight_voice":
        herbie = "низкий вес"
        if (recommended_weight or 0.0) >= 0.25 and no_candidates == 0 and avoid_yes == 0:
            yes_signal = "можно искать осторожно"
            default = "YES/WATCH"
            reason_parts.append("нет свежих риск-флагов")

    if not reason_parts:
        reason_parts.append("нет сильного торгового сигнала")

    if default == "NO/WAIT":
        city_status = "search_no"
        battle_side = "NO"
        battle_label = "NO / WAIT"
    elif default == "YES/WATCH":
        city_status = "search_yes"
        battle_side = "YES"
        battle_label = "YES / WATCH"
    elif "опасен" in herbie:
        city_status = "herbie_dangerous"
        battle_side = "WAIT"
        battle_label = "WAIT"
    else:
        city_status = "wait"
        battle_side = "WATCH"
        battle_label = "только наблюдать"

    if "опасен" in herbie or (recommended_weight or 0.0) <= 0.1:
        trust_level = "low"
    elif (recommended_weight or 0.0) >= 0.3 and city_status in {"search_yes", "search_no"}:
        trust_level = "high"
    else:
        trust_level = "medium"

    return {
        "city_status": city_status,
        "trust_level": trust_level,
        "yes_zone": yes_signal,
        "no_zone": no_signal,
        "default_side": default,
        "battle_side": battle_side,
        "battle_label": battle_label,
        "herbie_trust": herbie,
        "comment": "; ".join(reason_parts[:3]),
    }


def build_radar_rows(
    *,
    no_avoid_rows: Sequence[Mapping[str, Any]],
    bma_rows: Sequence[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    city_names: Dict[str, str] = {}
    for row in no_avoid_rows:
        icao = str(row.get("icao") or "").upper()
        if not icao:
            continue
        grouped[icao].append(row)
        city_names[icao] = str(row.get("city") or icao)

    bma = bma_city_index(bma_rows)
    for icao, row in bma.items():
        grouped.setdefault(icao, [])
        city_names.setdefault(icao, str(row.get("city") or icao))

    radar: List[Dict[str, Any]] = []
    for icao, rows in grouped.items():
        no_candidates = sum(1 for row in rows if row.get("action") == "NO_candidate_shadow")
        no_wins = sum(
            1
            for row in rows
            if row.get("action") == "NO_candidate_shadow"
            and row.get("confirmed_final")
            and row.get("no_won") is True
        )
        no_losses = sum(
            1
            for row in rows
            if row.get("action") == "NO_candidate_shadow"
            and row.get("confirmed_final")
            and row.get("no_won") is False
        )
        avoid_yes = sum(1 for row in rows if row.get("action") == "avoid_yes")
        saved_yes_losses = sum(
            1
            for row in rows
            if row.get("action") == "avoid_yes"
            and row.get("confirmed_final")
            and row.get("yes_resolved") is False
        )
        missed_yes_winners = sum(
            1
            for row in rows
            if row.get("action") == "avoid_yes"
            and row.get("confirmed_final")
            and row.get("yes_resolved") is True
        )
        bma_row = bma.get(icao, {})
        recommended_weight = safe_float(bma_row.get("recommended_weight"))
        klass = classify_city(
            no_candidates=no_candidates,
            no_wins=no_wins,
            no_losses=no_losses,
            avoid_yes=avoid_yes,
            saved_yes_losses=saved_yes_losses,
            missed_yes_winners=missed_yes_winners,
            bma_status=str(bma_row.get("bma_status") or ""),
            recommended_weight=recommended_weight,
        )
        radar.append(
            {
                "icao": icao,
                "city": city_names.get(icao, icao),
                "rows": len(rows),
                "no_candidates": no_candidates,
                "no_wins": no_wins,
                "no_losses": no_losses,
                "avoid_yes": avoid_yes,
                "saved_yes_losses": saved_yes_losses,
                "missed_yes_winners": missed_yes_winners,
                "bma_status": bma_row.get("bma_status"),
                "recommended_weight": recommended_weight,
                **klass,
            }
        )
    return sorted(
        radar,
        key=lambda row: (
            {"NO/WAIT": 0, "YES/WATCH": 1, "WAIT": 2}.get(str(row.get("default_side")), 3),
            -int(row.get("no_candidates") or 0),
            -int(row.get("saved_yes_losses") or 0),
            str(row.get("icao") or ""),
        ),
    )


def summarize(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    return {
        "cities": len(rows),
        "default_side": dict(defaultdict(int, {side: sum(1 for row in rows if row.get("default_side") == side) for side in {str(row.get("default_side")) for row in rows}})),
        "city_status": dict(
            defaultdict(
                int,
                {status: sum(1 for row in rows if row.get("city_status") == status) for status in {str(row.get("city_status")) for row in rows}},
            )
        ),
        "no_focus_cities": [row.get("icao") for row in rows if str(row.get("default_side")) == "NO/WAIT"],
        "yes_watch_cities": [row.get("icao") for row in rows if str(row.get("default_side")) == "YES/WATCH"],
        "observe_cities": [row.get("icao") for row in rows if str(row.get("default_side")) == "WAIT"],
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 City Trust Radar",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. The radar is for daily focus, not execution.",
        "",
        "## Summary",
        "",
        f"- Cities: **{summary.get('cities')}**",
        f"- Default sides: `{summary.get('default_side')}`",
        f"- City status: `{summary.get('city_status')}`",
        f"- NO focus: `{summary.get('no_focus_cities')}`",
        f"- YES watch: `{summary.get('yes_watch_cities')}`",
        f"- Observe only: `{summary.get('observe_cities')}`",
        "",
        "## Radar",
        "",
        "| City | Status | Trust | Коротко | Деньги | YES | NO | Herbie | Weight | Why |",
        "|---|---|---|---|---|---|---|---|---:|---|",
    ]
    for row in payload.get("rows") or []:
        lines.append(
            f"| {row.get('city')} / {row.get('icao')} | {row.get('city_status')} | {row.get('trust_level')} | {row.get('battle_label')} | {row.get('default_side')} | "
            f"{row.get('yes_zone')} | {row.get('no_zone')} | {row.get('herbie_trust')} | "
            f"{pct(row.get('recommended_weight'))} | {row.get('comment')} |"
        )
    lines.extend(
        [
            "",
            "## Reading",
            "",
            "- `NO/WAIT` means we first look for overpriced/dead YES buckets and only then decide whether NO is real.",
            "- `YES/WATCH` means Herbie can be a weak voice, but not a standalone trigger.",
            "- `WAIT` means the city is mainly observation/training for now.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def run_city_trust_radar(
    *,
    no_avoid_json: Path = NO_AVOID_JSON,
    bma_json: Path = BMA_WEIGHTS_JSON,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    no_avoid_payload = read_json(no_avoid_json, {})
    bma_payload = read_json(bma_json, {})
    no_avoid_rows = no_avoid_payload.get("rows") if isinstance(no_avoid_payload.get("rows"), list) else []
    bma_rows = bma_payload.get("weights") if isinstance(bma_payload.get("weights"), list) else []
    rows = build_radar_rows(no_avoid_rows=no_avoid_rows, bma_rows=bma_rows)
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "no_avoid_replay": str(no_avoid_json),
            "bma_lite_weights": str(bma_json),
        },
        "summary": summarize(rows),
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    markdown = render_markdown(payload)
    output_md.write_text(markdown, encoding="utf-8")
    TODAY_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    TODAY_MD.write_text(markdown, encoding="utf-8")
    return payload


def main() -> int:
    payload = run_city_trust_radar()
    summary = payload.get("summary") or {}
    print(
        "city_trust_radar "
        f"cities={summary.get('cities')} "
        f"no_focus={len(summary.get('no_focus_cities') or [])} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
