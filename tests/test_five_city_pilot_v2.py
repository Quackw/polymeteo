import unittest
from unittest.mock import patch
from core.five_city_pilot_v2 import forecast_fields,hko_observation

class BoundaryTests(unittest.TestCase):
    def data(self):
        row=dict(station='WSSS',local_date='2026-09-08',model='gfs',curve=[dict(valid_at_utc='2026-09-08T15:00:00Z',temperature_c=28,received_at_utc='2026-09-08T10:00:00Z')])
        nxt=dict(station='WSSS',local_date='2026-09-09',model='gfs',curve=[dict(valid_at_utc='2026-09-08T16:00:00Z',temperature_c=30,received_at_utc='2026-09-08T10:00:00Z')])
        return row,dict(rows=[row,nxt]),dict(tz='Asia/Singapore')
    def test_last_hour_uses_bracket_and_current(self):
        r,p,s=self.data()
        with patch('core.five_city_pilot_v2.original_fields',return_value={}):
            x=forecast_fields(r,p,'direct',s,'2026-09-08','2026-09-08T15:30:00Z','2026-09-08T15:00:00Z')
        self.assertEqual(x['temperature_at_cutoff_c'],29);self.assertEqual(x['remaining_sampled_max_c'],30)
    def test_cooling_cannot_drop_cutoff_temperature(self):
        r,p,s=self.data();p['rows'][1]['curve'][0]['temperature_c']=26
        with patch('core.five_city_pilot_v2.original_fields',return_value={}):
            x=forecast_fields(r,p,'direct',s,'2026-09-08','2026-09-08T15:30:00Z','2026-09-08T15:00:00Z')
        self.assertEqual(x['remaining_sampled_max_c'],27)
    def test_missing_next_day_no_extrapolation(self):
        r,p,s=self.data();p['rows']=[]
        with patch('core.five_city_pilot_v2.original_fields',return_value={}):
            with self.assertRaisesRegex(ValueError,'boundary_next_day'):forecast_fields(r,p,'direct',s,'2026-09-08','2026-09-08T15:30:00Z','2026-09-08T15:00:00Z')
    def test_normal_hour_unchanged(self):
        r,p,s=self.data()
        with patch('core.five_city_pilot_v2.original_fields',return_value={'status':'original'}):
            self.assertEqual(forecast_fields(r,p,'direct',s,'2026-09-08','2026-09-08T14:59:00Z',None),{'status':'original'})
    def row(self,obs='2026-09-08T16:10:00Z'):
        return dict(local_date='2026-09-09',current=dict(station='HKO',source='hko_regional_1min_mean',observed_at_utc=obs,received_at_utc='2026-09-08T16:11:00Z',temperature_c=28))
    def test_hko_yesterday_excluded_own_coverage(self):
        x=hko_observation(self.row(),{'date':'2026-09-08','hko_running_daily_max_c':33},{},'2026-09-08T16:12:00Z')
        self.assertEqual(x['sampled_high_water_c'],28);self.assertIsNone(x['provider_daily_max_c']);self.assertTrue(x['day_sampling_span_adequate']);self.assertFalse(x['official_daily_max_proven'])
    def test_hko_partial_day_not_promoted(self):
        r=self.row('2026-09-08T17:00:00Z');r['current']['received_at_utc']='2026-09-08T17:01:00Z'
        x=hko_observation(r,{}, {},'2026-09-08T17:02:00Z');self.assertFalse(x['day_sampling_span_adequate'])
    def test_hko_yesterday_observation_waits(self):
        with self.assertRaisesRegex(ValueError,'waiting_current_day'):hko_observation(self.row('2026-09-08T15:50:00Z'),{}, {},'2026-09-08T16:12:00Z')
