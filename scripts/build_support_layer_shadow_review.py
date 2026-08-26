#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
from pathlib import Path
import sys
from typing import Dict, Iterable, List

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from forecast.project_model_signal import build_model_signal_summary  # noqa: E402
from forecast.project_range_hint import build_range_hint  # noqa: E402
from gates.project_support_layer_rollout import (  # noqa: E402
    card_model_signal_enabled,
    card_range_hint_enabled,
    model_confidence_shaping_enabled,
    pm_model_signal_enabled,
    pm_range_hint_enabled,
)

TRADE_FEED_PATH = REPO_ROOT / "runtime" / "polytrade_signals.json"

MODEL_REVIEW_PATH = REPO_ROOT / "reports" / "analysis" / "model_layer_review.md"
RANGE_REVIEW_PATH = REPO_ROOT / "reports" / "analysis" / "range_hint_layer_review.md"
SHADOW_PLAN_PATH = REPO_ROOT / "reports" / "analysis" / "shadow_rollout_plan.md"
SHADOW_CASES_PATH = REPO_ROOT / "reports" / "analysis" / "shadow_cases.csv"
DECISION_LOG_PATH = REPO_ROOT / "reports" / "analysis" / "decision_log.md"

SAMPLE_ICAOS = ["LLBG", "LTFM", "UUWW", "EGLC", "EFHK", "RJTT", "ZSPD", "EHAM", "LTAC"]


def load_trade_feed_rows() -> List[Dict[str, object]]:
    if not TRADE_FEED_PATH.exists():
        return []
    payload = json.loads(TRADE_FEED_PATH.read_text(encoding="utf-8"))
    return list(payload.get("cities") or [])


def build_shadow_rows(rows: Iterable[Dict[str, object]]) -> List[Dict[str, object]]:
    shadow_rows: List[Dict[str, object]] = []
    for row in rows:
        shadow_row = dict(row)
        model_summary = build_model_signal_summary(
            row.get("model_maxes"),
            model_avg=row.get("model_max_avg"),
            model_range=(row.get("model_range_low_c"), row.get("model_range_high_c")),
        )
        range_summary = build_range_hint(
            proxy_max_c=row.get("day_max"),
            forecast_max_c=row.get("predicted_max"),
            market_reference_max_c=row.get("market_reference_max_c"),
            next_level_c=row.get("next_level_target_c"),
            truth_status=row.get("temperature_truth_contract_status"),
            alert_status=row.get("temperature_alert_status"),
            decision_ladder=row.get("temperature_decision_ladder"),
            confidence=row.get("confidence"),
            temperature_phase=row.get("temperature_phase"),
        )
        shadow_row["shadow_model_agreement"] = model_summary.get("model_agreement")
        shadow_row["shadow_model_spread_c"] = model_summary.get("model_spread_c")
        shadow_row["shadow_model_summary_line"] = model_summary.get("summary_line")
        shadow_row["shadow_range_state"] = range_summary.get("range_state")
        shadow_row["shadow_range_hint"] = range_summary.get("range_hint")
        shadow_rows.append(shadow_row)
    return shadow_rows


def _safe_float(value) -> float | None:
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _sample_case(row: Dict[str, object]) -> str:
    truth = str(row.get("temperature_truth_contract_status") or "")
    confidence = _safe_float(row.get("confidence")) or 0.0
    model_divergence = str(row.get("shadow_model_agreement") or row.get("model_agreement") or "")
    if truth == "market_confirmed":
        return "safe_control"
    if truth == "blocked_by_source_mismatch":
        return "source_divergence"
    if truth == "pending_confirmation":
        return "pending_confirmation"
    if confidence < 60:
        return "low_confidence_proxy_only"
    if model_divergence == "notable":
        return "proxy_only_with_model_spread"
    return "proxy_only_open_day"


