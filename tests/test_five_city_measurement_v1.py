import unittest
from core.five_city_measurement_v1 import probe,exit_probe,stats,quote_reason,sweep,sample

class MeasurementTests(unittest.TestCase):
    def q(self):
        return dict(fetch_status='ok',received_at_utc='2026-09-08T10:00:10Z',book_timestamp='1788861610000',
                    order_min_size=5,best_bid=.09,best_ask=.1,asks_top=[dict(price=.1,size=20)],bids_top=[dict(price=.09,size=20)])
    def test_clock_after_decision_not_just_new_receipt(self):
        q=self.q();q['book_timestamp']='1788861599000'
        self.assertEqual(probe(q,'2026-09-08T10:00:00Z',1788861620)['status'],'BOOK_NOT_AFTER_DECISION')
    def test_minimum_shares_respected(self):
        q=self.q();q['asks_top']=[dict(price=.9,size=100)];q['best_ask']=.9
        self.assertEqual(probe(q,'2026-09-08T10:00:00Z',1788861620)['status'],'BELOW_MINIMUM_SIZE')
    def test_visible_depth_not_actual_fill(self):
        p=probe(self.q(),'2026-09-08T10:00:00Z',1788861620)
        self.assertEqual(p['status'],'VISIBLE_DEPTH_ONLY');self.assertEqual(p['shares'],10)
        self.assertFalse(p['actual_fill_proven']);self.assertFalse(p['fees_verified'])
    def test_missing_depth_not_full_execution(self):
        q=self.q();q['asks_top']=[dict(price=.1,size=2)]
        self.assertEqual(probe(q,'2026-09-08T10:00:00Z',1788861620)['status'],'INSUFFICIENT_VISIBLE_ASK_DEPTH')
    def test_exit_no_bid_no_profit(self):
        p=probe(self.q(),'2026-09-08T10:00:00Z',1788861620);q=self.q()
        q.update(received_at_utc='2026-09-08T10:15:20Z',book_timestamp='1788862520000',bids_top=[])
        self.assertEqual(exit_probe(q,p,1788862525)['status'],'INSUFFICIENT_VISIBLE_BID_DEPTH')
    def test_positive_gross_does_not_become_net(self):
        p=probe(self.q(),'2026-09-08T10:00:00Z',1788861620);q=self.q()
        q.update(received_at_utc='2026-09-08T10:15:20Z',book_timestamp='1788862520000',best_bid=.2,best_ask=.21,bids_top=[dict(price=.2,size=20)])
        x=exit_probe(q,p,1788862525);self.assertEqual(x['gross_change_usd'],1);self.assertIsNone(x['net_pnl_usd'])
    def test_bad_or_crossed_book(self):
        q=self.q();q['best_bid']=.3
        self.assertEqual(quote_reason(q,'2026-09-08T10:00:00Z',1788861620),'CROSSED_BOOK')
        self.assertIsNone(sweep([dict(price=float('nan'),size=20)],1,True))
    def test_future_and_stale_rejected(self):
        self.assertEqual(quote_reason(self.q(),'2026-09-08T10:00:00Z',1788861600),'FUTURE_CLOCK')
        self.assertEqual(quote_reason(self.q(),'2026-09-08T10:00:00Z',1788861800),'STALE_BOOK')
    def test_stats_missing_not_zero(self):
        self.assertEqual(stats([None])['n'],0);self.assertIsNone(stats([])['p95'])

if __name__=='__main__':unittest.main()

class JournalTests(unittest.TestCase):
    def test_history_not_traded_and_repeated_snapshot_idempotent(self):
        import tempfile,shutil,sqlite3,gzip,json
        from pathlib import Path
        from unittest.mock import patch
        from work.run_five_city_measurement_v1 import run
        from core.five_city_measurement_v1 import STATIONS
        source=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for rel in ['core/five_city_measurement_v1.py','work/run_five_city_measurement_v1.py','config/five_city_measurement_v1.json']:
                p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source/rel,p)
            p=root/'outputs/five_city_observation_pilot_v1';p.mkdir(parents=True)
            db=sqlite3.connect(p/'journal.sqlite');db.executescript('CREATE TABLE runs(id,at,report);CREATE TABLE timings(id,body);')
            def add(rid,at,ready):
                rows=[]
                for st in STATIONS:
                    rows.append(dict(station=st,local_date='2026-09-08',event_slug=st,current=dict(observed_at_utc='2026-09-08T09:50:00Z',received_at_utc=at,temperature_c=20),model_response=dict(status='RESEARCH_RESPONSE_AVAILABLE',contracts=[dict(token_id=st+'Y')],probability_vectors={'decayed_current_bias':{'1.0':[.8]}})))
                report=dict(rows=rows,stations=STATIONS,identity='fixed',actual_orders_sent=False,generated_at_utc=at)
                db.execute('INSERT INTO runs VALUES(?,?,?)',(rid,at,gzip.compress(json.dumps(report).encode())))
                db.execute('INSERT INTO timings VALUES(?,?)',(rid,json.dumps(dict(verified_ready_at_utc=ready))));db.commit()
            add('old','2026-09-08T09:55:00Z','2026-09-08T09:55:05Z')
            p=root/'outputs/atomic_probability_passport';p.mkdir()
            q=MeasurementTests().q();events=[]
            for st in STATIONS:
                ladder=[dict(q,token_id=st+side[0],condition_id=st,side=side) for side in ['YES','NO']]
                events.append(dict(icao=st,local_date='2026-09-08',event_slug=st,market_ladder=ladder))
            (p/'latest.json').write_text(json.dumps(dict(events=events)))
            out=root/'measurement'
            with patch('work.run_five_city_measurement_v1.now',return_value='2026-09-08T10:00:00Z'),patch('work.run_five_city_measurement_v1.time.time',return_value=1788861600):
                r=run(root,out);self.assertTrue(all(not s['probe_status'] for s in r['stations']))
            add('new','2026-09-08T10:00:05Z','2026-09-08T10:00:06Z')
            with patch('work.run_five_city_measurement_v1.now',return_value='2026-09-08T10:00:20Z'),patch('work.run_five_city_measurement_v1.time.time',return_value=1788861620):
                r=run(root,out);r2=run(root,out)
            with sqlite3.connect(out/'journal.sqlite') as d:
                self.assertEqual(d.execute('SELECT count(*) FROM probes').fetchone()[0],10)
                self.assertEqual(d.execute('SELECT count(*) FROM observations').fetchone()[0],5)
                self.assertEqual(d.execute('SELECT count(*) FROM outcomes').fetchone()[0],0)
            self.assertEqual(r2['imported_runs'],0)
            self.assertTrue(all(s['probe_status']=={'ENTRY_DEPTH_OBSERVED':2} for s in r['stations']))
            db.close()
