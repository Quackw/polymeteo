#!/usr/bin/env python3
"""Bounded prospective paper comparison. Only public GET requests; no accounts."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import fcntl
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.free_market_model_v2 import fingerprint, utc
from core.free_paper_strategies_v1 import closeout, fill_leg, phase, policy_check, require, select

CODE = ['core/active_station_scope_v1.py', 'core/free_market_model_v2.py',
        'core/free_paper_strategies_v1.py', 'work/run_free_paper_strategies_v1.py']


def now():
    return datetime.now(timezone.utc)


def encoded(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def bounded(path, limit):
    require(path.stat().st_size <= limit, 'input_size_limit')
    with path.open('rb') as stream: raw = stream.read(limit+1)
    require(len(raw) <= limit, 'input_size_limit')
    return raw, json.loads(raw)


class PublicReads:
    def __init__(self, policy):
        self.policy = policy; self.started = time.monotonic(); self.lock = threading.Lock()
        self.requests = self.bytes = 0

    def fetch(self, kind, identifier):
        if kind == 'event':
            require(bool(re.fullmatch('[a-z0-9-]{1,250}', identifier)), 'event_identifier')
            url = 'https://gamma-api.polymarket.com/events/slug/'+identifier
        elif kind == 'info':
            require(bool(re.fullmatch('0x[0-9a-fA-F]{64}', identifier)), 'condition_identifier')
            url = 'https://clob.polymarket.com/clob-markets/'+identifier
        elif kind == 'book':
            require(bool(re.fullmatch('[0-9]{1,100}', identifier)), 'token_identifier')
            url = 'https://clob.polymarket.com/book?token_id='+identifier
        else:
            raise ValueError('public_get_kind')
        with self.lock:
            require(self.requests < self.policy['max_http_requests'], 'http_request_budget')
            require(time.monotonic()-self.started < self.policy['max_wall_seconds'], 'http_wall_budget')
            require(self.bytes < self.policy['max_http_total_bytes'], 'http_byte_budget')
            self.requests += 1
        started = now()
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'POLYMETEO-public-paper-research/1.0'}, method='GET')
            with urllib.request.urlopen(request, timeout=self.policy['http_timeout_seconds']) as response:
                require(response.geturl() == url, 'unexpected_public_endpoint_redirect')
                raw = response.read(self.policy['max_http_response_bytes']+1)
            require(len(raw) <= self.policy['max_http_response_bytes'], 'http_response_size_limit')
            with self.lock:
                self.bytes += len(raw)
                require(self.bytes <= self.policy['max_http_total_bytes'], 'http_byte_budget')
            body = json.loads(raw)
            return dict(status='OK', body=body, raw=raw,
                receipt=dict(url=url, request_started_at_utc=started.isoformat(), received_at_utc=now().isoformat(), sha256=digest(raw)))
        except (OSError, ValueError, TypeError) as exc:
            return dict(status='ERROR', error=type(exc).__name__+': '+str(exc),
                receipt=dict(url=url, request_started_at_utc=started.isoformat(), received_at_utc=now().isoformat()))

    def batch(self, queries):
        unique = list(dict.fromkeys(queries))
        def one(q):
            try: return self.fetch(*q)
            except (ValueError, TypeError) as exc: return dict(status='ERROR', error=str(exc))
        with ThreadPoolExecutor(max_workers=4) as pool:
            return dict(zip(unique, pool.map(one, unique)))


def initialize(db, identity, policy):
    db.execute('PRAGMA busy_timeout=5000')
    page = db.execute('PRAGMA page_size').fetchone()[0]
    db.execute(f"PRAGMA max_page_count={int(policy['max_database_mib']*1024*1024/page)}")
    db.executescript('''
      CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
      CREATE TABLE IF NOT EXISTS inputs (sha TEXT PRIMARY KEY, receipt TEXT, body BLOB);
      CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY, event TEXT, day TEXT, cohort TEXT,
          phase TEXT, status TEXT, body BLOB);
      CREATE INDEX IF NOT EXISTS case_status ON cases(status);
    ''')
    db.execute("INSERT OR IGNORE INTO meta VALUES ('identity',?)", (identity,))
    db.execute("INSERT OR IGNORE INTO meta VALUES ('epoch',?)", (now().isoformat(),))
    require(db.execute("SELECT value FROM meta WHERE key='identity'").fetchone()[0] == identity, 'identity_changed_use_new_journal')


def save_input(db, raw, receipt):
    sha = digest(raw)
    db.execute('INSERT OR IGNORE INTO inputs VALUES (?,?,?)', (sha, json.dumps(receipt, sort_keys=True), gzip.compress(raw, mtime=0)))
    return sha


def save_case(db, case):
    db.execute('INSERT OR REPLACE INTO cases VALUES (?,?,?,?,?,?,?)', (case['id'], case['event_slug'], case['local_date'],
        case['cohort'], case['phase'], case['status'], gzip.compress(encoded(case), mtime=0)))


def read_cases(db):
    return [json.loads(gzip.decompress(row[0])) for row in db.execute('SELECT body FROM cases')]


def portfolio(cases, p):
    result = {}
    for model in p['models']:
        for strategy in p['strategies']:
            key = model+'/'+strategy; selected = [r for r in cases if r['cohort'] == key]
            open_rows = [r for r in selected if r['status'] in {'OPEN_PAPER', 'PARTIAL_BASKET'}]
            closed = [r for r in selected if r['status'] == 'CLOSED_PAPER']
            reserved = sum(sum(f['cost_usd']+f['fee_upper_usd'] for f in r.get('fills', [])) for r in open_rows)
            pnl = sum(r['closeout']['lower_fee_scenario_pnl_usd'] for r in closed)
            result[key] = dict(status_counts=dict(Counter(r['status'] for r in selected)), open_positions=len(open_rows),
                partial_baskets=sum(r['status']=='PARTIAL_BASKET' for r in open_rows), closed_positions=len(closed),
                closed_station_days=len({(r['station'],r['local_date']) for r in closed}),
                closed_dates=len({r['local_date'] for r in closed}), reserved_usd=reserved,
                lower_fee_scenario_closed_pnl_usd=pnl,
                cash_fee_closed_pnl_usd=sum(r['closeout']['cash_fee_pnl_usd'] for r in closed),
                share_fee_closed_pnl_usd=sum(r['closeout']['share_fee_pnl_usd'] for r in closed),
                paper_cash_available_usd=p['paper_initial_cash_usd_per_cohort']+pnl-reserved,
                actual_profit=False, economic_eligible=False)
    return result


def run(root, output):
    output.mkdir(parents=True, exist_ok=True)
    with (output/'run.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        policy_raw, p = bounded(root/'config/free_paper_strategies_v1.json', 100000); policy_check(p)
        code = {name:digest((ROOT/name).read_bytes()) for name in CODE}
        identity = fingerprint(dict(code=code, policy_sha256=digest(policy_raw)))
        transport = PublicReads(p)
        with sqlite3.connect(output/'evidence.sqlite') as db:
            initialize(db, identity, p); old = read_cases(db)
            # Pending positions can close even if today's forecast is unavailable.
            pending = [r for r in old if r['status'] in {'OPEN_PAPER','PARTIAL_BASKET'}
                and r['local_date'] < now().astimezone(ZoneInfo(r['timezone'])).date().isoformat()]
            pending.sort(key=lambda r:(r.get('last_closeout_check_utc',''),r['decision_at_utc']))
            slugs = list(dict.fromkeys(r['event_slug'] for r in pending))[:p['max_closeout_events_per_run']]
            fetched = transport.batch([('event', s) for s in slugs])
            for row in pending:
                response = fetched.get(('event', row['event_slug']))
                if response is None: continue
                row['last_closeout_check_utc'] = now().isoformat()
                if response['status'] == 'OK':
                    try:
                        closed = closeout(row, response['body'], response['receipt']['received_at_utc'])
                        closed['source_sha256'] = save_input(db, response['raw'], response['receipt'])
                        row.update(status='CLOSED_PAPER', closeout=closed)
                    except (ValueError, KeyError, TypeError) as exc: row['closeout_pending_reason'] = str(exc)
                else: row['closeout_pending_reason'] = response['error']
                save_case(db, row)
            db.commit(); old = read_cases(db); balances = portfolio(old, p)
            report = dict(schema_version='free_paper_strategies_v1', generated_at_utc=now().isoformat(), identity=identity,
                code_identity=code, policy_sha256=digest(policy_raw),
                epoch_utc=db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()[0],
                shadow_only=True, decision_influence=False, actual_orders_sent=False, economic_eligible=False,
                portfolios_non_additive=True, new_cases=0, attempted_legs=0, simulated_filled_legs=0)
            try:
                packet_raw, packet = bounded(root/'outputs/free_market_model_v2_pair_v1/latest.json', p['max_input_bytes'])
                require(packet.get('model_identity') == p['source_model_identity'], 'source_model_identity_changed')
                require(packet.get('evaluation_mode') == 'prospective_shadow' and packet.get('shadow_only') is True
                    and packet.get('live_trading_allowed') is False and packet.get('decision_influence') is False, 'source_not_prospective_research')
                require(0 <= (now()-utc(packet['generated_at_utc'])).total_seconds() <= p['max_model_age_seconds'], 'source_model_stale_or_future')
                ids = {r['id'] for r in old}
                def case_id(e, model, strategy, period): return fingerprint([identity,e['event_slug'],e['station'],e['local_date'],model,strategy,period])
                eligible_events = []
                for event in packet['events']:
                    if event['status'] != 'forecast_probability_available': continue
                    period = phase(event, now(), p)
                    if any(case_id(event,m,s,period) not in ids for m in p['models'] for s in p['strategies']): eligible_events.append(event)
                eligible_events.sort(key=lambda e:(e['local_date'],e['station'],e['event_slug']))
                events = eligible_events[:p['max_new_events_per_run']]
                report['deferred_events'] = len(eligible_events)-len(events)
                metadata = transport.batch([('event', e['event_slug']) for e in events])
                decision = now()
                require(0 <= (decision-utc(packet['generated_at_utc'])).total_seconds() <= p['max_model_age_seconds'], 'model_aged_during_metadata_fetch')
                proposed = []
                if events:
                    model_sha = save_input(db, packet_raw, dict(kind='free_model_packet', read_before_utc=decision.isoformat(), source_generated_at_utc=packet['generated_at_utc']))
                    save_input(db, policy_raw, dict(kind='frozen_policy'))
                for event in events:
                    response = metadata['event', event['event_slug']]
                    gamma_sha = save_input(db, response['raw'], response['receipt']) if response['status'] == 'OK' else None
                    for model in p['models']:
                        for strategy in p['strategies']:
                            period = phase(event, decision, p); key = case_id(event,model,strategy,period)
                            if key in ids: continue
                            base = dict(id=key, event_slug=event['event_slug'], station=event['station'], local_date=event['local_date'], timezone=event['timezone'],
                                cohort=model+'/'+strategy, model=model, strategy=strategy, phase=period, decision_at_utc=decision.isoformat(),
                                model_packet_sha256=model_sha, gamma_event_sha256=gamma_sha,
                                gamma_receipt=response.get('receipt'), actual_orders_sent=False, economic_eligible=False)
                            try:
                                require(response['status'] == 'OK', 'event_metadata_fetch_failed')
                                require(not any(r['event_slug']==event['event_slug'] and r['cohort']==base['cohort'] and
                                    r['status'] in {'OPEN_PAPER','PARTIAL_BASKET'} for r in old), 'position_already_open_for_event')
                                choice = select(event,response['body'],model,strategy,decision,p)
                                if choice['status'] == 'INTENT_FROZEN':
                                    balance = balances[base['cohort']]
                                    require(choice['reservation_usd'] <= balance['paper_cash_available_usd'], 'paper_cash_exhausted')
                                    require(balance['reserved_usd']+choice['reservation_usd'] <= p['paper_max_reserved_usd_per_cohort'], 'paper_exposure_cap')
                                    balance['paper_cash_available_usd'] -= choice['reservation_usd']; balance['reserved_usd'] += choice['reservation_usd']
                                base.update(choice)
                            except (ValueError,KeyError,TypeError) as exc: base.update(status='NO_ENTRY',reasons=[str(exc)],legs=[])
                            proposed.append(base); save_case(db,base)
                db.commit()  # Intents are durable before any post-decision request.
                active = [r for r in proposed if r['status']=='INTENT_FROZEN']
                if active:
                    remaining = p['minimum_decision_latency_seconds']-(now()-decision).total_seconds()
                    if remaining > 0: time.sleep(remaining)
                queries = [(kind,leg['condition_id'] if kind=='info' else leg['token_id'])
                           for row in active for leg in row['legs'] for kind in ['info','book']]
                books = transport.batch(queries)
                for response in books.values():
                    if response['status'] == 'OK': save_input(db,response['raw'],response['receipt'])
                for row in active:
                    fills = []
                    for leg in row['legs']:
                        info, book = books['info',leg['condition_id']], books['book',leg['token_id']]
                        if info['status']=='OK' and book['status']=='OK':
                            fill = fill_leg(row,leg,info['body'],book['body'],[info['receipt'],book['receipt']],p)
                        else:
                            fill = dict(token_id=leg['token_id'],condition_id=leg['condition_id'],status='UNFILLED',shares=0.,cost_usd=0.,fee_upper_usd=0.,
                                fee_share_deduction=0.,actual_fill=False,reason='post_decision_public_read_failed',
                                public_read_results=[{k:v for k,v in r.items() if k not in {'body','raw'}} for r in [info,book]],
                                source_errors=[r.get('error') for r in [info,book] if r['status']!='OK'])
                        fills.append(fill)
                    count = sum(f['shares']>0 for f in fills)
                    row.update(fills=fills,attempt_completed_at_utc=now().isoformat(),
                        status='UNFILLED' if not count else 'OPEN_PAPER' if count==len(fills) else 'PARTIAL_BASKET')
                    save_case(db,row); report['attempted_legs'] += len(fills); report['simulated_filled_legs'] += count
                report['new_cases'] = len(proposed)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                report['entry_error'] = type(exc).__name__+': '+str(exc)
            # A crash after the durable intent can never be replayed as a new
            # decision or filled using an unrelated later snapshot.
            for row in read_cases(db):
                if row['status'] == 'INTENT_FROZEN' and (now()-utc(row['decision_at_utc'])).total_seconds() > p['maximum_attempt_delay_seconds']:
                    row.update(status='UNFILLED',reason='attempt_interrupted_or_expired',fills=[]);save_case(db,row)
            db.commit(); report['portfolios'] = portfolio(read_cases(db),p)
            report['status'] = 'ENTRY_UNAVAILABLE' if report.get('entry_error') else 'OK'
            report.update(completed_at_utc=now().isoformat(),http_requests=transport.requests,http_bytes=transport.bytes,
                wall_seconds=round(time.monotonic()-transport.started,3),database_bytes=(output/'evidence.sqlite').stat().st_size,
                limitations=['public_depth_scenario_not_actual_fill','fee_settlement_convention_unproven_dual_scenarios',
                    'probability_models_not_promoted','no_intraday_floor_conditioning','closed_paper_pnl_is_not_real_profit'])
            temporary = output/'latest.json.incoming';temporary.write_bytes(encoded(report));temporary.replace(output/'latest.json')
            return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser();parser.add_argument('--root',type=Path,default=ROOT);parser.add_argument('--output',type=Path)
    args = parser.parse_args();out=args.output or args.root/'outputs/free_paper_strategies_v1'
    report=run(args.root,out);print(json.dumps(report,indent=2))
    if report.get('entry_error'): raise SystemExit(1)
