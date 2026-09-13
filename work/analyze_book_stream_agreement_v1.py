#!/usr/bin/env python3
"""Replay bounded public book probes; never request data or alter paper decisions."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.book_stream_agreement_v1 import BookStream, full_book


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def millis(value):
    clock = datetime.fromisoformat(value)
    if clock.tzinfo is None:
        raise ValueError('missing_timezone')
    return clock.timestamp() * 1000


def analyze(root, run):
    folder = root / run
    plan_raw = (root / 'plan.json').read_bytes()
    plan = json.loads(plan_raw)
    identity = json.loads((folder / 'receipt.json').read_text())
    journal = (folder / 'journal.jsonl').read_bytes()
    if len(journal) > 8_000_000 or sha(journal) != identity['journal_sha256']:
        raise ValueError('journal_identity_or_budget')
    if sha(plan_raw) != identity['plan_sha256'] or identity['reason'] != 'completed_bounded_observation':
        raise ValueError('incomplete_or_wrong_plan')
    if identity.get('actual_orders_sent') is not False or identity.get('decision_influence') is not False:
        raise ValueError('unexpected_probe_scope')
    scope = {t['token_id']: t['condition_id'] for t in plan['tokens']}
    stream = BookStream(scope)
    events, pongs, errors, closes = Counter(), [], [], []
    http_books, last_elapsed = [], -1
    rows = [json.loads(line) for line in journal.splitlines()]
    if len(rows) > 4000:
        raise ValueError('journal_row_budget')
    for index, row in enumerate(rows):
        if row['sequence'] != index or row['elapsed_ms'] < last_elapsed:
            raise ValueError('journal_order_or_gap')
        last_elapsed = row['elapsed_ms']
        kind = row['kind']
        if kind == 'websocket_received':
            raw = row['payload'].encode()
            if sha(raw) != row['sha256'] or len(raw) != row['payload_bytes']:
                raise ValueError('frame_integrity')
            if row['payload'] == 'PONG':
                pongs.append(row)
                continue
            payload = json.loads(raw)
            for e in payload if isinstance(payload, list) else [payload]:
                events[e.get('event_type', 'missing')] += 1
            stream.apply_frame(payload, sequence=index, received_ms=millis(row['at_utc']))
        elif kind == 'http':
            digest = row['sha256']
            if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
                raise ValueError('invalid_body_filename')
            body_path = folder / (digest + '.body')
            if body_path.stat().st_size > plan['max_http_body_bytes']:
                raise ValueError('body_budget')
            raw = body_path.read_bytes()
            if sha(raw) != digest or len(raw) != row['body_bytes'] or row['http_status'] != 200 or row['error']:
                raise ValueError('http_integrity_or_failure')
            if row['role'] == 'book':
                payload = json.loads(raw)
                if row['token_id'] != payload.get('asset_id') or row['condition_id'] != payload.get('market'):
                    raise ValueError('request_token_binding')
                http_books.append((full_book(payload, scope, sequence=index,
                    received_ms=millis(row['received_at_utc']), origin='rest'), row))
        elif kind == 'websocket_close':
            closes.append(row)
        elif kind in ('experiment_error', 'sample_error'):
            errors.append(row)
    if errors:
        raise ValueError('probe_errors_present')
    comparisons = []
    for book, row in http_books:
        result = stream.compare(book)
        prior_pongs = [p for p in pongs if p['sequence'] < book.sequence]
        last_pong = prior_pongs[-1] if prior_pongs else None
        item = next(t for t in plan['tokens'] if t['token_id'] == book.asset)
        result.update(station=item['station'], bucket=item['bucket'], asset_id=book.asset,
            offset_seconds=row['offset_seconds'], body_sha256=row['sha256'],
            receipt_at_utc=row['received_at_utc'], http_headers=row['http_headers'],
            http_round_trip_seconds=(book.received_ms - millis(row['request_started_at_utc'])) / 1000,
            last_pong_age_seconds=(book.received_ms - millis(last_pong['at_utc'])) / 1000 if last_pong else None,
            observed_close_before_receipt=any(c['sequence'] < book.sequence for c in closes),
            observed_timestamp_regression_before_receipt=any(e['sequence'] < book.sequence for e in stream.regressions))
        comparisons.append(result)
    return dict(run=run, source_receipt=identity, event_counts=dict(events), pong_count=len(pongs),
        stream_timestamp_regressions=stream.regressions,
        ignored_complement_updates=stream.ignored_complement_updates,
        comparison_counts=dict(Counter(c['category'] for c in comparisons)),
        old_internal_timestamp_books=sum(c['internal_age_seconds'] > 60 for c in comparisons),
        prior_agreement_old_books=sum(c['internal_age_seconds'] > 60 and
            c['category'] == 'LATEST_PRIOR_STREAM_STATE_MATCH' for c in comparisons),
        comparisons=comparisons, stream_versions=sum(map(len, stream.history.values())),
        claim_scope='Recorded public-data agreement only; no proof of fills, profitability, or undetected exchange-side feed gaps')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError('output_already_exists')
    runs = [analyze(args.root, name) for name in ('run_1', 'run_2')]
    repo = Path(__file__).resolve().parents[1]
    result = dict(schema='book_stream_agreement_study_v1', runs=runs,
        analyzer_code_sha256={name: sha((repo / name).read_bytes()) for name in
            ('core/book_stream_agreement_v1.py', 'work/analyze_book_stream_agreement_v1.py')},
        paper_policy_changed=False, execution_permission=False)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + '\n')
    print(json.dumps([dict(run=r['run'], counts=r['comparison_counts'],
        old_books=r['old_internal_timestamp_books'], old_latest_matches=r['prior_agreement_old_books'],
        regressions=len(r['stream_timestamp_regressions'])) for r in runs]))


if __name__ == '__main__':
    main()
