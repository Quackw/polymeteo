from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo


REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


STATION_ICAO = "EGLC"
STATION_NAME = "London City Airport"
CITY_NAME = "London 🇬🇧"
LOCAL_TZ_NAME = "Europe/London"
LOCAL_TZ = ZoneInfo(LOCAL_TZ_NAME)
DEFAULT_START_DATE = date(2023, 1, 1)
DEFAULT_END_DATE = date(2026, 4, 24)

RAW_DIR = Path("data/london/raw")
HOURLY_ARCHIVE_PATH = Path("reports/analysis/london_hourly_archive.csv")
HOURLY_NOTES_PATH = Path("reports/analysis/london_hourly_archive_notes.md")
QUALITY_SUMMARY_PATH = Path("reports/analysis/london_archive_quality_summary.md")
SOURCE_SNAPSHOT_PATH = Path("reports/analysis/london_source_snapshot.md")
DAILY_MAX_PATH = Path("reports/analysis/london_daily_max_series.csv")
DAILY_MAX_NOTES_PATH = Path("reports/analysis/london_daily_max_notes.md")
READINESS_PATH = Path("reports/analysis/london_archive_readiness.md")
MARKET_READINESS_PATH = Path("reports/analysis/london_market_readiness.md")

IEM_NETWORK_CANDIDATES = ("GB__ASOS", "GB_ASOS", "UK__ASOS")


