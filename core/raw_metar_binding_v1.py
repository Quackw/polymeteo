"""Bind raw METAR identity, native observation clock and temperature together."""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


def bind(payload, *, observation_id, received_at, station, day, timezone_name, cutoff):
    try:
        def utc(value):
            t=datetime.fromisoformat(value.replace('Z','+00:00'))
            if t.tzinfo is None:raise ValueError('timezone')
            return t.astimezone(timezone.utc)
        raw=' '.join((payload.get('raw') or payload.get('_source_raw') or '').split())
        for prefix in ('METAR ','SPECI '):
            if raw.startswith(prefix):raw=raw[len(prefix):];break
        if hashlib.sha256(json.dumps({'raw':raw},ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()!=observation_id:raise ValueError('identity')
        m=re.match(r'([A-Z0-9]{4})\s+(\d{2})(\d{2})(\d{2})Z\b',raw)
        if not m or m[1]!=station:raise ValueError('station')
        received=utc(received_at);end=utc(cutoff)
        options=[]
        for delta in range(-32,2):
            d=(received+timedelta(days=delta)).date()
            if d.day==int(m[2]):
                t=datetime(d.year,d.month,d.day,int(m[3]),int(m[4]),tzinfo=timezone.utc)
                if t<=received and received-t<=timedelta(hours=36):options.append(t)
        if len(options)!=1:raise ValueError('observation_clock')
        observed=options[0]
        if received>end or observed.astimezone(ZoneInfo(timezone_name)).date().isoformat()!=day:raise ValueError('day_or_receipt')
        precise=re.search(r'\bT([01])(\d{3})([01])(\d{3})\b',raw)
        coarse=re.search(r'\s(M?\d{2})/(M?\d{2}|//)(?:\s|$)',raw)
        if precise:value=(-1 if precise[1]=='1' else 1)*int(precise[2])/10
        elif coarse:value=float(coarse[1].replace('M','-'))
        else:raise ValueError('temperature')
        return dict(status='PROVEN',station=station,local_date=day,temperature_c=value,
            observed_at=observed.isoformat(),received_at=received.isoformat(),observation_id=observation_id,
            source=payload.get('source'),precision='T_GROUP' if precise else 'WHOLE_C',settlement_authorized=False)
    except (ValueError,TypeError,AttributeError):
        return dict(status='NO_EVIDENCE',reason='raw_metar_binding_invalid')