def _review_note(row: Dict[str, object]) -> str:
    truth = str(row.get("temperature_truth_contract_status") or "")
    model_divergence = str(row.get("shadow_model_agreement") or row.get("model_agreement") or "")
    range_state = str(row.get("shadow_range_state") or row.get("range_state") or "")
    if truth == "blocked_by_source_mismatch":
        return "Truth contract already blocks promotion; support layers must stay descriptive only."
    if truth in {"display_only", "pending_confirmation"} and range_state == "soft_rise":
        return "Range hint was too optimistic for an unconfirmed max; keep shadow-only."
    if model_divergence == "notable":
        return "Model spread is wide enough to lower interpretive confidence, but not to change truth."
    if truth == "market_confirmed":
        return "Good canary case for shadow comparison because truth path is clean."
    return "Useful diagnostic case, but not strong enough to justify live support wording."


def build_shadow_cases(rows: Iterable[Dict[str, object]]) -> List[Dict[str, object]]:
    by_icao = {str(row.get("icao") or ""): row for row in rows}
    selected = [by_icao[icao] for icao in SAMPLE_ICAOS if icao in by_icao]
    cases: List[Dict[str, object]] = []
    for row in selected:
        cases.append(
            {
                "icao": row.get("icao"),
                "city": row.get("city") or row.get("name"),
                "sample_case": _sample_case(row),
                "truth_status": row.get("temperature_truth_contract_status"),
                "alert_status": row.get("temperature_alert_status"),
                "confidence": row.get("confidence"),
                "model_agreement": row.get("shadow_model_agreement"),
                "model_spread_c": row.get("shadow_model_spread_c"),
                "range_state": row.get("shadow_range_state"),
                "range_hint": row.get("shadow_range_hint"),
                "live_card_render": "disabled_shadow_only",
                "live_pm_render": "disabled_shadow_only",
                "review_note": _review_note(row),
            }
        )
    return cases


