#!/usr/bin/env python3
"""Incremental paper comparison of full TP and confirmation-aware 25/75 exits.

The original server-only collector rebuilt every candidate from multi-gigabyte
daily books on every cycle.  This canonical version keeps a compact evaluation
state and byte offsets.  New bytes are processed once; a newly discovered
candidate receives a one-time causal backfill for only its station-day files.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import re
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
TP_FRACTION = 0.25
HOLD_FRACTION = 0.75
HOLD_EXIT_BID = 0.90
FEE_RATE = 0.05
STATE_SCHEMA_VERSION = "confirmed_hold_incremental_state_v1"
# Preserve the public report contract; the new implementation is identified by
# the nested incremental-state version instead of breaking existing readers.
REPORT_SCHEMA_VERSION = "confirmed_hold_shadow_v1"
SAFETY = {
    "paper_only": True,
    "decision_influence": False,
    "telegram_sent": False,
    "orders_sent": False,
    "live_changed": False,
    "risk_changed": False,
}
TOKEN_ID_PATTERN = re.compile(rb'"token_id"\s*:\s*"([^"\\]+)"')


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def fnum(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, path)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def canonical_hash(value: Any) -> str:
    raw = json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(raw).hexdigest()


def fee(shares: float, price: float) -> float:
    return shares * FEE_RATE * price * (1.0 - price)


def sell_fill(bids: Any, shares: float) -> dict[str, Any]:
    levels: list[tuple[float, float]] = []
    for row in bids if isinstance(bids, list) else []:
        if not isinstance(row, dict):
            continue
        price, size = fnum(row.get("price")), fnum(row.get("size"))
        if price is not None and size is not None and 0 < price <= 1 and size > 0:
            levels.append((price, size))
    remaining, proceeds = shares, 0.0
    for price, size in sorted(levels, reverse=True):
        used = min(remaining, size)
        proceeds += used * price
        remaining -= used
        if remaining <= 1e-9:
            break
    sold = shares - remaining
    return {
        "fully_filled": remaining <= 1e-9,
        "shares": sold,
        "average_price": proceeds / sold if sold else None,
        "proceeds": proceeds,
    }


def exact_bucket(value: Any) -> float | None:
    text = str(value or "").strip().replace("°C", "").replace("C", "")
    if any(mark in text.lower() for mark in ("<", ">", "≤", "≥", "or ", "-")):
        return None
    return fnum(text)


def confirmation(row: dict[str, Any], side: str, target: float) -> str | None:
    facts = row.get("weather_facts") if isinstance(row.get("weather_facts"), dict) else {}
    observed = fnum(facts.get("observed_max_c"))
    trustworthy = bool(
        facts.get("captured_with_book")
        and facts.get("fresh")
        and facts.get("date_aligned")
        and facts.get("verification_ready")
        and observed is not None
    )
    if not trustworthy:
        return None
    if side == "NO" and observed > target + 0.49:
        return "GUARANTEED_WINNER"
    if side == "YES" and observed > target + 0.49:
        return "TARGET_INVALIDATED"
    if side == "YES" and abs(observed - target) <= 0.49:
        return "TARGET_REACHED_NOT_GUARANTEED"
    return None


def event_slug(url: Any) -> str:
    return urlparse(str(url or "")).path.rstrip("/").split("/")[-1]


def candidate_paths(outputs: Path, source: dict[str, Any]) -> tuple[Path, ...]:
    try:
        market_day = date.fromisoformat(str(source.get("date") or ""))
    except ValueError:
        return ()
    directory = outputs / "temperature_ladder_books"
    return tuple(
        directory / f"books_{day.isoformat()}.jsonl"
        for day in (market_day, market_day + timedelta(days=1))
    )


def resolved_book_source(logical_path: Path) -> tuple[Path | None, bool]:
    """Resolve a hot JSONL or its verified cold gzip archive."""

    if logical_path.exists():
        return logical_path, False
    try:
        day = date.fromisoformat(logical_path.stem.removeprefix("books_"))
        project_root = logical_path.parents[2]
    except (ValueError, IndexError):
        return None, False
    archived = (
        project_root
        / "archive"
        / "cold"
        / logical_path.parent.name
        / f"{day:%Y}"
        / f"{day:%m}"
        / f"{logical_path.name}.gz"
    )
    return (archived, True) if archived.exists() else (None, False)


def load_candidates(outputs: Path) -> dict[str, dict[str, Any]]:
    candidates: dict[str, dict[str, Any]] = {}
    for path in sorted(outputs.glob("weather_causal_candidates_*.json")):
        for raw in read_json(path).get("rows", []):
            if not isinstance(raw, dict) or raw.get("status") != "closed_tp_25_depth_proven":
                continue
            token = str(raw.get("token_id") or "")
            target = exact_bucket(raw.get("bucket"))
            if not token or target is None:
                continue
            candidate = dict(raw, _target=target)
            old = candidates.get(token)
            if old is None or str(candidate.get("opened_at_utc")) < str(
                old.get("opened_at_utc")
            ):
                candidates[token] = candidate
    return candidates


def candidate_identity(source: dict[str, Any]) -> str:
    return canonical_hash({key: value for key, value in source.items() if key != "_target"})


def empty_evaluation(source: dict[str, Any]) -> dict[str, Any]:
    return {
        "candidate_sha256": candidate_identity(source),
        "first_relevant_capture_at_utc": None,
        "confirmation_at_tp": None,
        "confirmation_eligible": False,
        "remainder_exit_at_utc": None,
        "remainder_exit_reason": None,
        "remainder_exit_price": None,
        "remainder_exit_proceeds": None,
        "rows_processed": 0,
    }


def process_book_row(
    source: dict[str, Any], evaluation: dict[str, Any], row: dict[str, Any]
) -> None:
    captured = str(row.get("captured_at_utc") or "")
    tp_at = str(source.get("tp_25_exit_at_utc") or source.get("closed_at_utc") or "")
    if not captured or captured < tp_at:
        return
    evaluation["rows_processed"] = int(evaluation.get("rows_processed") or 0) + 1
    side = str(source.get("side") or "").upper()
    target = float(source["_target"])
    if not evaluation.get("first_relevant_capture_at_utc"):
        state = confirmation(row, side, target)
        evaluation["first_relevant_capture_at_utc"] = captured
        evaluation["confirmation_at_tp"] = state
        evaluation["confirmation_eligible"] = state in {
            "GUARANTEED_WINNER", "TARGET_REACHED_NOT_GUARANTEED"
        }
        return
    if not evaluation.get("confirmation_eligible") or evaluation.get(
        "remainder_exit_at_utc"
    ):
        return
    shares = (fnum(source.get("entry_shares")) or 0.0) * HOLD_FRACTION
    current_state = confirmation(row, side, target)
    fill = sell_fill(row.get("bids_top"), shares)
    price = fnum(fill.get("average_price"))
    invalidated = current_state == "TARGET_INVALIDATED"
    target_exit = price is not None and price >= HOLD_EXIT_BID
    if fill["fully_filled"] and (invalidated or target_exit):
        evaluation.update({
            "remainder_exit_at_utc": captured,
            "remainder_exit_reason": (
                "target_invalidated" if invalidated else "bid_at_least_90c"
            ),
            "remainder_exit_price": price,
            "remainder_exit_proceeds": fill["proceeds"],
        })


def scan_jsonl(
    path: Path,
    *,
    offset: int,
    compressed: bool,
    tokens: set[str],
    candidates: dict[str, dict[str, Any]],
    evaluations: dict[str, dict[str, Any]],
) -> tuple[int, int]:
    if not path.exists() or not tokens:
        return offset, 0
    processed = 0
    opener = gzip.open if compressed else Path.open
    with opener(path, "rb") as stream:
        stream.seek(offset)
        while True:
            line_start = stream.tell()
            raw = stream.readline()
            if not raw:
                break
            if not raw.endswith(b"\n"):
                # A writer may be between bytes of one atomic JSONL record.
                # Leave the offset before that record so the next cycle reads
                # the completed line instead of silently losing it.
                stream.seek(line_start)
                break
            token_match = TOKEN_ID_PATTERN.search(raw)
            if token_match is None:
                continue
            token = token_match.group(1).decode("ascii", errors="ignore")
            if token not in tokens:
                continue
            try:
                row = json.loads(raw.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            if not isinstance(row, dict):
                continue
            if str(row.get("token_id") or "") != token:
                continue
            process_book_row(candidates[token], evaluations[token], row)
            processed += 1
        return stream.tell(), processed


def update_incremental_state(
    outputs: Path,
    candidates: dict[str, dict[str, Any]],
    previous: dict[str, Any],
) -> dict[str, Any]:
    previous_evaluations = previous.get("evaluations")
    evaluations = {
        str(token): dict(row)
        for token, row in (
            previous_evaluations.items()
            if isinstance(previous_evaluations, dict)
            else []
        )
        if isinstance(row, dict) and token in candidates
    }
    new_or_changed: set[str] = set()
    for token, source in candidates.items():
        if evaluations.get(token, {}).get("candidate_sha256") != candidate_identity(source):
            evaluations[token] = empty_evaluation(source)
            new_or_changed.add(token)

    tokens_by_path: dict[str, set[str]] = {}
    for token, source in candidates.items():
        for path in candidate_paths(outputs, source):
            tokens_by_path.setdefault(str(path.resolve()), set()).add(token)

    old_offsets = previous.get("path_offsets")
    path_offsets: dict[str, dict[str, Any]] = {
        str(key): dict(value)
        for key, value in (
            old_offsets.items() if isinstance(old_offsets, dict) else []
        )
        if isinstance(value, dict) and str(key) in tokens_by_path
    }
    rebuild_tokens = set(new_or_changed)
    for path_text, path_tokens in tokens_by_path.items():
        logical_path = Path(path_text)
        path, compressed = resolved_book_source(logical_path)
        if path is None:
            continue
        stat = path.stat()
        prior_offset = path_offsets.get(path_text, {})
        stored_offset = int(prior_offset.get("offset") or 0)
        same_physical_source = (
            str(prior_offset.get("physical_path") or "") == str(path)
            and bool(prior_offset.get("compressed")) is compressed
            and int(prior_offset.get("inode") or 0) == stat.st_ino
        )
        offset_valid = (
            stored_offset >= 0
            and (compressed or stored_offset <= stat.st_size)
        )
        if not (
            same_physical_source and offset_valid
        ):
            rebuild_tokens.update(path_tokens)
    for token in rebuild_tokens:
        evaluations[token] = empty_evaluation(candidates[token])

    scans: list[dict[str, Any]] = []
    for path_text, path_tokens in sorted(tokens_by_path.items()):
        logical_path = Path(path_text)
        path, compressed = resolved_book_source(logical_path)
        if path is None:
            scans.append({
                "path": path_text,
                "status": "source_missing_cached_evidence_retained",
                "tokens": len(path_tokens),
                "decision_influence": False,
            })
            continue
        stat = path.stat()
        prior_offset = path_offsets.get(path_text, {})
        stored_offset = int(prior_offset.get("offset") or 0)
        same_file = (
            str(prior_offset.get("physical_path") or "") == str(path)
            and bool(prior_offset.get("compressed")) is compressed
            and int(prior_offset.get("inode") or 0) == stat.st_ino
            and stored_offset >= 0
            and (compressed or stored_offset <= stat.st_size)
        )
        reset_tokens = path_tokens & rebuild_tokens
        if not same_file:
            stored_offset = 0

        full_scan_tokens = set(reset_tokens)
        full_end, full_rows = scan_jsonl(
            path,
            offset=0,
            compressed=compressed,
            tokens=full_scan_tokens,
            candidates=candidates,
            evaluations=evaluations,
        )
        # Verified cold archives are immutable.  Seeking to their uncompressed
        # EOF would decompress the whole file again, so existing candidates
        # reuse cached evidence and only newly introduced candidates backfill.
        incremental_tokens = (
            set()
            if compressed and same_file
            else path_tokens - full_scan_tokens
        )
        incremental_end, incremental_rows = scan_jsonl(
            path,
            offset=stored_offset,
            compressed=compressed,
            tokens=incremental_tokens,
            candidates=candidates,
            evaluations=evaluations,
        )
        end = max(full_end if full_scan_tokens else 0, incremental_end)
        path_offsets[path_text] = {
            "physical_path": str(path),
            "compressed": compressed,
            "inode": stat.st_ino,
            "offset": end,
            "physical_size": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
        }
        scans.append({
            "path": path_text,
            "physical_path": str(path),
            "status": (
                "archive_unchanged_cached"
                if compressed and same_file and not full_scan_tokens
                else "scanned_archive" if compressed else "scanned_hot"
            ),
            "full_scan_tokens": len(full_scan_tokens),
            "incremental_tokens": len(incremental_tokens),
            "matched_rows": full_rows + incremental_rows,
            "start_offset": 0 if full_scan_tokens else stored_offset,
            "end_offset": end,
        })

    return {
        "schema_version": STATE_SCHEMA_VERSION,
        "updated_at_utc": now_utc(),
        "candidate_count": len(candidates),
        "evaluations": evaluations,
        "path_offsets": path_offsets,
        "last_scans": scans,
        "safety": dict(SAFETY),
    }


def treatment_row(
    source: dict[str, Any],
    evaluation: dict[str, Any],
    settlements: dict[str, Any],
) -> dict[str, Any]:
    state = evaluation.get("confirmation_at_tp")
    eligible = bool(evaluation.get("confirmation_eligible"))
    shares = fnum(source.get("entry_shares")) or 0.0
    entry_cash = fnum(source.get("entry_cash_usd")) or 0.0
    tp_proceeds = fnum(source.get("exit_proceeds_usd")) or 0.0
    tp_fee = fnum(source.get("exit_fee_usd")) or 0.0
    treatment_status = "CONTROL_ONLY_NO_CONFIRMATION"
    treatment_pnl = None
    exit_reason = evaluation.get("remainder_exit_reason")
    exit_price = fnum(evaluation.get("remainder_exit_price"))

    if eligible:
        treatment_status = "HOLDING_75_PERCENT"
        held_shares = shares * HOLD_FRACTION
        fixed_cash = (tp_proceeds - tp_fee) * TP_FRACTION
        proceeds = fnum(evaluation.get("remainder_exit_proceeds"))
        if evaluation.get("remainder_exit_at_utc") and proceeds is not None and exit_price is not None:
            treatment_pnl = fixed_cash + proceeds - fee(held_shares, exit_price) - entry_cash
            treatment_status = "CLOSED_75_PERCENT"
        else:
            slug = event_slug(source.get("event_url"))
            settlement = settlements.get(slug) if slug else None
            resolved = isinstance(settlement, dict) and settlement.get(
                "resolution_status"
            ) == "resolved"
            payouts = settlement.get("token_settlements") if resolved else None
            payout = fnum(payouts.get(str(source.get("token_id") or ""))) if isinstance(
                payouts, dict
            ) else None
            if payout in {0.0, 1.0}:
                treatment_pnl = fixed_cash + held_shares * payout - entry_cash
                treatment_status = "SETTLED_75_PERCENT"
                exit_reason = "resolved_token_payout"

    return {
        "date": source.get("date"),
        "station": source.get("station"),
        "city": source.get("city"),
        "side": str(source.get("side") or "").upper(),
        "bucket": source.get("bucket"),
        "token_id": source.get("token_id"),
        "tp_at_utc": source.get("tp_25_exit_at_utc") or source.get("closed_at_utc"),
        "confirmation_at_tp": state,
        "confirmation_eligible": eligible,
        "cohort": (
            "safe_guaranteed_no" if state == "GUARANTEED_WINNER" else
            "research_target_reached_yes"
            if state == "TARGET_REACHED_NOT_GUARANTEED" else "control_only"
        ),
        "control_full_tp_pnl_usd": fnum(source.get("realized_pnl_usd")),
        "treatment_status": treatment_status,
        "treatment_25_75_pnl_usd": (
            round(treatment_pnl, 6) if treatment_pnl is not None else None
        ),
        "remainder_exit_at_utc": evaluation.get("remainder_exit_at_utc"),
        "remainder_exit_reason": exit_reason,
        "remainder_exit_price": exit_price,
        "source_history_rows_processed": int(evaluation.get("rows_processed") or 0),
    }


def build(outputs: Path, previous_state: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    settlements = read_json(outputs / "pair_market_settlement_cache.json")
    candidates = load_candidates(outputs)
    state = update_incremental_state(outputs, candidates, previous_state)
    rows = [
        treatment_row(source, state["evaluations"][token], settlements)
        for token, source in candidates.items()
    ]
    eligible_rows = [row for row in rows if row["confirmation_eligible"]]
    realized = [
        row for row in eligible_rows
        if row["treatment_25_75_pnl_usd"] is not None
    ]
    summary = {
        "generated_at_utc": now_utc(),
        "paper_only": True,
        "live_ready": False,
        "policy": (
            "control full TP unchanged; 25/75 branch only when timestamp-aligned "
            "fact is present at proven TP"
        ),
        "qualified_control_trades": len(rows),
        "confirmation_eligible": len(eligible_rows),
        "safe_guaranteed_no": sum(
            row["cohort"] == "safe_guaranteed_no" for row in rows
        ),
        "research_target_reached_yes": sum(
            row["cohort"] == "research_target_reached_yes" for row in rows
        ),
        "treatment_realized": len(realized),
        "treatment_open": sum(
            row["treatment_status"] == "HOLDING_75_PERCENT" for row in rows
        ),
        "control_pnl_same_rows_usd": round(sum(
            fnum(row["control_full_tp_pnl_usd"]) or 0 for row in realized
        ), 6),
        "treatment_pnl_usd": round(sum(
            fnum(row["treatment_25_75_pnl_usd"]) or 0 for row in realized
        ), 6),
        "incremental_index": {
            "state_schema_version": STATE_SCHEMA_VERSION,
            "book_paths": len(state["path_offsets"]),
            "matched_rows_this_cycle": sum(
                int(row.get("matched_rows") or 0) for row in state["last_scans"]
            ),
            "full_scan_tokens_this_cycle": sum(
                int(row.get("full_scan_tokens") or 0) for row in state["last_scans"]
            ),
            "source_missing_paths": sum(
                str(row.get("status") or "").startswith("source_missing")
                for row in state["last_scans"]
            ),
        },
    }
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "summary": summary,
        "rows": rows,
        "safety": dict(SAFETY),
    }, state


def write(
    report: dict[str, Any],
    state: dict[str, Any],
    output_dir: Path,
    state_path: Path,
) -> None:
    atomic_json(state_path, state)
    atomic_json(output_dir / "CONFIRMED_HOLD_SHADOW.json", report)
    summary = report["summary"]
    lines = [
        "# Confirmed Hold Shadow", "",
        f"- control trades: `{summary['qualified_control_trades']}`",
        f"- confirmation eligible: `{summary['confirmation_eligible']}`",
        f"- guaranteed NO / target-reached YES: `{summary['safe_guaranteed_no']}` / `{summary['research_target_reached_yes']}`",
        f"- realized/open treatment: `{summary['treatment_realized']}` / `{summary['treatment_open']}`",
        f"- full TP control on comparable rows: `${summary['control_pnl_same_rows_usd']}`",
        f"- confirmation-aware 25/75: `${summary['treatment_pnl_usd']}`", "",
        "Paper-only. TARGET_REACHED_NOT_GUARANTEED is reported separately from GUARANTEED_WINNER.",
    ]
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "CONFIRMED_HOLD_SHADOW.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outputs", type=Path, default=OUT)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--state", type=Path)
    args = parser.parse_args()
    output_dir = args.output_dir or args.outputs
    state_path = args.state or output_dir / "confirmed_hold_shadow" / "state.json"
    report, state = build(args.outputs, read_json(state_path))
    write(report, state, output_dir, state_path)
    print(json.dumps(report["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
