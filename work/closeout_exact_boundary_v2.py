"""Close existing Exact positions only; hold the entry runner lock while watching."""
import argparse
import fcntl
import json
from pathlib import Path
import sys
import time as walltime

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exact_boundary_code_identity_v2 import verify_cohort_identity
from work.exact_boundary_cohort_v2 import apply_event, report
from work.exact_boundary_settlement_adapter_v2 import adapt_official_settlement
from work.exact_boundary_transport_v2 import mirror_gamma_event
from work.exact_boundary_source_archive_v2 import utc_now
from work.run_exact_boundary_cohort_v2 import atomic_write


def closeout_once(output):
    output = Path(output)
    with (output / '.writer.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads((output / 'state.json').read_text())
        verify_cohort_identity(state)
        original_keys = set(state['positions'])
        observations = []
        for key, position in list(state['positions'].items()):
            if position.get('official') is not None:
                continue
            try:
                source = mirror_gamma_event(position['entry']['event_slug'],
                    mirror_dir=output/'gamma_raw', archive=output/'primary_archive')
                result = adapt_official_settlement(output/'primary_archive', source['source_receipt']['source_sha256'],
                    opportunity_id=key, position=position)
                observations.append(dict(opportunity_id=key, status=result['status'], reasons=result['reasons']))
                if result['event'] is not None:
                    if result['event']['kind'] != 'settlement':
                        raise ValueError('closeout accepts only settlement events')
                    state = apply_event(state, result['event'], now_utc=utc_now())
            except (OSError, ValueError) as exc:
                observations.append(dict(opportunity_id=key, status='RETRY_LATER', error=str(exc)))
        if set(state['positions']) != original_keys:
            raise ValueError('closeout changed entry population')
        atomic_write(output/'state.json', state)
        summary = report(state)
        summary.update(operating_mode='CLOSEOUT_ONLY', tp_monitoring_complete=False,
            tp_limitations='Observation gap after 2026-09-07T10:47:48Z; closeout mode observes official outcomes only.')
        atomic_write(output/'latest.json', summary)
        status = dict(finished_at_utc=utc_now(), operating_mode='CLOSEOUT_ONLY',
            entries=len(original_keys), official_closed=summary['independent_official_closed_station_days'],
            pending_official=sum(p.get('official') is None for p in state['positions'].values()),
            observations=observations, orders_sent=False, intake_enabled=False)
        atomic_write(output/'closeout_runtime_latest.json', status)
        return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--watch', action='store_true')
    args = parser.parse_args()
    # The old entry runner needs these same locks. Holding them throughout
    # the watcher lifetime prevents it from restarting concurrently.
    with (args.output_dir/'.runtime_process.lock').open('a') as process_lock, (args.output_dir/'.refresh.lock').open('a') as entry_lock:
        fcntl.flock(process_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(entry_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            result = closeout_once(args.output_dir)
            print(json.dumps(result, ensure_ascii=False), flush=True)
            if not args.watch or result['pending_official'] == 0:
                break
            walltime.sleep(30 if any(r['status']=='RETRY_LATER' for r in result['observations']) else 300)


if __name__ == '__main__':
    main()