def write_csv(path: Path, rows: List[Dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def render_model_review(rows: List[Dict[str, object]], cases: List[Dict[str, object]]) -> str:
    slight = sum(1 for row in rows if row.get("shadow_model_agreement") == "slight_divergence")
    notable = sum(1 for row in rows if row.get("shadow_model_agreement") == "notable_divergence")
    agreement = sum(1 for row in rows if row.get("shadow_model_agreement") == "agreement")
    insufficient = sum(1 for row in rows if row.get("shadow_model_agreement") == "insufficient")
    lines = [
        "# Model Layer Review",
        "",
        "## Static review",
        "",
        "- Priority rule exists: models are normalized and ordered by `_MODEL_PRIORITY` in `project_model_signal.py`.",
        "- Allowed role is clear: model layer is diagnostic-only and does not alter settlement/source truth objects.",
        "- The risky part was live influence on confidence wording; this review moved model-based confidence shaping behind a shadow-only gate.",
        "- Failure mode is now conservative: disagreement is still logged and exported, but it no longer changes live card or `/pm` text.",
        "",
        "## Shadow snapshot",
        "",
        f"- Cities reviewed: {len(rows)}",
        f"- Agreement: {agreement}",
        f"- Slight divergence: {slight}",
        f"- Notable divergence: {notable}",
        f"- Insufficient: {insufficient}",
        f"- Live card enabled: {card_model_signal_enabled()}",
        f"- Live /pm enabled: {pm_model_signal_enabled()}",
        f"- Live confidence shaping enabled: {model_confidence_shaping_enabled()}",
        "",
        "## Controlled city sample",
        "",
    ]
    for case in cases:
        lines.append(
            "- {icao} {city}: `{truth}` | model `{agreement}` spread {spread}°C -> {note}".format(
                icao=case["icao"],
                city=case["city"],
                truth=case["truth_status"],
                agreement=case["model_agreement"],
                spread=case["model_spread_c"],
                note=case["review_note"],
            )
        )
    lines.extend(
        [
            "",
            "## Decision",
            "",
            "- Verdict: **approve with edits**.",
            "- Rollout status: **shadow-only**.",
            "- Reason: layer is useful as a diagnostic, but current city set shows mostly slight/notable spread, so live wording gain is weaker than the risk of extra noise.",
            "",
        ]
    )
    return "\n".join(lines) + "\n"


def render_range_review(rows: List[Dict[str, object]], cases: List[Dict[str, object]]) -> str:
    soft_rise = sum(1 for row in rows if row.get("shadow_range_state") == "soft_rise")
    weak_lift = sum(1 for row in rows if row.get("shadow_range_state") == "weak_lift")
    flat = sum(1 for row in rows if row.get("shadow_range_state") == "flat")
    neutral = sum(1 for row in rows if row.get("shadow_range_state") == "neutral")
    lines = [
        "# Range Hint Layer Review",
        "",
        "## Static review",
        "",
        "- Range layer uses a fixed scenario dictionary: `soft_rise`, `weak_lift`, `flat`, `neutral`.",
        "- Truth contract remains primary: source mismatch already forces neutral wording.",
        "- The main risk was optimistic `soft_rise` language on unconfirmed `display_only` cities.",
        "- This review tightened failure mode: `display_only` and `pending_confirmation` now stay neutral by default and can rise only to a very soft weak-lift case.",
        "",
        "## Shadow snapshot",
        "",
        f"- Cities reviewed: {len(rows)}",
        f"- Soft rise: {soft_rise}",
        f"- Weak lift: {weak_lift}",
        f"- Flat: {flat}",
        f"- Neutral: {neutral}",
        f"- Live card enabled: {card_range_hint_enabled()}",
        f"- Live /pm enabled: {pm_range_hint_enabled()}",
        "",
        "## Controlled city sample",
        "",
    ]
    for case in cases:
        lines.append(
            "- {icao} {city}: `{truth}` | range `{state}` -> {hint}".format(
                icao=case["icao"],
                city=case["city"],
                truth=case["truth_status"],
                state=case["range_state"],
                hint=case["range_hint"],
            )
        )
    lines.extend(
        [
            "",
            "## Decision",
            "",
            "- Verdict: **approve with edits**.",
            "- Rollout status: **shadow-only**.",
            "- Reason: layer can help operator interpretation, but it is still extra wording; until it proves it never muddies the final conclusion, it should stay out of live cards.",
            "",
        ]
    )
    return "\n".join(lines) + "\n"


def render_shadow_rollout_plan() -> str:
    lines = [
        "# Shadow Rollout Plan",
        "",
        "1. Keep both layers in nightly reports and trade-feed exports only.",
        "2. Keep live card, `/pm`, and confidence shaping disabled while collecting shadow evidence.",
        "3. Compare the green canary subset (`LLBG`, `LTFM`, `UUWW`) for 5-7 daily cycles: no contradiction against final conclusion, no extra wording noise, no truth confusion.",
        "4. Review watch/block cases (`RJTT`, `ZSPD`, `EGLC`, `EFHK`, `EHAM`, `LTAC`) to confirm both layers stay descriptive under divergence, pending confirmation, and display-only conditions.",
        "5. Only then consider a canary live render for one layer at a time: first `range_hint`, later `model_signal`, never both at once.",
        "",
        "Current policy: both layers remain shadow-only.",
        "",
    ]
    return "\n".join(lines)


def render_decision_log() -> str:
    return "\n".join(
        [
            "# Decision Log",
            "",
            "| Layer | Decision | Current rollout | Why |",
            "|---|---|---|---|",
            "| Model Signal Layer | approve with edits | shadow-only | useful diagnostic, but live confidence shaping and extra wording were too risky before review |",
            "| Range Hint Layer | approve with edits | shadow-only | helpful laddering signal, but needed stricter neutral mode for unconfirmed cities |",
            "",
        ]
    )


def main() -> None:
    rows = build_shadow_rows(load_trade_feed_rows())
    cases = build_shadow_cases(rows)
    write_csv(SHADOW_CASES_PATH, cases)
    MODEL_REVIEW_PATH.write_text(render_model_review(rows, cases), encoding="utf-8")
    RANGE_REVIEW_PATH.write_text(render_range_review(rows, cases), encoding="utf-8")
    SHADOW_PLAN_PATH.write_text(render_shadow_rollout_plan(), encoding="utf-8")
    DECISION_LOG_PATH.write_text(render_decision_log(), encoding="utf-8")


if __name__ == "__main__":
    main()
