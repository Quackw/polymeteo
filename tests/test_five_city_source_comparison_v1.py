import sqlite3
import unittest
from work.run_five_city_source_comparison_v1 import init, ingest, point

class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:'); init(self.db)
    def row(self, observed='2026-09-08T12:00:00Z', received='2026-09-08T12:02:00Z', value=20):
        return dict(source='noaa_awc_metar',station='EHAM',temperature_c=value,observed_at_utc=observed,received_at_utc=received)
    def put(self, rid, row):
        ingest(self.db,rid,'2026-09-08T13:00:00Z','2026-09-08T13:00:10Z',dict(rows=[dict(station='EHAM',local_date='2026-09-08',current=row,context=[])]))
    def test_repeated_receipt_keeps_first_time(self):
        self.put('a',self.row());self.put('b',self.row(received='2026-09-08T12:07:00Z'))
        self.assertEqual(self.db.execute('select count(*) from points').fetchone()[0],1)
        self.assertIn('12:02:00', self.db.execute('select received from points').fetchone()[0])
    def test_correction_not_faster_new_observation(self):
        self.put('a',self.row());self.put('b',self.row(value=21))
        self.assertEqual(self.db.execute("select classification from points where value=21").fetchone()[0],'REVISION_NOT_NEW_OBSERVATION')
    def test_bootstrap_excluded_then_new_observation(self):
        self.put('a',self.row());self.put('b',self.row('2026-09-08T12:30:00Z','2026-09-08T12:32:00Z'))
        self.assertEqual([x[0] for x in self.db.execute('select classification from points order by observed')],['FIRST_SAMPLE_LEFT_CENSORED','NEW_OBSERVATION_FIRST_RECEIPT'])
    def test_future_rejected(self):
        with self.assertRaises(ValueError):point(self.row(received='2026-09-08T11:59:00Z'),'EHAM','2026-09-08T13:00:00Z')
    def test_nan_rejected(self):
        with self.assertRaises(ValueError):point(self.row(value=float('nan')),'EHAM','2026-09-08T13:00:00Z')
    def test_other_city_rejected(self):
        with self.assertRaises(ValueError):ingest(self.db,'x','2026-09-08T13:00:00Z','2026-09-08T13:00:01Z',dict(rows=[dict(station='ZSJN')]))

    def test_initial_history_is_all_left_censored(self):
        a=self.row();b=self.row('2026-09-08T12:30:00Z','2026-09-08T12:32:00Z')
        for r in (a,b):r.update(source='fmi_t2m',station='100968')
        ingest(self.db,'a','2026-09-08T13:00:00Z','2026-09-08T13:00:01Z',dict(rows=[dict(station='EFHK',local_date='2026-09-08',current=None,context=[a,b])]))
        self.assertEqual(set(x[0] for x in self.db.execute('select classification from points')),{'FIRST_SAMPLE_LEFT_CENSORED'})
