import unittest
from copy import deepcopy
from core.five_city_context_ablation_v1 import candidate
class Tests(unittest.TestCase):
 def model(self):
  return dict(observation_used=dict(current_observed_at_utc='2026-09-09T10:00:00Z',sampled_high_water_c=20),components={'decayed_current_bias':[dict(applied_bias_c=0,hours_from_observation_to_peak=2,weight=1,raw_remaining_peak_c=22,sigma_c=1)]},forecast_inputs=[dict(temperature_at_cutoff_c=21,temperature_at_observation_c=20)],contracts=[dict(interval_c=dict(low=None,high=22)),dict(interval_c=dict(low=22,high=None))],probability_vectors={})
 def points(self):
  return [dict(source='fmi_t2m',station='100968',observed_at_utc=t,received_at_utc=t,temperature_c=v) for t,v in [('2026-09-09T10:00:00Z',20),('2026-09-09T10:30:00Z',22)]]
 def test_preserves_airport_max_and_original(self):
  m=self.model();before=deepcopy(m);new,e=candidate(m,self.points(),'2026-09-09T10:30:00Z');self.assertEqual(m,before);self.assertEqual(new['observation_used'],m['observation_used']);self.assertGreater(e['applied_deltas_c'][0],0)
 def test_model_expected_warming_is_removed(self):
  pp=self.points();pp[-1]['temperature_c']=21
  _,e=candidate(self.model(),pp,'2026-09-09T10:30:00Z');self.assertAlmostEqual(e['applied_deltas_c'][0],0)
 def test_future_receipt_excluded(self):
  pp=self.points();pp[-1]['received_at_utc']='2026-09-09T10:31:00Z'
  with self.assertRaises(ValueError):candidate(self.model(),pp,'2026-09-09T10:30:00Z')
 def test_no_reference_rejected(self):
  with self.assertRaises(ValueError):candidate(self.model(),self.points()[1:],'2026-09-09T10:30:00Z')
