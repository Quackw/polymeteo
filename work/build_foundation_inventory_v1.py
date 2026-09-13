#!/usr/bin/env python3
"""Bounded, read-only index of project assets; never import project/model code.

This is an inventory, not proof that a variable is predictive or data is causal.
Large data remains in place. Only names/types, source locations and metadata are
exported; credential files, hidden directories, executable model deserialization
and arbitrary JSON values are deliberately outside the content scan.
"""
from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import io
import json
import os
import re
import stat
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

SKIP_DIRS = {'.git', '.codex', '.agents', '__pycache__', 'node_modules',
             'site-packages', 'venv', '.venv', 'env', '.mypy_cache', '.pytest_cache'}
SECRET = re.compile(r'(password|passwd|credential|private.?key|api.?key|secret|'
                    r'явки|пароли|(^|[._-])id_(rsa|ed25519)|\.pem$|\.key$)', re.I)
FIELD = re.compile(r'[A-Za-z_][A-Za-z0-9_.:-]{0,119}\Z')
SOURCE_DIRS = {'core', 'forecast', 'scripts', 'work', 'analysis', 'evidence',
               'gates', 'monitoring', 'trading', 'market', 'sources', 'ops',
               'compatibility', 'legacy', 'experiments', 'regional_model_lab',
               'tests', 'deploy', 'runtime'}
DATA_SUFFIXES = {'.json', '.jsonl', '.ndjson', '.csv', '.tsv', '.contract'}
TIME_KEY = re.compile(r'(date|time|generated|captured|received|observed|cycle|valid)', re.I)
ISO_DATE = re.compile(r'^20\d\d-\d\d-\d\d(?:[T ][0-9:.+Z-]+)?$')


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def safe_name(value):
    return isinstance(value, str) and bool(FIELD.fullmatch(value)) and not SECRET.search(value)


def source_symbols(raw):
    tree = ast.parse(raw)
    fields, variables, functions, imports, constants = defaultdict(set), {}, {}, set(), {}
    for node in ast.walk(tree):
        line = getattr(node, 'lineno', 0)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            functions.setdefault(node.name, line)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and safe_name(node.id):
            variables.setdefault(node.id, line)
        if isinstance(node, ast.arg) and safe_name(node.arg):
            variables.setdefault(node.arg, line)
        if isinstance(node, ast.Import):
            imports.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add('.' * node.level + node.module)
        keys = []
        if isinstance(node, ast.Dict):
            keys = node.keys
        elif isinstance(node, ast.Subscript):
            keys = [node.slice]
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute) and node.func.attr in {'get', 'setdefault', 'pop'}:
                keys = node.args[:1]
            for k in node.keywords:
                if safe_name(k.arg):
                    fields[k.arg].add(line)
        for k in keys:
            if isinstance(k, ast.Constant) and safe_name(k.value):
                fields[k.value].add(getattr(k, 'lineno', line))
        if isinstance(node, ast.Assign) and isinstance(node.value, (ast.List, ast.Tuple, ast.Set)):
            for t in node.targets:
                if isinstance(t, ast.Name) and re.search(r'(feature|column|schema|field)', t.id, re.I):
                    values = [v.value for v in node.value.elts if isinstance(v, ast.Constant) and safe_name(v.value)]
                    if values:
                        constants[t.id] = {'line': line, 'names': values}
    return {'field_references': {k: sorted(v) for k, v in sorted(fields.items())},
            'python_variables': variables, 'definitions': functions,
            'imports': sorted(imports), 'declared_field_lists': constants}


