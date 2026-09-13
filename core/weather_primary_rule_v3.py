"""Strict primary-source description adapter for the next research version.

Existing v2 remains frozen. This helper is not wired into its running journal.
"""
from datetime import date
import hashlib
import re
from urllib.parse import parse_qs,urlparse

from core.free_paper_strategies_v2 import source_role as v2_source_role

NOAA_DESCRIPTION_STATIONS={'LLBG':'Ben Gurion International Airport','LTFM':'Istanbul Airport','UUWW':'Vnukovo International Airport'}


def require(ok,reason):
    if not ok:raise ValueError(reason)


def source_role(gamma,event):
    if gamma.get('resolutionSource') not in {None,''}:return v2_source_role(gamma,event)
    description=gamma.get('description') or ''
    # HKO already has a strict description adapter in v2.
    if 'highest temperature recorded by NOAA at ' not in description:return v2_source_role(gamma,event)
    target=date.fromisoformat(event['local_date']);month=('Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec')[target.month-1]
    exact_date=f"{target.day} {month} '{target.year%100:02d}"
    first=description.split('\n\n',1)[0]
    require(event['contract_context']['market_unit']=='C','noaa_description_unit_unsupported')
    require(event['station'] in NOAA_DESCRIPTION_STATIONS,'noaa_description_station_not_reviewed')
    airport=NOAA_DESCRIPTION_STATIONS[event['station']]
    require(re.fullmatch(r'This market will resolve to the temperature range that contains the highest temperature recorded by NOAA at the '+re.escape(airport)+' in degrees Celsius on '+re.escape(exact_date)+r'\.',first) is not None,
        'noaa_primary_first_paragraph_mismatch')
    paragraph=re.search(r'(?:^|\n\n)The resolution source for this market will be information from NOAA, specifically the highest reading under the "Temp" column for all times on this day, available here: (https://[^\s]+)(?=\n\n|$)',description)
    require(paragraph is not None,'noaa_primary_source_paragraph_missing')
    url=paragraph.group(1);parsed=urlparse(url)
    require(parsed.scheme=='https' and parsed.hostname in {'weather.gov','www.weather.gov'} and parsed.port is None
        and parsed.username is None and parsed.password is None and not parsed.fragment
        and parsed.path=='/wrh/timeseries' and parsed.query=='site='+event['station']
        and parse_qs(parsed.query)=={'site':[event['station']]},'noaa_description_station_url_mismatch')
    urls=re.findall(r'https?://[^\s]+',description)
    require(urls==[url],'noaa_description_ambiguous_urls')
    # Preserve complete fallback/revision text. No fallback mention becomes
    # the primary, and event/market rule disagreement must remain a rejection.
    require(gamma.get('markets'),'noaa_description_markets_missing')
    for market in gamma['markets']:
        require(market.get('description')==description,'noaa_description_market_rule_mismatch')
        require(market.get('resolutionSource') in {None,'',url},'noaa_description_market_source_conflict')
    adapted=dict(gamma,resolutionSource=url)
    role=v2_source_role(adapted,event)
    require(role['primary_source_family']=='noaa_wrh_primary','noaa_description_primary_family')
    role.update(primary_url_binding='strict_noaa_primary_description_v3',
        original_resolution_source=gamma.get('resolutionSource'),
        original_description_sha256=hashlib.sha256(description.encode()).hexdigest(),
        derived_primary_url=url,description_only_adapter=True)
    return role
