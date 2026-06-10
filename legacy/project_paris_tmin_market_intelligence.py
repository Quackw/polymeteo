from __future__ import annotations

"""
ARCH_TAG: nightly
ARCH_ROLE: Paris Tmin market odds history, bias profile, and trading-rule guardrails.

This module is intentionally conservative.  It can use CLOB price-history when
local raw files are available, but it never treats post-resolution Gamma prices
as a trustworthy pre-close market bias source.
"""

import csv
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from legacy.project_paris_tmin_market import normalize_tmin_market_label, tmin_bucket_sort_key


PARIS_TMIN_ARCHIVE_PATH = Path("reports/analysis/paris_tmin_archive.csv")
PARIS_TMIN_SERIES_EVENTS_PATH = Path("data/night_markets/paris/raw/polymarket_paris_tmin_series_events.json")
PARIS_TMIN_CLOB_HISTORY_DIR = Path("data/night_markets/paris/raw/clob_price_history")

PARIS_TMIN_MARKET_ODDS_HISTORY_PATH = Path("reports/analysis/paris_tmin_market_odds_history.csv")
PARIS_TMIN_MARKET_BIAS_PROFILE_PATH = Path("reports/analysis/paris_tmin_market_bias_profile.csv")
PARIS_TMIN_MARKET_BIAS_SUMMARY_PATH = Path("reports/analysis/paris_tmin_market_bias_summary.md")
PARIS_TMIN_EDGE_PATTERNS_PATH = Path("reports/analysis/paris_tmin_edge_patterns.md")
PARIS_TMIN_TRADING_RULES_V2_PATH = Path("reports/analysis/paris_tmin_trading_rules_v2.md")

MIN_DAILY_EVENTS_FOR_CANDIDATE_EDGE = 4
MIN_DAILY_EVENTS_FOR_STABLE_BIAS = 10
MIN_EDGE_ABS = 0.10