def schema_of(payload, max_nodes=20000):
    fields, dates = defaultdict(set), set()
    visited = 0
    def walk(value, path='', depth=0):
        nonlocal visited
        visited += 1
        if depth > 8 or visited > max_nodes:
            return
        if isinstance(value, dict):
            for key, item in value.items():
                if SECRET.search(str(key)):
                    continue
                # Token identifiers and station/day map keys are not schema names.
                name = key if safe_name(key) and len(key) < 64 else '*'
                child = path + '.' + name if path else name
                fields[child].add(type(item).__name__)
                if TIME_KEY.search(str(key)) and isinstance(item, str) and ISO_DATE.fullmatch(item):
                    dates.add(item)
                walk(item, child, depth + 1)
        elif isinstance(value, list):
            for item in value[:3]:
                walk(item, path + '[]', depth + 1)
    walk(payload)
    return {'fields': {k: sorted(v) for k, v in sorted(fields.items())},
            'sample_time_values': sorted(dates)[:30],
            'node_limit_reached': visited > max_nodes,
            'coverage': 'schema sample only; times are not complete coverage or receipt proof'}


def data_schema(path, size, max_json_bytes, sample_bytes):
    suffix = path.suffix.lower()
    if suffix in {'.csv', '.tsv'}:
        with path.open('rb') as f:
            raw = f.read(sample_bytes)
        header = next(csv.reader(io.StringIO(raw.decode('utf-8-sig', errors='replace')),
                                 delimiter='\t' if suffix == '.tsv' else ','), [])
        return {'fields': {k: ['untyped_csv_column'] for k in header if safe_name(k)},
                'coverage': 'header only; no row count, null rate or date coverage claimed'}
    if suffix in {'.jsonl', '.ndjson'}:
        with path.open('rb') as f:
            head = f.read(sample_bytes)
            f.seek(max(0, size-sample_bytes))
            tail = f.read(sample_bytes)
        head_lines = head.splitlines()[:-1] if len(head) == sample_bytes else head.splitlines()
        tail_lines = tail.splitlines()[1:] if size > sample_bytes else []
        rows = []
        for raw in head_lines[:3] + tail_lines[-3:]:
            try:
                rows.append(json.loads(raw))
            except (ValueError, UnicodeDecodeError):
                pass
        result = schema_of({'sample_records': rows})
        result['sample_records_decoded'] = len(rows)
        result['coverage'] = 'bounded first/last records; not full history or receipt proof'
        return result
    if size <= max_json_bytes:
        with path.open('rb') as f:
            raw = f.read(max_json_bytes+1)
        if len(raw) > max_json_bytes:
            return {'coverage': 'grew beyond JSON read limit'}
        return dict(schema_of(json.loads(raw)), snapshot_sha256=hashlib.sha256(raw).hexdigest())
    return {'coverage': 'metadata only; JSON exceeds bounded read limit'}


