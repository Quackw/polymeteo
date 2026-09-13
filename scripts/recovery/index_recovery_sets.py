"""Build a portable top-level manifest of the approved local recovery sets."""
import hashlib
import json
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[2]
SETS=('version-preservation-20260913','verified-20260913T170134.789783Z',
      'server68-databases-20260913T174631Z','server68-databases-20260913T175320Z',
      'server68-journals-20260913T182300Z')
helper=ROOT/'core/indexed_jsonl_append_v1.py'
shutil.copyfile(helper,ROOT/'backups'/SETS[-1]/helper.name)
for filename in ('verify68_databases.py','verify68_paper_links.py','drill68_journal_restore.py'):
    shutil.copyfile(ROOT/'scripts/recovery'/filename,ROOT/'backups'/SETS[-1]/filename)
rows=[]
for name in SETS:
    for file in sorted((ROOT/'backups'/name).iterdir()):
        if not file.is_file():continue
        if file.suffix=='.partial':raise ValueError('INCOMPLETE_FILE')
        with file.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
        rows.append({'path':str(file.relative_to(ROOT/'backups')),'bytes':file.stat().st_size,'sha256':digest})
result={'storage_choice':'Mac only, explicitly selected by user','files':rows,
        'derived_restored_directories_excluded':True,'total_bytes':sum(r['bytes'] for r in rows)}
(ROOT/'backups/RECOVERY_INDEX.json').write_text(json.dumps(result,indent=2))
print(json.dumps({'files':len(rows),'bytes':result['total_bytes'],'manifest':'backups/RECOVERY_INDEX.json'}))
