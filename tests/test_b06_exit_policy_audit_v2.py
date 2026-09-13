from work.audit_b06_exit_policies_v2 import evaluate

def case(key='first', time='2026-09-10T10:00:00+00:00'):
    return dict(candidate_key=key, opened_at_utc=time, date='2026-09-10', station='KORD',
                token_id='token', side='YES', bucket='74', entry_fill={'shares':5},
                entry_total_cash_usd=2, stake_usd=1)

def test_time_exit_counts_losses_and_deduplicates_without_selecting_winner():
    books={'token':[dict(captured_at_utc='2026-09-10T10:11:00+00:00', fetch_status='ok',
                        bids_top=[{'price':0.1,'size':10}])]}
    result=evaluate([case(),case('duplicate','2026-09-10T10:01:00+00:00')],books)['policies']
    assert result['TP25_OR_10MIN']['cases']==1
    assert result['TP25_OR_10MIN']['complete_cohort_pnl_usd'] < -1.5
    assert result['TP25_ONLY']['complete_cohort_pnl_usd'] is None

def test_missing_depth_never_fabricates_time_exit():
    result=evaluate([case()],{'token':[dict(captured_at_utc='2026-09-10T10:11:00+00:00',
                    fetch_status='ok',bids_top=[])]})['policies']['TP25_OR_10MIN']
    assert result['closed']==0 and result['unresolved']==1
    assert result['rows'][0]['deadline_seen_without_depth']
