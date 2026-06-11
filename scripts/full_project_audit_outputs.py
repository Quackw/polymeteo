from __future__ import annotations

from datetime import datetime
from typing import Any


def render_final_summary(
    code: dict[str, Any],
    tests: dict[str, Any],
    deps: dict[str, Any],
    docs: dict[str, Any],
    prod: dict[str, Any],
) -> str:
    test_status = tests["status"]
    test_mode = tests.get("mode", "operator")
    full_tests_passed = test_mode == "full" and test_status == "PASS"
    dep_risk = bool(deps["missing_from_req"] or deps["ltac_missing_from_main"])
    env_risk = bool(code["env_missing"])
    monitoring_degraded = any(row[1] in {"stale", "old", "missing"} for row in code["monitoring_rows"])
    systemd_fail = any(not ok for _, ok in prod["systemd_results"])

    components = [
        ("Главный бот", "WORKING" if full_tests_passed else "WATCH", "Монолит; health отдельно OK если check_health PASS", "P1"),
        ("LTAC контракт", "PRESENT", "Есть отдельные contracts/config/model metadata; LTAC forecast stale warnings возможны runtime-level", "P1"),
        ("Тесты", test_status, f"Mode {test_mode}; ran {tests.get('ran')}", "P0" if test_mode == "full" and test_status != "PASS" else "P1"),
        ("Зависимости", "WATCH" if dep_risk else "OK", "main requirements минимальны; LTAC deps частично отдельные", "P1"),
        ("Документация", "WATCH" if docs["missing_refs"] else "OK", f"Docs={docs['docs']}", "P2"),
        ("Мониторинг", "WATCH" if monitoring_degraded else "OK", "Проверить summary/live/nightly freshness", "P1"),
        ("Деплой", "WATCH" if systemd_fail else "OK", "systemd templates present; path relies on symlink", "P2"),
        ("Ensemble integration", "PARTIAL", "Code present; production edge gate requires generated evidence", "P1"),
    ]

    lines = [
        "# 09 Final Summary",
        "",
        "## Component Table",
        "",
        "| Компонент | Статус | Риски | Приоритет |",
        "|-----------|--------|-------|-----------|",
    ]
    for row in components:
        lines.append(f"| {row[0]} | {row[1]} | {row[2]} | {row[3]} |")

    p0: list[str] = []
    p1: list[str] = []
    p2: list[str] = []
    p3: list[str] = []
    if test_mode == "full" and test_status != "PASS":
        p0.append("Разобрать failing unittest и не деплоить до зелёного full test run.")
    elif test_mode != "full":
        p1.append("Перед production/live rollout прогнать targeted pytest и отдельный full test run в зарезервированном окне.")
    if code["missing_local_imports"]:
        p0.append("Починить missing local imports before deployment.")
    if env_risk:
        p1.append("Документировать недостающие env vars в `.env.example`.")
    if dep_risk:
        p1.append("Свести `requirements.txt` и `analysis/requirements-ltac.txt`; добавить недостающие runtime/model deps.")
    p1.append("Закрыть London WU/EGLC settlement mismatch before any real London trading.")
    p1.append("Paris Tmin не повышать до trading-ready без settlement ≥7/10 и CLOB ≥10 unique snapshots.")
    if monitoring_degraded:
        p1.append("Разобрать monitoring freshness/degraded status and preview gate blocks.")
    p2.append("Продолжить root-module migration only by low-risk domain batches.")
    p2.append("Обновить docs/backtest reports after fresh evidence runs.")
    p3.append("Документировать duplicate metadata formats and owner/source of truth.")
    p3.append("Review legacy shadow-only files before deleting or ignoring forever.")

    def section(title: str, items: list[str]) -> None:
        lines.extend(["", title, ""])
        if items:
            for idx, item in enumerate(items, start=1):
                lines.append(f"{idx}. {item}")
        else:
            lines.append("- None.")

    section("## P0 (критично, сломает прод)", p0)
    section("## P1 (высокий риск)", p1)
    section("## P2 (улучшения)", p2)
    section("## P3 (технический долг)", p3)

    can_deploy = not p0
    lines.extend(["", "## Verdict", ""])
    if can_deploy:
        lines.append(
            "Можно деплоить как runtime/monitoring версию при условии: не включать auto-trading и не повышать gated города без evidence gates."
        )
    else:
        lines.append(
            "Нельзя деплоить как production trading версию до закрытия P0; минимально нужно сделать full test green и убрать import/runtime blockers."
        )

    lines.extend(["", "## Evidence Links", ""])
    for idx in range(1, 9):
        name = [
            "file_inventory",
            "code_health",
            "test_coverage",
            "dependencies",
            "documentation",
            "production_readiness",
            "cleanup_plan",
            "gap_analysis",
        ][idx - 1]
        lines.append(f"- `reports/audit/{idx:02d}_{name}.md`")
    return "\n".join(lines) + "\n"


def render_audit_readme(now: datetime) -> str:
    lines = [
        "# Wearher / Polymeteo Full Audit",
        "",
        f"Generated UTC: `{now.isoformat()}`",
        "",
        "Artifacts:",
        "",
        "- `01_file_inventory.md` — full tracked inventory and ignored runtime/local entries.",
        "- `02_code_health.md` — code, config, monitoring and env health.",
        "- `03_test_coverage.md` — unittest run and critical coverage scan.",
        "- `04_dependencies.md` — requirements and import dependency audit.",
        "- `05_documentation.md` — docs inventory and README checks.",
        "- `06_production_readiness.md` — ops, `.gitignore`, `.env.example` readiness.",
        "- `07_cleanup_plan.md` — cleanup and duplicate-format plan.",
        "- `08_gap_analysis.md` — implementation vs planned-system gaps.",
        "- `09_final_summary.md` — status table, P0-P3, deploy verdict.",
        "",
        "Guardrail: this audit is report-level only and does not modify live truth, alerts, thresholds, settlement truth, or trading logic.",
    ]
    return "\n".join(lines) + "\n"
