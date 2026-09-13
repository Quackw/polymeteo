import json
from work import exact_boundary_source_archive_v2 as archive
from work.score_exact_market_outcomes_v3 import score_market


def fixture(tmp_path,monkeypatch):
    monkeypatch.setattr(archive,'utc_now',lambda:'2026-09-08T01:00:00+00:00')
    intervals=[{'low':None,'high':29.5},{'low':29.5,'high':30.5},{'low':30.5,'high':None}]
    quotes=[dict(side='YES',bucket_interval_c=interval,token_id='yes'+str(i),condition_id='c'+str(i),market_slug='m'+str(i)) for i,interval in enumerate(intervals)]
    e=dict(icao='TEST',local_date='2026-09-07',event_slug='event',market_ladder=quotes,
        probability_surface={'rows':[dict(interval_c=i,probability=p) for i,p in zip(intervals,[.1,.4,.5])]},
        ladder_roles={'higher_step_1_yes':quotes[1]})
    markets=[dict(slug='m'+str(i),conditionId='c'+str(i),clobTokenIds=['no'+str(i),'yes'+str(i)],outcomes=['No','Yes'],
        outcomePrices=['0','1'] if i==2 else ['1','0'],closed=True,umaResolutionStatus='resolved',closedTime='2026-09-08T00:30:00Z') for i in range(3)]
    return e,[dict(slug='event',markets=markets)]


def run(tmp_path,e,p):
    path=tmp_path/'raw.json';path.write_text(json.dumps(p));r=archive.capture_file(path,tmp_path/'archive')
    return score_market(e,tmp_path/'archive',r['source_sha256'],decision_at_utc='2026-09-07T12:00:00Z')


def test_exact_loss_and_crossing_win_use_correct_yes_token_order(tmp_path,monkeypatch):
    e,p=fixture(tmp_path,monkeypatch);r=run(tmp_path,e,p)
    assert r['status']=='SCORED_OFFICIAL_MARKET'
    assert r['exact_next_outcome']==0 and r['next_or_hotter_outcome']==1
    assert r['winning_token_id']=='yes2'
    assert not r['entry_authorized']


def test_other_condition_cannot_score_same_named_bucket(tmp_path,monkeypatch):
    e,p=fixture(tmp_path,monkeypatch);p[0]['markets'][2]['conditionId']='other'
    assert run(tmp_path,e,p)['status']=='UNSCORED_OFFICIAL_MARKET'


def test_close_before_prediction_rejected(tmp_path,monkeypatch):
    e,p=fixture(tmp_path,monkeypatch);p[0]['markets'][2]['closedTime']='2026-09-07T10:00:00Z'
    assert run(tmp_path,e,p)['status']=='UNSCORED_OFFICIAL_MARKET'


def test_fractional_unresolved_price_not_a_payout(tmp_path,monkeypatch):
    e,p=fixture(tmp_path,monkeypatch);p[0]['markets'][2]['outcomePrices']=['0.01','0.99']
    assert run(tmp_path,e,p)['status']=='UNSCORED_OFFICIAL_MARKET'


def test_missing_mass_not_repaired_after_outcome(tmp_path,monkeypatch):
    e,p=fixture(tmp_path,monkeypatch);e['probability_surface']['rows'][0]['probability']=0
    assert run(tmp_path,e,p)['status']=='UNSCORED_OFFICIAL_MARKET'
