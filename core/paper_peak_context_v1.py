"""Bounded read-only access to existing hourly curves and bound observations."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import sqlite3


def read_context(directory, station, day):
    """Copy immutable curves by hash and history in one SQLite read transaction.

    This loads evidence only. The consumer must enforce as-of clocks, identity,
    freshness, forecast coverage and cooling; availability is not a peak verdict.
    """
    directory = Path(directory)
    try:
        with (directory/'latest.json').open('rb') as stream:
            raw = stream.read(2*1024*1024+1)
        if len(raw)>2*1024*1024:
            raise ValueError('CONTEXT_REPORT_TOO_LARGE')
        report=json.loads(raw)
        rows=[r for r in report.get('events',[]) if r.get('station')==station and r.get('local_date')==day]
        if len(rows)!=1:
            raise ValueError('CONTEXT_EVENT_NOT_UNIQUE')
        row=rows[0];models=row.get('models') or []
        if sorted(m.get('model','') for m in models)!=['gfs','icon']:
            raise ValueError('CONTEXT_MODELS_INCOMPLETE')
        with sqlite3.connect((directory/'evidence.sqlite').resolve().as_uri()+'?mode=ro',uri=True,timeout=.5) as db:
            db.execute('BEGIN')
            stored=db.execute('SELECT body FROM state WHERE id=1').fetchone()
            if not stored or len(stored[0])>4*1024*1024:
                raise ValueError('OBSERVATION_HISTORY_UNAVAILABLE')
            history=json.loads(stored[0]).get(station+'|'+day,[])
            if not isinstance(history,list) or len(history)>1000:
                raise ValueError('OBSERVATION_HISTORY_INVALID')
            curves=[]
            for model in models:
                identity=model.get('curve_sha256')
                blob=db.execute('SELECT body FROM curves WHERE sha=?',(identity,)).fetchone()
                if not blob or len(blob[0])>1024*1024:
                    raise ValueError('FORECAST_CURVE_UNAVAILABLE')
                with gzip.GzipFile(fileobj=io.BytesIO(blob[0])) as stream:
                    body=stream.read(1024*1024+1)
                if len(body)>1024*1024 or hashlib.sha256(body).hexdigest()!=identity:
                    raise ValueError('FORECAST_CURVE_HASH_MISMATCH')
                curve=json.loads(body)
                if (curve.get('station'),curve.get('local_date'),curve.get('model'))!=(station,day,model['model']):
                    raise ValueError('FORECAST_CURVE_IDENTITY_MISMATCH')
                curves.append(curve)
        return dict(status='EVIDENCE_LOADED',station=station,local_date=day,
            event_slug=row.get('event_slug'),history=history,forecasts=curves,
            source_report_sha256=hashlib.sha256(raw).hexdigest(),
            source_report_generated_at=report.get('generated_at_utc'),
            capture_generation_id=report.get('capture_generation_id'),
            post_peak_confirmed=False,calibration_validated=False)
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,EOFError):
        return dict(status='UNAVAILABLE',reason='PEAK_CONTEXT_UNAVAILABLE',station=station,
                    local_date=day,post_peak_confirmed=False,calibration_validated=False)
