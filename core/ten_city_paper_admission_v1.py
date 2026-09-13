"""Isolated ten-city paper admission. No network or legacy portfolio imports.

A release receipt is deliberately required in addition to the forecast flag.
No release is manufactured from the current research probabilities.
"""
from datetime import datetime
from zoneinfo import ZoneInfo
from core.final_bucket_no_shadow_v1 import ZONES, fresh, number, fill, clock
from core.event_source_authority_v1 import exact_event_source_authority


def evaluate(event, role, scope, authority, release, at):
    s=event.get('icao'); day=event.get('local_date'); side='NO' if role.endswith('_no') else 'YES'
    reasons=[]
    def require(ok, reason):
        if not ok: reasons.append(reason)
    require(s in scope.get('active_stations',[]) and s in ZONES, 'OUTSIDE_ACTIVE_SCOPE')
    require(scope.get('live_orders_allowed') is False, 'INVALID_SCOPE')
    require(s in ZONES and day==at.astimezone(ZoneInfo(ZONES[s])).date().isoformat(), 'NOT_CURRENT_LOCAL_DAY')
    require(role in ('current_yes','higher_step_1_yes','higher_step_1_no'), 'UNSUPPORTED_LANE')
    require(fresh(event.get('captured_at_utc'),at,180), 'STALE_EVENT')
    require(not event.get('source_missing'), 'UPSTREAM_SOURCE_GATE')
    a, why=exact_event_source_authority(authority,station=s,local_date=day)
    w=event.get('weather') or {}; bound=w.get('settlement_source_authority') or {}
    require(bool(a and a['event_slug']==event.get('event_slug') and a['market_unit']==event.get('market_unit')
                 and a['contract_hash']==bound.get('contract_hash') and bound.get('status')=='PROVEN'), 'SOURCE_AUTHORITY_UNPROVEN')
    require(bool(a and fresh(a.get('contract_fetched_at_utc'),at,86400)), 'SOURCE_CONTRACT_STALE')
    t=((w.get('heating_inputs') or {}).get('fields') or {}).get('temperature_c') or {}
    require(t.get('status')=='FRESH' and t.get('station')==s and number(t.get('value'))
            and fresh(t.get('observed_at_utc'),at,1800) and fresh(t.get('received_at_utc'),at,1800)
            and clock(t.get('observed_at_utc'))<=clock(t.get('received_at_utc')), 'OBSERVATION_UNPROVEN')
    f=event.get('final_bucket_probabilities') or {}; rows=f.get('rows') or []
    require(f.get('calibration_validated') is True, 'CALIBRATION_NOT_VALIDATED')
    # This is a separate, version-bound deployment artifact, never a model-provided boolean.
    require(bool(release and release.get('status')=='VALIDATED' and release.get('artifact_sha256')
        and release.get('formula_version')==event.get('probability_formula_version')
        and release.get('formula_version') is not None and s in release.get('stations',[])
        and fresh(release.get('validated_at_utc'),at,86400*30)), 'CALIBRATION_RELEASE_MISSING_OR_MISMATCH')
    timing=f.get('timing_conditioning') or {}
    require(timing.get('status')=='VALIDATED' and timing.get('station')==s and timing.get('local_date')==day,
            'HEATING_CONDITIONING_UNVALIDATED')
    valid=bool(rows) and all(number(r.get('yes_probability')) and 0<=r['yes_probability']<=1 for r in rows)
    require(f.get('probability_target')=='FINAL_BUCKET' and valid and abs(sum(r['yes_probability'] for r in rows)-1)<.001,
            'FINAL_DISTRIBUTION_INVALID')
    b=(event.get('ladder_roles') or {}).get(role) or {}
    require(bool(b.get('token_id') and b.get('condition_id') and b.get('side')==side
        and b.get('event_slug')==event.get('event_slug') and b.get('capture_generation_id')==event.get('capture_generation_id')
        and b.get('fetch_status')=='ok'), 'BOOK_IDENTITY_MISSING')
    require(fresh(b.get('received_at_utc'),at,180), 'BOOK_STALE')
    selected=[r for r in rows if r.get('bucket_label')==b.get('bucket_label') and r.get('interval_c')==b.get('bucket_interval_c')]
    require(len(selected)==1, 'BUCKET_IDENTITY_MISMATCH')
    if side=='NO':
        high=w.get('official_history_running_daily_max_c'); low=(b.get('bucket_interval_c') or {}).get('low')
        require(number(high) and number(low) and low>high and bound.get('running_daily_max_role')==bound.get('official_settlement_role')
                and bool(bound.get('official_settlement_role')), 'UPPER_BUCKET_NOT_PROVEN_UNREACHED')
        require(timing.get('post_peak_confirmed') is True, 'PEAK_NOT_CONFIRMED')
    size=b.get('order_min_size'); p=None; entry=exit_now=None
    if number(size) and size>0:
        entry=fill(b.get('asks_top'),size,True); exit_now=fill(b.get('bids_top'),size,False)
    require(bool(entry and entry['full'] and 1<=entry['net_usd']<=5), 'ENTRY_DEPTH_OR_SIZE_INVALID')
    require(bool(exit_now and exit_now['full']), 'EXIT_DEPTH_MISSING')
    if len(selected)==1 and number(selected[0].get('yes_probability')):
        p=selected[0]['yes_probability'] if side=='YES' else 1-selected[0]['yes_probability']
    require(bool(entry and number(p) and number(size) and size>0 and p-entry['net_usd']/size>=.08), 'NET_EDGE_INSUFFICIENT')
    return dict(station=s,local_date=day,event_slug=event.get('event_slug'),role=role,side=side,
        status='BLOCKED' if reasons else 'ADMITTED',reasons=reasons,token_id=b.get('token_id'),condition_id=b.get('condition_id'),
        shares=size,probability=p,entry=entry,exit_now=exit_now,fee_status='SCENARIO_NOT_VERIFIED_MARKET_FEE',
        orders_sent=False)
