"""Receipt-bound public AWC METAR observations for an intraday experiment.

METAR samples are predictors, not an exact WRH/WU settlement oracle. In
particular rolling six/24-hour maxima are not local-calendar-day maxima.
"""
from collections import Counter,defaultdict
from datetime import datetime,timedelta,timezone
import hashlib
import json
import math
import re
from urllib.parse import parse_qs,urlencode,urlparse
from zoneinfo import ZoneInfo

from core.active_station_scope_v1 import PAUSED_STATIONS
from core.free_market_model_v2 import fingerprint,number,utc

ENDPOINT='https://aviationweather.gov/api/data/metar'


def require(ok,reason):
    if not ok:raise ValueError(reason)


def query_url(ids,hours):
    require(isinstance(ids,list) and ids and len(ids)<=60 and len(set(ids))==len(ids),'metar_query_station_count')
    require(all(re.fullmatch('[A-Z0-9]{4}',s) and s not in PAUSED_STATIONS for s in ids),'metar_query_station_id')
    require(0<number(hours)<=26 and (hours<=2 or len(ids)<=2),'metar_query_window_limit')
    return ENDPOINT+'?'+urlencode(dict(ids=','.join(sorted(ids)),format='json',hours=hours))


def distance_km(lat1,lon1,lat2,lon2):
    a,b,c,d=map(math.radians,[lat1,lon1,lat2,lon2]);x=math.sin((c-a)/2)**2+math.cos(a)*math.cos(c)*math.sin((d-b)/2)**2
    return 6371*2*math.asin(math.sqrt(min(1.,max(0.,x))))


def temperature(raw,decoded):
    main=raw.split(' RMK ',1)[0]
    matches=re.findall(r'(?:^|\s)(M?\d{2})/(?:M?\d{2}|//)?(?=\s|$)',main)
    require(len(matches)==1,'metar_raw_temperature_ambiguous')
    rounded=float(matches[0].replace('M','-'));value=number(decoded)
    require(abs(value-rounded)<=.500001,'metar_raw_decoded_temperature_conflict')
    remark=raw.split(' RMK ',1)[1] if ' RMK ' in raw else ''
    precise=re.findall(r'(?:^|\s)T([01])(\d{3})([01])(\d{3})(?=\s|$)',remark)
    require(len(precise)<=1,'metar_duplicate_precision_group')
    if precise:
        sign,digits,_,_=precise[0];tenth=(-1 if sign=='1' else 1)*int(digits)/10
        require(abs(tenth-rounded)<=.500001 and abs(tenth-value)<=.500001,'metar_precision_group_conflict')
        value=tenth;resolution=.1;method='raw_T_group'
    else:resolution=1.;method='decoded_bound_by_raw_whole_degree_group'
    require(-90<=value<=65,'metar_temperature_out_of_range')
    return value,resolution,method


def observation(item,station,received_at):
    require(isinstance(item,dict) and item.get('icaoId')==station['icao'],'metar_station_binding')
    raw=item.get('rawOb');require(isinstance(raw,str) and len(raw)<=4096,'metar_raw_text_missing_or_large')
    raw=raw.strip();match=re.match(r'^(?:(?:METAR|SPECI)\s+)?([A-Z0-9]{4})\s+(?:COR\s+)?(\d{2})(\d{2})(\d{2})Z(?:\s|$)',raw)
    require(match is not None and match[1]==station['icao'],'metar_raw_station_or_time_missing')
    epoch=number(item['obsTime']);require(epoch.is_integer(),'metar_observation_epoch_fractional')
    observed=datetime.fromtimestamp(epoch,timezone.utc);provider_received=utc(item['receiptTime']);received=utc(received_at)
    # The nominal observation tag may be later than the provider's receipt.
    # Availability to THIS model is bounded by our actual response receipt;
    # require both reported clocks to be in its past, without inventing order.
    require(observed<=received and provider_received<=received,'metar_observation_or_provider_receipt_future')
    require(observed.strftime('%d%H%M')==''.join(match.groups()[1:]) and observed.second==0,'metar_raw_observation_time_mismatch')
    lat,lon=number(item['lat']),number(item['lon'])
    require(-90<=lat<=90 and -180<=lon<=180,'metar_coordinates_invalid')
    distance=distance_km(lat,lon,number(station['lat']),number(station['lon']))
    require(distance<=10,'metar_station_coordinates_mismatch')
    value,resolution,method=temperature(raw,item['temp'])
    return dict(station=station['icao'],observed_at_utc=observed.isoformat(),provider_received_at_utc=provider_received.isoformat(),
        available_at_utc=received.isoformat(),temperature_c=value,report_resolution_c=resolution,temperature_method=method,
        provider_receipt_precedes_observation_tag=provider_received<observed,
        provider_minus_observation_seconds=(provider_received-observed).total_seconds(),
        model_availability_clock='actual_local_response_receipt',
        raw_observation=raw,row_sha256=fingerprint(item),correction='COR' in raw.split()[:5],
        coordinates_distance_km=distance,provider_qc_field=item.get('qcField'),provider_qc_bits_interpreted=False,
        report_time_utc=item.get('reportTime'),report_time_is_not_observation_clock=True,
        rolling_maxima_used=False,settlement_authority=False)


