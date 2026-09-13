import sqlite3,unittest
from work.run_five_city_error_score_cached_v1 import CachedEvaluator
class Tests(unittest.TestCase):
 def setUp(self):
  self.calls=[];self.c=CachedEvaluator(sqlite3.connect(':memory:'),self.eval)
  self.case={'row':{'station':'EFHK','local_date':'2026-09-08'}}
 def eval(self,c,p,f,o,at):self.calls.append(o);return {'value':len(o),'label':p}
 def test_reuse(self):
  a=self.c(self.case,None,None,[],'2026-09-09T01:00:00Z');b=self.c(self.case,None,None,[],'2026-09-09T02:00:00Z');self.assertEqual(a,b);self.assertEqual(len(self.calls),1)
 def test_label_revision(self):
  self.c(self.case,None,None,[],'2026-09-09T01:00:00Z');self.c(self.case,{'collected_at_utc':'2026-09-09T00:00:00Z','value':20},None,[],'2026-09-09T02:00:00Z');self.assertEqual(len(self.calls),2)
 def test_observation_correction(self):
  o=[{'station':'EFHK','day':'2026-09-08','received':'2026-09-09T00:00:00Z','temperature_c':20}]
  self.c(self.case,None,None,o,'2026-09-09T01:00:00Z');o=[dict(o[0],temperature_c=21)]
  self.c(self.case,None,None,o,'2026-09-09T02:00:00Z');self.assertEqual(len(self.calls),2)
 def test_future_observation_becomes_available(self):
  o=[{'station':'EFHK','day':'2026-09-08','received':'2026-09-09T02:00:00Z'}]
  self.assertEqual(self.c(self.case,None,None,o,'2026-09-09T01:00:00Z')['value'],0)
  self.assertEqual(self.c(self.case,None,None,o,'2026-09-09T03:00:00Z')['value'],1)
 def test_other_station_not_scanned(self):
  o=[{'station':'EHAM','day':'2026-09-08','received':'2026-09-09T00:00:00Z'}]
  self.assertEqual(self.c(self.case,None,None,o,'2026-09-09T01:00:00Z')['value'],0)

class MeanTests(unittest.TestCase):
 def test_scalar_cache_preserves_float_and_invalidates_inputs(self):
  from work.run_five_city_error_score_cached_v1 import CachedMean
  calls=[]
  def calculate(m,v):calls.append(1);return 20.123456789012345
  c=CachedMean(sqlite3.connect(':memory:'),calculate)
  m={'observation_used':{'sampled_high_water_c':20},'components':{'v':[{'weight':1}]}}
  first=c(m,'v');self.assertEqual(c(m,'v').hex(),first.hex());self.assertEqual(len(calls),1)
  m['observation_used']['sampled_high_water_c']=21;c(m,'v');self.assertEqual(len(calls),2)
