"""Retain weather fields from existing AWC/NWS responses without changing temperature authority."""
import math
import re


def number(v):
    if isinstance(v,bool):return None
    try:
        n=float(v)
        return n if math.isfinite(n) else None
    except (TypeError,ValueError):return None


def raw_fields(raw):
    if not isinstance(raw,str) or not re.search(r'\b[A-Z0-9]{4} \d{6}Z\b',raw):return {}
    # TREND and remarks are not current observed weather.
    primary=re.split(r'\b(?:TEMPO|BECMG|NOSIG|RMK)\b',raw)[0]
    tokens=primary.split()
    sky=[t for t in tokens if re.fullmatch(r'(?:FEW|SCT|BKN|OVC|VV)(?:\d{3}|///)(?:CB|TCU)?',t)]
    covers=[t[:3] for t in sky if not t.startswith('VV')]
    order=['FEW','SCT','BKN','OVC']
    cover=max(covers,key=order.index) if covers else ('CLR' if any(t in tokens for t in ['CAVOK','CLR','SKC','NSC','NCD']) else None)
    wx=[t for t in tokens if re.fullmatch(r'[+-]?(?:VC)?(?:(?:MI|PR|BC|DR|BL|SH|TS|FZ))?(?:DZ|RA|SN|SG|IC|PL|GR|GS|UP|BR|FG|FU|VA|DU|SA|HZ|PY|PO|SQ|FC|SS|DS)+',t)]
    return dict(cloud_cover_category=cover,cloud_layers=sky,phenomena=wx)


def awc_fields(item):
    r=raw_fields(item.get('rawOb') or item.get('raw_text'))
    r.update(dewpoint_c=number(item.get('dewp')),wind_speed_knots=number(item.get('wspd')),wind_gust_knots=number(item.get('wgst')),wind_direction_deg=number(item.get('wdir')))
    return r


def nws_fields(properties):
    def quantity(name,units):
        row=properties.get(name) or {};v=number(row.get('value'));factor=units.get(row.get('unitCode'))
        return v*factor if v is not None and factor is not None else None
    r=raw_fields(properties.get('rawMessage'))
    if not r:
        layers=properties.get('cloudLayers');codes=[v.get('amount') for v in layers if isinstance(v,dict)] if isinstance(layers,list) else []
        order=['CLR','SKC','FEW','SCT','BKN','OVC'];known=[c for c in codes if c in order]
        r['cloud_cover_category']=max(known,key=order.index) if known else None
        r['cloud_layers']=layers
        # Without a raw METAR, retain the provider's explicit observation list.
        wx=properties.get('presentWeather');r['phenomena']=[v.get('rawString') or v.get('weather') or str(v) for v in wx] if isinstance(wx,list) else None
    speed={'wmoUnit:km_h':1/1.852,'wmoUnit:m_s':3600/1852,'wmoUnit:kn':1}
    r.update(dewpoint_c=quantity('dewpoint',{'wmoUnit:degC':1}),relative_humidity_pct=quantity('relativeHumidity',{'wmoUnit:percent':1}),wind_speed_knots=quantity('windSpeed',speed),wind_gust_knots=quantity('windGust',speed),wind_direction_deg=quantity('windDirection',{'wmoUnit:degree_(angle)':1}))
    return r
