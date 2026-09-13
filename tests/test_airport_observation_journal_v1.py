import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from core.airport_observation_journal_v1 import append, validate_saved

ZONES = {'MMMX': 'America/Mexico_City'}


def envelope(temp=16, raw_temp='16', received='2026-09-13T06:02:00+00:00'):
    return dict(station='MMMX', local_date='2026-09-12', airport_context=dict(
        station='MMMX', source='aviationweather_metar', temperature_c=temp,
        observation_utc='2026-09-13T05:46:00+00:00', received_at_utc=received,
        raw_observation=f'METAR MMMX 130546Z 00000KT 9999 SCT100 {raw_temp}/12 Q1020'))


class JournalTest(unittest.TestCase):
    def test_journal_failure_does_not_stop_weather_snapshot(self):
        import importlib.util
        import sys
        from unittest.mock import patch
        spec=importlib.util.spec_from_file_location('collector',Path(__file__).resolve().parents[1]/'work/capture_us_official_sources.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(sys,'argv',['collector','--outputs',folder]), patch.object(module,'fetch_sources',return_value=({},{})), patch.object(module,'build_snapshot',return_value=([],{})), patch('core.airport_observation_journal_v1.append',side_effect=sqlite3.OperationalError('test')), patch('builtins.print'):
                self.assertEqual(module.main(),0)
            snapshot=json.loads((Path(folder)/'us_official_source_snapshot.json').read_text())
            self.assertEqual(snapshot['errors']['airport_observation_journal_v1'],'OperationalError')

    def test_late_receipt_dedup_correction_and_export_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)/'observations.sqlite'
            self.assertEqual(append(p,[envelope()],ZONES,'2026-09-13T06:03:00+00:00')['inserted'],1)
            self.assertEqual(append(p,[envelope(received='2026-09-13T06:10:00+00:00')],ZONES,'2026-09-13T06:11:00+00:00')['inserted'],0)
            append(p,[envelope(17,'17')],ZONES,'2026-09-13T06:11:00+00:00')
            with closing(sqlite3.connect(p)) as db:
                rows=[json.loads(x[0]) for x in db.execute('select body from observations')]
            self.assertEqual(len(rows),2)
            self.assertTrue(all(r['local_date']=='2026-09-12' for r in rows))
            self.assertTrue(all(r['received_at_utc']=='2026-09-13T06:02:00+00:00' for r in rows))
            self.assertTrue(validate_saved(rows[0],ZONES,'2026-09-13T06:03:00+00:00'))
            self.assertFalse(validate_saved(rows[0],ZONES,'2026-09-13T06:01:00+00:00'))

    def test_mixed_fields_and_wrong_day_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            wrong=envelope();wrong['local_date']='2026-09-13'
            result=append(Path(folder)/'db',[wrong,envelope(20)],ZONES,'2026-09-13T06:03:00+00:00')
            self.assertEqual(result['rejected'],2)
            self.assertEqual(result['inserted'],0)

    def test_retention(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'db'
            append(p,[envelope()],ZONES,'2026-09-13T06:03:00+00:00')
            append(p,[],ZONES,'2027-02-13T06:03:00+00:00')
            with closing(sqlite3.connect(p)) as db:
                self.assertEqual(db.execute('select count(*) from observations').fetchone()[0],0)


if __name__=='__main__':unittest.main()
