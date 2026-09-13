"""Stream a read-only recorder copy into first-seen local-hour training rows."""
import argparse,gzip,hashlib,json,sqlite3
from collections import Counter
from pathlib import Path
from work.build_ten_city_training_table_v1 import build
from work.record_ten_city_weather_validation_v2 import ZONES


def export(database,out,selection="first_seen"):
    if selection not in ("first_seen","first_usable"): raise ValueError("INVALID_SELECTION")
    out.mkdir(parents=True,exist_ok=False);seen=set();skipped=Counter();counts=Counter();eligible=Counter();issues=Counter();dates={s:set() for s in ZONES}
    with sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True) as db:
        db.execute('PRAGMA query_only=ON');db.execute('BEGIN')
        latest={};received={}
        for at,blob in db.execute('SELECT received,body FROM outcomes ORDER BY received'):
            for key,p in json.loads(gzip.decompress(blob)).items():latest[key]=p;received[key]=at
        asof=db.execute('SELECT max(received) FROM outcomes').fetchone()[0]
        if not asof:raise ValueError('OUTCOMES_MISSING')
        outcome=dict(received=asof,passports=latest)
        with (out/'training_rows.jsonl').open('w') as stream:
            for blob, in db.execute('SELECT body FROM captures ORDER BY received,id'):
                capture=json.loads(gzip.decompress(blob))
                for row in build(dict(captures=[capture],outcomes=[outcome])):
                    key=row['station'],row['day'],row['hour']
                    if key in seen:continue
                    if selection=='first_usable' and (any(i!='TARGET_FAMILY_MISMATCH' for i in row['issues']) or not row['predictions']):
                        skipped[row['station']]+=1;continue
                    seen.add(key);counts[row['station']]+=1;issues.update(row['issues'])
                    if row['target']:
                        row['target']['archived_received_at_utc']=received.get(row['station']+'|'+row['day'])
                    if row['training_eligible']:eligible[row['station']]+=1;dates[row['station']].add(row['day'])
                    from core.ten_city_heating_targets_v1 import derive
                    row['derived_targets']=derive(row)
                    row['cohort']=selection
                    stream.write(json.dumps(row,allow_nan=False)+'\n')
    report=dict(schema_version='ten_city_training_snapshot_export_v1',rows=sum(counts.values()),
        cities=[dict(station=s,rows=counts[s],eligible=eligible[s],eligible_dates=sorted(dates[s])) for s in ZONES],
        issues=dict(issues),heldout_validation=False,weights_deployed=False,
        source_database_sha256=hashlib.file_digest(database.open('rb'),'sha256').hexdigest(),
        target='saved_finalized_source_temperature_not_automatic_market_payout',
        selection=selection,skipped_unusable_snapshots=dict(skipped))
    (out/'latest.json').write_text(json.dumps(report,indent=2)+'\n');return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--database',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--selection',choices=['first_seen','first_usable'],default='first_seen')
    a=p.parse_args();print(json.dumps(export(a.database,a.output,a.selection)))
