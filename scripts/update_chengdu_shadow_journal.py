from pathlib import Path

from project_paths import BASE_DIR
from scripts.build_thin_base_onboarding_pack import JOURNAL_FIELDS

ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
CITY = "Chengdu"
ICAO = "ZUUU"
SETTLEMENT_SOURCE = "WU_WEB_THIN_BASE_CLOSEOUT_PROOF"
JOURNAL_JSONL_PATH = BASE_DIR / "data" / "chengdu" / "chengdu_shadow_journal.jsonl"
JOURNAL_CSV_PATH = ANALYSIS_DIR / "chengdu_shadow_journal.csv"
JOURNAL_REPORT_PATH = Path()
