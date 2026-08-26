from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from evidence.project_backtest_verification import (
    build_source_reliability_diagnostics,
    compute_source_backtest_metrics,
    load_source_verification_rows,
    run_source_verification_backtest,
)
from scripts.polymeteo_backtest_post_analysis import (
    compute_metrics,
    load_daily_stats,
    load_intraday_snapshots,
    load_station_thresholds,
    metric_or_blank,
    pct,
    write_csv,
    join_station_day_data,
)


REPORT_PATH = Path("reports/analysis/polymeteo_source_reliability_diagnostics.md")
SUMMARY_CSV_PATH = Path("reports/analysis/polymeteo_source_reliability_summary.csv")
COVERAGE_CSV_PATH = Path("reports/analysis/polymeteo_source_reliability_source_coverage.csv")

MIN_BOOTSTRAP_INTRADAY = 150
MIN_BOOTSTRAP_STATION_DAYS = 3


def mean(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / len(values)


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


def _safe_float(value) -> Optional[float]:
    if value in (None, "", "?"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _pct(rate: Optional[float]) -> str:
    if rate is None:
        return ""
    return f"{rate * 100:.1f}%"


def _evidence_status(snapshot_n: int, station_day_n: int, verification_n: int) -> str:
    if verification_n > 0:
        return "verified"
    if snapshot_n >= MIN_BOOTSTRAP_INTRADAY and station_day_n >= MIN_BOOTSTRAP_STATION_DAYS:
        return "bootstrap_usable"
    if station_day_n > 0 or snapshot_n > 0:
        return "bootstrap_weak"
    return "no_evidence"


def _quality_note(row: Dict[str, object]) -> str:
    verification_n = int(row.get("verification_rows") or 0)
    if verification_n > 0:
        false_upside = row.get("false_upside_after_closeout_rate")
        if isinstance(false_upside, float) and false_upside >= 0.15:
            return "verified history warns about closeout false upside"
        taf_support = row.get("taf_support_rate")
        if isinstance(taf_support, float) and taf_support < 0.5:
            return "verified TAF support is weak"
        return "verified source history available"
    if (row.get("station_day_rows") or 0) < MIN_BOOTSTRAP_STATION_DAYS:
        return "too little closeout history"
    stale_rate = row.get("stale_metar_rate")
    if isinstance(stale_rate, float) and stale_rate >= 0.30:
        return "bootstrap history is METAR-stale-heavy"
    spread = row.get("model_spread_avg")
    if isinstance(spread, float) and spread >= 2.0:
        return "bootstrap history shows wide model spread"
    return "bootstrap-only evidence; nightly verification still missing"


def _city_name_lookup(snapshot_rows: Sequence[Dict], station_day_rows: Sequence[Dict]) -> Dict[str, str]:
    lookup: Dict[str, str] = {}
    for row in snapshot_rows:
        icao = str(row.get("icao") or "")
        city = str(row.get("city") or icao)
        if icao and city and icao not in lookup:
            lookup[icao] = city
    for row in station_day_rows:
        icao = str(row.get("icao") or "")
        city = str(row.get("city") or icao)
        if icao and city and icao not in lookup:
            lookup[icao] = city
    return lookup


def compute_city_summary(
    snapshot_rows: Sequence[Dict],
    station_day_rows: Sequence[Dict],
    verification_rows: Sequence[Dict],
) -> List[Dict]:
    cities = sorted(
        {
            str(row.get("icao") or "")
            for row in list(snapshot_rows) + list(station_day_rows) + list(verification_rows)
            if row.get("icao")
        }
    )
    city_lookup = _city_name_lookup(snapshot_rows, station_day_rows)
    summary_rows: List[Dict] = []

    for icao in cities:
        intraday = [row for row in snapshot_rows if row.get("icao") == icao]
        station_days = [row for row in station_day_rows if row.get("icao") == icao]
        verified = [row for row in verification_rows if row.get("icao") == icao]

        metar_ages = [_safe_float(row.get("metar_age_min")) for row in intraday]
        metar_ages = [value for value in metar_ages if value is not None]
        model_spreads = [_safe_float(row.get("model_range")) for row in intraday]
        model_spreads = [value for value in model_spreads if value is not None]

        stale_metar_rate = None
        if intraday:
            stale_metar_rate = len(
                [row for row in intraday if (_safe_float(row.get("metar_age_min")) or 0.0) >= 35.0]
            ) / len(intraday)

        mixed_consensus_rate = None
        if intraday:
            mixed_consensus_rate = len(
                [
                    row
                    for row in intraday
                    if str(row.get("consensusstatus") or "") in {"mixed", "local_hotspot", "local_cool_bias"}
                ]
            ) / len(intraday)

        nowcast_alert_rate = None
        if intraday:
            nowcast_alert_rate = len(
                [row for row in intraday if str(row.get("nowcaststatus") or "") in {"medium", "high"}]
            ) / len(intraday)

        wide_model_spread_rate = None
        if intraday:
            wide_model_spread_rate = len(
                [row for row in intraday if (_safe_float(row.get("model_range")) or 0.0) >= 2.0]
            ) / len(intraday)

        bootstrap_metrics = compute_metrics(station_days)
        verification_metrics = compute_source_backtest_metrics(verified)

        row = {
            "icao": icao,
            "city": city_lookup.get(icao, icao),
            "snapshot_rows": len(intraday),
            "station_day_rows": len(station_days),
            "verification_rows": len(verified),
            "evidence_status": _evidence_status(len(intraday), len(station_days), len(verified)),
            "metar_age_avg_min": None if not metar_ages else round(mean(metar_ages), 2),
            "stale_metar_rate": None if stale_metar_rate is None else round(stale_metar_rate, 3),
            "model_spread_avg": None if not model_spreads else round(mean(model_spreads), 2),
            "wide_model_spread_rate": None if wide_model_spread_rate is None else round(wide_model_spread_rate, 3),
            "mixed_consensus_rate": None if mixed_consensus_rate is None else round(mixed_consensus_rate, 3),
            "nowcast_alert_rate": None if nowcast_alert_rate is None else round(nowcast_alert_rate, 3),
            "tmax_mae": None if bootstrap_metrics.get("mae") is None else round(float(bootstrap_metrics["mae"]), 3),
            "bias": None if bootstrap_metrics.get("bias") is None else round(float(bootstrap_metrics["bias"]), 3),
            "overforecast_rate": None if bootstrap_metrics.get("overforecast_rate") is None else round(float(bootstrap_metrics["overforecast_rate"]), 3),
            "underforecast_rate": None if bootstrap_metrics.get("underforecast_rate") is None else round(float(bootstrap_metrics["underforecast_rate"]), 3),
            "verified_taf_support_rate": verification_metrics.get("taf_support_rate"),
            "verified_nowcast_support_rate": verification_metrics.get("nowcast_support_rate"),
            "false_upside_after_closeout_rate": verification_metrics.get("false_upside_after_closeout_rate"),
        }
        row["quality_note"] = _quality_note(row)
        summary_rows.append(row)

    summary_rows.sort(
        key=lambda item: (
            0 if item["evidence_status"] == "verified" else 1,
            -(item["station_day_rows"] or 0),
            -(item["snapshot_rows"] or 0),
            str(item["icao"]),
        )
    )
    return summary_rows


def compute_source_coverage(
    snapshot_rows: Sequence[Dict],
    verification_rows: Sequence[Dict],
) -> List[Dict]:
    total_snapshots = len(snapshot_rows)
    total_verified = len(verification_rows)

    def _rate(count: int, total: int) -> Optional[float]:
        if total == 0:
            return None
        return round(count / total, 3)

    metar_count = len([row for row in snapshot_rows if row.get("metar_temp") is not None])
    model_count = len([row for row in snapshot_rows if row.get("model_avg") is not None])
    consensus_count = len([row for row in snapshot_rows if row.get("consensusstatus") not in (None, "")])
    nowcast_count = len([row for row in snapshot_rows if row.get("nowcaststatus") not in (None, "")])
    daystate_count = len([row for row in snapshot_rows if row.get("daystate") not in (None, "")])

    verified_taf = len([row for row in verification_rows if row.get("taf_support_flag") is not None])
    verified_nowcast = len(
        [
            row
            for row in verification_rows
            if row.get("nowcast_hit_flag") is not None or row.get("nowcast_false_alarm_flag") is not None
        ]
    )
    verified_wu = len([row for row in verification_rows if row.get("wu_supported_flag") is not None])
    verified_pws = len([row for row in verification_rows if row.get("pws_supported_flag") is not None])
    verified_nearby = len([row for row in verification_rows if row.get("nearby_supported_flag") is not None])

    rows = [
        {
            "source": "METAR",
            "bootstrap_coverage_rate": _rate(metar_count, total_snapshots),
            "verified_coverage_rate": _rate(
                len([row for row in verification_rows if (row.get("source_qc_snapshot") or {}).get("metar_parse_ok") is not None]),
                total_verified,
            ),
            "status": "bootstrapped",
            "note": "Historical snapshots already include METAR temp/age on most rows.",
        },
        {
            "source": "models",
            "bootstrap_coverage_rate": _rate(model_count, total_snapshots),
            "verified_coverage_rate": _rate(
                len([row for row in verification_rows if (row.get("source_qc_snapshot") or {}).get("model_spread") is not None]),
                total_verified,
            ),
            "status": "bootstrapped",
            "note": "Model avg/spread is visible in snapshots and can be tracked historically now.",
        },
        {
            "source": "consensus",
            "bootstrap_coverage_rate": _rate(consensus_count, total_snapshots),
            "verified_coverage_rate": _rate(verified_nearby, total_verified),
            "status": "partial_bootstrap",
            "note": "Nearby/consensus state exists in snapshots but reliability needs nightly verification rows.",
        },
        {
            "source": "nowcast",
            "bootstrap_coverage_rate": _rate(nowcast_count, total_snapshots),
            "verified_coverage_rate": _rate(verified_nowcast, total_verified),
            "status": "partial_bootstrap",
            "note": "Bootstrap has nowcast statuses; hit/miss verification starts only after day-close rows exist.",
        },
        {
            "source": "day_state",
            "bootstrap_coverage_rate": _rate(daystate_count, total_snapshots),
            "verified_coverage_rate": None,
            "status": "bootstrap_only",
            "note": "Useful as a regime trace for diagnostics, not as a source on its own.",
        },
        {
            "source": "TAF",
            "bootstrap_coverage_rate": None,
            "verified_coverage_rate": _rate(verified_taf, total_verified),
            "status": "waiting_for_verification",
            "note": "Verification-ready TAF metadata exists in code, but nightly source_verification rows are not populated yet.",
        },
        {
            "source": "WU",
            "bootstrap_coverage_rate": None,
            "verified_coverage_rate": _rate(verified_wu, total_verified),
            "status": "waiting_for_verification",
            "note": "WU support/divergence will appear only after new verification rows accumulate.",
        },
        {
            "source": "PWS",
            "bootstrap_coverage_rate": None,
            "verified_coverage_rate": _rate(verified_pws, total_verified),
            "status": "waiting_for_verification",
            "note": "PWS support/divergence will appear only after new verification rows accumulate.",
        },
    ]
    return rows


def build_report(
    *,
    summary_rows: Sequence[Dict],
    coverage_rows: Sequence[Dict],
    snapshot_rows: Sequence[Dict],
    station_day_rows: Sequence[Dict],
    verification_rows: Sequence[Dict],
    verification_backtest: Dict[str, object],
    reliability_diagnostics: Dict[str, Dict],
) -> str:
    verified_n = len(verification_rows)
    bootstrap_station_days = len(station_day_rows)
    bootstrap_snapshots = len(snapshot_rows)
    coverage_ready = [row["source"] for row in coverage_rows if row["status"] in {"bootstrapped", "partial_bootstrap"}]
    waiting_sources = [row["source"] for row in coverage_rows if row["status"] == "waiting_for_verification"]

    stale_rank = sorted(summary_rows, key=lambda item: item.get("stale_metar_rate") or -1.0, reverse=True)[:5]
    spread_rank = sorted(summary_rows, key=lambda item: item.get("model_spread_avg") or -1.0, reverse=True)[:5]
    mae_rank = sorted(
        [row for row in summary_rows if row.get("tmax_mae") is not None],
        key=lambda item: item["tmax_mae"],
        reverse=True,
    )[:5]

    verification_summary = verification_backtest.get("summary") or {}

    lines = [
        "# Polymeteo source reliability diagnostics",
        "",
        "## Executive summary",
        f"- Bootstrap evidence currently covers **{bootstrap_snapshots} intraday snapshots** and **{bootstrap_station_days} station-day closeouts** from `data/backtest_snapshots/*.jsonl` + `forecast_history.json`.",
        f"- Nightly `source_verification` rows currently available: **{verified_n}**.",
        f"- Sources already usable for bootstrap diagnostics: **{', '.join(coverage_ready) or 'none'}**.",
        f"- Sources still waiting for verification history: **{', '.join(waiting_sources) or 'none'}**.",
        "- This report is therefore **bootstrap-first**, not fully verification-grade yet: METAR freshness, model spread, consensus and nowcast regime can already be profiled; WU/PWS/TAF support still needs day-close rows.",
        "",
        "## Coverage by source",
        render_table(
            ["Source", "Bootstrap coverage", "Verified coverage", "Status", "Note"],
            [
                [
                    row["source"],
                    _pct(row.get("bootstrap_coverage_rate")),
                    _pct(row.get("verified_coverage_rate")),
                    row["status"],
                    row["note"],
                ]
                for row in coverage_rows
            ],
        ),
        "",
        "## City summary",
        render_table(
            [
                "ICAO",
                "Evidence",
                "Snapshots",
                "Days",
                "METAR stale",
                "Model spread",
                "Nowcast alert",
                "Tmax MAE",
                "Bias",
                "Note",
            ],
            [
                [
                    row["icao"],
                    row["evidence_status"],
                    row["snapshot_rows"],
                    row["station_day_rows"],
                    _pct(row.get("stale_metar_rate")),
                    metric_or_blank(row.get("model_spread_avg"), 2),
                    _pct(row.get("nowcast_alert_rate")),
                    metric_or_blank(row.get("tmax_mae"), 2),
                    metric_or_blank(row.get("bias"), 2),
                    row["quality_note"],
                ]
                for row in summary_rows
            ],
        ),
        "",
        "## Highest bootstrap source risk",
        "### METAR stale-heavy cities",
        render_table(
            ["ICAO", "Stale rate", "Avg METAR age", "Days", "Note"],
            [
                [
                    row["icao"],
                    _pct(row.get("stale_metar_rate")),
                    metric_or_blank(row.get("metar_age_avg_min"), 1),
                    row["station_day_rows"],
                    row["quality_note"],
                ]
                for row in stale_rank
            ],
        ),
        "",
        "### Wide-spread model cities",
        render_table(
            ["ICAO", "Avg model spread", "Wide-spread rate", "Days", "Note"],
            [
                [
                    row["icao"],
                    metric_or_blank(row.get("model_spread_avg"), 2),
                    _pct(row.get("wide_model_spread_rate")),
                    row["station_day_rows"],
                    row["quality_note"],
                ]
                for row in spread_rank
            ],
        ),
        "",
        "### Weakest bootstrap Tmax cities",
        render_table(
            ["ICAO", "Tmax MAE", "Bias", "Overforecast", "Days"],
            [
                [
                    row["icao"],
                    metric_or_blank(row.get("tmax_mae"), 2),
                    metric_or_blank(row.get("bias"), 2),
                    _pct(row.get("overforecast_rate")),
                    row["station_day_rows"],
                ]
                for row in mae_rank
            ],
        ),
        "",
        "## Verification status",
        f"- Verification backtest scored rows: **{verification_summary.get('scored_row_count', 0)}**.",
        f"- Verified `tmax_mae`: **{metric_or_blank(verification_summary.get('tmax_mae'), 2) or 'n/a'}**.",
        f"- Verified `peak_timing_mae`: **{metric_or_blank(verification_summary.get('peak_timing_mae'), 2) or 'n/a'}**.",
        f"- Verified `stale_data_rate`: **{_pct(verification_summary.get('stale_data_rate')) or 'n/a'}**.",
        f"- Verified `taf_support_rate`: **{_pct(verification_summary.get('taf_support_rate')) or 'n/a'}**.",
        f"- Verified `nowcast_support_rate`: **{_pct(verification_summary.get('nowcast_support_rate')) or 'n/a'}**.",
        f"- Verified `false_upside_after_closeout_rate`: **{_pct(verification_summary.get('false_upside_after_closeout_rate')) or 'n/a'}**.",
        "",
        "## Per-city verification diagnostics",
    ]

    if not reliability_diagnostics:
        lines.extend(
            [
                "- `_нет verification rows_`",
                "- Practical meaning: WU/PWS/TAF support scoring and reliability buckets are now implemented in code, but there is still no accumulated nightly evidence to rate them honestly.",
            ]
        )
    else:
        lines.append(
            render_table(
                ["ICAO", "Reliability score", "Bucket", "Verified rows", "Stale rate", "TAF support", "False upside"],
                [
                    [
                        icao,
                        metric_or_blank(info.get("reliability_score"), 2),
                        info.get("reliability_bucket"),
                        info.get("verification_rows"),
                        _pct(info.get("stale_data_rate")),
                        _pct(info.get("taf_support_rate")),
                        _pct(info.get("false_upside_after_closeout_rate")),
                    ]
                    for icao, info in sorted(reliability_diagnostics.items())
                ],
            )
        )

    lines.extend(
        [
            "",
            "## What this report already proves",
            "- The new source-QC layer is wired enough to expose one shared quality contract across card/trading/backtest paths.",
            "- Historical bootstrap evidence is already enough to profile METAR freshness, model spread and partial consensus/nowcast coverage by city.",
            "- Verification-grade statements about WU/PWS/TAF support are **not** yet honest until `source_verification.jsonl` starts accumulating.",
            "",
            "## Next evidence to collect",
            "- Let nightly verification rows accumulate for at least 3-5 closeouts per active city.",
            "- Then rerun this script: it will automatically promote cities from `bootstrap_only` into `verified` evidence status.",
            "- The first cities worth watching once verification starts are the ones already showing weak bootstrap hygiene plus larger Tmax error.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_diagnostics(repo_root: Path) -> Dict[str, object]:
    thresholds = load_station_thresholds(repo_root)
    city_lookup = {icao: icao for icao in thresholds}
    snapshot_rows = load_intraday_snapshots(repo_root)
    daily_rows = load_daily_stats(repo_root, city_lookup, thresholds)
    _, station_day_rows = join_station_day_data(snapshot_rows, daily_rows, thresholds)
    verification_rows = load_source_verification_rows()
    verification_backtest = run_source_verification_backtest(verification_rows, warmup_rows=3)
    reliability_diagnostics = build_source_reliability_diagnostics(verification_rows)

    summary_rows = compute_city_summary(snapshot_rows, station_day_rows, verification_rows)
    coverage_rows = compute_source_coverage(snapshot_rows, verification_rows)
    report_text = build_report(
        summary_rows=summary_rows,
        coverage_rows=coverage_rows,
        snapshot_rows=snapshot_rows,
        station_day_rows=station_day_rows,
        verification_rows=verification_rows,
        verification_backtest=verification_backtest,
        reliability_diagnostics=reliability_diagnostics,
    )

    report_path = repo_root / REPORT_PATH
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report_text, encoding="utf-8")
    write_csv(repo_root / SUMMARY_CSV_PATH, summary_rows)
    write_csv(repo_root / COVERAGE_CSV_PATH, coverage_rows)
    return {
        "report_path": str(report_path),
        "summary_path": str(repo_root / SUMMARY_CSV_PATH),
        "coverage_path": str(repo_root / COVERAGE_CSV_PATH),
        "summary_rows": summary_rows,
        "coverage_rows": coverage_rows,
        "verification_rows": verification_rows,
        "verification_backtest": verification_backtest,
    }


def main() -> None:
    result = run_diagnostics(REPO_ROOT)
    print(result["report_path"])
    print(result["summary_path"])
    print(result["coverage_path"])


if __name__ == "__main__":
    main()
