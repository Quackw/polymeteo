"""One local paper collection cycle from existing files; no network or orders."""
import argparse
from copy import deepcopy
import fcntl
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.exact_boundary_final_probability_v2 import time
from core.exact_boundary_code_identity_v2 import verify_cohort_identity
from work.adapt_exact_boundary_atomic_v2 import adapt_archived_candidate
from work.exact_boundary_cohort_v2 import initialize, apply_event, report
from work.exact_boundary_observation_adapter_v2 import adapt_reached, adapt_exit_book
from work.exact_boundary_settlement_adapter_v2 import adapt_official_settlement
from work.exact_boundary_source_archive_v2 import capture_file, load_receipt, utc_now, source_read_cycle, decode_json
from work.run_exact_boundary_cohort_v2 import atomic_write


@source_read_cycle()
def collect_once(*, atomic_source, calibration_dir, gamma_dir, output_dir, activate=False, book_source=None):
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    archive = output / 'primary_archive'
    with (output / '.writer.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state_path = output / 'state.json'
        if activate and state_path.exists():
            raise ValueError('refusing to replace existing cohort')
        if not activate and not state_path.exists():
            raise ValueError('explicit initialization required')
        receipt = capture_file(atomic_source, archive)
        book_receipt = capture_file(book_source, archive) if book_source is not None else receipt
        _, raw = load_receipt(archive, receipt['source_sha256'])
        payload = decode_json(raw)
        now = utc_now()
        generated = time(payload.get('generated_at_utc'))
        if activate:
            if (payload.get('schema_version') != 'atomic_probability_passport_v1' or generated is None
                    or not 0 <= (time(now)-generated).total_seconds() <= 300):
                raise ValueError('fresh atomic source required for prospective activation')
            state = initialize(cohort_id='exact-boundary-final-v2-'+str(uuid4()), activated_at_utc=now)
        else:
            state = json.loads(state_path.read_text())
        verify_cohort_identity(state)
        previous_sha = state.get('collector_previous_atomic_sha256')
        summary = dict(source_sha256=receipt['source_sha256'], processed_at_utc=now,
                       book_source_sha256=book_receipt['source_sha256'],
                       source_generated_at_utc=payload.get('generated_at_utc'), adapter_observations=[])

        def consume(result, key, stage):
            nonlocal state
            summary['adapter_observations'].append(dict(opportunity_id=key, stage=stage,
                status=result['status'], reasons=result['reasons']))
            if result.get('event') is not None:
                state = apply_event(state, result['event'], now_utc=utc_now())

        # Official outcomes take precedence over newly inspected exit quotes.
        for key, position in list(state['positions'].items()):
            slug = position['entry'].get('event_slug')
            if isinstance(slug, str) and re.fullmatch(r'[a-zA-Z0-9_-]+', slug):
                path = Path(gamma_dir) / (slug+'.json')
                if path.is_file():
                    official = capture_file(path, archive)
                    consume(adapt_official_settlement(archive, official['source_sha256'],
                        opportunity_id=key, position=position), key, 'settlement')
            current_position = state['positions'][key]
            if current_position['official'] is None:
                consume(adapt_reached(archive, book_receipt['source_sha256'],
                    opportunity_id=key, position=current_position), key, 'reached')
                consume(adapt_exit_book(archive, book_receipt['source_sha256'],
                    opportunity_id=key, position=state['positions'][key]), key, 'exit_book')

        forecast_shas = []
        if book_source is not None:
            forecast_shas.append(receipt['source_sha256'])
        if previous_sha and previous_sha != receipt['source_sha256']:
            forecast_shas.append(previous_sha)
        for forecast_sha in forecast_shas:
            _, previous_raw = load_receipt(archive, forecast_sha)
            previous_payload = decode_json(previous_raw)
            for event in previous_payload.get('events', []):
                station, day = event.get('icao'), event.get('local_date')
                if not isinstance(station, str) or not re.fullmatch(r'[A-Z0-9]{3,5}', station) or not isinstance(day, str):
                    continue
                key = station+'|'+day
                if key in state['positions']:
                    continue
                calibration_path = Path(calibration_dir) / (station+'_forecast_error_memory.csv')
                if not calibration_path.is_file():
                    summary['adapter_observations'].append(dict(opportunity_id=key, stage='candidate',
                        status='OBSERVATION_ONLY', reasons=['LOCAL_CALIBRATION_SOURCE_MISSING']))
                    continue
                calibration = capture_file(calibration_path, archive)
                consume(adapt_archived_candidate(archive, forecast_sha256=forecast_sha,
                    book_sha256=book_receipt['source_sha256'], calibration_sha256=calibration['source_sha256'],
                    station=station, market_date=day), key, 'candidate')
        state['collector_previous_atomic_sha256'] = receipt['source_sha256']
        state['collector_latest'] = summary
        # Cursor, evidence events and positions share a single atomic commit.
        atomic_write(state_path, state)
        view = report(state)
        view['collector'] = deepcopy(summary)
        atomic_write(output / 'latest.json', view)
        return view


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--atomic-source', type=Path, required=True)
    parser.add_argument('--book-source', type=Path)
    parser.add_argument('--calibration-dir', type=Path, required=True)
    parser.add_argument('--gamma-dir', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--initialize', action='store_true')
    args = parser.parse_args()
    print(json.dumps(collect_once(atomic_source=args.atomic_source, calibration_dir=args.calibration_dir,
        gamma_dir=args.gamma_dir, output_dir=args.output_dir, activate=args.initialize,
        book_source=args.book_source), ensure_ascii=False))


if __name__ == '__main__':
    main()