def scan(root, label, *, parse_sources=True, sample_data=True, max_files=100000,
         max_json_bytes=524288, sample_bytes=65536, exclude_prefixes=()):
    root = root.resolve()
    if not root.is_dir():
        raise ValueError('inventory_root_missing_or_not_directory')
    files, sources, schemas, docs, errors = [], [], [], [], []
    skipped = Counter()
    seen_dirs = set()
    started = utc_now()
    truncated = False
    for base, dirs, names in os.walk(root, followlinks=False):
        basepath = Path(base)
        relbase = basepath.relative_to(root)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith('.')
                         and not SECRET.search(d)
                         and not any(str(relbase/d).startswith(p) for p in exclude_prefixes))
        # Directory links are recorded, never recursively followed (no double counting).
        for d in dirs[:]:
            p = basepath/d
            if p.is_symlink():
                files.append({'path': str(p.relative_to(root)), 'kind': 'directory_symlink',
                              'target': os.readlink(p)})
                dirs.remove(d)
        for name in sorted(names):
            p = basepath/name
            rel = str(p.relative_to(root))
            if name.startswith('.') or SECRET.search(name) or any(rel.startswith(x) for x in exclude_prefixes):
                skipped['hidden_or_sensitive_or_excluded_file'] += 1
                continue
            if len(files) >= max_files:
                truncated = True
                break
            try:
                st = p.lstat()
                if stat.S_ISLNK(st.st_mode):
                    files.append({'path': rel, 'kind': 'file_symlink', 'target': os.readlink(p)})
                    continue
                if not stat.S_ISREG(st.st_mode):
                    skipped['nonregular'] += 1
                    continue
                row = {'path': rel, 'kind': 'file', 'bytes': st.st_size,
                       'modified_at_utc': datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(),
                       'suffix': p.suffix.lower(), 'top_level': rel.split('/')[0] if '/' in rel else '(root)'}
                files.append(row)
                source_scope = '/' not in rel or rel.split('/')[0] in SOURCE_DIRS
                if parse_sources and p.suffix == '.py' and source_scope and st.st_size <= 2_000_000:
                    raw = p.read_bytes()
                    row['sha256'] = hashlib.sha256(raw).hexdigest()
                    sources.append(dict(path=rel, sha256=row['sha256'], **source_symbols(raw)))
                elif sample_data and p.suffix.lower() in DATA_SUFFIXES:
                    schemas.append(dict(path=rel, **data_schema(p, st.st_size, max_json_bytes, sample_bytes)))
                elif p.suffix == '.md' and (rel.startswith('docs/') or rel.startswith('models/')) and st.st_size <= 2_000_000:
                    raw = p.read_bytes()
                    row['sha256'] = hashlib.sha256(raw).hexdigest()
                    headings = [{'line': i, 'text': line.strip()[:250]}
                                for i, line in enumerate(raw.decode(errors='replace').splitlines(), 1)
                                if re.match(r'^#{1,4} ', line)]
                    docs.append({'path': rel, 'sha256': row['sha256'], 'headings': headings})
            except (OSError, ValueError, SyntaxError, RecursionError) as exc:
                # Only error type: parser diagnostics could otherwise echo source values.
                errors.append({'path': rel, 'error': type(exc).__name__})
        if truncated:
            break
    groups = defaultdict(lambda: {'files': 0, 'bytes': 0})
    for row in files:
        if row['kind'] == 'file':
            groups[row['top_level']]['files'] += 1
            groups[row['top_level']]['bytes'] += row['bytes']
    return {'schema_version': 'polymeteo_foundation_inventory_v1', 'label': label,
            'root': str(root), 'started_at_utc': started, 'finished_at_utc': utc_now(),
            'scope': {'parse_sources': parse_sources, 'sample_data': sample_data,
                      'max_files': max_files, 'max_json_bytes': max_json_bytes,
                      'sample_bytes': sample_bytes, 'exclude_prefixes': list(exclude_prefixes),
                      'symlinks': 'recorded but not followed', 'secret_values': 'not exported',
                      'model_checkpoints': 'metadata only; never deserialized'},
            'truncated': truncated, 'skipped': dict(skipped), 'errors': errors,
            'summary': {'files': len(files), 'regular_files': sum(x['kind'] == 'file' for x in files),
                        'bytes': sum(x.get('bytes', 0) for x in files), 'source_modules': len(sources),
                        'sampled_datasets': len(schemas), 'document_indexes': len(docs),
                        'groups': dict(sorted(groups.items()))},
            'files': files, 'source_modules': sources, 'dataset_schemas': schemas, 'documents': docs}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--label', required=True)
    p.add_argument('--output', type=Path)
    p.add_argument('--metadata-only', action='store_true')
    p.add_argument('--no-data-samples', action='store_true')
    p.add_argument('--max-files', type=int, default=100000)
    p.add_argument('--exclude-prefix', action='append', default=[])
    args = p.parse_args()
    result = scan(args.root, args.label, parse_sources=not args.metadata_only,
                  sample_data=not (args.metadata_only or args.no_data_samples),
                  max_files=args.max_files, exclude_prefixes=tuple(args.exclude_prefix))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(encoded(result) + b'\n')
        print(json.dumps({'summary': result['summary'], 'errors': len(result['errors']),
                          'truncated': result['truncated'], 'output': str(args.output)}, ensure_ascii=False))
    else:
        sys.stdout.buffer.write(encoded(result) + b'\n')


if __name__ == '__main__':
    main()
