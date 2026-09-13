from datetime import datetime,timezone
from work.record_ten_city_weather_validation_v1 import inspect
NOW=datetime(2026,9,9,20,tzinfo=timezone.utc)
def event():return {'icao':'WSSS','local_date':'2026-09-10','captured_at_utc':NOW.isoformat(),'weather':{'heating_inputs':{'fields':{'temperature_c':{'station':'WSSS','status':'FRESH','observed_at_utc':'2026-09-09T19:50:00Z','received_at_utc':'2026-09-09T19:51:00Z'}}}}}
def test_age_and_delivery():
 r=inspect(event(),NOW)['fields']['temperature_c'];assert r['age_seconds']==600 and r['delivery_seconds']==60 and r['receipt_to_passport_seconds']==540
def test_future_receipt_rejected():
 e=event();e['weather']['heating_inputs']['fields']['temperature_c']['received_at_utc']='2026-09-09T20:01:00Z';assert inspect(e,NOW)['fields']['temperature_c']['status']=='UNUSABLE'
def test_wrong_station_rejected():
 e=event();e['weather']['heating_inputs']['fields']['temperature_c']['station']='VHHH';assert inspect(e,NOW)['fields']['temperature_c']['status']=='UNUSABLE'
def test_yesterday_max_rejected():
 e=event();e['weather']['aviation_context']={'station_day_high_water_evidence':{'status':'PROVEN','station':'WSSS','local_date':'2026-09-09'}};assert 'HIGH_WATER_IDENTITY_MISMATCH' in inspect(e,NOW)['issues']
