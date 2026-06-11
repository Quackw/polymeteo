from __future__ import annotations

import csv
import sys
from pathlib import Path
from typing import Dict, List


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import write_csv
from scripts.polymeteo_discrepancy_resolution_helpers import (
    anti_circumvention_rules,
    blocked_if_floor_replay_fails,
    build_report,
    decision_confidence,
    disposition_from_eligibility,
    enhance_conflict_register,
    enhance_disposition_rows,
    floor_case_table,
    gate_refinement_rows,
    maybe_bool,
    maybe_float,
    maybe_int,
    primary_blocking_reason,
    replay_design_rows,
)


DECISION_GRADE_SUMMARY = Path("reports/analysis/polymeteo_city_decision_grade_summary.csv")
CONFLICT_REGISTER = Path("reports/analysis/polymeteo_inconsistency_register.csv")
FLOOR_CASES = Path("reports/analysis/polymeteo_temperature_shadow_forensics_cases.csv")

REPORT_PATH = Path("reports/analysis/polymeteo_discrepancy_resolution_audit.md")
CITY_DISPOSITION_CSV = Path("reports/analysis/polymeteo_city_disposition_table.csv")
CONFLICT_REGISTER_ENHANCED_CSV = Path("reports/analysis/polymeteo_conflict_register_enhanced.csv")
GATE_REFINEMENT_CSV = Path("reports/analysis/polymeteo_gate_refinement_table.csv")
OBSERVED_FLOOR_CASES_CSV = Path("reports/analysis/polymeteo_observed_floor_case_table.csv")
USEFULNESS_RANKING_CSV = Path("reports/analysis/polymeteo_usefulness_ranking_table.csv")


def read_csv(path: Path) -> List[Dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def main() -> int:
    city_rows = enhance_disposition_rows(read_csv(REPO_ROOT / DECISION_GRADE_SUMMARY))
    conflict_rows = enhance_conflict_register(read_csv(REPO_ROOT / CONFLICT_REGISTER))
    gate_rows = gate_refinement_rows()
    floor_rows = floor_case_table(read_csv(REPO_ROOT / FLOOR_CASES))
    usefulness_rows = [
        {
            "city": row["city"],
            "icao": row["icao"],
            "usefulness_rank": row["usefulness_rank"],
            "usefulness_score": row["usefulness_score"],
            "robustness_rank": row["overall_robustness_rank"],
            "risk_of_misleading_rank": row["risk_of_misleading_rank"],
            "proof_point_allowed": row["proof_point_allowed"],
            "decision_confidence": row["decision_confidence"],
            "disposition": row["disposition"],
            "blocking_reason": row["blocking_reason"],
        }
        for row in city_rows
    ]

    write_csv(REPO_ROOT / CITY_DISPOSITION_CSV, city_rows)
    write_csv(REPO_ROOT / CONFLICT_REGISTER_ENHANCED_CSV, conflict_rows)
    write_csv(REPO_ROOT / GATE_REFINEMENT_CSV, gate_rows)
    write_csv(REPO_ROOT / OBSERVED_FLOOR_CASES_CSV, floor_rows)
    write_csv(REPO_ROOT / USEFULNESS_RANKING_CSV, usefulness_rows)

    report_path = REPO_ROOT / REPORT_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(build_report(city_rows, conflict_rows, gate_rows, floor_rows), encoding="utf-8")

    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote {CITY_DISPOSITION_CSV}")
    print(f"Wrote {CONFLICT_REGISTER_ENHANCED_CSV}")
    print(f"Wrote {GATE_REFINEMENT_CSV}")
    print(f"Wrote {OBSERVED_FLOOR_CASES_CSV}")
    print(f"Wrote {USEFULNESS_RANKING_CSV}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
