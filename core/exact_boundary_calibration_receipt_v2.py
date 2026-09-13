"""Verify the retained run-matched calibration file before declaring its target."""
import csv
import hashlib
import io
import math
from datetime import date

from core.exact_boundary_final_probability_v2 import FINAL_TARGET, time


def calibration_receipt(raw, model, *, station, market_date, computed_at_utc):
    sha = hashlib.sha256(raw).hexdigest()
    compatibility = model.get('calibration_compatibility') or {}
    signature = compatibility.get('forecast_run_signature')
    reasons = []
    if (sha != model.get('calibration_source_sha256') or compatibility.get('status') != 'PROVEN'
            or not signature or signature != compatibility.get('calibration_run_signature')
            or model.get('calibration_method') != 'run_matched_all_time'):
        reasons.append('CALIBRATION_HASH_OR_RUN_MISMATCH')
    try:
        rows = list(csv.DictReader(io.StringIO(raw.decode('utf-8'))))
        target_date = date.fromisoformat(market_date)
        computed = time(computed_at_utc)
        selected = [r for r in rows if r.get('run_signature') == signature and r.get('icao') == station]
        valid = bool(selected) and computed is not None
        clocks, days = [], []
        for r in selected:
            day = date.fromisoformat(r['local_date'])
            official, forecast = time(r['official_available_at_utc']), time(r['forecast_available_at_utc'])
            valid = valid and r['schema_version'] == 'station_model_run_matched_calibration_v1'
            valid = valid and day < target_date and official is not None and forecast is not None
            valid = valid and official <= computed and forecast <= computed
            # The error target must be official final Tmax, not a crossed degree.
            actual, anchor, error = (float(r[k]) for k in ('actual_official_tmax_c', 'anchor_tmax_c', 'forecast_error_c'))
            valid = valid and all(math.isfinite(x) for x in (actual, anchor, error)) and abs(actual-anchor-error) < 1e-4
            clocks.extend([official, forecast]); days.append(day)
        valid = valid and len(selected) == model.get('calibration_sample_size') and len(set(days)) == len(days)
        if not valid:
            reasons.append('CALIBRATION_TRAINING_EVIDENCE_INVALID')
    except (ValueError, KeyError, UnicodeError, TypeError):
        reasons.append('CALIBRATION_TRAINING_EVIDENCE_INVALID')
        clocks, selected, valid = [], [], False
    return dict(status='PROVEN' if not reasons else 'UNPROVEN', prediction_target=FINAL_TARGET,
                run_signature=signature, source_sha256=sha, sample_size=len(selected),
                training_cutoff_utc=max(clocks).isoformat() if valid and clocks else None,
                reasons=sorted(set(reasons)),
                scope='Training target, run identity and chronology only; not proof of profitability or calibration accuracy.')
