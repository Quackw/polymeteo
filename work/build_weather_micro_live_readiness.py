#!/usr/bin/env python3
from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path("/Users/mac/Documents/Codex/2026-06-30/new-chat")
OUT = ROOT / "outputs"
RUN_DATE = datetime.now().astimezone().date().isoformat()

SCORECARD_CSV = OUT / f"weather_execution_proof_scorecard_{RUN_DATE}.csv"
CASE_TRACKER_CSV = OUT / f"weather_case_outcome_tracker_{RUN_DATE}.csv"
CONTROL_JSON = OUT / f"weather_system_control_board_{RUN_DATE}.json"
SAFETY_JSON = OUT / f"weather_outcome_safety_audit_{RUN_DATE}.json"

REPORT_JSON = OUT / f"weather_micro_live_readiness_{RUN_DATE}.json"
REPORT_MD = OUT / f"weather_micro_live_readiness_{RUN_DATE}.md"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def age_minutes(value: Any) -> float | None:
    parsed = parse_dt(value)
    if parsed is None:
        return None
    return round((datetime.now(timezone.utc) - parsed).total_seconds() / 60.0, 1)


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def fnum(value: Any) -> float | None:
    if value in (None, "", "None"):
        return None
    try:
        return float(str(value).replace(",", ".").replace("c", ""))
    except (TypeError, ValueError):
        return None


def proof_rows() -> list[dict[str, str]]:
    return read_csv(SCORECARD_CSV)


def open_case_count(rows: list[dict[str, str]]) -> int:
    return sum(
        1
        for row in rows
        if str(row.get("outcome_status", "")).startswith("open")
        or row.get("outcome_status") == "target_printed_day_still_alive"
    )


def conflict_bad_rate(control: dict[str, Any]) -> tuple[float | None, int, int]:
    bad_by_bucket = control.get("conflict_bad_by_bucket", {})
    if not isinstance(bad_by_bucket, dict):
        return None, 0, 0
    bad = 0
    total = 0
    for item in bad_by_bucket.values():
        if not isinstance(item, dict):
            continue
        bad += int(fnum(item.get("bad")) or 0)
        total += int(fnum(item.get("total")) or 0)
    if total <= 0:
        return None, bad, total
    return round(bad / total, 4), bad, total


def gate(name: str, ok: bool, current: str, need: str, fix: str) -> dict[str, Any]:
    return {
        "gate": name,
        "ok": ok,
        "current": current,
        "need": need,
        "fix": fix,
    }


