#!/usr/bin/env python3
from __future__ import annotations

"""Inventory local Codex automations for Polymeteo.

The script is read-only for automations. It writes a project report explaining
which recurring jobs exist, what they are for, and whether they should be kept,
merged, or reviewed.
"""

import argparse
import ast
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Sequence


REPO_ROOT = Path(__file__).resolve().parents[1]
ANALYSIS_DIR = REPO_ROOT / "reports" / "analysis"
OUTPUT_MD = ANALYSIS_DIR / "codex_automation_inventory.md"
OUTPUT_JSON = ANALYSIS_DIR / "codex_automation_inventory.json"


RECOMMENDATIONS: Dict[str, Dict[str, str]] = {
    "polymeteo-morning-report": {
        "group": "core_operator",
        "recommendation": "keep",
        "reason": "Главный утренний отчёт для оператора.",
    },
    "polymeteo-2-0-overnight-work": {
        "group": "core_shadow_research",
        "recommendation": "keep_but_review_scope",
        "reason": "Полезен как ночной shadow-контур, но не должен дублировать серверный live runtime.",
    },
    "polymeteo-2-0-daily-edge-scoreboard": {
        "group": "core_shadow_research",
        "recommendation": "keep",
        "reason": "Закрывает edge-scoreboard и помогает понимать, где рынок ошибался.",
    },
    "polymeteo-daily-operator-lesson-draft": {
        "group": "operator_lessons",
        "recommendation": "keep",
        "reason": "Делает разбор дневных кейсов после closeout.",
    },
    "polymeteo-city-shadow-refresh": {
        "group": "city_shadow_refresh",
        "recommendation": "keep",
        "reason": "Единый refresh-runner для shadow-городов вместо отдельных городских автоматизаций.",
    },
    "polymeteo-intraday-auto-paper-hourly": {
        "group": "legacy_local_runtime",
        "recommendation": "review_or_pause",
        "reason": "После server live/micro-loop может дублировать локальный paper-контур.",
    },
    "nightly-source-package": {
        "group": "source_quality",
        "recommendation": "keep",
        "reason": "Следит за источниками и quality-рядами.",
    },
    "weekly-shadow-readiness": {
        "group": "legacy_shadow_readiness",
        "recommendation": "review_or_merge",
        "reason": "Похоже на старый gate; можно объединить с maturity report.",
    },
    "hong-kong-local-shadow-refresh": {
        "group": "city_shadow_refresh",
        "recommendation": "merge_later",
        "reason": "Городской refresh полезен, но такие задачи лучше объединить в один city-refresh runner.",
    },
    "nyc-klga-shadow-refresh": {
        "group": "city_shadow_refresh",
        "recommendation": "merge_later",
        "reason": "Городской refresh полезен, но такие задачи лучше объединить в один city-refresh runner.",
    },
    "la-klax-shadow-refresh": {
        "group": "city_shadow_refresh",
        "recommendation": "merge_later",
        "reason": "Городской refresh полезен, но такие задачи лучше объединить в один city-refresh runner.",
    },
    "seattle-ksea-shadow-refresh": {
        "group": "city_shadow_refresh",
        "recommendation": "merge_later",
        "reason": "Городской refresh полезен, но такие задачи лучше объединить в один city-refresh runner.",
    },
}


def default_automations_dir() -> Path:
    codex_home = os.environ.get("CODEX_HOME")
    if codex_home:
        return Path(codex_home) / "automations"
    return Path.home() / ".codex" / "automations"


def parse_simple_toml(path: Path) -> Dict[str, Any]:
    """Parse the simple top-level TOML shape used by Codex automation files.

    This avoids requiring Python 3.11's tomllib in the project's older venv.
    It intentionally supports only the scalar/list fields we read here.
    """

    data: Dict[str, Any] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        try:
            parsed = ast.literal_eval(value)
        except (SyntaxError, ValueError):
            lowered = value.lower()
            if lowered == "true":
                parsed = True
            elif lowered == "false":
                parsed = False
            else:
                parsed = value.strip('"')
        data[key] = parsed
    return data


