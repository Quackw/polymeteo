"""Freeze the local executable calculation and adapter sources for a cohort."""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    'core/exact_boundary_code_identity_v2.py',
    'core/exact_boundary_final_probability_v2.py',
    'core/exact_boundary_calibration_receipt_v2.py',
    'core/degree_transition_shadow_contract.py',
    'work/build_polymeteo_exact_local_v1.py',
    'work/exact_boundary_candidate_v2.py',
    'work/exact_boundary_cohort_v2.py',
    'work/run_exact_boundary_cohort_v2.py',
    'work/exact_boundary_source_archive_v2.py',
    'work/adapt_exact_boundary_atomic_v2.py',
    'work/exact_boundary_observation_adapter_v2.py',
    'work/exact_boundary_settlement_adapter_v2.py',
    'work/collect_exact_boundary_v2.py',
    'work/exact_boundary_transport_v2.py',
    'work/exact_boundary_raw_books_v2.py',
    'work/refresh_exact_boundary_v2.py',
)


def current_identity():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


PROCESS_IDENTITY = current_identity()


def checked_identity():
    current = current_identity()
    if current != PROCESS_IDENTITY:
        raise ValueError('calculation source changed since process import; restart required')
    return current


def verify_cohort_identity(state):
    if state.get('code_identity') != checked_identity():
        raise ValueError('frozen cohort code differs; do not mix cohort versions')
