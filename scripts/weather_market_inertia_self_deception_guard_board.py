#!/usr/bin/env python3
"""Anti-self-deception guard for market-inertia paper results.

This read-only board keeps research PnL, book-proven paper PnL, and full
deal-passport PnL separated so raw after-fact wins cannot be mistaken for
trusted trading evidence.
"""

from __future__ import annotations

import csv
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


ANALYSIS_DIR = BASE_DIR / "reports" / "analysis"
RAW_CLOSEOUT_JSON = ANALYSIS_DIR / "weather_market_inertia_raw_watch_closeout_board.json"
REALISTIC_FILL_JSON = ANALYSIS_DIR / "weather_market_inertia_realistic_fill_board.json"
DEAL_PASSPORT_JSON = ANALYSIS_DIR / "weather_market_inertia_deal_passport_board.json"
PAPER_WATCHER_JSON = ANALYSIS_DIR / "weather_brain_paper_outcome_watcher.json"
GO_NO_GO_JSON = ANALYSIS_DIR / "weather_brain_go_no_go_control_board.json"
STRICT_SIGNAL_JSON = ANALYSIS_DIR / "weather_brain_strict_paper_signal_board.json"
LIVE_READINESS_JSON = ANALYSIS_DIR / "polymeteo_live_readiness.json"
VPS_HEALTH_JSON = ANALYSIS_DIR / "vps_health_board.json"

OUTPUT_JSON = ANALYSIS_DIR / "weather_market_inertia_self_deception_guard_board.json"
OUTPUT_MD = ANALYSIS_DIR / "weather_market_inertia_self_deception_guard_board.md"
OUTPUT_CSV = ANALYSIS_DIR / "weather_market_inertia_self_deception_guard_board.csv"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Mapping[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, Mapping) else {}


