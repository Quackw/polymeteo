#!/usr/bin/env python3
"""One-time low-memory migration of finished flip comparisons to an archive.

The legacy state can be hundreds of megabytes and cannot be decoded on the
observer VPS. This tool scans it through mmap, retains active comparisons in
the hot state, writes every finished comparison to a deterministic JSONL
batch, and creates a hard-link backup before replacing the state.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import mmap
import os
from pathlib import Path
import sys
from typing import BinaryIO

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.flip_paper_contract import (
    add_money_archive_totals,
    compact_active_comparison_position,
    compact_money_position,
)


ACTIVE = {"open", "official_pending"}
WHITESPACE = b" \t\r\n"
COPY_CHUNK = 4 * 1024 * 1024


def skip_ws(data: mmap.mmap, index: int) -> int:
    size = len(data)
    while index < size and data[index] in WHITESPACE:
        index += 1
    return index


def string_end(data: mmap.mmap, index: int) -> int:
    assert data[index] == 34
    index += 1
    escaped = False
    while index < len(data):
        value = data[index]
        index += 1
        if escaped:
            escaped = False
        elif value == 92:
            escaped = True
        elif value == 34:
            return index
    raise ValueError("unterminated JSON string")


def value_end(data: mmap.mmap, index: int) -> int:
    index = skip_ws(data, index)
    first = data[index]
    if first == 34:
        return string_end(data, index)
    if first not in (91, 123):
        while index < len(data) and data[index] not in b",}] \t\r\n":
            index += 1
        return index
    depth = 0
    in_string = False
    escaped = False
    while index < len(data):
        value = data[index]
        index += 1
        if in_string:
            if escaped:
                escaped = False
            elif value == 92:
                escaped = True
            elif value == 34:
                in_string = False
            continue
        if value == 34:
            in_string = True
        elif value in (91, 123):
            depth += 1
        elif value in (93, 125):
            depth -= 1
            if depth == 0:
                return index
    raise ValueError("unterminated JSON value")


def write_span(stream: BinaryIO, data: mmap.mmap, start: int, end: int) -> None:
    while start < end:
        stop = min(end, start + COPY_CHUNK)
        stream.write(data[start:stop])
        start = stop


def archive_comparisons(
    data: mmap.mmap,
    start: int,
    end: int,
    state_stream: BinaryIO,
    archive_stream: BinaryIO,
    active_evidence_stream: BinaryIO,
    active_digest: "hashlib._Hash",
    digest: "hashlib._Hash",
) -> dict:
    totals = {
        "rows": 0,
        "officially_closed": 0,
        "official_hold_pnl_usd": 0.0,
        "status_counts": {},
    }
    index = skip_ws(data, start)
    if data[index] != 91:
        raise ValueError("comparison_positions must be an array")
    index += 1
    state_stream.write(b"[")
    retained = 0
    while True:
        index = skip_ws(data, index)
        if data[index] == 93:
            break
        item_end = value_end(data, index)
        position = json.loads(data[index:item_end])
        status = str(position.get("status") or "unknown")
        if status in ACTIVE:
            write_span(active_evidence_stream, data, index, item_end)
            active_evidence_stream.write(b"\n")
            active_digest.update(data[index:item_end])
            active_digest.update(b"\n")
            position = compact_active_comparison_position(position)
            encoded = json.dumps(
                position,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8")
            if retained:
                state_stream.write(b",")
            state_stream.write(encoded)
            retained += 1
        else:
            write_span(archive_stream, data, index, item_end)
            archive_stream.write(b"\n")
            digest.update(data[index:item_end])
            digest.update(b"\n")
            totals["rows"] += 1
            counts = totals["status_counts"]
            counts[status] = int(counts.get(status) or 0) + 1
            if status == "closed_official":
                totals["officially_closed"] += 1
                try:
                    totals["official_hold_pnl_usd"] += float(
                        (position.get("hold") or {}).get("pnl_usd") or 0.0
                    )
                except (TypeError, ValueError):
                    pass
        index = skip_ws(data, item_end)
        if data[index] == 44:
            index += 1
            continue
        if data[index] == 93:
            break
        raise ValueError("invalid comparison_positions separator")
    state_stream.write(b"]")
    totals["official_hold_pnl_usd"] = round(
        totals["official_hold_pnl_usd"], 8
    )
    totals["active_retained"] = retained
    return totals


def merge_totals(current: dict, added: dict) -> dict:
    result = dict(current or {})
    result["rows"] = int(result.get("rows") or 0) + int(added.get("rows") or 0)
    result["officially_closed"] = (
        int(result.get("officially_closed") or 0)
        + int(added.get("officially_closed") or 0)
    )
    result["official_hold_pnl_usd"] = round(
        float(result.get("official_hold_pnl_usd") or 0.0)
        + float(added.get("official_hold_pnl_usd") or 0.0),
        8,
    )
    counts = dict(result.get("status_counts") or {})
    for status, count in (added.get("status_counts") or {}).items():
        counts[status] = int(counts.get(status) or 0) + int(count)
    result["status_counts"] = counts
    return result


def compact_money_positions_array(
    data: mmap.mmap,
    start: int,
    state_stream: BinaryIO,
    evidence_stream: BinaryIO,
    evidence_digest: "hashlib._Hash",
    archive_stream: BinaryIO,
    archive_digest: "hashlib._Hash",
) -> dict:
    index = skip_ws(data, start)
    if data[index] != 91:
        raise ValueError("positions must be an array")
    index += 1
    state_stream.write(b"[")
    retained = 0
    archived = 0
    archive_totals: dict = {}
    while True:
        index = skip_ws(data, index)
        if data[index] == 93:
            break
        item_end = value_end(data, index)
        write_span(evidence_stream, data, index, item_end)
        evidence_stream.write(b"\n")
        evidence_digest.update(data[index:item_end])
        evidence_digest.update(b"\n")
        position = json.loads(data[index:item_end])
        if str(position.get("status") or "") in ACTIVE:
            position = compact_money_position(position)
            if retained:
                state_stream.write(b",")
            state_stream.write(json.dumps(
                position,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            ).encode("utf-8"))
            retained += 1
        else:
            write_span(archive_stream, data, index, item_end)
            archive_stream.write(b"\n")
            archive_digest.update(data[index:item_end])
            archive_digest.update(b"\n")
            archived += 1
            archive_totals = add_money_archive_totals(archive_totals, [position])
        index = skip_ws(data, item_end)
        if data[index] == 44:
            index += 1
            continue
        if data[index] == 93:
            break
        raise ValueError("invalid positions separator")
    state_stream.write(b"]")
    return {
        "retained": retained,
        "archived": archived,
        "archive_totals": archive_totals,
    }


def migrate(state_path: Path, backup_path: Path, archive_dir: Path) -> dict:
    if backup_path.exists():
        raise FileExistsError(f"backup already exists: {backup_path}")
    archive_dir.mkdir(parents=True, exist_ok=True)
    state_incoming = state_path.with_suffix(state_path.suffix + ".comparison-migration")
    archive_incoming = archive_dir / ".comparison-migration.jsonl"
    active_evidence_dir = archive_dir / "active_evidence"
    active_evidence_dir.mkdir(parents=True, exist_ok=True)
    active_evidence_incoming = (
        active_evidence_dir / ".active-comparison-evidence-migration.jsonl"
    )
    position_evidence_dir = archive_dir.parent / "flip_paper_position_evidence_archive"
    position_evidence_dir.mkdir(parents=True, exist_ok=True)
    position_evidence_incoming = (
        position_evidence_dir / ".position-evidence-migration.jsonl"
    )
    money_archive_dir = archive_dir.parent / "flip_paper_money_archive"
    money_archive_dir.mkdir(parents=True, exist_ok=True)
    money_archive_incoming = money_archive_dir / ".money-migration.jsonl"
    digest = hashlib.sha256()
    active_digest = hashlib.sha256()
    position_digest = hashlib.sha256()
    money_archive_digest = hashlib.sha256()
    money_result: dict = {"retained": 0, "archived": 0, "archive_totals": {}}
    added_totals: dict = {}
    existing_totals: dict = {}
    existing_money_totals: dict = {}
    wrote_member = False

    with state_path.open("rb") as source, mmap.mmap(
        source.fileno(), 0, access=mmap.ACCESS_READ
    ) as data, state_incoming.open("wb") as state_stream, archive_incoming.open(
        "wb"
    ) as archive_stream, active_evidence_incoming.open(
        "wb"
    ) as active_evidence_stream, position_evidence_incoming.open(
        "wb"
    ) as position_evidence_stream, money_archive_incoming.open(
        "wb"
    ) as money_archive_stream:
        index = skip_ws(data, 0)
        if data[index] != 123:
            raise ValueError("state must be a JSON object")
        index += 1
        state_stream.write(b"{")
        while True:
            index = skip_ws(data, index)
            if data[index] == 125:
                break
            key_start = index
            key_end = string_end(data, index)
            key = json.loads(data[key_start:key_end])
            index = skip_ws(data, key_end)
            if data[index] != 58:
                raise ValueError(f"missing colon after {key}")
            value_start = skip_ws(data, index + 1)
            try:
                end = value_end(data, value_start)
            except ValueError as exc:
                raise ValueError(
                    f"cannot scan top-level key {key!r} at byte {value_start}: {exc}"
                ) from exc

            if key == "comparison_archive_totals":
                existing_totals = json.loads(data[value_start:end])
            elif key == "money_archive_totals":
                existing_money_totals = json.loads(data[value_start:end])
            elif key == "comparison_history_contract":
                pass
            elif key == "money_history_contract":
                pass
            else:
                if wrote_member:
                    state_stream.write(b",")
                state_stream.write(json.dumps(key).encode("utf-8") + b":")
                if key == "comparison_positions":
                    added_totals = archive_comparisons(
                        data,
                        value_start,
                        end,
                        state_stream,
                        archive_stream,
                        active_evidence_stream,
                        active_digest,
                        digest,
                    )
                elif key == "positions":
                    money_result = compact_money_positions_array(
                        data,
                        value_start,
                        state_stream,
                        position_evidence_stream,
                        position_digest,
                        money_archive_stream,
                        money_archive_digest,
                    )
                else:
                    write_span(state_stream, data, value_start, end)
                wrote_member = True
            index = skip_ws(data, end)
            if data[index] == 44:
                index += 1
                continue
            if data[index] == 125:
                break
            raise ValueError(f"invalid top-level separator after {key}")

        totals = merge_totals(existing_totals, added_totals)
        if wrote_member:
            state_stream.write(b",")
        state_stream.write(b'"comparison_archive_totals":')
        state_stream.write(
            json.dumps(totals, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
        )
        state_stream.write(
            b',"comparison_history_contract":'
            b'{"archive":"flip_paper_comparison_archive/*.jsonl",'
            b'"policy":"all finished alternatives archived; no observation discarded",'
            b'"runtime":"active alternatives only"}'
        )
        money_totals = dict(existing_money_totals or {})
        added_money = money_result.get("archive_totals") or {}
        money_totals["rows"] = int(money_totals.get("rows") or 0) + int(added_money.get("rows") or 0)
        counts = dict(money_totals.get("status_counts") or {})
        for status, count in (added_money.get("status_counts") or {}).items():
            counts[status] = int(counts.get(status) or 0) + int(count)
        money_totals["status_counts"] = counts
        for key in ("completed_replacements", "officially_closed", "officially_closed_with_pnl"):
            money_totals[key] = int(money_totals.get(key) or 0) + int(added_money.get(key) or 0)
        for key in ("replacement_realized_pnl_usd", "official_realized_pnl_usd"):
            money_totals[key] = round(float(money_totals.get(key) or 0.0) + float(added_money.get(key) or 0.0), 8)
        money_totals["largest_official_winner_usd"] = round(max(
            float(money_totals.get("largest_official_winner_usd") or 0.0),
            float(added_money.get("largest_official_winner_usd") or 0.0),
        ), 8)
        state_stream.write(b',"money_archive_totals":')
        state_stream.write(json.dumps(
            money_totals, ensure_ascii=False, separators=(",", ":"), sort_keys=True
        ).encode("utf-8"))
        state_stream.write(
            b',"money_history_contract":'
            b'{"archive":"flip_paper_money_archive/*.jsonl",'
            b'"learning_export":"FLIP_PAPER_LEARNING_POSITIONS.json",'
            b'"policy":"all inactive money positions archived; no observation discarded",'
            b'"runtime":"active money positions only"}'
        )
        state_stream.write(b"}\n")
        state_stream.flush()
        os.fsync(state_stream.fileno())
        archive_stream.flush()
        os.fsync(archive_stream.fileno())
        active_evidence_stream.flush()
        os.fsync(active_evidence_stream.fileno())
        position_evidence_stream.flush()
        os.fsync(position_evidence_stream.fileno())
        money_archive_stream.flush()
        os.fsync(money_archive_stream.fileno())

    batch_name = None
    if int(added_totals.get("rows") or 0):
        batch_name = f"batch_migration_{digest.hexdigest()[:20]}.jsonl"
        destination = archive_dir / batch_name
        if destination.exists():
            archive_incoming.unlink()
        else:
            os.replace(archive_incoming, destination)
    else:
        archive_incoming.unlink()

    active_batch_name = None
    if int(added_totals.get("active_retained") or 0):
        active_batch_name = (
            f"batch_active_evidence_{active_digest.hexdigest()[:20]}.jsonl"
        )
        active_destination = active_evidence_dir / active_batch_name
        if active_destination.exists():
            active_evidence_incoming.unlink()
        else:
            os.replace(active_evidence_incoming, active_destination)
    else:
        active_evidence_incoming.unlink()

    position_batch_name = None
    if int(money_result.get("retained") or 0) + int(money_result.get("archived") or 0):
        position_batch_name = (
            f"batch_position_evidence_{position_digest.hexdigest()[:20]}.jsonl"
        )
        position_destination = position_evidence_dir / position_batch_name
        if position_destination.exists():
            position_evidence_incoming.unlink()
        else:
            os.replace(position_evidence_incoming, position_destination)
    else:
        position_evidence_incoming.unlink()

    money_archive_batch = None
    if int(money_result.get("archived") or 0):
        money_archive_batch = (
            f"batch_money_migration_{money_archive_digest.hexdigest()[:20]}.jsonl"
        )
        money_destination = money_archive_dir / money_archive_batch
        if money_destination.exists():
            money_archive_incoming.unlink()
        else:
            os.replace(money_archive_incoming, money_destination)
    else:
        money_archive_incoming.unlink()

    os.link(state_path, backup_path)
    os.replace(state_incoming, state_path)
    return {
        "state": str(state_path),
        "backup": str(backup_path),
        "archive_batch": batch_name,
        "active_evidence_batch": active_batch_name,
        "position_evidence_batch": position_batch_name,
        "money_positions_compacted": (
            int(money_result.get("retained") or 0)
            + int(money_result.get("archived") or 0)
        ),
        "money_positions_retained": int(money_result.get("retained") or 0),
        "money_positions_archived": int(money_result.get("archived") or 0),
        "money_archive_batch": money_archive_batch,
        "money_archive_totals": money_totals,
        "archived": int(added_totals.get("rows") or 0),
        "active_retained": int(added_totals.get("active_retained") or 0),
        "archive_totals": totals,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--backup", type=Path, required=True)
    parser.add_argument("--archive-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(
        migrate(args.state, args.backup, args.archive_dir),
        ensure_ascii=False,
        sort_keys=True,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
