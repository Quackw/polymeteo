"""Audit all frozen entries without modifying the stopped cohort or sources."""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from core.exact_boundary_floor_consistency_v3 import assess_floor
from work.exact_boundary_source_archive_v2 import source_read_cycle, load_receipt, decode_json


def audit():
    output = ROOT / 'outputs/exact_boundary_final_v2'
    raw = (output / 'state.json').read_bytes()
    state = json.loads(raw)
    events = {e['event_id']: e for e in state['events']}
    rows = []
    with source_read_cycle():
        for key, pos in state['positions'].items():
            sha = events[pos['source_event_id']]['evidence']['probability_receipt']['source_sha256']
            _, source = load_receipt(output / 'primary_archive', sha)
            event = next(e for e in decode_json(source)['events'] if e['icao'] == pos['entry']['station'] and e['local_date'] == pos['entry']['local_date'])
            row = {'opportunity_id': key, 'forecast_source_sha256': sha,
                   'entered_at_utc': pos['entered_at_utc'],
                   'check': assess_floor(event, pos['entered_at_utc'])}
            if pos.get('official'):
                _, official = load_receipt(output / 'primary_archive', pos['official']['source_sha256'])
                markets = decode_json(official)[0]['markets']
                matched = [m for m in markets if m.get('conditionId') == pos['entry'].get('condition_id')]
                row['official_source_sha256'] = pos['official']['source_sha256']
                row['resolution_description'] = matched[0].get('description') if len(matched) == 1 else None
            rows.append(row)
    result = {'created_at_utc': datetime.now(timezone.utc).isoformat(),
              'cohort_id': state['cohort_id'], 'state_sha256': hashlib.sha256(raw).hexdigest(),
              'entries': len(rows), 'inconsistent': sum(r['check']['status'] == 'INCONSISTENT' for r in rows),
              'rows': rows, 'entry_intake_enabled': False}
    target = ROOT / 'outputs/exact_boundary_repair_v2/floor_consistency_audit_v3.json'
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps({k: v for k, v in result.items() if k != 'rows'}, indent=2))
    for row in rows:
        print(row['opportunity_id'], row['check']['reasons'])


if __name__ == '__main__':
    audit()
