import json
from datetime import datetime,timedelta,timezone
import pytest
from work.build_historical_heating_peak_v1 import parse_day,features_and_labels
from work.build_historical_market_turns_v1 import lag_bounds,reversal_book,consume

ST={'KAAA':{'tz':'UTC','city':'Example'}}
def payload(temps=None,unit='m',station='KAAA',missing=()):
 return json.dumps({'metadata':{'units':unit,'status_code':200,'location_id':station+':9:US'},'observations':[
  {'obs_id':station,'valid_time_gmt':datetime(2026,7,1,h,tzinfo=timezone.utc).timestamp(),'temp':temps[h] if temps else 20.} for h in range(24) if h not in missing]}).encode()

def test_fahrenheit_conversion():
 d=parse_day(payload([68]*24,'e'),'KAAA_2026-07-01.json',ST)
 assert d['points'][0][1]==20 and d['native_unit']=='F'

def test_wrong_physical_station_rejected():
 with pytest.raises(ValueError,match='payload_station_mismatch'):parse_day(payload(station='KBBB'),'KAAA_2026-07-01.json',ST)

def test_day_gap_does_not_become_complete():
 assert not parse_day(payload(missing=(12,13)),'KAAA_2026-07-01.json',ST)['full_sampled_day']

def test_reheating_after_cooling_is_retained():
 temps=[20]*24;temps[10]=25;temps[11]=23;temps[12]=23;temps[16]=27
 d=parse_day(payload(temps),'KAAA_2026-07-01.json',ST);summary,rows=features_and_labels(d);r=next(x for x in rows if x['local_hour']==12)
 assert r['cooling_from_high_c']==2 and r['remaining_gain_c']==2 and r['new_record_later']
 assert summary['first_peak_hour']==16 and not r['operational_receipt_attested']

def test_plateau_and_night_peaks_not_filtered():
 temps=[20]*24;temps[0]=25;temps[23]=25
 summary,_=features_and_labels(parse_day(payload(temps),'KAAA_2026-07-01.json',ST))
 assert summary['first_peak_hour']==0 and summary['last_peak_hour']==23

def test_sampling_overlap_not_false_lead():
 x=lag_bounds('2026-07-01T12:00:00Z','2026-07-01T15:00:00Z','2026-07-01T13:00:00Z','2026-07-01T16:00:00Z')
 assert x['ordering']=='ORDER_UNRESOLVED_SAMPLING_OVERLAP'

def test_strictly_ordered_lead():
 x=lag_bounds('2026-07-01T12:00:00Z','2026-07-01T12:05:00Z','2026-07-01T12:10:00Z','2026-07-01T12:15:00Z')
 assert x['ordering']=='MODEL_FIRST' and x['lower_minutes']==5

def quote(side,bid=.4,ask=.5,size=10):
 return {'capture_generation_id':'g','captured_at_utc':'2026-07-01T12:00:00Z','book_timestamp':str(int(datetime(2026,7,1,12,tzinfo=timezone.utc).timestamp()*1000)),
  'fetch_status':'ok','book_hash':'h','condition_id':'c','token_id':side,'side':side,'best_bid':bid,'best_ask':ask,
  'bids_top':[{'price':bid,'size':size}],'asks_top':[{'price':ask,'size':size}],'order_min_size':5}

def test_reversal_needs_both_legs():
 a,b=quote('YES'),quote('NO',size=4)
 r=reversal_book(a,b,'2026-07-01T12:01:00Z','g');assert r['status']=='INSUFFICIENT_DEPTH' and r['quantity']==5

def test_reversal_gross_is_not_profit():
 r=reversal_book(quote('YES'),quote('NO'),'2026-07-01T12:01:00Z','g')
 assert r['gross_cash_change']==-.5 and r['net_profit'] is None and not r['old_position_existence_verified']

def test_future_book_rejected():
 assert reversal_book(quote('YES'),quote('NO'),'2026-07-01T11:59:00Z','g')['status']=='STALE_OR_INCOMPLETE_BOOK'

def test_depth_consumes_worse_levels():
 value,full=consume([{'price':.4,'size':2},{'price':.3,'size':3}],5,False)
 assert full and abs(value-1.7)<1e-10
