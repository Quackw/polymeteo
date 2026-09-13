"""Local paper runner: read existing server files, public outcomes, then collect."""
import argparse
from collections import Counter
import fcntl
import json
from pathlib import Path
import sys
import time as walltime

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exact_boundary_code_identity_v2 import verify_cohort_identity
from core.exact_boundary_final_probability_v2 import time
from work.collect_exact_boundary_v2 import collect_once
from work.exact_boundary_source_archive_v2 import utc_now
from work.exact_boundary_transport_v2 import mirror_server_snapshot, mirror_gamma_event
from work.run_exact_boundary_cohort_v2 import atomic_write


def refresh_once(output_dir, *, initialize=False):
    output = Path(output_dir); output.mkdir(parents=True, exist_ok=True)
    with (output / '.refresh.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state_path = output / 'state.json'
        state = json.loads(state_path.read_text()) if state_path.exists() else None
        if state is not None:
            verify_cohort_identity(state)
            if initialize:
                raise ValueError('cohort already exists; resume without initialize')
        elif not initialize:
            raise ValueError('explicit prospective initialization required')
        status = dict(started_at_utc=utc_now(), transport=[], errors=[], status='REFRESHING',
                      paper_only=True, orders_sent=False)
        mirror, archive, gamma = output / 'mirror', output / 'primary_archive', output / 'gamma_raw'
        for kind in ('atomic', 'books'):
            try:
                result = mirror_server_snapshot(kind, mirror_dir=mirror, archive=archive)
                status['transport'].append(dict(kind=kind, status=result['status'],
                    source_sha256=result['source_receipt']['source_sha256']))
            except (OSError, ValueError, TimeoutError) as exc:
                status['errors'].append(dict(stage=kind, error=type(exc).__name__))
            except Exception as exc:
                # Transport subprocess errors are scoped to this fetch; old
                # complete snapshots remain available for position closeout.
                import subprocess
                if not isinstance(exc, subprocess.SubprocessError):
                    raise
                status['errors'].append(dict(stage=kind, error=type(exc).__name__))
        gamma_clock_path = output / 'gamma_attempts.json'
        gamma_clocks = json.loads(gamma_clock_path.read_text()) if gamma_clock_path.exists() else {}
        for position in (state or {}).get('positions', {}).values():
            if position.get('official') is not None:
                continue
            slug = position['entry']['event_slug']
            now = utc_now(); previous = time(gamma_clocks.get(slug))
            if previous is not None and (time(now)-previous).total_seconds() < 300:
                continue
            gamma_clocks[slug] = now
            try:
                mirror_gamma_event(slug, mirror_dir=gamma, archive=archive)
            except (OSError, ValueError, TimeoutError) as exc:
                status['errors'].append(dict(stage='official', event_slug=slug, error=type(exc).__name__))
        atomic_write(gamma_clock_path, gamma_clocks)
        atomic_path, book_path = mirror / 'atomic.latest.json', mirror / 'books.latest.json'
        if not atomic_path.exists() or not book_path.exists():
            status['status'] = 'WAITING_FOR_COMPLETE_INITIAL_SOURCES'
        else:
            try:
                view = collect_once(atomic_source=atomic_path, book_source=book_path,
                    calibration_dir=ROOT / 'config/station_model_calibration_run_matched_v1',
                    gamma_dir=gamma, output_dir=output, activate=initialize)
            except ValueError as exc:
                if not initialize or str(exc) != 'fresh atomic source required for prospective activation':
                    raise
                status['status'] = 'WAITING_FOR_FRESH_INITIAL_FORECAST'
            else:
                status.update(status='COLLECTED', cohort_id=view['cohort_id'],
                    activation_boundary_utc=view['activation_boundary_utc'], entries=view['lanes']['HOLD']['entries'],
                    official_closed=view['independent_official_closed_station_days'],
                    adapter_reasons=dict(Counter(reason for observation in view['collector']['adapter_observations']
                                                 for reason in observation['reasons'])))
        status['finished_at_utc'] = utc_now()
        atomic_write(output / 'runtime_latest.json', status)
        return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--initialize', action='store_true')
    args = parser.parse_args()
    print(json.dumps(refresh_once(args.output_dir, initialize=args.initialize), ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
