"""Check the saved paper database's exact direct evidence against both local archives."""
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import tarfile

ROOT=Path(__file__).resolve().parents[2]
FOLDER=ROOT/'backups/server68-databases-20260913T174631Z'
ARCHIVES=[ROOT/'backups/verified-20260913T170134.789783Z/paper-evidence.tar',FOLDER/'additional-evidence.tar.gz']

def digest(data):return hashlib.sha256(data).hexdigest()

def main():
    receipt=json.loads((FOLDER/'receipt.json').read_text())
    row=next(r for r in receipt['databases'] if r['source'].endswith('/ten_city_paper_executor_v1/paper.sqlite'))
    db=sqlite3.connect(Path(row['restored']).as_uri()+'?mode=ro',uri=True)
    refs={}
    def walk(value):
        if isinstance(value,dict):
            if isinstance(value.get('path'),str) and value['path'].startswith('/opt/'):
                refs[json.dumps(value,sort_keys=True)]=value
            for child in value.values():walk(child)
        elif isinstance(value,list):
            for child in value:walk(child)
    for evidence,report in db.execute('select evidence,report from generations'):
        walk(json.loads(gzip.decompress(evidence)));walk(json.loads(report))
    db.close()
    wanted={r['path'] for r in refs.values()};hashes={};locations={}
    for path in ARCHIVES:
        with tarfile.open(path,'r:*') as archive:
            for member in archive:
                source='/'+member.name
                if not member.isfile() or source not in wanted:continue
                raw=archive.extractfile(member).read();body=gzip.decompress(raw)
                canonical=json.dumps(json.loads(body),ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
                hashes[source]=(digest(raw),digest(body),digest(canonical))
                locations[source]={'archive':str(path),'member':member.name,'gzip_sha256':digest(raw)}
    errors=[];verified=0;unchecked=[]
    for ref in refs.values():
        source=ref['path']
        if source not in hashes:errors.append({'path':source,'error':'MISSING'});continue
        raw,body,canonical=hashes[source];count=0;bad=False
        for key in ('gzip_sha256','content_sha256','canonical_snapshot_sha256','canonical_authority_sha256','sha256'):
            if key not in ref:continue
            count+=1;actual=raw if key=='gzip_sha256' else body if key=='content_sha256' else canonical
            if ref[key]!=actual:errors.append({'path':source,'error':'HASH_MISMATCH','field':key});bad=True
        if not count:unchecked.append(source)
        elif not bad:verified+=1
    result={'status':'VERIFIED' if refs and not errors and not unchecked else 'INCOMPLETE',
            'database_source':row['source'],'reference_objects':len(refs),'verified_objects':verified,
            'unique_paths':len(wanted),'errors':errors,'unchecked':unchecked,'network_used':False}
    (FOLDER/'paper-links-verification.json').write_text(json.dumps(result,indent=2))
    (FOLDER/'paper-links-storage-map.json').write_text(json.dumps(locations,indent=2))
    print(json.dumps(result,indent=2))
    raise SystemExit(result['status']!='VERIFIED')

if __name__=='__main__':main()