def build() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    rows = proof_rows()
    cases = read_csv(CASE_TRACKER_CSV)
    control = read_json(CONTROL_JSON)
    safety_payload = read_json(SAFETY_JSON)
    safety_summary = (
        safety_payload.get("summary", {})
        if isinstance(safety_payload.get("summary", {}), dict)
        else {}
    )
    safety_age = age_minutes(safety_summary.get("generated_at_utc") or safety_payload.get("generated_at_utc"))
    safety_ok = safety_summary.get("status") == "pass" and safety_age is not None and safety_age <= 5

    counts = Counter(row.get("status_group", "") for row in rows)
    closed = [row for row in rows if row.get("status_group") in {"proof_win", "proof_loss"}]
    wins = [row for row in closed if row.get("status_group") == "proof_win"]
    losses = [row for row in closed if row.get("status_group") == "proof_loss"]
    clean_peak_lock = [
        row
        for row in closed
        if row.get("side") == "BUY YES" and str(row.get("bucket", "")).startswith("≤")
    ]
    clean_peak_lock_wins = [row for row in clean_peak_lock if row.get("status_group") == "proof_win"]
    clean_peak_lock_losses = [row for row in clean_peak_lock if row.get("status_group") == "proof_loss"]
    pnl_values = [fnum(row.get("realistic_pnl_per_1usd")) for row in closed]
    pnl_values = [value for value in pnl_values if value is not None]
    positive_values = [value for value in pnl_values if value > 0]
    pnl_sum = round(sum(pnl_values), 4) if pnl_values else 0.0
    win_rate = round(len(wins) / len(closed), 4) if closed else 0.0
    clean_win_rate = round(len(clean_peak_lock_wins) / len(clean_peak_lock), 4) if clean_peak_lock else 0.0
    concentration = (
        round(max(positive_values) / sum(positive_values), 4)
        if positive_values and sum(positive_values) > 0
        else None
    )
    open_cases = open_case_count(cases)
    conflict_rate, conflict_bad, conflict_total = conflict_bad_rate(control)
    live_status = str((control.get("live_loop") or {}).get("status") or "")
    hot_status = str((control.get("hot_loop") or {}).get("status") or "")
    system_alive = live_status in {"ok", "running"} and hot_status in {"ok", "running"}

    gates = [
        gate(
            "system_alive",
            system_alive,
            f"live={live_status}, hot={hot_status}",
            "оба сторожа ok/running",
            "держать heartbeat и дату файлов свежими",
        ),
        gate(
            "outcome_safety",
            safety_ok,
            (
                f"{safety_summary.get('status', 'missing')} / critical "
                f"{safety_summary.get('critical_count', 'missing')} / age {safety_age if safety_age is not None else 'missing'}m"
            ),
            "fresh pass, no premature win/PnL while local day is open",
            "если missing/stale/fail: чинить outcome layer до любых money-review",
        ),
        gate(
            "clean_peak_lock_lane_alive",
            len(clean_peak_lock) >= 2 and len(clean_peak_lock_losses) == 0,
            f"{len(clean_peak_lock_wins)}/{len(clean_peak_lock_losses)}",
            "минимум 2 чистых proof win без loss",
            "держать эту дорожку отдельно от конфликтов",
        ),
        gate(
            "clean_peak_lock_repeats",
            len(clean_peak_lock) >= 5 and clean_win_rate >= 0.8,
            f"{len(clean_peak_lock)} кейсов, win-rate {clean_win_rate:.1%}",
            "5 чистых proof-кейсов и 80%+",
            "добрать такие же London/Paris/Warsaw-типы",
        ),
        gate(
            "positive_realistic_pnl",
            len(clean_peak_lock) >= 2 and pnl_sum > 0,
            str(pnl_sum),
            "плюс по чистой дорожке и captured best ask",
            "не считать бумажную цену без стакана",
        ),
        gate(
            "not_one_big_win",
            concentration is not None and concentration <= 0.65 and len(wins) >= 5,
            "n/a" if concentration is None else f"{concentration:.1%}",
            "плюс не должен жить в одном гигантском win",
            "набрать повторяемость, а не один красивый случай",
        ),
        gate(
            "open_cases_under_control",
            open_cases <= 3,
            str(open_cases),
            "не больше 3 открытых важных исходов",
            "закрыть исходы перед micro-live",
        ),
        gate(
            "conflicts_quarantined",
            True,
            "n/a" if conflict_rate is None else f"{conflict_bad}/{conflict_total} bad",
            "конфликты не смешаны с чистым peak-lock ≤",
            "source-review держать отдельно и не давать ему блокировать чистую дорожку",
        ),
    ]

    core_gates = [item for item in gates if item["gate"] != "conflicts_quarantined"]
    ready = all(item["ok"] for item in core_gates)
    if ready:
        decision = "clean lane manual review possible"
        next_action = "только чистый peak-lock ≤ можно показывать на ручной $1 go/no-go; без автоматики"
    elif not safety_ok:
        decision = "repair first"
        next_action = "сначала исправить premature win/PnL, потом возвращаться к охоте"
    elif len(clean_peak_lock) >= 2 and len(clean_peak_lock_losses) == 0:
        decision = "clean lane hunting active"
        next_action = "не ждать абстрактные 20; добрать 3 таких же чистых proof-кейса до ручного $1 допуска"
    else:
        decision = "paper only"
        next_action = "сначала поймать минимум 2 чистых peak-lock ≤ proof win без loss"

    summary = {
        "schema_version": 1,
        "generated_at_utc": now_utc(),
        "run_date": RUN_DATE,
        "decision": decision,
        "next_action": next_action,
        "money_allowed": False,
        "counts": dict(counts),
        "proof_total": len(rows),
        "proof_closed": len(closed),
        "proof_wins": len(wins),
        "proof_losses": len(losses),
        "proof_open": counts.get("proof_open", 0),
        "proof_win_rate": win_rate,
        "clean_peak_lock_closed": len(clean_peak_lock),
        "clean_peak_lock_wins": len(clean_peak_lock_wins),
        "clean_peak_lock_losses": len(clean_peak_lock_losses),
        "clean_peak_lock_win_rate": clean_win_rate,
        "realistic_pnl_per_1usd_sum": pnl_sum,
        "positive_pnl_concentration": concentration,
        "open_case_count": open_cases,
        "conflict_bad": conflict_bad,
        "conflict_total": conflict_total,
        "conflict_bad_rate": conflict_rate,
    }
    return summary, gates


