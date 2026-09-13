import unittest
from core.five_city_error_score_v1 import exact_label,evaluate,losses

def passport():
 return dict(status='PROVEN',source_finalized=True,station_aligned=True,date_aligned=True,station='EFHK',market_date='2026-09-08',settlement_source_identity_status='PROVEN',official_daily_max_c=20.,collected_at_utc='2026-09-09T02:00:00Z',source_payload_sha256='a'*64,source_url='https://example.org/record')
def case():
 model=dict(observation_used=dict(sampled_high_water_c=19.,current_c=18.),components={k:[dict(weight=1,raw_remaining_peak_c=20,applied_bias_c=0,sigma_c=1)] for k in ['observed_max_plus_remaining','decayed_current_bias']},contracts=[dict(token_id='a',interval_c=dict(low=None,high=20.5)),dict(token_id='b',interval_c=dict(low=20.5,high=None))],probability_vectors={k:{'1.0':[.8,.2]} for k in ['observed_max_plus_remaining','decayed_current_bias']})
 return dict(row=dict(station='EFHK',local_date='2026-09-08',event_slug='event',model_response=model),cutoff='2026-09-08T10:00:00Z',ready='2026-09-08T10:00:10Z',mode='FORWARD_SHADOW_NO_ENTRY')
def final():
 return dict(local_date='2026-09-08',event_slug='event',yes_tokens=['a','b'],winning_yes_token='a',token_outcomes={'a':{'market_closed_at_utc':'2026-09-08T22:00:00Z'}},label_known_by_utc='2026-09-09T01:00:00Z',outcome_signature='sig')
class ScoreTests(unittest.TestCase):
 def test_pending_not_zero_error(self):
  r=evaluate(case(),None,None,[],'2026-09-09T03:00:00Z');self.assertEqual(r['status'],'WAITING_TARGETS');self.assertEqual(r['temperature_errors'],{})
 def test_wrong_station_not_label(self):
  p=passport();p['station']='EHAM';self.assertIsNone(exact_label(p,'EFHK','2026-09-08','2026-09-09T03:00:00Z')[0])
 def test_label_before_day_end_rejected(self):
  p=passport();p['collected_at_utc']='2026-09-08T12:00:00Z';self.assertIsNone(exact_label(p,'EFHK','2026-09-08','2026-09-09T03:00:00Z')[0])
 def test_bucket_not_exact_temperature(self):
  r=evaluate(case(),None,final(),[],'2026-09-09T03:00:00Z');self.assertTrue(r['probability_losses']);self.assertEqual(r['temperature_errors'],{})
 def test_source_market_disagreement_quarantined(self):
  p=passport();p['official_daily_max_c']=21
  r=evaluate(case(),p,final(),[],'2026-09-09T03:00:00Z');self.assertEqual(r['exact_label_status'],'TEMPERATURE_AND_MARKET_OUTCOME_CONFLICT');self.assertEqual(r['temperature_errors'],{})
 def test_late_forward_decision_not_scored_as_tradeable(self):
  c=case();c['ready']='2026-09-09T01:00:00Z';r=evaluate(c,passport(),final(),[],'2026-09-09T03:00:00Z');self.assertEqual(r['probability_losses'],{})
 def test_signed_source_gap_retained(self):
  p=passport();p['official_daily_max_c']=18
  r=evaluate(case(),p,None,[],'2026-09-09T03:00:00Z');self.assertEqual(r['final_source_minus_known_high_c'],-1.)
 def test_brier(self):self.assertAlmostEqual(losses([.8,.2],0)['multiclass_brier'],.08)