def _load_moscow_archive_base() -> Any:
    """Reuse the proven Moscow/LLBG archive mechanics without touching live code."""
    path = REPO_ROOT / "scripts/build_moscow_archive_readiness.py"
    spec = importlib.util.spec_from_file_location("polymeteo_moscow_archive_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load archive base from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _patch_base(base: Any) -> None:
    base.STATION_ICAO = STATION_ICAO
    base.STATION_NAME = STATION_NAME
    base.LOCAL_TZ_NAME = LOCAL_TZ_NAME
    base.LOCAL_TZ = LOCAL_TZ
    base.DEFAULT_START_DATE = DEFAULT_START_DATE
    base.DEFAULT_END_DATE = DEFAULT_END_DATE
    base.USER_AGENT = "Polymeteo-London-Archive-Readiness/1.0"
    base.RAW_DIR = RAW_DIR
    base.HOURLY_ARCHIVE_PATH = HOURLY_ARCHIVE_PATH
    base.HOURLY_NOTES_PATH = HOURLY_NOTES_PATH
    base.QUALITY_SUMMARY_PATH = QUALITY_SUMMARY_PATH
    base.SOURCE_SNAPSHOT_PATH = SOURCE_SNAPSHOT_PATH
    base.DAILY_MAX_PATH = DAILY_MAX_PATH
    base.DAILY_MAX_NOTES_PATH = DAILY_MAX_NOTES_PATH
    base.READINESS_PATH = READINESS_PATH
    base.IEM_NETWORK_CANDIDATES = IEM_NETWORK_CANDIDATES
    base._noaa_hourly_path = lambda raw_dir, start_date, end_date: raw_dir / f"london_noaa_global_hourly_{start_date.isoformat()}_{end_date.isoformat()}.json"
    base._iem_hourly_path = lambda raw_dir, start_date, end_date: raw_dir / f"london_iem_asos_{start_date.isoformat()}_{end_date.isoformat()}.csv"
    base._iem_site_path = lambda raw_dir: raw_dir / "london_iem_site.html"
    base._month_gap_summary = _month_gap_summary
    base._render_notes = _render_notes
    base._render_quality_summary = _render_quality_summary_factory(base)
    base._render_source_snapshot = _render_source_snapshot_factory(base)
    base._render_daily_max_notes = _render_daily_max_notes
    base._render_readiness = _render_readiness_factory(base)


def _clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _read_csv_row(path: Path, icao: str) -> Dict[str, str]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if _clean(row.get("icao")).upper() == icao:
                return dict(row)
    return {}


def _read_runtime_city_json(path: Path, icao: str) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    for city in payload.get("cities", []):
        if _clean(city.get("icao")).upper() == icao:
            return dict(city)
    return {}


def _render_notes(metadata: Any, raw_info: Dict[str, Any], start_date: date, end_date: date) -> str:
    iem_status = "available_local" if raw_info.get("iem_status") == "local_only" else raw_info.get("iem_status")
    return "\n".join(
        [
            "# London Hourly Archive Notes",
            "",
            f"- Scope: `{STATION_ICAO}` {STATION_NAME}, `{start_date.isoformat()}` to `{end_date.isoformat()}`.",
            "- Role: lightweight historical airport-observation skeleton for London trading-readiness assessment.",
            "- This dataset is not live truth and does not change settlement confirmation, alerts, thresholds, or Telegram runtime.",
            f"- NOAA station: `{metadata.station_id}` / `{metadata.station_name}` / USAF `{metadata.usaf}` / WBAN `{metadata.wban}`.",
            f"- Local timezone: `{LOCAL_TZ_NAME}`.",
            "- Canonical backbone for this readiness layer: merged NOAA Global Hourly / ISD + IEM ASOS when available.",
            "- NOAA remains the preferred historical station identity source, but London coverage should not be judged from NOAA-only rows.",
            f"- IEM ASOS fallback status: `{iem_status}`; network `{raw_info.get('iem_network') or 'not confirmed'}`.",
            "- Weather Underground / market-settlement behavior is treated as a separate verification layer, not as this archive's primary source.",
            "- Missing numeric values are blank; `missing_fields` lists absent fields.",
            "- If raw METAR is blank, the row came from NOAA Global Hourly rather than an IEM raw METAR row.",
            "",
        ]
    )


def _month_gap_summary(rows: Sequence[Dict[str, Any]], start_date: date, end_date: date) -> Sequence[Tuple[str, int, int, float]]:
    observed_by_month: Dict[str, set[str]] = {}
    for row in rows:
        local_text = _clean(row.get("timestamp_local"))
        if not local_text:
            continue
        local_dt = datetime.fromisoformat(local_text)
        hour_key = local_dt.replace(minute=0, second=0, microsecond=0).isoformat()
        observed_by_month.setdefault(local_dt.strftime("%Y-%m"), set()).add(hour_key)

    expected_by_month: Dict[str, set[str]] = {}
    current = datetime.combine(start_date, datetime.min.time(), tzinfo=LOCAL_TZ)
    end = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=LOCAL_TZ)
    while current < end:
        expected_by_month.setdefault(current.strftime("%Y-%m"), set()).add(current.replace(minute=0, second=0, microsecond=0).isoformat())
        current += timedelta(hours=1)

    summary = []
    for month in sorted(expected_by_month):
        expected_hours = expected_by_month[month]
        covered = len(expected_hours & observed_by_month.get(month, set()))
        expected = len(expected_hours)
        summary.append((month, covered, expected, covered / expected if expected else 0.0))
    return summary


def _render_quality_summary_factory(base: Any):
    def _render_quality_summary(
        rows: Sequence[Dict[str, Any]],
        stats: Dict[str, Any],
        start_date: date,
        end_date: date,
        noaa_duplicates: int,
        iem_duplicates: int,
        longest_gap: Tuple[int, str, str],
        month_gaps: Sequence[Tuple[str, int, int, float]],
    ) -> str:
        text = base.__dict__["_render_quality_summary_original"](
            rows,
            stats,
            start_date,
            end_date,
            noaa_duplicates,
            iem_duplicates,
            longest_gap,
            month_gaps,
        )
        return (
            text.replace("# Moscow Archive Quality Summary", "# London Archive Quality Summary")
            .replace("Moscow", "London")
            .replace("UUWW", "EGLC")
        )

    return _render_quality_summary


