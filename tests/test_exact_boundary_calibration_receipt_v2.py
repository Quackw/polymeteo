import hashlib

from core.exact_boundary_calibration_receipt_v2 import calibration_receipt


RAW = b'schema_version,icao,local_date,run_signature,official_available_at_utc,forecast_available_at_utc,actual_official_tmax_c,anchor_tmax_c,forecast_error_c\nstation_model_run_matched_calibration_v1,TEST,2026-08-01,r1,2026-08-02T12:00:00Z,2026-08-01T08:00:00Z,25,24,1\n'


def run(raw=RAW, day='2026-09-07'):
    return calibration_receipt(raw, dict(calibration_source_sha256=hashlib.sha256(RAW).hexdigest(),
        calibration_method='run_matched_all_time', calibration_sample_size=1,
        calibration_compatibility=dict(status='PROVEN', forecast_run_signature='r1', calibration_run_signature='r1')),
        station='TEST', market_date=day, computed_at_utc='2026-09-07T12:00:00Z')


def test_exact_final_training_target_and_chronology():
    assert run()['status'] == 'PROVEN'
    assert run()['training_cutoff_utc'] == '2026-08-02T12:00:00+00:00'


def test_hash_mismatch_and_same_day_training_are_rejected():
    assert run(RAW.replace(b',25,24,1', b',25,24,9'))['status'] == 'UNPROVEN'
    assert run(day='2026-08-01')['status'] == 'UNPROVEN'
