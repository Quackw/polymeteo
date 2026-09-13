"""Observation/research coverage only. Never a paper or live admission list."""
from core.final_bucket_no_shadow_v1 import ZONES as ACTIVE_ZONES

CANDIDATE_ZONES = {
    'LFPB': 'Europe/Paris', 'CYYZ': 'America/Toronto',
    'MMMX': 'America/Mexico_City', 'FACT': 'Africa/Johannesburg',
    'ZGSZ': 'Asia/Shanghai', 'SBGR': 'America/Sao_Paulo',
    'LTAC': 'Europe/Istanbul',
}
ZONES = {**ACTIVE_ZONES, **CANDIDATE_ZONES}
CONTEXT_ZONES = {s: z for s, z in ZONES.items() if not s.startswith('K') and s != 'HKO'}
