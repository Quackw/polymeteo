"""Retain optional existing weather context before it can influence paper NO."""
from core.paper_peak_context_v1 import read_context
from core.paper_noaa_evidence_v1 import retain


def prepare(output, directory, events):
    if directory is None:return {}, {}, 'PEAK_CONTEXT_NOT_CONFIGURED'
    try:
        contexts={}
        for event in events:
            station=event.get('icao');day=event.get('local_date');key=str(station)+'|'+str(day)
            if key in contexts:continue
            contexts[key]=read_context(directory,station,day)
        cache={k:{'receipt':dict(v,schema_version='paper_peak_raw_context_v1')}
               for k,v in contexts.items() if v.get('status')=='EVIDENCE_LOADED'}
        refs=retain(output,cache,cache.keys(),directory_name='peak_context_evidence')
        return contexts,refs,'RETAINED' if refs else 'NO_PEAK_CONTEXT_RECEIPTS'
    except (OSError,ValueError,TypeError,KeyError,AttributeError,EOFError):
        # Optional context failures must not abort management of old positions.
        return {}, {}, 'PEAK_EVIDENCE_UNAVAILABLE'
