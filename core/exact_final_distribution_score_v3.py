"""Diagnostic scoring of a complete final-Tmax distribution, never entry authority."""
from datetime import datetime
from math import isfinite, log
from urllib.parse import urlsplit, parse_qsl


def number(v):
    return isinstance(v,(float,int)) and not isinstance(v,bool) and isfinite(v)


def clock(v):
    try:
        value=datetime.fromisoformat(v.replace('Z','+00:00'))
        return value if value.tzinfo is not None else None
    except (ValueError,TypeError,AttributeError):
        return None


def contains(interval,v):
    return (interval['low'] is None or interval['low']<=v) and (interval['high'] is None or v<interval['high'])


def source_url(v):
    try:
        u=urlsplit(v)
        return u.scheme.lower(),u.netloc.lower(),u.path.lower().rstrip('/'),tuple(sorted((k.lower(),v.lower()) for k,v in parse_qsl(u.query)))
    except (TypeError,ValueError,AttributeError):
        return None


def score(event,contract,passport,*,decision_at_utc,outcome_received_at_utc):
    reasons=[];surface=event.get('probability_surface') or {};rows=surface.get('rows')
    identity=(event.get('icao'),event.get('local_date'),event.get('event_slug'))
    if not all(identity) or identity!=(contract.get('icao'),contract.get('local_date'),contract.get('event_slug')):
        reasons.append('EVENT_RULE_IDENTITY_MISMATCH')
    decision=clock(decision_at_utc);fetched=clock(contract.get('contract_fetched_at_utc'))
    if not decision or not fetched or fetched>decision:
        reasons.append('RULES_NOT_AVAILABLE_AT_DECISION')
    valid=isinstance(rows,list) and len(rows)>1
    if valid:
        for row in rows:
            interval=row.get('interval_c') or {}
            low,high=interval.get('low'),interval.get('high')
            if (set(interval)!={'low','high'} or not number(row.get('probability')) or not 0<=row['probability']<=1
                or (low is not None and not number(low)) or (high is not None and not number(high))
                or (low is not None and high is not None and low>=high)):
                valid=False;break
    if valid:
        rows=sorted(rows,key=lambda r:float('-inf') if r['interval_c']['low'] is None else r['interval_c']['low'])
        valid=(rows[0]['interval_c']['low'] is None and rows[-1]['interval_c']['high'] is None
               and all(a['interval_c']['high'] is not None and a['interval_c']['high']==b['interval_c']['low'] for a,b in zip(rows,rows[1:]))
               and abs(sum(r['probability'] for r in rows)-1)<1e-6)
    if not valid:
        reasons.append('FINAL_DISTRIBUTION_INVALID')
    if (passport.get('status')!='PROVEN' or passport.get('source_finalized') is not True
        or passport.get('station_aligned') is not True or passport.get('date_aligned') is not True
        or (passport.get('station'),passport.get('market_date'),passport.get('settlement_source_event_slug'))!=identity):
        reasons.append('OFFICIAL_WEATHER_IDENTITY_OR_FINALITY_UNPROVEN')
    # Initial support is explicitly NOAA WRH, with exact declared station URL.
    # No source-name substring, MATCH label, or WU fallback grants compatibility.
    if (contract.get('polymarket_resolution_family')!='NOAA_WRH'
        or passport.get('source_kind')!='noaa_wrh_timeseries'
        or not contract.get('resolution_source_url')
        or source_url(contract['resolution_source_url'])!=source_url('https://www.weather.gov/wrh/timeseries?site='+str(identity[0]))
        or source_url(contract['resolution_source_url'])!=source_url(passport.get('source_url'))
        or passport.get('settlement_source_identity_status')!='PROVEN'
        or (passport.get('source_detail') or {}).get('market_contract_freeze_trigger_observed') is not True):
        reasons.append('PRIMARY_SOURCE_OR_FREEZE_RULE_UNPROVEN')
    received=clock(outcome_received_at_utc);collected=clock(passport.get('collected_at_utc'))
    finalized=clock(passport.get('market_contract_frozen_at_utc'))
    if not (decision and received and collected and finalized and decision<finalized<=collected<=received):
        reasons.append('FINAL_OUTCOME_NOT_CAUSALLY_AFTER_DECISION')
    actual=passport.get('market_contract_frozen_official_daily_max_c')
    if not number(actual) or actual!=passport.get('official_daily_max_c'):
        reasons.append('FINAL_VALUE_MISSING_OR_REVISED')
    if reasons:
        return dict(status='UNSCORED',reasons=reasons,entry_authorized=False)
    winner=next(i for i,r in enumerate(rows) if contains(r['interval_c'],actual))
    target=(event.get('ladder_roles') or {}).get('higher_step_1_yes') or {}
    selected=[i for i,r in enumerate(rows) if r['interval_c']==target.get('bucket_interval_c')]
    if len(selected)!=1 or not target.get('token_id'):
        return dict(status='UNSCORED',reasons=['EXACT_NEXT_TARGET_MISSING'],entry_authorized=False)
    idx=selected[0];p=rows[idx]['probability'];pn=sum(r['probability'] for r in rows[idx:]);pw=rows[winner]['probability']
    return dict(status='SCORED_DERIVED_WEATHER',reasons=[],entry_authorized=False,
        exact_next_probability=p,next_or_hotter_probability=pn,
        exact_next_outcome=int(winner==idx),next_or_hotter_outcome=int(winner>=idx),
        overshot_next=int(winner>idx),official_final_c=actual,
        exact_next_brier=(p-int(winner==idx))**2,
        multiclass_brier=sum((r['probability']-int(i==winner))**2 for i,r in enumerate(rows)),
        final_log_loss=-log(pw) if pw>0 else None,zero_probability_realized=pw==0,
        scope='Derived weather outcome; underlying primary payload and token payout still require independent verification.')
