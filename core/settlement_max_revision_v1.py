"""Frozen-contract, source-specific snapshot revisions for research replay.

The caller verifies payload hashes and binds the exact event contract before
calling. This module never fetches data, authorizes trades or changes forecasts.
"""
from copy import deepcopy
from datetime import datetime
from math import isfinite
from zoneinfo import ZoneInfo

TABLES={'NOAA_WRH':'hourly_temp','WU':'daily_observations','HKO':'daily_extract_absolute_max'}

def clock(value):
    t=datetime.fromisoformat(value.replace('Z','+00:00'))
    if t.tzinfo is None:raise ValueError('naive_clock')
    return t

def revise(previous, snapshot, contract, *, decision_at):
    old=deepcopy(previous) if previous else None
    def blocked(reason):return {'status':'BLOCKED','reason':reason,'state':old,'changed':False}
    try:
        now=clock(decision_at)
        if clock(contract['received_at'])>now:return blocked('contract_after_decision')
        if not contract.get('rule_sha256'):return blocked('rule_identity_missing')
        family=contract['family']
        if family not in TABLES:return blocked('unsupported_family')
        identity=('event_slug','station','day','unit','timezone')
        if any(snapshot.get(k)!=contract.get(k) or not contract.get(k) for k in identity):
            return blocked('contract_identity_mismatch')
        if snapshot.get('family')!=family or snapshot.get('table')!=TABLES[family]:
            return blocked('wrong_source_or_table')
        received=clock(snapshot['received_at'])
        if received>now:return blocked('snapshot_after_decision')
        if not snapshot.get('payload_sha256') or snapshot.get('payload_verified') is not True:
            return blocked('payload_unverified')
        if old:
            if old['rule_sha256']!=contract['rule_sha256'] or any(old[k]!=contract[k] for k in identity):
                return blocked('state_contract_mismatch')
            if old.get('locked_at'):return blocked('final_already_locked')
            if received<clock(old['received_at']):return blocked('out_of_order_snapshot')
            if snapshot['payload_sha256']==old['payload_sha256']:
                return {'status':'UNCHANGED','state':old,'changed':False}
        if contract['unit'] not in ('C','F'):return blocked('unsupported_unit')
        # Full replacement evidence required: a partial page must not erase a high.
        if snapshot.get('scope_complete') is not True:return blocked('incomplete_snapshot')
        zone=ZoneInfo(contract['timezone']);values=[]
        for row in snapshot['rows']:
            value=row['temperature_native']
            if isinstance(value,bool) or not isinstance(value,(float,int)) or not isfinite(value):
                return blocked('invalid_temperature')
            if row.get('station')!=contract['station'] or row.get('day')!=contract['day']:
                return blocked('row_identity_mismatch')
            if family=='HKO':
                if snapshot.get('finalized') is not True:return blocked('hko_not_finalized')
                if clock(row['published_at'])>received:return blocked('publication_after_receipt')
            else:
                observed=clock(row['observed_at'])
                if observed>received or observed.astimezone(zone).date().isoformat()!=contract['day']:
                    return blocked('row_clock_mismatch')
            values.append(value)
        if not values:return blocked('empty_is_not_zero')
        maximum=max(values)
        if old and maximum<old['max_native']:
            if snapshot.get('supersedes_sha256')!=old['payload_sha256']:
                return blocked('lower_max_without_revision_lineage')
        # Freeze only from explicit, evidenced market cutoff; do not infer from age.
        locked=None
        if family=='HKO':
            if not snapshot.get('first_publication_verified'):return blocked('first_publication_unproven')
            locked=received.isoformat()
        elif snapshot.get('finalized'):
            cutoff=snapshot.get('cutoff') or {}
            if cutoff.get('kind') not in contract.get('allowed_cutoff_kinds',[]):
                return blocked('cutoff_kind_unapproved')
            if not cutoff.get('evidence_sha256') or clock(cutoff['received_at'])>now:
                return blocked('cutoff_unproven')
            if received>clock(cutoff['received_at']):return blocked('post_cutoff_revision')
            locked=clock(cutoff['received_at']).isoformat()
        state={k:contract[k] for k in identity}
        state.update(rule_sha256=contract['rule_sha256'],family=family,table=TABLES[family],
                     max_native=maximum,max_c=maximum if contract['unit']=='C' else (maximum-32)*5/9,
                     payload_sha256=snapshot['payload_sha256'],received_at=snapshot['received_at'],
                     locked_at=locked,previous_payload_sha256=None if old is None else old['payload_sha256'])
        return {'status':'FINAL' if locked else 'PROVISIONAL','state':state,'changed':True}
    except (KeyError,ValueError,TypeError,AttributeError):return blocked('malformed_evidence')
