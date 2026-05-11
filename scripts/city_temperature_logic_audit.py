#!/usr/bin/env python3
"""Audit city temperature-outcome logic across visible Polymeteo cities.

Shadow/report-only helper. It checks whether the current state, feature log,
and bucket probabilities tell a coherent near-term Tmax story for operator
cards. It does not change live trading, alerts, or bot state.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


DAY_STATE_PATH = BASE_DIR / "data" / "day_state.json"
FEATURE_LOG_PATH = BASE_DIR / "data" / "dry_run_feature_log.jsonl"
REPORT_MD_PATH = BASE_DIR / "reports" / "analysis" / "city_temperature_logic_audit.md"
REPORT_CSV_PATH = BASE_DIR / "reports" / "analysis" / "city_temperature_logic_audit.csv"

CITY_ORDER = [
    "RJTT",
    "ZSPD",
    "LTFM",
    "EFHK",
    "UUWW",
    "LLBG",
    "EPWA",
    "EHAM",
    "LTAC",
    "EDDM",
    "EGLC",
    "LFPG",
    "LEMD",
]

CITY_NAMES = {
    "UUWW": "Moscow",
    "LLBG": "Tel Aviv",
    "LTFM": "Istanbul",
    "EGLC": "London",
    "ZSPD": "Shanghai",
    "RJTT": "Tokyo",
    "EDDM": "Munich",
    "LFPG": "Paris",
    "EPWA": "Warsaw",
    "EHAM": "Amsterdam",
    "LEMD": "Madrid",
    "LTAC": "Ankara",
    "EFHK": "Helsinki",
}


def _safe_float(value: Any) -> Optional[float]:
    try:
        if value in (None, "", "—"):
            return None
        result = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(result):
        return None
    return result


def _round_half_up(value: float) -> int:
    return int(math.floor(float(value) + 0.5))


def _fmt_temp(value: Any) -> str:
    number = _safe_float(value)
    return "" if number is None else f"{number:.1f}"


def _fmt_pct(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return ""
    if abs(number) <= 1.0:
        number *= 100.0
    return f"{number:.0f}%"


def _read_day_state() -> Dict[str, Dict[str, Any]]:
    if not DAY_STATE_PATH.exists():
        return {}
    return json.loads(DAY_STATE_PATH.read_text(encoding="utf-8"))


def _iter_jsonl(path: Path) -> Iterable[Dict[str, Any]]:
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _latest_feature_rows() -> Dict[str, Dict[str, Any]]:
    latest: Dict[str, Dict[str, Any]] = {}
    for row in _iter_jsonl(FEATURE_LOG_PATH):
        icao = str(row.get("icao") or "").upper()
        if icao:
            latest[icao] = row
    return latest


def _current_temp(state_row: Dict[str, Any], feature_row: Dict[str, Any]) -> Optional[float]:
    for value in (
        feature_row.get("current_temp_c"),
        state_row.get("wu_temp"),
        state_row.get("pws_temp"),
        (state_row.get("last_good_metar") or {}).get("temp_c"),
    ):
        number = _safe_float(value)
        if number is not None:
            return number
    return None


def _forecast_value(state_row: Dict[str, Any], feature_row: Dict[str, Any]) -> Optional[float]:
    for value in (
        feature_row.get("forecast_max_c"),
        feature_row.get("predicted_max_c"),
        (state_row.get("last_temperature_contract") or {}).get("display_tmax"),
        state_row.get("model_max_avg"),
    ):
        number = _safe_float(value)
        if number is not None:
            return number
    return None


def _model_high(state_row: Dict[str, Any]) -> Optional[float]:
    model_range = state_row.get("model_max_range")
    if isinstance(model_range, list) and len(model_range) >= 2:
        return _safe_float(model_range[1])
    values = [_safe_float(value) for value in (state_row.get("model_maxes") or {}).values()]
    values = [value for value in values if value is not None]
    return max(values) if values else None


def _bucket_prob_current(feature_row: Dict[str, Any]) -> Optional[float]:
    probs = feature_row.get("bucket_probs")
    if not isinstance(probs, dict):
        return None
    return _safe_float(probs.get("p_bucket_current"))


def _classify_story(
    *,
    day_max: Optional[float],
    current: Optional[float],
    forecast: Optional[float],
    model_high: Optional[float],
    phase: str,
    source_grade: str,
    contract_operator: str,
    our_prob: Optional[float],
    bucket_current: Optional[float],
) -> Dict[str, str]:
    reference_values = [value for value in (day_max, current, forecast) if value is not None]
    expected = max(reference_values) if reference_values else None
    likely_bucket = "" if expected is None else f"{_round_half_up(expected)}°C"
    warmest = max([value for value in (forecast, model_high) if value is not None], default=None)
    upper_risk = "low"
    if day_max is not None and warmest is not None:
        gap = warmest - day_max
        if gap >= 2.0:
            upper_risk = "high"
        elif gap >= 0.8:
            upper_risk = "medium"
    closed = phase in {"past_peak", "closing_day"}
    flags: List[str] = []
    if contract_operator == "exact" and our_prob is not None and bucket_current is not None:
        if abs(float(our_prob) - float(bucket_current)) > 0.05:
            flags.append("probability_display_guard")
    if contract_operator == "exceed":
        flags.append("threshold_contract")
    if source_grade == "C":
        flags.append("source_caution")
    if closed and upper_risk in {"medium", "high"}:
        flags.append("do_not_chase_upper_after_peak")
    if not closed and upper_risk in {"medium", "high"}:
        flags.append("show_upper_risk")
    if not flags:
        flags.append("coherent")

    if closed:
        story = f"скорее финал около {likely_bucket}; верх не догонять"
    elif upper_risk == "high":
        story = f"текущий бакет не финал, верхний риск до {_fmt_temp(warmest)}°C"
    elif upper_risk == "medium":
        story = f"ближайший исход около {likely_bucket}, но сосед сверху живой"
    else:
        story = f"ближайший исход около {likely_bucket}"
    return {"likely_bucket": likely_bucket, "upper_risk": upper_risk, "story": story, "flags": ", ".join(flags)}


def build_rows() -> List[Dict[str, Any]]:
    day_state = _read_day_state()
    features = _latest_feature_rows()
    rows: List[Dict[str, Any]] = []
    for icao in CITY_ORDER:
        state_row = day_state.get(icao) or {}
        feature_row = features.get(icao) or {}
        day_info = state_row.get("last_day_state_info") or {}
        source_qc = state_row.get("last_source_qc_info") or {}
        day_max = _safe_float(state_row.get("day_max"))
        current = _current_temp(state_row, feature_row)
        forecast = _forecast_value(state_row, feature_row)
        high = _model_high(state_row)
        phase = str(day_info.get("temperature_phase") or feature_row.get("temperature_phase") or "")
        source_grade = str(source_qc.get("source_quality_grade") or feature_row.get("source_quality_grade") or "")
        contract_operator = str(feature_row.get("contract_operator") or "")
        our_prob = _safe_float(feature_row.get("our_prob"))
        bucket_current = _bucket_prob_current(feature_row)
        story = _classify_story(
            day_max=day_max,
            current=current,
            forecast=forecast,
            model_high=high,
            phase=phase,
            source_grade=source_grade,
            contract_operator=contract_operator,
            our_prob=our_prob,
            bucket_current=bucket_current,
        )
        rows.append(
            {
                "icao": icao,
                "city": CITY_NAMES.get(icao, icao),
                "day_max_c": _fmt_temp(day_max),
                "current_c": _fmt_temp(current),
                "forecast_c": _fmt_temp(forecast),
                "model_high_c": _fmt_temp(high),
                "phase": phase,
                "source_grade": source_grade,
                "contract": (
                    f"{contract_operator}:{feature_row.get('contract_label')}"
                    if feature_row.get("contract_label")
                    else ""
                ),
                "market_prob": _fmt_pct(feature_row.get("market_prob")),
                "our_prob": _fmt_pct(our_prob),
                "bucket_current_prob": _fmt_pct(bucket_current),
                **story,
            }
        )
    return rows


def render_markdown(rows: List[Dict[str, Any]]) -> str:
    lines = [
        "# City Temperature Logic Audit",
        "",
        "Shadow/report-only audit. It checks whether cards should describe a near-term final bucket, upper risk, or closeout caution.",
        "",
        "| City | Tmax | Now | Forecast | Model high | Phase | Likely | Upper risk | Card story | Flags |",
        "| --- | ---: | ---: | ---: | ---: | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row['city']} (`{row['icao']}`) | {row['day_max_c']} | {row['current_c']} | "
            f"{row['forecast_c']} | {row['model_high_c']} | {row['phase']} | {row['likely_bucket']} | "
            f"{row['upper_risk']} | {row['story']} | `{row['flags']}` |"
        )
    lines.extend(
        [
            "",
            "## Meaning",
            "",
            "- `probability_display_guard`: exact-bucket probability must be shown from bucket probabilities, not from threshold memory.",
            "- `threshold_contract`: market contract is a threshold/tail contract, so bucket wording must not say exact final bucket.",
            "- `show_upper_risk`: card should explicitly warn that the current bucket may not be final.",
            "- `do_not_chase_upper_after_peak`: day is effectively past peak; do not treat model upside as a buy reason without fresh confirmation.",
            "- `source_caution`: source quality is weak enough that wording should stay cautious.",
        ]
    )
    return "\n".join(lines) + "\n"


def write_outputs(rows: List[Dict[str, Any]]) -> None:
    REPORT_CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0].keys()) if rows else []
    with REPORT_CSV_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    REPORT_MD_PATH.write_text(render_markdown(rows), encoding="utf-8")


def main() -> int:
    rows = build_rows()
    write_outputs(rows)
    flagged = sum(1 for row in rows if row.get("flags") != "coherent")
    print(f"cities={len(rows)} flagged={flagged} report={REPORT_MD_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
