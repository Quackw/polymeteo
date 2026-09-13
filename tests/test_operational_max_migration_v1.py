import hashlib,json
from core.operational_max_migration_v1 import migrate

def run(prev,temp,legacy=None):
 raw=f'KSEA 111053Z {temp:02d}/10'
 e=dict(kind='raw_metar',payload={'raw':raw,'source':'NOAA'},observation_id=hashlib.sha256(json.dumps({'raw':raw},separators=(',',':'),sort_keys=True).encode()).hexdigest(),received_at='2026-09-11T11:00:00Z')
 return migrate(prev,[e],legacy_max=legacy,station='KSEA',day='2026-09-11',timezone_name='America/Los_Angeles',cutoff='2026-09-11T11:01:00Z')

def test_unproven_higher_max_not_silently_lost():
 s=run(None,18,23);assert s['maximum_c']==18 and not s['decision_data_valid']
 s=run(json.loads(json.dumps(s)),19);assert s['quarantined_legacy_max_c']==23 and not s['decision_data_valid']
 assert run(s,24)['decision_data_valid']

def test_no_scalar_migration_does_not_claim_completeness():
 s=run(None,18);assert s['decision_data_valid'] and not s['observation_day_complete'] and not s['settlement_authorized']
