from core.operational_max_migration_v1 import migrate


def apply(rows, previous, legacy, *, timezones, convert, classify):
    updated=dict(previous or {});current={}
    for row in rows:
        facts=row.get('weather_facts') or {};c=facts.get('market_source_contract_v10') or {}
        candidates=facts.pop('_verified_operational_candidates',[])
        legacy_origin=facts.pop('_legacy_operational_max_origin',None)
        if c.get('market_reference_source')!='accumulated_noaa_metar' or c.get('market_final_daily_max_c') is not None:continue
        station=str(row.get('icao') or '').upper();day=str(row.get('local_date') or '');key=station+'|'+day
        if key not in current:
            current[key]=migrate(updated.get(key),candidates,legacy_max=legacy.get(key),station=station,day=day,timezone_name=timezones.get(station),cutoff=facts.get('weather_snapshot_utc'),legacy_origin=legacy_origin)
            updated[key]=current[key]
        v=current[key];maximum=v['maximum_c']
        c['verified_operational_maximum']={k:x for k,x in v.items() if k not in ('evidence','bindings')}
        c['operational_running_daily_max_c']=maximum;c['market_running_daily_max_c']=maximum
        c['market_reference_max_c']=maximum if v['decision_data_valid'] else None
        c['market_reference_max_market_unit']=convert(maximum,str(c.get('market_temperature_unit') or 'C')) if v['decision_data_valid'] else None
        if not v['decision_data_valid']:c['date_aligned']=False;c['source_status']='unverified_operational_maximum'
        else:
            # Bound evidence owns its local date independently of stale legacy state.
            c['date_aligned']=True
            if c.get('source_status') in ('date_mismatch','source_missing','unverified_operational_maximum'):
                c['source_status']='metar_running_max_available'
        interval=row.get('bucket_interval_market_unit') or {}
        c['physical_bucket_state']=classify(c['market_reference_max_market_unit'],low=interval.get('low'),high=interval.get('high'),date_aligned=c.get('date_aligned') is True,source_status=c.get('source_status') or '')
    return updated
