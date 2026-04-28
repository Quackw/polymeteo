from __future__ import annotations

import csv
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.polymeteo_backtest_post_analysis import write_csv


ROLL_OUT_PRIORITY_PATH = Path("reports/analysis/polymeteo_city_rollout_priority.csv")
CONFIDENCE_PATH = Path("reports/analysis/polymeteo_city_confidence_summary.csv")
SHADOW_REPLAY_PATH = Path("reports/analysis/polymeteo_temperature_shadow_replay_summary.csv")
TARGETED_PATH = Path("reports/analysis/polymeteo_temperature_targeted_interventions.csv")
BIAS_DECOMP_PATH = Path("reports/analysis/polymeteo_bias_decomposition.csv")
STABILITY_PATH = Path("reports/analysis/polymeteo_stability_over_time.csv")
HARD_NEG_PATH = Path("reports/analysis/polymeteo_hard_negative_analysis.csv")

REPORT_PATH = Path("reports/analysis/polymeteo_decision_quality_dashboard.md")
CSV_PATH = Path("reports/analysis/polymeteo_decision_quality_dashboard.csv")


def load_csv(path: Path) -> List[Dict[str, str]]:
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def render_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    rows = list(rows)
    if not rows:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def latest_gate_row() -> Dict[str, str] | None:
    if (REPO_ROOT / SHADOW_REPLAY_PATH).exists():
        rows = load_csv(REPO_ROOT / SHADOW_REPLAY_PATH)
        for row in rows:
            if row.get("table") == "acceptance_gate" and row.get("variant") == "shadow_candidate_bundle":
                return row
    if (REPO_ROOT / TARGETED_PATH).exists():
        rows = load_csv(REPO_ROOT / TARGETED_PATH)
        failed = [row for row in rows if row.get("table") == "acceptance_gate" and row.get("variant") != "baseline"]
        return failed[0] if failed else None
    return None


def overall_decision(gate_row: Dict[str, str] | None, rollout_rows: Sequence[Dict[str, str]]) -> str:
    if gate_row is None:
        return "HOLD"
    if gate_row.get("accepted_candidate") != "True":
        return "HOLD"
    ready = [row for row in rollout_rows if row.get("rollout_bucket") == "ready"]
    caution = [row for row in rollout_rows if row.get("rollout_bucket") == "caution"]
    if ready or caution:
        return "STAGE"
    return "HOLD"


def extract_top_bias_drivers() -> List[Dict[str, str]]:
    rows = load_csv(REPO_ROOT / BIAS_DECOMP_PATH)
    interesting = [row for row in rows if row.get("bias_contribution") not in (None, "", "None")]
    interesting.sort(key=lambda row: abs(float(row["bias_contribution"])), reverse=True)
    return interesting[:6]


def extract_stability_summary() -> List[Dict[str, str]]:
    rows = load_csv(REPO_ROOT / STABILITY_PATH)
    return [row for row in rows if row.get("scope") == "city" and row.get("status") in {"fragile", "mixed"}][:8]


def extract_hard_negatives() -> List[Dict[str, str]]:
    rows = load_csv(REPO_ROOT / HARD_NEG_PATH)
    return [row for row in rows if row.get("section") in {"worst_cities", "worst_hours", "worst_confidence", "worst_late_day"}][:12]