def read_automation(path: Path) -> Dict[str, Any]:
    data = parse_simple_toml(path)
    rec = RECOMMENDATIONS.get(str(data.get("id") or ""), {})
    return {
        "id": data.get("id", path.parent.name),
        "name": data.get("name", ""),
        "kind": data.get("kind", ""),
        "status": data.get("status", ""),
        "rrule": data.get("rrule", ""),
        "model": data.get("model", ""),
        "reasoning_effort": data.get("reasoning_effort", ""),
        "execution_environment": data.get("execution_environment", ""),
        "cwds": data.get("cwds", []),
        "group": rec.get("group", "unknown"),
        "recommendation": rec.get("recommendation", "review"),
        "reason": rec.get("reason", "Неизвестная или новая автоматизация; нужна ручная классификация."),
        "path": str(path),
    }


def collect_automations(automations_dir: Path) -> List[Dict[str, Any]]:
    paths = sorted(automations_dir.glob("*/automation.toml"))
    return [read_automation(path) for path in paths]


def render_markdown(rows: Sequence[Dict[str, Any]], *, generated_at: str, automations_dir: Path) -> str:
    active = [row for row in rows if row.get("status") == "ACTIVE"]
    by_recommendation: Dict[str, int] = {}
    for row in rows:
        key = str(row.get("recommendation") or "review")
        by_recommendation[key] = by_recommendation.get(key, 0) + 1

    lines = [
        "# Codex Automation Inventory",
        "",
        f"Generated: `{generated_at}`",
        f"Source: `{automations_dir}`",
        "",
        "## Коротко",
        "",
        f"- Всего автоматизаций: `{len(rows)}`.",
        f"- Активных: `{len(active)}`.",
        f"- Рекомендации: `{json.dumps(by_recommendation, ensure_ascii=False, sort_keys=True)}`.",
        "",
        "## Таблица",
        "",
        "| ID | Статус | Расписание | Группа | Рекомендация | Зачем нужна |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            "| {id} | {status} | `{rrule}` | {group} | {recommendation} | {reason} |".format(
                id=row.get("id", ""),
                status=row.get("status", ""),
                rrule=row.get("rrule", ""),
                group=row.get("group", ""),
                recommendation=row.get("recommendation", ""),
                reason=str(row.get("reason", "")).replace("|", "/"),
            )
        )

    lines.extend(
        [
            "",
            "## Решение",
            "",
            "- Прямо сейчас не удалять автоматически: часть задач помогает локальной аналитике.",
            "- Ближайшая чистка: объединить городские refresh-задачи в один runner и пересмотреть `polymeteo-intraday-auto-paper-hourly`, потому что server live-loop уже работает отдельно.",
            "- Утренний отчёт должен читать `city_maturity_report`, чтобы тебе не приходилось разбираться в CSV.",
        ]
    )
    return "\n".join(lines)


def build_outputs(automations_dir: Path) -> Dict[str, Path]:
    rows = collect_automations(automations_dir)
    generated_at = datetime.now(timezone.utc).isoformat()
    ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.write_text(
        json.dumps(
            {
                "generated_at_utc": generated_at,
                "automations_dir": str(automations_dir),
                "rows": rows,
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    OUTPUT_MD.write_text(render_markdown(rows, generated_at=generated_at, automations_dir=automations_dir), encoding="utf-8")
    return {"json": OUTPUT_JSON, "report": OUTPUT_MD}


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit local Codex automations.")
    parser.add_argument("--automations-dir", type=Path, default=default_automations_dir())
    args = parser.parse_args()
    if not args.automations_dir.exists():
        print(f"automations directory not found: {args.automations_dir}", file=sys.stderr)
        return 1
    outputs = build_outputs(args.automations_dir)
    print(f"json: {outputs['json']}")
    print(f"report: {outputs['report']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