def _render_source_snapshot_factory(base: Any):
    def _render_source_snapshot(
        rows: Sequence[Dict[str, Any]],
        stats: Dict[str, Any],
        start_date: date,
        end_date: date,
        raw_info: Dict[str, Any],
    ) -> str:
        expected = base._expected_hours(start_date, end_date)
        first_hour, last_hour = base._observed_hour_bounds(rows)
        available_expected = base._hour_span_count(first_hour, last_hour) or expected
        noaa_hourly_coverage = base._hourly_bucket_count(rows, "NOAA_ISD") / available_expected if available_expected else 0.0
        iem_hourly_coverage = base._hourly_bucket_count(rows, "IEM_ASOS") / available_expected if available_expected else 0.0
        conflict_rate = stats["temperature_conflicts"] / len(rows) if rows else 0.0
        switch_rate = base._source_switch_rate(rows)
        lines = [
            "# London Source Snapshot",
            "",
            f"- Source switch rate: `{switch_rate:.3f}`.",
            f"- Temperature conflict rate: `{conflict_rate:.5f}`.",
            f"- IEM status: `{'available_local' if raw_info.get('iem_status') == 'local_only' else raw_info.get('iem_status')}`; error `{raw_info.get('iem_error') or ''}`.",
            "",
            "| Source | Status | Coverage | Comment |",
            "| --- | --- | ---: | --- |",
            f"| NOAA_ISD / Global Hourly | {base._source_status(noaa_hourly_coverage, conflict_rate)} | {noaa_hourly_coverage:.1%} | Preferred station-identity and historical support source, but not dense enough alone for EGLC. |",
            f"| IEM_ASOS | {base._source_status(iem_hourly_coverage, conflict_rate) if stats['iem_rows'] else 'WEAK'} | {iem_hourly_coverage:.1%} | Dense METAR/raw-observation backbone for the London readiness archive when available. |",
            "| WU daily history / settlement support | NEEDS VERIFICATION | n/a | London settlement behavior has known mismatch risk; do not treat WU/open-day rows as archive truth without cross-check. |",
            "| PWS / nearby support | FRAGILE | n/a | Useful for local heat-island/coastal context only; can amplify false confidence if consensus is mixed. |",
            "",
            "## Operational Source Takeaway",
            "",
        ]
        if noaa_hourly_coverage >= 0.90:
            lines.append("- NOAA/ISD alone is usable for a London historical skeleton.")
        elif iem_hourly_coverage >= 0.90:
            lines.append("- NOAA/ISD alone is incomplete, but the merged NOAA+IEM archive is strong enough for the London historical skeleton.")
        else:
            lines.append("- Neither NOAA nor IEM is dense enough for a confident London rollout path.")
        if stats["iem_rows"]:
            lines.append("- IEM can support raw METAR/cloud cross-checks where present.")
        else:
            lines.append("- IEM is not currently a meaningful fallback for this archive run.")
        lines.append("- Settlement-aware market use remains gated until London-specific mismatch patterns are closed.")
        return "\n".join(lines)

    return _render_source_snapshot


def _render_daily_max_notes(daily_rows: Sequence[Dict[str, Any]], daily_stats: Dict[str, Any]) -> str:
    common = ", ".join(f"{hour}:00 ({count})" for hour, count in daily_stats["common_peak_hours"])
    low_months: Dict[str, int] = {}
    for row in daily_rows:
        if row["quality_flag"] != "ok":
            month = row["local_date"][:7]
            low_months[month] = low_months.get(month, 0) + 1
    problem_months = ", ".join(month for month, _ in sorted(low_months.items(), key=lambda item: item[1], reverse=True)[:6]) or "none"
    return "\n".join(
        [
            "# London Daily Max Notes",
            "",
            f"- Days: `{daily_stats['total_days']}`; valid max days: `{daily_stats['valid_days']}` (`{daily_stats['valid_day_rate']:.1%}`).",
            f"- Good-coverage max days: `{daily_stats['good_days']}` (`{daily_stats['good_day_rate']:.1%}`).",
            f"- Available-window good-coverage rate: `{daily_stats.get('available_good_day_rate', daily_stats['good_day_rate']):.1%}`.",
            f"- Missing days: `{daily_stats['missing_days']}`; low/partial coverage days: `{daily_stats['low_or_partial_days']}`.",
            f"- Most common peak local hours: {common}.",
            f"- Problem months by daily max coverage: `{problem_months}`.",
            "",
            "## Interpretation",
            "",
            "- This is a lightweight daily-max skeleton, not a full LLBG bucket/timing audit.",
            "- London is market-interesting, but airport-vs-settlement mismatch must be audited before promotion.",
            "- If readiness is READY/PARTIAL, the next step is London bucket/timing plus WU settlement cross-check.",
            "",
        ]
    )