def build_report(
    decision: str,
    gate_row: Dict[str, str] | None,
    rollout_rows: Sequence[Dict[str, str]],
    bias_rows: Sequence[Dict[str, str]],
    stability_rows: Sequence[Dict[str, str]],
    hard_negative_rows: Sequence[Dict[str, str]],
) -> str:
    ready = [row for row in rollout_rows if row.get("rollout_bucket") == "ready"]
    caution = [row for row in rollout_rows if row.get("rollout_bucket") == "caution"]
    hold = [row for row in rollout_rows if row.get("rollout_bucket") == "hold"]
    lines = [
        "# Polymeteo Decision-Quality Dashboard",
        "",
        f"_Generated at {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}_",
        "",
        "## Current decision",
        "",
        f"**{decision}**",
        "",
        "## Why",
        "",
    ]
    if gate_row:
        lines.extend(
            [
                f"- Latest walk-forward gate status: `accepted_candidate={gate_row.get('accepted_candidate')}`",
                f"- Gate reason: `{gate_row.get('gate_reason')}`",
                f"- Critical-station summary: `{gate_row.get('critical_station_delta_summary')}`",
            ]
        )
    lines.extend(
        [
            f"- Rollout baskets right now: `ready={len(ready)}`, `caution={len(caution)}`, `hold={len(hold)}`.",
            "- With current evidence, dashboard is designed to prefer `HOLD` over optimistic rollout when gate failed or evidence is fragile.",
            "",
            "## Selective promotion logic",
            "",
            render_table(
                ["Bucket", "Cities", "Operational meaning"],
                [
                    ["ready", ", ".join(row['icao'] for row in ready) or "none", "first candidates for controlled shadow/staging"],
                    ["caution", ", ".join(row['icao'] for row in caution) or "none", "may enter shadow/staging only with guardrails"],
                    ["hold", ", ".join(row['icao'] for row in hold) or "none", "baseline only; not rollout evidence"],
                ],
            ),
            "",
            "## Bias decomposition hotspots",
            "",
            render_table(
                ["Scope", "Segment", "Value", "n", "Bias", "Contribution"],
                [[row["scope"], row["segment"], row["segment_value"], row["n"], row["bias"], row["bias_contribution"]] for row in bias_rows],
            ),
            "",
            "## Stability warnings",
            "",
            render_table(
                ["City", "ICAO", "Status", "Reason"],
                [[row["city"], row["icao"], row["status"], row["status_reason"]] for row in stability_rows],
            ),
            "",
            "## Hard negatives",
            "",
            render_table(
                ["Section", "Segment", "Value", "n", "MAE", "Bias"],
                [[row.get("section"), row.get("segment"), row.get("segment_value"), row.get("n"), row.get("mae"), row.get("bias")] for row in hard_negative_rows],
            ),
            "",
            "## Operational answer",
            "",
        ]
    )
    if decision == "HOLD":
        lines.extend(
            [
                "- Safer action right now: **hold on baseline**.",
                "- Use current city baskets only for shadow interpretation, not for rollout evidence.",
                "- Next meaningful step is another tightly-scoped calibration shadow pass, not staging or prod promotion.",
            ]
        )
    elif decision == "STAGE":
        lines.extend(
            [
                "- Safer action right now: **stage**.",
                "- Only move the candidate into VPS staging with bucket-aware monitoring.",
                "- Do not interpret a single city as proof; use the `caution` basket as guardrailed observers.",
            ]
        )
    else:
        lines.extend(
            [
                "- Safer action right now: **promote**.",
                "- This state should only be reachable after walk-forward gate pass and successful staging smoke.",
            ]
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    rollout_rows = load_csv(REPO_ROOT / ROLL_OUT_PRIORITY_PATH)
    gate_row = latest_gate_row()
    decision = overall_decision(gate_row, rollout_rows)
    bias_rows = extract_top_bias_drivers()
    stability_rows = extract_stability_summary()
    hard_negative_rows = extract_hard_negatives()

    dashboard_rows = [
        {"section": "decision", "key": "current_decision", "value": decision},
    ]
    if gate_row:
        dashboard_rows.extend(
            [
                {"section": "gate", "key": "accepted_candidate", "value": gate_row.get("accepted_candidate")},
                {"section": "gate", "key": "gate_reason", "value": gate_row.get("gate_reason")},
                {"section": "gate", "key": "critical_station_delta_summary", "value": gate_row.get("critical_station_delta_summary")},
            ]
        )
    dashboard_rows.extend(
        {"section": "rollout_bucket", "key": row["icao"], "value": row["rollout_bucket"]}
        for row in rollout_rows
    )

    write_csv(REPO_ROOT / CSV_PATH, dashboard_rows)
    report_path = REPO_ROOT / REPORT_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(build_report(decision, gate_row, rollout_rows, bias_rows, stability_rows, hard_negative_rows), encoding="utf-8")
    print(f"Wrote {REPORT_PATH}")
    print(f"Wrote {CSV_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