def decode(raw,receipt,stations,as_of,ids,hours):
    # Validate the same query semantically; comma URL-encoding and parameter
    # order have no effect, but extra parameters and redirects are not accepted.
    expected=urlparse(query_url(ids,hours));actual=urlparse(receipt['url'])
    query=parse_qs(actual.query);expected_query=parse_qs(expected.query)
    if len(query.get('ids',[]))==1:query['ids']=[','.join(sorted(query['ids'][0].split(',')))]
    require((actual.scheme,actual.netloc,actual.path)==(expected.scheme,expected.netloc,expected.path)
        and not actual.fragment and query==expected_query,'metar_endpoint_binding')
    require(len(raw)<=2000000 and hashlib.sha256(raw).hexdigest()==receipt['sha256'],'metar_response_hash_or_size')
    started,received=utc(receipt['request_started_at_utc']),utc(receipt['received_at_utc'])
    require(started<=received<=utc(as_of) and receipt['http_status']==200,'metar_response_clock_or_status')
    payload=json.loads(raw);require(isinstance(payload,list) and len(payload)<400,'metar_possible_response_truncation')
    selected=defaultdict(list);rejected=Counter()
    for row in payload:
        try:
            require(isinstance(row,dict) and row.get('icaoId') in ids,'metar_unrequested_station')
            value=observation(row,stations[row['icaoId']],received.isoformat())
            require(received-timedelta(hours=hours,minutes=5)<=utc(value['observed_at_utc']),'metar_row_outside_requested_window')
            selected[value['station'],value['observed_at_utc']].append(value)
        except (KeyError,ValueError,TypeError,OverflowError,OSError) as exc:rejected[str(exc)]+=1
    records=[];corrections=0
    for key,versions in sorted(selected.items()):
        distinct={v['temperature_c'] for v in versions}
        versions.sort(key=lambda v:(v['provider_received_at_utc'],v['row_sha256']))
        if len(distinct)>1:
            latest=versions[-1]
            if not latest['correction'] or any(v['provider_received_at_utc']==latest['provider_received_at_utc'] and v['temperature_c']!=latest['temperature_c'] for v in versions):
                rejected['metar_conflicting_same_time_temperatures']+=1;continue
            corrections+=1
        chosen=dict(versions[-1],source_response_sha256=receipt['sha256'],version_row_sha256s=sorted({v['row_sha256'] for v in versions}))
        records.append(chosen)
    return dict(schema_version='free_metar_observations_v1',receipt=receipt,query_station_ids=sorted(ids),query_hours=hours,
        source_rows=len(payload),records=records,rejected=dict(rejected),accepted_correction_groups=corrections,
        missing_stations=sorted(set(ids)-{r['station'] for r in records}),truncation_detected=False,
        paid_api_used=False,settlement_authority=False)


def station_day(product,station,day,as_of):
    cutoff=utc(as_of);zone=ZoneInfo(station['tz']);date=datetime.fromisoformat(day).date()
    require(cutoff.astimezone(zone).date()==date,'metar_summary_not_current_local_day')
    require(utc(product['receipt']['received_at_utc'])<=cutoff,'metar_summary_future_receipt')
    start=datetime.combine(date,datetime.min.time(),zone).astimezone(timezone.utc)
    rows=[r for r in product['records'] if r['station']==station['icao'] and start<=utc(r['observed_at_utc'])<=cutoff]
    require(rows,'metar_no_current_day_samples');rows.sort(key=lambda r:r['observed_at_utc'])
    latest=rows[-1];observed=utc(latest['observed_at_utc']);age=(cutoff-observed).total_seconds()/60
    first_gap=(utc(rows[0]['observed_at_utc'])-start).total_seconds()/60
    max_gap=max([(utc(b['observed_at_utc'])-utc(a['observed_at_utc'])).total_seconds()/60 for a,b in zip(rows,rows[1:])],default=0.)
    elapsed=(cutoff-start).total_seconds()/3600
    return dict(schema_version='free_metar_station_day_v1',station=station['icao'],local_date=day,timezone=station['tz'],
        feature_cutoff_utc=as_of,current_c=latest['temperature_c'],current_observed_at_utc=observed.isoformat(),
        current_available_at_utc=latest['available_at_utc'],current_age_minutes=age,current_fresh=0<=age<=90,
        sampled_high_water_c=max(r['temperature_c'] for r in rows),sample_count=len(rows),first_sample_at_utc=rows[0]['observed_at_utc'],
        first_sample_gap_minutes=first_gap,max_sample_gap_minutes=max_gap,
        day_sampling_span_adequate=product['query_hours']>=elapsed+1 and first_gap<=90 and max_gap<=90 and 0<=age<=90,
        query_hours=product['query_hours'],source_response_sha256=product['receipt']['sha256'],
        current_row_sha256=latest['row_sha256'],sample_row_sha256s=[r['row_sha256'] for r in rows],
        continuous_day_coverage_proven=False,official_daily_max_proven=False,settlement_floor_allowed=False,
        observation_family='noaa_awc_metar',rolling_maxima_used=False,paid_api_used=False)
