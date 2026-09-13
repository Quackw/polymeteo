"""Exercise restored indexes with the production-matching append helper, only on Mac."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[2]
FOLDER=ROOT/'backups/server68-journals-20260913T182300Z'
spec=importlib.util.spec_from_file_location('append_helper',ROOT/'core/indexed_jsonl_append_v1.py')
helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
receipt=json.loads((FOLDER/'receipt.json').read_text())
mapping={r['source']:FOLDER/'restored'/str(i) for i,r in enumerate(receipt['manifest']['files'])}
drill=FOLDER/'restore-drill';drill.mkdir(mode=0o700)
results=[]
for pair in receipt['manifest']['pairs']:
    journal=drill/Path(pair['journal']).name
    shutil.copyfile(mapping[pair['journal']],journal)
    shutil.copyfile(mapping[pair['index']],Path(str(journal)+'.append.sqlite'))
    source=drill/(journal.name+'.duplicate-input')
    with journal.open('rb') as stream:source.write_bytes(stream.readline())
    before=helper.signature(journal)[2]
    with journal.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
    counts=[helper.append_unique(source,journal),helper.append_unique(source,journal)]
    with journal.open('rb') as stream:after=hashlib.file_digest(stream,'sha256').hexdigest()
    if counts!=[0,0] or digest!=after or journal.stat().st_size!=before:raise ValueError('RESTORE_DUPLICATED_OR_CHANGED_JOURNAL')
    results.append({'journal':pair['journal'],'appended_counts':counts,'journal_unchanged':True})
result={'status':'VERIFIED_RESTORE_DEDUP','pairs':results,'production_written':False}
(FOLDER/'restore-drill.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
