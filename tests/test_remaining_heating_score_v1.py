import unittest
from datetime import datetime,timedelta,timezone
from core.remaining_heating_score_v1 import score

T=datetime(2026,9,12,14,tzinfo=timezone.utc) # Seattle 07:00 local

def obs(t,value=20,source='feed'):
 return dict(station='KSEA',source=source,temperature_c=value,observed_at_utc=t.isoformat(),received_at_utc=(t+timedelta(minutes=1)).isoformat())
def fixture():
 p=dict(station='KSEA',day='2026-09-12',cutoff=T.isoformat(),observation=obs(T-timedelta(minutes=5)),remaining_heating_c=3,predicted_peak_at_utc=(T+timedelta(hours=3)).isoformat())
 curve=[dict(valid_at_utc=(T-timedelta(hours=1)+timedelta(hours=i)).isoformat(),temperature_c=19+i) for i in range(24)]
 return p,curve
class Scores(unittest.TestCase):
 def test_partial_day_never_becomes_final(self):
  p,c=fixture();r=score(p,[obs(T+timedelta(minutes=30),21)],c,(T+timedelta(hours=1)).isoformat());self.assertEqual(r['remainder']['status'],'PENDING_DAY_END');self.assertEqual(r['checkpoint']['status'],'SCORED_SAMPLED_CHECKPOINT')
 def test_future_receipt_is_unavailable(self):
  p,c=fixture();o=obs(T+timedelta(minutes=30),21);o['received_at_utc']=(T+timedelta(hours=2)).isoformat();r=score(p,[o],c,(T+timedelta(minutes=45)).isoformat());self.assertEqual(r['checkpoint']['status'],'PENDING_SOURCE_PROGRESS')
 def test_wrong_source_not_scored(self):
  p,c=fixture();r=score(p,[obs(T+timedelta(minutes=30),21,'other')],c,(T+timedelta(hours=1)).isoformat());self.assertEqual(r['checkpoint']['status'],'PENDING_SOURCE_PROGRESS')
 def test_duplicate_polls_do_not_complete_day(self):
  p,c=fixture();r=score(p,[obs(T+timedelta(hours=1))]*100,c,(T+timedelta(days=1)).isoformat());self.assertEqual(r['remainder']['status'],'LABEL_COVERAGE_GAP')
 def test_revision_conflict(self):
  p,c=fixture();r=score(p,[obs(T+timedelta(minutes=30),21),obs(T+timedelta(minutes=30),22)],c,(T+timedelta(hours=1)).isoformat());self.assertEqual(r['checkpoint']['status'],'LABEL_REVISION_CONFLICT')
 def test_anchor_revision_conflict(self):
  p,c=fixture();r=score(p,[obs(T-timedelta(minutes=5),22)],c,(T+timedelta(hours=1)).isoformat());self.assertEqual(r['checkpoint']['status'],'ANCHOR_REVISION_CONFLICT')
 def test_complete_sampled_remainder(self):
  p,c=fixture();series=[obs(T+timedelta(minutes=30*i),23 if i==4 else 20) for i in range(1,34)]
  r=score(p,series,c,(T+timedelta(hours=18)).isoformat());self.assertEqual(r['remainder']['status'],'SCORED_SAMPLED_REMAINDER');self.assertEqual(r['remainder']['absolute_error_c'],0);self.assertEqual(r['remainder']['baseline_absolute_error_c'],3);self.assertFalse(r['settlement_scored'])
 def test_overnight_peak_not_carried(self):
  p,c=fixture();series=[obs(T+timedelta(minutes=30*i),23) for i in range(1,34)]+[obs(T+timedelta(hours=17),50)]
  r=score(p,series,c,(T+timedelta(hours=18)).isoformat());self.assertEqual(r['remainder']['actual_gain_c'],3)
 def test_checkpoint_compares_at_observation_time(self):
  p,c=fixture();r=score(p,[obs(T+timedelta(minutes=35),21)],c,(T+timedelta(hours=1)).isoformat())['checkpoint'];self.assertAlmostEqual(r['predicted_c'],20+40/60);self.assertEqual(r['actual_horizon_minutes'],35)
 def test_wait_expires_with_explicit_reason(self):
  p,c=fixture();r=score(p,[],c,(T+timedelta(minutes=71)).isoformat())['checkpoint'];self.assertEqual(r['status'],'LABEL_COVERAGE_GAP');self.assertEqual(r['reason'],'EXPECTED_SERIES_NOT_ADVANCED_BY_DEADLINE')
 def test_series_progress_past_window_proves_archive_gap(self):
  p,c=fixture();r=score(p,[obs(T+timedelta(minutes=45))],c,(T+timedelta(minutes=60)).isoformat())['checkpoint'];self.assertEqual(r['status'],'LABEL_COVERAGE_GAP');self.assertEqual(r['reason'],'NO_ARCHIVED_SAMPLE_IN_WINDOW')
 def test_other_series_is_named_but_not_substituted(self):
  p,c=fixture();r=score(p,[obs(T+timedelta(minutes=35),21,'other')],c,(T+timedelta(minutes=75)).isoformat())['checkpoint'];self.assertEqual(r['reason'],'OTHER_SOURCE_ONLY_IN_WINDOW');self.assertEqual(r['other_sources_in_window'],['other']);self.assertNotIn('actual_c',r)
 def test_late_observation_can_resolve_old_gap(self):
  p,c=fixture();o=obs(T+timedelta(minutes=35),21);o['received_at_utc']=(T+timedelta(minutes=80)).isoformat()
  early=score(p,[o],c,(T+timedelta(minutes=75)).isoformat())['checkpoint'];late=score(p,[o],c,(T+timedelta(minutes=81)).isoformat())['checkpoint'];self.assertEqual(early['status'],'LABEL_COVERAGE_GAP');self.assertEqual(late['status'],'SCORED_SAMPLED_CHECKPOINT')
if __name__=='__main__':unittest.main()
