#!/usr/bin/env python3
"""Read-only evidence-quality board for blocked strict paper rows.

This board joins the open-window blocker board with weather brain, source,
market, strategy, and pre-flip evidence. It is diagnostic only: no Telegram
sends, orders, risk changes, live toggles, or gate weakening.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
BLOCKER_JSON = ANALYSIS_DIR / "weather_brain_strict_window_blocker_board.json"
STRICT_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
DECISION_JSON = ANALYSIS_DIR / "weather_brain_decision_board.json"
SOURCE_JSON = ANALYSIS_DIR / "source_conflict_resolution_board.json"
CORE_VS_MARKET_JSON = ANALYSIS_DIR / "core_vs_market_board.json"
ALIGNMENT_JSON = ANALYSIS_DIR / "weather_brain_strategy_alignment_board.json"
PRE_FLIP_JSON = ANALYSIS_DIR / "weather_brain_pre_flip_alert_board.json"
OUTPUT_JSON = ANALYSIS_DIR / "weather_brain_strict_evidence_quality_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_brain_strict_evidence_quality_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_brain_strict_evidence_quality_board.csv"

CSV_FIELDS = [
    "rank",
    "evidence_status",
    "evidence_gap_count",
    "evidence_gaps",
    "next_safe_action",
    "icao",
    "city",
    "local_date",
    "strategy",
    "city_timing_status",
    "window_blocker_class",
    "paper_permission",
    "paper_outcome",
    "brain_verdict",
    "source_trust",
    "source_status",
    "source_next_action",
    "core_confidence",
    "probability_method",
    "preflip_probability_method",
    "preflip_market_verdict",
    "strategy_decision",
    "weather_brain_gate",
    "strategy_bucket",
    "brain_primary_bucket",
    "brain_runner_buckets",
    "strategy_blockers",
    "preflip_blockers",
]


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if value in (None, ""):
        return []
    return [value]


def first_non_empty(*values: Any) -> Any:
    for value in values:
        if value not in (None, "", [], {}):
            return value
    return None


def row_key(row: Mapping[str, Any]) -> tuple[str, str]:
    return (as_text(row.get("icao")), as_text(row.get("local_date")))


def strategy_key(row: Mapping[str, Any]) -> tuple[str, str, str]:
    return (*row_key(row), as_text(row.get("strategy")))


def index_latest(source_rows: Iterable[Mapping[str, Any]], *, by_strategy: bool = False) -> dict[tuple[str, ...], Mapping[str, Any]]:
    out: dict[tuple[str, ...], Mapping[str, Any]] = {}
    for row in source_rows:
        key = strategy_key(row) if by_strategy else row_key(row)
        if key[0] and key[1]:
            out[key] = row
    return out


def index_source_rows(source_rows: Iterable[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    out: dict[str, Mapping[str, Any]] = {}
    for row in source_rows:
        icao = as_text(row.get("icao"))
        if icao:
            out[icao] = row
    return out


def core_market_rows_for(source_rows: Iterable[Mapping[str, Any]], icao: str, local_date: str) -> list[Mapping[str, Any]]:
    return [
        row
        for row in source_rows
        if as_text(row.get("icao")) == icao and as_text(row.get("local_date")) == local_date
    ]


def has_fallback_probability(*methods: Any) -> bool:
    return any(as_text(method).startswith("fallback_") for method in methods if method not in (None, ""))


def has_low_core_confidence(*values: Any) -> bool:
    lowered = [as_text(value).lower() for value in values if value not in (None, "")]
    return any("low" in value or "blocked" in value or "fragile" in value for value in lowered)


def unique_texts(values: Iterable[Any]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        text = as_text(value)
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out


def gap_next_action(gaps: list[str]) -> str:
    if "source_warning" in gaps:
        return "review source coverage and scan freshness before paper promotion"
    if "fallback_probability_surface" in gaps:
        return "replace fallback probability evidence before strict paper promotion"
    if "missing_current_pre_helicopter_signal" in gaps:
        return "wait for or repair current pre-helicopter signal evidence"
    if "brain_uncertain" in gaps:
        return "keep review-only until weather brain leaves uncertain mode"
    if "strategy_contradicts_weather_brain" in gaps:
        return "repair strategy-to-brain bucket alignment before promotion"
    return "keep row diagnostic-only until all evidence gaps clear"


def evidence_status(gaps: list[str]) -> str:
    hard = {
        "source_warning",
        "fallback_probability_surface",
        "missing_current_pre_helicopter_signal",
        "strategy_contradicts_weather_brain",
    }
    if hard.intersection(gaps):
        return "not_promotable"
    if gaps:
        return "review_only"
    return "evidence_clean"


def compact_evidence_row(
    blocker_row: Mapping[str, Any],
    *,
    rank: int,
    decision: Mapping[str, Any] | None,
    source: Mapping[str, Any] | None,
    alignment: Mapping[str, Any] | None,
    pre_flip: Mapping[str, Any] | None,
    core_rows: list[Mapping[str, Any]],
    strict_row: Mapping[str, Any] | None,
) -> dict[str, Any]:
    decision = decision or {}
    source = source or {}
    alignment = alignment or {}
    pre_flip = pre_flip or {}
    strict_row = strict_row or {}

    strategy_blockers = unique_texts(as_list(first_non_empty(alignment.get("strategy_blockers"), strict_row.get("strategy_blockers"))))
    preflip_blockers = unique_texts(as_list(pre_flip.get("blockers")))
    core_market_verdicts = unique_texts(row.get("market_verdict") for row in core_rows)
    core_probability_methods = unique_texts(row.get("probability_method") for row in core_rows)

    brain_verdict = first_non_empty(
        blocker_row.get("brain_verdict"),
        strict_row.get("current_brain_verdict"),
        strict_row.get("brain_verdict"),
        alignment.get("brain_verdict"),
        decision.get("brain_verdict"),
        pre_flip.get("brain_verdict"),
    )
    source_trust = first_non_empty(
        strict_row.get("current_source_trust"),
        decision.get("source_trust"),
        alignment.get("brain_source_trust"),
    )
    core_confidence = first_non_empty(
        strict_row.get("preflip_candidate_core_confidence"),
        decision.get("core_confidence"),
        alignment.get("brain_confidence"),
        pre_flip.get("brain_confidence"),
        *(row.get("core_confidence") for row in core_rows),
    )
    probability_method = first_non_empty(decision.get("probability_method"), *(row.get("probability_method") for row in core_rows))
    preflip_probability_method = strict_row.get("preflip_candidate_probability_method")
    preflip_market_verdict = strict_row.get("preflip_candidate_market_verdict")
    source_status = source.get("status")
    weather_brain_gate = first_non_empty(strict_row.get("weather_brain_gate"), alignment.get("weather_brain_gate"))

    raw_gaps: list[str] = []
    if as_text(brain_verdict) == "brain_uncertain":
        raw_gaps.append("brain_uncertain")
    if as_text(source_status) in {"warning", "blocked", "repair_required"}:
        raw_gaps.append("source_warning")
    if as_text(source_trust) in {"low_or_watch_weather_trust", "source_repair_required"}:
        raw_gaps.append("low_source_trust")
    if has_fallback_probability(probability_method, preflip_probability_method, *core_probability_methods):
        raw_gaps.append("fallback_probability_surface")
    if has_low_core_confidence(core_confidence):
        raw_gaps.append("low_core_confidence")
    if as_text(preflip_market_verdict) == "core_probability_too_low" or "core_probability_too_low" in core_market_verdicts:
        raw_gaps.append("core_probability_too_low")
    if any("missing_current_pre_helicopter_signal" in blocker for blocker in strategy_blockers + preflip_blockers):
        raw_gaps.append("missing_current_pre_helicopter_signal")
    if as_text(weather_brain_gate) == "strategy_contradicts_weather_brain":
        raw_gaps.append("strategy_contradicts_weather_brain")
    if as_text(weather_brain_gate) == "runner_visible_but_brain_uncertain":
        raw_gaps.append("runner_visible_but_brain_uncertain")
    if as_text(blocker_row.get("window_blocker_class")) == "strategy_not_selected":
        raw_gaps.append("strategy_not_selected")
    if bool(first_non_empty(strict_row.get("preflip_model_quality_only"), blocker_row.get("preflip_model_quality_only"))):
        raw_gaps.append("model_quality_only")

    gaps = unique_texts(raw_gaps)
    out = {
        "rank": rank,
        "evidence_status": evidence_status(gaps),
        "evidence_gap_count": len(gaps),
        "evidence_gaps": ",".join(gaps),
        "next_safe_action": gap_next_action(gaps),
        "icao": blocker_row.get("icao"),
        "city": blocker_row.get("city"),
        "local_date": blocker_row.get("local_date"),
        "strategy": blocker_row.get("strategy"),
        "city_timing_status": blocker_row.get("city_timing_status"),
        "window_blocker_class": blocker_row.get("window_blocker_class"),
        "paper_permission": blocker_row.get("paper_permission"),
        "paper_outcome": blocker_row.get("paper_outcome"),
        "brain_verdict": brain_verdict,
        "source_trust": source_trust,
        "source_status": source_status,
        "source_next_action": source.get("next_action"),
        "core_confidence": core_confidence,
        "probability_method": probability_method,
        "preflip_probability_method": preflip_probability_method,
        "preflip_market_verdict": preflip_market_verdict,
        "strategy_decision": first_non_empty(strict_row.get("strategy_decision"), alignment.get("strategy_decision")),
        "weather_brain_gate": weather_brain_gate,
        "strategy_bucket": first_non_empty(blocker_row.get("strategy_bucket"), strict_row.get("strategy_bucket"), alignment.get("strategy_bucket")),
        "brain_primary_bucket": first_non_empty(alignment.get("brain_primary_bucket"), decision.get("primary_bucket"), pre_flip.get("primary_bucket")),
        "brain_runner_buckets": first_non_empty(alignment.get("brain_runner_buckets"), decision.get("runner_up_buckets")),
        "strategy_blockers": ",".join(strategy_blockers),
        "preflip_blockers": ",".join(preflip_blockers),
    }
    return {key: value for key, value in out.items() if value not in (None, "", [], {})}


def build_payload() -> dict[str, Any]:
    blocker_payload = read_json(BLOCKER_JSON)
    strict_payload = read_json(STRICT_JSON)
    decision_payload = read_json(DECISION_JSON)
    source_payload = read_json(SOURCE_JSON)
    core_payload = read_json(CORE_VS_MARKET_JSON)
    alignment_payload = read_json(ALIGNMENT_JSON)
    pre_flip_payload = read_json(PRE_FLIP_JSON)

    blocker_rows = rows(blocker_payload)
    strict_rows = rows(strict_payload)
    decision_by_key = index_latest(rows(decision_payload))
    source_by_icao = index_source_rows(rows(source_payload))
    alignment_by_strategy = index_latest(rows(alignment_payload), by_strategy=True)
    pre_flip_by_key = index_latest(rows(pre_flip_payload))
    strict_by_strategy = index_latest(strict_rows, by_strategy=True)
    core_rows = rows(core_payload)

    entry_rows = [
        row
        for row in blocker_rows
        if as_text(row.get("city_timing_status")) == "entry_window"
        and as_text(row.get("paper_outcome")) == "paper_pending_truth"
    ]
    if not entry_rows:
        entry_rows = [
            row
            for row in blocker_rows
            if as_text(row.get("city_timing_status")) == "entry_window"
        ]

    evidence_rows = []
    for idx, row in enumerate(entry_rows[:50], start=1):
        key = row_key(row)
        skey = strategy_key(row)
        evidence_rows.append(
            compact_evidence_row(
                row,
                rank=idx,
                decision=decision_by_key.get(key),
                source=source_by_icao.get(key[0]),
                alignment=alignment_by_strategy.get(skey),
                pre_flip=pre_flip_by_key.get(key),
                core_rows=core_market_rows_for(core_rows, key[0], key[1]),
                strict_row=strict_by_strategy.get(skey),
            )
        )

    gap_counter: Counter[str] = Counter()
    for row in evidence_rows:
        gap_counter.update(gap for gap in as_text(row.get("evidence_gaps")).split(",") if gap)

    status_counter = Counter(as_text(row.get("evidence_status")) for row in evidence_rows)
    blocker_summary = blocker_payload.get("summary") if isinstance(blocker_payload.get("summary"), Mapping) else {}
    strict_summary = strict_payload.get("summary") if isinstance(strict_payload.get("summary"), Mapping) else {}

    summary_payload = {
        "source_blocker_generated_at_utc": blocker_payload.get("generated_at_utc"),
        "source_strict_generated_at_utc": strict_payload.get("generated_at_utc"),
        "strict_paper_signal_candidates": strict_summary.get("strict_paper_signal_candidates")
        if "strict_paper_signal_candidates" in strict_summary
        else strict_payload.get("strict_paper_signal_candidates", 0),
        "actual_entry_window_rows": blocker_summary.get("actual_entry_window_rows", len(entry_rows)),
        "evidence_rows": len(evidence_rows),
        "by_evidence_status": dict(status_counter.most_common()),
        "by_evidence_gap": dict(gap_counter.most_common()),
        "by_window_blocker_class": dict(Counter(as_text(row.get("window_blocker_class")) for row in evidence_rows).most_common()),
        "next_action": (
            "keep strict paper gates closed for these rows until source status, probability method, pre-helicopter "
            "signal evidence, and weather-brain certainty are clean"
        ),
    }

    return {
        "generated_at_utc": now_utc(),
        "mode": "weather_brain_strict_evidence_quality_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "telegram_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "trading_logic_changed": False,
        "source_paths": {
            "blocker": str(BLOCKER_JSON),
            "strict": str(STRICT_JSON),
            "decision": str(DECISION_JSON),
            "source": str(SOURCE_JSON),
            "core_vs_market": str(CORE_VS_MARKET_JSON),
            "alignment": str(ALIGNMENT_JSON),
            "pre_flip": str(PRE_FLIP_JSON),
        },
        "summary": summary_payload,
        "rows": evidence_rows,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = payload.get("summary") if isinstance(payload.get("summary"), Mapping) else {}
    lines = [
        "# Weather Brain Strict Evidence Quality Board",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Read-only: no Telegram sends, no orders, no live flags, no risk changes, no gate changes.",
        "",
        f"- Strict candidates: **{s.get('strict_paper_signal_candidates')}**",
        f"- Entry rows checked: **{s.get('evidence_rows')}**",
        f"- Evidence status: `{s.get('by_evidence_status')}`",
        f"- Evidence gaps: `{s.get('by_evidence_gap')}`",
        f"- Window blockers: `{s.get('by_window_blocker_class')}`",
        f"- Next action: {s.get('next_action')}",
        "",
        "| Rank | ICAO | Strategy | Status | Gaps | Next safe action |",
        "|---:|---|---|---|---|---|",
    ]
    for row in payload.get("rows") or []:
        if not isinstance(row, Mapping):
            continue
        lines.append(
            "| {rank} | `{icao}` | {strategy} | {status} | {gaps} | {action} |".format(
                rank=row.get("rank"),
                icao=row.get("icao"),
                strategy=row.get("strategy"),
                status=row.get("evidence_status"),
                gaps=row.get("evidence_gaps"),
                action=row.get("next_safe_action"),
            )
        )
    return "\n".join(lines) + "\n"


def write_outputs(payload: Mapping[str, Any]) -> None:
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    with OUTPUT_CSV.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in payload.get("rows") or []:
            if isinstance(row, Mapping):
                writer.writerow(dict(row))


def main() -> int:
    payload = build_payload()
    write_outputs(payload)
    s = payload["summary"]
    print(
        "weather_brain_strict_evidence_quality_board "
        f"rows={s['evidence_rows']} candidates={s['strict_paper_signal_candidates']} "
        f"status={s['by_evidence_status']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
