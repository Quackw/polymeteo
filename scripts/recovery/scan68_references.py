"""Offline direct path inventory; conservative candidate detection, no source reads."""
import argparse
import collections
import gzip
import json
from pathlib import Path
import re
import sqlite3

PATTERN=re.compile(rb'/opt/weather-hunt/[A-Za-z0-9_./:+@=-]+')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('directory',type=Path);args=parser.parse_args()
    folder=args.directory.resolve();receipt=json.loads((folder/'receipt.json').read_text())
    refs={};stats=[];oversize=0
    for item in receipt['databases']:
        db=sqlite3.connect(Path(item['restored']).as_uri()+'?mode=ro',uri=True)
        hits=0;rows=0
        for table in item['tables']:
            quoted='"'+table.replace('"','""')+'"'
            for row in db.execute('select * from '+quoted):
                rows+=1
                for value in row:
                    if isinstance(value,str):value=value.encode()
                    if not isinstance(value,bytes):continue
                    if value.startswith(b'\x1f\x8b'):
                        import io
                        with gzip.GzipFile(fileobj=io.BytesIO(value)) as stream:value=stream.read(32*1024**2+1)
                        if len(value)>32*1024**2:oversize+=1;continue
                    for match in PATTERN.findall(value):
                        path=match.decode()
                        if Path(path).suffix not in ('.gz','.json','.jsonl','.sqlite','.csv','.parquet','.npz'):continue
                        hits+=1
                        if path not in refs:refs[path]={'count':0,'databases':set()}
                        refs[path]['count']+=1;refs[path]['databases'].add(item['source'])
        db.close();stats.append({'source':item['source'],'rows':rows,'path_mentions':hits})
        print('SCANNED '+str(len(stats))+'/'+str(len(receipt['databases'])),flush=True)
    result={'method':'absolute path mentions in plain text and gzip fields; candidates, not proof of dependency',
            'oversize_fields_skipped':oversize,'databases':stats,
            'references':{p:{'count':r['count'],'databases':sorted(r['databases'])} for p,r in refs.items()}}
    (folder/'external-path-candidates.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({'paths':len(refs),'oversize_fields_skipped':oversize}))

if __name__=='__main__':main()
