from copy import deepcopy

import pytest

from core.weather_primary_rule_v3 import source_role
from test_free_paper_strategies_v2 import sample


def fixture():
    event,gamma,_=sample();event.update(station='LLBG',local_date='2026-09-08')
    gamma.update(eventDate='2026-09-08',resolutionSource=None)
    description='This market will resolve to the temperature range that contains the highest temperature recorded by NOAA at the Ben Gurion International Airport in degrees Celsius on 8 Sep \'26.\n\nThe resolution source for this market will be information from NOAA, specifically the highest reading under the "Temp" column for all times on this day, available here: https://www.weather.gov/wrh/timeseries?site=LLBG\n\nIf NOAA data for the observation date is unavailable by 11:59 PM ET on the day following the observation date, the Weather Underground Daily Observations table will be used as the resolution source.'
    gamma['description']=description
    for market in gamma['markets']:market.update(description=description,resolutionSource=None)
    return event,gamma


def test_explicit_noaa_primary_in_description_is_not_promoted_from_fallback():
    event,gamma=fixture();old=deepcopy(gamma);role=source_role(gamma,event)
    assert role['primary_source_family']=='noaa_wrh_primary' and role['description_only_adapter']
    assert role['derived_primary_url'].endswith('site=LLBG') and role['original_resolution_source'] is None
    assert gamma==old


@pytest.mark.parametrize('failure',['wrong_day','wrong_site','wrong_airport','fallback_only','wrong_host','second_url','market_disagrees','market_source_conflict','wrong_unit'])
def test_description_adapter_requires_exact_primary_station_day_and_rules(failure):
    event,gamma=fixture()
    if failure=='wrong_day':gamma['description']=gamma['description'].replace("8 Sep '26","9 Sep '26")
    if failure=='wrong_site':gamma['description']=gamma['description'].replace('site=LLBG','site=LTFM')
    if failure=='wrong_airport':gamma['description']=gamma['description'].replace('Ben Gurion International Airport','Istanbul Airport')
    if failure=='fallback_only':gamma['description']=gamma['description'].replace('The resolution source for this market will be information from NOAA','If the primary fails, use NOAA')
    if failure=='wrong_host':gamma['description']=gamma['description'].replace('www.weather.gov','weather.gov.example.invalid')
    if failure=='second_url':gamma['description']+='\n\nhttps://www.wunderground.com/history'
    if failure=='market_disagrees':gamma['markets'][0]['description']='Different market rules'
    if failure=='market_source_conflict':gamma['markets'][0]['resolutionSource']='https://example.invalid/other'
    if failure=='wrong_unit':event['contract_context']['market_unit']='F'
    with pytest.raises(ValueError):source_role(gamma,event)
