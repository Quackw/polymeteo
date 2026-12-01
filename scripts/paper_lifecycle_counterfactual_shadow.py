#!/usr/bin/env python3
"""Wire causal paper lifecycle and grouped counterfactuals in one shadow cohort."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in os.sys.path:
    os.sys.path.insert(0, str(ROOT))

from analysis.paper_grouped_counterfactual import grouped_counterfactual  # noqa: E402
from analysis.paper_portfolio_lifecycle import PaperPortfolioLifecycle  # noqa: E402


SAFETY = {
    "paper_only": True,
    "shadow_only": True,
    "orders_sent": False,
    "telegram_sent": False,
    "live_flags_changed": False,
    "risk_limits_changed": False,
}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid JSONL at line {line_number}: {path}") from exc
            if not isinstance(row, dict):
                raise ValueError(f"non-object JSONL at line {line_number}: {path}")
            rows.append(row)
    return rows


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def require_isolated_cohort(
    rows: Iterable[dict[str, Any]],
    *,
    cohort_id: str,
    sample_kind: str,
) -> list[dict[str, Any]]:
    checked = [dict(row) for row in rows]
    for row in checked:
        if str(row.get("cohort_id") or "") != cohort_id:
            raise ValueError("mixed or missing cohort_id")
        if str(row.get("sample_kind") or "") != sample_kind:
            raise ValueError("historical and prospective rows must not be mixed")
    return checked


def run_lifecycle(
    rows: Iterable[dict[str, Any]],
    *,
    initial_cash_usd: float,
) -> dict[str, Any]:
    lifecycle = PaperPortfolioLifecycle(initial_cash_usd=initial_cash_usd)
    for row in rows:
        event = str(row.get("event") or "")
        if event == "open":
            lifecycle.open(
                signal_id=str(row.get("signal_id") or ""),
                city=str(row.get("city") or row.get("icao") or ""),
                local_date=str(row.get("local_date") or ""),
                at_utc=str(row.get("at_utc") or ""),
                legs=row.get("legs") or (),
                allocation_usd=float(row.get("allocation_usd") or 0.0),
            )
        elif event == "close_official":
            lifecycle.close_official(
                city=str(row.get("city") or row.get("icao") or ""),
                local_date=str(row.get("local_date") or ""),
                at_utc=str(row.get("at_utc") or ""),
                settlements=row.get("settlements") or {},
                official_result_confirmed=(
                    row.get("official_result_confirmed") is True
                ),
                local_day_finished=row.get("local_day_finished") is True,
            )
        elif event == "replace":
            lifecycle.replace(
                signal_id=str(row.get("signal_id") or ""),
                city=str(row.get("city") or row.get("icao") or ""),
                local_date=str(row.get("local_date") or ""),
                at_utc=str(row.get("at_utc") or ""),
                exit_bids=row.get("exit_bids") or {},
                new_legs=row.get("new_legs") or (),
                allocation_usd=float(row.get("allocation_usd") or 0.0),
            )
        else:
            raise ValueError(f"unsupported lifecycle event: {event}")
    return lifecycle.snapshot()


def run(
    *,
    lifecycle_commands: Path,
    counterfactual_rows: Path,
    output: Path,
    cohort_id: str,
    sample_kind: str,
    initial_cash_usd: float = 100.0,
) -> dict[str, Any]:
    if sample_kind not in {"historical", "prospective"}:
        raise ValueError("sample_kind must be historical or prospective")
    lifecycle_rows = require_isolated_cohort(
        read_jsonl(lifecycle_commands),
        cohort_id=cohort_id,
        sample_kind=sample_kind,
    )
    counterfactual = require_isolated_cohort(
        read_jsonl(counterfactual_rows),
        cohort_id=cohort_id,
        sample_kind=sample_kind,
    )
    report = {
        "schema_version": "paper_lifecycle_counterfactual_shadow_v1",
        "cohort_id": cohort_id,
        "sample_kind": sample_kind,
        "lifecycle": run_lifecycle(
            lifecycle_rows, initial_cash_usd=initial_cash_usd
        ),
        "grouped_counterfactual": grouped_counterfactual(counterfactual),
        "financial_claims_ready": False,
        "financial_claims_blockers": [
            "shadow_cohort_validation_only",
            "prospective_closed_sample_below_required_minimum",
        ],
        "safety": SAFETY,
    }
    atomic_json(output, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lifecycle-commands", type=Path, required=True)
    parser.add_argument("--counterfactual-rows", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cohort-id", required=True)
    parser.add_argument(
        "--sample-kind", choices=("historical", "prospective"), required=True
    )
    parser.add_argument("--initial-cash-usd", type=float, default=100.0)
    args = parser.parse_args()
    report = run(
        lifecycle_commands=args.lifecycle_commands,
        counterfactual_rows=args.counterfactual_rows,
        output=args.output,
        cohort_id=args.cohort_id,
        sample_kind=args.sample_kind,
        initial_cash_usd=args.initial_cash_usd,
    )
    print(
        "paper_lifecycle_counterfactual_shadow "
        f"cohort={report['cohort_id']} sample_kind={report['sample_kind']} "
        "financial_claims_ready=false"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
