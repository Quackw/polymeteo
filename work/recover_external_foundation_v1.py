#!/usr/bin/env python3
"""Recover relocated research assets without executing their code or changing links.

The old SQLite is opened read-only. Only temperature-market rows are exported;
their fetched_at is a historical database value, not a verified HTTP receipt.
No returned row is admitted to a model or to a settlement ledger by this tool.
"""
from __future__ import annotations

import ast
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import sqlite3
import time

from build_foundation_inventory_v1 import safe_name, source_symbols


REPO = Path(__file__).resolve().parents[1]
EXTERNAL = Path('/Users/mac/Projects/iCloudOffload/PolymeteoExternal')
OUTPUT = REPO / 'outputs/foundation_external_recovery_2026-09-08'
MAX_ROWS = 25000
MAX_RAW_BYTES = 256 * 1024 * 1024
MAX_SECONDS = 60


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def save(name, value):
    path = OUTPUT / name
    with path.open('x') as out:
        json.dump(value, out, ensure_ascii=False, indent=2, sort_keys=True)
        out.write('\n')


def file_identity(path):
    stat = path.stat()
    with path.open('rb') as f:
        header = f.read(100)
    return dict(path=str(path), bytes=stat.st_size, mtime_ns=stat.st_mtime_ns,
                device=stat.st_dev, inode=stat.st_ino, header_sha256=sha(header),
                full_database_sha256=None)