def load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load_series_events(path: Path = PARIS_TMIN_SERIES_EVENTS_PATH) -> List[Dict[str, Any]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(payload, list):
        return [event for event in payload if isinstance(event, dict)]
    if isinstance(payload, dict) and isinstance(payload.get("events"), list):
        return [event for event in payload["events"] if isinstance(event, dict)]
    return []


def build_paris_tmin_market_odds_history(
    archive_rows: Sequence[Dict[str, Any]],
    events: Sequence[Dict[str, Any]],
    clob_history_dir: Path = PARIS_TMIN_CLOB_HISTORY_DIR,
) -> List[Dict[str, Any]]:
    archive_by_date = {str(row.get("market_date") or ""): row for row in archive_rows}
    rows: List[Dict[str, Any]] = []

    for event in sorted(events, key=lambda item: str(item.get("eventDate") or item.get("endDate") or "")):
        if not bool(event.get("closed")):
            continue
        event_date = str(event.get("eventDate") or "")[:10]
        if not event_date:
            continue
        archive_row = archive_by_date.get(event_date, {})
        markets = [market for market in (event.get("markets") or []) if isinstance(market, dict)]
        winning_bucket = _winning_bucket_from_markets(markets)
        close_reference = _parse_time(event.get("closedTime")) or _latest_market_close(markets) or _parse_time(event.get("endDate"))

        for market in markets:
            bucket = normalize_tmin_market_label(
                market.get("groupItemTitle") or market.get("question") or market.get("slug")
            )
            gamma_yes = _yes_price_from_market(market)
            market_close = _parse_time(market.get("closedTime")) or _parse_time(market.get("umaEndDate")) or close_reference
            night_start = _parse_time(market.get("gameStartTime"))
            history_path = _clob_history_path(clob_history_dir, event_date, str(market.get("slug") or ""))
            history = _load_clob_history(history_path)
            clob_price, clob_ts = _last_price_before(history, market_close or close_reference)
            night_start_price, night_start_ts = _first_price_at_or_after(history, night_start)
            decision_price = night_start_price if night_start_price is not None else clob_price
            decision_ts = night_start_ts if night_start_price is not None else clob_ts
            decision_quality = "clob_near_night_start" if night_start_price is not None else _odds_quality(clob_price, gamma_yes)
            odds_quality = _odds_quality(clob_price, gamma_yes)
            won = bool(winning_bucket and bucket == winning_bucket)

            rows.append(
                {
                    "date": event_date,
                    "event_slug": event.get("slug") or "",
                    "market_slug": market.get("slug") or "",
                    "bucket": bucket,
                    "won": "yes" if won else "no",
                    "actual_tmin_lfpb": archive_row.get("tmin_c") or "",
                    "actual_bucket": archive_row.get("tmin_bucket") or "",
                    "market_bucket_won": winning_bucket,
                    "night_type": archive_row.get("night_type") or "unknown",
                    "evening_temp_c": archive_row.get("temp_start_utc_c") or "",
                    "synoptic_background": infer_synoptic_background(archive_row),
                    "night_start_reference_ts_utc": _fmt_time(night_start),
                    "night_start_yes_price": _fmt_float(night_start_price),
                    "night_start_price_ts_utc": _fmt_time(night_start_ts),
                    "decision_yes_price": _fmt_float(decision_price),
                    "decision_price_ts_utc": _fmt_time(decision_ts),
                    "decision_odds_quality": decision_quality,
                    "gamma_snapshot_yes_price": _fmt_float(gamma_yes),
                    "final_preclose_yes_price": _fmt_float(clob_price),
                    "final_preclose_ts_utc": _fmt_time(clob_ts),
                    "close_reference_ts_utc": _fmt_time(market_close or close_reference),
                    "odds_source": "clob_prices_history" if clob_price is not None else "gamma_snapshot_only",
                    "odds_quality": odds_quality,
                    "usable_for_bias": "yes" if decision_quality.startswith("clob_") else "no",
                    "volume": market.get("volumeNum") or market.get("volume") or "",
                    "liquidity": market.get("liquidityNum") or market.get("liquidity") or "",
                    "clob_history_path": str(history_path) if history_path.exists() else "",
                }
            )

    rows.sort(key=lambda item: (str(item.get("date") or ""), tmin_bucket_sort_key(str(item.get("bucket") or ""))))
    return rows


def infer_synoptic_background(archive_row: Dict[str, Any]) -> str:
    night_type = str(archive_row.get("night_type") or "").lower()
    wind = _safe_float(archive_row.get("avg_wind_mps"))
    cloud = _safe_float(archive_row.get("avg_cloud_cover_pct"))
    if "cloud" in night_type:
        return "cloud_cap"
    if "breezy" in night_type:
        return "mixed_windy"
    if "humid" in night_type:
        return "humid_heavy"
    if "radiative" in night_type:
        return "radiative"
    if cloud is not None and cloud >= 60:
        return "cloud_cap"
    if wind is not None and wind >= 4:
        return "mixed_windy"
    return "neutral_or_radiative_leaning"


def build_paris_tmin_market_bias_profile(rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    profile_rows: List[Dict[str, Any]] = []
    groups: Dict[str, List[Dict[str, Any]]] = {"all": list(rows)}
    by_night_type: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_night_type[str(row.get("night_type") or "unknown")].append(dict(row))
    for group_name, group_rows in by_night_type.items():
        groups[f"night_type:{group_name}"] = group_rows

    for group_name in sorted(groups):
        group_rows = groups[group_name]
        dates_in_group = {str(row.get("date") or "") for row in group_rows if row.get("date")}
        buckets = sorted({str(row.get("bucket") or "") for row in group_rows if row.get("bucket")}, key=tmin_bucket_sort_key)
        for bucket in buckets:
            bucket_rows = [row for row in group_rows if str(row.get("bucket") or "") == bucket]
            usable_rows = [row for row in bucket_rows if str(row.get("usable_for_bias")) == "yes"]
            bucket_dates = {str(row.get("date") or "") for row in bucket_rows if row.get("date")}
            wins = [row for row in bucket_rows if str(row.get("won")) == "yes"]
            decision_prices = [_safe_float(row.get("decision_yes_price")) for row in usable_rows]
            decision_prices = [price for price in decision_prices if price is not None]
            final_prices = [_safe_float(row.get("final_preclose_yes_price")) for row in usable_rows]
            final_prices = [price for price in final_prices if price is not None]
            avg_price = mean(decision_prices) if decision_prices else None
            avg_final_price = mean(final_prices) if final_prices else None
            real_freq = (len(wins) / len(bucket_dates)) if bucket_dates else None
            edge = (real_freq - avg_price) if real_freq is not None and avg_price is not None else None
            profile_rows.append(
                {
                    "group": group_name,
                    "bucket": bucket,
                    "closed_daily_events_in_group": len(dates_in_group),
                    "events_with_bucket": len(bucket_dates),
                    "bucket_rows": len(bucket_rows),
                    "usable_preclose_odds_rows": len(usable_rows),
                    "wins": len(wins),
                    "avg_decision_implied_prob": _fmt_float(avg_price),
                    "avg_final_preclose_implied_prob": _fmt_float(avg_final_price),
                    "real_frequency": _fmt_float(real_freq),
                    "edge_real_minus_implied": _fmt_float(edge),
                    "status": _bias_status(len(bucket_dates), len(usable_rows), edge),
                }
            )

    profile_rows.sort(key=lambda row: (str(row.get("group") or ""), tmin_bucket_sort_key(str(row.get("bucket") or ""))))
    return profile_rows


def find_paris_tmin_edge_patterns(profile_rows: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    patterns: List[Dict[str, Any]] = []
    for row in profile_rows:
        if str(row.get("group")) == "all":
            continue
        events = int(_safe_float(row.get("events_with_bucket")) or 0)
        usable = int(_safe_float(row.get("usable_preclose_odds_rows")) or 0)
        edge = _safe_float(row.get("edge_real_minus_implied"))
        if edge is None or events < MIN_DAILY_EVENTS_FOR_CANDIDATE_EDGE or usable < MIN_DAILY_EVENTS_FOR_CANDIDATE_EDGE:
            continue
        if abs(edge) < MIN_EDGE_ABS:
            continue
        maturity = "stable" if events >= MIN_DAILY_EVENTS_FOR_STABLE_BIAS else "candidate_low_sample"
        direction = "YES_underpriced" if edge > 0 else "YES_overpriced_NO_candidate"
        patterns.append(
            {
                "group": row.get("group"),
                "bucket": row.get("bucket"),
                "events_with_bucket": events,
                "edge_real_minus_implied": _fmt_float(edge),
                "direction": direction,
                "maturity": maturity,
                "actionability": "blocked_until_10_closed_daily_events" if maturity != "stable" else "review_for_rulebook",
            }
        )
    patterns.sort(key=lambda row: (str(row.get("maturity")), str(row.get("group")), str(row.get("bucket"))))
    return patterns


def render_market_bias_summary(
    odds_rows: Sequence[Dict[str, Any]],
    profile_rows: Sequence[Dict[str, Any]],
    patterns: Sequence[Dict[str, Any]],
) -> str:
    closed_dates = sorted({str(row.get("date") or "") for row in odds_rows if row.get("date")})
    usable_rows = [row for row in odds_rows if str(row.get("usable_for_bias")) == "yes"]
    gamma_only_rows = [row for row in odds_rows if str(row.get("usable_for_bias")) != "yes"]
    stable_rows = [row for row in profile_rows if str(row.get("status")) == "stable"]
    low_sample_rows = [row for row in profile_rows if str(row.get("status")).startswith("low_sample")]
    verdict = "PENDING_LOW_SAMPLE"
    if len(closed_dates) >= MIN_DAILY_EVENTS_FOR_STABLE_BIAS and stable_rows and patterns:
        verdict = "BIAS_PROFILE_READY_FOR_REVIEW"

    lines = [
        "# Paris Tmin Market Bias Profile",
        "",
        f"Verdict: **{verdict}**.",
        "",
        "What changed:",
        "",
        f"- Closed daily events available: **{len(closed_dates)}** / required **{MIN_DAILY_EVENTS_FOR_STABLE_BIAS}**.",
        f"- Bucket-level market rows: **{len(odds_rows)}**.",
        f"- Rows with CLOB final-before-close odds: **{len(usable_rows)}**.",
        f"- Rows with Gamma snapshot only: **{len(gamma_only_rows)}**.",
        f"- Stable edge patterns found: **{len([p for p in patterns if p.get('maturity') == 'stable'])}**.",
        "",
        "Interpretation:",
        "",
        "- The module now separates actionable night-start CLOB history, final-before-close CLOB history, and post-resolution Gamma snapshots.",
        "- Bias/edge rows use `decision_yes_price` near night start when available; final-preclose odds are retained for settlement sanity.",
        "- Current market history is still too short to prove a stable Paris Tmin bias profile.",
        "- Any apparent bucket edge from three closed days remains observational, not tradable system evidence.",
        "",
        "Closed dates included:",
        "",
        ", ".join(closed_dates) if closed_dates else "none",
        "",
        "Operational consequence:",
        "",
        "- Paris Tmin remains `TRADING-PILOT`.",
        "- Do not remove the market-bias blocker until at least 10 closed daily events are present and edge repeats across regimes.",
        "- If future nights add CLOB history, this report will automatically mature from low-sample to candidate/stable rows.",
        "",
        "Top profile rows by absolute edge:",
        "",
        "| Group | Bucket | Events | Decision implied | Final preclose | Real freq | Edge | Status |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    ranked = sorted(
        profile_rows,
        key=lambda row: abs(_safe_float(row.get("edge_real_minus_implied")) or 0.0),
        reverse=True,
    )[:12]
    for row in ranked:
        lines.append(
            f"| {row.get('group')} | {row.get('bucket')} | {row.get('events_with_bucket')} | "
            f"{row.get('avg_decision_implied_prob')} | {row.get('avg_final_preclose_implied_prob')} | {row.get('real_frequency')} | "
            f"{row.get('edge_real_minus_implied')} | {row.get('status')} |"
        )
    return "\n".join(lines) + "\n"


def render_edge_patterns(patterns: Sequence[Dict[str, Any]], closed_daily_events: int) -> str:
    lines = [
        "# Paris Tmin Edge Patterns",
        "",
        f"Closed daily events available: **{closed_daily_events}**.",
        "",
    ]
    if not patterns:
        lines.extend(
            [
                "No stable edge patterns yet.",
                "",
                "Reason:",
                "",
                f"- Stable pattern gate requires at least **{MIN_DAILY_EVENTS_FOR_STABLE_BIAS}** closed daily events.",
                f"- Candidate pattern gate requires at least **{MIN_DAILY_EVENTS_FOR_CANDIDATE_EDGE}** repeats inside the same group.",
                "- Current history is useful for plumbing and sanity checks, not for position sizing.",
                "",
                "Next accumulation target:",
                "",
                "- Keep appending closed Paris Tmin markets with CLOB pre-close history.",
                "- Re-open pattern promotion only after the sample passes the repeat gate.",
            ]
        )
        return "\n".join(lines) + "\n"

    lines.extend(
        [
            "| Group | Bucket | Events | Edge | Direction | Maturity | Actionability |",
            "| --- | --- | ---: | ---: | --- | --- | --- |",
        ]
    )
    for pattern in patterns:
        lines.append(
            f"| {pattern.get('group')} | {pattern.get('bucket')} | {pattern.get('events_with_bucket')} | "
            f"{pattern.get('edge_real_minus_implied')} | {pattern.get('direction')} | "
            f"{pattern.get('maturity')} | {pattern.get('actionability')} |"
        )
    return "\n".join(lines) + "\n"


def render_trading_rules_v2(
    odds_rows: Sequence[Dict[str, Any]],
    profile_rows: Sequence[Dict[str, Any]],
    patterns: Sequence[Dict[str, Any]],
) -> str:
    closed_daily_events = len({str(row.get("date") or "") for row in odds_rows if row.get("date")})
    stable_patterns = [pattern for pattern in patterns if pattern.get("maturity") == "stable"]
    rules_status = "BIAS_RULES_BLOCKED_LOW_SAMPLE" if not stable_patterns else "BIAS_RULES_READY_FOR_MANUAL_REVIEW"
    lines = [
        "# Paris Tmin Trading Rules v2",
        "",
        f"Status: **{rules_status}**.",
        "",
        "This v2 file upgrades the rulebook format, but it does **not** authorize bias-based trading yet.",
        "",
        "Hard gates:",
        "",
        f"1. Need at least **{MIN_DAILY_EVENTS_FOR_STABLE_BIAS}** closed daily Paris Tmin events with CLOB final-before-close odds. Current: **{closed_daily_events}**.",
        "2. Need no active settlement mismatch between WU LFPB final bucket and our LFPB reconstruction.",
        "3. Need an edge pattern with absolute edge >= 10 percentage points and enough repeats inside one night-type group.",
        "4. Support physics can explain a trade idea, but it cannot replace market-bias evidence.",
        "5. If odds history is Gamma snapshot only, the row is not allowed into bias sizing.",
        "",
        "Sizing policy, once gates pass:",
        "",
        "- edge > 15 percentage points: normal size, manual review still required.",
        "- edge 10-15 percentage points: half size.",
        "- edge < 10 percentage points: pass.",
        "- candidate_low_sample: observe only or micro pilot by manual decision; never automated.",
        "",
        "Current executable rules:",
        "",
        "- Do not promote Paris Tmin above `TRADING-PILOT` from market-bias evidence.",
        "- Do not size positions from the current three-day sample.",
        "- Continue collecting CLOB pre-close odds and settlement matches every closeout.",
    ]
    if stable_patterns:
        lines.extend(["", "Stable patterns for review:", ""])
        for pattern in stable_patterns:
            lines.append(
                f"- {pattern.get('group')} / {pattern.get('bucket')}: {pattern.get('direction')} "
                f"with edge {pattern.get('edge_real_minus_implied')}."
            )
    else:
        lines.extend(
            [
                "",
                "No stable numeric entry rule has been activated.",
                "",
                "The earlier v1 qualitative rules remain useful as weather discipline, but v2 refuses to attach concrete size until the odds sample matures.",
            ]
        )
    return "\n".join(lines) + "\n"


def write_paris_tmin_market_intelligence_outputs(repo_root: Optional[Path] = None) -> Dict[str, Path]:
    root = repo_root or Path(".")
    archive_rows = load_csv_rows(root / PARIS_TMIN_ARCHIVE_PATH)
    events = load_series_events(root / PARIS_TMIN_SERIES_EVENTS_PATH)
    odds_rows = build_paris_tmin_market_odds_history(
        archive_rows,
        events,
        clob_history_dir=root / PARIS_TMIN_CLOB_HISTORY_DIR,
    )
    profile_rows = build_paris_tmin_market_bias_profile(odds_rows)
    patterns = find_paris_tmin_edge_patterns(profile_rows)
    closed_daily_events = len({str(row.get("date") or "") for row in odds_rows if row.get("date")})

    odds_history_path = root / PARIS_TMIN_MARKET_ODDS_HISTORY_PATH
    bias_profile_path = root / PARIS_TMIN_MARKET_BIAS_PROFILE_PATH
    bias_summary_path = root / PARIS_TMIN_MARKET_BIAS_SUMMARY_PATH
    edge_patterns_path = root / PARIS_TMIN_EDGE_PATTERNS_PATH
    trading_rules_path = root / PARIS_TMIN_TRADING_RULES_V2_PATH

    _write_csv(odds_history_path, odds_rows)
    _write_csv(bias_profile_path, profile_rows)
    bias_summary_path.parent.mkdir(parents=True, exist_ok=True)
    bias_summary_path.write_text(render_market_bias_summary(odds_rows, profile_rows, patterns), encoding="utf-8")
    edge_patterns_path.write_text(render_edge_patterns(patterns, closed_daily_events), encoding="utf-8")
    trading_rules_path.write_text(render_trading_rules_v2(odds_rows, profile_rows, patterns), encoding="utf-8")

    return {
        "market_odds_history_path": odds_history_path,
        "market_bias_profile_path": bias_profile_path,
        "market_bias_summary_path": bias_summary_path,
        "edge_patterns_path": edge_patterns_path,
        "trading_rules_v2_path": trading_rules_path,
    }


def _winning_bucket_from_markets(markets: Sequence[Dict[str, Any]]) -> str:
    winners: List[str] = []
    for market in markets:
        yes_price = _yes_price_from_market(market)
        bucket = normalize_tmin_market_label(market.get("groupItemTitle") or market.get("question") or market.get("slug"))
        if yes_price is not None and yes_price >= 0.99:
            winners.append(bucket)
    winners.sort(key=tmin_bucket_sort_key)
    return winners[0] if len(winners) == 1 else ""


def _clob_history_path(clob_history_dir: Path, event_date: str, slug: str) -> Path:
    return clob_history_dir / f"{event_date}_{slug}_yes.json"


def _load_clob_history(path: Path) -> List[Dict[str, Any]]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    history = payload.get("history") if isinstance(payload, dict) else None
    if not isinstance(history, list):
        return []
    return [item for item in history if isinstance(item, dict)]


def _last_price_before(history: Sequence[Dict[str, Any]], close_time: Optional[datetime]) -> Tuple[Optional[float], Optional[datetime]]:
    if not history or close_time is None:
        return None, None
    close_ts = close_time.timestamp()
    candidates = [item for item in history if _safe_float(item.get("t")) is not None and float(item["t"]) <= close_ts]
    if not candidates:
        return None, None
    latest = max(candidates, key=lambda item: float(item.get("t") or 0))
    price = _safe_float(latest.get("p"))
    timestamp = datetime.fromtimestamp(float(latest.get("t")), tz=timezone.utc)
    return price, timestamp


def _first_price_at_or_after(history: Sequence[Dict[str, Any]], target_time: Optional[datetime]) -> Tuple[Optional[float], Optional[datetime]]:
    if not history or target_time is None:
        return None, None
    target_ts = target_time.timestamp()
    candidates = [item for item in history if _safe_float(item.get("t")) is not None and float(item["t"]) >= target_ts]
    if not candidates:
        return None, None
    first = min(candidates, key=lambda item: float(item.get("t") or 0))
    price = _safe_float(first.get("p"))
    timestamp = datetime.fromtimestamp(float(first.get("t")), tz=timezone.utc)
    return price, timestamp


def _latest_market_close(markets: Sequence[Dict[str, Any]]) -> Optional[datetime]:
    times = [_parse_time(market.get("closedTime")) or _parse_time(market.get("umaEndDate")) for market in markets]
    present = [item for item in times if item is not None]
    return max(present) if present else None


def _odds_quality(clob_price: Optional[float], gamma_price: Optional[float]) -> str:
    if clob_price is not None:
        return "clob_final_before_close"
    if gamma_price is not None:
        return "gamma_post_resolution_snapshot_not_for_bias"
    return "missing_odds"


def _bias_status(events_with_bucket: int, usable_rows: int, edge: Optional[float]) -> str:
    if usable_rows == 0:
        return "no_preclose_odds"
    if events_with_bucket < MIN_DAILY_EVENTS_FOR_CANDIDATE_EDGE:
        return "low_sample"
    if events_with_bucket < MIN_DAILY_EVENTS_FOR_STABLE_BIAS:
        return "candidate_low_sample" if edge is not None and abs(edge) >= MIN_EDGE_ABS else "candidate_no_edge"
    return "stable" if edge is not None else "stable_no_edge"


def _yes_price_from_market(market: Dict[str, Any]) -> Optional[float]:
    outcomes = _json_list(market.get("outcomes"))
    prices = _json_list(market.get("outcomePrices"))
    if "Yes" in outcomes:
        idx = outcomes.index("Yes")
        return _safe_float(prices[idx] if idx < len(prices) else None)
    if prices:
        return _safe_float(prices[0])
    return _safe_float(market.get("lastTradePrice"))


def _json_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return []
        return parsed if isinstance(parsed, list) else []
    return []


def _parse_time(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    text = text.replace("Z", "+00:00")
    if " " in text and "T" not in text:
        text = text.replace(" ", "T", 1)
    if text.endswith("+00"):
        text = f"{text}:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _fmt_time(value: Optional[datetime]) -> str:
    if value is None:
        return ""
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fmt_float(value: Any) -> str:
    number = _safe_float(value)
    if number is None:
        return ""
    return f"{number:.4f}".rstrip("0").rstrip(".")


def _safe_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _write_csv(path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: List[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


__all__ = [
    "MIN_DAILY_EVENTS_FOR_STABLE_BIAS",
    "PARIS_TMIN_EDGE_PATTERNS_PATH",
    "PARIS_TMIN_MARKET_BIAS_PROFILE_PATH",
    "PARIS_TMIN_MARKET_BIAS_SUMMARY_PATH",
    "PARIS_TMIN_MARKET_ODDS_HISTORY_PATH",
    "PARIS_TMIN_TRADING_RULES_V2_PATH",
    "build_paris_tmin_market_bias_profile",
    "build_paris_tmin_market_odds_history",
    "find_paris_tmin_edge_patterns",
    "infer_synoptic_background",
    "write_paris_tmin_market_intelligence_outputs",
]
