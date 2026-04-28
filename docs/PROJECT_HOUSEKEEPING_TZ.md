# ТЗ: Project Housekeeping & Structure Guard Pack

## Роль

`Repository Steward + Runtime-Safe Refactor Engineer`

## Цель

Сделать структуру проекта понятной, безопасной и проверяемой без изменения live
truth, thresholds, alerts, Telegram routing или trading logic.

## Что сделано

1. Зафиксировать карту проекта и ownership зон.
2. Добавить `local_artifacts/` для ручного мусора и временных файлов.
3. Перенести ручные RTF/JPG/tmp payloads из корня в local inbox.
4. Добавить structure guard script.
5. Добавить tests, которые защищают от tracked junk и отсутствия структуры.
6. Не делать массовый перенос root Python modules без отдельной миграции.

## Guardrails

- Не переносить runtime state из `data/`, `runtime/`, `monitoring/`, `logs/`.
- Не удалять legacy shadow.
- Не менять production bot files без тестов.
- Не двигать root Python modules пакетами без import-compatibility plan.
- Не коммитить generated reports/data/logs.

## Acceptance Criteria

- Git не содержит tracked junk candidates.
- `local_artifacts/` игнорируется Git.
- Есть `docs/PROJECT_STRUCTURE_MAP.md`.
- Есть `scripts/project_structure_guard.py`.
- Structure guard report создаётся.
- Tests и `py_compile` проходят.
- Bot health остаётся OK.