def write_md(summary: dict[str, Any], gates: list[dict[str, Any]]) -> None:
    lines = [
        f"# Weather Micro-Live Readiness - {RUN_DATE}",
        "",
        "Доска допуска к деньгам. Она не включает торговлю, а показывает, что ещё не доказано.",
        "",
        f"- generated UTC: `{summary['generated_at_utc']}`",
        f"- решение: `{summary['decision']}`",
        f"- следующий ход: {summary['next_action']}",
        "- real money: `OFF`",
        "",
        "## Цифры",
        "",
        f"- proof закрыто: `{summary['proof_closed']}`",
        f"- proof win/loss/open: `{summary['proof_wins']}/{summary['proof_losses']}/{summary['proof_open']}`",
        f"- win-rate proof: `{summary['proof_win_rate']:.1%}`",
        f"- clean peak-lock ≤: `{summary['clean_peak_lock_wins']}/{summary['clean_peak_lock_losses']}`",
        f"- clean peak-lock win-rate: `{summary['clean_peak_lock_win_rate']:.1%}`",
        f"- realistic PnL/$1: `{summary['realistic_pnl_per_1usd_sum']}`",
        f"- концентрация плюса: `{'n/a' if summary['positive_pnl_concentration'] is None else f'{summary['positive_pnl_concentration']:.1%}'}`",
        f"- открытых кейсов: `{summary['open_case_count']}`",
        f"- конфликтные плохие: `{summary['conflict_bad']}/{summary['conflict_total']}`",
        "",
        "## Gates",
        "",
        "| Gate | OK | Сейчас | Нужно | Что делаем |",
        "|---|---:|---|---|---|",
    ]
    for item in gates:
        lines.append(
            "| {gate} | {ok} | {current} | {need} | {fix} |".format(
                gate=item["gate"],
                ok="yes" if item["ok"] else "no",
                current=item["current"],
                need=item["need"],
                fix=item["fix"],
            )
        )
    lines.extend(
        [
            "",
            "## Правило",
            "",
            "Конфликтные источники не блокируют чистую дорожку. Они живут в source-review отдельно.",
            "",
            "Для денег смотрим только чистый `peak-lock ≤`: свежий факт, официальный источник, дешёвая цена, стакан/fill.",
            "",
            "Реальные деньги не включаются автоматически: только ручной go/no-go.",
        ]
    )
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    summary, gates = build()
    REPORT_JSON.write_text(
        json.dumps({"summary": summary, "gates": gates}, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    write_md(summary, gates)
    print(REPORT_MD)
    print(REPORT_JSON)


if __name__ == "__main__":
    main()
