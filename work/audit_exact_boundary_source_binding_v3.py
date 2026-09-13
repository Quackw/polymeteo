"""Trace entry source contracts from verified frozen books, without network."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from work.exact_boundary_source_archive_v2 import load_receipt
from core.exact_boundary_floor_consistency_v3 import assess_entry_basis


def audit():
    root = ROOT / 'outputs/exact_boundary_final_v2'
    raw = (root / 'state.json').read_bytes()
    state = json.loads(raw)
    grouped = defaultdict(list)
    for key, position in state['positions'].items():
        grouped[position['entry']['book_source_sha256']].append((key, position))
    rows = []
    source_events = {e['event_id']: e for e in state['events']}
    forecasts = {}
    for sha, positions in grouped.items():
        _, book_bytes = load_receipt(root / 'primary_archive', sha)
        book = json.loads(book_bytes)
        for key, position in positions:
            entry = position['entry']
            matches = [r for r in book['rows'] if r.get('token_id') == entry['token_id'] and r.get('side') == 'YES'
                       and r.get('condition_id') == entry['condition_id'] and r.get('event_slug') == entry['event_slug']
                       and r.get('icao') == entry['station'] and r.get('local_date') == entry['local_date']]
            if len(matches) != 1:
                raise ValueError(f'{key}: frozen entry row is not unique')
            match = matches[0]
            contract = match.get('event_source_contract') or {}
            forecast_sha = source_events[position['source_event_id']]['evidence']['probability_receipt']['source_sha256']
            if forecast_sha not in forecasts:
                _, forecast_bytes = load_receipt(root / 'primary_archive', forecast_sha)
                forecasts[forecast_sha] = json.loads(forecast_bytes)['events']
            original = next(e for e in forecasts[forecast_sha] if e['icao'] == entry['station'] and e['local_date'] == entry['local_date'])
            basis = assess_entry_basis(original, match, position['entered_at_utc'])
            primary = contract.get('polymarket_resolution_family')
            configured = contract.get('configured_source_family')
            rows.append(dict(opportunity_id=key, book_source_sha256=sha,
                condition_id=entry['condition_id'], token_id=entry['token_id'],
                forecast_source_sha256=forecast_sha, basis_check=basis,
                primary_family=primary, configured_family=configured,
                primary_differs_from_approved_wu=primary != 'WU',
                configured_family_drift=primary != configured,
                row_match_status=match.get('event_source_contract_match_status'),
                contract_status=contract.get('settlement_identity_status'),
                contract_fetched_at_utc=contract.get('contract_fetched_at_utc'),
                warnings=contract.get('warnings'), resolution_source_url=contract.get('resolution_source_url'),
                rule_excerpt=contract.get('rule_excerpt'),
                entry_authorized=False))
    result = dict(created_at_utc=datetime.now(timezone.utc).isoformat(),
        cohort_id=state['cohort_id'], state_sha256=hashlib.sha256(raw).hexdigest(),
        summary=dict(entries=len(rows), primary_families=dict(Counter(r['primary_family'] for r in rows)),
            primary_differs_from_approved_wu=sum(r['primary_differs_from_approved_wu'] for r in rows),
            configured_family_drift=sum(r['configured_family_drift'] for r in rows),
            inconsistent_basis=sum(r['basis_check']['status'] == 'INCONSISTENT' for r in rows)),
        scope='Retained at-entry source contracts. A MATCH label is not primary-source proof; WU fallback activation is not established.', rows=rows)
    target = ROOT / 'outputs/exact_boundary_repair_v2/source_binding_audit_v3.json'
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps(result['summary'], indent=2))
    for row in rows:
        print(row['opportunity_id'], row['primary_family'], row['configured_family'], row['row_match_status'])


if __name__ == '__main__':
    audit()