def rows(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    value = payload.get("rows")
    return [row for row in value if isinstance(row, Mapping)] if isinstance(value, list) else []


def summary(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    value = payload.get("summary")
    return value if isinstance(value, Mapping) else {}


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value in (None, "", "—", "n/a"):
        return default
    try:
        parsed = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default
    return parsed if math.isfinite(parsed) else default


def safe_int(value: Any, default: int = 0) -> int:
    parsed = safe_float(value)
    return int(parsed) if parsed is not None else default


def pnl_sum(items: Sequence[Mapping[str, Any]]) -> float:
    return round(sum(safe_float(row.get("paper_pnl_usd"), 0.0) or 0.0 for row in items), 4)


def compact_row(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "icao": row.get("icao"),
        "local_date": row.get("local_date"),
        "strategy": row.get("strategy"),
        "entry_no_price": row.get("entry_no_price"),
        "best_no_ask": row.get("best_no_ask"),
        "no_depth_usd": row.get("no_depth_usd") or row.get("no_pool_size"),
        "paper_pnl_usd": row.get("paper_pnl_usd"),
        "status": row.get("evidence_status") or row.get("assessment_lane") or row.get("closeout_status"),
    }


def report_generated_at(payload: Mapping[str, Any]) -> Any:
    return payload.get("generated_at_utc") or summary(payload).get("generated_at_utc")


def build_tiers(
    *,
    raw_closeout: Mapping[str, Any],
    realistic_fill: Mapping[str, Any],
    deal_passport: Mapping[str, Any],
) -> list[dict[str, Any]]:
    raw_summary = summary(raw_closeout)
    raw_rows = rows(raw_closeout)
    proven_book_rows = [
        row for row in rows(realistic_fill) if row.get("evidence_status") == "proven_direction_and_fill"
    ]
    full_passport_rows = [
        row for row in rows(deal_passport) if row.get("assessment_lane") == "main_assessment_ready"
    ]
    return [
        {
            "tier": "research_raw_watch",
            "trust_level": "research_only",
            "rows": safe_int(raw_summary.get("rows"), len(raw_rows)),
            "wins": safe_int(raw_summary.get("wins")),
            "losses": safe_int(raw_summary.get("losses")),
            "pnl_usd": safe_float(raw_summary.get("paper_pnl_usd"), pnl_sum(raw_rows)) or 0.0,
            "can_count_as_trading_pnl": False,
            "reason": "direction closeout may include after-fact, cancelled, stale, or incomplete-book rows",
        },
        {
            "tier": "paper_with_book_proof",
            "trust_level": "medium_paper_evidence",
            "rows": len(proven_book_rows),
            "wins": sum(1 for row in proven_book_rows if row.get("closeout_status") == "raw_watch_win"),
            "losses": sum(1 for row in proven_book_rows if row.get("closeout_status") == "raw_watch_loss"),
            "pnl_usd": pnl_sum(proven_book_rows),
            "can_count_as_trading_pnl": False,
            "reason": "book/depth and direction are aligned, but live order path and full passport are still not proven",
            "examples": [compact_row(row) for row in proven_book_rows[:5]],
        },
        {
            "tier": "full_deal_passport",
            "trust_level": "highest_paper_evidence",
            "rows": len(full_passport_rows),
            "wins": sum(1 for row in full_passport_rows if row.get("closeout_status") in {"raw_watch_win", "pre_signal_win"}),
            "losses": sum(1 for row in full_passport_rows if row.get("closeout_status") in {"raw_watch_loss", "pre_signal_loss"}),
            "pnl_usd": pnl_sum(full_passport_rows),
            "can_count_as_trading_pnl": False,
            "reason": "full paper passport is the minimum trusted paper tier; still not live PnL",
            "examples": [compact_row(row) for row in full_passport_rows[:5]],
        },
    ]


def build_payload(
    *,
    raw_closeout_json: Path = RAW_CLOSEOUT_JSON,
    realistic_fill_json: Path = REALISTIC_FILL_JSON,
    deal_passport_json: Path = DEAL_PASSPORT_JSON,
    paper_watcher_json: Path = PAPER_WATCHER_JSON,
    go_no_go_json: Path = GO_NO_GO_JSON,
    strict_signal_json: Path = STRICT_SIGNAL_JSON,
    live_readiness_json: Path = LIVE_READINESS_JSON,
    vps_health_json: Path = VPS_HEALTH_JSON,
    generated_at_utc: str | None = None,
) -> dict[str, Any]:
    generated = generated_at_utc or now_utc()
    raw_closeout = read_json(raw_closeout_json)
    realistic_fill = read_json(realistic_fill_json)
    deal_passport = read_json(deal_passport_json)
    paper_watcher = read_json(paper_watcher_json)
    go_no_go = read_json(go_no_go_json)
    strict_signal = read_json(strict_signal_json)
    live_readiness = read_json(live_readiness_json)
    vps_health = read_json(vps_health_json)

    tiers = build_tiers(
        raw_closeout=raw_closeout,
        realistic_fill=realistic_fill,
        deal_passport=deal_passport,
    )
    full_tier = next(row for row in tiers if row["tier"] == "full_deal_passport")
    book_tier = next(row for row in tiers if row["tier"] == "paper_with_book_proof")
    raw_tier = next(row for row in tiers if row["tier"] == "research_raw_watch")

    vps_summary = summary(vps_health)
    go_summary = summary(go_no_go)
    strict_summary = summary(strict_signal)
    watcher_summary = summary(paper_watcher)
    live_status = live_readiness.get("status") or summary(live_readiness).get("status")
    vps_status = vps_summary.get("overall_status") or vps_health.get("status")

    flags: list[str] = []
    if raw_tier["pnl_usd"] and full_tier["rows"] == 0:
        flags.append("raw_pnl_positive_but_no_full_passport_rows")
    if book_tier["rows"] > full_tier["rows"]:
        flags.append("book_proof_exceeds_full_passport_proof")
    if live_status and live_status != "ready":
        flags.append("live_not_ready")
    if vps_status and vps_status != "ok":
        flags.append("vps_not_healthy")
    if safe_int(strict_summary.get("strict_paper_signal_candidates")) == 0:
        flags.append("no_strict_paper_candidates")

    trusted_paper_pnl = full_tier["pnl_usd"]
    verdict = "do_not_trust_raw_pnl"
    if full_tier["rows"] > 0:
        verdict = "trust_full_passport_paper_only"
    if full_tier["rows"] == 0 and book_tier["rows"] > 0:
        verdict = "book_proof_only_not_full_passport"

    return {
        "schema_version": 1,
        "generated_at_utc": generated,
        "mode": "weather_market_inertia_self_deception_guard_board",
        "read_only": True,
        "paper_only": True,
        "orders_sent": 0,
        "live_flags_changed": False,
        "risk_limits_changed": False,
        "telegram_sent": 0,
        "summary": {
            "verdict": verdict,
            "trusted_paper_pnl_usd": trusted_paper_pnl,
            "research_raw_watch_pnl_usd": raw_tier["pnl_usd"],
            "book_proven_paper_pnl_usd": book_tier["pnl_usd"],
            "full_passport_paper_pnl_usd": full_tier["pnl_usd"],
            "research_raw_watch_rows": raw_tier["rows"],
            "book_proven_rows": book_tier["rows"],
            "full_passport_rows": full_tier["rows"],
            "anti_self_deception_flags": flags,
            "vps_status": vps_status,
            "live_readiness_status": live_status,
            "go_no_go_verdict": go_summary.get("go_no_go_verdict") or go_no_go.get("go_no_go_verdict"),
            "go_no_go_stage": go_summary.get("stage") or go_no_go.get("stage"),
            "strict_paper_signal_candidates": strict_summary.get("strict_paper_signal_candidates"),
            "paper_watcher_supported_closed_rows": watcher_summary.get("supported_closed_rows"),
            "next_action": "freeze future rules and count only full-passport paper rows as trusted paper evidence",
        },
        "tiers": tiers,
        "report_freshness": {
            "raw_closeout_generated_at_utc": report_generated_at(raw_closeout),
            "realistic_fill_generated_at_utc": report_generated_at(realistic_fill),
            "deal_passport_generated_at_utc": report_generated_at(deal_passport),
            "paper_watcher_generated_at_utc": report_generated_at(paper_watcher),
            "go_no_go_generated_at_utc": report_generated_at(go_no_go),
            "vps_health_generated_at_utc": report_generated_at(vps_health),
        },
        "policy": {
            "raw_watch_pnl_counts_as_trading_pnl": False,
            "book_proven_pnl_counts_as_live_pnl": False,
            "full_passport_pnl_counts_as_live_pnl": False,
            "promotion_allowed_by_this_board": False,
        },
        "source_paths": {
            "raw_closeout_json": str(raw_closeout_json),
            "realistic_fill_json": str(realistic_fill_json),
            "deal_passport_json": str(deal_passport_json),
            "paper_watcher_json": str(paper_watcher_json),
            "go_no_go_json": str(go_no_go_json),
            "strict_signal_json": str(strict_signal_json),
            "live_readiness_json": str(live_readiness_json),
            "vps_health_json": str(vps_health_json),
        },
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    s = summary(payload)
    lines = [
        "# Weather Market Inertia Self-Deception Guard",
        "",
        f"Generated: `{payload.get('generated_at_utc')}`",
        "",
        "Mode: **read-only anti-self-deception audit**. No orders, no live flags, no risk changes, no Telegram.",
        "",
        f"- Verdict: **{s.get('verdict')}**",
        f"- Trusted paper PnL: **{s.get('trusted_paper_pnl_usd')}**",
        f"- Research raw-watch PnL: **{s.get('research_raw_watch_pnl_usd')}**",
        f"- Book-proven paper PnL: **{s.get('book_proven_paper_pnl_usd')}**",
        f"- Full-passport paper PnL: **{s.get('full_passport_paper_pnl_usd')}**",
        f"- Rows research/book/full: **{s.get('research_raw_watch_rows')}/{s.get('book_proven_rows')}/{s.get('full_passport_rows')}**",
        f"- Flags: `{s.get('anti_self_deception_flags')}`",
        f"- VPS / live: **{s.get('vps_status')} / {s.get('live_readiness_status')}**",
        f"- Go/no-go: **{s.get('go_no_go_stage')} / {s.get('go_no_go_verdict')}**",
        f"- Next action: **{s.get('next_action')}**",
        "",
        "| Tier | Trust | Rows | Wins | Losses | PnL | Counts as trading PnL | Reason |",
        "|---|---|---:|---:|---:|---:|---|---|",
    ]
    for row in payload.get("tiers") or []:
        if isinstance(row, Mapping):
            lines.append(
                f"| `{row.get('tier')}` | `{row.get('trust_level')}` | {row.get('rows')} | "
                f"{row.get('wins')} | {row.get('losses')} | {row.get('pnl_usd')} | "
                f"{row.get('can_count_as_trading_pnl')} | {row.get('reason')} |"
            )
    return "\n".join(lines).rstrip() + "\n"


CSV_FIELDS = (
    "tier",
    "trust_level",
    "rows",
    "wins",
    "losses",
    "pnl_usd",
    "can_count_as_trading_pnl",
    "reason",
)


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_csv(path: Path, tier_rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in tier_rows:
            writer.writerow(dict(row))


def run_weather_market_inertia_self_deception_guard_board(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
    output_csv: Path = OUTPUT_CSV,
) -> dict[str, Any]:
    payload = build_payload()
    write_json(output_json, payload)
    output_md.parent.mkdir(parents=True, exist_ok=True)
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    write_csv(output_csv, [row for row in payload.get("tiers") or [] if isinstance(row, Mapping)])
    return payload


def main() -> int:
    payload = run_weather_market_inertia_self_deception_guard_board()
    s = payload["summary"]
    print(
        "weather_market_inertia_self_deception_guard_board "
        f"verdict={s['verdict']} trusted_pnl={s['trusted_paper_pnl_usd']} "
        f"raw_pnl={s['research_raw_watch_pnl_usd']} "
        f"book_rows={s['book_proven_rows']} full_rows={s['full_passport_rows']} "
        f"report={OUTPUT_MD}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
