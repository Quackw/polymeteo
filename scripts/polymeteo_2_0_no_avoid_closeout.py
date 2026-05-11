#!/usr/bin/env python3
"""Close NO/avoid shadow candidates against local closeout facts.

This is a shadow-only join. It does not execute trades and does not alter live
BUY/WAIT/NO strength.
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

from core.strategy_row_normalization import (  # noqa: E402
    normalize_bucket_c,
    normalize_icao,
    normalize_local_date,
    normalized_contract_key,
)
from project_paths import BASE_DIR  # noqa: E402


RISK_FILTER_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_risk_filter.json"
CANDIDATE_HISTORY_JSONL = BASE_DIR / "data" / "polymeteo2_no_avoid_candidates.jsonl"
SOURCE_CLOSEOUT_JSONL = BASE_DIR / "data" / "source_closeout_audit.jsonl"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_closeout.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_closeout.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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


def round_half_up(value: Any) -> Optional[int]:
    parsed = safe_float(value)
    if parsed is None:
        return None
    return int(math.floor(parsed + 0.5))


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


def load_candidate_rows(*, risk_json: Path, candidate_history_jsonl: Path) -> Tuple[List[Dict[str, Any]], str]:
    history_rows = read_jsonl(candidate_history_jsonl)
    if history_rows:
        return history_rows, str(candidate_history_jsonl)
    risk_payload = read_json(risk_json, {})
    risk_rows = risk_payload.get("rows") if isinstance(risk_payload.get("rows"), list) else []
    return list(risk_rows), str(risk_json)


def contract_key(row: Mapping[str, Any]) -> Tuple[str, str, str]:
    return normalized_contract_key(row)


def is_closeout_final(row: Mapping[str, Any]) -> bool:
    if row.get("has_day_max") is False:
        return False
    if safe_float(row.get("day_max")) is None:
        return False
    status = str(row.get("audit_status") or "").lower()
    consensus = str(row.get("consensus_status") or "").lower()
    if status == "finalized":
        return True
    if status.startswith("blocked"):
        return False
    return bool(row.get("closeout_mode")) and "confirmed" in consensus


def closeout_index(rows: Sequence[Mapping[str, Any]]) -> Dict[Tuple[str, str], Mapping[str, Any]]:
    grouped: Dict[Tuple[str, str], List[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        icao = normalize_icao(row)
        date = normalize_local_date(row)
        if icao and date:
            grouped[(icao, date)].append(row)

    indexed: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    for key, values in grouped.items():
        values = sorted(
            values,
            key=lambda row: (
                1 if is_closeout_final(row) else 0,
                str(row.get("timestamp_utc") or ""),
            ),
            reverse=True,
        )
        indexed[key] = values[0]
    return indexed


def market_label_is_upper_tail(label: Any) -> bool:
    text = str(label or "").lower()
    return "higher" in text or "or more" in text or "or higher" in text or "+" in text


def _reference_date_iso(reference_date: Optional[str] = None) -> str:
    if reference_date:
        return reference_date
    return datetime.now(timezone.utc).date().isoformat()


def _is_closeout_eligible(row: Mapping[str, Any], *, reference_date: str) -> bool:
    local_date = normalize_local_date(row)
    if not local_date:
        return True
    return local_date < reference_date


def settlement_yes(
    row: Mapping[str, Any],
    closeout: Optional[Mapping[str, Any]],
    *,
    reference_date: Optional[str] = None,
) -> Optional[bool]:
    if closeout and is_closeout_final(closeout):
        bucket = normalize_bucket_c(row)
        fact_bucket = round_half_up(closeout.get("day_max"))
        if bucket is None or fact_bucket is None:
            return None
        if market_label_is_upper_tail(row.get("market_label")):
            return fact_bucket >= bucket
        return fact_bucket == bucket
    if not _is_closeout_eligible(row, reference_date=_reference_date_iso(reference_date)):
        return None
    if "confirmed" in str(row.get("truth_finality") or "").lower() and isinstance(row.get("yes_resolved"), bool):
        return bool(row.get("yes_resolved"))
    return None


def classify_no_outcome(row: Mapping[str, Any], yes: Optional[bool]) -> Optional[str]:
    if str(row.get("action") or "") != "NO_candidate_shadow":
        return None
    if yes is None:
        return "pending"
    edge = safe_float(row.get("edge_pct")) or 0.0
    if abs(edge) < 3.0:
        return "NO_neutral"
    return "NO_lose" if yes else "NO_win_real"


def classify_avoid_effect(row: Mapping[str, Any], yes: Optional[bool]) -> Optional[str]:
    if str(row.get("action") or "") != "avoid_yes":
        return None
    if yes is None:
        return "pending"
    edge = safe_float(row.get("edge_pct")) or 0.0
    if abs(edge) < 3.0:
        return "neutral"
    return "wrong" if yes else "saved"


def build_closeout_rows(
    risk_rows: Sequence[Mapping[str, Any]],
    *,
    closeouts: Mapping[Tuple[str, str], Mapping[str, Any]],
    reference_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for row in risk_rows:
        action = str(row.get("action") or "")
        if action not in {"NO_candidate_shadow", "avoid_yes"}:
            continue
        key = (normalize_icao(row), normalize_local_date(row))
        closeout = closeouts.get(key)
        yes = settlement_yes(row, closeout, reference_date=reference_date)
        item = dict(row)
        item.update(
            {
                "contract_key": "|".join(contract_key(row)),
                "closeout_available": bool(closeout and is_closeout_final(closeout)),
                "closeout_status": (closeout or {}).get("audit_status") if closeout else None,
                "closeout_consensus_status": (closeout or {}).get("consensus_status") if closeout else None,
                "closeout_timestamp_utc": (closeout or {}).get("timestamp_utc") if closeout else None,
                "weather_fact_max_c": safe_float((closeout or {}).get("day_max")) if closeout else None,
                "weather_fact_bucket_c": round_half_up((closeout or {}).get("day_max")) if closeout else None,
                "settlement_yes": yes,
                "no_outcome": classify_no_outcome(row, yes),
                "avoid_effect": classify_avoid_effect(row, yes),
                "closeout_reference": "source_closeout_audit" if closeout else None,
            }
        )
        rows.append(item)
    return rows


def _unique(rows: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    seen: set[Tuple[str, str, str]] = set()
    output: List[Mapping[str, Any]] = []
    for row in rows:
        key = contract_key(row)
        if key in seen:
            continue
        seen.add(key)
        output.append(row)
    return output


def summarize(rows: Sequence[Mapping[str, Any]], *, reference_date: Optional[str] = None) -> Dict[str, Any]:
    reference_date_iso = _reference_date_iso(reference_date)
    unique_rows = _unique(rows)
    closeout_unique = [row for row in unique_rows if row.get("closeout_available")]
    eligible_unique = [
        row for row in unique_rows if _is_closeout_eligible(row, reference_date=reference_date_iso)
    ]
    closed_eligible_unique = [row for row in eligible_unique if row.get("closeout_available")]
    not_due_unique = [
        row
        for row in unique_rows
        if not _is_closeout_eligible(row, reference_date=reference_date_iso)
        and not row.get("closeout_available")
    ]
    missing_eligible_unique = [row for row in eligible_unique if not row.get("closeout_available")]
    by_action = Counter(str(row.get("action") or "") for row in rows)
    by_no = Counter(str(row.get("no_outcome") or "") for row in rows if row.get("no_outcome"))
    by_avoid = Counter(str(row.get("avoid_effect") or "") for row in rows if row.get("avoid_effect"))
    by_city: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        icao = str(row.get("icao") or "").upper()
        item = by_city.setdefault(
            icao,
            {
                "icao": icao,
                "city": row.get("city") or icao,
                "rows": 0,
                "closed": 0,
                "no_win_real": 0,
                "no_lose": 0,
                "avoid_saved": 0,
                "avoid_wrong": 0,
            },
        )
        item["rows"] += 1
        if row.get("closeout_available"):
            item["closed"] += 1
        if row.get("no_outcome") == "NO_win_real":
            item["no_win_real"] += 1
        if row.get("no_outcome") == "NO_lose":
            item["no_lose"] += 1
        if row.get("avoid_effect") == "saved":
            item["avoid_saved"] += 1
        if row.get("avoid_effect") == "wrong":
            item["avoid_wrong"] += 1
    return {
        "rows": len(rows),
        "unique_contracts": len(unique_rows),
        "closed_unique_contracts": len(closeout_unique),
        "closeout_coverage": round(len(closeout_unique) / len(unique_rows), 4) if unique_rows else None,
        "reference_date": reference_date_iso,
        "eligible_unique_contracts": len(eligible_unique),
        "closed_eligible_unique_contracts": len(closed_eligible_unique),
        "eligible_closeout_coverage": (
            round(len(closed_eligible_unique) / len(eligible_unique), 4) if eligible_unique else None
        ),
        "missing_eligible_unique_contracts": len(missing_eligible_unique),
        "not_due_unique_contracts": len(not_due_unique),
        "by_action": dict(by_action),
        "by_no_outcome": dict(by_no),
        "by_avoid_effect": dict(by_avoid),
        "by_city": sorted(
            by_city.values(),
            key=lambda item: (-int(item["no_win_real"]), -int(item["avoid_saved"]), str(item["icao"])),
        ),
    }


def build_quality_summary(
    *,
    input_rows: Sequence[Mapping[str, Any]],
    closeout_rows: Sequence[Mapping[str, Any]],
    output_rows: Sequence[Mapping[str, Any]],
    reference_date: str,
) -> Dict[str, Any]:
    tracked_actions = {"NO_candidate_shadow", "avoid_yes"}
    skipped_non_tracked = sum(1 for row in input_rows if str(row.get("action") or "") not in tracked_actions)
    missing_icao = sum(1 for row in output_rows if not normalize_icao(row))
    missing_local_date = sum(1 for row in output_rows if not normalize_local_date(row))
    missing_bucket = sum(1 for row in output_rows if normalize_bucket_c(row) is None)
    pending_rows = sum(
        1
        for row in output_rows
        if row.get("no_outcome") == "pending" or row.get("avoid_effect") == "pending"
    )
    eligible_rows = [row for row in output_rows if _is_closeout_eligible(row, reference_date=reference_date)]
    missing_eligible = [row for row in eligible_rows if not row.get("closeout_available")]
    not_due = [row for row in output_rows if not _is_closeout_eligible(row, reference_date=reference_date)]
    return {
        "input_candidate_rows_read": len(input_rows),
        "output_rows": len(output_rows),
        "skipped_non_no_avoid_actions": skipped_non_tracked,
        "source_closeout_rows_read": len(closeout_rows),
        "source_closeout_final_rows": sum(1 for row in closeout_rows if is_closeout_final(row)),
        "pending_rows": pending_rows,
        "missing_eligible_rows": len(missing_eligible),
        "not_due_rows": len(not_due),
        "rows_missing_icao": missing_icao,
        "rows_missing_local_date": missing_local_date,
        "rows_missing_bucket": missing_bucket,
    }


def pct(value: Any) -> str:
    parsed = safe_float(value)
    if parsed is None:
        return "n/a"
    if abs(parsed) <= 1:
        parsed *= 100
    return f"{parsed:.1f}%"


def render_markdown(payload: Mapping[str, Any]) -> str:
    summary = payload.get("summary") or {}
    lines = [
        "# Polymeteo 2.0 NO/Avoid Closeout",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **shadow-only**. This does not change live BUY/WAIT/NO.",
        "",
        "## Summary",
        "",
        f"- Rows: **{summary.get('rows')}**",
        f"- Unique contracts: **{summary.get('unique_contracts')}**",
        f"- Closed unique contracts: **{summary.get('closed_unique_contracts')}**",
        f"- Raw closeout coverage: **{pct(summary.get('closeout_coverage'))}**",
        f"- Eligible closeout coverage: **{pct(summary.get('eligible_closeout_coverage'))}** "
        f"({summary.get('closed_eligible_unique_contracts')}/{summary.get('eligible_unique_contracts')} "
        f"past-date contracts; reference date `{summary.get('reference_date')}`)",
        f"- Not due yet: **{summary.get('not_due_unique_contracts')}** current/future-date contracts",
        f"- Missing eligible closeouts: **{summary.get('missing_eligible_unique_contracts')}**",
        f"- By action: `{summary.get('by_action')}`",
        f"- NO outcomes: `{summary.get('by_no_outcome')}`",
        f"- Avoid effects: `{summary.get('by_avoid_effect')}`",
        "",
        "## Data Quality",
        "",
    ]
    quality = summary.get("quality") if isinstance(summary.get("quality"), Mapping) else {}
    if quality:
        lines.extend(
            [
                f"- Input candidate rows read: **{quality.get('input_candidate_rows_read')}**",
                f"- Skipped non NO/avoid actions: **{quality.get('skipped_non_no_avoid_actions')}**",
                f"- Source closeout rows read/final: **{quality.get('source_closeout_rows_read')} / {quality.get('source_closeout_final_rows')}**",
                f"- Pending rows: **{quality.get('pending_rows')}**",
                f"- Missing eligible rows: **{quality.get('missing_eligible_rows')}**",
                f"- Not due rows: **{quality.get('not_due_rows')}**",
                f"- Missing fields: ICAO **{quality.get('rows_missing_icao')}**, date **{quality.get('rows_missing_local_date')}**, bucket **{quality.get('rows_missing_bucket')}**",
                "",
            ]
        )
    lines.extend(
        [
        "## By City",
        "",
        "| City | Rows | Closed | NO W/L | avoid saved/wrong |",
        "|---|---:|---:|---:|---:|",
        ]
    )
    for row in summary.get("by_city") or []:
        lines.append(
            f"| {row.get('city')} / {row.get('icao')} | {row.get('rows')} | {row.get('closed')} | "
            f"{row.get('no_win_real')}/{row.get('no_lose')} | {row.get('avoid_saved')}/{row.get('avoid_wrong')} |"
        )
    lines.extend(
        [
            "",
            "## Pending / Open Items",
            "",
            "| Date | City | Bucket | Action | Closeout | Outcome |",
            "|---|---|---:|---|---|---|",
        ]
    )
    for row in payload.get("rows") or []:
        if row.get("closeout_available"):
            continue
        lines.append(
            f"| {row.get('local_date')} | {row.get('city')} / {row.get('icao')} | {row.get('bucket_c')} | "
            f"{row.get('action')} | "
            f"{'not due yet' if not _is_closeout_eligible(row, reference_date=str(summary.get('reference_date') or '')) else 'missing eligible'} | "
            f"{row.get('no_outcome') or row.get('avoid_effect')} |"
        )
    return "\n".join(lines).rstrip() + "\n"


def run_no_avoid_closeout(
    *,
    risk_json: Path = RISK_FILTER_JSON,
    candidate_history_jsonl: Path = CANDIDATE_HISTORY_JSONL,
    source_closeout_jsonl: Path = SOURCE_CLOSEOUT_JSONL,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    risk_rows, candidate_source = load_candidate_rows(
        risk_json=risk_json,
        candidate_history_jsonl=candidate_history_jsonl,
    )
    closeout_rows = read_jsonl(source_closeout_jsonl)
    reference_date = _reference_date_iso()
    rows = build_closeout_rows(risk_rows, closeouts=closeout_index(closeout_rows), reference_date=reference_date)
    summary = summarize(rows, reference_date=reference_date)
    summary["quality"] = build_quality_summary(
        input_rows=risk_rows,
        closeout_rows=closeout_rows,
        output_rows=rows,
        reference_date=reference_date,
    )
    payload = {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "risk_filter": str(risk_json),
            "candidate_source": candidate_source,
            "candidate_history": str(candidate_history_jsonl),
            "source_closeout_audit": str(source_closeout_jsonl),
        },
        "summary": summary,
        "rows": rows,
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_no_avoid_closeout()
    summary = payload.get("summary") or {}
    print(
        "no_avoid_closeout "
        f"rows={summary.get('rows')} "
        f"closed={summary.get('closed_unique_contracts')} "
        f"coverage={summary.get('closeout_coverage')} "
        f"eligible_coverage={summary.get('eligible_closeout_coverage')} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
