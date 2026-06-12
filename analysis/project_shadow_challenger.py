from __future__ import annotations

# ARCH_TAG: canonical-analysis
# ARCH_ROLE: nightly shadow/challenger evaluation for champion-vs-alternative forecast stacks.

import csv
from collections import Counter, defaultdict
from math import sqrt
from pathlib import Path
from statistics import mean
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


SHADOW_METRICS_CSV_PATH = Path("reports/analysis/shadow_metrics.csv")
SHADOW_EVALUATION_REPORT_PATH = Path("reports/analysis/shadow_evaluation_report.md")


def safe_float(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: Sequence[Dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = sorted({key for row in rows for key in row.keys()})
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def render_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    materialized = list(rows)
    if not materialized:
        return "_нет данных_"
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in materialized:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def _mean(values: Sequence[float]) -> Optional[float]:
    return round(float(mean(values)), 3) if values else None


def _rmse(values: Sequence[float]) -> Optional[float]:
    return round(sqrt(sum(value * value for value in values) / len(values)), 3) if values else None


def _mode(values: Sequence[str]) -> str:
    if not values:
        return ""
    counter = Counter(values)
    return counter.most_common(1)[0][0]


def _normalize_regime(value: Optional[str]) -> str:
    text = str(value or "").strip()
    return text or "unclassified"


def _aggregate_shadow_rows(
    rows: Sequence[Dict[str, str]],
    *,
    challenger_name: str,
    challenger_error_key: str,
    challenger_lead_key: str,
    challenger_extra_keys: Optional[Sequence[str]] = None,
) -> List[Dict[str, object]]:
    grouped: Dict[Tuple[str, str], List[Dict[str, str]]] = defaultdict(list)
    for row in rows:
        icao = str(row.get("icao") or "")
        if not icao:
            continue
        grouped[(icao, _normalize_regime(row.get("regime")))].append(row)

    metrics_rows: List[Dict[str, object]] = []
    challenger_extra_keys = list(challenger_extra_keys or [])

    for (icao, regime), items in sorted(grouped.items()):
        challenger_errors = [safe_float(item.get(challenger_error_key)) for item in items]
        challenger_errors = [value for value in challenger_errors if value is not None]
        internal_errors = [safe_float(item.get("internal_error_c")) for item in items]
        internal_errors = [value for value in internal_errors if value is not None]
        if not challenger_errors or not internal_errors:
            continue

        challenger_abs = [abs(value) for value in challenger_errors]
        internal_abs = [abs(value) for value in internal_errors]
        better_days = sum(1 for left, right in zip(challenger_abs, internal_abs) if left + 1e-9 < right)
        worse_days = sum(1 for left, right in zip(challenger_abs, internal_abs) if left > right + 1e-9)
        tie_days = max(0, min(len(challenger_abs), len(internal_abs)) - better_days - worse_days)

        lead_values = [safe_float(item.get(challenger_lead_key)) for item in items]
        lead_values = [value for value in lead_values if value is not None]
        coverage_states = [str(item.get("coverage_state") or "") for item in items if item.get("coverage_state")]
        sampled_members = [safe_float(item.get("sampled_member_count")) for item in items]
        sampled_members = [value for value in sampled_members if value is not None]
        expected_members = [safe_float(item.get("expected_member_count")) for item in items]
        expected_members = [value for value in expected_members if value is not None]
        coverage_ratio = None
        if sampled_members and expected_members:
            ratios = [
                sampled / expected
                for sampled, expected in zip(sampled_members, expected_members)
                if expected not in (None, 0)
            ]
            coverage_ratio = _mean(ratios)

        metrics_row = {
            "challenger_model": challenger_name,
            "icao": icao,
            "city": str(items[0].get("city") or icao),
            "regime": regime,
            "sample_days": len(items),
            "challenger_mae_c": _mean(challenger_abs),
            "champion_mae_c": _mean(internal_abs),
            "challenger_rmse_c": _rmse(challenger_errors),
            "champion_rmse_c": _rmse(internal_errors),
            "challenger_bias_c": _mean(challenger_errors),
            "champion_bias_c": _mean(internal_errors),
            "challenger_better_days": better_days,
            "champion_better_days": worse_days,
            "tie_days": tie_days,
            "mean_lead_hours": _mean(lead_values),
            "coverage_state": _mode(coverage_states),
            "coverage_ratio_total": coverage_ratio,
            "mean_advantage_c": None,
            "shadow_verdict": "",
        }

        challenger_mae = metrics_row["challenger_mae_c"]
        champion_mae = metrics_row["champion_mae_c"]
        if challenger_mae is not None and champion_mae is not None:
            metrics_row["mean_advantage_c"] = round(float(champion_mae) - float(challenger_mae), 3)
            if metrics_row["mean_advantage_c"] >= 0.5:
                metrics_row["shadow_verdict"] = "challenger_better"
            elif metrics_row["mean_advantage_c"] <= -0.5:
                metrics_row["shadow_verdict"] = "champion_better"
            else:
                metrics_row["shadow_verdict"] = "mixed"
        else:
            metrics_row["shadow_verdict"] = "coverage_limited"

        for extra_key in challenger_extra_keys:
            values = [safe_float(item.get(extra_key)) for item in items]
            values = [value for value in values if value is not None]
            metrics_row[f"mean_{extra_key}"] = _mean(values)

        metrics_rows.append(metrics_row)

    return metrics_rows


def build_shadow_metrics_rows(repo_root: Path) -> List[Dict[str, object]]:
    analysis_dir = repo_root / "reports" / "analysis"
    single_rows = load_csv_rows(analysis_dir / "ecmwf_aifs_single_comparison.csv")
    ens_rows = load_csv_rows(analysis_dir / "ecmwf_aifs_ens_comparison.csv")

    metrics_rows: List[Dict[str, object]] = []
    metrics_rows.extend(
        _aggregate_shadow_rows(
            single_rows,
            challenger_name="ECMWF AIFS Single",
            challenger_error_key="aifs_single_error_c",
            challenger_lead_key="lead_hours_mean",
        )
    )
    metrics_rows.extend(
        _aggregate_shadow_rows(
            ens_rows,
            challenger_name="ECMWF AIFS ENS",
            challenger_error_key="aifs_ens_error_c",
            challenger_lead_key="lead_hours_mean",
            challenger_extra_keys=("aifs_ens_spread_c",),
        )
    )
    return metrics_rows


def render_shadow_evaluation_report(rows: Sequence[Dict[str, object]]) -> str:
    challenger_better = [row for row in rows if row.get("shadow_verdict") == "challenger_better"]
    champion_better = [row for row in rows if row.get("shadow_verdict") == "champion_better"]
    coverage_limited = [
        row
        for row in rows
        if (row.get("coverage_ratio_total") not in (None, "") and safe_float(row.get("coverage_ratio_total")) is not None and float(row["coverage_ratio_total"]) < 0.5)
        or row.get("coverage_state") not in {"", "full"}
    ]

    lines = [
        "# Shadow evaluation report",
        "",
        "## Purpose",
        "- Champion remains the internal forecast stack.",
        "- Challengers are evaluated in shadow-only mode and never promoted directly into live action.",
        "- This report compares error, bias, stability, and coverage by city and regime.",
        "",
        "## Challenger advantage pockets",
        render_table(
            ["Model", "ICAO", "Regime", "Sample", "Challenger MAE", "Champion MAE", "Advantage", "Coverage"],
            [
                [
                    row.get("challenger_model") or "",
                    row.get("icao") or "",
                    row.get("regime") or "",
                    row.get("sample_days") or 0,
                    row.get("challenger_mae_c") or "",
                    row.get("champion_mae_c") or "",
                    row.get("mean_advantage_c") or "",
                    row.get("coverage_state") or row.get("coverage_ratio_total") or "",
                ]
                for row in sorted(
                    challenger_better,
                    key=lambda item: float(item.get("mean_advantage_c") or 0.0),
                    reverse=True,
                )[:12]
            ],
        ),
        "",
        "## Champion remains better",
        render_table(
            ["Model", "ICAO", "Regime", "Sample", "Challenger MAE", "Champion MAE", "Advantage"],
            [
                [
                    row.get("challenger_model") or "",
                    row.get("icao") or "",
                    row.get("regime") or "",
                    row.get("sample_days") or 0,
                    row.get("challenger_mae_c") or "",
                    row.get("champion_mae_c") or "",
                    row.get("mean_advantage_c") or "",
                ]
                for row in sorted(
                    champion_better,
                    key=lambda item: float(item.get("mean_advantage_c") or 0.0),
                )[:12]
            ],
        ),
        "",
        "## Coverage and reliability caveats",
        render_table(
            ["Model", "ICAO", "Regime", "Coverage", "Sample", "Notes"],
            [
                [
                    row.get("challenger_model") or "",
                    row.get("icao") or "",
                    row.get("regime") or "",
                    row.get("coverage_state") or row.get("coverage_ratio_total") or "",
                    row.get("sample_days") or 0,
                    "partial ENS / shadow-only caution" if row.get("challenger_model") == "ECMWF AIFS ENS" else "shadow-only benchmark",
                ]
                for row in coverage_limited[:12]
            ],
        ),
        "",
        "## Verdict",
        "- Keep ECMWF challengers in shadow-only mode.",
        "- Promote only hypotheses, never the challenger itself: the useful question is *where* the challenger is better and for which regime.",
        "- Treat ENS as coverage-limited until broader member coverage remains stable across more days.",
        "",
    ]
    return "\n".join(lines)


def build_shadow_challenger_outputs(repo_root: Path) -> Dict[str, Path]:
    metrics_rows = build_shadow_metrics_rows(repo_root)
    metrics_path = repo_root / SHADOW_METRICS_CSV_PATH
    report_path = repo_root / SHADOW_EVALUATION_REPORT_PATH
    write_csv(metrics_path, metrics_rows)
    report_path.write_text(render_shadow_evaluation_report(metrics_rows), encoding="utf-8")
    return {
        "shadow_metrics_path": metrics_path,
        "shadow_evaluation_report_path": report_path,
    }
