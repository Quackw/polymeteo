#!/usr/bin/env python3
"""Build a concise Russian morning Strategy & Risk report from artifacts."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from project_paths import BASE_DIR  # noqa: E402


CLOSEOUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_closeout.json"
CANDIDATE_HISTORY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_candidate_history.json"
NO_REPLAY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_strategy_replay.json"
NO_REGIME_REPETITION_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_avoid_regime_repetition.json"
HISTORICAL_MINER_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_no_avoid_miner.json"
HISTORICAL_VALIDATION_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_historical_no_avoid_validation.json"
RADAR_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_city_trust_radar.json"
ANTI_YES_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_anti_bad_yes_performance.json"
BIAS_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_herbie_bias_matrix.json"
NO_CASES_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_no_case_studies.json"
TODAY_DESK_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_today_strategy_desk.json"
DAILY_SHORTLIST_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_daily_shortlist.json"
TODAY_DESK_REPLAY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_today_desk_replay.json"
MICRO_LIVE_REPLAY_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_micro_live_replay.json"
OUTPUT_JSON = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_morning_strategy_risk_report.json"
OUTPUT_MD = BASE_DIR / "reports" / "analysis" / "polymeteo_2_0_morning_strategy_risk_report.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def read_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def pct(value: Any) -> str:
    if value is None:
        return "n/a"
    number = float(value)
    if abs(number) <= 1:
        number *= 100
    return f"{number:.0f}%"


def money(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"${float(value):,.2f}"


def top_list(values: Any, limit: int = 5) -> str:
    if not isinstance(values, list) or not values:
        return "нет"
    return ", ".join(str(item) for item in values[:limit])


def build_report(
    *,
    closeout: Mapping[str, Any],
    no_replay: Mapping[str, Any],
    no_regime_repetition: Mapping[str, Any],
    historical_miner: Mapping[str, Any],
    historical_validation: Mapping[str, Any],
    candidate_history: Mapping[str, Any],
    radar: Mapping[str, Any],
    anti_yes: Mapping[str, Any],
    bias: Mapping[str, Any],
    no_cases: Mapping[str, Any],
    today_desk: Mapping[str, Any],
    daily_shortlist: Mapping[str, Any],
    today_desk_replay: Mapping[str, Any],
    micro_live_replay: Mapping[str, Any],
) -> Dict[str, Any]:
    closeout_summary = closeout.get("summary") or {}
    history_summary = candidate_history.get("summary") or {}
    no_summary = no_replay.get("summary") or {}
    no_regime_summary = no_regime_repetition.get("summary") or {}
    miner_summary = historical_miner.get("summary") or {}
    validation_summary = historical_validation.get("summary") or {}
    radar_summary = radar.get("summary") or {}
    anti_summary = anti_yes.get("summary") or {}
    bias_summary = bias.get("summary") or {}
    cases_summary = no_cases.get("summary") or {}
    desk_summary = today_desk.get("summary") or {}
    shortlist_summary = daily_shortlist.get("summary") or {}
    desk_replay_summary = today_desk_replay.get("summary") or {}
    micro_summary = micro_live_replay.get("summary") or {}
    top_desk_items = desk_summary.get("top") if isinstance(desk_summary.get("top"), list) else []
    top_desk = ", ".join(
        f"{item.get('icao')} {item.get('bucket_c')}°C {item.get('priority')}"
        for item in top_desk_items[:4]
        if isinstance(item, Mapping)
    ) or "нет"
    top_shortlist_items = shortlist_summary.get("top") if isinstance(shortlist_summary.get("top"), list) else []
    top_shortlist = ", ".join(
        f"{item.get('side')} {item.get('icao')} {item.get('bucket_c') or ''}°C {item.get('confidence')}"
        for item in top_shortlist_items[:4]
        if isinstance(item, Mapping)
    ) or "нет"
    top_entry_commands = [
        str(item.get("entry_command"))
        for item in top_shortlist_items
        if isinstance(item, Mapping) and item.get("entry_command")
    ]
    top_entry_command = top_entry_commands[0] if top_entry_commands else "нет готовой /entry"
    top_no_context_items = no_summary.get("by_window_regime") if isinstance(no_summary.get("by_window_regime"), list) else []
    top_no_context = ", ".join(
        f"{item.get('window_type')}/{item.get('regime')}: {item.get('wins')}-{item.get('losses')}, {money(item.get('pnl'))}"
        for item in top_no_context_items[:3]
        if isinstance(item, Mapping)
    ) or "нет"
    top_repeated_regime_items = (
        no_regime_summary.get("by_window_regime")
        if isinstance(no_regime_summary.get("by_window_regime"), list)
        else []
    )
    top_repeated_regime = ", ".join(
        f"{item.get('window_type')}/{item.get('regime')}: {item.get('beneficial')}-{item.get('harmful')}, "
        f"{item.get('cities_count')}г"
        for item in top_repeated_regime_items[:3]
        if isinstance(item, Mapping)
    ) or "нет"
    miner_overall = miner_summary.get("overall") if isinstance(miner_summary.get("overall"), Mapping) else {}
    top_mined_regime_items = (
        miner_summary.get("by_window_regime") if isinstance(miner_summary.get("by_window_regime"), list) else []
    )
    top_mined_regime = ", ".join(
        f"{item.get('window_type')}/{item.get('regime')}: {item.get('beneficial')}-{item.get('harmful')}, "
        f"{item.get('cities_count')}г"
        for item in top_mined_regime_items[:2]
        if isinstance(item, Mapping)
    ) or "нет"
    validation_test = (
        validation_summary.get("test_context_rule_matches")
        if isinstance(validation_summary.get("test_context_rule_matches"), Mapping)
        else {}
    )
    if closeout_summary.get("eligible_unique_contracts") is not None:
        closeout_line = (
            "2. NO/avoid closeout: прошлые дни "
            f"{closeout_summary.get('closed_eligible_unique_contracts', 0)}/"
            f"{closeout_summary.get('eligible_unique_contracts', 0)} "
            f"({pct(closeout_summary.get('eligible_closeout_coverage'))}); "
            f"общий raw {closeout_summary.get('closed_unique_contracts', 0)}/"
            f"{closeout_summary.get('unique_contracts', 0)} "
            f"({pct(closeout_summary.get('closeout_coverage'))}); "
            f"сегодня/ещё не due {closeout_summary.get('not_due_unique_contracts', 0)}."
        )
    else:
        closeout_line = (
            f"2. NO/avoid closeout: закрыто {closeout_summary.get('closed_unique_contracts', 0)} "
            f"из {closeout_summary.get('unique_contracts', 0)} уникальных кандидатов; "
            f"покрытие {pct(closeout_summary.get('closeout_coverage'))}."
        )
    text_lines = [
        "Polymeteo 2.0 Strategy/Risk — утренний shadow-отчёт",
        f"1. История кандидатов: {history_summary.get('rows', 0)} строк; действия {history_summary.get('by_action', {})}.",
        closeout_line,
        f"3. NO outcome: {closeout_summary.get('by_no_outcome', {})}.",
        f"4. NO case studies: {cases_summary.get('closed', 0)} закрыто / {cases_summary.get('pending', 0)} pending, PnL {money(cases_summary.get('total_pnl_per_100'))}.",
        f"5. avoid_yes: {closeout_summary.get('by_avoid_effect', {})}.",
        f"6. Реалистичный NO replay: сигналов {no_summary.get('signals', 0)}, PnL при risk=100: {money(no_summary.get('total_pnl_per_100'))}.",
        f"7. Где NO сработал: {top_no_context}.",
        f"8. NO/avoid режимы: {top_repeated_regime}.",
        f"9. Historical miner: {miner_summary.get('synthetic_contracts', 0)} синтетических контрактов, "
        f"{miner_overall.get('beneficial', 0)}/{miner_overall.get('harmful', 0)} полезно/вредно; топ {top_mined_regime}.",
        f"10. Validation: сильных правил {validation_summary.get('context_rules_count', 0)}, test "
        f"{validation_test.get('beneficial', 0)}/{validation_test.get('harmful', 0)} полезно/вредно "
        f"({pct(validation_test.get('beneficial_rate'))}); неизвестные T-window не продвигаем.",
        f"11. Anti-bad-YES: saved/wrong/neutral = {anti_summary.get('saved', 0)}/{anti_summary.get('wrong', 0)}/{anti_summary.get('neutral', 0)}, saved rate {pct(anti_summary.get('saved_rate'))}.",
        f"12. City radar: NO/search {top_list(radar_summary.get('no_focus_cities'))}; YES/watch {top_list(radar_summary.get('yes_watch_cities'))}; WAIT {len(radar_summary.get('observe_cities') or [])} городов.",
        f"13. Today desk: pending NO {desk_summary.get('rows', 0)}, priority {desk_summary.get('by_priority', {})}; top {top_desk}.",
        f"14. Daily shortlist: {shortlist_summary.get('by_side', {})}; top {top_shortlist}; entry {top_entry_command}.",
        f"15. Today desk replay: история {desk_replay_summary.get('history_rows', 0)}, closed NO {desk_replay_summary.get('closed_no_signals', 0)}/{desk_replay_summary.get('no_signals', 0)}, PnL {money(desk_replay_summary.get('total_pnl_per_100'))}.",
        f"16. Micro/paper: входов {micro_summary.get('entries', 0)}, закрыто {micro_summary.get('closed', 0)}, PnL {money(micro_summary.get('total_pnl_usd'))}.",
        f"17. Herbie bias matrix: строк {bias_summary.get('rows', 0)}, trust {bias_summary.get('by_trust_use', {})}.",
        "18. Вывод: NO/avoid слой пока ценнее как защита от плохого YES; прямой YES от Herbie не усиливаем.",
        "19. Всё остаётся shadow-only: ордера, sizing и live BUY/WAIT/NO не менялись.",
    ]
    return {
        "generated_at_utc": now_utc(),
        "mode": "shadow_only",
        "schema_version": 1,
        "source_paths": {
            "closeout": str(CLOSEOUT_JSON),
            "candidate_history": str(CANDIDATE_HISTORY_JSON),
            "no_replay": str(NO_REPLAY_JSON),
            "no_avoid_regime_repetition": str(NO_REGIME_REPETITION_JSON),
            "historical_no_avoid_miner": str(HISTORICAL_MINER_JSON),
            "historical_no_avoid_validation": str(HISTORICAL_VALIDATION_JSON),
            "city_radar": str(RADAR_JSON),
            "anti_bad_yes": str(ANTI_YES_JSON),
            "herbie_bias_matrix": str(BIAS_JSON),
            "no_case_studies": str(NO_CASES_JSON),
            "today_strategy_desk": str(TODAY_DESK_JSON),
            "daily_shortlist": str(DAILY_SHORTLIST_JSON),
            "today_desk_replay": str(TODAY_DESK_REPLAY_JSON),
            "micro_live_replay": str(MICRO_LIVE_REPLAY_JSON),
        },
        "summary": {
            "closeout": closeout_summary,
            "candidate_history": history_summary,
            "no_replay": no_summary,
            "no_avoid_regime_repetition": no_regime_summary,
            "historical_no_avoid_miner": miner_summary,
            "historical_no_avoid_validation": validation_summary,
            "city_radar": radar_summary,
            "anti_bad_yes": anti_summary,
            "herbie_bias_matrix": bias_summary,
            "no_case_studies": cases_summary,
            "today_strategy_desk": desk_summary,
            "daily_shortlist": shortlist_summary,
            "today_desk_replay": desk_replay_summary,
            "micro_live_replay": micro_summary,
        },
        "text_lines_ru": text_lines,
    }


def render_markdown(payload: Mapping[str, Any]) -> str:
    return "\n".join(str(line) for line in payload.get("text_lines_ru") or []) + "\n"


def run_morning_strategy_risk_report(
    *,
    output_json: Path = OUTPUT_JSON,
    output_md: Path = OUTPUT_MD,
) -> Dict[str, Any]:
    payload = build_report(
        closeout=read_json(CLOSEOUT_JSON),
        candidate_history=read_json(CANDIDATE_HISTORY_JSON),
        no_replay=read_json(NO_REPLAY_JSON),
        no_regime_repetition=read_json(NO_REGIME_REPETITION_JSON),
        historical_miner=read_json(HISTORICAL_MINER_JSON),
        historical_validation=read_json(HISTORICAL_VALIDATION_JSON),
        radar=read_json(RADAR_JSON),
        anti_yes=read_json(ANTI_YES_JSON),
        bias=read_json(BIAS_JSON),
        no_cases=read_json(NO_CASES_JSON),
        today_desk=read_json(TODAY_DESK_JSON),
        daily_shortlist=read_json(DAILY_SHORTLIST_JSON),
        today_desk_replay=read_json(TODAY_DESK_REPLAY_JSON),
        micro_live_replay=read_json(MICRO_LIVE_REPLAY_JSON),
    )
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    output_md.write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main() -> int:
    payload = run_morning_strategy_risk_report()
    print(f"morning_strategy_risk_report lines={len(payload.get('text_lines_ru') or [])} report={OUTPUT_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
