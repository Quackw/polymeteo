import ast
from datetime import date,datetime,timezone
from pathlib import Path
import tempfile,json,math,fcntl,os
from typing import Any,Callable
from zoneinfo import ZoneInfo
import unittest

ROOT=Path(__file__).resolve().parents[1]
SOURCE=Path(os.environ.get('HKO_DAY_SOURCE',ROOT/'outputs/hko_day_repair_2026-09-08/candidate.py'))

def functions():
    names={'same_date_previous','read_json','atomic_json','append_archive','add_day_observation_fields','collect_and_store'}
    tree=ast.parse(SOURCE.read_text())
    ns=dict(Any=Any,Callable=Callable,date=date,datetime=datetime,timezone=timezone,Path=Path,
            math=math,json=json,fcntl=fcntl,os=os,tempfile=tempfile,HKO_TZ=ZoneInfo('Asia/Hong_Kong'),
            number=lambda v:float(v) if v is not None else None,collect_snapshot=None)
    exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),str(SOURCE),'exec'),ns)
    return ns

def snapshot(day,temp=28,observed=None):
    return dict(date=day,station='HKO',actual_observation_station='HKO',hko_current_temp_c=temp,
        observed_at_utc=observed or day+'T00:10:00+08:00',generated_at_utc=day+'T00:20:00+08:00',
        hko_source_day_epoch_confirmed=False,hko_running_daily_max_c=temp,settlement_source_status='verified_live_provisional')

class DayTests(unittest.TestCase):
    def test_yesterday_not_carried(self):
        f=functions()['add_day_observation_fields'];old=f(snapshot('2026-09-08',33),{})
        new=f(snapshot('2026-09-09',28),old)
        self.assertEqual(new['hko_confirmed_observation_max_c'],28)
        self.assertFalse(new['hko_observation_max_is_official_final'])
    def test_wrong_day_or_future_wait(self):
        f=functions()['add_day_observation_fields']
        for observed in ['2026-09-08T23:59:00+08:00','2026-09-09T01:00:00+08:00']:
            x=f(snapshot('2026-09-09',28,observed),{})
            self.assertIsNone(x['hko_confirmed_observation_max_c'])
            self.assertEqual(x['hko_day_observation_status'],'WAITING_FOR_FIRST_CURRENT_DAY_OBSERVATION')
    def test_monotonic_same_day_and_provider_separate(self):
        f=functions()['add_day_observation_fields'];old=f(snapshot('2026-09-09',29),{})
        cur=snapshot('2026-09-09',28);cur['hko_running_daily_max_c']=33
        x=f(cur,old);self.assertEqual(x['hko_confirmed_observation_max_c'],29)
        self.assertEqual(x['hko_provider_max_status'],'WAITING_FOR_PROVIDER_DAY_MAX_CONFIRMATION')
    def test_no_obs_retains_same_day(self):
        f=functions()['add_day_observation_fields'];old=f(snapshot('2026-09-09'),{})
        cur=snapshot('2026-09-09');cur['observed_at_utc']=None
        x=f(cur,old);self.assertEqual(x['hko_confirmed_observation_max_c'],28)
        self.assertEqual(x['hko_day_observation_status'],'WAITING_FOR_FRESH_CURRENT_DAY_OBSERVATION')
    def test_dated_restore_and_old_request_does_not_rewind_latest(self):
        f=functions()['collect_and_store']
        with tempfile.TemporaryDirectory() as t:
            out=Path(t)/'latest.json';archive=Path(t)/'archive';seen=[]
            def collector(day,previous_snapshot):
                seen.append(previous_snapshot);return snapshot(day.isoformat(),29 if day.day==9 else 33)
            f(date(2026,9,8),out,archive,collector);f(date(2026,9,9),out,archive,collector)
            self.assertEqual(seen[1],{})
            f(date(2026,9,8),out,archive,collector)
            self.assertEqual(seen[2]['date'],'2026-09-08')
            self.assertEqual(json.loads(out.read_text())['date'],'2026-09-09')
            self.assertEqual(len(list((archive/'daily_state').glob('*.json'))),2)
    def test_wrong_station_not_accepted(self):
        s=snapshot('2026-09-09');s['actual_observation_station']='VHHH'
        self.assertIsNone(functions()['add_day_observation_fields'](s,{})['hko_confirmed_observation_max_c'])
