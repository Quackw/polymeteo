import copy
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import unittest

from core.five_city_observation_pilot_v1 import national, current_summary, legacy_diagnostic, response
from core.free_market_model_v2 import expected_times
from work.run_five_city_observation_pilot_v1 import project_inputs, STATIONS


class PilotTests(unittest.TestCase):
    def test_only_five_current_city_inputs_retained(self):
        inputs = {k:json.dumps(v).encode() for k,v in dict(
            plan=dict(stations=[dict(icao=s,tz='UTC') for s in STATIONS]),
            passport=dict(events=[dict(icao=s,local_date='2026-09-08',event_slug=s,market_ladder=[],unused_huge_field='x'*100)
                for s in (*STATIONS, 'RCSS', 'ZSJN')]+[dict(icao='EFHK',local_date='2026-09-09')]),
            day_state={s:dict(date='2026-09-08',day_max=20,huge_historical_map=dict(abc=1)) for s in (*STATIONS,'RCSS')}).items()}
        result = project_inputs(inputs, '2026-09-08T12:00:00Z')
        events = json.loads(result['passport'])['events']
        self.assertEqual([r['icao'] for r in events], list(STATIONS))
        self.assertTrue(all('unused_huge_field' not in r for r in events))
        self.assertEqual(set(json.loads(result['day_state'])), set(STATIONS))
        self.assertNotIn(b'huge_historical_map',result['day_state'])
        receipt=json.loads(result['projection_receipt'])
        self.assertFalse(receipt['upstream_archives_modified'])
        self.assertIn(b'RCSS',inputs['passport'])

    def test_hko_exact_observatory_and_local_clock(self):
        raw = b'Date time,Automatic Weather Station,Air Temperature(degree Celsius)\n202609082130,HK Observatory,29.8\n202609082130,Chek Lap Kok,31.1\n'
        row = national('hko', raw, {'received_at_utc': '2026-09-08T13:48:00Z'})[0]
        self.assertEqual((row['station'], row['temperature_c'], row['observed_at_utc']), ('HKO', 29.8, '2026-09-08T13:30:00+00:00'))
        self.assertFalse(row['settlement_authority'])
        with self.assertRaisesRegex(ValueError, 'identity'):
            national('hko', raw.replace(b'HK Observatory', b'Other'), {'received_at_utc': '2026-09-08T13:48:00Z'})

    def test_future_hko_not_accepted(self):
        raw = b'Date time,Automatic Weather Station,Air Temperature(degree Celsius)\n202609082130,HK Observatory,29.8\n'
        with self.assertRaisesRegex(ValueError, 'clock'):
            national('hko', raw, {'received_at_utc': '2026-09-08T12:48:00Z'})

    def test_nea_keeps_nearby_station_identity(self):
        x = dict(code=0, data=dict(readingUnit='deg C', stations=[dict(id='S24', location=dict(latitude=1.3678, longitude=103.9823))],
            readings=[dict(timestamp='2026-09-08T13:40:00Z', data=[dict(stationId='S24', value=30.)])]))
        r = national('nea_temperature', json.dumps(x).encode(), {'received_at_utc': '2026-09-08T13:48:00Z'})[0]
        self.assertEqual(r['station'], 'S24'); self.assertEqual(r['role'], 'nearby_context_only')
        x['data']['stations'][0]['location']['latitude'] = 10
        with self.assertRaisesRegex(ValueError, 'coordinates'):
            national('nea_temperature', json.dumps(x).encode(), {'received_at_utc': '2026-09-08T13:48:00Z'})

    def test_current_does_not_become_daily_maximum(self):
        rows = [dict(observed_at_utc=f'2026-09-08T{h}:00:00Z', received_at_utc='2026-09-08T13:03:00Z', temperature_c=t)
            for h, t in [('10', 33), ('12', 30), ('13', 29)]]
        out = current_summary(rows, '2026-09-08T13:05:00Z')
        self.assertEqual(out['temperature_c'], 29); self.assertEqual(out['change_last_hour_c'], -1)

    def test_old_maximum_not_counted_as_stale_current(self):
        state = dict(last_good_metar=dict(temp_c=29, obs_dt='2026-09-08T13:00:00Z'),
            day_max=33, day_max_source_observation=dict(temp_c=33, obs_dt='2026-09-08T05:30:00Z'))
        d = legacy_diagnostic(state, dict(current_temp_c=33, source_observed_at_utc='2026-09-08T05:30:00Z'), '2026-09-08T13:05:00Z')
        self.assertTrue(d['current_within_age_threshold']); self.assertTrue(d['passport_current_equals_record'])
        self.assertGreater(d['sampled_max_age_minutes'], 400)

    def fixture(self):
        station = dict(icao='EFHK', tz='Europe/Helsinki')
        at = '2026-09-08T12:05:00+00:00'; cycle = '2026-09-08T00:00:00+00:00'; received = '2026-09-08T06:00:00+00:00'
        times = sorted(t for t in expected_times('2026-09-08', ZoneInfo(station['tz']), 1)
            if t >= datetime.fromisoformat(cycle))
        curve = [dict(valid_at_utc=t.isoformat(), received_at_utc=received, temperature_c=22-abs(t.hour-14)*.2) for t in times]
        product = dict(cycle_utc=cycle, completed_at_utc=received, rows=[])
        for model in ('gfs', 'icon', 'icon_eu'):
            product['rows'].append(dict(station='EFHK', timezone=station['tz'], cycle_utc=cycle, local_date='2026-09-08',
                model=model, curve=curve, available_at_utc=received, point_count=len(curve), sampled_tmax_c=22., hourly_day_complete=False))
        intervals = [dict(low=None, high=20.5), dict(low=20.5, high=21.5), dict(low=21.5, high=None)]
        event = dict(icao='EFHK', local_date='2026-09-08', event_slug='test', market_unit='C', capture_generation_id='g', captured_at_utc=at,
            market_ladder=[dict(side='YES', token_id=str(i), condition_id=str(i), bucket_label=str(i), market_slug='s',
                capture_generation_id='g', bucket_interval_c=interval) for i, interval in enumerate(intervals)])
        obs = dict(local_date='2026-09-08', current_c=21., current_observed_at_utc='2026-09-08T12:00:00Z',
            current_available_at_utc='2026-09-08T12:04:59Z', current_fresh=True, current_age_minutes=5.,
            sampled_high_water_c=22., day_sampling_span_adequate=True)
        policy = dict(max_observation_age_minutes=90, max_absolute_bias_c=6., bias_decay_hours=6., component_sigma_c=1.5)
        return product, station, event, obs, policy, at

    def test_fixed_response_mass_and_receipt_latency(self):
        r = response(*self.fixture())
        self.assertEqual(r['receive_to_evaluation_cutoff_seconds'], 1)
        for variant in r['probability_vectors'].values():
            for vector in variant.values(): self.assertAlmostEqual(sum(vector), 1.)
        self.assertFalse(r['settlement_floor_applied']); self.assertFalse(r['execution_verified'])
        self.assertEqual(r['trade_decision'], 'NO_ENTRY_RESEARCH_ONLY')

    def test_same_input_bias_effect_and_cooling_keep_record(self):
        args = self.fixture(); before = response(*args)
        colder = copy.deepcopy(args); colder[3]['current_c'] = 19.
        after = response(*colder)
        self.assertEqual(before['probability_vectors']['observed_max_plus_remaining'], after['probability_vectors']['observed_max_plus_remaining'])
        self.assertNotEqual(before['probability_vectors']['decayed_current_bias'], after['probability_vectors']['decayed_current_bias'])
        self.assertEqual(after['observation_used']['sampled_high_water_c'], 22.)

    def test_stale_market_does_not_hide_weather_but_never_authorizes_entry(self):
        args = self.fixture(); args[2]['captured_at_utc'] = '2026-09-08T11:00:00Z'
        r = response(*args)
        self.assertEqual(r['market_snapshot_status'], 'STALE_FOR_ENTRY')
        self.assertFalse(r['execution_verified']); self.assertEqual(r['trade_decision'], 'NO_ENTRY_RESEARCH_ONLY')
        args = self.fixture(); args[3]['current_fresh'] = False
        with self.assertRaisesRegex(ValueError, 'observation_stale'): response(*args)

    def test_no_other_city_or_wrong_day(self):
        args = self.fixture(); args[1]['icao'] = args[2]['icao'] = 'RCSS'
        with self.assertRaisesRegex(ValueError, 'scope'): response(*args)
        args = self.fixture(); args[2]['local_date'] = '2026-09-09'
        with self.assertRaisesRegex(ValueError, 'local_day'): response(*args)

    def test_missing_bucket_not_normalized_away(self):
        args = self.fixture(); del args[2]['market_ladder'][1]
        with self.assertRaisesRegex(ValueError, 'gap_or_overlap'): response(*args)


if __name__ == '__main__': unittest.main()
