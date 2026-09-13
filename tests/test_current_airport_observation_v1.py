import copy
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo
from core.current_airport_observation_v1 import airport_observation, newest
from core.heating_weather_inputs_v1 import normalize
from core.final_bucket_no_shadow_v1 import ZONES


class BoundObservationTests(unittest.TestCase):
    def fixture(self, station='EFHK', value=16):
        day = datetime.fromisoformat('2026-09-12T12:50:00+00:00').astimezone(ZoneInfo(ZONES[station])).date().isoformat()
        row = dict(station=station, source='aviationweather_metar', temperature_c=value,
                   observation_utc='2026-09-12T12:50:00+00:00', received_at_utc='2026-09-12T12:51:30+00:00',
                   raw_observation=f'METAR {station} 121250Z 22009KT 9999 BKN035 {value:02}/12 Q1015')
        return dict(station=station, local_date=day, airport_context=row)

    def bind(self, envelope, station='EFHK', day='2026-09-12', cutoff='2026-09-12T12:56:00+00:00'):
        return airport_observation(envelope, station, day, cutoff, ZONES[station])

    def test_all_nine_airports_and_hko_excluded(self):
        for station in ZONES:
            if station == 'HKO':
                self.assertIsNone(self.bind(self.fixture('EFHK'), station))
                continue
            e = self.fixture(station)
            r = self.bind(e, station, e['local_date'])
            self.assertEqual(r['temperature_c'], 16)
            self.assertTrue(r['source_observation_id'])
            self.assertFalse(r['settlement_authorized'])

    def test_rejects_mixed_identity_value_and_clocks(self):
        for key, value in [('station', 'LTFM'), ('temperature_c', 17), ('source','checkwx_metar'),
                           ('observation_utc','2026-09-12T13:00:00+00:00'),
                           ('received_at_utc','2026-09-12T12:57:00+00:00')]:
            e=self.fixture();e['airport_context'][key]=value
            self.assertIsNone(self.bind(e), key)
        self.assertIsNone(self.bind(self.fixture(), day='2026-09-13'))

    def test_cooling_and_same_temperature_new_time(self):
        current=self.bind(self.fixture());old=copy.deepcopy(current)
        old.update(observation_utc='2026-09-12T12:20:00+00:00',temperature_c=17)
        self.assertEqual(newest([old,current]),current)
        old['temperature_c']=16
        self.assertEqual(newest([old,current]),current)

    def test_repoll_preserves_earliest_receipt_and_conflict_fails(self):
        first=self.bind(self.fixture());repeat=dict(first,received_at_utc='2026-09-12T12:55:00+00:00')
        self.assertEqual(newest([repeat,first]),first)
        self.assertIsNone(newest([first,dict(repeat,temperature_c=17)]))

    def test_temperature_identity_and_staleness_preserved(self):
        r=self.bind(self.fixture());h=normalize(r,{},'EFHK','2026-09-12T13:21:00+00:00')
        self.assertEqual(h['fields']['temperature_c']['status'],'STALE')
        self.assertEqual(h['fields']['temperature_c']['source_observation_id'],r['source_observation_id'])

    def test_night_today_is_kept_previous_day_rejected(self):
        e=self.fixture();e['airport_context'].update(observation_utc='2026-09-11T21:20:00+00:00',received_at_utc='2026-09-11T21:21:00+00:00',raw_observation='EFHK 112120Z 22009KT 9999 BKN035 16/12 Q1015')
        self.assertIsNotNone(self.bind(e,cutoff='2026-09-11T21:22:00+00:00'))
        self.assertIsNone(self.bind(e,day='2026-09-11',cutoff='2026-09-11T21:22:00+00:00'))

    def test_overlay_preserves_passport_maxima_prices_and_hko(self):
        from core.heating_observation_overlay_v1 import apply
        sources={'context_rows':[], 'rows':[]}
        passport={'capture_generation_id':'old-books', 'events':[]}
        for station in ZONES:
            weather=dict(running_daily_max_c=18, operational_running_daily_max_c=18,
                         official_history_running_daily_max_c=17, settlement_source_authority={'status':'PROVEN'})
            passport['events'].append(dict(icao=station,local_date='2026-09-12',weather=weather,
                                           final_bucket_probabilities={'unchanged':True}))
            if station!='HKO':sources['context_rows'].append(self.fixture(station))
        original=copy.deepcopy(passport)
        result,evidence=apply(passport,sources,'2026-09-12T12:56:00+00:00')
        self.assertEqual(passport,original)
        self.assertEqual(len(evidence),9)
        for before,after in zip(original['events'],result['events']):
            for key,value in before['weather'].items():self.assertEqual(after['weather'][key],value)
            self.assertEqual(before['final_bucket_probabilities'],after['final_bucket_probabilities'])
            if before['icao']=='HKO':self.assertEqual(before,after)
            else:
                w=after['weather'];self.assertEqual(w['current_observation']['source_observation_id'],w['heating_inputs']['fields']['temperature_c']['source_observation_id'])
        stale,ev=apply(passport,sources,'2026-09-12T13:21:00+00:00')
        self.assertEqual(stale,original);self.assertEqual(ev,[])

    def test_us_t_group_is_same_report_not_false_conflict(self):
        import hashlib, json
        from core.weather_market_source_contract import _current_wsss_observation, _parse_utc
        raw='KATL 121312Z 17007KT 2SM RA BR BKN005 23/23 A3002 RMK AO2 T02280228'
        ident=hashlib.sha256(json.dumps({'raw':raw},sort_keys=True,separators=(',',':')).encode()).hexdigest()
        state=dict(date='2026-09-12',last_good_metar=dict(icao='KATL',raw=raw,temp_c=23,temp_c_precise=22.8),
                   last_good_metar_source='metar_noaa_fast_batch',last_good_metar_first_seen_status='PROVEN',
                   last_good_metar_observation_id=ident,last_good_metar_first_seen_at='2026-09-12T13:13:00+00:00')
        envelope=dict(station='KATL',local_date='2026-09-12',captured_at_utc='2026-09-12T13:14:00+00:00',
                      awc=dict(source='aviationweather_metar',observation_utc='2026-09-12T13:12:00+00:00',
                               temp_c=22.8,raw_observation=raw))
        cutoff='2026-09-12T13:15:00+00:00'
        primary=_current_wsss_observation(state,{},'KATL','2026-09-12',_parse_utc(cutoff))
        local=self.bind(envelope,'KATL',cutoff=cutoff)
        self.assertEqual(primary['temperature_c'],22.8)
        self.assertEqual(newest([primary,local]),primary)
        state['last_good_metar']['temp_c_precise']=29.9
        primary=_current_wsss_observation(state,{},'KATL','2026-09-12',_parse_utc(cutoff))
        self.assertEqual(primary['temperature_c'],23)

    def test_trend_cache_does_not_mix_normalization_versions(self):
        import json
        from work.capture_ten_city_hourly_context_v1 import history_for_version
        history={'KATL|2026-09-12':[{'temperature_c':23}]}
        self.assertEqual(history_for_version((json.dumps(history),),'new'),{})
        saved=(json.dumps(history),)
        self.assertEqual(history_for_version(saved,'new','new'),history)
        self.assertEqual(history_for_version(saved,'next','new'),{})


if __name__ == '__main__':
    unittest.main()
