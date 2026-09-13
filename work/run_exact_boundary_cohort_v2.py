"""Single local ledger writer. Input must come from a verified producer adapter."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from work.exact_boundary_cohort_v2 import apply_event, initialize, report


def atomic_write(path, value):
    tmp = path.with_name('.' + path.name + '.' + str(uuid4()) + '.tmp')
    try:
        with tmp.open('x') as handle:
            json.dump(value, handle, indent=2, ensure_ascii=False, allow_nan=False)
            handle.write('\n'); handle.flush(); os.fsync(handle.fileno())
        os.replace(tmp, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if tmp.exists():
            tmp.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--initialize', action='store_true')
    mode.add_argument('--events', type=Path)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with (args.output_dir / '.writer.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = args.output_dir / 'state.json'
        now = datetime.now(timezone.utc).isoformat()
        if args.initialize:
            if path.exists():
                raise ValueError('refusing to replace existing cohort')
            state = initialize(cohort_id='exact-boundary-final-v2-' + str(uuid4()), activated_at_utc=now)
        else:
            state = json.loads(path.read_text())
            events = json.loads(args.events.read_text())
            if not isinstance(events, list):
                raise ValueError('expected JSON event array')
            for event in events:
                state = apply_event(state, event, now_utc=now)
        # Events and positions commit in the same file. latest is only a view.
        atomic_write(path, state)
        summary = report(state)
        atomic_write(args.output_dir / 'latest.json', summary)
        print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
