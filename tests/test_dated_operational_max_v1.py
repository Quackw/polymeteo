from core.dated_operational_max_v1 import advance


def step(previous,temp,stamp,day='2026-09-07'):
    return advance(previous,{'aviation_context':dict(station='KSEA',source='METAR',current_temp_c=temp,observation_utc=stamp,source_first_seen_at_utc=stamp)},station='KSEA',day=day,timezone='America/Los_Angeles',cutoff=stamp)


def test_yesterday_cannot_seed_or_survive_legacy_state():
    x=step(23,23,'2026-09-07T00:00:00Z')
    assert x['maximum_c'] is None
    x=step(x,18,'2026-09-07T08:00:00Z')
    assert x['maximum_c']==18
    assert step(x,15,'2026-09-07T19:00:00Z')['maximum_c']==18


def test_next_day_revalidates_all_retained_observations():
    x=step(None,18,'2026-09-07T08:00:00Z')
    assert step(x,15,'2026-09-08T08:00:00Z',day='2026-09-08')['maximum_c']==15


def test_reported_maximum_cannot_impersonate_current_observation():
    c={'aviation_context':dict(station='KSEA',source='METAR',current_temp_c=15,running_daily_max_c=23,observation_utc='2026-09-07T08:00:00Z',source_first_seen_at_utc='2026-09-07T08:01:00Z')}
    assert advance(None,c,station='KSEA',day='2026-09-07',timezone='America/Los_Angeles',cutoff='2026-09-07T08:02:00Z')['maximum_c']==15


def test_migration_keeps_quarantined_value_visible_without_using_it():
    x=step(23,18,'2026-09-07T08:00:00Z')
    assert x['maximum_c']==18 and x['quarantined_legacy_max_c']==23
    x=step(x,15,'2026-09-07T19:00:00Z')
    assert x['maximum_c']==18 and x['quarantined_legacy_max_c']==23
    assert x['observation_day_complete'] is False
    assert x['settlement_authorized'] is False