def json_array(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return []
    return value if isinstance(value, list) else []


def recover_code():
    selected = []
    for project, dirs, suffix in (
        ('trader', ['bot', 'scripts', 'tests'], '.py'),
        ('poly-market-backtesting', ['src', 'tests'], '.ts'),
    ):
        root = EXTERNAL / project
        paths = {root / 'README.md'}
        for folder in dirs:
            paths.update((root / folder).rglob('*' + suffix))
        for filename in ('LICENSE', 'requirements.txt', 'package.json',
                         'tsconfig.json', 'AGENTS.md', 'config.example.json'):
            if (root / filename).is_file():
                paths.add(root / filename)
        for path in sorted(paths):
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
                raise ValueError('unexpected_source_file')
            raw = path.read_bytes()
            relative = Path(project) / path.relative_to(root)
            destination = OUTPUT / 'recovered' / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open('xb') as out:
                out.write(raw)
            if sha(destination.read_bytes()) != sha(path.read_bytes()):
                raise ValueError('source_changed_during_copy')
            selected.append(dict(path=str(relative), bytes=len(raw), sha256=sha(raw),
                                 original_path=str(path), executed=False))
    save('recovered_files.json', selected)

    modules, symbols, dataclass_fields, ts_fields = [], defaultdict(list), [], []
    for item in selected:
        path = OUTPUT / 'recovered' / item['path']
        raw = path.read_bytes()
        if path.suffix == '.py':
            parsed = source_symbols(raw)
            modules.append(dict(path=item['path'], sha256=item['sha256'], **parsed))
            for name in set(parsed['field_references']) | set(parsed['python_variables']):
                symbols[name].append(dict(path=item['path'], sha256=item['sha256'],
                    field_lines=parsed['field_references'].get(name, []),
                    python_line=parsed['python_variables'].get(name)))
            for node in ast.walk(ast.parse(raw)):
                if not isinstance(node, ast.ClassDef):
                    continue
                is_dataclass = any(isinstance(d, ast.Name) and d.id == 'dataclass' or
                    isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and
                    d.func.id == 'dataclass' for d in node.decorator_list)
                if not is_dataclass:
                    continue
                for field in node.body:
                    if isinstance(field, ast.AnnAssign) and isinstance(field.target, ast.Name) and safe_name(field.target.id):
                        dataclass_fields.append(dict(class_name=node.name, name=field.target.id,
                            type=ast.unparse(field.annotation), path=item['path'], line=field.lineno,
                            training_eligible=False, role='execution_or_configuration_context'))
        elif path.suffix == '.ts':
            # Deliberately limited to explicit interfaces; no claim of a TS semantic index.
            interface = None
            for line_no, line in enumerate(raw.decode().splitlines(), 1):
                match = re.match(r'export interface (\w+)', line)
                if match:
                    interface = match.group(1)
                elif interface and line.startswith('}'):
                    interface = None
                elif interface:
                    field = re.match(r'\s+(\w+)\??:\s*(.+);\s*$', line)
                    if field and safe_name(field.group(1)):
                        ts_fields.append(dict(interface=interface, name=field.group(1),
                            type=field.group(2), path=item['path'], line=line_no,
                            training_eligible=False, extraction='explicit_interface_line_pattern'))
    save('python_module_index.json', modules)
    save('python_symbol_index.json', [dict(name=n, occurrences=v) for n, v in sorted(symbols.items())])
    save('execution_and_market_fields.json', dict(python_dataclasses=dataclass_fields,
         typescript_interfaces=ts_fields, automatic_training_allowlist=False))
    return dict(recovered_files=len(selected), recovered_bytes=sum(x['bytes'] for x in selected),
        python_modules=len(modules), python_unique_symbol_names=len(symbols),
        dataclass_fields=len(dataclass_fields), typescript_interface_fields=len(ts_fields))


def recover_weather():
    db = EXTERNAL / 'poly-market-backtesting/data/polymarket.sqlite'
    before = file_identity(db)
    sidecars = {suffix: Path(str(db) + suffix).exists() for suffix in ('-wal', '-shm', '-journal')}
    if any(sidecars.values()):
        raise ValueError('database_has_sidecars_need_consistent_snapshot')
    started = time.monotonic()
    connection = sqlite3.connect(db.as_uri() + '?mode=ro', uri=True, timeout=2)
    connection.execute('PRAGMA query_only=ON')
    connection.set_progress_handler(lambda: int(time.monotonic() - started > MAX_SECONDS), 10000)
    queries = []

    def query(sql):
        rows = connection.execute(sql).fetchall()
        queries.append(dict(sql=sql, rows=rows))
        return rows

    schema = query("SELECT type,name,sql FROM sqlite_schema WHERE type IN ('table','index') ORDER BY type,name")
    total = query('SELECT count(*) FROM markets')[0][0]
    bounds = query("SELECT min(closed_time),max(closed_time),min(fetched_at),max(fetched_at) FROM markets")[0]
    runs = query('SELECT id,status,started_at,updated_at,completed_at,pages_fetched,markets_fetched FROM backfill_runs ORDER BY id DESC LIMIT 5')
    expected = query("SELECT count(*) FROM markets WHERE slug GLOB 'highest-temperature-in-*'")[0][0]
    if expected > MAX_ROWS:
        raise ValueError('row_budget_exceeded')
    sql = "SELECT id,slug,closed_time,fetched_at,page_no,payload_json FROM markets WHERE slug GLOB 'highest-temperature-in-*' ORDER BY slug,id"
    plan = query('EXPLAIN QUERY PLAN ' + sql)
    counters, field_types, events, dates, city_events = Counter(), defaultdict(Counter), {}, set(), defaultdict(set)
    archived_rows_sha, raw_bytes = hashlib.sha256(), 0
    stream = OUTPUT / 'historical_temperature_markets.jsonl.gz'
    examples = []
    with stream.open('xb') as file_out, gzip.GzipFile(filename='', mode='wb', fileobj=file_out, mtime=0) as compressed:
        for row in connection.execute(sql):
            if time.monotonic() - started > MAX_SECONDS:
                raise ValueError('wall_budget_exceeded')
            counters['exported_rows'] += 1
            raw_bytes += len(row[-1].encode())
            if counters['exported_rows'] > MAX_ROWS or raw_bytes > MAX_RAW_BYTES:
                raise ValueError('export_budget_exceeded')
            # Keep original payload text exactly; a later parser can verify every raw byte.
            record = dict(zip(('id', 'slug', 'closed_time', 'fetched_at', 'page_no', 'payload_json'), row))
            record['payload_sha256'] = sha(row[-1].encode())
            encoded = (json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode()
            archived_rows_sha.update(encoded)
            compressed.write(encoded)
            payload = json.loads(row[-1])
            for key, value in payload.items():
                if safe_name(key):
                    field_types[key][type(value).__name__] += 1
            outcomes, prices = json_array(payload.get('outcomes')), json_array(payload.get('outcomePrices'))
            binary = outcomes == ['Yes', 'No']
            counters['strict_yes_no_order_rows'] += binary
            counters['closed_true_rows'] += payload.get('closed') is True
            counters['uma_resolved_rows'] += payload.get('umaResolutionStatus') == 'resolved'
            deterministic = False
            try:
                values = [float(p) for p in prices]
                deterministic = len(values) == 2 and sorted(values) == [0.0, 1.0]
            except (TypeError, ValueError):
                values = []
            counters['binary_zero_one_closed_uma_resolved_rows'] += bool(binary and deterministic and
                payload.get('closed') is True and payload.get('umaResolutionStatus') == 'resolved')
            loose_winner = binary and len(values) == 2 and all(abs(x) != float('inf') and x == x for x in values) and values[0] != values[1]
            counters['old_price_comparison_winner_without_zero_one_rows'] += bool(loose_winner and not deterministic)
            if loose_winner and not deterministic and len(examples) < 10:
                examples.append(dict(id=row[0], slug=row[1], prices=prices,
                    closed=payload.get('closed'), uma_status=payload.get('umaResolutionStatus'),
                    payload_sha256=record['payload_sha256']))
            matches = [e for e in payload.get('events', []) if isinstance(e, dict) and
                isinstance(e.get('slug'), str) and row[1].startswith(e['slug'] + '-') and
                re.fullmatch(r'highest-temperature-in-[a-z-]+-on-[a-z]+-\d{1,2}-20\d\d', e['slug'])]
            if len(matches) != 1:
                counters['ambiguous_or_missing_event_slug_rows'] += 1
                continue
            event = matches[0]
            slug = event['slug']
            entry = events.setdefault(slug, dict(slug=slug, id=str(event.get('id', '')), market_ids=[],
                winner_candidates=[], source_urls=set()))
            entry['market_ids'].append(row[0])
            if binary and deterministic and values[0] == 1:
                entry['winner_candidates'].append(row[0])
            if isinstance(payload.get('resolutionSource'), str):
                entry['source_urls'].add(payload['resolutionSource'])
            match = re.fullmatch(r'highest-temperature-in-(.+)-on-([a-z]+-\d{1,2}-20\d\d)', slug)
            city_events[match.group(1)].add(slug)
            try:
                dates.add(datetime.strptime(match.group(2), '%B-%d-%Y').date().isoformat())
            except ValueError:
                counters['event_date_parse_errors'] += 1
    if counters['exported_rows'] != expected:
        raise ValueError('export_count_mismatch')
    # Repeat the ordered source query and independently compare to decompressed records.
    source_iter = iter(connection.execute(sql))
    verified = 0
    with gzip.open(stream, 'rt') as replay:
        for line in replay:
            item = json.loads(line)
            row = next(source_iter)
            if tuple(item[k] for k in ('id', 'slug', 'closed_time', 'fetched_at', 'page_no', 'payload_json')) != row:
                raise ValueError('archive_source_row_mismatch')
            if sha(item['payload_json'].encode()) != item['payload_sha256']:
                raise ValueError('archive_payload_hash_mismatch')
            verified += 1
            if time.monotonic() - started > MAX_SECONDS:
                raise ValueError('verification_wall_budget')
    if next(source_iter, None) is not None or verified != expected:
        raise ValueError('archive_incomplete')
    connection.close()
    after = file_identity(db)
    if before != after or any(Path(str(db) + suffix).exists() for suffix in sidecars):
        raise ValueError('database_changed_during_read')
    manifest = [dict(**{k: v for k, v in e.items() if k != 'source_urls'},
                     source_urls=sorted(e['source_urls']), settlement_eligible=False,
                     note='Snapshot inventory; full ladder, authority and finality not validated')
                for e in sorted(events.values(), key=lambda x: x['slug'])]
    save('temperature_event_inventory.json', manifest)
    save('historical_market_field_schema.json', dict(fields=field_types,
         role='historical market metadata and post-outcome snapshot; not forecast inputs'))
    result = dict(captured_at_utc=now(), database_before=before, database_after=after,
        source_unchanged=True, sqlite_read_only=True, full_integrity_check=False, sidecars=sidecars,
        sql_queries=queries, full_market_rows=total, date_ranges=bounds, backfill_runs=runs,
        weather_query=sql, weather_query_plan=plan, counters=dict(counters),
        unique_events=len(events), event_dates=len(dates), earliest_event_date=min(dates, default=None),
        latest_event_date=max(dates, default=None), city_event_counts={k: len(v) for k, v in sorted(city_events.items())},
        event_count_with_one_yes_candidate=sum(len(e['winner_candidates']) == 1 for e in events.values()),
        loose_winner_examples=examples, exported_payload_bytes=raw_bytes,
        compressed_bytes=stream.stat().st_size, compressed_sha256=sha(stream.read_bytes()),
        ordered_export_stream_sha256=archived_rows_sha.hexdigest(), verified_source_rows=verified,
        wall_seconds=time.monotonic() - started, automatic_training_allowlist=False,
        automatic_settlement_labels=False, historical_fetched_at_is_http_receipt=False,
        no_entry_book_or_forecast_history_in_this_database_schema=True)
    save('database_recovery_receipt.json', result)
    return {k: result[k] for k in ('full_market_rows', 'counters', 'unique_events', 'event_dates',
        'earliest_event_date', 'latest_event_date', 'compressed_bytes', 'verified_source_rows')}


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if (OUTPUT / 'recovered').exists() or (OUTPUT / 'historical_temperature_markets.jsonl.gz').exists():
        raise ValueError('recovery_already_started_do_not_overwrite')
    started = now()
    code = recover_code()
    weather = recover_weather()
    save('recovery_summary.json', dict(started_at_utc=started, ended_at_utc=now(), code=code,
        weather=weather, recovery_tool_sha256=sha(Path(__file__).read_bytes()),
        original_foundation_archive_unchanged=True, existing_symlinks_unchanged=True,
        runtime_changed=False, orders_sent=0, paid_apis_used=False))
    print(json.dumps(dict(code=code, weather=weather), ensure_ascii=False))


if __name__ == '__main__':
    main()
