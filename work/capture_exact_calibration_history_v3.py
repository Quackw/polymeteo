"""Local evidence-only collection of existing server files; never creates entries."""
import argparse
from datetime import datetime, timedelta, timezone
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0,str(ROOT))
from work.exact_boundary_source_archive_v2 import capture_file
from work.run_exact_boundary_cohort_v2 import atomic_write

SOURCES={
    'forecast':'outputs/atomic_probability_passport/latest.json',
    'rules':'outputs/settlement_source_identity_runtime_v1/latest.json',
    'closeouts':'outputs/official_weather_closeouts/latest.json',
}
MAX_SOURCE_BYTES=32*1024*1024
MAX_ARCHIVE_BYTES=2*1024**3
INTERVAL_SECONDS=600


def now():
    return datetime.now(timezone.utc)


def identity():
    names=('work/capture_exact_calibration_history_v3.py','work/exact_boundary_source_archive_v2.py',
           'work/run_exact_boundary_cohort_v2.py','config/runtime_hosts.json')
    return {n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in names}


def pull(kind,path):
    registry=json.loads((ROOT/'config/runtime_hosts.json').read_text())
    host=registry['targets']['server68']
    if host['role']!='weather_hunt_runtime':
        raise ValueError('wrong runtime role')
    origin=f"{host['ssh_user']}@{host['ssh_host']}:{host['runtime_path']}/{SOURCES[kind]}"
    subprocess.run(['scp','-q','-C','-o','BatchMode=yes','-o','ConnectTimeout=10',origin,str(path)],
                   timeout=45,check=True,capture_output=True)
    return origin


def collect_once(output,fetcher=pull):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    state_path=output/'state.json'
    if state_path.exists():
        state=json.loads(state_path.read_text())
        if state['code_identity']!=identity():
            raise ValueError('collector changed: retain old dataset and start a new version')
    else:
        started=now()
        state=dict(schema_version='exact_calibration_history_v3',dataset_id=str(uuid4()),
            activation_boundary_utc=started.isoformat(),stop_at_utc=(started+timedelta(days=7)).isoformat(),
            code_identity=identity(),cycles=[],entry_authorized=False,orders_sent=False)
        atomic_write(state_path,state)
    archive=output/'primary_archive'
    size=sum(p.stat().st_size for p in (archive/'blobs').glob('*'))
    if now()>=datetime.fromisoformat(state['stop_at_utc']) or size+len(SOURCES)*MAX_SOURCE_BYTES>=MAX_ARCHIVE_BYTES:
        result=dict(status='COLLECTION_LIMIT_REACHED',dataset_id=state['dataset_id'],archive_bytes=size,
                    entry_authorized=False,finished_at_utc=now().isoformat())
        atomic_write(output/'latest.json',result)
        return result
    cycle=dict(started_at_utc=now().isoformat(),sources={},errors=[])
    for kind in SOURCES:
        incoming=output/('.'+kind+'.'+str(uuid4())+'.incoming')
        try:
            origin=fetcher(kind,incoming)
            if incoming.stat().st_size>MAX_SOURCE_BYTES:
                raise ValueError('source size limit')
            payload=json.loads(incoming.read_bytes())
            if not isinstance(payload,dict):
                raise ValueError('source is not an object')
            if kind=='forecast' and (payload.get('schema_version')!='atomic_probability_passport_v1'
                                      or not isinstance(payload.get('events'),list)):
                raise ValueError('forecast schema mismatch')
            if kind=='rules' and not isinstance(payload.get('rows'),list):
                raise ValueError('rules schema mismatch')
            if kind=='closeouts' and not isinstance(payload.get('passports'),dict):
                raise ValueError('closeout schema mismatch')
            receipt=capture_file(incoming,archive)
            generated=payload.get('generated_at_utc')
            try:
                clock=datetime.fromisoformat(generated.replace('Z','+00:00'))
                fresh=(clock.tzinfo is not None and datetime.fromisoformat(state['activation_boundary_utc'])<=clock<=now()
                       and (now()-clock).total_seconds()<=INTERVAL_SECONDS)
            except (AttributeError,TypeError,ValueError):
                fresh=False
            cycle['sources'][kind]=dict(origin=origin,source_receipt=receipt,
                generated_at_utc=generated,fresh_post_activation_generation=fresh,
                schema_version=payload.get('schema_version'))
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            cycle['errors'].append(dict(kind=kind,error=type(exc).__name__,detail=str(exc)[:160]))
        finally:
            incoming.unlink(missing_ok=True)
    cycle['finished_at_utc']=now().isoformat()
    state['cycles'].append(cycle)
    atomic_write(state_path,state)
    result=dict(status='CAPTURED' if not cycle['errors'] else 'PARTIAL_CAPTURE',dataset_id=state['dataset_id'],
        cycles=len(state['cycles']),sources=list(cycle['sources']),errors=cycle['errors'],
        forecast_fresh_post_activation=cycle['sources'].get('forecast',{}).get('fresh_post_activation_generation',False),
        finished_at_utc=cycle['finished_at_utc'],entry_authorized=False,orders_sent=False,
        scope='Unjoined evidence snapshots; no probability quality, primary-source alignment or profitability claim.')
    atomic_write(output/'latest.json',result)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--watch',action='store_true')
    args=parser.parse_args();args.output_dir.mkdir(parents=True,exist_ok=True)
    with (args.output_dir/'.collector.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        while True:
            result=collect_once(args.output_dir)
            print(json.dumps(result),flush=True)
            if not args.watch or result['status']=='COLLECTION_LIMIT_REACHED':
                break
            time.sleep(INTERVAL_SECONDS)


if __name__=='__main__':
    main()