def _render_readiness_factory(base: Any):
    def _render_readiness(
        readiness: str,
        rows: Sequence[Dict[str, Any]],
        stats: Dict[str, Any],
        daily_stats: Dict[str, Any],
        start_date: date,
        end_date: date,
        longest_gap: Tuple[int, str, str],
    ) -> str:
        expected = base._expected_hours(start_date, end_date)
        hourly_coverage = stats["hourly_buckets"] / expected if expected else 0.0
        first_hour, last_hour = base._observed_hour_bounds(rows)
        available_expected = base._hour_span_count(first_hour, last_hour)
        available_hourly_coverage = stats["hourly_buckets"] / available_expected if available_expected else 0.0
        requested_end_hour = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc) - timedelta(hours=1)
        cutoff_gap_hours = int((requested_end_hour - last_hour).total_seconds() // 3600) if last_hour else expected
        conflict_rate = stats["temperature_conflicts"] / len(rows) if rows else 0.0
        temp_coverage = base._field_coverage(rows, "temperature_c")
        next_route = {
            "READY": "Archive skeleton is strong enough for London Phase 1: bucket policy, settlement cross-check, timing audit, and shadow calibration.",
            "PARTIAL": "Use guarded archive experiments only; London can be support/shadow, not a trading city, until settlement mismatch is explained.",
            "WEAK": "Use as support/nightly monitoring only; repair source gaps before deeper London rollout.",
            "NO-GO": "Do not use London as a rollout candidate; collect or repair source history first.",
        }[readiness]
        return "\n".join(
            [
                "# London Archive Readiness",
                "",
                f"- Status: `{readiness}`.",
                f"- Date range: `{start_date.isoformat()}` to `{end_date.isoformat()}`.",
                f"- Rows: `{stats['canonical_rows']}`.",
                f"- Requested-window hourly coverage: `{hourly_coverage:.1%}`.",
                f"- Available-window hourly coverage: `{available_hourly_coverage:.1%}`.",
                f"- Temperature coverage: `{temp_coverage:.1%}`.",
                f"- Daily max valid rate: `{daily_stats['valid_day_rate']:.1%}`.",
                f"- Daily max good-coverage rate: `{daily_stats['good_day_rate']:.1%}`.",
                f"- Available-window daily max good-coverage rate: `{daily_stats.get('available_good_day_rate', daily_stats['good_day_rate']):.1%}`.",
                f"- Conflict rate: `{conflict_rate:.5f}`.",
                f"- Longest missing-hour run: `{longest_gap[0]}` hours.",
                f"- Post-cutoff gap to requested end: `{max(0, cutoff_gap_hours)}` hours.",
                "",
                "## Decision",
                "",
                next_route,
                "",
                "## Market-Specific Guard",
                "",
                "- London has useful market/liquidity potential, but the current operator layer still treats EGLC as `do_not_touch` because of settlement mismatch history.",
                "- Archive readiness can promote London only into `support/shadow` analysis, not live trading.",
                "- Any future trading use requires a separate London settlement cross-check against WU/finalized market behavior.",
                "",
                "## Recommended Next Steps",
                "",
                "1. Keep live/runtime settings untouched.",
                "2. If status is READY or PARTIAL, run London bucket policy and WU settlement cross-check next.",
                "3. Add London shadow calibration only after archive/source quality is accepted.",
                "4. Do not use London archive as market truth, alert authority, or auto-trade input in this phase.",
                "",
            ]
        )

    return _render_readiness


def _render_market_readiness(root: Path, archive_readiness: str, outputs: Dict[str, Any]) -> str:
    console = _read_csv_row(root / "reports/analysis/trading_console_city_matrix.csv", STATION_ICAO)
    edge = _read_csv_row(root / "reports/analysis/city_edge_ranking.csv", STATION_ICAO)
    settlement = _read_runtime_city_json(root / "runtime/settlement_alignment.json", STATION_ICAO)
    safety = _read_runtime_city_json(root / "runtime/temperature_safety_dashboard.json", STATION_ICAO)
    signals = _read_runtime_city_json(root / "runtime/polytrade_signals.json", STATION_ICAO)

    truth_state = _clean(console.get("truth_state") or settlement.get("truth_status") or safety.get("truth_status") or "unknown")
    trading_actionability = _clean(console.get("trading_actionability") or edge.get("trading_actionability") or "unknown")
    settlement_risk = _clean(console.get("settlement_risk") or "unknown")
    support_noise = _clean(console.get("support_noise") or "unknown")
    edge_score = _clean(console.get("edge_score") or edge.get("operational_edge_score") or "")
    odds_status = _clean(signals.get("odds_status") or "unknown")
    market_prob = _clean(signals.get("market_prob") or "")
    current_role = "SHADOW"
    if archive_readiness in {"READY", "PARTIAL"} and trading_actionability not in {"do_not_touch", "blocked"}:
        current_role = "SUPPORT"
    if truth_state in {"display_only", "pending_confirmation"} or trading_actionability in {"do_not_touch", "blocked"}:
        current_role = "SHADOW"

    lines = [
        "# London Market Readiness",
        "",
        f"- Archive readiness: `{archive_readiness}`.",
        f"- Starting role: `{current_role}`.",
        f"- Current truth state: `{truth_state}`.",
        f"- Trading actionability: `{trading_actionability}`.",
        f"- Settlement risk: `{settlement_risk}`.",
        f"- Support noise: `{support_noise}`.",
        f"- Operator edge score: `{edge_score or 'n/a'}`.",
        f"- Odds status: `{odds_status}`; market prob snapshot: `{market_prob or 'n/a'}`.",
        f"- Current safety status: `{safety.get('safety_status', 'unknown')}`; risk note: `{safety.get('risk_note', '')}`.",
        "",
        "## Verdict",
        "",
    ]
    if current_role == "SUPPORT":
        lines.append("- London can enter support analysis, but not trading, until settlement mismatch checks pass.")
    else:
        lines.append("- London remains shadow-only for trading. The archive can be used to investigate readiness, not to authorize bets.")
    lines.extend(
        [
            "",
            "## What Would Unblock London",
            "",
            "1. Archive/source quality must be READY or strong PARTIAL.",
            "2. Settlement cross-check must explain prior London mismatch cases.",
            "3. Alert timing must show no missing confirmed transition.",
            "4. Support/PWS/nearby layers must stay descriptive and not become market truth.",
            "5. Operator console must move EGLC out of `do_not_touch` before any canary trade discussion.",
            "",
            "## Safe Uses Now",
            "",
            "- Nightly archive analysis.",
            "- Settlement mismatch forensics.",
            "- Support-only narrative calibration.",
            "- Market-liquidity watch, without execution authority.",
            "",
        ]
    )
    return "\n".join(lines)


def build_outputs(root: Path, start_date: date, end_date: date, force_download: bool, skip_download: bool) -> Dict[str, Any]:
    base = _load_moscow_archive_base()
    base._render_quality_summary_original = base._render_quality_summary
    _patch_base(base)
    outputs = base.build_outputs(
        root,
        start_date=start_date,
        end_date=end_date,
        force_download=force_download,
        skip_download=skip_download,
    )
    market_readiness = _render_market_readiness(root, outputs["readiness"], outputs)
    (root / MARKET_READINESS_PATH).parent.mkdir(parents=True, exist_ok=True)
    (root / MARKET_READINESS_PATH).write_text(market_readiness, encoding="utf-8")
    outputs["paths"].append(str(root / MARKET_READINESS_PATH))
    return outputs


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build lightweight London EGLC archive readiness artifacts.")
    parser.add_argument("--start-date", default=DEFAULT_START_DATE.isoformat())
    parser.add_argument("--end-date", default=DEFAULT_END_DATE.isoformat())
    parser.add_argument("--force-download", action="store_true")
    parser.add_argument("--skip-download", action="store_true")
    args = parser.parse_args()
    outputs = build_outputs(
        REPO_ROOT,
        start_date=_parse_date(args.start_date),
        end_date=_parse_date(args.end_date),
        force_download=args.force_download,
        skip_download=args.skip_download,
    )
    print(json.dumps(outputs, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
