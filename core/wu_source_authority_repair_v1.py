"""Versioned research replacement; never mutates a frozen passport or grants entry."""
from copy import deepcopy
from datetime import datetime
from math import isfinite
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from core.atomic_probability_passport import _interval_probability


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def clock(value):
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(dt.tzinfo is not None, 'naive_clock')
    return dt


def number(value):
    require(isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value), 'invalid_number')
    return value


def repair(event, rule, at):
    """Remove operational conditioning; provisional WU is not promoted to final truth.

    Caller must verify archive/body hashes. A causal matching primary rule is
    required even for diagnostic recomputation. Mean/sigma remain legacy and
    explicitly unvalidated. All original evidence is kept separately.
    """
    out = dict(schema_version='wu_source_authority_repair_v1', station=event.get('icao'),
               local_date=event.get('local_date'), event_slug=event.get('event_slug'),
               decision_at_utc=at, decision_influence=False, entry_authorized=False,
               status='BLOCKED', reasons=[], probability_surface=None,
               legacy_surface=deepcopy(event.get('probability_surface')),
               legacy_weather=deepcopy(event.get('weather')),
               legacy_model=deepcopy(event.get('model')),
               operational_high_c=None, primary_observed_high_c=None,
               primary_proof_status='UNVERIFIED', calibration_status='LEGACY_NOT_REVALIDATED',
               promotion_allowed=False)
    try:
        decision = clock(at)
        require(rule is not None, 'primary_rule_missing')
        require((rule['station'],rule['local_date'],rule['event_slug']) ==
                (event['icao'],event['local_date'],event['event_slug']), 'primary_rule_identity')
        require(clock(rule['received_at_utc']) <= decision, 'primary_rule_after_decision')
        require(rule['family']=='wu_history_primary', 'primary_family_unsupported')
        u = urlparse(rule['source_url'])
        require(u.scheme=='https' and u.hostname in {'wunderground.com','www.wunderground.com'}
                and '/history/daily/' in u.path and u.path.rstrip('/').split('/')[-1].upper()==event['icao'], 'primary_url_identity')
        require(rule['native_unit'] in ('C','F'), 'primary_native_unit')
        weather=event['weather'];out['operational_high_c']=weather.get('running_daily_max_c')
        proof=weather.get('wu_intraday_settlement_station_observation') or {}
        # This optional evidence does not authorize a floor, even when valid.
        try:
            require(proof['schema_version']=='wu_intraday_settlement_station_capture_v1', 'primary_proof_schema')
            require(proof['station']==event['icao'] and proof['local_date']==event['local_date'], 'primary_proof_identity')
            require(proof['native_unit']==rule['native_unit'], 'primary_proof_unit')
            require(proof['capture_generation_id']==event['capture_generation_id'], 'primary_proof_generation')
            require(clock(proof['fetched_at_utc'])<=decision, 'primary_proof_after_decision')
            zone=ZoneInfo(proof['timezone']);values=[]
            for obs in proof['normalized_observations']:
                require(obs['station']==event['icao'] and obs['observation_id']==event['icao']
                        and obs['local_date']==event['local_date'] and obs['native_unit']==rule['native_unit'], 'observation_identity')
                t=clock(obs['observed_at_utc'])
                require(t<=clock(proof['fetched_at_utc']) and t.astimezone(zone).date().isoformat()==event['local_date'], 'observation_clock')
                v=number(obs['temp_native']);values.append(v if rule['native_unit']=='C' else (v-32)*5/9)
            require(values, 'primary_observations_empty')
            out.update(primary_observed_high_c=max(values),primary_proof_status='CAUSAL_PROVISIONAL_ONLY')
        except (ValueError,TypeError,KeyError) as exc:
            out['primary_proof_reason']=str(exc)
        mean=number(event['model']['mean_true_tmax_c']);sigma=number(event['model']['std_true_tmax_c'])
        require(sigma>0, 'invalid_sigma')
        old=event['probability_surface'];require(old['status']=='available', 'legacy_surface_unavailable')
        rows=deepcopy(old['rows']);require(rows, 'empty_ladder')
        ordered=sorted(rows,key=lambda r:float('-inf') if r['interval_c']['low'] is None else number(r['interval_c']['low']))
        require(ordered[0]['interval_c']['low'] is None and ordered[-1]['interval_c']['high'] is None, 'incomplete_ladder')
        previous=None
        for i,r in enumerate(ordered):
            low,high=r['interval_c']['low'],r['interval_c']['high']
            if low is not None:number(low)
            if high is not None:number(high)
            require(low is None or high is None or low<high,'invalid_interval')
            if i:require(previous is not None and low is not None and abs(previous-low)<=1e-3,'ladder_gap_or_overlap')
            previous=high
            r['probability']=_interval_probability(low,high,mean,sigma)
        mass=sum(r['probability'] for r in ordered);require(abs(mass-1)<=.001,'probability_mass')
        floor=old.get('conditioning_floor_c')
        out.update(status='RESEARCH_ONLY', reasons=['OPERATIONAL_FLOOR_NOT_AUTHORIZED_FOR_WU_TARGET'] if floor is not None else [],
                   removed_floor_c=floor,
                   source_disagreement_c=(out['operational_high_c']-out['primary_observed_high_c'])
                    if out['operational_high_c'] is not None and out['primary_observed_high_c'] is not None else None,
                   probability_surface=dict(status='research_only',conditioning='none_pending_validated_source_gap',
                    conditioning_floor_c=None,total_probability_mass=mass,rows=ordered))
    except (ValueError,TypeError,KeyError) as exc:
        out['reasons'].append(str(exc))
    return out
