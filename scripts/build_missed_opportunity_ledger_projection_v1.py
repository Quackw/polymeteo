#!/usr/bin/env python3
"""Build and verify the bounded missed-opportunity ledger projection offline."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from work.build_missed_opportunity_shadow_v1 import (
    LedgerProjectionStore,
    daily_report,
)


def rows_with_digest(path: Path, digest: Any) -> Iterable[dict[str, Any]]:
    with path.open("rb") as stream:
        for raw in stream:
            digest.update(raw)
            try:
                value = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(value, dict):
                yield value


def jsonl_rows(path: Path) -> Iterable[dict[str, Any]]:
    digest = hashlib.sha256()
    yield from rows_with_digest(path, digest)


def semantic_report(value: dict[str, Any]) -> dict[str, Any]:
    result = dict(value)
    result.pop("generated_at_utc", None)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--projection", type=Path, required=True)
    parser.add_argument("--report-date", required=True)
    parser.add_argument("--settlement-cache", type=Path)
    parser.add_argument("--verify-report-equivalence", action="store_true")
    args = parser.parse_args()

    digest = hashlib.sha256()
    temporary = args.projection.with_name(f".{args.projection.name}.tmp")
    if temporary.exists():
        temporary.unlink()
    temporary.parent.mkdir(parents=True, exist_ok=True)
    with LedgerProjectionStore(temporary) as store:
        store.initialize_schema()
        store.set_metadata("report_date_utc", args.report_date)
        store.merge_rows(
            rows_with_digest(args.ledger, digest),
            retained_report_dates={args.report_date},
        )
        archive = {
        "path": str(args.ledger),
        "bytes": args.ledger.stat().st_size,
        "sha256": digest.hexdigest(),
        "row_count": store.metadata("source_row_count"),
        "sealed_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "immutable": True,
        }
        store.set_metadata("archive", archive)
        store.set_metadata("active_ledger_offset", 0)
        store.connection.commit()
        stats = store.stats()

        equivalent: bool | None = None
        legacy_hash: str | None = None
        projection_hash: str | None = None
        if args.verify_report_equivalence:
            cache = (
                json.loads(args.settlement_cache.read_text(encoding="utf-8"))
                if args.settlement_cache else None
            )
            legacy = semantic_report(daily_report(
                jsonl_rows(args.ledger),
                report_date=args.report_date,
                settlement_cache=cache,
            ))
            compact = semantic_report(daily_report(
                store.report_rows(report_date=args.report_date),
                report_date=args.report_date,
                settlement_cache=cache,
            ))
            legacy_encoded = json.dumps(
                legacy, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
            compact_encoded = json.dumps(
                compact, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
            legacy_hash = hashlib.sha256(legacy_encoded).hexdigest()
            projection_hash = hashlib.sha256(compact_encoded).hexdigest()
            equivalent = legacy == compact
            if not equivalent:
                raise SystemExit("legacy and projection daily reports differ")

    temporary.replace(args.projection)
    print(json.dumps({
        "schema_version": LedgerProjectionStore.SCHEMA_VERSION,
        "projection": str(args.projection),
        "archive": archive,
        "candidate_paths": stats["candidate_paths"],
        "report_date_rows": stats["daily_rows"],
        "report_equivalent": equivalent,
        "legacy_report_sha256": legacy_hash,
        "projection_report_sha256": projection_hash,
        "decision_influence": False,
    }, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
