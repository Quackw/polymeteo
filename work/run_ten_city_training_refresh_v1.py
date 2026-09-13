"""Bounded hourly preparation from a read-only SQLite backup, isolated outputs."""
import argparse,datetime,fcntl,hashlib,json,sqlite3,tempfile,time
from pathlib import Path
from work.export_ten_city_training_snapshot_v1 import export
from work.add_sampled_heating_targets_v1 import run as targets


def refresh(source,output):
 output.mkdir(parents=True,exist_ok=True);started=time.monotonic()
 with (output/'run.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  if source.stat().st_size>128*1024*1024:raise ValueError('SOURCE_SIZE_CAP')
  if sum(p.stat().st_size for p in output.rglob('*') if p.is_file())>256*1024*1024:raise ValueError('OUTPUT_SIZE_CAP')
  with tempfile.TemporaryDirectory(prefix='training-',dir=output) as td:
   backup=Path(td)/'source.sqlite'
   def progress(status,remaining,total):
    if time.monotonic()-started>120:raise TimeoutError('BACKUP_BUDGET')
   with sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True,timeout=2) as src:
    with sqlite3.connect(backup) as dst:src.backup(dst,pages=128,progress=progress,sleep=.02)
   code={str(p.relative_to(Path(__file__).parents[1])):hashlib.sha256(p.read_bytes()).hexdigest()
         for base in ('core','work') for p in (Path(__file__).parents[1]/base).glob('*.py')}
   key=hashlib.sha256((hashlib.file_digest(backup.open('rb'),'sha256').hexdigest()+json.dumps(code,sort_keys=True)).encode()).hexdigest()
   runpath=output/key
   if runpath.exists():return json.loads((runpath/'receipt.json').read_text())
   prepared=Path(td)/'prepared';report=export(backup,prepared,'first_usable')
   heating=targets(backup,prepared/'training_rows.jsonl',prepared/'heating_rows.jsonl')
   coverage=0
   for line in (prepared/'heating_rows.jsonl').open():
    if json.loads(line)['sampled_heating_target'].get('sampled_window_coverage_pass'):coverage+=1
   report.update(heating=heating,coverage_pass_rows=coverage,generated_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
     elapsed_seconds=time.monotonic()-started,production_model_changed=False,calibration_promoted=False,
     code_sha256=hashlib.sha256(json.dumps(code,sort_keys=True).encode()).hexdigest(),artifact_directory=str(runpath))
   (prepared/'receipt.json').write_text(json.dumps(report,indent=2)+'\n');prepared.rename(runpath)
   tmp=output/'latest.tmp';tmp.write_text(json.dumps(report,indent=2)+'\n');tmp.replace(output/'latest.json')
   return report

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
 a=p.parse_args();r=refresh(a.source,a.output);print(json.dumps({k:r[k] for k in ('rows','coverage_pass_rows','elapsed_seconds','calibration_promoted')}))
